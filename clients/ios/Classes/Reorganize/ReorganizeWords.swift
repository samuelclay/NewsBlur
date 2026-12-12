//
//  ReorganizeWords.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// ReorganizeWords.swift turns the codes apps/reorganize/views.py answers with into sentences. The server
/// sends no English, so every word Reorganize with AI shows on iOS comes from here, through NBLocalization,
/// with the English the web dialog (media/js/newsblur/reader/reader_organizer_ai.js) uses.
enum ReorganizeWords {
    static let undoDays = 30

    static func count(_ count: Int) -> String {
        NBLocalization.formattedCount(count)
    }

    static func topLevel() -> String {
        NBLocalization.text("Top level")
    }

    /// A review folder's name: "Top level" for the top level, else its name after the changes.
    static func folderName(_ folder: ReorganizeFolder?) -> String {
        guard let folder else { return "" }
        return folder.isTopLevel ? topLevel() : folder.name
    }

    // MARK: Dates

    static func parseDate(_ iso: String?) -> Date? {
        guard let iso, !iso.isEmpty else { return nil }
        let formatter = ISO8601DateFormatter()
        if let date = formatter.date(from: iso) { return date }
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.date(from: iso)
    }

    /// A date as the web's format_date writes it: long, with the time when `withTime`.
    static func date(_ iso: String?, withTime: Bool) -> String? {
        guard let date = parseDate(iso) else { return nil }
        let timeStyle: DateFormatter.Style = withTime ? .short : .none
        if let formatter = NBLocalization.interfaceDateFormatter(dateStyle: .long, timeStyle: timeStyle, relative: false) {
            return formatter.string(from: date)
        }
        let formatter = DateFormatter()
        formatter.dateStyle = .long
        formatter.timeStyle = timeStyle
        return formatter.string(from: date)
    }

    /// "YYYY-MM" as a month and year, `short` as "Mar 2025", else "March 2025".
    static func month(_ since: String?, short: Bool) -> String? {
        guard let since, since.count == 7, let year = Int(since.prefix(4)), let month = Int(since.suffix(2)),
              (1...12).contains(month) else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC") ?? .current
        guard let date = calendar.date(from: DateComponents(year: year, month: month, day: 1)) else { return nil }
        let formatter = DateFormatter()
        formatter.calendar = calendar
        formatter.timeZone = calendar.timeZone
        formatter.locale = NBLocalization.formattingLocale
        formatter.setLocalizedDateFormatFromTemplate(short ? "MMMyyyy" : "MMMMyyyy")
        return formatter.string(from: date)
    }

    /// Names joined the way the interface language lists them ("A, B and C").
    static func list(_ items: [String]) -> String {
        let formatter = ListFormatter()
        formatter.locale = NBLocalization.formattingLocale
        return formatter.string(from: items) ?? items.joined(separator: ", ")
    }

    // MARK: Screens

    static func tabTitle(ai: Bool) -> String {
        ai ? NBLocalization.text("Reorganize with AI") : NBLocalization.text("Manually Organize")
    }

    static func stepTitle(_ step: ReorganizeStep) -> String {
        switch step {
        case .setup: return NBLocalization.text("Set up")
        case .review: return NBLocalization.text("Review")
        case .apply: return NBLocalization.text("Apply")
        }
    }

    // MARK: Setup

    static func levelTitle(_ level: String) -> String {
        switch level {
        case "tidy": return NBLocalization.text("Tidy")
        case "fresh": return NBLocalization.text("Start fresh")
        default: return NBLocalization.text("Reorganize")
        }
    }

    static func levelDescription(_ level: String) -> String {
        switch level {
        case "tidy": return NBLocalization.text("File sites into the folders you already have.")
        case "fresh": return NBLocalization.text("Propose a new set of folders. Locked folders still stay.")
        default: return NBLocalization.text("Also add, rename, merge, nest and remove folders.")
        }
    }

    /// An amount of suggested sites by its name, on the setup screen and the review's Suggested sites.
    static func siteAmountLabel(_ amount: String) -> String {
        switch amount {
        case "none": return NBLocalization.text("None", context: "how many new sites to suggest for each folder: none at all")
        case "few": return NBLocalization.text("A few", context: "how many new sites to suggest for each folder: the fewest")
        case "many": return NBLocalization.text("Many", context: "how many new sites to suggest for each folder: the most")
        default: return NBLocalization.text("Some", context: "how many new sites to suggest for each folder: a middling number")
        }
    }

    static func siteAmountTitle(_ amount: String) -> String? {
        guard let perFolder = ReorganizeForm.sitesPerFolder[amount], perFolder > 0 else { return nil }
        return NBLocalization.plural("%@ per folder", groupedCount: perFolder)
    }

    static func folderSizeWords(_ sites: Int) -> String {
        sites > 0
            ? NBLocalization.plural("Split folders over %@ sites", groupedCount: sites)
            : NBLocalization.text("Don't split folders for their size")
    }

