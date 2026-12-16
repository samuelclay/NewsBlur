//
//  TeamFoldersView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamFoldersView.swift: the team dialog's Folders tab, the team's folders as a list stepped in under the folder each
/// is inside, and a folder's settings, which open in place with a way back to the list, or to Coverage when they were
/// opened from there (reader_team.js make_folder_list, make_folder_settings). TeamFoldersModel reads the folders (GET
/// /team/folders) and Coverage (GET /team/coverage, drawn by TeamCoverageView.swift), sends each change to its own
/// endpoint and draws the folders the server answers with. What the viewer may press comes from the listing's can_edit,
/// never the role, since a member may or may not edit as the team's one setting says. The rules are in
/// TeamFolders.swift and TeamCoverage.swift.

/// What a control shows while its change is out.
enum TeamFolderPending: Equatable {
    case audience([Int]?)
    case assignees([Int])
    case readMode(String)
    case parent(Int?)
    case days(Int)
    /// The icon chosen, nil for the plain one.
    case icon(TeamFolderIcon?)
}

/// The field a new folder's name was typed in: the list's New folder, or New folder inside in a folder's settings,
/// whose top level folder's form makes it in the top level folder just as the list's does.
enum TeamNewFolderForm: Equatable {
    case list, settings
}

/// The folder whose settings are open, nil for the top level folder, and whether Coverage opened them. siteId is the
/// site whose own notifications are open inside them (TeamRuleEditorView.swift), notify says to show their
/// Notifications group, and fromNotifications that the Notifications tab's rules list opened them.
struct TeamOpenFolder: Equatable {
    let folderId: Int?
    let fromCoverage: Bool
    var siteId: Int? = nil
    var notify = false
    var fromNotifications = false
}

/// What is asked before a change that takes something from teammates: narrowing who gets a folder when assignments
/// end, a read mode switch, deleting a folder and taking a site out of one.
struct TeamFolderQuestion: Identifiable, Equatable {
    let title: String
    let message: String?
    let button: String
    let destructive: Bool
    let change: TeamFolderSettingChange

    var id: String { change.key }
}

/// How Coverage is arranged: the grid of teammates against folders where the sheet is wide, and the lists by folder
/// and by person everywhere.
enum TeamCoverageArrangement: String, Equatable {
    case grid, folder, person
}

@MainActor final class TeamFoldersModel: ObservableObject {
    @Published private(set) var listing: TeamFolderListing?
    @Published private(set) var listingError: String?
    @Published private(set) var coverage: TeamCoverage?
    @Published private(set) var coverageError: String?
    @Published private(set) var busy: Set<String> = []
    @Published private(set) var errors: [String: String] = [:]
    @Published private(set) var pending: [String: TeamFolderPending] = [:]
    @Published private(set) var opened: TeamOpenFolder?
    /// Said once on the list when the folder whose settings were open is gone.
    @Published private(set) var goneNotice: String?
    @Published var question: TeamFolderQuestion?
    @Published var newFolderOpen = false
    @Published var newFolderTitle = ""
    @Published var subfolderTitle = ""
    @Published var titleDraft = ""
    @Published var siteDraft = ""
    /// The arrangement picked, nil for the one the sheet's width suits.
    @Published var arrangement: TeamCoverageArrangement?
    /// The folder, by its key, or the teammate whose assignment chips are open in Coverage's lists.
    @Published var assigningFolder: String?
    @Published var assigningPerson: Int?

    weak var dialog: TeamDialogModel?
    /// What the app does after a change went through, or a refusal said the folder or site is gone: the feed list is
    /// read again (TeamDialogPresenter).
    var after: ((TeamFolderSettingChange) -> Void)?
    let requests: TeamRequesting
    let viewer: TeamDialogViewer

    private var opening: TeamOpenFolder?
    private var showing: TeamDialogTab?
    private var listingSent = 0
    private var coverageSent = 0
    private var changesSent = 0
    private var changesOut = 0
    private var overlapped = false
    private var listingStale = true
    private var coverageStale = true
    private var listingAfterChanges = false
    private var coverageAfterChanges = false
    /// The field each folder being made was typed in, by its change's key, so that field is the one cleared.
    private var makingFrom: [String: TeamNewFolderForm] = [:]

    /// opening is the folder whose settings the dialog opens on, once the folders are in, at its Notifications group
    /// when notify says so, or at the own notifications of its site openingSite.
    init(requests: TeamRequesting, viewer: TeamDialogViewer, opening: Int?, openingSite: Int? = nil, notify: Bool = false) {
        self.requests = requests
        self.viewer = viewer
        self.opening = opening.map { TeamOpenFolder(folderId: $0, fromCoverage: false, siteId: openingSite, notify: notify) }
    }

    var team: TeamDialogTeam? { dialog?.team }

    var viewerId: Int? {
        viewer.userId ?? listing?.members.first { $0.username == viewer.username }?.userId
    }

    func controls(_ folder: TeamListedFolder?) -> TeamFolderControls {
        guard let listing else { return TeamFolderControls() }
        return TeamFolderRules.controls(listing, folder, teamActive: team?.isActive ?? true)
    }

    // MARK: - What a control shows

    func shownAudience(_ folder: TeamListedFolder) -> [Int]? {
        if case let .audience(audience) = pending["audience:" + folder.key] { return audience }
        return folder.audience
    }

    func shownAssignees(key: String, saved: [Int]) -> [Int] {
        if case let .assignees(list) = pending["assignees:" + key] { return list }
        return saved
    }

    func shownReadMode(_ folder: TeamListedFolder) -> String {
        if case let .readMode(mode) = pending["read_mode:" + folder.key] { return mode }
        return folder.readMode
    }

    func shownParent(_ folder: TeamListedFolder) -> Int? {
        if case let .parent(parentId) = pending["folder_parent:" + folder.key] { return parentId }
        return folder.parentId
    }

    /// The folder's icon, or the one chosen while its save is out, in the shape the feed list draws.
    func shownIcon(_ folder: TeamListedFolder) -> NSDictionary? {
        if case let .icon(icon) = pending["folder_icon:" + folder.key] { return icon?.payload }
        return folder.icon
    }

    var shownStaleDays: Int? {
        if case let .days(days) = pending["stale_days"] { return days }
        return coverage?.staleDays
    }

    /// The read mode a folder is being switched to while that switch is out: the server switches it when the change
    /// is saved (apps/team/views.py folder_read_mode), so its answer is the switch done.
    func switchingTo(_ folder: TeamListedFolder) -> String? {
        guard busy.contains("read_mode:" + folder.key), case let .readMode(mode) = pending["read_mode:" + folder.key] else { return nil }
        return mode
    }

    // MARK: - Reading

    /// The tab shown: the folders or Coverage are read when shown for the first time and again once something changed.
    func show(_ tab: TeamDialogTab) {
        showing = tab
        switch tab {
        case .folders:
            if listing == nil || listingStale { loadListing() }
        case .coverage:
            if coverage == nil || coverageStale { loadCoverage() }
        default:
            break
        }
    }

    /// The feed list loaded again: a teammate's change, or the viewer's own, may have changed the folders.
    func feedListChanged(showing tab: TeamDialogTab) {
        listingStale = true
        coverageStale = true
        show(tab)
    }

    /// Who may edit the team's folders changed, so what this viewer may press is read again.
    func editingChanged() {
        listingStale = true
        coverageStale = true
        if let showing { show(showing) }
    }

