//
//  TeamChannelsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamChannelsView.swift: the Channels group of the team dialog's Notifications tab (reader_team.js
/// make_channels_group), between the rules and the limits and the same for everyone holding a seat: what "Add to Slack"
/// said when it connected nothing, the notice while a channel is paused, a line for each Slack workspace with its
/// actions, a row for each channel with its state in words and colour, the places posting there, who added it and its
/// actions, then "Add a channel" and the sheet open under it (Slack or a webhook, a webhook's form, a signing secret
/// shown once, "Which folders post here?", the Slack picker, how a post looks). What each part says is
/// TeamChannels.swift's, TeamChannelActions.swift's and TeamChannelSlack.swift's, and TeamChannelsModel sends for it.
/// Rows stack one under another at every width, so an iPad's and the Mac's wider sheet only gives each line more room.
struct TeamChannelsGroup: View {
    @ObservedObject var model: TeamChannelsModel
    let list: TeamChannelList
    let team: TeamDialogTeam
    let fmt: TeamNotifyFormats

    static let sheetAnchor = "team-channels-sheet"

    private var memberIds: [Int] { team.members.map(\.userId) }

    var body: some View {
        ScrollViewReader { proxy in
            TeamGroup(title: NBLocalization.text("Channels")) {
                if let landing = model.slackLanding {
                    TeamNotice(kind: .warning, title: nil, text: landing)
                        .padding(14)
                        .accessibilityIdentifier("team-channels-slack-landing")
                    TeamRowDivider()
                }
                if let notice = TeamChannelRules.pausedNotice(list) {
                    TeamNotice(kind: .error, title: nil, text: notice)
                        .padding(14)
                        .accessibilityIdentifier("team-channels-paused")
                    TeamRowDivider()
                }
                ForEach(list.workspaces) { workspace in
                    workspaceLine(workspace)
                    TeamRowDivider()
                }
                if list.channels.isEmpty {
                    TeamDetailLine(text: TeamChannelRules.emptyLine(list))
                        .padding(14)
                        .accessibilityIdentifier("team-channels-empty")
                    TeamRowDivider()
                } else {
                    ForEach(list.channels) { channel in
                        TeamChannelRow(model: model, channel: channel, workspace: list.workspace(of: channel), team: team,
                                       memberIds: memberIds, fmt: fmt)
                        TeamRowDivider()
                    }
                }
                foot
                if let sheet = model.sheet {
                    TeamChannelSheet(model: model, sheet: sheet, team: team)
                        .padding([.horizontal, .bottom], 14)
                        .id(Self.sheetAnchor)
                }
            }
            .accessibilityIdentifier("team-channels")
            .task(id: "\(model.sheetScrollPending) \(model.sheet != nil)") {
                guard model.takeSheetScroll() else { return }
                DispatchQueue.main.async { withAnimation { proxy.scrollTo(Self.sheetAnchor, anchor: .top) } }
            }
            .sheet(item: $model.providerSheetKind) { kind in
                TeamProviderChannelSheet(kind: kind, model: model)
            }
            .sheet(item: $model.deliveriesSheetChannel) { channel in
                TeamChannelDeliveriesSheet(teamId: team.id, channel: channel, requests: model.requests, canReplay: list.canChange)
            }
        }
    }