    /// The line under the folder size slider (folder_size_context): which open folders are over the
    /// size now, or the largest one when there is no limit. Locked folders are left out, since the AI
    /// won't touch them.
    /// On the team's run (`team`) the folders are the team's.
    static func folderSizeContext(sites: Int, folders: [ReorganizeSetupFolder], locks: ReorganizeLocks, shown: Int = 3,
                                  team: Bool = false) -> String? {
        let open = folders
            .filter { ReorganizeForm.lock(for: $0.path, in: locks) == nil }
            .sorted { $0.sites > $1.sites }
        guard let largest = open.first else { return nil }
        if sites == 0 {
            guard largest.sites > 0 else { return nil }
            return String(format: team ? NBLocalization.text("The team's largest folder is %@.") : NBLocalization.text("Your largest folder is %@."),
                          folderSizeItem(largest))
        }
        let over = open.filter { $0.sites > sites }
        if over.isEmpty {
            return String(format: team ? NBLocalization.text("None of the team's folders is over %@ now.") : NBLocalization.text("None of your folders is over %@ now."),
                          count(sites))
        }
        let head = NBLocalization.plural("%2$@ folders are over %3$@ now:", count: over.count,
                                         arguments: [count(over.count), count(sites)])
        var items = over.prefix(shown).map(folderSizeItem)
        let more = over.count - items.count
        if more > 0 {
            items.append(NBLocalization.plural("%@ more", groupedCount: more))
        }
        return head + " " + list(items)
    }

    static func folderSizeItem(_ folder: ReorganizeSetupFolder) -> String {
        String(format: NBLocalization.text("%1$@ (%2$@)"), folder.path.joined(separator: " › "), count(folder.sites))
    }

    static func sendsSentence(_ sites: Int) -> String {
        NBLocalization.plural("Sends the names, addresses and recent headlines of %@ sites to the AI model. Nothing changes until you approve it.",
                              groupedCount: sites)
    }

    static func monthlyLimitSentence(_ limit: Int) -> String {
        if limit == 1 {
            return NBLocalization.text("You get one proposal a month. Applying one needs Premium Archive.")
        }
        return NBLocalization.plural("You get %@ proposals a month. Applying one needs Premium Archive.", groupedCount: limit)
    }

    /// Why a proposal can't be started now, as a sentence, or nil (propose_refusal).
    static func proposeRefusal(limits: ReorganizeLimits?, sites: Int) -> String? {
        guard let limits else { return NBLocalization.text("Loading...") }
        if limits.running { return errorMessage("already_running") }
        if limits.remaining <= 0 {
            let nextDate = date(limits.nextDate, withTime: limits.period == "day")
            if limits.period == "month" {
                if let nextDate {
                    return String(format: NBLocalization.text("You've had this month's proposal. The next one is available on %@."), nextDate)
                }
                return NBLocalization.text("You've had this month's proposal.")
            }
            if let nextDate {
                return NBLocalization.plural("You've made %2$@ proposals in the last day. The next one is available on %3$@.",
                                             count: limits.limit, arguments: [count(limits.limit), nextDate])
            }
            return NBLocalization.plural("You've made %@ proposals in the last day.", groupedCount: limits.limit)
        }
        if sites == 0 {
            return NBLocalization.text("Every site is in a folder you left out. Open a folder so the AI has sites to look at.")
        }
        return nil
    }

    static func lockedLabel() -> String {
        NBLocalization.text("Locked", context: "the state of a folder, an adjective on its lock toggle button")
    }

    // MARK: Progress

    static func progressTitle(revising: Bool) -> String {
        revising ? NBLocalization.text("AI is revising the proposal") : NBLocalization.text("AI is looking through your sites")
    }

    static func progressStep(_ step: ReorganizeProgressStep) -> String {
        switch step.step {
        case "reading": return NBLocalization.plural("Reading %@ sites", groupedCount: step.count ?? 0)
        case "making_change": return NBLocalization.text("Making your change")
        case "sketching": return NBLocalization.text("Sketching folders")
        case "sorting": return NBLocalization.text("Sorting sites into folders")
        case "dead": return NBLocalization.text("Checking for dead sites")
        case "finding_sites": return NBLocalization.text("Finding sites to add")
        case "choosing_sites": return NBLocalization.text("Choosing sites for each folder")
        case "icons": return NBLocalization.text("Choosing folder icons")
        default: return NBLocalization.text("Putting the proposal together")
        }
    }

    // MARK: Review

    static func viewTitle(_ view: String) -> String {
        switch view {
        case "list": return NBLocalization.text("All moves")
        case "preview": return NBLocalization.text("Final preview", context: "a view of the review that shows every folder and site as they will be after applying")
        default: return NBLocalization.text("By folder")
        }
    }

    static func filterTitle(_ filter: String) -> String {
        switch filter {
        case "open": return NBLocalization.text("To decide", context: "a filter of the review: the changes still waiting for a decision")
        case "no": return NBLocalization.text("Rejected", context: "a filter of the review: the changes the reader turned down")
        case "both": return NBLocalization.text("In two folders", context: "a filter of the review: the sites that would end up in two folders")
        case "suggested": return NBLocalization.text("Suggested", context: "a filter of the review: the new sites suggested for the reader's folders")
        default: return NBLocalization.text("Everything")
        }
    }

