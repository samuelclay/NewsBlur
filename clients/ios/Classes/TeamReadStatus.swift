//
//  TeamReadStatus.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

// TeamReadStatus.swift holds what the app says about reading on a team (apps/team), the rules of the web's
// media/js/newsblur/common/team_read_status.js in Swift: a story row's "Read by" pill and the open story's "Read by"
// line from the story's team_reads, the banner above a team folder's or site's stories, whether a bulk mark as read
// asks first and what it says, the notice after it and what its Undo says, the live team:read message, and how an open
// list follows a teammate's bulk mark. They take plain values and keep no state, so NewsBlurTests/TeamReadStatusTests
// can check them without the UI. An account on no team has no team_reads and no team keys, and every rule then says
// nothing.

/// A person on the team, as the feed list's team_folders names them (apps/team/folders.py overlay_data members).
struct TeamMember: Equatable {
    let userId: Int
    let username: String
    let photoURL: String?

    init(userId: Int, username: String, photoURL: String? = nil) {
        self.userId = userId
        self.username = username
        self.photoURL = photoURL
    }

    init?(json: Any) {
        guard let dictionary = json as? [String: Any], let userId = TeamReadStatus.intValue(dictionary["user_id"]) else {
            return nil
        }
        self.userId = userId
        self.username = dictionary["username"] as? String ?? ""
        self.photoURL = dictionary["photo_url"] as? String
    }
}

/// One team folder from the feed list's team_folders, keyed there by its flat path ("Harbor Dispatch - City Hall").
/// The team's top level folder also names the team, the viewer's role and the members.
struct TeamFolderEntry: Equatable {
    let id: Int?
    let path: [String]
    let readMode: String
    /// nil when the folder goes to everyone, otherwise the user ids it goes to, the owner among them.
    let audience: [Int]?
    let assignees: [Int]
    let canEdit: Bool
    let isRoot: Bool
    let teamId: Int?
    let teamName: String?
    let role: String?
    let members: [TeamMember]
    /// Coverage and schedules fields from team_folders (Step 18; nil/empty when team has no schedules).
    let onDuty: [Int]?
    let scheduleFolderId: Int?
    let scheduleKind: String?
    let scheduleFallback: Bool
    let nextChange: Int?
    let nextOnDuty: [Int]?
    let effectiveAssignees: [Int]?

    init(id: Int?, path: [String], readMode: String = "shared", audience: [Int]? = nil, assignees: [Int] = [],
         canEdit: Bool = false, isRoot: Bool = false, teamId: Int? = nil, teamName: String? = nil,
         role: String? = nil, members: [TeamMember] = [],
         onDuty: [Int]? = nil, scheduleFolderId: Int? = nil, scheduleKind: String? = nil,
         scheduleFallback: Bool = false, nextChange: Int? = nil, nextOnDuty: [Int]? = nil,
         effectiveAssignees: [Int]? = nil) {
        self.id = id
        self.path = path
        self.readMode = readMode
        self.audience = audience
        self.assignees = assignees
        self.canEdit = canEdit
        self.isRoot = isRoot
        self.teamId = teamId
        self.teamName = teamName
        self.role = role
        self.members = members
        self.onDuty = onDuty
        self.scheduleFolderId = scheduleFolderId
        self.scheduleKind = scheduleKind
        self.scheduleFallback = scheduleFallback
        self.nextChange = nextChange
        self.nextOnDuty = nextOnDuty
        self.effectiveAssignees = effectiveAssignees
    }

