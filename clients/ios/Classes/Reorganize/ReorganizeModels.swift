//
//  ReorganizeModels.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// ReorganizeModels.swift reads the JSON that apps/reorganize/views.py answers with into plain values.
/// The server works out every decision rule and every count; these types only hold what it said, so a
/// field it leaves out reads as empty rather than failing the whole screen.
struct ReorganizeFields {
    let raw: [String: Any]

    init(_ raw: Any?) {
        self.raw = raw as? [String: Any] ?? [:]
    }

    var isEmpty: Bool { raw.isEmpty }

    func has(_ key: String) -> Bool {
        guard let value = raw[key] else { return false }
        return !(value is NSNull)
    }

    /// A string, or a number written as one, since feed ids arrive as either.
    func string(_ key: String) -> String? {
        switch raw[key] {
        case let value as String: return value
        case let value as NSNumber: return value.stringValue
        default: return nil
        }
    }

    func text(_ key: String) -> String { string(key) ?? "" }

    func int(_ key: String) -> Int? {
        switch raw[key] {
        case let value as NSNumber: return value.intValue
        case let value as String: return Int(value)
        default: return nil
        }
    }

    func count(_ key: String) -> Int { int(key) ?? 0 }

    func bool(_ key: String) -> Bool {
        switch raw[key] {
        case let value as NSNumber: return value.boolValue
        case let value as String: return value == "true" || value == "1"
        default: return false
        }
    }

    /// true, false, or nil for null, as an add's "approved" is.
    func optionalBool(_ key: String) -> Bool? {
        guard let value = raw[key] as? NSNumber else { return nil }
        return value.boolValue
    }

    func object(_ key: String) -> ReorganizeFields? {
        guard let value = raw[key] as? [String: Any] else { return nil }
        return ReorganizeFields(value)
    }

    func objects(_ key: String) -> [ReorganizeFields] {
        (raw[key] as? [Any] ?? []).compactMap { ($0 as? [String: Any]).map(ReorganizeFields.init) }
    }

    func strings(_ key: String) -> [String] {
        (raw[key] as? [Any] ?? []).compactMap { value in
            switch value {
            case let value as String: return value
            case let value as NSNumber: return value.stringValue
            default: return nil
            }
        }
    }

    /// Names that may be null, as a preview site's "off" list, where null is the top level.
    func optionalStrings(_ key: String) -> [String?]? {
        guard let values = raw[key] as? [Any] else { return nil }
        return values.map { $0 as? String }
    }

    func counts(_ key: String) -> [String: Int] {
        guard let values = raw[key] as? [String: Any] else { return [:] }
        return values.compactMapValues { ($0 as? NSNumber)?.intValue }
    }

    func paths(_ key: String) -> [[String]] {
        (raw[key] as? [Any] ?? []).compactMap { path in
            (path as? [Any])?.compactMap { $0 as? String }
        }
    }
}

// MARK: - Status

/// limits in apps/reorganize/usage.py: whether applying is allowed and how many proposals are left.
struct ReorganizeLimits: Equatable {
    var canApply: Bool
    var period: String
    var limit: Int
    var remaining: Int
    var nextDate: String?
    var running: Bool
    var sitesLeft: Int?
    /// The reader's active team, whatever their role, or nil on no team (ReorganizeTeam.swift).
    var teamName: String?

    init(_ fields: ReorganizeFields) {
        canApply = fields.bool("can_apply")
        period = fields.string("period") ?? "month"
        limit = fields.count("limit")
        remaining = fields.count("remaining")
        nextDate = fields.string("next_date")
        running = fields.bool("running")
        sitesLeft = fields.int("sites_left")
        teamName = fields.string("team_name").flatMap { $0.isEmpty ? nil : $0 }
    }
}

/// The reader's folder locks. The dialog only sets "skip" locks, so a "keep" lock saved by an earlier
/// version reads as locked and is saved back as "skip" (read_locks in apps/reorganize/review.py).
struct ReorganizeLocks: Equatable {
    var skip: [[String]]

    init(skip: [[String]] = []) {
        self.skip = skip
    }

    func isOwnLock(_ path: [String]) -> Bool {
        skip.contains(path)
    }

