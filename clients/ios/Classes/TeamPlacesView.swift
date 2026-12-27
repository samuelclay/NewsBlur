//
//  TeamPlacesView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamPlacesView.swift implements the Reading together (Step 17 I1–I3) SwiftUI screens and sheets across Light, Warm
/// (Sepia), Gray (Medium), and Dark themes: For you, Must read, Saved by the team (Board columns first + List toggle,
/// Q9), Shared by the team (Q11), While you were out (5 sections + one-line empty state + Dismiss), Assign/Send picker
/// (Q1/Q10), categorized Unicode emoji picker + custom input (Q3), Status sheet (Q2), Must-read acks sheet (Q4),
/// @mention comment composer, shared team note editor (Q8), Mentions & sent notice choices (Q7), and presence / away
/// settings (Q12/Q13).
@MainActor @objcMembers final class TeamPlacesPresenter: NSObject {
    private static func presentSheet<V: View>(_ view: V, from presenter: UIViewController? = nil, detents: [UISheetPresentationController.Detent] = [.large()]) {
        let host = TeamSheetHost(rootView: view)
        if UIDevice.current.userInterfaceIdiom == .phone {
            host.modalPresentationStyle = .pageSheet
            host.sheetPresentationController?.detents = detents
            host.sheetPresentationController?.prefersGrabberVisible = true
        } else {
            host.modalPresentationStyle = .formSheet
            host.preferredContentSize = CGSize(width: 640, height: 740)
        }
        (presenter ?? TeamMarkRead.topPresenter())?.present(host, animated: true)
    }

    static func presentForYou(from presenter: UIViewController? = nil) {
        presentSheet(TeamForYouView(), from: presenter)
    }

    static func presentMustRead(from presenter: UIViewController? = nil) {
        presentSheet(TeamMustReadView(), from: presenter)
    }

    static func presentBoard(tag: String? = nil, from presenter: UIViewController? = nil) {
        presentSheet(TeamBoardView(initialTag: tag), from: presenter)
    }

    static func presentShares(from presenter: UIViewController? = nil) {
        presentSheet(TeamSharesView(), from: presenter)
    }

    static func presentWhileAway(from presenter: UIViewController? = nil) {
        presentSheet(TeamWhileAwayView(), from: presenter)
    }

    static func presentStoryPicker(story: [AnyHashable: Any], handed: Bool, from presenter: UIViewController? = nil) {
        presentSheet(TeamStoryPickerSheet(story: story, handed: handed), from: presenter, detents: [.medium(), .large()])
    }

    static func presentEmojiPicker(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamEmojiPickerSheet(story: story), from: presenter, detents: [.medium(), .large()])
    }

    static func presentStatusSheet(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamStatusSheet(story: story), from: presenter, detents: [.medium()])
    }

    static func presentAcksSheet(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamAcksSheet(story: story), from: presenter, detents: [.medium(), .large()])
    }

    static func presentReadersSheet(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamReadersSheet(story: story), from: presenter, detents: [.medium(), .large()])
    }

    static func presentTranslateSheet(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamStoryTranslateSheet(story: story), from: presenter, detents: [.medium(), .large()])
    }

    static func presentCommentComposer(story: [AnyHashable: Any], editing: TeamStoryComment?, highlight: String?, from presenter: UIViewController? = nil) {
        presentSheet(TeamCommentComposerSheet(story: story, editing: editing, highlight: highlight), from: presenter, detents: [.medium(), .large()])
    }

    static func presentNoteEditor(story: [AnyHashable: Any], from presenter: UIViewController? = nil) {
        presentSheet(TeamNoteEditSheet(story: story), from: presenter, detents: [.medium()])
    }
}

// MARK: - Shared sheet chrome

private struct TeamPlaceShell<Content: View, Trailing: View>: View {
    let title: String
    @Environment(\.dismiss) private var dismiss
    @ViewBuilder let trailing: () -> Trailing
    @ViewBuilder let content: () -> Content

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
                    Button(NBLocalization.text("Done")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    trailing()
                }
            }
        }
    }
}

private struct TeamStoryBriefItem: Identifiable {
    let id: String
    let storyHash: String
    let feedId: String
    let title: String
    let subtitle: String?
    let tag: String?
    let teamStory: TeamStoryState?
    let raw: [String: Any]