    private func workspaceLine(_ workspace: TeamChannelWorkspace) -> some View {
        let title = TeamSentence(format: NBLocalization.text("%@ Slack"), arguments: [.name(workspace.name)])
        let lines = TeamChannelRules.workspaceSentences(workspace, memberIds: memberIds, fmt: fmt)
        return HStack(alignment: .top, spacing: 10) {
            TeamChannelGlyph(kind: "slack")
            VStack(alignment: .leading, spacing: 4) {
                Text(title.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 15, .body),
                                      bold: TeamSheetLook.font("WhitneySSm-Medium", 15, .body)))
                    .foregroundColor(TeamSheetLook.text)
                if !lines.isEmpty {
                    HStack(alignment: .top, spacing: 6) {
                        if workspace.revoked { TeamNotifyMark(tone: .bad, size: 16).padding(.top, 1) }
                        Text(lines.dropFirst().reduce(lines[0].attributed(regular: TeamChannelLook.small, bold: TeamChannelLook.smallBold)) { text, line in
                            text + TeamChannelLook.plain(" ") + line.attributed(regular: TeamChannelLook.small, bold: TeamChannelLook.smallBold)
                        })
                        .foregroundColor(workspace.revoked ? TeamSheetLook.text : TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                    }
                }
                workspaceActions(workspace)
                if model.asking == .disconnect(workspace.workspaceId), let question = model.disconnectQuestion(workspace, top: team.name) {
                    TeamChannelQuestionBox(question: question, destructive: true, busy: model.busy.contains("slack:\(workspace.workspaceId)"),
                                           confirm: { model.disconnect(workspace.workspaceId) }, cancel: { model.cancelAsk() })
                        .accessibilityIdentifier("team-channels-disconnect-\(workspace.workspaceId)")
                }
            }
            Spacer(minLength: 0)
        }
        .padding(14)
        .accessibilityIdentifier("team-channels-workspace-\(workspace.workspaceId)")
    }

    /// A workspace's actions while the server offers Slack: Add a Slack channel (not on a workspace Slack removed
    /// NewsBlur from), Reconnect Slack, and Disconnect, which is all a team whose plan has ended has.
    @ViewBuilder private func workspaceActions(_ workspace: TeamChannelWorkspace) -> some View {
        if list.slackAvailable {
            let busy = model.busy.contains("slack:\(workspace.workspaceId)") || model.busy.contains("slack")
            TeamFlowLayout(spacing: 6) {
                if list.canChange && !workspace.revoked {
                    TeamButton(title: NBLocalization.text("Add a Slack channel"), style: .secondary, disabled: busy) {
                        model.openPicker(workspace.workspaceId)
                    }
                }
                if model.slackOffered {
                    TeamButton(title: NBLocalization.text("Reconnect Slack"), style: workspace.revoked ? .secondary : .plain, disabled: busy) {
                        model.addToSlack()
                    }
                }
                TeamButton(title: NBLocalization.text("Disconnect"), style: .plain, disabled: busy) { model.askDisconnect(workspace.workspaceId) }
            }
            .padding(.top, 4)
        }
    }

    /// Who can change channels, or that the plan has ended, and "Add a channel" while no sheet is open.
    private var foot: some View {
        VStack(alignment: .leading, spacing: 8) {
            if list.canChange {
                TeamDetailLine(text: NBLocalization.text("Anyone on the team can connect, test, rename and remove channels, and disconnect Slack. Each change shows who made it."))
                if model.sheet == nil {
                    TeamButton(title: NBLocalization.text("Add a channel"), style: .secondary) { model.openAdd() }
                        .accessibilityIdentifier("team-channels-add")
                }
            } else {
                TeamDetailLine(text: NBLocalization.text("The team's plan has ended, so channels can only be removed until it is renewed."))
            }
        }
        .padding(14)
    }
}

/// One channel's row: its kind, its name (a lock on a private Slack channel, and its workspace), its state in words and
/// colour, the places posting there and who added it, a test post on its way, and its actions with the field or the
/// question each opens in the row. Never its address.
struct TeamChannelRow: View {
    @ObservedObject var model: TeamChannelsModel
    let channel: TeamChannel
    let workspace: TeamChannelWorkspace?
    let team: TeamDialogTeam
    let memberIds: [Int]
    let fmt: TeamNotifyFormats

    private var key: String { TeamChannelsModel.key(channel.channelId) }
    private var busy: Bool { model.busy.contains(key) }