    /// GET /team/folders. Only the newest read is drawn, and one asked while a change was out, or before one sent since,
    /// may be from before that change, so it is dropped and the folders are read again once every change is in
    /// (reader_team.js load_folders).
    func loadListing() {
        guard let teamId = team?.id else { return }
        if changesOut > 0 {
            listingAfterChanges = true
            return
        }
        listingSent += 1
        let sent = listingSent
        let changesAtAsk = changesSent
        listingStale = false
        requests.get("/team/folders", ["team_id": String(teamId)]) { [weak self] response in
            guard let self, sent == self.listingSent else { return }
            if changesAtAsk != self.changesSent || self.changesOut > 0 {
                self.listingAfterChanges = true
                self.settle()
                return
            }
            guard let fresh = TeamFolderListing(json: response), TeamReadStatus.intValue((response as? [String: Any])?["code"]) == 1 else {
                if case let .refused(message, _) = TeamMenus.outcome(response) { self.listingError = message }
                return
            }
            self.listingError = nil
            self.take(fresh)
        }
    }

    private func take(_ fresh: TeamFolderListing) {
        let before = listing
        listing = fresh
        if let opening {
            self.opening = nil
            if let folder = fresh.folder(opening.folderId) {
                opened = TeamOpenFolder(folderId: folder.folderId, fromCoverage: opening.fromCoverage,
                                        siteId: folder.sites.contains { $0.feedId == opening.siteId } ? opening.siteId : nil,
                                        notify: opening.notify, fromNotifications: opening.fromNotifications)
                titleDraft = folder.title
            }
        } else if let opened, fresh.folder(opened.folderId) == nil {
            goneNotice = TeamFolderRules.goneText(title: before?.folder(opened.folderId)?.title, canEdit: fresh.canEdit)
            self.opened = nil
            question = nil
        } else if let opened, let folder = fresh.folder(opened.folderId) {
            // TeamFoldersView.swift: a name being typed stays; one nobody touched follows a rename made elsewhere.
            let saved = before?.folder(opened.folderId)?.title
            if titleDraft.isEmpty || titleDraft == saved { titleDraft = folder.title }
            // TeamFoldersView.swift: a site that left the folder while its own notifications were open goes back to the
            // folder's settings.
            if let siteId = opened.siteId, !folder.sites.contains(where: { $0.feedId == siteId }) {
                self.opened?.siteId = nil
            }
        }
    }

