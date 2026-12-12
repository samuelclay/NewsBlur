//
//  ReorganizeTeam.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-11.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// ReorganizeTeam.swift holds what Reorganize with AI reads and says for a team: the owner's and managers' run on the
/// team's folders (scope=team in apps/reorganize/views.py), beside a person's run on their own, and the team's folder
/// on a teammate's own Set up. Every key here may be missing, as from an older server, and then nothing here shows.

/// Whose folders the screen is on: the reader's own, or the team's (reader_organizer_ai.js scope).
enum ReorganizeScope: Equatable {
    case personal, team
}

/// Someone a team's proposal names, {user_id, username} in apps/reorganize/views.py _team_fields. Nil for an account
/// deleted since.
struct ReorganizePerson: Equatable {
    var userId: String?
    var username: String

    init?(_ fields: ReorganizeFields?) {
        guard let fields, let username = fields.string("username"), !username.isEmpty else { return nil }
        userId = fields.string("user_id")
        self.username = username
    }
}

/// team_run in the status: the active team the reader may reorganize as its owner or a manager.
struct ReorganizeTeamRun: Equatable {
    var teamId: String
    var teamName: String

    init(_ fields: ReorganizeFields) {
        teamId = fields.text("team_id")
        teamName = fields.text("team_name")
    }
}

/// setup.team_folder on a teammate's own Set up (apps/reorganize/teams.py setup_team_folder): the team's top level
/// folder, which their own run never sees, so it is no row, lock or count of the setup.
struct ReorganizeTeamFolder: Equatable {
    var name: String
    var sites: Int

    init(_ fields: ReorganizeFields) {
        name = fields.text("name")
        sites = fields.count("sites")
    }
}

/// One folder of the team's tree in the team's status (_team_tree in apps/reorganize/views.py): left_out is nil for a
/// folder a run covers, else "audience" or "read_mode" (apps/reorganize/team_scope.py).
struct ReorganizeTeamTreeFolder: Equatable {
    var path: [String]
    var leftOut: String?

    init(_ fields: ReorganizeFields) {
        path = fields.strings("path")
        leftOut = fields.string("left_out")
    }
}

/// superseded_undo in the team's status: the team's reorganization an apply of the ready proposal would end the undo of.
struct ReorganizeSupersededUndo: Equatable {
    var appliedBy: ReorganizePerson?
    var date: String?

    init(_ fields: ReorganizeFields) {
        appliedBy = ReorganizePerson(fields.object("applied_by"))
        date = fields.string("date")
    }
}

/// What the team's status gives beside its proposal (GET /reorganize/status?scope=team).
struct ReorganizeTeamStatus: Equatable {
    var tree: [ReorganizeTeamTreeFolder]
    var supersededUndo: ReorganizeSupersededUndo?

    init(_ fields: ReorganizeFields) {
        tree = fields.objects("tree").map(ReorganizeTeamTreeFolder.init)
        supersededUndo = fields.object("superseded_undo").map(ReorganizeSupersededUndo.init)
    }

    /// Why the team's folder at `path` is left out of every run, or nil for one a run covers (left_out_reason).
    func leftOutReason(_ path: [String]) -> String? {
        tree.first { $0.path == path }?.leftOut
    }
}

/// The team's own locks as the server holds them, a "keep" lock included, since they are every owner's and manager's
/// (read_team_locks in reader_organizer_ai.js).
struct ReorganizeTeamLocks: Equatable {
    var keep: [[String]]
    var skip: [[String]]

    init(_ fields: ReorganizeFields) {
        keep = fields.paths("keep")
        skip = fields.paths("skip")
    }

    /// What a lock save sends for `locked`, the folders the screen shows locked on their own: each of the team's
    /// "keep" locks still locked stays "keep", since the server clears a list sent empty, and the rest go as "skip".
    func split(_ locked: [[String]]) -> (keep: [[String]], skip: [[String]]) {
        let kept = keep.filter { locked.contains($0) }
        return (kept, locked.filter { !kept.contains($0) })
    }
}

/// A JSON object kept as the server sent it, such as a team undo's outcome, which TeamActivityLog.swift's
/// TeamReorganize.undoLines reads as it is.
struct ReorganizeRawObject: Equatable {
    let dictionary: NSDictionary