    /// The locks with the folder at `path` locked or unlocked. Locking a folder also drops the locks
    /// inside it, since its own lock now covers them (lock_paths_with in reader_organizer_ai.js).
    func with(_ path: [String], locked: Bool) -> ReorganizeLocks {
        var kept = skip.filter { lockedPath in
            if locked {
                let isInside = lockedPath.count >= path.count && Array(lockedPath.prefix(path.count)) == path
                return !isInside
            }
            return lockedPath != path
        }
        if locked { kept.append(path) }
        return ReorganizeLocks(skip: kept)
    }
}

struct ReorganizeSetupFolder: Identifiable, Equatable {
    var path: [String]
    var name: String
    var depth: Int
    var sites: Int
    /// "own", "inherited" or nil.
    var lock: String?

    var id: String { path.joined(separator: "\u{1F}") }

    init(_ fields: ReorganizeFields) {
        path = fields.strings("path")
        name = fields.string("name") ?? path.last ?? ""
        depth = fields.count("depth")
        sites = fields.count("sites")
        lock = fields.string("lock")
    }
}

/// setup in the status and locks answers: the folder list with locks, and how many sites a proposal sends.
struct ReorganizeSetup: Equatable {
    var folders: [ReorganizeSetupFolder]
    var sitesSent: Int
    var totalSites: Int
    /// For someone on a team, the team's top level folder, drawn first and locked, which no row, lock or count
    /// here holds (ReorganizeTeam.swift). Nil on no team, and in an answer that has no `team_folder`.
    var teamFolder: ReorganizeTeamFolder?

    init(_ fields: ReorganizeFields) {
        folders = fields.objects("folders").map(ReorganizeSetupFolder.init)
        sitesSent = fields.count("sites_sent")
        totalSites = fields.count("total_sites")
        teamFolder = fields.object("team_folder").map(ReorganizeTeamFolder.init)
    }

    /// The paths of the folders locked on their own, which are what a lock save sends as `skip`.
    var ownLockPaths: [[String]] {
        folders.filter { $0.lock == "own" }.map(\.path)
    }

    /// A lock save's setup, which has no team folder, since that request reads no seat and a lock never changes the
    /// team's folder (save_locks in apps/reorganize/views.py): the band `shown` keeps stays.
    func keepingTeamFolder(of shown: ReorganizeSetup?) -> ReorganizeSetup {
        var setup = self
        if setup.teamFolder == nil { setup.teamFolder = shown?.teamFolder }
        return setup
    }
}

struct ReorganizeProgress: Equatable {
    var step: String?
    var done: Int
    var total: Int

    init(step: String?, done: Int, total: Int) {
        self.step = step
        self.done = done
        self.total = total
    }

    init(_ fields: ReorganizeFields) {
        step = fields.string("step")
        done = fields.count("done")
        total = fields.count("total")
    }
}

struct ReorganizeProgressStep: Equatable, Identifiable {
    var step: String
    var count: Int?
    /// "done", "current" or "pending".
    var state: String

    var id: String { step }

    init(_ fields: ReorganizeFields) {
        step = fields.text("step")
        count = fields.int("count")
        state = fields.string("state") ?? "pending"
    }
}

struct ReorganizeFailedRevision: Equatable {
    var id: String
    var error: String?
    var request: String
    var finishedDate: String?

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        error = fields.string("error")
        request = fields.text("request")
        finishedDate = fields.string("finished_date")
    }
}

/// A site the proposal suggests that the reader doesn't follow yet (suggested_feeds in views.py).
struct ReorganizeSuggestedFeed: Equatable {
    var id: String
    var title: String
    var link: String
    var address: String
    var tagline: String
    var subscribers: Int
    var storiesPerMonth: Int
    var faviconURL: String?
    var faviconColor: String?

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        title = fields.text("feed_title")
        link = fields.text("feed_link")
        address = fields.text("address")
        tagline = fields.text("tagline")
        subscribers = fields.count("num_subscribers")
        storiesPerMonth = fields.count("average_stories_per_month")
        faviconURL = fields.string("favicon_url")
        faviconColor = fields.string("favicon_color")
    }
}

struct ReorganizeSkippedItem: Equatable, Identifiable {
    var id: String
    /// move, create, rename, nest, merge, remove, unsubscribe, mute, add or other.
    var what: String
    /// Names the sentence needs. A missing or null folder is the top level and "" a folder the proposal
    /// doesn't know; a null site is one the reader no longer follows.
    var names: [String: String?]
    var reason: String

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        what = fields.string("what") ?? "other"
        var names: [String: String?] = [:]
        for (key, value) in fields.object("names")?.raw ?? [:] {
            names[key] = value as? String
        }
        self.names = names
        reason = fields.text("reason")
    }
}