    /// GET /team/coverage, read again once no change is out when a change was sent while it was asked
    /// (reader_team.js load_coverage).
    func loadCoverage() {
        guard let teamId = team?.id else { return }
        if changesOut > 0 {
            coverageAfterChanges = true
            return
        }
        coverageSent += 1
        let sent = coverageSent
        let changesAtAsk = changesSent
        coverageStale = false
        let request = TeamCoverageRules.coverageRequest(teamId: teamId)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self, sent == self.coverageSent else { return }
            if changesAtAsk != self.changesSent || self.changesOut > 0 {
                self.coverageAfterChanges = true
                self.settle()
                return
            }
            guard let fresh = TeamCoverage(json: response), TeamReadStatus.intValue((response as? [String: Any])?["code"]) == 1 else {
                if case let .refused(message, _) = TeamMenus.outcome(response) { self.coverageError = message }
                return
            }
            self.coverageError = nil
            self.coverage = fresh
        }
    }

    /// Reads put off while changes were out, once the last is in.
    private func settle() {
        guard changesOut == 0 else { return }
        if overlapped || listingAfterChanges {
            overlapped = false
            listingAfterChanges = false
            loadListing()
        }
        if coverageAfterChanges {
            coverageAfterChanges = false
            loadCoverage()
        }
    }

    // MARK: - Where the tab is

    func open(_ folderId: Int?, fromCoverage: Bool, siteId: Int? = nil, notify: Bool = false, fromNotifications: Bool = false) {
        letGoOfFolderDrafts()
        let wanted = TeamOpenFolder(folderId: folderId, fromCoverage: fromCoverage, siteId: siteId, notify: notify,
                                    fromNotifications: fromNotifications)
        guard let listing, !listingStale || listing.folder(folderId) != nil, let folder = listing.folder(folderId) else {
            opening = wanted
            return
        }
        opened = TeamOpenFolder(folderId: folder.folderId, fromCoverage: fromCoverage,
                                siteId: folder.sites.contains { $0.feedId == siteId } ? siteId : nil, notify: notify,
                                fromNotifications: fromNotifications)
        titleDraft = folder.title
    }

    /// A site's own notifications, inside its folder's settings.
    func openSite(_ feedId: Int) {
        opened?.siteId = feedId
        opened?.notify = false
    }

    /// Steps back one level from a site's own notifications, to its folder's settings.
    func backFromSite() {
        opened?.siteId = nil
    }

    /// Back to the Notifications tab that opened these settings.
    func backToNotifications() {
        backToList()
        dialog?.select(.notifications)
    }

    /// What was typed or opened for the folder whose settings were showing, let go of when another folder's open.
    private func letGoOfFolderDrafts() {
        goneNotice = nil
        question = nil
        siteDraft = ""
        subfolderTitle = ""
        assigningFolder = nil
        assigningPerson = nil
    }

    func backToList() {
        opened = nil
        question = nil
        goneNotice = nil
    }

    func backToCoverage() {
        backToList()
        dialog?.select(.coverage)
    }

    // MARK: - Changes

    /// Asks first where the web asks, in its words, and sends anything else at once.
    func ask(_ change: TeamFolderSettingChange) {
        guard let listing else { return }
        switch change {
        case let .audience(folderId, _, audience):
            guard let folder = listing.folder(folderId) else { return }
            if let text = TeamFolderRules.audienceQuestion(listing, folder, audience: audience, viewerId: viewerId,
                                                           role: team?.role ?? "member") {
                question = TeamFolderQuestion(title: text, message: nil, button: NBLocalization.text("Save anyway"),
                                              destructive: true, change: change)
            } else {
                send(change)
            }
        case let .readMode(folderId, _, mode):
            guard let folder = listing.folder(folderId), !busy.contains(change.key), mode != shownReadMode(folder) else { return }
            question = TeamFolderQuestion(title: TeamFolderRules.readModeQuestion(from: folder.readMode, to: mode, folderTitle: folder.title,
                                                                                  people: TeamFolderRules.people(listing, folder)),
                                          message: nil, button: NBLocalization.text("Switch"), destructive: false, change: change)
        case let .delete(folderId):
            guard let folder = listing.folder(folderId) else { return }
            question = TeamFolderQuestion(title: String(format: NBLocalization.text("Delete %@ for everyone?"), folder.title),
                                          message: TeamFolderRules.deleteText(TeamFolderRules.deleteEffects(listing, folderId)),
                                          button: NBLocalization.text("Delete folder"), destructive: true, change: change)
        case let .removeSite(folderId, _, feedId):
            guard let folder = listing.folder(folderId), let site = folder.sites.first(where: { $0.feedId == feedId }) else { return }
            question = TeamFolderQuestion(title: String(format: NBLocalization.text("Remove %1$@ from %2$@ for everyone?"), site.title, folder.title),
                                          message: TeamFolderRules.removeSiteText(listing, site),
                                          button: NBLocalization.text("Remove"), destructive: true, change: change)
        default:
            send(change)
        }
    }

    func confirm() {
        guard let question else { return }
        self.question = nil
        send(question.change)
    }

    func cancelQuestion() {
        question = nil
    }

    /// Sends one change. Its control shows what was picked while it is out, stays off, and shows its own refusal. Two
    /// changes can be out at once and answer in either order, so only the newest change's answer is drawn, and once
    /// every change is in after an overlap the folders are read again (reader_team.js folder_act).
    func send(_ change: TeamFolderSettingChange) {
        guard let teamId = team?.id, !busy.contains(change.key) else { return }
        let key = change.key
        if let problem = problem(change) {
            errors[key] = problem
            return
        }
        busy.insert(key)
        errors[key] = nil
        pending[key] = Self.pendingValue(change)
        dialog?.showSaving()
        changesSent += 1
        changesOut += 1
        if changesOut > 1 { overlapped = true }
        let sent = changesSent
        requests.post(TeamFolderRules.request(change, teamId: teamId)) { [weak self] response in
            self?.answered(change, response: response, sent: sent)
        }
    }

    /// Makes a folder named in one of the two fields, and remembers which, since the list's and the top level folder's
    /// both make it in the top level folder and send the same change.
    func make(_ title: String, parentId: Int?, from form: TeamNewFolderForm) {
        let change = TeamFolderSettingChange.create(title: title.trimmingCharacters(in: .whitespacesAndNewlines), parentId: parentId)
        guard !busy.contains(change.key) else { return }
        makingFrom[change.key] = form
        send(change)
        if !busy.contains(change.key) { makingFrom[change.key] = nil }
    }

    private static func pendingValue(_ change: TeamFolderSettingChange) -> TeamFolderPending? {
        switch change {
        case let .audience(_, _, audience): return .audience(audience)
        case let .assignees(_, _, userIds): return .assignees(userIds)
        case let .readMode(_, _, mode): return .readMode(mode)
        case let .move(_, parentId, parentIsRoot): return .parent(parentIsRoot ? nil : parentId)
        case let .icon(_, _, icon): return .icon(icon)
        case let .iconUpload(_, _, png): return .icon(TeamFolderIcon(type: "upload", data: png.base64EncodedString()))
        default: return nil
        }
    }

    private func problem(_ change: TeamFolderSettingChange) -> String? {
        switch change {
        case let .create(title, _), let .rename(_, title): return TeamFolderRules.titleProblem(title)
        case let .addSite(_, _, url): return TeamFolderRules.addressProblem(url)
        default: return nil
        }
    }

    private func answered(_ change: TeamFolderSettingChange, response: Any?, sent: Int) {
        let key = change.key
        busy.remove(key)
        pending[key] = nil
        let form = makingFrom.removeValue(forKey: key)
        changesOut -= 1
        switch TeamMenus.outcome(response) {
        case let .refused(message, notThere):
            errors[key] = message
            dialog?.clearStatus()
            if notThere {
                listingAfterChanges = true
                coverageStale = true
                after?(change)
            }
        case let .done(folderId):
            let fresh = TeamFolderListing(json: response)
            if let fresh, sent == changesSent { take(fresh) }
            followed(change, folderId: folderId, fresh: fresh, form: form)
            dialog?.showStatus(NBLocalization.text("Saved"))
            after?(change)
            switch change {
            case .delete, .removeSite, .moveSite:
                // TeamFoldersView.swift: a folder deleted, or a site taken out of a folder, may take notification rules
                // with it (apps/team/notify_edits.py, decision 40), so the rules are read again.
                dialog?.rules.placesChanged()
            default:
                break
            }
        }
        settle()
    }

    /// What a change that went through leaves on screen.
    private func followed(_ change: TeamFolderSettingChange, folderId: Int?, fresh: TeamFolderListing?, form: TeamNewFolderForm?) {
        switch change {
        case let .create(title, parentId):
            // TeamFoldersView.swift: the field the name was typed in is emptied, whichever folder it made it in.
            switch form ?? (parentId == nil ? .list : .settings) {
            case .list:
                if newFolderTitle.trimmingCharacters(in: .whitespacesAndNewlines) == title { newFolderTitle = "" }
                newFolderOpen = false
            case .settings:
                if subfolderTitle.trimmingCharacters(in: .whitespacesAndNewlines) == title { subfolderTitle = "" }
            }
            // TeamFoldersView.swift: a new folder's settings open once it is made, as on the web, with nothing typed in
            // them from the folder that was open before.
            if let folderId, let folder = listing?.folder(folderId) {
                letGoOfFolderDrafts()
                opened = TeamOpenFolder(folderId: folder.folderId, fromCoverage: false)
                titleDraft = folder.title
            }
            coverageStale = true
        case .delete:
            opened = nil
            coverageStale = true
        case let .addSite(_, _, url):
            if siteDraft.trimmingCharacters(in: .whitespacesAndNewlines) == url { siteDraft = "" }
            coverageStale = true
        case let .assignees(folderId, _, userIds):
            // TeamFoldersView.swift: Coverage follows an assignment from the answer, without being read again
            // (team_coverage.js after_assign); a read receipts folder's newly assigned teammate has a backlog only
            // Coverage answers, so it is read again for them.
            guard let coverage, let fresh else {
                coverageStale = true
                return
            }
            let before = coverage.folder(folderId)
            self.coverage = TeamCoverageRules.afterAssign(coverage, listing: fresh, folderId: folderId)
            if let before, before.backlogs != nil, userIds.contains(where: { !before.assignees.contains($0) }) {
                coverageAfterChanges = true
            }
        default:
            coverageStale = true
            if showing == .coverage { coverageAfterChanges = true }
        }
    }

    // MARK: - Coverage

    /// Assigns a teammate to a folder or takes them off it from Coverage, sending the folder's whole new list.
    func coverageAssign(_ folder: TeamCoverageFolder, userId: Int, assign: Bool? = nil) {
        guard let coverage, TeamCoverageRules.canAssign(coverage) else { return }
        let current = shownAssignees(key: folder.id, saved: folder.assignees)
        let on = assign ?? !current.contains(userId)
        send(.assignees(folderId: folder.folderId, isRoot: folder.isRoot,
                        userIds: TeamCoverageRules.assignList(current, userId: userId, assign: on)))
    }

    /// How many days a folder can go unread before Coverage calls it out (apps/team/views.py coverage_stale_days),
    /// answered with the whole of Coverage as it is after. It is a change like the folders' own: a Coverage read asked
    /// before it went through is dropped, its answer is drawn only while no later change was sent, and once every
    /// change is in Coverage is read again.
    func setStaleDays(_ days: Int) {
        let key = "stale_days"
        guard let coverage, let teamId = team?.id, coverage.canEdit, days != shownStaleDays, !busy.contains(key) else { return }
        busy.insert(key)
        errors[key] = nil
        pending[key] = .days(days)
        dialog?.showSaving()
        changesSent += 1
        changesOut += 1
        if changesOut > 1 { overlapped = true }
        let sent = changesSent
        requests.post(TeamCoverageRules.staleDaysRequest(teamId: teamId, days: days)) { [weak self] response in
            guard let self else { return }
            self.busy.remove(key)
            self.pending[key] = nil
            self.changesOut -= 1
            switch TeamMenus.outcome(response) {
            case let .refused(message, _):
                self.errors[key] = message
                self.dialog?.clearStatus()
            case .done:
                if let fresh = TeamCoverage(json: response), sent == self.changesSent {
                    self.coverage = fresh
                } else {
                    self.coverageAfterChanges = true
                }
                self.dialog?.showStatus(NBLocalization.text("Saved"))
            }
            self.settle()
        }
    }
}

// MARK: - The Folders tab