    init(_ raw: [String: Any]) {
        dictionary = raw as NSDictionary
    }

    var raw: [String: Any] { dictionary as? [String: Any] ?? [:] }
}

/// What only a team's proposal summary carries (apps/reorganize/views.py _team_fields).
struct ReorganizeSummaryTeam: Equatable {
    var madeBy: ReorganizePerson?
    var madeDate: String?
    var revisedBy: ReorganizePerson?
    var revisedDate: String?
    var decidedBy: ReorganizePerson?
    var decisionsVersion: Int?
    var appliedBy: ReorganizePerson?
    var undoneBy: ReorganizePerson?
    var undoneDate: String?
    var undoOutcome: ReorganizeRawObject?

    /// Nil unless the summary says it is the team's.
    init?(_ fields: ReorganizeFields) {
        guard fields.string("scope") == "team" else { return nil }
        madeBy = ReorganizePerson(fields.object("made_by"))
        madeDate = fields.string("made_date")
        revisedBy = ReorganizePerson(fields.object("revised_by"))
        revisedDate = fields.string("revised_date")
        decidedBy = ReorganizePerson(fields.object("decided_by"))
        decisionsVersion = fields.int("decisions_version")
        appliedBy = ReorganizePerson(fields.object("applied_by"))
        undoneBy = ReorganizePerson(fields.object("undone_by"))
        undoneDate = fields.string("undone_date")
        undoOutcome = fields.object("undo_outcome").map { ReorganizeRawObject($0.raw) }
    }
}

/// ReorganizeTeam.swift's sentences: every one the team's run says in place of a person's own, in the web dialog's
/// English (reader_organizer_ai.js). `team` is the team's name, from the limits' team_name.
enum ReorganizeTeamWords {
    /// TEAM_UNDO_DAYS in reader_organizer_ai.js: how long the team's record of an apply is kept for its undo.
    static let undoDays = 7
    /// TEAM_PROPOSAL_DAYS: how long a ready team proposal waits for its choices before it expires.
    static let proposalDays = 7

    static func isMe(_ person: ReorganizePerson?, userId: String?) -> Bool {
        guard let person, let userId, let theirs = person.userId else { return false }
        return theirs == userId
    }

    // MARK: Dates

    static func time(_ iso: String?) -> String? {
        guard let date = ReorganizeWords.parseDate(iso) else { return nil }
        if let formatter = NBLocalization.interfaceDateFormatter(dateStyle: .none, timeStyle: .short, relative: false) {
            return formatter.string(from: date)
        }
        let formatter = DateFormatter()
        formatter.dateStyle = .none
        formatter.timeStyle = .short
        return formatter.string(from: date)
    }

    static func isToday(_ iso: String?, now: Date) -> Bool {
        guard let date = ReorganizeWords.parseDate(iso) else { return false }
        return Calendar.current.isDate(date, inSameDayAs: now)
    }

    // MARK: The switch

    static func myFolders() -> String { NBLocalization.text("My folders") }
    static func teamFolders() -> String { NBLocalization.text("Team folders") }
    static func switchLabel() -> String { NBLocalization.text("Whose folders to reorganize") }

    // MARK: Set up

    static func loading() -> String {
        NBLocalization.text("Checking the team's folder locks and latest proposal...")
    }

    /// The team's top level folder on a teammate's own Set up (make_team_folder_row).
    static func teamFolderBand() -> String {
        NBLocalization.text("Team folders are organized by your team")
    }

    static func levelDescription(_ level: String) -> String {
        level == "tidy" ? NBLocalization.text("File sites into the folders the team already has.") : ReorganizeWords.levelDescription(level)
    }

    static func sendsSentence(_ sites: Int) -> String {
        NBLocalization.plural("Sends the names, addresses and recent headlines of %@ sites to the AI model. Nothing changes until it's approved.",
                              groupedCount: sites)
    }

    /// Why a team folder is left out, short for its row (left_out_text).
    static func leftOutNote(_ reason: String) -> String {
        reason == "audience" ? NBLocalization.text("Shared with chosen teammates") : NBLocalization.text("Read personally or with read receipts")
    }