/// applied on a summary: what an apply did, counted, and what it couldn't do.
struct ReorganizeApplied: Equatable {
    var lines: [String: Int]
    var skippedAdds: [String: Int]
    var skipped: [ReorganizeSkippedItem]

    init(_ fields: ReorganizeFields) {
        lines = fields.counts("lines")
        skippedAdds = fields.counts("skipped_adds")
        skipped = fields.objects("skipped").map(ReorganizeSkippedItem.init)
    }
}

/// summary() in apps/reorganize/views.py: one proposal and where it stands.
struct ReorganizeSummary: Equatable {
    var id: String
    var status: String
    var level: String
    var findDead: Bool
    var findSites: Bool
    var siteAmount: String
    var maxFolderSites: Int
    var instructions: String
    var progress: ReorganizeProgress?
    var error: String?
    var createdDate: String?
    var requestId: String?
    var revises: String?
    var revisionRequest: String?
    var sites: Int?
    var canUndo: Bool
    var undoUntil: String?
    var failedRevision: ReorganizeFailedRevision?
    var suggestedFeeds: [String: ReorganizeSuggestedFeed]
    var resultMuted: Int?
    var resultUnsubscribed: Int?
    var hasResult: Bool
    var appliedDate: String?
    var review: ReorganizeReview?
    var progressSteps: [ReorganizeProgressStep]
    var applied: ReorganizeApplied?
    /// What a team's proposal adds, nil for a person's own (ReorganizeTeam.swift).
    var team: ReorganizeSummaryTeam?

    var isTeam: Bool { team != nil }

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        status = fields.text("status")
        level = fields.string("level") ?? "reorganize"
        findDead = fields.bool("find_dead")
        findSites = fields.bool("find_sites")
        siteAmount = fields.string("site_amount") ?? "some"
        maxFolderSites = fields.int("max_folder_sites") ?? ReorganizeForm.defaultFolderSize
        instructions = fields.text("instructions")
        progress = fields.object("progress").map(ReorganizeProgress.init)
        error = fields.string("error")
        createdDate = fields.string("created_date")
        requestId = fields.string("request_id")
        revises = fields.string("revises")
        revisionRequest = fields.string("revision_request")
        sites = fields.int("sites")
        canUndo = fields.bool("can_undo")
        undoUntil = fields.string("undo_until")
        failedRevision = fields.object("failed_revision").map(ReorganizeFailedRevision.init)
        var suggested: [String: ReorganizeSuggestedFeed] = [:]
        for (feedId, value) in fields.object("suggested_feeds")?.raw ?? [:] {
            suggested[feedId] = ReorganizeSuggestedFeed(ReorganizeFields(value))
        }
        suggestedFeeds = suggested
        let result = fields.object("result")
        hasResult = result != nil
        resultMuted = result?.int("muted")
        resultUnsubscribed = result?.int("unsubscribed")
        appliedDate = fields.string("applied_date")
        review = fields.object("review").map(ReorganizeReview.init)
        progressSteps = fields.objects("progress_steps").map(ReorganizeProgressStep.init)
        applied = fields.object("applied").map(ReorganizeApplied.init)
        team = ReorganizeSummaryTeam(fields)
    }
}

// MARK: - Review

struct ReorganizeFolderIcon: Equatable {
    var id: String
    var set: String
    var icon: String
    var color: String?
    /// "new", "skipped" or nil.
    var state: String?

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        set = fields.string("set") ?? "lucide"
        icon = fields.text("icon")
        color = fields.string("color")
        state = fields.string("state")
    }
}

struct ReorganizeFolder: Equatable {
    var id: String
    var key: String?
    var isNew: Bool
    /// The name after the changes; "" is the top level.
    var name: String
    var nameBefore: String?
    var parentName: String
    var place: [String]
    var before: Int
    var after: Int
    var arrivals: Int
    var added: Int
    var departures: Int
    var exists: Bool
    var fate: String?
    var lock: String?
    var ownLock: Bool
    var icon: ReorganizeFolderIcon?

    var isTopLevel: Bool { id == "[]" }

