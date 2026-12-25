//
//  TeamJoin.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamJoin.swift: the join screen a person sees when they open an invite to a team, an email invite or a join link
/// (apps/team/models.py TeamInvite.join_url, https://<host>/team/join/<token>). It says which team and who invited them,
/// what joining means and what stays private, and what happens to a plan they pay for themselves, then joins on their
/// word. Every answer the server can give (apps/team/views.py invite_preview and accept_invite) has its own screen, in the
/// web's words (media/js/newsblur/common/team_join.js and reader/reader_team_join.js). It opens from the link itself
/// (NewsBlurAppDelegate.m openURL: and handleUniversalLink:) and from "Have an invite link?" in the settings menu, which
/// takes a pasted link.

/// What an invite is for (TeamInvite.preview), with what the server says about the signed in viewer.
struct TeamJoinInvite: Equatable {
    let teamName: String
    let memberCount: Int
    let inviter: String?
    let role: String
    let kind: String
    /// What joining does to a plan the person pays for themselves (apps/team/grants.py own_plan_on_join), or nil.
    let ownPlanMessage: String?
    /// The store's subscriptions page for a plan a store bills ("app_store" or "play"), with its address.
    let ownPlanStore: String?
    let ownPlanManageURL: String?
    /// An email invite sent to an address other than the account's own, which this account can still use, once.
    let sentToOtherEmail: Bool

