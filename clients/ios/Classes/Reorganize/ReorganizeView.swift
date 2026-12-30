//
//  ReorganizeView.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeView.swift is the Reorganize with AI tab: the steps, a notice, and the screen the state calls
/// for. A wide sheet (iPad, Mac) puts lists and sidebars side by side; a phone stacks them.
struct ReorganizeView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    /// Side by side (ReorganizeLayout in ReorganizeViewController.swift), or stacked for a phone.
    let regular: Bool
    let onShowLocks: () -> Void
    let onUpgrade: () -> Void
    let onDone: () -> Void
    @StateObject private var themeObserver = AskAIThemeObserver()

    var body: some View {
        VStack(spacing: 0) {
            if viewModel.screen != .loading && viewModel.screen != .loadFailed {
                ReorganizeStepsBar(viewModel: viewModel)
                    .padding(.horizontal, 12)
                    .background(ReorganizeColors.surface)
                    .overlay(alignment: .bottom) { Rectangle().fill(ReorganizeColors.border.opacity(0.6)).frame(height: 1) }
            }
            // My folders and Team folders, for an owner or manager of an active team only (team_run), above every
            // screen, its own loading screen included (ReorganizeTeam.swift).
            if let teamRun = viewModel.teamRun {
                ReorganizeScopeSwitch(viewModel: viewModel, teamName: teamRun.teamName)
                    .padding(.horizontal, 12)
                    .padding(.top, 8)
            }
            if let notice = viewModel.notice {
                Group {
                    if notice.isError {
                        ReorganizeErrorBox(text: notice.text)
                    } else {
                        HStack(spacing: 8) {
                            Image(systemName: "checkmark.circle.fill").foregroundColor(ReorganizeColors.green)
                            Text(notice.text)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundColor(ReorganizeColors.text)
                            Spacer(minLength: 0)
                        }
                        .padding(10)
                        .background(RoundedRectangle(cornerRadius: 8).fill(ReorganizeColors.greenWash))
                    }
                }
                .padding(.horizontal, 12)
                .padding(.top, 8)
            }
            screen(regular: regular)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(ReorganizeColors.canvas.ignoresSafeArea())
        .id(themeObserver.themeVersion)
    }

    @ViewBuilder private func screen(regular: Bool) -> some View {
        switch viewModel.screen {
        case .loading:
            ReorganizeLoadingView(team: viewModel.isTeamRun)
        case .loadFailed:
            ReorganizeLoadFailedView { viewModel.retryLoad() }
        case .setup:
            ReorganizeSetupView(viewModel: viewModel, regular: regular, onShowLocks: onShowLocks)
        case .progress:
            ReorganizeProgressScreen(viewModel: viewModel)
        case .review:
            ReorganizeReviewView(viewModel: viewModel, regular: regular, onUpgrade: onUpgrade)
        case .confirm:
            ReorganizeConfirmScreen(viewModel: viewModel, onUpgrade: onUpgrade)
        case .applied:
            ReorganizeAppliedScreen(viewModel: viewModel, onDone: onDone)
        case .undone:
            ReorganizeUndoneScreen(viewModel: viewModel, onDone: onDone)
        }
    }
}