    init?(dict: [String: Any], subtitle: String? = nil, tag: String? = nil) {
        guard let hash = dict["story_hash"] as? String, !hash.isEmpty else { return nil }
        self.id = hash
        self.storyHash = hash
        self.feedId = TeamReadStatus.feedKey(dict["story_feed_id"]) ?? ""
        self.title = (dict["story_title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? NBLocalization.text("Untitled story")
        self.subtitle = subtitle
        self.tag = tag
        self.teamStory = TeamStoryState(json: dict["team_story"])
        self.raw = dict
    }
}

private struct TeamStoryBriefRow: View {
    let item: TeamStoryBriefItem
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: item.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                if let subtitle = item.subtitle, !subtitle.isEmpty {
                    Text(verbatim: subtitle)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                        .lineLimit(2)
                }
                if let ts = item.teamStory,
                   let summary = TeamStoryRules.rowSummary(for: ts, members: TeamFeedList.shared.members,
                                                           viewerId: TeamFeedList.shared.viewerId,
                                                           formerNames: TeamFeedList.shared.formerNames) {
                    let line = summary.words.map(\.text).joined(separator: " · ")
                    if !line.isEmpty {
                        Text(verbatim: line)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.accent)
                            .lineLimit(1)
                    }
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }
}

// MARK: - For You (notices + assigned/sent + must read)

struct TeamForYouView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var loading = true
    @State private var notices: [TeamNoticeItem] = []
    @State private var stories: [TeamStoryBriefItem] = []
    @State private var errorText: String?

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("For you")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if loading {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 32)
                    } else if let errorText {
                        Text(verbatim: errorText)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.refusal)
                    } else if notices.isEmpty && stories.isEmpty {
                        Text(verbatim: NBLocalization.text("Nothing waiting for you right now."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 24)
                    } else {
                        if !notices.isEmpty {
                            sectionHeader(NBLocalization.text("Mentions and sent to you"))
                            ForEach(notices) { item in
                                noticeRow(item)
                            }
                        }
                        if !stories.isEmpty {
                            sectionHeader(NBLocalization.text("Assigned and must read"))
                            ForEach(stories) { item in
                                TeamStoryBriefRow(item: item) {
                                    dismiss()
                                    TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
                                }
                            }
                        }
                    }
                }
                .padding(16)
            }
        }
        .onAppear(perform: load)
    }

    private func sectionHeader(_ text: String) -> some View {
        Text(verbatim: text.uppercased())
            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
            .foregroundColor(TeamSheetLook.detail)
            .accessibilityAddTraits(.isHeader)
    }

    private func noticeRow(_ item: TeamNoticeItem) -> some View {
        let actor = TeamStoryRules.personName(item.actorId, members: TeamFeedList.shared.members,
                                              viewerId: TeamFeedList.shared.viewerId,
                                              formerNames: TeamFeedList.shared.formerNames, capitalize: true)
        let prefix: String
        switch item.kind {
        case "mention": prefix = String(format: NBLocalization.text("%@ mentioned you"), actor)
        case "must_read": prefix = String(format: NBLocalization.text("%@ flagged must read"), actor)
        case "handed": prefix = String(format: NBLocalization.text("%@ sent you this"), actor)
        case "keyword_alert": prefix = NBLocalization.text("Keyword alert")
        case "spike_alert": prefix = NBLocalization.text("Keyword spike alert")
        case "broken_feed": prefix = NBLocalization.text("Broken feed alert")
        default: prefix = String(format: NBLocalization.text("%@ assigned this to you"), actor)
        }
        return Button {
            dismiss()
            TeamStoryActions.openStory(feedId: String(item.storyFeedId), storyHash: item.storyHash, title: item.storyTitle)
        } label: {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: prefix)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                    .foregroundColor(TeamSheetLook.accent)
                Text(verbatim: item.storyTitle.isEmpty ? NBLocalization.text("Open story") : item.storyTitle)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                if let text = item.text, !text.isEmpty {
                    Text(verbatim: text)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                        .lineLimit(2)
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }

    private func load() {
        loading = true
        errorText = nil
        let group = DispatchGroup()
        var loadedNotices: [TeamNoticeItem] = []
        var loadedStories: [TeamStoryBriefItem] = []
        var errMsg: String?

        group.enter()
        TeamStoryActions.request(path: "/team/notices", parameters: ["mark_seen": "1"], post: false) { resp, err in
            if let list = resp?["notices"] as? [Any] {
                loadedNotices = list.compactMap { TeamNoticeItem(json: $0) }
            }
            if err == nil { TeamFeedList.shared.setNoticesUnread(0) }
            else if errMsg == nil { errMsg = err }
            group.leave()
        }

        group.enter()
        TeamStoryActions.request(path: "/team/stories/assigned", post: false) { resp, err in
            if let list = resp?["stories"] as? [[String: Any]] {
                loadedStories = list.compactMap { TeamStoryBriefItem(dict: $0) }
            }
            if let err, errMsg == nil { errMsg = err }
            group.leave()
        }

        group.notify(queue: .main) {
            notices = loadedNotices
            stories = loadedStories
            errorText = (notices.isEmpty && stories.isEmpty) ? errMsg : nil
            loading = false
        }
    }
}

// MARK: - Must Read

struct TeamMustReadView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var loading = true
    @State private var stories: [TeamStoryBriefItem] = []
    @State private var errorText: String?

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("Must read")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if loading {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 32)
                    } else if let errorText {
                        Text(verbatim: errorText).foregroundColor(TeamSheetLook.refusal)
                    } else if stories.isEmpty {
                        Text(verbatim: NBLocalization.text("No unacknowledged must-read stories."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 24)
                    } else {
                        ForEach(stories) { item in
                            VStack(alignment: .leading, spacing: 8) {
                                TeamStoryBriefRow(item: item) {
                                    dismiss()
                                    TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
                                }
                                if let ts = item.teamStory,
                                   let mr = TeamStoryRules.mustReadInfo(ts, members: TeamFeedList.shared.members,
                                                                        viewerId: TeamFeedList.shared.viewerId,
                                                                        formerNames: TeamFeedList.shared.formerNames),
                                   !mr.acked {
                                    HStack {
                                        Text(verbatim: mr.countWords)
                                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                            .foregroundColor(TeamSheetLook.detail)
                                        Spacer()
                                        Button(NBLocalization.text("Got it")) {
                                            TeamStoryActions.acknowledgeMustRead(storyHash: item.storyHash) { _ in load() }
                                        }
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                        .foregroundColor(TeamSheetLook.refusal)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 5)
                                        .overlay(RoundedRectangle(cornerRadius: 4).stroke(TeamSheetLook.refusal.opacity(0.65), lineWidth: 1))
                                        .buttonStyle(.plain)
                                    }
                                    .padding(.horizontal, 4)
                                }
                            }
                        }
                    }
                }
                .padding(16)
            }
        }
        .onAppear(perform: load)
    }

    private func load() {
        loading = true
        TeamStoryActions.request(path: "/team/stories/must_read", post: false) { resp, err in
            stories = (resp?["stories"] as? [[String: Any]] ?? []).compactMap { TeamStoryBriefItem(dict: $0) }
            errorText = stories.isEmpty ? err : nil
            loading = false
        }
    }
}

// MARK: - Saved by the Team (Board columns first + List toggle, Q9)

private struct TeamBoardColumn: Identifiable {
    var id: String { tag }
    let tag: String
    let label: String
    var stories: [TeamStoryBriefItem]
}

struct TeamBoardView: View {
    let initialTag: String?
    @Environment(\.dismiss) private var dismiss
    @State private var mode: BoardMode = .board
    @State private var loading = true
    @State private var columns: [TeamBoardColumn] = []
    @State private var errorText: String?

    enum BoardMode: String {
        case board
        case list
    }

