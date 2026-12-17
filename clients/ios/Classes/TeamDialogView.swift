//
//  TeamDialogView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamDialogView.swift: the team dialog, a sheet with the web dialog's five tabs (media/js/newsblur/reader/reader_team.js):
/// Members, with roles, invites, the join link, handing the team over and leaving; Folders, with each folder's settings
/// (TeamFoldersView.swift); Coverage (TeamCoverageView.swift); Activity, the team's log with Undo on a bulk mark for 7
/// days; and Billing, which comes with the team plans in the App Store. It is drawn from GET /team/ (apps/team/views.py
/// load_team), each control sends its own change and the dialog draws the team the server answers with. It reads the
/// team again whenever the feed list loads (TeamFeedList.didUpdateNotification), which a teammate's change reaches
/// through the realtime reload:feeds. The rules it follows are in TeamDialog.swift and TeamActivityLog.swift.

/// What the dialog asks before a change that can't be taken back by the same person: removing a teammate, leaving,
/// asking a teammate to take the team over, and undoing a bulk mark.
struct TeamDialogQuestion: Identifiable, Equatable {
    let title: String
    let message: String?
    let button: String
    let destructive: Bool
    let change: TeamDialogChange

    var id: String { change.key }
}

@MainActor final class TeamDialogModel: ObservableObject {
    enum Load: Equatable {
        case loading
        case failed(String)
        case loaded
        /// GET /team/ says the account is on no team, after leaving it here or elsewhere.
        case noTeam
    }

    @Published private(set) var load: Load = .loading
    @Published private(set) var team: TeamDialogTeam? {
        // TeamDialogView.swift: a new payload's bill is built again the next time the Billing tab is drawn.
        didSet { billBuilt = false }
    }
    @Published private(set) var tab: TeamDialogTab
    /// How the owner's formatted bill is built (TeamBillingRules.tab), which tests replace to count the builds.
    var buildBill: (TeamDialogTeam) -> TeamBillingTab? = TeamBillingRules.tab
    /// The formatted bill of the payload shown, once the Billing tab has been drawn for it.
    private var bill: TeamBillingTab?
    private var billBuilt = false
    @Published private(set) var busy: Set<String> = []
    @Published private(set) var errors: [String: String] = [:]
    /// The pill beside the title: what a change is doing, or what it did.
    @Published private(set) var status: String?
    @Published private(set) var leftTeam: String?
    /// A role picked while its change is out, shown at once.
    @Published private(set) var pendingRoles: [Int: String] = [:]
    @Published var question: TeamDialogQuestion?
    @Published var nameDraft = ""
    @Published var inviteEmails = ""
    @Published var inviteRole = "member"
    @Published var inviteFolderIds: Set<Int> = []
    @Published var inviteGroupIds: Set<Int> = []
    @Published var handOverTo: Int?

    @Published private(set) var activity: [TeamActivityEntry] = []
    @Published private(set) var activityHasMore = false
    @Published private(set) var activityLoading = false
    @Published private(set) var activityError: String?
    /// What each Undo pressed in the log said, by its undo record.
    @Published private(set) var undoResults: [Int: TeamUndoResult] = [:]
    /// What the last Undo of the team's reorganization answered, as the lines the Activity tab shows over the log
    /// (TeamReorganize.undoLines): nil until one goes through, and again once another is sent.
    @Published private(set) var reorganizeOutcome: [TeamSentence]?
    /// The reorganizations an answer to Undo said were undone, which offer no Undo even before the log is read again.
    @Published private(set) var reorganizationsUndone: Set<Int> = []
    /// The reorganizations whose Undo got no answer, each until a read of the log shows it undone or its Undo is sent
    /// again. Sending the Undo of one leaves what is kept for another.
    private(set) var lostReorganizeUndos: Set<Int> = []
    /// The team and role each Undo of a reorganization was asked for, by its change's key: an answer that comes once the
    /// dialog holds another team or role shows nowhere.
    private var reorganizeAskedFor: [String: (teamId: Int, role: String)] = [:]
    /// Reads the feed list again (TeamDialogPresenter), once a read of the log shows that an Undo whose answer was lost
    /// went through: the server's reload:feeds reaches the app only over the socket, and a socket that was closed then
    /// catches up with the counts alone.
    var feedListChanged: (() -> Void)?
    /// Who edits the team's folders as picked while that change is out, shown at once.
    @Published private(set) var pendingMembersEdit: Bool?
    /// Whether this device's App Store storefront allows the link to the web's team plans, asked once as the dialog
    /// opens (askStorefront) and kept while it is open; nil until it answers.
    @Published private(set) var storefrontAllowsLinkOut: Bool?
    /// Where the profile says team plans are on the web (team_plans_url), which tests hand in themselves.
    var plansURL: @MainActor () -> URL? = { TeamPlanViewer.current.plansURL }

    /// The Folders and Coverage tabs (TeamFoldersView.swift, TeamCoverageView.swift).
    let folders: TeamFoldersModel
    /// The Notifications tab (TeamNotificationsView.swift), which reads nothing until it is shown for a team.
    let notifications: TeamNotifyModel
    /// The rule editor of a folder's settings and a site's (TeamRuleEditorView.swift), drawing from notifications.
    let rules: TeamRuleEditorModel
    /// What is done to the team's channels in the Notifications tab (TeamChannelActions.swift).
    let channels: TeamChannelsModel
    /// Quiet hours, alert settings, and keyword/spike alerts in the Notifications tab (TeamAlerts.swift).
    let alerts: TeamAlertsModel
    /// Branding, scheduled email digests, daily AI briefing, weekly reports, and folder publishing (TeamDigests.swift).
    let digests: TeamDigestsModel
    /// Team library, suggestions, newsletter addresses, page watchers, starters, imports, and transcripts (TeamSources.swift).
    let sources: TeamSourcesModel
    /// Shared AI prompt filters, folder Ask AI, story translation, archive search, saved searches, trackers, usage & BYOK (TeamSearchAI.swift).
    let searchAI: TeamSearchAIModel
    /// Team groups, client workspaces, usage dashboard, Google/Microsoft OIDC, TOTP 2FA & Enterprise compliance (TeamAdminSecurity.swift).
    let adminSecurity: TeamAdminSecurityModel
    /// Invoice & PO billing profile, Tax IDs, purchase orders, and printable receipts (TeamBillingInvoices.swift).
    let billingInvoices: TeamBillingInvoicesModel
    /// Team API keys, MCP/CLI config, 8-provider story connectors, Zapier/IFTTT/n8n hooks, MS Teams & calendar feed (TeamIntegrations.swift).
    let integrations: TeamIntegrationsModel
    /// The Security tab (TeamSecurityView.swift), which reads nothing until it is shown to the team's owner or a manager.
    let security: TeamSecurityModel
    /// The viewer's personal email line at the top of Members (TeamPersonalEmailView.swift), which reads nothing until
    /// Members is shown for a team: the signed in account's one model, which Preferences' Account draws too.
    let personalEmail: TeamPersonalEmailModel
    /// Whether this dialog has read the personal email, which it does the first time Members is drawn.
    private var personalEmailOpened = false

    /// The folder whose settings opened the dialog, for the Folders tab.
    let folderId: Int?
    let viewer: TeamDialogViewer
    let requests: TeamRequesting
    /// What the app does once a change went through (TeamDialogPresenter): the feed list after leaving, renaming or
    /// taking the team over, and the counts and open stories after an undo.
    var after: ((TeamDialogChange, Any?) -> Void)?
    var observer: NSObjectProtocol?

    private var loadsSent = 0
    private var changesSent = 0
    private var changesOut = 0
    private var overlapped = false
    private var activityPage = 0
    private var activitySent = 0
    private var activityStale = true

    /// siteId and notify open a folder's settings at a site's own notifications or at its Notifications group, and
    /// ruleId opens the Notifications tab's checkup with that rule lit (TeamRuleEditorView.swift, the team menus and the
    /// story list's banner).
    init(tab: TeamDialogTab, folderId: Int? = nil, siteId: Int? = nil, notify: Bool = false, ruleId: Int? = nil,
         viewer: TeamDialogViewer, requests: TeamRequesting, personalEmail: TeamPersonalEmailModel? = nil) {
        self.tab = tab
        self.folderId = folderId
        self.viewer = viewer
        self.requests = requests
        self.folders = TeamFoldersModel(requests: requests, viewer: viewer, opening: tab == .folders ? folderId : nil,
                                        openingSite: siteId, notify: notify)
        self.notifications = TeamNotifyModel(requests: requests, viewerId: viewer.userId)
        self.rules = TeamRuleEditorModel(notify: notifications, requests: requests)
        self.channels = TeamChannelsModel(notify: notifications, requests: requests)
        self.alerts = TeamAlertsModel(requests: requests)
        self.digests = TeamDigestsModel(requests: requests)
        self.sources = TeamSourcesModel(requests: requests)
        self.searchAI = TeamSearchAIModel(requests: requests)
        self.adminSecurity = TeamAdminSecurityModel(requests: requests)
        self.billingInvoices = TeamBillingInvoicesModel(requests: requests)
        self.integrations = TeamIntegrationsModel(requests: requests)
        self.security = TeamSecurityModel(requests: requests)
        self.personalEmail = personalEmail ?? TeamPersonalEmailModel(requests: requests)
        security.dialog = self
        folders.dialog = self
        rules.dialog = self
        rules.folders = folders
        channels.dialog = self
        channels.rules = rules
        channels.folders = folders
        alerts.dialog = self
        digests.dialog = self
        sources.dialog = self
        searchAI.dialog = self
        adminSecurity.dialog = self
        billingInvoices.dialog = self
        integrations.dialog = self
        if tab == .notifications, let ruleId { notifications.showCheckup(ruleId: ruleId) }
        // TeamDialogView.swift: a test sent to teammates is logged, so Activity is read again when it is next shown.
        notifications.testSent = { [weak self] in self?.activityStale = true }
    }

