//
//  ReorganizeReviewRows.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeReviewRows.swift draws the review's rows and cards from what the server worked out: a folder's
/// card with its op lines and its Arriving, Suggested and Leaving sections, the dead sites card, and the
/// All moves rows. Every state comes from the review; a tap only sends an intent.

/// The id a move row has in the list, so a jump can scroll to it.
func reorganizeMoveRowId(_ moveId: String, side: String) -> String {
    "move:\(moveId):\(side)"
}

func reorganizeCardId(_ folderId: String) -> String {
    "card:\(folderId)"
}

// MARK: - Card

struct ReorganizeCardView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let card: ReorganizeCard
    let onChooseFolder: (ReorganizeMove) -> Void

    var body: some View {
        let review = viewModel.review
        let folder = viewModel.folder(card.folderId)
        let filter = viewModel.reviewFilter
        let ops = card.ops.compactMap { review?.opsById[$0] }.filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }
        let arriving = card.arriving.compactMap { review?.movesById[$0] }.filter { $0.offered && $0.inSide != nil && ReorganizeReview.shows($0.filters, under: filter) }
        let suggested = card.suggested.compactMap { review?.addsById[$0] }.filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }
        let leaving = card.leaving.compactMap { review?.movesById[$0] }.filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }

        VStack(alignment: .leading, spacing: 0) {
            header(folder)
            if let icon = folder?.icon, icon.state != nil {
                iconLine(icon)
            }
            if let note = ReorganizeWords.cardNote(card), filter == "all" {
                Text(note)
                    .font(.system(size: 13))
                    .foregroundColor(ReorganizeColors.textMuted)
                    .padding(.horizontal, 12)
                    .padding(.bottom, 8)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(ops) { op in
                ReorganizeOpLine(viewModel: viewModel, op: op)
            }
            if !arriving.isEmpty {
                section("arriving", mode: "arriving", count: arriving.count) {
                    ForEach(arriving) { move in
                        ReorganizeMoveRow(viewModel: viewModel, move: move, inbound: true, onChooseFolder: onChooseFolder)
                    }
                }
            }
            if !suggested.isEmpty {
                section("suggested", mode: "suggested", count: suggested.count) {
                    ForEach(suggested) { add in
                        ReorganizeAddRow(viewModel: viewModel, add: add, inList: false)
                    }
                }
            }
            if !leaving.isEmpty {
                section("leaving", mode: card.leavingMode, count: leaving.count) {
                    ForEach(leaving) { move in
                        ReorganizeMoveRow(viewModel: viewModel, move: move, inbound: false, onChooseFolder: onChooseFolder)
                    }
                }
            }
        }
        .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .id(reorganizeCardId(card.folderId))
    }

    private func header(_ folder: ReorganizeFolder?) -> some View {
        HStack(alignment: .center, spacing: 8) {
            ReorganizeFolderIconView(folder: folder, proposedSkipped: folder?.icon.map { viewModel.iconSkipped($0) } ?? false, size: 18)
            VStack(alignment: .leading, spacing: 1) {
                if let parent = folder?.parentName, !parent.isEmpty {
                    Text(parent)
                        .font(.system(size: 11))
                        .foregroundColor(ReorganizeColors.textQuiet)
                        .lineLimit(1)
                }
                Text(ReorganizeWords.folderName(folder))
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(card.gone ? ReorganizeColors.textQuiet : ReorganizeColors.textStrong)
                    .strikethrough(card.gone)
                    .lineLimit(2)
            }
            Spacer(minLength: 6)
            Text(ReorganizeWords.cardCount(before: card.countBefore, after: card.countAfter))
                .font(.system(size: 12).monospacedDigit())
                .foregroundColor(ReorganizeColors.textMuted)
                .lineLimit(1)
            lockTool(folder)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
    }

    @ViewBuilder private func lockTool(_ folder: ReorganizeFolder?) -> some View {
        switch card.lockTool {
        case "toggle":
            if let path = folder?.path {
                ReorganizeLockToggle(locked: viewModel.isOwnLock(path)) {
                    viewModel.toggleLock(path)
                }
            }
        case "with_parent":
            ReorganizeLockedWithParent()
        default:
            EmptyView()
        }
    }

    private func iconLine(_ icon: ReorganizeFolderIcon) -> some View {
        let skipped = viewModel.iconSkipped(icon)
        return HStack(spacing: 8) {
            ReorganizeTag(text: ReorganizeWords.iconMark(skipped ? "skipped" : "new") ?? "", tone: skipped ? .neutral : .green, systemImage: "paintbrush.pointed.fill")
            Spacer()
            ReorganizeRejectButton(pressed: skipped, label: NBLocalization.text("Skip this icon")) {
                viewModel.decide(.toggleIcon(id: icon.id))
            }
        }
        .padding(.horizontal, 12)
        .padding(.bottom, 8)
    }

    private func section<Rows: View>(_ section: String, mode: String, count: Int, @ViewBuilder rows: () -> Rows) -> some View {
        let bulk = card.bulk(for: viewModel.reviewFilter)
        let busy = viewModel.isBulkBusy(folderId: card.folderId, section: section)
        return VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                if mode == "suggested" { ReorganizeSuggestIcon() }
                Text(ReorganizeWords.sectionTitle(mode, count: count).uppercased(with: NBLocalization.formattingLocale))
                    .font(.system(size: 11, weight: .bold))
                    .kerning(0.4)
                    .foregroundColor(sectionColor(mode))
                    .lineLimit(1)
                Spacer(minLength: 4)
                ForEach(bulk.codes(section), id: \.self) { code in
                    ReorganizeLink(title: ReorganizeWords.bulkLabel(code, count: bulk.counts[section] ?? count), disabled: busy) {
                        viewModel.decide(.bulk(folderId: card.folderId, section: section, choice: code, filter: viewModel.reviewFilter))
                    }
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(ReorganizeColors.wash)
            rows()
        }
    }

    private func sectionColor(_ mode: String) -> Color {
        switch mode {
        case "arriving", "suggested": return ReorganizeColors.green
        case "copies": return ReorganizeColors.purple
        default: return ReorganizeColors.red
        }
    }
}

