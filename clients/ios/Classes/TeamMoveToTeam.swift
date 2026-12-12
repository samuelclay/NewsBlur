//
//  TeamMoveToTeam.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamMoveToTeam.swift is the Move to team sheet, opened from a folder or site of the person's own for someone who may
/// change the team's folders (TeamMenus.swift). The folder leaves their own feed list and becomes a team folder with
/// its sites, or the site leaves their own folders for a team folder; newsletters and briefing feeds stay their own
/// (apps/team/move_to_team.py). The sheet asks the server what would happen to each site for the folder picked
/// (apps/team/views.py move_to_team_preview), shows it, and moves only when the button is pressed, as the web's
/// reader_move_to_team.js does. Cancel or a swipe down closes it with nothing changed.

/// What the preview says of one site (apps/team/move_to_team.py MovePlan.preview).
struct TeamMovePreviewSite: Equatable, Identifiable {
    let feedId: String
    let title: String
    /// moves, already_in_folder or stays_private.
    let action: String
    /// Why a site stays private, in the server's words.
    let message: String?
    let inTeamFolders: [[String]]
    let alsoLeaves: [[String]]
    var id: String { feedId }
}

struct TeamMovePreview: Equatable {
    let sites: [TeamMovePreviewSite]
    /// Whether any of the folder's folders goes to the team.
    let foldersGo: Bool
    /// A refusal the move would meet, in the server's words, shown with the button off.
    let problem: String?

    /// A preview answer, or nil for a refusal that leaves nothing to show.
    init?(json: Any?) {
        guard let answer = json as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 else { return nil }
        sites = (answer["sites"] as? [[String: Any]] ?? []).compactMap { site in
            guard let feedId = TeamReadStatus.feedKey(site["feed_id"]) else { return nil }
            return TeamMovePreviewSite(feedId: feedId, title: site["feed_title"] as? String ?? "",
                                       action: site["action"] as? String ?? "moves", message: site["message"] as? String,
                                       inTeamFolders: site["in_team_folders"] as? [[String]] ?? [],
                                       alsoLeaves: site["also_leaves"] as? [[String]] ?? [])
        }
        foldersGo = (answer["folders"] as? [[String: Any]] ?? []).contains { $0["team_path"] is [Any] }
        problem = (answer["problem"] as? [String: Any])?["message"] as? String
    }
}

/// How one site's line reads in the sheet (reader_move_to_team.js site_status).
struct TeamMoveSiteStatus: Equatable {
    enum Kind: Equatable {
        case moves
        case alreadyThere
        case staysPrivate
    }

    let kind: Kind
    let label: String
    let symbol: String
    /// The server's reason a site stays private, or the folders of the person's own it also leaves.
    let detail: String?

    static func of(_ site: TeamMovePreviewSite) -> TeamMoveSiteStatus {
        let leaves = site.alsoLeaves.compactMap(\.last)
        let alsoLeaves = leaves.isEmpty ? nil :
            String(format: NBLocalization.text("Also leaves %@"), TeamReadStatus.listNames(leaves))
        switch site.action {
        case "already_in_folder":
            let label = site.inTeamFolders.first?.last.map { String(format: NBLocalization.text("Already in %@"), $0) } ??
                NBLocalization.text("Already in the team folder")
            return TeamMoveSiteStatus(kind: .alreadyThere, label: label, symbol: "person.3.fill", detail: alsoLeaves)
        case "stays_private":
            return TeamMoveSiteStatus(kind: .staysPrivate, label: NBLocalization.text("Stays private"), symbol: "lock.fill",
                                      detail: site.message ?? alsoLeaves)
        default:
            return TeamMoveSiteStatus(kind: .moves, label: NBLocalization.text("Moves"), symbol: "checkmark.circle.fill",
                                      detail: alsoLeaves)
        }
    }
}

