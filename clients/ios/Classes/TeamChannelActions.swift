//
//  TeamChannelActions.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import UIKit

/// TeamChannelActions.swift: what anyone on a team does to the team's channels from the team dialog's Notifications tab,
/// as the web does it (media/js/newsblur/common/team_channels.js, reader/reader_team.js): which actions a channel's row
/// offers, connecting a webhook with its signing secret shown once, renaming, a new address, a new secret, a test post
/// read again until it shows, trying a paused channel again, removing one with a question naming what stops and what
/// goes, and "Which folders post here?". TeamChannelRules below holds the rules without drawing; TeamChannelsModel sends
/// the requests (contract section 10) and keeps what the Channels group (TeamChannelsView.swift) draws. A signing secret
/// is held only by the sheet showing it, never with the list, and goes when that sheet closes. Only someone on a team
/// opens the tab, so an account on no team runs none of this.

// MARK: - What the rules give

/// Which of a channel's actions show (team_channels.js channel_actions), the same for every teammate: while the team's
/// plan has ended only Remove.
struct TeamChannelActionSet: Equatable {
    var test = false
    var tryAgain = false
    var rename = false
    var reconnect = false
    var roll = false
    var chooseFolders = false
    var remove = true
    /// A channel of a Slack workspace NewsBlur was removed from: its test post and Try again would be refused, so only
    /// Reconnect Slack mends it.
    var blocked = false
}

/// What mends a paused channel, the button its row leads with.
enum TeamChannelMend: Equatable {
    case tryAgain
    case reconnectSlack
}

/// A rule that goes when channels go, its place nil where the reader doesn't get it.
struct TeamChannelRuleGoing: Equatable {
    let ruleId: Int
    let place: TeamNotifyPlace?
}

/// A question asked in place before something goes.
struct TeamChannelQuestion: Equatable {
    let question: String
    let detail: String
    let button: String
}

/// The field of the webhook's sheet a refusal is about.
enum TeamChannelField: String {
    case name
    case address
}

/// What choosing or clearing a folder in "Which folders post here?" does.
enum TeamChannelFolderChange: Equatable {
    case none
    case save(TeamRuleFields)
    case remove
}

/// A folder's chip in "Which folders post here?".
struct TeamChannelFolderChip: Equatable, Identifiable {
    let folderId: Int
    let title: String
    /// Its own rule posts to the channel.
    let on: Bool
    /// Its own rule is Off, so it posts nowhere and can't be chosen.
    let offRule: Bool

    var id: Int { folderId }
    var place: TeamRulePlace { TeamRulePlace(folderId: folderId, feedId: nil, title: title) }
}

/// A signing secret, shown once by the sheet holding it: just made with a webhook, or rolled.
struct TeamChannelSecret: Equatable {
    let channelId: Int
    let name: String
    let secret: String
    let rolled: Bool
}

// MARK: - The rules

extension TeamChannelRules {
    /// A test post is sent a moment after its answer, so the list is read again every testPollSeconds, at most
    /// testReads times (contract section 10, POST /team/channels/test).
    static let testPollSeconds: TimeInterval = 2
    static let testReads = 15

    /// team_channels.js channel_actions: a webhook is reconnected and has its secret rolled; a Slack channel is mended
    /// through its workspace. Try again shows on a paused channel and Send a test post on any other.
    static func actions(_ channel: TeamChannel, list: TeamChannelList) -> TeamChannelActionSet {
        let canChange = list.canChange
        let webhook = channel.isWebhook
        let workspace = list.workspace(of: channel)
        return TeamChannelActionSet(test: canChange && !channel.paused, tryAgain: canChange && channel.paused, rename: canChange,
                                    reconnect: canChange && webhook, roll: canChange && webhook, chooseFolders: canChange, remove: true,
                                    blocked: canChange && channel.isSlack && workspace?.revoked == true)
    }

    /// team_channels.js mends_with: Reconnect Slack for a Slack channel whose workspace NewsBlur was removed from or
    /// that lacks a permission, Try again otherwise.
    static func mends(_ channel: TeamChannel, workspace: TeamChannelWorkspace?) -> TeamChannelMend {
        if channel.isSlack, channel.pausedReason == "revoked" || channel.pausedReason == "missing_scope" || workspace?.revoked == true {
            return .reconnectSlack
        }
        return .tryAgain
    }