    /// "Open the checkup" in a rule's Reach: the Notifications tab by folder with the rule lit.
    func openCheckup(ruleId: Int) {
        notifications.showCheckup(ruleId: ruleId)
        select(.notifications)
    }

    /// A rule in the Notifications tab's rules list opens its place's editor: a folder's settings at the
    /// Notifications group, or a site's own notifications in the first team folder holding it that the viewer gets.
    func openRule(_ rule: TeamNotifyRule) {
        let folderId: Int?
        if rule.place.isSite {
            let listed = rule.place.folderIds.first { folders.listing?.folder($0) != nil }
            folderId = listed ?? rule.place.folderIds.first
        } else {
            folderId = rule.place.folderId
        }
        guard let folderId else { return }
        tab = .folders
        folders.open(folderId, fromCoverage: false, siteId: rule.place.isSite ? rule.place.feedId : nil, notify: true,
                     fromNotifications: true)
        if team != nil { folders.show(.folders) }
    }

    /// The Notifications tab reads the team's rules, limits and checkup whenever it is shown for a team, and again each
    /// time the team is read while it shows. An account on no team asks nothing.
    private func showNotifications() {
        guard tab == .notifications, let team else { return }
        notifications.load(teamId: team.id)
        alerts.load(teamId: team.id)
    }

    /// The Security tab reads GET /team/sso whenever it is shown to the team's owner or a manager, and again each time
    /// the team is read while it shows. A member, and an account on no team, ask nothing; a reader who stops being the
    /// owner or a manager while it shows leaves it.
    private func showSecurity() {
        guard tab == .security else { return }
        guard let team, TeamSecurityRules.visible(team) else { return security.tabLeft() }
        security.show(teamId: team.id, role: team.role)
    }

    /// Members was drawn (TeamMembersTab): the personal email line reads GET /team/sso/personal_email the first time,
    /// once for the dialog. The dialog opens only for an account the feed list puts on a team
    /// (TeamDialogPresenter.present), and one whose read of the team says it is on none, or hasn't answered, asks
    /// nothing.
    func membersShown() {
        guard let team, TeamDialogRules.shownTab(tab, team: team) == .members, !personalEmailOpened else { return }
        personalEmailOpened = true
        personalEmail.open()
    }

    deinit {
        if let observer { NotificationCenter.default.removeObserver(observer) }
    }

    var abilities: TeamDialogAbilities { team.map(TeamDialogRules.abilities) ?? TeamDialogAbilities() }

    /// What every place in the dialog that leads to the web's team plans draws: the Members tab's notice of an ended
    /// team and its take over request, the Billing tab's Bring it back and its foot, and the no team tab
    /// (TeamPlanRules.webPlans).
    var webPlans: TeamWebPlans { TeamPlanRules.webPlans(plansURL(), storefrontAllows: storefrontAllowsLinkOut) }

    /// Asks this device's storefront whether the dialog may link to the web's team plans. The dialog asks once, as it
    /// opens (TeamDialogPresenter.present), so a storefront changed while the app runs counts from the next dialog.
    func askStorefront(_ reader: TeamStorefrontReader) {
        TeamStorefrontQuestion.ask(reader) { [weak self] allowed in self?.storefrontAllowsLinkOut = allowed }
    }

    /// The owner's formatted bill, for drawing the Billing tab. It formats every reader's amount and date, so it is
    /// built the first time the tab is drawn for a payload and kept until the next one, never for another tab.
    func billingTab() -> TeamBillingTab? {
        if billBuilt { return bill }
        bill = team.flatMap(buildBill)
        billBuilt = true
        return bill
    }

    // MARK: - Reading the team