/// The requests the sheet makes, so NewsBlurTests can answer them.
@MainActor protocol TeamRequesting: AnyObject {
    /// done hears the answer, or nil when none came.
    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void)
    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void)
    /// A post with list parameters too, each sent as repeated keys, as a folder's user_ids are
    /// (apps/team/views.py _user_ids).
    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void)
    /// A post with a file, sent as a multipart form, as a team folder icon's image is (apps/team/views.py folder_icon).
    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void)
    /// A post that also hears the HTTP status of an answer that wasn't one, so an endpoint an older server lacks (404)
    /// is told from no answer at all (TeamChannelSlack.swift, "Add to Slack").
    func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void)
}

extension TeamRequesting {
    /// A connection that can't tell statuses answers as an ordinary post, with no status.
    func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
        post(path, parameters) { done($0, nil) }
    }

    /// A connection that can't send files sends nothing and answers that nothing came, so the change fails and what it
    /// would have changed stays as it was. AppTeamRequests sends the file.
    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
        done(nil)
    }

    /// A connection that sends no lists, as the test doubles of earlier screens are, sends the rest as an ordinary post.
    /// AppTeamRequests sends the lists.
    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        post(path, parameters, done: done)
    }

    /// A request with no lists or file is an ordinary post.
    func post(_ request: TeamMenuRequest, done: @escaping (Any?) -> Void) {
        if let file = request.file {
            upload(request.path, request.parameters, file: file, done: done)
        } else if request.lists.isEmpty {
            post(request.path, request.parameters, done: done)
        } else {
            post(request.path, request.parameters, lists: request.lists, done: done)
        }
    }
}

/// The app's own connection to the server. An answer that comes after the account changed is dropped.
@MainActor final class AppTeamRequests: TeamRequesting {
    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        request(path, parameters, post: false, done: done)
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        request(path, parameters, post: true, done: done)
    }

    /// AFNetworking sends an array as repeated "name[]" keys, which the server reads (apps/team/views.py _user_ids).
    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        var all: [String: Any] = parameters
        for (name, values) in lists { all[name] = values }
        request(path, all, post: true, done: done)
    }

    /// TeamMoveToTeam.swift sends the file as a multipart form through the app's own connection, so it goes with the
    /// account's session and the same server trust as every other request.
    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
        guard let app = NewsBlurAppDelegate.shared, let host = app.url, let manager = app.networkManager else { return done(nil) }
        let account = app.activeUsername
        manager.post("\(host)\(path)", parameters: parameters, constructingBodyWith: { form in
            form.appendPart(withFileData: file.data, name: file.name, fileName: file.filename, mimeType: file.mimeType)
        }, progress: nil, success: { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(response)
            }
        }, failure: { _, _ in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(nil)
            }
        })
    }

    func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
        guard let app = NewsBlurAppDelegate.shared, let host = app.url else { return done(nil, nil) }
        let account = app.activeUsername
        app.post("\(host)\(path)", parameters: parameters, success: { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(response, nil)
            }
        }, failure: { task, _ in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(nil, (task?.response as? HTTPURLResponse)?.statusCode)
            }
        })
    }

    private func request(_ path: String, _ parameters: [String: Any], post: Bool, done: @escaping (Any?) -> Void) {
        guard let app = NewsBlurAppDelegate.shared, let host = app.url else { return done(nil) }
        let account = app.activeUsername
        let success: (URLSessionDataTask?, Any?) -> Void = { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(response)
            }
        }
        let failure: (URLSessionDataTask?, Error?) -> Void = { _, _ in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(nil)
            }
        }
        if post {
            app.post("\(host)\(path)", parameters: parameters, success: success, failure: failure)
        } else {
            app.get("\(host)\(path)", parameters: parameters, success: success, failure: failure)
        }
    }
}

@MainActor final class TeamMoveToTeamModel: ObservableObject {
    enum Subject: Equatable {
        /// One of the person's own folders, by its titles from their top level down.
        case folder(path: [String])
        case site(feedId: String, title: String)
    }