    private var allTags: [String] {
        columns.map(\.tag).filter { !$0.isEmpty }
    }

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("Saved by the team")) {
            Picker("", selection: $mode) {
                Text(verbatim: NBLocalization.text("Board")).tag(BoardMode.board)
                Text(verbatim: NBLocalization.text("List")).tag(BoardMode.list)
            }
            .pickerStyle(.segmented)
            .frame(width: 140)
        } content: {
            if loading {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let errorText, columns.allSatisfy({ $0.stories.isEmpty }) {
                Text(verbatim: errorText)
                    .foregroundColor(TeamSheetLook.refusal)
                    .padding(16)
            } else if columns.allSatisfy({ $0.stories.isEmpty }) {
                Text(verbatim: NBLocalization.text("No stories saved by the team yet."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.detail)
                    .padding(24)
            } else if mode == .board {
                boardColumnsView
            } else {
                listModeView
            }
        }
        .onAppear(perform: load)
    }

    private var boardColumnsView: some View {
        ScrollView(.horizontal, showsIndicators: true) {
            HStack(alignment: .top, spacing: 14) {
                ForEach(columns) { col in
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text(verbatim: col.label)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                                .foregroundColor(TeamSheetLook.text)
                            Spacer()
                            Text(verbatim: "\(col.stories.count)")
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                        }
                        .padding(.horizontal, 4)
                        ScrollView {
                            LazyVStack(alignment: .leading, spacing: 8) {
                                ForEach(col.stories) { item in
                                    boardCard(item, currentTag: col.tag)
                                }
                            }
                        }
                    }
                    .padding(10)
                    .frame(width: 280)
                    .frame(maxHeight: .infinity, alignment: .top)
                    .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground.opacity(0.6)))
                    .overlay(RoundedRectangle(cornerRadius: 12).stroke(TeamSheetLook.separator, lineWidth: 1))
                    .dropDestination(for: String.self) { hashes, _ in
                        guard let hash = hashes.first else { return false }
                        moveStory(hash: hash, fromTag: findTag(of: hash), toTag: col.tag)
                        return true
                    }
                }
            }
            .padding(16)
        }
    }

    private func boardCard(_ item: TeamStoryBriefItem, currentTag: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                dismiss()
                TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(verbatim: item.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        .lineLimit(3)
                        .multilineTextAlignment(.leading)
                    if let subtitle = item.subtitle, !subtitle.isEmpty {
                        Text(verbatim: subtitle)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                            .lineLimit(2)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.plain)

            HStack {
                Spacer()
                Menu {
                    ForEach(columns) { dest in
                        if dest.tag != currentTag {
                            Button(dest.label) {
                                moveStory(hash: item.storyHash, fromTag: currentTag, toTag: dest.tag)
                            }
                        }
                    }
                } label: {
                    Label(NBLocalization.text("Move"), systemImage: "arrow.right.arrow.left")
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                        .foregroundColor(TeamSheetLook.accent)
                }
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 9).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 9).stroke(TeamSheetLook.separator, lineWidth: 1))
        .draggable(item.storyHash)
    }

    private var listModeView: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                ForEach(columns) { col in
                    if !col.stories.isEmpty {
                        Text(verbatim: col.label.uppercased())
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 6)
                        ForEach(col.stories) { item in
                            TeamStoryBriefRow(item: item) {
                                dismiss()
                                TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
                            }
                        }
                    }
                }
            }
            .padding(16)
        }
    }

    private func findTag(of hash: String) -> String {
        for col in columns where col.stories.contains(where: { $0.storyHash == hash }) {
            return col.tag
        }
        return ""
    }

    private func moveStory(hash: String, fromTag: String, toTag: String) {
        guard fromTag != toTag else { return }
        var params: [String: Any] = ["story_hash": hash, "to_tag": toTag]
        if !fromTag.isEmpty { params["from_tag"] = fromTag }
        TeamStoryActions.request(path: "/team/board/move", parameters: params, post: true) { resp, _ in
            if let saved = resp?["team_saved"] {
                TeamFeedList.shared.updateTeamSaved(saved)
            }
            load()
        }
    }

    private func load() {
        loading = true
        var params: [String: Any] = ["team": "1", "v": "2"]
        if let initialTag, !initialTag.isEmpty { params["tag"] = initialTag }
        TeamStoryActions.request(path: "/reader/starred_stories", parameters: params, post: false) { resp, err in
            var parsed: [TeamBoardColumn] = []
            if let rawCols = resp?["columns"] as? [[String: Any]] {
                for raw in rawCols {
                    let tag = raw["tag"] as? String ?? ""
                    let label = tag.isEmpty ? NBLocalization.text("No tag") : tag
                    let items = (raw["stories"] as? [[String: Any]] ?? []).compactMap { story -> TeamStoryBriefItem? in
                        let note = (story["user_notes"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                        let by = (story["team_notes_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                        let sub = (note?.isEmpty == false) ? (by != nil ? "\(by!): \(note!)" : note) : nil
                        return TeamStoryBriefItem(dict: story, subtitle: sub, tag: tag)
                    }
                    parsed.append(TeamBoardColumn(tag: tag, label: label, stories: items))
                }
            } else if let rawStories = resp?["stories"] as? [[String: Any]] {
                var grouped: [String: [TeamStoryBriefItem]] = [:]
                for story in rawStories {
                    let tags = (story["user_tags"] as? [String] ?? []).filter { !$0.isEmpty }
                    let primary = tags.first ?? ""
                    if let item = TeamStoryBriefItem(dict: story, subtitle: story["user_notes"] as? String, tag: primary) {
                        grouped[primary, default: []].append(item)
                    }
                }
                for tag in grouped.keys.sorted(by: { a, b in
                    if a.isEmpty { return false }
                    if b.isEmpty { return true }
                    return a.localizedCaseInsensitiveCompare(b) == .orderedAscending
                }) {
                    parsed.append(TeamBoardColumn(tag: tag, label: tag.isEmpty ? NBLocalization.text("No tag") : tag, stories: grouped[tag] ?? []))
                }
            }
            columns = parsed
            errorText = err
            loading = false
        }
    }
}

// MARK: - Shared by the Team (Q11)

struct TeamSharesView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var loading = true
    @State private var items: [TeamStoryBriefItem] = []
    @State private var errorText: String?

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("Shared by the team")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    if loading {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 32)
                    } else if let errorText, items.isEmpty {
                        Text(verbatim: errorText).foregroundColor(TeamSheetLook.refusal)
                    } else if items.isEmpty {
                        Text(verbatim: NBLocalization.text("Nobody on the team has shared stories yet."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 24)
                    } else {
                        ForEach(items) { item in
                            TeamStoryBriefRow(item: item) {
                                dismiss()
                                TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
                            }
                        }
                    }
                }
                .padding(16)
            }
        }
        .onAppear(perform: load)
    }

    private func load() {
        loading = true
        TeamStoryActions.request(path: "/team/shares", post: false) { resp, err in
            let list = resp?["stories"] as? [[String: Any]] ?? []
            items = list.compactMap { story in
                let sharers = (story["shared_by_usernames"] as? [String] ?? []).filter { !$0.isEmpty }
                let comment = (story["shared_comment"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                var parts: [String] = []
                if !sharers.isEmpty {
                    parts.append(String(format: NBLocalization.text("Shared by %@"), TeamReadStatus.listNames(sharers)))
                }
                if let comment, !comment.isEmpty { parts.append(comment) }
                return TeamStoryBriefItem(dict: story, subtitle: parts.joined(separator: " — "))
            }
            errorText = err
            loading = false
        }
    }
}

// MARK: - While You Were Out (5 groups + one-line empty state + Dismiss)

struct TeamWhileAwayView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var loading = true
    @State private var sinceLabel = ""
    @State private var totalReads = 0
    @State private var mustReads: [TeamStoryBriefItem] = []
    @State private var assigned: [TeamStoryBriefItem] = []
    @State private var mentions: [TeamStoryBriefItem] = []
    @State private var reacted: [TeamStoryBriefItem] = []
    @State private var mostRead: [(item: TeamStoryBriefItem, readers: Int)] = []
    @State private var errorText: String?

    private var hasAny: Bool {
        !mustReads.isEmpty || !assigned.isEmpty || !mentions.isEmpty || !reacted.isEmpty || !mostRead.isEmpty
    }

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("While you were out")) {
            Button(NBLocalization.text("Dismiss")) {
                TeamStoryActions.request(path: "/team/while_away/dismiss", post: true) { _, _ in
                    TeamFeedList.shared.setAwaySince(nil)
                    dismiss()
                }
            }
            .foregroundColor(TeamSheetLook.detail)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if loading {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 32)
                    } else if let errorText, !hasAny {
                        Text(verbatim: errorText).foregroundColor(TeamSheetLook.refusal)
                    } else if !hasAny {
                        Text(verbatim: TeamStoryRules.whileAwayEmptyText(sinceLabel: sinceLabel.isEmpty ? NBLocalization.text("you were last here") : sinceLabel, totalReads: totalReads))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 18)
                    } else {
                        if !mustReads.isEmpty { groupSection(NBLocalization.text("Must read"), items: mustReads) }
                        if !assigned.isEmpty { groupSection(NBLocalization.text("Sent and assigned to you"), items: assigned) }
                        if !mentions.isEmpty { groupSection(NBLocalization.text("Mentions"), items: mentions) }
                        if !reacted.isEmpty { groupSection(NBLocalization.text("Team picks"), items: reacted) }
                        if !mostRead.isEmpty {
                            Text(verbatim: NBLocalization.text("Most read by the team").uppercased())
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.detail)
                            let maxReaders = max(1, mostRead.map(\.readers).max() ?? 1)
                            ForEach(mostRead, id: \.item.id) { entry in
                                VStack(alignment: .leading, spacing: 6) {
                                    TeamStoryBriefRow(item: entry.item) {
                                        dismiss()
                                        TeamStoryActions.openStory(feedId: entry.item.feedId, storyHash: entry.item.storyHash, title: entry.item.title)
                                    }
                                    GeometryReader { geo in
                                        RoundedRectangle(cornerRadius: 3)
                                            .fill(TeamSheetLook.accent.opacity(0.6))
                                            .frame(width: max(8, geo.size.width * CGFloat(entry.readers) / CGFloat(maxReaders)), height: 4)
                                    }
                                    .frame(height: 4)
                                    .padding(.horizontal, 4)
                                }
                            }
                        }
                    }
                }
                .padding(16)
            }
        }
        .onAppear(perform: load)
    }

    @ViewBuilder
    private func groupSection(_ title: String, items: [TeamStoryBriefItem]) -> some View {
        Text(verbatim: title.uppercased())
            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
            .foregroundColor(TeamSheetLook.detail)
        ForEach(items) { item in
            TeamStoryBriefRow(item: item) {
                dismiss()
                TeamStoryActions.openStory(feedId: item.feedId, storyHash: item.storyHash, title: item.title)
            }
        }
    }

    private func load() {
        loading = true
        TeamStoryActions.request(path: "/team/while_away", post: false) { resp, err in
            if let ts = TeamReadStatus.intValue(resp?["since"]) {
                let now = Int(Date().timeIntervalSince1970)
                sinceLabel = TeamReadStatus.relativeTime(now - ts)
            }
            mustReads = ((resp?["must_read"] as? [[String: Any]]) ?? (resp?["must_reads"] as? [[String: Any]]) ?? []).compactMap { TeamStoryBriefItem(dict: $0) }
            assigned = (resp?["assigned"] as? [[String: Any]] ?? []).compactMap { TeamStoryBriefItem(dict: $0) }
            mentions = (resp?["mentions"] as? [[String: Any]] ?? []).compactMap { TeamStoryBriefItem(dict: $0) }
            let activityStories = ((resp?["activity"] as? [String: Any])?["stories"] as? [[String: Any]]) ?? (resp?["reacted"] as? [[String: Any]]) ?? []
            reacted = activityStories.compactMap { TeamStoryBriefItem(dict: $0) }
            let readEntries = resp?["reads"] as? [[String: Any]] ?? []
            totalReads = TeamReadStatus.intValue(resp?["total_reads"]) ?? readEntries.reduce(0) { $0 + (TeamReadStatus.intValue($1["count"]) ?? 0) }
            if let rawMost = resp?["most_read"] as? [[String: Any]] {
                mostRead = rawMost.compactMap { dict in
                    let readers = TeamReadStatus.intValue(dict["reader_count"]) ?? (dict["team_reads"] as? [Any])?.count ?? 1
                    let sub = String(format: NBLocalization.text("%d teammates read this"), readers)
                    guard let item = TeamStoryBriefItem(dict: dict, subtitle: sub) else { return nil }
                    return (item, readers)
                }
            } else {
                var byHash: [String: (dict: [String: Any], count: Int)] = [:]
                for entry in readEntries {
                    for st in entry["stories"] as? [[String: Any]] ?? [] {
                        guard let hash = st["story_hash"] as? String else { continue }
                        byHash[hash] = (st, (byHash[hash]?.count ?? 0) + 1)
                    }
                }
                mostRead = byHash.values.sorted { $0.count > $1.count }.compactMap { pair in
                    let sub = String(format: NBLocalization.text("%d teammates read this"), pair.count)
                    guard let item = TeamStoryBriefItem(dict: pair.dict, subtitle: sub) else { return nil }
                    return (item, pair.count)
                }
            }
            errorText = err
            loading = false
        }
    }
}

