//
//  TeamDigestsView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit
import WebKit

/// TeamDigestsView.swift: SwiftUI views for Step 20 ("Digests and reports", Section 14) on iOS and macOS Catalyst:
/// team branding & Enterprise-only White Label, scheduled email digests (builder, live preview, send now, open/click
/// stats), shared AI daily team briefing, weekly report viewer & PDF/Excel/CSV export links, and per-folder external
/// publishing (public read-only page, RSS/JSON feeds, and embeddable intranet widget with rotatable links).

// MARK: - Section Navigation & Entry Group (TeamDialogView.swift)

enum TeamDigestsSection: String, CaseIterable, Identifiable, Equatable {
    case all
    case branding
    case digests
    case briefing
    case report
    case publishing

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return NBLocalization.text("All")
        case .branding: return NBLocalization.text("Branding")
        case .digests: return NBLocalization.text("Email digests")
        case .briefing: return NBLocalization.text("Team briefing")
        case .report: return NBLocalization.text("Weekly report")
        case .publishing: return NBLocalization.text("Publishing")
        }
    }
}

/// Inline tab view rendered directly inside TeamDialogView.swift for `case .digests:` ("Digests & reports").
struct TeamDigestsInlineTab: View {
    @ObservedObject var digests: TeamDigestsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @State private var section: TeamDigestsSection = .all
    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            sectionBar
            if !team.isActive {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Digests, branding, briefings, and publishing settings are read-only until the team is active again.")
                )
            }
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }
            if section == .all || section == .branding {
                TeamBrandingSectionView(digests: digests, team: team, onToast: showToast)
            }
            if section == .all || section == .digests {
                TeamEmailDigestsSectionView(digests: digests, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .briefing {
                TeamBriefingSectionView(digests: digests, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .report {
                TeamWeeklyReportSectionView(digests: digests, team: team)
            }
            if section == .all || section == .publishing {
                TeamFolderPublishingSectionView(digests: digests, team: team, onToast: showToast)
            }
        }
        .accessibilityIdentifier("team-digests-inline-tab")
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamDigestsSection.allCases) { item in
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
                    .accessibilityIdentifier("team-digests-inline-section-\(item.rawValue)")
                }
            }
        }
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

/// Entry group shown inside TeamDialogView.swift (Members tab) leading to the full Digests & reports sheet.
struct TeamDigestsEntryGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    @State private var presentedSection: TeamDigestsSection?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Digests & reports")) {
            TeamRow(
                title: NBLocalization.text("Digests, briefings, reports & publishing"),
                text: NBLocalization.text("Configure team branding, scheduled email digests, daily AI team briefings, weekly exports, and per-folder public pages, feeds, and widgets.")
            ) {
                VStack(alignment: .leading, spacing: 8) {
                    navRow(NBLocalization.text("Branding & white label"), symbol: "paintbrush.fill", section: .branding)
                    navRow(NBLocalization.text("Scheduled email digests"), symbol: "envelope.fill", section: .digests)
                    navRow(NBLocalization.text("Daily AI team briefing"), symbol: "sparkles", section: .briefing)
                    navRow(NBLocalization.text("Weekly report & exports"), symbol: "chart.bar.doc.horizontal.fill", section: .report)
                    navRow(NBLocalization.text("Folder publishing"), symbol: "globe", section: .publishing)
                }
                TeamButton(title: NBLocalization.text("Open Digests & reports"), style: .secondary) {
                    presentedSection = .all
                }
                .padding(.top, 4)
                .accessibilityIdentifier("team-digests-open")
            }
        }
        .accessibilityIdentifier("team-digests-entry-group")
        .sheet(item: $presentedSection) { section in
            TeamDigestsSheetView(
                dialog: dialog,
                digests: dialog.digests,
                folders: dialog.folders,
                team: team,
                initialSection: section
            )
        }
    }

    private func navRow(_ title: String, symbol: String, section: TeamDigestsSection) -> some View {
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
        .accessibilityIdentifier("team-digests-jump-\(section.rawValue)")
    }
}

// MARK: - Main Digests & Reports Sheet

