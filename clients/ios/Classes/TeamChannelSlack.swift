//
//  TeamChannelSlack.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import CryptoKit
import Foundation
import Security
import UIKit

/// TeamChannelSlack.swift: a team's Slack from the Notifications tab, as the web does it (team_channels.js,
/// reader_team.js) with the app's own way of connecting (contract section 10, "Add to Slack from an app (C5)"):
/// "Add to Slack" and "Reconnect Slack" make a new verifier from the system's secure random for each start, kept only in
/// memory, send its SHA-256 (the challenge) to POST /team/channels/slack/app/start, open the answer's address as it is
/// in ASWebAuthenticationSession (callback scheme newsblur-auth, host team-slack), and on a handoff finish at once with
/// the verifier (POST /team/channels/slack/app/finish), then open the picker on the workspace connected. A cancel, a
/// reason or a refused finish says the contract's sentence in the Channels group, and the verifier is forgotten. The
/// rest is the web's: a workspace's line (Add a Slack channel, Reconnect Slack, Disconnect and its question), the
/// picker, and how a post looks. Mac Catalyst runs the same code; there ASWebAuthenticationSession shows Slack's screen
/// in a sheet over the app's window and comes back on the same scheme.

// MARK: - What the rules give

/// Where the browser sheet came back to: a handoff to finish with, or a reason nothing was connected.
enum TeamSlackReturn: Equatable {
    case handoff(String)
    case reason(String)
}

/// One row of the picker (team_channels.js picker_rows).
struct TeamSlackPickerRow: Equatable, Identifiable {
    let slackChannelId: String
    let name: String
    let isPrivate: Bool
    let members: Int?
    /// The team has it already: marked, and never picked again.
    let picked: Bool

    var id: String { slackChannelId }
}

/// GET /team/channels/slack/channels: Slack's channels by name, or the refusal, while it is read.
struct TeamSlackPicker: Equatable {
    var workspaceId: Int
    var channels: [TeamSlackPickerRow] = []
    var more = false
    var loading = true
    var error: String?
}

/// How a story's post looks in Slack (team_channels.js slack_post).
struct TeamSlackPost: Equatable {
    let title: String
    let excerpt: String
    let context: [String]
    let focus: String?
    let button: String
}

// MARK: - The rules

extension TeamChannelRules {
    /// The scheme the browser sheet comes back on, and the host of a Slack install's return (contract section 10).
    static let slackCallbackScheme = "newsblur-auth"
    static let slackCallbackHost = "team-slack"

    /// The system's secure random, count bytes of it, or nil when it can't give them.
    static func secureRandom(_ count: Int) -> [UInt8]? {
        var bytes = [UInt8](repeating: 0, count: count)
        return SecRandomCopyBytes(kSecRandomDefault, count, &bytes) == errSecSuccess ? bytes : nil
    }