    static func cardCount(before: Int, after: Int) -> String {
        if before == after {
            return sitesCount(after)
        }
        return NBLocalization.plural("%2$@ → %3$@ sites", count: after, arguments: [count(before), count(after)])
    }

    static func sitesCount(_ sites: Int) -> String {
        NBLocalization.plural("%@ sites", groupedCount: sites)
    }

    static func cardNote(_ card: ReorganizeCard) -> String? {
        let others = card.noteCount ?? 0
        switch card.noteCode {
        case "skip_locked": return NBLocalization.text("Left out. Nothing in this folder changes.")
        case "keep_locked": return NBLocalization.text("Nothing leaves this folder.")
        case "others": return NBLocalization.plural("%@ other sites here are not part of any change.", groupedCount: others)
        case "none_changed": return NBLocalization.plural("%@ sites here, none part of any change.", groupedCount: others)
        default: return nil
        }
    }

    static func sectionTitle(_ mode: String, count: Int) -> String {
        switch mode {
        case "arriving": return NBLocalization.plural("Arriving %@", groupedCount: count)
        case "suggested": return NBLocalization.plural("Suggested %@", groupedCount: count)
        case "copies": return NBLocalization.plural("Offered elsewhere as copies %@", groupedCount: count)
        default: return NBLocalization.plural("Leaving %@", groupedCount: count)
        }
    }

    static func bulkLabel(_ code: String, count: Int) -> String {
        switch code {
        case "accept": return NBLocalization.text("Accept all")
        case "reject": return NBLocalization.text("Reject all")
        case "add_all": return NBLocalization.plural("Add these %@ sites", groupedCount: count)
        case "skip_all": return NBLocalization.plural("Skip these %@ sites", groupedCount: count)
        case "let_go": return NBLocalization.plural("Move these %@ sites", groupedCount: count)
        case "keep": return NBLocalization.text("Keep all here")
        default: return NBLocalization.text("Decline all copies")
        }
    }

    static func iconMark(_ state: String?) -> String? {
        switch state {
        case "new": return NBLocalization.text("New icon")
        case "skipped": return NBLocalization.text("Icon skipped")
        default: return nil
        }
    }

    /// The link on a move row to the folder at its other end.
    static func sideLabel(_ label: String, folder: String) -> String {
        switch label {
        case "copy_from": return String(format: NBLocalization.text("Copy from %@"), folder)
        case "to": return String(format: NBLocalization.text("To %@"), folder)
        case "copy_offered_to": return String(format: NBLocalization.text("Copy offered to %@"), folder)
        default: return String(format: NBLocalization.text("From %@"), folder)
        }
    }

    static func pill(_ code: String, folder: String) -> String {
        switch code {
        case "both": return NBLocalization.text("In both folders")
        case "chosen": return NBLocalization.text("Your choice")
        case "also_in": return String(format: NBLocalization.text("Also in %@"), folder)
        case "copy_undecided": return NBLocalization.text("Copy undecided")
        default: return NBLocalization.text("No copy")
        }
    }

    static func mergeReason(folder: String) -> String {
        String(format: NBLocalization.text("Moves with %@ as it merges."), folder)
    }

    static func turnDownLabel(inbound: Bool) -> String {
        inbound ? NBLocalization.text("Do not put it here") : NBLocalization.text("Keep it here")
    }

    static func fateBadge(_ fate: String?) -> String? {
        switch fate {
        case "mute": return NBLocalization.text("Muted")
        case "unsubscribe": return NBLocalization.text("Unsubscribe")
        default: return nil
        }
    }

    static func staleLabel(_ since: String?) -> String {
        if let month = month(since, short: true) {
            return String(format: NBLocalization.text("Stale %@"), month)
        }
        return NBLocalization.text("No stories")
    }

    static func deadCause(_ since: String?) -> String {
        if let month = month(since, short: false) {
            return String(format: NBLocalization.text("No stories since %@."), month)
        }
        return NBLocalization.text("It has never had a story.")
    }

    static func opTag(_ type: String) -> String {
        switch type {
        case "create": return NBLocalization.text("New folder")
        case "rename": return NBLocalization.text("Rename")
        case "nest": return NBLocalization.text("Nest")
        case "merge": return NBLocalization.text("Merge")
        default: return NBLocalization.text("Remove")
        }
    }

    static func opDetail(_ op: ReorganizeOp, folderName: (String?) -> String) -> String? {
        switch op.detailCode {
        case "inside": return String(format: NBLocalization.text("Inside %@"), folderName(op.detailFolderId))
        case "rename": return String(format: NBLocalization.text("“%1$@” becomes “%2$@”"), op.detailOld ?? "", op.detailNew ?? "")
        case "nest": return String(format: NBLocalization.text("Goes inside %@"), folderName(op.detailFolderId))
        case "merge": return String(format: NBLocalization.text("Into %@, then removed"), folderName(op.detailFolderId))
        default: return nil
        }
    }

