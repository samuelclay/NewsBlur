//
//  TeamActivityLog.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamActivityLog.swift: the team dialog's Activity tab, read from GET /team/activity (apps/team/views.py activity):
/// each entry the server logs (apps/team/models.py TeamActivity.log) as a sentence of its own, in the web's words
/// (media/js/newsblur/reader/reader_team.js activity_message), and which entries offer Undo.

/// One entry of the log (TeamActivity.canonical), with undoable on the bulk marks whose undo record still lasts.
struct TeamActivityEntry: Equatable, Identifiable {
    let id: Int
    let action: String
    let actor: String?
    let actorId: Int?
    let details: NSDictionary
    let date: Date?
    let undoable: Bool?

    init?(json: Any?) {
        guard let entry = json as? [String: Any], let id = TeamReadStatus.intValue(entry["id"]),
              let action = entry["action"] as? String else { return nil }
        self.id = id
        self.action = action
        self.actor = entry["actor"] as? String
        self.actorId = TeamReadStatus.intValue(entry["actor_id"])
        self.details = (entry["details"] as? [String: Any]).map { $0 as NSDictionary } ?? [:]
        self.date = TeamDialogDates.parse(entry["date"])
        self.undoable = (entry["undoable"] as? NSNumber)?.boolValue
    }

    var undoId: Int? { TeamReadStatus.intValue(details["undo_id"]) }

    /// A bulk read or unread itself, the entry Undo belongs to, rather than the entry saying it was undone, which names
    /// the same undo record (media/js/newsblur/common/team_read_status.js undo_entry).
    var isUndoEntry: Bool { TeamActivityLog.undoableActions.contains(action) && undoId != nil }

    /// Whether it offers Undo: the server says its undo record still lasts. Who may press it is the server's to decide.
    var offersUndo: Bool { isUndoEntry && undoable == true }

    /// The kind of mark it undoes, for what Undo says once done (TeamReadStatus.undoResult).
    var undoKind: String { action == "sites_marked_unread" ? "unread_days" : "read" }
}

/// A sentence with names in it: the translated format, its arguments, and which of them are names, set in bold.
struct TeamSentence: Equatable {
    enum Argument: Equatable {
        case name(String)
        case text(String)
        case count(Int)
    }

    let format: String
    let arguments: [Argument]

    private static let start = "\u{E000}"
    private static let end = "\u{E001}"

    var text: String { formatted(marking: false) }

    /// The sentence with each name in the bold font and the rest in the regular one.
    func attributed(regular: Font, bold: Font) -> AttributedString {
        var result = AttributedString()
        let pieces = formatted(marking: true).components(separatedBy: Self.start)
        for (index, piece) in pieces.enumerated() {
            if index == 0 {
                var plain = AttributedString(piece)
                plain.font = regular
                result += plain
                continue
            }
            let parts = piece.components(separatedBy: Self.end)
            var name = AttributedString(parts[0])
            name.font = bold
            result += name
            var rest = AttributedString(parts.dropFirst().joined(separator: Self.end))
            rest.font = regular
            result += rest
        }
        return result
    }

    private func formatted(marking: Bool) -> String {
        let values: [CVarArg] = arguments.map { argument in
            switch argument {
            case let .name(name): return marking ? Self.start + name + Self.end : name
            case let .text(text): return text
            case let .count(count): return NSNumber(value: count)
            }
        }
        return TeamReadStatus.plural(format, values)
    }
}

enum TeamActivityLog {
    /// The bulk marks Undo belongs to (apps/team/reads.py UNDOABLE_ACTIONS).
    static let undoableActions: Set<String> = ["sites_marked_read", "sites_marked_unread", "stories_marked_read"]

    /// What the Activity tab asks before it undoes a bulk mark (reader_team.js activity_undo_question): a mark unread
    /// comes back read, and a mark read of sites or of chosen stories comes back unread, but for what was read since.
    static func undoQuestion(_ entry: TeamActivityEntry) -> String {
        entry.action == "sites_marked_unread" ?
            NBLocalization.text("Undo this? Those stories are read again for everyone.") :
            NBLocalization.text("Undo this? Those stories are unread again for everyone, except any read since.")
    }

    /// The line over a member's log, which lists only the bulk marks of sites they see, for 7 days.
    static var memberIntro: String {
        NBLocalization.text("When a teammate marks the team's sites read or unread all at once, or a group of the team's stories read, it shows here for 7 days, and anyone on the team can undo it.")
    }

