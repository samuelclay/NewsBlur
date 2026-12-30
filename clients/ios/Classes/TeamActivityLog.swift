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

/// One entry of the log (TeamActivity.canonical), with undoable on the bulk marks whose undo record still lasts, and on
/// the owner's and managers' entries of the team's reorganization with AI, with its last day (undo_until).
struct TeamActivityEntry: Equatable, Identifiable {
    let id: Int
    let action: String
    let actor: String?
    let actorId: Int?
    let details: NSDictionary
    let date: Date?
    let undoable: Bool?
    /// The last moment an AI reorganization of the team's folders can be undone, read as UTC like every Activity date;
    /// nil once it can't be.
    let undoUntil: Date?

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
        self.undoUntil = TeamDialogDates.parse(entry["undo_until"])
    }

    /// The team's reorganization an AI reorganization entry names, which its Undo undoes (details.reorganization_id).
    var reorganizationId: Int? { TeamReadStatus.intValue(details["reorganization_id"]) }

    /// An apply of the team's reorganization with AI, the entry its Undo belongs to, rather than the entry saying it was
    /// undone (reader_team.js reorganize_undo_entry).
    var isReorganizeEntry: Bool { action == TeamReorganize.appliedAction && reorganizationId != nil }

    /// Whether the server says that reorganization can be undone now, which it says of one entry on the team at most.
    /// Who may press Undo is the dialog's to decide (TeamDialogModel.offersReorganizeUndo).
    var reorganizeUndoable: Bool { isReorganizeEntry && undoable == true }

    /// What its Undo sends: the reorganization it names (POST /team/undo_reorganize), or nil for any other entry.
    var reorganizeUndo: TeamDialogChange? {
        isReorganizeEntry ? reorganizationId.map { .undoReorganize(reorganizationId: $0) } : nil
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

/// A sentence with names in it: the translated format, its arguments, and which of them are names, set in bold. The
/// sentences in following come after it, each whole and with no names, as an undo of the team's reorganization says what
/// it replaced and what it couldn't put back.
struct TeamSentence: Equatable {
    enum Argument: Equatable {
        case name(String)
        case text(String)
        case count(Int)
    }

    let format: String
    let arguments: [Argument]
    var following: [String] = []
    /// Whether the sentence ends with a full stop in the reader's language, as an entry's own sentence must once
    /// sentences follow it (a rule's team channels after a rule entry, which reads without one alone).
    var ends = false

    private static let start = "\u{E000}"
    private static let end = "\u{E001}"

    var text: String { ([formatted(marking: false)] + following).joined(separator: " ") }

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
        for sentence in following {
            var plain = AttributedString(" " + sentence)
            plain.font = regular
            result += plain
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
        let sentence = TeamReadStatus.plural(format, values)
        return ends ? String(format: NBLocalization.text("%@."), sentence) : sentence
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

    /// The line over a member's log, which lists the changes to the notifications of the folders they get and of
    /// their sites, and the bulk marks of sites they see, for 7 days (apps/team/views.py activity).
    static var memberIntro: String {
        NBLocalization.text("Changes to the notifications of the folders you get, and of their sites, show here. When a teammate marks the team's sites read or unread all at once, or a group of the team's stories read, it shows here for 7 days, and anyone on the team can undo it.")
    }

    static func emptyText(fullLog: Bool) -> String {
        fullLog ? NBLocalization.text("Nothing has happened on the team yet.") :
            NBLocalization.text("Nobody has changed the notifications of the folders you get, and nobody has marked the team's sites read or unread all at once in the last 7 days.")
    }

    /// The place of a notification rule an entry names (apps/team/notify_edits.py _place_details): a team site by its
    /// title, or a team folder by its own title.
    static func notificationPlace(_ details: NSDictionary) -> String {
        if TeamReadStatus.intValue(details["feed_id"]) != nil {
            return (details["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? NBLocalization.text("a site")
        }
        let path = (details["folder_path"] as? [Any] ?? []).compactMap { $0 as? String }
        return path.last ?? NBLocalization.text("the team's top level folder")
    }

    /// One of the team's notification limits at a number, as a phrase (reader_team.js notification_limit_phrase).
    static func limitPhrase(_ name: String, _ count: Int) -> String {
        let source: String
        switch name {
        case "notify_hourly_limit": source = NBLocalization.text("%@ team notifications an hour for each teammate")
        case "notify_fetch_limit": source = NBLocalization.text("%@ stories per site per check for each teammate")
        case "source_hourly_limit": source = NBLocalization.text("%@ stories an hour sent at once from each rule")
        case "channel_hourly_limit": source = NBLocalization.text("%@ channel posts an hour")
        default: source = NBLocalization.text("%@ channel posts per site per check")
        }
        return TeamReadStatus.plural(source, [NSNumber(value: count)])
    }

    /// The day a rule was made required, in the reader's zone and language, without its year (reader_team.js
    /// notification_day).
    static func notificationDay(_ date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: TeamReadStatus.language + "@numbers=latn")
        formatter.timeZone = timeZone
        formatter.setLocalizedDateFormatFromTemplate("MMMMd")
        return formatter.string(from: date)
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
        // TeamActivityLog.swift: someone a reorganize entry names in its details, {user_id, username}, or nil for an
        // account deleted since.
        func person(_ key: String) -> (userId: Int?, username: String)? {
            guard let person = details[key] as? [String: Any], let username = person["username"] as? String,
                  !username.isEmpty else { return nil }
            return (TeamReadStatus.intValue(person["user_id"]), username)
        }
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
        // TeamActivityLog.swift: the names a detail lists, such as a rule's team channels, joined as a list, or nil for
        // none.
        func names(_ key: String) -> String? {
            let list = (details[key] as? [Any] ?? []).compactMap { ($0 as? String).flatMap { $0.isEmpty ? nil : $0 } }
            return list.isEmpty ? nil : TeamReadStatus.listNames(list)
        }
        // TeamActivityLog.swift: a removed channel's places (apps/team/channel_edits.py), each folder or site whose rule
        // posted there, and those whose rule went with it, since it sent to nobody and posted nowhere else.
        func places(_ key: String) -> (all: [String], gone: [String]) {
            var all: [String] = []
            var gone: [String] = []
            for case let place as [String: Any] in details[key] as? [Any] ?? [] {
                let name = notificationPlace(place as NSDictionary)
                all.append(name)
                if (place["rule_deleted"] as? NSNumber)?.boolValue == true { gone.append(name) }
            }
            return (all, gone)
        }
        // TeamActivityLog.swift: a channel by its name and a Slack workspace by its name in Slack ("the Harbor Dispatch
        // Slack"), never an address. Every such entry carries its name; one that doesn't still reads as a sentence.
        let channel = TeamSentence.Argument.name(string("name") ?? NBLocalization.text("a channel"))
        let workspace = TeamSentence.Argument.name(string("name") ?? NBLocalization.text("team's"))
        // TeamActivityLog.swift: single sign-on names a domain as a person reads it (details.name, apps/team/sso_domains.py
        // and sso_people.py) and its provider by its issuer's host (apps/team/sso_connection.py), never an address, a
        // client id or anything of a secret.
        let domain = string("name").map { TeamSentence.Argument.name($0) }
        let host = string("issuer_host").map { TeamSentence.Argument.text($0) }
        // TeamActivityLog.swift: what an entry reads as when the app doesn't know its action, or a domain entry names no
        // domain: who changed the team, or that it changed.
        func unknown() -> TeamSentence {
            entry.actor == nil ? say("The team was changed") : say("%@ changed the team", actor)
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
        // TeamActivityLog.swift: rules counts the notification rules that went with the folder: its own, those of the
        // folders inside it, and those of its sites no other team folder holds (apps/team/folder_edits.py).
        case "folder_deleted":
            if let rules = number("rules"), rules > 0 {
                return say("%2$@ deleted the folder %3$@ and everything in it, including %1$@ notification rules",
                           .count(rules), actor, folder(folderPath))
            }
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
        // TeamActivityLog.swift: rules is set when the site's notification rule went with it, out of the last team
        // folder that held it (apps/team/sites.py remove_site_rules).
        case "site_removed":
            if let rules = number("rules"), rules > 0 {
                return say("%1$@ removed %2$@ from %3$@. Its notification rule went with it, since no other team folder holds it.",
                           actor, site, folder(folderPath))
            }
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
            // TeamActivityLog.swift: a first sign in through the team's provider (apps/team/sso_people.py).
            if string("via") == "sso" { return say("%@ joined with single sign-on", actor) }
            return string("role") == "manager" ?
                say("%@ joined from an email invite, as a manager", actor) :
                say("%@ joined from an email invite", actor)
        // TeamActivityLog.swift: a leave or a removal that closed an account the team's single sign-on made says so
        // (apps/team/sso_accounts.py close_account adds account_closed, and leaves it out otherwise).
        case "member_left":
            return flag("account_closed") ?
                say("%@ left the team and their account was closed", actor) :
                say("%@ left the team", actor)
        // TeamActivityLog.swift: a seat the team's directory ended is logged with no actor and via scim
        // (apps/team/scim.py).
        case "member_removed":
            if string("via") == "scim" {
                return flag("account_closed") ?
                    say("Your directory removed %@ and their account was closed", teammate) :
                    say("Your directory removed %@", teammate)
            }
            return flag("account_closed") ?
                say("%1$@ removed %2$@ and their account was closed", actor, teammate) :
                say("%1$@ removed %2$@", actor, teammate)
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
        // TeamActivityLog.swift: staff helping someone whose account the team's single sign-on closed
        // (apps/team/sso_recovery.py staff_send_closed_sites and staff_open_closed_account), naming the account alone.
        case "staff_sent_closed_sites":
            return say("NewsBlur staff sent %@ the sites of their closed account", teammate)
        case "staff_opened_closed_account":
            return say("NewsBlur staff opened %@'s closed account", teammate)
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
        // TeamActivityLog.swift: an apply of the team's reorganization with AI (apps/team/reorganize.py ACTION), which
        // only the owner and managers are given: what it changed, from its counts that aren't 0, in the order the web
        // lists them (TeamReorganize.changePhrases), and whose proposal it was when someone other than the applier made
        // it. made_by is null for an account deleted since.
        case TeamReorganize.appliedAction:
            // TeamActivityLog.swift: and the notification rules it moved to the folder a merged folder went into, or
            // removed with a folder or site that left (apps/team/reorganize.py), which only this entry counts.
            var changes = TeamReorganize.changePhrases(details)
            if let moved = number("rules_moved"), moved > 0 {
                changes.append(TeamReadStatus.plural(NBLocalization.text("%@ notification rules moved with their folders"),
                                                     [NSNumber(value: moved)]))
            }
            if let removed = number("rules_removed"), removed > 0 {
                changes.append(TeamReadStatus.plural(NBLocalization.text("%@ notification rules removed"), [NSNumber(value: removed)]))
            }
            let maker = person("made_by")
            let byOther = maker != nil && maker?.userId != entry.actorId
            if changes.isEmpty {
                return byOther ?
                    say("%1$@ applied an AI reorganization of the team's folders that %2$@ proposed, and nothing changed",
                        actor, .name(maker?.username ?? "")) :
                    say("%@ applied an AI reorganization of the team's folders, and nothing changed", actor)
            }
            let list = TeamSentence.Argument.text(TeamReorganize.listChanges(changes))
            return byOther ?
                say("%1$@ reorganized the team's folders with AI, from a proposal %2$@ made: %3$@",
                    actor, .name(maker?.username ?? ""), list) :
                say("%1$@ reorganized the team's folders with AI: %2$@", actor, list)
        // TeamActivityLog.swift: an undo of the team's reorganization (apps/team/reorganize.py UNDO_ACTION): whose it
        // was, the undoer's own or someone else's, or an account deleted since, and then, each in a sentence of its own,
        // how many changes teammates made since it replaced and how many it couldn't put back.
        case TeamReorganize.undoneAction:
            let applier = person("applied_by")
            let own = applier != nil && applier?.userId == entry.actorId
            var sentence = own ?
                say("%@ undid the AI reorganization of the team's folders they had applied.", actor) :
                applier.map { say("%1$@ undid %2$@'s AI reorganization of the team's folders.", actor, .name($0.username)) } ??
                say("%@ undid an AI reorganization of the team's folders.", actor)
            if let replaced = number("replaced"), replaced > 0 {
                sentence.following.append(TeamReadStatus.plural(
                    NBLocalization.text("It replaced %@ changes teammates made since."), [NSNumber(value: replaced)]))
            }
            if let left = number("left"), left > 0 {
                sentence.following.append(TeamReadStatus.plural(
                    NBLocalization.text("%@ changes couldn't be put back."), [NSNumber(value: left)]))
            }
            // TeamActivityLog.swift: the notification rules teammates made since on sites the reorganization had added,
            // which went with those sites out of the team's folders (apps/team/reorganize.py _end_added).
            if let removed = number("rules_removed"), removed > 0 {
                sentence.following.append(TeamReadStatus.plural(
                    NBLocalization.text("It removed %@ notification rules teammates made since on sites it took out of the team's folders."),
                    [NSNumber(value: removed)]))
            }
            return sentence
        // TeamActivityLog.swift: a change to the team's notification rules (apps/team/notify_edits.py), whose place is a
        // team folder, logged by its titles below the team's top level folder, or a team site.
        case "notification_rule_created":
            let place = TeamSentence.Argument.name(notificationPlace(details))
            var sentence: TeamSentence
            switch string("trigger") {
            case "off": sentence = say("%1$@ turned off the notifications for %2$@", actor, place)
            case "every":
                sentence = flag("required") ? say("%1$@ turned on required notifications for every new story in %2$@", actor, place) :
                    say("%1$@ turned on notifications for every new story in %2$@", actor, place)
            case "focus":
                sentence = flag("required") ? say("%1$@ turned on required notifications for Focus stories in %2$@", actor, place) :
                    say("%1$@ turned on notifications for Focus stories in %2$@", actor, place)
            default: sentence = say("%1$@ set the notifications for %2$@", actor, place)
            }
            // TeamActivityLog.swift: the names of the team channels the new rule posts to (apps/team/notify_edits.py).
            if let added = names("channels_added") {
                sentence.following.append(String(format: NBLocalization.text("They also post to %@."), added))
            }
            sentence.ends = !sentence.following.isEmpty
            return sentence
        case "notification_rule_changed":
            // TeamActivityLog.swift: changes holds [before, after] of each setting that changed, apart from required,
            // which is an entry of its own; channel_ids is among them when its team channels changed.
            let place = TeamSentence.Argument.name(notificationPlace(details))
            let changes = details["changes"] as? [String: Any] ?? [:]
            let changed = Set(changes.keys)
            func only(_ fields: Set<String>) -> Bool { !changed.isEmpty && changed.isSubset(of: fields) }
            var sentence: TeamSentence
            switch ((changes["trigger"] as? [Any])?.last as? String) {
            case "off": sentence = say("%1$@ turned off the notifications for %2$@", actor, place)
            case "every": sentence = say("%1$@ changed the notifications for %2$@ to every new story", actor, place)
            case "focus": sentence = say("%1$@ changed the notifications for %2$@ to Focus stories", actor, place)
            default:
                if only(["phone", "browser", "email", "channel_ids"]) {
                    sentence = say("%1$@ changed how the notifications for %2$@ are sent", actor, place)
                } else if only(["audience", "user_ids"]) {
                    sentence = say("%1$@ changed who gets the notifications for %2$@", actor, place)
                } else if only(["frequency"]) {
                    sentence = say("%1$@ changed how often the notifications for %2$@ are sent", actor, place)
                } else {
                    sentence = say("%1$@ changed the notifications for %2$@", actor, place)
                }
            }
            // TeamActivityLog.swift: the names of the team channels the change added and took away, never an address.
            if let added = names("channels_added") {
                sentence.following.append(String(format: NBLocalization.text("They now also post to %@."), added))
            }
            if let removed = names("channels_removed") {
                sentence.following.append(String(format: NBLocalization.text("They no longer post to %@."), removed))
            }
            sentence.ends = !sentence.following.isEmpty
            return sentence
        case "notification_rule_required":
            return say("%1$@ made the notifications for %2$@ required", actor, .name(notificationPlace(details)))
        // TeamActivityLog.swift: making a rule optional, or removing one that was required, keeps who had made it
        // required and when, null for an account deleted since.
        case "notification_rule_optional", "notification_rule_deleted":
            let place = TeamSentence.Argument.name(notificationPlace(details))
            let optional = entry.action == "notification_rule_optional"
            let requiredBy = person("required_by")?.username
            let requiredOn = TeamDialogDates.parse(details["required_date"]).map { notificationDay($0) }
            if !optional, !flag("required") { return say("%1$@ removed the notifications for %2$@", actor, place) }
            if let requiredBy, let requiredOn {
                return optional ?
                    say("%1$@ made the notifications for %2$@ optional. %3$@ had made them required on %4$@.", actor, place,
                        .name(requiredBy), .text(requiredOn)) :
                    say("%1$@ removed the required notifications for %2$@. %3$@ had made them required on %4$@.", actor, place,
                        .name(requiredBy), .text(requiredOn))
            }
            if let requiredBy {
                return optional ?
                    say("%1$@ made the notifications for %2$@ optional. %3$@ had made them required.", actor, place, .name(requiredBy)) :
                    say("%1$@ removed the required notifications for %2$@. %3$@ had made them required.", actor, place, .name(requiredBy))
            }
            return optional ? say("%1$@ made the notifications for %2$@ optional", actor, place) :
                say("%1$@ removed the required notifications for %2$@", actor, place)
        // TeamActivityLog.swift: the owner's change of the team's notification limits (apps/team/notify_edits.py
        // set_limits): each limit changed, with the number in force before and after and whether it went back to
        // NewsBlur's default.
        case "notification_limits_changed":
            let all = details["limits"] as? [String: Any] ?? [:]
            let limits: [(name: String, old: Int?, new: Int, toDefault: Bool)] = TeamNotifyRules.allLimits.compactMap { name in
                guard let change = all[name] as? [String: Any], let value = TeamReadStatus.intValue(change["new"]) else { return nil }
                return (name, TeamReadStatus.intValue(change["old"]), value, (change["default"] as? NSNumber)?.boolValue == true)
            }
            if limits.count == 1, let limit = limits.first {
                let phrase = TeamSentence.Argument.text(limitPhrase(limit.name, limit.new))
                if limit.toDefault { return say("%1$@ put the team's notification limit back to the default of %2$@", actor, phrase) }
                if let old = limit.old, limit.new < old { return say("%1$@ lowered the team's notification limit to %2$@", actor, phrase) }
                return say("%1$@ raised the team's notification limit to %2$@", actor, phrase)
            }
            if !limits.isEmpty {
                return say("%1$@ changed the team's notification limits to %2$@", actor,
                           .text(TeamReorganize.listChanges(limits.map { limitPhrase($0.name, $0.new) })))
            }
            return say("%@ changed the team's notification limits", actor)
        // TeamActivityLog.swift: a test notification sent to teammates (apps/team/notify_test_send.py), with the
        // usernames it went to, which leave out anyone skipped at their limit.
        case "notification_test_sent":
            let usernames = (details["usernames"] as? [Any] ?? []).compactMap { ($0 as? String).flatMap { $0.isEmpty ? nil : $0 } }
            if flag("everyone") { return say("%@ sent a test notification to everyone on the team", actor) }
            if usernames.isEmpty { return say("%@ sent a test notification to teammates", actor) }
            return say("%1$@ sent a test notification to %2$@", actor, .name(TeamReadStatus.listNames(usernames)))
        // TeamActivityLog.swift: the team's channels (contract section 10, "Activity entries"; apps/team/channel_edits.py,
        // channel_posts.py), each named by its name and kind.
        case "channel_added":
            return string("kind") == "slack" ? say("%1$@ added %2$@ in Slack", actor, channel) : say("%1$@ added the webhook %2$@", actor, channel)
        case "channel_renamed":
            guard let old = string("old_name") else { return say("%1$@ renamed the channel %2$@", actor, channel) }
            return say("%1$@ renamed the channel %2$@ to %3$@", actor, .name(old), channel)
        case "channel_reconnected":
            return say("%1$@ gave %2$@ a new address", actor, channel)
        case "channel_secret_rolled":
            return say("%1$@ made a new signing secret for %2$@", actor, channel)
        case "channel_test_sent":
            return say("%1$@ sent a test post to %2$@", actor, channel)
        case "channel_resumed":
            return say("%1$@ turned posts to %2$@ back on", actor, channel)
        case "channel_removed":
            let slack = string("kind") == "slack"
            let (stopped, went) = places("places")
            if !went.isEmpty {
                return slack ?
                    say("%1$@ removed %2$@ in Slack. %3$@ stopped posting there, and the notifications for %4$@ went with it.", actor, channel,
                        .name(TeamReadStatus.listNames(stopped)), .name(TeamReadStatus.listNames(went))) :
                    say("%1$@ removed the webhook %2$@. %3$@ stopped posting there, and the notifications for %4$@ went with it.", actor, channel,
                        .name(TeamReadStatus.listNames(stopped)), .name(TeamReadStatus.listNames(went)))
            }
            if !stopped.isEmpty {
                return slack ?
                    say("%1$@ removed %2$@ in Slack. %3$@ stopped posting there.", actor, channel, .name(TeamReadStatus.listNames(stopped))) :
                    say("%1$@ removed the webhook %2$@. %3$@ stopped posting there.", actor, channel, .name(TeamReadStatus.listNames(stopped)))
            }
            return slack ? say("%1$@ removed %2$@ in Slack", actor, channel) : say("%1$@ removed the webhook %2$@", actor, channel)
        // TeamActivityLog.swift: a channel NewsBlur paused, with no actor: its address answered that it is gone, every
        // post to it failed for days, or Slack refused its posts.
        case "channel_broken":
            switch string("reason") {
            case "gone": return say("Posts to %@ were paused because its address answered that it is gone", channel)
            case "not_in_channel": return say("Posts to %@ were paused because NewsBlur was removed from the private channel in Slack", channel)
            case "missing": return say("Posts to %@ were paused because Slack can't find the channel any more", channel)
            case "archived": return say("Posts to %@ were paused because the channel was archived in Slack", channel)
            case "restricted": return say("Posts to %@ were paused because Slack doesn't let apps post there", channel)
            case "missing_scope": return say("Posts to %@ were paused until someone reconnects Slack", channel)
            default:
                return say("Posts to %2$@ were paused after every post to it failed for %1$@ days", .count(max(1, number("days") ?? 3)), channel)
            }
        // TeamActivityLog.swift: a team's Slack workspaces (apps/team/slack_edits.py), each named by its name in Slack.
        case "slack_connected":
            return say("%1$@ connected the %2$@ Slack", actor, workspace)
        case "slack_reconnected":
            return say("%1$@ reconnected the %2$@ Slack", actor, workspace)
        case "slack_disconnected":
            let channels = (details["channels"] as? [Any] ?? []).compactMap { ($0 as? String).flatMap { $0.isEmpty ? nil : $0 } }
            let (stopped, went) = places("places")
            guard !channels.isEmpty else { return say("%1$@ disconnected the %2$@ Slack", actor, workspace) }
            let count = TeamSentence.Argument.count(channels.count)
            let named = TeamSentence.Argument.name(TeamReadStatus.listNames(channels))
            if !went.isEmpty {
                return say("%2$@ disconnected the %3$@ Slack and its channels %4$@. %5$@ stopped posting there, and the notifications for %6$@ went with it.",
                           count, actor, workspace, named, .name(TeamReadStatus.listNames(stopped)), .name(TeamReadStatus.listNames(went)))
            }
            if !stopped.isEmpty {
                return say("%2$@ disconnected the %3$@ Slack and its channels %4$@. %5$@ stopped posting there.",
                           count, actor, workspace, named, .name(TeamReadStatus.listNames(stopped)))
            }
            return say("%2$@ disconnected the %3$@ Slack and its channels %4$@", count, actor, workspace, named)
        // TeamActivityLog.swift: Slack said NewsBlur was uninstalled or its token revoked, with no actor; channels are
        // the workspace's channels it paused until someone reconnects Slack.
        case "slack_removed":
            guard let channels = names("channels") else { return say("NewsBlur was removed from the %@ Slack", workspace) }
            return say("NewsBlur was removed from the %1$@ Slack, so posts to %2$@ were paused", workspace, .name(channels))
        // TeamActivityLog.swift: the team's verified domains for single sign-on. The owner adds, verifies and removes
        // them; the daily check, with no actor, finds a record again, finds it missing, or takes the verification away.
        case "domain_added":
            guard let domain else { return unknown() }
            return say("%1$@ added the domain %2$@", actor, domain)
        case "domain_verified":
            guard let domain else { return unknown() }
            if !flag("again") { return say("%1$@ verified %2$@", actor, domain) }
            return entry.actor == nil ?
                say("%@'s DNS record was found again", domain) :
                say("%1$@ found %2$@'s DNS record again", actor, domain)
        case "domain_failing":
            guard let domain else { return unknown() }
            if let day = TeamDialogDates.parse(details["unverify_date"]).map({ notificationDay($0) }) {
                return say("NewsBlur couldn't find %1$@'s DNS record. The domain loses its verification on %2$@ unless the record is back.",
                           domain, .text(day))
            }
            return say("NewsBlur couldn't find %@'s DNS record. The domain will lose its verification unless the record is back.", domain)
        case "domain_unverified":
            guard let domain else { return unknown() }
            if let days = number("days"), days > 0 {
                return say("%2$@ lost its verification after its DNS record was missing for %1$@ days", .count(days), domain)
            }
            return say("%@ lost its verification after its DNS record went missing", domain)
        case "domain_removed":
            guard let domain else { return unknown() }
            return say("%1$@ removed the domain %2$@", actor, domain)
        // TeamActivityLog.swift: the team's provider, named by its protocol (left as it is in every language) and its
        // issuer's host. An entry without a host, or from a protocol this version doesn't know, still reads whole.
        case "sso_provider_saved":
            guard let host else { return say("%@ saved the team's single sign-on provider", actor) }
            let protocolName = TeamSecurityRules.protocolName(string("protocol") ?? "")
            return protocolName.isEmpty ?
                say("%1$@ saved %2$@ as the team's single sign-on provider", actor, host) :
                say("%1$@ saved %2$@ as the team's %3$@ provider", actor, host, .text(protocolName))
        case "sso_provider_removed":
            guard let host else { return say("%@ removed the team's single sign-on provider", actor) }
            return say("%1$@ removed %2$@, the team's single sign-on provider", actor, host)
        case "sso_check_failing":
            guard let host else {
                return say("NewsBlur couldn't check the single sign-on provider's settings. Sign in keeps using the last settings that worked.")
            }
            return say("NewsBlur couldn't check the single sign-on settings at %@. Sign in keeps using the last settings that worked.", host)
        case "sso_check_recovered":
            guard let host else { return say("NewsBlur could check the single sign-on provider's settings again") }
            return say("NewsBlur could check the single sign-on settings at %@ again", host)
        // TeamActivityLog.swift: people signing in through the team's provider (apps/team/sso_people.py). The person is
        // the actor once they have an account; someone with none yet is named by their email's domain alone.
        case "sso_linked":
            return say("%@ linked their account to single sign-on", actor)
        case "sso_join_refused":
            if string("reason") == "joining_off" {
                if entry.actor != nil {
                    return say("%@ signed in with single sign-on but didn't join, since joining at first sign in is off", actor)
                }
                if let domain {
                    return say("Someone from %@ signed in with single sign-on but didn't join, since joining at first sign in is off", domain)
                }
                return say("Someone signed in with single sign-on but didn't join, since joining at first sign in is off")
            }
            if entry.actor != nil { return say("%@ couldn't join because the team is full", actor) }
            if let domain { return say("Someone from %@ couldn't join because the team is full", domain) }
            return say("Someone couldn't join because the team is full")
        // TeamActivityLog.swift: the owner's single sign-on settings (apps/team/sso_connection.py set_joining,
        // sso_require.py set_required with how many teammates it covered, sso_sessions.py set_session_days with the days
        // after, null being no limit). An entry without its value still reads whole.
        case "sso_joining_changed":
            switch (details["join_on_sign_in"] as? NSNumber)?.boolValue {
            case true?: return say("%@ let people join at first sign in", actor)
            case false?: return say("%@ turned off joining at first sign in", actor)
            case nil: return say("%@ changed who joins at first sign in", actor)
            }
        case "require_sso_on":
            guard let teammates = number("teammates") else { return say("%@ required single sign-on", actor) }
            return say("%2$@ required single sign-on for %1$@ teammates", .count(teammates), actor)
        case "require_sso_off":
            return say("%@ stopped requiring single sign-on", actor)
        case "session_days_changed":
            if let days = number("days"), days > 0 {
                return say("%2$@ made teammates sign in again after %1$@ days", .count(days), actor)
            }
            if details["days"] is NSNull { return say("%@ stopped limiting how long teammates stay signed in", actor) }
            return say("%@ changed how long teammates stay signed in", actor)
        // TeamActivityLog.swift: SCIM, where the team's provider keeps its directory (apps/team/scim.py): the owner
        // making its token, turning it off by hand or by removing the provider, and the directory turning off the
        // owner, whose seat SCIM never ends (no actor).
        case "scim_token_made":
            return flag("replaced") ?
                say("%@ made a new SCIM token, and the old one stopped working", actor) :
                say("%@ turned on SCIM", actor)
        case "scim_turned_off":
            return flag("provider_removed") ?
                say("%@ removed the single sign-on provider, which turned off SCIM", actor) :
                say("%@ turned off SCIM", actor)
        case "scim_owner_kept":
            return say("Your directory turned off %@, who owns the team and stays on it",
                       .name(named() ?? NBLocalization.text("the owner")))
        // TeamActivityLog.swift: must-read flags on team stories (apps/team/story_state.py).
        case "story_must_read":
            if let title = string("story_title") {
                return say("%1$@ marked %2$@ as must read", actor, .name(title))
            }
            return say("%@ marked a story as must read", actor)
        case "story_must_read_cleared":
            if let title = string("story_title") {
                return say("%1$@ cleared the must read flag on %2$@", actor, .name(title))
            }
            return say("%@ cleared a must read flag", actor)
        // TeamActivityLog.swift: Coverage and schedules actions (Step 18: apps/team/schedules.py, time_off.py, unread_alerts.py).
        case "schedule_changed":
            let kind = string("kind") ?? "timetable"
            if kind == "rotation" {
                return say("%1$@ set a rotation schedule on %2$@", actor, folder(folderPath))
            }
            return say("%1$@ set a timetable schedule on %2$@", actor, folder(folderPath))
        case "schedule_removed":
            return say("%1$@ removed the schedule on %2$@", actor, folder(folderPath))
        case "rotation_turned":
            if let toName = string("to_username") {
                return say("%1$@ handed %2$@ on to %3$@", actor, folder(folderPath), .name(toName))
            }
            return say("%1$@ handed on the rotation for %2$@", actor, folder(folderPath))
        case "time_off_started":
            let subject = string("username")
            if let subject, subject != entry.actor {
                return say("%1$@ set Time off for %2$@", actor, .name(subject))
            }
            return say("%@ started Time off", actor)
        case "time_off_ended":
            let subject = string("username")
            if let subject, subject != entry.actor {
                return say("%1$@ ended Time off for %2$@", actor, .name(subject))
            }
            return say("%@ ended Time off", actor)
        case "folder_unread_alerted":
            let days = TeamReadStatus.intValue(details["days"]) ?? 1
            return say("%1$@ went unread for %2$@ days", folder(folderPath), .count(days))
        case "quiet_hours_changed":
            let enabled = (details["enabled"] as? NSNumber)?.boolValue == true
            return enabled ? say("%@ updated the team quiet hours", actor) : say("%@ turned off team quiet hours", actor)
        case "alert_settings_changed":
            return say("%@ updated the team alert settings", actor)
        case "broken_feed_alerted":
            let feedTitle = string("feed_title") ?? NBLocalization.text("a team site")
            return string("reason") == "silent"
                ? say("Broken feed alert sent: %@ has gone quiet", .name(feedTitle))
                : say("Broken feed alert sent: %@ is failing to fetch", .name(feedTitle))
        case "keyword_alert_created":
            let alertName = string("name") ?? NBLocalization.text("Untitled")
            return (details["is_spike"] as? NSNumber)?.boolValue == true
                ? say("%1$@ created the spike alert %2$@", actor, .name(alertName))
                : say("%1$@ created the keyword alert %2$@", actor, .name(alertName))
        case "keyword_alert_changed":
            let alertName = string("name") ?? NBLocalization.text("Untitled")
            return (details["is_spike"] as? NSNumber)?.boolValue == true
                ? say("%1$@ updated the spike alert %2$@", actor, .name(alertName))
                : say("%1$@ updated the keyword alert %2$@", actor, .name(alertName))
        case "keyword_alert_deleted":
            let alertName = string("name") ?? NBLocalization.text("Untitled")
            return say("%1$@ removed the keyword alert %2$@", actor, .name(alertName))
        // TeamActivityLog.swift: Step 20 Digests and reports (apps/team/{branding,digests,team_briefing,publishing}.py).
        case "branding_changed":
            return flag("white_label") ?
                say("%@ updated the team branding with White Label", actor) :
                say("%@ updated the team branding", actor)
        case "digest_created":
            return say("%1$@ created the digest %2$@", actor, .name(string("name") ?? NBLocalization.text("Untitled")))
        case "digest_changed":
            return say("%1$@ updated the digest %2$@", actor, .name(string("name") ?? NBLocalization.text("Untitled")))
        case "digest_deleted":
            return say("%1$@ removed the digest %2$@", actor, .name(string("name") ?? NBLocalization.text("Untitled")))
        case "digest_sent":
            return say("%1$@ sent the digest %2$@", actor, .name(string("name") ?? NBLocalization.text("Untitled")))
        case "briefing_settings_changed":
            return flag("enabled") ?
                say("%@ updated the daily team briefing settings", actor) :
                say("%@ turned off the daily team briefing", actor)
        case "folder_publish_changed":
            return say("%1$@ updated publishing settings for %2$@", actor,
                       .name(string("folder_title") ?? NBLocalization.text("a folder")))
        // TeamActivityLog.swift: Step 21 Sources (apps/team/{library,newsletters,page_watchers,imports,starter_folders,media_sources}.py).
        case "library_site_added":
            return say("%1$@ added %2$@ to the team library", actor,
                       .name(string("title") ?? NBLocalization.text("a site")))
        case "library_site_removed":
            return say("%1$@ removed %2$@ from the team library", actor,
                       .name(string("title") ?? NBLocalization.text("a site")))
        case "site_suggested":
            return say("%1$@ suggested %2$@ for the team", actor,
                       .name(string("title") ?? NBLocalization.text("a site")))
        case "site_suggestion_approved":
            return say("%1$@ approved and added %2$@", actor,
                       .name(string("title") ?? NBLocalization.text("a suggested site")))
        case "site_suggestion_dismissed":
            return say("%1$@ dismissed the suggestion for %2$@", actor,
                       .name(string("title") ?? NBLocalization.text("a site")))
        case "newsletter_address_changed":
            return (details["enabled"] as? NSNumber)?.boolValue == false ?
                say("%@ turned off a team newsletter address", actor) :
                say("%@ updated a team newsletter address", actor)
        case "newsletter_address_rotated":
            return say("%@ rotated a team newsletter address", actor)
        case "page_watcher_created":
            return say("%1$@ started watching %2$@ for changes", actor,
                       .name(string("name") ?? NBLocalization.text("a page")))
        case "page_watcher_changed":
            return say("%1$@ updated page watcher %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("a page")))
        case "page_watcher_deleted":
            return say("%1$@ removed page watcher %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("a page")))
        case "google_alerts_imported":
            let count = number("added_count") ?? 0
            return count == 1 ?
                say("%1$@ imported %2$@ Google Alert into the team", actor, .count(count)) :
                say("%1$@ imported %2$@ Google Alerts into the team", actor, .count(count))
        case "team_opml_imported":
            let count = number("feeds_added") ?? 0
            return count == 1 ?
                say("%1$@ imported %2$@ site from OPML", actor, .count(count)) :
                say("%1$@ imported %2$@ sites from OPML", actor, .count(count))
        case "starter_folder_installed":
            return say("%1$@ installed the %2$@ starter folder", actor,
                       .name(string("folder_title") ?? NBLocalization.text("Starter")))
        case "media_source_added":
            return say("%1$@ added %2$@ to the team", actor,
                       .name(string("feed_title") ?? NBLocalization.text("a media source")))
        case "story_transcribed":
            return say("%1$@ saved a transcript for %2$@", actor,
                       .name(string("story_title") ?? NBLocalization.text("a story")))
        // TeamActivityLog.swift: Step 22 Search and AI (apps/team/{prompt_filters,folder_ask,search_trackers,ai_keys}.py).
        case "ai_prompt_filter_saved":
            let folderName = TeamSentence.Argument.name(string("folder_title") ?? NBLocalization.text("a team folder"))
            return string("classifier_type") == "hidden" ?
                say("%1$@ added an AI hide filter on %2$@", actor, folderName) :
                say("%1$@ added an AI focus filter on %2$@", actor, folderName)
        case "ai_prompt_filter_deleted":
            return say("%1$@ removed an AI prompt filter from %2$@", actor,
                       .name(string("folder_title") ?? NBLocalization.text("a team folder")))
        case "team_folder_asked":
            return say("%1$@ asked AI about %2$@", actor,
                       .name(string("folder_title") ?? NBLocalization.text("the team")))
        case "story_translated":
            let title = TeamSentence.Argument.name(string("story_title") ?? NBLocalization.text("a story"))
            let language = TeamSentence.Argument.text(
                string("target_language_name") ?? string("target_language") ?? NBLocalization.text("another language")
            )
            return say("%1$@ translated %2$@ to %3$@", actor, title, language)
        case "saved_search_created":
            return say("%1$@ saved the team search %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "saved_search_changed":
            return say("%1$@ updated the team search %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "saved_search_deleted":
            return say("%1$@ removed the team search %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "entity_tracker_created":
            return say("%1$@ started tracking %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("an entity")))
        case "entity_tracker_changed":
            return say("%1$@ updated tracker %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("an entity")))
        case "entity_tracker_deleted":
            return say("%1$@ stopped tracking %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("an entity")))
        case "ai_key_saved":
            let provider = TeamSentence.Argument.name(
                string("provider_name") ?? string("provider") ?? NBLocalization.text("AI")
            )
            return say("%1$@ saved a custom %2$@ AI key", actor, provider)
        case "ai_key_removed":
            let provider = TeamSentence.Argument.name(
                string("provider_name") ?? string("provider") ?? NBLocalization.text("AI")
            )
            return say("%1$@ removed the custom %2$@ AI key", actor, provider)
        // TeamActivityLog.swift: Step 23 Admin and security (apps/team/{groups_workspaces,auth_security,compliance}.py).
        case "group_created":
            return say("%1$@ created the group %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "group_changed":
            return say("%1$@ updated the group %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "group_deleted":
            return say("%1$@ deleted the group %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "idp_groups_synced":
            let count = number("synced_count") ?? 0
            return count == 1 ?
                say("%1$@ synced %2$@ group from the identity provider", actor, .count(count)) :
                say("%1$@ synced %2$@ groups from the identity provider", actor, .count(count))
        case "workspace_created":
            return say("%1$@ created the client workspace %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "workspace_changed":
            return say("%1$@ updated the client workspace %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "workspace_deleted":
            return say("%1$@ deleted the client workspace %2$@", actor,
                       .name(string("name") ?? NBLocalization.text("Untitled")))
        case "social_signin_changed":
            if let provider = string("provider") {
                let display = string("provider_name") ?? provider
                return say("%1$@ enabled sign in with %2$@", actor, .name(display))
            }
            return say("%@ turned off Google and Microsoft team sign-in", actor)
        case "two_factor_policy_changed":
            return flag("required") ?
                say("%@ required two-factor authentication for the team", actor) :
                say("%@ turned off the team two-factor requirement", actor)
        case "siem_stream_changed":
            return (details["enabled"] as? NSNumber)?.boolValue == false ?
                say("%@ turned off SIEM audit streaming", actor) :
                say("%@ updated SIEM audit streaming", actor)
        case "ip_allowlist_changed":
            if let count = number("count"), count > 0 {
                return count == 1 ?
                    say("%1$@ updated the team IP allowlist (%2$@ range)", actor, .count(count)) :
                    say("%1$@ updated the team IP allowlist (%2$@ ranges)", actor, .count(count))
            }
            return say("%@ cleared the team IP allowlist", actor)
        case "retention_policy_changed":
            if let days = number("retention_days"), days > 0 {
                return say("%1$@ set team data retention to %2$@ days", actor, .count(days))
            }
            return say("%@ set team data retention to keep forever", actor)
        case "full_team_exported":
            return say("%@ downloaded a full team export", actor)
        // TeamActivityLog.swift: Step 24 More billing (apps/team/billing_invoices.py).
        case "billing_profile_changed":
            return string("method") == "invoice" ?
                say("%@ updated team invoice & PO billing settings", actor) :
                say("%@ updated team billing & invoice details", actor)
        case "tax_id_added":
            if let label = string("label") {
                return say("%1$@ added a %2$@ Tax ID for team invoices", actor, .name(label))
            }
            return say("%@ added a Tax ID for team invoices", actor)
        case "tax_id_removed":
            if let label = string("label") {
                return say("%1$@ removed a %2$@ Tax ID", actor, .name(label))
            }
            return say("%@ removed a Tax ID", actor)
        case "purchase_order_created":
            if let invoice = string("invoice_number") {
                return say("%1$@ created purchase order invoice %2$@", actor, .name(invoice))
            }
            return say("%@ created a purchase order invoice", actor)
        case "purchase_order_voided":
            if let invoice = string("invoice_number") {
                return say("%1$@ voided purchase order invoice %2$@", actor, .name(invoice))
            }
            return say("%@ voided a purchase order invoice", actor)
        // TeamActivityLog.swift: Step 25 Integrations (apps/team/{api_keys,connectors,calendar_feed}.py).
        case "api_key_created":
            if let name = string("name") {
                return say("%1$@ created Team API key %2$@", actor, .name(name))
            }
            return say("%@ created a Team API key", actor)
        case "api_key_revoked":
            if let name = string("name") {
                return say("%1$@ revoked Team API key %2$@", actor, .name(name))
            }
            return say("%@ revoked a Team API key", actor)
        case "connector_saved":
            if let name = string("name") {
                let provider = string("provider_label") ?? string("provider") ?? ""
                return say("%1$@ saved %2$@ integration %3$@", actor, .text(provider), .name(name))
            }
            return say("%@ updated a team integration", actor)
        case "connector_deleted":
            if let name = string("name") {
                let provider = string("provider_label") ?? string("provider") ?? ""
                return say("%1$@ removed %2$@ integration %3$@", actor, .text(provider), .name(name))
            }
            return say("%@ removed a team integration", actor)
        case "story_pushed":
            if let connector = string("connector_name") {
                return say("%1$@ sent a story to %2$@", actor, .name(connector))
            }
            return say("%@ sent a story to an integration", actor)
        case "automation_hook_created":
            return say("%1$@ added a %2$@ automation hook", actor, .text(string("platform") ?? "automation"))
        case "automation_hook_deleted":
            return say("%1$@ removed a %2$@ automation hook", actor, .text(string("platform") ?? "automation"))
        case "calendar_token_rotated":
            return say("%@ rotated the on-duty schedule calendar link", actor)
        default:
            return unknown()
        }
    }
}

/// TeamActivityLog.swift: the words for a team's reorganization with AI that the Activity tab says, the web's own
/// (media/js/newsblur/common/team_reorganize.js): the changes an apply made, the question before an undo, and what an
/// undo put back, what it left and why, and a folder that came back under a numbered title (apps/team/reorganize.py,
/// POST /team/undo_reorganize). Every count has a plural form of its own (Localizable.stringsdict).
enum TeamReorganize {
    /// The Activity entry of an apply, the one Undo belongs to (apps/team/reorganize.py ACTION).
    static let appliedAction = "folders_reorganized"
    /// The Activity entry of an undo (apps/team/reorganize.py UNDO_ACTION).
    static let undoneAction = "folders_reorganization_undone"

    /// Whether the log holds the entry saying that reorganization was undone (details.reorganization_id), as a read
    /// shows once an Undo whose answer was lost went through.
    static func showsUndone(_ entries: [TeamActivityEntry], reorganizationId: Int) -> Bool {
        entries.contains { $0.action == undoneAction && $0.reorganizationId == reorganizationId }
    }

    /// An apply's counts as phrases, one for each count that isn't 0, in the order the web's applied screen lists them
    /// (team_reorganize.js change_phrases).
    static func changePhrases(_ details: NSDictionary) -> [String] {
        func phrase(_ key: String, _ source: String) -> String? {
            guard let count = TeamReadStatus.intValue(details[key]), count > 0 else { return nil }
            return TeamReadStatus.plural(source, [NSNumber(value: count)])
        }
        return [
            phrase("moved", NBLocalization.text("%@ sites moved")),
            phrase("copied", NBLocalization.text("%@ sites added to a second folder")),
            phrase("folders_created", NBLocalization.text("%@ folders added")),
            phrase("folders_changed", NBLocalization.text("%@ folders renamed or moved")),
            phrase("folders_merged", NBLocalization.text("%@ folders merged into others")),
            phrase("folders_removed", NBLocalization.text("%@ empty folders removed")),
            phrase("muted", NBLocalization.text("%@ dead sites muted")),
            phrase("unsubscribed", NBLocalization.text("%@ dead sites no longer followed")),
            phrase("added", NBLocalization.text("%@ new sites followed")),
            phrase("icons", NBLocalization.text("%@ new folder icons")),
        ].compactMap { $0 }
    }

    /// Phrases joined as the interface language lists units: "3 sites moved, 1 folder added". The web asks its browser
    /// for a list of units (team_reorganize.js list_changes); Foundation has no such list, and its narrow list is the same
    /// one in English.
    static func listChanges(_ phrases: [String]) -> String {
        phrases.formatted(.list(type: .and, width: .narrow).locale(Locale(identifier: TeamReadStatus.language)))
    }

    /// What is asked before the team's reorganization is undone, for everyone on the team (team_reorganize.js
    /// undo_question).
    static func undoQuestion(_ teamName: String) -> (title: String, message: String) {
        (String(format: NBLocalization.text("Undo this reorganization for everyone on %@?"), teamName),
         NBLocalization.text("The folders and sites it changed go back to how they were before it, also where teammates changed them since."))
    }

    /// The line beside Undo: who can undo it, and until when, in the moment form of every Activity date.
    static func undoUntil(_ date: Date) -> String {
        String(format: NBLocalization.text("Any teammate can undo this until %@."), TeamDialogDates.moment(date))
    }

    /// What an undo answered ({put_back, replaced, left, left_items, renamed}) as lines, each a count that isn't 0
    /// (team_reorganize.js undo_lines): how much went back, how much of that went back over a teammate's later change,
    /// what was left, one line for each reason and one for any reason this doesn't know, and then each folder that came
    /// back under a numbered title, its title in bold.
    static func undoLines(_ answer: [String: Any]) -> [TeamSentence] {
        func count(_ key: String) -> Int { max(0, TeamReadStatus.intValue(answer[key]) ?? 0) }
        var left: [String: Int] = [:]
        for case let item as [String: Any] in answer["left_items"] as? [Any] ?? [] {
            if let reason = item["reason"] as? String { left[reason, default: 0] += 1 }
        }
        var lines: [TeamSentence] = []
        func add(_ source: String, _ count: Int) {
            if count > 0 { lines.append(TeamSentence(format: source, arguments: [.count(count)])) }
        }
        add(NBLocalization.text("%@ folders and sites went back to how they were"), count("put_back"))
        add(NBLocalization.text("%@ of them went back over changes teammates made since"), count("replaced"))
        let reasons: [(String, String)] = [
            ("not_covered", NBLocalization.text("%@ stayed as they are, since their folders are shared with chosen teammates or read personally or with read receipts now")),
            ("left_team", NBLocalization.text("%@ sites weren't put back, since the team stopped following them or they are gone")),
            ("folder_gone", NBLocalization.text("%@ weren't put back, since the folders they were in are gone")),
            ("site_limit", NBLocalization.text("%@ sites stay muted, since the team has no room to make them active again")),
            ("kept_for_teammates", NBLocalization.text("%@ folders the reorganization made stay, since they hold what teammates put there")),
            ("would_cycle", NBLocalization.text("%@ folders stay where they are, since the folders they were in are inside them now")),
        ]
        var known = 0
        for (reason, source) in reasons {
            known += left[reason] ?? 0
            add(source, left[reason] ?? 0)
        }
        add(NBLocalization.text("%@ changes couldn't be undone"), max(0, count("left") - known))
        for case let folder as [String: Any] in answer["renamed"] as? [Any] ?? [] {
            lines.append(TeamSentence(format: NBLocalization.text("A folder came back as “%@”, since its old name is taken now."),
                                      arguments: [.name(folder["title"] as? String ?? "")]))
        }
        return lines
    }
}