    /// GET /team/. Only the newest read is drawn, and a failed one leaves the team that is shown.
    func reload() {
        loadsSent += 1
        let sent = loadsSent
        requests.get("/team/", [:]) { [weak self] response in
            guard let self, sent == self.loadsSent else { return }
            guard let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 else {
                if self.team == nil, self.leftTeam == nil {
                    self.load = .failed(TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:]))
                }
                return
            }
            self.take(TeamDialogTeam(json: answer["team"]))
            if self.tab == .activity, self.activityStale { self.loadActivity(page: 1) }
            if self.team != nil { self.folders.show(self.tab) }
            self.showNotifications()
            self.showSecurity()
        }
    }

    /// The feed list loaded again: a teammate's change, or the viewer's own, may have changed the team.
    func teamFeedListChanged() {
        activityStale = true
        reload()
        folders.feedListChanged(showing: tab)
    }

    private func take(_ fresh: TeamDialogTeam?) {
        let before = team
        team = fresh
        load = fresh == nil ? .noTeam : .loaded
        // TeamDialogView.swift: what an Undo of a reorganization said belongs to the team and role that asked.
        if before != nil, before?.id != fresh?.id || before?.role != fresh?.role { dropReorganizeUndo() }
        guard let fresh else { return }
        // TeamDialogView.swift: a name being typed stays; one nobody touched follows a rename made elsewhere.
        if nameDraft.isEmpty || nameDraft == before?.name { nameDraft = fresh.name }
        let candidates = TeamDialogRules.handOverCandidates(fresh)
        if !candidates.contains(where: { $0.userId == handOverTo }) { handOverTo = candidates.first?.userId }
    }

    func select(_ tab: TeamDialogTab) {
        let left = self.tab == .notifications && tab != .notifications
        let leftSecurity = self.tab == .security && tab != .security
        self.tab = tab
        if tab == .activity, activityStale, team != nil { loadActivity(page: 1) }
        if team != nil { folders.show(tab) }
        // TeamDialogView.swift: leaving the Notifications tab closes a channel's sheet, and the signing secret it may
        // show with it, and stops reading the channels again; coming back reads again for a test post on its way.
        if left { channels.tabLeft() }
        if tab == .notifications { channels.tabShown() }
        showNotifications()
        // TeamDialogView.swift: leaving the Security tab empties the client secret's field and stops the test sign in's
        // reading again; coming back reads the tab again.
        if leftSecurity { security.tabLeft() }
        showSecurity()
    }

    /// "Add a channel" in a rule's "Also post to": the Notifications tab with the Channels group's "Add a channel"
    /// open.
    func openAddChannel() {
        select(.notifications)
        channels.openAdd()
    }

    /// A folder's settings, from a menu or the banner while the dialog is open, or from Coverage, at its Notifications
    /// group or a site's own notifications when asked.
    func openFolder(_ folderId: Int?, fromCoverage: Bool = false, siteId: Int? = nil, notify: Bool = false) {
        tab = .folders
        folders.open(folderId, fromCoverage: fromCoverage, siteId: siteId, notify: notify)
        if team != nil { folders.show(.folders) }
    }

    // MARK: - Changes

    /// Asks first where the web asks, in its words, and sends anything else at once.
    func ask(_ change: TeamDialogChange) {
        guard let team else { return }
        switch change {
        case let .remove(userId):
            guard let member = team.members.first(where: { $0.userId == userId }) else { return }
            let words = TeamDialogText.removeConfirmation(member, team: team)
            question = TeamDialogQuestion(title: words.question, message: words.message, button: words.button,
                                          destructive: true, change: change)
        case .leave:
            let words = TeamDialogText.leaveConfirmation(team)
            question = TeamDialogQuestion(title: words.question, message: words.message, button: words.button,
                                          destructive: true, change: change)
        case let .handOver(userId):
            guard let member = team.members.first(where: { $0.userId == userId }) else { return }
            question = TeamDialogQuestion(title: TeamDialogText.handOverQuestion(member, team: team),
                                          message: TeamDialogText.handOverNote(team),
                                          button: NBLocalization.text("Ask them to take over"), destructive: false, change: change)
        case let .undo(undoId):
            guard let entry = activity.first(where: { $0.undoId == undoId && $0.isUndoEntry }) else { return }
            question = TeamDialogQuestion(title: TeamActivityLog.undoQuestion(entry), message: nil,
                                          button: NBLocalization.text("Undo"), destructive: false, change: change)
        case let .undoReorganize(reorganizationId):
            guard let entry = activity.first(where: { $0.reorganizationId == reorganizationId && $0.isReorganizeEntry }),
                  offersReorganizeUndo(entry) else { return }
            let words = TeamReorganize.undoQuestion(team.name)
            question = TeamDialogQuestion(title: words.title, message: words.message,
                                          button: NBLocalization.text("Undo"), destructive: false, change: change)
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

    /// Sends one change. Its control shows its own refusal and stays off while it is out. Two changes can be out at once
    /// and answer in either order, so only the newest change's answer is drawn, and once every change is in after an
    /// overlap the team is read again (reader_team.js act and settle_changes).
    func send(_ change: TeamDialogChange) {
        guard let team, !busy.contains(change.key) else { return }
        if let problem = problem(change) {
            errors[change.key] = problem
            return
        }
        if case let .changeRole(userId, role) = change { pendingRoles[userId] = role }
        if case let .membersEditFolders(allowed) = change { pendingMembersEdit = allowed }
        if case let .invite(emails, role, folderIds, groupIds) = change {
            send(.invite(emails: emails.trimmingCharacters(in: .whitespacesAndNewlines),
                         role: TeamDialogRules.inviteRole(team, picked: role),
                         folderIds: folderIds,
                         groupIds: groupIds), checked: team)
            return
        }
        send(change, checked: team)
    }

    private func send(_ change: TeamDialogChange, checked team: TeamDialogTeam) {
        let key = change.key
        busy.insert(key)
        errors[key] = nil
        status = NBLocalization.text("Saving...")
        changesSent += 1
        changesOut += 1
        if changesOut > 1 { overlapped = true }
        let sent = changesSent
        // TeamDialogView.swift: what an earlier undo of the team's reorganization said goes once another is sent, and
        // the answer to this one belongs to the team and role asking. Only this reorganization's lost answer is
        // forgotten: another's stays until a read of the log shows it undone.
        if case let .undoReorganize(reorganizationId) = change {
            reorganizeOutcome = nil
            lostReorganizeUndos.remove(reorganizationId)
            reorganizeAskedFor[change.key] = (team.id, team.role)
        }
        let request = TeamDialogRules.request(change, teamId: team.id)
        requests.post(request) { [weak self] response in
            self?.answered(change, response: response, sent: sent)
        }
    }

    private func problem(_ change: TeamDialogChange) -> String? {
        switch change {
        case let .rename(name): return TeamDialogRules.nameProblem(name)
        case let .invite(emails, _, _, _): return TeamDialogRules.inviteProblem(emails)
        default: return nil
        }
    }

    private func answered(_ change: TeamDialogChange, response: Any?, sent: Int) {
        busy.remove(change.key)
        changesOut -= 1
        if case let .changeRole(userId, _) = change { pendingRoles[userId] = nil }
        if case .membersEditFolders = change { pendingMembersEdit = nil }
        if case let .undo(undoId) = change {
            undone(undoId, response: response)
        } else if case .undoReorganize = change {
            reorganizationUndone(change, response: response)
        } else {
            switch TeamDialogRules.answer(response) {
            case let .refused(message):
                errors[change.key] = message
                status = nil
            case let .done(fresh):
                activityStale = true
                // TeamDialogView.swift: a read of the team still out was asked before this change went through, so its
                // answer may not hold it; it is dropped, and a later feed list load reads the team again.
                loadsSent += 1
                if change == .leave {
                    leftTeam = team?.name
                    team = nil
                    load = .noTeam
                } else if let fresh, sent == changesSent {
                    take(fresh)
                }
                followSent(change, response: response)
                // TeamDialogView.swift: who may edit the team's folders changed, so the folders and Coverage are read
                // again for what this viewer may now press.
                if case .membersEditFolders = change { folders.editingChanged() }
                showStatus(savedMessage(change))
                after?(change, response)
            }
        }
        if changesOut == 0, overlapped {
            overlapped = false
            reload()
        }
    }

    /// What a change that went through leaves in the fields that sent it.
    private func followSent(_ change: TeamDialogChange, response: Any?) {
        switch change {
        case let .invite(emails, _, _, _):
            // TeamDialogView.swift: what was typed while the invites were out stays.
            if inviteEmails.trimmingCharacters(in: .whitespacesAndNewlines) == emails {
                inviteEmails = ""
                inviteFolderIds = []
                inviteGroupIds = []
            }
        default:
            break
        }
    }

    private func undone(_ undoId: Int, response: Any?) {
        let kind = activity.first { $0.undoId == undoId && $0.isUndoEntry }?.undoKind
        let result = TeamReadStatus.undoResult(response as? [String: Any], kind: kind)
        undoResults[undoId] = result
        status = nil
        if result.ok {
            showStatus(NBLocalization.text("Undone"))
            after?(.undo(undoId: undoId), response)
        }
        // TeamDialogView.swift: the log is read again either way, so the entry stops offering Undo and the entry saying
        // it was undone appears.
        loadActivity(page: 1)
    }

    /// An undo of the team's reorganization answered (POST /team/undo_reorganize): what came of it shows over the log,
    /// that entry stops offering Undo at once, and a refusal shows the server's message under the entry. An answer for
    /// a team or role the dialog no longer holds shows nowhere. An answer that never came says so, and a later read of
    /// the log that shows the undo went through takes that back. The log is read again either way, so Undo moves to the
    /// entry the server now says can be undone, if any. The feed list follows the reload:feeds the server sends.
    private func reorganizationUndone(_ change: TeamDialogChange, response: Any?) {
        guard case let .undoReorganize(reorganizationId) = change else { return }
        status = nil
        let asked = reorganizeAskedFor.removeValue(forKey: change.key)
        let stillAsking = asked != nil && asked?.teamId == team?.id && asked?.role == team?.role
        switch TeamDialogRules.answer(response) {
        case let .refused(message):
            guard stillAsking else { break }
            errors[change.key] = message
            let lost = TeamReadStatus.intValue((response as? [String: Any])?["code"]) == nil
            if lost { lostReorganizeUndos.insert(reorganizationId) }
        case .done:
            after?(change, response)
            guard stillAsking else { break }
            reorganizeOutcome = TeamReorganize.undoLines(response as? [String: Any] ?? [:])
            reorganizationsUndone.insert(reorganizationId)
            showStatus(NBLocalization.text("Undone"))
        }
        loadActivity(page: 1)
    }

    /// A read of the log that shows an Undo whose answer was lost went through: the line saying it didn't go away, the
    /// entry stops offering Undo, and the feed list is read again, once however many it shows.
    private func settleLostReorganizeUndo() {
        let settled = lostReorganizeUndos.filter { TeamReorganize.showsUndone(activity, reorganizationId: $0) }
        guard !settled.isEmpty else { return }
        for reorganizationId in settled {
            lostReorganizeUndos.remove(reorganizationId)
            errors[TeamDialogChange.undoReorganize(reorganizationId: reorganizationId).key] = nil
            reorganizationsUndone.insert(reorganizationId)
        }
        feedListChanged?()
    }

    /// Another team or role: nothing an Undo of a reorganization said stays.
    private func dropReorganizeUndo() {
        reorganizeOutcome = nil
        reorganizationsUndone = []
        lostReorganizeUndos = []
        for key in errors.keys where key.hasPrefix("reorganize:") { errors[key] = nil }
    }

    private func savedMessage(_ change: TeamDialogChange) -> String {
        switch change {
        case let .invite(emails, _, _, _):
            return NBLocalization.plural("Invites sent", count: NSNumber(value: TeamDialogRules.inviteCount(emails)))
        case .handOver: return NBLocalization.text("Request sent")
        case .acceptHandOver: return NBLocalization.text("The team is yours")
        case .leave: return NBLocalization.text("You left the team")
        default: return NBLocalization.text("Saved")
        }
    }

    func showStatus(_ text: String) {
        status = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
            if self?.status == text { self?.status = nil }
        }
    }

    /// The pill while one of the Folders or Coverage changes is out, and cleared by its refusal; a channel change says
    /// what it is doing ("Removing...").
    func showSaving(_ text: String = NBLocalization.text("Saving...")) {
        status = text
    }

    func clearStatus() {
        status = nil
    }

    func markActivityStale() {
        activityStale = true
    }

    // MARK: - Activity

    /// A page of the log (GET /team/activity), PAGE_SIZE entries at a time, newest first, by offset. Reading the first
    /// page again supersedes any page still out. An entry logged between two pages pushes the last ones shown onto the
    /// next page, so entries already shown are left out by id, and a page that adds nothing asks for the one after it
    /// until one does or the server says there are no more.
    func loadActivity(page: Int) {
        guard let team else { return }
        if page > 1, activityLoading { return }
        activitySent += 1
        let sent = activitySent
        activityLoading = true
        activityError = nil
        if page == 1 { activityStale = false }
        let request = TeamDialogRules.activityRequest(teamId: team.id, page: page)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self, sent == self.activitySent else { return }
            self.activityLoading = false
            guard let answer = response as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1 else {
                self.activityError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            let entries = (answer["activities"] as? [Any] ?? []).compactMap(TeamActivityEntry.init(json:))
            let hasMore = (answer["has_more"] as? NSNumber)?.boolValue == true
            self.activityPage = page
            self.activityHasMore = hasMore
            if page == 1 {
                self.activity = entries
                self.settleLostReorganizeUndo()
                return
            }
            let shown = Set(self.activity.map(\.id))
            let added = entries.filter { !shown.contains($0.id) }
            self.activity += added
            self.settleLostReorganizeUndo()
            if added.isEmpty, hasMore { self.loadActivity(page: page + 1) }
        }
    }

    func loadMoreActivity() {
        loadActivity(page: activityPage + 1)
    }

    /// Whether an entry offers Undo now: its record lasts, and it hasn't been pressed, or the press got no answer.
    func offersUndo(_ entry: TeamActivityEntry) -> Bool {
        guard entry.offersUndo, let undoId = entry.undoId else { return false }
        return undoResults[undoId].map(\.retry) ?? true
    }

    /// Whether an entry offers Undo of the team's reorganization: the server says it can be undone now, and the viewer
    /// is the team's owner or a manager. A member is never offered it, whatever an entry says (reader_team.js
    /// reorganize_undo_offered).
    func offersReorganizeUndo(_ entry: TeamActivityEntry) -> Bool {
        guard let reorganizationId = entry.reorganizationId, !reorganizationsUndone.contains(reorganizationId) else { return false }
        return entry.reorganizeUndoable && abilities.fullActivity
    }
}