struct TeamFoldersTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam

    var body: some View {
        // TeamFoldersView.swift: stepping into a folder's settings starts at their top, and stepping back lands on the
        // folder's row in the list.
        ScrollViewReader { proxy in
            VStack(alignment: .leading, spacing: 20) {
                if let listing = model.listing {
                    if let opened = model.opened, let folder = listing.folder(opened.folderId) {
                        TeamFolderSettingsView(model: model, team: team, listing: listing, folder: folder, opened: opened)
                    } else {
                        TeamFolderListView(dialog: dialog, model: model, team: team, listing: listing)
                    }
                } else if let error = model.listingError {
                    TeamNotice(kind: .error, title: nil, text: error)
                    TeamButton(title: NBLocalization.text("Try again"), style: .primary, action: model.loadListing)
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
                }
            }
            .background(alignment: .top) { Color.clear.frame(height: 1).id(Self.top) }
            .onChange(of: model.opened) { before, after in
                if after == nil, let before, let folder = model.listing?.folder(before.folderId) {
                    DispatchQueue.main.async { proxy.scrollTo(TeamFolderListRow.anchor(folder), anchor: .center) }
                } else if let after, after.siteId == nil, let siteId = before?.siteId, before?.folderId == after.folderId {
                    // TeamFoldersView.swift: stepping back from a site's own notifications lands on the site's row.
                    DispatchQueue.main.async { proxy.scrollTo(TeamFolderSitesGroup.siteAnchor(siteId), anchor: .center) }
                } else if let after, after.notify, after.siteId == nil {
                    DispatchQueue.main.async { proxy.scrollTo(TeamRuleGroup.anchor, anchor: .top) }
                } else {
                    proxy.scrollTo(Self.top, anchor: .top)
                }
            }
            // TeamFoldersView.swift: a rule's row in the Notifications tab opens its folder before this tab is drawn, so
            // onChange never sees it: the folder's settings come up at their Notifications group here.
            .onAppear {
                if let opened = model.opened, opened.notify, opened.siteId == nil {
                    DispatchQueue.main.async { proxy.scrollTo(TeamRuleGroup.anchor, anchor: .top) }
                }
            }
        }
        .teamFolderQuestion(model)
    }

    static let top = "team-folders-top"
}

extension View {
    /// The question a folder change asks first, as an alert.
    func teamFolderQuestion(_ model: TeamFoldersModel) -> some View {
        alert(Text(verbatim: model.question?.title ?? ""), isPresented: Binding(
            get: { model.question != nil }, set: { if !$0 { model.cancelQuestion() } }), presenting: model.question) { question in
            Button(NBLocalization.text("Cancel"), role: .cancel) { model.cancelQuestion() }
            Button(question.button, role: question.destructive ? .destructive : nil) { model.confirm() }
        } message: { question in
            if let message = question.message { Text(verbatim: message) }
        }
    }
}

/// The team's folders, one row a folder, with who gets it, its read mode, who is assigned and how many sites it holds.
struct TeamFolderListView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam
    let listing: TeamFolderListing

    private var controls: TeamFolderControls { model.controls(nil) }

    var body: some View {
        if let notice = model.goneNotice {
            TeamNotice(kind: .accent, title: nil, text: notice)
        }
        if !team.isActive && listing.canEdit {
            TeamNotice(kind: .warning, title: nil, text: TeamFolderRules.inactiveText)
        }
        TeamMembersEditGroup(dialog: dialog, team: team)
        TeamGroup(title: NBLocalization.text("Team folders")) {
            if TeamFolderRules.isEmpty(listing) {
                empty
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    Text(verbatim: TeamFolderRules.listIntro(listing, teamName: team.name, editable: controls.editable))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                    if controls.editable { newFolder }
                }
                .padding(14)
                ForEach(listing.folders) { folder in
                    TeamRowDivider()
                    TeamFolderListRow(model: model, listing: listing, folder: folder)
                    TeamFolderNotifyLine(notify: dialog.notifications, model: model, listing: listing, folder: folder, top: team.name)
                }
            }
        }
        // TeamFoldersView.swift: the list says what each folder's notification rule sends, so it reads the rules once.
        .task { dialog.rules.readRules(always: false) }
    }

    @ViewBuilder private var newFolder: some View {
        if model.newFolderOpen {
            TeamNewFolderField(model: model, title: $model.newFolderTitle, parentId: nil, form: .list) {
                model.newFolderOpen = false
            }
        } else {
            TeamButton(title: NBLocalization.text("New folder"), style: .primary) { model.newFolderOpen = true }
                .accessibilityIdentifier("team-new-folder")
        }
    }

    private var empty: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(NBLocalization.text("No team folders yet"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                .foregroundColor(TeamSheetLook.text)
            Text(verbatim: TeamFolderRules.emptyText(listing, teamName: team.name, editable: controls.editable))
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                .foregroundColor(TeamSheetLook.detail)
                .fixedSize(horizontal: false, vertical: true)
            if controls.editable {
                newFolder
                Text(NBLocalization.text("Or bring in a folder you already follow: open its menu in your feed list and choose Move to team."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
    }
}

/// A folder's name typed to make it, in the top level folder or inside another folder.
struct TeamNewFolderField: View {
    @ObservedObject var model: TeamFoldersModel
    @Binding var title: String
    let parentId: Int?
    let form: TeamNewFolderForm
    var cancel: (() -> Void)?

    private var key: String { TeamFolderSettingChange.create(title: "", parentId: parentId).key }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField(NBLocalization.text("Folder name"), text: $title)
                .submitLabel(.done)
                .onSubmit(make)
                .teamField()
                .accessibilityIdentifier(parentId == nil ? "team-new-folder-name" : "team-new-subfolder-name")
            HStack(spacing: 8) {
                TeamButton(title: model.busy.contains(key) ? NBLocalization.text("Making...") : NBLocalization.text("Make folder"),
                           style: .primary, disabled: model.busy.contains(key), action: make)
                if let cancel {
                    TeamButton(title: NBLocalization.text("Cancel"), style: .plain, disabled: model.busy.contains(key), action: cancel)
                }
            }
            TeamErrorText(text: model.errors[key])
        }
    }

    private func make() {
        model.make(title, parentId: parentId, from: form)
    }
}

struct TeamFolderListRow: View {
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder

    var body: some View {
        Button { model.open(folder.folderId, fromCoverage: false) } label: {
            HStack(alignment: .top, spacing: 10) {
                TeamFolderIconView(icon: model.shownIcon(folder), isRoot: folder.isRoot)
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: folder.title)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                        .foregroundColor(TeamSheetLook.text)
                        .multilineTextAlignment(.leading)
                    if folder.isRoot {
                        TeamDetailLine(text: NBLocalization.text("Top level folder"))
                    }
                    TeamDetailLine(text: [TeamFolderRules.getsText(listing, folder), TeamFolderRules.modeName(folder.readMode)]
                        .joined(separator: " · "))
                    HStack(spacing: 4) {
                        Image(systemName: folder.assignees.isEmpty ? "person.crop.circle.badge.questionmark" : "person.fill")
                            .font(.system(size: 11))
                            .accessibilityHidden(true)
                        Text(verbatim: [TeamFolderRules.assignedText(listing, folder), TeamFolderRules.sitesText(folder.sites.count)]
                            .joined(separator: " · "))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    }
                    .foregroundColor(folder.assignees.isEmpty && !folder.isRoot ? TeamFolderLook.amber : TeamSheetLook.detail)
                }
                Spacer(minLength: 4)
                Image(systemName: "chevron.forward")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(TeamSheetLook.detail)
                    .padding(.top, 4)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, 12)
            .padding(.trailing, 14)
            .padding(.leading, 14 + CGFloat(min(TeamFolderRules.depth(folder), 4)) * 18)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityHint(String(format: NBLocalization.text("%@ settings"), folder.title))
        .accessibilityIdentifier("team-folder-row-\(folder.key)")
        .id(Self.anchor(folder))
    }

    static func anchor(_ folder: TeamListedFolder) -> String { "team-folder-row-" + folder.key }
}

struct TeamDetailLine: View {
    let text: String
    var color: Color = TeamSheetLook.detail