    init?(json: Any?) {
        guard let invite = json as? [String: Any], let teamName = invite["team_name"] as? String else { return nil }
        self.teamName = teamName
        self.memberCount = TeamReadStatus.intValue(invite["member_count"]) ?? 0
        self.inviter = invite["inviter"] as? String
        self.role = invite["role"] as? String ?? "member"
        self.kind = invite["kind"] as? String ?? "link"
        let ownPlan = invite["own_plan"] as? [String: Any]
        self.ownPlanMessage = (ownPlan?["message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.ownPlanStore = ownPlan?["subscription"] as? String
        self.ownPlanManageURL = ownPlan?["manage_url"] as? String
        self.sentToOtherEmail = kind == "email" && (invite["sent_to_other_email"] as? NSNumber)?.boolValue == true
    }
}

/// A server as an invite link or the app's own url names it: its host, and its port, the scheme's own (443 for https,
/// 80 for http) when none is written.
struct TeamInviteOrigin: Equatable {
    let host: String
    let port: Int

    init(host: String, port: Int = 443) {
        self.host = host.lowercased()
        self.port = port
    }

    init?(url: URL) {
        guard let host = url.host?.lowercased(), !host.isEmpty else { return nil }
        self.init(host: host, port: url.port ?? (url.scheme?.lowercased() == "http" ? 80 : 443))
    }

    /// How the screen names it: the host, with the port when it isn't the scheme's own.
    var name: String { port == 443 || port == 80 ? host : "\(host):\(port)" }
}

/// An invite as it was opened or pasted: its token, and the server its link names, nil for the app's own newsblur://
/// link and a token on its own.
struct TeamInviteLink: Equatable {
    let token: String
    let origin: TeamInviteOrigin?
}

/// What opening an invite does (TeamJoinRules.opening).
enum TeamInviteOpening: Equatable {
    case invite(token: String)
    /// A link made on another server, whose token is sent nowhere.
    case otherServer(host: String)
    case notInvite
}

/// The screen for an invite.
enum TeamJoinState: Equatable {
    case loading
    /// They can join.
    case ready(TeamJoinInvite)
    /// They're on this team already.
    case alreadyMember(teamName: String?, role: String?)
    /// They're on another team, owning it or holding a seat, and have to leave it first.
    case onOtherTeam(teamName: String?, owner: Bool, active: Bool, message: String?)
    /// The invite can't be used, for the server's reason, or "failed" when no answer came.
    case refused(reason: String, message: String?)
    /// Joined; on a team that requires single sign-on, the server's sentence on how they sign in from now on.
    case joined(teamName: String?, ssoMessage: String? = nil)
    /// A link made on another server than the app's, opened without a request.
    case otherServer(host: String)
}

enum TeamJoinRules {
    /// The reasons the server refuses an invite with (apps/team/views.py FAILURE_MESSAGES), each its own screen.
    static let refusals: Set<String> = ["invite_not_found", "invite_expired", "invite_revoked", "invite_used",
                                        "team_inactive", "seat_limit", "removed_by_team", "already_member",
                                        "already_on_team"]

    /// The invite in what was opened or pasted, with the host its link names: an invite link,
    /// https://<host>/team/join/<token>, or the web's /?next=team_join&team_invite=<token>, which links sent before the
    /// path existed use; the app's own newsblur://team/join/<token>; or the token itself (apps/team/models.py
    /// TeamInvite.new_token, letters, digits, - and _). The last two name no host.
    static func link(in text: String) -> TeamInviteLink? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if let url = URL(string: trimmed), url.scheme != nil {
            return link(in: url)
        }
        if let url = URL(string: "https://" + trimmed), let link = link(in: url) {
            return link
        }
        return isToken(trimmed) ? TeamInviteLink(token: trimmed, origin: nil) : nil
    }

    static func link(in url: URL) -> TeamInviteLink? {
        let scheme = url.scheme?.lowercased()
        var parts = url.path.split(separator: "/").map(String.init)
        let origin: TeamInviteOrigin?
        if scheme == "newsblur" {
            guard url.host?.lowercased() == "team" else { return nil }
            parts.insert("team", at: 0)
            origin = nil
        } else if scheme == "https" || scheme == "http" {
            guard let named = TeamInviteOrigin(url: url) else { return nil }
            origin = named
        } else {
            return nil
        }
        if parts.count == 3, parts[0] == "team", parts[1] == "join", isToken(parts[2]) {
            return TeamInviteLink(token: parts[2], origin: origin)
        }
        let query = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        if query.first(where: { $0.name == "next" })?.value == "team_join",
           let token = query.first(where: { $0.name == "team_invite" })?.value, isToken(token) {
            return TeamInviteLink(token: token, origin: origin)
        }
        return nil
    }

    /// What opening an invite does. An invite link is for the team on the server that made it, so its token goes only to
    /// that server: when the link names another server than the one the app uses (server, the app's url, signed in or
    /// about to be), nothing is sent and the screen says so. The app's own newsblur:// link and a token on its own name
    /// no server, so they go to the app's: someone pasting a token into this app, or a page handing this app its own
    /// link, means this app's server, and the token joins nothing before Join is pressed.
    static func opening(_ link: TeamInviteLink?, server: String?) -> TeamInviteOpening {
        guard let link else { return .notInvite }
        guard let origin = link.origin else { return .invite(token: link.token) }
        return sameServer(origin, as: server) ? .invite(token: link.token) : .otherServer(host: origin.name)
    }

    /// TeamJoin.swift: the one pair of names that are one server, NewsBlur's own, on the scheme's own port. Any other
    /// server's host and port must match exactly: www.<host> or another port can be someone else's server.
    static let newsblurHosts: Set<String> = ["newsblur.com", "www.newsblur.com"]
    private static let schemePorts: Set<Int> = [80, 443]

    /// Whether a link names the app's server: the same host and port, or newsblur.com and www.newsblur.com, which are
    /// one server.
    static func sameServer(_ link: TeamInviteOrigin, as server: String?) -> Bool {
        guard let app = serverOrigin(server) else { return false }
        if link == app { return true }
        return newsblurHosts.contains(link.host) && newsblurHosts.contains(app.host) &&
            schemePorts.contains(link.port) && schemePorts.contains(app.port)
    }

    /// The server the app uses (NewsBlurAppDelegate.m url, which always carries its scheme), as an origin.
    static func serverOrigin(_ server: String?) -> TeamInviteOrigin? {
        server.flatMap { URL(string: $0.trimmingCharacters(in: .whitespacesAndNewlines)) }.flatMap(TeamInviteOrigin.init(url:))
    }

    /// The server the app uses, as the reader knows it: its host, with the port when it isn't the scheme's own.
    static func serverName(_ server: String?) -> String {
        serverOrigin(server)?.name ?? server ?? ""
    }

    static func otherServerText(host: String, server: String?) -> String {
        String(format: NBLocalization.text("This invite was made on %1$@, and this app uses %2$@, so it wasn't opened and nothing was sent. Open it on %1$@."),
               host, serverName(server))
    }

    private static func isToken(_ text: String) -> Bool {
        (8...128).contains(text.count) &&
            text.unicodeScalars.allSatisfy { CharacterSet.alphanumerics.contains($0) && $0.isASCII || $0 == "-" || $0 == "_" }
    }

    static func previewRequest(token: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/invite_preview", parameters: ["token": token])
    }

    static func acceptRequest(token: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/accept_invite", parameters: ["token": token])
    }

    /// The screen for what invite_preview answered. The app is signed in whenever it shows this screen, so the preview
    /// says where the viewer stands with the team, as accepting would judge it (TeamInvite.relation_of).
    static func previewState(_ response: Any?) -> TeamJoinState {
        guard let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1,
              let invite = TeamJoinInvite(json: answer["invite"]) else { return refusedState(response) }
        let relation = (answer["invite"] as? [String: Any])?["relation"] as? [String: Any]
        switch relation?["kind"] as? String {
        case "this_team":
            return .alreadyMember(teamName: invite.teamName, role: relation?["role"] as? String)
        case "removed":
            return .refused(reason: "removed_by_team", message: nil)
        case "owns_team", "other_team":
            return .onOtherTeam(teamName: relation?["team_name"] as? String, owner: relation?["kind"] as? String == "owns_team",
                                active: (relation?["team_active"] as? NSNumber)?.boolValue != false, message: nil)
        default:
            return .ready(invite)
        }
    }

    /// The screen for what accept_invite answered, or nil when no answer came, which keeps the screen with an error.
    static func acceptState(_ response: Any?, previous: TeamJoinState) -> TeamJoinState? {
        guard let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]) else { return nil }
        let teamName: String? = {
            if case let .ready(invite) = previous { return invite.teamName }
            return nil
        }()
        if code == 1 {
            // TeamJoin.swift: sso_message comes from a server that knows single sign-on, and only when the team
            // requires it (contract, "Joining a team that requires it"); shown as sent.
            let ssoMessage = (answer["sso_message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return .joined(teamName: TeamDialogTeam(json: answer["team"])?.name ?? teamName, ssoMessage: ssoMessage)
        }
        let state = refusedState(answer)
        guard case let .refused(reason, message) = state else { return state }
        if reason == "already_member" { return .alreadyMember(teamName: teamName, role: nil) }
        if reason == "already_on_team" { return .onOtherTeam(teamName: nil, owner: false, active: true, message: message) }
        return state
    }

    private static func refusedState(_ response: Any?) -> TeamJoinState {
        let answer = response as? [String: Any]
        let reason = answer?["reason"] as? String
        let message = (answer?["message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        return .refused(reason: reason.map { refusals.contains($0) ? $0 : "failed" } ?? "failed", message: message)
    }

    // MARK: - What each screen says

    /// Where a signed in viewer stands with the team: a title and its text, each with the team they are on in it. A
    /// seat on a team whose plan has ended still counts, since an account can be on one team at a time, and an owner,
    /// who can't leave a team, hands it to a teammate first (apps/team/models.py TeamMember.leave).
    static func standing(_ state: TeamJoinState) -> (title: String, text: String)? {
        switch state {
        case let .alreadyMember(teamName, role):
            let team = teamName ?? NBLocalization.text("the team")
            let text: String
            switch role {
            case "owner": text = NBLocalization.text("You own it, and its folders are at the top of your feed list.")
            case "manager": text = NBLocalization.text("You're a manager on it, and its folders are at the top of your feed list.")
            case "member": text = NBLocalization.text("You're a member of it, and its folders are at the top of your feed list.")
            default: text = NBLocalization.text("Its folders are at the top of your feed list.")
            }
            return (String(format: NBLocalization.text("You're already on %@"), team), text)
        case let .onOtherTeam(teamName, owner, active, message):
            guard let team = teamName else {
                return (NBLocalization.text("You're on another team"),
                        message ?? NBLocalization.text("You can only be on one team at a time. Leave your current team first, then open this invite again."))
            }
            if owner {
                return active ?
                    (String(format: NBLocalization.text("You own %@"), team),
                     String(format: NBLocalization.text("Each account can be on one team. To join this one, hand %1$@ to a teammate from its Members tab, leave it, then open this invite again."), team)) :
                    (String(format: NBLocalization.text("You still own %@"), team),
                     String(format: NBLocalization.text("Its plan has ended, but it is still your team, and each account can be on one team. To join this one, hand %1$@ to a teammate from its Members tab, leave it, then open this invite again."), team))
            }
            return active ?
                (String(format: NBLocalization.text("You're on %@"), team),
                 String(format: NBLocalization.text("Each account can be on one team. To join this one, leave %1$@ from its Members tab, then open this invite again."), team)) :
                (String(format: NBLocalization.text("You're still on %@"), team),
                 String(format: NBLocalization.text("Its plan has ended, but your seat on it still counts, and each account can be on one team. To join this one, leave %1$@ from its Members tab, then open this invite again."), team))
        default:
            return nil
        }
    }

    static func refusalTitle(_ reason: String) -> String {
        switch reason {
        case "invite_not_found": return NBLocalization.text("This invite isn't valid")
        case "invite_expired": return NBLocalization.text("This invite has expired")
        case "invite_revoked": return NBLocalization.text("This invite was cancelled")
        case "invite_used": return NBLocalization.text("This invite was already used")
        case "team_inactive": return NBLocalization.text("This team isn't taking teammates right now")
        case "seat_limit": return NBLocalization.text("This team is full")
        case "removed_by_team": return NBLocalization.text("You were removed from this team")
        default: return NBLocalization.text("That didn't load")
        }
    }

    /// What happened and what to do next, for each reason the server gives. A reason this screen doesn't know shows the
    /// server's own message, and so does a team at its maximum size, whose message names the owner who can raise it
    /// (apps/team/views.py _join_refused, reader_team_join.js refusal_text).
    static func refusalText(_ reason: String, message: String?) -> String {
        if reason == "seat_limit", let message, !message.isEmpty { return message }
        switch reason {
        case "invite_not_found": return NBLocalization.text("Check that the whole link was copied, or ask the team for a new invite.")
        case "invite_expired": return NBLocalization.text("Email invites last 14 days. Ask the team for a new one.")
        case "invite_revoked": return NBLocalization.text("A manager cancelled it, or made a new join link in its place. Ask the team for a new one.")
        case "invite_used": return NBLocalization.text("Each email invite works once, and someone has joined with this one. Ask the team for a new one.")
        case "team_inactive": return NBLocalization.text("The team's plan has ended, so it can't take new teammates. Once its owner renews the plan, try this invite again.")
        case "seat_limit": return NBLocalization.text("It is at its maximum size. Ask the team's owner to raise it.")
        case "removed_by_team": return NBLocalization.text("Only a new email invite brings you back. Ask a manager on the team to send you one.")
        default: return message ?? NBLocalization.text("Check your connection and try again.")
        }
    }

    static func invitedTitle(_ invite: TeamJoinInvite) -> TeamSentence {
        if let inviter = invite.inviter {
            return TeamSentence(format: NBLocalization.text("%1$@ invited you to join %2$@"),
                                arguments: [.name(inviter), .name(invite.teamName)])
        }
        return TeamSentence(format: NBLocalization.text("You're invited to join %@"), arguments: [.name(invite.teamName)])
    }

    static func invitedText(_ invite: TeamJoinInvite) -> String {
        let people = TeamReadStatus.plural(NBLocalization.text("%@ people are on the team now."), [NSNumber(value: invite.memberCount)])
        let role = invite.role == "manager" ? NBLocalization.text("You'd join as a manager.") : NBLocalization.text("You'd join as a member.")
        return people + " " + role
    }
}

// MARK: - The screen

@MainActor final class TeamJoinModel: ObservableObject {
    /// Nothing opened yet: the field for a pasted link.
    @Published private(set) var token: String?
    @Published private(set) var state: TeamJoinState = .loading
    @Published private(set) var joining = false
    @Published private(set) var error: String?
    @Published var pasted = ""
    @Published private(set) var pasteProblem: String?

    let requests: TeamRequesting
    /// The server the app uses (NewsBlurAppDelegate.m url), which an invite link has to name.
    let server: String?
    /// Joining changed the account's plan and folders, which the feed list shows once it loads again.
    var joined: (() -> Void)?

    init(token: String?, server: String?, requests: TeamRequesting) {
        self.token = token
        self.server = server
        self.requests = requests
    }

    /// The screen for a link made on another server: it says so and asks nothing.
    init(otherServer host: String, server: String?, requests: TeamRequesting) {
        self.token = nil
        self.server = server
        self.requests = requests
        self.state = .otherServer(host: host)
    }

    func load() {
        guard let token else { return }
        state = .loading
        let request = TeamJoinRules.previewRequest(token: token)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self, self.token == token else { return }
            self.state = TeamJoinRules.previewState(response)
        }
    }

    /// Opens the link that was pasted, or says it isn't one.
    func openPasted() {
        switch TeamJoinRules.opening(TeamJoinRules.link(in: pasted), server: server) {
        case let .invite(token):
            pasteProblem = nil
            self.token = token
            load()
        case let .otherServer(host):
            pasteProblem = TeamJoinRules.otherServerText(host: host, server: server)
        case .notInvite:
            pasteProblem = NBLocalization.text("That isn't a team invite link. Check that the whole link was copied.")
        }
    }

    func join() {
        guard let token, case .ready = state, !joining else { return }
        joining = true
        error = nil
        let request = TeamJoinRules.acceptRequest(token: token)
        requests.post(request.path, request.parameters) { [weak self] response in
            guard let self else { return }
            self.joining = false
            guard let next = TeamJoinRules.acceptState(response, previous: self.state) else {
                self.error = TeamDialogRules.failedMessage
                return
            }
            self.state = next
            if case .joined = next { self.joined?() }
        }
    }
}

struct TeamJoinView: View {
    @ObservedObject var model: TeamJoinModel
    var close: () -> Void
    var openTeam: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(NBLocalization.text("Join a team"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 18, .headline))
                    .foregroundColor(TeamSheetLook.text)
                    .accessibilityAddTraits(.isHeader)
                Spacer()
                Button(NBLocalization.text("Close"), action: close)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.accent)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 16)
            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    content
                }
                .padding(20)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            // TeamDialogView.swift: scrolling puts the keyboard away, since a multi-line field keeps it up otherwise.
            .scrollDismissesKeyboard(.immediately)
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
        .onAppear { if model.token != nil, model.state == .loading { model.load() } }
    }

    @ViewBuilder private var content: some View {
        if case let .otherServer(host) = model.state {
            TeamNotice(kind: .warning, title: NBLocalization.text("This invite is for another server"),
                       text: TeamJoinRules.otherServerText(host: host, server: model.server))
            buttons {
                TeamButton(title: NBLocalization.text("Close"), style: .primary, action: close)
            }
        } else if model.token == nil {
            pasteEntry
        } else {
            switch model.state {
            case .loading:
                ProgressView().frame(maxWidth: .infinity).padding(.top, 30)
            case let .ready(invite):
                invitation(invite)
            case .alreadyMember, .onOtherTeam:
                if let standing = TeamJoinRules.standing(model.state) {
                    TeamNotice(kind: model.state.isAlreadyMember ? .info : .warning, title: standing.title, text: standing.text)
                }
                buttons {
                    TeamButton(title: NBLocalization.text("Open your team"), style: .primary, action: openTeam)
                    TeamButton(title: NBLocalization.text("Close"), style: .plain, action: close)
                }
            case let .refused(reason, message):
                TeamNotice(kind: reason == "failed" ? .error : .warning, title: TeamJoinRules.refusalTitle(reason),
                           text: TeamJoinRules.refusalText(reason, message: message))
                buttons {
                    if reason == "failed" {
                        TeamButton(title: NBLocalization.text("Try again"), style: .primary, action: model.load)
                    }
                    TeamButton(title: NBLocalization.text("Close"), style: .plain, action: close)
                }
            case .otherServer:
                EmptyView()
            case let .joined(teamName, ssoMessage):
                // TeamJoin.swift: the single sign-on sentence first, where it says they joined, as the web's join
                // screen shows it (reader_team_join.js).
                TeamNotice(kind: .info, title: String(format: NBLocalization.text("You joined %@"), teamName ?? NBLocalization.text("the team")),
                           text: ssoMessage ?? NBLocalization.text("Its folders are at the top of your feed list.")) {
                    if ssoMessage != nil {
                        Text(NBLocalization.text("Its folders are at the top of your feed list."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("team-join-joined-folders")
                    }
                }
                buttons {
                    TeamButton(title: NBLocalization.text("Close"), style: .primary, action: close)
                }
            }
        }
    }

    private var pasteEntry: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(NBLocalization.text("Have an invite link?"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                .foregroundColor(TeamSheetLook.text)
            Text(NBLocalization.text("Paste the join link a teammate sent you, or the link in your invite email."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                TextField(NBLocalization.text("Invite link"), text: $model.pasted)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                    .submitLabel(.go)
                    .onSubmit(model.openPasted)
                    .teamField()
                    .accessibilityIdentifier("team-join-pasted")
                PasteButton(payloadType: String.self) { strings in
                    model.pasted = strings.first ?? ""
                    model.openPasted()
                }
                .labelStyle(.iconOnly)
                .buttonBorderShape(.roundedRectangle)
            }
            if let problem = model.pasteProblem {
                TeamErrorText(text: problem)
            }
            buttons {
                TeamButton(title: NBLocalization.text("Open invite"), style: .primary, action: model.openPasted)
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, action: close)
            }
        }
    }

    @ViewBuilder private func invitation(_ invite: TeamJoinInvite) -> some View {
        TeamNotice(kind: .accent, sentence: TeamJoinRules.invitedTitle(invite), text: TeamJoinRules.invitedText(invite))
        if invite.sentToOtherEmail {
            TeamNotice(kind: .warning, title: NBLocalization.text("This invite was sent to another email address"),
                       text: NBLocalization.text("You can still join with this account. Each email invite works once, so the person it was sent to would need a new one."))
        }
        TeamGroup(title: NBLocalization.text("What joining means")) {
            TeamRow(title: NBLocalization.text("Premium Pro"),
                    text: NBLocalization.text("Your seat comes with Premium Pro. The team shares one Premium Pro allowance: 10,000 sites and 10 hours of Listen a week between you."))
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Team folders"),
                    text: NBLocalization.text("The team's folders appear at the top of your feed list, above your own."))
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Shared reading"),
                    text: NBLocalization.text("Reading in team folders is shared. A story anyone reads there is read for everyone, and teammates can see who read it. A site that is in a team folder is shared wherever it sits in your feed list."))
        }
        TeamGroup(title: NBLocalization.text("What stays yours")) {
            TeamRow(title: NBLocalization.text("Your own sites"),
                    text: NBLocalization.text("Your own sites, folders, training, saved stories and reading stay private. Nobody on the team sees them, and nothing is copied into or out of your account."))
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Leaving"),
                    text: NBLocalization.text("You can leave whenever you like, and your account goes back to its own plan right away."))
        }
        if let message = invite.ownPlanMessage {
            TeamGroup(title: NBLocalization.text("The plan you pay for")) {
                TeamRow(title: NBLocalization.text("Your plan"), text: message) {
                    if let address = invite.ownPlanManageURL, let url = URL(string: address) {
                        TeamButton(title: invite.ownPlanStore == "play" ? NBLocalization.text("Open Google Play subscriptions") :
                                    NBLocalization.text("Open App Store subscriptions"), style: .plain) {
                            UIApplication.shared.open(url)
                        }
                    }
                }
            }
        }
        buttons {
            TeamButton(title: model.joining ? NBLocalization.text("Joining...") :
                        String(format: NBLocalization.text("Join %@"), invite.teamName), style: .primary,
                       disabled: model.joining, action: model.join)
                .accessibilityIdentifier("team-join-accept")
            TeamButton(title: NBLocalization.text("Not now"), style: .plain, disabled: model.joining, action: close)
        }
        if let error = model.error {
            TeamErrorText(text: error)
        }
    }

    private func buttons<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        HStack(spacing: 10) { content() }
    }
}

