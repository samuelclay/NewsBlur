//
//  TeamChannelsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamChannelsView.swift: the Channels group of the team dialog's Notifications tab (reader_team.js
/// make_channels_group), between the rules and the limits and the same for everyone holding a seat, read only: the
/// notice while a channel is paused, a line for each Slack workspace, a row for each channel with its state in words
/// and colour, the places posting there and who added it, and a way to the web, where channels are connected and
/// managed. What each part says is TeamChannels.swift's. Rows stack one under another at every width, so an iPad's and
/// the Mac's wider sheet only gives each line more room. Each row keeps its channel, so actions can join it later.
struct TeamChannelsGroup: View {
    let list: TeamChannelList
    let team: TeamDialogTeam
    let fmt: TeamNotifyFormats

    private var memberIds: [Int] { team.members.map(\.userId) }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Channels")) {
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
                    TeamChannelRow(channel: channel, workspace: list.workspace(of: channel), team: team, memberIds: memberIds, fmt: fmt)
                    TeamRowDivider()
                }
            }
            foot
        }
        .accessibilityIdentifier("team-channels")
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
            }
            Spacer(minLength: 0)
        }
        .padding(14)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("team-channels-workspace-\(workspace.workspaceId)")
    }

    /// Channels are connected and managed on the web: one line, and the button opening the team's Notifications tab
    /// there in the system's browser, on the site the app is signed in to.
    private var foot: some View {
        let address = TeamChannelRules.webAddress(host: NewsBlurAppDelegate.shared?.url)
        return VStack(alignment: .leading, spacing: 8) {
            if !list.canChange {
                TeamDetailLine(text: NBLocalization.text("The team's plan has ended, so channels can only be removed until it is renewed."))
            }
            TeamDetailLine(text: NBLocalization.text("Channels are connected, tested and removed on the web, where anyone on the team can manage them."))
            if let address {
                TeamButton(title: NBLocalization.text("Manage channels on the web"), style: .plain) { UIApplication.shared.open(address) }
                    .accessibilityIdentifier("team-channels-web")
            }
        }
        .padding(14)
    }
}

/// One channel's row: its kind, its name (a lock on a private Slack channel, and its workspace), its state in words and
/// colour, the places posting there and who added it. Never its address.
struct TeamChannelRow: View {
    let channel: TeamChannel
    let workspace: TeamChannelWorkspace?
    let team: TeamDialogTeam
    let memberIds: [Int]
    let fmt: TeamNotifyFormats

    var body: some View {
        let state = TeamChannelRules.state(channel, workspace: workspace, fmt: fmt)
        let added = TeamChannelRules.addedSentence(channel.connectedBy, channel.connectedDate, memberIds: memberIds, fmt: fmt)
        let places = TeamChannelLook.plain(TeamChannelRules.placesSentence(channel, top: team.name), font: TeamChannelLook.small)
        HStack(alignment: .top, spacing: 10) {
            TeamChannelGlyph(kind: channel.kind)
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
            Spacer(minLength: 0)
        }
        .padding(14)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("team-channel-\(channel.channelId)")
    }
}

/// A channel's kind: a link for a webhook, the hash of a Slack channel.
struct TeamChannelGlyph: View {
    let kind: String

    var body: some View {
        Image(systemName: kind == "slack" ? "number" : "link")
            .font(.system(size: 15, weight: .semibold))
            .foregroundColor(TeamSheetLook.accent)
            .frame(width: 22, height: 22)
            .accessibilityLabel(Text(kind == "slack" ? NBLocalization.text("Slack") : NBLocalization.text("Webhook")))
    }
}

enum TeamChannelLook {
    static let small = TeamSheetLook.font("WhitneySSm-Book", 13, .caption)
    static let smallBold = TeamSheetLook.font("WhitneySSm-Medium", 13, .caption)

    static func plain(_ text: String, font: Font = small) -> AttributedString {
        var plain = AttributedString(text)
        plain.font = font
        return plain
    }
}