    /// Why an op can't happen as things stand (op_blocked_sentence), or the reason under it.
    static func opBlocked(_ op: ReorganizeOp) -> String? {
        switch op.blockedCode {
        case nil: return nil
        case "not_empty":
            let count = op.blockedCount ?? 0
            return count == 0
                ? NBLocalization.text("Stays, because a folder inside it stays.")
                : NBLocalization.plural("Stays, because %@ sites stay in it.", groupedCount: count)
        case "empty": return NBLocalization.text("Nothing goes into this folder, so it won't be made.")
        case "name_taken": return NBLocalization.text("Another folder there already has this name.")
        case "folder_rejected": return NBLocalization.text("It needs a new folder you rejected.")
        default: return NBLocalization.text("This change doesn't fit with your other choices.")
        }
    }

    static func opReason(_ op: ReorganizeOp) -> String? {
        if let reason = op.reason, !reason.isEmpty { return reason }
        if op.type == "remove" { return NBLocalization.text("Nothing is left in this folder after the other changes.") }
        return nil
    }

    static func rejectLabel() -> String {
        NBLocalization.text("Reject")
    }

    static func deadActionLabel(_ action: String) -> String {
        switch action {
        case "mute": return NBLocalization.text("Mute")
        case "unsubscribe": return NBLocalization.text("Unsubscribe")
        default: return NBLocalization.text("Keep")
        }
    }

    static func deadGroupTitle(_ group: String) -> String {
        group == "failing" ? NBLocalization.text("Failing to fetch") : NBLocalization.text("No new stories")
    }

    static func deadSectionTitle(_ group: String, count: Int) -> String {
        group == "failing"
            ? NBLocalization.plural("Failing to fetch %@", groupedCount: count)
            : NBLocalization.plural("No new stories %@", groupedCount: count)
    }

    static func deadSplit(_ action: String, count: Int) -> String {
        switch action {
        case "mute": return NBLocalization.plural("%@ set to mute", groupedCount: count)
        case "unsubscribe": return NBLocalization.plural("%@ set to unsubscribe", groupedCount: count)
        default: return NBLocalization.plural("%@ set to keep", groupedCount: count)
        }
    }

    static func suggestSplit(add: Int, skip: Int) -> [String] {
        var parts: [String] = []
        if add > 0 { parts.append(NBLocalization.plural("%@ set to add", groupedCount: add)) }
        if skip > 0 { parts.append(NBLocalization.plural("%@ set to skip", groupedCount: skip)) }
        return parts
    }

    static func addStats(_ feed: ReorganizeSuggestedFeed) -> String {
        var parts: [String] = []
        if feed.subscribers > 0 { parts.append(NBLocalization.plural("%@ subscribers", groupedCount: feed.subscribers)) }
        if feed.storiesPerMonth > 0 { parts.append(NBLocalization.plural("%@ stories a month", groupedCount: feed.storiesPerMonth)) }
        return parts.joined(separator: " · ")
    }

    /// Why a suggested site can't be added (add_blocked_sentence).
    static func addBlocked(_ add: ReorganizeAdd) -> String {
        guard let code = add.blockedCode, code != "folder_rejected" else {
            return NBLocalization.text("It needs a new folder you rejected.")
        }
        return skipReason(code)
    }

    static func skipSiteLabel() -> String {
        NBLocalization.text("Skip this site")
    }

    static func suggestRoomSentence(room: Int?, adding: Int) -> String? {
        guard let room, adding > room else { return nil }
        if room == 0 { return NBLocalization.text("Your plan has no room for more sites, so these won't be added.") }
        return NBLocalization.plural("Your plan has room for %@ more sites.", groupedCount: room) + " "
            + NBLocalization.plural("%@ suggested sites will be left out.", groupedCount: adding - room)
    }

    static func previewMark(_ kind: String) -> String {
        switch kind {
        case "new_folder": return NBLocalization.text("New folder")
        case "new_icon": return NBLocalization.text("New icon")
        case "icon_skipped": return NBLocalization.text("Icon skipped")
        case "renamed": return NBLocalization.text("Renamed")
        case "locked": return lockedLabel()
        case "muted": return NBLocalization.text("Muted")
        default: return NBLocalization.text("Suggested")
        }
    }

    static func previewRenamed(old: String, new: String) -> String {
        String(format: NBLocalization.text("“%1$@” becomes “%2$@”"), old, new)
    }

    static func previewFrom(_ folder: String, copy: Bool) -> String {
        copy
            ? String(format: NBLocalization.text("Copy from %@"), folder)
            : String(format: NBLocalization.text("From %@"), folder)
    }

    static func previewOff(_ folders: [String]) -> String {
        String(format: NBLocalization.text("No longer in %@"), list(folders))
    }

