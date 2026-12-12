//
//  TeamMenus.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamMenus.swift decides the menu each feed list row gets on a team, item by item, and what each item sends. The
/// rules are the web's (media/js/newsblur/common/team_feed_list.js menu, reader/reader.js make_team_menu_item), kept
/// free of UIKit so NewsBlurTests can check them. Who may change the team's folders is the server's answer, can_edit on
/// the team's top level entry (the owner and managers, and members while the team lets them), never the role. An
/// account on no team gets nil everywhere, so the feed list's menus stay exactly as they are.

/// Where a feed list row sits, as the menu rules read it.
struct TeamMenuPlace: Equatable {
    enum Kind: Equatable {
        case folder
        case site
    }

    let kind: Kind
    /// The team's top level entry, which carries the viewer's can_edit. nil on no team.
    let team: TeamFolderEntry?
    /// The team folder a folder row is, or the one a site row is placed in. nil for a row of the person's own.
    let folder: TeamFolderEntry?
    /// Whether a site row's site is the team's in any read mode, wherever this row places it.
    let teamSite: Bool
    /// Whether a site has a fetch problem a manager can fix.
    let exception: Bool

    init(kind: Kind, team: TeamFolderEntry?, folder: TeamFolderEntry? = nil, teamSite: Bool = false, exception: Bool = false) {
        self.kind = kind
        self.team = team
        self.folder = folder
        self.teamSite = teamSite
        self.exception = exception
    }

    var mayEdit: Bool { team?.canEdit == true }
}

/// One item of a team menu, named as the web names it.
enum TeamMenuKey: String, Equatable {
    case separator
    case markRead = "mark_read"
    case teamAddSite = "team_add_site"
    case teamAddFolder = "team_add_folder"
    case folderSettings = "folder_settings"
    case teamSettings = "team_settings"
    case teamMove = "team_move"
    case teamRename = "team_rename"
    case teamDelete = "team_delete"
    case managed
    case exception
    case reload
    case stats
    case siteSettings = "site_settings"
    case notifications
    case teamNotifications = "team_notifications"
    case teamNote = "team_note"
    case train
    case mute
    case rename
    case changeFolders = "change_folders"
    case teamChangeFolders = "team_change_folders"
    case delete
    case teamRemove = "team_remove"
    case moveToTeam = "move_to_team"
}

/// What a row's menu is on a team: the reader's own menu with items added, or a menu of the team's items alone.
enum TeamMenuAnswer: Equatable {
    case extra([TeamMenuKey])
    case items([TeamMenuKey])
}

/// What an item looks like in a menu.
struct TeamMenuItem: Equatable {
    let key: TeamMenuKey
    let title: String
    let subtitle: String?
    let symbol: String
    let destructive: Bool
    /// A line that says something about the menu and does nothing when chosen.
    let note: Bool

    init(key: TeamMenuKey, title: String, subtitle: String? = nil, symbol: String, destructive: Bool = false, note: Bool = false) {
        self.key = key
        self.title = title
        self.subtitle = subtitle
        self.symbol = symbol
        self.destructive = destructive
        self.note = note
    }
}

/// A request to one of the team or reader endpoints, as it is sent.
struct TeamMenuRequest: Equatable {
    let path: String
    let parameters: [String: String]
    /// Parameters that carry a list, such as a folder's user_ids, sent as repeated keys (TeamMoveToTeam.swift
    /// AppTeamRequests).
    var lists: [String: [String]] = [:]
    /// A file sent with the parameters as a multipart form, such as a team folder icon's image.
    var file: TeamUploadFile?
}

/// A file a request sends, under the form field the server reads it from.
struct TeamUploadFile: Equatable {
    let name: String
    let filename: String
    let mimeType: String
    let data: Data
}

/// A change to the team's folders from a menu (apps/team/views.py).
enum TeamFolderChange: Equatable {
    case create(parent: TeamFolderEntry, title: String)
    case rename(TeamFolderEntry, title: String)
    case move(TeamFolderEntry, to: TeamFolderEntry)
    case delete(TeamFolderEntry)
    case addSite(to: TeamFolderEntry, url: String)
    case removeSite(feedId: String, from: TeamFolderEntry)
    case moveSite(feedId: String, from: TeamFolderEntry, to: TeamFolderEntry)
}

