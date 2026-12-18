//
//  TeamIntegrationsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamIntegrationsView.swift: Theme-aware SwiftUI views for Step 25 ("Integrations", Section 19) on iOS
/// and macOS Catalyst:
/// - Team API Keys (with one-time raw key banner & secret hygiene) + MCP Server & CLI Config card
/// - 8-Provider Outbound Story Connectors (Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce,
///   HubSpot) with dynamic config/secret editor, Test, Edit, Delete, and reusable `TeamStoryPushSheet`
/// - Zapier / IFTTT / n8n Automation REST Hooks & Polling Trigger card
/// - Microsoft Teams Power Automate Workflows Adaptive Card channels & downloadable App Manifest v1.17
/// - Live On-Duty `.ics` / `webcal://` Schedule Calendar Feed with per-folder links & token rotation
///
/// Flat-team principle: every active teammate (Owner and Member) sees and manages Integrations and can
/// push visible team stories to configured connectors. All surfaces support Light, Sepia (Warm), Dark
/// (Medium), and Black (Dark) NewsBlur themes via `TeamSheetLook` and `ThemeManager`.

// MARK: - Theme-Aware Status Colors & Badges

private enum TeamIntegrationsColors {
    static var positive: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x2B7A4B, sepiaRGB: 0x286A42, mediumRGB: 0x6AD196, darkRGB: 0x6AD196))
    }

    static var warning: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xB87A14, sepiaRGB: 0x9F6912, mediumRGB: 0xF0BA5A, darkRGB: 0xF0BA5A))
    }

    static var neutral: Color {
        TeamSheetLook.detail
    }

    static func categoryColor(_ category: String) -> Color {
        switch category.lowercased() {
        case "ticketing": return TeamSheetLook.accent
        case "knowledge": return positive
        case "crm": return warning
        default: return neutral
        }
    }
}

private struct TeamIntegrationsBadge: View {
    let text: String
    let color: Color
    var symbol: String? = nil

    var body: some View {
        HStack(spacing: 4) {
            if let symbol {
                Image(systemName: symbol)
                    .font(.system(size: 10, weight: .semibold))
                    .accessibilityHidden(true)
            }
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
        }
        .foregroundColor(color)
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(Capsule().fill(color.opacity(0.14)))
    }
}

private struct TeamCodeBlock: View {
    let text: String
    var maxLines: Int? = nil

    var body: some View {
        Text(verbatim: text)
            .font(.system(size: 12, design: .monospaced))
            .foregroundColor(TeamSheetLook.text)
            .textSelection(.enabled)
            .lineLimit(maxLines)
            .environment(\.layoutDirection, .leftToRight)
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

// MARK: - Section Navigation & Entry Group (Wired into TeamDialogView.swift)

enum TeamIntegrationsSection: String, CaseIterable, Identifiable, Equatable {
    case all
    case apiKeys
    case connectors
    case hooks
    case msTeams
    case calendar

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return NBLocalization.text("All")
        case .apiKeys: return NBLocalization.text("API & MCP")
        case .connectors: return NBLocalization.text("Connectors")
        case .hooks: return NBLocalization.text("Hooks")
        case .msTeams: return NBLocalization.text("MS Teams")
        case .calendar: return NBLocalization.text("Calendar")
        }
    }
}

/// Inline tab view rendered directly inside TeamDialogView.swift for `case .integrations:` ("Integrations").
struct TeamIntegrationsInlineTab: View {
    @ObservedObject var integrations: TeamIntegrationsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @State private var section: TeamIntegrationsSection = .all
    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            sectionBar
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }
            TeamIntegrationsSectionView(
                model: integrations,
                folders: folders,
                team: team,
                section: section,
                onToast: showToast
            )
        }
        .accessibilityIdentifier("team-integrations-inline-tab")
        .onDisappear {
            integrations.sheetClosed()
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamIntegrationsSection.allCases) { item in
                    let selected = item == section
                    Button { section = item } label: {
                        Text(verbatim: item.title)
                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                    .accessibilityIdentifier("team-integrations-inline-section-\(item.rawValue)")
                }
            }
        }
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

/// Entry group shown inside TeamDialogView.swift (Members tab) leading directly to the Integrations sheet.
struct TeamIntegrationsEntryGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    @State private var presentedSection: TeamIntegrationsSection?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Integrations")) {
            TeamRow(
                title: NBLocalization.text("API keys, MCP/CLI, story connectors, hooks, MS Teams & calendar"),
                text: NBLocalization.text("Create team-owned API keys for AI agents and scripts, push stories to Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, or HubSpot, register Zapier/IFTTT/n8n hooks, connect Microsoft Teams Workflows, and subscribe to your on-duty schedule calendar.")
            ) {
                VStack(alignment: .leading, spacing: 8) {
                    navRow(NBLocalization.text("Team API keys, MCP & CLI"), symbol: "key.horizontal.fill", section: .apiKeys)
                    navRow(NBLocalization.text("Outbound story connectors (8 providers)"), symbol: "paperplane.circle.fill", section: .connectors)
                    navRow(NBLocalization.text("Zapier, IFTTT & n8n hooks"), symbol: "bolt.horizontal.circle.fill", section: .hooks)
                    navRow(NBLocalization.text("Microsoft Teams & App Manifest"), symbol: "bubble.left.and.text.bubble.right.fill", section: .msTeams)
                    navRow(NBLocalization.text("On-duty schedule calendar (.ics)"), symbol: "calendar.badge.clock", section: .calendar)
                }
                TeamButton(title: NBLocalization.text("Open Integrations"), style: .secondary) {
                    presentedSection = .all
                }
                .padding(.top, 4)
                .accessibilityIdentifier("team-integrations-open")
            }
        }
        .accessibilityIdentifier("team-integrations-entry-group")
        .sheet(item: $presentedSection) { section in
            TeamIntegrationsSheetView(
                dialog: dialog,
                integrations: dialog.integrations,
                folders: dialog.folders,
                team: team,
                initialSection: section
            )
        }
    }

    private func navRow(_ title: String, symbol: String, section: TeamIntegrationsSection) -> some View {
        Button {
            presentedSection = section
        } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol)
                    .foregroundColor(TeamSheetLook.accent)
                    .frame(width: 18)
                    .accessibilityHidden(true)
                Text(verbatim: title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                Image(systemName: "chevron.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(TeamSheetLook.detail)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, 4)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("team-integrations-jump-\(section.rawValue)")
    }
}

// MARK: - Main Integrations Modal Sheet