// MARK: - Assign / Send to a Teammate Sheet (Q1 & Q10)

struct TeamStoryPickerSheet: View {
    let story: [AnyHashable: Any]
    let handed: Bool
    @Environment(\.dismiss) private var dismiss

    @State private var selectedUserId: Int?
    @State private var hasDue: Bool = false
    @State private var dueDate: Date = Date()
    @State private var note: String = ""
    @State private var sending = false
    @State private var errorText: String?

    private var storyHash: String { story["story_hash"] as? String ?? "" }
    private var state: TeamStoryState { TeamStoryState(json: story["team_story"]) ?? TeamStoryState() }
    private var isPrivate: Bool {
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        return !TeamFeedList.shared.isTeamSite(feedId)
    }
    private var candidates: [TeamMember] {
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        return TeamFeedList.shared.siteViewers(feedId: feedId, isPrivate: isPrivate || state.privateStory)
    }

    var body: some View {
        TeamPlaceShell(title: handed ? NBLocalization.text("Send to a teammate") : NBLocalization.text("Assign story")) {
            Button(sending ? NBLocalization.text("Saving...") : (handed ? NBLocalization.text("Send") : NBLocalization.text("Assign"))) {
                submit()
            }
            .disabled(sending || selectedUserId == nil)
            .foregroundColor(TeamSheetLook.accent)
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if isPrivate {
                        Text(verbatim: NBLocalization.text("This story is from your own site. Sending it shares just this story with the teammate you pick — never your site or other stories."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.detail)
                    }

                    Text(verbatim: NBLocalization.text("Teammate").uppercased())
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)

                    VStack(spacing: 6) {
                        ForEach(candidates, id: \.userId) { member in
                            Button {
                                selectedUserId = member.userId
                            } label: {
                                HStack(spacing: 10) {
                                    Text(String(member.username.prefix(1)).uppercased())
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                        .foregroundColor(.white)
                                        .frame(width: 26, height: 26)
                                        .background(Circle().fill(Color(TeamFeedListLook.faceColor(for: member.username))))
                                    Text(verbatim: member.userId == TeamFeedList.shared.viewerId
                                         ? "\(member.username) (\(NBLocalization.text("you")))"
                                         : member.username)
                                        .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                                        .foregroundColor(TeamSheetLook.text)
                                    Spacer()
                                    if selectedUserId == member.userId {
                                        Image(systemName: "checkmark").foregroundColor(TeamSheetLook.accent)
                                    }
                                }
                                .padding(10)
                                .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    if !handed {
                        Toggle(NBLocalization.text("Set a due date"), isOn: $hasDue)
                            .tint(TeamSheetLook.accent)
                            .foregroundColor(TeamSheetLook.text)
                        if hasDue {
                            HStack(spacing: 8) {
                                dueChip(NBLocalization.text("Today"), days: 0)
                                dueChip(NBLocalization.text("Tomorrow"), days: 1)
                                dueChip(NBLocalization.text("Next week"), days: 7)
                            }
                            DatePicker(NBLocalization.text("Due"), selection: $dueDate, displayedComponents: .date)
                                .datePickerStyle(.compact)
                                .foregroundColor(TeamSheetLook.text)
                        }
                    }

                    Text(verbatim: NBLocalization.text("Note (optional)").uppercased())
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                    TextField(NBLocalization.text("Add a short note…"), text: $note)
                        .padding(10)
                        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                        .foregroundColor(TeamSheetLook.text)

                    if state.assignee != nil && !handed {
                        Button(role: .destructive) {
                            sending = true
                            TeamStoryActions.assign(storyHash: storyHash, assigneeId: nil, due: nil, note: nil, handed: false) { err in
                                sending = false
                                if let err { errorText = err } else { dismiss() }
                            }
                        } label: {
                            Text(verbatim: NBLocalization.text("Clear assignment"))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                                .foregroundColor(TeamSheetLook.refusal)
                        }
                        .padding(.top, 4)
                    }

                    if let errorText {
                        Text(verbatim: errorText)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.refusal)
                    }
                }
                .padding(16)
            }
        }
        .onAppear {
            if !handed {
                selectedUserId = state.assignee
                note = state.note ?? ""
                if let due = state.due, !due.isEmpty {
                    hasDue = true
                    let parts = due.split(separator: "-")
                    if parts.count == 3, let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2]),
                       let parsed = Calendar.current.date(from: DateComponents(year: y, month: m, day: d)) {
                        dueDate = parsed
                    }
                }
            }
        }
    }

    private func dueChip(_ title: String, days: Int) -> some View {
        Button(title) {
            if let d = Calendar.current.date(byAdding: .day, value: days, to: Date()) {
                dueDate = d
            }
        }
        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
        .foregroundColor(TeamSheetLook.accent)
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(Capsule().fill(TeamSheetLook.accent.opacity(0.12)))
        .buttonStyle(.plain)
    }

    private func submit() {
        guard let uid = selectedUserId else { return }
        sending = true
        errorText = nil
        let dueStr = (!handed && hasDue) ? TeamStoryRules.localYMD(dueDate) : nil
        let trimmedNote = note.trimmingCharacters(in: .whitespacesAndNewlines)
        TeamStoryActions.assign(storyHash: storyHash, assigneeId: uid, due: dueStr,
                                note: trimmedNote.isEmpty ? nil : trimmedNote, handed: handed) { err in
            sending = false
            if let err { errorText = err } else { dismiss() }
        }
    }
}