struct TeamDigestsSheetView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var digests: TeamDigestsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var section: TeamDigestsSection
    @State private var toastMessage: String?

    init(dialog: TeamDialogModel, digests: TeamDigestsModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, initialSection: TeamDigestsSection = .all) {
        self.dialog = dialog
        self.digests = digests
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
                        if !team.isActive {
                            TeamNotice(
                                kind: .warning,
                                title: nil,
                                text: NBLocalization.text("This team's plan has ended. Digests, branding, briefings, and publishing settings are read-only until the team is active again.")
                            )
                        }
                        if let toastMessage {
                            TeamNotice(kind: .info, title: nil, text: toastMessage)
                        }
                        if section == .all || section == .branding {
                            TeamBrandingSectionView(digests: digests, team: team, onToast: showToast)
                        }
                        if section == .all || section == .digests {
                            TeamEmailDigestsSectionView(digests: digests, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .briefing {
                            TeamBriefingSectionView(digests: digests, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .report {
                            TeamWeeklyReportSectionView(digests: digests, team: team)
                        }
                        if section == .all || section == .publishing {
                            TeamFolderPublishingSectionView(digests: digests, team: team, onToast: showToast)
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 700, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
                .refreshable {
                    digests.load(teamId: team.id)
                }
            }
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Digests & reports"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        digests.load(teamId: team.id)
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .foregroundColor(TeamSheetLook.accent)
                    .accessibilityLabel(Text(NBLocalization.text("Refresh")))
                }
            }
        }
        .task {
            digests.load(teamId: team.id)
            if folders.listing == nil { folders.loadListing() }
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamDigestsSection.allCases) { item in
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
                    .accessibilityIdentifier("team-digests-section-\(item.rawValue)")
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
        .background(TeamSheetLook.background)
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

// MARK: - Shared Helpers

private struct TeamDigestBadge: View {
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
        .background(Capsule().fill(color.opacity(0.13)))
    }
}

private struct TeamDigestModalShell<Content: View, Trailing: View>: View {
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

/// Sandboxed read-only HTML preview for digest emails (JavaScript disabled).
private struct TeamDigestHTMLPreviewView: UIViewRepresentable {
    let html: String

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.defaultWebpagePreferences.allowsContentJavaScript = false
        let webView = WKWebView(frame: .zero, configuration: config)
        webView.isOpaque = false
        webView.backgroundColor = .clear
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {
        webView.loadHTMLString(html, baseURL: nil)
    }
}

private func swatchColor(hex: String) -> Color {
    if let rgb = TeamDigestRules.parseHexRGB(hex) {
        return Color(red: rgb.red, green: rgb.green, blue: rgb.blue)
    }
    return TeamSheetLook.accent
}

// MARK: - Section 1: Branding & White Label

struct TeamBrandingSectionView: View {
    @ObservedObject var digests: TeamDigestsModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var logoUrl = ""
    @State private var accentColor = TeamDigestRules.defaultAccentColor
    @State private var senderName = ""
    @State private var whiteLabel = false
    @State private var localError: String?
    @State private var initialized = false

    private var saved: TeamBranding { digests.branding ?? TeamBranding() }
    private var canEdit: Bool { team.isActive && saved.canEdit }
    private var canToggleWhiteLabel: Bool { team.isActive && TeamDigestRules.canToggleWhiteLabel(saved) }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Branding & white label")) {
            if digests.brandingLoading && digests.branding == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else {
                TeamRow(
                    title: NBLocalization.text("Team logo"),
                    text: NBLocalization.text("Appears at the top of email digests, reports, public folder pages, and embed widgets.")
                ) {
                    if !saved.logoUrl.isEmpty, let url = URL(string: saved.logoUrl), !saved.logoUrl.hasPrefix("data:") {
                        AsyncImage(url: url) { image in
                            image.resizable().scaledToFit()
                        } placeholder: {
                            Color.clear
                        }
                        .frame(maxWidth: 180, maxHeight: 48, alignment: .leading)
                    }
                    TextField(NBLocalization.text("https://example.com/logo.png"), text: $logoUrl)
                        .teamField()
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .keyboardType(.URL)
                        .disabled(!canEdit || digests.brandingSaving)
                        .accessibilityIdentifier("team-branding-logo-url")
                    if !saved.logoUrl.isEmpty && canEdit {
                        TeamButton(
                            title: NBLocalization.text("Clear logo"),
                            style: .plain,
                            disabled: digests.brandingSaving
                        ) {
                            localError = nil
                            digests.saveBranding(clearLogo: true) { err in
                                if let err {
                                    localError = err
                                } else {
                                    logoUrl = ""
                                    onToast(NBLocalization.text("Logo cleared."))
                                }
                            }
                        }
                        .accessibilityIdentifier("team-branding-clear-logo")
                    }
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("Accent color"),
                    text: NBLocalization.text("Hex color (#RRGGBB) used for headers, buttons, and report accents.")
                ) {
                    HStack(spacing: 10) {
                        RoundedRectangle(cornerRadius: 8)
                            .fill(swatchColor(hex: accentColor))
                            .frame(width: 36, height: 36)
                            .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
                            .accessibilityHidden(true)
                        TextField(NBLocalization.text("#3B6B46"), text: $accentColor)
                            .teamField()
                            .textInputAutocapitalization(.characters)
                            .autocorrectionDisabled(true)
                            .disabled(!canEdit || digests.brandingSaving)
                            .accessibilityIdentifier("team-branding-accent-color")
                    }
                    HStack(spacing: 8) {
                        ForEach(TeamDigestRules.presetAccentColors, id: \.self) { preset in
                            Button {
                                accentColor = preset
                                localError = nil
                            } label: {
                                Circle()
                                    .fill(swatchColor(hex: preset))
                                    .frame(width: 24, height: 24)
                                    .overlay(
                                        Circle().stroke(
                                            accentColor.uppercased() == preset ? TeamSheetLook.text : TeamSheetLook.separator,
                                            lineWidth: accentColor.uppercased() == preset ? 2 : 1
                                        )
                                    )
                            }
                            .buttonStyle(.plain)
                            .disabled(!canEdit || digests.brandingSaving)
                            .accessibilityLabel(Text(verbatim: preset))
                        }
                    }
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("Custom sender name"),
                    text: NBLocalization.text("Display name for team digest and briefing emails (applied when White Label is active).")
                ) {
                    TextField(team.name, text: $senderName)
                        .teamField()
                        .disabled(!canEdit || digests.brandingSaving)
                        .accessibilityIdentifier("team-branding-sender-name")
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("White Label"),
                    text: NBLocalization.text("Remove NewsBlur logos, links, and footers from email digests, weekly reports, public pages, and widgets.")
                ) {
                    Toggle(isOn: $whiteLabel) {
                        HStack(spacing: 6) {
                            Text(NBLocalization.text("Enable White Label branding"))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.text)
                            TeamDigestBadge(
                                text: NBLocalization.text("Enterprise"),
                                color: saved.whiteLabelEligible ? TeamSheetLook.accent : TeamSheetLook.detail
                            )
                        }
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canToggleWhiteLabel || digests.brandingSaving)
                    .accessibilityIdentifier("team-branding-white-label-toggle")

                    if !saved.whiteLabelEligible {
                        TeamNotice(
                            kind: .info,
                            title: nil,
                            text: NBLocalization.text("White Label branding is available on Premium Team Enterprise. All active teammates can still customize the team logo, accent color, and sender name.")
                        )
                    }
                }

                if canEdit {
                    TeamRowDivider()
                    VStack(alignment: .leading, spacing: 8) {
                        TeamErrorText(text: localError ?? digests.brandingError)
                        TeamButton(
                            title: digests.brandingSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save branding"),
                            style: .primary,
                            disabled: digests.brandingSaving
                        ) {
                            save()
                        }
                        .accessibilityIdentifier("team-branding-save")
                    }
                    .padding(14)
                }
            }
        }
        .accessibilityIdentifier("team-branding-section")
        .onAppear { sync(force: !initialized) }
        .onChange(of: digests.branding) { _, _ in sync(force: true) }
    }

    private func sync(force: Bool) {
        guard force, let current = digests.branding else { return }
        initialized = true
        logoUrl = current.logoUrl
        accentColor = current.accentColor
        senderName = current.senderName
        whiteLabel = current.whiteLabel
    }

    private func save() {
        localError = nil
        let targetWhiteLabel: Bool? = saved.whiteLabelEligible ? whiteLabel : nil
        digests.saveBranding(
            logoUrl: logoUrl,
            clearLogo: false,
            accentColor: accentColor,
            senderName: senderName,
            whiteLabel: targetWhiteLabel
        ) { err in
            if let err {
                localError = err
            } else {
                onToast(NBLocalization.text("Branding saved."))
            }
        }
    }
}

// MARK: - Section 2: Scheduled Email Digests

struct TeamEmailDigestsSectionView: View {
    @ObservedObject var digests: TeamDigestsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var editingDraft: TeamDigestDraft?
    @State private var showingEditor = false
    @State private var statsDigest: TeamDigest?
    @State private var previewTitle = ""
    @State private var showingPreview = false
    @State private var deletingDigest: TeamDigest?
    @State private var sendingDigest: TeamDigest?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Scheduled email digests")) {
            if let notice = digests.lastSendNotice {
                TeamNotice(kind: .info, title: nil, text: notice)
                    .padding(14)
                TeamRowDivider()
            }