    enum Choice: Equatable {
        case new
        case existing(TeamFolderEntry)
    }

    static let previewPath = "/team/folders/move_to_team_preview"
    static let movePath = "/team/folders/move_to_team"

    let subject: Subject
    /// The team the sheet moves into, fixed for its life: the name it shows is this team's.
    let teamId: Int
    let teamName: String
    @Published private(set) var destinations: [TeamMenuDestination] = []
    @Published private(set) var choice: Choice
    @Published private(set) var newTitle: String
    @Published private(set) var preview: TeamMovePreview?
    @Published private(set) var loading = false
    @Published private(set) var moving = false
    @Published private(set) var error: String?
    /// How long typing in the new folder's name pauses before its preview is asked for.
    var titleDelay: TimeInterval = 0.35
    /// Heard once the move is made, with the team folder it went into.
    var moved: ((Int?) -> Void)?
    /// Heard when the sheet has nothing left to do: the viewer is no longer on the team or may no longer change it.
    var gone: (() -> Void)?

    private let requests: TeamRequesting
    private var previewedParameters: [String: String]?
    private var sequence = 0
    private var titleWork: DispatchWorkItem?

    init(subject: Subject, teamId: Int, teamName: String, entries: [TeamFolderEntry], requests: TeamRequesting) {
        self.subject = subject
        self.teamId = teamId
        self.teamName = teamName
        self.requests = requests
        if case let .folder(path) = subject {
            choice = .new
            newTitle = path.last ?? ""
        } else {
            choice = .new
            newTitle = ""
        }
        destinations = Self.destinations(entries, folder: isFolder)
        // TeamMoveToTeam.swift: a site starts on the team's top level folder, a folder on a new folder of its name.
        if !isFolder, let first = destinations.first { choice = .existing(first.entry) }
    }

    var isFolder: Bool {
        if case .folder = subject { return true }
        return false
    }

    var name: String {
        switch subject {
        case let .folder(path): return path.last ?? ""
        case let .site(_, title): return title
        }
    }

    /// A team with no folders yet has a top level folder without an id, which a site can go into but a folder can't
    /// join.
    static func destinations(_ entries: [TeamFolderEntry], folder: Bool) -> [TeamMenuDestination] {
        TeamMenus.destinations(entries).filter { $0.entry.id != nil || !folder }
    }

    /// What to move and where, as both endpoints take it.
    func parameters() -> [String: String] {
        var parameters = ["team_id": String(teamId)]
        switch subject {
        case let .folder(path):
            let data = try? JSONSerialization.data(withJSONObject: path, options: [.withoutEscapingSlashes])
            parameters["folder_path"] = data.flatMap { String(data: $0, encoding: .utf8) } ?? "[]"
        case let .site(feedId, _):
            parameters["feed_id"] = feedId
        }
        switch choice {
        case .new:
            parameters["title"] = newTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        case let .existing(entry):
            if let id = entry.id { parameters["to_folder_id"] = String(id) }
        }
        return parameters
    }