// MARK: - Emoji Picker Sheet (Q3: any single Unicode emoji + quick picks + categorized grid)

struct TeamEmojiPickerSheet: View {
    let story: [AnyHashable: Any]
    @Environment(\.dismiss) private var dismiss
    @State private var customEmoji = ""
    @State private var errorText: String?

    private var storyHash: String { story["story_hash"] as? String ?? "" }

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("React")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    // Quick picks
                    HStack(spacing: 10) {
                        ForEach(TeamStoryRules.quickReactions, id: \.self) { emoji in
                            Button { pick(emoji) } label: {
                                Text(emoji).font(.system(size: 26))
                                    .frame(width: 44, height: 44)
                                    .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    // Custom single Unicode emoji input (Q3)
                    HStack(spacing: 8) {
                        TextField(NBLocalization.text("Type any emoji…"), text: $customEmoji)
                            .padding(10)
                            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                            .foregroundColor(TeamSheetLook.text)
                        Button(NBLocalization.text("Use")) {
                            let trimmed = customEmoji.trimmingCharacters(in: .whitespacesAndNewlines)
                            guard !trimmed.isEmpty, trimmed.count == 1 else {
                                errorText = NBLocalization.text("Enter a single emoji.")
                                return
                            }
                            pick(trimmed)
                        }
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.onAccent)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 10)
                        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.accent))
                        .buttonStyle(.plain)
                    }

                    if let errorText {
                        Text(verbatim: errorText)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.refusal)
                    }

                    // Categorized Unicode emoji grid
                    ForEach(TeamStoryRules.emojiGroups) { group in
                        Text(verbatim: group.label.uppercased())
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 42), spacing: 6)], spacing: 6) {
                            ForEach(group.emojis, id: \.self) { emoji in
                                Button { pick(emoji) } label: {
                                    Text(emoji).font(.system(size: 24))
                                        .frame(width: 42, height: 42)
                                        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }
                .padding(16)
            }
        }
    }

    private func pick(_ emoji: String) {
        TeamStoryActions.toggleReaction(storyHash: storyHash, emoji: emoji) { err in
            if let err { errorText = err } else { dismiss() }
        }
    }
}

// MARK: - Status Sheet (Q2)

