//
//  ReorganizePreviewView.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// ReorganizePreviewView.swift is the review's Final preview: every folder and site as they will be after
/// applying, with what changes marked and a ✗ on each change to turn it down (fill_review_preview).
struct ReorganizePreviewView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    @State private var toggled: Set<String> = []

    var body: some View {
        if viewModel.previewPending {
            // ReorganizeViewModel.swift loadPreviewIfMissing fetches it on the switch to this view.
            ProgressView()
                .frame(maxWidth: .infinity)
                .padding(.vertical, 40)
        } else {
            folders
        }
    }

    private var folders: some View {
        let preview = viewModel.review?.preview
        return VStack(alignment: .leading, spacing: 0) {
            ForEach(preview?.folders ?? []) { node in
                ReorganizePreviewNodeView(viewModel: viewModel, node: node, depth: 0, toggled: $toggled)
            }
            let foot = preview.map(ReorganizeWords.previewFoot) ?? []
            if !foot.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(foot, id: \.self) { line in
                        Text(line)
                            .font(.system(size: 13))
                            .foregroundColor(ReorganizeColors.textMuted)
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(ReorganizeColors.wash)
            }
        }
        .background(RoundedRectangle(cornerRadius: 10).fill(ReorganizeColors.surface))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(ReorganizeColors.border.opacity(0.7), lineWidth: 1))
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }
}