    /// The same in full, which the web gives the row as its title and the app as its hint.
    static func leftOutTitle(_ reason: String) -> String {
        reason == "audience"
            ? NBLocalization.text("Shared with chosen teammates, so the AI leaves this folder and its sites alone.")
            : NBLocalization.text("Read personally or with read receipts, so the AI leaves this folder and its sites alone.")
    }

    /// Why the team's run can't start now (propose_refusal on Team folders), or nil.
    static func proposeRefusal(limits: ReorganizeLimits?, sites: Int, team: String) -> String? {
        guard let limits else { return ReorganizeWords.proposeRefusal(limits: nil, sites: sites) }
        if limits.running { return errorMessage("already_running", team: team) }
        if limits.remaining <= 0 { return ReorganizeWords.proposeRefusal(limits: limits, sites: sites) }
        if sites == 0 {
            return NBLocalization.text("Every team site is in a folder that is locked or left out. Unlock a folder so the AI has sites to look at.")
        }
        return nil
    }

    /// My folders while the manager's own run counts the team's run they started (propose_refusal).
    static func teamRunWorking() -> String {
        NBLocalization.text("Your team proposal is being made. You can follow it under Team folders.")
    }

    /// "Start a new proposal?" before the team's ready proposal is set aside (set_aside_question).
    static func setAsideQuestion(_ proposal: ReorganizeSummary, userId: String?) -> String {
        let madeBy = proposal.team?.madeBy
        if isMe(madeBy, userId: userId) {
            return NBLocalization.text("Start a new proposal? The one you made, with the choices made on it, will be set aside.")
        }
        if let madeBy {
            return String(format: NBLocalization.text("Start a new proposal? The one %@ made, with the choices made on it, will be set aside."), madeBy.username)
        }
        return NBLocalization.text("Start a new proposal? The one waiting, with the choices made on it, will be set aside.")
    }

    static func reviewIt() -> String { NBLocalization.text("Review it") }
    static func startNew() -> String { NBLocalization.text("Start a new proposal") }

    static func runningBy(_ person: ReorganizePerson) -> String {
        String(format: NBLocalization.text("%@ is making a proposal."), person.username)
    }

    // MARK: Progress

    static func progressTitle(revising: Bool) -> String {
        revising ? ReorganizeWords.progressTitle(revising: true) : NBLocalization.text("AI is looking through the team's sites")
    }

    static func progressStep(_ step: ReorganizeProgressStep) -> String {
        step.step == "making_change" ? NBLocalization.text("Making the change") : ReorganizeWords.progressStep(step)
    }

    /// Who started the team's run on screen, or who asked for its revision and what (progress_starter).
    static func progressStarter(_ proposal: ReorganizeSummary, userId: String?) -> String? {
        guard let team = proposal.team else { return nil }
        if proposal.revises != nil {
            let request = proposal.revisionRequest ?? ""
            if isMe(team.revisedBy, userId: userId) {
                return String(format: NBLocalization.text("You asked for this change: “%@”"), request)
            }
            guard let reviser = team.revisedBy else { return nil }
            return String(format: NBLocalization.text("%1$@ asked for this change: “%2$@”"), reviser.username, request)
        }
        if isMe(team.madeBy, userId: userId) { return NBLocalization.text("You started this proposal.") }
        guard let madeBy = team.madeBy else { return nil }
        return String(format: NBLocalization.text("%@ started this proposal."), madeBy.username)
    }

    // MARK: Review

    static func decisionsTitle() -> String { NBLocalization.text("The team's decisions") }