struct TeamStatusSheet: View {
    let story: [AnyHashable: Any]
    @Environment(\.dismiss) private var dismiss
    @State private var busy = false

    private var storyHash: String { story["story_hash"] as? String ?? "" }
    private var currentStatus: String { TeamStoryState(json: story["team_story"])?.status ?? "new" }

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("Story status")) {
            EmptyView()
        } content: {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(TeamStoryRules.statuses, id: \.self) { status in
                    Button {
                        busy = true
                        TeamStoryActions.setStatus(storyHash: storyHash, status: status) { _ in
                            busy = false
                            dismiss()
                        }
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(verbatim: TeamStoryRules.statusLabel(status))
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                Text(verbatim: TeamStoryRules.statusHint(status))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.detail)
                            }
                            Spacer()
                            if currentStatus == status {
                                Image(systemName: "checkmark").foregroundColor(TeamSheetLook.accent)
                            }
                        }
                        .padding(12)
                        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
                    }
                    .disabled(busy)
                    .buttonStyle(.plain)
                }
                Spacer()
            }
            .padding(16)
        }
    }
}

// MARK: - Must-Read Acks Sheet (Q4)

struct TeamAcksSheet: View {
    let story: [AnyHashable: Any]
    @Environment(\.dismiss) private var dismiss

    private var state: TeamStoryState { TeamStoryState(json: story["team_story"]) ?? TeamStoryState() }

    var body: some View {
        let team = TeamFeedList.shared
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        let viewers = team.siteViewers(feedId: feedId, isPrivate: state.privateStory).map(\.userId)
        let info = TeamStoryRules.mustReadInfo(state, members: team.members, viewerId: team.viewerId,
                                               formerNames: team.formerNames, siteViewerIds: viewers)
        let acks = state.mustRead?.acks ?? []

        TeamPlaceShell(title: NBLocalization.text("Must read")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if let info {
                        Text(verbatim: info.countWords)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .headline))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    if !acks.isEmpty {
                        Text(verbatim: NBLocalization.text("Got it").uppercased())
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        ForEach(acks, id: \.userId) { ack in
                            let name = TeamStoryRules.personName(ack.userId, members: team.members,
                                                                 viewerId: team.viewerId,
                                                                 formerNames: team.formerNames, capitalize: true)
                            HStack {
                                Image(systemName: "checkmark.circle.fill").foregroundColor(.green)
                                Text(verbatim: name).foregroundColor(TeamSheetLook.text)
                                Spacer()
                                if let at = ack.at {
                                    Text(verbatim: TeamReadStatus.relativeTime(Int(Date().timeIntervalSince1970) - at))
                                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                        .foregroundColor(TeamSheetLook.detail)
                                }
                            }
                            .padding(10)
                            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                        }
                    }
                    if let waiting = info?.waitingIds, !waiting.isEmpty {
                        Text(verbatim: NBLocalization.text("Still waiting on").uppercased())
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        ForEach(waiting, id: \.self) { uid in
                            let name = TeamStoryRules.personName(uid, members: team.members,
                                                                 viewerId: team.viewerId,
                                                                 formerNames: team.formerNames, capitalize: true)
                            HStack {
                                Image(systemName: "clock").foregroundColor(TeamSheetLook.detail)
                                Text(verbatim: name).foregroundColor(TeamSheetLook.detail)
                                Spacer()
                            }
                            .padding(10)
                            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                        }
                    }
                }
                .padding(16)
            }
        }
    }
}

// MARK: - Read By Sheet (S10 quiet action-line detail)

struct TeamReadersSheet: View {
    let story: [AnyHashable: Any]

    var body: some View {
        let team = TeamFeedList.shared
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        let mode = feedId.flatMap { team.readMode($0) ?? team.siteMode($0) }
        let receivers = feedId.flatMap { team.siteReceivers[$0] }
        let entries = TeamReadStatus.readByLine(
            story["team_reads"],
            members: team.members,
            viewerId: team.viewerId,
            now: Int(Date().timeIntervalSince1970),
            formerNames: team.formerNames,
            mode: mode,
            receivers: receivers
        )

        TeamPlaceShell(title: NBLocalization.text("Read by")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 8) {
                    if entries.isEmpty {
                        Text(verbatim: NBLocalization.text("Nobody on the team has read this yet."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.detail)
                            .padding(.top, 16)
                    } else {
                        ForEach(entries, id: \.reader.userId) { entry in
                            HStack(spacing: 10) {
                                let initial = String(entry.reader.name.prefix(1)).uppercased()
                                Text(verbatim: initial)
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption))
                                    .foregroundColor(.white)
                                    .frame(width: 24, height: 24)
                                    .background(Circle().fill(Color(TeamFeedListLook.faceColor(for: entry.reader.member?.username ?? entry.reader.name))))
                                    .accessibilityHidden(true)
                                Text(verbatim: entry.reader.name)
                                    .font(TeamSheetLook.font(entry.reader.isFormer ? "WhitneySSm-Book" : "WhitneySSm-Medium", 15, .body))
                                    .italic(entry.reader.isFormer)
                                    .foregroundColor(TeamSheetLook.text)
                                Spacer()
                                Text(verbatim: entry.when)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                            }
                            .padding(.vertical, 8)
                            .padding(.horizontal, 12)
                            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                        }
                    }
                }
                .padding(16)
            }
        }
    }
}

// MARK: - Story Translate Sheet (S10 action-line team-cached translation)

struct TeamStoryTranslateSheet: View {
    let story: [AnyHashable: Any]
    @StateObject private var model = TeamSearchAIModel(requests: AppTeamRequests())
    @State private var targetLanguage = "es"

    private var storyHash: String { story["story_hash"] as? String ?? "" }
    private var feedId: Int? { TeamReadStatus.intValue(story["story_feed_id"]) }
    private var teamId: Int? { TeamFeedList.shared.root?.teamId }
    private var languages: [TeamTranslationLanguage] {
        model.translationLanguages.isEmpty ? TeamSearchAIRules.supportedLanguages : model.translationLanguages
    }

    var body: some View {
        TeamPlaceShell(title: NBLocalization.text("Translate")) {
            EmptyView()
        } content: {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if let title = story["story_title"] as? String, !title.isEmpty {
                        Text(verbatim: title)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .headline))
                            .foregroundColor(TeamSheetLook.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    HStack(spacing: 10) {
                        Picker(NBLocalization.text("Target language"), selection: $targetLanguage) {
                            ForEach(languages) { lang in
                                Text(verbatim: "\(lang.name) (\(lang.code))").tag(lang.code)
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)

                        Spacer()

                        Button(model.translating ? NBLocalization.text("Translating...") : NBLocalization.text("Translate")) {
                            model.translateStory(storyHash: storyHash, targetLanguage: targetLanguage, feedId: feedId, force: false)
                        }
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                        .foregroundColor(TeamSheetLook.onAccent)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 7)
                        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.accent))
                        .disabled(model.translating || storyHash.isEmpty || teamId == nil)
                        .buttonStyle(.plain)
                    }

