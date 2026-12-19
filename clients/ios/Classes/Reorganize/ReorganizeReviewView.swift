//
//  ReorganizeReviewView.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeReviewView.swift is step 2. On a phone the list fills the screen under the By folder / All
/// moves / Final preview switch, with the decisions and Apply in a bar at the bottom and everything else
/// in an Overview sheet; on iPad and Mac the sidebar sits beside the list, as on the web.
struct ReorganizeReviewView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let regular: Bool
    let onUpgrade: () -> Void
    @State private var chooserMove: ReorganizeMove?
    @State private var showingOverview = false

    var body: some View {
        Group {
            if regular {
                HStack(alignment: .top, spacing: 0) {
                    VStack(spacing: 0) {
                        toolbar
                        ReorganizeReviewList(viewModel: viewModel, onChooseFolder: { chooserMove = $0 })
                    }
                    Rectangle().fill(ReorganizeColors.border.opacity(0.6)).frame(width: 1)
                    ScrollView {
                        ReorganizeReviewSidebar(viewModel: viewModel, showsDecisions: true, onUpgrade: onUpgrade, onGoToFolder: nil)
                            .padding(16)
                    }
                    .frame(width: 330)
                    .background(ReorganizeColors.wash.opacity(0.6))
                }
            } else {
                VStack(spacing: 0) {
                    toolbar
                    ReorganizeReviewList(viewModel: viewModel, onChooseFolder: { chooserMove = $0 })
                    ReorganizeReviewBar(viewModel: viewModel, onOverview: { showingOverview = true }, onUpgrade: onUpgrade)
                }
            }
        }
        .sheet(item: $chooserMove) { move in
            ReorganizeChooserView(viewModel: viewModel, move: move) { chooserMove = nil }
                .presentationDetents([.medium, .large])
        }
        .sheet(isPresented: $showingOverview) {
            ReorganizeOverviewSheet(viewModel: viewModel, onUpgrade: onUpgrade) { folderId in
                showingOverview = false
                viewModel.goToFolder(folderId)
            } onClose: {
                showingOverview = false
            }
            .presentationDetents([.medium, .large])
        }
    }

    private var toolbar: some View {
        VStack(spacing: 6) {
            // Who made the team's proposal and when, and who revised it (made_by_sentence), above the list on every
            // width, since a phone keeps the sidebar in its Overview sheet.
            if let proposal = viewModel.proposal, let byline = ReorganizeTeamWords.madeBy(proposal, now: Date()) {
                ReorganizeNote(text: byline)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            ReorganizeSwitch(
                options: ["folders", "list", "preview"].map { .init(value: $0, label: ReorganizeWords.viewTitle($0)) },
                selected: viewModel.effectiveReviewView
            ) { viewModel.setReviewView($0) }
            if !regular && viewModel.reviewFilter != "all" && viewModel.effectiveReviewView != "preview" {
                HStack(spacing: 6) {
                    Image(systemName: "line.3.horizontal.decrease.circle.fill")
                        .foregroundColor(ReorganizeColors.link)
                    Text(ReorganizeWords.filterTitle(viewModel.reviewFilter))
                        .font(.system(size: 13, weight: .medium))
                        .foregroundColor(ReorganizeColors.text)
                    Spacer()
                    ReorganizeLink(title: ReorganizeWords.filterTitle("all")) { viewModel.setReviewFilter("all") }
                }
            }
            if let error = viewModel.reviewError ?? (viewModel.errorCode == "locks_failed" ? "locks_failed" : nil) {
                ReorganizeErrorBox(text: viewModel.errorText(error))
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
    }
}

/// The list column: cards, All moves or the Final preview, then the dead sites.
struct ReorganizeReviewList: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onChooseFolder: (ReorganizeMove) -> Void

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 12) {
                    content
                }
                .padding(.horizontal, 12)
                .padding(.bottom, 24)
            }
            // Each of By folder, All moves and Final preview opens at its top: an offset carried over
            // from a longer view can land past the end of a shorter one and show nothing.
            .id(viewModel.effectiveReviewView)
            .onChange(of: viewModel.flashRowId) { _, rowId in
                guard let rowId else { return }
                // The row's card may only now be drawn, after a switch to By folder.
                DispatchQueue.main.async {
                    withAnimation { proxy.scrollTo(rowId, anchor: .center) }
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) {
                    if viewModel.flashRowId == rowId { viewModel.flashRowId = nil }
                }
            }
            .onChange(of: viewModel.scrollToFolderId) { _, folderId in
                guard let folderId else { return }
                DispatchQueue.main.async {
                    withAnimation { proxy.scrollTo(reorganizeCardId(folderId), anchor: .top) }
                    viewModel.scrollToFolderId = nil
                }
            }
        }
    }

    @ViewBuilder private var content: some View {
        let review = viewModel.review
        let filter = viewModel.reviewFilter
        switch viewModel.effectiveReviewView {
        case "preview":
            ReorganizePreviewView(viewModel: viewModel)
        case "list":
            let moves = (review?.moves ?? []).filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }
            let adds = (review?.adds ?? []).filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }
            if filter == "both" {
                ReorganizeNote(text: ReorganizeWords.bothLegend())
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.purpleWash))
            }
            if !moves.isEmpty {
                VStack(spacing: 0) {
                    ForEach(moves) { move in
                        ReorganizeRouteRow(viewModel: viewModel, move: move)
                    }
                }
                .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
            }
            if !adds.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    HStack(spacing: 6) {
                        ReorganizeSuggestIcon()
                        Text(ReorganizeWords.sectionTitle("suggested", count: adds.count).uppercased(with: NBLocalization.formattingLocale))
                            .font(.system(size: 11, weight: .bold))
                            .kerning(0.4)
                            .foregroundColor(ReorganizeColors.green)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    ForEach(adds) { add in
                        ReorganizeAddRow(viewModel: viewModel, add: add, inList: true)
                    }
                }
                .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
            }
            ReorganizeDeadCard(viewModel: viewModel)
            if moves.isEmpty && adds.isEmpty && !hasDead {
                empty
            }
        default:
            let cards = (review?.cards ?? []).filter { ReorganizeReview.shows($0.filters, under: filter) }
            ForEach(cards) { card in
                ReorganizeCardView(viewModel: viewModel, card: card, onChooseFolder: onChooseFolder)
            }
            if filter == "all", let unchanged = review?.unchanged, !unchanged.isEmpty {
                unchangedList(unchanged)
            }
            ReorganizeDeadCard(viewModel: viewModel)
            if cards.isEmpty && !hasDead {
                empty
            }
        }
    }

    private var hasDead: Bool {
        (viewModel.review?.dead ?? []).contains { $0.offered && ReorganizeReview.shows($0.filters, under: viewModel.reviewFilter) }
    }

    private var empty: some View {
        Text(ReorganizeWords.emptyReview(hasItems: viewModel.review?.hasItems ?? false))
            .font(.system(size: 14))
            .foregroundColor(ReorganizeColors.textMuted)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 40)
    }

    /// The folders no card is shown for, listed once at the end (fill_unchanged).
    private func unchangedList(_ ids: [String]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            ReorganizeSectionTitle(text: NBLocalization.text("No changes"))
            ReorganizeFlow(spacing: 8) {
                ForEach(ids, id: \.self) { id in
                    let folder = viewModel.folder(id)
                    HStack(spacing: 4) {
                        ReorganizeFolderIconView(folder: folder, size: 13)
                        Text(ReorganizeWords.folderName(folder))
                            .font(.system(size: 12))
                            .foregroundColor(ReorganizeColors.text)
                            .lineLimit(1)
                        Text(NBLocalization.formattedCount(folder?.after ?? 0))
                            .font(.system(size: 12).monospacedDigit())
                            .foregroundColor(ReorganizeColors.textQuiet)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(Capsule().fill(ReorganizeColors.surface))
                    .overlay(Capsule().stroke(ReorganizeColors.border.opacity(0.6), lineWidth: 1))
                }
            }
        }
        .padding(.top, 4)
    }
}