    /// The folder's original path, which a lock is kept by. Only folders that exist now have one.
    var path: [String]? {
        guard id.hasPrefix("["), let data = id.data(using: .utf8),
              let path = try? JSONSerialization.jsonObject(with: data) as? [String] else { return nil }
        return path
    }

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        key = fields.string("key")
        isNew = fields.bool("is_new")
        name = fields.text("name")
        nameBefore = fields.string("name_before")
        parentName = fields.text("parent_name")
        place = fields.strings("place")
        before = fields.count("before")
        after = fields.count("after")
        arrivals = fields.count("arrivals")
        added = fields.count("added")
        departures = fields.count("departures")
        exists = fields.bool("exists")
        fate = fields.string("fate")
        lock = fields.string("lock")
        ownLock = fields.bool("own_lock")
        icon = fields.object("icon").map(ReorganizeFolderIcon.init)
    }
}

struct ReorganizePill: Equatable {
    /// both, chosen, also_in, copy_undecided or no_copy.
    var code: String
    var folderId: String?

    init(_ fields: ReorganizeFields) {
        code = fields.text("code")
        folderId = fields.string("folder_id")
    }
}

/// One of a move's two By folder rows (fill_move_row): arriving in a folder, or leaving one.
struct ReorganizeSide: Equatable {
    /// from, copy_from, to or copy_offered_to.
    var label: String
    var folderId: String?
    var jump: Bool
    var folderLocked: Bool
    var chooser: Bool
    var pill: ReorganizePill?
    var choices: Bool
    var pressed: Bool
    var declined: Bool

    init(_ fields: ReorganizeFields) {
        label = fields.text("label")
        folderId = fields.string("folder_id")
        jump = fields.bool("jump")
        folderLocked = fields.bool("folder_locked")
        chooser = fields.bool("chooser")
        pill = fields.object("pill").map(ReorganizePill.init)
        choices = fields.bool("choices")
        pressed = fields.bool("pressed")
        declined = fields.bool("declined")
    }
}

struct ReorganizeRoute: Equatable {
    var buttons: [String]
    var pressed: String
    var moveDisabled: Bool

    init(_ fields: ReorganizeFields) {
        buttons = fields.strings("buttons")
        pressed = fields.text("pressed")
        moveDisabled = fields.bool("move_disabled")
    }
}

struct ReorganizeMove: Equatable, Identifiable {
    var id: String
    var feedId: String
    var sourceId: String
    var proposedId: String?
    var destinationId: String?
    var redirected: Bool
    var removesCopy: Bool
    var outcome: String
    var offered: Bool
    var happens: Bool
    var turnedDown: Bool
    var filters: [String]
    var reason: String?
    var mergeFrom: String?
    var keptIn: String?
    var mergeGoverns: Bool
    var fate: String?
    var isStale: Bool
    var staleSince: String?
    var inSide: ReorganizeSide?
    var outSide: ReorganizeSide
    var route: ReorganizeRoute

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        feedId = fields.text("feed_id")
        sourceId = fields.text("source_id")
        proposedId = fields.string("proposed_id")
        destinationId = fields.string("destination_id")
        redirected = fields.bool("redirected")
        removesCopy = fields.bool("removes_copy")
        outcome = fields.text("outcome")
        offered = fields.bool("offered")
        happens = fields.bool("happens")
        turnedDown = fields.bool("turned_down")
        filters = fields.strings("filters")
        reason = fields.string("reason")
        mergeFrom = fields.string("merge_from")
        keptIn = fields.string("kept_in")
        mergeGoverns = fields.bool("merge_governs")
        fate = fields.string("fate")
        let stale = fields.object("stale")
        isStale = stale != nil
        staleSince = stale?.string("since")
        inSide = fields.object("in").map(ReorganizeSide.init)
        outSide = ReorganizeSide(fields.object("out") ?? ReorganizeFields(nil))
        route = ReorganizeRoute(fields.object("route") ?? ReorganizeFields(nil))
    }
}