// MARK: - The dialog

struct TeamDialogView: View {
    @ObservedObject var model: TeamDialogModel
    var close: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            header
            if model.team != nil {
                tabBar
            }
            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    content
                }
                .padding(20)
                .frame(maxWidth: 700, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            // TeamDialogView.swift: scrolling puts the keyboard away, since a multi-line field keeps it up otherwise.
            .scrollDismissesKeyboard(.immediately)
            // TeamDialogView.swift: each tab opens at its top, not where the last one was scrolled to.
            .id(model.tab)
            .modifier(TeamNotifyRefresh(model: model))
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
        .alert(Text(verbatim: model.question?.title ?? ""), isPresented: Binding(
            get: { model.question != nil }, set: { if !$0 { model.cancelQuestion() } }), presenting: model.question) { question in
            Button(NBLocalization.text("Cancel"), role: .cancel) { model.cancelQuestion() }
            Button(question.button, role: question.destructive ? .destructive : nil) { model.confirm() }
        } message: { question in
            if let message = question.message { Text(verbatim: message) }
        }
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "person.3.fill")
                .foregroundColor(TeamSheetLook.accent)
                .padding(.top, 4)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(NBLocalization.text("Team"))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                if let team = model.team {
                    Text(verbatim: team.name)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 20, .title3))
                        .foregroundColor(TeamSheetLook.text)
                        .lineLimit(2)
                    HStack(spacing: 8) {
                        Text(verbatim: TeamDialogText.planName(team.plan))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                        // TeamDialogView.swift: the pill that says what a change is doing or did, beside the plan so
                        // the team's name keeps its width.
                        if let status = model.status {
                            Text(verbatim: status)
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                                .foregroundColor(TeamSheetLook.accent)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 2)
                                .background(Capsule().fill(TeamSheetLook.rowBackground))
                                .accessibilityAddTraits(.updatesFrequently)
                        }
                    }
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 8)
            Button(NBLocalization.text("Close"), action: close)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                .foregroundColor(TeamSheetLook.accent)
        }
        .padding(.horizontal, 20)
        .padding(.top, 18)
        .padding(.bottom, 12)
    }

    private var tabBar: some View {
        // TeamDialogView.swift: the tab the dialog opens on, or is switched to from elsewhere, is scrolled into view.
        ScrollViewReader { proxy in
            tabChips
                .onAppear { proxy.scrollTo(model.tab, anchor: .center) }
                .onChange(of: model.tab) { _, tab in withAnimation { proxy.scrollTo(tab, anchor: .center) } }
        }
    }

    private var tabChips: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                // TeamDialogView.swift: only the owner gets Billing (TeamDialogRules.tabs).
                ForEach(TeamDialogRules.tabs(model.team)) { tab in
                    let selected = tab == TeamDialogRules.shownTab(model.tab, team: model.team)
                    Button { model.select(tab) } label: {
                        Text(verbatim: tab.title)
                            .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 15, .subheadline))
                            .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                            .padding(.horizontal, 14)
                            .padding(.vertical, 7)
                            .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.rowBackground))
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                    .accessibilityIdentifier("team-tab-\(tab.rawValue)")
                    .id(tab)
                }
            }
            .padding(.horizontal, 20)
        }
        .padding(.bottom, 12)
    }

    @ViewBuilder private var content: some View {
        switch model.load {
        case .loading:
            ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
        case let .failed(message):
            TeamNotice(kind: .error, title: nil, text: message)
            TeamButton(title: NBLocalization.text("Try again"), style: .primary, action: model.reload)
        case .noTeam:
            if let left = model.leftTeam {
                TeamNotice(kind: .info, title: nil, text: TeamDialogText.leftNotice(left))
            }
            noTeam
        case .loaded:
            if let team = model.team {
                switch TeamDialogRules.shownTab(model.tab, team: team) {
                case .members: TeamMembersTab(model: model, team: team)
                case .activity: TeamActivityTab(model: model, team: team)
                case .folders: TeamFoldersTab(dialog: model, model: model.folders, team: team)
                case .coverage: TeamCoverageTab(dialog: model, model: model.folders, team: team)
                case .notifications: TeamNotificationsTab(dialog: model, model: model.notifications, team: team)
                case .security:
                    TeamAdminSecurityEmbeddedTab(
                        dialog: model,
                        adminSecurity: model.adminSecurity,
                        security: model.security,
                        folders: model.folders,
                        team: team
                    )
                case .billing:
                    if let billing = model.billingTab() {
                        TeamBillingTabView(team: team, tab: billing, webPlans: model.webPlans)
                    }
                    TeamBillingInvoicesSectionView(model: model.billingInvoices, team: team)
                }
            }
        }
    }

    /// An account on no team: what a team is, what each plan costs in the server's words at the rates sold now
    /// (team_rates), the line that team plans are managed on the web with its button where the storefront allows it,
    /// and how to join one (reader_team.js make_none_tab).
    private var noTeam: some View {
        let viewer = TeamPlanViewer.current
        return TeamGroup(title: NBLocalization.text("Premium Team")) {
            TeamRow(title: NBLocalization.text("What a team is"), text: TeamPlanText.whatATeamIs)
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("What it costs"), text: TeamPlanText.whatItCosts) {
                ForEach(TeamPlans.all.filter { viewer.rates?[$0] != nil }, id: \.self) { plan in
                    TeamValue(title: TeamDialogText.planName(plan), detail: viewer.rates?[plan]?.message)
                }
                TeamWebPlansLink(plans: model.webPlans)
            }
            TeamRowDivider()
            TeamRow(title: NBLocalization.text("Joining a team?"),
                    text: NBLocalization.text("Open the invite email or the join link a teammate sent you."))
        }
    }
}

/// Pull to refresh on the Notifications tab alone, which reads its rules, limits and checkup again.
private struct TeamNotifyRefresh: ViewModifier {
    @ObservedObject var model: TeamDialogModel

    func body(content: Content) -> some View {
        if model.tab == .notifications, let team = model.team {
            content.refreshable {
                model.alerts.load(teamId: team.id)
                await model.notifications.refresh()
            }
        } else {
            content
        }
    }
}

// MARK: - Members

struct TeamMembersTab: View {
    @ObservedObject var model: TeamDialogModel
    let team: TeamDialogTeam
    @State private var timeOffMember: TeamDialogMember?

    private var abilities: TeamDialogAbilities { TeamDialogRules.abilities(team) }

    var body: some View {
        if let transfer = team.transfer, transfer.isPendingOwner {
            transferRequest(transfer)
        }
        if !team.isActive {
            TeamNotice(kind: .warning, title: nil, text: TeamDialogText.endedNotice(team)) {
                // TeamDialogView.swift: paying for the plan again brings the team back, on the web, where team plans
                // are bought (TeamPlansView.swift).
                if team.role == "owner" {
                    TeamWebPlansLink(plans: model.webPlans)
                }
            }
        }
        // TeamDialogView.swift: the viewer's own personal email, where the web's card is (reader_team.js
        // make_members_tab), since the app shows the account's email nowhere else.
        TeamPersonalEmailLine(model: model.personalEmail)
        if abilities.rename && team.nameNeedsConfirming {
            TeamGroup(title: NBLocalization.text("Name your team")) {
                TeamRow(title: NBLocalization.text("Team name"),
                        text: NBLocalization.text("Your team is named after you until you pick a name. Teammates and everyone you invite see it.")) {
                    nameField(saveTitle: NBLocalization.text("Save name"), always: true)
                }
            }
        }
        // TeamDialogView.swift: the Team group is drawn whenever Members is, so its appearing is Members opening.
        teamGroup
            .onAppear { model.membersShown() }
        // TeamDialogView.swift: Reading together places, presence opt-out (Q12) and While you were out threshold (Q13).
        TeamReadingSettingsGroup()
        // TeamDialogView.swift: Step 20 Digests, daily AI team briefing, weekly reports, branding, and folder publishing.
        TeamDigestsEntryGroup(dialog: model, team: team)
        // TeamDialogView.swift: Step 21 Sources (library, suggestions, newsletters, watchers, starters, imports, media).
        TeamSourcesEntryGroup(dialog: model, team: team)
        // TeamDialogView.swift: Step 22 Search & AI (archive search, Ask AI, trackers, prompt filters, translation, usage, BYOK).
        TeamSearchAIEntryGroup(dialog: model, team: team)
        // TeamDialogView.swift: Step 23 Admin & Security (groups, workspaces, usage dashboard, OIDC, TOTP 2FA, Enterprise compliance).
        TeamAdminSecurityEntryGroup(dialog: model, team: team)
        // TeamDialogView.swift: Step 25 Integrations (API keys, MCP/CLI, 8-provider story connectors, hooks, MS Teams, .ics calendar).
        TeamIntegrationsEntryGroup(dialog: model, team: team)
        TeamGroup(title: NBLocalization.text("Teammates")) {
            ForEach(Array(team.members.enumerated()), id: \.element.id) { index, member in
                if index > 0 { TeamRowDivider() }
                memberRow(member)
            }
        }
        .sheet(item: $timeOffMember) { target in
            let existing = TeamScheduleRules.timeOffForUser(team.timeOff, userId: target.userId)
            TeamTimeOffSheetView(
                team: team,
                member: target,
                existing: existing,
                folders: model.folders.listing?.folders ?? [],
                onSaved: {
                    model.reload()
                    model.folders.loadListing()
                    model.folders.loadCoverage()
                }
            )
        }
        if abilities.invite {
            inviteGroup
        }
        if abilities.handOver {
            handOverGroup
        }
        if abilities.leave {
            TeamGroup(title: NBLocalization.text("Leave")) {
                TeamRow(title: NBLocalization.text("Leave the team"), text: TeamDialogText.leaveRowHint(team)) {
                    TeamButton(title: NBLocalization.text("Leave the team"), style: .destructive,
                               disabled: model.busy.contains("leave")) { model.ask(.leave) }
                        .accessibilityIdentifier("team-leave")
                    TeamErrorText(text: model.errors["leave"])
                }
            }
        }
    }