/// What a team endpoint answered.
enum TeamMenuOutcome: Equatable {
    case done(folderId: Int?)
    /// A refusal with the server's own words. notThere is true when the folder or site is no longer there for this
    /// person (deleted, or no longer given to them), and the feed list is read again.
    case refused(message: String, notThere: Bool)
}

/// A team folder picked to add a site to, with its team, held from the moment it is picked until the site is added, so
/// the add never depends on finding the folder again by name (AddSiteViewModel.swift).
struct TeamAddDestination: Equatable {
    let teamId: Int
    let folder: TeamFolderEntry
}

/// A team folder Move to folder, Change folders or Move to team can choose.
struct TeamMenuDestination: Equatable {
    let entry: TeamFolderEntry
    var title: String { entry.title }
    var depth: Int { entry.path.count - 1 }
}

enum TeamMenus {
    /// The web's keys the app has no screen for: the reader's site settings dialog and the fix for a misbehaving
    /// site. The app's own site menus offer neither, so its team menus leave them out too.
    static let notOnThisPlatform: Set<TeamMenuKey> = [.siteSettings, .exception]

    // MARK: - Which items

    /// The menu a row gets: nil for the reader's own menu as it is, .extra for the reader's own menu with these items
    /// added, .items for a team menu of exactly these, in the web's order with its separators.
    static func menu(_ place: TeamMenuPlace) -> TeamMenuAnswer? {
        guard place.team != nil else { return nil }
        let mayEdit = place.mayEdit

        // TeamMenus.swift: anyone holding a seat makes, changes and removes the rule of a team folder they get or of a
        // site in one (apps/team/notify_edits.py), so every teammate's team folder and team site menus have
        // "Notifications for the team", and on a team site it sits above the person's own.
        if place.kind == .folder {
            guard let folder = place.folder else { return mayEdit ? .extra([.moveToTeam]) : nil }
            guard mayEdit else { return .items([.markRead, .separator, .folderSettings, .teamNotifications, .separator, .managed]) }
            var items: [TeamMenuKey] = [.markRead, .teamAddSite, .teamAddFolder, .separator, .folderSettings, .teamSettings,
                                        .teamNotifications]
            // TeamMenus.swift: the top level folder takes the team's name, so it is renamed with the team and is
            // never moved or deleted (apps/team/folder_edits.py top_level_folder).
            if !folder.isRoot {
                items += [.separator, .teamMove, .teamRename, .teamDelete]
            }
            return .items(items)
        }

        guard place.teamSite else { return mayEdit ? .extra([.moveToTeam]) : nil }
        var items: [TeamMenuKey] = []
        if place.exception && mayEdit { items += [.exception, .separator] }
        items += [.markRead, .reload, .separator, .stats, .siteSettings, .teamNotifications, .notifications, .separator,
                  .teamNote, .train, .mute, .rename, .separator]
        if place.folder == nil {
            // TeamMenus.swift: a private placement of a team site. Its folders are the person's own.
            items += [.changeFolders, .delete]
        } else if mayEdit {
            items += [.teamChangeFolders, .teamRemove]
        } else {
            items.append(.managed)
        }
        return .items(items)
    }

    /// The items of a team menu as the app shows them: groups between the separators, without the keys it has no
    /// screen for, and without groups left empty.
    static func groups(_ keys: [TeamMenuKey]) -> [[TeamMenuKey]] {
        var groups: [[TeamMenuKey]] = [[]]
        for key in keys {
            if key == .separator {
                groups.append([])
            } else if !notOnThisPlatform.contains(key) {
                groups[groups.count - 1].append(key)
            }
        }
        return groups.filter { !$0.isEmpty }
    }

    // MARK: - What each item says