    static func emptyText(fullLog: Bool) -> String {
        fullLog ? NBLocalization.text("Nothing has happened on the team yet.") :
            NBLocalization.text("Nobody has marked the team's sites read or unread all at once in the last 7 days.")
    }

    /// One entry as a sentence. Changes staff make are said to be NewsBlur staff's, whoever on staff made them.
    /// viewerRole is the reader's role on the team: a member's log counts only the sites they see (apps/team/reads.py
    /// as_seen_by_member).
    static func sentence(_ entry: TeamActivityEntry, members: [TeamDialogMember], viewerRole: String) -> TeamSentence {
        let details = entry.details
        let actor = TeamSentence.Argument.name(entry.actor ?? NBLocalization.text("Someone"))
        func string(_ key: String) -> String? {
            (details[key] as? String).flatMap { $0.isEmpty ? nil : $0 }
        }
        func number(_ key: String) -> Int? { TeamReadStatus.intValue(details[key]) }
        func flag(_ key: String) -> Bool { (details[key] as? NSNumber)?.boolValue == true }
        func path(_ key: String) -> [String] { details[key] as? [String] ?? [] }
        // TeamActivityLog.swift: a team folder is logged by its titles below the team's top level folder
        // (apps/team/folder_edits.py) and named by its own title.
        func folder(_ titles: [String]) -> TeamSentence.Argument {
            .name(titles.last ?? NBLocalization.text("the team's top level folder"))
        }
        func named() -> String? {
            if let username = string("username") { return username }
            let userId = number("user_id")
            return members.first { $0.userId == userId }?.username
        }
        let teammate = TeamSentence.Argument.name(named() ?? NBLocalization.text("a teammate"))
        let site = TeamSentence.Argument.name(string("feed_title") ?? NBLocalization.text("a site"))
        let folderPath = path("folder_path")
        let parentPath = Array(folderPath.dropLast())
        let plan = TeamSentence.Argument.text(TeamDialogText.planName(string("plan")))
        func say(_ source: String, _ arguments: TeamSentence.Argument...) -> TeamSentence {
            TeamSentence(format: NBLocalization.text(source), arguments: arguments)
        }

        switch entry.action {
        case "folder_created":
            return parentPath.isEmpty ?
                say("%1$@ made the folder %2$@", actor, folder(folderPath)) :
                say("%1$@ made the folder %2$@ inside %3$@", actor, folder(folderPath), folder(parentPath))
        case "folder_renamed":
            return say("%1$@ renamed the folder %2$@ to %3$@", actor, folder(path("old_path")), folder(folderPath))
        case "folder_moved":
            return parentPath.isEmpty ?
                say("%1$@ moved the folder %2$@ to the team's top level folder", actor, folder(folderPath)) :
                say("%1$@ moved the folder %2$@ into %3$@", actor, folder(folderPath), folder(parentPath))
        case "folder_deleted":
            return say("%1$@ deleted the folder %2$@ and everything in it", actor, folder(folderPath))
        case "folder_audience_changed":
            return string("audience") == "chosen" ?
                say("%1$@ shared %2$@ with %3$@", actor, folder(folderPath), .name(path("usernames").joined(separator: ", "))) :
                say("%1$@ shared %2$@ with the whole team", actor, folder(folderPath))
        case "folder_assignees_changed":
            let usernames = path("usernames")
            return usernames.isEmpty ?
                say("%1$@ left %2$@ with nobody assigned", actor, folder(folderPath)) :
                say("%1$@ assigned %2$@ to %3$@", actor, .name(usernames.joined(separator: ", ")), folder(folderPath))
        case "folder_icon_changed":
            return string("icon_type") == "none" ?
                say("%1$@ took the icon off %2$@", actor, folder(folderPath)) :
                say("%1$@ changed the icon of %2$@", actor, folder(folderPath))
        case "folder_read_mode_changed":
            // TeamActivityLog.swift: apps/team/folder_edits.py set_folder_read_mode logs the mode the folder took.
            switch string("read_mode") {
            case "receipts": return say("%1$@ switched %2$@ to read receipts", actor, folder(folderPath))
            case "personal": return say("%1$@ switched %2$@ to personal read status", actor, folder(folderPath))
            default: return say("%1$@ switched %2$@ to shared read status", actor, folder(folderPath))
            }
        case "site_added":
            return say("%1$@ added %2$@ to %3$@", actor, site, folder(folderPath))
        case "site_removed":
            return say("%1$@ removed %2$@ from %3$@", actor, site, folder(folderPath))
        case "site_moved":
            return say("%1$@ moved %2$@ from %3$@ to %4$@", actor, site, folder(path("from_path")), folder(folderPath))
        // TeamActivityLog.swift: a team site's mute and name are the whole team's (apps/team/site_settings.py).
        case "site_muted":
            if let days = number("days"), days > 0 {
                return say("%2$@ muted %3$@ for the team for %1$@ days", .count(days), actor, site)
            }
            return say("%1$@ muted %2$@ for the team", actor, site)
        case "site_unmuted":
            return say("%1$@ unmuted %2$@ for the team", actor, site)
        case "site_renamed":
            if let title = string("title") {
                return say("%1$@ renamed %2$@ to %3$@", actor, site, .name(title))
            }
            return say("%1$@ renamed %2$@", actor, site)
        // TeamActivityLog.swift: Move to team (apps/team/move_to_team.py) logs where the folder or site went, never
        // what it was called among the person's own folders.
        case "moved_to_team":
            if string("kind") == "site" {
                return say("%1$@ moved their site %2$@ into %3$@", actor, site, folder(folderPath))
            }
            if flag("joined") {
                return say("%1$@ moved one of their folders into %2$@", actor, folder(folderPath))
            }
            return say("%1$@ moved their folder %2$@ to the team", actor, folder(folderPath))
        case "team_created":
            return say("%1$@ started the team as %2$@, on %3$@", actor, .name(string("name") ?? ""), plan)
        case "team_renamed":
            return say("%1$@ renamed the team from %2$@ to %3$@", actor, .name(string("old_name") ?? ""), .name(string("name") ?? ""))
        case "invite_sent":
            let email = TeamSentence.Argument.name(string("email") ?? "")
            return string("role") == "manager" ?
                say("%1$@ invited %2$@ as a manager", actor, email) :
                say("%1$@ invited %2$@ as a member", actor, email)
        case "invite_revoked":
            return say("%1$@ cancelled the invite to %2$@", actor, .name(string("email") ?? ""))
        case "join_link_created":
            return flag("replaced") ?
                say("%@ made a new join link and turned off the old one", actor) :
                say("%@ made a join link", actor)
        case "join_link_revoked":
            return say("%@ turned off the join link", actor)
        case "member_joined":
            if string("via") == "link" { return say("%@ joined with the join link", actor) }
            return string("role") == "manager" ?
                say("%@ joined from an email invite, as a manager", actor) :
                say("%@ joined from an email invite", actor)
        case "member_left":
            return say("%@ left the team", actor)
        case "member_removed":
            return say("%1$@ removed %2$@", actor, teammate)
        case "role_changed":
            return string("role") == "manager" ?
                say("%1$@ made %2$@ a manager", actor, teammate) :
                say("%1$@ made %2$@ a member", actor, teammate)
        case "transfer_requested":
            return say("%1$@ asked %2$@ to take over the team", actor, teammate)
        case "transfer_cancelled":
            return named() == nil ?
                say("%@ cancelled the request to take over the team", actor) :
                say("%1$@ cancelled the request for %2$@ to take over the team", actor, teammate)
        case "transfer_declined":
            return say("%@ declined to take over the team", actor)
        case "transfer_expired":
            return named() == nil ?
                say("The request to take over the team ran out") :
                say("The request for %@ to take over the team ran out", teammate)
        case "ownership_transferred":
            return say("%1$@ handed the team over to %2$@", actor, teammate)
        // TeamActivityLog.swift: the team's owner sets its maximum size, and so can staff (apps/team/models.py
        // Team.set_seat_limit). Someone on the team is named; staff, or an owner who has since left, are not.
        case "seat_limit_changed":
            let limit = TeamSentence.Argument.text(TeamReadStatus.countText(number("seat_limit") ?? 0))
            let lowered = (number("seat_limit") ?? 0) < (number("old_seat_limit") ?? 0)
            if entry.actor != nil, let actorId = entry.actorId, members.contains(where: { $0.userId == actorId }) {
                return lowered ?
                    say("%1$@ lowered the team's maximum size to %2$@", actor, limit) :
                    say("%1$@ raised the team's maximum size to %2$@", actor, limit)
            }
            return lowered ?
                say("The team's maximum size was lowered to %@", limit) :
                say("The team's maximum size was raised to %@", limit)
        case "plan_changed":
            return say("The team was moved to %@ by NewsBlur staff", plan)
        case "comp_started":
            return say("NewsBlur staff made the team's %@ plan free", plan)
        case "comp_ended":
            return say("NewsBlur staff ended the team's free plan")
        case "team_deactivated":
            return say("The team's plan ended, and everyone went back to their own plan")
        case "team_activated":
            return say("The team's plan started again")
        // TeamActivityLog.swift: a bulk read or unread of team sites (apps/team/reads.py) names its site when it
        // changed one, and otherwise counts them.
        case "sites_marked_read":
            if string("feed_title") != nil { return say("%1$@ marked %2$@ as read", actor, site) }
            return say("%2$@ marked %1$@ team sites as read", .count(number("sites") ?? 0), actor)
        case "sites_marked_unread":
            if string("feed_title") != nil { return say("%1$@ marked recent stories in %2$@ as unread", actor, site) }
            return say("%2$@ marked recent stories in %1$@ team sites as unread", .count(number("sites") ?? 0), actor)
        // TeamActivityLog.swift: a mark of chosen team stories, as a group of a list in relevance order marks them
        // (apps/team/reads.py TeamBulkRead.mark_stories_read). For a member both counts are of the sites they see.
        case "stories_marked_read":
            let stories = number("stories") ?? 0
            if string("feed_title") != nil {
                return say("%2$@ marked %1$@ stories in %3$@ as read", .count(stories), actor, site)
            }
            if let sites = number("sites"), sites > 0 {
                return say("%1$@ marked %2$@ in %3$@ as read", actor,
                           .text(TeamReadStatus.plural(NBLocalization.text("%@ stories"), [NSNumber(value: stories)])),
                           .text(TeamReadStatus.plural(NBLocalization.text("%@ team sites"), [NSNumber(value: sites)])))
            }
            return say("%@ marked chosen team stories as read", actor)
        case "sites_read_undone":
            let kind = string("kind")
            let sites = number("sites") ?? 0
            let left = number("left") ?? 0
            if string("feed_title") != nil {
                if kind == "unread_days" { return say("%1$@ undid marking recent stories in %2$@ as unread", actor, site) }
                if kind == "read_stories" { return say("%1$@ undid marking stories in %2$@ as read", actor, site) }
                return say("%1$@ undid marking %2$@ as read", actor, site)
            }
            if sites > 0 {
                if kind == "unread_days" {
                    return say("%2$@ undid marking recent stories in %1$@ team sites as unread", .count(sites), actor)
                }
                if kind == "read_stories" {
                    return say("%2$@ undid marking stories in %1$@ team sites as read", .count(sites), actor)
                }
                return say("%2$@ undid marking %1$@ team sites as read", .count(sites), actor)
            }
            if viewerRole == "member" && left > 0 {
                // TeamActivityLog.swift: for a member, sites and left count only the sites they see, so an undo that
                // put back only sites they don't see says what it did to theirs: nothing, since each had changed again.
                return kind == "unread_days" ?
                    say("%2$@ undid marking recent stories unread, but the %1$@ team sites you see had changed again since, so they stayed as they were",
                        .count(left), actor) :
                    say("%2$@ undid a mark as read, but the %1$@ team sites you see were read again since, so they stayed read",
                        .count(left), actor)
            }
            return say("%@ tried to undo a change to what was read, but every site had changed again since", actor)
        // TeamActivityLog.swift: how long a folder can go unread before Coverage calls it out (apps/team/coverage.py).
        case "coverage_stale_days_changed":
            if let days = number("days"), days > 0 {
                return say("%2$@ set Coverage to call out folders nobody has read in %1$@ days", .count(days), actor)
            }
            return say("%@ changed when Coverage calls out folders nobody has read", actor)
        // TeamActivityLog.swift: a teammate reset what relevance learned for the team's folders (apps/team/relevance.py).
        case "relevance_reset":
            return say("%@ reset what relevance had learned for the team", actor)
        // TeamActivityLog.swift: the owner or a manager let members edit the team's folders, or stopped them
        // (apps/team/models.py Team.set_members_edit_folders).
        case "members_edit_folders_changed":
            return flag("allowed") ?
                say("%@ let members edit the team's folders", actor) :
                say("%@ stopped members from editing the team's folders", actor)
        default:
            return entry.actor == nil ? say("The team was changed") : say("%@ changed the team", actor)
        }
    }
}