    var body: some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
            .foregroundColor(color)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Who edits the team's folders, at the top of the Folders tab: the owner and managers choose, and a member reads the
/// choice (reader_team.js make_members_edit_group).
struct TeamMembersEditGroup: View {
    @ObservedObject var dialog: TeamDialogModel
    let team: TeamDialogTeam

    var body: some View {
        if let setting = TeamFolderRules.membersEditSetting(team, pending: dialog.pendingMembersEdit) {
            TeamGroup(title: NBLocalization.text("Editing folders")) {
                TeamRow(title: NBLocalization.text("Who edits the team's folders"),
                        text: setting.canChange ? TeamFolderRules.membersEditHint(allowed: setting.allowed) : nil) {
                    if setting.canChange {
                        TeamOptionCards(options: [
                            TeamOptionCard(value: "true", title: NBLocalization.text("Everyone on the team"),
                                           tip: NBLocalization.text("Members edit folders as managers do"), symbol: "person.3.fill"),
                            TeamOptionCard(value: "false", title: NBLocalization.text("The owner and managers"),
                                           tip: NBLocalization.text("Members read the team's folders"), symbol: "person.badge.key.fill"),
                        ], selected: setting.allowed ? "true" : "false", working: nil,
                        disabled: dialog.busy.contains("members_edit_folders")) { value in
                            dialog.send(.membersEditFolders(allowed: value == "true"))
                        }
                        .accessibilityIdentifier("team-members-edit")
                        TeamErrorText(text: dialog.errors["members_edit_folders"])
                    } else {
                        TeamValue(title: setting.allowed ? NBLocalization.text("Everyone on the team") : NBLocalization.text("The owner and managers"),
                                  detail: TeamFolderRules.membersEditReading(allowed: setting.allowed))
                    }
                }
            }
        }
    }
}

// MARK: - A folder's settings

struct TeamFolderSettingsView: View {
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let opened: TeamOpenFolder

    private var controls: TeamFolderControls { model.controls(folder) }

    var body: some View {
        if let dialog = model.dialog, let siteId = opened.siteId, let site = folder.sites.first(where: { $0.feedId == siteId }) {
            TeamSiteRuleView(dialog: dialog, model: model, team: team, listing: listing, folder: folder, site: site, opened: opened)
        } else {
            settings
        }
    }

    @ViewBuilder private var settings: some View {
        crumbs
            // TeamFoldersView.swift: a folder's settings read the team's rules each time they open, for their
            // Notifications group (reader_team.js open_folder).
            .task(id: folder.key) { model.dialog?.rules.readRules(always: true) }
        if !controls.editable {
            if !team.isActive && listing.canEdit {
                TeamNotice(kind: .warning, title: nil, text: TeamFolderRules.inactiveText)
            } else {
                // TeamFoldersView.swift: anyone who gets a folder sets its notifications (apps/team/notify_edits.py).
                TeamNotice(kind: .accent, title: NBLocalization.text("Managed by your team."),
                           text: [TeamFolderRules.managedText(listing), NBLocalization.text("You can also set its notifications.")]
                            .joined(separator: " "))
            }
        }
        TeamFolderIdentityGroup(model: model, team: team, listing: listing, folder: folder, controls: controls)
        TeamFolderAudienceGroup(model: model, listing: listing, folder: folder, controls: controls)
        TeamFolderReadModeGroup(model: model, listing: listing, folder: folder, controls: controls)
        TeamFolderReadingGroup(folder: folder, readMode: model.shownReadMode(folder))
        TeamFolderAssigneesGroup(model: model, listing: listing, folder: folder, controls: controls)
        TeamFolderScheduleSection(
            teamId: team.id,
            folder: folder,
            listing: listing,
            editable: controls.assignees,
            viewerId: model.dialog?.viewer.userId,
            onChanged: {
                model.loadListing()
                model.loadCoverage()
            }
        )
        if let dialog = model.dialog, let folderId = folder.folderId {
            TeamRuleGroup(dialog: dialog, rules: dialog.rules, notify: dialog.notifications, team: team, listing: listing, folder: folder,
                          place: TeamRulePlace(folderId: folderId, feedId: nil, title: folder.title))
        }
        TeamFolderSitesGroup(model: model, listing: listing, folder: folder, controls: controls)
        if controls.delete {
            TeamGroup(title: NBLocalization.text("Delete")) {
                TeamRow(title: NBLocalization.text("Delete this folder"),
                        text: NBLocalization.text("It leaves the feed list of everyone who gets it.")) {
                    TeamButton(title: NBLocalization.text("Delete folder"), style: .destructive,
                               disabled: model.busy.contains("folder_delete:" + folder.key)) {
                        model.ask(.delete(folderId: folder.folderId))
                    }
                    .accessibilityIdentifier("team-folder-delete")
                    TeamErrorText(text: model.errors["folder_delete:" + folder.key])
                }
            }
        }
    }

    /// The way back to the list, the folder's name, where it sits, and back to Coverage when it was opened from there.
    private var crumbs: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Button(action: model.backToList) {
                    HStack(spacing: 4) {
                        Image(systemName: "chevron.backward").font(.system(size: 14, weight: .semibold))
                        Text(NBLocalization.text("Folders"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    }
                    .foregroundColor(TeamSheetLook.accent)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(NBLocalization.text("Back to all team folders"))
                .accessibilityIdentifier("team-folders-back")
                Text(verbatim: "›").foregroundColor(TeamSheetLook.detail).accessibilityHidden(true)
                TeamFolderIconView(icon: model.shownIcon(folder), isRoot: folder.isRoot, size: 18)
                Text(verbatim: folder.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                    .accessibilityAddTraits(.isHeader)
            }
            TeamDetailLine(text: TeamFolderRules.whereText(listing, folder, teamName: team.name))
            if opened.fromCoverage {
                TeamButton(title: NBLocalization.text("Back to Coverage"), style: .plain, action: model.backToCoverage)
                    .accessibilityIdentifier("team-coverage-back")
            }
            if opened.fromNotifications {
                TeamButton(title: NBLocalization.text("Back to Notifications"), style: .plain, action: model.backToNotifications)
                    .accessibilityIdentifier("team-notifications-back")
            }
        }
    }
}

/// Name, icon, where it sits, and a new folder inside it.
struct TeamFolderIdentityGroup: View {
    @ObservedObject var model: TeamFoldersModel
    let team: TeamDialogTeam
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let controls: TeamFolderControls