    // MARK: The team

    private var teamGroup: some View {
        TeamGroup(title: NBLocalization.text("Team")) {
            if !(abilities.rename && team.nameNeedsConfirming) {
                TeamRow(title: NBLocalization.text("Name")) {
                    if abilities.rename {
                        nameField(saveTitle: NBLocalization.text("Save"), always: false)
                    } else {
                        Text(verbatim: team.name)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 16, .body))
                            .foregroundColor(TeamSheetLook.text)
                    }
                    if let line = TeamDialogText.ssoMemberLine(team) {
                        Text(verbatim: line)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.detail)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                TeamRowDivider()
            }
            // TeamDialogView.swift: flat-team principle — every teammate gets the Billing tab when billing is sent.
            if team.billing == nil && team.role != "owner" {
                TeamRow(title: NBLocalization.text("Plan")) {
                    TeamValue(title: TeamDialogText.planName(team.plan), detail: TeamBillingText.teammateLine(team))
                }
                TeamRowDivider()
            }
            // TeamDialogView.swift: everyone sees the team's maximum size, which its owner sets on the web, and how
            // many places are used.
            if let limit = team.seatLimit {
                TeamRow(title: NBLocalization.text("Team size"), text: TeamDialogText.openPlaces(team, limit: limit)) {
                    Text(verbatim: TeamDialogText.teamSize(team, limit: limit))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    TeamSeatsMeter(used: team.seatsUsed, limit: limit)
                }
            }
        }
    }

    private func nameField(saveTitle: String, always: Bool) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                TextField(NBLocalization.text("Team name"), text: $model.nameDraft)
                    .submitLabel(.done)
                    .onSubmit { model.send(.rename(name: model.nameDraft.trimmingCharacters(in: .whitespacesAndNewlines))) }
                    .teamField()
                    .accessibilityIdentifier("team-name")
                if always || model.nameDraft.trimmingCharacters(in: .whitespacesAndNewlines) != team.name {
                    TeamButton(title: model.busy.contains("name") ? NBLocalization.text("Saving...") : saveTitle, style: .primary,
                               disabled: model.busy.contains("name")) {
                        model.send(.rename(name: model.nameDraft.trimmingCharacters(in: .whitespacesAndNewlines)))
                    }
                }
            }
            TeamErrorText(text: model.errors["name"])
        }
    }

    // MARK: Teammates

    private func memberRow(_ member: TeamDialogMember) -> some View {
        let controls = TeamDialogRules.seatControls(team, viewer: model.viewer, member: member)
        let role = model.pendingRoles[member.userId] ?? member.role
        let memberOff = TeamScheduleRules.timeOffForUser(team.timeOff, userId: member.userId)
        let canTimeOff = TeamScheduleRules.canManageTimeOff(
            teamIsActive: team.isActive, canEditFolders: team.canEditFolders,
            targetUserId: member.userId, viewerId: model.viewer.userId
        )
        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                TeamAvatar(username: member.username, photoURL: member.photoURL)
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(verbatim: member.username)
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                            .foregroundColor(TeamSheetLook.text)
                            .lineLimit(1)
                        if model.viewer.isSelf(member) {
                            Text(NBLocalization.text("You"))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
                                .foregroundColor(TeamSheetLook.accent)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 1)
                                .background(Capsule().stroke(TeamSheetLook.accent, lineWidth: 1))
                        }
                    }
                    if let memberOff {
                        TeamTimeOffPill(entry: memberOff)
                    }
                    Text(verbatim: TeamDialogText.joined(member))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                }
                Spacer(minLength: 8)
                if !controls.changeRole {
                    Text(verbatim: TeamDialogText.roleName(member.role))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                        .foregroundColor(TeamSheetLook.detail)
                }
            }
            if controls.changeRole {
                TeamChoice(options: [("member", TeamDialogText.roleName("member")), ("manager", TeamDialogText.roleName("manager"))],
                           selected: role, disabled: model.busy.contains("role:\(member.userId)")) { picked in
                    model.send(.changeRole(userId: member.userId, role: picked))
                }
                .accessibilityIdentifier("team-role-\(member.username)")
            }
            if let explanation = TeamDialogText.roleExplanation(role) {
                Text(verbatim: explanation)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if canTimeOff || controls.remove {
                HStack(spacing: 10) {
                    if canTimeOff {
                        TeamButton(title: memberOff != nil ? NBLocalization.text("Edit Time off") : NBLocalization.text("Time off"),
                                   style: .secondary) {
                            if model.folders.listing == nil { model.folders.loadListing() }
                            timeOffMember = member
                        }
                    }
                    if controls.remove {
                        TeamButton(title: NBLocalization.text("Remove"), style: .destructive,
                                   disabled: model.busy.contains("remove:\(member.userId)")) { model.ask(.remove(userId: member.userId)) }
                            .accessibilityIdentifier("team-remove-\(member.username)")
                    }
                }
            }
            TeamErrorText(text: model.errors["role:\(member.userId)"] ?? model.errors["remove:\(member.userId)"])
        }
        .padding(14)
    }

    // MARK: Invites

    private var inviteGroup: some View {
        TeamGroup(title: NBLocalization.text("Invite")) {
            TeamRow(title: NBLocalization.text("Invite by email"), text: abilities.inviteManagers ?
                        NBLocalization.text("Put commas or new lines between addresses. Invites last 14 days.") :
                        NBLocalization.text("Put commas or new lines between addresses. Everyone you invite joins as a member, and invites last 14 days.")) {
                TeamTextEditor(text: $model.inviteEmails, placeholder: NBLocalization.text("name@example.com"), height: 76, isEmail: true)
                    .accessibilityIdentifier("team-invite-emails")
                if abilities.inviteManagers {
                    TeamFieldLabel(text: NBLocalization.text("They join as"))
                    TeamChoice(options: [("member", TeamDialogText.roleName("member")), ("manager", TeamDialogText.roleName("manager"))],
                               selected: model.inviteRole, disabled: false) { model.inviteRole = $0 }
                    if let explanation = TeamDialogText.roleExplanation(model.inviteRole) {
                        Text(verbatim: explanation)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                }
                TeamInvitePreselectionsView(model: model, team: team)
                if TeamDialogText.isFull(team) {
                    Text(verbatim: TeamDialogText.fullLine(team))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail)
                }
                TeamButton(title: model.busy.contains("invite") ? NBLocalization.text("Sending...") : NBLocalization.text("Send invites"),
                           style: .primary, disabled: model.busy.contains("invite")) {
                    model.send(.invite(
                        emails: model.inviteEmails,
                        role: model.inviteRole,
                        folderIds: Array(model.inviteFolderIds).sorted(),
                        groupIds: Array(model.inviteGroupIds).sorted()
                    ))
                }
                .accessibilityIdentifier("team-send-invites")
                TeamErrorText(text: model.errors["invite"])
            }
            if let invites = team.invites, !invites.isEmpty {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Waiting to join"), text: TeamDialogText.invitesWaiting(invites.count)) {
                    ForEach(invites) { invite in
                        inviteRow(invite)
                    }
                }
            }
            TeamRowDivider()
            joinLinkRow
        }
    }

    private func inviteRow(_ invite: TeamDialogInvite) -> some View {
        let key = TeamDialogChange.revokeInvite(inviteId: invite.id).key
        return VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: invite.email)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Text(verbatim: TeamDialogText.inviteMeta(invite))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 8)
                TeamButton(title: model.busy.contains(key) ? NBLocalization.text("Cancelling...") : NBLocalization.text("Cancel invite"),
                           style: .plain, disabled: model.busy.contains(key)) { model.send(.revokeInvite(inviteId: invite.id)) }
                    .accessibilityIdentifier("team-revoke-\(invite.id)")
            }
            TeamErrorText(text: model.errors[key])
        }
        .padding(.vertical, 4)
    }

    private var joinLinkRow: some View {
        TeamRow(title: NBLocalization.text("Join link"), text: NBLocalization.text("Anyone with the link can join, until it's turned off.")) {
            if let address = team.joinLinkURL {
                Text(verbatim: address)
                    .font(.system(size: 13, design: .monospaced))
                    .foregroundColor(TeamSheetLook.text)
                    .textSelection(.enabled)
                    .lineLimit(2)
                    .environment(\.layoutDirection, .leftToRight)
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
                    .accessibilityIdentifier("team-join-url")
                HStack(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Copy"), style: .secondary) {
                        UIPasteboard.general.string = address
                        model.showStatus(NBLocalization.text("Link copied"))
                    }
                    .accessibilityIdentifier("team-copy-link")
                    if let url = URL(string: address) {
                        ShareLink(item: url) {
                            Label(NBLocalization.text("Share"), systemImage: "square.and.arrow.up")
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.accent)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 8)
                                .background(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.accent, lineWidth: 1))
                        }
                    }
                }
                TeamLinkAction(title: NBLocalization.text("Make a new link"), note: NBLocalization.text("The link above stops working"),
                               disabled: model.busy.contains("join_link")) { model.send(.makeJoinLink) }
                TeamLinkAction(title: NBLocalization.text("Turn the link off"),
                               note: NBLocalization.text("Nobody can join with it until you make a new one"),
                               disabled: model.busy.contains("join_link")) { model.send(.turnOffJoinLink) }
                    .accessibilityIdentifier("team-link-off")
            } else {
                Text(NBLocalization.text("The team has no join link right now."))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail)
                TeamButton(title: NBLocalization.text("Make a join link"), style: .secondary,
                           disabled: model.busy.contains("join_link")) { model.send(.makeJoinLink) }
                    .accessibilityIdentifier("team-make-link")
            }
            TeamErrorText(text: model.errors["join_link"])
        }
    }

    // MARK: Handing the team over

    private func transferRequest(_ transfer: TeamDialogTransfer) -> some View {
        TeamNotice(kind: .accent, title: TeamDialogText.transferTitle(team), text: transfer.message) {
            // TeamDialogView.swift: under what taking it over costs in the server's words, the most a month can cost at
            // the size the team keeps, then who stays on and until when (reader_team.js make_transfer_request).
            if let most = TeamDialogText.transferMost(transfer) {
                Text(verbatim: most)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text(verbatim: TeamDialogText.transferText(team, transfer))
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            if TeamDialogRules.acceptsHandOverInApp(transfer) {
                HStack(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Accept"), style: .primary, disabled: model.busy.contains("transfer")) {
                        model.send(.acceptHandOver)
                    }
                    TeamButton(title: NBLocalization.text("Decline"), style: .secondary, disabled: model.busy.contains("transfer")) {
                        model.send(.declineHandOver)
                    }
                }
            } else {
                // TeamDialogView.swift: taking over a team that is paid for is paying for its plan, on the web, where team
                // plans are bought (TeamPlansView.swift); declining stays here.
                TeamWebPlansLink(plans: model.webPlans)
                TeamButton(title: NBLocalization.text("Decline"), style: .secondary, disabled: model.busy.contains("transfer")) {
                    model.send(.declineHandOver)
                }
            }
            TeamErrorText(text: model.errors["transfer"])
        }
    }

    private var handOverGroup: some View {
        let candidates = TeamDialogRules.handOverCandidates(team)
        return TeamGroup(title: NBLocalization.text("Hand over the team")) {
            if let transfer = team.transfer, !transfer.isPendingOwner {
                TeamRow(title: TeamDialogText.waitingFor(transfer), text: TeamDialogText.waitingUntil(transfer)) {
                    TeamButton(title: model.busy.contains("hand_over") ? NBLocalization.text("Cancelling...") : NBLocalization.text("Cancel the request"),
                               style: .secondary, disabled: model.busy.contains("hand_over")) { model.send(.cancelHandOver) }
                    TeamErrorText(text: model.errors["hand_over"])
                }
            } else if candidates.isEmpty {
                TeamRow(title: NBLocalization.text("New owner"), text: TeamDialogText.handOverNote(team)) {
                    Text(NBLocalization.text("Invite a teammate first, then you can hand the team over to them."))
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.detail)
                }
            } else {
                TeamRow(title: NBLocalization.text("New owner"), text: TeamDialogText.handOverNote(team)) {
                    HStack(spacing: 10) {
                        Picker(NBLocalization.text("New owner"), selection: Binding(
                            get: { model.handOverTo ?? candidates[0].userId }, set: { model.handOverTo = $0 })) {
                            ForEach(candidates) { member in
                                Text(verbatim: member.username).tag(member.userId)
                            }
                        }
                        .pickerStyle(.menu)
                        .tint(TeamSheetLook.accent)
                        .accessibilityIdentifier("team-hand-over-to")
                        TeamButton(title: model.busy.contains("hand_over") ? NBLocalization.text("Asking...") : NBLocalization.text("Ask them to take over"),
                                   style: .secondary, disabled: model.busy.contains("hand_over")) {
                            model.ask(.handOver(userId: model.handOverTo ?? candidates[0].userId))
                        }
                        .accessibilityIdentifier("team-hand-over")
                    }
                    TeamErrorText(text: model.errors["hand_over"])
                }
            }
        }
    }
}