    // MARK: Removing

    /// Whether a rule sends to no teammate, so posting to channels is all it does: an Off rule never is one (it quiets
    /// the folders above it), as apps/team/channel_edits.py _sends_to_nobody judges.
    static func sendsToNobody(_ rule: TeamNotifyRule) -> Bool {
        rule.trigger != "off" && !rule.phone && !rule.browser && !rule.email
    }

    /// team_channels.js rules_going: each rule the list marks goes_with_channel, and each rule of the tab's listing
    /// that sends to no teammate and posts only to these channels (a rule posting to two channels of one Slack
    /// workspace goes when the workspace is disconnected, though neither channel alone takes it).
    static func rulesGoing(_ list: TeamChannelList, channelIds: [Int], rules: [TeamNotifyRule]) -> [TeamChannelRuleGoing] {
        var going: [TeamChannelRuleGoing] = []
        var places: [Int: TeamNotifyPlace?] = [:]
        func add(_ ruleId: Int, _ place: TeamNotifyPlace?) {
            guard !going.contains(where: { $0.ruleId == ruleId }) else { return }
            going.append(TeamChannelRuleGoing(ruleId: ruleId, place: place))
        }
        for channelId in channelIds {
            for link in list.channel(channelId)?.rules ?? [] {
                guard let ruleId = link.ruleId else { continue }
                places[ruleId] = link.place
                if link.goesWithChannel { add(ruleId, link.place) }
            }
        }
        for rule in rules where places[rule.ruleId] != nil && sendsToNobody(rule) {
            if !rule.channelIds.isEmpty, rule.channelIds.allSatisfy(channelIds.contains) { add(rule.ruleId, rule.place) }
        }
        return going
    }

    /// The names of places for a question: each by its name, and those the reader doesn't get counted.
    static func placeNames(_ places: [TeamNotifyPlace?], top: String?) -> [String] {
        var names: [String] = []
        var hidden = 0
        for place in places {
            guard let place else {
                hidden += 1
                continue
            }
            let name = TeamNotifyRules.placeName(place, top: top)
            if !names.contains(name) { names.append(name) }
        }
        if hidden > 0 {
            names.append(TeamReadStatus.plural(NBLocalization.text("%@ places you don't get"), [NSNumber(value: hidden)]))
        }
        return names
    }

    /// team_channels.js remove_question, from what the list says before anything changes: "Remove #courts-alerts?
    /// Courts and Transit post their stories there, and stop. Transit's rule only posted to #courts-alerts, so it goes
    /// too. Anyone on the team can add the channel again."
    static func removeQuestion(_ channel: TeamChannel, list: TeamChannelList, rules: [TeamNotifyRule], top: String?) -> TeamChannelQuestion {
        let places = placeNames(channel.rules.map(\.place), top: top)
        var sentences: [String] = []
        if places.isEmpty {
            sentences.append(NBLocalization.text("No folder posts there."))
        } else {
            sentences.append(TeamReadStatus.plural(NBLocalization.text("%2$@ post their stories there, and stop."),
                                                   [NSNumber(value: places.count), TeamReadStatus.listNames(places)]))
        }
        let going = placeNames(rulesGoing(list, channelIds: [channel.channelId], rules: rules).map(\.place), top: top)
        if !going.isEmpty {
            sentences.append(TeamReadStatus.plural(NBLocalization.text("The rules of %2$@ only posted to %3$@, so they go too."),
                                                   [NSNumber(value: going.count), TeamReadStatus.listNames(going), channel.name]))
        }
        sentences.append(NBLocalization.text("Anyone on the team can add the channel again."))
        return TeamChannelQuestion(question: String(format: NBLocalization.text("Remove %@?"), channel.name),
                                   detail: sentences.joined(separator: " "),
                                   button: String(format: NBLocalization.text("Remove %@"), channel.name))
    }

    // MARK: A test post

    /// team_channels.js test_landed: a test post shows once the channel's last post is a test, and not the test the
    /// list already had when it was sent (baseline), told apart by the server's own dates, so a clock that is off
    /// never hides it.
    static func testLanded(_ channel: TeamChannel?, baseline: TeamChannelPost?) -> Bool {
        guard let last = channel?.lastPost, last.event == "test" else { return false }
        guard let baseline, baseline.event == "test" else { return true }
        return last.dateText != baseline.dateText
    }

