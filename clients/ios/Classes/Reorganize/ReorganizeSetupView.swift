//
//  ReorganizeSetupView.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizeSetupView.swift is step 1: what the AI may change. On a phone it is one scrolling form, with
/// the folder locks a row that opens their own list; on iPad and Mac the locks sit beside the options,
/// as on the web.
struct ReorganizeSetupView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let regular: Bool
    let onShowLocks: () -> Void

    var body: some View {
        if regular {
            HStack(alignment: .top, spacing: 16) {
                VStack(alignment: .leading, spacing: 8) {
                    ReorganizeSectionTitle(text: NBLocalization.text("Lock the folders the AI should leave alone"))
                    ScrollView {
                        ReorganizeLockList(viewModel: viewModel)
                    }
                    .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
                }
                .frame(maxWidth: 380)
                ScrollView {
                    ReorganizeSetupOptions(viewModel: viewModel, showsLockRow: false, onShowLocks: onShowLocks)
                        .padding(.bottom, 24)
                }
            }
            .padding(16)
        } else {
            ScrollView {
                ReorganizeSetupOptions(viewModel: viewModel, showsLockRow: true, onShowLocks: onShowLocks)
                    .padding(16)
                    .padding(.bottom, 24)
            }
        }
    }
}

/// How much to change, the folder size, what else to look for, the instructions, and Propose.
struct ReorganizeSetupOptions: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let showsLockRow: Bool
    let onShowLocks: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if let code = viewModel.setupErrorCode {
                ReorganizeErrorBox(text: ReorganizeWords.errorMessage(code))
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("How much to change"))
                ReorganizePanel(padding: 4) {
                    VStack(spacing: 0) {
                        ForEach(ReorganizeForm.levels, id: \.self) { level in
                            levelRow(level)
                            if level != ReorganizeForm.levels.last {
                                Divider().background(ReorganizeColors.line)
                            }
                        }
                    }
                }
                if viewModel.form.level != "tidy" {
                    folderSize
                }
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("Also look for"))
                ReorganizePanel {
                    Toggle(isOn: $viewModel.form.findDead) {
                        Text(NBLocalization.text("Dead sites that stopped publishing or keep failing"))
                            .font(.system(size: 14))
                            .foregroundColor(ReorganizeColors.text)
                    }
                    .tint(ReorganizeColors.greenSolid)
                    Divider().background(ReorganizeColors.line)
                    Toggle(isOn: $viewModel.form.findSites) {
                        HStack(spacing: 6) {
                            ReorganizeSuggestIcon()
                            Text(NBLocalization.text("Suggest new sites"))
                                .font(.system(size: 14))
                                .foregroundColor(ReorganizeColors.text)
                        }
                    }
                    .tint(ReorganizeColors.greenSolid)
                    if viewModel.form.findSites {
                        ReorganizeSwitch(
                            options: ReorganizeForm.setupSiteAmounts.map {
                                .init(value: $0, label: ReorganizeWords.siteAmountLabel($0))
                            },
                            selected: viewModel.form.siteAmount
                        ) { viewModel.form.siteAmount = $0 }
                        if let title = ReorganizeWords.siteAmountTitle(viewModel.form.siteAmount) {
                            ReorganizeNote(text: title)
                        }
                    }
                }
            }

            if showsLockRow {
                Button(action: onShowLocks) {
                    HStack {
                        Image(systemName: "lock.fill")
                            .foregroundColor(ReorganizeColors.lockText)
                        Text(NBLocalization.text("Locked folders"))
                            .font(.system(size: 15))
                            .foregroundColor(ReorganizeColors.text)
                        Spacer()
                        Text(NBLocalization.formattedCount(viewModel.lockedFolderCount))
                            .font(.system(size: 15))
                            .foregroundColor(ReorganizeColors.textMuted)
                        Image(systemName: "chevron.forward")
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundColor(ReorganizeColors.textQuiet)
                    }
                    .padding(12)
                    .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityHint(NBLocalization.text("Lock the folders the AI should leave alone"))
            }

            VStack(alignment: .leading, spacing: 8) {
                ReorganizeSectionTitle(text: NBLocalization.text("Anything the AI should know"))
                ReorganizeTextBox(text: $viewModel.form.instructions,
                                  placeholder: NBLocalization.text("Keep personal blogs together. Split Tech into smaller folders."))
            }

            notes

            ReorganizeButton(
                title: viewModel.proposing ? NBLocalization.text("Proposing...") : NBLocalization.text("Propose changes"),
                disabled: viewModel.proposeRefusal != nil,
                busy: viewModel.proposing
            ) {
                viewModel.propose()
            }
        }
    }

    private func levelRow(_ level: String) -> some View {
        let selected = viewModel.form.level == level
        return Button {
            viewModel.setLevel(level)
        } label: {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                    .font(.system(size: 18))
                    .foregroundColor(selected ? ReorganizeColors.greenSolid : ReorganizeColors.textQuiet)
                VStack(alignment: .leading, spacing: 2) {
                    Text(ReorganizeWords.levelTitle(level))
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                    Text(ReorganizeWords.levelDescription(level))
                        .font(.system(size: 13))
                        .foregroundColor(ReorganizeColors.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            .padding(10)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var folderSize: some View {
        let size = viewModel.form.maxFolderSites
        return ReorganizePanel {
            Text(ReorganizeWords.folderSizeWords(size))
                .font(.system(size: 14, weight: .medium))
                .foregroundColor(ReorganizeColors.text)
            Slider(
                value: Binding(
                    get: { ReorganizeForm.sliderValue(for: viewModel.form.maxFolderSites) },
                    set: { viewModel.form.maxFolderSites = ReorganizeForm.size(fromSlider: $0) }
                ),
                in: Double(ReorganizeForm.folderSizeMin)...Double(ReorganizeForm.folderSizeMax + ReorganizeForm.folderSizeStep),
                step: Double(ReorganizeForm.folderSizeStep)
            )
            .tint(ReorganizeColors.greenSolid)
            .accessibilityLabel(NBLocalization.text("Folder size", context: "the slider for how many sites a folder can hold before the AI splits it"))
            .accessibilityValue(ReorganizeWords.folderSizeWords(size))
            if let context = ReorganizeWords.folderSizeContext(sites: size, folders: viewModel.setup?.folders ?? [], locks: viewModel.locks) {
                ReorganizeNote(text: context)
            }
        }
    }

    @ViewBuilder private var notes: some View {
        let refusal = viewModel.proposeRefusal
        VStack(alignment: .leading, spacing: 6) {
            if let refusal {
                ReorganizeNote(text: refusal)
                    .foregroundColor(ReorganizeColors.amber)
            } else {
                ReorganizeNote(text: ReorganizeWords.sendsSentence(viewModel.sitesSent))
            }
            if let limits = viewModel.limits, !limits.canApply, refusal == nil {
                ReorganizeNote(text: ReorganizeWords.monthlyLimitSentence(limits.limit))
            }
            if viewModel.proposal?.status == "ready" {
                ReorganizeNote(text: NBLocalization.text("Proposing again replaces the proposal you are reviewing."))
            }
            if viewModel.proposal?.status == "applied" && viewModel.proposal?.canUndo == true {
                ReorganizeNote(text: NBLocalization.text("Once you propose again, your last reorganization can no longer be undone."))
            }
        }
    }
}

/// Every folder, alphabetical and nested, with its lock toggle (make_folder_list). A folder inside a
/// locked one says "Locked with parent".
struct ReorganizeLockList: View {
    @ObservedObject var viewModel: ReorganizeViewModel

    var body: some View {
        LazyVStack(alignment: .leading, spacing: 0) {
            let folders = viewModel.setup?.folders ?? []
            ForEach(folders) { folder in
                row(folder)
                Divider().background(ReorganizeColors.line)
            }
        }
        // The rows' icons are the reader's own, read when drawn, so a feed list load after an apply or
        // undo draws them again (ReorganizeViewController.swift redrawWhenFoldersLoad).
        .id(viewModel.readerFoldersVersion)
    }

    private func row(_ folder: ReorganizeSetupFolder) -> some View {
        let withParent = viewModel.isLockedWithParent(folder.path)
        let own = viewModel.isOwnLock(folder.path)
        return HStack(spacing: 8) {
            if let image = ReorganizeIcons.setupFolderIcon(folder.name) {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
                    .frame(width: 16, height: 16)
                    .accessibilityHidden(true)
            }
            Text(folder.name)
                .font(.system(size: 14, weight: own || withParent ? .regular : .medium))
                .foregroundColor(own || withParent ? ReorganizeColors.textMuted : ReorganizeColors.text)
                .lineLimit(1)
            Spacer(minLength: 6)
            Text(NBLocalization.formattedCount(folder.sites))
                .font(.system(size: 13).monospacedDigit())
                .foregroundColor(ReorganizeColors.textQuiet)
            if withParent {
                ReorganizeLockedWithParent()
            } else {
                ReorganizeLockToggle(locked: own) {
                    viewModel.toggleLock(folder.path)
                }
            }
        }
        .padding(.vertical, 8)
        .padding(.leading, 12 + CGFloat(folder.depth) * 18)
        .padding(.trailing, 12)
        .background((own || withParent) ? ReorganizeColors.lockFill.opacity(0.45) : Color.clear)
    }
}

/// The phone's own screen for the folder locks, pushed from the "Locked folders" row.
struct ReorganizeLocksScreen: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    @StateObject private var themeObserver = AskAIThemeObserver()

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                if viewModel.errorCode == "locks_failed" {
                    ReorganizeErrorBox(text: ReorganizeWords.errorMessage("locks_failed"))
                }
                ReorganizeSectionTitle(text: NBLocalization.text("Lock the folders the AI should leave alone"))
                ReorganizeLockList(viewModel: viewModel)
                    .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                // How many sites go to the AI changes as folders are locked.
                ReorganizeNote(text: ReorganizeWords.sendsSentence(viewModel.sitesSent))
            }
            .padding(16)
        }
        .background(ReorganizeColors.canvas.ignoresSafeArea())
        .id(themeObserver.themeVersion)
    }
}