    static func previewDeclined(_ declined: String) -> String {
        switch declined {
        case "add": return NBLocalization.text("Skipped", context: "a state shown on a site in the preview of the folders after applying: the reader turned down this suggested site, so it is not added")
        case "dead": return NBLocalization.text("Kept", context: "a state shown on a site in the preview of the folders after applying: the reader turned down muting this dead site, so it stays as it is")
        default: return NBLocalization.text("Staying", context: "a state shown on a site in the preview of the folders after applying: the reader turned down its move, so it stays in this folder")
        }
    }

    static func previewTurnDownLabel() -> String {
        NBLocalization.text("Turn down this change", context: "a button on a site in the preview of the folders after applying: turns down the change that brings or marks it")
    }

    static func previewFoot(_ preview: ReorganizePreview) -> [String] {
        var lines: [String] = []
        if preview.footUnsubscribed > 0 {
            lines.append(NBLocalization.plural("You unsubscribe from %@ dead sites", groupedCount: preview.footUnsubscribed))
        }
        if preview.footMerged > 0 {
            lines.append(NBLocalization.plural("%@ folders are merged into others", groupedCount: preview.footMerged))
        }
        if preview.footRemoved > 0 {
            lines.append(NBLocalization.plural("%@ empty folders are removed", groupedCount: preview.footRemoved))
        }
        return lines
    }

    static func emptyReview(hasItems: Bool) -> String {
        hasItems ? NBLocalization.text("Nothing matches this filter.") : NBLocalization.text("The AI found nothing to change.")
    }

    static func bothLegend() -> String {
        NBLocalization.text("These sites are set to stay in their old folder and are also offered to a new one. Pick where each should live.")
    }

    static func routeLabel(_ value: String) -> String {
        switch value {
        case "both": return NBLocalization.text("Both")
        case "stay": return NBLocalization.text("Stay")
        default: return NBLocalization.text("Move")
        }
    }

    static func moveDisabledTitle() -> String {
        NBLocalization.text("Its folder is locked to keep its sites.")
    }

    static func applyButton(_ approved: Int) -> String {
        NBLocalization.plural("Apply %@ changes", groupedCount: approved)
    }

    static func stillToDecide(_ open: Int) -> String {
        NBLocalization.plural("%@ still to decide. Anything left undecided stays as it is.", groupedCount: open)
    }

    static func archiveCallout() -> String {
        NBLocalization.text("Applying changes needs Premium Archive. Your decisions are saved and will be here after you upgrade.")
    }

    static func upgradeButton() -> String {
        NBLocalization.text("Upgrade to Premium Archive")
    }

    static func revisedAs(_ request: String) -> String {
        String(format: NBLocalization.text("Revised as you asked: “%@”"), request)
    }

    /// The revise box's error, with when the next revision is possible for the daily ceiling.
    static func reviseError(_ code: String, limit: Int?, nextDate: String?) -> String {
        if code == "daily_revisions", let limit {
            if let next = date(nextDate, withTime: true) {
                return NBLocalization.plural("You've made %2$@ revisions in the last day. The next one is available on %3$@.",
                                             count: limit, arguments: [count(limit), next])
            }
            return NBLocalization.plural("You've made %@ revisions in the last day.", groupedCount: limit)
        }
        return errorMessage(code)
    }

    // MARK: Confirm

    static func confirmTitle(_ approved: Int) -> String {
        NBLocalization.plural("Apply %@ changes?", groupedCount: approved)
    }

    static func confirmOpen(_ open: Int) -> String {
        NBLocalization.plural("%@ sites still have no decision and stay as they are.", groupedCount: open)
    }

    static func confirmUndoWindow() -> String {
        NBLocalization.plural("Your current folders are saved first, so this can be undone for %@ days.", groupedCount: undoDays)
    }