    /// Bytes in base64url without padding.
    static func base64url(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    /// A new verifier for one start: 32 bytes of the system's secure random in base64url, or nil when there are none.
    static func makeVerifier(random: (Int) -> [UInt8]?) -> String? {
        guard let bytes = random(32), bytes.count == 32 else { return nil }
        return base64url(Data(bytes))
    }

    /// The challenge the start sends: the SHA-256 of the verifier's UTF-8 bytes in base64url without padding.
    static func challenge(_ verifier: String) -> String {
        base64url(Data(SHA256.hash(data: Data(verifier.utf8))))
    }

    /// What the browser sheet came back with: exactly one of handoff and reason on newsblur-auth://team-slack, or nil
    /// for any other address.
    static func slackReturn(_ url: URL?) -> TeamSlackReturn? {
        guard let url, url.scheme == slackCallbackScheme, url.host == slackCallbackHost,
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems else { return nil }
        let handoff = items.first { $0.name == "handoff" }?.value
        let reason = items.first { $0.name == "reason" }?.value
        switch (handoff, reason) {
        case let (handoff?, nil) where !handoff.isEmpty: return .handoff(handoff)
        case let (nil, reason?): return .reason(reason)
        default: return nil
        }
    }

    /// What the Channels group says when the sheet came back with a reason (contract section 10, C5).
    static func slackReasonSentence(_ reason: String) -> String {
        switch reason {
        case "cancelled": return NBLocalization.text("Slack wasn't connected. You pressed Cancel in Slack.")
        case "slack_error": return NBLocalization.text("Slack didn't connect: Slack didn't answer. Try again.")
        case "slack_unavailable": return NBLocalization.text("Slack isn't available right now.")
        default: return NBLocalization.text("Slack didn't connect. Try again.")
        }
    }

    /// What it says when the sheet closed without coming back (the person closed it, or the address was no longer
    /// good).
    static var slackClosedSentence: String { NBLocalization.text("Slack wasn't connected.") }

    /// The channels of the picker's answer, exactly as Slack listed them: one the team has is marked picked.
    static func pickerChannels(_ channels: [[String: Any]]) -> [TeamSlackPickerRow] {
        channels.compactMap { channel in
            guard let slackChannelId = channel["slack_channel_id"] as? String else { return nil }
            return TeamSlackPickerRow(slackChannelId: slackChannelId, name: channel["name"] as? String ?? "",
                                      isPrivate: (channel["is_private"] as? NSNumber)?.boolValue == true,
                                      members: TeamReadStatus.intValue(channel["members"]), picked: TeamReadStatus.intValue(channel["channel_id"]) != nil)
        }
    }

    /// The picker's rows (team_channels.js picker_rows): its channels filtered by what the search holds (a part of the
    /// name, with or without its #, in any case).
    static func pickerRows(_ channels: [TeamSlackPickerRow], query: String) -> [TeamSlackPickerRow] {
        let wanted = query.trimmingCharacters(in: .whitespaces).lowercased().replacingOccurrences(of: "^#", with: "", options: .regularExpression)
        guard !wanted.isEmpty else { return channels }
        return channels.filter { $0.name.lowercased().replacingOccurrences(of: "^#", with: "", options: .regularExpression).contains(wanted) }
    }

    /// The question before a Slack workspace is disconnected (team_channels.js disconnect_question): "Disconnect the
    /// Harbor Dispatch Slack? Its 2 channels stop getting posts: #courts-alerts (Courts, Transit) and #transit-desk
    /// (Transit). Transit's rule only posted to Slack, so it goes too. Anyone on the team can add it again."
    static func disconnectQuestion(_ workspace: TeamChannelWorkspace, list: TeamChannelList, rules: [TeamNotifyRule], top: String?) -> TeamChannelQuestion {
        let channels = list.channels.filter { $0.isSlack && $0.workspaceId == workspace.workspaceId }
        var sentences: [String] = []
        if channels.isEmpty {
            sentences.append(NBLocalization.text("None of its channels get posts now."))
        } else {
            let each = channels.map { channel -> String in
                let places = placeNames(channel.rules.map(\.place), top: top)
                return places.isEmpty ? channel.name : String(format: NBLocalization.text("%1$@ (%2$@)"), channel.name, places.joined(separator: ", "))
            }
            sentences.append(TeamReadStatus.plural(NBLocalization.text("Its %1$@ channels stop getting posts: %2$@."),
                                                   [NSNumber(value: channels.count), TeamReadStatus.listNames(each)]))
            let going = placeNames(rulesGoing(list, channelIds: channels.map(\.channelId), rules: rules).map(\.place), top: top)
            if !going.isEmpty {
                sentences.append(TeamReadStatus.plural(NBLocalization.text("The rules of %2$@ only posted to Slack, so they go too."),
                                                       [NSNumber(value: going.count), TeamReadStatus.listNames(going)]))
            }
        }
        sentences.append(NBLocalization.text("Anyone on the team can add it again."))
        return TeamChannelQuestion(question: String(format: NBLocalization.text("Disconnect the %@ Slack?"), workspace.name),
                                   detail: sentences.joined(separator: " "), button: NBLocalization.text("Disconnect"))
    }

    /// How a story's post looks in Slack (contract section 10, "What a Slack channel is posted"), drawn from example
    /// words: the title, the first 200 characters of the text, cut at a word, the site, the rule's folder, why the
    /// story is in Focus for a Focus rule, and the button.
    static func slackPost(_ channel: TeamChannel, rules: [TeamNotifyRule], top: String?) -> TeamSlackPost {
        let link = channel.rules.first { $0.place != nil }
        let rule = link.flatMap { link in rules.first { $0.ruleId == link.ruleId } }
        var text = NBLocalization.text("The first 200 characters of the story's text show here, beside its picture.")
        if text.count > 200 { text = String(text.prefix(200)).replacingOccurrences(of: "\\s+\\S*$", with: "", options: .regularExpression) + "…" }
        let folder = link?.place.map { TeamNotifyRules.placeName($0, top: top) }
        return TeamSlackPost(title: NBLocalization.text("A story's title"), excerpt: text,
                             context: [NBLocalization.text("Its site")] + (folder.map { [$0] } ?? []),
                             focus: rule?.trigger == "focus" ?
                                String(format: NBLocalization.text("In Focus for the team: %@"), NBLocalization.text("a phrase the team liked in its title")) : nil,
                             button: NBLocalization.text("Open in NewsBlur"))
    }
}

// MARK: - The model

extension TeamChannelsModel {
    /// The browser sheet: ASWebAuthenticationSession over the team dialog, or in a simulator build drawing from
    /// fixtures, a stand in that never loads Slack (TeamNotificationsFixtures.swift).
    static func makeBrowser() -> UsageBillingBrowser {
        #if targetEnvironment(simulator)
        if let state = UserDefaults.standard.string(forKey: "team_notify_fixture") { return TeamSlackFixtureBrowser(state: state) }
        #endif
        return WebAuthenticationUsageBillingBrowser { TeamMarkRead.topPresenter()?.view.window }
    }