                    if !model.storyTranslations.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(verbatim: NBLocalization.text("Cached team translations").uppercased())
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                .foregroundColor(TeamSheetLook.detail)
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 6) {
                                    ForEach(model.storyTranslations) { tr in
                                        let selected = model.activeTranslation?.id == tr.id
                                        Button {
                                            targetLanguage = tr.targetLanguage
                                            model.selectTranslation(tr)
                                        } label: {
                                            Text(verbatim: tr.targetLanguageName)
                                                .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 13, .footnote))
                                                .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                                .padding(.horizontal, 10)
                                                .padding(.vertical, 5)
                                                .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                                                .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                            }
                        }
                    }

                    if model.translateLoading && model.activeTranslation == nil {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 12)
                    }

                    if let error = model.translateError {
                        Text(verbatim: error)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.refusal)
                    }

                    if let translation = model.activeTranslation {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack(spacing: 8) {
                                Text(verbatim: translation.targetLanguageName)
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                    .foregroundColor(TeamSheetLook.accent)
                                if translation.cached {
                                    Text(verbatim: NBLocalization.text("Cached for team"))
                                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                        .foregroundColor(TeamSheetLook.detail)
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
                        .padding(.top, 10)
                        .overlay(alignment: .top) {
                            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
                        }
                    }
                }
                .padding(16)
            }
        }
        .onAppear {
            if let teamId {
                model.loadTranslations(teamId: teamId, storyHash: storyHash)
            }
        }
    }
}

// MARK: - Comment Composer Sheet with @mention autocomplete

struct TeamCommentComposerSheet: View {
    let story: [AnyHashable: Any]
    let editing: TeamStoryComment?
    let highlight: String?
    @Environment(\.dismiss) private var dismiss

    @State private var text: String = ""
    @State private var sending = false
    @State private var errorText: String?

    private var storyHash: String { story["story_hash"] as? String ?? "" }
    private var offeredMembers: [TeamMember] {
        let feedId = TeamReadStatus.feedKey(story["story_feed_id"])
        let state = TeamStoryState(json: story["team_story"])
        return TeamFeedList.shared.siteViewers(feedId: feedId, isPrivate: state?.privateStory == true)
    }

    private var mentionSuggestions: [TeamMember] {
        guard let q = TeamStoryRules.activeMentionQuery(in: text) else { return [] }
        let needle = q.query.lowercased()
        return offeredMembers.filter { needle.isEmpty || $0.username.lowercased().contains(needle) }
    }

    var body: some View {
        TeamPlaceShell(title: editing == nil ? NBLocalization.text("Team comment") : NBLocalization.text("Edit comment")) {
            Button(sending ? NBLocalization.text("Saving...") : NBLocalization.text("Post")) {
                submit()
            }
            .disabled(sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            .foregroundColor(TeamSheetLook.accent)
        } content: {
            VStack(alignment: .leading, spacing: 10) {
                if let highlight, !highlight.isEmpty {
                    Text(verbatim: "“\(highlight)”")
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.yellow.opacity(0.18)))
                }

                TextEditor(text: $text)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .scrollContentBackground(.hidden)
                    .padding(8)
                    .frame(minHeight: 120)
                    .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))

                if !mentionSuggestions.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(mentionSuggestions, id: \.userId) { member in
                                Button("@\(member.username)") {
                                    insertMention(member.username)
                                }
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                                .foregroundColor(TeamSheetLook.accent)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 6)
                                .background(Capsule().fill(TeamSheetLook.accent.opacity(0.14)))
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }

                Text(verbatim: NBLocalization.text("Type @ to mention a teammate."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)

                if let errorText {
                    Text(verbatim: errorText)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.refusal)
                }
                Spacer()
            }
            .padding(16)
        }
        .onAppear {
            if let editing { text = editing.text }
        }
    }

    private func insertMention(_ username: String) {
        guard let q = TeamStoryRules.activeMentionQuery(in: text) else { return }
        let prefix = String(text.prefix(q.start))
        text = "\(prefix)@\(username) "
    }

    private func submit() {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let mentions = TeamStoryRules.extractMentionIds(from: trimmed, offeredMembers: offeredMembers,
                                                        viewerId: TeamFeedList.shared.viewerId)
        sending = true
        errorText = nil
        if let editing {
            TeamStoryActions.editComment(storyHash: storyHash, commentId: editing.id, text: trimmed, mentions: mentions) { err in
                sending = false
                if let err { errorText = err } else { dismiss() }
            }
        } else {
            TeamStoryActions.addComment(storyHash: storyHash, text: trimmed, highlight: highlight, mentions: mentions) { err in
                sending = false
                if let err { errorText = err } else { dismiss() }
            }
        }
    }
}

// MARK: - Shared Team Note Sheet (Q8)

struct TeamNoteEditSheet: View {
    let story: [AnyHashable: Any]
    @Environment(\.dismiss) private var dismiss
    @State private var noteText = ""
    @State private var saving = false
    @State private var errorText: String?