struct TeamIntegrationsSheetView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var integrations: TeamIntegrationsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var section: TeamIntegrationsSection
    @State private var toastMessage: String?

    init(dialog: TeamDialogModel, integrations: TeamIntegrationsModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, initialSection: TeamIntegrationsSection = .all) {
        self.dialog = dialog
        self.integrations = integrations
        self.folders = folders
        self.team = team
        self._section = State(initialValue: initialSection)
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                sectionBar
                Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
                ScrollView {
                    VStack(alignment: .leading, spacing: 20) {
                        if let toastMessage {
                            TeamNotice(kind: .info, title: nil, text: toastMessage)
                        }
                        TeamIntegrationsSectionView(
                            model: integrations,
                            folders: folders,
                            team: team,
                            section: section,
                            onToast: showToast
                        )
                    }
                    .padding(20)
                    .frame(maxWidth: 700, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
                .refreshable {
                    integrations.load(teamId: team.id)
                    folders.loadListing()
                }
            }
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Integrations"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) {
                        integrations.sheetClosed()
                        dismiss()
                    }
                    .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        integrations.load(teamId: team.id)
                        folders.loadListing()
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .foregroundColor(TeamSheetLook.accent)
                    .accessibilityLabel(Text(NBLocalization.text("Refresh")))
                }
            }
        }
        .task(id: team.id) {
            integrations.load(teamId: team.id)
            if folders.listing == nil { folders.loadListing() }
        }
        .onDisappear {
            integrations.sheetClosed()
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamIntegrationsSection.allCases) { item in
                    let selected = item == section
                    Button { section = item } label: {
                        Text(verbatim: item.title)
                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                    .accessibilityIdentifier("team-integrations-section-\(item.rawValue)")
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
        .background(TeamSheetLook.background)
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

// MARK: - Embeddable Integrations Content View

struct TeamIntegrationsSectionView: View {
    @ObservedObject var model: TeamIntegrationsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    var section: TeamIntegrationsSection = .all
    var onToast: (String) -> Void = { _ in }

    @Environment(\.openURL) private var openURL

    // API Keys form state
    @State private var apiKeyName = ""
    @State private var apiKeyScope: TeamAPIKeyScope = .read
    @State private var apiKeyFolderIds: Set<Int> = []
    @State private var revokingKey: TeamAPIKeyItem?

    // Connectors state
    @State private var editingConnectorDraft: TeamConnectorDraft?
    @State private var showingConnectorEditor = false
    @State private var deletingConnector: TeamConnectorItem?

    // Hooks form state
    @State private var hookDraft = TeamAutomationHookDraft()
    @State private var deletingHook: TeamAutomationHookItem?

    // Microsoft Teams form state
    @State private var msTeamsDraft = TeamMSTeamsChannelDraft()
    @State private var removingMSTeamsChannel: TeamMSTeamsChannelItem?

    // Calendar rotation confirm
    @State private var confirmingCalendarRotate = false

    private var canEdit: Bool {
        team.isActive && model.canEdit
    }

    private var serverBaseURL: String? {
        NewsBlurAppDelegate.shared?.url ?? "https://newsblur.com"
    }

    private var teamFolders: [TeamListedFolder] {
        (folders.listing?.folders ?? []).filter { $0.folderId != nil }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if model.loading && !model.loaded {
                TeamGroup(title: NBLocalization.text("Integrations")) {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text(NBLocalization.text("Loading team integrations..."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(14)
                }
            } else if let loadError = model.loadError, !model.loaded {
                TeamGroup(title: NBLocalization.text("Integrations")) {
                    TeamRow(title: NBLocalization.text("Couldn't load integrations")) {
                        TeamErrorText(text: loadError)
                        TeamButton(title: NBLocalization.text("Try again"), style: .secondary) {
                            model.load(teamId: team.id)
                        }
                    }
                }
            } else {
                if !canEdit {
                    TeamNotice(
                        kind: .warning,
                        title: nil,
                        text: NBLocalization.text("This team's plan has ended. Integrations are read-only until the team is active again.")
                    )
                }

                if section == .all || section == .apiKeys {
                    apiKeysCard
                    if let mcp = model.mcpConfig {
                        mcpConfigCard(mcp)
                    }
                }
                if section == .all || section == .connectors {
                    connectorsCard
                }
                if section == .all || section == .hooks {
                    hooksCard
                }
                if section == .all || section == .msTeams {
                    msTeamsCard
                }
                if section == .all || section == .calendar {
                    calendarCard
                }
            }
        }
        .accessibilityIdentifier("team-integrations-section")
        .sheet(isPresented: $showingConnectorEditor) {
            TeamConnectorEditorSheet(
                model: model,
                initialDraft: editingConnectorDraft ?? TeamConnectorDraft()
            ) { saved in
                onToast(
                    String(format: NBLocalization.text("%@ saved."), saved?.name ?? NBLocalization.text("Integration"))
                )
            }
        }
        .alert(
            Text(verbatim: revokingKey.map {
                String(format: NBLocalization.text("Revoke API key “%@”?"), $0.name)
            } ?? ""),
            isPresented: Binding(get: { revokingKey != nil }, set: { if !$0 { revokingKey = nil } }),
            presenting: revokingKey
        ) { key in
            Button(NBLocalization.text("Cancel"), role: .cancel) { revokingKey = nil }
            Button(NBLocalization.text("Revoke"), role: .destructive) {
                model.revokeAPIKey(keyId: key.id) { err in
                    if err == nil { onToast(NBLocalization.text("API key revoked.")) }
                }
                revokingKey = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Any agents, scripts, or automations using this key will stop authenticating immediately."))
        }
        .alert(
            Text(verbatim: deletingConnector.map {
                String(format: NBLocalization.text("Remove %@?"), $0.name)
            } ?? ""),
            isPresented: Binding(get: { deletingConnector != nil }, set: { if !$0 { deletingConnector = nil } }),
            presenting: deletingConnector
        ) { conn in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingConnector = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                model.deleteConnector(connectorId: conn.id) { err in
                    if err == nil { onToast(NBLocalization.text("Integration removed.")) }
                }
                deletingConnector = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the connector and its stored credentials from your team."))
        }
        .alert(
            Text(verbatim: deletingHook.map {
                String(format: NBLocalization.text("Remove hook “%@”?"), $0.name)
            } ?? ""),
            isPresented: Binding(get: { deletingHook != nil }, set: { if !$0 { deletingHook = nil } }),
            presenting: deletingHook
        ) { hook in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingHook = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                model.unsubscribeHook(hookId: hook.id) { err in
                    if err == nil { onToast(NBLocalization.text("Automation hook removed.")) }
                }
                deletingHook = nil
            }
        } message: { _ in
            Text(NBLocalization.text("NewsBlur will stop delivering events to this automation webhook."))
        }
        .alert(
            Text(verbatim: removingMSTeamsChannel.map {
                String(format: NBLocalization.text("Remove Microsoft Teams channel “%@”?"), $0.name)
            } ?? ""),
            isPresented: Binding(get: { removingMSTeamsChannel != nil }, set: { if !$0 { removingMSTeamsChannel = nil } }),
            presenting: removingMSTeamsChannel
        ) { ch in
            Button(NBLocalization.text("Cancel"), role: .cancel) { removingMSTeamsChannel = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                model.removeMSTeamsChannel(channelId: ch.id) { err in
                    if err == nil { onToast(NBLocalization.text("Microsoft Teams channel removed.")) }
                }
                removingMSTeamsChannel = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Notification rules posting to this Microsoft Teams channel will stop delivering there."))
        }
        .alert(
            Text(NBLocalization.text("Rotate calendar link?")),
            isPresented: $confirmingCalendarRotate
        ) {
            Button(NBLocalization.text("Cancel"), role: .cancel) {}
            Button(NBLocalization.text("Rotate link"), role: .destructive) {
                model.rotateCalendarToken { _, err in
                    if err == nil { onToast(NBLocalization.text("Calendar link rotated.")) }
                }
            }
        } message: {
            Text(NBLocalization.text("The previous .ics and webcal:// links will immediately stop working for everyone subscribed. Share the new link with your team."))
        }
    }

    // MARK: Card 1A — Team API Keys

    private var apiKeysCard: some View {
        let atLimit = model.apiKeys.count >= TeamIntegrationsRules.maxAPIKeysPerTeam
        return TeamGroup(title: NBLocalization.text("Team API Keys")) {
            if let rawKey = model.newlyCreatedRawKey {
                VStack(alignment: .leading, spacing: 8) {
                    TeamNotice(
                        kind: .warning,
                        title: String(
                            format: NBLocalization.text("Copy %@ now"),
                            model.newlyCreatedKeyName ?? NBLocalization.text("your new Team API key")
                        ),
                        text: NBLocalization.text("This secret key is shown once and never stored in plaintext. Save it in your password manager or MCP client config before dismissing.")
                    ) {
                        TeamCodeBlock(text: rawKey, maxLines: 3)
                            .accessibilityIdentifier("team-api-key-raw-secret")
                        TeamFlowLayout(spacing: 8) {
                            TeamButton(title: NBLocalization.text("Copy key"), style: .primary) {
                                UIPasteboard.general.string = rawKey
                                onToast(NBLocalization.text("Team API key copied."))
                            }
                            .accessibilityIdentifier("team-api-key-copy-raw")
                            TeamButton(title: NBLocalization.text("I've saved it"), style: .secondary) {
                                model.clearOneTimeRawKey()
                            }
                            .accessibilityIdentifier("team-api-key-dismiss-raw")
                        }
                    }
                }
                .padding(14)
                TeamRowDivider()
            }

            TeamRow(
                title: NBLocalization.text("Team-owned API keys for AI agents & scripts"),
                text: NBLocalization.text("Keys belong to the team — removing or changing teammates never breaks your automations. Scope each key by permission level and optional team folders.")
            ) {
                if canEdit {
                    if atLimit {
                        TeamDetailLine(text: NBLocalization.text("Maximum of 50 active API keys reached. Revoke one to create another."))
                    } else {
                        VStack(alignment: .leading, spacing: 12) {
                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Key name"))
                                TextField(NBLocalization.text("CI Reader Bot, Claude Desktop MCP…"), text: $apiKeyName)
                                    .teamField()
                                    .disabled(model.apiKeySaving)
                                    .accessibilityIdentifier("team-api-key-name")
                            }

                            VStack(alignment: .leading, spacing: 6) {
                                TeamFieldLabel(text: NBLocalization.text("Permission scope"))
                                TeamChoice(
                                    options: TeamAPIKeyScope.allCases.map { ($0.rawValue, $0.displayName) },
                                    selected: apiKeyScope.rawValue,
                                    disabled: model.apiKeySaving
                                ) { picked in
                                    apiKeyScope = TeamAPIKeyScope(rawValue: picked) ?? .read
                                }
                                .accessibilityIdentifier("team-api-key-scope")
                                TeamDetailLine(text: apiKeyScope.summary)
                            }

                            if !teamFolders.isEmpty {
                                VStack(alignment: .leading, spacing: 6) {
                                    TeamFieldLabel(text: NBLocalization.text("Folder scope (optional — leave unselected for all team folders)"))
                                    TeamFlowLayout(spacing: 6) {
                                        ForEach(teamFolders) { folder in
                                            if let fid = folder.folderId {
                                                let selected = apiKeyFolderIds.contains(fid)
                                                Button {
                                                    if selected {
                                                        apiKeyFolderIds.remove(fid)
                                                    } else {
                                                        apiKeyFolderIds.insert(fid)
                                                    }
                                                } label: {
                                                    Text(verbatim: folder.title)
                                                        .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .caption))
                                                        .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                                        .padding(.horizontal, 10)
                                                        .padding(.vertical, 5)
                                                        .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                                }
                                                .buttonStyle(.plain)
                                                .disabled(model.apiKeySaving)
                                                .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                                            }
                                        }
                                    }
                                }
                            }

                            TeamButton(
                                title: model.apiKeySaving ? NBLocalization.text("Creating...") : NBLocalization.text("Create API key"),
                                style: .primary,
                                disabled: model.apiKeySaving
                            ) {
                                model.createAPIKey(
                                    name: apiKeyName,
                                    scopes: [apiKeyScope.rawValue],
                                    folderIds: Array(apiKeyFolderIds).sorted()
                                ) { _, _, err in
                                    if err == nil {
                                        apiKeyName = ""
                                        apiKeyScope = .read
                                        apiKeyFolderIds = []
                                        onToast(NBLocalization.text("Team API key created. Copy it above."))
                                    }
                                }
                            }
                            .accessibilityIdentifier("team-api-key-create")
                        }
                    }
                }
                TeamErrorText(text: model.apiKeyError)
            }

            if model.apiKeys.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No active Team API keys yet."))
                    .padding(14)
            } else {
                ForEach(model.apiKeys) { key in
                    TeamRowDivider()
                    apiKeyRow(key)
                }
            }
        }
        .accessibilityIdentifier("team-integrations-api-keys-card")
    }

    private func apiKeyRow(_ key: TeamAPIKeyItem) -> some View {
        let busy = model.apiKeyBusyIds.contains(key.id)
        var metaParts: [String] = [
            key.requestCount == 1
                ? NBLocalization.text("1 request")
                : String(format: NBLocalization.text("%d requests"), key.requestCount)
        ]
        if let lastUsed = TeamIntegrationsRules.formatUnixMoment(key.lastUsedAt) {
            metaParts.append(String(format: NBLocalization.text("Last used %@"), lastUsed))
        }
        if let creator = key.createdBy {
            metaParts.append(String(format: NBLocalization.text("Created by %@"), creator))
        }
        let metaLine = metaParts.joined(separator: " · ")

        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: key.name)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    Text(verbatim: "\(key.keyPrefix)…")
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundColor(TeamSheetLook.detail)
                }
                Spacer(minLength: 8)
                if canEdit {
                    TeamButton(
                        title: busy ? NBLocalization.text("Revoking...") : NBLocalization.text("Revoke"),
                        style: .destructive,
                        disabled: busy
                    ) {
                        revokingKey = key
                    }
                    .accessibilityIdentifier("team-api-key-revoke-\(key.id)")
                }
            }

            TeamFlowLayout(spacing: 6) {
                ForEach(key.scopes, id: \.self) { scope in
                    TeamIntegrationsBadge(
                        text: TeamAPIKeyScope(rawValue: scope)?.displayName ?? scope,
                        color: scope == "write" ? TeamIntegrationsColors.warning : TeamSheetLook.accent
                    )
                }
                if key.folders.isEmpty {
                    TeamIntegrationsBadge(
                        text: NBLocalization.text("All team folders"),
                        color: TeamIntegrationsColors.neutral
                    )
                } else {
                    ForEach(key.folders) { folder in
                        TeamIntegrationsBadge(
                            text: folder.title,
                            color: TeamIntegrationsColors.positive,
                            symbol: "folder.fill"
                        )
                    }
                }
            }

            TeamDetailLine(text: metaLine)
        }
        .padding(14)
    }

    // MARK: Card 1B — MCP Server & CLI Config

    private func mcpConfigCard(_ mcp: TeamMCPConfig) -> some View {
        TeamGroup(title: NBLocalization.text("MCP Server & CLI")) {
            TeamRow(
                title: NBLocalization.text("Connect Claude, Codex, Cursor, or terminal scripts"),
                text: NBLocalization.text("Replace YOUR_TEAM_API_KEY with a Team API key created above.")
            ) {
                VStack(alignment: .leading, spacing: 10) {
                    if !mcp.mcpUrl.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("MCP server URL"))
                            TeamCodeBlock(text: mcp.mcpUrl, maxLines: 2)
                            TeamButton(title: NBLocalization.text("Copy MCP URL"), style: .secondary) {
                                UIPasteboard.general.string = mcp.mcpUrl
                                onToast(NBLocalization.text("MCP URL copied."))
                            }
                        }
                    }

                    if !mcp.mcpJson.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("MCP client JSON"))
                            TeamCodeBlock(text: mcp.mcpJson)
                            TeamButton(title: NBLocalization.text("Copy MCP JSON"), style: .secondary) {
                                UIPasteboard.general.string = mcp.mcpJson
                                onToast(NBLocalization.text("MCP JSON snippet copied."))
                            }
                            .accessibilityIdentifier("team-mcp-copy-json")
                        }
                    }

                    if !mcp.cliExample.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("CLI / REST example"))
                            TeamCodeBlock(text: mcp.cliExample)
                            TeamButton(title: NBLocalization.text("Copy CLI command"), style: .secondary) {
                                UIPasteboard.general.string = mcp.cliExample
                                onToast(NBLocalization.text("CLI command copied."))
                            }
                            .accessibilityIdentifier("team-mcp-copy-cli")
                        }
                    }
                }
            }
        }
        .accessibilityIdentifier("team-integrations-mcp-card")
    }

    // MARK: Card 2 — Outbound Story Connectors (8 Providers)

    private var connectorsCard: some View {
        let atLimit = model.connectors.count >= TeamIntegrationsRules.maxConnectorsPerTeam
        return TeamGroup(title: NBLocalization.text("Outbound Story Connectors")) {
            TeamRow(
                title: NBLocalization.text("Push stories to ticketing, knowledge & CRM tools"),
                text: NBLocalization.text("Configure Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, or HubSpot. Any teammate can send visible team stories with one tap. Credentials are encrypted and never shown again.")
            ) {
                if canEdit {
                    if atLimit {
                        TeamDetailLine(text: NBLocalization.text("Maximum of 40 connectors reached. Remove one to add another."))
                    } else {
                        TeamButton(title: NBLocalization.text("Add connector"), style: .primary) {
                            editingConnectorDraft = TeamConnectorDraft(
                                provider: model.connectorProviders.first?.provider ?? "jira"
                            )
                            showingConnectorEditor = true
                        }
                        .accessibilityIdentifier("team-connector-add-open")
                    }
                }
                TeamErrorText(text: model.connectorError)
            }

            if model.connectors.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No outbound connectors configured yet."))
                    .padding(14)
            } else {
                ForEach(model.connectors) { conn in
                    TeamRowDivider()
                    connectorRow(conn)
                }
            }
        }
        .accessibilityIdentifier("team-integrations-connectors-card")
    }

    private func connectorRow(_ conn: TeamConnectorItem) -> some View {
        let busy = model.connectorBusyIds.contains(conn.id)
        let testing = model.connectorTestingIds.contains(conn.id)
        let testResult = model.lastConnectorTest[conn.id]

        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(verbatim: conn.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                TeamIntegrationsBadge(
                    text: conn.enabled ? NBLocalization.text("Enabled") : NBLocalization.text("Paused"),
                    color: conn.enabled ? TeamIntegrationsColors.positive : TeamIntegrationsColors.neutral
                )
            }

            TeamFlowLayout(spacing: 6) {
                TeamIntegrationsBadge(
                    text: conn.providerLabel,
                    color: TeamIntegrationsColors.categoryColor(conn.category)
                )
                TeamIntegrationsBadge(
                    text: TeamIntegrationsRules.categoryLabel(conn.category),
                    color: TeamIntegrationsColors.neutral
                )
                if !conn.credentialHint.isEmpty {
                    TeamIntegrationsBadge(
                        text: conn.credentialHint,
                        color: TeamIntegrationsColors.neutral,
                        symbol: "lock.fill"
                    )
                }
                if !conn.lastStatus.isEmpty {
                    let isOK = conn.lastStatus.lowercased() == "ok"
                    TeamIntegrationsBadge(
                        text: isOK ? NBLocalization.text("Last push OK") : NBLocalization.text("Last push failed"),
                        color: isOK ? TeamIntegrationsColors.positive : TeamSheetLook.refusal
                    )
                }
            }

            VStack(alignment: .leading, spacing: 2) {
                let pushesText = conn.pushCount == 1
                    ? NBLocalization.text("1 story pushed")
                    : String(format: NBLocalization.text("%d stories pushed"), conn.pushCount)
                if let lastPush = TeamIntegrationsRules.formatUnixMoment(conn.lastPushedAt) {
                    TeamDetailLine(text: "\(pushesText) · \(String(format: NBLocalization.text("Last activity %@"), lastPush))")
                } else {
                    TeamDetailLine(text: pushesText)
                }
                if !conn.lastError.isEmpty {
                    TeamErrorText(text: conn.lastError)
                }
            }

            if let testResult {
                TeamNotice(
                    kind: testResult.ok ? .info : .error,
                    title: testResult.ok
                        ? NBLocalization.text("Connection test succeeded")
                        : NBLocalization.text("Connection test failed"),
                    text: testResult.ok
                        ? (testResult.externalId.isEmpty
                           ? NBLocalization.text("Destination accepted the test item.")
                           : String(format: NBLocalization.text("Created test item %@."), testResult.externalId))
                        : (testResult.error.isEmpty ? NBLocalization.text("Destination rejected the test item.") : testResult.error)
                )
            }

            if canEdit {
                TeamFlowLayout(spacing: 8) {
                    TeamButton(
                        title: testing ? NBLocalization.text("Testing...") : NBLocalization.text("Test"),
                        style: .secondary,
                        disabled: testing || busy
                    ) {
                        model.testConnector(connectorId: conn.id) { result, err in
                            if let result, result.ok {
                                onToast(String(format: NBLocalization.text("%@ test succeeded."), conn.name))
                            } else if let err {
                                onToast(err)
                            }
                        }
                    }
                    .accessibilityIdentifier("team-connector-test-\(conn.id)")

                    TeamButton(
                        title: NBLocalization.text("Edit"),
                        style: .secondary,
                        disabled: busy
                    ) {
                        editingConnectorDraft = TeamConnectorDraft(connector: conn)
                        showingConnectorEditor = true
                    }
                    .accessibilityIdentifier("team-connector-edit-\(conn.id)")

                    TeamButton(
                        title: busy ? NBLocalization.text("Removing...") : NBLocalization.text("Delete"),
                        style: .destructive,
                        disabled: busy
                    ) {
                        deletingConnector = conn
                    }
                    .accessibilityIdentifier("team-connector-delete-\(conn.id)")
                }
            }
        }
        .padding(14)
    }

    // MARK: Card 3 — Zapier / IFTTT / n8n Automation Hooks & Polling Trigger

    private var hooksCard: some View {
        let atLimit = model.automationHooks.count >= TeamIntegrationsRules.maxHooksPerTeam
        let selectedEventLabel = TeamIntegrationsRules.hookEventLabel(hookDraft.event, in: model.hookEvents)
        let selectedFolderLabel = hookDraft.folderId.flatMap { fid in
            teamFolders.first { $0.folderId == fid }?.title
        } ?? NBLocalization.text("All team folders")

        return TeamGroup(title: NBLocalization.text("Zapier, IFTTT & n8n Hooks")) {
            if let triggerUrl = model.mcpConfig?.triggerStoriesUrl, !triggerUrl.isEmpty {
                TeamRow(
                    title: NBLocalization.text("Polling trigger URL"),
                    text: NBLocalization.text("Use this endpoint in Zapier, IFTTT, or n8n with Authorization: Bearer <Team API key> to poll recent stories from scoped folders.")
                ) {
                    TeamCodeBlock(text: triggerUrl, maxLines: 2)
                    TeamButton(title: NBLocalization.text("Copy trigger URL"), style: .secondary) {
                        UIPasteboard.general.string = triggerUrl
                        onToast(NBLocalization.text("Trigger URL copied."))
                    }
                    .accessibilityIdentifier("team-hooks-copy-trigger")
                }
                TeamRowDivider()
            }

            TeamRow(
                title: NBLocalization.text("REST Hook subscriptions"),
                text: NBLocalization.text("Automatically POST JSON events to Zapier, IFTTT, n8n, or your own automation endpoint when team stories arrive or get triaged.")
            ) {
                if canEdit {
                    if atLimit {
                        TeamDetailLine(text: NBLocalization.text("Maximum of 50 automation hooks reached. Remove one first."))
                    } else {
                        VStack(alignment: .leading, spacing: 12) {
                            VStack(alignment: .leading, spacing: 6) {
                                TeamFieldLabel(text: NBLocalization.text("Platform"))
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(model.hookPlatforms) { plat in
                                        let selected = hookDraft.platform == plat.value
                                        Button {
                                            hookDraft.platform = plat.value
                                        } label: {
                                            Text(verbatim: plat.label)
                                                .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                                .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                                .padding(.horizontal, 12)
                                                .padding(.vertical, 6)
                                                .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                                .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                        }
                                        .buttonStyle(.plain)
                                        .disabled(model.hookSaving)
                                        .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                                    }
                                }
                            }

                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Trigger event"))
                                Menu {
                                    ForEach(model.hookEvents) { evt in
                                        Button {
                                            hookDraft.event = evt.value
                                        } label: {
                                            if evt.value == hookDraft.event {
                                                Label(evt.label, systemImage: "checkmark")
                                            } else {
                                                Text(verbatim: evt.label)
                                            }
                                        }
                                    }
                                } label: {
                                    TeamMenuLabel(text: selectedEventLabel)
                                }
                                .accessibilityIdentifier("team-hook-event-picker")
                            }

                            if !teamFolders.isEmpty {
                                VStack(alignment: .leading, spacing: 4) {
                                    TeamFieldLabel(text: NBLocalization.text("Folder filter (optional)"))
                                    Menu {
                                        Button {
                                            hookDraft.folderId = nil
                                        } label: {
                                            if hookDraft.folderId == nil {
                                                Label(NBLocalization.text("All team folders"), systemImage: "checkmark")
                                            } else {
                                                Text(NBLocalization.text("All team folders"))
                                            }
                                        }
                                        ForEach(teamFolders) { folder in
                                            if let fid = folder.folderId {
                                                Button {
                                                    hookDraft.folderId = fid
                                                } label: {
                                                    if hookDraft.folderId == fid {
                                                        Label(folder.title, systemImage: "checkmark")
                                                    } else {
                                                        Text(verbatim: folder.title)
                                                    }
                                                }
                                            }
                                        }
                                    } label: {
                                        TeamMenuLabel(text: selectedFolderLabel)
                                    }
                                    .accessibilityIdentifier("team-hook-folder-picker")
                                }
                            }

                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Hook name (optional)"))
                                TextField(NBLocalization.text("Send Breaking News to n8n"), text: $hookDraft.name)
                                    .teamField()
                                    .disabled(model.hookSaving)
                                    .accessibilityIdentifier("team-hook-name")
                            }

                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Webhook target URL (https://)"))
                                TextField(NBLocalization.text("https://hooks.zapier.com/hooks/catch/..."), text: $hookDraft.targetUrl)
                                    .keyboardType(.URL)
                                    .textInputAutocapitalization(.never)
                                    .autocorrectionDisabled()
                                    .teamField()
                                    .disabled(model.hookSaving)
                                    .accessibilityIdentifier("team-hook-url")
                            }

                            TeamButton(
                                title: model.hookSaving ? NBLocalization.text("Adding...") : NBLocalization.text("Add hook"),
                                style: .primary,
                                disabled: model.hookSaving
                            ) {
                                model.subscribeHook(hookDraft) { _, err in
                                    if err == nil {
                                        hookDraft = TeamAutomationHookDraft(platform: hookDraft.platform, event: hookDraft.event)
                                        onToast(NBLocalization.text("Automation hook added."))
                                    }
                                }
                            }
                            .accessibilityIdentifier("team-hook-add")
                        }
                    }
                }
                TeamErrorText(text: model.hookError)
            }

            if model.automationHooks.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No automation hooks registered yet."))
                    .padding(14)
            } else {
                ForEach(model.automationHooks) { hook in
                    TeamRowDivider()
                    hookRow(hook)
                }
            }
        }
        .accessibilityIdentifier("team-integrations-hooks-card")
    }

    private func hookRow(_ hook: TeamAutomationHookItem) -> some View {
        let busy = model.hookBusyIds.contains(hook.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(verbatim: hook.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 8)
                if canEdit {
                    TeamButton(
                        title: busy ? NBLocalization.text("Removing...") : NBLocalization.text("Remove"),
                        style: .plain,
                        disabled: busy
                    ) {
                        deletingHook = hook
                    }
                    .accessibilityIdentifier("team-hook-remove-\(hook.id)")
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamIntegrationsBadge(
                    text: TeamIntegrationsRules.hookPlatformLabel(hook.platform, in: model.hookPlatforms),
                    color: TeamSheetLook.accent
                )
                TeamIntegrationsBadge(
                    text: TeamIntegrationsRules.hookEventLabel(hook.event, in: model.hookEvents),
                    color: TeamIntegrationsColors.positive
                )
                TeamIntegrationsBadge(
                    text: hook.folderTitle,
                    color: TeamIntegrationsColors.neutral
                )
            }

            if !hook.targetHint.isEmpty {
                Text(verbatim: hook.targetHint)
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundColor(TeamSheetLook.detail)
            }

            let countText = hook.triggerCount == 1
                ? NBLocalization.text("1 delivery")
                : String(format: NBLocalization.text("%d deliveries"), hook.triggerCount)
            if let last = TeamIntegrationsRules.formatUnixMoment(hook.lastTriggeredAt) {
                TeamDetailLine(text: "\(countText) · \(String(format: NBLocalization.text("Last triggered %@"), last))")
            } else {
                TeamDetailLine(text: countText)
            }
            if !hook.lastError.isEmpty {
                TeamErrorText(text: hook.lastError)
            }
        }
        .padding(14)
    }

    // MARK: Card 4 — Microsoft Teams Adaptive Cards & App Manifest

    private var msTeamsCard: some View {
        let manifestURL = TeamIntegrationsRules.msTeamsManifestURL(
            info: model.msTeams, teamId: team.id, baseURL: serverBaseURL
        )
        return TeamGroup(title: NBLocalization.text("Microsoft Teams")) {
            TeamRow(
                title: NBLocalization.text("Workflows Adaptive Cards & Teams App Manifest"),
                text: NBLocalization.text("Connect a Microsoft Teams channel using Power Automate Workflows (Adaptive Card v1.4, replacing the retired Office 365 RSS connector), or download your team's sideloadable Microsoft Teams App Manifest v1.17.")
            ) {
                if let manifestURL {
                    TeamFlowLayout(spacing: 8) {
                        TeamButton(title: NBLocalization.text("Download Teams App Manifest"), style: .secondary) {
                            openURL(manifestURL)
                        }
                        .accessibilityIdentifier("team-ms-teams-manifest-download")
                        TeamButton(title: NBLocalization.text("Copy manifest URL"), style: .plain) {
                            UIPasteboard.general.string = manifestURL.absoluteString
                            onToast(NBLocalization.text("Manifest URL copied."))
                        }
                    }
                }

                if canEdit {
                    VStack(alignment: .leading, spacing: 10) {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Channel name"))
                            TextField(NBLocalization.text("Security Alerts Teams"), text: $msTeamsDraft.name)
                                .teamField()
                                .disabled(model.msTeamsSaving)
                                .accessibilityIdentifier("team-ms-teams-name")
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Power Automate Workflows HTTPS URL"))
                            TextField(NBLocalization.text("https://prod-12.westus.logic.azure.com/workflows/..."), text: $msTeamsDraft.address)
                                .keyboardType(.URL)
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled()
                                .teamField()
                                .disabled(model.msTeamsSaving)
                                .accessibilityIdentifier("team-ms-teams-url")
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Teams channel label (optional)"))
                            TextField(NBLocalization.text("#intel-alerts"), text: $msTeamsDraft.channelLabel)
                                .teamField()
                                .disabled(model.msTeamsSaving)
                                .accessibilityIdentifier("team-ms-teams-label")
                        }

                        TeamButton(
                            title: model.msTeamsSaving ? NBLocalization.text("Connecting...") : NBLocalization.text("Connect Teams channel"),
                            style: .primary,
                            disabled: model.msTeamsSaving
                        ) {
                            model.addMSTeamsChannel(msTeamsDraft) { _, err in
                                if err == nil {
                                    msTeamsDraft = TeamMSTeamsChannelDraft()
                                    onToast(NBLocalization.text("Microsoft Teams channel connected."))
                                }
                            }
                        }
                        .accessibilityIdentifier("team-ms-teams-connect")
                    }
                    .padding(.top, 4)
                }
                TeamErrorText(text: model.msTeamsError)
            }

            if model.msTeams.channels.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No Microsoft Teams channels connected yet."))
                    .padding(14)
            } else {
                ForEach(model.msTeams.channels) { ch in
                    TeamRowDivider()
                    msTeamsChannelRow(ch)
                }
            }
        }
        .accessibilityIdentifier("team-integrations-ms-teams-card")
    }

    private func msTeamsChannelRow(_ ch: TeamMSTeamsChannelItem) -> some View {
        let busy = model.msTeamsBusyIds.contains(ch.id)
        let isActive = ch.status.lowercased() == "active"
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: ch.name)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    if !ch.addressHint.isEmpty {
                        Text(verbatim: ch.addressHint)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                }
                Spacer(minLength: 8)
                if canEdit {
                    TeamButton(
                        title: busy ? NBLocalization.text("Removing...") : NBLocalization.text("Remove"),
                        style: .plain,
                        disabled: busy
                    ) {
                        removingMSTeamsChannel = ch
                    }
                    .accessibilityIdentifier("team-ms-teams-remove-\(ch.id)")
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamIntegrationsBadge(
                    text: isActive ? NBLocalization.text("Active") : ch.status.capitalized,
                    color: isActive ? TeamIntegrationsColors.positive : TeamIntegrationsColors.warning
                )
                TeamIntegrationsBadge(
                    text: NBLocalization.text("Adaptive Card v1.4"),
                    color: TeamSheetLook.accent
                )
                if !ch.channelLabel.isEmpty {
                    TeamIntegrationsBadge(text: ch.channelLabel, color: TeamIntegrationsColors.neutral)
                }
            }
        }
        .padding(14)
    }

    // MARK: Card 5 — Live On-Duty Calendar Feed (.ics / webcal://)

    private var calendarCard: some View {
        TeamGroup(title: NBLocalization.text("On-Duty Schedule Calendar")) {
            if let feed = model.calendarFeed {
                let scheduleSummary = feed.scheduleCount == 1
                    ? NBLocalization.text("1 scheduled folder included")
                    : String(format: NBLocalization.text("%d scheduled folders included"), feed.scheduleCount)

                TeamRow(
                    title: NBLocalization.text("Subscribe in Apple Calendar, Google Calendar, or Outlook"),
                    text: NBLocalization.text("Projects timetable shifts, rotation turns, and time-off cover into a live RFC 5545 .ics calendar feed refreshed automatically.")
                ) {
                    TeamIntegrationsBadge(
                        text: scheduleSummary,
                        color: feed.scheduleCount > 0 ? TeamIntegrationsColors.positive : TeamIntegrationsColors.neutral,
                        symbol: "calendar"
                    )

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Live .ics URL"))
                        TeamCodeBlock(text: feed.httpsUrl, maxLines: 2)
                            .accessibilityIdentifier("team-calendar-https-url")
                    }

                    TeamFlowLayout(spacing: 8) {
                        if let webcal = TeamIntegrationsRules.resolveCalendarURL(feed.webcalUrl) {
                            TeamButton(title: NBLocalization.text("Subscribe (webcal)"), style: .primary) {
                                openURL(webcal)
                            }
                            .accessibilityIdentifier("team-calendar-subscribe")
                        }
                        TeamButton(title: NBLocalization.text("Copy HTTPS"), style: .secondary) {
                            UIPasteboard.general.string = feed.httpsUrl
                            onToast(NBLocalization.text("Calendar HTTPS link copied."))
                        }
                        .accessibilityIdentifier("team-calendar-copy-https")
                        TeamButton(title: NBLocalization.text("Copy webcal"), style: .secondary) {
                            UIPasteboard.general.string = feed.webcalUrl
                            onToast(NBLocalization.text("webcal:// link copied."))
                        }
                        .accessibilityIdentifier("team-calendar-copy-webcal")
                        if canEdit {
                            TeamButton(
                                title: model.calendarRotating ? NBLocalization.text("Rotating...") : NBLocalization.text("Rotate link"),
                                style: .destructive,
                                disabled: model.calendarRotating
                            ) {
                                confirmingCalendarRotate = true
                            }
                            .accessibilityIdentifier("team-calendar-rotate")
                        }
                    }

                    TeamErrorText(text: model.calendarError)
                }

                if !feed.folderFeeds.isEmpty {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Per-folder calendar links")) {
                        VStack(alignment: .leading, spacing: 10) {
                            ForEach(feed.folderFeeds) { folderFeed in
                                HStack(alignment: .center, spacing: 8) {
                                    Text(verbatim: folderFeed.title)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                        .foregroundColor(TeamSheetLook.text)
                                    Spacer(minLength: 4)
                                    if let folderWebcal = TeamIntegrationsRules.resolveCalendarURL(folderFeed.webcalUrl) {
                                        TeamButton(title: NBLocalization.text("Subscribe"), style: .secondary) {
                                            openURL(folderWebcal)
                                        }
                                    }
                                    TeamButton(title: NBLocalization.text("Copy"), style: .plain) {
                                        UIPasteboard.general.string = folderFeed.httpsUrl
                                        onToast(String(format: NBLocalization.text("Copied %@ calendar link."), folderFeed.title))
                                    }
                                }
                            }
                        }
                    }
                }
            } else {
                TeamRow(
                    title: NBLocalization.text("Calendar feed unavailable"),
                    text: NBLocalization.text("Reload Integrations to fetch your team's live on-duty .ics calendar link.")
                )
            }
        }
        .accessibilityIdentifier("team-integrations-calendar-card")
    }
}