    var body: some View {
        let state = TeamChannelRules.state(channel, workspace: workspace, fmt: fmt)
        let added = TeamChannelRules.addedSentence(channel.connectedBy, channel.connectedDate, memberIds: memberIds, fmt: fmt)
        let places = TeamChannelLook.plain(TeamChannelRules.placesSentence(channel, top: team.name), font: TeamChannelLook.small)
        HStack(alignment: .top, spacing: 10) {
            TeamChannelGlyph(kind: channel.kind)
            VStack(alignment: .leading, spacing: 4) {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(alignment: .firstTextBaseline, spacing: 4) {
                        if channel.isPrivate {
                            Image(systemName: "lock.fill").font(.system(size: 11)).foregroundColor(TeamSheetLook.detail)
                                .accessibilityLabel(Text(NBLocalization.text("Private")))
                        }
                        Text(verbatim: channel.name)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    if let workspace {
                        TeamDetailLine(text: String(format: NBLocalization.text("in the %@ Slack"), workspace.name))
                    } else if let providerSummary = TeamAlertRules.providerConfigSummary(channel) {
                        TeamDetailLine(text: providerSummary)
                    }
                    if channel.isCritical || channel.isUnverifiedEmailList {
                        TeamFlowLayout(spacing: 6) {
                            if channel.isCritical {
                                HStack(spacing: 4) {
                                    Image(systemName: "bolt.fill").font(.system(size: 10)).accessibilityHidden(true)
                                    Text(NBLocalization.text("Bypasses quiet hours"))
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                }
                                .foregroundColor(TeamFolderLook.amber)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(Capsule().fill(TeamFolderLook.amber.opacity(0.14)))
                            }
                            if channel.isUnverifiedEmailList {
                                HStack(spacing: 4) {
                                    Image(systemName: "envelope.badge").font(.system(size: 10)).accessibilityHidden(true)
                                    Text(NBLocalization.text("Awaiting verification"))
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                }
                                .foregroundColor(TeamFolderLook.amber)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(Capsule().fill(TeamFolderLook.amber.opacity(0.14)))
                            }
                        }
                    }
                    HStack(alignment: .top, spacing: 6) {
                        TeamNotifyMark(tone: state.tone, size: 16).padding(.top, 1)
                        Text(verbatim: state.lines.joined(separator: " "))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Text(added.map { places + TeamChannelLook.plain(" ") + $0.attributed(regular: TeamChannelLook.small, bold: TeamChannelLook.smallBold) } ?? places)
                        .foregroundColor(TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                testLine
                if model.editing?.channelId != channel.channelId { TeamErrorText(text: model.error(key)) }
                actionsBar
                if model.editing?.channelId == channel.channelId { editField }
                if let question {
                    let removing = model.asking == .remove(channel.channelId)
                    TeamChannelQuestionBox(question: question, destructive: removing, busy: busy,
                                           confirm: { removing ? model.remove(channel.channelId) : model.roll(channel.channelId) },
                                           cancel: { model.cancelAsk() })
                        .accessibilityIdentifier("team-channel-question-\(channel.channelId)")
                }
            }
            Spacer(minLength: 0)
        }
        .padding(14)
        .accessibilityIdentifier("team-channel-\(channel.channelId)")
    }

    // MARK: A test post

    @ViewBuilder private var testLine: some View {
        if let test = model.tests[channel.channelId] {
            HStack(alignment: .top, spacing: 6) {
                switch test.state {
                case .sending:
                    ProgressView().controlSize(.mini).padding(.top, 2)
                    lineText(NBLocalization.text("Sending a test post..."))
                case .landed:
                    TeamNotifyMark(tone: channel.lastPost?.outcome == "accepted" ? .good : .bad, size: 16).padding(.top, 1)
                    lineText(TeamChannelRules.testSentences(channel, workspace: workspace, fmt: fmt).joined(separator: " "))
                case .waited:
                    TeamNotifyMark(tone: .none, size: 16).padding(.top, 1)
                    lineText(NBLocalization.text("The test post hasn't shown up yet. What came of it shows here the next time the list is read."))
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("team-channel-test-\(channel.channelId)")
        }
    }

    private func lineText(_ text: String) -> some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
            .foregroundColor(TeamSheetLook.text)
            .fixedSize(horizontal: false, vertical: true)
    }

    // MARK: Actions

    private var actionsBar: some View {
        let actions = model.actions(channel)
        let mends = TeamChannelRules.mends(channel, workspace: workspace)
        let testing = model.tests[channel.channelId]?.state == .sending
        return TeamFlowLayout(spacing: 6) {
            if actions.test && !actions.blocked {
                TeamButton(title: NBLocalization.text("Send a test post"), style: .secondary, disabled: busy || testing) {
                    model.sendTest(channel.channelId)
                }
            }
            if actions.tryAgain && !actions.blocked && mends == .tryAgain {
                TeamButton(title: NBLocalization.text("Try again"), style: .secondary, disabled: busy) { model.tryAgain(channel.channelId) }
            }
            // TeamChannelsView.swift: a Slack channel paused until Slack is reconnected leads with Reconnect Slack.
            if channel.paused && mends == .reconnectSlack && model.slackOffered {
                TeamButton(title: NBLocalization.text("Reconnect Slack"), style: .secondary, disabled: busy || model.busy.contains("slack")) {
                    model.addToSlack()
                }
            }
            if actions.rename {
                TeamButton(title: NBLocalization.text("Rename"), style: .plain, disabled: busy) { model.startRename(channel.channelId) }
            }
            if actions.reconnect {
                TeamButton(title: NBLocalization.text("Reconnect"), style: .plain, disabled: busy) { model.startReconnect(channel.channelId) }
            }
            if actions.roll {
                TeamButton(title: NBLocalization.text("Roll the secret"), style: .plain, disabled: busy) { model.askRoll(channel.channelId) }
            }
            if actions.chooseFolders {
                TeamButton(title: NBLocalization.text("Choose folders"), style: .plain, disabled: busy) { model.openFolders(channel.channelId) }
            }
            if channel.isSlack && model.list?.slackAvailable == true {
                TeamButton(title: NBLocalization.text("See how a post looks"), style: .plain) { model.openPreview(channel.channelId) }
            }
            TeamButton(title: NBLocalization.text("Delivery log"), style: .plain) { model.openDeliveries(channel.channelId) }
                .accessibilityIdentifier("team-channel-deliveries-\(channel.channelId)")
            if actions.remove {
                TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) { model.askRemove(channel.channelId) }
            }
        }
        .padding(.top, 4)
        .accessibilityIdentifier("team-channel-actions-\(channel.channelId)")
    }

    // MARK: The row's field

    @ViewBuilder private var editField: some View {
        let reconnect: Bool = {
            if case .reconnect = model.editing { return true }
            return false
        }()
        VStack(alignment: .leading, spacing: 6) {
            if reconnect { TeamFieldLabel(text: NBLocalization.text("New address (https)")) }
            TextField(reconnect ? TeamChannelLook.addressPrompt : "", text: $model.editDraft)
                .teamField()
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled(true)
                .keyboardType(reconnect ? .URL : .default)
                .submitLabel(.done)
                .onSubmit { model.saveEdit() }
                .disabled(busy)
                .accessibilityIdentifier("team-channel-field-\(channel.channelId)")
            TeamErrorText(text: model.error(key))
            if reconnect {
                TeamDetailLine(text: NBLocalization.text("Posts go to the new address from now on, and its failures are cleared. Its signing secret stays."))
            }
            HStack(spacing: 8) {
                TeamButton(title: NBLocalization.text("Save"), style: .primary, disabled: busy) { model.saveEdit() }
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy) { model.cancelEdit() }
            }
        }
        .padding(.top, 6)
    }

    // MARK: The question

    private var question: TeamChannelQuestion? {
        switch model.asking {
        case .remove(channel.channelId)?:
            return model.removeQuestion(channel, top: team.name)
        case .roll(channel.channelId)?:
            return TeamChannelQuestion(question: String(format: NBLocalization.text("Make a new signing secret for %@?"), channel.name),
                                       detail: NBLocalization.text("The old secret stops working at once, so give your server the new one."),
                                       button: NBLocalization.text("Make a new secret"))
        default:
            return nil
        }
    }

}

/// A question asked in place before something goes or changes for good, with its button and Cancel.
struct TeamChannelQuestionBox: View {
    let question: TeamChannelQuestion
    let destructive: Bool
    let busy: Bool
    let confirm: () -> Void
    let cancel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: question.question)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            Text(verbatim: question.detail)
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            TeamFlowLayout(spacing: 8) {
                TeamButton(title: question.button, style: destructive ? .destructive : .primary, disabled: busy, action: confirm)
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy, action: cancel)
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(destructive ? TeamSheetLook.refusal.opacity(0.5) : TeamSheetLook.separator, lineWidth: 1))
        .padding(.top, 6)
    }
}