    private var titleKey: String { "folder_title:" + folder.key }
    private var parentKey: String { "folder_parent:" + folder.key }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Folder")) {
            if controls.root {
                TeamRow(title: NBLocalization.text("Top level folder"),
                        text: String(format: NBLocalization.text("It takes the team's name, %@, and holds every team folder, so it isn't renamed, moved, deleted or shared with only some teammates. It takes an icon, sites and people assigned to it like any team folder."), team.name))
            } else if controls.rename {
                TeamRow(title: NBLocalization.text("Name"), text: NBLocalization.text("It changes for everyone.")) {
                    HStack(spacing: 8) {
                        TextField(NBLocalization.text("Folder name"), text: $model.titleDraft)
                            .submitLabel(.done)
                            .onSubmit(rename)
                            .teamField()
                            .accessibilityIdentifier("team-folder-title")
                        TeamButton(title: NBLocalization.text("Save"), style: .primary,
                                   disabled: model.busy.contains(titleKey) || model.titleDraft == folder.title, action: rename)
                    }
                    TeamErrorText(text: model.errors[titleKey])
                }
            } else {
                TeamRow(title: NBLocalization.text("Name")) {
                    TeamValue(title: folder.title, detail: String(format: NBLocalization.text("Inside %@"),
                                                                  listing.folder(folder.parentId)?.title ?? team.name))
                }
            }
            TeamRowDivider()
            TeamFolderIconRow(model: model, folder: folder, controls: controls)
            if controls.move {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Inside"), text: NBLocalization.text("Where it sits among the team's folders.")) {
                    Menu {
                        ForEach(TeamFolderRules.parentChoices(listing, folder)) { choice in
                            Button {
                                model.send(.move(folderId: folder.folderId, parentId: choice.folderId, parentIsRoot: choice.isRoot))
                            } label: {
                                Text(verbatim: String(repeating: "   ", count: TeamFolderRules.depth(choice) + (choice.isRoot ? 0 : 1)) + choice.title)
                            }
                            .disabled(choice.folderId == model.shownParent(folder) || (choice.isRoot && model.shownParent(folder) == nil))
                        }
                    } label: {
                        TeamMenuLabel(text: listing.folder(model.shownParent(folder))?.title ?? team.name)
                    }
                    .disabled(model.busy.contains(parentKey))
                    .accessibilityIdentifier("team-folder-parent")
                    TeamErrorText(text: model.errors[parentKey])
                }
            }
            if controls.editable {
                TeamRowDivider()
                TeamRow(title: String(format: NBLocalization.text("New folder inside %@"), folder.title)) {
                    TeamNewFolderField(model: model, title: $model.subfolderTitle, parentId: folder.isRoot ? nil : folder.folderId,
                                       form: .settings)
                }
            }
        }
    }

    private func rename() {
        model.send(.rename(folderId: folder.folderId, title: model.titleDraft.trimmingCharacters(in: .whitespacesAndNewlines)))
    }
}

/// The folder's icon: shown to everyone, and for whoever may change the team's folders (controls), changed in the icon
/// chooser (TeamFolderIconChooser.swift) or put back to the plain one, for the whole team (reader_team.js
/// make_folder_icon_row).
struct TeamFolderIconRow: View {
    @ObservedObject var model: TeamFoldersModel
    let folder: TeamListedFolder
    let controls: TeamFolderControls
    @State private var choosing = false

    private var key: String { "folder_icon:" + folder.key }

    var body: some View {
        let icon = model.shownIcon(folder)
        let busy = model.busy.contains(key)
        TeamRow(title: NBLocalization.text("Icon"), text: NBLocalization.text("Everyone who gets the folder sees it in their feed list.")) {
            HStack(spacing: 8) {
                TeamFolderIconView(icon: icon, isRoot: folder.isRoot, size: 22)
                Text(verbatim: TeamFolderRules.iconText(icon, isRoot: folder.isRoot))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
            }
            if controls.icon {
                HStack(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Change icon"), style: .secondary, disabled: busy) { choosing = true }
                        .accessibilityIdentifier("team-folder-icon-change")
                    if TeamFolderIcon(icon) != nil {
                        TeamButton(title: NBLocalization.text("Use the plain icon"), style: .plain, disabled: busy) {
                            model.send(.icon(folderId: folder.folderId, isRoot: folder.isRoot, icon: nil))
                        }
                        .accessibilityIdentifier("team-folder-icon-clear")
                    }
                }
                TeamErrorText(text: model.errors[key])
            }
        }
        .sheet(isPresented: $choosing) {
            TeamFolderIconChooser(folderTitle: folder.title, isRoot: folder.isRoot, current: TeamFolderIcon(icon),
                                  close: { choosing = false }) { choice in
                choosing = false
                switch choice {
                case let .icon(chosen): model.send(.icon(folderId: folder.folderId, isRoot: folder.isRoot, icon: chosen))
                case let .image(png): model.send(.iconUpload(folderId: folder.folderId, isRoot: folder.isRoot, png: png))
                }
            }
        }
    }
}

/// What everyone on the team shares on a site in this folder, whoever does it, with an example: read for every
/// teammate who can open the folder's settings, and changing nothing (reader_team.js make_folder_reading_group).
struct TeamFolderReadingGroup: View {
    let folder: TeamListedFolder
    let readMode: String

    var body: some View {
        let shared = TeamFolderRules.oneForTheTeam(folder, readMode: readMode)
        TeamGroup(title: NBLocalization.text("Reading")) {
            TeamRow(title: NBLocalization.text("One for the team"),
                    text: NBLocalization.text("Whoever does these on a site in this folder does them for everyone.")) {
                TeamFlowLayout(spacing: 6) {
                    ForEach(shared.items, id: \.self) { item in
                        Text(verbatim: item)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                            .foregroundColor(TeamSheetLook.text)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(TeamSheetLook.background))
                    }
                }
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Image(systemName: "person.3.fill")
                        .font(.system(size: 12))
                        .foregroundColor(TeamSheetLook.accent)
                        .accessibilityHidden(true)
                    Text(verbatim: shared.example)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .accessibilityIdentifier("team-folder-reading")
    }
}

/// Who gets the folder: the whole team or chosen teammates, with what narrowing it ends asked first.
struct TeamFolderAudienceGroup: View {
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let controls: TeamFolderControls

    private var key: String { "audience:" + folder.key }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Who gets it")) {
            if controls.root {
                TeamRow(title: NBLocalization.text("Who gets it")) {
                    TeamValue(title: NBLocalization.text("Everyone on the team"),
                              detail: NBLocalization.text("The top level folder goes to the whole team, and to everyone who joins later."))
                }
            } else if controls.audience {
                editable
            } else {
                TeamRow(title: NBLocalization.text("Who gets it")) {
                    TeamValue(title: folder.effectiveAudience.map { TeamReadStatus.listNames(listing.names($0)) } ??
                        NBLocalization.text("Everyone on the team"), detail: nil)
                }
            }
        }
    }

    private var editable: some View {
        let audience = model.shownAudience(folder)
        let parent = listing.folder(folder.parentId)
        let parentAudience = folder.isRoot ? nil : TeamFolderRules.effectiveAudience(listing, folder.parentId)
        return TeamRow(title: NBLocalization.text("Who gets it"),
                       text: NBLocalization.text("Teammates who get it see it in their feed list. Nobody else does. The owner sees every folder.")) {
            TeamOptionCards(options: [
                TeamOptionCard(value: "everyone", title: NBLocalization.text("The whole team"),
                               tip: NBLocalization.text("Everyone on the team, and everyone who joins later"), symbol: "person.3.fill"),
                TeamOptionCard(value: "chosen", title: NBLocalization.text("Chosen teammates"),
                               tip: NBLocalization.text("Only the teammates picked here"), symbol: "person.2.fill"),
            ], selected: audience == nil ? "everyone" : "chosen", working: nil, disabled: model.busy.contains(key)) { value in
                if value == "everyone" {
                    model.ask(.audience(folderId: folder.folderId, isRoot: false, audience: nil))
                } else {
                    model.ask(.audience(folderId: folder.folderId, isRoot: false, audience: TeamFolderRules.chosenStart(listing, folder)))
                }
            }
            .accessibilityIdentifier("team-folder-audience")
            if let parent, parentAudience != nil {
                TeamDetailLine(text: String(format: NBLocalization.text("It is inside %@, so only teammates who get %@ can get it."),
                                            parent.title, parent.title))
            }
            if let audience {
                TeamFlowLayout {
                    ForEach(listing.members) { member in
                        let owner = member.role == "owner"
                        let leftOut = !owner && !TeamFolderRules.sees(parentAudience, member.userId)
                        TeamPersonChip(name: member.username, on: owner || (!leftOut && audience.contains(member.userId)),
                                       note: owner ? NBLocalization.text("Owner") :
                                        leftOut ? String(format: NBLocalization.text("Not in %@"), parent?.title ?? "") : nil,
                                       disabled: owner || leftOut || model.busy.contains(key)) {
                            model.ask(.audience(folderId: folder.folderId, isRoot: false,
                                                audience: TeamFolderRules.toggled(audience, member.userId)))
                        }
                    }
                }
            }
            TeamErrorText(text: model.errors[key])
        }
    }
}