    /// An item's title, subtitle and glyph. shared says whether marking the row read is read for the team (a shared
    /// folder, or a site read with the team in shared mode); siteActive whether the site is not muted; mutedBy who
    /// muted it for the team.
    static func item(_ key: TeamMenuKey, place: TeamMenuPlace, shared: Bool = false, siteActive: Bool = true,
                     mutedBy: String? = nil) -> TeamMenuItem {
        switch key {
        case .separator, .exception, .siteSettings:
            // TeamMenus.swift: a separator splits groups, and the app has no screen for the other two
            // (notOnThisPlatform), so none of them is ever drawn.
            return TeamMenuItem(key: key, title: "", symbol: "minus")
        case .markRead:
            return TeamMenuItem(key: key, title: shared ? NBLocalization.text("Mark as read for the team…") :
                                    NBLocalization.text("Mark as read…"), symbol: "checkmark.circle")
        case .teamAddSite:
            return TeamMenuItem(key: key, title: NBLocalization.text("Add a site to this folder…"), symbol: "plus.circle")
        case .teamAddFolder:
            return TeamMenuItem(key: key, title: NBLocalization.text("Create a new subfolder…"), symbol: "folder.badge.plus")
        case .folderSettings:
            return TeamMenuItem(key: key, title: NBLocalization.text("Folder settings"), symbol: "gearshape")
        case .teamSettings:
            return TeamMenuItem(key: key, title: NBLocalization.text("Team folder settings"), symbol: "person.3.fill")
        case .teamMove:
            return TeamMenuItem(key: key, title: NBLocalization.text("Move to folder…"), symbol: "folder")
        case .teamRename:
            return TeamMenuItem(key: key, title: NBLocalization.text("Rename this folder…"), symbol: "pencil")
        case .teamDelete:
            return TeamMenuItem(key: key, title: NBLocalization.text("Delete this folder…"), symbol: "trash", destructive: true)
        case .managed:
            return TeamMenuItem(key: key, title: NBLocalization.text("Managed by your team"),
                                subtitle: place.kind == .folder ?
                                    NBLocalization.text("The owner and managers change this team's folders") :
                                    NBLocalization.text("The owner and managers move and remove this team's sites"),
                                symbol: "person.3.fill")
        case .reload:
            return TeamMenuItem(key: key, title: NBLocalization.text("Refresh site"), symbol: "arrow.clockwise")
        case .stats:
            return TeamMenuItem(key: key, title: NBLocalization.text("Statistics"), symbol: "chart.bar")
        case .notifications:
            // TeamMenus.swift: on a team site the person's own item sits under the team's, so it says whose it is.
            return TeamMenuItem(key: key, title: place.teamSite ? NBLocalization.text("Your notifications") : NBLocalization.text("Notifications"),
                                symbol: "bell")
        case .teamNotifications:
            return TeamMenuItem(key: key, title: NBLocalization.text("Notifications for the team"), symbol: "bell.badge")
        case .teamNote:
            return TeamMenuItem(key: key, title: NBLocalization.text("Training, muting and renaming act for the whole team"),
                                symbol: "person.3.fill", note: true)
        case .train:
            return TeamMenuItem(key: key, title: NBLocalization.text("Train intelligence…"),
                                subtitle: NBLocalization.text("What the team likes and dislikes"), symbol: "slider.horizontal.3")
        case .mute:
            if !siteActive {
                let subtitle = mutedBy.map { String(format: NBLocalization.text("Muted for the team by %@"), $0) }
                return TeamMenuItem(key: key, title: NBLocalization.text("Unmute for the team"), subtitle: subtitle,
                                    symbol: "speaker.wave.2")
            }
            return TeamMenuItem(key: key, title: NBLocalization.text("Mute for the team"), symbol: "speaker.slash")
        case .rename:
            return TeamMenuItem(key: key, title: NBLocalization.text("Rename for the team…"), symbol: "pencil")
        case .changeFolders:
            return TeamMenuItem(key: key, title: NBLocalization.text("Change folders…"), symbol: "folder")
        case .teamChangeFolders:
            return TeamMenuItem(key: key, title: NBLocalization.text("Change folders…"),
                                subtitle: NBLocalization.text("Between team folders"), symbol: "folder")
        case .delete:
            return TeamMenuItem(key: key, title: NBLocalization.text("Delete site…"), symbol: "trash", destructive: true)
        case .teamRemove:
            let folderTitle = place.folder?.title ?? ""
            return TeamMenuItem(key: key, title: String(format: NBLocalization.text("Remove from %@…"), folderTitle),
                                subtitle: NBLocalization.text("For everyone"), symbol: "minus.circle", destructive: true)
        case .moveToTeam:
            let subtitle = place.kind == .folder ?
                String(format: NBLocalization.text("Make it a %@ folder"), place.team?.teamName ?? place.team?.title ?? "") :
                NBLocalization.text("Put it in a team folder")
            return TeamMenuItem(key: key, title: NBLocalization.text("Move to team…"), subtitle: subtitle, symbol: "person.3")
        }
    }