// MARK: - Op line

struct ReorganizeOpLine: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let op: ReorganizeOp

    var body: some View {
        let approved = viewModel.opApproved(op)
        HStack(alignment: .top, spacing: 8) {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    ReorganizeTag(text: ReorganizeWords.opTag(op.type), tone: tone)
                    if let detail = ReorganizeWords.opDetail(op, folderName: { viewModel.folderName($0) }) {
                        Text(detail)
                            .font(.system(size: 13, weight: .medium))
                            .foregroundColor(ReorganizeColors.text)
                            .lineLimit(2)
                    }
                }
                if let reason = ReorganizeWords.opReason(op) {
                    Text(reason)
                        .font(.system(size: 13))
                        .foregroundColor(ReorganizeColors.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                // On the team's run the choices are everyone's (op_blocked_sentence).
                if approved && !op.happens, let blocked = viewModel.isTeamRun ? ReorganizeTeamWords.opBlocked(op) : ReorganizeWords.opBlocked(op) {
                    Text(blocked)
                        .font(.system(size: 12, weight: .medium))
                        .foregroundColor(ReorganizeColors.amber)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .opacity(approved ? 1 : 0.6)
            .frame(maxWidth: .infinity, alignment: .leading)
            ReorganizeRejectButton(pressed: !approved, label: ReorganizeWords.rejectLabel()) {
                viewModel.decide(.toggleOp(id: op.id))
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(approved ? ReorganizeColors.wash : ReorganizeColors.redWash)
        .overlay(alignment: .bottom) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
    }

    private var tone: ReorganizeTag.Tone {
        switch op.type {
        case "create": return .green
        case "rename", "nest": return .amber
        default: return .red
        }
    }
}

// MARK: - Move row

/// One side of a move in By folder (make_move_row): arriving shows where it comes from and the AI's
/// reason; leaving shows where it goes, with the folder chooser.
struct ReorganizeMoveRow: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let move: ReorganizeMove
    let inbound: Bool
    let onChooseFolder: (ReorganizeMove) -> Void

    var body: some View {
        let side = (inbound ? move.inSide : move.outSide) ?? move.outSide
        let pressed = viewModel.sidePressed(move, side)
        let declined = pressed && side.choices
        let feedId = move.feedId
        HStack(alignment: .top, spacing: 10) {
            ReorganizeSiteIcon(feedId: feedId, suggested: nil)
                .padding(.top, 2)
            VStack(alignment: .leading, spacing: 4) {
                ReorganizeTitleLine(viewModel: viewModel, feedId: feedId, title: viewModel.siteTitle(feedId), fate: move.fate, declined: declined)
                HStack(spacing: 6) {
                    // A side with no jump has no link at all, only its pill (Side.jump in the contract).
                    if side.jump || side.chooser {
                        folderLink(side)
                    }
                    if let pill = side.pill {
                        // On the team's proposal someone else on the team may have chosen it (chosen_label).
                        ReorganizeTag(text: pill.code == "chosen" && viewModel.isTeamRun ? ReorganizeTeamWords.chosenPill()
                                      : ReorganizeWords.pill(pill.code, folder: viewModel.folderName(pill.folderId)), tone: pillTone(pill.code))
                    }
                }
                if inbound, let reason = reason {
                    Text(reason)
                        .font(.system(size: 13))
                        .foregroundColor(ReorganizeColors.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if side.choices {
                ReorganizeRejectButton(pressed: pressed, label: ReorganizeWords.turnDownLabel(inbound: inbound)) {
                    viewModel.decide(.toggleMove(id: move.id))
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(rowBackground(declined))
        .overlay(alignment: .top) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
        .id(reorganizeMoveRowId(move.id, side: inbound ? "in" : "out"))
    }

    private var reason: String? {
        if let reason = move.reason, !reason.isEmpty { return reason }
        if let from = move.mergeFrom { return ReorganizeWords.mergeReason(folder: viewModel.folderName(from)) }
        return nil
    }

    private func rowBackground(_ declined: Bool) -> Color {
        if viewModel.flashRowId == reorganizeMoveRowId(move.id, side: inbound ? "in" : "out") { return ReorganizeColors.amberWash }
        return declined ? ReorganizeColors.redWash : Color.clear
    }

    @ViewBuilder private func folderLink(_ side: ReorganizeSide) -> some View {
        let folder = viewModel.folder(side.folderId)
        let name = viewModel.folderName(side.folderId)
        let sentence = ReorganizeWords.sideLabel(side.label, folder: name)
        let label = HStack(spacing: 4) {
            if !inbound {
                Image(systemName: "arrow.forward").font(.system(size: 10, weight: .semibold))
            }
            ReorganizeFolderIconView(folder: folder, size: 13)
            Text(name)
                .font(.system(size: 12, weight: .medium))
                .lineLimit(1)
            if side.folderLocked {
                Image(systemName: "lock.fill").font(.system(size: 9))
            }
            if inbound {
                Image(systemName: "arrow.forward").font(.system(size: 10, weight: .semibold))
            }
            if side.chooser {
                Image(systemName: "chevron.down").font(.system(size: 9, weight: .semibold))
            }
        }
        .foregroundColor(ReorganizeColors.link)
        .padding(.horizontal, 6)
        .padding(.vertical, 3)
        .background(RoundedRectangle(cornerRadius: 5).fill(ReorganizeColors.lockFill))

        if side.chooser {
            Button { onChooseFolder(move) } label: { label }
                .buttonStyle(.plain)
                .accessibilityLabel(sentence)
                .accessibilityHint(NBLocalization.text("Choose another folder"))
        } else {
            Button { viewModel.jump(to: move, from: inbound ? "in" : "out") } label: { label }
                .buttonStyle(.plain)
                .accessibilityLabel(sentence)
                .accessibilityHint(String(format: NBLocalization.text("Show this move in %@"), name))
        }
    }

    private func pillTone(_ code: String) -> ReorganizeTag.Tone {
        switch code {
        case "both": return .purple
        case "chosen": return .link
        case "copy_undecided": return .amber
        default: return .neutral
        }
    }
}

/// A site's name, with the stale mark when it is a dead site and the badge for what happens to it.
struct ReorganizeTitleLine: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let feedId: String
    let title: String
    var fate: String?
    var declined = false

    var body: some View {
        let dead = viewModel.review?.deadByFeed[feedId]
        ReorganizeFlow(spacing: 6) {
            Text(title)
                .font(.system(size: 14, weight: .medium))
                .foregroundColor(declined ? ReorganizeColors.textQuiet : ReorganizeColors.textStrong)
                .strikethrough(declined)
                .lineLimit(2)
            if let dead {
                ReorganizeStaleMark(since: dead.since)
            }
            if let badge = ReorganizeWords.fateBadge(fate) {
                ReorganizeTag(text: badge, tone: fate == "unsubscribe" ? .red : .neutral)
            }
        }
    }
}

/// Lays its children out in rows, wrapping when a row is full, so marks follow a short name and wrap
/// under a long one.
struct ReorganizeFlow: Layout {
    var spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        var widest: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(ProposedViewSize(width: width, height: nil))
            if x > 0 && x + size.width > width {
                y += rowHeight + 4
                x = 0
                rowHeight = 0
            }
            x += size.width + spacing
            widest = max(widest, x - spacing)
            rowHeight = max(rowHeight, size.height)
        }
        return CGSize(width: min(widest, width), height: y + rowHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX
        var y = bounds.minY
        var rowHeight: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(ProposedViewSize(width: bounds.width, height: nil))
            if x > bounds.minX && x + size.width > bounds.maxX {
                y += rowHeight + 4
                x = bounds.minX
                rowHeight = 0
            }
            subview.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(width: min(size.width, bounds.width), height: size.height))
            x += size.width + spacing
            rowHeight = max(rowHeight, size.height)
        }
    }
}

// MARK: - Add row

/// A suggested site (make_add_row): its name opens the site, how many follow it and how often it
/// publishes, the AI's reason, and its ✗. One that can't be added says why instead.
struct ReorganizeAddRow: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let add: ReorganizeAdd
    let inList: Bool
    @Environment(\.openURL) private var openURL

    var body: some View {
        let feed = viewModel.proposal?.suggestedFeeds[add.feedId]
        let rejected = viewModel.addRejected(add)
        let title = feed?.title ?? viewModel.siteTitle(add.feedId)
        HStack(alignment: .top, spacing: 10) {
            ReorganizeSiteIcon(feedId: add.feedId, suggested: feed ?? ReorganizeSuggestedFeed(ReorganizeFields(nil)))
                .padding(.top, 2)
            VStack(alignment: .leading, spacing: 3) {
                ReorganizeFlow(spacing: 6) {
                    Button {
                        if let link = feed?.link, let url = URL(string: link), link.lowercased().hasPrefix("http") {
                            openURL(url)
                        }
                    } label: {
                        Text(title)
                            .font(.system(size: 14, weight: .medium))
                            .foregroundColor(rejected ? ReorganizeColors.textQuiet : ReorganizeColors.link)
                            .strikethrough(rejected)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                    }
                    .buttonStyle(.plain)
                    if let feed {
                        let stats = ReorganizeWords.addStats(feed)
                        if !stats.isEmpty {
                            Text(stats)
                                .font(.system(size: 12))
                                .foregroundColor(ReorganizeColors.textQuiet)
                        }
                    }
                }
                if inList {
                    HStack(spacing: 4) {
                        Image(systemName: "arrow.forward").font(.system(size: 10, weight: .semibold))
                        ReorganizeFolderIconView(folder: viewModel.folder(add.destinationId), size: 13)
                        Text(viewModel.folderName(add.destinationId))
                            .font(.system(size: 12, weight: .medium))
                            .lineLimit(1)
                    }
                    .foregroundColor(ReorganizeColors.textMuted)
                }
                if let reason = add.reason, !reason.isEmpty {
                    Text(reason)
                        .font(.system(size: 13))
                        .foregroundColor(ReorganizeColors.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if add.blocked && !rejected {
                    Text(viewModel.isTeamRun ? ReorganizeTeamWords.addBlocked(add, team: viewModel.teamName) : ReorganizeWords.addBlocked(add))
                        .font(.system(size: 12, weight: .medium))
                        .foregroundColor(ReorganizeColors.amber)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if !(add.blocked && !rejected) {
                ReorganizeRejectButton(pressed: rejected, label: ReorganizeWords.skipSiteLabel()) {
                    viewModel.decide(.toggleAdd(id: add.id))
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(rejected ? ReorganizeColors.redWash : Color.clear)
        .overlay(alignment: .top) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
        .accessibilityHint(feed.map { [$0.address, $0.tagline].filter { !$0.isEmpty }.joined(separator: ". ") } ?? "")
    }
}

// MARK: - Dead sites

/// The dead sites card: each site with Keep, Mute and Unsubscribe, in a group for why it is dead.
struct ReorganizeDeadCard: View {
    @ObservedObject var viewModel: ReorganizeViewModel

    var body: some View {
        let filter = viewModel.reviewFilter
        let rows = (viewModel.review?.dead ?? []).filter { $0.offered && ReorganizeReview.shows($0.filters, under: filter) }
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Image(systemName: "exclamationmark.octagon")
                        .foregroundColor(ReorganizeColors.red)
                    Text(NBLocalization.text("Dead sites"))
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                    Spacer()
                    Text(NBLocalization.plural("%@ flagged", groupedCount: rows.count))
                        .font(.system(size: 12))
                        .foregroundColor(ReorganizeColors.textMuted)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                if filter == "all" {
                    Text(NBLocalization.text("Each site starts with a suggested choice."))
                        .font(.system(size: 13))
                        .foregroundColor(ReorganizeColors.textMuted)
                        .padding(.horizontal, 12)
                        .padding(.bottom, 8)
                }
                ForEach(["failing", "quiet"], id: \.self) { group in
                    let groupRows = rows.filter { $0.group == group }
                    if !groupRows.isEmpty {
                        Text(ReorganizeWords.deadSectionTitle(group, count: groupRows.count).uppercased(with: NBLocalization.formattingLocale))
                            .font(.system(size: 11, weight: .bold))
                            .kerning(0.4)
                            .foregroundColor(ReorganizeColors.textMuted)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 7)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(ReorganizeColors.wash)
                        ForEach(groupRows) { dead in
                            ReorganizeDeadRow(viewModel: viewModel, dead: dead)
                        }
                    }
                }
            }
            .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .id("dead")
        }
    }
}

struct ReorganizeDeadRow: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let dead: ReorganizeDead

    var body: some View {
        let action = viewModel.deadAction(dead)
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 10) {
                ReorganizeSiteIcon(feedId: dead.feedId)
                    .padding(.top, 2)
                ReorganizeTitleLine(viewModel: viewModel, feedId: dead.feedId, title: viewModel.siteTitle(dead.feedId))
                Spacer(minLength: 0)
            }
            ReorganizeSwitch(
                options: ["keep", "mute", "unsubscribe"].map {
                    .init(value: $0, label: ReorganizeWords.deadActionLabel($0), marked: $0 == dead.suggest)
                },
                selected: action,
                compact: true
            ) { value in
                viewModel.decide(.dead(id: dead.id, value: value))
            }
            .accessibilityLabel(viewModel.siteTitle(dead.feedId))
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .overlay(alignment: .top) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
    }
}

// MARK: - All moves

/// A move in All moves (fill_route_row): where it comes from and goes, and Move, Both or Stay.
struct ReorganizeRouteRow: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let move: ReorganizeMove

    var body: some View {
        let pressed = viewModel.routePressed(move)
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top, spacing: 10) {
                ReorganizeSiteIcon(feedId: move.feedId)
                    .padding(.top, 2)
                VStack(alignment: .leading, spacing: 4) {
                    ReorganizeTitleLine(viewModel: viewModel, feedId: move.feedId, title: viewModel.siteTitle(move.feedId), fate: move.fate)
                    ReorganizeFlow(spacing: 4) {
                        if move.route.moveDisabled {
                            Image(systemName: "lock.fill").font(.system(size: 9)).foregroundColor(ReorganizeColors.textQuiet)
                        }
                        folderLabel(move.sourceId)
                        if !move.removesCopy {
                            Image(systemName: "arrow.forward")
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundColor(ReorganizeColors.textQuiet)
                            folderLabel(move.destinationId)
                        } else if let keptIn = move.keptIn {
                            ReorganizeTag(text: ReorganizeWords.pill("also_in", folder: viewModel.folderName(keptIn)), tone: .neutral)
                        }
                    }
                    if let reason = move.reason, !reason.isEmpty {
                        Text(reason)
                            .font(.system(size: 13))
                            .foregroundColor(ReorganizeColors.textMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    } else if let from = move.mergeFrom {
                        Text(ReorganizeWords.mergeReason(folder: viewModel.folderName(from)))
                            .font(.system(size: 13))
                            .foregroundColor(ReorganizeColors.textMuted)
                    }
                }
                Spacer(minLength: 0)
            }
            ReorganizeSwitch(
                options: move.route.buttons.map {
                    .init(value: $0, label: ReorganizeWords.routeLabel($0), disabled: $0 == "move" && move.route.moveDisabled)
                },
                selected: pressed,
                compact: true
            ) { value in
                viewModel.decide(.route(id: move.id, value: value))
            }
            if move.route.moveDisabled {
                Text(ReorganizeWords.moveDisabledTitle())
                    .font(.system(size: 11))
                    .foregroundColor(ReorganizeColors.textQuiet)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(background(pressed))
        .overlay(alignment: .top) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
    }

    private func folderLabel(_ folderId: String?) -> some View {
        HStack(spacing: 3) {
            ReorganizeFolderIconView(folder: viewModel.folder(folderId), size: 13)
            Text(viewModel.folderName(folderId))
                .font(.system(size: 12, weight: .medium))
                .foregroundColor(ReorganizeColors.textMuted)
                .lineLimit(1)
        }
    }

    private func background(_ outcome: String) -> Color {
        switch outcome {
        case "stay": return ReorganizeColors.redWash.opacity(0.6)
        case "both": return ReorganizeColors.purpleWash.opacity(0.5)
        case "ask": return ReorganizeColors.amberWash.opacity(0.5)
        default: return Color.clear
        }
    }
}