    /// The button moves only once the preview for exactly what it would send has come back and shows something that
    /// goes to the team.
    var canMove: Bool {
        guard !moving, !loading, let preview, preview.problem == nil, previewedParameters == parameters() else { return false }
        if choice == .new && newTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return false }
        return preview.sites.contains { $0.action == "moves" } || (isFolder && preview.foldersGo)
    }

    func loadPreview() {
        sequence += 1
        let asked = sequence
        let parameters = parameters()
        loading = true
        error = nil
        requests.get(Self.previewPath, parameters) { [weak self] answer in
            guard let self, asked == self.sequence else { return }
            self.loading = false
            if let preview = TeamMovePreview(json: answer) {
                self.preview = preview
                self.previewedParameters = parameters
            } else {
                self.preview = nil
                self.previewedParameters = nil
                self.error = Self.message(answer)
            }
        }
    }

    func choose(_ choice: Choice) {
        guard !moving, choice != self.choice else { return }
        self.choice = choice
        titleWork?.cancel()
        loadPreview()
    }

    /// The preview on screen no longer describes the name being typed, so it is let go at once, and an answer to a
    /// preview asked for earlier is dropped. A new one is asked for once typing pauses.
    func titleChanged(_ title: String) {
        guard title != newTitle else { return }
        newTitle = title
        preview = nil
        previewedParameters = nil
        sequence += 1
        titleWork?.cancel()
        let work = DispatchWorkItem { [weak self] in self?.loadPreview() }
        titleWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + titleDelay, execute: work)
    }

    func move() {
        guard canMove else { return }
        moving = true
        error = nil
        requests.post(Self.movePath, parameters()) { [weak self] answer in
            guard let self else { return }
            let response = answer as? [String: Any]
            if let response, TeamReadStatus.intValue(response["code"]) == 1 {
                self.moved?(TeamReadStatus.intValue(response["folder_id"]))
            } else {
                self.moving = false
                self.error = Self.message(answer)
            }
        }
    }

    /// The feed list's team keys changed while the sheet is open: the folders it offers follow, a folder picked that
    /// is gone gives way to the first one left, and the preview is asked for again. A viewer no longer on this team
    /// (on no team, or on another one now), or no longer able to change its folders, has nothing left to do here.
    func teamFoldersChanged(_ entries: [TeamFolderEntry], root: TeamFolderEntry?) {
        guard let root, root.canEdit, root.teamId == teamId else {
            sequence += 1
            gone?()
            return
        }
        destinations = Self.destinations(entries, folder: isFolder)
        if case let .existing(entry) = choice {
            let current = entry.isRoot ? destinations.first { $0.entry.isRoot }?.entry : destinations.first { $0.entry.id == entry.id }?.entry
            choice = current.map(Choice.existing) ?? destinations.first.map { Choice.existing($0.entry) } ?? .new
        }
        guard !moving else { return }
        loadPreview()
    }

    func close() {
        sequence += 1
        titleWork?.cancel()
    }

    private static func message(_ answer: Any?) -> String {
        guard let message = (answer as? [String: Any])?["message"] as? String, !message.isEmpty else {
            return TeamMenus.failedMessage
        }
        return message
    }
}

/// Opens the sheet from a menu item.
@MainActor enum TeamMoveToTeamSheet {
    static func present(feedID: String?, folder: String, in context: TeamMenuContext) {
        let team = TeamFeedList.shared
        let app = context.app
        guard let root = team.root, root.canEdit, let teamId = root.teamId else { return }
        let subject: TeamMoveToTeamModel.Subject
        if let feedID {
            subject = .site(feedId: feedID, title: TeamMenuActions.feed(feedID, in: context)?["feed_title"] as? String ?? "")
        } else {
            subject = .folder(path: folder.components(separatedBy: TeamFeedList.nativeSeparator))
        }
        let model = TeamMoveToTeamModel(subject: subject, teamId: teamId, teamName: team.teamName,
                                        entries: team.allEntries, requests: AppTeamRequests())
        let controller = TeamSheetHost(rootView: TeamMoveToTeamView(model: model))
        controller.modalPresentationStyle = .formSheet
        controller.sheetPresentationController?.detents = [.large()]
        controller.sheetPresentationController?.prefersGrabberVisible = true
        let observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil,
                                                              queue: .main) { [weak model] _ in
            MainActor.assumeIsolated {
                model?.teamFoldersChanged(TeamFeedList.shared.allEntries, root: TeamFeedList.shared.root)
            }
        }
        let finish: () -> Void = { [weak controller, weak model] in
            NotificationCenter.default.removeObserver(observer)
            model?.close()
            controller?.dismiss(animated: true)
        }
        model.gone = finish
        model.moved = { folderId in
            finish()
            app.reloadFeedsView(false)
            reveal(folderId: folderId, in: context)
        }
        controller.rootView = TeamMoveToTeamView(model: model, cancel: finish)
        TeamMarkRead.topPresenter()?.present(controller, animated: true)
        model.loadPreview()
    }

    /// Once the feed list has the team's folders again, the folder that took the move is scrolled into view.
    private static func reveal(folderId: Int?, in context: TeamMenuContext) {
        guard let folderId else { return }
        final class Once: @unchecked Sendable {
            var observer: NSObjectProtocol?
        }
        let once = Once()
        once.observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil,
                                                               queue: .main) { _ in
            if let observer = once.observer { NotificationCenter.default.removeObserver(observer) }
            once.observer = nil
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                let app = context.app
                guard let entry = TeamFeedList.shared.entry(withId: folderId),
                      let table = (context.feeds ?? app.feedsViewController)?.feedTitlesTable,
                      let section = (app.dictFoldersArray as? [String])?.firstIndex(of: TeamFeedList.nativeName(entry.path)),
                      section < table.numberOfSections else { return }
                let header = table.rectForHeader(inSection: section)
                if !header.isEmpty { table.scrollRectToVisible(header, animated: true) }
            }
        }
    }
}