    /// Where "Notifications for the team" opens the team dialog: a team folder's settings at its Notifications group,
    /// or a site's own notifications in the team folder its row is placed in, or, for a team site kept in one of the
    /// person's own folders, in the first team folder holding it. nil for a row that is no team's.
    static func teamNotificationsPlace(_ place: TeamMenuPlace, feedId: Int?, holding: [TeamFolderEntry]) -> (folderId: Int, siteId: Int?)? {
        guard place.team != nil else { return nil }
        if place.kind == .folder {
            return place.folder?.id.map { ($0, nil) }
        }
        guard place.teamSite, let feedId, let folderId = place.folder?.id ?? holding.first(where: { $0.id != nil })?.id else { return nil }
        return (folderId, feedId)
    }

    // MARK: - Questions before a change

    /// The question before a team folder goes for everyone, with what is inside it.
    static func deleteQuestion(_ folder: TeamFolderEntry) -> (title: String, message: String) {
        (NBLocalization.text("Really delete?"),
         String(format: NBLocalization.text("%@ is deleted for everyone on the team, with the folders and sites inside it."), folder.title))
    }

    /// The question before a team site leaves a team folder for everyone who sees it.
    static func removeQuestion(siteTitle: String, folder: TeamFolderEntry) -> (title: String, message: String) {
        (NBLocalization.text("Really remove?"),
         String(format: NBLocalization.text("%1$@ leaves %2$@ for everyone on the team."), siteTitle, folder.title))
    }

    // MARK: - What each change sends

    /// The parameter naming a team folder, left out for the team's top level folder, which the team endpoints take as
    /// their default (apps/team/views.py _folder_id), and for a top level folder the team has not made yet.
    static func folderParameter(_ entry: TeamFolderEntry, _ name: String) -> [String: String] {
        guard !entry.isRoot, let id = entry.id else { return [:] }
        return [name: String(id)]
    }

    static func request(_ change: TeamFolderChange, teamId: Int) -> TeamMenuRequest {
        var parameters = ["team_id": String(teamId)]
        let path: String
        switch change {
        case let .create(parent, title):
            path = "/team/folders/create"
            parameters["title"] = title
            parameters.merge(folderParameter(parent, "parent_id")) { $1 }
        case let .rename(folder, title):
            path = "/team/folders/rename"
            parameters["folder_id"] = folder.id.map(String.init)
            parameters["title"] = title
        case let .move(folder, parent):
            path = "/team/folders/move"
            parameters["folder_id"] = folder.id.map(String.init)
            parameters.merge(folderParameter(parent, "parent_id")) { $1 }
        case let .delete(folder):
            path = "/team/folders/delete"
            parameters["folder_id"] = folder.id.map(String.init)
        case let .addSite(folder, url):
            path = "/team/folders/add_site"
            parameters["url"] = url
            parameters.merge(folderParameter(folder, "folder_id")) { $1 }
        case let .removeSite(feedId, folder):
            path = "/team/folders/remove_site"
            parameters["feed_id"] = feedId
            parameters.merge(folderParameter(folder, "folder_id")) { $1 }
        case let .moveSite(feedId, from, to):
            path = "/team/folders/move_site"
            parameters["feed_id"] = feedId
            parameters.merge(folderParameter(from, "from_folder_id")) { $1 }
            parameters.merge(folderParameter(to, "to_folder_id")) { $1 }
        }
        return TeamMenuRequest(path: path, parameters: parameters)
    }