    /// Whether "Add to Slack" is offered: while the list says Slack is available, the plan hasn't ended and the server
    /// hasn't answered 404 to the app's start.
    var slackOffered: Bool {
        list?.slackAvailable == true && list?.canChange == true && !slackFlowMissing
    }

    /// "Add to Slack", and "Reconnect Slack", which is the same install into a workspace the team has (contract
    /// section 10). Step 1 of three: a new verifier, kept here alone, and its challenge sent with the platform.
    func addToSlack() {
        guard let teamId = notify.teamId, slackOffered, !busy.contains("slack"),
              let verifier = TeamChannelRules.makeVerifier(random: random) else { return }
        let install = UUID()
        slackInstall = install
        slackVerifier = verifier
        slackLanding = nil
        busy.insert("slack")
        let parameters = ["team_id": String(teamId), "platform": "ios", "challenge": TeamChannelRules.challenge(verifier)]
        requests.post("/team/channels/slack/app/start", parameters) { [weak self] response, status in
            guard let self, self.slackInstall == install else { return }
            let answer = response as? [String: Any] ?? [:]
            if response == nil && status == 404 {
                self.slackFlowMissing = true
                if self.sheet == .add { self.sheet = .webhook }
                return self.endInstall(saying: nil)
            }
            guard TeamReadStatus.intValue(answer["code"]) == 1, let address = answer["url"] as? String, let url = URL(string: address) else {
                return self.endInstall(saying: TeamDialogRules.refusalMessage(answer))
            }
            let opened = self.browser.open(url, callbackScheme: TeamChannelRules.slackCallbackScheme) { [weak self] callback, _ in
                self?.slackReturned(install, callback)
            }
            if !opened { self.endInstall(saying: TeamChannelRules.slackClosedSentence) }
        }
    }

    /// Step 2: the sheet came back. Only the sheet this model just opened goes on, to the finish at once with a
    /// handoff; a reason, or a sheet closed without coming back, says why nothing was connected.
    func slackReturned(_ install: UUID, _ callback: URL?) {
        guard install == slackInstall, slackVerifier != nil else { return }
        switch TeamChannelRules.slackReturn(callback) {
        case let .handoff(handoff)?: finishSlack(install, handoff: handoff)
        case let .reason(reason)?: endInstall(saying: TeamChannelRules.slackReasonSentence(reason))
        case nil: endInstall(saying: TeamChannelRules.slackClosedSentence)
        }
    }

    /// Step 3: the finish with the handoff and the verifier, which is forgotten as it goes, since the install is used
    /// up whatever the answer. A refusal's sentence shows as it is; a workspace connected opens the picker on it.
    private func finishSlack(_ install: UUID, handoff: String) {
        guard let teamId = notify.teamId, let verifier = slackVerifier else { return }
        slackVerifier = nil
        notify.channelChangeSent()
        requests.post("/team/channels/slack/app/finish", ["team_id": String(teamId), "handoff": handoff, "verifier": verifier]) { [weak self] response in
            guard let self else { return }
            let answer = response as? [String: Any] ?? [:]
            let fresh = TeamChannelList(json: answer)
            self.notify.channelChangeAnswered(fresh)
            guard install == self.slackInstall else { return }
            guard fresh != nil, let workspaceId = TeamReadStatus.intValue(answer["workspace_id"]) else {
                return self.endInstall(saying: TeamDialogRules.refusalMessage(answer))
            }
            self.endInstall(saying: nil)
            self.dialog?.showStatus(NBLocalization.text("Connected"))
            self.openPicker(workspaceId)
        }
    }

    /// The install ended: its verifier is forgotten, and what the group says, if anything.
    private func endInstall(saying sentence: String?) {
        slackVerifier = nil
        slackInstall = nil
        busy.remove("slack")
        slackLanding = sentence
    }