    /// Whether a test post still on its way is read again after reads reads of the list.
    static func testReadsAgain(_ reads: Int) -> Bool {
        reads < testReads
    }

    /// A test post's outcome once it showed, in words (team_channels.js test_sentences).
    static func testSentences(_ channel: TeamChannel, workspace: TeamChannelWorkspace?, fmt: TeamNotifyFormats) -> [String] {
        guard let last = channel.lastPost else { return [] }
        let when: String
        if let date = last.date {
            when = fmt.isToday(date) ? String(format: NBLocalization.text("Test post sent today at %@."), fmt.time(date)) :
                String(format: NBLocalization.text("Test post sent on %@."), fmt.day(date))
        } else {
            when = NBLocalization.text("Test post sent.")
        }
        let outcome: String
        if last.outcome == "accepted" {
            outcome = channel.isSlack ? NBLocalization.text("It showed up in Slack.") : NBLocalization.text("The address took it.")
        } else {
            outcome = outcomeSentence(last.outcome, channel: channel, workspace: workspace)
        }
        return [when, outcome]
    }

    // MARK: A webhook's sheet

    /// Where a refusal of connecting a webhook shows (team_channels.js refusal_field): under its name, under its
    /// address, or, for anything else, under the sheet's buttons.
    static func refusalField(_ reason: String?) -> TeamChannelField? {
        switch reason {
        case "invalid_channel_name": return .name
        case "invalid_address", "address_newsblur", "address_not_public": return .address
        default: return nil
        }
    }

    /// The signing secret of a change's answer (a webhook connected, a secret rolled), the only place it ever is.
    static func secret(_ answer: [String: Any]) -> String? {
        (answer["secret"] as? String).flatMap { $0.isEmpty ? nil : $0 }
    }

    // MARK: Which folders post here

    /// team_channels.js folder_post_change: a folder whose rule already says so changes nothing; a folder with a rule
    /// gains or loses the channel, sending the rule's whole list; a folder with no rule gets an "Every new story" rule
    /// that sends to no teammate and only posts there; a rule left sending to no teammate and posting nowhere is
    /// removed, as removing the channel would remove it. An Off rule posts nothing, so it is left alone.
    static func folderPostChange(_ rule: TeamNotifyRule?, channelId: Int, on: Bool, list: TeamChannelList?) -> TeamChannelFolderChange {
        guard let rule else {
            return on ? .save(TeamRuleFields(trigger: "every", phone: false, browser: false, email: false, channelIds: [channelId])) : .none
        }
        if rule.trigger == "off" || rule.channelIds.contains(channelId) == on { return .none }
        let after = toggledChannelIds(rule, list: list, channelId: channelId)
        if !on, after.isEmpty, sendsToNobody(rule) { return .remove }
        return .save(TeamRuleFields(channelIds: after))
    }

    /// team_channels.js folder_chips: each of the team's folders with an id, on when its own rule posts to the
    /// channel. ruleOf gives a folder's own rule as the editor shows it, a change that is out included.
    static func folderChips(_ folders: [TeamListedFolder], channelId: Int, top: String,
                            ruleOf: (Int) -> (channelIds: [Int], trigger: String)?) -> [TeamChannelFolderChip] {
        folders.compactMap { folder in
            guard let folderId = folder.folderId else { return nil }
            let rule = ruleOf(folderId)
            return TeamChannelFolderChip(folderId: folderId, title: folder.isRoot || folder.title.isEmpty ? top : folder.title,
                                         on: rule?.channelIds.contains(channelId) == true, offRule: rule?.trigger == "off")
        }
    }

    // MARK: Requests

    static func changeRequest(_ action: String, teamId: Int, _ parameters: [String: String] = [:]) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/channels/" + action, parameters: parameters.merging(["team_id": String(teamId)]) { $1 })
    }

    /// The person's notification settings by site (apps/notifications), read again after a channel went, since a rule
    /// may have gone with it and the answer doesn't carry them (common/assetmodel.js refresh_feed_notifications).
    static let feedNotificationsPath = "/notifications/"
}

// MARK: - The model