/// The sheet open under the channels: a webhook's form, a signing secret shown once, or "Which folders post here?".
struct TeamChannelSheet: View {
    @ObservedObject var model: TeamChannelsModel
    let sheet: TeamChannelsModel.Sheet
    let team: TeamDialogTeam

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            switch sheet {
            case .add:
                addChoice
            case let .picker(workspaceId):
                if let workspace = model.list?.workspaces.first(where: { $0.workspaceId == workspaceId }) {
                    TeamSlackPickerView(model: model, workspace: workspace)
                } else {
                    TeamErrorText(text: NBLocalization.text("That Slack workspace wasn't found."))
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
                }
            case let .picked(channelId), let .preview(channelId):
                if let channel = model.list?.channel(channelId) {
                    if case .picked = sheet { folderPicker(channel) }
                    TeamSlackPostPreview(post: model.slackPost(channel, top: team.name), channel: channel)
                        .padding(.top, 4)
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
                } else {
                    TeamErrorText(text: NBLocalization.text("That channel wasn't found."))
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
                }
            case .webhook:
                webhookForm
            case let .secret(secret):
                secretView(secret)
            case let .folders(channelId):
                if let channel = model.list?.channel(channelId) {
                    folderPicker(channel)
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
                } else {
                    TeamErrorText(text: NBLocalization.text("That channel wasn't found."))
                    TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .accessibilityIdentifier("team-channel-sheet")
    }

    private func title(_ text: String) -> some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
            .foregroundColor(TeamSheetLook.text)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    // MARK: Adding a channel

    /// "Add a channel" while Slack is offered: Add to Slack, with its admin line, or a webhook.
    private var addChoice: some View {
        let busy = model.busy.contains("slack")
        return VStack(alignment: .leading, spacing: 12) {
            title(NBLocalization.text("Add a channel"))
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    TeamChannelGlyph(kind: "slack")
                    TeamFieldLabel(text: NBLocalization.text("Slack"))
                }
                TeamDetailLine(text: NBLocalization.text("Any public channel, or a private one you invite NewsBlur to. You pick the workspace in Slack, then the channel here."))
                TeamButton(title: NBLocalization.text("Add to Slack"), style: .primary, disabled: busy) { model.addToSlack() }
                    .accessibilityIdentifier("team-channels-add-to-slack")
                TeamDetailLine(text: NBLocalization.text("Your Slack admin may need to approve NewsBlur first."))
            }
            TeamRowDivider()
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    TeamChannelGlyph(kind: "webhook")
                    TeamFieldLabel(text: NBLocalization.text("Webhook"))
                }
                TeamDetailLine(text: NBLocalization.text("Any https address. NewsBlur posts JSON for each story, signed so your server can check it came from NewsBlur."))
                TeamButton(title: NBLocalization.text("Add a webhook"), style: .secondary) { model.openWebhook() }
            }
            providerChoicesSection(disabled: busy)
            TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy) { model.closeSheet() }
        }
    }

    @ViewBuilder private func providerChoicesSection(disabled: Bool) -> some View {
        ForEach(TeamAlertProviderKind.allCases) { kind in
            let meta = TeamAlertRules.providerMetadata(kind)
            TeamRowDivider()
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    TeamChannelGlyph(kind: kind.rawValue)
                    TeamFieldLabel(text: meta.label)
                    if meta.isCritical {
                        Text(NBLocalization.text("Bypasses quiet hours"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                            .foregroundColor(TeamFolderLook.amber)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(TeamFolderLook.amber.opacity(0.14)))
                    }
                }
                TeamDetailLine(text: meta.description)
                TeamButton(title: String(format: NBLocalization.text("Connect %@"), meta.label),
                           style: .secondary, disabled: disabled) {
                    model.openProvider(kind)
                }
                .accessibilityIdentifier("team-channels-add-\(kind.rawValue)")
            }
        }
    }

    // MARK: A webhook

    private var webhookForm: some View {
        let busy = model.busy.contains("webhook")
        return VStack(alignment: .leading, spacing: 10) {
            title(NBLocalization.text("Add a webhook"))
            VStack(alignment: .leading, spacing: 4) {
                TeamFieldLabel(text: NBLocalization.text("Name"))
                TextField("", text: $model.nameDraft)
                    .teamField()
                    .submitLabel(.next)
                    .disabled(busy)
                    .accessibilityIdentifier("team-webhook-name")
                TeamErrorText(text: model.error("webhook:name"))
            }
            VStack(alignment: .leading, spacing: 4) {
                TeamFieldLabel(text: NBLocalization.text("Address (https)"))
                TextField(TeamChannelLook.addressPrompt, text: $model.addressDraft)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.URL)
                    .submitLabel(.done)
                    .onSubmit { model.createWebhook() }
                    .disabled(busy)
                    .accessibilityIdentifier("team-webhook-address")
                TeamErrorText(text: model.error("webhook:address"))
            }
            TeamDetailLine(text: NBLocalization.text("NewsBlur posts JSON for each story to it, signed so your server can check it came from NewsBlur. It never follows a redirect."))
            TeamErrorText(text: model.error("webhook"))
            HStack(spacing: 8) {
                TeamButton(title: busy ? NBLocalization.text("Creating...") : NBLocalization.text("Create"), style: .primary, disabled: busy) {
                    model.createWebhook()
                }
                TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: busy) { model.closeSheet() }
            }
            if !model.slackOffered {
                providerChoicesSection(disabled: busy)
            }
        }
    }

    // MARK: A signing secret

    private func secretView(_ secret: TeamChannelSecret) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            title(String(format: secret.rolled ? NBLocalization.text("%@ has a new signing secret") : NBLocalization.text("%@ is ready"), secret.name))
            Text(verbatim: secret.rolled ?
                    NBLocalization.text("Your new signing secret. Copy it now: NewsBlur won't show it again. The old secret stopped working.") :
                    NBLocalization.text("Your signing secret. Copy it now: NewsBlur won't show it again."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            TeamFlowLayout(spacing: 8) {
                Text(verbatim: secret.secret)
                    .font(.system(.callout, design: .monospaced))
                    .foregroundColor(TeamSheetLook.text)
                    .textSelection(.enabled)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
                    .accessibilityLabel(Text(NBLocalization.text("Signing secret")))
                    .accessibilityValue(Text(verbatim: secret.secret))
                TeamButton(title: NBLocalization.text("Copy"), style: .secondary) { model.copySecret(secret) }
            }
            TeamDetailLine(text: NBLocalization.text("Your server checks the webhook-signature header of each post with it, as any Standard Webhooks library does."))
            if !secret.rolled, let channel = model.list?.channel(secret.channelId) {
                folderPicker(channel)
                    .padding(.top, 6)
            }
            TeamButton(title: NBLocalization.text("Done"), style: .primary) { model.closeSheet() }
        }
    }

    // MARK: Which folders post here

    @ViewBuilder private func folderPicker(_ channel: TeamChannel) -> some View {
        if let rules = model.rules, let folders = model.folders {
            TeamChannelFolderPicker(model: model, rules: rules, folders: folders, channel: channel, team: team)
        }
    }
}