struct ReorganizeOp: Equatable, Identifiable {
    var id: String
    /// create, rename, nest, merge or remove.
    var type: String
    var folderId: String
    var approved: Bool
    var offered: Bool
    var happens: Bool
    var filters: [String]
    var reason: String?
    var detailCode: String?
    var detailFolderId: String?
    var detailOld: String?
    var detailNew: String?
    var blockedCode: String?
    var blockedCount: Int?

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        type = fields.text("type")
        folderId = fields.text("folder_id")
        approved = fields.bool("approved")
        offered = fields.bool("offered")
        happens = fields.bool("happens")
        filters = fields.strings("filters")
        reason = fields.string("reason")
        let detail = fields.object("detail")
        detailCode = detail?.string("code")
        detailFolderId = detail?.string("folder_id")
        detailOld = detail?.string("old")
        detailNew = detail?.string("new")
        let blocked = fields.object("blocked")
        blockedCode = blocked?.string("code")
        blockedCount = blocked?.int("count")
    }
}

struct ReorganizeDead: Equatable, Identifiable {
    var id: String
    var feedId: String
    /// failing or quiet.
    var group: String
    var suggest: String
    var action: String
    var offered: Bool
    var since: String?
    var filters: [String]
    var suggestedChoice: Bool
    var keptByHand: Bool

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        feedId = fields.text("feed_id")
        group = fields.text("group")
        suggest = fields.text("suggest")
        action = fields.text("action")
        offered = fields.bool("offered")
        since = fields.string("since")
        filters = fields.strings("filters")
        suggestedChoice = fields.bool("suggested_choice")
        keptByHand = fields.bool("kept_by_hand")
    }
}

struct ReorganizeAdd: Equatable, Identifiable {
    var id: String
    var feedId: String
    var destinationId: String
    var rank: Int
    var inPlay: Bool
    var approved: Bool?
    var offered: Bool
    var happens: Bool
    var filters: [String]
    var reason: String?
    var rejected: Bool
    var blocked: Bool
    var blockedCode: String?
    var canApprove: Bool
    var canReject: Bool

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        feedId = fields.text("feed_id")
        destinationId = fields.text("destination_id")
        rank = fields.count("rank")
        inPlay = fields.bool("in_play")
        approved = fields.optionalBool("approved")
        offered = fields.bool("offered")
        happens = fields.bool("happens")
        filters = fields.strings("filters")
        reason = fields.string("reason")
        rejected = fields.bool("rejected")
        let blocked = fields.object("blocked")
        self.blocked = blocked != nil
        blockedCode = blocked?.string("code")
        canApprove = fields.bool("can_approve")
        canReject = fields.bool("can_reject")
    }
}

/// The bulk links over one section of a card, and how many rows each covers.
struct ReorganizeBulk: Equatable {
    var arriving: [String]
    var suggested: [String]
    var leaving: [String]
    var counts: [String: Int]

    init(bulk: ReorganizeFields?, counts: ReorganizeFields?) {
        arriving = bulk?.strings("arriving") ?? []
        suggested = bulk?.strings("suggested") ?? []
        leaving = bulk?.strings("leaving") ?? []
        self.counts = counts.map { $0.raw.compactMapValues { ($0 as? NSNumber)?.intValue } } ?? [:]
    }

    func codes(_ section: String) -> [String] {
        switch section {
        case "arriving": return arriving
        case "suggested": return suggested
        default: return leaving
        }
    }
}

struct ReorganizeCard: Equatable, Identifiable {
    var folderId: String
    var filters: [String]
    var countBefore: Int
    var countAfter: Int
    var gone: Bool
    var noteCode: String?
    var noteCount: Int?
    var ops: [String]
    var arriving: [String]
    var suggested: [String]
    var leaving: [String]
    var leavingMode: String
    var bulkByFilter: [String: ReorganizeBulk]
    var lockTool: String?
    var locked: Bool

    var id: String { folderId }

    init(_ fields: ReorganizeFields) {
        folderId = fields.text("folder_id")
        filters = fields.strings("filters")
        let count = fields.object("count")
        countBefore = count?.count("before") ?? 0
        countAfter = count?.count("after") ?? 0
        gone = fields.bool("gone")
        let note = fields.object("note")
        noteCode = note?.string("code")
        noteCount = note?.int("count")
        ops = fields.strings("ops")
        arriving = fields.strings("arriving")
        suggested = fields.strings("suggested")
        leaving = fields.strings("leaving")
        leavingMode = fields.string("leaving_mode") ?? "leaving"
        var byFilter: [String: ReorganizeBulk] = [:]
        for (filter, value) in fields.object("bulk_by_filter")?.raw ?? [:] {
            let entry = ReorganizeFields(value)
            byFilter[filter] = ReorganizeBulk(bulk: entry.object("bulk"), counts: entry.object("bulk_counts"))
        }
        bulkByFilter = byFilter
        lockTool = fields.string("lock_tool")
        locked = fields.bool("locked")
    }