/// What the Channels group draws and sends (reader_team.js make_channels_group and its handlers). Every change answers
/// with the whole list, which the Notifications tab's model keeps (TeamNotifyModel.channels); a refusal shows where the
/// change was asked, with what was typed kept wherever nothing was saved.
@MainActor final class TeamChannelsModel: ObservableObject {
    enum Sheet: Equatable {
        /// "Add a channel" offering Slack and a webhook (TeamChannelSlack.swift).
        case add
        /// A webhook's name and address.
        case webhook
        /// A signing secret, shown once: a webhook just connected, with "Which folders post here?" under it, or a
        /// secret rolled.
        case secret(TeamChannelSecret)
        /// "Which folders post here?" from a row's "Choose folders".
        case folders(channelId: Int)
        /// "Pick a channel in Harbor Dispatch Slack" (TeamChannelSlack.swift).
        case picker(workspaceId: Int)
        /// A Slack channel just picked: "Which folders post here?" and how a post looks.
        case picked(channelId: Int)
        /// "See how a post looks" from a Slack channel's row.
        case preview(channelId: Int)

        var channelId: Int? {
            switch self {
            case let .secret(secret): return secret.channelId
            case let .folders(channelId), let .picked(channelId), let .preview(channelId): return channelId
            case .add, .webhook, .picker: return nil
            }
        }
    }

    /// A field open in a channel's row.
    enum Editing: Equatable {
        case rename(Int)
        case reconnect(Int)

        var channelId: Int {
            switch self {
            case let .rename(channelId), let .reconnect(channelId): return channelId
            }
        }
    }

    /// A question asked in a channel's row before anything is sent.
    enum Asking: Equatable {
        case remove(Int)
        case roll(Int)
        /// Disconnecting a Slack workspace, asked in its line.
        case disconnect(Int)
    }

    /// A test post sent from a row, read again until it shows.
    struct TestPost: Equatable {
        enum State: Equatable { case sending, landed, waited }

        var state: State = .sending
        /// The channel's last post when the test was sent.
        let baseline: TeamChannelPost?
        var reads = 0
    }

    // TeamChannelActions.swift: the sheet, the row's field, the question and what is out are set by this model and
    // its Slack half (TeamChannelSlack.swift) alone.
    @Published var sheet: Sheet?
    @Published var nameDraft = ""
    @Published var addressDraft = ""
    @Published var editing: Editing?
    @Published var editDraft = ""
    @Published var asking: Asking?
    @Published var busy: Set<String> = []
    /// A refusal by where it shows: a channel's row ("channel:31"), the webhook's fields ("webhook:name",
    /// "webhook:address") or its buttons ("webhook").
    @Published private(set) var errors: [String: String] = [:]
    @Published var tests: [Int: TestPost] = [:]
    /// A sheet opened away from where the reader was, to be brought into view once.
    @Published private(set) var sheetScrollPending = false
    /// Modal sheet for connecting a Step 19 provider channel (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list).
    @Published var providerSheetKind: TeamAlertProviderKind?
    /// Modal sheet showing the last 50 delivery log rows for a channel.
    @Published var deliveriesSheetChannel: TeamChannel?

    let notify: TeamNotifyModel
    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    weak var rules: TeamRuleEditorModel?
    weak var folders: TeamFoldersModel?
    /// Lays the person's notification settings on the app's feeds (TeamDialogPresenter).
    var takeFeedNotifications: (([String: Any]) -> Void)?
    /// A rule may have gone with a channel, so what the story list's banners keep of the rules is dropped.
    var rulesChanged: (() -> Void)?
    /// Runs work after a delay, which tests run themselves.
    var schedule: (TimeInterval, @escaping @MainActor () -> Void) -> Void = { delay, work in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { MainActor.assumeIsolated { work() } }
    }
    /// Puts a signing secret where the reader pastes from.
    var copy: (String) -> Void = { UIPasteboard.general.string = $0 }

    // MARK: Slack (TeamChannelSlack.swift)

    /// What the Channels group says after "Add to Slack" or "Reconnect Slack" connected nothing.
    @Published var slackLanding: String?
    /// The server answered 404 to "Add to Slack": it lacks the app's flow, so no Slack button shows.
    @Published var slackFlowMissing = false
    /// The picker's answer, its search and whether it is being read.
    @Published var picker: TeamSlackPicker?
    @Published var pickerQuery = ""
    /// The browser sheet Slack's screen opens in, which tests stand in for.
    lazy var browser: UsageBillingBrowser = TeamChannelsModel.makeBrowser()
    /// The system's secure random, which tests stand in for.
    var random: (Int) -> [UInt8]? = TeamChannelRules.secureRandom
    /// The verifier of the install whose sheet is open, kept only here, in memory, until it finishes or ends.
    var slackVerifier: String?
    /// Which sheet this model opened last: an answer from any other is let go.
    var slackInstall: UUID?