    /// Who made the team's proposal and when, and who revised it and when (made_by_sentence). A date today is a time.
    static func madeBy(_ proposal: ReorganizeSummary, now: Date) -> String? {
        guard let team = proposal.team else { return nil }
        let madeBy = team.madeBy?.username
        let made = team.madeDate ?? (proposal.revises == nil ? proposal.createdDate : nil)
        func date(_ iso: String?) -> String { ReorganizeWords.date(iso, withTime: false) ?? "" }
        func time(_ iso: String?) -> String { Self.time(iso) ?? "" }
        if proposal.revises != nil, let reviser = team.revisedBy?.username {
            let revised = team.revisedDate ?? proposal.createdDate
            let revisedToday = isToday(revised, now: now)
            if let madeBy, let made {
                if isToday(made, now: now) {
                    return String(format: NBLocalization.text("Made by %1$@ at %2$@, revised by %3$@ at %4$@."), madeBy, time(made), reviser, time(revised))
                }
                return revisedToday
                    ? String(format: NBLocalization.text("Made by %1$@ on %2$@, revised by %3$@ at %4$@."), madeBy, date(made), reviser, time(revised))
                    : String(format: NBLocalization.text("Made by %1$@ on %2$@, revised by %3$@ on %4$@."), madeBy, date(made), reviser, date(revised))
            }
            if let madeBy {
                return revisedToday
                    ? String(format: NBLocalization.text("Made by %1$@, revised by %2$@ at %3$@."), madeBy, reviser, time(revised))
                    : String(format: NBLocalization.text("Made by %1$@, revised by %2$@ on %3$@."), madeBy, reviser, date(revised))
            }
            return revisedToday
                ? String(format: NBLocalization.text("Revised by %1$@ at %2$@."), reviser, time(revised))
                : String(format: NBLocalization.text("Revised by %1$@ on %2$@."), reviser, date(revised))
        }
        guard let madeBy, let made else { return nil }
        return isToday(made, now: now)
            ? String(format: NBLocalization.text("Made by %1$@ at %2$@."), madeBy, time(made))
            : String(format: NBLocalization.text("Made by %1$@ on %2$@."), madeBy, date(made))
    }

    /// "Revised as you asked", naming a teammate who asked (fill_revise_box).
    static func revisedAs(_ proposal: ReorganizeSummary, request: String, userId: String?) -> String {
        let reviser = proposal.team?.revisedBy
        if isMe(reviser, userId: userId) { return ReorganizeWords.revisedAs(request) }
        if let reviser {
            return String(format: NBLocalization.text("Revised as %1$@ asked: “%2$@”"), reviser.username, request)
        }
        return String(format: NBLocalization.text("Revised as asked: “%@”"), request)
    }

    static func changedBy(_ person: ReorganizePerson) -> String {
        String(format: NBLocalization.text("%@ changed this proposal."), person.username)
    }

    /// The pill on a move sent to a folder someone on the team chose (chosen_label).
    static func chosenPill() -> String {
        NBLocalization.text("Chosen instead", context: "a mark on a site sent to a folder someone on the team chose instead of the one the AI proposed")
    }

    static func opBlocked(_ op: ReorganizeOp) -> String? {
        switch op.blockedCode {
        case nil, "not_empty", "empty", "name_taken": return ReorganizeWords.opBlocked(op)
        case "folder_rejected": return folderTurnedDown()
        default: return NBLocalization.text("This change doesn't fit with the other choices.")
        }
    }

    static func folderTurnedDown() -> String {
        NBLocalization.text("It needs a new folder that was turned down.")
    }

    static func addBlocked(_ add: ReorganizeAdd, team: String) -> String {
        guard let code = add.blockedCode, code != "folder_rejected" else { return folderTurnedDown() }
        return skipReason(code, team: team)
    }

    /// How many more sites the team has room for once this apply has run (team_room): the limits' sites_left, the
    /// team's, plus what the apply frees, which the review sends as `frees`. An older answer's `room` without `frees`
    /// is read as it is. Nil for no limit, and for a reader who can't apply.
    static func room(_ suggest: ReorganizeSuggest?, limits: ReorganizeLimits?) -> Int? {
        guard let suggest else { return nil }
        guard let frees = suggest.frees else { return suggest.room }
        guard let limits, limits.canApply, let left = limits.sitesLeft else { return nil }
        return left + frees
    }

    /// One line when the team's room can't take every site set to be added, which says what may happen, never what
    /// will, since the room is shared (suggest_room_sentence).
    static func roomSentence(room: Int?, adding: Int, team: String) -> String? {
        guard let room, adding > room else { return nil }
        if room == 0 {
            return String(format: NBLocalization.text("%@ has no room for more sites, so suggested sites may not be added."), team)
        }
        return NBLocalization.plural("%3$@ has room for %2$@ more sites. Some suggested sites may be left out.",
                                     count: room, arguments: [ReorganizeWords.count(room), team])
    }