    /// Muting or unmuting a team site goes through the reader's own endpoint, which acts for the team on a team site
    /// (apps/team/site_settings.py), as on the web.
    static func muteRequest(feedId: String, mute: Bool) -> TeamMenuRequest {
        TeamMenuRequest(path: "/reader/set_feed_mute", parameters: ["feed_id": feedId, "mute": mute ? "true" : "false"])
    }

    /// Renaming a team site goes through the reader's own endpoint, which renames it for the team.
    static func renameSiteRequest(feedId: String, title: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/reader/rename_feed", parameters: ["feed_id": feedId, "feed_title": title])
    }

    /// A private placement of a team site moves between the person's own folders, each named by its whole path from
    /// their top level down (apps/reader/views.py move_feed_to_folders, utils/folder_paths.py), so two folders with one
    /// title are never mistaken for each other. Folders are given by their feed list names; "" and "everything" are
    /// the top level.
    static func ownChangeFoldersRequest(feedId: String, fromFolder: String, toFolder: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/reader/move_feed_to_folders",
                        parameters: ["feed_id": feedId, "in_folder_paths": pathsJSON([ownFolderPath(fromFolder)]),
                                     "to_folder_paths": pathsJSON([ownFolderPath(toFolder)])])
    }

    /// One of the person's own folders as its titles from their top level down, [] for the top level.
    static func ownFolderPath(_ nativeName: String) -> [String] {
        guard !nativeName.isEmpty, nativeName != "everything" else { return [] }
        return nativeName.components(separatedBy: TeamFeedList.nativeSeparator)
    }

    private static func pathsJSON(_ paths: [[String]]) -> String {
        let data = try? JSONSerialization.data(withJSONObject: paths, options: [.withoutEscapingSlashes])
        return data.flatMap { String(data: $0, encoding: .utf8) } ?? "[]"
    }

    /// What an answer from a team endpoint means. A request that never got an answer is said in the app's own words.
    static func outcome(_ response: Any?) -> TeamMenuOutcome {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]) else {
            return .refused(message: failedMessage, notThere: false)
        }
        if code > 0 { return .done(folderId: TeamReadStatus.intValue(answer["folder_id"])) }
        let message = (answer["message"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? failedMessage
        return .refused(message: message, notThere: answer["reason"] as? String == "not_found")
    }

    static var failedMessage: String { NBLocalization.text("That didn't work. Please try again.") }

    // MARK: - Where things can go

    /// The team folders a person sees, the top level folder first, then each folder followed by the folders inside
    /// it, alphabetically without regard to case (team_feed_list.js move_destinations).
    static func destinations(_ entries: [TeamFolderEntry]) -> [TeamMenuDestination] {
        let sorted = entries.sorted { a, b in
            for (titleA, titleB) in zip(a.path, b.path) {
                let lowerA = titleA.lowercased(), lowerB = titleB.lowercased()
                if lowerA != lowerB { return lowerA < lowerB }
            }
            return a.path.count < b.path.count
        }
        return sorted.map(TeamMenuDestination.init)
    }

    /// Where a team folder can move: any team folder but itself and the folders inside it, and never where it is.
    static func folderMoveDestinations(_ entries: [TeamFolderEntry], moving folder: TeamFolderEntry) -> [TeamMenuDestination] {
        destinations(entries).filter { destination in
            let path = destination.entry.path
            let inside = path.count >= folder.path.count && Array(path.prefix(folder.path.count)) == folder.path
            return !inside && destination.entry.id != nil
        }
    }

    /// The folder a team folder sits in, by path.
    static func parent(of folder: TeamFolderEntry, in entries: [TeamFolderEntry]) -> TeamFolderEntry? {
        guard folder.path.count > 1 else { return nil }
        let parentPath = Array(folder.path.dropLast())
        return entries.first { $0.path == parentPath }
    }
}