    /// The bulk links a filter shows, from `bulk_by_filter`, which has an entry for every filter
    /// ("all" included).
    func bulk(for filter: String) -> ReorganizeBulk {
        bulkByFilter[filter] ?? ReorganizeBulk(bulk: nil, counts: nil)
    }
}

struct ReorganizeTally: Equatable {
    var values: [String: Int]

    init(_ fields: ReorganizeFields) {
        values = fields.raw.compactMapValues { ($0 as? NSNumber)?.intValue }
    }

    subscript(_ key: String) -> Int { values[key] ?? 0 }
}

struct ReorganizeDeadGroup: Equatable, Identifiable {
    var group: String
    var total: Int
    var counts: [String: Int]
    var pressed: String?

    var id: String { group }

    init(_ fields: ReorganizeFields) {
        group = fields.text("group")
        total = fields.count("total")
        counts = fields.counts("counts")
        pressed = fields.string("pressed")
    }
}

struct ReorganizeSuggest: Equatable {
    /// Whether the Suggested sites module shows at all (fill_suggest_module).
    var shown: Bool
    /// How many suggested sites the module counts.
    var total: Int
    var counts: [String: Int]
    var level: String
    var room: Int?
    var adding: Int
    /// On a team, what this apply frees of the team's room, sent in place of `room` (ReorganizeTeamWords.room).
    var frees: Int?

    init(_ fields: ReorganizeFields) {
        shown = fields.bool("shown")
        total = fields.count("total")
        counts = fields.counts("counts")
        level = fields.string("level") ?? "none"
        room = fields.int("room")
        adding = fields.count("adding")
        frees = fields.int("frees")
    }
}

struct ReorganizeOutlineRow: Equatable, Identifiable {
    var folderId: String
    var depth: Int
    var arrivals: Int
    var departures: Int
    var after: Int
    var gone: Bool
    var locked: Bool

    var id: String { folderId }

    init(_ fields: ReorganizeFields) {
        folderId = fields.text("folder_id")
        depth = fields.count("depth")
        arrivals = fields.count("arrivals")
        departures = fields.count("departures")
        after = fields.count("after")
        gone = fields.bool("gone")
        locked = fields.bool("locked")
    }
}

struct ReorganizePreviewSite: Equatable, Identifiable {
    var feedId: String
    var from: String?
    var copy: Bool
    var muted: Bool
    var suggested: Bool
    var off: [String?]?
    var declined: String?
    var changeKind: String?
    var changeId: String?

    var id: String { feedId }

    init(_ fields: ReorganizeFields) {
        feedId = fields.text("feed_id")
        from = fields.string("from")
        copy = fields.bool("copy")
        muted = fields.bool("muted")
        suggested = fields.bool("suggested")
        off = fields.optionalStrings("off")
        declined = fields.string("declined")
        let change = fields.object("change")
        changeKind = change?.string("kind")
        changeId = change?.string("id")
    }
}

struct ReorganizePreviewNode: Equatable, Identifiable {
    var id: String
    var name: String
    var isNew: Bool
    /// "new", "skipped" or nil.
    var icon: String?
    var iconId: String?
    var renamedFrom: String?
    /// "own", "inherited" or nil.
    var lock: String?
    var count: Int
    var sites: [ReorganizePreviewSite]
    var children: [ReorganizePreviewNode]

    init(_ fields: ReorganizeFields) {
        id = fields.text("id")
        name = fields.text("name")
        isNew = fields.bool("is_new")
        icon = fields.string("icon")
        iconId = fields.string("icon_id")
        renamedFrom = fields.string("renamed_from")
        lock = fields.string("lock")
        count = fields.count("count")
        sites = fields.objects("sites").map(ReorganizePreviewSite.init)
        children = fields.objects("children").map(ReorganizePreviewNode.init)
    }
}

struct ReorganizePreview: Equatable {
    var folders: [ReorganizePreviewNode]
    var footUnsubscribed: Int
    var footMerged: Int
    var footRemoved: Int