/// "Which folders post to Newsroom wall?" (reader_team.js make_channel_folders): a chip for each team folder, each
/// saving at once; a folder whose own rule is Off can't be chosen, and a refusal shows under its chip.
struct TeamChannelFolderPicker: View {
    @ObservedObject var model: TeamChannelsModel
    @ObservedObject var rules: TeamRuleEditorModel
    @ObservedObject var folders: TeamFoldersModel
    @ObservedObject var notify: TeamNotifyModel
    let channel: TeamChannel
    let team: TeamDialogTeam

    init(model: TeamChannelsModel, rules: TeamRuleEditorModel, folders: TeamFoldersModel, channel: TeamChannel, team: TeamDialogTeam) {
        self.model = model
        self.rules = rules
        self.folders = folders
        self.notify = model.notify
        self.channel = channel
        self.team = team
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: String(format: NBLocalization.text("Which folders post to %@?"), channel.name))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            if folders.listing == nil {
                ProgressView().frame(maxWidth: .infinity)
            } else {
                TeamFlowLayout(spacing: 8) {
                    ForEach(model.folderChips(channel.channelId, top: team.name)) { chip in
                        let refusal = rules.refusal(chip.place, row: TeamChannelsModel.folderRow(channel.channelId))
                        // TeamChannelsView.swift: a chip with a line under it takes a set width, so the line wraps
                        // under the chip and the next chips flow after it.
                        VStack(alignment: .leading, spacing: 2) {
                            TeamPersonChip(name: chip.title, on: chip.on, note: nil,
                                           disabled: chip.offRule || rules.busy.contains(chip.place.key)) {
                                model.toggleFolder(chip, channelId: channel.channelId)
                            }
                            .opacity(chip.offRule ? 0.5 : 1)
                            if chip.offRule {
                                TeamDetailLine(text: NBLocalization.text("Team notifications are off for this folder, so it posts nowhere."))
                            }
                            TeamErrorText(text: refusal)
                        }
                        .frame(width: chip.offRule || refusal != nil ? 240 : nil, alignment: .leading)
                        .accessibilityIdentifier("team-channel-folder-\(chip.folderId)")
                    }
                }
            }
            TeamDetailLine(text: NBLocalization.text("Each choice saves at once. A folder with no team notifications gets a rule that only posts here: every new story, sent to no teammate."))
        }
        .accessibilityIdentifier("team-channel-folders")
    }
}

