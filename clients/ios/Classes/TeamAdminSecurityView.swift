//
//  TeamAdminSecurityView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import CoreImage.CIFilterBuiltins
import SwiftUI
import UIKit

/// TeamAdminSecurityView.swift: SwiftUI views for Step 23 ("Admin and security", Section 17) on iOS and macOS Catalyst:
/// Team Groups (with folder sharing & Enterprise IdP/SCIM sync), Client Workspaces, Invite folder/group preselections,
/// Usage Dashboard (all team plans), Google Workspace / Microsoft Entra OIDC sign-in & Built-in TOTP 2FA, and the
/// Enterprise Compliance Suite (Audit CSV export, SIEM streaming, Sign-in history, IP allowlist, Data retention, Full ZIP export).
///
/// Flat-team principle: strictly Owner + Member only (no Manager or extra admin/viewer roles). Enterprise-only cards
/// display a "Premium Team Enterprise" badge when `!enterpriseEligible`. All surfaces respect Light, Sepia (Warm),
/// Dark (Medium), and Black (Dark) NewsBlur themes via `TeamSheetLook` and `ThemeManager`.

// MARK: - Section Navigation, Entry Group & Embedded Admin & Security Tab

enum TeamAdminSecuritySection: String, CaseIterable, Identifiable, Equatable {
    case groups
    case usage
    case auth
    case compliance

    var id: String { rawValue }

    var title: String {
        switch self {
        case .groups: return NBLocalization.text("Groups & Workspaces")
        case .usage: return NBLocalization.text("Usage")
        case .auth: return NBLocalization.text("Sign-in & 2FA")
        case .compliance: return NBLocalization.text("Compliance")
        }
    }

    var symbol: String {
        switch self {
        case .groups: return "person.2.crop.square.stack.fill"
        case .usage: return "chart.bar.xaxis"
        case .auth: return "lock.shield.fill"
        case .compliance: return "checkmark.shield.fill"
        }
    }
}

/// Top-level segments inside the TeamDialogView Admin & Security tab (.security), combining Step 23 tools with
/// Enterprise SAML/OIDC SSO & SCIM (TeamSecurityTab).
enum TeamAdminSecurityTabSegment: String, CaseIterable, Identifiable, Equatable {
    case groups
    case usage
    case auth
    case compliance
    case sso

    var id: String { rawValue }

    var title: String {
        switch self {
        case .groups: return NBLocalization.text("Groups & Workspaces")
        case .usage: return NBLocalization.text("Usage")
        case .auth: return NBLocalization.text("Sign-in & 2FA")
        case .compliance: return NBLocalization.text("Compliance")
        case .sso: return NBLocalization.text("SSO & SCIM")
        }
    }
}

/// Inline tab view shown in TeamDialogView.swift for `case .groups:` ("Groups & Workspaces").
struct TeamGroupsInlineTab: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    @ObservedObject var notifications: TeamNotifyModel
    let team: TeamDialogTeam

    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            if !team.isActive {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Groups and client workspaces are read-only until the team is active again.")
                )
            }
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }
            TeamGroupsWorkspacesSectionView(
                adminSecurity: adminSecurity,
                folders: folders,
                notifications: notifications,
                team: team,
                onToast: showToast
            )
        }
        .accessibilityIdentifier("team-groups-inline-tab")
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

/// Inline tab view shown in TeamDialogView.swift for `case .usage:` ("Usage").
struct TeamUsageInlineTab: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    let team: TeamDialogTeam

    var body: some View {
        TeamUsageDashboardSectionView(
            adminSecurity: adminSecurity,
            team: team
        )
        .accessibilityIdentifier("team-usage-inline-tab")
    }
}

/// Sub-section filter inside TeamDialogView.swift's `.security` tab: Sign-in & 2FA, Enterprise SSO & SCIM, Compliance.
enum TeamSecurityInlineSegment: String, CaseIterable, Identifiable, Equatable {
    case all
    case auth
    case sso
    case compliance

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return NBLocalization.text("All")
        case .auth: return NBLocalization.text("Sign-in & 2FA")
        case .sso: return NBLocalization.text("SSO & SCIM")
        case .compliance: return NBLocalization.text("Compliance")
        }
    }
}

/// Inline tab view shown in TeamDialogView.swift for `case .security:` ("Security").
struct TeamSecurityInlineTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var security: TeamSecurityModel
    let team: TeamDialogTeam

    @State private var segment: TeamSecurityInlineSegment = .all
    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            segmentBar

            if !team.isActive && segment != .sso {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Security settings are read-only until the team is active again.")
                )
            }

            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }

            if segment == .all || segment == .auth {
                TeamAuthSecuritySectionView(
                    adminSecurity: adminSecurity,
                    team: team,
                    onToast: showToast
                )
            }
            if segment == .all || segment == .sso {
                TeamSecurityTab(dialog: dialog, model: security, team: team)
            }
            if segment == .all || segment == .compliance {
                TeamComplianceSectionView(
                    adminSecurity: adminSecurity,
                    team: team,
                    onToast: showToast
                )
            }
        }
        .accessibilityIdentifier("team-security-inline-tab")
    }

    private var segmentBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamSecurityInlineSegment.allCases) { item in
                    let selected = item == segment
                    Button { segment = item } label: {
                        Text(verbatim: item.title)
                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                    .accessibilityIdentifier("team-security-segment-\(item.rawValue)")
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

/// Embedded view shown in TeamDialogView.swift for `case .security:` ("Admin & Security").
struct TeamAdminSecurityEmbeddedTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var security: TeamSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @State private var segment: TeamAdminSecurityTabSegment = .groups
    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            segmentBar

            if !team.isActive && segment != .sso {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Admin and security settings are read-only until the team is active again.")
                )
            }

            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }

            switch segment {
            case .groups:
                TeamGroupsWorkspacesSectionView(
                    adminSecurity: adminSecurity,
                    folders: folders,
                    notifications: dialog.notifications,
                    team: team,
                    onToast: showToast
                )
            case .usage:
                TeamUsageDashboardSectionView(
                    adminSecurity: adminSecurity,
                    team: team
                )
            case .auth:
                TeamAuthSecuritySectionView(
                    adminSecurity: adminSecurity,
                    team: team,
                    onToast: showToast
                )
            case .compliance:
                TeamComplianceSectionView(
                    adminSecurity: adminSecurity,
                    team: team,
                    onToast: showToast
                )
            case .sso:
                TeamSecurityTab(dialog: dialog, model: security, team: team)
            }
        }
        .task(id: "\(team.id)-\(segment.rawValue)") {
            loadActiveSegment()
        }
        .accessibilityIdentifier("team-admin-security-embedded-tab")
    }

    private func loadActiveSegment() {
        switch segment {
        case .groups:
            adminSecurity.loadGroupsAndWorkspaces(teamId: team.id)
            if folders.listing == nil { folders.loadListing() }
            if dialog.notifications.channels == nil { dialog.notifications.load(teamId: team.id) }
        case .usage:
            adminSecurity.loadUsage(teamId: team.id)
        case .auth, .compliance:
            adminSecurity.loadSecurity(teamId: team.id)
        case .sso:
            if TeamSecurityRules.visible(team) {
                security.show(teamId: team.id, role: team.role)
            }
        }
    }

    private var segmentBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamAdminSecurityTabSegment.allCases) { item in
                    let selected = item == segment
                    Button { segment = item } label: {
                        Text(verbatim: item.title)
                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                    .accessibilityIdentifier("team-admin-security-segment-\(item.rawValue)")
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

/// Entry group shown inside TeamDialogView.swift (Members tab) leading directly to the Admin & Security sheet.
struct TeamAdminSecurityEntryGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    @State private var presentedSection: TeamAdminSecuritySection?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Admin & Security")) {
            TeamRow(
                title: NBLocalization.text("Groups, workspaces, usage, sign-in & compliance"),
                text: NBLocalization.text("Organize teammates into groups and client workspaces, review active teammates and unread sites, configure Google/Microsoft sign-in and 2FA, and manage Enterprise compliance exports, SIEM, IP allowlists, and retention.")
            ) {
                VStack(alignment: .leading, spacing: 8) {
                    navRow(NBLocalization.text("Team groups & client workspaces"), symbol: "person.2.crop.square.stack.fill", section: .groups)
                    navRow(NBLocalization.text("Usage dashboard"), symbol: "chart.bar.xaxis", section: .usage)
                    navRow(NBLocalization.text("Sign-in (Google / Microsoft) & 2FA"), symbol: "lock.shield.fill", section: .auth)
                    navRow(NBLocalization.text("Enterprise compliance & exports"), symbol: "checkmark.shield.fill", section: .compliance)
                }
                TeamButton(title: NBLocalization.text("Open Admin & Security"), style: .secondary) {
                    presentedSection = .groups
                }
                .padding(.top, 4)
                .accessibilityIdentifier("team-admin-security-open")
            }
        }
        .accessibilityIdentifier("team-admin-security-entry-group")
        .sheet(item: $presentedSection) { section in
            TeamAdminSecuritySheetView(
                dialog: dialog,
                adminSecurity: dialog.adminSecurity,
                folders: dialog.folders,
                notifications: dialog.notifications,
                team: team,
                initialSection: section
            )
        }
    }

    private func navRow(_ title: String, symbol: String, section: TeamAdminSecuritySection) -> some View {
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
        .accessibilityIdentifier("team-admin-security-jump-\(section.rawValue)")
    }
}