extension TeamJoinState {
    var isAlreadyMember: Bool {
        if case .alreadyMember = self { return true }
        return false
    }
}

// MARK: - Opening it

/// TeamJoin.swift: where the join screen opens from. A link opened before anyone is signed in waits until an account
/// has signed in and its feed list has loaded (TeamFeedList.didUpdateNotification), then opens once.
@MainActor @objcMembers final class TeamJoinScreen: NSObject {
    private static var pendingLink: TeamInviteLink?
    private static var observer: NSObjectProtocol?

    /// An invite link opened in the app: the app's own newsblur://team/join/<token>, or an invite link the system hands
    /// the app (apps/team/models.py TeamInvite.join_url). Returns false for any other link. Whether its server is the
    /// app's is judged as the screen opens, against the server the app uses then.
    @objc(openLink:) static func open(link url: URL) -> Bool {
        guard let link = TeamJoinRules.link(in: url) else { return false }
        guard TeamDialogPresenter.readerIsShowing else {
            pendingLink = link
            waitForSignIn()
            return true
        }
        present(link)
        return true
    }

    /// "Have an invite link?": the screen with a field for a pasted link.
    @objc static func presentPasteEntry() {
        present(TeamJoinModel(token: nil, server: NewsBlurAppDelegate.shared?.url, requests: SingleSignOnFixtures.joinRequests()))
    }