/// Read status: three cards for whoever may edit, the mode in words for anyone else, and the sites some of them read in
/// a more shared mode because another folder holds them too.
struct TeamFolderReadModeGroup: View {
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let controls: TeamFolderControls

    private var key: String { "read_mode:" + folder.key }

    var body: some View {
        let mode = model.shownReadMode(folder)
        TeamGroup(title: NBLocalization.text("Read status")) {
            TeamRow(title: NBLocalization.text("Read status"), text: controls.editable ? TeamFolderRules.modeMeaning(mode) : nil) {
                if controls.editable {
                    TeamOptionCards(options: TeamFolderRules.readModes.reversed().map { value in
                        TeamOptionCard(value: value, title: TeamFolderRules.modeName(value), tip: TeamFolderRules.modeTip(value),
                                       symbol: TeamFolderLook.modeSymbol(value))
                    }, selected: mode, working: model.switchingTo(folder), disabled: model.busy.contains(key)) { value in
                        model.ask(.readMode(folderId: folder.folderId, isRoot: folder.isRoot, mode: value))
                    }
                    .accessibilityIdentifier("team-folder-read-mode")
                    TeamErrorText(text: model.errors[key])
                } else {
                    TeamValue(title: TeamFolderRules.modeName(mode), detail: TeamFolderRules.modeMeaning(mode))
                }
                ForEach(Array(TeamFolderRules.moreSharedSites(listing, folder).enumerated()), id: \.offset) { _, note in
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "person.3.fill")
                            .font(.system(size: 11))
                            .foregroundColor(TeamSheetLook.accent)
                            .padding(.top, 2)
                            .accessibilityHidden(true)
                        TeamDetailLine(text: TeamFolderRules.moreSharedText(note))
                    }
                }
            }
        }
    }
}

/// Who is assigned: chips of the teammates who get the folder for whoever may edit, their names for anyone else.
struct TeamFolderAssigneesGroup: View {
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let controls: TeamFolderControls

    private var key: String { "assignees:" + folder.key }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Assigned")) {
            if controls.assignees {
                let assignees = model.shownAssignees(key: folder.key, saved: folder.assignees)
                TeamRow(title: NBLocalization.text("Assigned to"),
                        text: NBLocalization.text("Who keeps up with this folder. Their faces show on it in the feed list, and Coverage shows how it is going.")) {
                    TeamFlowLayout {
                        ForEach(listing.members.filter { TeamFolderRules.sees(folder.effectiveAudience, $0.userId) }) { member in
                            TeamPersonChip(name: member.username, on: assignees.contains(member.userId), note: nil,
                                           disabled: model.busy.contains(key)) {
                                model.send(.assignees(folderId: folder.folderId, isRoot: folder.isRoot,
                                                      userIds: TeamCoverageRules.assignList(assignees, userId: member.userId,
                                                                                            assign: !assignees.contains(member.userId))))
                            }
                        }
                    }
                    .accessibilityIdentifier("team-folder-assignees")
                    TeamErrorText(text: model.errors[key])
                }
            } else {
                TeamRow(title: NBLocalization.text("Assigned to")) {
                    TeamValue(title: folder.assignees.isEmpty ? NBLocalization.text("No one is assigned yet") :
                        TeamReadStatus.listNames(listing.names(folder.assignees)), detail: nil)
                }
            }
        }
    }
}

/// The folder's sites, each with move and remove for whoever may edit, and Add site.
struct TeamFolderSitesGroup: View {
    @ObservedObject var model: TeamFoldersModel
    let listing: TeamFolderListing
    let folder: TeamListedFolder
    let controls: TeamFolderControls

    private var addKey: String { "add_site:" + folder.key }

    var body: some View {
        TeamGroup(title: NBLocalization.text("Sites")) {
            TeamRow(title: NBLocalization.text("Sites"), text: TeamFolderRules.sitesHint(folder.sites.count, editable: controls.sites)) {
                if folder.sites.isEmpty {
                    TeamDetailLine(text: controls.sites ? NBLocalization.text("No sites yet. Add the first one below.") :
                        NBLocalization.text("No sites yet."))
                }
                ForEach(folder.sites) { site in
                    siteRow(site)
                }
                if controls.sites {
                    HStack(spacing: 8) {
                        TextField(NBLocalization.text("Site address, or a name to search for"), text: $model.siteDraft)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .submitLabel(.done)
                            .onSubmit(add)
                            .teamField()
                            .accessibilityLabel(NBLocalization.text("Add a site"))
                            .accessibilityIdentifier("team-folder-add-site")
                        TeamButton(title: model.busy.contains(addKey) ? NBLocalization.text("Adding...") : NBLocalization.text("Add site"),
                                   style: .primary, disabled: model.busy.contains(addKey), action: add)
                    }
                    TeamErrorText(text: model.errors[addKey])
                }
            }
        }
    }

    private func add() {
        model.send(.addSite(folderId: folder.folderId, isRoot: folder.isRoot, url: model.siteDraft.trimmingCharacters(in: .whitespacesAndNewlines)))
    }

    private func siteRow(_ site: TeamListedSite) -> some View {
        let key = TeamFolderSettingChange.removeSite(folderId: folder.folderId, isRoot: folder.isRoot, feedId: site.feedId).key
        return VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 8) {
                Text(verbatim: site.title)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                Spacer(minLength: 4)
                if let dialog = model.dialog, let folderId = folder.folderId {
                    TeamSiteBell(rules: dialog.rules, notify: dialog.notifications, model: model,
                                 place: TeamRulePlace(folderId: folderId, feedId: site.feedId, title: site.title))
                }
                if controls.sites {
                    Menu {
                        ForEach(TeamFolderRules.siteDestinations(listing, folder)) { destination in
                            Button {
                                model.send(.moveSite(feedId: site.feedId, fromId: folder.folderId, fromRoot: folder.isRoot,
                                                     toId: destination.folderId, toRoot: destination.isRoot))
                            } label: {
                                Text(verbatim: String(repeating: "   ", count: TeamFolderRules.depth(destination) + (destination.isRoot ? 0 : 1)) +
                                    destination.title)
                            }
                        }
                    } label: {
                        Image(systemName: "arrow.right.arrow.left")
                            .foregroundColor(TeamSheetLook.accent)
                            .frame(width: 32, height: 32)
                    }
                    .disabled(model.busy.contains(key))
                    .accessibilityLabel(String(format: NBLocalization.text("Move %@ to another team folder"), site.title))
                    Button {
                        model.ask(.removeSite(folderId: folder.folderId, isRoot: folder.isRoot, feedId: site.feedId))
                    } label: {
                        Image(systemName: "xmark.circle")
                            .foregroundColor(TeamSheetLook.refusal)
                            .frame(width: 32, height: 32)
                    }
                    .buttonStyle(.plain)
                    .disabled(model.busy.contains(key))
                    .accessibilityLabel(String(format: NBLocalization.text("Remove %1$@ from %2$@ for everyone"), site.title, folder.title))
                }
            }
            if site.muted {
                TeamDetailLine(text: site.mutedBy.map { String(format: NBLocalization.text("Muted for the team by %@"), $0) } ??
                    NBLocalization.text("Muted for the team"))
            }
            let others = site.alsoIn.compactMap { listing.folder($0)?.title }
            if !others.isEmpty {
                TeamDetailLine(text: String(format: NBLocalization.text("Also in %@"), TeamReadStatus.listNames(others)))
            }
            if let frequency = TeamFolderRules.frequency(site) {
                TeamDetailLine(text: frequency)
            }
            TeamErrorText(text: model.errors[key])
        }
        .padding(.vertical, 4)
        .id(Self.siteAnchor(site.feedId))
    }

    static func siteAnchor(_ feedId: Int) -> String { "team-site-row-\(feedId)" }
}

