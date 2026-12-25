//
//  TeamSearchAIView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamSearchAIView.swift: SwiftUI views for Step 22 ("Search and AI", Section 16) on iOS and macOS Catalyst:
/// unified team archive search & shared saved searches, Ask AI across a team folder with citations & history,
/// company/person/topic entity trackers & live matches, shared AI prompt filters, team-cached story translation,
/// pooled AI & Listen usage breakdown per teammate, and write-only Bring Your Own AI Keys (BYOK).

// MARK: - Section Navigation & Entry Group (TeamDialogView.swift)

enum TeamSearchAISection: String, CaseIterable, Identifiable, Equatable {
    case all
    case search
    case ask
    case trackers
    case prompts
    case translate
    case usage
    case keys

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return NBLocalization.text("All")
        case .search: return NBLocalization.text("Search")
        case .ask: return NBLocalization.text("Ask AI")
        case .trackers: return NBLocalization.text("Trackers")
        case .prompts: return NBLocalization.text("Prompts")
        case .translate: return NBLocalization.text("Translate")
        case .usage: return NBLocalization.text("Usage")
        case .keys: return NBLocalization.text("AI Keys")
        }
    }
}

/// Inline tab view rendered directly inside TeamDialogView.swift for `case .searchAI:` ("Search & AI").
struct TeamSearchAIInlineTab: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @State private var section: TeamSearchAISection = .all
    @State private var toastMessage: String?
    @State private var translateStoryHash = ""
    @State private var translateFeedId: Int?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            sectionBar
            if !team.isActive {
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("This team's plan has ended. Search & AI tools are read-only until the team is active again.")
                )
            }
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }
            if section == .all || section == .search {
                TeamArchiveSearchSectionView(
                    searchAI: searchAI,
                    folders: folders,
                    team: team,
                    onTranslateStory: jumpToTranslate,
                    onToast: showToast
                )
            }
            if section == .all || section == .ask {
                TeamFolderAskSectionView(
                    searchAI: searchAI,
                    folders: folders,
                    team: team,
                    onTranslateStory: jumpToTranslate,
                    onToast: showToast
                )
            }
            if section == .all || section == .trackers {
                TeamEntityTrackersSectionView(
                    searchAI: searchAI,
                    folders: folders,
                    team: team,
                    onTranslateStory: jumpToTranslate,
                    onToast: showToast
                )
            }
            if section == .all || section == .prompts {
                TeamPromptFiltersSectionView(
                    searchAI: searchAI,
                    folders: folders,
                    team: team,
                    onToast: showToast
                )
            }
            if section == .all || section == .translate {
                TeamStoryTranslateSectionView(
                    searchAI: searchAI,
                    team: team,
                    storyHash: $translateStoryHash,
                    feedId: $translateFeedId,
                    onToast: showToast
                )
            }
            if section == .all || section == .usage {
                TeamUsageBreakdownSectionView(
                    searchAI: searchAI,
                    team: team
                )
            }
            if section == .all || section == .keys {
                TeamAIKeysSectionView(
                    searchAI: searchAI,
                    team: team,
                    onToast: showToast
                )
            }
        }
        .accessibilityIdentifier("team-search-ai-inline-tab")
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamSearchAISection.allCases) { item in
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
                    .accessibilityIdentifier("team-search-ai-inline-section-\(item.rawValue)")
                }
            }
        }
    }

    private func jumpToTranslate(storyHash: String, feedId: Int?) {
        translateStoryHash = storyHash
        translateFeedId = feedId
        section = .translate
        searchAI.loadTranslations(teamId: team.id, storyHash: storyHash)
        showToast(NBLocalization.text("Story loaded in Translate. Pick a language to translate."))
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

/// Entry group shown inside TeamDialogView.swift (Members tab) leading to the full Search & AI sheet.
struct TeamSearchAIEntryGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    @State private var presentedSection: TeamSearchAISection?

    var body: some View {
        TeamGroup(title: NBLocalization.text("Search & AI")) {
            TeamRow(
                title: NBLocalization.text("Archive search, Ask AI, trackers, prompts, translation & usage"),
                text: NBLocalization.text("Search everything the team has received, ask AI across a folder, track companies, people and topics, share AI prompt filters, translate stories once for the team, review pooled AI & Listen usage, and configure your own AI keys.")
            ) {
                VStack(alignment: .leading, spacing: 8) {
                    navRow(NBLocalization.text("Archive search & saved searches"), symbol: "magnifyingglass", section: .search)
                    navRow(NBLocalization.text("Ask AI across a folder"), symbol: "sparkles", section: .ask)
                    navRow(NBLocalization.text("Company, person & topic trackers"), symbol: "scope", section: .trackers)
                    navRow(NBLocalization.text("Shared AI prompt filters"), symbol: "line.3.horizontal.decrease.circle.fill", section: .prompts)
                    navRow(NBLocalization.text("Team story translation"), symbol: "character.book.closed.fill", section: .translate)
                    navRow(NBLocalization.text("Pooled AI & Listen usage"), symbol: "chart.bar.fill", section: .usage)
                    navRow(NBLocalization.text("Bring your own AI keys"), symbol: "key.fill", section: .keys)
                }
                TeamButton(title: NBLocalization.text("Open Search & AI"), style: .secondary) {
                    presentedSection = .all
                }
                .padding(.top, 4)
                .accessibilityIdentifier("team-search-ai-open")
            }
        }
        .accessibilityIdentifier("team-search-ai-entry-group")
        .sheet(item: $presentedSection) { section in
            TeamSearchAISheetView(
                dialog: dialog,
                searchAI: dialog.searchAI,
                folders: dialog.folders,
                team: team,
                initialSection: section
            )
        }
    }

    private func navRow(_ title: String, symbol: String, section: TeamSearchAISection) -> some View {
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
        .accessibilityIdentifier("team-search-ai-jump-\(section.rawValue)")
    }
}

// MARK: - Main Search & AI Sheet

