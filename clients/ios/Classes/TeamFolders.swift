//
//  TeamFolders.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamFolders.swift: the rules of the team dialog's Folders tab and a folder's settings (TeamFoldersView.swift), kept
/// apart from their drawing so NewsBlurTests/TeamFoldersTests.swift can check them: the team's folders as GET
/// /team/folders lists them (apps/team/folders.py team_folder_listing), what the viewer may change on each, who gets a
/// folder, what narrowing it ends, the question before a read mode switch, what deleting takes with it, and what each
/// control sends to apps/team/views.py. The wording and who sees which control are the web's
/// (media/js/newsblur/reader/reader_team.js, node/tests/team_folders_tab.test.js).

/// One of a folder's sites, as the listing gives it.
struct TeamListedSite: Equatable, Identifiable {
    let feedId: Int
    let title: String
    let storiesPerMonth: Double
    /// The other listed folders that hold it.
    let alsoIn: [Int]
    let muted: Bool
    let mutedBy: String?

    var id: Int { feedId }

    init?(json: Any?) {
        guard let site = json as? [String: Any], let feedId = TeamReadStatus.intValue(site["feed_id"]) else { return nil }
        self.feedId = feedId
        self.title = site["feed_title"] as? String ?? ""
        self.storiesPerMonth = (site["stories_per_month"] as? NSNumber)?.doubleValue ?? 0
        self.alsoIn = (site["also_in"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.muted = (site["muted"] as? NSNumber)?.boolValue == true
        self.mutedBy = (site["muted_by"] as? [String: Any])?["username"] as? String
    }
}

/// One of the team's folders. The top level folder has no parent, and on a team with no folders yet no id either.
struct TeamListedFolder: Equatable, Identifiable {
    let folderId: Int?
    let parentId: Int?
    let title: String
    /// Its titles below the top level folder.
    let path: [String]
    /// The team's icon for it, in the shape the feed list draws (CustomIconRenderer.swift), or nil.
    let icon: NSDictionary?
    let readMode: String
    /// nil when it goes to everyone, otherwise the user ids, the owner always among them.
    let audience: [Int]?
    let effectiveAudience: [Int]?
    let assignees: [Int]
    let sites: [TeamListedSite]
    /// Coverage and schedules fields (Step 18; nil when the team has no schedules yet).
    let effectiveAssignees: [Int]?
    let schedule: TeamSchedule?
    let scheduleFolderId: Int?
    let onDuty: [Int]?
    let scheduleFallback: Bool
    let nextChange: Int?
    let nextOnDuty: [Int]?
    let gapsHours: Double?

    var id: String { key }
    var isRoot: Bool { parentId == nil }
    /// Names the folder in control keys, as the web's folder_key does.
    var key: String { folderId.map(String.init) ?? "root" }

    init?(json: Any?) {
        guard let folder = json as? [String: Any] else { return nil }
        self.folderId = TeamReadStatus.intValue(folder["id"])
        self.parentId = TeamReadStatus.intValue(folder["parent_id"])
        self.title = folder["title"] as? String ?? ""
        self.path = folder["path"] as? [String] ?? []
        self.icon = (folder["icon"] as? [String: Any]).map { $0 as NSDictionary }
        self.readMode = folder["read_mode"] as? String ?? "shared"
        self.audience = TeamFolderRules.audience(folder["audience"])
        self.effectiveAudience = TeamFolderRules.audience(folder["effective_audience"])
        self.assignees = (folder["assignees"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.sites = (folder["sites"] as? [Any] ?? []).compactMap(TeamListedSite.init(json:))
        self.effectiveAssignees = (folder["effective_assignees"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        self.schedule = TeamSchedule(json: folder["schedule"])
        self.scheduleFolderId = TeamReadStatus.intValue(folder["schedule_folder_id"])
        self.onDuty = (folder["on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        self.scheduleFallback = (folder["schedule_fallback"] as? NSNumber)?.boolValue == true
        self.nextChange = TeamReadStatus.intValue(folder["next_change"])
        self.nextOnDuty = (folder["next_on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        self.gapsHours = (folder["gaps_hours"] as? NSNumber)?.doubleValue
    }

    /// The folder as piece 2's requests name one (TeamMenus.swift request).
    func entry(teamName: String) -> TeamFolderEntry {
        TeamFolderEntry(id: folderId, path: [teamName] + path, readMode: readMode, isRoot: isRoot)
    }
}

/// A teammate as the listing names them.
struct TeamListingMember: Equatable, Identifiable {
    let userId: Int
    let username: String
    let photoURL: String?
    let role: String

    var id: Int { userId }
}

/// The team's folders as the viewer sees them (team_folder_listing): the top level folder first, then each folder
/// before the folders inside it.
struct TeamFolderListing: Equatable {
    let teamId: Int
    /// Whether the viewer may change the team's folders (TeamMember.can_edit_folders).
    let canEdit: Bool
    let members: [TeamListingMember]
    let folders: [TeamListedFolder]
    let timeOff: [TeamTimeOff]

    init?(json: Any?) {
        guard let listing = json as? [String: Any], let teamId = TeamReadStatus.intValue(listing["team_id"]),
              let folders = listing["folders"] as? [Any] else { return nil }
        self.teamId = teamId
        self.canEdit = (listing["can_edit"] as? NSNumber)?.boolValue == true
        self.members = (listing["members"] as? [Any] ?? []).compactMap { value in
            guard let member = value as? [String: Any], let userId = TeamReadStatus.intValue(member["user_id"]) else { return nil }
            return TeamListingMember(userId: userId, username: member["username"] as? String ?? "",
                                     photoURL: member["photo_url"] as? String, role: member["role"] as? String ?? "member")
        }
        self.folders = folders.compactMap(TeamListedFolder.init(json:))
        self.timeOff = (listing["time_off"] as? [Any] ?? []).compactMap(TeamTimeOff.init(json:))
    }

    var root: TeamListedFolder? { folders.first { $0.isRoot } }

    /// The folder with this id, where nil names the top level folder.
    func folder(_ folderId: Int?) -> TeamListedFolder? {
        guard let folderId else { return root }
        return folders.first { $0.folderId == folderId }
    }

    func member(_ userId: Int) -> TeamListingMember? { members.first { $0.userId == userId } }

    func names(_ userIds: [Int]) -> [String] { userIds.compactMap { member($0)?.username } }

    var managerNames: [String] { members.filter { $0.role == "owner" || $0.role == "manager" }.map(\.username) }
}

/// What the viewer may change on one folder (reader_team.js folder_controls).
struct TeamFolderControls: Equatable {
    var editable = false
    var root = false
    var rename = false
    var move = false
    var delete = false
    var audience = false
    var icon = false
    var assignees = false
    var sites = false
}

/// Who edits the team's folders (reader_team.js members_edit_setting).
struct TeamMembersEditSetting: Equatable {
    let allowed: Bool
    let canChange: Bool
}

/// An assignment a narrowing would end.
struct TeamLostAssignment: Equatable {
    let userId: Int
    let folderId: Int?
}

/// A site of a folder that some who get it read in a more shared mode, since another listed folder holds it.
struct TeamMoreSharedSite: Equatable {
    let feedTitle: String
    let folderTitle: String
    let mode: String
    let count: Int
    let everyone: Bool
}

/// What deleting a folder takes with it.
struct TeamDeleteEffects: Equatable {
    let foldersInside: Int
    let leaving: Int
    let staying: [(feedTitle: String, folderTitle: String)]

    static func == (lhs: TeamDeleteEffects, rhs: TeamDeleteEffects) -> Bool {
        lhs.foldersInside == rhs.foldersInside && lhs.leaving == rhs.leaving &&
            lhs.staying.map(\.feedTitle) == rhs.staying.map(\.feedTitle) && lhs.staying.map(\.folderTitle) == rhs.staying.map(\.folderTitle)
    }
}

/// One change to the team's folders from the Folders tab or Coverage, each to its own endpoint (apps/team/urls.py
/// folders/*). A folder of nil id, or the top level folder, is sent without one, as the endpoints take it. parentId nil
/// makes a folder in the team's top level folder.
enum TeamFolderSettingChange: Equatable {
    case create(title: String, parentId: Int?)
    case rename(folderId: Int?, title: String)
    case move(folderId: Int?, parentId: Int?, parentIsRoot: Bool)
    case delete(folderId: Int?)
    /// audience nil for everyone, otherwise the user ids it goes to.
    case audience(folderId: Int?, isRoot: Bool, audience: [Int]?)
    case assignees(folderId: Int?, isRoot: Bool, userIds: [Int])
    case readMode(folderId: Int?, isRoot: Bool, mode: String)
    case addSite(folderId: Int?, isRoot: Bool, url: String)
    case removeSite(folderId: Int?, isRoot: Bool, feedId: Int)
    case moveSite(feedId: Int, fromId: Int?, fromRoot: Bool, toId: Int?, toRoot: Bool)
    /// The folder's icon for the whole team (apps/team/views.py folder_icon), nil for the plain one.
    case icon(folderId: Int?, isRoot: Bool, icon: TeamFolderIcon?)
    /// An image for the folder's icon, a PNG the server makes into the icon (apps/reader/views.py _process_icon_upload).
    case iconUpload(folderId: Int?, isRoot: Bool, png: Data)

    private static func key(_ folderId: Int?) -> String { folderId.map(String.init) ?? "root" }

    /// The control it belongs to, which shows its refusal and stays off while it is out (the web's keys).
    var key: String {
        switch self {
        case let .create(_, parentId): return parentId.map { "new_folder:" + String($0) } ?? "new_folder"
        case let .rename(folderId, _): return "folder_title:" + Self.key(folderId)
        case let .move(folderId, _, _): return "folder_parent:" + Self.key(folderId)
        case let .delete(folderId): return "folder_delete:" + Self.key(folderId)
        case let .audience(folderId, _, _): return "audience:" + Self.key(folderId)
        case let .assignees(folderId, _, _): return "assignees:" + Self.key(folderId)
        case let .readMode(folderId, _, _): return "read_mode:" + Self.key(folderId)
        case let .addSite(folderId, _, _): return "add_site:" + Self.key(folderId)
        case let .removeSite(folderId, _, feedId): return "site:" + Self.key(folderId) + ":" + String(feedId)
        case let .moveSite(feedId, fromId, _, _, _): return "site:" + Self.key(fromId) + ":" + String(feedId)
        case let .icon(folderId, _, _), let .iconUpload(folderId, _, _):
            return "folder_icon:" + Self.key(folderId)
        }
    }
}

/// A team folder's icon in the shape the server takes and gives (apps/reader/views.py _clean_icon_payload) and the
/// feed list draws (CustomIconRenderer.swift): a preset of an icon set with its color, an emoji, or an uploaded image.
struct TeamFolderIcon: Equatable {
    /// The color the web gives a preset picked with no color of its own, which the app draws in the theme's text
    /// color (CustomIconRenderer.takesThemeTextColor).
    static let noColor = "#000000"

    let type: String
    let data: String
    var color: String?
    var set: String?

    init(type: String, data: String, color: String? = nil, set: String? = nil) {
        self.type = type
        self.data = data
        self.color = color
        self.set = set
    }

    /// The icon a folder's payload names, nil for none.
    init?(_ payload: NSDictionary?) {
        guard let type = payload?["icon_type"] as? String, type != "none", let data = payload?["icon_data"] as? String,
              !data.isEmpty else { return nil }
        self.init(type: type, data: data, color: (payload?["icon_color"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                  set: (payload?["icon_set"] as? String).flatMap { $0.isEmpty ? nil : $0 })
    }

    var payload: NSDictionary {
        var payload: [String: Any] = ["icon_type": type, "icon_data": data]
        if let color { payload["icon_color"] = color }
        if let set { payload["icon_set"] = set }
        return payload as NSDictionary
    }
}

/// What the icon chooser's picks make of the icon being chosen, as the web's team folder settings apply the icon
/// picker's choices (reader_team.js pick_folder_icon): a preset or an emoji keeps the color picked, and a color picked
/// with no icon yet gives the open folder in that color.
enum TeamFolderIconRules {
    static func preset(_ name: String, set: String, current: TeamFolderIcon?) -> TeamFolderIcon {
        TeamFolderIcon(type: "preset", data: name, color: current?.color ?? TeamFolderIcon.noColor, set: set)
    }

    static func emoji(_ emoji: String, current: TeamFolderIcon?) -> TeamFolderIcon {
        TeamFolderIcon(type: "emoji", data: emoji, color: current?.color ?? TeamFolderIcon.noColor)
    }

    static func color(_ color: String, current: TeamFolderIcon?) -> TeamFolderIcon {
        guard var icon = current else { return TeamFolderIcon(type: "preset", data: "folder-open", color: color, set: "lucide") }
        icon.color = color
        return icon
    }

    /// What the server keeps of an icon (apps/reader/views.py _clean_icon_payload): an emoji or an image keeps no
    /// color or icon set. A color picked over an emoji is kept for the next preset picked, as the web's picker keeps
    /// it, but changes nothing the folder would show.
    static func kept(_ icon: TeamFolderIcon?) -> TeamFolderIcon? {
        guard let icon, icon.type == "emoji" || icon.type == "upload" else { return icon }
        return TeamFolderIcon(type: icon.type, data: icon.data)
    }
}

enum TeamFolderRules {
    static func audience(_ value: Any?) -> [Int]? {
        guard let list = value as? [Any] else { return nil }
        return list.compactMap(TeamReadStatus.intValue)
    }

    // MARK: - What the viewer may change

    /// Whoever the listing says may edit (can_edit: the owner and managers, and members while the team lets them)
    /// changes every folder they see while the team is active; anyone else reads them. The top level folder takes the
    /// team's name, so it is never renamed, moved, deleted or given to only some teammates, but it takes an icon,
    /// assignees and sites.
    static func controls(_ listing: TeamFolderListing, _ folder: TeamListedFolder?, teamActive: Bool) -> TeamFolderControls {
        let editable = listing.canEdit && teamActive
        let root = folder?.isRoot ?? true
        return TeamFolderControls(editable: editable, root: root, rename: editable && !root, move: editable && !root,
                                  delete: editable && !root, audience: editable && !root, icon: editable,
                                  assignees: editable, sites: editable)
    }

    /// Who edits the team's folders: everyone, or only the owner and managers. The owner and managers choose
    /// (can_change_members_edit_folders) and a member reads the choice. pending is a choice whose save is still out.
    static func membersEditSetting(_ team: TeamDialogTeam, pending: Bool?) -> TeamMembersEditSetting? {
        guard let allowed = team.membersEditFolders else { return nil }
        return TeamMembersEditSetting(allowed: pending ?? allowed, canChange: team.canChangeMembersEditFolders)
    }

    // MARK: - Words of the list and the settings

    static var inactiveText: String {
        NBLocalization.text("This team's plan has ended, so its folders can't be changed until the team is paid for again.")
    }

    /// Whether the team has no folder of its own yet: only its top level folder, holding no site.
    static func isEmpty(_ listing: TeamFolderListing) -> Bool {
        guard let root = listing.root else { return listing.folders.isEmpty }
        return listing.folders.count == 1 && root.sites.isEmpty
    }

    static func listIntro(_ listing: TeamFolderListing, teamName: String, editable: Bool) -> String {
        if editable {
            return String(format: NBLocalization.text("Everyone a folder is shared with sees it under %@, above their own folders. Its sites act as one account for the team. To bring in a folder you already follow, use Move to team on it in your feed list."), teamName)
        }
        let managers = listing.managerNames
        return TeamReadStatus.plural(NBLocalization.text("%2$@ look after the team's folders. You can collapse them, change how you view them and train on top of them, and your own folders stay private."),
                                     [NSNumber(value: managers.count), TeamReadStatus.listNames(managers)])
    }

    static func emptyText(_ listing: TeamFolderListing, teamName: String, editable: Bool) -> String {
        if editable {
            return String(format: NBLocalization.text("A team folder shows up in the feed list of everyone it is shared with, under %@ and above their own folders. Its sites act as one account for the team: reads, saved stories, training and mutes are shared."), teamName)
        }
        let managers = listing.managerNames
        return TeamReadStatus.plural(NBLocalization.text("Nobody has made a team folder yet. %2$@ can make them, and they show up in your feed list above your own folders."),
                                     [NSNumber(value: managers.count), TeamReadStatus.listNames(managers)])
    }

    /// What a member is told over a folder's settings they read but can't change.
    static func managedText(_ listing: TeamFolderListing) -> String {
        let managers = listing.managerNames
        return TeamReadStatus.plural(NBLocalization.text("%2$@ look after this folder and can change it. You can still collapse it, change how you view it and train on top of it."),
                                     [NSNumber(value: managers.count), TeamReadStatus.listNames(managers)])
    }

    /// Said once on the list when the folder whose settings were open is gone: deleted, or for a member, no longer
    /// theirs.
    static func goneText(title: String?, canEdit: Bool) -> String {
        if canEdit {
            return title.map { String(format: NBLocalization.text("%@ was deleted."), $0) } ?? NBLocalization.text("That folder was deleted.")
        }
        return title.map { String(format: NBLocalization.text("%@ is no longer one of your team folders."), $0) } ??
            NBLocalization.text("That folder is no longer one of your team folders.")
    }

    static func getsText(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> String {
        guard let audience = folder.effectiveAudience else { return NBLocalization.text("Everyone") }
        return TeamReadStatus.plural(NBLocalization.text("%@ teammates"), [NSNumber(value: audience.count)])
    }

    static func assignedText(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> String {
        folder.assignees.isEmpty ? NBLocalization.text("No one") : TeamReadStatus.listNames(listing.names(folder.assignees))
    }

    static func sitesText(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ sites"), [NSNumber(value: count)])
    }

    static func sitesHint(_ count: Int, editable: Bool) -> String {
        guard editable else { return sitesText(count) }
        return TeamReadStatus.plural(NBLocalization.text("%@ sites. A site added here is followed for everyone who gets the folder."),
                                     [NSNumber(value: count)])
    }

    static func whereText(_ listing: TeamFolderListing, _ folder: TeamListedFolder, teamName: String) -> String {
        if folder.isRoot { return NBLocalization.text("The team's top level folder") }
        return String(format: NBLocalization.text("Team folder in %@"), listing.folder(folder.parentId)?.title ?? teamName)
    }

    static func iconText(_ icon: NSDictionary?, isRoot: Bool) -> String {
        if TeamFolderIcon(icon) != nil { return NBLocalization.text("Its own icon") }
        return isRoot ? NBLocalization.text("The team icon") : NBLocalization.text("The plain folder icon")
    }

    /// What is one for the whole team on a site in a team folder, whoever does it (reader_team.js
    /// make_folder_reading_group, apps/team/site_settings.py, apps/team/reads.py): reads only in a shared folder, since
    /// in read receipts and personal ones each person keeps their own, and the rest in every folder. readMode is the
    /// one shown, a switch still out included. The example names a teammate's mute of one of its sites when there is one.
    static func oneForTheTeam(_ folder: TeamListedFolder, readMode: String) -> (items: [String], example: String) {
        let shared = readMode == "shared"
        var items = [NBLocalization.text("Saved stories"), NBLocalization.text("Training"), NBLocalization.text("Mutes"),
                     NBLocalization.text("Notifications"), NBLocalization.text("Site names"), NBLocalization.text("View settings")]
        if shared { items.insert(NBLocalization.text("Reads"), at: 0) }
        let example: String
        if let muted = folder.sites.first(where: { $0.muted && $0.mutedBy != nil }), let username = muted.mutedBy {
            example = String(format: NBLocalization.text("%1$@ muted %2$@, so it is muted for all of you."), username, muted.title)
        } else if shared {
            example = NBLocalization.text("A story anyone reads here is read for all of you, and a site anyone renames is renamed for all of you.")
        } else {
            example = NBLocalization.text("A story anyone saves here is saved for all of you, and a site anyone renames is renamed for all of you.")
        }
        return (items, example)
    }

    static func membersEditHint(allowed: Bool) -> String {
        allowed ?
            NBLocalization.text("Members make, rename, move and delete folders, add, move and remove their sites, choose who gets a folder and assign teammates, as managers do.") :
            NBLocalization.text("Only the owner and managers change folders. Members read them, and can still collapse them, change how they view them and train on top of them.")
    }

    static func membersEditReading(allowed: Bool) -> String {
        allowed ?
            NBLocalization.text("You make, rename, move and delete folders, add, move and remove their sites, choose who gets a folder and assign teammates, as managers do. The owner and managers choose this.") :
            NBLocalization.text("You read the team's folders. The owner and managers choose this.")
    }

    /// What is said before a site leaves a folder for everyone: where it stays, or that it leaves the team.
    static func removeSiteText(_ listing: TeamFolderListing, _ site: TeamListedSite) -> String {
        let others = site.alsoIn.compactMap { listing.folder($0)?.title }
        if others.isEmpty {
            return NBLocalization.text("It leaves the team's feed list. Anyone who also follows it in their own folders keeps it there.")
        }
        return String(format: NBLocalization.text("It stays in %@."), TeamReadStatus.listNames(others))
    }

    // MARK: - Who gets a folder

    /// A folder's id and the ids of every folder inside it, at any depth.
    static func subtree(_ listing: TeamFolderListing, _ folderId: Int?) -> [Int?] {
        guard let start = listing.folder(folderId) else { return [folderId] }
        var ids: [Int?] = [start.folderId]
        var index = 0
        while index < ids.count {
            let current = ids[index]
            for folder in listing.folders where !folder.isRoot && folder.parentId == current && !ids.contains(folder.folderId) {
                ids.append(folder.folderId)
            }
            index += 1
        }
        return ids
    }

    /// Who gets a folder once the folders above it narrow it (apps/team/folders.py TeamFolderTree.effective_audience):
    /// nil for everyone, or the user ids every folder on the way up shares it with. change asks what it would be with
    /// one folder's own audience set to something else.
    static func effectiveAudience(_ listing: TeamFolderListing, _ folderId: Int?,
                                  change: (folderId: Int?, audience: [Int]?)? = nil) -> [Int]? {
        var result: [Int]?
        var folder = listing.folder(folderId)
        var seen: [Int?] = []
        while let current = folder, !seen.contains(current.folderId) {
            seen.append(current.folderId)
            let own: [Int]?
            if let change, change.folderId == current.folderId, !current.isRoot {
                own = change.audience
            } else {
                own = current.audience
            }
            if let own {
                result = result.map { Set($0).intersection(own).sorted() } ?? own.sorted()
            }
            folder = current.isRoot ? nil : listing.folder(current.parentId)
        }
        return result
    }

    static func sees(_ audience: [Int]?, _ userId: Int) -> Bool {
        audience.map { $0.contains(userId) } ?? true
    }

    /// The assignments a new audience for a folder would end: one for each teammate assigned to it or to a folder
    /// inside it who would no longer get that folder. The server drops them when it saves the audience
    /// (apps/team/folder_edits.py set_folder_audience), so the dialog says so before it sends the change.
    static func assignmentsLost(_ listing: TeamFolderListing, _ folderId: Int?, audience: [Int]?) -> [TeamLostAssignment] {
        subtree(listing, folderId).flatMap { id -> [TeamLostAssignment] in
            guard let folder = listing.folder(id) else { return [] }
            let before = effectiveAudience(listing, id)
            let after = effectiveAudience(listing, id, change: (folderId, audience))
            return folder.assignees.filter { sees(before, $0) && !sees(after, $0) }
                .map { TeamLostAssignment(userId: $0, folderId: id) }
        }
    }

    /// Whether a new audience takes the folder from the member making it, who then no longer reaches it and can't give
    /// it back (apps/team/folders.py FolderReach). The owner gets every folder, and managers still list a folder they
    /// don't get.
    static func leavesViewerOut(_ listing: TeamFolderListing, _ folderId: Int?, audience: [Int]?, viewerId: Int, role: String) -> Bool {
        guard role == "member" else { return false }
        return sees(effectiveAudience(listing, folderId), viewerId) &&
            !sees(effectiveAudience(listing, folderId, change: (folderId, audience)), viewerId)
    }

    /// What is asked before a new audience is sent, or nil when it ends nothing (reader_team.js make_audience_confirm):
    /// a member who leaves themselves out is told first, then the teammates' assignments that end are named.
    static func audienceQuestion(_ listing: TeamFolderListing, _ folder: TeamListedFolder, audience: [Int]?, viewerId: Int?,
                                 role: String) -> String? {
        var lost = assignmentsLost(listing, folder.folderId, audience: audience)
        var sentences: [String] = []
        if let viewerId, leavesViewerOut(listing, folder.folderId, audience: audience, viewerId: viewerId, role: role) {
            let others = lost.filter { $0.userId != viewerId }
            sentences.append(String(format: others.count < lost.count ?
                NBLocalization.text("You won't get %@ any more, and your assignment to it ends. Only the owner or a manager can give it back to you.") :
                NBLocalization.text("You won't get %@ any more, and only the owner or a manager can give it back to you."), folder.title))
            lost = others
        }
        if lost.count == 1, let only = lost.first {
            let username = listing.member(only.userId)?.username ?? ""
            let title = listing.folder(only.folderId)?.title ?? ""
            sentences.append(String(format: only.folderId == folder.folderId ?
                NBLocalization.text("%1$@ is assigned to %2$@ and wouldn't get it any more, so that assignment ends.") :
                NBLocalization.text("%1$@ is assigned to %2$@, inside this folder, and wouldn't get it any more, so that assignment ends."),
                username, title))
        } else if lost.count > 1 {
            var userIds: [Int] = []
            for each in lost where !userIds.contains(each.userId) { userIds.append(each.userId) }
            sentences.append(TeamReadStatus.plural(
                NBLocalization.text("%1$@ assignments end, because %2$@ wouldn't get folders they are assigned to any more."),
                [NSNumber(value: lost.count), TeamReadStatus.listNames(listing.names(userIds))]))
        }
        return sentences.isEmpty ? nil : sentences.joined(separator: " ")
    }

    /// Picking chosen teammates starts from everyone who can get the folder now, so nobody loses it until a chip is
    /// cleared (reader_team.js choose_audience).
    static func chosenStart(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> [Int] {
        let parent = folder.isRoot ? nil : effectiveAudience(listing, folder.parentId)
        return (parent ?? listing.members.map(\.userId)).sorted()
    }

    /// A chip turned on or off among chosen teammates.
    static func toggled(_ audience: [Int], _ userId: Int) -> [Int] {
        audience.contains(userId) ? audience.filter { $0 != userId } : (audience + [userId]).sorted()
    }

    // MARK: - Read status

    /// The modes from the least shared to the most (apps/team/models.py TeamFolder.MODE_ORDER).
    static let readModes = ["personal", "receipts", "shared"]

    static func modeName(_ mode: String) -> String {
        switch mode {
        case "receipts": return NBLocalization.text("Read receipts", context: "read mode")
        case "personal": return NBLocalization.text("Personal", context: "read mode")
        default: return NBLocalization.text("Shared", context: "read mode")
        }
    }

    /// What each card says under its name (make_folder_read_mode_group's tips).
    static func modeTip(_ mode: String) -> String {
        switch mode {
        case "receipts": return NBLocalization.text("Everyone reads on their own and sees who has read each story")
        case "personal": return NBLocalization.text("Everyone reads on their own, and nobody sees what anyone reads")
        default: return NBLocalization.text("A story read by anyone is read for everyone")
        }
    }

    static func modeMeaning(_ mode: String) -> String {
        switch mode {
        case "receipts": return NBLocalization.text("Everyone who gets it keeps their own read status, and every story shows who has read it.")
        case "personal": return NBLocalization.text("Everyone who gets it keeps their own read status, and nobody sees what anyone reads.")
        default: return NBLocalization.text("Everyone who gets it shares one read status: a story read by anyone is read for everyone, and shows who read it first.")
        }
    }

    /// How many people get a folder, the owner among them.
    static func people(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> Int {
        folder.effectiveAudience?.count ?? listing.members.count
    }

    /// What the question before a read mode switch says, true to what the server does (apps/team/read_rows.py):
    /// leaving shared, everyone who gets the folder starts from the team's read status and reads on their own;
    /// returning to shared, a story any of them has read is read for all of them, and from personal nobody is named as
    /// its reader; between read receipts and personal everyone keeps their read status and only what is shown changes.
    static func readModeQuestion(from: String, to: String, folderTitle: String, people: Int) -> String {
        let count = NSNumber(value: people)
        let format: String
        if to == "shared" {
            format = from == "personal" ?
                NBLocalization.text("Switch %2$@ back to shared read status? Any story one of the %1$@ teammates who get it has read becomes read for all of them, with nobody named as its reader.") :
                NBLocalization.text("Switch %2$@ back to shared read status? Any story one of the %1$@ teammates who get it has read becomes read for all of them.")
        } else if from == "shared" {
            format = to == "receipts" ?
                NBLocalization.text("Switch %2$@ to read receipts? The %1$@ teammates who get it each start from the team's read status and read on their own from then on, and see who has read each story.") :
                NBLocalization.text("Switch %2$@ to personal read status? The %1$@ teammates who get it each start from the team's read status and read on their own from then on, and nobody sees what anyone reads.")
        } else {
            format = to == "personal" ?
                NBLocalization.text("Switch %2$@ to personal read status? The %1$@ teammates who get it keep their read status as it is. Only what is shown changes: nobody sees who has read each story any more.") :
                NBLocalization.text("Switch %2$@ to read receipts? The %1$@ teammates who get it keep their read status as it is. Only what is shown changes: from now on everyone sees who has read each story.")
        }
        return TeamReadStatus.plural(format, [count, folderTitle])
    }

    /// The sites of a folder that some of the people who get it read in a more shared mode, because another listed
    /// folder holding them is more shared (apps/team/folders.py overlay_data site_modes). The listing names only the
    /// folders the viewer sees, so a folder hidden from a member is never named.
    static func moreSharedSites(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> [TeamMoreSharedSite] {
        let rank = readModes.firstIndex(of: folder.readMode) ?? 2
        let here = folder.effectiveAudience ?? listing.members.map(\.userId)
        return folder.sites.compactMap { site in
            let others = site.alsoIn.compactMap { listing.folder($0) }.filter { (readModes.firstIndex(of: $0.readMode) ?? 2) > rank }
            guard let most = others.max(by: { (readModes.firstIndex(of: $0.readMode) ?? 2) < (readModes.firstIndex(of: $1.readMode) ?? 2) }) else {
                return nil
            }
            let both = Set(here).intersection(most.effectiveAudience ?? listing.members.map(\.userId))
            guard !both.isEmpty else { return nil }
            return TeamMoreSharedSite(feedTitle: site.title, folderTitle: most.title, mode: most.readMode, count: both.count,
                                      everyone: both.count == here.count)
        }
    }

    static func moreSharedText(_ note: TeamMoreSharedSite) -> String {
        if note.mode == "shared" {
            return note.everyone ?
                String(format: NBLocalization.text("%1$@ is also in %2$@, so everyone who gets this folder reads it with shared read status."), note.feedTitle, note.folderTitle) :
                TeamReadStatus.plural(NBLocalization.text("%2$@ is also in %3$@, so the %1$@ teammates who get both read it with shared read status."),
                                      [NSNumber(value: note.count), note.feedTitle, note.folderTitle])
        }
        return note.everyone ?
            String(format: NBLocalization.text("%1$@ is also in %2$@, so everyone who gets this folder reads it with read receipts."), note.feedTitle, note.folderTitle) :
            TeamReadStatus.plural(NBLocalization.text("%2$@ is also in %3$@, so the %1$@ teammates who get both read it with read receipts."),
                                  [NSNumber(value: note.count), note.feedTitle, note.folderTitle])
    }

    // MARK: - Deleting

    /// What deleting a folder takes with it (apps/team/folder_edits.py delete_team_folder): the folders inside it, and
    /// its sites, apart from those another team folder also holds, which stay there.
    static func deleteEffects(_ listing: TeamFolderListing, _ folderId: Int?) -> TeamDeleteEffects {
        let ids = subtree(listing, folderId)
        var counted = Set<Int>()
        var leaving = 0
        var staying: [(feedTitle: String, folderTitle: String)] = []
        for id in ids {
            for site in listing.folder(id)?.sites ?? [] where !counted.contains(site.feedId) {
                counted.insert(site.feedId)
                if let other = site.alsoIn.first(where: { !ids.contains($0) }).flatMap({ listing.folder($0) }) {
                    staying.append((site.title, other.title))
                } else {
                    leaving += 1
                }
            }
        }
        return TeamDeleteEffects(foldersInside: ids.count - 1, leaving: leaving, staying: staying)
    }

    static func deleteText(_ effects: TeamDeleteEffects) -> String {
        var sentences = [effects.foldersInside > 0 ?
            TeamReadStatus.plural(NBLocalization.text("It leaves everyone's feed list, and so do the %@ folders inside it."),
                                  [NSNumber(value: effects.foldersInside)]) :
            NBLocalization.text("It leaves everyone's feed list.")]
        if effects.leaving > 0 {
            sentences.append(TeamReadStatus.plural(NBLocalization.text("%@ sites go with it."), [NSNumber(value: effects.leaving)]))
        }
        if effects.staying.count == 1, let only = effects.staying.first {
            sentences.append(String(format: NBLocalization.text("%1$@ stays in %2$@, where it is too."), only.feedTitle, only.folderTitle))
        } else if effects.staying.count > 1 {
            sentences.append(TeamReadStatus.plural(NBLocalization.text("%@ sites stay, since other team folders have them too."),
                                                   [NSNumber(value: effects.staying.count)]))
        }
        if effects.leaving > 0 || !effects.staying.isEmpty {
            sentences.append(NBLocalization.text("Anyone who also follows one of these sites in their own folders keeps it there."))
        }
        return sentences.joined(separator: " ")
    }

    // MARK: - Where folders and sites can go

    /// The folders a folder can go inside: every listed folder but itself and those inside it
    /// (apps/team/folder_edits.py folder_into_itself).
    static func parentChoices(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> [TeamListedFolder] {
        let inside = subtree(listing, folder.folderId)
        return listing.folders.filter { !inside.contains($0.folderId) }
    }

    /// The folders a site can move to: every listed folder but its own.
    static func siteDestinations(_ listing: TeamFolderListing, _ folder: TeamListedFolder) -> [TeamListedFolder] {
        listing.folders.filter { $0.folderId != folder.folderId }
    }

    /// How deep a folder sits, for stepping its row in.
    static func depth(_ folder: TeamListedFolder) -> Int {
        folder.isRoot ? 0 : max(0, folder.path.count - 1)
    }

    /// How often a site posts, in a week where it posts at least weekly.
    static func frequency(_ site: TeamListedSite) -> String? {
        guard site.storiesPerMonth > 0 else { return nil }
        let perWeek = Int((site.storiesPerMonth * 12 / 52).rounded())
        if perWeek >= 1 { return TeamReadStatus.plural(NBLocalization.text("%@ a week"), [NSNumber(value: perWeek)]) }
        return TeamReadStatus.plural(NBLocalization.text("%@ a month"), [NSNumber(value: Int(site.storiesPerMonth.rounded()))])
    }

    // MARK: - What each control sends

    /// What a change sends. The changes the team's menus also make go out as the menus send them
    /// (TeamMenus.swift request); who gets a folder, who is assigned and its read mode are the settings' own.
    static func request(_ change: TeamFolderSettingChange, teamId: Int) -> TeamMenuRequest {
        func entry(_ folderId: Int?, _ isRoot: Bool) -> TeamFolderEntry { TeamFolderEntry(id: folderId, path: [], isRoot: isRoot) }
        func folderParameter(_ folderId: Int?, _ isRoot: Bool) -> [String: String] {
            TeamMenus.folderParameter(entry(folderId, isRoot), "folder_id")
        }
        var parameters = ["team_id": String(teamId)]
        switch change {
        case let .create(title, parentId):
            return TeamMenus.request(.create(parent: entry(parentId, parentId == nil), title: title), teamId: teamId)
        case let .rename(folderId, title):
            return TeamMenus.request(.rename(entry(folderId, false), title: title), teamId: teamId)
        case let .move(folderId, parentId, parentIsRoot):
            return TeamMenus.request(.move(entry(folderId, false), to: entry(parentId, parentIsRoot)), teamId: teamId)
        case let .delete(folderId):
            return TeamMenus.request(.delete(entry(folderId, false)), teamId: teamId)
        case let .addSite(folderId, isRoot, url):
            return TeamMenus.request(.addSite(to: entry(folderId, isRoot), url: url), teamId: teamId)
        case let .removeSite(folderId, isRoot, feedId):
            return TeamMenus.request(.removeSite(feedId: String(feedId), from: entry(folderId, isRoot)), teamId: teamId)
        case let .moveSite(feedId, fromId, fromRoot, toId, toRoot):
            return TeamMenus.request(.moveSite(feedId: String(feedId), from: entry(fromId, fromRoot), to: entry(toId, toRoot)),
                                     teamId: teamId)
        case let .audience(folderId, isRoot, audience):
            parameters.merge(folderParameter(folderId, isRoot)) { $1 }
            parameters["audience"] = audience == nil ? "everyone" : "chosen"
            return TeamMenuRequest(path: "/team/folders/audience", parameters: parameters,
                                   lists: ["user_ids": (audience ?? []).map(String.init)])
        case let .assignees(folderId, isRoot, userIds):
            parameters.merge(folderParameter(folderId, isRoot)) { $1 }
            return TeamMenuRequest(path: "/team/folders/assignees", parameters: parameters,
                                   lists: ["user_ids": userIds.map(String.init)])
        case let .readMode(folderId, isRoot, mode):
            parameters.merge(folderParameter(folderId, isRoot)) { $1 }
            parameters["read_mode"] = mode
            return TeamMenuRequest(path: "/team/folders/read_mode", parameters: parameters)
        case let .icon(folderId, isRoot, icon):
            // TeamFolders.swift: the team's icon for the folder, as the web sends it (reader_team.js save_folder_icon);
            // none takes it away.
            parameters.merge(folderParameter(folderId, isRoot)) { $1 }
            parameters["icon_type"] = icon?.type ?? "none"
            parameters["icon_data"] = icon?.data ?? ""
            parameters["icon_color"] = icon?.color ?? ""
            parameters["icon_set"] = icon?.set ?? "lucide"
            return TeamMenuRequest(path: "/team/folders/icon", parameters: parameters)
        case let .iconUpload(folderId, isRoot, png):
            parameters.merge(folderParameter(folderId, isRoot)) { $1 }
            return TeamMenuRequest(path: "/team/folders/icon", parameters: parameters,
                                   file: TeamUploadFile(name: "photo", filename: "icon.png", mimeType: "image/png", data: png))
        }
    }

    /// What a typed name or address must be before it is sent.
    static func titleProblem(_ title: String) -> String? {
        title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? NBLocalization.text("Give the folder a name.") : nil
    }

    static func addressProblem(_ address: String) -> String? {
        address.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ?
            NBLocalization.text("Type a site's address, or a name to search for.") : nil
    }
}