    // MARK: Confirm

    /// The team's changes are everyone's, with the team's undo, and the reorganization this apply ends the undo of
    /// (confirm_team_lines).
    static func confirmLines(team: String, superseded: ReorganizeSupersededUndo?, userId: String?) -> [String] {
        var lines = [NBLocalization.plural("These changes apply for everyone on %3$@. You or any manager can undo them from the team's Activity for %2$@ days.",
                                           count: undoDays, arguments: [ReorganizeWords.count(undoDays), team])]
        if let superseded {
            let date = ReorganizeWords.date(superseded.date, withTime: false) ?? ""
            if isMe(superseded.appliedBy, userId: userId) {
                lines.append(String(format: NBLocalization.text("Once this is applied, your reorganization from %@ can no longer be undone."), date))
            } else if let appliedBy = superseded.appliedBy {
                lines.append(String(format: NBLocalization.text("Once this is applied, %1$@'s reorganization from %2$@ can no longer be undone."),
                                    appliedBy.username, date))
            } else {
                lines.append(String(format: NBLocalization.text("Once this is applied, the reorganization from %@ can no longer be undone."), date))
            }
        }
        return lines
    }

    static func changedSince(_ decidedBy: ReorganizePerson?, userId: String?) -> String {
        if let decidedBy, !isMe(decidedBy, userId: userId) {
            return String(format: NBLocalization.text("%@ changed some choices since you looked. Check them and apply again."), decidedBy.username)
        }
        return errorMessage("decisions_changed", team: "")
    }

    // MARK: Applied

    static func appliedTitle(finished: Bool) -> String {
        finished ? NBLocalization.text("Team folders updated") : NBLocalization.text("The changes are being applied")
    }

    static func applying() -> String { NBLocalization.text("This shows what changed once it's done.") }

    static func appliedBy(_ proposal: ReorganizeSummary, userId: String?) -> String? {
        guard let date = ReorganizeWords.date(proposal.appliedDate, withTime: true) else { return nil }
        let appliedBy = proposal.team?.appliedBy
        if isMe(appliedBy, userId: userId) { return String(format: NBLocalization.text("You applied it on %@."), date) }
        if let appliedBy { return String(format: NBLocalization.text("Applied by %1$@ on %2$@."), appliedBy.username, date) }
        return String(format: NBLocalization.text("Applied on %@."), date)
    }

    /// Why the team's apply skipped a change (skip_reason on the team's proposal).
    static func skipReason(_ reason: String, team: String) -> String {
        switch reason {
        case "locked": return NBLocalization.text("It involves a locked folder.")
        case "folder_rejected": return folderTurnedDown()
        case "already_subscribed": return NBLocalization.text("The site is already in one of the team's folders.")
        case "site_limit": return String(format: NBLocalization.text("%@ has no room for another active site."), team)
        case "unavailable": return NBLocalization.text("The site can no longer be subscribed to.")
        default: return ReorganizeWords.skipReason(reason)
        }
    }

    static func undoUntil(_ iso: String?) -> String? {
        ReorganizeWords.date(iso, withTime: true).map { String(format: NBLocalization.text("You or any manager can undo this until %@."), $0) }
    }

    // MARK: Undone

    static func undoneTitle() -> String { NBLocalization.text("Reorganization undone") }

    static func undoneText() -> String {
        NBLocalization.text("The team's folders and sites it changed are back to how they were before it.")
    }

    /// Who undid the team's proposal and when (undone_by_sentence), or nil once the summary no longer says.
    static func undoneBy(_ proposal: ReorganizeSummary, userId: String?) -> String? {
        guard let team = proposal.team, let date = ReorganizeWords.date(team.undoneDate, withTime: true) else { return nil }
        if isMe(team.undoneBy, userId: userId) { return String(format: NBLocalization.text("You undid it on %@."), date) }
        if let undoneBy = team.undoneBy { return String(format: NBLocalization.text("%1$@ undid it on %2$@."), undoneBy.username, date) }
        return String(format: NBLocalization.text("Undone on %@."), date)
    }