            if digests.digestsLoading && digests.digests.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if digests.digests.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Send scheduled email digests of a team folder to external stakeholders or teammates with open and click stats."))
                    .padding(14)
            } else {
                ForEach(Array(digests.digests.enumerated()), id: \.element.id) { index, digest in
                    if index > 0 { TeamRowDivider() }
                    digestRow(digest)
                }
            }

            if let error = digests.digestsError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }

            if team.isActive {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("New digest"), style: .secondary) {
                        if folders.listing == nil { folders.loadListing() }
                        editingDraft = TeamDigestDraft()
                        showingEditor = true
                    }
                    .accessibilityIdentifier("team-digest-add")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-email-digests-section")
        .sheet(isPresented: $showingEditor) {
            if let draft = editingDraft {
                TeamDigestEditorSheet(
                    initialDraft: draft,
                    digests: digests,
                    folders: folders,
                    team: team,
                    onSaved: { onToast(NBLocalization.text("Digest saved.")) }
                )
            }
        }
        .sheet(item: $statsDigest) { digest in
            TeamDigestStatsSheet(digest: digest, digests: digests)
        }
        .sheet(isPresented: $showingPreview) {
            TeamDigestPreviewSheet(title: previewTitle, digests: digests)
        }
        .alert(
            Text(verbatim: deletingDigest.map { String(format: NBLocalization.text("Remove %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingDigest != nil }, set: { if !$0 { deletingDigest = nil } }),
            presenting: deletingDigest
        ) { digest in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingDigest = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                digests.deleteDigest(digestId: digest.id) { err in
                    if err == nil { onToast(NBLocalization.text("Digest removed.")) }
                }
                deletingDigest = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Scheduled sends and recipient stats for this digest will be removed."))
        }
        .alert(
            Text(verbatim: sendingDigest.map { String(format: NBLocalization.text("Send %@ now?"), $0.name) } ?? ""),
            isPresented: Binding(get: { sendingDigest != nil }, set: { if !$0 { sendingDigest = nil } }),
            presenting: sendingDigest
        ) { digest in
            Button(NBLocalization.text("Cancel"), role: .cancel) { sendingDigest = nil }
            Button(NBLocalization.text("Send now")) {
                digests.sendDigest(digestId: digest.id) { _, err in
                    if err == nil { onToast(NBLocalization.text("Digest sent.")) }
                }
                sendingDigest = nil
            }
        } message: { digest in
            Text(verbatim: String(format: NBLocalization.text("This sends an issue immediately to %d active recipients."), digest.activeRecipientCount))
        }
    }

    private func digestRow(_ digest: TeamDigest) -> some View {
        let busy = digests.digestBusyIds.contains(digest.id)
        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 8) {
                Text(verbatim: digest.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(digest.enabled ? TeamSheetLook.text : TeamSheetLook.detail)
                Spacer(minLength: 4)
                if team.isActive {
                    Toggle(isOn: Binding(
                        get: { digest.enabled },
                        set: { _ in digests.toggleDigest(digest) }
                    )) { EmptyView() }
                    .labelsHidden()
                    .tint(TeamSheetLook.accent)
                    .disabled(busy)
                    .accessibilityLabel(Text(verbatim: digest.name))
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamDigestBadge(
                    text: TeamDigestRules.layoutLabel(digest.layout),
                    color: TeamSheetLook.accent,
                    symbol: "rectangle.grid.1x2.fill"
                )
                TeamDigestBadge(
                    text: TeamDigestRules.cadenceLabel(digest.cadence),
                    color: TeamSheetLook.detail,
                    symbol: "calendar"
                )
                TeamDigestBadge(
                    text: digest.folderTitle ?? NBLocalization.text("All team folders"),
                    color: TeamSheetLook.detail,
                    symbol: "folder.fill"
                )
                TeamDigestBadge(
                    text: String(format: NBLocalization.text("%d recipients"), digest.activeRecipientCount),
                    color: digest.activeRecipientCount > 0 ? TeamNotifyMark.color(.good) : TeamFolderLook.amber,
                    symbol: "person.2.fill"
                )
                if !digest.enabled {
                    TeamDigestBadge(text: NBLocalization.text("Paused"), color: TeamSheetLook.detail)
                }
            }

            TeamDetailLine(
                text: TeamDigestRules.scheduleSummary(
                    cadence: digest.cadence,
                    sendDay: digest.sendDay,
                    sendHour: digest.sendHour,
                    timezone: digest.timezone
                )
            )

            if let lastSentAt = digest.lastSentAt {
                TeamDetailLine(
                    text: String(
                        format: NBLocalization.text("Last sent %1$@ · %2$d sends"),
                        TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(lastSentAt))),
                        digest.sendCount
                    )
                )
            }

            TeamFlowLayout(spacing: 10) {
                if team.isActive {
                    TeamButton(title: NBLocalization.text("Send now"), style: .secondary, disabled: busy) {
                        sendingDigest = digest
                    }
                    .accessibilityIdentifier("team-digest-send-\(digest.id)")
                }
                TeamButton(title: NBLocalization.text("Stats"), style: .plain, disabled: busy) {
                    statsDigest = digest
                }
                .accessibilityIdentifier("team-digest-stats-\(digest.id)")
                TeamButton(title: NBLocalization.text("Preview"), style: .plain, disabled: busy) {
                    previewTitle = digest.name
                    showingPreview = true
                    digests.previewDigest(digestId: digest.id)
                }
                .accessibilityIdentifier("team-digest-preview-\(digest.id)")
                if team.isActive {
                    TeamButton(title: NBLocalization.text("Edit"), style: .plain, disabled: busy) {
                        if folders.listing == nil { folders.loadListing() }
                        editingDraft = TeamDigestDraft(digest: digest)
                        showingEditor = true
                    }
                    .accessibilityIdentifier("team-digest-edit-\(digest.id)")
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingDigest = digest
                    }
                    .accessibilityIdentifier("team-digest-delete-\(digest.id)")
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-digest-row-\(digest.id)")
    }
}

// MARK: - Digest Editor Sheet

struct TeamDigestEditorSheet: View {
    @ObservedObject var digests: TeamDigestsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamDigestDraft
    @State private var saving = false
    @State private var error: String?
    @State private var showingPreview = false

    init(initialDraft: TeamDigestDraft, digests: TeamDigestsModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.digests = digests
        self.folders = folders
        self.team = team
        self.onSaved = onSaved
    }

    var body: some View {
        TeamDigestModalShell(
            title: draft.digestId == nil ? NBLocalization.text("New email digest") : NBLocalization.text("Edit email digest")
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    basicsGroup
                    layoutGroup
                    scheduleGroup
                    recipientsGroup
                    optionsGroup

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }

                    HStack(spacing: 12) {
                        TeamButton(title: NBLocalization.text("Preview email"), style: .secondary, disabled: saving) {
                            showingPreview = true
                            digests.previewDigest(digestId: nil, draft: draft)
                        }
                        .accessibilityIdentifier("team-digest-editor-preview")
                        Spacer()
                        if let digestId = draft.digestId {
                            TeamButton(title: NBLocalization.text("Delete digest"), style: .destructive, disabled: saving) {
                                saving = true
                                digests.deleteDigest(digestId: digestId) { err in
                                    saving = false
                                    if let err { error = err } else { dismiss() }
                                }
                            }
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
        .sheet(isPresented: $showingPreview) {
            TeamDigestPreviewSheet(
                title: draft.name.isEmpty ? NBLocalization.text("Digest preview") : draft.name,
                digests: digests
            )
        }
    }

    private var basicsGroup: some View {
        TeamGroup(title: NBLocalization.text("Details")) {
            TeamRow(title: NBLocalization.text("Digest name")) {
                TextField(NBLocalization.text("e.g. Weekly Industry Roundup"), text: $draft.name)
                    .teamField()
                    .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Folder scope")) {
                let folderChoices = (folders.listing?.folders ?? []).compactMap { folder -> (id: Int, title: String)? in
                    guard let id = folder.folderId else { return nil }
                    let label = folder.isRoot || folder.title.isEmpty ? team.name : folder.title
                    return (id, label)
                }
                Picker(NBLocalization.text("Folder scope"), selection: $draft.folderId) {
                    Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                    ForEach(folderChoices, id: \.id) { folder in
                        Text(verbatim: folder.title).tag(Optional(folder.id))
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Intro note (optional)")) {
                TeamTextEditor(
                    text: $draft.introNote,
                    placeholder: NBLocalization.text("Short introduction shown above the stories"),
                    height: 74
                )
                .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Max stories")) {
                Stepper(value: $draft.maxStories, in: TeamDigestRules.minStories...TeamDigestRules.maxStories) {
                    Text(verbatim: String(format: NBLocalization.text("Up to %d stories per issue"), draft.maxStories))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .disabled(saving)
            }
        }
    }

    private var layoutGroup: some View {
        TeamGroup(title: NBLocalization.text("Layout")) {
            TeamRow(title: NBLocalization.text("Email style")) {
                TeamChoice(
                    options: TeamDigestLayout.allCases.map { ($0.rawValue, TeamDigestRules.layoutLabel($0)) },
                    selected: draft.layout.rawValue,
                    disabled: saving
                ) { picked in
                    if let layout = TeamDigestLayout(rawValue: picked) {
                        draft.layout = layout
                        if layout == .executive {
                            draft.includeAiSummary = true
                        }
                    }
                }
                TeamDetailLine(text: TeamDigestRules.layoutDescription(draft.layout))
            }
        }
    }

    private var scheduleGroup: some View {
        TeamGroup(title: NBLocalization.text("Schedule")) {
            TeamRow(title: NBLocalization.text("Cadence")) {
                TeamChoice(
                    options: TeamDigestCadence.allCases.map { ($0.rawValue, TeamDigestRules.cadenceLabel($0)) },
                    selected: draft.cadence.rawValue,
                    disabled: saving
                ) { picked in
                    if let cadence = TeamDigestCadence(rawValue: picked) {
                        draft.cadence = cadence
                    }
                }
            }

            if draft.cadence == .weekly {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Send day")) {
                    Picker(NBLocalization.text("Send day"), selection: $draft.sendDay) {
                        ForEach(0..<7, id: \.self) { day in
                            Text(verbatim: TeamDigestRules.weekdayLabel(day)).tag(day)
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .disabled(saving)
                }
            }

            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Send hour")) {
                Picker(NBLocalization.text("Send hour"), selection: $draft.sendHour) {
                    ForEach(0..<24, id: \.self) { hour in
                        Text(verbatim: TeamDigestRules.formatHour(hour)).tag(hour)
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }

            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Time zone")) {
                Picker(NBLocalization.text("Time zone"), selection: $draft.timezone) {
                    ForEach(TeamAlertRules.commonTimezones(including: draft.timezone), id: \.self) { tz in
                        Text(verbatim: tz).tag(tz)
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
        }
    }

    private var recipientsGroup: some View {
        let parsed = TeamDigestRules.parseRecipients(draft.recipientsText)
        return TeamGroup(title: NBLocalization.text("Recipients")) {
            TeamRow(
                title: NBLocalization.text("Email addresses"),
                text: NBLocalization.text("Separate with commas or new lines (external recipients allowed). Every email includes an RFC 8058 one-click unsubscribe link.")
            ) {
                TeamTextEditor(
                    text: $draft.recipientsText,
                    placeholder: NBLocalization.text("name@example.com"),
                    height: 92,
                    isEmail: true
                )
                .disabled(saving)
                TeamDetailLine(
                    text: String(format: NBLocalization.text("%d valid recipients"), parsed.recipients.count)
                )
            }
        }
    }

    private var optionsGroup: some View {
        TeamGroup(title: NBLocalization.text("Options")) {
            TeamRow(title: NBLocalization.text("AI executive summary")) {
                Toggle(isOn: Binding(
                    get: { draft.layout == .executive ? true : draft.includeAiSummary },
                    set: { draft.includeAiSummary = $0 }
                )) {
                    Text(NBLocalization.text("Include an AI-written overview at the top"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving || draft.layout == .executive)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Engagement tracking")) {
                Toggle(isOn: $draft.trackOpensClicks) {
                    Text(NBLocalization.text("Track email opens and story link clicks"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Status")) {
                Toggle(isOn: $draft.enabled) {
                    Text(NBLocalization.text("Scheduled sending enabled"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(saving)
            }
        }
    }

    private func save() {
        if let err = TeamDigestRules.validateDigest(draft: draft) {
            error = err
            return
        }
        saving = true
        error = nil
        digests.saveDigest(draft) { err in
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

// MARK: - Digest Preview Sheet

struct TeamDigestPreviewSheet: View {
    let title: String
    @ObservedObject var digests: TeamDigestsModel

    @State private var mode = "plain"

    var body: some View {
        TeamDigestModalShell(title: title, cancelTitle: NBLocalization.text("Done")) {
            EmptyView()
        } content: {
            if digests.previewLoading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let error = digests.previewError {
                VStack(alignment: .leading, spacing: 12) {
                    TeamNotice(kind: .error, title: nil, text: error)
                    Spacer()
                }
                .padding(16)
            } else if let preview = digests.preview {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        TeamChoice(
                            options: [
                                ("plain", NBLocalization.text("Plain text")),
                                ("html", NBLocalization.text("Formatted HTML")),
                            ],
                            selected: mode,
                            disabled: false
                        ) { mode = $0 }
                        Spacer()
                        TeamDigestBadge(
                            text: String(format: NBLocalization.text("%d stories"), preview.storyCount),
                            color: TeamSheetLook.accent
                        )
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 12)

                    if !preview.aiSummary.isEmpty {
                        TeamNotice(
                            kind: .accent,
                            title: NBLocalization.text("Executive summary"),
                            text: preview.aiSummary
                        )
                        .padding(.horizontal, 16)
                    }

                    if mode == "html" {
                        TeamDigestHTMLPreviewView(html: preview.html)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .background(Color.white)
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                            .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
                            .padding(.horizontal, 16)
                            .padding(.bottom, 16)
                    } else {
                        ScrollView {
                            Text(verbatim: preview.plain.isEmpty ? NBLocalization.text("No stories matched the digest window yet.") : preview.plain)
                                .font(.system(.footnote, design: .monospaced))
                                .foregroundColor(TeamSheetLook.text)
                                .textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(14)
                                .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
                                .padding(.horizontal, 16)
                                .padding(.bottom, 16)
                        }
                    }
                }
            }
        }
    }
}

// MARK: - Digest Open & Click Stats Sheet

struct TeamDigestStatsSheet: View {
    let digest: TeamDigest
    @ObservedObject var digests: TeamDigestsModel

    var body: some View {
        TeamDigestModalShell(
            title: String(format: NBLocalization.text("Stats: %@"), digest.name),
            cancelTitle: NBLocalization.text("Done")
        ) {
            Button {
                digests.loadDigestStats(digestId: digest.id)
            } label: {
                Image(systemName: "arrow.clockwise")
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(digests.statsLoading)
            .accessibilityLabel(Text(NBLocalization.text("Refresh stats")))
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    if digests.statsLoading && digests.stats == nil {
                        ProgressView()
                            .frame(maxWidth: .infinity)
                            .padding(.top, 36)
                    } else if let error = digests.statsError {
                        TeamNotice(kind: .error, title: nil, text: error)
                    } else if let stats = digests.stats {
                        if !stats.trackOpensClicks {
                            TeamNotice(
                                kind: .info,
                                title: nil,
                                text: NBLocalization.text("Open and click tracking is turned off for this digest.")
                            )
                        }

                        TeamGroup(title: NBLocalization.text("Recent sends")) {
                            if stats.sends.isEmpty {
                                TeamDetailLine(text: NBLocalization.text("No issues have been sent yet."))
                                    .padding(14)
                            } else {
                                ForEach(Array(stats.sends.enumerated()), id: \.element.id) { index, send in
                                    if index > 0 { TeamRowDivider() }
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(verbatim: send.subject.isEmpty ? stats.name : send.subject)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                            .foregroundColor(TeamSheetLook.text)
                                        if let sentAt = send.sentAt {
                                            TeamDetailLine(
                                                text: String(
                                                    format: NBLocalization.text("%1$@ · %2$d stories · %3$d recipients"),
                                                    TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(sentAt))),
                                                    send.storyCount,
                                                    send.recipientCount
                                                )
                                            )
                                        }
                                        Text(verbatim: TeamDigestRules.sendEngagementSummary(send))
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                            .foregroundColor(TeamSheetLook.accent)
                                    }
                                    .padding(14)
                                }
                            }
                        }

                        TeamGroup(title: NBLocalization.text("Recipients")) {
                            if stats.recipients.isEmpty {
                                TeamDetailLine(text: NBLocalization.text("No recipients added yet."))
                                    .padding(14)
                            } else {
                                ForEach(Array(stats.recipients.enumerated()), id: \.element.id) { index, recipient in
                                    if index > 0 { TeamRowDivider() }
                                    HStack(alignment: .top, spacing: 8) {
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(verbatim: recipient.displayLabel)
                                                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                                .foregroundColor(recipient.unsubscribed ? TeamSheetLook.detail : TeamSheetLook.text)
                                            if recipient.unsubscribed {
                                                TeamDigestBadge(text: NBLocalization.text("Unsubscribed"), color: TeamSheetLook.refusal)
                                            }
                                        }
                                        Spacer()
                                        Text(verbatim: String(format: NBLocalization.text("%1$d opens · %2$d clicks"), recipient.opens, recipient.clicks))
                                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                            .foregroundColor(TeamSheetLook.detail)
                                    }
                                    .padding(14)
                                }
                            }
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .task {
            digests.loadDigestStats(digestId: digest.id)
        }
    }
}

// MARK: - Section 3: Daily AI Team Briefing

struct TeamBriefingSectionView: View {
    @ObservedObject var digests: TeamDigestsModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var enabled = false
    @State private var folderIds: [Int] = []
    @State private var hour = 7
    @State private var timezone = TimeZone.current.identifier
    @State private var emailTeammates = false
    @State private var selectedBriefingId: Int?
    @State private var localError: String?
    @State private var initialized = false

    private var canEdit: Bool { team.isActive && (digests.briefingSettings?.canEdit ?? true) }

    private var activeBriefing: TeamBriefingIssue? {
        if let selectedBriefingId, let match = digests.briefings.first(where: { $0.id == selectedBriefingId }) {
            return match
        }
        return digests.latestBriefing ?? digests.briefings.first
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Daily AI team briefing")) {
            if digests.briefingLoading && digests.briefingSettings == nil && digests.briefings.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else {
                TeamRow(
                    title: NBLocalization.text("Shared daily summary"),
                    text: NBLocalization.text("One AI-written daily briefing across chosen team folders, readable in-app and optionally emailed to active teammates.")
                ) {
                    Toggle(isOn: $enabled) {
                        Text(NBLocalization.text("Generate daily team briefing"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || digests.briefingSaving)
                    .accessibilityIdentifier("team-briefing-enabled-toggle")

                    HStack(spacing: 14) {
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Delivery hour"))
                            Picker(NBLocalization.text("Delivery hour"), selection: $hour) {
                                ForEach(0..<24, id: \.self) { h in
                                    Text(verbatim: TeamDigestRules.formatHour(h)).tag(h)
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(!canEdit || digests.briefingSaving)
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            TeamFieldLabel(text: NBLocalization.text("Time zone"))
                            Picker(NBLocalization.text("Time zone"), selection: $timezone) {
                                ForEach(TeamAlertRules.commonTimezones(including: timezone), id: \.self) { tz in
                                    Text(verbatim: tz).tag(tz)
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(!canEdit || digests.briefingSaving)
                        }
                    }

                    Toggle(isOn: $emailTeammates) {
                        Text(NBLocalization.text("Email daily briefing to active teammates"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || digests.briefingSaving)

                    let folderChoices = (folders.listing?.folders ?? []).compactMap { folder -> (id: Int, title: String)? in
                        guard let id = folder.folderId else { return nil }
                        return (id, folder.isRoot || folder.title.isEmpty ? team.name : folder.title)
                    }
                    if !folderChoices.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            TeamFieldLabel(text: NBLocalization.text("Folders included (leave empty for all team folders)"))
                            TeamFlowLayout(spacing: 6) {
                                ForEach(folderChoices, id: \.id) { folder in
                                    let on = folderIds.contains(folder.id)
                                    Button {
                                        if on {
                                            folderIds.removeAll { $0 == folder.id }
                                        } else {
                                            folderIds = (folderIds + [folder.id]).sorted()
                                        }
                                    } label: {
                                        HStack(spacing: 5) {
                                            Text(verbatim: folder.title)
                                                .font(TeamSheetLook.font(on ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                                                .foregroundColor(on ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        }
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 5)
                                        .background(Capsule().fill(on ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                    }
                                    .buttonStyle(.plain)
                                    .disabled(!canEdit || digests.briefingSaving)
                                }
                            }
                        }
                    }

                    TeamErrorText(text: localError ?? digests.briefingError)

                    if canEdit {
                        HStack(spacing: 10) {
                            TeamButton(
                                title: digests.briefingSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save settings"),
                                style: .primary,
                                disabled: digests.briefingSaving
                            ) {
                                saveSettings()
                            }
                            .accessibilityIdentifier("team-briefing-save")

                            TeamButton(
                                title: digests.briefingGenerating ? NBLocalization.text("Generating...") : NBLocalization.text("Generate now"),
                                style: .secondary,
                                disabled: digests.briefingGenerating
                            ) {
                                localError = nil
                                digests.generateBriefing { issue, err in
                                    if let err {
                                        localError = err
                                    } else {
                                        selectedBriefingId = issue?.id
                                        onToast(NBLocalization.text("Daily team briefing generated."))
                                    }
                                }
                            }
                            .accessibilityIdentifier("team-briefing-generate")
                        }
                    }
                }

                if let briefing = activeBriefing {
                    TeamRowDivider()
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(spacing: 6) {
                            Text(verbatim: briefing.title)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                            Spacer()
                            TeamDigestBadge(
                                text: String(format: NBLocalization.text("%d stories"), briefing.storyCount),
                                color: TeamSheetLook.accent
                            )
                        }

                        Text(verbatim: briefing.plainSummary)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)

                        ForEach(briefing.sections) { sec in
                            VStack(alignment: .leading, spacing: 4) {
                                Text(verbatim: sec.folderTitle)
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.accent)
                                ForEach(sec.stories.prefix(5)) { story in
                                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                                        Text(verbatim: "•")
                                            .foregroundColor(TeamSheetLook.detail)
                                            .accessibilityHidden(true)
                                        if let url = URL(string: story.permalink), !story.permalink.isEmpty {
                                            Link(destination: url) {
                                                Text(verbatim: "\(story.title) (\(story.feedTitle))")
                                                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                                    .foregroundColor(TeamSheetLook.text)
                                                    .multilineTextAlignment(.leading)
                                            }
                                        } else {
                                            Text(verbatim: "\(story.title) (\(story.feedTitle))")
                                                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                                .foregroundColor(TeamSheetLook.text)
                                        }
                                    }
                                }
                            }
                            .padding(.top, 2)
                        }
                    }
                    .padding(14)
                }

                if digests.briefings.count > 1 {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Past briefings")) {
                        TeamFlowLayout(spacing: 6) {
                            ForEach(digests.briefings) { item in
                                let selected = item.id == activeBriefing?.id
                                Button {
                                    selectedBriefingId = item.id
                                } label: {
                                    Text(verbatim: item.date)
                                        .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                                        .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 5)
                                        .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }
            }
        }
        .accessibilityIdentifier("team-briefing-section")
        .onAppear { sync(force: !initialized) }
        .onChange(of: digests.briefingSettings) { _, _ in sync(force: true) }
    }

    private func sync(force: Bool) {
        guard force, let settings = digests.briefingSettings else { return }
        initialized = true
        enabled = settings.enabled
        folderIds = settings.folderIds
        hour = settings.hour
        timezone = settings.timezone
        emailTeammates = settings.emailTeammates
    }

    private func saveSettings() {
        localError = nil
        let updated = TeamBriefingSettings(
            enabled: enabled,
            folderIds: folderIds,
            hour: hour,
            timezone: timezone,
            emailTeammates: emailTeammates,
            canEdit: canEdit
        )
        digests.saveBriefingSettings(updated) { err in
            if let err {
                localError = err
            } else {
                onToast(NBLocalization.text("Briefing settings saved."))
            }
        }
    }
}

// MARK: - Section 4: Weekly Report & Exports

struct TeamWeeklyReportSectionView: View {
    @ObservedObject var digests: TeamDigestsModel
    let team: TeamDialogTeam

    var body: some View {
        TeamGroup(title: NBLocalization.text("Weekly report")) {
            TeamRow(title: NBLocalization.text("Reporting window")) {
                TeamChoice(
                    options: TeamDigestRules.reportDayOptions.map { days in
                        (String(days), String(format: NBLocalization.text("%d days"), days))
                    },
                    selected: String(digests.weeklyReportDays),
                    disabled: digests.weeklyReportLoading
                ) { picked in
                    if let days = Int(picked) {
                        digests.loadWeeklyReport(teamId: team.id, days: days)
                    }
                }
                .accessibilityIdentifier("team-weekly-report-days")

                if let report = digests.weeklyReport {
                    HStack(spacing: 8) {
                        TeamDetailLine(text: "\(report.periodStart) – \(report.periodEnd)")
                        if report.branding.whiteLabel {
                            TeamDigestBadge(text: NBLocalization.text("White Label"), color: TeamSheetLook.accent)
                        }
                    }
                }

                TeamFlowLayout(spacing: 8) {
                    ForEach(TeamWeeklyReportFormat.allCases) { format in
                        TeamButton(
                            title: String(format: NBLocalization.text("Export %@"), TeamDigestRules.reportFormatLabel(format)),
                            style: .secondary
                        ) {
                            let path = TeamDigestRules.weeklyReportExportPath(
                                teamId: team.id,
                                format: format,
                                days: digests.weeklyReport?.days ?? digests.weeklyReportDays
                            )
                            TeamPlansPresenter.openServerPage(path)
                        }
                        .accessibilityIdentifier("team-weekly-report-export-\(format.rawValue)")
                    }
                }
            }

            if digests.weeklyReportLoading && digests.weeklyReport == nil {
                TeamRowDivider()
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if let error = digests.weeklyReportError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            } else if let report = digests.weeklyReport {
                TeamRowDivider()
                summaryGrid(report.summary)

                if !report.folders.isEmpty {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Folder breakdown")) {
                        VStack(alignment: .leading, spacing: 8) {
                            ForEach(report.folders) { folder in
                                VStack(alignment: .leading, spacing: 2) {
                                    HStack {
                                        Text(verbatim: folder.title)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                            .foregroundColor(TeamSheetLook.text)
                                        Spacer()
                                        Text(verbatim: TeamDigestRules.formatRate(folder.readPct))
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                            .foregroundColor(TeamSheetLook.accent)
                                    }
                                    TeamDetailLine(
                                        text: String(
                                            format: NBLocalization.text("%1$d feeds · %2$d received · %3$d read"),
                                            folder.feedCount,
                                            folder.storiesReceived,
                                            folder.storiesRead
                                        )
                                    )
                                }
                            }
                        }
                    }
                }

                if !report.topFeeds.isEmpty {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Top feeds")) {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(report.topFeeds.prefix(5)) { feed in
                                HStack {
                                    Text(verbatim: feed.title)
                                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                        .foregroundColor(TeamSheetLook.text)
                                        .lineLimit(1)
                                    Spacer()
                                    TeamDetailLine(text: String(format: NBLocalization.text("%d stories"), feed.stories))
                                }
                            }
                        }
                    }
                }

                if !report.teammates.isEmpty {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Teammate activity")) {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(report.teammates) { mate in
                                HStack {
                                    Text(verbatim: mate.username)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                        .foregroundColor(TeamSheetLook.text)
                                    Spacer()
                                    TeamDetailLine(
                                        text: String(
                                            format: NBLocalization.text("%1$d actions · %2$d saves · %3$d comments"),
                                            mate.actions,
                                            mate.saves,
                                            mate.comments
                                        )
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
        .accessibilityIdentifier("team-weekly-report-section")
    }

    private func summaryGrid(_ s: TeamWeeklyReport.Summary) -> some View {
        let items: [(String, String)] = [
            (NBLocalization.text("Stories received"), "\(s.storiesReceived)"),
            (NBLocalization.text("Stories read"), "\(s.storiesRead) (\(TeamDigestRules.formatRate(s.readPct)))"),
            (NBLocalization.text("Folders"), "\(s.folders)"),
            (NBLocalization.text("Feeds"), "\(s.feeds)"),
            (NBLocalization.text("Teammates"), "\(s.teammates)"),
            (NBLocalization.text("Broken feeds"), "\(s.brokenFeedAlerts)"),
            (NBLocalization.text("Digests sent"), "\(s.digestsSent)"),
            (NBLocalization.text("Digest opens / clicks"), "\(s.digestOpens) / \(s.digestClicks)"),
        ]
        return LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], alignment: .leading, spacing: 10) {
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: item.0)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                    Text(verbatim: item.1)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            }
        }
        .padding(14)
    }
}

// MARK: - Section 5: Per-Folder Publishing

struct TeamFolderPublishingSectionView: View {
    @ObservedObject var digests: TeamDigestsModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var selectedFolderId: Int?
    @State private var draft: TeamFolderPublish?
    @State private var rotatingSurface: TeamPublishSurface?
    @State private var localError: String?

    private var currentSaved: TeamFolderPublish? {
        if let selectedFolderId, let found = digests.folderPublishes.first(where: { $0.folderId == selectedFolderId }) {
            return found
        }
        return digests.folderPublishes.first
    }

    private var canEdit: Bool { team.isActive && (currentSaved?.canEdit ?? true) }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Folder publishing")) {
            TeamNotice(kind: .info, title: NBLocalization.text("Privacy boundary"), text: TeamDigestRules.publishingPrivacyNote)
                .padding(14)

            TeamRowDivider()

            if digests.publishesLoading && digests.folderPublishes.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if digests.folderPublishes.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Create a team folder first to publish a public page, RSS/JSON feed, or embed widget."))
                    .padding(14)
            } else {
                TeamRow(title: NBLocalization.text("Folder")) {
                    Picker(
                        NBLocalization.text("Folder"),
                        selection: Binding(
                            get: { currentSaved?.folderId ?? 0 },
                            set: { nextId in
                                selectedFolderId = nextId
                                localError = nil
                                if let match = digests.folderPublishes.first(where: { $0.folderId == nextId }) {
                                    draft = match
                                }
                            }
                        )
                    ) {
                        ForEach(digests.folderPublishes) { pub in
                            let label = pub.activeSurfaceCount > 0
                                ? "\(pub.folderTitle) (\(pub.activeSurfaceCount))"
                                : pub.folderTitle
                            Text(verbatim: label).tag(pub.folderId)
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-publish-folder-picker")
                }

                if let activeDraft = draft ?? currentSaved {
                    let busy = digests.publishBusyFolderIds.contains(activeDraft.folderId)
                    TeamRowDivider()
                    publicPageRow(activeDraft, busy: busy)
                    TeamRowDivider()
                    feedsRow(activeDraft, busy: busy)
                    TeamRowDivider()
                    widgetRow(activeDraft, busy: busy)

                    if let err = localError ?? digests.publishesError {
                        TeamRowDivider()
                        TeamErrorText(text: err)
                            .padding(14)
                    }

                    if canEdit {
                        TeamRowDivider()
                        HStack {
                            TeamButton(
                                title: busy ? NBLocalization.text("Saving...") : NBLocalization.text("Save publishing settings"),
                                style: .primary,
                                disabled: busy
                            ) {
                                save(activeDraft)
                            }
                            .accessibilityIdentifier("team-publish-save")
                            Spacer()
                        }
                        .padding(14)
                    }
                }
            }
        }
        .accessibilityIdentifier("team-folder-publishing-section")
        .onAppear { syncDraft(force: draft == nil) }
        .onChange(of: digests.folderPublishes) { _, _ in syncDraft(force: true) }
        .alert(
            Text(verbatim: rotatingSurface.map { String(format: NBLocalization.text("Rotate %@ link?"), TeamDigestRules.publishSurfaceLabel($0)) } ?? ""),
            isPresented: Binding(get: { rotatingSurface != nil }, set: { if !$0 { rotatingSurface = nil } }),
            presenting: rotatingSurface
        ) { surface in
            Button(NBLocalization.text("Cancel"), role: .cancel) { rotatingSurface = nil }
            Button(NBLocalization.text("Rotate link"), role: .destructive) {
                if let folderId = (draft ?? currentSaved)?.folderId {
                    digests.rotateFolderPublish(folderId: folderId, surface: surface) { err in
                        if let err {
                            localError = err
                        } else {
                            onToast(NBLocalization.text("Link rotated. Old URLs stopped working immediately."))
                        }
                    }
                }
                rotatingSurface = nil
            }
        } message: { _ in
            Text(NBLocalization.text("The previous URL stops working immediately. Update any links or embeds that use it."))
        }
    }

    private func publicPageRow(_ current: TeamFolderPublish, busy: Bool) -> some View {
        TeamRow(
            title: NBLocalization.text("Public read-only page"),
            text: NBLocalization.text("Share an unguessable public webpage of recent stories from this folder.")
        ) {
            Toggle(isOn: binding(\.publicPageEnabled, fallback: current)) {
                Text(NBLocalization.text("Enable public page"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
            }
            .tint(TeamSheetLook.accent)
            .disabled(!canEdit || busy)
            .accessibilityIdentifier("team-publish-public-page-toggle")

            if current.publicPageEnabled {
                TeamFieldLabel(text: NBLocalization.text("Page title (optional)"))
                TextField(current.folderTitle, text: binding(\.publicPageTitle, fallback: current))
                    .teamField()
                    .disabled(!canEdit || busy)

                TeamFieldLabel(text: NBLocalization.text("Description (optional)"))
                TextField(NBLocalization.text("Short description shown under the page title"),
                          text: binding(\.publicPageDescription, fallback: current))
                    .teamField()
                    .disabled(!canEdit || busy)

                if let url = current.publicPageUrl {
                    copyableBox(label: NBLocalization.text("Public page URL"), value: url, openable: true)
                    if canEdit {
                        TeamButton(title: NBLocalization.text("Rotate public page link"), style: .plain, disabled: busy) {
                            rotatingSurface = .publicPage
                        }
                    }
                } else {
                    TeamDetailLine(text: NBLocalization.text("Save to generate the public page link."))
                }
            }
        }
    }

    private func feedsRow(_ current: TeamFolderPublish, busy: Bool) -> some View {
        TeamRow(
            title: NBLocalization.text("RSS & JSON feeds"),
            text: NBLocalization.text("Publish standard RSS 2.0 and JSON Feed 1.1 URLs for this folder.")
        ) {
            Toggle(isOn: binding(\.feedEnabled, fallback: current)) {
                Text(NBLocalization.text("Enable RSS & JSON feeds"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
            }
            .tint(TeamSheetLook.accent)
            .disabled(!canEdit || busy)
            .accessibilityIdentifier("team-publish-feed-toggle")

            if current.feedEnabled {
                if let rss = current.rssUrl {
                    copyableBox(label: NBLocalization.text("RSS 2.0 URL"), value: rss, openable: true)
                }
                if let json = current.jsonUrl {
                    copyableBox(label: NBLocalization.text("JSON Feed 1.1 URL"), value: json, openable: true)
                }
                if current.rssUrl != nil && canEdit {
                    TeamButton(title: NBLocalization.text("Rotate feed links"), style: .plain, disabled: busy) {
                        rotatingSurface = .feed
                    }
                } else if current.rssUrl == nil {
                    TeamDetailLine(text: NBLocalization.text("Save to generate the RSS and JSON feed links."))
                }
            }
        }
    }

    private func widgetRow(_ current: TeamFolderPublish, busy: Bool) -> some View {
        TeamRow(
            title: NBLocalization.text("Embeddable intranet widget"),
            text: NBLocalization.text("Embed recent folder stories inside Notion, Confluence, SharePoint, or internal portals.")
        ) {
            Toggle(isOn: binding(\.widgetEnabled, fallback: current)) {
                Text(NBLocalization.text("Enable embed widget"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
            }
            .tint(TeamSheetLook.accent)
            .disabled(!canEdit || busy)
            .accessibilityIdentifier("team-publish-widget-toggle")

            if current.widgetEnabled {
                TeamFieldLabel(text: NBLocalization.text("Widget theme"))
                TeamChoice(
                    options: TeamWidgetTheme.allCases.map { ($0.rawValue, TeamDigestRules.widgetThemeLabel($0)) },
                    selected: current.widgetTheme.rawValue,
                    disabled: !canEdit || busy
                ) { picked in
                    if let theme = TeamWidgetTheme(rawValue: picked) {
                        var copy = draft ?? current
                        copy.widgetTheme = theme
                        draft = copy
                    }
                }

                Stepper(value: binding(\.widgetMaxStories, fallback: current),
                        in: TeamDigestRules.minStories...TeamDigestRules.maxStories) {
                    Text(verbatim: String(format: NBLocalization.text("Max stories: %d"), current.widgetMaxStories))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .disabled(!canEdit || busy)

                Toggle(isOn: binding(\.widgetShowSummaries, fallback: current)) {
                    Text(NBLocalization.text("Show story summaries"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .disabled(!canEdit || busy)

                if let widgetUrl = current.widgetUrl {
                    copyableBox(label: NBLocalization.text("Widget URL"), value: widgetUrl, openable: true)
                }
                if let iframe = current.iframeSnippet {
                    copyableBox(label: NBLocalization.text("Iframe embed snippet"), value: iframe, openable: false)
                }
                if let script = current.scriptSnippet {
                    copyableBox(label: NBLocalization.text("Script embed snippet"), value: script, openable: false)
                }
                if current.widgetUrl != nil && canEdit {
                    TeamButton(title: NBLocalization.text("Rotate widget link"), style: .plain, disabled: busy) {
                        rotatingSurface = .widget
                    }
                } else if current.widgetUrl == nil {
                    TeamDetailLine(text: NBLocalization.text("Save to generate the widget URL and embed snippets."))
                }
            }
        }
    }

    private func copyableBox(label: String, value: String, openable: Bool) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            TeamFieldLabel(text: label)
            Text(verbatim: value)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(TeamSheetLook.text)
                .textSelection(.enabled)
                .lineLimit(3)
                .environment(\.layoutDirection, .leftToRight)
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            HStack(spacing: 10) {
                TeamButton(title: NBLocalization.text("Copy"), style: .secondary) {
                    UIPasteboard.general.string = value
                    onToast(NBLocalization.text("Copied to clipboard."))
                }
                if openable, let url = URL(string: value) {
                    TeamButton(title: NBLocalization.text("Open"), style: .plain) {
                        UIApplication.shared.open(url)
                    }
                }
            }
        }
    }

    private func binding<Value>(_ keyPath: WritableKeyPath<TeamFolderPublish, Value>,
                                fallback: TeamFolderPublish) -> Binding<Value> {
        Binding(
            get: { (draft ?? fallback)[keyPath: keyPath] },
            set: { next in
                var copy = draft ?? fallback
                copy[keyPath: keyPath] = next
                draft = copy
            }
        )
    }

    private func syncDraft(force: Bool) {
        guard force, let saved = currentSaved else { return }
        selectedFolderId = saved.folderId
        draft = saved
    }

    private func save(_ current: TeamFolderPublish) {
        localError = nil
        digests.saveFolderPublish(current) { err in
            if let err {
                localError = err
            } else {
                onToast(NBLocalization.text("Publishing settings saved."))
            }
        }
    }
}