// MARK: - Dynamic 8-Provider Connector Editor Sheet

struct TeamConnectorEditorSheet: View {
    @ObservedObject var model: TeamIntegrationsModel
    let onSaved: (TeamConnectorItem?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamConnectorDraft
    @State private var validationError: String?

    init(model: TeamIntegrationsModel, initialDraft: TeamConnectorDraft,
         onSaved: @escaping (TeamConnectorItem?) -> Void) {
        self.model = model
        self.onSaved = onSaved
        self._draft = State(initialValue: initialDraft)
    }

    private var isEditing: Bool { draft.connectorId != nil }

    private var currentSpec: TeamConnectorProviderSpec {
        TeamIntegrationsRules.providerSpec(for: draft.provider, in: model.connectorProviders)
            ?? model.connectorProviders.first
            ?? TeamIntegrationsRules.defaultConnectorProviders[0]
    }

    var body: some View {
        NavigationStack {
            ZStack {
                TeamSheetLook.background.ignoresSafeArea()
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        providerGroup
                        configGroup
                        credentialsGroup

                        if let err = validationError ?? model.connectorError {
                            TeamErrorText(text: err)
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 640, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
            }
            .navigationTitle(isEditing ? NBLocalization.text("Edit connector") : NBLocalization.text("Add connector"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Cancel")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button(model.connectorSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                        submit()
                    }
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.accent)
                    .disabled(model.connectorSaving)
                    .accessibilityIdentifier("team-connector-editor-save")
                }
            }
        }
    }