    // MARK: The picker

    func openPicker(_ workspaceId: Int) {
        openSheet(.picker(workspaceId: workspaceId))
        pickerQuery = ""
        loadPicker(workspaceId, refresh: false)
    }

    /// GET /team/channels/slack/channels, read again from Slack with Refresh the list.
    func loadPicker(_ workspaceId: Int, refresh: Bool) {
        guard let teamId = notify.teamId else { return }
        var state = picker?.workspaceId == workspaceId ? picker! : TeamSlackPicker(workspaceId: workspaceId)
        state.loading = true
        state.error = nil
        picker = state
        var parameters = ["team_id": String(teamId), "workspace_id": String(workspaceId)]
        if refresh { parameters["refresh"] = "true" }
        requests.get("/team/channels/slack/channels", parameters) { [weak self] response in
            guard let self, var state = self.picker, state.workspaceId == workspaceId, self.sheet == .picker(workspaceId: workspaceId) else { return }
            let answer = response as? [String: Any] ?? [:]
            state.loading = false
            if TeamReadStatus.intValue(answer["code"]) == 1, let channels = answer["channels"] as? [[String: Any]] {
                state.channels = TeamChannelRules.pickerChannels(channels)
                state.more = (answer["more"] as? NSNumber)?.boolValue == true
            } else {
                state.error = TeamDialogRules.refusalMessage(answer)
            }
            self.picker = state
        }
    }

    var pickerRows: [TeamSlackPickerRow] {
        TeamChannelRules.pickerRows(picker?.channels ?? [], query: pickerQuery)
    }

    /// Picks a Slack channel (POST /team/channels/slack/pick), never one the team has; then "Which folders post
    /// here?" and how a post looks.
    func pick(_ row: TeamSlackPickerRow) {
        guard let teamId = notify.teamId, let workspaceId = picker?.workspaceId, !row.picked,
              pickerRows.contains(where: { $0.slackChannelId == row.slackChannelId }) else { return }
        let request = TeamChannelRules.changeRequest("slack/pick", teamId: teamId,
                                                     ["workspace_id": String(workspaceId), "slack_channel_id": row.slackChannelId])
        act("slack_pick", request, working: NBLocalization.text("Saving..."), done: NBLocalization.text("Connected"), success: { [weak self] answer in
            guard let self, let channelId = TeamReadStatus.intValue(answer["channel_id"]) else { return }
            self.picker = nil
            self.pickerQuery = ""
            self.openSheet(.picked(channelId: channelId))
            if self.folders?.listing == nil { self.folders?.loadListing() }
        })
    }

    // MARK: A workspace

    func askDisconnect(_ workspaceId: Int) {
        guard list?.workspaces.contains(where: { $0.workspaceId == workspaceId }) == true else { return }
        asking = .disconnect(workspaceId)
        editing = nil
    }

    func disconnectQuestion(_ workspace: TeamChannelWorkspace, top: String?) -> TeamChannelQuestion? {
        guard let list else { return nil }
        return TeamChannelRules.disconnectQuestion(workspace, list: list, rules: notify.listing?.rules ?? [], top: top)
    }

    /// Disconnects a Slack workspace and every channel of it (POST /team/channels/slack/disconnect) once Disconnect is
    /// pressed in its question; what follows is a removal's.
    func disconnect(_ workspaceId: Int) {
        guard asking == .disconnect(workspaceId), let teamId = notify.teamId else { return }
        let request = TeamChannelRules.changeRequest("slack/disconnect", teamId: teamId, ["workspace_id": String(workspaceId)])
        let gone = Set(list?.channels.filter { $0.workspaceId == workspaceId }.map(\.channelId) ?? [])
        act("slack:\(workspaceId)", request, working: NBLocalization.text("Disconnecting..."), done: NBLocalization.text("Disconnected"),
            success: { [weak self] _ in
                guard let self else { return }
                if self.asking == .disconnect(workspaceId) { self.asking = nil }
                for channelId in gone { self.tests[channelId] = nil }
                if self.sheet == .picker(workspaceId: workspaceId) || self.sheet?.channelId.map(gone.contains) == true { self.closeSheet() }
                self.channelsRemoved(teamId: teamId)
            })
    }

    /// "See how a post looks" on a Slack channel's row.
    func openPreview(_ channelId: Int) {
        openSheet(.preview(channelId: channelId))
    }

    func slackPost(_ channel: TeamChannel, top: String?) -> TeamSlackPost {
        TeamChannelRules.slackPost(channel, rules: notify.listing?.rules ?? [], top: top)
    }
}