    private static func present(_ link: TeamInviteLink) {
        let server = NewsBlurAppDelegate.shared?.url
        // TeamJoin.swift: SingleSignOnFixtures.joinRequests is AppTeamRequests outside a simulator build drawing from
        // fixtures (SingleSignOn.swift).
        switch TeamJoinRules.opening(link, server: server) {
        case let .invite(token):
            present(TeamJoinModel(token: token, server: server, requests: SingleSignOnFixtures.joinRequests()))
        case let .otherServer(host):
            present(TeamJoinModel(otherServer: host, server: server, requests: SingleSignOnFixtures.joinRequests()))
        case .notInvite:
            break
        }
    }

    static func present(_ model: TeamJoinModel) {
        model.joined = { NewsBlurAppDelegate.shared?.reloadFeedsView(false) }
        let host = makeScreen(model: model)
        TeamDialogPresenter.prepareSheet(host)
        TeamMarkRead.topPresenter()?.present(host, animated: true)
    }

    /// The join screen's sheet. Its buttons reach it weakly, so once it is dismissed nothing keeps it or its model.
    static func makeScreen(model: TeamJoinModel) -> TeamSheetHost<TeamJoinView> {
        weak var controller: TeamSheetHost<TeamJoinView>?
        let view = TeamJoinView(model: model, close: { controller?.dismiss(animated: true) }, openTeam: {
            controller?.dismiss(animated: true) { TeamDialogPresenter.present(tab: .members) }
        })
        let host = TeamSheetHost(rootView: view)
        controller = host
        return host
    }

    private static func waitForSignIn() {
        guard observer == nil else { return }
        observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated { openPending(tries: 10) }
        }
    }

    /// The feed list can load while the login screen is still going away, so the screen waits for it, a second at a time.
    private static func openPending(tries: Int) {
        guard let link = pendingLink else { return }
        guard TeamDialogPresenter.readerIsShowing else {
            if tries > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 1) { openPending(tries: tries - 1) }
            }
            return
        }
        pendingLink = nil
        if let observer { NotificationCenter.default.removeObserver(observer) }
        observer = nil
        present(link)
    }
}