    /// An entry from the feed list, or nil for anything that isn't one. Unknown keys and modes are left as they come,
    /// so a newer server changes nothing here.
    init?(json: Any) {
        guard let dictionary = json as? [String: Any], let path = dictionary["path"] as? [String], !path.isEmpty else {
            return nil
        }
        self.id = TeamReadStatus.intValue(dictionary["id"])
        self.path = path
        self.readMode = dictionary["read_mode"] as? String ?? "shared"
        if let audience = dictionary["audience"] as? [Any] {
            self.audience = audience.compactMap(TeamReadStatus.intValue)
        } else {
            self.audience = nil
        }
        self.assignees = (dictionary["assignees"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.canEdit = (dictionary["can_edit"] as? NSNumber)?.boolValue ?? false
        self.isRoot = (dictionary["root"] as? NSNumber)?.boolValue ?? false
        self.teamId = TeamReadStatus.intValue(dictionary["team_id"])
        self.teamName = dictionary["team_name"] as? String
        self.role = dictionary["role"] as? String
        self.members = (dictionary["members"] as? [Any] ?? []).compactMap(TeamMember.init(json:))
        self.onDuty = (dictionary["on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        self.scheduleFolderId = TeamReadStatus.intValue(dictionary["schedule_folder_id"])
        self.scheduleKind = dictionary["schedule_kind"] as? String
        self.scheduleFallback = (dictionary["schedule_fallback"] as? NSNumber)?.boolValue ?? false
        self.nextChange = TeamReadStatus.intValue(dictionary["next_change"])
        self.nextOnDuty = (dictionary["next_on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        self.effectiveAssignees = (dictionary["effective_assignees"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
    }

    var title: String { path.last ?? "" }
}

/// Someone who read a story, first reader first.
struct TeamReader: Equatable {
    let userId: Int
    let time: Int
    let index: Int
    let name: String
    let member: TeamMember?
    let isViewer: Bool
    /// Someone the team no longer lists, named by the story list's team_former_readers or not at all.
    let isFormer: Bool
    let isNamed: Bool
}

/// A story row's pill: "Read by devon", "Read by devon and 2 others" or "3 of 5 read".
struct TeamReadPill: Equatable {
    let text: String
    /// Everyone it stands for, for VoiceOver.
    let detail: String
    let readers: [TeamReader]
    let isReceipts: Bool
}

/// One person on the open story's "Read by" line.
struct TeamReadByEntry: Equatable {
    let reader: TeamReader
    let when: String
}

/// The banner above a team folder's or a team site's stories (F4: Quiet Status Bar + Conditional Alert Line).
struct TeamBanner: Equatable {
    let title: String
    let sentences: [String]
    let assigned: String?
    let assigneeIds: [Int]
    let canOpenSettings: Bool
    /// Team name shown in the compact F4 status bar.
    var teamName: String = ""
    /// Effective read mode ("shared", "receipts", "personal", "mixed", "own", "shared_by_site").
    var readMode: String = "shared"
    /// The team folder whose settings the banner's Folder settings link opens.
    var folderId: Int? = nil
    /// The folder id holding the active schedule (may be an ancestor folder when inherited).
    var scheduleFolderId: Int? = nil
    /// A team folder's notifications line (TeamReading.swift notifyLine), nil until the team's rules are in.
    var notify: TeamNotifyBannerLine? = nil
    /// Teammates reading this folder now (Step 17 presence, nil on personal folders or when nobody else is here).
    var presenceText: String? = nil
    /// Unacknowledged must-read stories in this open list (Step 17, 0 when none).
    var mustReadCount: Int = 0
    /// Coverage and schedules banner fields (Step 18 I3).
    var dutyStatus: TeamDutyStatus? = nil
    var shiftEndPromptText: String? = nil
    var handoffNote: TeamHandoffNote? = nil
    var folderTitle: String? = nil
    /// True when the open team folder/site is sorted by the team's Relevance order.
    var isRankedForTeam: Bool = false

    /// Compact read-mode label shown beside the team name in the F4 permanent status bar.
    var compactModeLabel: String {
        TeamReadStatus.compactReadModeLabel(readMode)
    }

    /// True when the F4 conditional alert strip should appear below the permanent status bar.
    var hasConditionalAlerts: Bool {
        mustReadCount > 0 ||
        dutyStatus != nil ||
        handoffNote != nil ||
        (shiftEndPromptText?.isEmpty == false) ||
        (presenceText?.isEmpty == false) ||
        isRankedForTeam
    }

    /// True when the F4 conditional alert strip carries an urgent state (unacked must-read, schedule gap,
    /// or shift-end prompt) and should render with the subtle warm tint.
    var hasUrgentAlert: Bool {
        mustReadCount > 0 ||
        dutyStatus?.fallback == true ||
        (dutyStatus != nil && dutyStatus!.onDuty.isEmpty) ||
        (shiftEndPromptText?.isEmpty == false)
    }

    /// True when the viewer can hand on a rotation turn directly from the alert strip.
    var canHandOnRotation: Bool {
        guard let duty = dutyStatus, duty.isRotation else { return false }
        return duty.viewerOnDuty || canOpenSettings
    }
}

/// How a team folder's river is read by the viewer (river_reading).
struct TeamRiverReading: Equatable {
    var mode: String
    var shared: Int
    var people: Int?
}

/// The small mark after a team folder's name in the feed list, for a folder that isn't shared.
struct TeamModeMark: Equatable {
    let isReceipts: Bool
    let detail: String
}

/// What a bulk mark as read asks first.
struct TeamMarkQuestion: Equatable {
    let teammates: Int
    let isMixed: Bool
    let text: String
}

/// What was marked, for the notice after it.
struct TeamMarkContext: Equatable {
    enum Scope: Equatable { case all, some, everything }
    var scope: Scope
    var title: String?
    var reach: Int
}

/// The notice after a bulk mark that reached teammates.
struct TeamMarkNotice: Equatable {
    let undoId: Int
    let text: String
    let later: String
}

/// What the notice says after Undo was pressed.
struct TeamUndoResult: Equatable {
    let ok: Bool
    let retry: Bool
    let text: String
}

/// A team:read or team:unread message (apps/team/reads.py reader_message).
struct TeamReaderMessage: Equatable {
    let isRead: Bool
    let userId: Int
    let time: Int
    let storyHashes: [String]
}

/// What the server's unread stories of one site say, for an open list following a bulk change (unread_answer).
struct TeamUnreadAnswer: Equatable {
    let unread: Set<String>
    let isFull: Bool
    let edge: Int?
    let oldestFirst: Bool
}

enum TeamReadStatus {
    /// A bulk read of team sites can be undone for this many days (apps/team/models.py TeamReadUndo).
    static let undoDays = 7
    /// How far apart the messages of one single read can be heard, how long a story this device changed keeps what it
    /// did, and how many of a site's unread stories the server lists at most (apps/reader/models.py story_hashes).
    static let storyMessageWindow: TimeInterval = 3
    static let localChangeWindow: TimeInterval = 10
    static let unreadHashesPerSite = 500

    // MARK: - Values from JSON

    static func intValue(_ value: Any?) -> Int? {
        if let number = value as? NSNumber { return number.intValue }
        if let string = value as? String { return Int(string) }
        return nil
    }

    static func feedKey(_ value: Any?) -> String? {
        if let number = value as? NSNumber { return number.stringValue }
        if let string = value as? String, !string.isEmpty { return string }
        return nil
    }

    // MARK: - Words

    static var language: String { NBLocalization.resolvedLanguage }

    /// Names joined the way the interface language joins a list ("maya and devon").
    static func listNames(_ names: [String]) -> String {
        let formatter = ListFormatter()
        formatter.locale = Locale(identifier: language)
        return formatter.string(from: names) ?? names.joined(separator: ", ")
    }

    /// A plural message from Localizable.stringsdict, formatted with the interface language's plural rules. The first
    /// argument is the count that picks the form.
    static func plural(_ format: String, _ arguments: [CVarArg]) -> String {
        String(format: format, locale: Locale(identifier: language), arguments: arguments)
    }

    static func countText(_ count: Int) -> String {
        NBLocalization.formattedCount(count)
    }

    // MARK: - Who read a story

    static func member(_ members: [TeamMember], _ userId: Int) -> TeamMember? {
        members.first { $0.userId == userId }
    }

    /// The people who read a story, first reader first, each named as the app names them: "you" for the viewer, their
    /// username as it is, the username the story list gives for someone who has left (team_former_readers), or "a
    /// former teammate".
    static func readers(_ teamReads: Any?, members: [TeamMember], viewerId: Int?,
                        formerNames: [String: String] = [:]) -> [TeamReader] {
        guard let reads = teamReads as? [Any] else { return [] }
        var list: [TeamReader] = []
        for (index, read) in reads.enumerated() {
            guard let pair = read as? [Any], pair.count >= 2, let userId = intValue(pair[0]) else { continue }
            let time = intValue(pair[1]) ?? 0
            let found = member(members, userId)
            let formerName = found == nil ? formerNames[String(userId)] : nil
            let isViewer = viewerId == userId
            let name: String
            if isViewer {
                name = NBLocalization.text("you")
            } else if let found {
                name = found.username
            } else if let formerName {
                name = formerName
            } else {
                name = NBLocalization.text("a former teammate")
            }
            list.append(TeamReader(userId: userId, time: time, index: index, name: name, member: found,
                                   isViewer: isViewer, isFormer: found == nil && !isViewer,
                                   isNamed: found != nil || formerName != nil || isViewer))
        }
        return list.sorted { ($0.time, $0.index) < ($1.time, $1.index) }
    }

    /// A story row's pill, or nil when there is nothing to say: no team_reads (not a team story here), nobody has read
    /// it, or a personal site. One reader is named; several show the first reader and how many more. A read receipts
    /// site counts its readers among the people who get it instead.
    static func pill(_ teamReads: Any?, members: [TeamMember], viewerId: Int?, formerNames: [String: String] = [:],
                     mode: String?, receivers: [Int]?) -> TeamReadPill? {
        if mode == "personal" { return nil }
        if mode == "receipts" { return receiptsPill(teamReads, members: members, viewerId: viewerId, receivers: receivers) }
        let list = readers(teamReads, members: members, viewerId: viewerId, formerNames: formerNames)
        guard let first = list.first else { return nil }
        let others = list.count - 1
        let text = others > 0 ?
            plural(NBLocalization.text("Read by %2$@ and %1$@ others"), [NSNumber(value: others), first.name]) :
            String(format: NBLocalization.text("Read by %@"), first.name)

        var named = list.filter(\.isNamed).map(\.name)
        let former = list.count - named.count
        if former > 1 || (former == 1 && !named.isEmpty) {
            named.append(plural(NBLocalization.text("%@ former teammates"), [NSNumber(value: former)]))
        } else if former == 1 {
            named.append(NBLocalization.text("a former teammate"))
        }
        return TeamReadPill(text: text, detail: String(format: NBLocalization.text("Read by %@"), listNames(named)),
                            readers: list, isReceipts: false)
    }

    /// The readers of a read receipts story who get its site now (team_site_receivers). A reader who no longer gets
    /// the site is neither counted nor named.
    static func receiptReaders(_ teamReads: Any?, members: [TeamMember], viewerId: Int?, receivers: [Int]?) -> [TeamReader] {
        guard let receivers else { return [] }
        let getting = Set(receivers)
        return readers(teamReads, members: members, viewerId: viewerId).filter { getting.contains($0.userId) }
    }

    /// "3 of 5 read", the viewer counted like anyone, or nil while nobody who gets the site has read it.
    static func receiptsPill(_ teamReads: Any?, members: [TeamMember], viewerId: Int?, receivers: [Int]?) -> TeamReadPill? {
        let list = receiptReaders(teamReads, members: members, viewerId: viewerId, receivers: receivers)
        guard !list.isEmpty, let receivers else { return nil }
        return TeamReadPill(text: plural(NBLocalization.text("%2$@ of %1$@ read"), [NSNumber(value: receivers.count), countText(list.count)]),
                            detail: String(format: NBLocalization.text("Read by %@"), listNames(list.map(\.name))),
                            readers: list, isReceipts: true)
    }

    /// How long ago, with "just now" for the first minute.
    static func relativeTime(_ secondsAgo: Int) -> String {
        let seconds = max(0, secondsAgo)
        if seconds < 60 { return NBLocalization.text("just now") }
        if seconds < 60 * 60 {
            return plural(NBLocalization.text("%@ minutes ago"), [NSNumber(value: seconds / 60)])
        }
        if seconds < 24 * 60 * 60 {
            return plural(NBLocalization.text("%@ hours ago"), [NSNumber(value: seconds / 3600)])
        }
        return plural(NBLocalization.text("%@ days ago"), [NSNumber(value: seconds / 86400)])
    }

    /// The open story's "Read by" line: every reader, first reader first, with when they read it. In a read receipts
    /// site the readers who get the site, as its pill counts them; in a personal site, nobody.
    static func readByLine(_ teamReads: Any?, members: [TeamMember], viewerId: Int?, now: Int,
                           formerNames: [String: String] = [:], mode: String?, receivers: [Int]?) -> [TeamReadByEntry] {
        if mode == "personal" { return [] }
        let list = mode == "receipts" ?
            receiptReaders(teamReads, members: members, viewerId: viewerId, receivers: receivers) :
            readers(teamReads, members: members, viewerId: viewerId, formerNames: formerNames)
        return list.map { TeamReadByEntry(reader: $0, when: relativeTime(now - $0.time)) }
    }

    /// A story's team_reads with one more reader, or nil to leave it: a story without team_reads is no team story
    /// here, and a reader already listed keeps their first read, as the server keeps it.
    static func withReader(_ teamReads: Any?, userId: Int, time: Int) -> [[Int]]? {
        guard let reads = teamReads as? [Any] else { return nil }
        var pairs: [[Int]] = []
        for read in reads {
            guard let pair = read as? [Any], pair.count >= 2, let reader = intValue(pair[0]) else { continue }
            if reader == userId { return nil }
            pairs.append([reader, intValue(pair[1]) ?? 0])
        }
        return pairs + [[userId, time]]
    }

    /// "team:read:<user id>:<unix time>:<story hash>[,<story hash>...]", or team:unread the same way. A story hash
    /// holds a colon, so the hashes are everything after the time.
    static func readerMessage(_ message: String) -> TeamReaderMessage? {
        let isRead: Bool
        let rest: Substring
        if message.hasPrefix("team:read:") {
            isRead = true
            rest = message.dropFirst("team:read:".count)
        } else if message.hasPrefix("team:unread:") {
            isRead = false
            rest = message.dropFirst("team:unread:".count)
        } else {
            return nil
        }
        let parts = rest.split(separator: ":", maxSplits: 2, omittingEmptySubsequences: false)
        guard parts.count == 3, let userId = Int(parts[0]), let time = Int(parts[1]), !parts[2].isEmpty else { return nil }
        let hashes = parts[2].split(separator: ",").map(String.init).filter { !$0.isEmpty }
        guard !hashes.isEmpty else { return nil }
        return TeamReaderMessage(isRead: isRead, userId: userId, time: time, storyHashes: hashes)
    }

    // MARK: - The banner

    /// How many people a team folder goes to: its audience, everyone on the team when it goes to everyone.
    static func audienceCount(_ entry: TeamFolderEntry?, members: [TeamMember]) -> Int {
        guard let entry else { return 0 }
        return entry.audience?.count ?? members.count
    }

    /// The sentence that says how reading is shared. Shared: for the people sharing the read state. Read receipts and
    /// personal: each keeps their own, and only training, saved stories and settings are the team's. "mixed" counts
    /// the shared sites of a river whose sites are read in different ways.
    static func readSentence(mode: String, people: Int, shared: Int) -> String? {
        let alone = people <= 1
        switch mode {
        case "mixed":
            if shared <= 0 {
                return NBLocalization.text("Training, saved stories and settings here are the team's. Reads are shared in some of its folders, and you each keep your own in others.")
            }
            return plural(NBLocalization.text("Training, saved stories and settings here are the team's. Reads of %@ sites here are shared with the team, and you each keep your own read status for the rest."),
                          [NSNumber(value: shared)])
        case "own":
            return alone ?
                NBLocalization.text("Training, saved stories and settings here are the team's. You keep your own read status here.") :
                NBLocalization.text("Training, saved stories and settings here are the team's. You each keep your own read status here.")
        case "receipts":
            return alone ?
                NBLocalization.text("Training, saved stories and settings here are the team's. You keep your own read status here, and anyone who gets it later sees who has read each story.") :
                NBLocalization.text("Training, saved stories and settings here are the team's. You each keep your own read status here, and see who has read each story.")
        case "personal":
            return alone ?
                NBLocalization.text("Training, saved stories and settings here are the team's. You keep your own read status here, and nobody sees what you read.") :
                NBLocalization.text("Training, saved stories and settings here are the team's. You each keep your own read status here, and nobody sees what you read.")
        case "shared_by_site":
            return NBLocalization.text("Reads, training and saved stories here are the team's, so a story read here is read for every teammate its site is shared with.")
        case "shared":
            if people <= 1 {
                return NBLocalization.text("Reads, training and saved stories here are the team's. You're the only one reading here for now, and a teammate who gets it later sees what you've read.")
            }
            if people == 2 {
                return NBLocalization.text("Reads, training and saved stories here are the team's, so a story either of you reads is read for both of you.")
            }
            return plural(NBLocalization.text("Reads, training and saved stories here are the team's, so a story read by any of you is read for all %@ of you."),
                          [NSNumber(value: people)])
        default:
            return nil
        }
    }

    /// Compact label for the F4 Quiet Status Bar read-mode indicator.
    static func compactReadModeLabel(_ mode: String) -> String {
        switch mode {
        case "receipts": return NBLocalization.text("Read receipts", context: "read mode")
        case "personal": return NBLocalization.text("Personal", context: "read mode")
        case "mixed", "own": return NBLocalization.text("Mixed")
        default: return NBLocalization.text("Shared", context: "read mode")
        }
    }

    /// The banner at the top of a team folder's or a team site's stories, or nil when there is none to show.
    /// isSite: a site's banner, whose entry is the team folder it is in. people: for a site, everyone it is counted
    /// for; for a folder, nil counts its audience. A site directly in the top level folder names only the team.
    static func banner(isSite: Bool, entry: TeamFolderEntry?, mode: String?, people: Int?, shared: Int = 0,
                       teamName: String, members: [TeamMember], viewerId: Int?, canEdit: Bool) -> TeamBanner? {
        guard let entry else { return nil }
        let effectiveMode = mode ?? entry.readMode
        let counted = isSite || people != nil
        let count = counted ? (people ?? 0) : audienceCount(entry, members: members)
        guard let sentence = readSentence(mode: effectiveMode, people: count, shared: shared) else { return nil }

        let title: String
        if isSite {
            title = entry.isRoot ?
                String(format: NBLocalization.text("Team site of %@."), teamName) :
                String(format: NBLocalization.text("Team site of %1$@, in %2$@."), teamName, entry.title)
        } else {
            title = entry.isRoot ?
                String(format: NBLocalization.text("The team folders of %@."), teamName) :
                String(format: NBLocalization.text("Team folder of %@."), teamName)
        }

        let names: [String] = entry.assignees.compactMap { userId in
            if userId == viewerId { return NBLocalization.text("you") }
            return member(members, userId)?.username
        }
        return TeamBanner(title: title, sentences: [sentence],
                          assigned: names.isEmpty ? nil : String(format: NBLocalization.text("Assigned to %@."), listNames(names)),
                          assigneeIds: entry.assignees, canOpenSettings: canEdit && entry.id != nil,
                          teamName: teamName, readMode: effectiveMode,
                          folderId: entry.id, scheduleFolderId: entry.scheduleFolderId ?? entry.id)
    }

    /// How a team folder's folders are read, by its own mode and those of the folders inside it: that mode when they
    /// agree, "mixed" when some share their reads and some don't, "own" when none does but they differ.
    static func folderMode(_ entry: TeamFolderEntry, folders: [TeamFolderEntry]) -> String {
        var modes: Set<String> = [entry.readMode]
        for other in folders where other.path.count >= entry.path.count &&
            Array(other.path.prefix(entry.path.count)) == entry.path {
            modes.insert(other.readMode)
        }
        if modes.count == 1, let only = modes.first { return only }
        return modes.contains("shared") ? "mixed" : "own"
    }

    /// How a team folder's river is read by the viewer, by the modes its sites are read in for them (team_sites). A
    /// site that isn't in team_sites sits only in personal folders for them. So the river is never said to be more
    /// private than its least private site. A number of people is said only when every site is read with the same
    /// teammates.
    static func riverReading(_ entry: TeamFolderEntry, folders: [TeamFolderEntry], feedIds: [String],
                             teamSites: [String: String], siteReaders: [String: [Int]]) -> TeamRiverReading {
        var counts = ["shared": 0, "receipts": 0, "personal": 0]
        var seen = Set<String>()
        var sites: [String] = []
        for feedId in feedIds where seen.insert(feedId).inserted {
            let mode = teamSites[feedId]
            counts[mode == "shared" || mode == "receipts" ? mode! : "personal", default: 0] += 1
            sites.append(feedId)
        }
        let found = counts.filter { $0.value > 0 }.map(\.key)
        guard !found.isEmpty else { return TeamRiverReading(mode: folderMode(entry, folders: folders), shared: 0) }
        let shared = counts["shared"] ?? 0
        var reading = TeamRiverReading(mode: found.count == 1 ? found[0] : (shared > 0 ? "mixed" : "own"), shared: shared)
        if reading.mode == "shared" {
            let readers = sites.map { (siteReaders[$0] ?? []).sorted() }
            if readers.allSatisfy({ $0 == readers[0] }) {
                if !readers[0].isEmpty { reading.people = readers[0].count }
            } else {
                reading.mode = "shared_by_site"
            }
        }
        return reading
    }

    /// How many of a team folder's own sites the viewer reads in a more shared mode than the folder's, because another
    /// folder they get holds them too.
    static func moreSharedCount(mode: String, feedIds: [String], teamSites: [String: String]) -> Int {
        let rank = ["personal": 0, "receipts": 1, "shared": 2]
        var seen = Set<String>()
        return feedIds.filter { feedId in
            guard seen.insert(feedId).inserted, let siteMode = teamSites[feedId] else { return false }
            return (rank[siteMode] ?? 0) > (rank[mode] ?? 2)
        }.count
    }

    /// The mark after a team folder's name for a folder that isn't shared, with the words VoiceOver reads for it.
    static func modeMark(mode: String, moreShared: Int) -> TeamModeMark? {
        switch mode {
        case "receipts":
            return TeamModeMark(isReceipts: true, detail: moreShared > 0 ?
                plural(NBLocalization.text("Read receipts. You each keep your own read status and see who has read each story, except on %@ sites that are also in shared folders."), [NSNumber(value: moreShared)]) :
                NBLocalization.text("Read receipts. You each keep your own read status and see who has read each story."))
        case "personal":
            return TeamModeMark(isReceipts: false, detail: moreShared > 0 ?
                plural(NBLocalization.text("Personal read status. You each keep your own read status and nobody sees what you read, except on %@ sites that are also in shared or read receipts folders."), [NSNumber(value: moreShared)]) :
                NBLocalization.text("Personal read status. You each keep your own read status and nobody sees what you read."))
        default:
            return nil
        }
    }

    // MARK: - Marking

    /// How many teammates a bulk mark as read of these sites reaches: everyone who reads any of them with the team
    /// (team_site_readers), counted once across the sites, never the viewer.
    static func markReach(feedIds: [String], siteReaders: [String: [Int]], viewerId: Int?) -> Int {
        var seen = Set<Int>()
        for feedId in feedIds {
            for userId in siteReaders[feedId] ?? [] where userId != viewerId {
                seen.insert(userId)
            }
        }
        return seen.count
    }

    /// What a bulk mark as read asks first, or nil when it asks nothing new: no team site among these sites, or
    /// nobody but the viewer reads them. title names the site or folder when all of it is marked; a mark of some of
    /// its stories (by days, newer or older) says "these stories". undo is false for a mark that keeps no undo
    /// record, the chosen stories one by one (/reader/mark_feed_stories_as_read), whose question promises none.
    static func markQuestion(feedIds: [String], siteReaders: [String: [Int]], viewerId: Int?, title: String?,
                             undo: Bool = true) -> TeamMarkQuestion? {
        let teammates = markReach(feedIds: feedIds, siteReaders: siteReaders, viewerId: viewerId)
        guard teammates > 0 else { return nil }
        let mixed = feedIds.contains { siteReaders[$0] == nil }
        let count = NSNumber(value: teammates)
        let days = countText(undoDays)
        let text: String
        if !undo {
            text = mixed ?
                plural(NBLocalization.text("Mark these stories read? Team sites among them are read for the %@ teammates who read them too."), [count]) :
                plural(NBLocalization.text("Mark these stories read for you and the %@ teammates who read them?"), [count])
        } else if let title, !title.isEmpty {
            text = mixed ?
                plural(NBLocalization.text("Mark %2$@ read? Team sites in it are read for the %1$@ teammates who read them too, and you can undo that for %3$@ days."), [count, title, days]) :
                plural(NBLocalization.text("Mark %2$@ read for you and the %1$@ teammates who read it? You can undo it for %3$@ days."), [count, title, days])
        } else {
            text = mixed ?
                plural(NBLocalization.text("Mark these stories read? Team sites among them are read for the %1$@ teammates who read them too, and you can undo that for %2$@ days."), [count, days]) :
                plural(NBLocalization.text("Mark these stories read for you and the %1$@ teammates who read them? You can undo it for %2$@ days."), [count, days])
        }
        return TeamMarkQuestion(teammates: teammates, isMixed: mixed, text: text)
    }

    /// Where Undo is once the notice has gone: the team's Activity tab, where anyone on the team can undo any
    /// teammate's bulk mark for 7 days (apps/team/views.py activity).
    static func laterText() -> String {
        String(format: NBLocalization.text("Anyone on the team can undo it from the team's Activity tab for %@ days."), countText(undoDays))
    }

    /// The notice after a bulk mark, or nil for none: an answer without team_undo_id changed no team site, and one that
    /// reached no other teammate asked nothing, so it says nothing either.
    static func markNotice(_ response: [String: Any]?, context: TeamMarkContext) -> TeamMarkNotice? {
        guard let response, (intValue(response["code"]) ?? 1) >= 0,
              let undoId = intValue(response["team_undo_id"]), undoId > 0 else { return nil }
        let teammates = intValue(response["teammates"]) ?? 0
        guard teammates > 0 else { return nil }
        let count = NSNumber(value: teammates)
        let title = context.title ?? ""
        let text: String
        switch context.scope {
        case .everything:
            text = plural(NBLocalization.text("Marked everything read for you and %@ teammates"), [count])
        case .some:
            text = plural(NBLocalization.text("Marked stories in %2$@ read for you and %1$@ teammates"), [count, title])
        case .all:
            text = plural(NBLocalization.text("Marked %2$@ read for you and %1$@ teammates"), [count, title])
        }
        return TeamMarkNotice(undoId: undoId, text: text, later: laterText())
    }

    /// What the notice says after Undo (POST /team/undo_mark_read). A refusal shows the server's own message; an
    /// answer that never came offers Undo again. kind is "unread_days" for a mark unread, which comes back read.
    static func undoResult(_ response: [String: Any]?, kind: String? = nil) -> TeamUndoResult {
        guard let response, let code = intValue(response["code"]) else {
            return TeamUndoResult(ok: false, retry: true,
                                  text: NBLocalization.text("That didn't go through. Check your connection and try again."))
        }
        if code < 0 {
            let message = response["message"] as? String
            return TeamUndoResult(ok: false, retry: false,
                                  text: (message?.isEmpty == false ? message : nil) ?? NBLocalization.text("That couldn't be undone."))
        }
        let restored = (response["restored_feed_ids"] as? [Any])?.count ?? 0
        let unchanged = (response["unchanged_feed_ids"] as? [Any])?.count ?? 0
        if restored == 0 && unchanged > 0 {
            return TeamUndoResult(ok: true, retry: false, text: NBLocalization.text("Nothing was undone: someone read those sites again since."))
        }
        if unchanged > 0 {
            return TeamUndoResult(ok: true, retry: false,
                                  text: plural(NBLocalization.text("Undone, except on %@ sites someone read again since."), [NSNumber(value: unchanged)]))
        }
        return TeamUndoResult(ok: true, retry: false, text: kind == "unread_days" ?
                                NBLocalization.text("Undone. Those stories are read again for everyone.") :
                                NBLocalization.text("Undone. Those stories are unread again for everyone."))
    }

    // MARK: - Following a teammate's bulk change

    /// The team sites of the open list that a feed:, refresh: or reload: message changed as a whole (nil feedIds: every
    /// open site). Sites of one's own are never followed, so an account on no team asks nothing new.
    static func bulkChangeSites(_ feedIds: [String]?, openFeedIds: [String], teamSites: [String: String]) -> [String] {
        let open = Set(openFeedIds)
        var seen = Set<String>()
        return (feedIds ?? openFeedIds).filter { feedId in
            guard open.contains(feedId), teamSites[feedId] != nil else { return false }
            return seen.insert(feedId).inserted
        }
    }

    /// What /reader/unread_story_hashes with include_timestamps says of one site: [[story_hash, timestamp], ...]. A
    /// full list holds only the stories up to its last one, its edge, so it says nothing about stories beyond it.
    static func unreadAnswer(_ storyHashes: [Any], oldestFirst: Bool) -> TeamUnreadAnswer {
        var unread = Set<String>()
        var edge: Int?
        for entry in storyHashes {
            if let pair = entry as? [Any], let hash = pair.first as? String {
                unread.insert(hash)
                if pair.count > 1, let time = intValue(pair[1]) {
                    if let current = edge {
                        edge = oldestFirst ? max(current, time) : min(current, time)
                    } else {
                        edge = time
                    }
                }
            } else if let hash = entry as? String {
                unread.insert(hash)
            }
        }
        return TeamUnreadAnswer(unread: unread, isFull: storyHashes.count >= unreadHashesPerSite, edge: edge, oldestFirst: oldestFirst)
    }

    /// The read state a loaded story of a followed site takes from its site's answer (true read, false unread), or nil
    /// to leave it: as it is already, beyond what a full answer covers, or changed on this device a moment ago.
    static func followedReadStatus(storyHash: String, timestamp: Int, isRead: Bool, changedLocallyAt: Date?,
                                   answer: TeamUnreadAnswer, now: Date) -> Bool? {
        if let changedLocallyAt, now.timeIntervalSince(changedLocallyAt) < localChangeWindow { return nil }
        var read = false
        if !answer.unread.contains(storyHash) {
            let inside = answer.edge.map { answer.oldestFirst ? timestamp < $0 : timestamp > $0 } ?? false
            if answer.isFull && !inside { return nil }
            read = true
        }
        return read == isRead ? nil : read
    }
}

/// TeamReadStatus.swift: an open list following teammates' whole-site changes (RealtimeUpdates.swift
/// followTeamBulkChange). Each request for a site's unread stories supersedes the ones before it for that site, so an
/// answer that comes back after a newer one is let go; a story whose own message (story:read, story:unread) set its
/// state after a request went out keeps that state; and a site an answer leaves out is asked about again rather than
/// taken as having nothing unread.
struct TeamBulkFollow {
    private var lastToken = 0
    private var newest: [String: Int] = [:]
    private var storyMessages: [String: Date] = [:]

    /// A request for these sites goes out. Returns its token.
    mutating func begin(_ sites: [String]) -> Int {
        lastToken += 1
        for site in sites { newest[site] = lastToken }
        return lastToken
    }

    /// The sites of a request whose answer is still the newest asked for them.
    func current(_ sites: [String], token: Int) -> [String] {
        sites.filter { newest[$0] == token }
    }

    /// A story's own read or unread message, heard at this time. Messages older than a minute are let go.
    mutating func heardStory(_ storyHash: String, at now: Date) {
        storyMessages = storyMessages.filter { now.timeIntervalSince($0.value) < 60 }
        storyMessages[storyHash] = now
    }

    /// Whether a story's own message set its state after a request went out.
    func storyChanged(_ storyHash: String, since start: Date) -> Bool {
        storyMessages[storyHash].map { $0 >= start } ?? false
    }

    /// An answer's sites: the ones it lists, with their stories, and the ones it leaves out. The server leaves out a
    /// site it counts no unread stories for when other sites are asked with it, even one whose unread stories
    /// training hides, and lists every site asked when it would leave them all out.
    static func split(sites: [String], byFeed: [String: Any]) -> (answered: [String: [Any]], missing: [String]) {
        var answered: [String: [Any]] = [:]
        var missing: [String] = []
        for site in sites {
            if let stories = byFeed[site] as? [Any] {
                answered[site] = stories
            } else {
                missing.append(site)
            }
        }
        return (answered, missing)
    }

    /// Applies a whole-site change's stories as one batch and redraws once: apply sets one story's state and says
    /// whether it changed a story on screen.
    static func applyBatch(_ changes: [(storyHash: String, read: Bool)], apply: (String, Bool) -> Bool, redraw: () -> Void) {
        var changed = false
        for change in changes where apply(change.storyHash, change.read) {
            changed = true
        }
        if changed { redraw() }
    }
}

/// Tells a single read's feed:<id> from a whole-site change. A single read or unread of a team site sends story:read
/// or story:unread for each story and feed:<id> for the site, from one request: the story messages first and then
/// feed: for a read, feed: first for an unread. A bulk mark, or its Undo, sends feed:, refresh: or reload:feeds and no
/// story message (apps/team/reads.py publish_sites_changed). So a site's feed: is a single read's own only when the
/// site's last message was a story message still waiting for its feed:, and a story:unread heard just after a feed:
/// belongs to that feed:'s request. The rules are the web's (common/team_read_status.js heard_story_message and
/// feed_message_is_single_read).
struct TeamSiteMessages {
    private enum Kind { case story, feed, pair }
    private var last: [String: (kind: Kind, at: Date)] = [:]

    /// A story:read or story:unread of one of the site's stories.
    mutating func heardStory(feedId: String, unread: Bool, now: Date) {
        let previous = last[feedId]
        let joinsFeed = unread && previous.map { $0.kind != .story && now.timeIntervalSince($0.at) < TeamReadStatus.storyMessageWindow } == true
        last[feedId] = (joinsFeed ? .pair : .story, now)
    }

    /// Whether a site's feed: belongs to a single read already followed story by story, rather than a change to the
    /// whole site. Each story message pairs with one feed: at most.
    mutating func feedIsSingleRead(feedId: String, now: Date) -> Bool {
        let previous = last[feedId]
        let single = previous.map { $0.kind == .story && now.timeIntervalSince($0.at) < TeamReadStatus.storyMessageWindow } == true
        last[feedId] = (single ? .pair : .feed, now)
        return single
    }
}