// MARK: - Modal Sheet (Tabbed / Segmented)

struct TeamAdminSecuritySheetView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    @ObservedObject var notifications: TeamNotifyModel
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var section: TeamAdminSecuritySection
    @State private var toastMessage: String?

    init(dialog: TeamDialogModel, adminSecurity: TeamAdminSecurityModel, folders: TeamFoldersModel,
         notifications: TeamNotifyModel, team: TeamDialogTeam, initialSection: TeamAdminSecuritySection = .groups) {
        self.dialog = dialog
        self.adminSecurity = adminSecurity
        self.folders = folders
        self.notifications = notifications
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
                        if !team.isActive {
                            TeamNotice(
                                kind: .warning,
                                title: nil,
                                text: NBLocalization.text("This team's plan has ended. Admin and security settings are read-only until the team is active again.")
                            )
                        }
                        if let toastMessage {
                            TeamNotice(kind: .info, title: nil, text: toastMessage)
                        }
                        switch section {
                        case .groups:
                            TeamGroupsWorkspacesSectionView(
                                adminSecurity: adminSecurity,
                                folders: folders,
                                notifications: notifications,
                                team: team,
                                onToast: showToast
                            )
                        case .usage:
                            TeamUsageDashboardSectionView(
                                adminSecurity: adminSecurity,
                                team: team
                            )
                        case .auth:
                            TeamAuthSecuritySectionView(
                                adminSecurity: adminSecurity,
                                team: team,
                                onToast: showToast
                            )
                        case .compliance:
                            TeamComplianceSectionView(
                                adminSecurity: adminSecurity,
                                team: team,
                                onToast: showToast
                            )
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 700, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
                .refreshable {
                    loadActiveSection(forceSupporting: true)
                }
            }
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Admin & Security"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        loadActiveSection(forceSupporting: true)
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .foregroundColor(TeamSheetLook.accent)
                    .accessibilityLabel(Text(NBLocalization.text("Refresh")))
                }
            }
        }
        .task(id: "\(team.id)-\(section.rawValue)") {
            loadActiveSection(forceSupporting: false)
        }
    }

    private func loadActiveSection(forceSupporting: Bool) {
        switch section {
        case .groups:
            adminSecurity.loadGroupsAndWorkspaces(teamId: team.id)
            if forceSupporting || folders.listing == nil { folders.loadListing() }
            if forceSupporting || notifications.channels == nil { notifications.load(teamId: team.id) }
        case .usage:
            adminSecurity.loadUsage(teamId: team.id)
        case .auth, .compliance:
            adminSecurity.loadSecurity(teamId: team.id)
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamAdminSecuritySection.allCases) { item in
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
                    .accessibilityIdentifier("team-admin-security-section-\(item.rawValue)")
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

// MARK: - Invite Teammate Preselections (Wired into TeamMembersTab.inviteGroup)

/// Optional folder & group preselection disclosure placed inside TeamDialogView.swift's Invite form.
/// Loads folders and groups only when expanded so untouched Invite forms trigger zero extra network calls.
struct TeamInvitePreselectionsView: View {
    @ObservedObject var model: TeamDialogModel
    let team: TeamDialogTeam

    @State private var expanded = false

    private var folderChoices: [TeamAdminFolderOption] {
        adminFolderOptions(from: model.folders, team: team)
    }

    private var selectionSummary: String? {
        let fCount = model.inviteFolderIds.count
        let gCount = model.inviteGroupIds.count
        if fCount == 0 && gCount == 0 { return nil }
        var parts: [String] = []
        if fCount > 0 {
            parts.append(fCount == 1 ? NBLocalization.text("1 folder") : String(format: NBLocalization.text("%d folders"), fCount))
        }
        if gCount > 0 {
            parts.append(gCount == 1 ? NBLocalization.text("1 group") : String(format: NBLocalization.text("%d groups"), gCount))
        }
        return parts.joined(separator: ", ")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                expanded.toggle()
                if expanded {
                    if model.folders.listing == nil { model.folders.loadListing() }
                    if !model.adminSecurity.groupsLoaded { model.adminSecurity.loadGroups(teamId: team.id) }
                }
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: expanded ? "chevron.down" : "chevron.right")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(TeamSheetLook.accent)
                        .accessibilityHidden(true)
                    Text(NBLocalization.text("Preselect folders & groups (optional)"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.accent)
                    if let summary = selectionSummary {
                        TeamAdminBadge(text: summary, color: TeamSheetLook.accent)
                    }
                    Spacer()
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("team-invite-preselections-toggle")

            if expanded {
                VStack(alignment: .leading, spacing: 10) {
                    TeamDetailLine(text: NBLocalization.text("Choose folders or groups to grant immediately when the invitee joins."))

                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Folders"))
                        if folderChoices.isEmpty {
                            TeamDetailLine(text: NBLocalization.text("No team folders loaded yet."))
                        } else {
                            TeamFlowLayout(spacing: 6) {
                                ForEach(folderChoices) { folder in
                                    let on = model.inviteFolderIds.contains(folder.id)
                                    TeamAdminToggleChip(title: folder.title, selected: on, symbol: "folder.fill") {
                                        if on { model.inviteFolderIds.remove(folder.id) } else { model.inviteFolderIds.insert(folder.id) }
                                    }
                                    .accessibilityIdentifier("team-invite-folder-\(folder.id)")
                                }
                            }
                        }
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Groups"))
                        if model.adminSecurity.groupsLoading && model.adminSecurity.groups.isEmpty {
                            ProgressView()
                        } else if model.adminSecurity.groups.isEmpty {
                            TeamDetailLine(text: NBLocalization.text("No team groups yet. Create groups in Groups & Workspaces."))
                        } else {
                            TeamFlowLayout(spacing: 6) {
                                ForEach(model.adminSecurity.groups) { group in
                                    let on = model.inviteGroupIds.contains(group.id)
                                    TeamAdminToggleChip(title: group.name, selected: on, symbol: "person.2.fill") {
                                        if on { model.inviteGroupIds.remove(group.id) } else { model.inviteGroupIds.insert(group.id) }
                                    }
                                    .accessibilityIdentifier("team-invite-group-\(group.id)")
                                }
                            }
                        }
                    }

                    if !model.inviteFolderIds.isEmpty || !model.inviteGroupIds.isEmpty {
                        TeamButton(title: NBLocalization.text("Clear preselections"), style: .plain) {
                            model.inviteFolderIds = []
                            model.inviteGroupIds = []
                        }
                    }
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
            }
        }
    }
}

// MARK: - Shared UI Helpers (Theme-Aware for Light / Sepia / Dark / Black)

private enum TeamAdminColors {
    static var enterpriseBadge: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x7A4E9F, sepiaRGB: 0x6E428E, mediumRGB: 0xC6A2EE, darkRGB: 0xCEAEF4))
    }

    static var positive: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x2B7A4B, sepiaRGB: 0x286A42, mediumRGB: 0x6AD196, darkRGB: 0x6AD196))
    }

    static var warning: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xB87A14, sepiaRGB: 0x9F6912, mediumRGB: 0xF0BA5A, darkRGB: 0xF0BA5A))
    }

    static func hexColor(_ hex: String) -> Color {
        let clean = TeamAdminSecurityRules.normalizeWorkspaceColor(hex).dropFirst()
        guard clean.count == 6, let value = UInt32(clean, radix: 16) else {
            return TeamSheetLook.accent
        }
        let r = Double((value >> 16) & 0xFF) / 255.0
        let g = Double((value >> 8) & 0xFF) / 255.0
        let b = Double(value & 0xFF) / 255.0
        return Color(red: r, green: g, blue: b)
    }
}

private struct TeamAdminBadge: View {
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

private struct TeamEnterpriseBadge: View {
    var body: some View {
        TeamAdminBadge(
            text: TeamAdminSecurityRules.enterpriseBadgeText,
            color: TeamAdminColors.enterpriseBadge,
            symbol: "building.2.fill"
        )
        .accessibilityIdentifier("team-enterprise-badge")
    }
}

private struct TeamAdminToggleChip: View {
    let title: String
    let selected: Bool
    var symbol: String? = nil
    var disabled: Bool = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                if let symbol {
                    Image(systemName: selected ? "checkmark" : symbol)
                        .font(.system(size: 10, weight: .semibold))
                        .accessibilityHidden(true)
                }
                Text(verbatim: title)
                    .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
            }
            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
            .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .opacity(disabled ? 0.55 : 1)
        .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
    }
}

private struct TeamAdminProgressBar: View {
    let fraction: Double
    let tint: Color

    var body: some View {
        GeometryReader { proxy in
            let clamped = min(1.0, max(0.0, fraction))
            ZStack(alignment: .leading) {
                Capsule().fill(TeamSheetLook.separator)
                Capsule()
                    .fill(tint)
                    .frame(width: max(clamped > 0 ? 4 : 0, proxy.size.width * clamped))
            }
        }
        .frame(height: 8)
        .accessibilityHidden(true)
    }
}