    var body: some View {
        let notesBy = (story["team_notes_by"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        TeamPlaceShell(title: NBLocalization.text("Team note")) {
            Button(saving ? NBLocalization.text("Saving...") : NBLocalization.text("Save")) {
                saving = true
                errorText = nil
                TeamStoryActions.saveTeamNote(story: story, note: noteText.trimmingCharacters(in: .whitespacesAndNewlines)) { err in
                    saving = false
                    if let err { errorText = err } else { dismiss() }
                }
            }
            .disabled(saving)
            .foregroundColor(TeamSheetLook.accent)
        } content: {
            VStack(alignment: .leading, spacing: 10) {
                if !notesBy.isEmpty {
                    Text(verbatim: String(format: NBLocalization.text("Last edited by %@."), notesBy))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                        .foregroundColor(TeamSheetLook.detail)
                }
                TextEditor(text: $noteText)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .scrollContentBackground(.hidden)
                    .padding(8)
                    .frame(minHeight: 140)
                    .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
                if let errorText {
                    Text(verbatim: errorText).foregroundColor(TeamSheetLook.refusal)
                }
                Spacer()
            }
            .padding(16)
        }
        .onAppear {
            noteText = story["user_notes"] as? String ?? ""
        }
    }
}

// MARK: - Notice Choices Block in "From your team" (Q7: Phone/Browser/Email all ON by default)

struct TeamNoticeChoicesBlock: View {
    @State private var choices = TeamNoticeChoices.defaults
    @State private var loaded = false
    @State private var saving = false
    @State private var savedFlash = false
    @State private var errorText: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(verbatim: NBLocalization.text("Mentions and stories sent to you"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                if saving {
                    Text(verbatim: NBLocalization.text("Saving..."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                } else if savedFlash {
                    Text(verbatim: NBLocalization.text("Saved"))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                }
            }
            Text(verbatim: NBLocalization.text("Mentions, stories sent or assigned to you, and must-read flags."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: 8) {
                channelChip("ios", on: choices.phone) { toggle(phone: !choices.phone) }
                channelChip("web", on: choices.browser) { toggle(browser: !choices.browser) }
                channelChip("email", on: choices.email) { toggle(email: !choices.email) }
            }

            if let errorText {
                Text(verbatim: errorText)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.refusal)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(TeamSheetLook.separator, lineWidth: 1))
        .onAppear {
            guard !loaded else { return }
            loaded = true
            TeamStoryActions.request(path: "/team/notices/choices", post: false) { resp, _ in
                if let raw = resp?["choices"] as? [String: Any] {
                    choices = TeamNoticeChoices(json: raw)
                }
            }
        }
    }

    private func channelChip(_ channel: String, on: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: TeamNotifyChannelSymbol.of(channel))
                    .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: TeamNotifyRules.channelName(channel))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                    .foregroundColor(on ? TeamSheetLook.text : TeamSheetLook.detail)
                    .strikethrough(!on, color: TeamSheetLook.detail)
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 6)
            .background(Capsule().fill(on ? TeamSheetLook.accent.opacity(0.12) : TeamSheetLook.background))
            .overlay(Capsule().strokeBorder(on ? TeamSheetLook.accent : TeamSheetLook.separator,
                                            style: StrokeStyle(lineWidth: on ? 1.5 : 1, dash: on ? [] : [4, 3])))
        }
        .buttonStyle(.plain)
    }

    private func toggle(phone: Bool? = nil, browser: Bool? = nil, email: Bool? = nil) {
        let next = TeamNoticeChoices(phone: phone ?? choices.phone,
                                     browser: browser ?? choices.browser,
                                     email: email ?? choices.email)
        let prev = choices
        choices = next
        saving = true
        errorText = nil
        TeamStoryActions.request(path: "/team/notices/choices", parameters: [
            "phone": next.phone ? "1" : "0",
            "browser": next.browser ? "1" : "0",
            "email": next.email ? "1" : "0",
        ], post: true) { resp, err in
            saving = false
            if let err {
                choices = prev
                errorText = err
            } else {
                if let raw = resp?["choices"] as? [String: Any] {
                    choices = TeamNoticeChoices(json: raw)
                }
                savedFlash = true
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { savedFlash = false }
            }
        }
    }
}

// MARK: - Reading Together Settings Group in Team Dialog Members Tab (Q12 & Q13)

struct TeamReadingSettingsGroup: View {
    @State private var showPresence: Bool = !TeamFeedList.shared.teamPresenceHidden
    @State private var awayHours: Int = TeamFeedList.shared.teamAwayHours
    @State private var errorText: String?

    private let hourOptions = [4, 8, 12, 24, 48]

    var body: some View {
        TeamGroup(title: NBLocalization.text("Reading together")) {
            // Places shortcuts
            TeamRow(title: NBLocalization.text("Team places")) {
                VStack(alignment: .leading, spacing: 8) {
                    placeButton(NBLocalization.text("For you"), symbol: "tray.fill",
                                badge: TeamFeedList.shared.teamNoticesUnread) {
                        TeamPlacesPresenter.presentForYou()
                    }
                    placeButton(NBLocalization.text("Saved by the team"), symbol: "rectangle.split.3x1.fill",
                                badge: TeamFeedList.shared.teamSaved.total) {
                        TeamPlacesPresenter.presentBoard()
                    }
                    placeButton(NBLocalization.text("Shared by the team"), symbol: "bubble.left.and.bubble.right.fill", badge: 0) {
                        TeamPlacesPresenter.presentShares()
                    }
                    placeButton(NBLocalization.text("While you were out"), symbol: "clock.arrow.circlepath", badge: 0) {
                        TeamPlacesPresenter.presentWhileAway()
                    }
                }
            }
            TeamRowDivider()
            // Presence opt-out (Q12)
            TeamRow(title: NBLocalization.text("Where you're reading"),
                    text: NBLocalization.text("Show teammates which shared team folder you're reading right now.")) {
                Toggle(NBLocalization.text("Show where I'm reading"), isOn: Binding(
                    get: { showPresence },
                    set: { next in
                        showPresence = next
                        TeamFeedList.shared.setPresenceHidden(!next)
                        TeamStoryActions.request(path: "/team/presence",
                                                 parameters: ["hidden": next ? "0" : "1"],
                                                 post: true) { _, err in
                            errorText = err
                        }
                    }
                ))
                .tint(TeamSheetLook.accent)
                .foregroundColor(TeamSheetLook.text)
            }
            TeamRowDivider()
            // While you were out threshold (Q13)
            TeamRow(title: NBLocalization.text("While you were out"),
                    text: NBLocalization.text("Show a catch-up card after you've been away this long.")) {
                HStack(spacing: 6) {
                    ForEach(hourOptions, id: \.self) { hours in
                        Button(String(format: NBLocalization.text("%dh"), hours)) {
                            awayHours = hours
                            TeamFeedList.shared.setAwayHours(hours)
                            TeamStoryActions.request(path: "/team/while_away/settings",
                                                     parameters: ["away_hours": hours],
                                                     post: true) { _, err in
                                errorText = err
                            }
                        }
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                        .foregroundColor(awayHours == hours ? TeamSheetLook.onAccent : TeamSheetLook.text)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(Capsule().fill(awayHours == hours ? TeamSheetLook.accent : TeamSheetLook.background))
                        .overlay(Capsule().stroke(TeamSheetLook.separator, lineWidth: 1))
                        .buttonStyle(.plain)
                    }
                }
                if let errorText {
                    Text(verbatim: errorText)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.refusal)
                }
            }
        }
    }

    private func placeButton(_ title: String, symbol: String, badge: Int, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Image(systemName: symbol).foregroundColor(TeamSheetLook.accent).frame(width: 18)
                Text(verbatim: title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                Spacer()
                if badge > 0 {
                    Text(verbatim: "\(badge)")
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.onAccent)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(TeamSheetLook.accent))
                }
                Image(systemName: "chevron.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(TeamSheetLook.detail)
            }
            .padding(.vertical, 4)
        }
        .buttonStyle(.plain)
    }
}