    /// Moves on whenever reading again stops, so a read scheduled or out before does nothing.
    private var readGeneration = 0
    private var reading = false

    init(notify: TeamNotifyModel, requests: TeamRequesting) {
        self.notify = notify
        self.requests = requests
        notify.channelsTaken = { [weak self] in self?.checkTests() }
    }

    var list: TeamChannelList? { notify.channels }

    func actions(_ channel: TeamChannel) -> TeamChannelActionSet {
        guard let list else { return TeamChannelActionSet() }
        return TeamChannelRules.actions(channel, list: list)
    }

    func error(_ key: String) -> String? { errors[key] }

    static func key(_ channelId: Int) -> String { "channel:\(channelId)" }

    // MARK: Sheets

    /// "Add a channel": the choice of Slack or a webhook while Slack is offered, otherwise the webhook's form.
    func openAdd() {
        openSheet(slackOffered ? .add : .webhook)
    }

    func openWebhook() {
        openSheet(.webhook)
    }

    func openProvider(_ kind: TeamAlertProviderKind) {
        editing = nil
        asking = nil
        providerSheetKind = kind
    }

    func openDeliveries(_ channelId: Int) {
        guard let channel = list?.channel(channelId) else { return }
        editing = nil
        asking = nil
        deliveriesSheetChannel = channel
    }

    /// Connects a Discord, Telegram, Google Chat, PagerDuty, Opsgenie, or Email list channel (POST /team/channels/provider).
    func connectProvider(_ draft: TeamAlertProviderDraft, completion: @escaping (String?) -> Void) {
        guard let teamId = notify.teamId, list?.canChange == true else {
            completion(TeamDialogRules.failedMessage)
            return
        }
        if let validationError = TeamAlertRules.validateProvider(draft: draft) {
            completion(validationError)
            return
        }
        let key = "provider:\(draft.kind.rawValue)"
        let request = TeamAlertRules.connectProviderChannelRequest(teamId: teamId, draft: draft)
        let doneLabel = draft.kind == .emailList
            ? NBLocalization.text("Verification email sent")
            : NBLocalization.text("Connected")
        act(key, request, working: NBLocalization.text("Connecting..."), done: doneLabel, success: { [weak self] answer in
            guard let self else { return }
            self.providerSheetKind = nil
            if let channelId = TeamReadStatus.intValue(answer["channel_id"]) {
                self.sheet = .folders(channelId: channelId)
                if self.folders?.listing == nil { self.folders?.loadListing() }
            } else {
                self.closeSheet()
            }
            completion(nil)
        }, refused: { answer in
            completion(TeamDialogRules.refusalMessage(answer))
        })
    }

    /// "Choose folders" in a channel's row, which needs the team's folders.
    func openFolders(_ channelId: Int) {
        openSheet(.folders(channelId: channelId))
        if folders?.listing == nil { folders?.loadListing() }
    }

    func openSheet(_ sheet: Sheet) {
        self.sheet = sheet
        editing = nil
        asking = nil
        slackLanding = nil
        sheetScrollPending = true
    }

    /// The sheet closes, and a signing secret it showed goes with it, kept nowhere.
    func closeSheet() {
        sheet = nil
        picker = nil
        pickerQuery = ""
        for key in ["webhook", "webhook:name", "webhook:address", "slack_pick"] { errors[key] = nil }
    }

    /// Whether the open sheet is to be brought into view now: once.
    func takeSheetScroll() -> Bool {
        guard sheetScrollPending, sheet != nil else { return false }
        sheetScrollPending = false
        return true
    }

    // MARK: Sending