struct ReorganizePreviewNodeView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let node: ReorganizePreviewNode
    let depth: Int
    @Binding var toggled: Set<String>

    /// A folder locked on its own starts collapsed, since nothing in it changes.
    private var collapsed: Bool {
        let startsCollapsed = node.lock == "own"
        return toggled.contains(node.id) != startsCollapsed
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            folderRow
            if !collapsed {
                ForEach(node.sites) { site in
                    ReorganizePreviewSiteRow(viewModel: viewModel, site: site, depth: depth + 1)
                }
                ForEach(node.children) { child in
                    ReorganizePreviewNodeView(viewModel: viewModel, node: child, depth: depth + 1, toggled: $toggled)
                }
            }
        }
    }

    private var folderRow: some View {
        let folder = viewModel.folder(node.id)
        let hasContent = !node.sites.isEmpty || !node.children.isEmpty
        let iconSkipped = viewModel.previewIconSkipped(node)
        return HStack(spacing: 0) {
            folderButton(folder: folder, hasContent: hasContent, iconSkipped: iconSkipped)
            // A new icon's ✗ sits at the end of the folder's row, as the web's does.
            if node.icon != nil, let iconId = node.iconId {
                ReorganizeRejectButton(pressed: iconSkipped, label: NBLocalization.text("Skip this icon")) {
                    viewModel.decide(.previewChange(kind: "icon", id: iconId))
                }
                .padding(.trailing, 12)
            }
        }
        .background(ReorganizeColors.wash)
        .overlay(alignment: .top) { Rectangle().fill(ReorganizeColors.line).frame(height: 1) }
        .id(reorganizeCardId(node.id))
    }

    private func folderButton(folder: ReorganizeFolder?, hasContent: Bool, iconSkipped: Bool) -> some View {
        Button {
            guard hasContent else { return }
            if toggled.contains(node.id) { toggled.remove(node.id) } else { toggled.insert(node.id) }
        } label: {
            HStack(spacing: 6) {
                Image(systemName: collapsed ? "chevron.forward" : "chevron.down")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundColor(hasContent ? ReorganizeColors.textQuiet : .clear)
                    .frame(width: 12)
                ReorganizeFolderIconView(folder: folder, proposedSkipped: iconSkipped, size: 16)
                ReorganizeFlow(spacing: 5) {
                    Text(node.name.isEmpty ? ReorganizeWords.topLevel() : node.name)
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(ReorganizeColors.textStrong)
                        .lineLimit(2)
                    if node.isNew {
                        ReorganizeTag(text: ReorganizeWords.previewMark("new_folder"), tone: .green)
                    }
                    if node.icon != nil {
                        ReorganizeTag(text: ReorganizeWords.previewMark(iconSkipped ? "icon_skipped" : "new_icon"), tone: iconSkipped ? .neutral : .green)
                    }
                    if let old = node.renamedFrom {
                        ReorganizeTag(text: ReorganizeWords.previewMark("renamed"), tone: .amber)
                            .accessibilityLabel(ReorganizeWords.previewRenamed(old: old, new: node.name))
                            .help(ReorganizeWords.previewRenamed(old: old, new: node.name))
                    }
                    if node.lock == "own" {
                        ReorganizeTag(text: ReorganizeWords.previewMark("locked"), tone: .lock, systemImage: "lock.fill")
                    } else if node.lock == "inherited" {
                        Image(systemName: "lock.fill")
                            .font(.system(size: 10))
                            .foregroundColor(ReorganizeColors.textQuiet)
                            .accessibilityLabel(ReorganizeWords.previewMark("locked"))
                    }
                }
                Spacer(minLength: 4)
                Text(NBLocalization.formattedCount(node.count))
                    .font(.system(size: 12).monospacedDigit())
                    .foregroundColor(ReorganizeColors.textQuiet)
            }
            .padding(.vertical, 8)
            .padding(.leading, 8 + CGFloat(depth) * 18)
            .padding(.trailing, 12)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

struct ReorganizePreviewSiteRow: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let site: ReorganizePreviewSite
    let depth: Int

    var body: some View {
        let declined = viewModel.previewDeclined(site)
        let suggestedFeed = site.suggested ? viewModel.proposal?.suggestedFeeds[site.feedId] : nil
        HStack(alignment: .center, spacing: 8) {
            ReorganizeSiteIcon(feedId: site.feedId, suggested: suggestedFeed)
            ReorganizeFlow(spacing: 5) {
                Text(suggestedFeed?.title ?? viewModel.siteTitle(site.feedId))
                    .font(.system(size: 13))
                    .foregroundColor(declined ? ReorganizeColors.textQuiet : ReorganizeColors.text)
                    .strikethrough(declined && site.changeKind != "move" && site.changeKind != "moves")
                    .lineLimit(2)
                if site.muted {
                    ReorganizeTag(text: ReorganizeWords.previewMark("muted"), tone: .neutral, systemImage: "speaker.slash.fill")
                }
                if let from = site.from {
                    ReorganizeTag(text: ReorganizeWords.previewFrom(viewModel.folderName(from), copy: site.copy), tone: site.copy ? .purple : .green)
                }
                if site.suggested {
                    ReorganizeTag(text: ReorganizeWords.previewMark("suggested"), tone: .green, systemImage: "safari.fill")
                }
                if let off = site.off {
                    ReorganizeTag(text: ReorganizeWords.previewOff(off.map { $0 ?? ReorganizeWords.topLevel() }), tone: .red)
                }
                if declined, let kind = site.declined ?? site.changeKind.map(declinedKind) {
                    ReorganizeTag(text: ReorganizeWords.previewDeclined(kind), tone: .red)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let kind = site.changeKind, let id = site.changeId {
                ReorganizeRejectButton(pressed: declined, label: ReorganizeWords.previewTurnDownLabel()) {
                    viewModel.decide(.previewChange(kind: kind, id: id))
                }
            }
        }
        .padding(.vertical, 6)
        .padding(.leading, 8 + CGFloat(depth) * 18 + 12)
        .padding(.trailing, 12)
        .background(declined ? ReorganizeColors.redWash : Color.clear)
    }

    /// The declined state a change shows once turned down, before the server says so.
    private func declinedKind(_ change: String) -> String {
        switch change {
        case "add": return "add"
        case "dead": return "dead"
        default: return "move"
        }
    }
}

/// The folders a move's site can be sent to (folder_chooser_options): every choosable folder and the
/// site's own, marked "Keep it here"; the proposal's folder marked "Proposed"; the current one checked.
struct ReorganizeChooserView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let move: ReorganizeMove
    let onDone: () -> Void
    @StateObject private var themeObserver = AskAIThemeObserver()

    var body: some View {
        let options = (viewModel.review?.chooser ?? []).filter { $0.choosable || $0.folderId == move.sourceId }
        let chosenKey = viewModel.chosenKey(move)
        let selectedFolder = move.turnedDown ? move.sourceId : move.destinationId
        NavigationStack {
            List {
                ForEach(options) { option in
                    let checked = chosenKey.map { $0 == option.key } ?? (option.folderId == selectedFolder)
                    Button {
                        viewModel.decide(.chooseFolder(id: move.id, key: option.key))
                        onDone()
                    } label: {
                        HStack(spacing: 8) {
                            ReorganizeFolderIconView(folder: viewModel.folder(option.folderId), size: 16)
                            Text(option.name.isEmpty ? ReorganizeWords.topLevel() : option.name)
                                .font(.system(size: 15, weight: checked ? .semibold : .regular))
                                .foregroundColor(ReorganizeColors.text)
                                .lineLimit(1)
                            if option.isNew {
                                ReorganizeTag(text: NBLocalization.text("New folder"), tone: .green)
                            }
                            if option.folderId == move.proposedId {
                                ReorganizeTag(text: NBLocalization.text("Proposed", context: "a mark in the list of folders a site can be sent to: the folder the AI proposed for it"), tone: .link)
                            }
                            if option.folderId == move.sourceId {
                                ReorganizeTag(text: NBLocalization.text("Keep it here"), tone: .neutral)
                            }
                            Spacer(minLength: 4)
                            if checked {
                                Image(systemName: "checkmark")
                                    .font(.system(size: 14, weight: .semibold))
                                    .foregroundColor(ReorganizeColors.greenSolid)
                            }
                        }
                        .padding(.leading, CGFloat(option.depth) * 18)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .listRowBackground(ReorganizeColors.surface)
                    .accessibilityAddTraits(checked ? .isSelected : [])
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(ReorganizeColors.surface)
            .navigationTitle(String(format: NBLocalization.text("Choose a folder for %@"), viewModel.siteTitle(move.feedId)))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Cancel"), action: onDone)
                }
            }
        }
        .id(themeObserver.themeVersion)
    }
}