struct TeamSearchAISheetView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam

    @Environment(\.dismiss) private var dismiss
    @State private var section: TeamSearchAISection
    @State private var toastMessage: String?
    @State private var translateStoryHash = ""
    @State private var translateFeedId: Int?

    init(dialog: TeamDialogModel, searchAI: TeamSearchAIModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, initialSection: TeamSearchAISection = .all) {
        self.dialog = dialog
        self.searchAI = searchAI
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
                                text: NBLocalization.text("This team's plan has ended. Search & AI tools are read-only until the team is active again.")
                            )
                        }
                        if let toastMessage {
                            TeamNotice(kind: .info, title: nil, text: toastMessage)
                        }
                        if section == .all || section == .search {
                            TeamArchiveSearchSectionView(
                                searchAI: searchAI,
                                folders: folders,
                                team: team,
                                onTranslateStory: jumpToTranslate,
                                onToast: showToast
                            )
                        }
                        if section == .all || section == .ask {
                            TeamFolderAskSectionView(
                                searchAI: searchAI,
                                folders: folders,
                                team: team,
                                onTranslateStory: jumpToTranslate,
                                onToast: showToast
                            )
                        }
                        if section == .all || section == .trackers {
                            TeamEntityTrackersSectionView(
                                searchAI: searchAI,
                                folders: folders,
                                team: team,
                                onTranslateStory: jumpToTranslate,
                                onToast: showToast
                            )
                        }
                        if section == .all || section == .prompts {
                            TeamPromptFiltersSectionView(
                                searchAI: searchAI,
                                folders: folders,
                                team: team,
                                onToast: showToast
                            )
                        }
                        if section == .all || section == .translate {
                            TeamStoryTranslateSectionView(
                                searchAI: searchAI,
                                team: team,
                                storyHash: $translateStoryHash,
                                feedId: $translateFeedId,
                                onToast: showToast
                            )
                        }
                        if section == .all || section == .usage {
                            TeamUsageBreakdownSectionView(
                                searchAI: searchAI,
                                team: team
                            )
                        }
                        if section == .all || section == .keys {
                            TeamAIKeysSectionView(
                                searchAI: searchAI,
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
                    searchAI.load(teamId: team.id)
                    folders.loadListing()
                }
            }
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Search & AI"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button {
                        searchAI.load(teamId: team.id)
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
            searchAI.load(teamId: team.id)
            if folders.listing == nil { folders.loadListing() }
        }
    }

    private var sectionBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TeamSearchAISection.allCases) { item in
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
                    .accessibilityIdentifier("team-search-ai-section-\(item.rawValue)")
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
        .background(TeamSheetLook.background)
    }

    private func jumpToTranslate(storyHash: String, feedId: Int?) {
        translateStoryHash = storyHash
        translateFeedId = feedId
        section = .translate
        searchAI.loadTranslations(teamId: team.id, storyHash: storyHash)
        showToast(NBLocalization.text("Story loaded in Translate. Pick a language to translate."))
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

// MARK: - Shared Helpers

private struct TeamSearchAIBadge: View {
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

private struct TeamSearchAIModalShell<Content: View, Trailing: View>: View {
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

private struct TeamUsageProgressBar: View {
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

private struct TeamSearchAIFolderOption: Identifiable, Equatable {
    let id: Int
    let title: String
}

@MainActor private func searchAIFolderOptions(from folders: TeamFoldersModel, team: TeamDialogTeam) -> [TeamSearchAIFolderOption] {
    (folders.listing?.folders ?? []).compactMap { folder in
        guard let id = folder.folderId else { return nil }
        let label = folder.isRoot || folder.title.isEmpty ? team.name : folder.path.joined(separator: " / ")
        return TeamSearchAIFolderOption(id: id, title: label.isEmpty ? folder.title : label)
    }
}

private func openExternalStoryLink(_ raw: String) {
    let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    guard let url = URL(string: trimmed),
          let scheme = url.scheme?.lowercased(),
          scheme == "http" || scheme == "https" else { return }
    UIApplication.shared.open(url)
}

private func formatEpochDate(_ epoch: Int?) -> String? {
    guard let epoch, epoch > 0 else { return nil }
    let text = TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(epoch)))
    return text.isEmpty ? nil : text
}

// MARK: - Section 1: Unified Team Archive Search & Shared Saved Searches

struct TeamArchiveSearchSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onTranslateStory: (String, Int?) -> Void
    let onToast: (String) -> Void

    @State private var query = ""
    @State private var folderId: Int?
    @State private var daysSelection = 0
    @State private var includeTranscripts = true
    @State private var editingSavedSearch: TeamSavedSearchDraft?
    @State private var deletingSavedSearch: TeamSavedSearch?

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamSearchAIFolderOption] { searchAIFolderOptions(from: folders, team: team) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            archiveSearchGroup
            savedSearchesGroup
        }
        .sheet(isPresented: Binding(
            get: { editingSavedSearch != nil },
            set: { if !$0 { editingSavedSearch = nil } }
        )) {
            if let draft = editingSavedSearch {
                TeamSavedSearchEditorSheet(
                    initialDraft: draft,
                    searchAI: searchAI,
                    folders: folders,
                    team: team
                ) {
                    onToast(NBLocalization.text("Saved search updated."))
                }
            }
        }
        .alert(
            Text(verbatim: deletingSavedSearch.map { String(format: NBLocalization.text("Remove saved search %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingSavedSearch != nil }, set: { if !$0 { deletingSavedSearch = nil } }),
            presenting: deletingSavedSearch
        ) { item in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingSavedSearch = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                searchAI.deleteSavedSearch(searchId: item.id) { err in
                    if err == nil { onToast(NBLocalization.text("Saved search removed.")) }
                }
                deletingSavedSearch = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the saved search for everyone on the team."))
        }
    }

    private var archiveSearchGroup: some View {
        TeamGroup(title: NBLocalization.text("Team archive search")) {
            TeamNotice(kind: .info, title: NBLocalization.text("Team archive"), text: TeamSearchAIRules.archiveSearchPrivacyNote)
                .padding(14)

            TeamRowDivider()

            TeamRow(title: NBLocalization.text("Search stories & transcripts")) {
                HStack(spacing: 8) {
                    TextField(NBLocalization.text("Search all team stories and transcripts"), text: $query)
                        .teamField()
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .onSubmit { runSearch() }
                        .accessibilityIdentifier("team-archive-search-input")
                    TeamButton(title: NBLocalization.text("Search"), style: .primary, disabled: searchAI.searchLoading) {
                        runSearch()
                    }
                    .accessibilityIdentifier("team-archive-search-run")
                }

                TeamFlowLayout(spacing: 10) {
                    if !folderChoices.isEmpty {
                        Picker(NBLocalization.text("Folder"), selection: $folderId) {
                            Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .accessibilityIdentifier("team-archive-search-folder")
                    }

                    Picker(NBLocalization.text("Date range"), selection: $daysSelection) {
                        Text(NBLocalization.text("All time")).tag(0)
                        Text(NBLocalization.text("Past 7 days")).tag(7)
                        Text(NBLocalization.text("Past 30 days")).tag(30)
                        Text(NBLocalization.text("Past 90 days")).tag(90)
                        Text(NBLocalization.text("Past year")).tag(365)
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-archive-search-days")
                }

                Toggle(isOn: $includeTranscripts) {
                    Text(NBLocalization.text("Include podcast & video transcripts"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                }
                .tint(TeamSheetLook.accent)
                .accessibilityIdentifier("team-archive-search-transcripts")

                let pinned = searchAI.savedSearches.filter(\.pinned)
                if !pinned.isEmpty {
                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Pinned team searches"))
                        TeamFlowLayout(spacing: 6) {
                            ForEach(pinned) { saved in
                                Button {
                                    applySavedSearch(saved)
                                } label: {
                                    HStack(spacing: 4) {
                                        Image(systemName: "pin.fill")
                                            .font(.system(size: 10, weight: .semibold))
                                            .accessibilityHidden(true)
                                        Text(verbatim: saved.name)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                    }
                                    .foregroundColor(TeamSheetLook.accent)
                                    .padding(.horizontal, 10)
                                    .padding(.vertical, 5)
                                    .background(Capsule().fill(TeamSheetLook.accent.opacity(0.12)))
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("team-pinned-search-\(saved.id)")
                            }
                        }
                    }
                }

                if canEdit {
                    HStack(spacing: 10) {
                        TeamButton(title: NBLocalization.text("Save this search"), style: .secondary) {
                            editingSavedSearch = TeamSavedSearchDraft(
                                name: "",
                                query: query,
                                folderId: folderId,
                                includeTranscripts: includeTranscripts,
                                pinned: false
                            )
                        }
                        .accessibilityIdentifier("team-saved-search-create")
                        Spacer()
                    }
                }
            }

            if searchAI.searchLoading {
                TeamRowDivider()
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if let result = searchAI.searchResult {
                TeamRowDivider()
                if result.isEmpty {
                    TeamDetailLine(text: String(format: NBLocalization.text("No stories or transcripts matched “%@”."), result.query))
                        .padding(14)
                } else {
                    HStack(spacing: 8) {
                        TeamSearchAIBadge(
                            text: String(format: NBLocalization.text("%d stories"), result.totalStories),
                            color: TeamSheetLook.accent,
                            symbol: "doc.text.fill"
                        )
                        if includeTranscripts || result.totalTranscripts > 0 {
                            TeamSearchAIBadge(
                                text: String(format: NBLocalization.text("%d transcripts"), result.totalTranscripts),
                                color: TeamNotifyMark.color(.good),
                                symbol: "waveform"
                            )
                        }
                        Spacer()
                    }
                    .padding(.horizontal, 14)
                    .padding(.top, 12)
                    .padding(.bottom, 6)

                    ForEach(Array(result.stories.enumerated()), id: \.element.id) { index, hit in
                        if index > 0 { TeamRowDivider() }
                        storyHitRow(hit)
                    }

                    if !result.transcripts.isEmpty {
                        TeamRowDivider()
                        TeamFieldLabel(text: NBLocalization.text("Matching transcripts"))
                            .padding(.horizontal, 14)
                            .padding(.top, 12)
                        ForEach(Array(result.transcripts.enumerated()), id: \.element.id) { index, hit in
                            if index > 0 { TeamRowDivider() }
                            transcriptHitRow(hit)
                        }
                    }
                }
            }

            if let err = searchAI.searchError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-archive-search-section")
    }

    private func storyHitRow(_ hit: TeamArchiveStoryHit) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: hit.title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)

            TeamFlowLayout(spacing: 6) {
                if !hit.feedTitle.isEmpty {
                    TeamSearchAIBadge(text: hit.feedTitle, color: TeamSheetLook.accent, symbol: "newspaper.fill")
                }
                if !hit.author.isEmpty {
                    TeamSearchAIBadge(text: hit.author, color: TeamSheetLook.detail, symbol: "person.fill")
                }
                if let dateText = formatEpochDate(hit.publishedAt) {
                    TeamSearchAIBadge(text: dateText, color: TeamSheetLook.detail, symbol: "clock")
                }
            }

            if !hit.snippet.isEmpty {
                TeamDetailLine(text: hit.snippet)
            }

            TeamFlowLayout(spacing: 10) {
                if !hit.permalink.isEmpty {
                    TeamButton(title: NBLocalization.text("Open story"), style: .plain) {
                        openExternalStoryLink(hit.permalink)
                    }
                }
                if canEdit {
                    TeamButton(title: NBLocalization.text("Translate"), style: .secondary) {
                        onTranslateStory(hit.storyHash, hit.feedId > 0 ? hit.feedId : nil)
                    }
                    .accessibilityIdentifier("team-archive-translate-\(hit.storyHash)")
                }
            }
        }
        .padding(14)
    }

    private func transcriptHitRow(_ hit: TeamTranscriptHit) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(verbatim: hit.storyTitle)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                TeamSearchAIBadge(
                    text: TeamSourceRules.mediaKindLabel(hit.mediaKind),
                    color: TeamNotifyMark.color(.good),
                    symbol: hit.mediaKind == .video ? "play.rectangle.fill" : "waveform"
                )
            }
            TeamFlowLayout(spacing: 6) {
                if !hit.feedTitle.isEmpty {
                    TeamSearchAIBadge(text: hit.feedTitle, color: TeamSheetLook.detail)
                }
                if let ts = hit.matchedTimestamp {
                    TeamSearchAIBadge(text: ts, color: TeamSheetLook.accent, symbol: "clock.fill")
                }
                if !hit.durationLabel.isEmpty {
                    TeamSearchAIBadge(text: hit.durationLabel, color: TeamSheetLook.detail)
                }
            }
            if !hit.snippet.isEmpty {
                TeamDetailLine(text: hit.snippet)
            }
            if !hit.storyPermalink.isEmpty {
                TeamButton(title: NBLocalization.text("Open episode"), style: .plain) {
                    openExternalStoryLink(hit.storyPermalink)
                }
            }
        }
        .padding(14)
    }

    private var savedSearchesGroup: some View {
        TeamGroup(title: NBLocalization.text("Shared saved searches")) {
            if searchAI.savedSearchesLoading && searchAI.savedSearches.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if searchAI.savedSearches.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No shared saved searches yet. Save a search above so any teammate can run it in one tap."))
                    .padding(14)
            } else {
                ForEach(Array(searchAI.savedSearches.enumerated()), id: \.element.id) { index, saved in
                    if index > 0 { TeamRowDivider() }
                    savedSearchRow(saved)
                }
            }

            if let err = searchAI.savedSearchesError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Add saved search"), style: .secondary) {
                        editingSavedSearch = TeamSavedSearchDraft()
                    }
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-saved-searches-section")
    }

    private func savedSearchRow(_ saved: TeamSavedSearch) -> some View {
        let busy = searchAI.savedSearchBusyIds.contains(saved.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(verbatim: saved.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                if saved.pinned {
                    TeamSearchAIBadge(text: NBLocalization.text("Pinned"), color: TeamSheetLook.accent, symbol: "pin.fill")
                }
            }

            Text(verbatim: saved.query)
                .font(.system(size: 13, design: .monospaced))
                .foregroundColor(TeamSheetLook.detail)

            TeamFlowLayout(spacing: 6) {
                if let folderTitle = saved.folderTitle {
                    TeamSearchAIBadge(text: folderTitle, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                } else {
                    TeamSearchAIBadge(text: NBLocalization.text("All team folders"), color: TeamSheetLook.detail, symbol: "folder")
                }
                if saved.includeTranscripts {
                    TeamSearchAIBadge(text: NBLocalization.text("Includes transcripts"), color: TeamSheetLook.detail, symbol: "waveform")
                }
                if let creator = saved.createdBy {
                    TeamSearchAIBadge(text: String(format: NBLocalization.text("By %@"), creator), color: TeamSheetLook.detail)
                }
            }

            TeamFlowLayout(spacing: 10) {
                TeamButton(title: NBLocalization.text("Run"), style: .secondary, disabled: busy) {
                    applySavedSearch(saved)
                }
                if canEdit {
                    TeamButton(title: NBLocalization.text("Edit"), style: .plain, disabled: busy) {
                        editingSavedSearch = TeamSavedSearchDraft(savedSearch: saved)
                    }
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingSavedSearch = saved
                    }
                }
            }
        }
        .padding(14)
    }

    private func runSearch() {
        searchAI.searchArchive(
            teamId: team.id,
            query: query,
            folderId: folderId,
            days: daysSelection > 0 ? daysSelection : nil,
            includeTranscripts: includeTranscripts
        )
    }

    private func applySavedSearch(_ saved: TeamSavedSearch) {
        query = saved.query
        folderId = saved.folderId
        includeTranscripts = saved.includeTranscripts
        runSearch()
    }
}

private struct TeamSavedSearchEditorSheet: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamSavedSearchDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamSavedSearchDraft, searchAI: TeamSearchAIModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.searchAI = searchAI
        self.folders = folders
        self.team = team
        self.onSaved = onSaved
    }

    var body: some View {
        let choices = searchAIFolderOptions(from: folders, team: team)
        TeamSearchAIModalShell(
            title: draft.searchId == nil ? NBLocalization.text("Save team search") : NBLocalization.text("Edit saved search")
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Saved search")) {
                        TeamRow(title: NBLocalization.text("Name")) {
                            TextField(NBLocalization.text("e.g. Quantum Battery Watch"), text: $draft.name)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Query")) {
                            TextField(NBLocalization.text("Search keywords or \"exact phrase\""), text: $draft.query)
                                .teamField()
                                .textInputAutocapitalization(.never)
                                .autocorrectionDisabled(true)
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Folder scope")) {
                            Picker(NBLocalization.text("Folder scope"), selection: $draft.folderId) {
                                Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(Optional(folder.id))
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Options")) {
                            Toggle(isOn: $draft.includeTranscripts) {
                                Text(NBLocalization.text("Include podcast & video transcripts"))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                            }
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)

                            Toggle(isOn: $draft.pinned) {
                                Text(NBLocalization.text("Pin to top of archive search"))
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
        if let err = TeamSearchAIRules.validateSavedSearch(name: draft.name, query: draft.query) {
            error = err
            return
        }
        saving = true
        error = nil
        searchAI.saveSavedSearch(draft) { _, err in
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

// MARK: - Section 2: Ask AI Across a Team Folder

struct TeamFolderAskSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onTranslateStory: (String, Int?) -> Void
    let onToast: (String) -> Void

    @State private var folderId: Int?
    @State private var days = 7
    @State private var question = ""
    @State private var selectedEntryId: Int?
    @State private var deletingEntry: TeamFolderAskEntry?

    private var canEdit: Bool { team.isActive }
    private var folderChoices: [TeamSearchAIFolderOption] { searchAIFolderOptions(from: folders, team: team) }

    private var displayedEntry: TeamFolderAskEntry? {
        if let selectedEntryId, let found = searchAI.askHistory.first(where: { $0.id == selectedEntryId }) {
            return found
        }
        return searchAI.latestAsk ?? searchAI.askHistory.first
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            askComposerGroup
            if let entry = displayedEntry {
                askAnswerGroup(entry)
            }
            askHistoryGroup
        }
        .alert(
            Text(NBLocalization.text("Remove this Q&A from team history?")),
            isPresented: Binding(get: { deletingEntry != nil }, set: { if !$0 { deletingEntry = nil } }),
            presenting: deletingEntry
        ) { entry in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingEntry = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                searchAI.deleteAskEntry(askId: entry.id) { err in
                    if err == nil {
                        if selectedEntryId == entry.id { selectedEntryId = nil }
                        onToast(NBLocalization.text("Removed from team Q&A history."))
                    }
                }
                deletingEntry = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This deletes the saved answer for all teammates."))
        }
    }

    private var askComposerGroup: some View {
        TeamGroup(title: NBLocalization.text("Ask AI across a team folder")) {
            TeamRow(
                title: NBLocalization.text("Ask a question grounded in team stories"),
                text: NBLocalization.text("Ask what happened across a team folder or the whole team over the past 7, 14, or 30 days. Answers cite specific stories and are shared with teammates who can see that folder.")
            ) {
                if !folderChoices.isEmpty {
                    HStack(spacing: 8) {
                        TeamFieldLabel(text: NBLocalization.text("Folder:"))
                        Picker(NBLocalization.text("Folder"), selection: $folderId) {
                            Text(NBLocalization.text("All visible team folders")).tag(Optional<Int>.none)
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .disabled(!canEdit || searchAI.asking)
                        .accessibilityIdentifier("team-ask-folder-picker")
                    }
                }

                TeamChoice(
                    options: [
                        ("7", NBLocalization.text("7d")),
                        ("14", NBLocalization.text("14d")),
                        ("30", NBLocalization.text("30d")),
                    ],
                    selected: String(days),
                    disabled: !canEdit || searchAI.asking
                ) { picked in
                    if let parsed = Int(picked) { days = parsed }
                }

                TeamTextEditor(
                    text: $question,
                    placeholder: NBLocalization.text("e.g. What happened with our competitors this week?"),
                    height: 82
                )
                .disabled(!canEdit || searchAI.asking)
                .accessibilityIdentifier("team-ask-question-input")

                HStack {
                    TeamFieldLabel(text: String(
                        format: NBLocalization.text("%1$d / %2$d characters"),
                        TeamSearchAIRules.collapseWhitespace(question).count,
                        TeamSearchAIRules.maxQuestionLength
                    ))
                    Spacer()
                    if canEdit {
                        TeamButton(
                            title: searchAI.asking ? NBLocalization.text("Asking AI...") : NBLocalization.text("Ask AI"),
                            style: .primary,
                            disabled: searchAI.asking || TeamSearchAIRules.collapseWhitespace(question).isEmpty
                        ) {
                            runAsk()
                        }
                        .accessibilityIdentifier("team-ask-run-button")
                    }
                }
            }

            if let err = searchAI.askError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-folder-ask-section")
    }

    private func askAnswerGroup(_ entry: TeamFolderAskEntry) -> some View {
        TeamGroup(title: NBLocalization.text("Answer")) {
            VStack(alignment: .leading, spacing: 10) {
                Text(verbatim: entry.question)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)

                TeamFlowLayout(spacing: 6) {
                    if !entry.folderTitle.isEmpty {
                        TeamSearchAIBadge(text: entry.folderTitle, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                    }
                    TeamSearchAIBadge(
                        text: String(format: NBLocalization.text("Past %dd"), entry.days),
                        color: TeamSheetLook.detail,
                        symbol: "calendar"
                    )
                    TeamSearchAIBadge(
                        text: String(format: NBLocalization.text("%d stories"), entry.storyCount),
                        color: TeamSheetLook.detail,
                        symbol: "doc.text"
                    )
                    if entry.usedByok {
                        TeamSearchAIBadge(text: NBLocalization.text("BYOK"), color: TeamSheetLook.accent, symbol: "key.fill")
                    }
                    if !entry.model.isEmpty {
                        TeamSearchAIBadge(text: entry.model, color: TeamSheetLook.detail, symbol: "cpu")
                    }
                    if let askedBy = entry.askedBy {
                        TeamSearchAIBadge(text: String(format: NBLocalization.text("Asked by %@"), askedBy), color: TeamSheetLook.detail)
                    }
                }

                Text(verbatim: entry.displayAnswer)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)

                if !entry.citations.isEmpty {
                    TeamRowDivider()
                    TeamFieldLabel(text: NBLocalization.text("Citations"))
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(Array(entry.citations.enumerated()), id: \.element.id) { index, citation in
                            VStack(alignment: .leading, spacing: 4) {
                                HStack(alignment: .top, spacing: 6) {
                                    Text(verbatim: "[\(index + 1)]")
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamSheetLook.accent)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(verbatim: citation.title)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                            .foregroundColor(TeamSheetLook.text)
                                            .fixedSize(horizontal: false, vertical: true)
                                        if !citation.feedTitle.isEmpty {
                                            TeamDetailLine(text: citation.feedTitle)
                                        }
                                    }
                                    Spacer(minLength: 4)
                                }
                                TeamFlowLayout(spacing: 10) {
                                    if !citation.permalink.isEmpty {
                                        TeamButton(title: NBLocalization.text("Open story"), style: .plain) {
                                            openExternalStoryLink(citation.permalink)
                                        }
                                    }
                                    if canEdit && !citation.storyHash.isEmpty {
                                        TeamButton(title: NBLocalization.text("Translate"), style: .plain) {
                                            onTranslateStory(citation.storyHash, nil)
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
            }
            .padding(14)
        }
        .accessibilityIdentifier("team-folder-ask-answer")
    }

    private var askHistoryGroup: some View {
        TeamGroup(title: NBLocalization.text("Shared Q&A history")) {
            if searchAI.askLoading && searchAI.askHistory.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if searchAI.askHistory.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No team folder questions yet. Ask a question above to build shared team Q&A."))
                    .padding(14)
            } else {
                ForEach(Array(searchAI.askHistory.enumerated()), id: \.element.id) { index, item in
                    if index > 0 { TeamRowDivider() }
                    askHistoryRow(item)
                }
            }
        }
        .accessibilityIdentifier("team-folder-ask-history")
    }

    private func askHistoryRow(_ item: TeamFolderAskEntry) -> some View {
        let selected = displayedEntry?.id == item.id
        let busy = searchAI.askBusyIds.contains(item.id)
        return VStack(alignment: .leading, spacing: 6) {
            Button {
                selectedEntryId = item.id
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Text(verbatim: item.question)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                            .foregroundColor(selected ? TeamSheetLook.accent : TeamSheetLook.text)
                            .multilineTextAlignment(.leading)
                        Spacer(minLength: 4)
                        if selected {
                            TeamSearchAIBadge(text: NBLocalization.text("Viewing"), color: TeamSheetLook.accent)
                        }
                    }
                    TeamFlowLayout(spacing: 6) {
                        if !item.folderTitle.isEmpty {
                            TeamSearchAIBadge(text: item.folderTitle, color: TeamSheetLook.detail, symbol: "folder.fill")
                        }
                        if item.usedByok {
                            TeamSearchAIBadge(text: NBLocalization.text("BYOK"), color: TeamSheetLook.accent, symbol: "key.fill")
                        }
                        if !item.citations.isEmpty {
                            TeamSearchAIBadge(
                                text: String(format: NBLocalization.text("%d citations"), item.citations.count),
                                color: TeamSheetLook.detail
                            )
                        }
                        if let who = item.askedBy {
                            TeamSearchAIBadge(text: who, color: TeamSheetLook.detail)
                        }
                        if let ts = formatEpochDate(item.createdAt) {
                            TeamSearchAIBadge(text: ts, color: TeamSheetLook.detail)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if canEdit {
                HStack {
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingEntry = item
                    }
                    Spacer()
                }
            }
        }
        .padding(14)
    }

    private func runAsk() {
        searchAI.askFolder(question: question, folderId: folderId, days: days) { entry, err in
            if err == nil, let entry {
                selectedEntryId = entry.id
                question = ""
                onToast(NBLocalization.text("AI answer saved to team history."))
            }
        }
    }
}

// MARK: - Section 3: Company, Person & Topic Entity Trackers

struct TeamEntityTrackersSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onTranslateStory: (String, Int?) -> Void
    let onToast: (String) -> Void

    @State private var kindFilter = "all"
    @State private var editingDraft: TeamEntityTrackerDraft?
    @State private var inspectingTracker: TeamEntityTracker?
    @State private var deletingTracker: TeamEntityTracker?

    private var canEdit: Bool { team.isActive }

    private var filteredTrackers: [TeamEntityTracker] {
        searchAI.trackers.filter { kindFilter == "all" || $0.kind.rawValue == kindFilter }
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Company, person & topic trackers")) {
            TeamRow(
                title: NBLocalization.text("Follow names & aliases across team feeds"),
                text: NBLocalization.text("Track companies, people, or topics with optional aliases (such as ticker symbols or abbreviations) across visible team folders.")
            ) {
                TeamChoice(
                    options: [
                        ("all", NBLocalization.text("All")),
                        ("company", NBLocalization.text("Company")),
                        ("person", NBLocalization.text("Person")),
                        ("topic", NBLocalization.text("Topic")),
                    ],
                    selected: kindFilter,
                    disabled: false
                ) { picked in
                    kindFilter = picked
                }
            }

            TeamRowDivider()

            if searchAI.trackersLoading && searchAI.trackers.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if filteredTrackers.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No entity trackers match this filter yet. Add a company, person, or topic to monitor across team feeds."))
                    .padding(14)
            } else {
                ForEach(Array(filteredTrackers.enumerated()), id: \.element.id) { index, tracker in
                    if index > 0 { TeamRowDivider() }
                    trackerRow(tracker)
                }
            }

            if let err = searchAI.trackersError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }

            if canEdit {
                TeamRowDivider()
                HStack {
                    TeamButton(title: NBLocalization.text("Add tracker"), style: .secondary) {
                        editingDraft = TeamEntityTrackerDraft()
                    }
                    .accessibilityIdentifier("team-tracker-add-open")
                    Spacer()
                }
                .padding(14)
            }
        }
        .accessibilityIdentifier("team-entity-trackers-section")
        .sheet(isPresented: Binding(
            get: { editingDraft != nil },
            set: { if !$0 { editingDraft = nil } }
        )) {
            if let draft = editingDraft {
                TeamEntityTrackerEditorSheet(
                    initialDraft: draft,
                    searchAI: searchAI,
                    folders: folders,
                    team: team
                ) {
                    onToast(NBLocalization.text("Tracker saved."))
                }
            }
        }
        .sheet(item: $inspectingTracker) { tracker in
            TeamEntityMatchesSheet(
                tracker: tracker,
                searchAI: searchAI,
                team: team,
                onTranslateStory: { hash, feedId in
                    inspectingTracker = nil
                    onTranslateStory(hash, feedId)
                }
            )
        }
        .alert(
            Text(verbatim: deletingTracker.map { String(format: NBLocalization.text("Stop tracking %@?"), $0.name) } ?? ""),
            isPresented: Binding(get: { deletingTracker != nil }, set: { if !$0 { deletingTracker = nil } }),
            presenting: deletingTracker
        ) { tracker in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingTracker = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                searchAI.deleteTracker(trackerId: tracker.id) { err in
                    if err == nil { onToast(NBLocalization.text("Tracker removed.")) }
                }
                deletingTracker = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the tracker for everyone on the team."))
        }
    }

    private func trackerRow(_ tracker: TeamEntityTracker) -> some View {
        let busy = searchAI.trackerBusyIds.contains(tracker.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(verbatim: tracker.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                TeamSearchAIBadge(
                    text: String(format: NBLocalization.text("%d in 7d"), tracker.recentMatches),
                    color: tracker.recentMatches > 0 ? TeamNotifyMark.color(.good) : TeamSheetLook.detail
                )
            }

            TeamFlowLayout(spacing: 6) {
                TeamSearchAIBadge(
                    text: TeamSearchAIRules.entityKindLabel(tracker.kind),
                    color: TeamSheetLook.accent,
                    symbol: TeamSearchAIRules.entityKindSymbol(tracker.kind)
                )
                if !tracker.enabled {
                    TeamSearchAIBadge(text: NBLocalization.text("Paused"), color: TeamFolderLook.amber)
                }
                if let folderTitle = tracker.folderTitle {
                    TeamSearchAIBadge(text: folderTitle, color: TeamNotifyMark.color(.good), symbol: "folder.fill")
                }
                ForEach(tracker.aliases, id: \.self) { alias in
                    TeamSearchAIBadge(text: alias, color: TeamSheetLook.detail)
                }
            }

            if !tracker.notes.isEmpty {
                TeamDetailLine(text: tracker.notes)
            }

            TeamFlowLayout(spacing: 10) {
                TeamButton(title: NBLocalization.text("Matches"), style: .secondary, disabled: busy) {
                    inspectingTracker = tracker
                }
                .accessibilityIdentifier("team-tracker-matches-\(tracker.id)")

                if canEdit {
                    TeamButton(title: NBLocalization.text("Edit"), style: .plain, disabled: busy) {
                        editingDraft = TeamEntityTrackerDraft(tracker: tracker)
                    }
                    TeamButton(
                        title: tracker.enabled ? NBLocalization.text("Pause") : NBLocalization.text("Resume"),
                        style: .plain,
                        disabled: busy
                    ) {
                        searchAI.toggleTracker(tracker)
                    }
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingTracker = tracker
                    }
                }
            }
        }
        .padding(14)
    }
}

private struct TeamEntityTrackerEditorSheet: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamEntityTrackerDraft
    @State private var saving = false
    @State private var error: String?

    init(initialDraft: TeamEntityTrackerDraft, searchAI: TeamSearchAIModel, folders: TeamFoldersModel,
         team: TeamDialogTeam, onSaved: @escaping () -> Void) {
        self._draft = State(initialValue: initialDraft)
        self.searchAI = searchAI
        self.folders = folders
        self.team = team
        self.onSaved = onSaved
    }

    var body: some View {
        let choices = searchAIFolderOptions(from: folders, team: team)
        TeamSearchAIModalShell(
            title: draft.trackerId == nil ? NBLocalization.text("New entity tracker") : NBLocalization.text("Edit entity tracker")
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Entity details")) {
                        TeamRow(title: NBLocalization.text("Name")) {
                            TextField(NBLocalization.text("e.g. Acme Corp, Jane Doe, Solid-State Batteries"), text: $draft.name)
                                .teamField()
                                .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Type")) {
                            TeamChoice(
                                options: TeamEntityKind.allCases.map { ($0.rawValue, TeamSearchAIRules.entityKindLabel($0)) },
                                selected: draft.kind.rawValue,
                                disabled: saving
                            ) { picked in
                                draft.kind = TeamEntityKind(rawOrDefault: picked)
                            }
                        }
                        TeamRowDivider()
                        TeamRow(
                            title: NBLocalization.text("Aliases (optional)"),
                            text: NBLocalization.text("Separate ticker symbols, abbreviations, or alternate names with commas or new lines. Matches use whole-word boundaries.")
                        ) {
                            TextField(NBLocalization.text("e.g. ACME, Acme Labs"), text: $draft.aliasesText)
                                .teamField()
                                .disabled(saving)
                            let preview = draft.parsedAliases
                            if !preview.isEmpty {
                                TeamFlowLayout(spacing: 6) {
                                    ForEach(preview, id: \.self) { alias in
                                        TeamSearchAIBadge(text: alias, color: TeamSheetLook.accent)
                                    }
                                }
                            }
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Folder scope")) {
                            Picker(NBLocalization.text("Folder scope"), selection: $draft.folderId) {
                                Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                                ForEach(choices) { folder in
                                    Text(verbatim: folder.title).tag(Optional(folder.id))
                                }
                            }
                            .pickerStyle(.menu)
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Notes (optional)")) {
                            TeamTextEditor(
                                text: $draft.notes,
                                placeholder: NBLocalization.text("Context for teammates watching this entity"),
                                height: 74
                            )
                            .disabled(saving)
                        }
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Status")) {
                            Toggle(isOn: $draft.enabled) {
                                Text(NBLocalization.text("Tracker active"))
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
        if let err = TeamSearchAIRules.validateEntityTracker(name: draft.name, kind: draft.kind, notes: draft.notes) {
            error = err
            return
        }
        saving = true
        error = nil
        searchAI.saveTracker(draft) { _, err in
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

private struct TeamEntityMatchesSheet: View {
    let tracker: TeamEntityTracker
    @ObservedObject var searchAI: TeamSearchAIModel
    let team: TeamDialogTeam
    let onTranslateStory: (String, Int?) -> Void

    @State private var days = 30

    var body: some View {
        TeamSearchAIModalShell(
            title: tracker.name,
            cancelTitle: NBLocalization.text("Done")
        ) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamGroup(title: NBLocalization.text("Matching stories")) {
                        TeamRow(title: NBLocalization.text("Window")) {
                            TeamChoice(
                                options: [
                                    ("7", NBLocalization.text("7d")),
                                    ("30", NBLocalization.text("30d")),
                                    ("90", NBLocalization.text("90d")),
                                    ("180", NBLocalization.text("180d")),
                                ],
                                selected: String(days),
                                disabled: searchAI.trackerMatchesLoading
                            ) { picked in
                                if let parsed = Int(picked) {
                                    days = parsed
                                    searchAI.loadTrackerMatches(teamId: team.id, trackerId: tracker.id, days: parsed)
                                }
                            }
                        }

                        TeamRowDivider()

                        if searchAI.trackerMatchesLoading {
                            ProgressView()
                                .frame(maxWidth: .infinity)
                                .padding(16)
                        } else if let result = searchAI.trackerMatches, result.tracker.id == tracker.id {
                            if result.matches.isEmpty {
                                TeamDetailLine(text: String(
                                    format: NBLocalization.text("No stories matched %1$@ in the past %2$d days."),
                                    tracker.name,
                                    result.days
                                ))
                                .padding(14)
                            } else {
                                ForEach(Array(result.matches.enumerated()), id: \.element.id) { index, match in
                                    if index > 0 { TeamRowDivider() }
                                    VStack(alignment: .leading, spacing: 6) {
                                        Text(verbatim: match.title)
                                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                            .foregroundColor(TeamSheetLook.text)
                                        TeamFlowLayout(spacing: 6) {
                                            if !match.matchedTerm.isEmpty {
                                                TeamSearchAIBadge(
                                                    text: String(format: NBLocalization.text("Matched: %@"), match.matchedTerm),
                                                    color: TeamNotifyMark.color(.good),
                                                    symbol: "scope"
                                                )
                                            }
                                            if !match.feedTitle.isEmpty {
                                                TeamSearchAIBadge(text: match.feedTitle, color: TeamSheetLook.accent)
                                            }
                                            if let dt = formatEpochDate(match.publishedAt) {
                                                TeamSearchAIBadge(text: dt, color: TeamSheetLook.detail)
                                            }
                                        }
                                        if !match.snippet.isEmpty {
                                            TeamDetailLine(text: match.snippet)
                                        }
                                        TeamFlowLayout(spacing: 10) {
                                            if !match.permalink.isEmpty {
                                                TeamButton(title: NBLocalization.text("Open story"), style: .plain) {
                                                    openExternalStoryLink(match.permalink)
                                                }
                                            }
                                            if team.isActive {
                                                TeamButton(title: NBLocalization.text("Translate"), style: .secondary) {
                                                    onTranslateStory(match.storyHash, match.feedId > 0 ? match.feedId : nil)
                                                }
                                            }
                                        }
                                    }
                                    .padding(14)
                                }
                            }
                        } else if let err = searchAI.trackerMatchesError {
                            TeamErrorText(text: err).padding(14)
                        }
                    }
                }
                .padding(16)
                .frame(maxWidth: 640, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
        }
        .task {
            searchAI.loadTrackerMatches(teamId: team.id, trackerId: tracker.id, days: days)
        }
    }
}

// MARK: - Section 4: Shared AI Prompt Filters

struct TeamPromptFiltersSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    @ObservedObject var folders: TeamFoldersModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var selectedFolderId: Int?
    @State private var filterFolderScopeId: Int?
    @State private var classifierType: TeamPromptFilterType = .focus
    @State private var promptText = ""
    @State private var includeImages = false
    @State private var deletingFilter: TeamPromptFilter?

    private var canEdit: Bool { team.isActive && searchAI.promptFiltersCanEdit }
    private var folderChoices: [TeamSearchAIFolderOption] { searchAIFolderOptions(from: folders, team: team) }

    private var effectiveFolderId: Int? {
        if let selectedFolderId, folderChoices.contains(where: { $0.id == selectedFolderId }) {
            return selectedFolderId
        }
        return folderChoices.first?.id
    }

    private var visibleFilters: [TeamPromptFilter] {
        guard let filterFolderScopeId else { return searchAI.promptFilters }
        return searchAI.promptFilters.filter { $0.folderId == filterFolderScopeId }
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Shared AI prompt filters")) {
            TeamRow(
                title: NBLocalization.text("Focus or hide stories across a team folder"),
                text: NBLocalization.text("Describe in plain language which stories to highlight in Focus or hide for everyone in a team folder.")
            ) {
                if folderChoices.isEmpty {
                    TeamDetailLine(text: NBLocalization.text("Create a team folder first to attach shared AI prompt filters."))
                } else {
                    HStack(spacing: 8) {
                        TeamFieldLabel(text: NBLocalization.text("Folder:"))
                        Picker(NBLocalization.text("Folder"), selection: Binding(
                            get: { effectiveFolderId },
                            set: { selectedFolderId = $0 }
                        )) {
                            ForEach(folderChoices) { folder in
                                Text(verbatim: folder.title).tag(Optional(folder.id))
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .disabled(!canEdit || searchAI.promptFiltersSaving)
                        .accessibilityIdentifier("team-prompt-folder-picker")
                    }

                    TeamChoice(
                        options: [
                            (TeamPromptFilterType.focus.rawValue, NBLocalization.text("Focus")),
                            (TeamPromptFilterType.hidden.rawValue, NBLocalization.text("Hide")),
                        ],
                        selected: classifierType.rawValue,
                        disabled: !canEdit || searchAI.promptFiltersSaving
                    ) { picked in
                        classifierType = TeamPromptFilterType(rawOrDefault: picked)
                    }

                    TeamTextEditor(
                        text: $promptText,
                        placeholder: NBLocalization.text("e.g. Highlight municipal bond issuances and transit grants"),
                        height: 76
                    )
                    .disabled(!canEdit || searchAI.promptFiltersSaving)
                    .accessibilityIdentifier("team-prompt-input")

                    Toggle(isOn: $includeImages) {
                        Text(NBLocalization.text("Include story images when evaluating prompt"))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    .tint(TeamSheetLook.accent)
                    .disabled(!canEdit || searchAI.promptFiltersSaving)

                    HStack {
                        TeamFieldLabel(text: String(
                            format: NBLocalization.text("%1$d / %2$d characters"),
                            TeamSearchAIRules.collapseWhitespace(promptText).count,
                            TeamSearchAIRules.maxPromptLength
                        ))
                        Spacer()
                        if canEdit {
                            TeamButton(
                                title: searchAI.promptFiltersSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save filter"),
                                style: .primary,
                                disabled: searchAI.promptFiltersSaving || TeamSearchAIRules.collapseWhitespace(promptText).isEmpty
                            ) {
                                saveFilter()
                            }
                            .accessibilityIdentifier("team-prompt-save")
                        }
                    }
                }
            }

            if !folderChoices.isEmpty && !searchAI.promptFilters.isEmpty {
                TeamRowDivider()
                HStack(spacing: 8) {
                    TeamFieldLabel(text: NBLocalization.text("Show filters for:"))
                    Picker(NBLocalization.text("Filter list by folder"), selection: $filterFolderScopeId) {
                        Text(NBLocalization.text("All team folders")).tag(Optional<Int>.none)
                        ForEach(folderChoices) { folder in
                            Text(verbatim: folder.title).tag(Optional(folder.id))
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    Spacer()
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
            }

            TeamRowDivider()

            if searchAI.promptFiltersLoading && searchAI.promptFilters.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else if visibleFilters.isEmpty {
                TeamDetailLine(text: NBLocalization.text("No shared AI prompt filters yet."))
                    .padding(14)
            } else {
                ForEach(Array(visibleFilters.enumerated()), id: \.element.id) { index, filter in
                    if index > 0 { TeamRowDivider() }
                    promptFilterRow(filter)
                }
            }

            if let err = searchAI.promptFiltersError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-prompt-filters-section")
        .alert(
            Text(NBLocalization.text("Remove this AI prompt filter?")),
            isPresented: Binding(get: { deletingFilter != nil }, set: { if !$0 { deletingFilter = nil } }),
            presenting: deletingFilter
        ) { filter in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingFilter = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                searchAI.deletePromptFilter(filterId: filter.id) { err in
                    if err == nil { onToast(NBLocalization.text("AI prompt filter removed.")) }
                }
                deletingFilter = nil
            }
        } message: { filter in
            Text(verbatim: filter.prompt)
        }
    }

    private func promptFilterRow(_ filter: TeamPromptFilter) -> some View {
        let busy = searchAI.promptFilterBusyIds.contains(filter.id)
        let badgeColor: Color = filter.classifierType == .focus ? TeamNotifyMark.color(.good) : TeamSheetLook.refusal
        return VStack(alignment: .leading, spacing: 6) {
            TeamFlowLayout(spacing: 6) {
                TeamSearchAIBadge(
                    text: TeamSearchAIRules.promptFilterTypeLabel(filter.classifierType),
                    color: badgeColor,
                    symbol: filter.classifierType == .focus ? "star.fill" : "eye.slash.fill"
                )
                if !filter.folderTitle.isEmpty {
                    TeamSearchAIBadge(text: filter.folderTitle, color: TeamSheetLook.accent, symbol: "folder.fill")
                }
                if filter.includeImages {
                    TeamSearchAIBadge(text: NBLocalization.text("Images"), color: TeamSheetLook.detail, symbol: "photo")
                }
            }

            Text(verbatim: filter.prompt)
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)

            if canEdit {
                HStack {
                    TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                        deletingFilter = filter
                    }
                    Spacer()
                }
            }
        }
        .padding(14)
    }

    private func saveFilter() {
        searchAI.savePromptFilter(
            folderId: effectiveFolderId,
            prompt: promptText,
            classifierType: classifierType,
            includeImages: includeImages
        ) { _, err in
            if err == nil {
                promptText = ""
                includeImages = false
                onToast(NBLocalization.text("Shared AI prompt filter saved."))
            }
        }
    }
}

// MARK: - Section 5: Team Story Translation

struct TeamStoryTranslateSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    let team: TeamDialogTeam
    @Binding var storyHash: String
    @Binding var feedId: Int?
    let onToast: (String) -> Void

    @State private var targetLanguage = "es"

    private var canEdit: Bool { team.isActive }
    private var languages: [TeamTranslationLanguage] {
        searchAI.translationLanguages.isEmpty ? TeamSearchAIRules.supportedLanguages : searchAI.translationLanguages
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Team story translation")) {
            TeamRow(
                title: NBLocalization.text("Translate once, cached for the whole team"),
                text: NBLocalization.text("Enter a team story hash (or tap Translate on any search hit or citation). Translations are cached per language so teammates reuse them instantly.")
            ) {
                HStack(spacing: 8) {
                    TextField(NBLocalization.text("Story hash (e.g. 12345:abc123)"), text: $storyHash)
                        .teamField()
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .onChange(of: storyHash) { _, _ in
                            feedId = nil
                        }
                        .accessibilityIdentifier("team-translate-story-hash")

                    TeamButton(title: NBLocalization.text("Check cache"), style: .secondary, disabled: searchAI.translateLoading) {
                        searchAI.loadTranslations(teamId: team.id, storyHash: storyHash)
                    }
                }

                HStack(spacing: 8) {
                    TeamFieldLabel(text: NBLocalization.text("Language:"))
                    Picker(NBLocalization.text("Target language"), selection: $targetLanguage) {
                        ForEach(languages) { lang in
                            Text(verbatim: "\(lang.name) (\(lang.code))").tag(lang.code)
                        }
                    }
                    .pickerStyle(.menu)
                    .tint(TeamSheetLook.accent)
                    .accessibilityIdentifier("team-translate-language-picker")
                }

                if canEdit {
                    TeamFlowLayout(spacing: 10) {
                        TeamButton(
                            title: searchAI.translating ? NBLocalization.text("Translating...") : NBLocalization.text("Translate"),
                            style: .primary,
                            disabled: searchAI.translating || storyHash.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        ) {
                            runTranslate(force: false)
                        }
                        .accessibilityIdentifier("team-translate-run")

                        if let active = searchAI.activeTranslation,
                           active.storyHash == storyHash.trimmingCharacters(in: .whitespacesAndNewlines),
                           active.targetLanguage == targetLanguage {
                            TeamButton(
                                title: NBLocalization.text("Re-translate"),
                                style: .secondary,
                                disabled: searchAI.translating
                            ) {
                                runTranslate(force: true)
                            }
                        }
                    }
                }

                if !searchAI.storyTranslations.isEmpty {
                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Cached team translations"))
                        TeamFlowLayout(spacing: 6) {
                            ForEach(searchAI.storyTranslations) { tr in
                                let selected = searchAI.activeTranslation?.id == tr.id
                                Button {
                                    targetLanguage = tr.targetLanguage
                                    searchAI.selectTranslation(tr)
                                } label: {
                                    Text(verbatim: tr.targetLanguageName)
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

            if let translation = searchAI.activeTranslation {
                TeamRowDivider()
                VStack(alignment: .leading, spacing: 8) {
                    TeamFlowLayout(spacing: 6) {
                        TeamSearchAIBadge(
                            text: translation.targetLanguageName,
                            color: TeamSheetLook.accent,
                            symbol: "character.book.closed.fill"
                        )
                        TeamSearchAIBadge(
                            text: translation.cached ? NBLocalization.text("Cached for team") : NBLocalization.text("Fresh translation"),
                            color: translation.cached ? TeamNotifyMark.color(.good) : TeamFolderLook.amber,
                            symbol: translation.cached ? "bolt.fill" : "sparkles"
                        )
                        if translation.usedByok {
                            TeamSearchAIBadge(text: NBLocalization.text("BYOK"), color: TeamSheetLook.accent, symbol: "key.fill")
                        }
                        if let who = translation.translatedBy {
                            TeamSearchAIBadge(text: String(format: NBLocalization.text("By %@"), who), color: TeamSheetLook.detail)
                        }
                    }

                    if !translation.translatedTitle.isEmpty {
                        Text(verbatim: translation.translatedTitle)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .headline))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }

                    let bodyText = translation.translatedPlainBody
                    if !bodyText.isEmpty {
                        Text(verbatim: bodyText)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .body))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                }
                .padding(14)
                .accessibilityIdentifier("team-translate-result")
            }

            if let err = searchAI.translateError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-story-translate-section")
    }

    private func runTranslate(force: Bool) {
        searchAI.translateStory(
            storyHash: storyHash,
            targetLanguage: targetLanguage,
            feedId: feedId,
            force: force
        ) { tr, err in
            if err == nil, let tr {
                if tr.cached {
                    onToast(String(format: NBLocalization.text("Served team-cached %@ translation."), tr.targetLanguageName))
                } else {
                    onToast(String(format: NBLocalization.text("Translated story to %@ and cached for the team."), tr.targetLanguageName))
                }
            }
        }
    }
}

// MARK: - Section 6: Pooled AI & Listen Usage Breakdown

struct TeamUsageBreakdownSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    let team: TeamDialogTeam

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            windowHeaderGroup
            if searchAI.usageLoading && searchAI.usage == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(20)
            } else if let usage = searchAI.usage {
                aiUsageGroup(usage)
                listenUsageGroup(usage)
            } else if let err = searchAI.usageError {
                TeamNotice(kind: .error, title: nil, text: err)
            }
        }
        .accessibilityIdentifier("team-usage-breakdown-section")
    }

    private var windowHeaderGroup: some View {
        TeamGroup(title: NBLocalization.text("Pooled AI & Listen usage")) {
            TeamRow(
                title: NBLocalization.text("Team usage window"),
                text: NBLocalization.text("AI requests, transcriptions, LLM spend, and Listen hours are pooled across all active teammates.")
            ) {
                TeamChoice(
                    options: [
                        ("7", NBLocalization.text("7d")),
                        ("30", NBLocalization.text("30d")),
                        ("90", NBLocalization.text("90d")),
                    ],
                    selected: String(searchAI.usageDays),
                    disabled: searchAI.usageLoading
                ) { picked in
                    if let days = Int(picked) {
                        searchAI.loadUsage(teamId: team.id, days: days)
                    }
                }

                if let usage = searchAI.usage, usage.byokActive {
                    let providerList = usage.byokProviders.map(TeamSearchAIRules.providerDisplayName).joined(separator: ", ")
                    TeamNotice(
                        kind: .info,
                        title: NBLocalization.text("Bring Your Own AI Key active"),
                        text: String(format: NBLocalization.text("Team AI calls are routed through your configured key(s): %@."), providerList)
                    )
                }
            }
        }
    }

    private func aiUsageGroup(_ usage: TeamUsageBreakdown) -> some View {
        let ai = usage.ai
        return TeamGroup(title: NBLocalization.text("Pooled AI usage")) {
            TeamRow(title: NBLocalization.text("Summary")) {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        TeamFieldLabel(text: NBLocalization.text("Today's Ask AI pool"))
                        Spacer()
                        Text(verbatim: "\(ai.todayUsed) / \(ai.dailyLimit)")
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    TeamUsageProgressBar(fraction: ai.dailyUsedFraction, tint: TeamSheetLook.accent)
                }

                TeamFlowLayout(spacing: 8) {
                    kpiTile(label: NBLocalization.text("Requests"), value: "\(ai.windowRequests)")
                    kpiTile(label: NBLocalization.text("Transcripts"), value: "\(ai.windowTranscriptions)")
                    kpiTile(label: NBLocalization.text("Tokens"), value: TeamSearchAIRules.formatTokens(ai.windowTokens))
                    kpiTile(label: NBLocalization.text("Est. spend"), value: TeamSearchAIRules.formatUSD(ai.windowCostUsd))
                }

                if ai.credits.included > 0 || ai.credits.isPaused {
                    TeamFlowLayout(spacing: 6) {
                        TeamSearchAIBadge(
                            text: String(format: NBLocalization.text("Credits: %1$d / %2$d remaining"), ai.credits.remaining, ai.credits.included),
                            color: ai.credits.isPaused ? TeamFolderLook.amber : TeamNotifyMark.color(.good)
                        )
                        if ai.credits.isPaused {
                            TeamSearchAIBadge(text: NBLocalization.text("Credits paused"), color: TeamSheetLook.refusal)
                        }
                    }
                }

                if !ai.byFeature.isEmpty {
                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("By feature"))
                        ForEach(ai.byFeature) { feat in
                            HStack(spacing: 8) {
                                Text(verbatim: TeamSearchAIRules.featureDisplayName(feat.feature))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.text)
                                Spacer()
                                Text(verbatim: String(
                                    format: NBLocalization.text("%1$d calls · %2$@ · %3$@"),
                                    feat.calls,
                                    TeamSearchAIRules.formatTokens(feat.tokens),
                                    TeamSearchAIRules.formatUSD(feat.costUsd)
                                ))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                            }
                        }
                    }
                }
            }

            if !ai.teammates.isEmpty {
                TeamRowDivider()
                TeamFieldLabel(text: NBLocalization.text("Per teammate"))
                    .padding(.horizontal, 14)
                    .padding(.top, 12)
                ForEach(Array(ai.teammates.enumerated()), id: \.element.id) { index, row in
                    if index > 0 { TeamRowDivider() }
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 10) {
                            TeamAvatar(username: row.username, photoURL: nil)
                            VStack(alignment: .leading, spacing: 2) {
                                HStack {
                                    Text(verbatim: row.username)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                        .foregroundColor(TeamSheetLook.text)
                                    Spacer()
                                    Text(verbatim: TeamSearchAIRules.formatPercentage(row.sharePct))
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamSheetLook.accent)
                                }
                                TeamDetailLine(text: String(
                                    format: NBLocalization.text("%1$d Ask AI (%2$d today) · %3$d transcripts · %4$@ tokens · %5$@"),
                                    row.askAIRequests,
                                    row.askAIToday,
                                    row.transcriptions,
                                    TeamSearchAIRules.formatTokens(row.tokens),
                                    TeamSearchAIRules.formatUSD(row.costUsd)
                                ))
                            }
                        }
                        TeamUsageProgressBar(fraction: row.sharePct / 100.0, tint: TeamSheetLook.accent)
                    }
                    .padding(14)
                }
            }
        }
    }

    private func listenUsageGroup(_ usage: TeamUsageBreakdown) -> some View {
        let listen = usage.listen
        return TeamGroup(title: NBLocalization.text("Pooled Listen hours")) {
            TeamRow(title: NBLocalization.text("Weekly Listen pool")) {
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text(verbatim: String(
                            format: NBLocalization.text("%1$@ of %2$@ used this week"),
                            listen.weeklyUsedLabel,
                            listen.weeklyAllowanceLabel
                        ))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        Spacer()
                        Text(verbatim: TeamSearchAIRules.formatPercentage(listen.weeklyPct))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                            .foregroundColor(TeamNotifyMark.color(.good))
                    }
                    TeamUsageProgressBar(
                        fraction: listen.weeklyUsedFraction,
                        tint: listen.weeklyPct >= 90 ? TeamFolderLook.amber : TeamNotifyMark.color(.good)
                    )
                }

                TeamFlowLayout(spacing: 8) {
                    kpiTile(label: NBLocalization.text("Remaining"), value: listen.weeklyRemainingLabel)
                    kpiTile(label: NBLocalization.text("Window total"), value: listen.windowTotalLabel)
                    kpiTile(label: NBLocalization.text("Fresh audio"), value: TeamSearchAIRules.formatDuration(listen.windowFreshSeconds))
                    kpiTile(label: NBLocalization.text("Cached audio"), value: TeamSearchAIRules.formatDuration(listen.windowCachedSeconds))
                }
            }

            if !listen.teammates.isEmpty {
                TeamRowDivider()
                TeamFieldLabel(text: NBLocalization.text("Per teammate"))
                    .padding(.horizontal, 14)
                    .padding(.top, 12)
                ForEach(Array(listen.teammates.enumerated()), id: \.element.id) { index, row in
                    if index > 0 { TeamRowDivider() }
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 10) {
                            TeamAvatar(username: row.username, photoURL: nil)
                            VStack(alignment: .leading, spacing: 2) {
                                HStack {
                                    Text(verbatim: row.username)
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                        .foregroundColor(TeamSheetLook.text)
                                    Spacer()
                                    Text(verbatim: "\(row.totalLabel) (\(TeamSearchAIRules.formatPercentage(row.sharePct)))")
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamNotifyMark.color(.good))
                                }
                                TeamDetailLine(text: String(
                                    format: NBLocalization.text("%1$d stories · %2$@ fresh · %3$@ cached"),
                                    row.stories,
                                    row.freshLabel,
                                    TeamSearchAIRules.formatDuration(row.cachedSeconds)
                                ))
                            }
                        }
                        TeamUsageProgressBar(fraction: row.sharePct / 100.0, tint: TeamNotifyMark.color(.good))
                    }
                    .padding(14)
                }
            }
        }
    }

    private func kpiTile(label: String, value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(verbatim: label)
                .font(TeamSheetLook.font("WhitneySSm-Book", 11, .caption2))
                .foregroundColor(TeamSheetLook.detail)
            Text(verbatim: value)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

// MARK: - Section 7: Bring Your Own AI Keys (BYOK)

struct TeamAIKeysSectionView: View {
    @ObservedObject var searchAI: TeamSearchAIModel
    let team: TeamDialogTeam
    let onToast: (String) -> Void

    @State private var editingTarget: TeamAIKeyEditTarget?
    @State private var removingKey: TeamAIKeyInfo?

    private var canEdit: Bool {
        team.isActive && (searchAI.aiKeys?.canEdit ?? true) && (searchAI.aiKeys?.available ?? true)
    }

    private var providers: [TeamAIKeyProviderInfo] {
        searchAI.aiKeys?.providers ?? TeamAIKeyProvider.allCases.map { TeamAIKeyProviderInfo(provider: $0) }
    }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Bring your own AI keys")) {
            TeamNotice(kind: .info, title: NBLocalization.text("Write-only key storage"), text: TeamSearchAIRules.byokPrivacyNote)
                .padding(14)

            if searchAI.aiKeys?.available == false {
                TeamRowDivider()
                TeamNotice(
                    kind: .warning,
                    title: nil,
                    text: NBLocalization.text("Custom AI keys aren't available on this server right now.")
                )
                .padding(14)
            }

            TeamRowDivider()

            if searchAI.aiKeysLoading && searchAI.aiKeys == nil {
                ProgressView()
                    .frame(maxWidth: .infinity)
                    .padding(16)
            } else {
                ForEach(Array(providers.enumerated()), id: \.element.id) { index, info in
                    if index > 0 { TeamRowDivider() }
                    providerRow(info: info, existing: searchAI.aiKeys?.key(for: info.provider))
                }
            }

            if let err = searchAI.aiKeysError {
                TeamRowDivider()
                TeamErrorText(text: err).padding(14)
            }
        }
        .accessibilityIdentifier("team-ai-keys-section")
        .sheet(item: $editingTarget) { target in
            TeamAIKeyEditorSheet(
                provider: target.provider,
                existing: target.existing,
                searchAI: searchAI
            ) {
                onToast(String(format: NBLocalization.text("Saved %@ AI key."), target.provider.displayName))
            }
        }
        .alert(
            Text(verbatim: removingKey.map { String(format: NBLocalization.text("Remove %@ AI key?"), $0.providerName) } ?? ""),
            isPresented: Binding(get: { removingKey != nil }, set: { if !$0 { removingKey = nil } }),
            presenting: removingKey
        ) { key in
            Button(NBLocalization.text("Cancel"), role: .cancel) { removingKey = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                searchAI.deleteAIKey(provider: key.provider) { err in
                    if err == nil {
                        onToast(String(format: NBLocalization.text("Removed %@ AI key."), key.providerName))
                    }
                }
                removingKey = nil
            }
        } message: { _ in
            Text(NBLocalization.text("The encrypted key will be deleted permanently and team AI features will fall back to another configured key or NewsBlur's default."))
        }
    }

    private func providerRow(info: TeamAIKeyProviderInfo, existing: TeamAIKeyInfo?) -> some View {
        let busy = searchAI.aiKeyBusyProviders.contains(info.provider.rawValue)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Text(verbatim: info.displayName)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer(minLength: 4)
                if let existing {
                    if existing.isDefault {
                        TeamSearchAIBadge(text: NBLocalization.text("Default"), color: TeamSheetLook.accent, symbol: "star.fill")
                    }
                    TeamSearchAIBadge(
                        text: existing.enabled ? NBLocalization.text("Enabled") : NBLocalization.text("Disabled"),
                        color: existing.enabled ? TeamNotifyMark.color(.good) : TeamSheetLook.detail
                    )
                } else {
                    TeamSearchAIBadge(text: NBLocalization.text("Not configured"), color: TeamSheetLook.detail)
                }
            }

            if let existing {
                HStack(spacing: 8) {
                    Text(verbatim: existing.keyHint)
                        .font(.system(size: 13, design: .monospaced))
                        .foregroundColor(TeamSheetLook.text)
                        .environment(\.layoutDirection, .leftToRight)
                    if !existing.label.isEmpty && existing.label != existing.providerName {
                        TeamDetailLine(text: existing.label)
                    }
                }

                TeamFlowLayout(spacing: 6) {
                    if let ok = existing.lastTestOk {
                        TeamSearchAIBadge(
                            text: ok ? NBLocalization.text("Verified") : NBLocalization.text("Test failed"),
                            color: ok ? TeamNotifyMark.color(.good) : TeamSheetLook.refusal,
                            symbol: ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill"
                        )
                    } else {
                        TeamSearchAIBadge(text: NBLocalization.text("Not tested yet"), color: TeamSheetLook.detail)
                    }
                    TeamSearchAIBadge(text: info.defaultModel, color: TeamSheetLook.detail, symbol: "cpu")
                    if let updater = existing.updatedBy {
                        TeamSearchAIBadge(
                            text: String(format: NBLocalization.text("Updated by %@"), updater),
                            color: TeamSheetLook.detail
                        )
                    }
                }

                if existing.lastTestOk == false && !existing.lastTestError.isEmpty {
                    TeamErrorText(text: existing.lastTestError)
                }

                if canEdit {
                    TeamFlowLayout(spacing: 10) {
                        TeamButton(
                            title: busy ? NBLocalization.text("Testing...") : NBLocalization.text("Test key"),
                            style: .secondary,
                            disabled: busy
                        ) {
                            searchAI.testAIKey(provider: info.provider) { tested, err in
                                if err == nil, let tested {
                                    onToast(
                                        tested.lastTestOk == true
                                            ? String(format: NBLocalization.text("%@ key verified."), info.displayName)
                                            : String(format: NBLocalization.text("%@ key test failed."), info.displayName)
                                    )
                                }
                            }
                        }
                        .accessibilityIdentifier("team-ai-key-test-\(info.provider.rawValue)")

                        TeamButton(title: NBLocalization.text("Update"), style: .plain, disabled: busy) {
                            editingTarget = TeamAIKeyEditTarget(provider: info.provider, existing: existing)
                        }
                        .accessibilityIdentifier("team-ai-key-edit-\(info.provider.rawValue)")

                        TeamButton(title: NBLocalization.text("Remove"), style: .plain, disabled: busy) {
                            removingKey = existing
                        }
                        .accessibilityIdentifier("team-ai-key-remove-\(info.provider.rawValue)")
                    }
                }
            } else {
                TeamDetailLine(text: String(format: NBLocalization.text("Default model: %@"), info.defaultModel))
                if canEdit {
                    TeamButton(title: NBLocalization.text("Add key"), style: .secondary, disabled: busy) {
                        editingTarget = TeamAIKeyEditTarget(provider: info.provider, existing: nil)
                    }
                    .accessibilityIdentifier("team-ai-key-add-\(info.provider.rawValue)")
                }
            }
        }
        .padding(14)
    }
}