    /// Sends a change (reader_team.js channel_act): busy while out, the dialog's pill saying what it does, the list it
    /// answers with drawn. A refusal shows under key unless refused handles it.
    func act(_ key: String, _ request: TeamMenuRequest, working: String, done: String, success: @escaping ([String: Any]) -> Void,
                     refused: (([String: Any]) -> Void)? = nil) {
        guard !busy.contains(key) else { return }
        let teamId = notify.teamId
        busy.insert(key)
        errors[key] = nil
        notify.channelChangeSent()
        dialog?.showSaving(working)
        requests.post(request.path, request.parameters) { [weak self] response in
            guard let self else { return }
            self.busy.remove(key)
            let answer = response as? [String: Any] ?? [:]
            let fresh = TeamChannelList(json: answer)
            self.notify.channelChangeAnswered(teamId == self.notify.teamId ? fresh : nil)
            guard teamId == self.notify.teamId else { return }
            if fresh != nil {
                self.dialog?.showStatus(done)
                success(answer)
            } else {
                self.dialog?.clearStatus()
                if let refused {
                    refused(answer)
                } else {
                    self.errors[key] = TeamDialogRules.refusalMessage(answer)
                }
            }
        }
    }

    /// Connects a webhook (POST /team/channels/webhook). Its secret is shown once in the sheet that follows, with
    /// "Which folders post here?" under it. A refusal shows under the field it is about, with what was typed kept.
    func createWebhook() {
        guard let teamId = notify.teamId, list?.canChange == true else { return }
        for key in ["webhook:name", "webhook:address"] { errors[key] = nil }
        let name = nameDraft
        let request = TeamChannelRules.changeRequest("webhook", teamId: teamId, ["name": name, "address": addressDraft])
        act("webhook", request, working: NBLocalization.text("Connecting..."), done: NBLocalization.text("Connected"), success: { [weak self] answer in
            guard let self else { return }
            self.nameDraft = ""
            self.addressDraft = ""
            guard let channelId = TeamReadStatus.intValue(answer["channel_id"]) else { return self.closeSheet() }
            let saved = self.list?.channel(channelId)?.name ?? name
            if let secret = TeamChannelRules.secret(answer) {
                self.sheet = .secret(TeamChannelSecret(channelId: channelId, name: saved, secret: secret, rolled: false))
            } else {
                self.sheet = .folders(channelId: channelId)
            }
            if self.folders?.listing == nil { self.folders?.loadListing() }
        }, refused: { [weak self] answer in
            guard let self else { return }
            let message = TeamDialogRules.refusalMessage(answer)
            switch TeamChannelRules.refusalField(answer["reason"] as? String) {
            case .name: self.errors["webhook:name"] = message
            case .address: self.errors["webhook:address"] = message
            case nil: self.errors["webhook"] = message
            }
        })
    }

    func copySecret(_ secret: TeamChannelSecret) {
        copy(secret.secret)
        dialog?.showStatus(NBLocalization.text("Secret copied"))
    }

    // MARK: A row's field

    func startRename(_ channelId: Int) {
        guard let channel = list?.channel(channelId), actions(channel).rename else { return }
        editing = .rename(channelId)
        editDraft = channel.name
        asking = nil
        errors[Self.key(channelId)] = nil
    }

    func startReconnect(_ channelId: Int) {
        guard let channel = list?.channel(channelId), actions(channel).reconnect else { return }
        editing = .reconnect(channelId)
        editDraft = ""
        asking = nil
        errors[Self.key(channelId)] = nil
    }

    func cancelEdit() {
        if let editing { errors[Self.key(editing.channelId)] = nil }
        editing = nil
        editDraft = ""
    }

    /// Saves the row's field. A refused rename puts the saved name back in the field with the server's words under it;
    /// a refused address keeps what was typed, since no address is ever shown back to fix from.
    func saveEdit() {
        guard let editing, let teamId = notify.teamId, let channel = list?.channel(editing.channelId) else { return }
        let key = Self.key(channel.channelId)
        let typed = editDraft
        switch editing {
        case .rename:
            if typed == channel.name {
                cancelEdit()
                return
            }
            let request = TeamChannelRules.changeRequest("rename", teamId: teamId, ["channel_id": String(channel.channelId), "name": typed])
            act(key, request, working: NBLocalization.text("Saving..."), done: NBLocalization.text("Saved"), success: { [weak self] _ in
                guard let self, self.editing == editing else { return }
                self.editing = nil
                self.editDraft = ""
            }, refused: { [weak self] answer in
                guard let self else { return }
                self.errors[key] = TeamDialogRules.refusalMessage(answer)
                if self.editing == editing { self.editDraft = self.list?.channel(channel.channelId)?.name ?? channel.name }
            })
        case .reconnect:
            let request = TeamChannelRules.changeRequest("reconnect", teamId: teamId, ["channel_id": String(channel.channelId), "address": typed])
            act(key, request, working: NBLocalization.text("Saving..."), done: NBLocalization.text("Saved"), success: { [weak self] _ in
                guard let self, self.editing == editing else { return }
                self.editing = nil
                self.editDraft = ""
            })
        }
    }