    private var providerGroup: some View {
        TeamGroup(title: NBLocalization.text("Provider & Name")) {
            TeamRow(title: NBLocalization.text("Destination service")) {
                VStack(alignment: .leading, spacing: 12) {
                    TeamFlowLayout(spacing: 6) {
                        ForEach(model.connectorProviders) { spec in
                            let selected = draft.provider == spec.provider
                            Button {
                                if !isEditing {
                                    draft.provider = spec.provider
                                    draft.config = [:]
                                    draft.credentials = [:]
                                    validationError = nil
                                }
                            } label: {
                                Text(verbatim: spec.label)
                                    .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                    .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 6)
                                    .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                    .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                            }
                            .buttonStyle(.plain)
                            .disabled(isEditing || model.connectorSaving)
                            .opacity(isEditing && !selected ? 0.5 : 1)
                            .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                            .accessibilityIdentifier("team-connector-provider-\(spec.provider)")
                        }
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Display name"))
                        TextField(
                            String(format: NBLocalization.text("Engineering %@"), currentSpec.label),
                            text: $draft.name
                        )
                        .teamField()
                        .disabled(model.connectorSaving)
                        .accessibilityIdentifier("team-connector-editor-name")
                    }

                    Toggle(isOn: $draft.enabled) {
                        Text(NBLocalization.text("Enabled for story pushes"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(model.connectorSaving)
                }
            }
        }
    }

    private var configGroup: some View {
        TeamGroup(title: String(format: NBLocalization.text("%@ settings"), currentSpec.label)) {
            TeamRow(title: NBLocalization.text("Configuration")) {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(currentSpec.configFields) { field in
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(
                                text: field.required
                                    ? String(format: NBLocalization.text("%@ (required)"), field.label)
                                    : field.label
                            )
                            if currentSpec.provider == "salesforce" && field.key == "object_type" {
                                TeamChoice(
                                    options: TeamIntegrationsRules.salesforceObjectTypes.map { ($0, $0) },
                                    selected: (draft.config[field.key]?.isEmpty == false) ? draft.config[field.key]! : "Task",
                                    disabled: model.connectorSaving
                                ) { picked in
                                    draft.config[field.key] = picked
                                }
                            } else {
                                TextField(field.placeholder, text: configBinding(for: field.key))
                                    .keyboardType(field.key.contains("url") ? .URL : (field.key == "email" ? .emailAddress : .default))
                                    .textInputAutocapitalization(field.key.contains("url") || field.key == "email" || field.key.contains("id") ? .never : .sentences)
                                    .autocorrectionDisabled()
                                    .teamField()
                                    .disabled(model.connectorSaving)
                                    .accessibilityIdentifier("team-connector-config-\(field.key)")
                            }
                        }
                    }
                }
            }
        }
    }