// MARK: - Activity

struct TeamActivityTab: View {
    @ObservedObject var model: TeamDialogModel
    let team: TeamDialogTeam

    var body: some View {
        let fullLog = TeamDialogRules.abilities(team).fullActivity
        TeamGroup(title: NBLocalization.text("Activity")) {
            if !fullLog {
                Text(verbatim: TeamActivityLog.memberIntro)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(14)
                TeamRowDivider()
            }
            if let outcome = model.reorganizeOutcome {
                reorganizeOutcome(outcome)
                TeamRowDivider()
            }
            if model.activity.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    if let error = model.activityError {
                        TeamErrorText(text: error)
                        TeamButton(title: NBLocalization.text("Try again"), style: .secondary) { model.loadActivity(page: 1) }
                    } else if model.activityLoading {
                        ProgressView().frame(maxWidth: .infinity)
                    } else {
                        Text(verbatim: TeamActivityLog.emptyText(fullLog: fullLog))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                }
                .padding(14)
            } else {
                ForEach(Array(model.activity.enumerated()), id: \.element.id) { index, entry in
                    if index > 0 { TeamRowDivider() }
                    entryRow(entry)
                }
                if model.activityHasMore || model.activityError != nil {
                    TeamRowDivider()
                    VStack(alignment: .leading, spacing: 8) {
                        TeamErrorText(text: model.activityError)
                        TeamButton(title: model.activityLoading ? NBLocalization.text("Loading...") : NBLocalization.text("Show more"),
                                   style: .secondary, disabled: model.activityLoading, action: model.loadMoreActivity)
                    }
                    .padding(14)
                }
            }
        }
    }

    private func entryRow(_ entry: TeamActivityEntry) -> some View {
        let sentence = TeamActivityLog.sentence(entry, members: team.members, viewerRole: team.role)
        let undoKey = entry.undoId.map { TeamDialogChange.undo(undoId: $0).key }
        let reorganize = entry.reorganizeUndo
        let reorganizeOffered = reorganize != nil && model.offersReorganizeUndo(entry)
        return VStack(alignment: .leading, spacing: 6) {
            Text(sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 15, .body),
                                     bold: TeamSheetLook.font("WhitneySSm-Medium", 15, .body)))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Text(verbatim: TeamDialogDates.moment(entry.date))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                Spacer()
                if model.offersUndo(entry), let undoId = entry.undoId, let undoKey {
                    TeamButton(title: model.busy.contains(undoKey) ? NBLocalization.text("Undoing...") : NBLocalization.text("Undo"),
                               style: .secondary, disabled: model.busy.contains(undoKey)) { model.ask(.undo(undoId: undoId)) }
                        .accessibilityIdentifier("team-undo-\(undoId)")
                }
                if reorganizeOffered, let reorganize {
                    let busy = model.busy.contains(reorganize.key)
                    TeamButton(title: busy ? NBLocalization.text("Undoing...") : NBLocalization.text("Undo"),
                               style: .secondary, disabled: busy) { model.ask(reorganize) }
                        .accessibilityIdentifier("team-reorganize-undo-\(entry.reorganizationId ?? 0)")
                }
            }
            if reorganizeOffered, let until = entry.undoUntil {
                Text(verbatim: TeamReorganize.undoUntil(until))
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let reorganize {
                TeamErrorText(text: model.errors[reorganize.key])
            }
            if entry.isUndoEntry, let undoId = entry.undoId, let result = model.undoResults[undoId] {
                Text(verbatim: result.text)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(result.ok ? TeamSheetLook.accent : TeamSheetLook.refusal)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .accessibilityElement(children: .contain)
    }

    /// What the last Undo of the team's reorganization answered, over the log: a title, and a line for each count, with
    /// each folder that came back under a numbered title (reader_team.js make_reorganize_outcome).
    private func reorganizeOutcome(_ lines: [TeamSentence]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: NBLocalization.text("Reorganization undone"))
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.accent)
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(verbatim: "•")
                        .accessibilityHidden(true)
                    Text(line.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 14, .callout),
                                         bold: TeamSheetLook.font("WhitneySSm-Medium", 14, .callout)))
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                .foregroundColor(TeamSheetLook.text)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.updatesFrequently)
    }
}

// MARK: - Pieces

/// A titled group of rows, as the app's settings draw them.
struct TeamGroup<Content: View>: View {
    let title: String
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: title.uppercased())
                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
                .padding(.horizontal, 4)
                .accessibilityAddTraits(.isHeader)
            VStack(alignment: .leading, spacing: 0) {
                content()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
        }
    }
}

/// One row: its name, a line saying what it is, and its controls under them.
struct TeamRow<Controls: View>: View {
    let title: String
    var text: String? = nil
    @ViewBuilder var controls: () -> Controls

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(TeamSheetLook.text)
            if let text {
                Text(verbatim: text)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            controls()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
    }
}

