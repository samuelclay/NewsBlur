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

    init?(json: Any?) {
        guard let invite = json as? [String: Any], let id = TeamReadStatus.intValue(invite["id"]) else { return nil }
        self.id = id
        self.email = invite["email"] as? String ?? ""
        self.role = invite["role"] as? String ?? "member"
        self.invitedBy = invite["invited_by"] as? String
        self.expireDate = TeamDialogDates.parse(invite["expire_date"])
    }
}

/// The request for a teammate to take the team over (apps/team/models.py Team.transfer_canonical).
struct TeamDialogTransfer: Equatable {
    let pendingOwnerId: Int
    let pendingOwner: String
    let expireDate: Date?
    let isPendingOwner: Bool
    let plan: String
    /// What taking the team over costs a month: 0 for a team NewsBlur comps.
    let monthlyPrice: Int

    init?(json: Any?) {
        guard let transfer = json as? [String: Any], let pendingOwnerId = TeamReadStatus.intValue(transfer["pending_owner_id"]) else {
            return nil
        }
        self.pendingOwnerId = pendingOwnerId
        self.pendingOwner = transfer["pending_owner"] as? String ?? ""
        self.expireDate = TeamDialogDates.parse(transfer["expire_date"])
        self.isPendingOwner = (transfer["is_pending_owner"] as? NSNumber)?.boolValue == true
        self.plan = transfer["plan"] as? String ?? "team"
        self.monthlyPrice = TeamReadStatus.intValue(transfer["monthly_price"]) ?? 0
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
    let seatLimit: Int
    let seatsUsed: Int
    let role: String
    let members: [TeamDialogMember]
    let transfer: TeamDialogTransfer?
    let canEditFolders: Bool
    /// Whether the team's members may change its folders, nil when the answer doesn't say (Team.members_may_edit_folders).
    let membersEditFolders: Bool?
    /// Whether the viewer may change that (the owner and managers).
    let canChangeMembersEditFolders: Bool
    /// Who bills the team ("stripe", "paypal", "app_store", "play"), "comp" for a team NewsBlur comps, nil before it
    /// is billed or when this answer carries no billing.
    let billingProvider: String?
    /// The pending invites, nil when this answer carries none.
    let invites: [TeamDialogInvite]?
    /// The live join link, nil when there is none or this answer carries none.
    let joinLinkURL: String?

    var isActive: Bool { status == "active" }

    init?(json: Any?) {
        guard let team = json as? [String: Any], let id = TeamReadStatus.intValue(team["id"]) else { return nil }
        self.id = id
        self.name = team["name"] as? String ?? ""
        self.nameNeedsConfirming = (team["name_needs_confirming"] as? NSNumber)?.boolValue == true
        self.plan = team["plan"] as? String ?? "team"
        self.status = team["status"] as? String ?? "active"
        self.seatLimit = TeamReadStatus.intValue(team["seat_limit"]) ?? 10
        self.role = team["role"] as? String ?? "member"
        self.members = (team["members"] as? [Any] ?? []).compactMap(TeamDialogMember.init(json:))
        self.seatsUsed = TeamReadStatus.intValue(team["seats_used"]) ?? members.count
        self.transfer = TeamDialogTransfer(json: team["transfer"])
        self.canEditFolders = (team["can_edit_folders"] as? NSNumber)?.boolValue == true
        self.membersEditFolders = (team["members_edit_folders"] as? NSNumber)?.boolValue
        self.canChangeMembersEditFolders = (team["can_change_members_edit_folders"] as? NSNumber)?.boolValue == true
        if let billing = team["billing"] as? [String: Any] {
            self.billingProvider = (billing["comped"] as? NSNumber)?.boolValue == true ? "comp" : billing["provider"] as? String
        } else {
            self.billingProvider = nil
        }
        self.invites = (team["invites"] as? [Any]).map { $0.compactMap(TeamDialogInvite.init(json:)) }
        self.joinLinkURL = (team["join_link"] as? [String: Any])?["url"] as? String
    }

    var owner: TeamDialogMember? { members.first { $0.role == "owner" } }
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
    var moreSeats = false
}

/// What the viewer may do to one seat (reader_team.js seat_controls).
struct TeamSeatControls: Equatable {
    var changeRole = false
    var remove = false
    var leave = false
}

/// The tabs of the dialog, in the web's order (reader_team.js tabs).
enum TeamDialogTab: String, CaseIterable, Identifiable {
    case members, folders, coverage, activity, billing