private struct TeamAIKeyEditTarget: Identifiable {
    let provider: TeamAIKeyProvider
    let existing: TeamAIKeyInfo?
    var id: String { provider.rawValue }
}

private struct TeamAIKeyEditorSheet: View {
    let provider: TeamAIKeyProvider
    let existing: TeamAIKeyInfo?
    @ObservedObject var searchAI: TeamSearchAIModel
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var apiKey = ""
    @State private var label: String
    @State private var enabled: Bool
    @State private var isDefault: Bool
    @State private var saving = false
    @State private var error: String?

    init(provider: TeamAIKeyProvider, existing: TeamAIKeyInfo?, searchAI: TeamSearchAIModel, onSaved: @escaping () -> Void) {
        self.provider = provider
        self.existing = existing
        self.searchAI = searchAI
        self.onSaved = onSaved
        self._label = State(initialValue: existing?.label ?? provider.displayName)
        self._enabled = State(initialValue: existing?.enabled ?? true)
        self._isDefault = State(initialValue: existing?.isDefault ?? false)
    }

    var body: some View {
        let isUpdating = existing != nil
        TeamSearchAIModalShell(
            title: isUpdating
                ? String(format: NBLocalization.text("Update %@ key"), provider.displayName)
                : String(format: NBLocalization.text("Add %@ key"), provider.displayName)
        ) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                save()
            }
            .foregroundColor(TeamSheetLook.accent)
            .disabled(saving)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    TeamNotice(kind: .info, title: NBLocalization.text("Write-only security"), text: TeamSearchAIRules.byokPrivacyNote)