/// "Pick a channel in Harbor Dispatch Slack" (reader_team.js make_picker_sheet): a search filtering what Slack listed,
/// public channels and the private ones Slack lists with a lock, the line about inviting the bot, Refresh the list, and
/// a note when Slack had more than were read. A channel the team has is marked Added and can't be picked.
struct TeamSlackPickerView: View {
    @ObservedObject var model: TeamChannelsModel
    let workspace: TeamChannelWorkspace

    var body: some View {
        let picker = model.picker
        let rows = model.pickerRows
        let busy = model.busy.contains("slack_pick")
        VStack(alignment: .leading, spacing: 10) {
            Text(verbatim: String(format: NBLocalization.text("Pick a channel in %@ Slack"), workspace.name))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            TextField(NBLocalization.text("Search channels"), text: $model.pickerQuery)
                .teamField()
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled(true)
                .accessibilityIdentifier("team-slack-search")
            if picker?.more == true {
                TeamDetailLine(text: NBLocalization.text("Slack has more channels than NewsBlur reads at once, so some aren't listed. Search the list by name."))
            }
            if let picker, picker.loading && picker.channels.isEmpty {
                HStack(spacing: 6) {
                    ProgressView().controlSize(.mini)
                    TeamDetailLine(text: NBLocalization.text("Reading the list..."))
                }
            } else if let error = picker?.error {
                TeamErrorText(text: error)
            } else if rows.isEmpty {
                TeamDetailLine(text: model.pickerQuery.trimmingCharacters(in: .whitespaces).isEmpty ?
                               NBLocalization.text("Slack lists no channel NewsBlur can post to yet.") : NBLocalization.text("No channel matches that."))
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(rows) { row in
                        Button { model.pick(row) } label: { rowLabel(row) }
                            .buttonStyle(.plain)
                            .disabled(row.picked || busy)
                            .accessibilityIdentifier("team-slack-channel-\(row.slackChannelId)")
                        if row.id != rows.last?.id { TeamRowDivider() }
                    }
                }
                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
            }
            TeamErrorText(text: model.error("slack_pick"))
            TeamDetailLine(text: NBLocalization.text("Private channels show here once someone invites @NewsBlur to them in Slack: open the channel and type /invite @NewsBlur. Then press Refresh the list."))
            HStack(spacing: 8) {
                TeamButton(title: NBLocalization.text("Refresh the list"), style: .secondary, disabled: picker?.loading == true) {
                    model.loadPicker(workspace.workspaceId, refresh: true)
                }
                TeamButton(title: NBLocalization.text("Done"), style: .plain) { model.closeSheet() }
            }
        }
        .accessibilityIdentifier("team-slack-picker")
    }

    private func rowLabel(_ row: TeamSlackPickerRow) -> some View {
        HStack(spacing: 8) {
            Image(systemName: row.isPrivate ? "lock.fill" : "number")
                .font(.system(size: 13, weight: .semibold))
                .foregroundColor(TeamSheetLook.detail)
                .frame(width: 18)
                .accessibilityLabel(Text(row.isPrivate ? NBLocalization.text("Private") : NBLocalization.text("Slack")))
            Text(verbatim: row.name.hasPrefix("#") ? String(row.name.dropFirst()) : row.name)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(row.picked ? TeamSheetLook.detail : TeamSheetLook.text)
            if let members = row.members {
                Text(verbatim: TeamReadStatus.plural(NBLocalization.text("%@ members"), [NSNumber(value: members)]))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            }
            Spacer(minLength: 4)
            if row.picked {
                Text(verbatim: NBLocalization.text("Added"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            } else {
                Image(systemName: "plus.circle").foregroundColor(TeamSheetLook.accent)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 10)
        .contentShape(Rectangle())
    }
}

/// How a story's post looks in Slack (reader_team.js make_preview_sheet, make_slack_post), drawn in the app from
/// example words: the channel, NewsBlur's name, the title and the start of the text beside a picture, the site and the
/// folder, why it is in Focus for a Focus rule, and the button.
struct TeamSlackPostPreview: View {
    let post: TeamSlackPost
    let channel: TeamChannel

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: NBLocalization.text("How a post looks in Slack"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 4) {
                    Image(systemName: channel.isPrivate ? "lock.fill" : "number").font(.system(size: 12, weight: .semibold))
                    Text(verbatim: channel.name.hasPrefix("#") ? String(channel.name.dropFirst()) : channel.name)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                }
                .foregroundColor(TeamSheetLook.detail)
                HStack(alignment: .top, spacing: 8) {
                    Image(uiImage: UIImage(named: "logo_512.png") ?? UIImage(systemName: "sun.max.fill")!)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 30, height: 30)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 6) {
                        Text(verbatim: "NewsBlur")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(verbatim: post.title)
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                    .foregroundColor(TeamSheetLook.accent)
                                Text(verbatim: post.excerpt)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer(minLength: 0)
                            RoundedRectangle(cornerRadius: 6)
                                .fill(TeamSheetLook.separator)
                                .frame(width: 56, height: 56)
                                .overlay(Image(systemName: "photo").foregroundColor(TeamSheetLook.detail))
                                .accessibilityHidden(true)
                        }
                        Text(verbatim: post.context.joined(separator: " · "))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        if let focus = post.focus {
                            Text(verbatim: focus)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.text)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Text(verbatim: post.button)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                            .foregroundColor(TeamSheetLook.text)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .overlay(RoundedRectangle(cornerRadius: 5).stroke(TeamSheetLook.separator, lineWidth: 1))
                    }
                }
            }
            .padding(12)
            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
            .accessibilityElement(children: .combine)
            .accessibilityLabel(Text(NBLocalization.text("How a post looks in Slack")))
            if post.focus != nil {
                TeamDetailLine(text: NBLocalization.text("A story in Focus says why the team's training put it there: a liked title phrase, author, tag or site."))
            }
            TeamDetailLine(text: NBLocalization.text("One post for each story when its rule sends them as they come, otherwise one summary post a window. The title opens the story on its site, and the button opens it in NewsBlur."))
        }
        .accessibilityIdentifier("team-slack-preview")
    }
}

/// A channel's kind glyph across all 8 channel types (Slack, webhook, Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list).
struct TeamChannelGlyph: View {
    let kind: String

    var body: some View {
        Image(systemName: TeamAlertRules.channelKindSymbol(kind))
            .font(.system(size: 15, weight: .semibold))
            .foregroundColor(TeamSheetLook.accent)
            .frame(width: 22, height: 22)
            .accessibilityLabel(Text(verbatim: TeamAlertRules.channelKindLabel(kind)))
    }
}

enum TeamChannelLook {
    static let small = TeamSheetLook.font("WhitneySSm-Book", 13, .caption)
    static let smallBold = TeamSheetLook.font("WhitneySSm-Medium", 13, .caption)
    /// What an empty address field shows, the same in every language.
    static let addressPrompt: String = "https://"

    static func plain(_ text: String, font: Font = small) -> AttributedString {
        var plain = AttributedString(text)
        plain.font = font
        return plain
    }
}