    var id: String { rawValue }

    var title: String {
        switch self {
        case .members: return NBLocalization.text("Members")
        case .folders: return NBLocalization.text("Folders")
        case .coverage: return NBLocalization.text("Coverage")
        case .activity: return NBLocalization.text("Activity")
        case .billing: return NBLocalization.text("Billing")
        }
    }

    /// Billing comes with the team plans in the App Store.
    var isComing: Bool { self == .billing }
}

/// One change the dialog sends, each to its own endpoint of apps/team/views.py.
enum TeamDialogChange: Equatable {
    case rename(name: String)
    case invite(emails: String, role: String)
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
    case moreSeats(teamName: String, seats: String, note: String)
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
        case .moreSeats: return "contact"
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

    /// The owner renames the team, invites managers and hands the team over; the owner and managers invite while the
    /// team is active (the answer lists invites only for them, and Team.invite_by_email takes none for a lapsed team),
    /// read the whole activity log and ask for more seats; everyone but the owner can leave. A member's Activity tab
    /// lists the bulk marks of sites they see (apps/team/views.py activity).
    static func abilities(_ team: TeamDialogTeam) -> TeamDialogAbilities {
        let owner = team.role == "owner"
        let manager = owner || team.role == "manager"
        return TeamDialogAbilities(rename: owner, invite: team.invites != nil && team.isActive, inviteManagers: owner,
                                   handOver: owner, leave: !owner, fullActivity: manager, moreSeats: manager)
    }

    /// GET /team/ carries no flag for each seat, so a seat's controls follow the viewer's role as apps/team/views.py
    /// change_role and TeamMember.can_remove check it: the owner sets managers and members and removes either, a manager
    /// removes members, nobody removes the owner or themselves, and everyone but the owner can leave. A refusal shows
    /// the server's words if the two ever disagree.
    static func seatControls(_ team: TeamDialogTeam, viewer: TeamDialogViewer, member: TeamDialogMember) -> TeamSeatControls {
        let isSelf = viewer.isSelf(member)
        let removable = !isSelf && member.role != "owner" &&
            (team.role == "owner" || (team.role == "manager" && member.role == "member"))
        return TeamSeatControls(changeRole: team.role == "owner" && member.role != "owner", remove: removable,
                                leave: isSelf && member.role != "owner")
    }