                    TeamGroup(title: provider.displayName) {
                        TeamRow(
                            title: isUpdating ? NBLocalization.text("New API key (leave blank to keep current)") : NBLocalization.text("API key"),
                            text: existing.map { String(format: NBLocalization.text("Currently stored: %@"), $0.keyHint) }
                        ) {
                            SecureField(
                                isUpdating
                                    ? NBLocalization.text("Leave blank to keep existing key")
                                    : String(format: NBLocalization.text("Paste %@ API key"), provider.displayName),
                                text: $apiKey
                            )
                            .teamField()
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled(true)
                            .disabled(saving)
                            .accessibilityIdentifier("team-ai-key-secret-input")

                            let trimmed = apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
                            if trimmed.count >= TeamSearchAIRules.minAIKeyLength {
                                TeamSearchAIBadge(
                                    text: String(format: NBLocalization.text("Will store hint: %@"), TeamSearchAIRules.maskKeyHint(trimmed)),
                                    color: TeamNotifyMark.color(.good),
                                    symbol: "lock.fill"
                                )
                            }
                        }

                        TeamRowDivider()

                        TeamRow(title: NBLocalization.text("Label")) {
                            TextField(NBLocalization.text("e.g. Production key"), text: $label)
                                .teamField()
                                .disabled(saving)
                        }

                        TeamRowDivider()

                        TeamRow(title: NBLocalization.text("Routing")) {
                            Toggle(isOn: $enabled) {
                                Text(NBLocalization.text("Key enabled"))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                    .foregroundColor(TeamSheetLook.text)
                            }
                            .tint(TeamSheetLook.accent)
                            .disabled(saving)

                            Toggle(isOn: $isDefault) {
                                Text(NBLocalization.text("Use as default team AI provider"))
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
        let isUpdating = existing != nil
        if let err = TeamSearchAIRules.validateAIKey(provider: provider, apiKey: apiKey, isUpdatingExisting: isUpdating) {
            error = err
            return
        }
        saving = true
        error = nil
        searchAI.saveAIKey(
            provider: provider,
            apiKey: apiKey,
            label: label,
            enabled: enabled,
            isDefault: isDefault,
            isUpdatingExisting: isUpdating
        ) { _, err in
            saving = false
            if let err {
                error = err
            } else {
                apiKey = ""
                onSaved()
                dismiss()
            }
        }
    }
}