/// The phone's bar at the bottom of the review: the decisions so far, Overview, and Apply.
struct ReorganizeReviewBar: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onOverview: () -> Void
    let onUpgrade: () -> Void

    var body: some View {
        let tally = viewModel.review?.tally ?? ReorganizeTally(ReorganizeFields(nil))
        VStack(spacing: 8) {
            HStack(spacing: 12) {
                ReorganizeTallyCells(tally: tally, compact: true)
                Spacer(minLength: 4)
                Button(action: onOverview) {
                    HStack(spacing: 4) {
                        Image(systemName: "slider.horizontal.3")
                        Text(NBLocalization.text("Overview"))
                            .font(.system(size: 14, weight: .semibold))
                    }
                    .foregroundColor(ReorganizeColors.link)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.lockFill))
                }
                .buttonStyle(.plain)
            }
            ReorganizeApplyArea(viewModel: viewModel, onUpgrade: onUpgrade, compact: true)
        }
        .padding(.horizontal, 12)
        .padding(.top, 10)
        .padding(.bottom, 8)
        .background(ReorganizeColors.surface.shadow(.drop(color: .black.opacity(0.12), radius: 4, y: -1)))
    }
}

/// approved, rejected and to decide, counted by the server.
struct ReorganizeTallyCells: View {
    let tally: ReorganizeTally
    var compact = false