private struct TeamAdminModalShell<Content: View, Trailing: View>: View {
    let title: String
    let cancelTitle: String
    @Environment(\.dismiss) private var dismiss
    @ViewBuilder let trailing: () -> Trailing
    @ViewBuilder let content: () -> Content

    init(title: String, cancelTitle: String = NBLocalization.text("Cancel"),
         @ViewBuilder trailing: @escaping () -> Trailing,
         @ViewBuilder content: @escaping () -> Content) {
        self.title = title
        self.cancelTitle = cancelTitle
        self.trailing = trailing
        self.content = content
    }

    var body: some View {
        NavigationStack {
            ZStack {
                TeamSheetLook.background.ignoresSafeArea()
                content()
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(cancelTitle) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    trailing()
                }
            }
        }
    }
}

private struct TeamAdminFolderOption: Identifiable, Equatable {
    let id: Int
    let title: String
}

@MainActor private func adminFolderOptions(from folders: TeamFoldersModel, team: TeamDialogTeam) -> [TeamAdminFolderOption] {
    (folders.listing?.folders ?? []).compactMap { folder in
        guard let id = folder.folderId else { return nil }
        let label = folder.isRoot || folder.title.isEmpty ? team.name : folder.path.joined(separator: " / ")
        return TeamAdminFolderOption(id: id, title: label.isEmpty ? folder.title : label)
    }
}

private func formatAdminEpoch(_ epoch: Int?) -> String? {
    guard let epoch, epoch > 0 else { return nil }
    let text = TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(epoch)))
    return text.isEmpty ? nil : text
}

private func renderTOTPQRCode(_ uri: String) -> UIImage? {
    guard !uri.isEmpty, let data = uri.data(using: .utf8) else { return nil }
    let filter = CIFilter.qrCodeGenerator()
    filter.setValue(data, forKey: "inputMessage")
    filter.setValue("M", forKey: "inputCorrectionLevel")
    guard let output = filter.outputImage else { return nil }
    let scaled = output.transformed(by: CGAffineTransform(scaleX: 8, y: 8))
    let context = CIContext()
    guard let cgImage = context.createCGImage(scaled, from: scaled.extent) else { return nil }
    return UIImage(cgImage: cgImage)
}

// MARK: - Section 1: Team Groups & Client Workspaces