    // MARK: Questions in a row

    func askRemove(_ channelId: Int) {
        guard list?.channel(channelId) != nil else { return }
        asking = .remove(channelId)
        editing = nil
        errors[Self.key(channelId)] = nil
    }

    func askRoll(_ channelId: Int) {
        guard let channel = list?.channel(channelId), actions(channel).roll else { return }
        asking = .roll(channelId)
        editing = nil
        errors[Self.key(channelId)] = nil
    }

    func cancelAsk() {
        asking = nil
    }

    /// The question before a channel goes, worded from the list and the tab's rules before anything changes.
    func removeQuestion(_ channel: TeamChannel, top: String?) -> TeamChannelQuestion? {
        guard let list else { return nil }
        return TeamChannelRules.removeQuestion(channel, list: list, rules: notify.listing?.rules ?? [], top: top)
    }

    /// Removes a channel (POST /team/channels/remove) once Remove is pressed in its question. The rules that posted
    /// there changed, and one that only posted there went with it, so the tab's rules are read again, the banners
    /// ask again, and the feeds' notification settings are read again.
    func remove(_ channelId: Int) {
        guard asking == .remove(channelId), let teamId = notify.teamId else { return }
        let request = TeamChannelRules.changeRequest("remove", teamId: teamId, ["channel_id": String(channelId)])
        act(Self.key(channelId), request, working: NBLocalization.text("Removing..."), done: NBLocalization.text("Removed"), success: { [weak self] _ in
            guard let self else { return }
            if self.asking == .remove(channelId) { self.asking = nil }
            if self.editing?.channelId == channelId { self.editing = nil }
            self.tests[channelId] = nil
            if self.sheet?.channelId == channelId { self.sheet = nil }
            self.channelsRemoved(teamId: teamId)
        })
    }

    func channelsRemoved(teamId: Int) {
        notify.load(teamId: teamId)
        rulesChanged?()
        requests.get(TeamChannelRules.feedNotificationsPath, [:]) { [weak self] response in
            guard let self, let map = response as? [String: Any], !(map["code"] is NSNumber) else { return }
            self.takeFeedNotifications?(map)
        }
    }

    /// Makes a new signing secret (POST /team/channels/roll_secret) once its question is answered, shown once in a
    /// sheet as a new webhook's is.
    func roll(_ channelId: Int) {
        guard asking == .roll(channelId), let teamId = notify.teamId else { return }
        let request = TeamChannelRules.changeRequest("roll_secret", teamId: teamId, ["channel_id": String(channelId)])
        act(Self.key(channelId), request, working: NBLocalization.text("Saving..."), done: NBLocalization.text("New secret made"), success: { [weak self] answer in
            guard let self else { return }
            if self.asking == .roll(channelId) { self.asking = nil }
            guard let secret = TeamChannelRules.secret(answer) else { return }
            let name = self.list?.channel(channelId)?.name ?? ""
            self.openSheet(.secret(TeamChannelSecret(channelId: channelId, name: name, secret: secret, rolled: true)))
        })
    }

    func tryAgain(_ channelId: Int) {
        guard let teamId = notify.teamId, let channel = list?.channel(channelId), actions(channel).tryAgain, !actions(channel).blocked else { return }
        let request = TeamChannelRules.changeRequest("try_again", teamId: teamId, ["channel_id": String(channelId)])
        act(Self.key(channelId), request, working: NBLocalization.text("Saving..."), done: NBLocalization.text("Posts are back on"), success: { _ in })
    }

    // MARK: A test post