// MARK: - Pieces

/// The look of the Folders and Coverage tabs beside the dialog's (TeamSheetLook): the amber the web calls a folder out
/// in, and each read mode's symbol.
enum TeamFolderLook {
    static var amber: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x9A6200, sepiaRGB: 0x8E5A0A, mediumRGB: 0xE0B04A, darkRGB: 0xD9A441))
    }

    static func modeSymbol(_ mode: String) -> String {
        switch mode {
        case "receipts": return "eye.fill"
        case "personal": return "person.fill"
        default: return "person.3.fill"
        }
    }

    private static let templates = NSCache<NSString, UIImage>()

    /// A preset icon of the app's bundled sets (CustomIconRenderer.swift) as a template, which SwiftUI tints.
    static func presetTemplate(_ name: String, set: String) -> UIImage? {
        let key = (set + "/" + name) as NSString
        if let image = templates.object(forKey: key) { return image }
        let directory = "Icons/" + (set.isEmpty ? "lucide" : set)
        guard let path = Bundle.main.path(forResource: name + "@3x", ofType: "png", inDirectory: directory) ??
                Bundle.main.path(forResource: name + "@2x", ofType: "png", inDirectory: directory),
              let image = UIImage(contentsOfFile: path)?.withRenderingMode(.alwaysTemplate) else { return nil }
        templates.setObject(image, forKey: key)
        return image
    }

    /// The team's own icon for a folder, as the feed list draws it, or nil for the plain one.
    static func customIcon(_ icon: NSDictionary?, size: CGFloat) -> UIImage? {
        guard let icon, let type = icon["icon_type"] as? String, type != "none" else { return nil }
        return CustomIconRenderer.renderIcon(icon as? [AnyHashable: Any], size: CGSize(width: size, height: size))
    }
}

struct TeamFolderIconView: View {
    let icon: NSDictionary?
    let isRoot: Bool
    var size: CGFloat = 20

    var body: some View {
        Group {
            // TeamFoldersView.swift: drawn by the renderer the feed list draws with, so a preset with no color of its
            // own takes the theme's text color here as it does there (CustomIconRenderer.takesThemeTextColor).
            if let image = TeamFolderLook.customIcon(icon, size: size) {
                Image(uiImage: image).resizable().scaledToFit()
            } else {
                Image(systemName: isRoot ? "person.3.fill" : "folder.fill")
                    .resizable()
                    .scaledToFit()
                    .foregroundColor(TeamSheetLook.detail)
            }
        }
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

/// A value read but not changed, with a line under it.
struct TeamValue: View {
    let title: String
    let detail: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(verbatim: title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            if let detail {
                TeamDetailLine(text: detail)
            }
        }
    }
}

/// A menu's current choice, as a field.
struct TeamMenuLabel: View {
    let text: String

    var body: some View {
        HStack(spacing: 6) {
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.text)
            Image(systemName: "chevron.up.chevron.down")
                .font(.system(size: 11, weight: .semibold))
                .foregroundColor(TeamSheetLook.detail)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

struct TeamOptionCard: Identifiable {
    let value: String
    let title: String
    let tip: String
    let symbol: String
    /// A short line under the title, such as how many teammates a choice is.
    var detail: String? = nil

    var id: String { value }
}

/// Choices as cards, one a line, the web's field cards (reader_team.js make_field_cards) in the app's form. working is
/// the card whose change is out, which says so.
struct TeamOptionCards: View {
    let options: [TeamOptionCard]
    let selected: String
    let working: String?
    let disabled: Bool
    let picked: (String) -> Void

    var body: some View {
        VStack(spacing: 8) {
            ForEach(options) { option in
                let isSelected = option.value == selected
                Button { if !isSelected { picked(option.value) } } label: {
                    HStack(alignment: .top, spacing: 10) {
                        Image(systemName: option.symbol)
                            .font(.system(size: 15))
                            .foregroundColor(isSelected ? TeamSheetLook.accent : TeamSheetLook.detail)
                            .frame(width: 22)
                            .padding(.top, 1)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: option.title)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                            if let detail = option.detail {
                                Text(verbatim: detail)
                                    .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                                    .foregroundColor(TeamSheetLook.text)
                            }
                            if !option.tip.isEmpty {
                                Text(verbatim: option.tip)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                                    .foregroundColor(TeamSheetLook.detail)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            if working == option.value {
                                HStack(spacing: 6) {
                                    ProgressView().controlSize(.mini)
                                    Text(NBLocalization.text("Switching..."))
                                        .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
                                        .foregroundColor(TeamSheetLook.accent)
                                }
                                .accessibilityElement(children: .combine)
                                .accessibilityAddTraits(.updatesFrequently)
                            }
                        }
                        .multilineTextAlignment(.leading)
                        Spacer(minLength: 4)
                        Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                            .foregroundColor(isSelected ? TeamSheetLook.accent : TeamSheetLook.separator)
                    }
                    .padding(12)
                    .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(isSelected ? TeamSheetLook.accent : TeamSheetLook.separator,
                                                                       lineWidth: isSelected ? 1.5 : 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(disabled)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(isSelected ? [.isSelected, .isButton] : .isButton)
            }
        }
        .opacity(disabled && working == nil ? 0.6 : 1)
    }
}

/// A teammate as a chip that is on or off, with why it can't change when it can't.
struct TeamPersonChip: View {
    let name: String
    let on: Bool
    let note: String?
    let disabled: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .foregroundColor(on ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                    .foregroundColor(TeamSheetLook.text)
                if let note {
                    Text(verbatim: note)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(Capsule().fill(TeamSheetLook.background))
            .overlay(Capsule().stroke(on ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .opacity(disabled && note == nil ? 0.6 : 1)
        .accessibilityAddTraits(on ? [.isSelected, .isButton] : .isButton)
    }
}

/// Chips laid out in lines that wrap.
struct TeamFlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(subviews, width: proposal.width ?? .infinity)
        let height = rows.last.map { $0.y + $0.height } ?? 0
        let width = rows.map(\.width).max() ?? 0
        return CGSize(width: proposal.width ?? width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for row in arrange(subviews, width: bounds.width) {
            var x = bounds.minX
            for index in row.indexes {
                let size = subviews[index].sizeThatFits(.unspecified)
                subviews[index].place(at: CGPoint(x: x, y: bounds.minY + row.y), proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
        }
    }

    private func arrange(_ subviews: Subviews, width: CGFloat) -> [(indexes: [Int], y: CGFloat, height: CGFloat, width: CGFloat)] {
        var rows: [(indexes: [Int], y: CGFloat, height: CGFloat, width: CGFloat)] = []
        var current: [Int] = []
        var x: CGFloat = 0
        var y: CGFloat = 0
        var height: CGFloat = 0
        for index in subviews.indices {
            let size = subviews[index].sizeThatFits(.unspecified)
            if !current.isEmpty, x + size.width > width {
                rows.append((current, y, height, x - spacing))
                y += height + spacing
                current = []
                x = 0
                height = 0
            }
            current.append(index)
            x += size.width + spacing
            height = max(height, size.height)
        }
        if !current.isEmpty { rows.append((current, y, height, x - spacing)) }
        return rows
    }
}