    private var credentialsGroup: some View {
        TeamGroup(title: NBLocalization.text("Credentials (Encrypted)")) {
            TeamRow(
                title: NBLocalization.text("API keys & tokens"),
                text: isEditing
                    ? NBLocalization.text("Leave fields blank to keep your saved credentials unchanged. Enter new values only to rotate them.")
                    : NBLocalization.text("Credentials are encrypted at rest on the server and never returned in API responses.")
            ) {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(currentSpec.secretFields) { field in
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(
                                text: (!isEditing && field.required)
                                    ? String(format: NBLocalization.text("%@ (required)"), field.label)
                                    : field.label
                            )
                            SecureField(
                                isEditing ? NBLocalization.text("Saved (leave blank to keep)") : field.placeholder,
                                text: credentialBinding(for: field.key)
                            )
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .teamField()
                            .disabled(model.connectorSaving)
                            .accessibilityIdentifier("team-connector-secret-\(field.key)")
                        }
                    }
                }
            }
        }
    }

    private func configBinding(for key: String) -> Binding<String> {
        Binding(
            get: { draft.config[key] ?? "" },
            set: { draft.config[key] = $0 }
        )
    }

    private func credentialBinding(for key: String) -> Binding<String> {
        Binding(
            get: { draft.credentials[key] ?? "" },
            set: { draft.credentials[key] = $0 }
        )
    }

    private func submit() {
        if let err = TeamIntegrationsRules.validateConnector(
            draft, providers: model.connectorProviders, existingCount: model.connectors.count
        ) {
            validationError = err
            return
        }
        validationError = nil
        model.saveConnector(draft) { saved, err in
            if err == nil {
                onSaved(saved)
                dismiss()
            } else {
                validationError = err
            }
        }
    }
}