struct TeamGroupsWorkspacesSectionView: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    @ObservedObject var notifications: TeamNotifyModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var editingGroup: TeamGroupDraft?
    @State private var deletingGroup: TeamAdminGroup?
    @State private var editingWorkspace: TeamWorkspaceDraft?
    @State private var deletingWorkspace: TeamClientWorkspace?
    @State private var idpSyncJSON = ""

    private var canEdit: Bool { team.isActive && adminSecurity.groupsCanEdit }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            groupsGroup
            idpSyncGroup
            workspacesGroup
        }
        .sheet(isPresented: Binding(
            get: { editingGroup != nil },
            set: { if !$0 { editingGroup = nil } }
        )) {
            if let draft = editingGroup {
                TeamGroupEditorSheet(
                    initialDraft: draft,
                    adminSecurity: adminSecurity,
                    folders: folders,
                    team: team
                ) {
                    onToast(NBLocalization.text("Group saved."))
                }
            }
        }
        .sheet(isPresented: Binding(
            get: { editingWorkspace != nil },
            set: { if !$0 { editingWorkspace = nil } }
        )) {
            if let draft = editingWorkspace {
                TeamWorkspaceEditorSheet(
                    initialDraft: draft,
                    adminSecurity: adminSecurity,
                    folders: folders,
                    notifications: notifications,
                    team: team
                ) {
                    onToast(NBLocalization.text("Client workspace saved."))
                }
            }
        }
        .alert(
            Text(verbatim: deletingGroup.map { String(format: NBLocalization.text("Delete group %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingGroup != nil }, set: { if !$0 { deletingGroup = nil } }),
            presenting: deletingGroup
        ) { group in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingGroup = nil }
            Button(NBLocalization.text("Delete"), role: .destructive) {
                adminSecurity.deleteGroup(groupId: group.id) { err in
                    if err == nil { onToast(NBLocalization.text("Group deleted.")) }
                }
                deletingGroup = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the group for everyone on the team. Teammates keep any direct folder access they already had."))
        }
        .alert(
            Text(verbatim: deletingWorkspace.map { String(format: NBLocalization.text("Delete workspace %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingWorkspace != nil }, set: { if !$0 { deletingWorkspace = nil } }),
            presenting: deletingWorkspace
        ) { workspace in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingWorkspace = nil }
            Button(NBLocalization.text("Delete"), role: .destructive) {
                adminSecurity.deleteWorkspace(workspaceId: workspace.id) { err in
                    if err == nil { onToast(NBLocalization.text("Client workspace deleted.")) }
                }
                deletingWorkspace = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Folders, channels, and teammates inside the workspace stay on the team."))
        }
    }

    private var groupsGroup: some View {
        TeamGroup(title: NBLocalization.text("Team groups")) {
            TeamRow(
                title: NBLocalization.text("Share folders by group"),
                text: NBLocalization.text("Group teammates by desk, beat, or department and share team folders with an entire group at once.")
            ) {
                if canEdit {
                    TeamButton(title: NBLocalization.text("Create group"), style: .primary) {
                        editingGroup = TeamGroupDraft()
                    }
                    .accessibilityIdentifier("team-groups-create")
                }
            }

            if adminSecurity.groupsLoading && adminSecurity.groups.isEmpty {
                TeamRowDivider()
                ProgressView().frame(maxWidth: .infinity).padding(16)
            } else if adminSecurity.groups.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No team groups yet. Create a group to organize teammates and share folders with them."))
                    .padding(14)
            } else {
                ForEach(adminSecurity.groups) { group in
                    TeamRowDivider()
                    groupRow(group)
                }
            }

            if let err = adminSecurity.groupsError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-groups-section")
    }

    private func groupRow(_ group: TeamAdminGroup) -> some View {
        let busy = adminSecurity.groupBusyIds.contains(group.id)
        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(verbatim: group.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                if group.syncedFromIdp {
                    TeamAdminBadge(text: NBLocalization.text("IdP synced"), color: TeamAdminColors.enterpriseBadge, symbol: "arrow.triangle.2.circlepath")
                }
                Spacer(minLength: 4)
            }

            if !group.description.isEmpty {
                TeamDetailLine(text: group.description)
            }

            TeamFlowLayout(spacing: 6) {
                TeamAdminBadge(
                    text: group.members.count == 1 ? NBLocalization.text("1 member") : String(format: NBLocalization.text("%d members"), group.members.count),
                    color: TeamSheetLook.accent,
                    symbol: "person.2.fill"
                )
                TeamAdminBadge(
                    text: group.folders.count == 1 ? NBLocalization.text("1 folder") : String(format: NBLocalization.text("%d folders"), group.folders.count),
                    color: TeamAdminColors.positive,
                    symbol: "folder.fill"
                )
                ForEach(group.members.prefix(6)) { member in
                    TeamAdminBadge(text: member.username, color: TeamSheetLook.detail)
                }
                ForEach(group.folders.prefix(4)) { folder in
                    TeamAdminBadge(text: folder.title, color: TeamSheetLook.detail, symbol: "folder")
                }
            }

            if canEdit {
                HStack(spacing: 12) {
                    TeamButton(title: NBLocalization.text("Edit"), style: .secondary, disabled: busy) {
                        editingGroup = TeamGroupDraft(group: group)
                    }
                    .accessibilityIdentifier("team-group-edit-\(group.id)")
                    TeamButton(title: NBLocalization.text("Delete"), style: .plain, disabled: busy) {
                        deletingGroup = group
                    }
                    .accessibilityIdentifier("team-group-delete-\(group.id)")
                }
            }
        }
        .padding(14)
    }

    private var idpSyncGroup: some View {
        let eligible = adminSecurity.idpSyncEligible
        return TeamGroup(title: NBLocalization.text("Identity provider group sync")) {
            TeamRow(
                title: NBLocalization.text("Sync groups from Okta, Entra ID, or SCIM"),
                text: NBLocalization.text("Reconcile IdP-synced groups by external ID without touching manual team groups.")
            ) {
                if !eligible {
                    TeamEnterpriseBadge()
                    TeamDetailLine(text: NBLocalization.text("IdP group sync is included in Premium Team Enterprise."))
                }

                TeamTextEditor(
                    text: $idpSyncJSON,
                    placeholder: "[{\"external_id\":\"okta-eng\",\"name\":\"Engineering\",\"members\":[\"alice\"]}]",
                    height: 92
                )
                .disabled(!eligible || adminSecurity.idpSyncing)
                .opacity(eligible ? 1 : 0.55)
                .accessibilityIdentifier("team-idp-sync-json")

                TeamButton(
                    title: adminSecurity.idpSyncing ? NBLocalization.text("Syncing...") : NBLocalization.text("Sync groups from IdP"),
                    style: .secondary,
                    disabled: !eligible || adminSecurity.idpSyncing
                ) {
                    adminSecurity.syncIdpGroups(groupsJSON: idpSyncJSON) { res, err in
                        if let res, err == nil {
                            onToast(String(
                                format: NBLocalization.text("Synced %1$d groups (%2$d removed)."),
                                res.syncedCount, res.removedCount
                            ))
                        }
                    }
                }
                .accessibilityIdentifier("team-idp-sync-submit")

                if let result = adminSecurity.idpSyncResult {
                    TeamAdminBadge(
                        text: String(format: NBLocalization.text("Last sync: %1$d synced, %2$d pruned"), result.syncedCount, result.removedCount),
                        color: TeamAdminColors.positive,
                        symbol: "checkmark.circle.fill"
                    )
                }

                TeamErrorText(text: adminSecurity.idpSyncError)
            }
        }
        .accessibilityIdentifier("team-idp-sync-section")
    }

    private var workspacesGroup: some View {
        let wsCanEdit = team.isActive && adminSecurity.workspacesCanEdit
        return TeamGroup(title: NBLocalization.text("Client workspaces")) {
            TeamRow(
                title: NBLocalization.text("Bundle folders, channels, and teammates per client"),
                text: NBLocalization.text("Organize agency, PR, and research engagements into color-coded workspaces inside your team.")
            ) {
                if wsCanEdit {
                    TeamButton(title: NBLocalization.text("Create workspace"), style: .primary) {
                        editingWorkspace = TeamWorkspaceDraft()
                    }
                    .accessibilityIdentifier("team-workspaces-create")
                }
            }

            if adminSecurity.workspacesLoading && adminSecurity.workspaces.isEmpty {
                TeamRowDivider()
                ProgressView().frame(maxWidth: .infinity).padding(16)
            } else if adminSecurity.workspaces.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No client workspaces yet. Bundle client folders, alert channels, teammates, and groups into one workspace."))
                    .padding(14)
            } else {
                ForEach(adminSecurity.workspaces) { workspace in
                    TeamRowDivider()
                    workspaceRow(workspace, canEdit: wsCanEdit)
                }
            }

            if let err = adminSecurity.workspacesError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-workspaces-section")
    }

    private func workspaceRow(_ workspace: TeamClientWorkspace, canEdit: Bool) -> some View {
        let busy = adminSecurity.workspaceBusyIds.contains(workspace.id)
        let swatch = TeamAdminColors.hexColor(workspace.color)
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Circle()
                    .fill(swatch)
                    .frame(width: 12, height: 12)
                    .accessibilityHidden(true)
                Text(verbatim: workspace.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                if !workspace.clientName.isEmpty {
                    TeamAdminBadge(text: workspace.clientName, color: swatch)
                }
                Spacer(minLength: 4)
            }

            if !workspace.description.isEmpty {
                TeamDetailLine(text: workspace.description)
            }

            TeamFlowLayout(spacing: 6) {
                TeamAdminBadge(
                    text: String(format: NBLocalization.text("%d folders"), workspace.folders.count),
                    color: TeamSheetLook.accent,
                    symbol: "folder.fill"
                )
                TeamAdminBadge(
                    text: String(format: NBLocalization.text("%d channels"), workspace.channels.count),
                    color: TeamAdminColors.positive,
                    symbol: "bell.badge.fill"
                )
                TeamAdminBadge(
                    text: String(format: NBLocalization.text("%d members"), workspace.members.count),
                    color: TeamSheetLook.detail,
                    symbol: "person.fill"
                )
                TeamAdminBadge(
                    text: String(format: NBLocalization.text("%d groups"), workspace.groups.count),
                    color: TeamSheetLook.detail,
                    symbol: "person.2.fill"
                )
            }

            if canEdit {
                HStack(spacing: 12) {
                    TeamButton(title: NBLocalization.text("Edit"), style: .secondary, disabled: busy) {
                        editingWorkspace = TeamWorkspaceDraft(workspace: workspace)
                    }
                    .accessibilityIdentifier("team-workspace-edit-\(workspace.id)")
                    TeamButton(title: NBLocalization.text("Delete"), style: .plain, disabled: busy) {
                        deletingWorkspace = workspace
                    }
                    .accessibilityIdentifier("team-workspace-delete-\(workspace.id)")
                }
            }
        }
        .padding(14)
    }
}

private struct TeamGroupEditorSheet: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamGroupDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamGroupDraft, adminSecurity: TeamAdminSecurityModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.adminSecurity = adminSecurity
        self.folders = folders
        self.team = team
        self.onSaved = onSaved
    }

    private var folderChoices: [TeamAdminFolderOption] {
        adminFolderOptions(from: folders, team: team)
    }

    var body: some View {
        TeamAdminModalShell(
            title: draft.groupId == nil ? NBLocalization.text("New team group") : NBLocalization.text("Edit team group"),
            trailing: {
                Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                    save()
                }
                .disabled(saving)
                .foregroundColor(TeamSheetLook.accent)
            }
        ) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Details")) {
                        TeamRow(title: NBLocalization.text("Name")) {
                            TextField(NBLocalization.text("e.g. Market Desk"), text: $draft.name)
                                .teamField()
                                .accessibilityIdentifier("team-group-name-field")
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Description (optional)")) {
                            TextField(NBLocalization.text("What this group covers"), text: $draft.description)
                                .teamField()
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Members")) {
                        TeamRow(title: NBLocalization.text("Choose teammates in this group")) {
                            TeamFlowLayout(spacing: 6) {
                                ForEach(team.members) { member in
                                    let on = draft.memberIds.contains(member.userId)
                                    TeamAdminToggleChip(title: member.username, selected: on, symbol: "person.fill") {
                                        if on { draft.memberIds.remove(member.userId) } else { draft.memberIds.insert(member.userId) }
                                    }
                                }
                            }
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Shared folders")) {
                        TeamRow(
                            title: NBLocalization.text("Folders shared with this group"),
                            text: NBLocalization.text("Every teammate in this group receives access to these team folders.")
                        ) {
                            if folderChoices.isEmpty {
                                TeamDetailLine(text: NBLocalization.text("No team folders available yet."))
                            } else {
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(folderChoices) { folder in
                                        let on = draft.folderIds.contains(folder.id)
                                        TeamAdminToggleChip(title: folder.title, selected: on, symbol: "folder.fill") {
                                            if on { draft.folderIds.remove(folder.id) } else { draft.folderIds.insert(folder.id) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    TeamErrorText(text: error)
                }
                .padding(20)
            }
        }
    }

    private func save() {
        saving = true
        error = nil
        adminSecurity.saveGroup(draft) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                onSaved()
                dismiss()
            }
        }
    }
}

private struct TeamWorkspaceEditorSheet: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    @ObservedObject var folders: TeamFoldersModel
    @ObservedObject var notifications: TeamNotifyModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamWorkspaceDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamWorkspaceDraft, adminSecurity: TeamAdminSecurityModel, folders: TeamFoldersModel,
         notifications: TeamNotifyModel, team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.adminSecurity = adminSecurity
        self.folders = folders
        self.notifications = notifications
        self.team = team
        self.onSaved = onSaved
    }

    private var folderChoices: [TeamAdminFolderOption] {
        adminFolderOptions(from: folders, team: team)
    }

    private var channelChoices: [TeamChannel] {
        notifications.channels?.channels ?? []
    }

    var body: some View {
        TeamAdminModalShell(
            title: draft.workspaceId == nil ? NBLocalization.text("New client workspace") : NBLocalization.text("Edit client workspace"),
            trailing: {
                Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                    save()
                }
                .disabled(saving)
                .foregroundColor(TeamSheetLook.accent)
            }
        ) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Workspace")) {
                        TeamRow(title: NBLocalization.text("Name")) {
                            TextField(NBLocalization.text("e.g. Acme Corp Launch"), text: $draft.name)
                                .teamField()
                                .accessibilityIdentifier("team-workspace-name-field")
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Client name (optional)")) {
                            TextField(NBLocalization.text("e.g. Acme Corp"), text: $draft.clientName)
                                .teamField()
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Description (optional)")) {
                            TeamTextEditor(text: $draft.description, placeholder: NBLocalization.text("Notes, scope, or deliverables"), height: 74)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Accent color")) {
                            HStack(spacing: 10) {
                                ForEach(TeamAdminSecurityRules.workspaceColorSwatches, id: \.self) { hex in
                                    let selected = TeamAdminSecurityRules.normalizeWorkspaceColor(draft.color) == hex
                                    Button {
                                        draft.color = hex
                                    } label: {
                                        Circle()
                                            .fill(TeamAdminColors.hexColor(hex))
                                            .frame(width: 26, height: 26)
                                            .overlay(
                                                Circle()
                                                    .stroke(TeamSheetLook.text, lineWidth: selected ? 2.5 : 0)
                                                    .padding(-3)
                                            )
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityLabel(Text(verbatim: hex))
                                }
                            }
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Folders")) {
                        TeamRow(title: NBLocalization.text("Team folders in this workspace")) {
                            if folderChoices.isEmpty {
                                TeamDetailLine(text: NBLocalization.text("No team folders available yet."))
                            } else {
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(folderChoices) { folder in
                                        let on = draft.folderIds.contains(folder.id)
                                        TeamAdminToggleChip(title: folder.title, selected: on, symbol: "folder.fill") {
                                            if on { draft.folderIds.remove(folder.id) } else { draft.folderIds.insert(folder.id) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Channels")) {
                        TeamRow(title: NBLocalization.text("Alert channels in this workspace")) {
                            if channelChoices.isEmpty {
                                TeamDetailLine(text: NBLocalization.text("No Slack or webhook channels configured yet."))
                            } else {
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(channelChoices) { channel in
                                        let on = draft.channelIds.contains(channel.channelId)
                                        TeamAdminToggleChip(title: channel.name, selected: on, symbol: "bell.badge.fill") {
                                            if on { draft.channelIds.remove(channel.channelId) } else { draft.channelIds.insert(channel.channelId) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Teammates & groups")) {
                        TeamRow(title: NBLocalization.text("Teammates")) {
                            TeamFlowLayout(spacing: 6) {
                                ForEach(team.members) { member in
                                    let on = draft.memberIds.contains(member.userId)
                                    TeamAdminToggleChip(title: member.username, selected: on, symbol: "person.fill") {
                                        if on { draft.memberIds.remove(member.userId) } else { draft.memberIds.insert(member.userId) }
                                    }
                                }
                            }
                        }
                        if !adminSecurity.groups.isEmpty {
                            TeamRowDivider()
                            TeamRow(title: NBLocalization.text("Groups")) {
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(adminSecurity.groups) { group in
                                        let on = draft.groupIds.contains(group.id)
                                        TeamAdminToggleChip(title: group.name, selected: on, symbol: "person.2.fill") {
                                            if on { draft.groupIds.remove(group.id) } else { draft.groupIds.insert(group.id) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    TeamErrorText(text: error)
                }
                .padding(20)
            }
        }
    }

    private func save() {
        saving = true
        error = nil
        adminSecurity.saveWorkspace(draft) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                onSaved()
                dismiss()
            }
        }
    }
}

// MARK: - Section 2: Usage Dashboard (All Team Plans)

struct TeamUsageDashboardSectionView: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    let team: TeamDialogTeam

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            TeamGroup(title: NBLocalization.text("Usage dashboard")) {
                TeamRow(
                    title: NBLocalization.text("Team activity & reading health"),
                    text: NBLocalization.text("See which teammates are active, which sites get read the most, and which sites nobody reads.")
                ) {
                    TeamChoice(
                        options: TeamAdminSecurityRules.usageWindowOptions.map { days in
                            (String(days), String(format: NBLocalization.text("%d days"), days))
                        },
                        selected: String(adminSecurity.usageDays),
                        disabled: adminSecurity.usageLoading
                    ) { picked in
                        if let days = Int(picked) {
                            adminSecurity.loadUsageDashboard(teamId: team.id, days: days)
                        }
                    }
                    .accessibilityIdentifier("team-usage-dashboard-days")
                }

                if adminSecurity.usageLoading && adminSecurity.usageDashboard == nil {
                    TeamRowDivider()
                    ProgressView().frame(maxWidth: .infinity).padding(16)
                } else if let dash = adminSecurity.usageDashboard {
                    TeamRowDivider()
                    summaryGrid(dash.summary)
                }

                if let err = adminSecurity.usageError {
                    TeamRowDivider()
                    TeamErrorText(text: err).padding(14)
                }
            }
            .accessibilityIdentifier("team-usage-dashboard-section")

            if let dash = adminSecurity.usageDashboard {
                teammatesGroup(dash)
                mostReadSitesGroup(dash)
                unreadSitesGroup(dash)
            }
        }
    }

    private func summaryGrid(_ summary: TeamUsageDashboardSummary) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 10) {
                kpiTile(
                    title: NBLocalization.text("Active teammates"),
                    value: "\(summary.activeTeammates)/\(summary.totalTeammates)",
                    subtitle: TeamAdminSecurityRules.formatPercentage(summary.activePct),
                    tint: TeamAdminColors.positive
                )
                kpiTile(
                    title: NBLocalization.text("Team sites"),
                    value: "\(summary.totalSites)",
                    subtitle: String(format: NBLocalization.text("%d read · %d unread"), summary.mostReadCount, summary.unreadSitesCount),
                    tint: TeamSheetLook.accent
                )
            }
            TeamAdminProgressBar(fraction: summary.activeFraction, tint: TeamAdminColors.positive)
        }
        .padding(14)
    }

    private func kpiTile(title: String, value: String, subtitle: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(verbatim: title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
            Text(verbatim: value)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 22, .title3))
                .foregroundColor(tint)
            Text(verbatim: subtitle)
                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
    }

    private func teammatesGroup(_ dash: TeamUsageDashboard) -> some View {
        TeamGroup(title: NBLocalization.text("Teammates")) {
            if dash.teammates.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No teammates found.")).padding(14)
            } else {
                ForEach(Array(dash.teammates.enumerated()), id: \.element.id) { index, row in
                    if index > 0 { TeamRowDivider() }
                    HStack(spacing: 10) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: row.username)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                            if let last = formatAdminEpoch(row.lastActiveAt) {
                                Text(verbatim: String(format: NBLocalization.text("Last active %@"), last))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                            } else {
                                Text(NBLocalization.text("No recent activity"))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                            }
                        }
                        Spacer()
                        TeamAdminBadge(
                            text: row.active ? NBLocalization.text("Active") : NBLocalization.text("Quiet"),
                            color: row.active ? TeamAdminColors.positive : TeamSheetLook.detail,
                            symbol: row.active ? "checkmark.circle.fill" : "moon.fill"
                        )
                        TeamAdminBadge(
                            text: String(format: NBLocalization.text("%d actions"), row.actions),
                            color: TeamSheetLook.accent
                        )
                    }
                    .padding(14)
                }
            }
        }
    }

    private func mostReadSitesGroup(_ dash: TeamUsageDashboard) -> some View {
        TeamGroup(title: NBLocalization.text("Most-read sites")) {
            if dash.mostReadSites.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No site reads recorded in this window yet.")).padding(14)
            } else {
                ForEach(Array(dash.mostReadSites.enumerated()), id: \.element.id) { index, site in
                    if index > 0 { TeamRowDivider() }
                    siteRow(site, unread: false)
                }
            }
        }
    }

    private func unreadSitesGroup(_ dash: TeamUsageDashboard) -> some View {
        TeamGroup(title: NBLocalization.text("Sites nobody reads")) {
            if dash.unreadSites.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Every active team site has been read in this window.")).padding(14)
            } else {
                ForEach(Array(dash.unreadSites.enumerated()), id: \.element.id) { index, site in
                    if index > 0 { TeamRowDivider() }
                    siteRow(site, unread: true)
                }
            }
        }
    }

    private func siteRow(_ site: TeamUsageDashboardSite, unread: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: site.title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
            TeamFlowLayout(spacing: 6) {
                if !site.folderTitle.isEmpty {
                    TeamAdminBadge(text: site.folderTitle, color: TeamSheetLook.detail, symbol: "folder.fill")
                }
                TeamAdminBadge(
                    text: unread ? NBLocalization.text("0 reads") : String(format: NBLocalization.text("%d reads"), site.reads),
                    color: unread ? TeamAdminColors.warning : TeamAdminColors.positive
                )
                TeamAdminBadge(
                    text: String(format: NBLocalization.text("%d stories"), site.storiesReceived),
                    color: TeamSheetLook.accent
                )
                if let last = formatAdminEpoch(site.lastStoryAt) {
                    TeamAdminBadge(text: last, color: TeamSheetLook.detail, symbol: "clock")
                }
            }
        }
        .padding(14)
    }
}

