//
//  ReorganizeStatusViews.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeStatusViews.swift holds the screens around the review: the first load, the progress while the
/// AI works, the confirm screen before applying, and the applied screen with its undo.

struct ReorganizeLoadingView: View {
    /// On Team folders, the team's locks and proposal are what it checks.
    var team = false

    var body: some View {
        VStack(spacing: 14) {
            ProgressView()
            Text(team ? ReorganizeTeamWords.loading() : NBLocalization.text("Checking your folder locks and latest proposal..."))
                .font(.system(size: 14))
                .foregroundColor(ReorganizeColors.textMuted)
                .multilineTextAlignment(.center)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct ReorganizeLoadFailedView: View {
    let onRetry: () -> Void

    var body: some View {
        VStack(spacing: 14) {
            Text(NBLocalization.text("Couldn't load Reorganize with AI."))
                .font(.system(size: 15, weight: .medium))
                .foregroundColor(ReorganizeColors.text)
                .multilineTextAlignment(.center)
            ReorganizeButton(title: NBLocalization.text("Try again"), kind: .grey, action: onRetry)
                .frame(maxWidth: 220)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The AI at work: a bar for how far along it is and the steps it goes through (fill_progress), whose
/// states the server works out.
struct ReorganizeProgressScreen: View {
    @ObservedObject var viewModel: ReorganizeViewModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                let team = viewModel.proposal?.isTeam == true
                let revising = viewModel.proposal?.revises != nil
                Text(team ? ReorganizeTeamWords.progressTitle(revising: revising) : ReorganizeWords.progressTitle(revising: revising))
                    .font(.system(size: 20, weight: .semibold))
                    .foregroundColor(ReorganizeColors.textStrong)
                    .frame(maxWidth: .infinity, alignment: .center)
                    .multilineTextAlignment(.center)
                // Who started the team's run, or asked for its revision and what they asked for (progress_starter).
                if let proposal = viewModel.proposal, let starter = ReorganizeTeamWords.progressStarter(proposal, userId: viewModel.userId) {
                    ReorganizeNote(text: starter)
                        .frame(maxWidth: .infinity, alignment: .center)
                        .multilineTextAlignment(.center)
                }

                let progress = viewModel.progress
                let fraction = progress.map { $0.total > 0 ? min(1, Double($0.done) / Double($0.total)) : 0 } ?? 0
                ProgressView(value: fraction)
                    .tint(ReorganizeColors.greenSolid)

                VStack(alignment: .leading, spacing: 10) {
                    ForEach(viewModel.proposal?.progressSteps ?? []) { step in
                        HStack(spacing: 10) {
                            Group {
                                switch step.state {
                                case "done":
                                    Image(systemName: "checkmark.circle.fill").foregroundColor(ReorganizeColors.green)
                                case "current":
                                    ProgressView().controlSize(.small)
                                default:
                                    Image(systemName: "circle").foregroundColor(ReorganizeColors.textQuiet)
                                }
                            }
                            .frame(width: 20, height: 20)
                            Text(viewModel.proposal?.isTeam == true ? ReorganizeTeamWords.progressStep(step) : ReorganizeWords.progressStep(step))
                                .font(.system(size: 15, weight: step.state == "current" ? .semibold : .regular))
                                .foregroundColor(step.state == "pending" ? ReorganizeColors.textQuiet : ReorganizeColors.text)
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
            }
            .padding(24)
            .frame(maxWidth: 520)
            .frame(maxWidth: .infinity)
        }
    }
}

/// What applying does or did, one line for each kind of change (make_summary).
struct ReorganizeSummaryList: View {
    let lines: [ReorganizeSummaryLine]
    let nothing: String

    var body: some View {
        if lines.isEmpty {
            ReorganizeNote(text: nothing)
        } else {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(lines) { line in
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Image(systemName: icon(line.kind))
                            .font(.system(size: 13))
                            .foregroundColor(color(line.kind))
                            .frame(width: 18)
                        Text(line.text)
                            .font(.system(size: 15))
                            .foregroundColor(ReorganizeColors.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
    }

    private func icon(_ kind: ReorganizeSummaryLine.Kind) -> String {
        switch kind {
        case .move: return "arrow.right"
        case .copy: return "plus.square.on.square"
        case .folder: return "folder"
        case .mute: return "speaker.slash"
        case .unsubscribe: return "minus.circle"
        case .add: return "plus.circle"
        case .skipped: return "exclamationmark.circle"
        }
    }

    private func color(_ kind: ReorganizeSummaryLine.Kind) -> Color {
        switch kind {
        case .unsubscribe, .skipped: return ReorganizeColors.red
        case .add: return ReorganizeColors.green
        case .copy: return ReorganizeColors.purple
        default: return ReorganizeColors.textMuted
        }
    }
}

/// Step 3 before anything changes: what applying the reviewed proposal does (make_confirm_screen).
struct ReorganizeConfirmScreen: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onUpgrade: () -> Void

    var body: some View {
        let tally = viewModel.review?.tally ?? ReorganizeTally(ReorganizeFields(nil))
        let suggest = viewModel.review?.suggest
        let team = viewModel.proposal?.isTeam == true
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text(ReorganizeWords.confirmTitle(tally["approved"]))
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundColor(ReorganizeColors.textStrong)
                if tally["open"] > 0 {
                    ReorganizeNote(text: ReorganizeWords.confirmOpen(tally["open"]))
                }
                // On the team's run the changes are everyone's, and their undo is the team's (confirm_team_lines).
                if team {
                    let lines = ReorganizeTeamWords.confirmLines(team: viewModel.teamName, superseded: viewModel.teamStatus?.supersededUndo,
                                                                 userId: viewModel.userId)
                    ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                        if index == 0 {
                            ReorganizeNote(text: line)
                        } else {
                            Text(line)
                                .font(.system(size: 14, weight: .medium))
                                .foregroundColor(ReorganizeColors.red)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                } else {
                    ReorganizeNote(text: ReorganizeWords.confirmUndoWindow())
                }
                ReorganizePanel {
                    ReorganizeSummaryList(lines: ReorganizeWords.confirmLines(tally, team: team), nothing: NBLocalization.text("Nothing changes."))
                }
                if let room = reorganizeRoomSentence(viewModel, suggest: suggest, adding: tally["added"]) {
                    ReorganizeNote(text: room)
                }
                // A team's undo follows unsubscribed sites again, so only a reader's own run warns.
                if !team && tally["unsubscribed"] > 0 {
                    Text(ReorganizeWords.unsubscribeWarning(tally["unsubscribed"]))
                        .font(.system(size: 14, weight: .medium))
                        .foregroundColor(ReorganizeColors.red)
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.redWash))
                }
                HStack(spacing: 12) {
                    ReorganizeButton(title: NBLocalization.text("Back to review"), kind: .grey, disabled: viewModel.applying) {
                        viewModel.backToReview()
                    }
                    if viewModel.canApply {
                        ReorganizeButton(
                            title: viewModel.applying ? NBLocalization.text("Applying...") : NBLocalization.text("Apply changes"),
                            busy: viewModel.applying
                        ) {
                            viewModel.apply()
                        }
                    }
                }
                if !viewModel.canApply {
                    ReorganizeArchiveCallout(onUpgrade: onUpgrade)
                }
            }
            .padding(24)
            .frame(maxWidth: 560)
            .frame(maxWidth: .infinity)
        }
    }
}

/// The review's and the confirm screen's line when the room can't take every site set to be added: on the team's
/// proposal the team's room, with what the apply frees (ReorganizeTeamWords.room).
@MainActor func reorganizeRoomSentence(_ viewModel: ReorganizeViewModel, suggest: ReorganizeSuggest?, adding: Int) -> String? {
    guard viewModel.proposal?.isTeam == true else { return ReorganizeWords.suggestRoomSentence(room: suggest?.room, adding: adding) }
    return ReorganizeTeamWords.roomSentence(room: ReorganizeTeamWords.room(suggest, limits: viewModel.limits), adding: adding, team: viewModel.teamName)
}

/// What the apply did, from the server's counts, and the way back (make_applied_screen). The team's applied
/// proposal says who applied it, and one still applying says only that (make_team_applied_screen).
struct ReorganizeAppliedScreen: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onDone: () -> Void

    var body: some View {
        let proposal = viewModel.proposal
        let finished = proposal?.status == "applied"
        let date = ReorganizeWords.date(proposal?.appliedDate, withTime: true)
        let team = proposal?.isTeam == true
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(spacing: 10) {
                    Image(systemName: finished ? "checkmark.circle.fill" : (team ? "clock" : "exclamationmark.triangle.fill"))
                        .font(.system(size: 24))
                        .foregroundColor(finished ? ReorganizeColors.green : ReorganizeColors.amber)
                    Text(team ? ReorganizeTeamWords.appliedTitle(finished: finished)
                         : (finished ? NBLocalization.text("Folders updated") : NBLocalization.text("This reorganization didn't finish")))
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                }
                if team {
                    if !finished {
                        ReorganizeNote(text: ReorganizeTeamWords.applying())
                    } else if let proposal, let applied = ReorganizeTeamWords.appliedBy(proposal, userId: viewModel.userId) {
                        ReorganizeNote(text: applied)
                    }
                } else if finished {
                    if let date {
                        ReorganizeNote(text: String(format: NBLocalization.text("Applied on %@."), date))
                    }
                } else {
                    ReorganizeNote(text: date.map { String(format: NBLocalization.text("Applying it on %@ stopped partway, so some of your folders may have changed."), $0) }
                                   ?? NBLocalization.text("Applying it stopped partway, so some of your folders may have changed."))
                    if proposal?.canUndo == true {
                        ReorganizeNote(text: NBLocalization.text("Undo puts your folders back as they were before it started."))
                    }
                }
                if finished {
                    ReorganizePanel {
                        ReorganizeSummaryList(lines: ReorganizeWords.appliedLines(proposal?.applied, team: team ? viewModel.teamName : nil),
                                              nothing: NBLocalization.text("Nothing changed."))
                    }
                    skipped
                }
                actions
            }
            .padding(24)
            .frame(maxWidth: 560)
            .frame(maxWidth: .infinity)
        }
    }

    @ViewBuilder private var skipped: some View {
        let items = viewModel.proposal?.applied?.skipped ?? []
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Text(ReorganizeWords.skippedHead(items.count))
                        .font(.system(size: 14))
                        .foregroundColor(ReorganizeColors.text)
                    ReorganizeLink(title: viewModel.showingSkipped ? NBLocalization.text("Hide them") : NBLocalization.text("Show them")) {
                        viewModel.showingSkipped.toggle()
                    }
                }
                if viewModel.showingSkipped {
                    VStack(alignment: .leading, spacing: 10) {
                        ForEach(items) { item in
                            VStack(alignment: .leading, spacing: 2) {
                                let team = viewModel.proposal?.isTeam == true
                                Text(ReorganizeWords.skippedTitle(item, team: team))
                                    .font(.system(size: 14, weight: .medium))
                                    .foregroundColor(ReorganizeColors.text)
                                Text(team ? ReorganizeTeamWords.skipReason(item.reason, team: viewModel.teamName) : ReorganizeWords.skipReason(item.reason))
                                    .font(.system(size: 13))
                                    .foregroundColor(ReorganizeColors.textMuted)
                            }
                            .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.wash))
                }
            }
        }
    }

    @ViewBuilder private var actions: some View {
        let proposal = viewModel.proposal
        if viewModel.askingUndo, let proposal, proposal.canUndo {
            VStack(alignment: .leading, spacing: 12) {
                if proposal.isTeam {
                    // The team's undo puts back what the run changed for everyone, in the words the team dialog's
                    // Activity uses too (TeamActivityLog.swift TeamReorganize.undoQuestion).
                    let question = TeamReorganize.undoQuestion(viewModel.teamName)
                    Text(question.title)
                        .font(.system(size: 17, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(question.message)
                        .font(.system(size: 14))
                        .foregroundColor(ReorganizeColors.text)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(NBLocalization.text("Undo this reorganization?"))
                        .font(.system(size: 17, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(ReorganizeWords.undoLines(proposal), id: \.self) { line in
                            HStack(alignment: .firstTextBaseline, spacing: 8) {
                                Text("•").foregroundColor(ReorganizeColors.textMuted)
                                Text(line)
                                    .font(.system(size: 14))
                                    .foregroundColor(ReorganizeColors.text)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
                HStack(spacing: 12) {
                    ReorganizeButton(title: NBLocalization.text("Keep the new folders"), kind: .grey, disabled: viewModel.undoing) {
                        viewModel.askingUndo = false
                    }
                    ReorganizeButton(title: viewModel.undoing ? NBLocalization.text("Undoing...") : NBLocalization.text("Undo"),
                                     kind: .red, busy: viewModel.undoing) {
                        viewModel.undo()
                    }
                }
            }
            .padding(14)
            .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.errorWash))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.red.opacity(0.35), lineWidth: 1))
        } else {
            VStack(spacing: 10) {
                if proposal?.canUndo == true {
                    ReorganizeButton(title: NBLocalization.text("Undo this reorganization"), kind: .grey) {
                        viewModel.askUndo()
                    }
                }
                if proposal?.status == "applied" {
                    ReorganizeButton(title: NBLocalization.text("Reorganize again"), kind: .grey) {
                        viewModel.reorganizeAgain()
                    }
                }
                ReorganizeButton(title: NBLocalization.text("Done"), action: onDone)
                if proposal?.isTeam == true {
                    // The team's apply still under way has no undo yet, and nothing to say about one.
                    if proposal?.canUndo == true {
                        if let until = ReorganizeTeamWords.undoUntil(proposal?.undoUntil) { ReorganizeNote(text: until) }
                    } else if proposal?.status == "applied" {
                        ReorganizeNote(text: NBLocalization.text("This reorganization can no longer be undone."))
                    }
                } else if proposal?.canUndo == true {
                    if let until = ReorganizeWords.date(proposal?.undoUntil, withTime: true) {
                        ReorganizeNote(text: String(format: NBLocalization.text("You can undo this until %@."), until))
                    }
                } else {
                    ReorganizeNote(text: NBLocalization.text("This reorganization can no longer be undone."))
                }
            }
        }
    }
}

/// The team's undone proposal: who undid it and when, what the undo put back, how much of that went back over a
/// teammate's later change, what it left and why, and the folders that came back under a numbered title, in the words
/// the team dialog's Activity uses (TeamReorganize.undoLines). Once the team's record has run out the summary carries
/// none of it, and the screen says only that it was undone (make_undone_screen).
struct ReorganizeUndoneScreen: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onDone: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(spacing: 10) {
                    Image(systemName: "arrow.uturn.backward.circle.fill")
                        .font(.system(size: 24))
                        .foregroundColor(ReorganizeColors.green)
                    Text(ReorganizeTeamWords.undoneTitle())
                        .font(.system(size: 22, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                }
                ReorganizeNote(text: ReorganizeTeamWords.undoneText())
                if let proposal = viewModel.proposal, let by = ReorganizeTeamWords.undoneBy(proposal, userId: viewModel.userId) {
                    ReorganizeNote(text: by)
                }
                if let outcome = viewModel.undoOutcome {
                    let lines = TeamReorganize.undoLines(outcome)
                    ReorganizePanel {
                        if lines.isEmpty {
                            ReorganizeNote(text: ReorganizeTeamWords.nothingPutBack())
                        } else {
                            VStack(alignment: .leading, spacing: 8) {
                                ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                                    Text(line.text)
                                        .font(.system(size: 15))
                                        .foregroundColor(ReorganizeColors.text)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }
                }
                VStack(spacing: 10) {
                    ReorganizeButton(title: NBLocalization.text("Reorganize again"), kind: .grey) {
                        viewModel.reorganizeAgain()
                    }
                    ReorganizeButton(title: NBLocalization.text("Done"), action: onDone)
                }
            }
            .padding(24)
            .frame(maxWidth: 560)
            .frame(maxWidth: .infinity)
        }
    }
}