    static func nothingPutBack() -> String { NBLocalization.text("Nothing needed putting back.") }

    // MARK: Errors

    /// A refusal or run error on the team's run, in the team's words where they differ (error_message, contract
    /// section 4), never the code itself.
    static func errorMessage(_ code: String, team: String) -> String {
        switch code {
        case "not_allowed": return NBLocalization.text("Only the team's owner and managers can reorganize the team's folders.")
        case "team_inactive": return String(format: NBLocalization.text("The plan for %@ has ended, so the team's folders can't be reorganized."), team)
        case "team_moving": return String(format: NBLocalization.text("%@ is being handed over to a new owner. Try again in a few minutes."), team)
        case "proposal_waiting": return NBLocalization.text("A proposal for the team is waiting to be reviewed.")
        case "daily_revisions": return NBLocalization.text("You've reached today's limit on revisions.")
        case "invalid_decisions": return NBLocalization.text("Your last choice couldn't be saved. Please try again.")
        case "proposal_expired":
            return NBLocalization.plural("This proposal expired after %@ days without being applied. Start a new one.", groupedCount: proposalDays)
        case "decisions_changed": return NBLocalization.text("Some choices changed since you looked. Check them and apply again.")
        case "proposal_outdated":
            return NBLocalization.text("This proposal was made before a change to how proposals are kept, so it can no longer be applied. Start a new one.")
        case "undo_not_found": return NBLocalization.text("This reorganization can't be found, so it can't be undone.")
        case "already_undone": return NBLocalization.text("This reorganization was already undone.")
        case "undo_expired":
            return NBLocalization.plural("It's been more than %@ days, so this reorganization can no longer be undone.", groupedCount: undoDays)
        case "handed_over": return NBLocalization.text("The team has had a new owner since this was applied, so it can no longer be undone.")
        case "superseded": return NBLocalization.text("A later reorganization of the team's folders was applied, so this one can no longer be undone.")
        case "nothing_to_organize":
            return NBLocalization.text("There was nothing for the AI to organize. Every team folder is locked or left out, or holds no sites.")
        case "already_running": return NBLocalization.text("A proposal for the team is already being made.")
        case "invalid_locks", "locks_failed": return NBLocalization.text("The team's locked folders couldn't be saved. Please try again.")
        case "model_declined": return NBLocalization.text("The AI couldn't finish a proposal for the team's sites. Please try again.")
        default: return ReorganizeWords.errorMessage(code)
        }
    }

    /// Why the team's run failed, its proposal's `error` (run_error_message, contract section 5).
    static func runErrorMessage(_ code: String, proposal: ReorganizeSummary, team: String, userId: String?) -> String {
        switch code {
        case "proposal_expired":
            let date = ReorganizeWords.date(proposal.createdDate, withTime: false) ?? ""
            let days = ReorganizeWords.count(proposalDays)
            let madeBy = proposal.team?.madeBy
            if isMe(madeBy, userId: userId) {
                return NBLocalization.plural("Your proposal from %3$@ expired after %2$@ days without being applied.",
                                             count: proposalDays, arguments: [days, date])
            }
            if let madeBy {
                return NBLocalization.plural("%3$@'s proposal from %4$@ expired after %2$@ days without being applied.",
                                             count: proposalDays, arguments: [days, madeBy.username, date])
            }
            return NBLocalization.plural("The proposal from %3$@ expired after %2$@ days without being applied.",
                                         count: proposalDays, arguments: [days, date])
        case "not_started": return NBLocalization.text("The proposal never started, so nothing was used up. Please try again.")
        case "not_queued": return NBLocalization.text("The proposal couldn't be started, so nothing was used up. Please try again in a few minutes.")
        case "not_allowed":
            return NBLocalization.text("The proposal stopped before it began, since whoever started it is no longer an owner or manager of the team. Nothing was used up.")
        case "team_inactive": return NBLocalization.text("The proposal stopped before it began, since the team's plan ended. Nothing was used up.")
        case "team_moving":
            return NBLocalization.text("The proposal stopped before it began, since the team was being handed over. Nothing was used up. Please try again in a few minutes.")
        default: return errorMessage(code, team: team)
        }
    }
}