// MARK: - Section 3: Sign-in (Google / Microsoft OIDC) & Built-in TOTP 2FA

struct TeamAuthSecuritySectionView: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var selectedProvider = ""
    @State private var domainDraft = ""
    @State private var tenantDraft = ""
    @State private var oidcSyncedOnce = false
    @State private var confirmCode = ""
    @State private var disableCode = ""
    @State private var showDisableForm = false

    private var canEdit: Bool { team.isActive && (adminSecurity.authState?.canEdit ?? true) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            socialOIDCGroup
            teamTwoFactorPolicyGroup
            viewerTwoFactorGroup
        }
        .onChange(of: adminSecurity.authState) { _, fresh in
            guard let fresh, !oidcSyncedOnce else { return }
            oidcSyncedOnce = true
            selectedProvider = fresh.socialOidc.provider
            domainDraft = fresh.socialOidc.domain
            tenantDraft = fresh.socialOidc.tenantId
        }
        .onAppear {
            if let fresh = adminSecurity.authState, !oidcSyncedOnce {
                oidcSyncedOnce = true
                selectedProvider = fresh.socialOidc.provider
                domainDraft = fresh.socialOidc.domain
                tenantDraft = fresh.socialOidc.tenantId
            }
        }
    }

    private var socialOIDCGroup: some View {
        let oidc = adminSecurity.authState?.socialOidc ?? TeamSocialOIDCConfig()
        let options: [(value: String, title: String)] = [("", NBLocalization.text("Off"))] +
            oidc.providers.map { ($0.provider, $0.displayName) }

        return TeamGroup(title: NBLocalization.text("Sign in with Google or Microsoft")) {
            TeamRow(
                title: NBLocalization.text("Team social OIDC sign-in"),
                text: NBLocalization.text("Let teammates sign in with Google Workspace or Microsoft Entra ID on any Premium Team plan.")
            ) {
                TeamChoice(
                    options: options,
                    selected: selectedProvider,
                    disabled: !canEdit || adminSecurity.authSaving
                ) { picked in
                    selectedProvider = picked
                }
                .accessibilityIdentifier("team-social-oidc-provider")

                if !selectedProvider.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Work email domain (optional)"))
                        TextField(NBLocalization.text("acme.com"), text: $domainDraft)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .teamField()
                            .disabled(!canEdit || adminSecurity.authSaving)
                            .accessibilityIdentifier("team-social-oidc-domain")
                    }
                }

                if selectedProvider == "microsoft" {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Microsoft Entra Tenant ID (optional)"))
                        TextField(NBLocalization.text("common or tenant UUID"), text: $tenantDraft)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .teamField()
                            .disabled(!canEdit || adminSecurity.authSaving)
                            .accessibilityIdentifier("team-social-oidc-tenant")
                    }
                }

                if !oidc.discoveryUrl.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("OIDC discovery endpoint"))
                        HStack(spacing: 8) {
                            Text(verbatim: oidc.discoveryUrl)
                                .font(.system(.caption, design: .monospaced))
                                .foregroundColor(TeamSheetLook.detail)
                                .textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(8)
                                .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.background))
                            TeamButton(title: NBLocalization.text("Copy"), style: .secondary) {
                                UIPasteboard.general.string = oidc.discoveryUrl
                                onToast(NBLocalization.text("Discovery URL copied."))
                            }
                        }
                    }
                }

                TeamButton(
                    title: adminSecurity.authSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save sign-in settings"),
                    style: .primary,
                    disabled: !canEdit || adminSecurity.authSaving
                ) {
                    adminSecurity.saveSocialOIDC(
                        provider: selectedProvider,
                        domain: domainDraft,
                        tenantId: tenantDraft
                    ) { updated, err in
                        if let updated, err == nil {
                            selectedProvider = updated.socialOidc.provider
                            domainDraft = updated.socialOidc.domain
                            tenantDraft = updated.socialOidc.tenantId
                            onToast(NBLocalization.text("Social OIDC sign-in updated."))
                        }
                    }
                }
                .accessibilityIdentifier("team-social-oidc-save")

                TeamErrorText(text: adminSecurity.authError)
            }
        }
        .accessibilityIdentifier("team-social-oidc-section")
    }

    private var teamTwoFactorPolicyGroup: some View {
        let auth = adminSecurity.authState
        return TeamGroup(title: NBLocalization.text("Team two-factor authentication")) {
            if adminSecurity.authLoading && auth == nil {
                ProgressView().frame(maxWidth: .infinity).padding(16)
            } else if let auth {
                TeamRow(
                    title: NBLocalization.text("Require 2FA for all teammates"),
                    text: NBLocalization.text("Require a 6-digit authenticator app code (TOTP) when teammates sign in with a password.")
                ) {
                    Toggle(isOn: Binding(
                        get: { auth.requireTwoFactor },
                        set: { next in
                            adminSecurity.setRequireTwoFactor(next) { _, err in
                                if err == nil {
                                    onToast(next
                                        ? NBLocalization.text("Two-factor authentication is now required.")
                                        : NBLocalization.text("Two-factor requirement turned off."))
                                }
                            }
                        }
                    )) {
                        Text(auth.requireTwoFactor
                            ? NBLocalization.text("Required for team")
                            : NBLocalization.text("Optional for team"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || adminSecurity.authSaving)
                    .accessibilityIdentifier("team-require-2fa-toggle")

                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(verbatim: String(format: NBLocalization.text("%1$d of %2$d teammates enrolled"), auth.enrolledCount, auth.memberCount))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                            Spacer()
                        }
                        TeamAdminProgressBar(fraction: auth.enrolledFraction, tint: TeamAdminColors.positive)
                    }
                }

                ForEach(auth.teammates) { member in
                    TeamRowDivider()
                    HStack {
                        Text(verbatim: member.username)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                        Spacer()
                        TeamAdminBadge(
                            text: member.twoFactorEnabled ? NBLocalization.text("Enrolled") : NBLocalization.text("Not set up"),
                            color: member.twoFactorEnabled ? TeamAdminColors.positive : TeamAdminColors.warning,
                            symbol: member.twoFactorEnabled ? "checkmark.shield.fill" : "exclamationmark.triangle.fill"
                        )
                    }
                    .padding(14)
                }
            }
        }
        .accessibilityIdentifier("team-2fa-policy-section")
    }

    private var viewerTwoFactorGroup: some View {
        let auth = adminSecurity.authState
        let available = auth?.twoFactorAvailable ?? true
        let enabled = auth?.viewerTwoFactorEnabled ?? false
        let remaining = auth?.viewerRecoveryCodesRemaining ?? 0

        return TeamGroup(title: NBLocalization.text("Your authenticator app (2FA)")) {
            TeamRow(
                title: NBLocalization.text("Built-in TOTP authenticator"),
                text: NBLocalization.text("Works with Apple Passwords, 1Password, Authy, Google Authenticator, or any RFC 6238 TOTP app.")
            ) {
                if !available {
                    TeamNotice(
                        kind: .warning,
                        title: nil,
                        text: NBLocalization.text("Two-factor authentication isn't available on this server right now.")
                    )
                } else if !adminSecurity.confirmedRecoveryCodes.isEmpty {
                    recoveryCodesCard(adminSecurity.confirmedRecoveryCodes)
                } else if let enrollment = adminSecurity.pendingEnrollment {
                    enrollmentCard(enrollment)
                } else if enabled {
                    HStack(spacing: 8) {
                        TeamAdminBadge(
                            text: NBLocalization.text("2FA enabled"),
                            color: TeamAdminColors.positive,
                            symbol: "checkmark.shield.fill"
                        )
                        TeamAdminBadge(
                            text: String(format: NBLocalization.text("%d recovery codes left"), remaining),
                            color: TeamSheetLook.detail
                        )
                    }

                    if !showDisableForm {
                        TeamButton(title: NBLocalization.text("Disable 2FA"), style: .destructive) {
                            showDisableForm = true
                        }
                        .accessibilityIdentifier("team-2fa-disable-reveal")
                    } else {
                        VStack(alignment: .leading, spacing: 8) {
                            TeamFieldLabel(text: NBLocalization.text("Enter your current 6-digit code or a recovery code"))
                            TextField(NBLocalization.text("123456 or ABCD-1234"), text: $disableCode)
                                .textInputAutocapitalization(.characters)
                                .autocorrectionDisabled()
                                .teamField()
                                .accessibilityIdentifier("team-2fa-disable-code")
                            HStack(spacing: 10) {
                                TeamButton(
                                    title: adminSecurity.twoFactorBusy ? NBLocalization.text("Disabling...") : NBLocalization.text("Confirm disable"),
                                    style: .destructive,
                                    disabled: adminSecurity.twoFactorBusy
                                ) {
                                    adminSecurity.disableTwoFactor(code: disableCode) { err in
                                        if err == nil {
                                            disableCode = ""
                                            showDisableForm = false
                                            onToast(NBLocalization.text("Two-factor authentication disabled."))
                                        }
                                    }
                                }
                                .accessibilityIdentifier("team-2fa-disable-confirm")
                                TeamButton(title: NBLocalization.text("Cancel"), style: .secondary) {
                                    disableCode = ""
                                    showDisableForm = false
                                }
                            }
                        }
                    }
                } else {
                    TeamButton(
                        title: adminSecurity.twoFactorBusy ? NBLocalization.text("Starting...") : NBLocalization.text("Set up Authenticator App"),
                        style: .primary,
                        disabled: adminSecurity.twoFactorBusy
                    ) {
                        adminSecurity.startTwoFactorEnrollment()
                    }
                    .accessibilityIdentifier("team-2fa-start")
                }

                TeamErrorText(text: adminSecurity.twoFactorError)
            }
        }
        .accessibilityIdentifier("team-2fa-personal-section")
    }

    private func enrollmentCard(_ enrollment: TeamTwoFactorEnrollment) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if let qrImage = renderTOTPQRCode(enrollment.otpauthUri) {
                HStack {
                    Spacer()
                    Image(uiImage: qrImage)
                        .interpolation(.none)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 170, height: 170)
                        .padding(12)
                        .background(RoundedRectangle(cornerRadius: 10).fill(Color.white))
                    Spacer()
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                TeamFieldLabel(text: NBLocalization.text("Or enter this setup key manually"))
                HStack(spacing: 8) {
                    Text(verbatim: enrollment.secret)
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundColor(TeamSheetLook.text)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(8)
                        .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.background))
                    TeamButton(title: NBLocalization.text("Copy"), style: .secondary) {
                        UIPasteboard.general.string = enrollment.secret
                        onToast(NBLocalization.text("Authenticator secret copied."))
                    }
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                TeamFieldLabel(text: NBLocalization.text("Enter the 6-digit code from your app"))
                TextField(NBLocalization.text("123456"), text: $confirmCode)
                    .keyboardType(.numberPad)
                    .textContentType(.oneTimeCode)
                    .teamField()
                    .accessibilityIdentifier("team-2fa-confirm-code")
            }

            HStack(spacing: 10) {
                TeamButton(
                    title: adminSecurity.twoFactorBusy ? NBLocalization.text("Verifying...") : NBLocalization.text("Confirm & enable 2FA"),
                    style: .primary,
                    disabled: adminSecurity.twoFactorBusy
                ) {
                    adminSecurity.confirmTwoFactorEnrollment(code: confirmCode) { _, err in
                        if err == nil {
                            confirmCode = ""
                            onToast(NBLocalization.text("2FA enabled. Save your recovery codes."))
                        }
                    }
                }
                .accessibilityIdentifier("team-2fa-confirm-submit")
                TeamButton(title: NBLocalization.text("Cancel"), style: .secondary) {
                    confirmCode = ""
                    adminSecurity.cancelTwoFactorEnrollment()
                }
            }
        }
    }

    private func recoveryCodesCard(_ codes: [String]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            TeamNotice(
                kind: .accent,
                title: NBLocalization.text("Save your one-time recovery codes"),
                text: NBLocalization.text("These codes are shown once. Store them in a password manager in case you lose access to your authenticator app.")
            )
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                ForEach(codes, id: \.self) { code in
                    Text(verbatim: code)
                        .font(.system(.footnote, design: .monospaced))
                        .foregroundColor(TeamSheetLook.text)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                        .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.background))
                }
            }
            HStack(spacing: 10) {
                TeamButton(title: NBLocalization.text("Copy all codes"), style: .secondary) {
                    UIPasteboard.general.string = codes.joined(separator: "\n")
                    onToast(NBLocalization.text("Recovery codes copied."))
                }
                TeamButton(title: NBLocalization.text("I've saved these codes"), style: .primary) {
                    adminSecurity.dismissRecoveryCodes()
                }
            }
        }
    }
}

