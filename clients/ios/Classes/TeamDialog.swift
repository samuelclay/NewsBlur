//
//  TeamDialog.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamDialog.swift: the rules of the team dialog (TeamDialogView.swift), kept apart from its drawing so
/// NewsBlurTests/TeamDialogTests.swift can check them: the team as GET /team/ sends it (apps/team/models.py
/// Team.canonical), what the viewer may do with it, what each control sends to apps/team/views.py, and what each answer
/// says. The wording is the web dialog's (media/js/newsblur/reader/reader_team.js).

/// One teammate, as GET /team/ lists them (apps/team/models.py TeamMember.canonical).
struct TeamDialogMember: Equatable, Identifiable {
    let userId: Int
    let username: String
    let role: String
    let joinedDate: Date?
    let photoURL: String?

    var id: Int { userId }

    init?(json: Any?) {
        guard let member = json as? [String: Any], let userId = TeamReadStatus.intValue(member["user_id"]),
              let username = member["username"] as? String else { return nil }
        self.userId = userId
        self.username = username
        self.role = member["role"] as? String ?? "member"
        self.joinedDate = TeamDialogDates.parse(member["joined_date"])
        self.photoURL = member["photo_url"] as? String
    }
}

/// An email invite waiting to be used (apps/team/models.py TeamInvite.canonical).
struct TeamDialogInvite: Equatable, Identifiable {
    let id: Int
    let email: String
    let role: String
    let invitedBy: String?
    let expireDate: Date?
    let folderIds: [Int]
    let groupIds: [Int]