    /// What applying does, one line for each kind of change with anything in it. On the team's run (`team`) the
    /// team follows sites for everyone on it (ReorganizeTeam.swift).
    static func confirmLines(_ tally: ReorganizeTally, team: Bool = false) -> [ReorganizeSummaryLine] {
        if team {
            return confirmLines(tally).map { line in
                var line = line
                if line.kind == .unsubscribe {
                    line.text = NBLocalization.plural("The team stops following %@ dead sites", groupedCount: line.count)
                } else if line.kind == .add {
                    line.text = NBLocalization.plural("The team starts following %@ new sites", groupedCount: line.count)
                }
                return line
            }
        }
        return [
            ReorganizeSummaryLine(kind: .move, count: tally["moved"], text: NBLocalization.plural("%@ sites move to another folder", groupedCount: tally["moved"])),
            ReorganizeSummaryLine(kind: .copy, count: tally["copied"], text: NBLocalization.plural("%@ sites are added to a second folder", groupedCount: tally["copied"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["created"], text: NBLocalization.plural("%@ folders are added", groupedCount: tally["created"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["renamed"], text: NBLocalization.plural("%@ folders are renamed", groupedCount: tally["renamed"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["nested"], text: NBLocalization.plural("%@ folders move inside others", groupedCount: tally["nested"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["merged"], text: NBLocalization.plural("%@ folders are merged into others", groupedCount: tally["merged"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["removed"], text: NBLocalization.plural("%@ empty folders are removed", groupedCount: tally["removed"])),
            ReorganizeSummaryLine(kind: .mute, count: tally["muted"], text: NBLocalization.plural("%@ dead sites are muted", groupedCount: tally["muted"])),
            ReorganizeSummaryLine(kind: .unsubscribe, count: tally["unsubscribed"], text: NBLocalization.plural("You unsubscribe from %@ dead sites", groupedCount: tally["unsubscribed"])),
            ReorganizeSummaryLine(kind: .add, count: tally["added"], text: NBLocalization.plural("You subscribe to %@ new sites", groupedCount: tally["added"])),
            ReorganizeSummaryLine(kind: .folder, count: tally["icons"], text: NBLocalization.plural("%@ folders get a new icon", groupedCount: tally["icons"])),
        ].filter { $0.count > 0 }
    }

    static func unsubscribeWarning(_ count: Int) -> String {
        NBLocalization.plural("Unsubscribing from %@ dead sites can't be undone. Undo puts your folders back, but doesn't subscribe you again.",
                              groupedCount: count)
    }

    // MARK: Applied

    /// What the apply did. `team`, the team's name on the team's run, makes the adds and the suggested sites left out
    /// the team's (result_lines and skipped_add_lines in reader_organizer_ai.js).
    static func appliedLines(_ applied: ReorganizeApplied?, team: String? = nil) -> [ReorganizeSummaryLine] {
        let lines = applied?.lines ?? [:]
        let adds = applied?.skippedAdds ?? [:]
        func value(_ key: String) -> Int { lines[key] ?? 0 }
        func skipped(_ key: String) -> Int { adds[key] ?? 0 }
        if let team {
            return [
                ReorganizeSummaryLine(kind: .move, count: value("moved"), text: NBLocalization.plural("%@ sites moved to another folder", groupedCount: value("moved"))),
                ReorganizeSummaryLine(kind: .copy, count: value("copied"), text: NBLocalization.plural("%@ sites added to a second folder", groupedCount: value("copied"))),
                ReorganizeSummaryLine(kind: .folder, count: value("folders_created"), text: NBLocalization.plural("%@ folders added", groupedCount: value("folders_created"))),
                ReorganizeSummaryLine(kind: .folder, count: value("folders_changed"), text: NBLocalization.plural("%@ folders renamed or moved", groupedCount: value("folders_changed"))),
                ReorganizeSummaryLine(kind: .folder, count: value("folders_merged"), text: NBLocalization.plural("%@ folders merged into others", groupedCount: value("folders_merged"))),
                ReorganizeSummaryLine(kind: .folder, count: value("folders_removed"), text: NBLocalization.plural("%@ empty folders removed", groupedCount: value("folders_removed"))),
                ReorganizeSummaryLine(kind: .mute, count: value("muted"), text: NBLocalization.plural("%@ dead sites muted", groupedCount: value("muted"))),
                ReorganizeSummaryLine(kind: .unsubscribe, count: value("unsubscribed"), text: NBLocalization.plural("Unsubscribed from %@ dead sites", groupedCount: value("unsubscribed"))),
                ReorganizeSummaryLine(kind: .add, count: value("added"), text: NBLocalization.plural("The team started following %@ new sites", groupedCount: value("added"))),
                ReorganizeSummaryLine(kind: .folder, count: value("icons"), text: NBLocalization.plural("%@ folders got a new icon", groupedCount: value("icons"))),
                ReorganizeSummaryLine(kind: .skipped, count: skipped("site_limit"), text: NBLocalization.plural("%2$@ suggested sites weren't added because %3$@ has no room for more sites.",
                                                                                                                count: skipped("site_limit"), arguments: [count(skipped("site_limit")), team])),
                ReorganizeSummaryLine(kind: .skipped, count: skipped("already_subscribed"), text: NBLocalization.plural("%@ suggested sites weren't added because they're already in the team's folders.", groupedCount: skipped("already_subscribed"))),
                ReorganizeSummaryLine(kind: .skipped, count: skipped("unavailable"), text: NBLocalization.plural("%@ suggested sites weren't added because they can no longer be subscribed to.", groupedCount: skipped("unavailable"))),
                ReorganizeSummaryLine(kind: .skipped, count: skipped("locked"), text: NBLocalization.plural("%@ suggested sites weren't added because their folders are locked.", groupedCount: skipped("locked"))),
                ReorganizeSummaryLine(kind: .skipped, count: skipped("folder_changed"), text: NBLocalization.plural("%@ suggested sites weren't added because their folders are gone.", groupedCount: skipped("folder_changed"))),
            ].filter { $0.count > 0 }
        }
        return [
            ReorganizeSummaryLine(kind: .move, count: value("moved"), text: NBLocalization.plural("%@ sites moved to another folder", groupedCount: value("moved"))),
            ReorganizeSummaryLine(kind: .copy, count: value("copied"), text: NBLocalization.plural("%@ sites added to a second folder", groupedCount: value("copied"))),
            ReorganizeSummaryLine(kind: .folder, count: value("folders_created"), text: NBLocalization.plural("%@ folders added", groupedCount: value("folders_created"))),
            ReorganizeSummaryLine(kind: .folder, count: value("folders_changed"), text: NBLocalization.plural("%@ folders renamed or moved", groupedCount: value("folders_changed"))),
            ReorganizeSummaryLine(kind: .folder, count: value("folders_merged"), text: NBLocalization.plural("%@ folders merged into others", groupedCount: value("folders_merged"))),
            ReorganizeSummaryLine(kind: .folder, count: value("folders_removed"), text: NBLocalization.plural("%@ empty folders removed", groupedCount: value("folders_removed"))),
            ReorganizeSummaryLine(kind: .mute, count: value("muted"), text: NBLocalization.plural("%@ dead sites muted", groupedCount: value("muted"))),
            ReorganizeSummaryLine(kind: .unsubscribe, count: value("unsubscribed"), text: NBLocalization.plural("Unsubscribed from %@ dead sites", groupedCount: value("unsubscribed"))),
            ReorganizeSummaryLine(kind: .add, count: value("added"), text: NBLocalization.plural("Subscribed to %@ new sites", groupedCount: value("added"))),
            ReorganizeSummaryLine(kind: .folder, count: value("icons"), text: NBLocalization.plural("%@ folders got a new icon", groupedCount: value("icons"))),
            ReorganizeSummaryLine(kind: .skipped, count: skipped("site_limit"), text: NBLocalization.plural("%@ suggested sites weren't added because your plan has no room for more sites.", groupedCount: skipped("site_limit"))),
            ReorganizeSummaryLine(kind: .skipped, count: skipped("already_subscribed"), text: NBLocalization.plural("%@ suggested sites weren't added because you already follow them.", groupedCount: skipped("already_subscribed"))),
            ReorganizeSummaryLine(kind: .skipped, count: skipped("unavailable"), text: NBLocalization.plural("%@ suggested sites weren't added because they can no longer be subscribed to.", groupedCount: skipped("unavailable"))),
            ReorganizeSummaryLine(kind: .skipped, count: skipped("locked"), text: NBLocalization.plural("%@ suggested sites weren't added because their folders are locked.", groupedCount: skipped("locked"))),
            ReorganizeSummaryLine(kind: .skipped, count: skipped("folder_changed"), text: NBLocalization.plural("%@ suggested sites weren't added because their folders are gone.", groupedCount: skipped("folder_changed"))),
        ].filter { $0.count > 0 }
    }

    static func skippedHead(_ count: Int) -> String {
        NBLocalization.plural("%@ changes couldn't be made.", groupedCount: count)
    }

    /// A skipped change in words (skipped_title), from the names the server gives. On the team's proposal (`team`)
    /// a site no longer followed is one the team no longer follows.
    static func skippedTitle(_ item: ReorganizeSkippedItem, team: Bool = false) -> String {
        // A null folder name is the top level and "" a folder the proposal doesn't know
        // (proposal_folder_name in apps/reorganize/review.py).
        func folder(_ key: String) -> String {
            guard let name = item.names[key] ?? nil else { return topLevel() }
            return name.isEmpty ? NBLocalization.text("a folder") : name
        }
        func site(_ key: String) -> String {
            if let name = item.names[key] ?? nil { return name }
            return team ? NBLocalization.text("a site the team no longer follows") : NBLocalization.text("a site you no longer follow")
        }
        switch item.what {
        case "move": return String(format: NBLocalization.text("Move %1$@ to %2$@"), site("site"), folder("folder"))
        case "create": return String(format: NBLocalization.text("Add the folder %@"), folder("folder"))
        case "rename": return String(format: NBLocalization.text("Rename “%1$@” to “%2$@”"), folder("old"), (item.names["new"] ?? nil) ?? "")
        case "nest": return String(format: NBLocalization.text("Put %1$@ inside %2$@"), folder("folder"), folder("parent"))
        case "merge": return String(format: NBLocalization.text("Merge %1$@ into %2$@"), folder("folder"), folder("into"))
        case "remove": return String(format: NBLocalization.text("Remove the folder %@"), folder("folder"))
        case "unsubscribe": return String(format: NBLocalization.text("Unsubscribe from %@"), site("site"))
        case "mute": return String(format: NBLocalization.text("Mute %@"), site("site"))
        case "add": return String(format: NBLocalization.text("Add %1$@ to %2$@"), site("site"), folder("folder"))
        default: return NBLocalization.text("One of the proposed changes")
        }
    }

    /// Why plan.py skipped a change, from its reason code (skip_reason).
    static func skipReason(_ reason: String) -> String {
        switch reason {
        case "invalid": return NBLocalization.text("The proposal described it in a way that couldn't be applied.")
        case "folder_changed": return NBLocalization.text("A folder it needs was renamed, moved or deleted after the proposal was made.")
        case "feed_not_in_folder": return NBLocalization.text("The site was no longer where the proposal expected it.")
        case "locked": return NBLocalization.text("It involves a folder you locked.")
        case "name_taken": return NBLocalization.text("Another folder there already has this name.")
        case "would_cycle": return NBLocalization.text("It would have put a folder inside itself.")
        case "not_empty": return NBLocalization.text("The folder still had sites or folders in it, so it stayed.")
        case "folder_rejected": return NBLocalization.text("It needs a new folder you rejected.")
        case "already_subscribed": return NBLocalization.text("You already follow this site.")
        default: return NBLocalization.text("This change couldn't be made.")
        }
    }

    /// What an undo does (make_undo_question). Without a result, every line that could apply is said.
    static func undoLines(_ proposal: ReorganizeSummary) -> [String] {
        var lines = [
            NBLocalization.text("Your folders go back to how they were before this reorganization."),
            NBLocalization.text("Sites you've subscribed to since then stay."),
        ]
        if !proposal.hasResult || (proposal.resultMuted ?? 0) > 0 {
            lines.append(NBLocalization.text("Dead sites it muted are unmuted."))
        }
        if !proposal.hasResult {
            lines.append(NBLocalization.text("Sites it unsubscribed you from are not brought back."))
        } else if let unsubscribed = proposal.resultUnsubscribed, unsubscribed > 0 {
            lines.append(NBLocalization.plural("The %@ dead sites it unsubscribed you from are not brought back.", groupedCount: unsubscribed))
        }
        return lines
    }

    // MARK: Errors

    static func errorMessage(_ code: String) -> String {
        switch code {
        case "archive_required": return NBLocalization.text("Applying changes needs Premium Archive.")
        case "apply_not_ready": return NBLocalization.text("This proposal isn't ready to apply.")
        case "apply_failed": return NBLocalization.text("The changes couldn't be applied. Please try again.")
        case "not_applied": return NBLocalization.text("This reorganization isn't applied, so there's nothing to undo.")
        case "expired": return NBLocalization.plural("It's been more than %@ days, so this reorganization can no longer be undone.", groupedCount: undoDays)
        case "superseded": return NBLocalization.text("A later reorganization was applied, so this one can no longer be undone.")
        case "undo_failed": return NBLocalization.text("The reorganization couldn't be undone. Please try again.")
        case "no_api_key": return NBLocalization.text("The AI isn't available right now. Please try again later.")
        case "nothing_to_organize": return NBLocalization.text("There was nothing for the AI to organize. Open more of your folders, or choose Reorganize so it can add folders.")
        case "model_declined": return NBLocalization.text("The AI couldn't finish a proposal for your sites. Please try again.")
        case "model_failed": return NBLocalization.text("The AI had trouble answering. Please try again.")
        case "run_failed": return NBLocalization.text("Something went wrong while making the proposal. Please try again.")
        case "unchanged": return NBLocalization.text("That didn't change the proposal. Try saying it another way.")
        case "stalled": return NBLocalization.text("The proposal took too long and was stopped. Please try again.")
        case "already_applied": return NBLocalization.text("This proposal has already been applied.")
        case "already_running": return NBLocalization.text("A proposal is already being made.")
        case "monthly_limit": return NBLocalization.text("You've had this month's proposal.")
        case "daily_cap": return NBLocalization.text("You've reached today's limit on proposals.")
        case "unknown_level": return NBLocalization.text("Choose how much to change, then try again.")
        case "unknown_site_amount": return NBLocalization.text("Choose how many new sites to look for, then try again.")
        case "unknown_folder_size": return NBLocalization.text("Choose how many sites a folder can hold, then try again.")
        case "invalid_locks", "locks_failed": return NBLocalization.text("Your locked folders couldn't be saved. Please try again.")
        case "decisions_failed": return NBLocalization.text("Your last choice couldn't be saved, so this shows the choices that are saved. Please try again.")
        case "replaced": return NBLocalization.text("This proposal was replaced by a newer one.")
        case "not_ready": return NBLocalization.text("This proposal can't be changed right now.")
        case "not_found": return NBLocalization.text("This proposal couldn't be found.")
        case "empty_request": return NBLocalization.text("Say what the AI should change, then try again.")
        default: return NBLocalization.text("Something went wrong. Please try again.")
        }
    }

    // MARK: Growth prompt

    static func promptBody(_ sites: Int) -> String {
        NBLocalization.plural("Get a proposed set of folders for your %@ sites, then approve or reject each change.", groupedCount: sites)
    }
}

/// One line of the confirm and applied screens' summaries (make_summary in reader_organizer_ai.js).
struct ReorganizeSummaryLine: Equatable, Identifiable {
    enum Kind: Equatable {
        case move, copy, folder, mute, unsubscribe, add, skipped
    }

    var kind: Kind
    var count: Int
    var text: String

    var id: String { text }
}