    var body: some View {
        HStack(spacing: compact ? 12 : 0) {
            cell(tally["approved"], NBLocalization.text("approved"), ReorganizeColors.green)
            cell(tally["rejected"], NBLocalization.text("rejected"), ReorganizeColors.red)
            cell(tally["open"], NBLocalization.text("to decide"), ReorganizeColors.textStrong)
        }
    }

    private func cell(_ count: Int, _ label: String, _ color: Color) -> some View {
        VStack(spacing: 0) {
            Text(NBLocalization.formattedCount(count))
                .font(.system(size: compact ? 16 : 20, weight: .bold).monospacedDigit())
                .foregroundColor(color)
            Text(label)
                .font(.system(size: 11))
                .foregroundColor(ReorganizeColors.textQuiet)
                .lineLimit(1)
        }
        .frame(maxWidth: compact ? nil : .infinity)
        .accessibilityElement(children: .combine)
    }
}

/// Apply, or the Premium Archive callout when the reader's plan can't apply (fill_review_apply).
struct ReorganizeApplyArea: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onUpgrade: () -> Void
    var compact = false

    var body: some View {
        let tally = viewModel.review?.tally ?? ReorganizeTally(ReorganizeFields(nil))
        VStack(alignment: .leading, spacing: 6) {
            if !viewModel.canApply {
                ReorganizeArchiveCallout(onUpgrade: onUpgrade)
            } else {
                ReorganizeButton(title: ReorganizeWords.applyButton(tally["approved"]), disabled: tally["approved"] == 0) {
                    viewModel.askToApply()
                }
            }
            if tally["open"] > 0 && !compact {
                ReorganizeNote(text: ReorganizeWords.stillToDecide(tally["open"]))
            }
        }
    }
}

/// The phone's Overview sheet: the sidebar the iPad shows beside the list.
struct ReorganizeOverviewSheet: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onUpgrade: () -> Void
    let onGoToFolder: (String) -> Void
    let onClose: () -> Void
    @StateObject private var themeObserver = AskAIThemeObserver()

    var body: some View {
        NavigationStack {
            ScrollView {
                ReorganizeReviewSidebar(viewModel: viewModel, showsDecisions: false, onUpgrade: onUpgrade, onGoToFolder: onGoToFolder)
                    .padding(16)
            }
            .background(ReorganizeColors.canvas.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Overview"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(NBLocalization.text("Done"), action: onClose)
                }
            }
        }
        .id(themeObserver.themeVersion)
    }
}