extension TeamRow where Controls == EmptyView {
    init(title: String, text: String? = nil) {
        self.init(title: title, text: text) { EmptyView() }
    }
}

struct TeamRowDivider: View {
    var body: some View {
        Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5).padding(.leading, 14)
    }
}

/// A callout above the groups, for what the reader has to know first.
struct TeamNotice<Extra: View>: View {
    enum Kind { case info, accent, warning, error }

    let kind: Kind
    let title: AttributedString?
    let text: String?
    @ViewBuilder var extra: () -> Extra

    init(kind: Kind, title: String?, text: String?, @ViewBuilder extra: @escaping () -> Extra) {
        self.kind = kind
        self.title = title.map { Self.titled($0) }
        self.text = text
        self.extra = extra
    }

    init(kind: Kind, sentence: TeamSentence, text: String?, @ViewBuilder extra: @escaping () -> Extra) {
        self.kind = kind
        self.title = sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 16, .body),
                                         bold: TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
        self.text = text
        self.extra = extra
    }

    private static func titled(_ title: String) -> AttributedString {
        var text = AttributedString(title)
        text.font = TeamSheetLook.font("WhitneySSm-Medium", 16, .body)
        return text
    }

    var body: some View {
        HStack(spacing: 0) {
            Rectangle().fill(stripe).frame(width: 3)
            VStack(alignment: .leading, spacing: 8) {
                if let title {
                    Text(title)
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let text {
                    Text(verbatim: text)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
                extra()
            }
            .padding(14)
            Spacer(minLength: 0)
        }
        .background(fill)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .accessibilityElement(children: .contain)
    }

    private var stripe: Color {
        switch kind {
        case .info, .accent: return TeamSheetLook.accent
        case .warning: return Color(ThemeManager.shared.color(fromLightRGB: 0xD49A1F, sepiaRGB: 0xB9801A, mediumRGB: 0xE0B04A, darkRGB: 0xD9A441))
        case .error: return TeamSheetLook.refusal
        }
    }

    private var fill: Color {
        switch kind {
        case .info, .accent:
            return Color(TeamFeedListLook.band(over: UIColor(TeamSheetLook.background)))
        case .warning:
            return Color(ThemeManager.shared.color(fromLightRGB: 0xFFF5DD, sepiaRGB: 0xF6E5C3, mediumRGB: 0x47402F, darkRGB: 0x2B2515))
        case .error:
            return Color(ThemeManager.shared.color(fromLightRGB: 0xFDECEA, sepiaRGB: 0xF5DCD2, mediumRGB: 0x4A3434, darkRGB: 0x2D1A1A))
        }
    }
}

extension TeamNotice where Extra == EmptyView {
    init(kind: Kind, title: String?, text: String?) {
        self.init(kind: kind, title: title, text: text) { EmptyView() }
    }

    init(kind: Kind, sentence: TeamSentence, text: String?) {
        self.init(kind: kind, sentence: sentence, text: text) { EmptyView() }
    }
}

struct TeamButton: View {
    enum Style { case primary, secondary, plain, destructive }

    let title: String
    let style: Style
    var disabled = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(verbatim: title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(foreground)
                .padding(.horizontal, style == .plain ? 4 : 14)
                .padding(.vertical, 8)
                .background(background)
        }
        .buttonStyle(.plain)
        .disabled(disabled)
        .opacity(disabled ? 0.5 : 1)
        .teamDrawn(title, isButton: true)
    }

    private var foreground: Color {
        switch style {
        case .primary: return TeamSheetLook.onAccent
        case .secondary, .plain: return TeamSheetLook.accent
        case .destructive: return TeamSheetLook.refusal
        }
    }

    @ViewBuilder private var background: some View {
        switch style {
        case .primary: RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.accent)
        case .secondary: RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.accent, lineWidth: 1)
        case .destructive: RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.refusal, lineWidth: 1)
        case .plain: Color.clear
        }
    }
}

/// A text link of the join link row, with what it does under it.
struct TeamLinkAction: View {
    let title: String
    let note: String
    var disabled = false
    let action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            TeamButton(title: title, style: .plain, disabled: disabled, action: action)
            Text(verbatim: note)
                .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
                .padding(.leading, 4)
        }
    }
}

/// Two or more choices as option chips, the app's form of the web's option cards.
struct TeamChoice: View {
    let options: [(value: String, title: String)]
    let selected: String
    let disabled: Bool
    let picked: (String) -> Void