    init(_ fields: ReorganizeFields) {
        folders = fields.objects("folders").map(ReorganizePreviewNode.init)
        let foot = fields.object("foot")
        footUnsubscribed = foot?.count("unsubscribed") ?? 0
        footMerged = foot?.count("merged") ?? 0
        footRemoved = foot?.count("removed") ?? 0
    }
}

struct ReorganizeChooserOption: Equatable, Identifiable {
    var key: String
    var folderId: String
    var name: String
    var depth: Int
    var isNew: Bool
    var choosable: Bool

    var id: String { key }

    init(_ fields: ReorganizeFields) {
        key = fields.text("key")
        folderId = fields.text("folder_id")
        name = fields.text("name")
        depth = fields.count("depth")
        isNew = fields.bool("is_new")
        choosable = fields.bool("choosable")
    }
}

/// review on a ready summary: everything the review screen shows, worked out by apps/reorganize/plan.py.
struct ReorganizeReview: Equatable {
    var level: String
    var titles: [String: String]
    var folders: [String: ReorganizeFolder]
    var moves: [ReorganizeMove]
    var ops: [ReorganizeOp]
    var dead: [ReorganizeDead]
    var adds: [ReorganizeAdd]
    var cards: [ReorganizeCard]
    var unchanged: [String]
    var tally: ReorganizeTally
    var deadGroups: [ReorganizeDeadGroup]
    var suggest: ReorganizeSuggest
    var outline: [ReorganizeOutlineRow]
    var preview: ReorganizePreview
    /// Whether the answer carried the Final preview, which the server sends only to a request with
    /// `preview=1` (apps/reorganize/views.py _wants_preview).
    var previewLoaded: Bool
    var chooser: [ReorganizeChooserOption]
    var canApply: Bool

    var movesById: [String: ReorganizeMove]
    var opsById: [String: ReorganizeOp]
    var addsById: [String: ReorganizeAdd]
    var deadByFeed: [String: ReorganizeDead]

    init(_ fields: ReorganizeFields) {
        level = fields.string("level") ?? "none"
        var titles: [String: String] = [:]
        for (feedId, value) in fields.object("titles")?.raw ?? [:] {
            if let title = value as? String { titles[feedId] = title }
        }
        self.titles = titles
        var folders: [String: ReorganizeFolder] = [:]
        for (folderId, value) in fields.object("folders")?.raw ?? [:] {
            var folder = ReorganizeFolder(ReorganizeFields(value))
            if folder.id.isEmpty { folder.id = folderId }
            folders[folderId] = folder
        }
        self.folders = folders
        moves = fields.objects("moves").map(ReorganizeMove.init)
        ops = fields.objects("ops").map(ReorganizeOp.init)
        dead = fields.objects("dead").map(ReorganizeDead.init)
        adds = fields.objects("adds").map(ReorganizeAdd.init)
        cards = fields.objects("cards").map(ReorganizeCard.init)
        unchanged = fields.strings("unchanged")
        tally = ReorganizeTally(fields.object("tally") ?? ReorganizeFields(nil))
        deadGroups = fields.objects("dead_groups").map(ReorganizeDeadGroup.init)
        suggest = ReorganizeSuggest(fields.object("suggest") ?? ReorganizeFields(nil))
        outline = fields.objects("outline").map(ReorganizeOutlineRow.init)
        preview = ReorganizePreview(fields.object("preview") ?? ReorganizeFields(nil))
        previewLoaded = fields.object("preview") != nil
        chooser = fields.objects("chooser").map(ReorganizeChooserOption.init)
        canApply = fields.bool("can_apply")

        movesById = Dictionary(moves.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        opsById = Dictionary(ops.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        addsById = Dictionary(adds.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        deadByFeed = Dictionary(dead.map { ($0.feedId, $0) }, uniquingKeysWith: { first, _ in first })
    }

    var hasItems: Bool {
        !moves.isEmpty || !ops.isEmpty || !dead.isEmpty || !adds.isEmpty
            || folders.values.contains { $0.icon != nil }
    }

    /// Whether a row with these filters shows under `filter` (every row shows under "all").
    /// Whether a row, card or dead site shows under the selected filter: the server lists every filter
    /// it shows under, "all" included (contract CHANGELOG 2026-12-03).
    static func shows(_ filters: [String], under filter: String) -> Bool {
        filters.contains(filter)
    }
}