// MARK: - Section 4: Enterprise Compliance Suite

struct TeamComplianceSectionView: View {
    @ObservedObject var adminSecurity: TeamAdminSecurityModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var auditDays = 90
    @State private var siemEndpoint = ""
    @State private var siemToken = ""
    @State private var siemFormat: TeamSIEMFormat = .json
    @State private var siemEnabled = true
    @State private var ipAllowlistText = ""
    @State private var retentionDaysText = ""
    @State private var syncedFromOverview = false
    @State private var confirmingSIEMDelete = false

    private var eligible: Bool {
        adminSecurity.compliance?.enterpriseEligible ?? false
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            if adminSecurity.complianceLoading && adminSecurity.compliance == nil {
                ProgressView().frame(maxWidth: .infinity).padding(20)
            } else {
                if !eligible {
                    TeamNotice(
                        kind: .accent,
                        title: NBLocalization.text("Enterprise Compliance Suite"),
                        text: NBLocalization.text("Audit log CSV exports, SIEM audit streaming, teammate sign-in history, IP allowlists, data retention policies, and full team ZIP exports are included in Premium Team Enterprise.")
                    )
                }

                auditCSVGroup
                siemGroup
                signInHistoryGroup
                ipAllowlistGroup
                retentionGroup
                fullExportGroup
            }

            if let err = adminSecurity.complianceError {
                TeamErrorText(text: err)
            }
        }
        .onChange(of: adminSecurity.compliance) { _, fresh in
            guard let fresh, !syncedFromOverview else { return }
            syncDrafts(from: fresh)
        }
        .onAppear {
            if let fresh = adminSecurity.compliance, !syncedFromOverview {
                syncDrafts(from: fresh)
            }
        }
        .alert(
            Text(NBLocalization.text("Remove SIEM audit stream?")),
            isPresented: $confirmingSIEMDelete
        ) {
            Button(NBLocalization.text("Cancel"), role: .cancel) {}
            Button(NBLocalization.text("Remove"), role: .destructive) {
                adminSecurity.deleteSIEMStream { err in
                    if err == nil {
                        siemEndpoint = ""
                        siemToken = ""
                        siemEnabled = false
                        onToast(NBLocalization.text("SIEM stream removed."))
                    }
                }
            }
        } message: {
            Text(NBLocalization.text("Audit events will stop streaming to this SIEM endpoint immediately."))
        }
        .accessibilityIdentifier("team-compliance-section")
    }

    private func syncDrafts(from overview: TeamComplianceOverview) {
        syncedFromOverview = true
        siemEndpoint = overview.siem.endpointUrl
        siemFormat = overview.siem.format
        siemEnabled = overview.siem.configured ? overview.siem.enabled : true
        ipAllowlistText = overview.ipAllowlist.cidrs.joined(separator: "\n")
        retentionDaysText = overview.retention.retentionDays.map(String.init) ?? ""
    }

    private var auditCSVGroup: some View {
        TeamGroup(title: NBLocalization.text("Audit log CSV export")) {
            TeamRow(
                title: NBLocalization.text("Export team activity as CSV"),
                text: NBLocalization.text("Download timestamped team activity entries (UTC timestamp, action, actor, and JSON details) for compliance reviews.")
            ) {
                if !eligible { TeamEnterpriseBadge() }

                TeamChoice(
                    options: TeamAdminSecurityRules.auditCSVDayOptions.map { days in
                        (String(days), days == 3650 ? NBLocalization.text("All time") : String(format: NBLocalization.text("%d days"), days))
                    },
                    selected: String(auditDays),
                    disabled: !eligible
                ) { picked in
                    if let d = Int(picked) { auditDays = d }
                }

                TeamButton(title: NBLocalization.text("Export Audit Log CSV"), style: .secondary, disabled: !eligible) {
                    let path = TeamAdminSecurityRules.auditCSVExportPath(teamId: team.id, days: auditDays)
                    TeamPlansPresenter.openServerPage(path)
                }
                .accessibilityIdentifier("team-compliance-audit-csv-button")
            }
        }
    }

    private var siemGroup: some View {
        let siem = adminSecurity.compliance?.siem ?? TeamSIEMStreamConfig()
        return TeamGroup(title: NBLocalization.text("SIEM audit log streaming")) {
            TeamRow(
                title: NBLocalization.text("Stream audit events to your SIEM"),
                text: NBLocalization.text("Forward team audit events to Splunk, Datadog, Sentinel, or any public HTTPS collector in JSON or CEF format.")
            ) {
                if !eligible { TeamEnterpriseBadge() }

                VStack(alignment: .leading, spacing: 4) {
                    TeamFieldLabel(text: NBLocalization.text("Collector HTTPS endpoint"))
                    TextField("https://siem.example.com/ingest", text: $siemEndpoint)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                        .teamField()
                        .disabled(!eligible || adminSecurity.siemSaving)
                        .accessibilityIdentifier("team-siem-endpoint")
                }

                VStack(alignment: .leading, spacing: 4) {
                    TeamFieldLabel(text: NBLocalization.text("Bearer auth token (write-only, optional)"))
                    SecureField(
                        siem.tokenHint.isEmpty
                            ? NBLocalization.text("Paste bearer token")
                            : String(format: NBLocalization.text("Saved (%@) — leave blank to keep"), siem.tokenHint),
                        text: $siemToken
                    )
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .teamField()
                    .disabled(!eligible || adminSecurity.siemSaving)
                    .accessibilityIdentifier("team-siem-token")
                }

                TeamChoice(
                    options: TeamSIEMFormat.allCases.map { ($0.rawValue, $0.displayName) },
                    selected: siemFormat.rawValue,
                    disabled: !eligible || adminSecurity.siemSaving
                ) { picked in
                    siemFormat = TeamSIEMFormat(rawOrDefault: picked)
                }

                Toggle(isOn: $siemEnabled) {
                    Text(NBLocalization.text("Streaming enabled"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(!eligible || adminSecurity.siemSaving)

                if siem.configured {
                    TeamFlowLayout(spacing: 6) {
                        TeamAdminBadge(
                            text: String(format: NBLocalization.text("%d events sent"), siem.eventsSent),
                            color: TeamSheetLook.accent
                        )
                        if let status = siem.lastStatusCode {
                            TeamAdminBadge(
                                text: "HTTP \(status)",
                                color: (200..<300).contains(status) ? TeamAdminColors.positive : TeamSheetLook.refusal
                            )
                        }
                        if let sent = formatAdminEpoch(siem.lastSentAt) {
                            TeamAdminBadge(text: sent, color: TeamSheetLook.detail, symbol: "clock")
                        }
                    }
                    if !siem.lastError.isEmpty {
                        TeamErrorText(text: siem.lastError)
                    }
                }

                if let test = adminSecurity.lastSIEMTest {
                    TeamNotice(
                        kind: test.ok ? .info : .error,
                        title: nil,
                        text: test.ok
                            ? String(format: NBLocalization.text("Test event delivered (HTTP %d)."), test.statusCode ?? 200)
                            : String(format: NBLocalization.text("Test event failed: %@"), test.error)
                    )
                }

                TeamFlowLayout(spacing: 10) {
                    TeamButton(
                        title: adminSecurity.siemSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save SIEM stream"),
                        style: .primary,
                        disabled: !eligible || adminSecurity.siemSaving
                    ) {
                        adminSecurity.saveSIEMStream(
                            endpointUrl: siemEndpoint,
                            authToken: siemToken,
                            format: siemFormat,
                            enabled: siemEnabled
                        ) { _, err in
                            if err == nil {
                                siemToken = ""
                                onToast(NBLocalization.text("SIEM stream saved."))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-siem-save")

                    if siem.configured {
                        TeamButton(
                            title: adminSecurity.siemTesting ? NBLocalization.text("Sending...") : NBLocalization.text("Send test event"),
                            style: .secondary,
                            disabled: !eligible || adminSecurity.siemTesting
                        ) {
                            adminSecurity.testSIEMStream()
                        }
                        .accessibilityIdentifier("team-siem-test")

                        TeamButton(title: NBLocalization.text("Remove"), style: .destructive, disabled: !eligible || adminSecurity.siemSaving) {
                            confirmingSIEMDelete = true
                        }
                        .accessibilityIdentifier("team-siem-delete")
                    }
                }

                TeamErrorText(text: adminSecurity.siemError)
            }
        }
    }

    private var signInHistoryGroup: some View {
        TeamGroup(title: NBLocalization.text("Sign-in history")) {
            TeamRow(
                title: NBLocalization.text("Recent teammate sign-ins"),
                text: NBLocalization.text("Review sign-in method, IP address, user agent, and blocked attempts per teammate.")
            ) {
                if !eligible { TeamEnterpriseBadge() }

                if eligible {
                    Picker(NBLocalization.text("Teammate"), selection: Binding(
                        get: { adminSecurity.signInsFilterUserId },
                        set: { uid in
                            adminSecurity.loadSignInHistory(teamId: team.id, userId: uid, limit: 100)
                        }
                    )) {
                        Text(NBLocalization.text("All teammates")).tag(Optional<Int>.none)
                        ForEach(team.members) { member in
                            Text(verbatim: member.username).tag(Optional(member.userId))
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-sign-ins-filter")
                }
            }

            if eligible {
                if adminSecurity.signInsLoading && adminSecurity.signIns.isEmpty {
                    TeamRowDivider()
                    ProgressView().frame(maxWidth: .infinity).padding(16)
                } else if adminSecurity.signIns.isEmpty {
                    TeamRowDivider()
                    TeamDetailLine(text: NBLocalization.text("No sign-in events recorded yet.")).padding(14)
                } else {
                    ForEach(adminSecurity.signIns) { event in
                        TeamRowDivider()
                        signInEventRow(event)
                    }
                }
                if let err = adminSecurity.signInsError {
                    TeamRowDivider()
                    TeamErrorText(text: err).padding(14)
                }
            }
        }
    }

    private func signInEventRow(_ event: TeamSignInEventItem) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Text(verbatim: event.username)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                TeamAdminBadge(
                    text: event.success ? NBLocalization.text("Succeeded") : NBLocalization.text("Blocked"),
                    color: event.success ? TeamAdminColors.positive : TeamSheetLook.refusal,
                    symbol: event.success ? "checkmark.circle.fill" : "xmark.octagon.fill"
                )
            }
            TeamFlowLayout(spacing: 6) {
                TeamAdminBadge(text: TeamAdminSecurityRules.signInMethodLabel(event.method), color: TeamSheetLook.accent)
                if !event.ipAddress.isEmpty {
                    TeamAdminBadge(text: event.ipAddress, color: TeamSheetLook.detail, symbol: "network")
                }
                if !event.blockedReason.isEmpty {
                    TeamAdminBadge(text: event.blockedReason, color: TeamSheetLook.refusal)
                }
                if let ts = formatAdminEpoch(event.createdAt) {
                    TeamAdminBadge(text: ts, color: TeamSheetLook.detail, symbol: "clock")
                }
            }
            if !event.userAgent.isEmpty {
                Text(verbatim: event.userAgent)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .lineLimit(2)
            }
        }
        .padding(14)
    }

    private var ipAllowlistGroup: some View {
        let allowlist = adminSecurity.compliance?.ipAllowlist ?? TeamIPAllowlistConfig()
        return TeamGroup(title: NBLocalization.text("IP allowlist")) {
            TeamRow(
                title: NBLocalization.text("Restrict access by IPv4 / IPv6 CIDR"),
                text: NBLocalization.text("Enter one IP address or CIDR range per line (e.g. 203.0.113.0/24). Leave empty to allow all networks.")
            ) {
                if !eligible {
                    TeamEnterpriseBadge()
                } else {
                    TeamAdminBadge(
                        text: allowlist.enforced
                            ? String(format: NBLocalization.text("Enforced (%d ranges)"), allowlist.cidrs.count)
                            : NBLocalization.text("Not enforced"),
                        color: allowlist.enforced ? TeamAdminColors.positive : TeamSheetLook.detail
                    )
                }

                TeamTextEditor(
                    text: $ipAllowlistText,
                    placeholder: "203.0.113.0/24\n198.51.100.10",
                    height: 86
                )
                .disabled(!eligible || adminSecurity.ipAllowlistSaving)
                .opacity(eligible ? 1 : 0.55)
                .accessibilityIdentifier("team-ip-allowlist-editor")

                HStack(spacing: 10) {
                    TeamButton(
                        title: adminSecurity.ipAllowlistSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save allowlist"),
                        style: .primary,
                        disabled: !eligible || adminSecurity.ipAllowlistSaving
                    ) {
                        adminSecurity.saveIPAllowlist(rawText: ipAllowlistText) { updated, err in
                            if let updated, err == nil {
                                ipAllowlistText = updated.cidrs.joined(separator: "\n")
                                onToast(NBLocalization.text("IP allowlist updated."))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-ip-allowlist-save")

                    if eligible && !allowlist.cidrs.isEmpty {
                        TeamButton(title: NBLocalization.text("Clear"), style: .secondary, disabled: adminSecurity.ipAllowlistSaving) {
                            adminSecurity.saveIPAllowlist(rawText: "") { _, err in
                                if err == nil {
                                    ipAllowlistText = ""
                                    onToast(NBLocalization.text("IP allowlist cleared."))
                                }
                            }
                        }
                    }
                }

                TeamErrorText(text: adminSecurity.ipAllowlistError)
            }
        }
    }

    private var retentionGroup: some View {
        let retention = adminSecurity.compliance?.retention ?? TeamRetentionPolicyConfig()
        return TeamGroup(title: NBLocalization.text("Data retention policy")) {
            TeamRow(
                title: NBLocalization.text("Automatic pruning window"),
                text: NBLocalization.text("Automatically prune expired team audit logs, Ask AI history, digest sends, sign-in history, and transcripts after 30 to 3,650 days, or keep forever.")
            ) {
                if !eligible {
                    TeamEnterpriseBadge()
                } else {
                    TeamAdminBadge(
                        text: TeamAdminSecurityRules.formatRetentionLabel(retention.retentionDays),
                        color: TeamSheetLook.accent,
                        symbol: "calendar.badge.clock"
                    )
                }

                TeamFlowLayout(spacing: 6) {
                    ForEach(Array(TeamAdminSecurityRules.retentionPresets.enumerated()), id: \.offset) { _, preset in
                        let current = Int(retentionDaysText.trimmingCharacters(in: .whitespacesAndNewlines))
                        let selected = preset == nil ? retentionDaysText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty : current == preset
                        TeamAdminToggleChip(
                            title: TeamAdminSecurityRules.formatRetentionLabel(preset),
                            selected: selected,
                            disabled: !eligible || adminSecurity.retentionSaving
                        ) {
                            retentionDaysText = preset.map(String.init) ?? ""
                        }
                    }
                }

                HStack(spacing: 8) {
                    TextField(NBLocalization.text("Days (30–3650, blank = forever)"), text: $retentionDaysText)
                        .keyboardType(.numberPad)
                        .teamField()
                        .disabled(!eligible || adminSecurity.retentionSaving)
                        .accessibilityIdentifier("team-retention-days-field")

                    TeamButton(
                        title: adminSecurity.retentionSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save"),
                        style: .primary,
                        disabled: !eligible || adminSecurity.retentionSaving
                    ) {
                        let trimmed = retentionDaysText.trimmingCharacters(in: .whitespacesAndNewlines)
                        let parsedDays: Int?
                        if trimmed.isEmpty {
                            parsedDays = nil
                        } else if let n = Int(trimmed) {
                            parsedDays = n
                        } else {
                            parsedDays = -1
                        }
                        adminSecurity.saveRetentionPolicy(days: parsedDays) { updated, err in
                            if let updated, err == nil {
                                retentionDaysText = updated.retentionDays.map(String.init) ?? ""
                                onToast(NBLocalization.text("Data retention policy updated."))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-retention-save")
                }

                TeamErrorText(text: adminSecurity.retentionError)
            }
        }
    }

    private var fullExportGroup: some View {
        TeamGroup(title: NBLocalization.text("Full team export")) {
            TeamRow(
                title: NBLocalization.text("Download complete team archive (.zip)"),
                text: NBLocalization.text("Exports team metadata, groups, workspaces, folders OPML, audit log CSV, digests, saved searches, entity trackers, and sign-in history. Secrets, API keys, and personal feeds are strictly excluded.")
            ) {
                if !eligible { TeamEnterpriseBadge() }

                TeamButton(
                    title: NBLocalization.text("Download Full Team Export (.zip)"),
                    style: .secondary,
                    disabled: !eligible
                ) {
                    let path = TeamAdminSecurityRules.fullExportPath(teamId: team.id)
                    TeamPlansPresenter.openServerPage(path)
                }
                .accessibilityIdentifier("team-compliance-full-export-button")
            }
        }
    }
}