    var body: some View {
        HStack(spacing: 8) {
            ForEach(Array(options.enumerated()), id: \.offset) { _, option in
                let isSelected = option.value == selected
                Button { if !isSelected { picked(option.value) } } label: {
                    Text(verbatim: option.title)
                        .font(TeamSheetLook.font(isSelected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                        .foregroundColor(isSelected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(Capsule().fill(isSelected ? TeamSheetLook.accent : TeamSheetLook.background))
                        .overlay(Capsule().stroke(isSelected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .disabled(disabled)
                .accessibilityAddTraits(isSelected ? [.isSelected, .isButton] : .isButton)
            }
        }
        .opacity(disabled ? 0.6 : 1)
    }
}

struct TeamFieldLabel: View {
    let text: String

    var body: some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Medium", 13, .caption))
            .foregroundColor(TeamSheetLook.detail)
    }
}

struct TeamErrorText: View {
    let text: String?

    var body: some View {
        if let text {
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                .foregroundColor(TeamSheetLook.refusal)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.updatesFrequently)
        }
    }
}

struct TeamTextEditor: View {
    @Binding var text: String
    let placeholder: String
    let height: CGFloat
    var isEmail = false

    var body: some View {
        ZStack(alignment: .topLeading) {
            TextEditor(text: $text)
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .scrollContentBackground(.hidden)
                .textInputAutocapitalization(isEmail ? .never : .sentences)
                .autocorrectionDisabled(isEmail)
                .keyboardType(isEmail ? .emailAddress : .default)
                .padding(6)
            if text.isEmpty, !placeholder.isEmpty {
                Text(verbatim: placeholder)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.detail.opacity(0.7))
                    .padding(.horizontal, 11)
                    .padding(.vertical, 14)
                    .allowsHitTesting(false)
            }
        }
        .frame(height: height)
        .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

extension View {
    /// A text field as the team's sheets draw one, in each theme.
    func teamField() -> some View {
        self
            .font(TeamSheetLook.font("WhitneySSm-Book", 16, .body))
            .foregroundColor(TeamSheetLook.text)
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

/// A teammate's photo, or their initial in the color the feed list gives them.
struct TeamAvatar: View {
    let username: String
    let photoURL: String?

    var body: some View {
        ZStack {
            Circle().fill(Color(TeamFeedListLook.faceColor(for: username)))
            Text(verbatim: String(username.prefix(1)).uppercased())
                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                .foregroundColor(.white)
            if let photoURL, let url = URL(string: photoURL) {
                AsyncImage(url: url) { image in
                    image.resizable().scaledToFill()
                } placeholder: {
                    Color.clear
                }
                .clipShape(Circle())
            }
        }
        .frame(width: 34, height: 34)
        .accessibilityHidden(true)
    }
}

/// Seats used out of the limit, one mark a seat, as the web's meter (reader_team.js make_seats_meter).
struct TeamSeatsMeter: View {
    let used: Int
    let limit: Int

    var body: some View {
        if limit > 20 {
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule().fill(TeamSheetLook.separator)
                    Capsule().fill(TeamSheetLook.accent).frame(width: proxy.size.width * min(1, CGFloat(used) / CGFloat(max(1, limit))))
                }
            }
            .frame(height: 8)
            .accessibilityHidden(true)
        } else {
            HStack(spacing: 4) {
                ForEach(0..<max(0, limit), id: \.self) { seat in
                    RoundedRectangle(cornerRadius: 3)
                        .fill(seat < used ? TeamSheetLook.accent : TeamSheetLook.separator)
                        .frame(width: 18, height: 10)
                }
            }
            .accessibilityHidden(true)
        }
    }
}

// MARK: - Opening it

/// TeamDialogView.swift: where the team dialog opens from. The settings menu and the Mac's File menu offer it to an
/// account on a team (an account on no team gets "Have an invite link?" instead, and nothing is asked of the server);
/// "Team folder settings" and "Managed by your team" in the team's menus and the folder banner's Folder settings open
/// its Folders tab; the notice after a bulk mark opens Activity.
@MainActor @objcMembers final class TeamDialogPresenter: NSObject {
    private static weak var current: TeamSheetHost<TeamDialogView>?
    private static weak var currentModel: TeamDialogModel?

    /// Whether an account is signed in with its reader on screen. After logging out the app keeps the last account's
    /// name, and its team, until the next account signs in, while the login screen is up (NewsBlurAppDelegate.m
    /// showLogin, finishAuthentication).
    static var readerIsShowing: Bool {
        guard let app = NewsBlurAppDelegate.shared, app.activeUsername?.isEmpty == false else { return false }
        return app.loginViewController?.view.window == nil && TeamMarkRead.topPresenter()?.view.window != nil
    }

    /// The Notifications tab with its test sheet addressed to the reader alone ("Send yourself a test" in their own
    /// Notifications screen, TeamNotifyYoursView.swift).
    static func presentTestToMe() {
        testMe = true
        defer { testMe = false }
        present(tab: .notifications)
    }

    /// Set only while presentTestToMe opens the dialog.
    private static var testMe = false

    static func present(tab: TeamDialogTab = .members, folderId: Int? = nil, siteId: Int? = nil, notify: Bool = false,
                        ruleId: Int? = nil) {
        guard TeamFeedList.shared.isOnTeam, readerIsShowing, let app = NewsBlurAppDelegate.shared else { return }
        if let current, current.presentingViewController != nil, let currentModel {
            if tab == .folders, let folderId {
                currentModel.openFolder(folderId, siteId: siteId, notify: notify)
            } else if tab == .notifications, let ruleId {
                currentModel.openCheckup(ruleId: ruleId)
            } else if tab == .notifications, testMe {
                currentModel.notifications.openTestInView()
                currentModel.select(.notifications)
            } else {
                currentModel.select(tab)
            }
            return
        }
        let account = app.activeUsername
        let model = TeamDialogModel(tab: tab, folderId: folderId, siteId: siteId, notify: notify, ruleId: ruleId,
                                    viewer: TeamDialogViewer(userId: TeamFeedList.shared.viewerId, username: account),
                                    requests: TeamBillingFixtures.requests(), personalEmail: TeamPersonalEmailModel.signedIn())
        if tab == .notifications, testMe { model.notifications.openTestOnceLoaded() }
        // TeamDialogView.swift: a rule saved or removed lays the answer's notifications on the app's feeds, and the story
        // list's banners read the rules again.
        model.rules.takeFeedNotifications = { map in TeamStoryList.takeFeedNotifications(map) }
        model.rules.rulesChanged = { TeamNotifySummary.shared.forget() }
        // TeamDialogView.swift: removing a channel may take a rule with it, and its answer carries no feed settings, so
        // the channels' model reads them and lays them on the app's feeds, and the banners read the rules again.
        model.channels.takeFeedNotifications = { map in TeamStoryList.takeFeedNotifications(map) }
        model.channels.rulesChanged = { TeamNotifySummary.shared.forget() }
        model.after = { change, response in
            switch change {
            case .leave, .rename, .acceptHandOver:
                NewsBlurAppDelegate.shared?.reloadFeedsView(false)
            case let .undo(undoId):
                TeamMarkRead.removeNotice(undoId: undoId)
                TeamMarkRead.followUndo(response as? [String: Any])
            case .membersEditFolders:
                NewsBlurAppDelegate.shared?.reloadFeedsView(false)
            default:
                break
            }
        }
        // TeamDialogView.swift: a change to the team's folders shows in the feed list at once, and a refusal saying the
        // folder or site is gone reads the feed list again too, as the team's menus do (TeamMenuActions.swift send).
        model.folders.after = { _ in NewsBlurAppDelegate.shared?.reloadFeedsView(false) }
        model.feedListChanged = { NewsBlurAppDelegate.shared?.reloadFeedsView(false) }
        model.askStorefront(TeamStorefrontReader.app)
        let host = makeDialog(model: model, account: account)
        prepareSheet(host)
        TeamMarkRead.topPresenter()?.present(host, animated: true)
        current = host
        currentModel = model
        model.reload()
    }

    /// Closes the dialog if it is open, then runs then (TeamTraining.swift's "Change the team's training" opens a site's
    /// trainer once the dialog is gone).
    static func close(then: @escaping () -> Void) {
        guard let current, current.presentingViewController != nil else { return then() }
        current.dismiss(animated: true, completion: then)
    }

    /// The dialog's sheet, following the feed list while it is open. Nothing holds the sheet but whoever presents it:
    /// its Close reaches it weakly, so once it is dismissed the sheet and its model go, and the model's observer with them.
    static func makeDialog(model: TeamDialogModel, account: String?) -> TeamSheetHost<TeamDialogView> {
        weak var controller: TeamSheetHost<TeamDialogView>?
        let host = TeamSheetHost(rootView: TeamDialogView(model: model, close: { controller?.dismiss(animated: true) }))
        controller = host
        model.observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil,
                                                                queue: .main) { [weak model, weak host] _ in
            MainActor.assumeIsolated {
                guard let model else { return }
                // TeamDialogView.swift: another account signed in, so this account's team isn't the one to show.
                guard NewsBlurAppDelegate.shared?.activeUsername == account else {
                    host?.dismiss(animated: true)
                    return
                }
                model.teamFeedListChanged()
            }
        }
        return host
    }

    @objc static func presentTeam() {
        present()
    }

    @objc static func presentActivity() {
        present(tab: .activity)
    }

    /// A page sheet on a phone, and a form sheet sized for the dialog on an iPad and the Mac.
    static func prepareSheet(_ controller: UIViewController) {
        if UIDevice.current.userInterfaceIdiom == .phone {
            controller.modalPresentationStyle = .pageSheet
            controller.sheetPresentationController?.detents = [.large()]
            controller.sheetPresentationController?.prefersGrabberVisible = true
        } else {
            controller.modalPresentationStyle = .formSheet
            controller.preferredContentSize = CGSize(width: 660, height: 780)
        }
    }

    /// The settings menu's entry (FeedsObjCViewController.m showSettingsPopover): Team on a team, and "Have an invite
    /// link?" on no team, which takes a pasted link.
    @objc(addSettingsMenuItemsTo:) static func addSettingsMenuItems(to menu: MenuViewController) {
        guard readerIsShowing else { return }
        if TeamFeedList.shared.isOnTeam {
            menu.addTitle(NBLocalization.text("Team"), iconImage: menuIcon, destructive: false, selectionShouldDismiss: true) {
                present()
            }
            let unread = TeamFeedList.shared.teamNoticesUnread
            let forYouTitle = unread > 0
                ? String(format: NBLocalization.text("For you (%d)"), unread)
                : NBLocalization.text("For you")
            menu.addTitle(forYouTitle, iconImage: symbolIcon("tray.fill"), destructive: false, selectionShouldDismiss: true) {
                TeamPlacesPresenter.presentForYou()
            }
            menu.addTitle(NBLocalization.text("Saved by the team"), iconImage: symbolIcon("rectangle.split.3x1.fill"), destructive: false, selectionShouldDismiss: true) {
                TeamPlacesPresenter.presentBoard()
            }
            menu.addTitle(NBLocalization.text("Shared by the team"), iconImage: symbolIcon("bubble.left.and.bubble.right.fill"), destructive: false, selectionShouldDismiss: true) {
                TeamPlacesPresenter.presentShares()
            }
            if TeamFeedList.shared.teamAwaySince != nil {
                menu.addTitle(NBLocalization.text("While you were out"), iconImage: symbolIcon("clock.arrow.circlepath"), destructive: false, selectionShouldDismiss: true) {
                    TeamPlacesPresenter.presentWhileAway()
                }
            }
        } else {
            menu.addTitle(NBLocalization.text("Have an invite link?"), iconImage: menuIcon, destructive: false,
                          selectionShouldDismiss: true) {
                TeamJoinScreen.presentPasteEntry()
            }
        }
    }

    /// The team glyph at the settings menu's icon size, tinted as the menu tints its own icons (MenuViewController.m).
    private static var menuIcon: UIImage {
        symbolIcon("person.3.fill")
    }

    private static func symbolIcon(_ name: String) -> UIImage {
        let side: CGFloat = 18
        guard let symbol = UIImage(systemName: name, withConfiguration: UIImage.SymbolConfiguration(pointSize: 13, weight: .semibold)) else {
            return UIImage()
        }
        let scale = min(side / symbol.size.width, side / symbol.size.height, 1)
        let size = CGSize(width: symbol.size.width * scale, height: symbol.size.height * scale)
        let image = UIGraphicsImageRenderer(size: CGSize(width: side, height: side)).image { _ in
            symbol.draw(in: CGRect(x: (side - size.width) / 2, y: (side - size.height) / 2, width: size.width, height: size.height))
        }
        return image.withRenderingMode(.alwaysTemplate)
    }

    /// The Mac menu bar's File menu entry (AppMenuHelper.swift), read as the menu opens.
    static func menuBarElement() -> UIMenuElement {
        UIDeferredMenuElement.uncached { completion in
            MainActor.assumeIsolated { completion(menuBarActions()) }
        }
    }

    static func menuBarActions() -> [UIMenuElement] {
        guard readerIsShowing else { return [] }
        if TeamFeedList.shared.isOnTeam {
            return [
                UIAction(title: NBLocalization.text("Team…"), image: UIImage(systemName: "person.3")) { _ in present() },
                UIAction(title: NBLocalization.text("For you"), image: UIImage(systemName: "tray")) { _ in TeamPlacesPresenter.presentForYou() },
                UIAction(title: NBLocalization.text("Saved by the team"), image: UIImage(systemName: "rectangle.split.3x1")) { _ in TeamPlacesPresenter.presentBoard() },
                UIAction(title: NBLocalization.text("Shared by the team"), image: UIImage(systemName: "bubble.left.and.bubble.right")) { _ in TeamPlacesPresenter.presentShares() },
                UIAction(title: NBLocalization.text("While you were out"), image: UIImage(systemName: "clock.arrow.circlepath")) { _ in TeamPlacesPresenter.presentWhileAway() },
            ]
        }
        return [UIAction(title: NBLocalization.text("Have an invite link?"), image: UIImage(systemName: "person.3")) { _ in
            TeamJoinScreen.presentPasteEntry()
        }]
    }
}