/// Your decisions, Filter, Dead sites, Suggested sites, Folders after and Ask AI to revise
/// (make_review_sidebar).
struct ReorganizeReviewSidebar: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let showsDecisions: Bool
    let onUpgrade: () -> Void
    let onGoToFolder: ((String) -> Void)?

    var body: some View {
        let review = viewModel.review
        VStack(alignment: .leading, spacing: 16) {
            if showsDecisions, let review {
                VStack(alignment: .leading, spacing: 8) {
                    ReorganizeSectionTitle(text: viewModel.proposal?.isTeam == true ? ReorganizeTeamWords.decisionsTitle() : NBLocalization.text("Your decisions"))
                    ReorganizePanel { ReorganizeTallyCells(tally: review.tally) }
                    ReorganizeApplyArea(viewModel: viewModel, onUpgrade: onUpgrade)
                }
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("Filter"))
                filters
            }

            if let groups = review?.deadGroups, !groups.isEmpty {
                VStack(alignment: .leading, spacing: 8) {
                    ReorganizeSectionTitle(text: NBLocalization.text("Dead sites"))
                    ReorganizePanel {
                        ForEach(groups) { group in
                            deadGroup(group)
                        }
                    }
                }
            }

            if let suggest = review?.suggest, suggest.shown {
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 6) {
                        ReorganizeSuggestIcon()
                        ReorganizeSectionTitle(text: NBLocalization.text("Suggested sites"))
                    }
                    ReorganizePanel { suggestModule(suggest) }
                }
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("Folders after"))
                ReorganizePanel(padding: 6) { outline }
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("Ask AI to revise"))
                ReorganizePanel { revise }
            }
        }
    }

    private var filters: some View {
        let inert = viewModel.effectiveReviewView == "preview"
        return VStack(spacing: 0) {
            ForEach(viewModel.availableFilters, id: \.self) { filter in
                let selected = viewModel.reviewFilter == filter
                Button {
                    viewModel.setReviewFilter(filter)
                } label: {
                    HStack(spacing: 6) {
                        if filter == "suggested" { ReorganizeSuggestIcon() }
                        Text(ReorganizeWords.filterTitle(filter))
                            .font(.system(size: 14, weight: selected ? .semibold : .regular))
                            .foregroundColor(selected ? ReorganizeColors.textStrong : ReorganizeColors.text)
                        Spacer()
                        if let count = viewModel.filterCount(filter) {
                            Text(NBLocalization.formattedCount(count))
                                .font(.system(size: 13).monospacedDigit())
                                .foregroundColor(ReorganizeColors.textMuted)
                        }
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(RoundedRectangle(cornerRadius: 7).fill(selected ? ReorganizeColors.lockFill : Color.clear))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(inert)
                .accessibilityAddTraits(selected ? .isSelected : [])
            }
        }
        .padding(4)
        .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
        .opacity(inert ? 0.45 : 1)
    }

    private func deadGroup(_ group: ReorganizeDeadGroup) -> some View {
        let pressed = viewModel.deadGroupPressed(group)
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(ReorganizeWords.deadGroupTitle(group.group))
                    .font(.system(size: 14, weight: .medium))
                    .foregroundColor(ReorganizeColors.text)
                Spacer()
                Text(ReorganizeWords.sitesCount(group.total))
                    .font(.system(size: 12))
                    .foregroundColor(ReorganizeColors.textMuted)
            }
            ReorganizeSwitch(
                options: ["keep", "mute", "unsubscribe"].map { .init(value: $0, label: ReorganizeWords.deadActionLabel($0)) },
                selected: pressed,
                compact: true
            ) { value in
                viewModel.decide(.deadGroup(group: group.group, value: value))
            }
            if pressed == nil {
                let parts = ["keep", "mute", "unsubscribe"].compactMap { action -> String? in
                    let count = group.counts[action] ?? 0
                    return count > 0 ? ReorganizeWords.deadSplit(action, count: count) : nil
                }
                // Separate short statuses, as the web shows them (reader_organizer_ai.js fill_dead_groups).
                ReorganizeNote(text: parts.joined(separator: " · "))
            }
        }
    }

    private func suggestModule(_ suggest: ReorganizeSuggest) -> some View {
        let level = viewModel.suggestLevel()
        return VStack(alignment: .leading, spacing: 6) {
            Text(ReorganizeWords.sitesCount(suggest.total))
                .font(.system(size: 13))
                .foregroundColor(ReorganizeColors.textMuted)
            ReorganizeSwitch(
                options: ReorganizeForm.reviewSiteAmounts.map { .init(value: $0, label: ReorganizeWords.siteAmountLabel($0)) },
                selected: level,
                compact: true
            ) { value in
                viewModel.decide(.level(value: value))
            }
            let split = ReorganizeWords.suggestSplit(add: suggest.counts["add"] ?? 0, skip: suggest.counts["skip"] ?? 0)
            if !split.isEmpty && level != "none" {
                ReorganizeNote(text: split.joined(separator: " · "))
            }
            if let room = reorganizeRoomSentence(viewModel, suggest: suggest, adding: suggest.adding) {
                ReorganizeNote(text: room)
            }
        }
    }

    private var outline: some View {
        VStack(spacing: 0) {
            ForEach(viewModel.review?.outline ?? []) { row in
                Button {
                    if let onGoToFolder { onGoToFolder(row.folderId) } else { viewModel.goToFolder(row.folderId) }
                } label: {
                    HStack(spacing: 6) {
                        if row.locked {
                            Image(systemName: "lock.fill").font(.system(size: 9)).foregroundColor(ReorganizeColors.textQuiet)
                        }
                        Text(viewModel.folderName(row.folderId))
                            .font(.system(size: 13))
                            .foregroundColor(row.gone ? ReorganizeColors.textQuiet : ReorganizeColors.text)
                            .strikethrough(row.gone)
                            .lineLimit(1)
                        Spacer(minLength: 4)
                        if row.arrivals > 0 {
                            Text(String(format: NBLocalization.text("+%@"), NBLocalization.formattedCount(row.arrivals)))
                                .font(.system(size: 12, weight: .medium).monospacedDigit())
                                .foregroundColor(ReorganizeColors.green)
                        }
                        if row.departures > 0 {
                            Text(String(format: NBLocalization.text("−%@"), NBLocalization.formattedCount(row.departures)))
                                .font(.system(size: 12, weight: .medium).monospacedDigit())
                                .foregroundColor(ReorganizeColors.red)
                        }
                        Text(NBLocalization.formattedCount(row.after))
                            .font(.system(size: 12).monospacedDigit())
                            .foregroundColor(ReorganizeColors.textMuted)
                            .frame(minWidth: 24, alignment: .trailing)
                    }
                    .padding(.vertical, 5)
                    .padding(.leading, 4 + CGFloat(row.depth) * 12)
                    .padding(.trailing, 4)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    private var revise: some View {
        VStack(alignment: .leading, spacing: 8) {
            ReorganizeTextBox(text: $viewModel.reviseText,
                              placeholder: NBLocalization.text("Keep the photo blogs together. Split News by country."),
                              minHeight: 70) {
                viewModel.dismissReviseFailure()
            }
            ReorganizeButton(title: viewModel.revising ? NBLocalization.text("Revising...") : NBLocalization.text("Revise proposal"),
                             kind: .grey, busy: viewModel.revising) {
                viewModel.revise()
            }
            if let error = viewModel.reviseErrorText {
                ReorganizeErrorBox(text: error)
            }
            if let proposal = viewModel.proposal, let request = proposal.revisionRequest, !request.isEmpty {
                // On the team's proposal a teammate may have asked for it.
                ReorganizeNote(text: proposal.isTeam ? ReorganizeTeamWords.revisedAs(proposal, request: request, userId: viewModel.userId)
                               : ReorganizeWords.revisedAs(request))
            }
        }
    }
}