    /// Sends a test post (POST /team/channels/test). It is posted a moment after the answer, so the list is read
    /// again until the channel's last post is that test. Too soon says when to try again.
    func sendTest(_ channelId: Int) {
        guard let teamId = notify.teamId, let channel = list?.channel(channelId), actions(channel).test, !actions(channel).blocked,
              tests[channelId]?.state != .sending else { return }
        let baseline = channel.lastPost
        let key = Self.key(channelId)
        let request = TeamChannelRules.changeRequest("test", teamId: teamId, ["channel_id": String(channelId)])
        act(key, request, working: NBLocalization.text("Sending..."), done: NBLocalization.text("Test post sent"), success: { [weak self] _ in
            guard let self else { return }
            self.tests[channelId] = TestPost(baseline: baseline)
            self.checkTests()
            self.scheduleTests()
        }, refused: { [weak self] answer in
            guard let self else { return }
            let refusal = TeamNotifyRefusal(message: TeamDialogRules.refusalMessage(answer), retryDate: TeamDialogDates.parse(answer["retry_date"]))
            self.errors[key] = TeamNotifyRules.refusalSentences(refusal, fmt: TeamNotifyFormats(now: self.notify.clock()))
        })
    }

    /// Each test on its way shows once its channel's last post is the test, or stops being read after testReads
    /// reads. A test of a channel removed since is let go.
    func checkTests() {
        guard let list else { return }
        for (channelId, test) in tests where test.state == .sending {
            guard let channel = list.channel(channelId) else {
                tests[channelId] = nil
                continue
            }
            if TeamChannelRules.testLanded(channel, baseline: test.baseline) {
                tests[channelId]?.state = .landed
            } else if !TeamChannelRules.testReadsAgain(test.reads) {
                tests[channelId]?.state = .waited
            }
        }
    }

    /// One read of the list every testPollSeconds serves every test on its way.
    private func scheduleTests() {
        guard !reading, tests.values.contains(where: { $0.state == .sending }), let teamId = notify.teamId else { return }
        reading = true
        let generation = readGeneration
        schedule(TeamChannelRules.testPollSeconds) { [weak self] in
            guard let self, generation == self.readGeneration else { return }
            let changes = self.notify.channelChanges
            let request = TeamChannelRules.listRequest(teamId: teamId)
            self.requests.get(request.path, request.parameters) { [weak self] response in
                guard let self, generation == self.readGeneration, teamId == self.notify.teamId else { return }
                self.reading = false
                for (channelId, test) in self.tests where test.state == .sending { self.tests[channelId]?.reads = test.reads + 1 }
                if let fresh = TeamChannelList(json: response), changes == self.notify.channelChanges, self.notify.channelSavesOut == 0 {
                    self.notify.takeChannels(fresh)
                } else {
                    self.checkTests()
                }
                self.scheduleTests()
            }
        }
    }

    /// The Notifications tab was left: reading again stops, and the open sheet closes, with any secret it showed.
    func tabLeft() {
        readGeneration += 1
        reading = false
        closeSheet()
        providerSheetKind = nil
        deliveriesSheetChannel = nil
        editing = nil
        asking = nil
    }

    /// The Notifications tab is shown again: a test on its way is read again.
    func tabShown() {
        scheduleTests()
    }

    // MARK: Which folders post here

    /// The folders' chips for a channel, each on as its rule shows it, a change that is out included. Empty while the
    /// team's folders are read.
    func folderChips(_ channelId: Int, top: String) -> [TeamChannelFolderChip] {
        guard let listing = folders?.listing else { return [] }
        return TeamChannelRules.folderChips(listing.folders, channelId: channelId, top: top) { [weak self] folderId in
            let place = TeamRulePlace(folderId: folderId, feedId: nil, title: "")
            guard let self, let rules = self.rules, let shown = rules.shown(place) else { return nil }
            return (shown.channelIds, rules.savedRule(place)?.trigger ?? shown.trigger)
        }
    }

    /// A folder's chip saves at once through the rule editor (TeamRuleEditor.swift save, remove), so its refusal shows
    /// at the chip and its answer redraws the rules and the feeds' settings as any rule change does.
    func toggleFolder(_ chip: TeamChannelFolderChip, channelId: Int) {
        guard let rules, !chip.offRule, !rules.busy.contains(chip.place.key) else { return }
        let row = Self.folderRow(channelId)
        switch TeamChannelRules.folderPostChange(rules.savedRule(chip.place), channelId: channelId, on: !chip.on, list: list) {
        case .none: return
        case let .save(fields): rules.save(chip.place, fields, row: row)
        case .remove: rules.remove(chip.place, row: row)
        }
    }

    static func folderRow(_ channelId: Int) -> String { "folders:\(channelId)" }
}