    /// Whether the teammate asked to take the team over can accept here: a team NewsBlur comps has nothing to pay
    /// (apps/team/views.py accept_transfer), while one that is paid for is taken over by buying its plan
    /// (apps/team/billing.py record_team_payment), which the app doesn't sell yet.
    static func acceptsHandOverInApp(_ transfer: TeamDialogTransfer) -> Bool {
        transfer.monthlyPrice == 0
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
        case let .invite(emails, role):
            path = "/team/invite"
            parameters["emails"] = emails
            parameters["role"] = role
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
        case let .moreSeats(teamName, seats, note):
            path = "/team/contact"
            parameters["team_name"] = teamName
            parameters["seats"] = seats
            parameters["note"] = note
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

    /// Why a request for more seats can't be sent, or nil, with the server's own limits (apps/team/views.py contact):
    /// a one line name of up to 100 characters, a whole number of seats over 10, and a note of up to 2000 characters.
    static func moreSeatsProblem(teamName: String, seats: String, note: String) -> String? {
        let name = teamName.trimmingCharacters(in: .whitespaces)
        if name.isEmpty || name.count > 100 || name.rangeOfCharacter(from: .newlines) != nil {
            return NBLocalization.text("Give the team a name of up to 100 characters.")
        }
        let wanted = seats.trimmingCharacters(in: .whitespaces)
        guard !wanted.isEmpty, wanted.allSatisfy(\.isASCII), wanted.allSatisfy(\.isNumber), let count = Int(wanted), count > 10 else {
            return NBLocalization.text("Ask for more than 10 seats. Both team plans come with up to 10.")
        }
        if note.trimmingCharacters(in: .whitespacesAndNewlines).count > 2000 {
            return NBLocalization.text("That note is too long. Shorten it and send it again.")
        }
        return nil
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

    static func seatsUsed(_ team: TeamDialogTeam) -> String {
        TeamReadStatus.plural(NBLocalization.text("%2$@ of %1$@ seats used"),
                              [NSNumber(value: team.seatLimit), NSNumber(value: team.seatsUsed)])
    }

    static func openSeats(_ team: TeamDialogTeam) -> String {
        let open = max(0, team.seatLimit - team.seatsUsed)
        guard open > 0 else { return NBLocalization.text("Every seat is taken") }
        return TeamReadStatus.plural(NBLocalization.text("%@ seats are open"), [NSNumber(value: open)])
    }

    static func moreSeatsTitle(_ team: TeamDialogTeam) -> String {
        team.seatLimit > 10 ? NBLocalization.text("Need more seats?") : NBLocalization.text("More than 10 teammates?")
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

    static func removeQuestion(_ member: TeamDialogMember) -> String {
        String(format: NBLocalization.text("Remove %@ from the team? Their account goes back to its own plan right away."),
               member.username)
    }

    static func leaveQuestion(_ team: TeamDialogTeam) -> String {
        String(format: NBLocalization.text("Leave %@ now?"), team.name)
    }

    static var leaveHint: String {
        NBLocalization.text("Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep.")
    }

    static func handOverQuestion(_ member: TeamDialogMember, team: TeamDialogTeam) -> String {
        String(format: NBLocalization.text("Ask %1$@ to take over %2$@?"), member.username, team.name)
    }

    /// What handing the team over does to its bill, by who bills it (reader_team.js hand_over_note).
    static func handOverNote(_ team: TeamDialogTeam) -> String {
        switch team.billingProvider {
        case "comp":
            return NBLocalization.text("The team stays comped, so they have nothing to pay, and you stay on as a manager.")
        case "stripe", "paypal":
            return NBLocalization.text("They pay for the team's plan from then on, and you stay on as a manager. The unused part of your month is refunded.")
        case "app_store", "play":
            return NBLocalization.text("They pay for the team's plan from then on, and you stay on as a manager. You get an email with a link to cancel your store subscription.")
        default:
            return NBLocalization.text("They pay for the team's plan from then on, and you stay on as a manager.")
        }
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

    static func transferText(_ team: TeamDialogTeam, _ transfer: TeamDialogTransfer) -> String {
        let owner = team.owner?.username ?? NBLocalization.text("The owner")
        let plan = planName(transfer.plan)
        let date = TeamDialogDates.day(transfer.expireDate)
        if transfer.monthlyPrice == 0 {
            return String(format: NBLocalization.text("NewsBlur comps this team's %1$@ plan, so there is nothing to pay, and %2$@ stays on as a manager. This request runs out on %3$@."),
                          plan, owner, date)
        }
        return String(format: NBLocalization.text("From then on you pay for the team's plan, %1$@ at $%2$@ a month, and %3$@ stays on as a manager. This request runs out on %4$@."),
                      plan, String(transfer.monthlyPrice), owner, date)
    }

    /// Taking over a team that is paid for is buying its plan, which the app sells once the team plans are in the App
    /// Store, so until then it is done on the web.
    static var transferPaysOnTheWeb: String {
        NBLocalization.text("Taking over a team you pay for is done by buying its plan, which comes to the app in a coming update. Until then, accept and pay in the team dialog on the web.")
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

    /// The Billing tab until it comes to the app.
    static func comingText(_ tab: TeamDialogTab) -> String {
        NBLocalization.text("The team's plan and its billing come to the app in a coming update. Until then, they are in the team dialog on the web.")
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