    init?(json: Any?) {
        guard let invite = json as? [String: Any], let id = TeamReadStatus.intValue(invite["id"]) else { return nil }
        self.id = id
        self.email = invite["email"] as? String ?? ""
        self.role = invite["role"] as? String ?? "member"
        self.invitedBy = invite["invited_by"] as? String
        self.expireDate = TeamDialogDates.parse(invite["expire_date"])
        self.folderIds = (invite["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.groupIds = (invite["group_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
    }
}

/// The request for a teammate to take the team over (apps/team/models.py Team.transfer_canonical, with what it costs
/// from apps/team/client_billing.py transfer_terms).
struct TeamDialogTransfer: Equatable {
    let pendingOwnerId: Int
    let pendingOwner: String
    let expireDate: Date?
    let isPendingOwner: Bool
    let plan: String
    let currency: String
    /// What the new owner pays from the day they pay: the team's plan at the rates sold now, a base a month and an
    /// amount for each other teammate who reads a story that month. Nil when the answer doesn't say.
    let baseCents: Int?
    let teammateCents: Int?
    /// The maximum size the team keeps, which the take over pays for.
    let seatLimit: Int?
    /// What taking it over costs, in the server's words.
    let message: String?
    /// NewsBlur comps the team, so taking it over costs nothing and is accepted in the app. The server says so with no
    /// rate version to agree to, or with both prices 0 (common/team_plans.js transfer_is_free). A price missing from the
    /// answer is never read as a comp.
    let comped: Bool

    init?(json: Any?) {
        guard let transfer = json as? [String: Any], let pendingOwnerId = TeamReadStatus.intValue(transfer["pending_owner_id"]) else {
            return nil
        }
        self.pendingOwnerId = pendingOwnerId
        self.pendingOwner = transfer["pending_owner"] as? String ?? ""
        self.expireDate = TeamDialogDates.parse(transfer["expire_date"])
        self.isPendingOwner = (transfer["is_pending_owner"] as? NSNumber)?.boolValue == true
        self.plan = transfer["plan"] as? String ?? "team"
        self.currency = transfer["currency"] as? String ?? "usd"
        self.baseCents = TeamReadStatus.intValue(transfer["base_cents"])
        self.teammateCents = TeamReadStatus.intValue(transfer["teammate_cents"])
        self.seatLimit = TeamReadStatus.intValue(transfer["seat_limit"])
        self.message = (transfer["message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.comped = transfer["rate_version"] is NSNull || (baseCents == 0 && teammateCents == 0)
    }
}

/// The team as GET /team/ and every change's answer send it (apps/team/models.py Team.canonical). What only some
/// roles see is there only in their answers: billing for the owner, the pending invites and the join link for the owner
/// and managers.
struct TeamDialogTeam: Equatable {
    let id: Int
    let name: String
    let nameNeedsConfirming: Bool
    let plan: String
    let status: String
    /// The team's maximum size, owner included, which its owner sets on the web; nil when the answer doesn't say.
    let seatLimit: Int?
    let seatsUsed: Int
    /// Whether the viewer may change the maximum size: the owner, on the web.
    let canChangeSeatLimit: Bool
    let role: String
    let members: [TeamDialogMember]
    let transfer: TeamDialogTransfer?
    let canEditFolders: Bool
    /// Whether the team's members may change its folders, nil when the answer doesn't say (Team.members_may_edit_folders).
    let membersEditFolders: Bool?
    /// Whether the viewer may change that (the owner and managers).
    let canChangeMembersEditFolders: Bool
    /// The team's billing, which only its owner's answers carry (TeamBilling.swift).
    let billing: TeamDialogBilling?
    /// The pending invites, nil when this answer carries none.
    let invites: [TeamDialogInvite]?
    /// The live join link, nil when there is none or this answer carries none.
    let joinLinkURL: String?
    /// On a team whose single sign-on closes the accounts it made when their seat ends (apps/team/sso_accounts.py
    /// removal_closes_account), the teammates whose account a removal closes and the server's sentence saying so; nil
    /// on any other team, for a member, and from an older server. Only the owner's and managers' answers carry it.
    let removalClosesAccount: TeamDialogClosing?
    /// On a team where a removal signs the person out (apps/team/sso_sessions.py removal_sign_out_message), the
    /// server's sentence saying so, else nil. Only the owner's and managers' answers carry it.
    let removalSignsOut: String?
    /// When leaving would close the viewer's own account, which the team's single sign-on made
    /// (apps/team/sso_accounts.py leaving_closes_account), the server's sentence saying so, else nil.
    let leavingClosesAccount: String?
    /// Whether the team requires single sign-on now. GET /team/ says so by sending personal_email at all, which it
    /// sends null on any other team (contract "GET /team/ gains personal_email"; common/team_security.js requires_sso).
    let requiresSingleSignOn: Bool
    /// Active and upcoming Time off entries when the team has schedules enabled (Step 18).
    let timeOff: [TeamTimeOff]
    let coverageReport: Bool

    var isActive: Bool { status == "active" }

    init?(json: Any?) {
        guard let team = json as? [String: Any], let id = TeamReadStatus.intValue(team["id"]) else { return nil }
        self.id = id
        self.name = team["name"] as? String ?? ""
        self.nameNeedsConfirming = (team["name_needs_confirming"] as? NSNumber)?.boolValue == true
        self.plan = team["plan"] as? String ?? "team"
        self.status = team["status"] as? String ?? "active"
        self.seatLimit = TeamReadStatus.intValue(team["seat_limit"])
        self.canChangeSeatLimit = (team["can_change_seat_limit"] as? NSNumber)?.boolValue == true
        self.role = team["role"] as? String ?? "member"
        self.members = (team["members"] as? [Any] ?? []).compactMap(TeamDialogMember.init(json:))
        self.seatsUsed = TeamReadStatus.intValue(team["seats_used"]) ?? members.count
        self.transfer = TeamDialogTransfer(json: team["transfer"])
        self.canEditFolders = (team["can_edit_folders"] as? NSNumber)?.boolValue == true
        self.membersEditFolders = (team["members_edit_folders"] as? NSNumber)?.boolValue
        self.canChangeMembersEditFolders = (team["can_change_members_edit_folders"] as? NSNumber)?.boolValue == true
        self.billing = TeamDialogBilling(json: team["billing"])
        self.invites = (team["invites"] as? [Any]).map { $0.compactMap(TeamDialogInvite.init(json:)) }
        self.joinLinkURL = (team["join_link"] as? [String: Any])?["url"] as? String
        self.removalClosesAccount = TeamDialogClosing(json: team["removal_closes_account"])
        self.removalSignsOut = (team["removal_signs_out"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.leavingClosesAccount = (team["leaving_closes_account"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.requiresSingleSignOn = team["personal_email"] is [String: Any]
        self.timeOff = (team["time_off"] as? [Any] ?? []).compactMap(TeamTimeOff.init(json:))
        self.coverageReport = (team["coverage_report"] as? NSNumber)?.boolValue ?? true
    }

    var owner: TeamDialogMember? { members.first { $0.role == "owner" } }
}

/// GET /team/'s removal_closes_account (contract "Closed accounts"): the teammates whose account this team's single
/// sign-on made, which removing them closes, and the server's sentence for their Remove question.
struct TeamDialogClosing: Equatable {
    let userIds: Set<Int>
    let message: String

    init?(json: Any?) {
        guard let closing = json as? [String: Any], let message = closing["message"] as? String, !message.isEmpty else {
            return nil
        }
        self.userIds = Set((closing["user_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue))
        self.message = message
    }
}

/// What a question before removing a teammate or leaving says: the question, the server's sentences that follow it,
/// each on its own line and as sent, and what its button says.
struct TeamDialogConfirmation: Equatable {
    let question: String
    let sentences: [String]
    let button: String

    /// The sentences under the question, one to a line, or nil for none.
    var message: String? { sentences.isEmpty ? nil : sentences.joined(separator: "\n") }
}

/// Who is looking: the signed in account, by its user id from the feed list when the app has it and by its username
/// otherwise.
struct TeamDialogViewer: Equatable {
    let userId: Int?
    let username: String?

    func isSelf(_ member: TeamDialogMember) -> Bool {
        if let userId { return member.userId == userId }
        return member.username == username
    }
}

/// Which parts of the dialog the viewer gets (media/js/newsblur/reader/reader_team.js team_sections).
struct TeamDialogAbilities: Equatable {
    var rename = false
    var invite = false
    var inviteManagers = false
    var handOver = false
    var leave = false
    var fullActivity = false
}

/// What the viewer may do to one seat (reader_team.js seat_controls).
struct TeamSeatControls: Equatable {
    var changeRole = false
    var remove = false
    var leave = false
}

/// The semantic accent color for a team dialog tab's icon chip (TeamDialogView.swift).
enum TeamDialogTabAccent: String, Equatable {
    case blue
    case indigo
    case teal
    case orange
    case purple
    case red
    case green
    case cyan
    case pink
}

/// The 4 grouped sidebar sections of the team dialog (reader_team.js tab_sections).
enum TeamDialogSection: String, CaseIterable, Identifiable, Equatable {
    case team
    case content
    case monitoring
    case settings

    var id: String { rawValue }

    var title: String {
        switch self {
        case .team: return NBLocalization.text("Team")
        case .content: return NBLocalization.text("Content")
        case .monitoring: return NBLocalization.text("Monitoring")
        case .settings: return NBLocalization.text("Settings")
        }
    }

    var tabs: [TeamDialogTab] {
        switch self {
        case .team: return [.members, .groups, .activity]
        case .content: return [.folders, .sources, .searchAI, .digests]
        case .monitoring: return [.coverage, .notifications, .usage]
        case .settings: return [.integrations, .security, .billing]
        }
    }
}

/// The 13 first-class screens of the team dialog, in section order (reader_team.js tab_sections).
enum TeamDialogTab: String, CaseIterable, Identifiable {
    // Team
    case members = "members"
    case groups = "groups"
    case activity = "activity"
    // Content
    case folders = "folders"
    case sources = "sources"
    case searchAI = "search_ai"
    case digests = "digests"
    // Monitoring
    case coverage = "coverage"
    case notifications = "notifications"
    case usage = "usage"
    // Settings
    case integrations = "integrations"
    case security = "security"
    case billing = "billing"

    var id: String { rawValue }

    var section: TeamDialogSection {
        switch self {
        case .members, .groups, .activity: return .team
        case .folders, .sources, .searchAI, .digests: return .content
        case .coverage, .notifications, .usage: return .monitoring
        case .integrations, .security, .billing: return .settings
        }
    }

    var title: String {
        switch self {
        case .members: return NBLocalization.text("Members")
        case .groups: return NBLocalization.text("Groups & Workspaces")
        case .activity: return NBLocalization.text("Activity")
        case .folders: return NBLocalization.text("Folders")
        case .sources: return NBLocalization.text("Sources")
        case .searchAI: return NBLocalization.text("Search & AI")
        case .digests: return NBLocalization.text("Digests & reports")
        case .coverage: return NBLocalization.text("Coverage")
        case .notifications: return NBLocalization.text("Notifications")
        case .usage: return NBLocalization.text("Usage")
        case .integrations: return NBLocalization.text("Integrations")
        case .security: return NBLocalization.text("Security")
        case .billing: return NBLocalization.text("Billing")
        }
    }

    var symbolName: String {
        switch self {
        case .members: return "person.3.fill"
        case .groups: return "building.2.fill"
        case .activity: return "waveform.path.ecg"
        case .folders: return "folder.fill"
        case .sources: return "dot.radiowaves.up.forward"
        case .searchAI: return "sparkles"
        case .digests: return "newspaper.fill"
        case .coverage: return "calendar"
        case .notifications: return "bell.fill"
        case .usage: return "chart.bar.fill"
        case .integrations: return "link"
        case .security: return "lock.shield.fill"
        case .billing: return "creditcard.fill"
        }
    }

    var accent: TeamDialogTabAccent {
        switch self {
        case .members: return .blue
        case .groups: return .indigo
        case .activity: return .teal
        case .folders: return .orange
        case .sources: return .purple
        case .searchAI: return .red
        case .digests: return .green
        case .coverage: return .blue
        case .notifications: return .orange
        case .usage: return .teal
        case .integrations: return .cyan
        case .security: return .pink
        case .billing: return .green
        }
    }
}

/// One change the dialog sends, each to its own endpoint of apps/team/views.py.
enum TeamDialogChange: Equatable {
    case rename(name: String)
    case invite(emails: String, role: String, folderIds: [Int] = [], groupIds: [Int] = [])
    case revokeInvite(inviteId: Int)
    case makeJoinLink
    case turnOffJoinLink
    case changeRole(userId: Int, role: String)
    case remove(userId: Int)
    case leave
    case handOver(userId: Int)
    case cancelHandOver
    case declineHandOver
    case acceptHandOver
    case undo(undoId: Int)
    /// Undo of the team's reorganization with AI, named by its Activity entry's details.reorganization_id.
    case undoReorganize(reorganizationId: Int)
    case membersEditFolders(allowed: Bool)

    /// The control the change belongs to, which shows the change's refusal and stays off while it is out.
    var key: String {
        switch self {
        case .rename: return "name"
        case .invite: return "invite"
        case let .revokeInvite(inviteId): return "revoke:\(inviteId)"
        case .makeJoinLink, .turnOffJoinLink: return "join_link"
        case let .changeRole(userId, _): return "role:\(userId)"
        case let .remove(userId): return "remove:\(userId)"
        case .leave: return "leave"
        case .handOver, .cancelHandOver: return "hand_over"
        case .declineHandOver, .acceptHandOver: return "transfer"
        case let .undo(undoId): return "undo:\(undoId)"
        case let .undoReorganize(reorganizationId): return "reorganize:\(reorganizationId)"
        case .membersEditFolders: return "members_edit_folders"
        }
    }
}

/// What a change's answer says.
enum TeamDialogAnswer: Equatable {
    /// It went through. team is the team as it is now when the answer carries one; leaving answers with none.
    case done(team: TeamDialogTeam?)
    case refused(message: String)
}

enum TeamDialogRules {

    // MARK: - What the viewer may do

    /// Flat-team principle: every active teammate can rename, invite, manage folders, rules, security, and billing,
    /// and read the full activity log. Only the current owner initiates ownership transfer.
    static func abilities(_ team: TeamDialogTeam) -> TeamDialogAbilities {
        let owner = team.role == "owner"
        return TeamDialogAbilities(rename: true, invite: team.invites != nil && team.isActive, inviteManagers: false,
                                   handOver: owner, leave: !owner, fullActivity: true)
    }

    /// Flat-team principle: every teammate (Owner and Member) sees all 13 screens in section order
    /// (reader_team.js tab_sections). Before the team is read, no tabs are shown.
    static func tabs(_ team: TeamDialogTeam?) -> [TeamDialogTab] {
        guard team != nil else { return [] }
        return TeamDialogSection.allCases.flatMap(\.tabs)
    }

    /// The 4 grouped sidebar sections with their visible tabs for this team, or empty before the team is read.
    static func sections(_ team: TeamDialogTeam?) -> [(section: TeamDialogSection, tabs: [TeamDialogTab])] {
        let visible = Set(tabs(team))
        guard !visible.isEmpty else { return [] }
        return TeamDialogSection.allCases.compactMap { section in
            let sectionTabs = section.tabs.filter { visible.contains($0) }
            return sectionTabs.isEmpty ? nil : (section, sectionTabs)
        }
    }

    /// The tab drawn: the one picked, or Members when the viewer doesn't get it.
    static func shownTab(_ picked: TeamDialogTab, team: TeamDialogTeam?) -> TeamDialogTab {
        tabs(team).contains(picked) ? picked : .members
    }

    /// Flat-team principle: any active teammate can remove any other non-owner member; nobody removes the owner or
    /// themselves. Roles are flat (Owner + Member only).
    static func seatControls(_ team: TeamDialogTeam, viewer: TeamDialogViewer, member: TeamDialogMember) -> TeamSeatControls {
        let isSelf = viewer.isSelf(member)
        return TeamSeatControls(changeRole: false, remove: !isSelf && member.role != "owner",
                                leave: isSelf && member.role != "owner")
    }

    /// Whether the teammate asked to take the team over accepts it in the app: a team NewsBlur comps, with nothing to
    /// pay (apps/team/views.py accept_transfer). One that is paid for is taken over by paying for its plan on the web,
    /// as team plans are bought and managed there alone; the server answers an Accept for it transfer_needs_payment.
    static func acceptsHandOverInApp(_ transfer: TeamDialogTransfer) -> Bool {
        transfer.comped
    }

    /// The teammates the owner can hand the team to: everyone but the owner.
    static func handOverCandidates(_ team: TeamDialogTeam) -> [TeamDialogMember] {
        team.members.filter { $0.role != "owner" }
    }

    // MARK: - What each control sends

    static func request(_ change: TeamDialogChange, teamId: Int) -> TeamMenuRequest {
        var parameters = ["team_id": String(teamId)]
        let path: String
        switch change {
        case let .rename(name):
            path = "/team/rename"
            parameters["name"] = name
        case let .invite(emails, role, folderIds, groupIds):
            path = "/team/invite"
            parameters["emails"] = emails
            parameters["role"] = role
            var lists: [String: [String]] = [:]
            let cleanFolders = Array(Set(folderIds)).sorted().map(String.init)
            let cleanGroups = Array(Set(groupIds)).sorted().map(String.init)
            if !cleanFolders.isEmpty { lists["folder_ids"] = cleanFolders }
            if !cleanGroups.isEmpty { lists["group_ids"] = cleanGroups }
            return TeamMenuRequest(path: path, parameters: parameters, lists: lists)
        case let .revokeInvite(inviteId):
            path = "/team/revoke_invite"
            parameters["invite_id"] = String(inviteId)
        case .makeJoinLink:
            path = "/team/join_link"
        case .turnOffJoinLink:
            path = "/team/revoke_join_link"
        case let .changeRole(userId, role):
            path = "/team/change_role"
            parameters["user_id"] = String(userId)
            parameters["role"] = role
        case let .remove(userId):
            path = "/team/remove_member"
            parameters["user_id"] = String(userId)
        case .leave:
            path = "/team/leave"
        case let .handOver(userId):
            path = "/team/transfer_ownership"
            parameters["user_id"] = String(userId)
        case .cancelHandOver:
            path = "/team/cancel_transfer"
        case .declineHandOver:
            path = "/team/decline_transfer"
        case .acceptHandOver:
            path = "/team/accept_transfer"
        case let .undo(undoId):
            path = "/team/undo_mark_read"
            parameters["undo_id"] = String(undoId)
        case let .undoReorganize(reorganizationId):
            path = "/team/undo_reorganize"
            parameters["reorganization_id"] = String(reorganizationId)
        case let .membersEditFolders(allowed):
            path = "/team/members_edit_folders"
            parameters["allowed"] = allowed ? "true" : "false"
        }
        return TeamMenuRequest(path: path, parameters: parameters)
    }

    /// The role an invite sends: what the owner picked, and member for a manager, who can't invite managers.
    static func inviteRole(_ team: TeamDialogTeam, picked: String) -> String {
        abilities(team).inviteManagers ? picked : "member"
    }

    /// The Activity tab's page of the log (GET /team/activity).
    static func activityRequest(teamId: Int, page: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/activity", parameters: ["team_id": String(teamId), "page": String(page)])
    }

    // MARK: - What the server answers

    static func answer(_ response: Any?) -> TeamDialogAnswer {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]) else {
            return .refused(message: failedMessage)
        }
        if code < 0 { return .refused(message: refusalMessage(answer)) }
        return .done(team: TeamDialogTeam(json: answer["team"]))
    }

    static var failedMessage: String {
        NBLocalization.text("That didn't go through. Check your connection and try again.")
    }

    /// A refusal in the server's own words, with the addresses it couldn't read after it (reader_team.js fail).
    static func refusalMessage(_ answer: [String: Any]) -> String {
        guard let message = answer["message"] as? String, !message.isEmpty else { return failedMessage }
        if let invalid = answer["invalid_emails"] as? [String], !invalid.isEmpty {
            return String(format: NBLocalization.text("%1$@ These don't look like addresses: %2$@"), message,
                          invalid.joined(separator: ", "))
        }
        return message
    }

    // MARK: - What is checked before sending

    /// Why the team's new name can't be sent, or nil. The server checks the rest (apps/team/views.py _clean_name).
    static func nameProblem(_ name: String) -> String? {
        name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? NBLocalization.text("Give the team a name.") : nil
    }

    /// Why invites can't be sent, or nil. The server reads the addresses and names the ones it can't.
    static func inviteProblem(_ emails: String) -> String? {
        inviteCount(emails) == 0 ? NBLocalization.text("Add at least one email address.") : nil
    }

    /// How many addresses were typed, between commas, spaces, semicolons or new lines (apps/team/views.py _emails_from).
    static func inviteCount(_ emails: String) -> Int {
        emails.components(separatedBy: CharacterSet(charactersIn: ",;").union(.whitespacesAndNewlines))
            .filter { !$0.isEmpty }.count
    }
}

/// TeamDialog.swift: the dialog's sentences, each the web's (reader_team.js).
enum TeamDialogText {
    static func planName(_ plan: String?) -> String {
        switch plan {
        case "premium": return NBLocalization.text("Premium")
        case "archive": return NBLocalization.text("Premium Archive")
        case "archive_extra": return NBLocalization.text("Premium Archive Extra")
        case "pro": return NBLocalization.text("Premium Pro")
        case "team": return NBLocalization.text("Premium Team")
        case "team_enterprise": return NBLocalization.text("Premium Team Enterprise")
        default: return plan ?? ""
        }
    }

    static func roleName(_ role: String) -> String {
        switch role {
        case "owner": return NBLocalization.text("Owner")
        case "manager": return NBLocalization.text("Manager")
        default: return NBLocalization.text("Member")
        }
    }

    /// What a role card says the role does (reader_team.js make_role_cards).
    static func roleExplanation(_ role: String) -> String? {
        switch role {
        case "member": return NBLocalization.text("Reads with the team")
        case "manager": return NBLocalization.text("Invites and removes members and sees the whole activity log")
        default: return nil
        }
    }

    /// Compact metadata line under the team name in the sidebar header ("4 teammates" or "4 teammates · Enterprise").
    static func sidebarMeta(_ team: TeamDialogTeam) -> String {
        let count = team.members.count
        var parts: [String] = []
        if count > 0 {
            parts.append(count == 1
                ? NBLocalization.text("1 teammate")
                : String(format: NBLocalization.text("%d teammates"), count))
        }
        if team.plan == "team_enterprise" {
            parts.append(NBLocalization.text("Enterprise"))
        }
        return parts.joined(separator: " · ")
    }

    /// How many people are on the team out of its maximum size (reader_team.js make_team_group).
    static func teamSize(_ team: TeamDialogTeam, limit: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%2$@ of a maximum of %1$@ people"),
                              [NSNumber(value: limit), NSNumber(value: team.seatsUsed)])
    }

    static func openPlaces(_ team: TeamDialogTeam, limit: Int) -> String {
        let open = max(0, limit - team.seatsUsed)
        guard open > 0 else { return NBLocalization.text("Every place is taken") }
        return TeamReadStatus.plural(NBLocalization.text("%@ places are open"), [NSNumber(value: open)])
    }

    /// Whether the team is at its maximum size, so an invite can't be used until a place opens.
    static func isFull(_ team: TeamDialogTeam) -> Bool {
        team.seatLimit.map { team.seatsUsed >= $0 } ?? false
    }

    /// The invite box's line on a team at its maximum size: the owner raises it, a manager asks the owner to.
    static func fullLine(_ team: TeamDialogTeam) -> String {
        team.canChangeSeatLimit ?
            NBLocalization.text("The team is at its maximum size, so nobody can join until a place opens or you raise it.") :
            NBLocalization.text("The team is at its maximum size, so nobody can join until a place opens or the owner raises it.")
    }

    static func joined(_ member: TeamDialogMember) -> String {
        String(format: NBLocalization.text("Joined %@"), TeamDialogDates.day(member.joinedDate))
    }

    static func inviteMeta(_ invite: TeamDialogInvite) -> String {
        let format = invite.role == "manager" ?
            NBLocalization.text("Manager, invited by %1$@, until %2$@") :
            NBLocalization.text("Member, invited by %1$@, until %2$@")
        return String(format: format, invite.invitedBy ?? NBLocalization.text("someone"), TeamDialogDates.day(invite.expireDate))
    }

    static func invitesWaiting(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ invites"), [NSNumber(value: count)])
    }

    /// What the question before removing one teammate says (reader_team.js remove_confirmation). Removing a teammate
    /// whose account the team's single sign-on made closes it, so the question leaves out their plan and the server's
    /// closing sentence follows it; on a team where a removal signs the person out, that sentence comes last, for every
    /// teammate. Both are shown as the server sent them, and an answer without the keys reads as one where a removal
    /// does neither.
    static func removeConfirmation(_ member: TeamDialogMember, team: TeamDialogTeam) -> TeamDialogConfirmation {
        let closing = team.removalClosesAccount.flatMap { $0.userIds.contains(member.userId) ? $0.message : nil }
        let question = closing == nil ?
            String(format: NBLocalization.text("Remove %@ from the team? Their account goes back to its own plan right away."),
                   member.username) :
            String(format: NBLocalization.text("Remove %@ from the team?"), member.username)
        return TeamDialogConfirmation(question: question, sentences: [closing, team.removalSignsOut].compactMap { $0 },
                                      button: NBLocalization.text("Remove"))
    }

    /// What the question before leaving says (reader_team.js leave_confirmation): when leaving closes the viewer's
    /// account, which the team's single sign-on made, the server's sentence follows the question as sent and the
    /// button says the account closes; otherwise the plan's sentence follows it and the button says Leave, as before.
    static func leaveConfirmation(_ team: TeamDialogTeam) -> TeamDialogConfirmation {
        let question = String(format: NBLocalization.text("Leave %@ now?"), team.name)
        guard let closing = team.leavingClosesAccount else {
            return TeamDialogConfirmation(question: question, sentences: [leaveHint], button: NBLocalization.text("Leave"))
        }
        return TeamDialogConfirmation(question: question, sentences: [closing], button: NBLocalization.text("Leave and close it"))
    }

    /// What a member of a team that requires single sign-on reads under the team's name (reader_team.js
    /// sso_member_line), or nil: the owner and managers have the Security tab, which says more.
    static func ssoMemberLine(_ team: TeamDialogTeam) -> String? {
        guard team.role == "member", team.requiresSingleSignOn else { return nil }
        return NBLocalization.text("Your team signs in with single sign-on.")
    }

    /// What the Leave row says under its name: the server's sentence when leaving closes the account, else the plan's.
    static func leaveRowHint(_ team: TeamDialogTeam) -> String {
        team.leavingClosesAccount ?? leaveHint
    }

    static var leaveHint: String {
        NBLocalization.text("Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep.")
    }

    static func handOverQuestion(_ member: TeamDialogMember, team: TeamDialogTeam) -> String {
        String(format: NBLocalization.text("Ask %1$@ to take over %2$@?"), member.username, team.name)
    }

    /// What handing the team over does to its bill (reader_team.js hand_over_note): a comp stays free, and a team
    /// Stripe bills is the new owner's to pay from the day they take it over, with the unused part of this month's base
    /// refunded and the teammates who read before then charged to the owner.
    static func handOverNote(_ team: TeamDialogTeam) -> String {
        guard let billing = team.billing else {
            return NBLocalization.text("They pay for the team's plan from then on, and you stay on as a member.")
        }
        if billing.comped {
            return NBLocalization.text("The team stays comped, so they have nothing to pay, and you stay on as a member.")
        }
        return NBLocalization.text("They pay for the team from the day they take it over, and you stay on as a member. The unused part of this month's base is refunded to you, and the teammates who read a story before then are charged to you.")
    }

    static func waitingFor(_ transfer: TeamDialogTransfer) -> String {
        String(format: NBLocalization.text("Waiting for %@"), transfer.pendingOwner)
    }

    static func waitingUntil(_ transfer: TeamDialogTransfer) -> String {
        String(format: NBLocalization.text("They have until %@ to take over the team."), TeamDialogDates.day(transfer.expireDate))
    }

    /// The request the chosen teammate sees (reader_team.js make_transfer_request).
    static func transferTitle(_ team: TeamDialogTeam) -> String {
        String(format: NBLocalization.text("%1$@ asked you to take over %2$@"),
               team.owner?.username ?? NBLocalization.text("The owner"), team.name)
    }

    /// Who stays on and until when (reader_team.js make_transfer_request). What it costs is the server's sentence,
    /// transfer.message, shown above it.
    static func transferText(_ team: TeamDialogTeam, _ transfer: TeamDialogTransfer) -> String {
        let owner = team.owner?.username ?? NBLocalization.text("The owner")
        let date = TeamDialogDates.day(transfer.expireDate)
        if transfer.comped {
            return String(format: NBLocalization.text("%1$@ stays on as a member. This request runs out on %2$@."), owner, date)
        }
        return String(format: NBLocalization.text("From the day you pay, the team is yours, and %1$@ stays on as a member. This request runs out on %2$@."),
                      owner, date)
    }

    /// The most a month can cost at the size the team keeps, its base and the teammate rate for everyone else on it
    /// (common/team_plans.js most_a_month_cents), for a team that is paid for; nil for a comp or without its prices.
    static func transferMost(_ transfer: TeamDialogTransfer) -> String? {
        guard !transfer.comped, let base = transfer.baseCents, let teammate = transfer.teammateCents, let size = transfer.seatLimit,
              size >= 1 else { return nil }
        let cents = base + (size - 1) * teammate
        return TeamReadStatus.plural(NBLocalization.text("At its maximum size of %1$@ people, the team costs at most %2$@ a month."),
                                     [NSNumber(value: size), TeamMoney.text(cents, currency: transfer.currency) as NSString])
    }

    /// The notice on a team whose plan has ended (reader_team.js make_ended_notice).
    static func endedNotice(_ team: TeamDialogTeam) -> String {
        if team.role == "owner" {
            return NBLocalization.text("The team's plan has ended, so everyone on it is back on their own plan. Paying for it again brings the team straight back.")
        }
        return String(format: NBLocalization.text("The team's plan has ended, so everyone on it is back on their own plan. When %@ pays for it again, the team comes straight back."),
                      team.owner?.username ?? NBLocalization.text("The owner"))
    }

    static func leftNotice(_ teamName: String) -> String {
        String(format: NBLocalization.text("You left %@. Your account is back on its own plan."), teamName)
    }
}

/// TeamDialog.swift: the server's dates, read and written as the web writes them.
enum TeamDialogDates {
    /// The server's dates are UTC with no zone, "2026-12-11 21:25:54.590000" (utils/json_functions.py).
    static func parse(_ value: Any?) -> Date? {
        guard let text = value as? String, text.count >= 19 else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return formatter.date(from: String(text.prefix(19)).replacingOccurrences(of: "T", with: " "))
    }

    /// The interface language, with Western digits as the web writes its dates (reader_team.js format_day).
    private static var locale: Locale { Locale(identifier: TeamReadStatus.language + "@numbers=latn") }

    /// "December 11, 2026".
    static func day(_ date: Date?) -> String {
        guard let date else { return "" }
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.dateStyle = .long
        formatter.timeStyle = .none
        return formatter.string(from: date)
    }

    /// "Oct 5", a day of this month without its year (reader_team.js format_short_day).
    static func shortDay(_ date: Date?) -> String {
        guard let date else { return "" }
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.setLocalizedDateFormatFromTemplate("MMMd")
        return formatter.string(from: date)
    }

    /// "Nov 27, 9:25 PM", with the year when it isn't this year (reader_team.js format_moment).
    static func moment(_ date: Date?, now: Date = Date()) -> String {
        guard let date else { return "" }
        let calendar = Calendar.current
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.setLocalizedDateFormatFromTemplate(calendar.component(.year, from: date) == calendar.component(.year, from: now) ?
                                                     "MMMdjmm" : "yMMMdjmm")
        return formatter.string(from: date)
    }
}
