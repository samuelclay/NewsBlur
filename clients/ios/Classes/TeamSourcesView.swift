//
//  TeamSourcesView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamSourcesView.swift: SwiftUI views for Step 21 ("Sources", Section 15) on iOS and macOS Catalyst:
/// team library & flat-team site suggestions, team newsletter addresses, page change watchers & shared web feeds,
/// curated starter folders & folder-based suggested sites, Google Alerts & OPML import/export, and
/// Reddit/YouTube/podcast quick source adder & team-searchable transcripts.

// MARK: - Section Navigation & Entry Group (TeamDialogView.swift)

enum TeamSourcesSection: String, CaseIterable, Identifiable, Equatable {
    case all
    case library
    case newsletters
    case watchers
    case starters
    case imports
    case media

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return NBLocalization.text("All")
        case .library: return NBLocalization.text("Library")
        case .newsletters: return NBLocalization.text("Newsletters")
        case .watchers: return NBLocalization.text("Watchers")
        case .starters: return NBLocalization.text("Starters")
        case .imports: return NBLocalization.text("Imports")
        case .media: return NBLocalization.text("Media")
        }
    }
}

/// Inline tab view rendered directly inside TeamDialogView.swift for `case .sources:` ("Sources").
struct TeamSourcesInlineTab: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @State private var section: TeamSourcesSection = .all
    @State private var toastMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            sectionBar
            if !team.isActive {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Team sources are read-only until the team is active again.")
                )
            }
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }
            if section == .all || section == .library {
                TeamLibrarySectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .newsletters {
                TeamNewslettersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .watchers {
                TeamWatchersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .starters {
                TeamStartersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .imports {
                TeamImportsSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
            if section == .all || section == .media {
                TeamMediaTranscriptsSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
            }
        }
        .accessibilityIdentifier("team-sources-inline-tab")
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamSourcesSection.allCases) { item in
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
                    .accessibilityIdentifier("team-sources-inline-section-\(item.rawValue)")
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

/// Entry group shown inside TeamDialogView.swift (Members tab) leading to the full Sources sheet.
struct TeamSourcesEntryGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    @State private var presentedSection: TeamSourcesSection?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Sources")) {
            TeamRow(
                title: NBLocalization.text("Library, newsletters, watchers, starters & media"),
                text: NBLocalization.text("Browse the team library and suggestions, manage team newsletter addresses, watch pages for changes, install starter folders, import Google Alerts or OPML, and search media transcripts.")
            ) {
                VStack(alignment: .leading, spacing: 8) {
                    navRow(NBLocalization.text("Team library & suggestions"), symbol: "books.vertical.fill", section: .library)
                    navRow(NBLocalization.text("Team newsletter addresses"), symbol: "envelope.badge.fill", section: .newsletters)
                    navRow(NBLocalization.text("Page watchers & web feeds"), symbol: "eye.fill", section: .watchers)
                    navRow(NBLocalization.text("Starter folders & suggestions"), symbol: "sparkles.rectangle.stack.fill", section: .starters)
                    navRow(NBLocalization.text("Google Alerts & OPML"), symbol: "arrow.up.arrow.down.doc.fill", section: .imports)
                    navRow(NBLocalization.text("Media sources & transcripts"), symbol: "waveform.and.magnifyingglass", section: .media)
                }
                TeamButton(title: NBLocalization.text("Open Sources"), style: .secondary) {
                    presentedSection = .all
                }
                .padding(.top, 4)
                .accessibilityIdentifier("team-sources-open")
            }
        }
        .accessibilityIdentifier("team-sources-entry-group")
        .sheet(item: $presentedSection) { section in
            TeamSourcesSheetView(
                dialog: dialog,
                sources: dialog.sources,
                folders: dialog.folders,
                team: team,
                initialSection: section
            )
        }
    }

    private func navRow(_ title: String, symbol: String, section: TeamSourcesSection) -> some View {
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
        .accessibilityIdentifier("team-sources-jump-\(section.rawValue)")
    }
}

// MARK: - Main Sources Sheet

struct TeamSourcesSheetView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var section: TeamSourcesSection
    @State private var toastMessage: String?

    init(dialog: TeamDialogModel, sources: TeamSourcesModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, initialSection: TeamSourcesSection = .all) {
        self.dialog = dialog
        self.sources = sources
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
                                text: NBLocalization.text("This team's plan has ended. Team sources are read-only until the team is active again.")
                            )
                        }
                        if let toastMessage {
                            TeamNotice(kind: .info, title: nil, text: toastMessage)
                        }
                        if section == .all || section == .library {
                            TeamLibrarySectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .newsletters {
                            TeamNewslettersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .watchers {
                            TeamWatchersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .starters {
                            TeamStartersSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .imports {
                            TeamImportsSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                        if section == .all || section == .media {
                            TeamMediaTranscriptsSectionView(sources: sources, folders: folders, team: team, onToast: showToast)
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 700, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
                .refreshable {
                    sources.load(teamId: team.id)
                    folders.loadListing()
                }
            }
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Sources"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        sources.load(teamId: team.id)
                        folders.loadListing()
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .foregroundColor(TeamSheetLook.accent)
                    .accessibilityLabel(Text(NBLocalization.text("Refresh")))
                }
            }
        }
        .task {
            sources.load(teamId: team.id)
            if folders.listing == nil { folders.loadListing() }
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamSourcesSection.allCases) { item in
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
                    .accessibilityIdentifier("team-sources-section-\(item.rawValue)")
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

// MARK: - Shared Helpers

private struct TeamSourceBadge: View {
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

private struct TeamSourceModalShell<Content: View, Trailing: View>: View {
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

private struct TeamFolderOption: Identifiable, Equatable {
    let id: Int
    let title: String
}

@MainActor private func teamFolderOptions(from folders: TeamFoldersModel, team: TeamDialogTeam) -> [TeamFolderOption] {
    (folders.listing?.folders ?? []).compactMap { folder in
        guard let id = folder.folderId else { return nil }
        let label = folder.isRoot || folder.title.isEmpty ? team.name : folder.path.joined(separator: " / ")
        return TeamFolderOption(id: id, title: label.isEmpty ? folder.title : label)
    }
}

// MARK: - Section 1: Team Library & Flat-Team Suggestions

struct TeamLibrarySectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var searchQuery = ""
    @State private var selectedCategory = ""
    @State private var suggestionStatusFilter = "all"
    @State private var targetFolderId: Int?
    @State private var showingSubmitSheet = false
    @State private var showingSuggestSheet = false
    @State private var removingItem: TeamLibraryItem?

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamFolderOption] { teamFolderOptions(from: folders, team: team) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            libraryGroup
            suggestionsGroup
        }
        .sheet(isPresented: $showingSubmitSheet) {
            TeamLibrarySubmitSheet(sources: sources) {
                onToast(NBLocalization.text("Site added to the team library."))
            }
        }
        .sheet(isPresented: $showingSuggestSheet) {
            TeamSuggestionCreateSheet(sources: sources, folders: folders, team: team) {
                onToast(NBLocalization.text("Site suggestion added."))
            }
        }
        .alert(
            Text(verbatim: removingItem.map { String(format: NBLocalization.text("Remove %@ from library?"), $0.title) } ?? ""),
            isPresented: Binding(get: { removingItem != nil }, set: { if !$0 { removingItem = nil } }),
            presenting: removingItem
        ) { item in
            Button(NBLocalization.text("Cancel"), role: .cancel) { removingItem = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                if let entryId = item.entryId {
                    sources.removeFromLibrary(entryId: entryId) { err in
                        if err == nil { onToast(NBLocalization.text("Removed from team library.")) }
                    }
                }
                removingItem = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the submitted entry from the library. Subscriptions already in team folders are untouched."))
        }
    }

    private var libraryGroup: some View {
        TeamGroup(title: NBLocalization.text("Team library")) {
            TeamNotice(kind: .info, title: NBLocalization.text("Privacy boundary"), text: TeamSourceRules.libraryPrivacyNote)
                .padding(14)

            TeamRowDivider()

            TeamRow(title: NBLocalization.text("Search & filter")) {
                HStack(spacing: 8) {
                    TextField(NBLocalization.text("Search sites, URLs, or categories"), text: $searchQuery)
                        .teamField()
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .onSubmit { applyFilter() }
                        .accessibilityIdentifier("team-library-search")
                    TeamButton(title: NBLocalization.text("Search"), style: .secondary) {
                        applyFilter()
                    }
                }

                let categories = sources.library?.categories ?? []
                if !categories.isEmpty {
                    TeamFlowLayout(spacing: 6) {
                        categoryChip(title: NBLocalization.text("All categories"), value: "")
                        ForEach(categories, id: \.self) { category in
                            categoryChip(title: category, value: category)
                        }
                    }
                }

                if canEdit && !folderChoices.isEmpty {
                    HStack(spacing: 8) {
                        TeamFieldLabel(text: NBLocalization.text("Add to folder:"))
                        Picker(NBLocalization.text("Target folder"), selection: $targetFolderId) {
                            Text(verbatim: team.name).tag(Optional<Int>.none)
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .accessibilityIdentifier("team-library-target-folder")
                    }
                }
            }

            TeamRowDivider()

            if sources.libraryLoading && sources.library == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if let items = sources.library?.items, !items.isEmpty {
                ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                    if index > 0 { TeamRowDivider() }
                    libraryItemRow(item)
                }
            } else {
                TeamDetailLine(text: NBLocalization.text("No matching sites in the team library yet. Submit a recommended site or add feeds to a team folder."))
                    .padding(14)
            }

            if let error = sources.libraryError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }

            if canEdit {
                TeamRowDivider()
                HStack(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Submit site"), style: .secondary) {
                        showingSubmitSheet = true
                    }
                    .accessibilityIdentifier("team-library-submit-open")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-library-section")
    }

    private func categoryChip(title: String, value: String) -> some View {
        let selected = selectedCategory.lowercased() == value.lowercased()
        return Button {
            selectedCategory = value
            applyFilter()
        } label: {
            Text(verbatim: title)
                .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }

    private func libraryItemRow(_ item: TeamLibraryItem) -> some View {
        let busy = sources.libraryBusyKeys.contains(item.id) ||
            (item.entryId.map { sources.libraryBusyKeys.contains("entry:\($0)") } ?? false)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 6) {
                Text(verbatim: item.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                TeamSourceBadge(
                    text: TeamSourceRules.sourceKindLabel(item.sourceKind),
                    color: TeamSheetLook.accent,
                    symbol: TeamSourceRules.sourceKindSymbol(item.sourceKind)
                )
            }

            Text(verbatim: item.feedAddress)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(TeamSheetLook.detail)
                .lineLimit(1)
                .environment(\.layoutDirection, .leftToRight)

            if !item.description.isEmpty {
                TeamDetailLine(text: item.description)
            }

            TeamFlowLayout(spacing: 6) {
                if !item.category.isEmpty {
                    TeamSourceBadge(text: item.category, color: TeamSheetLook.detail, symbol: "tag.fill")
                }
                ForEach(item.inTeamFolders) { folder in
                    TeamSourceBadge(text: folder.title, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                }
                if let submitter = item.submittedBy {
                    TeamSourceBadge(
                        text: String(format: NBLocalization.text("Submitted by %@"), submitter),
                        color: TeamSheetLook.detail
                    )
                }
            }

            if canEdit {
                TeamFlowLayout(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Add to folder"), style: .secondary, disabled: busy) {
                        sources.addLibrarySiteToFolder(
                            folderId: targetFolderId,
                            entryId: item.entryId,
                            feedId: item.feedId,
                            feedAddress: item.feedAddress,
                            busyKey: item.id
                        ) { err in
                            if err == nil {
                                onToast(String(format: NBLocalization.text("Added %@ to folder."), item.title))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-library-add-\(item.id)")

                    if item.canRemove, item.entryId != nil {
                        TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                            removingItem = item
                        }
                    }
                }
            }
        }
        .padding(14)
    }

    private var suggestionsGroup: some View {
        let filtered = sources.suggestions.filter { suggestion in
            suggestionStatusFilter == "all" || suggestion.status.rawValue == suggestionStatusFilter
        }
        return TeamGroup(title: NBLocalization.text("Site suggestions")) {
            TeamRow(
                title: NBLocalization.text("Flat-team suggestions queue"),
                text: NBLocalization.text("Any teammate can suggest a site with a note, or approve and add any pending suggestion straight into a team folder.")
            ) {
                TeamChoice(
                    options: [
                        ("all", NBLocalization.text("All")),
                        ("pending", NBLocalization.text("Pending")),
                        ("approved", NBLocalization.text("Approved")),
                        ("dismissed", NBLocalization.text("Dismissed")),
                    ],
                    selected: suggestionStatusFilter,
                    disabled: false
                ) { picked in
                    suggestionStatusFilter = picked
                    sources.loadSuggestions(teamId: team.id, status: picked)
                }
            }

            TeamRowDivider()

            if filtered.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No site suggestions yet."))
                    .padding(14)
            } else {
                ForEach(Array(filtered.enumerated()), id: \.element.id) { index, suggestion in
                    if index > 0 { TeamRowDivider() }
                    suggestionRow(suggestion)
                }
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Suggest a site"), style: .secondary) {
                        showingSuggestSheet = true
                    }
                    .accessibilityIdentifier("team-suggestion-create-open")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-suggestions-section")
    }

    private func suggestionRow(_ suggestion: TeamSiteSuggestion) -> some View {
        let busy = sources.suggestionBusyIds.contains(suggestion.id)
        let statusColor: Color = {
            switch suggestion.status {
            case .pending: return TeamFolderLook.amber
            case .approved: return TeamNotifyMark.color(.good)
            case .dismissed: return TeamSheetLook.detail
            }
        }()
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(verbatim: suggestion.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                TeamSourceBadge(
                    text: TeamSourceRules.suggestionStatusLabel(suggestion.status),
                    color: statusColor
                )
            }

            Text(verbatim: suggestion.url)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(TeamSheetLook.detail)
                .lineLimit(1)
                .environment(\.layoutDirection, .leftToRight)

            if !suggestion.note.isEmpty {
                TeamDetailLine(text: suggestion.note)
            }

            TeamFlowLayout(spacing: 6) {
                TeamSourceBadge(
                    text: TeamSourceRules.sourceKindLabel(suggestion.sourceKind),
                    color: TeamSheetLook.accent,
                    symbol: TeamSourceRules.sourceKindSymbol(suggestion.sourceKind)
                )
                if let folderTitle = suggestion.folderTitle {
                    TeamSourceBadge(text: folderTitle, color: TeamSheetLook.detail, symbol: "folder.fill")
                }
                if let who = suggestion.suggestedBy {
                    TeamSourceBadge(
                        text: String(format: NBLocalization.text("By %@"), who),
                        color: TeamSheetLook.detail
                    )
                }
                if let resolver = suggestion.resolvedBy {
                    TeamSourceBadge(
                        text: String(format: NBLocalization.text("Resolved by %@"), resolver),
                        color: TeamSheetLook.detail
                    )
                }
            }

            if canEdit && suggestion.isPending {
                TeamFlowLayout(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Approve & add"), style: .primary, disabled: busy) {
                        sources.resolveSuggestion(
                            suggestionId: suggestion.id,
                            decision: .approve,
                            folderId: suggestion.folderId ?? targetFolderId
                        ) { err in
                            if err == nil {
                                onToast(String(format: NBLocalization.text("Approved and added %@."), suggestion.title))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-suggestion-approve-\(suggestion.id)")

                    TeamButton(title: NBLocalization.text("Dismiss"), style: .plain, disabled: busy) {
                        sources.resolveSuggestion(suggestionId: suggestion.id, decision: .dismiss) { err in
                            if err == nil { onToast(NBLocalization.text("Suggestion dismissed.")) }
                        }
                    }
                    .accessibilityIdentifier("team-suggestion-dismiss-\(suggestion.id)")
                }
            }
        }
        .padding(14)
    }

    private func applyFilter() {
        sources.loadLibrary(
            teamId: team.id,
            query: searchQuery,
            category: selectedCategory,
            status: suggestionStatusFilter
        )
    }
}

private struct TeamLibrarySubmitSheet: View {
    @ObservedObject var sources: TeamSourcesModel
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var url = ""
    @State private var title = ""
    @State private var category = ""
    @State private var description = ""
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        TeamSourceModalShell(title: NBLocalization.text("Submit site to library")) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Submit")) {
                submit()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Site details")) {
                        TeamRow(title: NBLocalization.text("Site or feed URL")) {
                            TextField(NBLocalization.text("https://example.com/feed.xml or r/netsec"), text: $url)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .keyboardType(.URL)
                                .disabled(saving)
                            if let preview = TeamSourceRules.classifySourcePreview(url) {
                                HStack(spacing: 6) {
                                    TeamSourceBadge(
                                        text: TeamSourceRules.sourceKindLabel(preview.kind),
                                        color: TeamSheetLook.accent,
                                        symbol: TeamSourceRules.sourceKindSymbol(preview.kind)
                                    )
                                    TeamDetailLine(text: preview.normalizedUrl)
                                }
                            }
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Title (optional)")) {
                            TextField(NBLocalization.text("Site title"), text: $title)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Category (optional)")) {
                            TextField(NBLocalization.text("e.g. Engineering, Security, Policy"), text: $category)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Description (optional)")) {
                            TeamTextEditor(
                                text: $description,
                                placeholder: NBLocalization.text("Why this source is useful to the team"),
                                height: 74
                            )
                            .disabled(saving)
                        }
                    }

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func submit() {
        saving = true
        error = nil
        sources.submitToLibrary(url: url, title: title, description: description, category: category) { err in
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

private struct TeamSuggestionCreateSheet: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var url = ""
    @State private var title = ""
    @State private var note = ""
    @State private var folderId: Int?
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        let choices = teamFolderOptions(from: folders, team: team)
        TeamSourceModalShell(title: NBLocalization.text("Suggest a site")) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Suggest")) {
                submit()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Suggestion")) {
                        TeamRow(title: NBLocalization.text("Site or feed URL")) {
                            TextField(NBLocalization.text("https://example.com/rss"), text: $url)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .keyboardType(.URL)
                                .disabled(saving)
                            if let preview = TeamSourceRules.classifySourcePreview(url) {
                                TeamSourceBadge(
                                    text: "\(TeamSourceRules.sourceKindLabel(preview.kind)): \(preview.defaultTitle)",
                                    color: TeamSheetLook.accent,
                                    symbol: TeamSourceRules.sourceKindSymbol(preview.kind)
                                )
                            }
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Suggested folder")) {
                            Picker(NBLocalization.text("Suggested folder"), selection: $folderId) {
                                Text(verbatim: team.name).tag(Optional<Int>.none)
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(Optional(folder.id))
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Title (optional)")) {
                            TextField(NBLocalization.text("Site title"), text: $title)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Note for teammates (optional)")) {
                            TeamTextEditor(
                                text: $note,
                                placeholder: NBLocalization.text("Context on what this feed covers"),
                                height: 74
                            )
                            .disabled(saving)
                        }
                    }

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func submit() {
        saving = true
        error = nil
        sources.suggestSite(url: url, folderId: folderId, title: title, note: note) { err in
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

// MARK: - Section 2: Team Newsletter Addresses

struct TeamNewslettersSectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var rotatingAddress: TeamNewsletterAddress?
    @State private var deletingAddress: TeamNewsletterAddress?
    @State private var showingAddFolderAddress = false

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamFolderOption] { teamFolderOptions(from: folders, team: team) }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Team newsletter addresses")) {
            TeamNotice(kind: .info, title: NBLocalization.text("Direct team routing"), text: TeamSourceRules.newsletterPrivacyNote)
                .padding(14)

            TeamRowDivider()

            if sources.newslettersLoading && sources.newsletters.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if sources.newsletters.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No team newsletter addresses configured yet."))
                    .padding(14)
            } else {
                ForEach(Array(sources.newsletters.enumerated()), id: \.element.id) { index, addr in
                    if index > 0 { TeamRowDivider() }
                    addressRow(addr)
                }
            }

            if let error = sources.newslettersError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(
                        title: NBLocalization.text("Add folder address"),
                        style: .secondary,
                        disabled: folderChoices.isEmpty || sources.newsletterSaving
                    ) {
                        showingAddFolderAddress = true
                    }
                    .accessibilityIdentifier("team-newsletter-add-folder")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-newsletters-section")
        .sheet(isPresented: $showingAddFolderAddress) {
            TeamNewsletterCreateSheet(sources: sources, folders: folders, team: team) {
                onToast(NBLocalization.text("Folder newsletter address created."))
            }
        }
        .alert(
            Text(NBLocalization.text("Rotate newsletter address?")),
            isPresented: Binding(get: { rotatingAddress != nil }, set: { if !$0 { rotatingAddress = nil } }),
            presenting: rotatingAddress
        ) { addr in
            Button(NBLocalization.text("Cancel"), role: .cancel) { rotatingAddress = nil }
            Button(NBLocalization.text("Rotate address"), role: .destructive) {
                sources.rotateNewsletterAddress(addressId: addr.id) { _, err in
                    if err == nil {
                        onToast(NBLocalization.text("Address rotated. The old address stopped working immediately."))
                    }
                }
                rotatingAddress = nil
            }
        } message: { _ in
            Text(NBLocalization.text("The previous email address stops delivering newsletters immediately. Update any newsletter subscriptions using it."))
        }
        .alert(
            Text(NBLocalization.text("Remove folder newsletter address?")),
            isPresented: Binding(get: { deletingAddress != nil }, set: { if !$0 { deletingAddress = nil } }),
            presenting: deletingAddress
        ) { addr in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingAddress = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                sources.deleteNewsletterAddress(addressId: addr.id) { err in
                    if err == nil { onToast(NBLocalization.text("Newsletter address removed.")) }
                }
                deletingAddress = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Emails sent to this address will no longer be delivered into the team folder."))
        }
    }

    private func addressRow(_ addr: TeamNewsletterAddress) -> some View {
        let busy = sources.newsletterBusyIds.contains(addr.id) || sources.newsletterSaving
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Text(verbatim: addr.label.isEmpty ? addr.targetFolderTitle : addr.label)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(addr.enabled ? TeamSheetLook.text : TeamSheetLook.detail)
                Spacer(minLength: 4)
                if addr.isDefault {
                    TeamSourceBadge(text: NBLocalization.text("Default"), color: TeamSheetLook.accent)
                }
                if !addr.enabled {
                    TeamSourceBadge(text: NBLocalization.text("Paused"), color: TeamSheetLook.detail)
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamSourceBadge(text: addr.targetFolderTitle, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                TeamSourceBadge(
                    text: String(format: NBLocalization.text("%d received"), addr.receivedCount),
                    color: TeamSheetLook.detail,
                    symbol: "tray.and.arrow.down.fill"
                )
            }

            Text(verbatim: addr.email)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(TeamSheetLook.text)
                .textSelection(.enabled)
                .lineLimit(2)
                .environment(\.layoutDirection, .leftToRight)
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))

            if let lastAt = addr.lastReceivedAt {
                TeamDetailLine(
                    text: String(
                        format: NBLocalization.text("Last received %@"),
                        TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(lastAt)))
                    )
                )
            }

            if canEdit && addr.isDefault && !folderChoices.isEmpty {
                HStack(spacing: 8) {
                    TeamFieldLabel(text: NBLocalization.text("Default folder:"))
                    Picker(
                        NBLocalization.text("Default folder"),
                        selection: Binding(
                            get: { addr.defaultFolderId },
                            set: { nextFolderId in
                                sources.saveNewsletterAddress(
                                    folderId: nil,
                                    defaultFolderId: nextFolderId,
                                    label: addr.label,
                                    enabled: addr.enabled
                                ) { err in
                                    if err == nil { onToast(NBLocalization.text("Default newsletter folder updated.")) }
                                }
                            }
                        )
                    ) {
                        Text(verbatim: team.name).tag(Optional<Int>.none)
                        ForEach(folderChoices) { folder in
                            Text(verbatim: folder.title).tag(Optional(folder.id))
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .disabled(busy)
                }
            }

            TeamFlowLayout(spacing: 10) {
                TeamButton(title: NBLocalization.text("Copy email"), style: .secondary) {
                    UIPasteboard.general.string = addr.email
                    onToast(NBLocalization.text("Newsletter address copied."))
                }
                .accessibilityIdentifier("team-newsletter-copy-\(addr.id)")

                if canEdit {
                    TeamButton(title: NBLocalization.text("Rotate"), style: .plain, disabled: busy) {
                        rotatingAddress = addr
                    }
                    .accessibilityIdentifier("team-newsletter-rotate-\(addr.id)")

                    if addr.isDefault {
                        TeamButton(
                            title: addr.enabled ? NBLocalization.text("Pause") : NBLocalization.text("Enable"),
                            style: .plain,
                            disabled: busy
                        ) {
                            sources.saveNewsletterAddress(
                                folderId: nil,
                                defaultFolderId: addr.defaultFolderId,
                                label: addr.label,
                                enabled: !addr.enabled
                            )
                        }
                    } else {
                        TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                            deletingAddress = addr
                        }
                        .accessibilityIdentifier("team-newsletter-delete-\(addr.id)")
                    }
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-newsletter-row-\(addr.id)")
    }
}

private struct TeamNewsletterCreateSheet: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var selectedFolderId: Int?
    @State private var label = ""
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        let choices = teamFolderOptions(from: folders, team: team)
        TeamSourceModalShell(title: NBLocalization.text("Add folder newsletter address")) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Create")) {
                create(choices: choices)
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving || choices.isEmpty)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Folder routing")) {
                        TeamRow(title: NBLocalization.text("Team folder")) {
                            Picker(
                                NBLocalization.text("Team folder"),
                                selection: Binding(
                                    get: { selectedFolderId ?? choices.first?.id ?? 0 },
                                    set: { selectedFolderId = $0 }
                                )
                            ) {
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(folder.id)
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Label (optional)")) {
                            TextField(NBLocalization.text("e.g. Competitors Newsletters"), text: $label)
                                .teamField()
                                .disabled(saving)
                        }
                    }
                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
        .onAppear {
            if selectedFolderId == nil {
                selectedFolderId = choices.first?.id
            }
        }
    }

    private func create(choices: [TeamFolderOption]) {
        guard let fid = selectedFolderId ?? choices.first?.id else { return }
        saving = true
        error = nil
        let cleanLabel = label.trimmingCharacters(in: .whitespacesAndNewlines)
        sources.saveNewsletterAddress(
            folderId: fid,
            label: cleanLabel.isEmpty ? nil : cleanLabel,
            enabled: true
        ) { err in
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

// MARK: - Section 3: Page Change Watchers & Shared Web Feeds

struct TeamWatchersSectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var editingDraft: TeamPageWatcherDraft?
    @State private var showingEditor = false
    @State private var deletingWatcher: TeamPageWatcher?
    @State private var showingShareWebFeed = false

    private var canEdit: Bool { team.isActive }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            watchersGroup
            webfeedsGroup
        }
        .sheet(isPresented: $showingEditor) {
            if let draft = editingDraft {
                TeamWatcherEditorSheet(initialDraft: draft, sources: sources, folders: folders, team: team) {
                    onToast(NBLocalization.text("Page watcher saved."))
                }
            }
        }
        .sheet(isPresented: $showingShareWebFeed) {
            TeamWebFeedShareSheet(sources: sources, folders: folders, team: team) {
                onToast(NBLocalization.text("Web Feed shared to team folder."))
            }
        }
        .alert(
            Text(verbatim: deletingWatcher.map { String(format: NBLocalization.text("Delete %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingWatcher != nil }, set: { if !$0 { deletingWatcher = nil } }),
            presenting: deletingWatcher
        ) { watcher in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingWatcher = nil }
            Button(NBLocalization.text("Delete"), role: .destructive) {
                sources.deleteWatcher(watcherId: watcher.id) { err in
                    if err == nil { onToast(NBLocalization.text("Page watcher deleted.")) }
                }
                deletingWatcher = nil
            }
        } message: { _ in
            Text(NBLocalization.text("NewsBlur will stop checking this page for changes."))
        }
    }

    private var watchersGroup: some View {
        TeamGroup(title: NBLocalization.text("Page change watchers")) {
            if let notice = sources.lastWatcherCheckNotice {
                TeamNotice(kind: .info, title: nil, text: notice)
                    .padding(14)
                TeamRowDivider()
            }

            if sources.watchersLoading && sources.watchers.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if sources.watchers.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Watch pricing pages, changelogs, or regulatory notices that lack RSS feeds. When the page changes, NewsBlur publishes a highlighted diff story to your team folder."))
                    .padding(14)
            } else {
                ForEach(Array(sources.watchers.enumerated()), id: \.element.id) { index, watcher in
                    if index > 0 { TeamRowDivider() }
                    watcherRow(watcher)
                }
            }

            if let error = sources.watchersError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("New page watcher"), style: .secondary) {
                        editingDraft = TeamPageWatcherDraft()
                        showingEditor = true
                    }
                    .accessibilityIdentifier("team-watcher-add")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-watchers-section")
    }

    private func watcherRow(_ watcher: TeamPageWatcher) -> some View {
        let busy = sources.watcherBusyIds.contains(watcher.id)
        return VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text(verbatim: watcher.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(watcher.enabled ? TeamSheetLook.text : TeamSheetLook.detail)
                Spacer(minLength: 4)
                if canEdit {
                    Toggle(isOn: Binding(
                        get: { watcher.enabled },
                        set: { _ in sources.toggleWatcher(watcher) }
                    )) { EmptyView() }
                    .labelsHidden()
                    .tint(TeamSheetLook.accent)
                    .disabled(busy)
                    .accessibilityLabel(Text(verbatim: watcher.name))
                }
            }

            Text(verbatim: watcher.url)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(TeamSheetLook.detail)
                .lineLimit(2)
                .environment(\.layoutDirection, .leftToRight)

            TeamFlowLayout(spacing: 6) {
                TeamSourceBadge(
                    text: TeamSourceRules.watcherIntervalLabel(watcher.checkIntervalMinutes),
                    color: TeamSheetLook.accent,
                    symbol: "clock.fill"
                )
                if !watcher.cssSelector.isEmpty {
                    TeamSourceBadge(text: watcher.cssSelector, color: TeamFolderLook.amber, symbol: "chevron.left.forwardslash.chevron.right")
                }
                if let folderTitle = watcher.folderTitle {
                    TeamSourceBadge(text: folderTitle, color: TeamSheetLook.detail, symbol: "folder.fill")
                }
                TeamSourceBadge(
                    text: String(format: NBLocalization.text("%d changes"), watcher.changeCount),
                    color: watcher.changeCount > 0 ? TeamNotifyMark.color(.good) : TeamSheetLook.detail
                )
            }

            if let lastChecked = watcher.lastCheckedAt {
                TeamDetailLine(
                    text: String(
                        format: NBLocalization.text("Last checked %@"),
                        TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(lastChecked)))
                    )
                )
            } else {
                TeamDetailLine(text: NBLocalization.text("Waiting for first baseline check."))
            }

            if !watcher.lastError.isEmpty {
                TeamErrorText(text: watcher.lastError)
            }

            if canEdit {
                TeamFlowLayout(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Check now"), style: .secondary, disabled: busy) {
                        sources.checkWatcherNow(watcherId: watcher.id) { result, err in
                            if err == nil, let result {
                                if result.changed {
                                    onToast(NBLocalization.text("Page change detected and published."))
                                } else if result.baselineSet {
                                    onToast(NBLocalization.text("Baseline captured."))
                                } else {
                                    onToast(NBLocalization.text("Checked — no changes."))
                                }
                            }
                        }
                    }
                    .accessibilityIdentifier("team-watcher-check-\(watcher.id)")

                    TeamButton(title: NBLocalization.text("Edit"), style: .plain, disabled: busy) {
                        editingDraft = TeamPageWatcherDraft(watcher: watcher)
                        showingEditor = true
                    }
                    .accessibilityIdentifier("team-watcher-edit-\(watcher.id)")

                    TeamButton(title: NBLocalization.text("Delete"), style: .plain, disabled: busy) {
                        deletingWatcher = watcher
                    }
                    .accessibilityIdentifier("team-watcher-delete-\(watcher.id)")
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-watcher-row-\(watcher.id)")
    }

    private var webfeedsGroup: some View {
        TeamGroup(title: NBLocalization.text("Shared web feeds")) {
            if sources.webfeeds.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Shared Web Feeds turn any webpage into a structured team feed. Subscribe to a Web Feed into a team folder or share an existing Web Feed below."))
                    .padding(14)
            } else {
                ForEach(Array(sources.webfeeds.enumerated()), id: \.element.id) { index, wf in
                    if index > 0 { TeamRowDivider() }
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            Text(verbatim: wf.title)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                            Spacer(minLength: 4)
                            TeamSourceBadge(
                                text: TeamSourceRules.sourceKindLabel(.webfeed),
                                color: TeamSheetLook.accent,
                                symbol: TeamSourceRules.sourceKindSymbol(.webfeed)
                            )
                        }
                        Text(verbatim: wf.url)
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundColor(TeamSheetLook.detail)
                            .lineLimit(1)
                            .environment(\.layoutDirection, .leftToRight)
                        TeamFlowLayout(spacing: 6) {
                            ForEach(wf.folders) { folder in
                                TeamSourceBadge(text: folder.title, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                            }
                            if wf.markUnreadOnChange {
                                TeamSourceBadge(text: NBLocalization.text("Marks unread on change"), color: TeamSheetLook.detail)
                            }
                        }
                    }
                    .padding(14)
                }
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Share web feed"), style: .secondary) {
                        showingShareWebFeed = true
                    }
                    .accessibilityIdentifier("team-webfeed-share-open")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-webfeeds-section")
    }
}

private struct TeamWatcherEditorSheet: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamPageWatcherDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamPageWatcherDraft, sources: TeamSourcesModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.sources = sources
        self.folders = folders
        self.team = team
        self.onSaved = onSaved
    }

    var body: some View {
        let choices = teamFolderOptions(from: folders, team: team)
        TeamSourceModalShell(
            title: draft.watcherId == nil ? NBLocalization.text("New page watcher") : NBLocalization.text("Edit page watcher")
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Page details")) {
                        TeamRow(title: NBLocalization.text("Name")) {
                            TextField(NBLocalization.text("e.g. Competitor Pricing"), text: $draft.name)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Page URL")) {
                            TextField(NBLocalization.text("https://example.com/pricing"), text: $draft.url)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .keyboardType(.URL)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(
                            title: NBLocalization.text("CSS selector (optional)"),
                            text: NBLocalization.text("Scope tracking to part of the page, such as #pricing or main .changelog.")
                        ) {
                            TextField(NBLocalization.text("#pricing"), text: $draft.cssSelector)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Target folder")) {
                            Picker(NBLocalization.text("Target folder"), selection: $draft.folderId) {
                                Text(verbatim: team.name).tag(Optional<Int>.none)
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(Optional(folder.id))
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                    }

                    TeamGroup(title: NBLocalization.text("Schedule & sensitivity")) {
                        TeamRow(title: NBLocalization.text("Check cadence")) {
                            TeamFlowLayout(spacing: 8) {
                                ForEach(TeamWatcherInterval.allCases) { interval in
                                    let selected = draft.checkIntervalMinutes == interval.rawValue
                                    Button {
                                        draft.checkIntervalMinutes = interval.rawValue
                                    } label: {
                                        Text(verbatim: TeamSourceRules.watcherIntervalLabel(interval.rawValue))
                                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                            .padding(.horizontal, 12)
                                            .padding(.vertical, 6)
                                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                            .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                    }
                                    .buttonStyle(.plain)
                                    .disabled(saving)
                                }
                            }
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Minimum changed characters")) {
                            Stepper(value: $draft.minChangeChars, in: 0...TeamSourceRules.maxWatcherMinChangeChars, step: 5) {
                                Text(verbatim: String(format: NBLocalization.text("%d characters"), draft.minChangeChars))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                            }
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Status")) {
                            Toggle(isOn: $draft.enabled) {
                                Text(NBLocalization.text("Watcher active"))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                            }
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                    }

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func save() {
        if let err = TeamSourceRules.validateWatcher(draft: draft) {
            error = err
            return
        }
        saving = true
        error = nil
        sources.saveWatcher(draft) { err in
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

private struct TeamWebFeedShareSheet: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var feedIdText = ""
    @State private var folderId: Int?
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        let choices = teamFolderOptions(from: folders, team: team)
        TeamSourceModalShell(title: NBLocalization.text("Share web feed")) {
            Button(saving ? NBLocalization.text("Sharing...") : NBLocalization.text("Share")) {
                share()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Existing Web Feed")) {
                        TeamRow(title: NBLocalization.text("Web Feed ID")) {
                            TextField(NBLocalization.text("Feed ID"), text: $feedIdText)
                                .teamField()
                                .keyboardType(.numberPad)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Target folder")) {
                            Picker(NBLocalization.text("Target folder"), selection: $folderId) {
                                Text(verbatim: team.name).tag(Optional<Int>.none)
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(Optional(folder.id))
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                    }
                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func share() {
        guard let fid = Int(feedIdText.trimmingCharacters(in: .whitespacesAndNewlines)), fid > 0 else {
            error = NBLocalization.text("Enter a valid Web Feed ID.")
            return
        }
        saving = true
        error = nil
        sources.shareWebFeed(feedId: fid, folderId: folderId) { err in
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

// MARK: - Section 4: Starter Folders & Folder-Based Suggestions

struct TeamStartersSectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var expandedPacks: Set<String> = []
    @State private var selectedFolderId: Int?

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamFolderOption] { teamFolderOptions(from: folders, team: team) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            starterPacksGroup
            folderSuggestionsGroup
        }
        .onAppear {
            if selectedFolderId == nil, let first = folderChoices.first {
                selectedFolderId = first.id
                sources.loadFolderSuggestions(teamId: team.id, folderId: first.id)
            }
        }
        .onChange(of: folderChoices) { _, updated in
            if selectedFolderId == nil, let first = updated.first {
                selectedFolderId = first.id
                sources.loadFolderSuggestions(teamId: team.id, folderId: first.id)
            }
        }
    }

    private var starterPacksGroup: some View {
        TeamGroup(title: NBLocalization.text("Curated starter folders")) {
            if sources.startersLoading && sources.starterPacks.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if sources.starterPacks.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Curated starter folders help your team populate a new topic folder in one click."))
                    .padding(14)
            } else {
                ForEach(Array(sources.starterPacks.enumerated()), id: \.element.id) { index, pack in
                    if index > 0 { TeamRowDivider() }
                    packRow(pack)
                }
            }

            if let error = sources.startersError {
                TeamRowDivider()
                TeamErrorText(text: error)
                    .padding(14)
            }
        }
        .accessibilityIdentifier("team-starters-section")
    }

    private func packRow(_ pack: TeamStarterPack) -> some View {
        let installing = sources.installingPackSlugs.contains(pack.slug)
        let expanded = expandedPacks.contains(pack.slug)
        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 8) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: pack.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    TeamFlowLayout(spacing: 6) {
                        if !pack.category.isEmpty {
                            TeamSourceBadge(text: pack.category, color: TeamSheetLook.accent)
                        }
                        TeamSourceBadge(
                            text: String(format: NBLocalization.text("%d sites"), pack.siteCount),
                            color: TeamSheetLook.detail
                        )
                    }
                }
                Spacer(minLength: 4)
                if canEdit {
                    TeamButton(
                        title: installing ? NBLocalization.text("Installing...") : NBLocalization.text("Install"),
                        style: .primary,
                        disabled: installing
                    ) {
                        sources.installStarterPack(packSlug: pack.slug) { result, err in
                            if err == nil, let result {
                                onToast(String(
                                    format: NBLocalization.text("Installed %1$@ (%2$d sites added)."),
                                    result.folderTitle,
                                    result.addedCount
                                ))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-starter-install-\(pack.slug)")
                }
            }

            if !pack.description.isEmpty {
                TeamDetailLine(text: pack.description)
            }

            if !pack.sites.isEmpty {
                TeamButton(
                    title: expanded ? NBLocalization.text("Hide sites") : NBLocalization.text("Preview sites"),
                    style: .plain
                ) {
                    if expanded {
                        expandedPacks.remove(pack.slug)
                    } else {
                        expandedPacks.insert(pack.slug)
                    }
                }

                if expanded {
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(pack.sites) { site in
                            HStack(alignment: .top, spacing: 6) {
                                Image(systemName: TeamSourceRules.sourceKindSymbol(site.sourceKind))
                                    .font(.system(size: 11))
                                    .foregroundColor(TeamSheetLook.accent)
                                    .frame(width: 16, alignment: .center)
                                    .padding(.top, 2)
                                    .accessibilityHidden(true)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(verbatim: site.title)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamSheetLook.text)
                                    if !site.description.isEmpty {
                                        TeamDetailLine(text: site.description)
                                    }
                                }
                            }
                        }
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
                }
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-starter-row-\(pack.slug)")
    }

    private var folderSuggestionsGroup: some View {
        TeamGroup(title: NBLocalization.text("Suggested sites for a folder")) {
            if folderChoices.isEmpty {
                TeamDetailLine(text: NBLocalization.text("Create a team folder first to see recommended sites tailored to its feeds."))
                    .padding(14)
            } else {
                TeamRow(title: NBLocalization.text("Choose folder")) {
                    Picker(
                        NBLocalization.text("Choose folder"),
                        selection: Binding(
                            get: { selectedFolderId ?? folderChoices.first?.id ?? 0 },
                            set: { fid in
                                selectedFolderId = fid
                                sources.loadFolderSuggestions(teamId: team.id, folderId: fid)
                            }
                        )
                    ) {
                        ForEach(folderChoices) { folder in
                            Text(verbatim: folder.title).tag(folder.id)
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-folder-suggestions-picker")
                }

                TeamRowDivider()

                if sources.folderSuggestionsLoading {
                    ProgressView()
                        .frame(maxWidth: .infinity)
                        .padding(16)
                } else if let error = sources.folderSuggestionsError {
                    TeamErrorText(text: error)
                        .padding(14)
                } else if let result = sources.folderSuggestions, !result.suggestions.isEmpty {
                    ForEach(Array(result.suggestions.enumerated()), id: \.element.id) { index, sug in
                        if index > 0 { TeamRowDivider() }
                        folderSuggestionRow(sug, folderId: result.folderId)
                    }
                } else {
                    TeamDetailLine(text: NBLocalization.text("No additional suggestions for this folder right now."))
                        .padding(14)
                }
            }
        }
        .accessibilityIdentifier("team-folder-suggestions-section")
    }

    private func folderSuggestionRow(_ suggestion: TeamFolderSuggestion, folderId: Int) -> some View {
        let adding = sources.addingSuggestionUrls.contains(suggestion.url)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 8) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: suggestion.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                    TeamFlowLayout(spacing: 6) {
                        TeamSourceBadge(
                            text: TeamSourceRules.sourceKindLabel(suggestion.sourceKind),
                            color: TeamSheetLook.accent,
                            symbol: TeamSourceRules.sourceKindSymbol(suggestion.sourceKind)
                        )
                        if !suggestion.category.isEmpty {
                            TeamSourceBadge(text: suggestion.category, color: TeamSheetLook.detail)
                        }
                    }
                }
                Spacer(minLength: 4)
                if canEdit {
                    TeamButton(
                        title: adding ? NBLocalization.text("Adding...") : NBLocalization.text("Add"),
                        style: .secondary,
                        disabled: adding
                    ) {
                        sources.addFolderSuggestion(folderId: folderId, suggestion: suggestion) { err in
                            if err == nil {
                                onToast(String(format: NBLocalization.text("Added %@."), suggestion.title))
                            }
                        }
                    }
                }
            }
            if !suggestion.reason.isEmpty {
                TeamDetailLine(text: suggestion.reason)
            }
            if !suggestion.description.isEmpty {
                TeamDetailLine(text: suggestion.description)
            }
        }
        .padding(14)
    }
}

// MARK: - Section 5: Google Alerts & OPML Import / Export

struct TeamImportsSectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var importFolderId: Int?
    @State private var exportFolderId: Int?
    @State private var googleAlertsText = ""
    @State private var opmlXmlText = ""

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamFolderOption] { teamFolderOptions(from: folders, team: team) }

    var body: some View {
        let alertsPreview = TeamSourceRules.extractGoogleAlertsPreview(googleAlertsText)
        TeamGroup(title: NBLocalization.text("Google Alerts & OPML")) {
            if let summary = sources.lastImportSummary {
                TeamNotice(kind: .info, title: nil, text: TeamSourceRules.importSummaryLine(summary))
                    .padding(14)
                TeamRowDivider()
            }

            if let error = sources.importError {
                TeamErrorText(text: error)
                    .padding(14)
                TeamRowDivider()
            }

            if canEdit {
                TeamRow(title: NBLocalization.text("Destination folder for imports")) {
                    Picker(NBLocalization.text("Destination folder"), selection: $importFolderId) {
                        Text(verbatim: team.name).tag(Optional<Int>.none)
                        ForEach(folderChoices) { folder in
                            Text(verbatim: folder.title).tag(Optional(folder.id))
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-import-folder-picker")
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("Google Alerts bulk import"),
                    text: NBLocalization.text("Paste Google Alerts RSS feed URLs (one per line, optional \"Label: https://...\" prefix) or a Google Alerts OPML export.")
                ) {
                    TeamTextEditor(
                        text: $googleAlertsText,
                        placeholder: NBLocalization.text("https://www.google.com/alerts/feeds/..."),
                        height: 96,
                        isEmail: true
                    )
                    .disabled(sources.importingGoogleAlerts)
                    .accessibilityIdentifier("team-google-alerts-input")

                    if !googleAlertsText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                        TeamFlowLayout(spacing: 6) {
                            TeamSourceBadge(
                                text: String(format: NBLocalization.text("%d valid Google Alerts"), alertsPreview.valid.count),
                                color: alertsPreview.valid.isEmpty ? TeamSheetLook.detail : TeamNotifyMark.color(.good)
                            )
                            if !alertsPreview.invalid.isEmpty {
                                TeamSourceBadge(
                                    text: String(format: NBLocalization.text("%d skipped"), alertsPreview.invalid.count),
                                    color: TeamFolderLook.amber
                                )
                            }
                        }
                    }

                    TeamButton(
                        title: sources.importingGoogleAlerts
                            ? NBLocalization.text("Importing...")
                            : NBLocalization.text("Import Google Alerts"),
                        style: .primary,
                        disabled: sources.importingGoogleAlerts || alertsPreview.valid.isEmpty
                    ) {
                        sources.importGoogleAlerts(folderId: importFolderId, urls: googleAlertsText) { summary, err in
                            if err == nil, let summary {
                                googleAlertsText = ""
                                onToast(TeamSourceRules.importSummaryLine(summary))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-google-alerts-import")
                }

                TeamRowDivider()

                TeamRow(
                    title: NBLocalization.text("Import OPML into team"),
                    text: NBLocalization.text("Paste an OPML 2.0 XML document. Nested folders are preserved inside the destination folder.")
                ) {
                    TeamTextEditor(
                        text: $opmlXmlText,
                        placeholder: NBLocalization.text("<?xml version=\"1.0\"?><opml version=\"2.0\">..."),
                        height: 110,
                        isEmail: true
                    )
                    .disabled(sources.importingOPML)
                    .accessibilityIdentifier("team-opml-import-input")

                    TeamButton(
                        title: sources.importingOPML
                            ? NBLocalization.text("Importing...")
                            : NBLocalization.text("Import OPML"),
                        style: .secondary,
                        disabled: sources.importingOPML || opmlXmlText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                    ) {
                        sources.importOPML(folderId: importFolderId, opmlXml: opmlXmlText) { summary, err in
                            if err == nil, let summary {
                                opmlXmlText = ""
                                onToast(TeamSourceRules.importSummaryLine(summary))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-opml-import-submit")
                }

                TeamRowDivider()
            }

            TeamRow(
                title: NBLocalization.text("Export team OPML"),
                text: TeamSourceRules.opmlExportPrivacyNote
            ) {
                Picker(NBLocalization.text("Export scope"), selection: $exportFolderId) {
                    Text(NBLocalization.text("All visible team folders")).tag(Optional<Int>.none)
                    ForEach(folderChoices) { folder in
                        Text(verbatim: folder.title).tag(Optional(folder.id))
                    }
                }
                .pickerStyle(.menu)
                .tint(TeamSheetLook.accent)
                .accessibilityIdentifier("team-opml-export-scope")

                TeamButton(title: NBLocalization.text("Export OPML"), style: .secondary) {
                    let path = TeamSourceRules.opmlExportPath(teamId: team.id, folderId: exportFolderId)
                    TeamPlansPresenter.openServerPage(path)
                }
                .accessibilityIdentifier("team-opml-export-button")
            }
        }
        .accessibilityIdentifier("team-imports-section")
    }
}

// MARK: - Section 6: Media Sources & Team Transcript Search

struct TeamMediaTranscriptsSectionView: View {
    @ObservedObject var sources: TeamSourcesModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var mediaUrl = ""
    @State private var mediaTitle = ""
    @State private var mediaFolderId: Int?

    @State private var searchQuery = ""
    @State private var filterFolderId: Int?
    @State private var filterMediaKind: String = "all"
    @State private var showingTranscribeSheet = false

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamFolderOption] { teamFolderOptions(from: folders, team: team) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            mediaAdderGroup
            transcriptSearchGroup
        }
        .sheet(isPresented: $showingTranscribeSheet) {
            TeamTranscribeStorySheet(sources: sources) {
                onToast(NBLocalization.text("Transcript saved and indexed for the team."))
            }
        }
    }

    private var mediaAdderGroup: some View {
        let preview = TeamSourceRules.classifySourcePreview(mediaUrl)
        return TeamGroup(title: NBLocalization.text("Reddit, YouTube & podcasts")) {
            TeamRow(
                title: NBLocalization.text("Quick media source adder"),
                text: NBLocalization.text("Paste a subreddit (r/netsec), YouTube channel/playlist/@handle, Apple Podcasts link, or podcast RSS feed.")
            ) {
                TextField(NBLocalization.text("r/netsec, youtube.com/@handle, or podcast URL"), text: $mediaUrl)
                    .teamField()
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled(true)
                    .keyboardType(.URL)
                    .disabled(!canEdit || sources.addingMedia)
                    .accessibilityIdentifier("team-media-url-input")

                if let preview {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFlowLayout(spacing: 6) {
                            TeamSourceBadge(
                                text: TeamSourceRules.sourceKindLabel(preview.kind),
                                color: TeamSheetLook.accent,
                                symbol: TeamSourceRules.sourceKindSymbol(preview.kind)
                            )
                            TeamSourceBadge(text: preview.defaultTitle, color: TeamSheetLook.detail)
                        }
                        Text(verbatim: preview.normalizedUrl)
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundColor(TeamSheetLook.detail)
                            .lineLimit(2)
                            .environment(\.layoutDirection, .leftToRight)
                    }
                }

                TextField(NBLocalization.text("Custom title (optional)"), text: $mediaTitle)
                    .teamField()
                    .disabled(!canEdit || sources.addingMedia)

                if !folderChoices.isEmpty {
                    HStack(spacing: 8) {
                        TeamFieldLabel(text: NBLocalization.text("Folder:"))
                        Picker(NBLocalization.text("Target folder"), selection: $mediaFolderId) {
                            Text(verbatim: team.name).tag(Optional<Int>.none)
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .disabled(!canEdit || sources.addingMedia)
                    }
                }

                TeamErrorText(text: sources.mediaError)

                if canEdit {
                    TeamButton(
                        title: sources.addingMedia ? NBLocalization.text("Adding...") : NBLocalization.text("Add source"),
                        style: .primary,
                        disabled: sources.addingMedia || preview == nil
                    ) {
                        sources.addMediaSource(folderId: mediaFolderId, url: mediaUrl, title: mediaTitle) { result, err in
                            if err == nil, let result {
                                mediaUrl = ""
                                mediaTitle = ""
                                onToast(String(format: NBLocalization.text("Added %@."), result.title))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-media-add-submit")
                }
            }
        }
        .accessibilityIdentifier("team-media-adder-section")
    }

    private var transcriptSearchGroup: some View {
        TeamGroup(title: NBLocalization.text("Team transcript search")) {
            TeamRow(
                title: NBLocalization.text("Search podcast & video transcripts"),
                text: NBLocalization.text("Searches transcripts across team folders you can see, returning timestamped excerpts.")
            ) {
                HStack(spacing: 8) {
                    TextField(NBLocalization.text("Search spoken topics, quotes, or guests"), text: $searchQuery)
                        .teamField()
                        .onSubmit { runSearch() }
                        .accessibilityIdentifier("team-transcript-search-input")
                    TeamButton(title: NBLocalization.text("Search"), style: .secondary) {
                        runSearch()
                    }
                    .accessibilityIdentifier("team-transcript-search-submit")
                }

                TeamChoice(
                    options: [
                        ("all", NBLocalization.text("All")),
                        ("podcast", NBLocalization.text("Podcast")),
                        ("video", NBLocalization.text("Video")),
                    ],
                    selected: filterMediaKind,
                    disabled: sources.transcriptLoading
                ) { picked in
                    filterMediaKind = picked
                    runSearch()
                }

                if !folderChoices.isEmpty {
                    HStack(spacing: 8) {
                        TeamFieldLabel(text: NBLocalization.text("Folder filter:"))
                        Picker(
                            NBLocalization.text("Folder filter"),
                            selection: Binding(
                                get: { filterFolderId },
                                set: { next in
                                    filterFolderId = next
                                    runSearch()
                                }
                            )
                        ) {
                            Text(NBLocalization.text("All visible folders")).tag(Optional<Int>.none)
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                    }
                }
            }

            TeamRowDivider()

            if sources.transcriptLoading && sources.transcriptHits.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if let error = sources.transcriptError {
                TeamErrorText(text: error)
                    .padding(14)
            } else if sources.transcriptHits.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No matching transcripts found in your visible team folders."))
                    .padding(14)
            } else {
                ForEach(Array(sources.transcriptHits.enumerated()), id: \.element.id) { index, hit in
                    if index > 0 { TeamRowDivider() }
                    transcriptHitRow(hit)
                }
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Save transcript"), style: .secondary) {
                        showingTranscribeSheet = true
                    }
                    .accessibilityIdentifier("team-transcript-save-open")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-transcripts-section")
    }

    private func transcriptHitRow(_ hit: TeamTranscriptHit) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                if let url = URL(string: hit.storyPermalink), !hit.storyPermalink.isEmpty {
                    Link(destination: url) {
                        Text(verbatim: hit.storyTitle)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                            .foregroundColor(TeamSheetLook.accent)
                            .multilineTextAlignment(.leading)
                    }
                } else {
                    Text(verbatim: hit.storyTitle)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                }
                Spacer(minLength: 4)
                if let ts = hit.matchedTimestamp {
                    TeamSourceBadge(text: ts, color: TeamSheetLook.accent, symbol: "clock.fill")
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamSourceBadge(
                    text: TeamSourceRules.mediaKindLabel(hit.mediaKind),
                    color: TeamSheetLook.detail,
                    symbol: hit.mediaKind == .video ? "play.rectangle.fill" : "waveform"
                )
                if !hit.feedTitle.isEmpty {
                    TeamSourceBadge(text: hit.feedTitle, color: TeamSheetLook.detail)
                }
                if hit.durationSeconds > 0 {
                    TeamSourceBadge(text: hit.durationLabel, color: TeamSheetLook.detail)
                }
            }

            if !hit.snippet.isEmpty {
                Text(verbatim: hit.snippet)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            }
        }
        .padding(14)
        .accessibilityIdentifier("team-transcript-hit-\(hit.id)")
    }

    private func runSearch() {
        let kind = TeamTranscriptMediaKind(rawValue: filterMediaKind)
        sources.searchTranscripts(
            teamId: team.id,
            query: searchQuery,
            folderId: filterFolderId,
            mediaKind: kind
        )
    }
}

private struct TeamTranscribeStorySheet: View {
    @ObservedObject var sources: TeamSourcesModel
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var storyHash = ""
    @State private var storyTitle = ""
    @State private var mediaKind: TeamTranscriptMediaKind = .podcast
    @State private var mediaUrl = ""
    @State private var transcriptText = ""
    @State private var saving = false
    @State private var error: String?

    var body: some View {
        TeamSourceModalShell(title: NBLocalization.text("Save story transcript")) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Story & media")) {
                        TeamRow(title: NBLocalization.text("Story hash")) {
                            TextField(NBLocalization.text("feed_id:hash"), text: $storyHash)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Story title (optional)")) {
                            TextField(NBLocalization.text("Episode or video title"), text: $storyTitle)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Media kind")) {
                            TeamChoice(
                                options: TeamTranscriptMediaKind.allCases.map { ($0.rawValue, TeamSourceRules.mediaKindLabel($0)) },
                                selected: mediaKind.rawValue,
                                disabled: saving
                            ) { picked in
                                if let kind = TeamTranscriptMediaKind(rawValue: picked) {
                                    mediaKind = kind
                                }
                            }
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Media URL (optional)")) {
                            TextField(NBLocalization.text("https://cdn.example.com/episode.mp3"), text: $mediaUrl)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .keyboardType(.URL)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Transcript text")) {
                            TeamTextEditor(
                                text: $transcriptText,
                                placeholder: NBLocalization.text("Paste transcript text (or supply an audio URL to transcribe)"),
                                height: 120
                            )
                            .disabled(saving)
                        }
                    }

                    if let error {
                        TeamNotice(kind: .error, title: nil, text: error)
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.immediately)
        }
    }

    private func save() {
        saving = true
        error = nil
        sources.transcribeStory(
            storyHash: storyHash,
            storyTitle: storyTitle,
            mediaKind: mediaKind,
            mediaUrl: mediaUrl,
            transcriptText: transcriptText
        ) { _, err in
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