struct TeamMoveToTeamView: View {
    @ObservedObject var model: TeamMoveToTeamModel
    var cancel: () -> Void = {}
    @FocusState private var nameFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    intro
                    label(NBLocalization.text("Move it into"))
                    VStack(spacing: 8) {
                        if model.isFolder {
                            newChoice
                            existingChoice
                        } else {
                            existingChoice
                            newChoice
                        }
                    }
                    label(model.isFolder ? NBLocalization.text("Its sites") : NBLocalization.text("The site"))
                    sites
                    if model.isFolder {
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            Image(systemName: "lock.fill").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                            Text(NBLocalization.text("Newsletters and briefing feeds stay in your own feed list. They are never team sites."))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                .foregroundColor(TeamSheetLook.detail)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if let problem = model.error ?? model.preview?.problem {
                        Text(verbatim: problem)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.refusal)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(12)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.rowBackground))
                    }
                }
                .padding(20)
            }
            buttons
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
    }

    private var header: some View {
        HStack(spacing: 10) {
            Image(systemName: "person.3.fill").foregroundColor(TeamSheetLook.accent).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(NBLocalization.text("Move to team"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 18, .headline))
                    .foregroundColor(TeamSheetLook.text)
                Text(verbatim: model.name)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .subheadline))
                    .foregroundColor(TeamSheetLook.detail)
                    .lineLimit(2)
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            Spacer()
        }
        .padding(.horizontal, 20)
        .padding(.top, 20)
        .padding(.bottom, 8)
    }

    private var intro: some View {
        let format = model.isFolder ?
            NBLocalization.text("%@ leaves your own feed list and becomes a team folder, with its sites. Everyone it is shared with gets it, and reading, saving, training and muting there are the team's.") :
            NBLocalization.text("%@ leaves your own folders and goes into a team folder. Reading, saving, training and muting it are the team's from then on.")
        let parts = format.components(separatedBy: "%@")
        let text = parts.count == 2 ?
            Text("\(Text(verbatim: parts[0]))\(Text(verbatim: model.name).bold())\(Text(verbatim: parts[1]))") :
            Text(verbatim: String(format: format, model.name))
        return text
            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
            .foregroundColor(TeamSheetLook.text)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func label(_ text: String) -> some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
            .foregroundColor(TeamSheetLook.detail)
            .accessibilityAddTraits(.isHeader)
    }

    private func radio(_ on: Bool) -> some View {
        Image(systemName: on ? "largecircle.fill.circle" : "circle")
            .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.detail)
            .accessibilityHidden(true)
    }

    private var newChoice: some View {
        let active = model.choice == .new
        return VStack(alignment: .leading, spacing: 8) {
            Button { model.choose(.new) } label: {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    radio(active)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(NBLocalization.text("A new team folder"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                            .foregroundColor(TeamSheetLook.text)
                        Text(verbatim: String(format: NBLocalization.text("Inside %@, with shared read status, for the whole team"), model.teamName))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                            .foregroundColor(TeamSheetLook.detail)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityAddTraits(active ? .isSelected : [])
            if active {
                TextField(NBLocalization.text("Folder name"), text: Binding(get: { model.newTitle }, set: { model.titleChanged($0) }))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 16, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .textInputAutocapitalization(.words)
                    .submitLabel(.done)
                    .focused($nameFocused)
                    .onSubmit { model.move() }
                    .padding(10)
                    .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator))
                    .padding(.leading, 30)
                    .accessibilityLabel(NBLocalization.text("Folder name"))
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
    }

    @ViewBuilder private var existingChoice: some View {
        if !model.destinations.isEmpty {
            let active: Bool = { if case .existing = model.choice { return true } else { return false } }()
            VStack(alignment: .leading, spacing: 4) {
                Button {
                    if let first = model.destinations.first { model.choose(.existing(first.entry)) }
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        radio(active)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(NBLocalization.text("A team folder you already have"))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                                .foregroundColor(TeamSheetLook.text)
                            if !active {
                                Text(verbatim: NBLocalization.plural("%@ team folders", count: NSNumber(value: model.destinations.count)))
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .footnote))
                                    .foregroundColor(TeamSheetLook.detail)
                            }
                        }
                        Spacer(minLength: 0)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(active ? .isSelected : [])
                if active {
                    ForEach(model.destinations, id: \.entry.path) { destination in
                        let picked = model.choice == .existing(destination.entry)
                        Button { model.choose(.existing(destination.entry)) } label: {
                            HStack(spacing: 8) {
                                radio(picked)
                                Image(systemName: destination.entry.isRoot ? "person.3.fill" : "folder")
                                    .foregroundColor(destination.entry.isRoot ? TeamSheetLook.accent : TeamSheetLook.detail)
                                    .accessibilityHidden(true)
                                Text(verbatim: destination.title)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                    .lineLimit(2)
                                Spacer(minLength: 0)
                            }
                            .padding(.leading, 30 + CGFloat(min(destination.depth, 6)) * 16)
                            .padding(.vertical, 6)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(picked ? .isSelected : [])
                    }
                }
            }
            .padding(12)
            .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.rowBackground))
        }
    }

    @ViewBuilder private var sites: some View {
        if let preview = model.preview {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(preview.sites) { site in
                    let status = TeamMoveSiteStatus.of(site)
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: site.title)
                                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                                .lineLimit(2)
                            if let detail = status.detail {
                                Text(verbatim: detail)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        Spacer(minLength: 8)
                        HStack(spacing: 4) {
                            Image(systemName: status.symbol).accessibilityHidden(true)
                            Text(verbatim: status.label)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .footnote))
                        }
                        .foregroundColor(status.kind == .moves ? TeamSheetLook.accent : TeamSheetLook.detail)
                    }
                    .padding(.vertical, 8)
                    .accessibilityElement(children: .combine)
                    Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
                }
            }
        } else if model.loading || model.error == nil {
            ProgressView().frame(maxWidth: .infinity).padding(.vertical, 12)
        }
    }

    private var buttons: some View {
        HStack(spacing: 12) {
            Spacer()
            Button(NBLocalization.text("Cancel")) { cancel() }
                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                .foregroundColor(TeamSheetLook.accent)
                .disabled(model.moving)
            Button { model.move() } label: {
                Text(model.moving ? NBLocalization.text("Moving...") : NBLocalization.text("Move to team"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 10)
                    .background(RoundedRectangle(cornerRadius: 8).fill(Color(TeamFeedListLook.accent)))
                    .opacity(model.canMove ? 1 : 0.45)
            }
            .buttonStyle(.plain)
            .disabled(!model.canMove)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 14)
        .background(TeamSheetLook.background.ignoresSafeArea())
        .overlay(Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5), alignment: .top)
    }
}