// MARK: - Reusable Story Push Sheet (Send a Visible Team Story to Any Enabled Connector)

struct TeamStoryPushSheet: View {
    @ObservedObject var model: TeamIntegrationsModel
    let teamId: Int
    let storyHash: String
    let storyTitle: String
    var storyUrl: String? = nil
    var onPushed: ((TeamConnectorPushItem) -> Void)? = nil

    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    @State private var selectedConnectorId: Int?
    @State private var note = ""
    @State private var successMessage: String?

    private var storyPushes: [TeamConnectorPushItem] {
        model.pushes.filter { $0.storyHash == storyHash }
    }

    private var selectedConnector: TeamConnectorItem? {
        let enabled = model.enabledConnectors
        if let selectedConnectorId, let match = enabled.first(where: { $0.id == selectedConnectorId }) {
            return match
        }
        return enabled.first
    }

    var body: some View {
        NavigationStack {
            ZStack {
                TeamSheetLook.background.ignoresSafeArea()
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        storyCard

                        if let successMessage {
                            TeamNotice(kind: .info, title: nil, text: successMessage)
                        }

                        destinationCard

                        if !storyPushes.isEmpty {
                            historyCard
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 640, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
            }
            .navigationTitle(NBLocalization.text("Send to integration"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
            }
        }
        .task(id: "\(teamId):\(storyHash)") {
            if !model.loaded || model.teamId != teamId {
                model.load(teamId: teamId)
            }
            model.loadPushes(storyHash: storyHash)
        }
        .onChange(of: model.connectors) { _, _ in
            if selectedConnectorId == nil {
                selectedConnectorId = model.enabledConnectors.first?.id
            }
        }
        .accessibilityIdentifier("team-story-push-sheet")
    }

    private var storyCard: some View {
        TeamGroup(title: NBLocalization.text("Story")) {
            TeamRow(title: storyTitle.isEmpty ? NBLocalization.text("NewsBlur Story") : storyTitle, text: storyUrl)
        }
    }

    private var destinationCard: some View {
        let enabled = model.enabledConnectors
        return TeamGroup(title: NBLocalization.text("Destination")) {
            if model.loading && !model.loaded {
                HStack(spacing: 10) {
                    ProgressView()
                    Text(NBLocalization.text("Loading connectors..."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail)
                }
                .padding(14)
            } else if enabled.isEmpty {
                TeamRow(
                    title: NBLocalization.text("No enabled connectors yet"),
                    text: NBLocalization.text("Configure Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, or HubSpot in Team → Integrations to push stories directly from your feed.")
                )
            } else {
                TeamRow(title: NBLocalization.text("Choose connector")) {
                    VStack(alignment: .leading, spacing: 12) {
                        TeamFlowLayout(spacing: 6) {
                            ForEach(enabled) { conn in
                                let picked = conn.id == selectedConnector?.id
                                Button {
                                    selectedConnectorId = conn.id
                                } label: {
                                    HStack(spacing: 5) {
                                        Text(verbatim: conn.name)
                                        Text(verbatim: "(\(conn.providerLabel))")
                                            .opacity(0.8)
                                    }
                                    .font(TeamSheetLook.font(picked ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                    .foregroundColor(picked ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 6)
                                    .background(Capsule().fill(picked ? TeamSheetLook.accent : TeamSheetLook.background))
                                    .overlay(Capsule().stroke(picked ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .disabled(model.pushing)
                                .accessibilityAddTraits(picked ? [.isSelected, .isButton] : .isButton)
                                .accessibilityIdentifier("team-story-push-target-\(conn.id)")
                            }
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Note (optional)"))
                            TeamTextEditor(
                                text: $note,
                                placeholder: NBLocalization.text("Add context, priority, or follow-up notes"),
                                height: 72
                            )
                            .disabled(model.pushing)
                            .accessibilityIdentifier("team-story-push-note")
                        }

                        if let target = selectedConnector {
                            TeamButton(
                                title: model.pushing
                                    ? NBLocalization.text("Sending...")
                                    : String(format: NBLocalization.text("Send to %@"), target.name),
                                style: .primary,
                                disabled: model.pushing || !model.canEdit
                            ) {
                                successMessage = nil
                                model.pushStory(connectorId: target.id, storyHash: storyHash, note: note) { push, err in
                                    if let push, err == nil {
                                        note = ""
                                        let ref = push.externalId.isEmpty ? "" : " (\(push.externalId))"
                                        successMessage = String(format: NBLocalization.text("Sent to %1$@%2$@."), target.name, ref)
                                        onPushed?(push)
                                    }
                                }
                            }
                            .accessibilityIdentifier("team-story-push-send")
                        }

                        TeamErrorText(text: model.pushError)
                    }
                }
            }
        }
    }

    private var historyCard: some View {
        TeamGroup(title: NBLocalization.text("Previously sent")) {
            ForEach(Array(storyPushes.enumerated()), id: \.element.id) { index, push in
                if index > 0 { TeamRowDivider() }
                pushHistoryRow(push)
            }
        }
    }

    private func pushHistoryRow(_ push: TeamConnectorPushItem) -> some View {
        var meta: [String] = []
        if let by = push.pushedBy {
            meta.append(String(format: NBLocalization.text("By %@"), by))
        }
        if let at = TeamIntegrationsRules.formatUnixMoment(push.createdAt) {
            meta.append(at)
        }
        let metaLine = meta.joined(separator: " · ")

        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(verbatim: push.connectorName.isEmpty ? TeamIntegrationsRules.providerLabel(for: push.provider) : push.connectorName)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                TeamIntegrationsBadge(
                    text: push.isOK ? NBLocalization.text("Sent") : NBLocalization.text("Failed"),
                    color: push.isOK ? TeamIntegrationsColors.positive : TeamSheetLook.refusal
                )
                Spacer(minLength: 4)
                if !push.externalId.isEmpty {
                    Text(verbatim: push.externalId)
                        .font(.system(size: 12, design: .monospaced))
                        .foregroundColor(TeamSheetLook.detail)
                }
            }

            if !metaLine.isEmpty {
                TeamDetailLine(text: metaLine)
            }
            if !push.error.isEmpty {
                TeamErrorText(text: push.error)
            }
            if let extURL = TeamIntegrationsRules.resolveServerURL(push.externalUrl, baseURL: nil) {
                TeamButton(title: NBLocalization.text("Open item"), style: .secondary) {
                    openURL(extURL)
                }
            }
        }
        .padding(14)
    }
}

/// Presenter helper so story views or menus can present `TeamStoryPushSheet` directly on iOS and macOS Catalyst.
@MainActor @objcMembers final class TeamStoryPushPresenter: NSObject {
    static func present(teamId: Int, storyHash: String, storyTitle: String, storyUrl: String? = nil,
                        from presenter: UIViewController? = nil) {
        guard TeamFeedList.shared.isOnTeam, !storyHash.isEmpty else { return }
        let model = TeamIntegrationsModel(requests: AppTeamRequests())
        let sheet = TeamStoryPushSheet(
            model: model,
            teamId: teamId,
            storyHash: storyHash,
            storyTitle: storyTitle,
            storyUrl: storyUrl
        )
        let host = TeamSheetHost(rootView: sheet)
        TeamDialogPresenter.prepareSheet(host)
        (presenter ?? TeamMarkRead.topPresenter())?.present(host, animated: true)
    }
}
