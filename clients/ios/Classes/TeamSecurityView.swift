//
//  TeamSecurityView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// TeamSecurityView.swift: the team dialog's Security tab (reader_team.js make_security_tab), after Notifications, for
/// the team's owner and managers: the team's email domains with their DNS records, the identity provider (SAML 2.0 or
/// OpenID Connect) with NewsBlur's details for it and a short setup help for each SAML provider, and a test sign in.
/// The owner changes everything; a manager reads it; a Premium Team team sees what Premium Team Enterprise adds over the
/// groups drawn off; an Enterprise plan that ended shows the server's sentence over what was saved. What each part says
/// and sends is TeamSecurity.swift's; TeamSecurityModel reads and sends for it.
///
/// What is kept, and what lets it go:
/// - The client secret lives in its secure field alone (TeamSecretInput), never in the model, a draft or a log. Save
///   takes it out of the field, emptying it, into that one request's parameters. Cancel, a good save, a refusal, a
///   protocol chosen, the provider removed, the plan ending, leaving the tab and closing the dialog each empty the field,
///   and a field no longer drawn is emptied as it goes.
/// - The open DNS records are the domain ids in openRecords, while the owner may change things: a good add opens the
///   new domain's, Verify that verifies closes it, Remove drops it, a read without the domain or with it verified drops
///   it, and a read that leaves the reader unable to change things drops them all. They stay across leaving the tab and
///   go with the dialog.
/// - A typed draft (the domain to add and the provider's fields) stays while its change is out and after a refusal, so
///   it can be fixed; it goes with a good answer, Cancel, a protocol chosen, the provider removed, a read that leaves the
///   reader unable to change things, and the dialog. Leaving the tab keeps it. A draft never holds the secret. The
///   session length as typed (daysDraft) follows the same rule.
/// - The SCIM token lives in tokenHolder alone, and only while its sheet is open (TeamSecurityPolicyView.swift): never
///   in the read, published state, a draft, the status pill, a log or a user default. Done, the sheet going any other
///   way, leaving the tab, closing the dialog, a new token, and a kept read that says SCIM is off, carries no scim or
///   leaves the reader unable to change things each let it go.
/// - A token that comes when its sheet can't be drawn (the tab was left, or the reader can no longer change things) is
///   dropped, and tokenMissed, never the token, keeps that one was made: the token's row says so until a token is
///   shown, SCIM is turned off, or a kept read says SCIM is off or leaves the reader unable to change things. Leaving
///   the tab keeps it; it goes with the dialog. A token request that got no answer at all may have made a token, so
///   tokenCheckHint keeps the token hint the tab showed as it went out, and the first read kept after it sets
///   tokenMissed when its hint is another. A refusal is the server's own answer: nothing is remembered.
/// - The reads after "Try it" (watch) run every 5 seconds while the tab shows, for at most 10 minutes, until a read
///   carries a newer test. Leaving the tab stops the timer (coming back reads and picks the watch up if it still has
///   time); a read that leaves the reader unable to change things ends the watch. An older
///   answer never draws over a newer one: a read sent before a change, or while one is out, isn't drawn, and only the
///   newest change's answer is; changes that overlapped, and a read that wasn't drawn, are followed by one more read
///   once no change is out.
/// - Closing the dialog lets go of the dialog's model and this one with it (TeamDialogPresenter.makeDialog): every
///   answer, timer and sheet reaches the model weakly, so nothing is read or redrawn after, and the secret's field is
///   emptied as it leaves the screen.

@MainActor final class TeamSecurityModel: ObservableObject {
    enum Question: Equatable {
        case removeDomain(Int)
        case removeProvider
    }

    /// A question asked in place under its group (TeamSecurityPolicyView.swift), in the server's words or the web's.
    enum Asking: Equatable {
        case joiningOn
        case requireOn
        case requireOff
        case scimNew
        case scimOff
    }

    @Published private(set) var read: TeamSecurityRead?
    /// A read or answer that failed, shown over what is drawn with Try again.
    @Published private(set) var readError: String?
    @Published private(set) var busy: Set<String> = []
    /// Each change's refusal, by its control (TeamSecurityChange.key).
    @Published private(set) var errors: [String: String] = [:]
    @Published var domainDraft = ""
    @Published private(set) var openRecords: Set<Int> = []
    /// When each domain's Verify comes back on after verify_too_soon.
    @Published private(set) var retry: [Int: Date] = [:]
    @Published var question: Question?
    /// Change was pressed on a saved provider, so its form is open.
    @Published private(set) var editing = false
    /// Replace was pressed on a saved client secret, so its field is drawn.
    @Published private(set) var replaceSecret = false
    @Published var oidc = TeamSecurityOIDCForm()
    @Published var saml = TeamSecuritySAMLForm()
    /// The setup help sheet open, by its provider.
    @Published var help: String?
    @Published private(set) var watch: TeamSecurityWatch?
    @Published var choosingFile = false
    @Published private(set) var asking: Asking?
    /// Joining's and Require single sign-on's choice while its change is out, shown meanwhile; nil again once the
    /// answer is in, so a refusal puts the switch back to what is saved.
    @Published private(set) var pendingJoining: Bool?
    @Published private(set) var pendingRequire: Bool?
    /// The session length as typed, or nil while the field shows what is saved.
    @Published var daysDraft: String?
    /// The SCIM token's sheet is open. The token itself is in tokenHolder alone, never in published state.
    @Published private(set) var tokenShown = false
    @Published private(set) var tokenCopied = false
    /// A new SCIM token was made that the app never showed, so the one before it has stopped working (showToken).
    @Published private(set) var tokenMissed = false
    /// The token hint the tab showed as a token request that got no answer went out ("" with SCIM off), until the next
    /// kept read decides whether a token was made (checkTokenHint). Never the token.
    private var tokenCheckHint: String?

    let requests: TeamRequesting
    /// The client secret's field, which alone holds what is typed in it.
    let secret = TeamSecretInput()
    /// The one place the SCIM token is kept while its sheet is open (TeamSecurityPolicyView.swift).
    let tokenHolder = TeamSecurityTokenHolder()
    /// The dialog, for its status pill and its Billing tab.
    weak var dialog: TeamDialogModel?
    /// The time now, which tests set.
    var clock: () -> Date = Date.init
    /// Runs work after a delay, which tests run themselves.
    var schedule: (TimeInterval, @escaping @MainActor () -> Void) -> Void = { delay, work in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { MainActor.assumeIsolated { work() } }
    }
    /// Puts a copied value on the clipboard, which tests read.
    var pasteboard: (String) -> Void = { UIPasteboard.general.string = $0 }
    /// The browser sheet "Try it" opens: the app's sheet that shares the system browser's cookies, or a simulator
    /// fixture's stand in (TeamSecurityFixtures.swift).
    var makeBrowser: () -> SingleSignOnBrowsing = { TeamSecurityFixtures.browser() }
    /// A file a simulator fixture hands in place of the document picker's (TeamSecurityFixtures.swift).
    var fixtureFile: () -> URL? = { TeamSecurityFixtures.pickedFile() }

    private(set) var teamId: Int?
    private(set) var role = "member"
    /// The tab is the one shown in an open dialog.
    private(set) var shown = false
    private var browser: SingleSignOnBrowsing?
    private var loading = false
    private var again = false
    private var changesSent = 0
    private var changesOut = 0
    private var overlapped = false
    /// Moves on whenever the test's reading again is stopped or scheduled anew, so a stale one does nothing.
    private var pollGeneration = 0
    private var retryGeneration = 0

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    var mode: TeamSecurityMode { TeamSecurityRules.mode(read, role: role) }

    var formats: TeamSecurityFormats { TeamSecurityFormats(now: clock()) }

    // MARK: Shown and left

    /// The tab is shown for a team the reader may see it on (TeamDialogModel.showSecurity): it reads GET /team/sso.
    func show(teamId: Int, role: String) {
        if self.teamId != teamId { reset(teamId) }
        self.role = role
        shown = true
        load()
    }

    /// Another tab was picked, or the reader may no longer see the tab: the test's timer stops, and the secret, the
    /// SCIM token and any question asked go.
    func tabLeft() {
        shown = false
        pollGeneration += 1
        secret.clear()
        question = nil
        asking = nil
        closeToken()
    }

    private func reset(_ teamId: Int) {
        self.teamId = teamId
        read = nil
        readError = nil
        busy = []
        errors = [:]
        domainDraft = ""
        openRecords = []
        retry = [:]
        question = nil
        help = nil
        resetForm()
        watch = nil
        pollGeneration += 1
        retryGeneration += 1
        loading = false
        again = false
        changesOut = 0
        overlapped = false
        asking = nil
        pendingJoining = nil
        pendingRequire = nil
        daysDraft = nil
        closeToken()
        tokenMissed = false
        tokenCheckHint = nil
    }

    // MARK: Reading

    /// GET /team/sso. A read asked for while one is out is made once that one is in. The server may answer a read from
    /// before a change it crosses, and that change's answer is the whole read, so a read is drawn only if no change
    /// was out when it was sent, none was sent since, and none is out when it comes back. A read not drawn for that is
    /// asked again once no change is out: at once if none is, otherwise when the last change's answer is in
    /// (answered). That read goes out with no change out, so it is drawn unless another change starts. A failed read
    /// keeps what is drawn, under a notice with Try again.
    func load() {
        guard let teamId else { return }
        if loading {
            again = true
            return
        }
        loading = true
        again = false
        let sent = changesSent
        let sentWhileChanging = changesOut > 0
        let request = TeamSecurityRules.readRequest(teamId: teamId)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.loading = false
            if self.again { return self.load() }
            var crossedAChange = false
            if let fresh = TeamSecurityRead(json: response) {
                crossedAChange = sentWhileChanging || sent != self.changesSent || self.changesOut > 0
                if !crossedAChange {
                    self.checkTokenHint(fresh)
                    self.take(fresh)
                }
                self.readError = nil
            } else {
                self.readError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
            }
            if self.watch != nil { self.watchTest() }
            if crossedAChange {
                if self.changesOut > 0 {
                    self.overlapped = true
                } else {
                    self.load()
                }
            }
        }
    }

    func retryRead() {
        readError = nil
        load()
    }

    /// A token request that got no answer (requestToken) is decided by the first read kept after it: another token hint
    /// means one was made and not shown (TeamSecurityRules.tokenMadeSince). Either way the remembered hint is let go.
    /// take runs after, so a read that says SCIM is off or ends the owner's changes leaves no notice.
    private func checkTokenHint(_ fresh: TeamSecurityRead) {
        guard let hint = tokenCheckHint else { return }
        tokenCheckHint = nil
        if TeamSecurityRules.tokenMadeSince(hint, read: fresh), !tokenMissed { tokenMissed = true }
    }

    /// A read to draw. One that leaves the reader unable to change things (a manager, or the plan ended while the tab
    /// was open) lets go of the forms, the secret, the drafts, the open records, the questions asked, the SCIM token
    /// and the test's watch. One that says SCIM is off, or carries no scim, lets go of the token too.
    private func take(_ fresh: TeamSecurityRead) {
        read = fresh
        let unverified = Set(fresh.domains.filter { $0.state != "verified" }.map(\.id))
        openRecords.formIntersection(unverified)
        retry = retry.filter { fresh.domain($0.key) != nil }
        if !mode.changes {
            resetForm()
            openRecords = []
            retry = [:]
            domainDraft = ""
            question = nil
            asking = nil
            daysDraft = nil
            if watch != nil {
                watch = nil
                pollGeneration += 1
            }
        }
        if !TeamSecurityRules.tokenStays(fresh, mode: mode) {
            closeToken()
            // TeamSecurityView.swift: such a read ends the notice of a token made and not shown too (showToken).
            if tokenMissed { tokenMissed = false }
        }
        // TeamSecurityView.swift: the SAML help goes with a SAML provider, the SCIM help with the owner's SCIM group.
        if let help, !TeamSecurityRules.helpOpen(help, read: fresh, mode: mode, role: role) { self.help = nil }
    }

    // MARK: Changes

    /// One change, whose answer is the whole read. Its control is off while it is out and shows its refusal. Only the
    /// newest change's answer is drawn, and once changes that overlapped are all in, the tab is read again.
    private func send(_ change: TeamSecurityChange, saving: String = NBLocalization.text("Saving..."),
                      saved: String = NBLocalization.text("Saved"),
                      done: (([String: Any], TeamSecurityRead) -> Void)? = nil,
                      refused: (([String: Any]) -> Void)? = nil) {
        guard let teamId, mode.changes, !busy.contains(change.key) else { return }
        let key = change.key
        busy.insert(key)
        errors[key] = nil
        changesSent += 1
        changesOut += 1
        let sent = changesSent
        dialog?.showSaving(saving)
        requests.post(TeamSecurityRules.request(change, teamId: teamId)) { [weak self] response in
            self?.answered(key, teamId: teamId, response: response, sent: sent, saved: saved, done: done, refused: refused)
        }
    }

    private func answered(_ key: String, teamId: Int, response: Any?, sent: Int, saved: String,
                          done: (([String: Any], TeamSecurityRead) -> Void)?, refused: (([String: Any]) -> Void)?) {
        guard teamId == self.teamId else { return }
        busy.remove(key)
        changesOut -= 1
        let answer = response as? [String: Any] ?? [:]
        if let fresh = TeamSecurityRead(json: response) {
            if sent == changesSent {
                take(fresh)
                readError = nil
            }
            dialog?.showStatus(saved)
            done?(answer, fresh)
        } else {
            errors[key] = TeamDialogRules.refusalMessage(answer)
            dialog?.clearStatus()
            refused?(answer)
        }
        if changesOut > 0 || sent != changesSent { overlapped = true }
        if changesOut == 0, overlapped {
            overlapped = false
            load()
        }
    }

    // MARK: Domains

    func addDomain() {
        let domain = domainDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !domain.isEmpty, let read, !TeamSecurityRules.domainsFull(read) else { return }
        send(.addDomain(domain), saved: NBLocalization.text("Domain added"), done: { [weak self] answer, _ in
            guard let self else { return }
            // TeamSecurityView.swift: what was typed while the add was out stays.
            if self.domainDraft.trimmingCharacters(in: .whitespacesAndNewlines) == domain { self.domainDraft = "" }
            if let domainId = TeamReadStatus.intValue(answer["domain_id"]), self.mode.changes { self.openRecords.insert(domainId) }
        })
    }

    func verifyOpen(_ domainId: Int) -> Bool {
        TeamSecurityRules.verifyOpen(busy: busy.contains(TeamSecurityChange.verify(domainId: domainId).key), retry: retry[domainId],
                                     now: clock())
    }

    func verify(_ domainId: Int) {
        guard mode.changes, verifyOpen(domainId) else { return }
        retry[domainId] = nil
        send(.verify(domainId: domainId), saving: NBLocalization.text("Checking..."), saved: NBLocalization.text("Domain verified"),
             done: { [weak self] _, fresh in
                 if fresh.domain(domainId)?.state == "verified" { self?.openRecords.remove(domainId) }
             }, refused: { [weak self] answer in
                 guard let self, answer["reason"] as? String == "verify_too_soon",
                       let date = TeamDialogDates.parse(answer["retry_date"]) else { return }
                 self.retry[domainId] = date
                 self.scheduleRetryRedraw()
             })
    }

    /// Draws the tab again just after the soonest retry date passes, so its Verify comes back on.
    private func scheduleRetryRedraw() {
        retryGeneration += 1
        let now = clock()
        guard let next = retry.values.filter({ $0 > now }).min() else { return }
        let generation = retryGeneration
        schedule(next.timeIntervalSince(now) + 0.25) { [weak self] in
            guard let self, generation == self.retryGeneration else { return }
            self.objectWillChange.send()
            self.scheduleRetryRedraw()
        }
    }

    func toggleRecord(_ domainId: Int) {
        guard mode.changes else { return }
        if openRecords.contains(domainId) {
            openRecords.remove(domainId)
        } else {
            openRecords.insert(domainId)
        }
    }

    func askRemoveDomain(_ domainId: Int) {
        guard mode.changes, read?.domain(domainId) != nil else { return }
        errors[TeamSecurityChange.removeDomain(domainId: domainId).key] = nil
        question = .removeDomain(domainId)
    }

    func confirmQuestion() {
        guard let question else { return }
        self.question = nil
        switch question {
        case let .removeDomain(domainId):
            send(.removeDomain(domainId: domainId), saved: NBLocalization.text("Domain removed"), done: { [weak self] _, _ in
                self?.openRecords.remove(domainId)
                self?.retry[domainId] = nil
            })
        case .removeProvider:
            send(.removeProvider, saved: NBLocalization.text("Provider removed"), done: { [weak self] _, _ in
                self?.resetForm()
                self?.help = nil
            })
        }
    }

    // MARK: The identity provider

    func choose(_ kind: String) {
        guard TeamSecurityRules.protocolChoosable(read?.provider, kind) else { return }
        send(.chooseProtocol(kind), done: { [weak self] _, _ in
            self?.resetForm()
            self?.help = nil
        })
    }

    /// Change opens the saved provider's form with what was saved, never the secret.
    func startChange() {
        guard mode.changes, let provider = read?.provider, provider.saved else { return }
        secret.clear()
        oidc = TeamSecurityOIDCForm(issuer: provider.issuer ?? "", clientId: provider.clientId ?? "")
        saml = TeamSecurityRules.samlForm(provider)
        replaceSecret = false
        errors["oidc"] = nil
        errors["saml"] = nil
        editing = true
    }

    func cancelChange() {
        resetForm()
    }

    func startReplacingSecret() {
        guard mode.changes else { return }
        replaceSecret = true
    }

    /// The form starts over: closed when the provider is saved, its drafts, way, file and secret let go, its errors gone.
    private func resetForm() {
        editing = false
        replaceSecret = false
        oidc = TeamSecurityOIDCForm()
        saml = TeamSecuritySAMLForm()
        errors["oidc"] = nil
        errors["saml"] = nil
        secret.clear()
    }

    /// The secret goes out in this request alone: the field is emptied as it is read, and stays empty whatever the
    /// answer says.
    func saveOIDC() {
        guard mode.changes, read?.clientSecretsAvailable == true, !busy.contains("oidc") else { return }
        let parameters = TeamSecurityRules.oidcParameters(issuer: oidc.issuer, clientId: oidc.clientId, secret: secret.take())
        send(.saveOIDC(parameters), done: { [weak self] _, _ in
            self?.resetForm()
        }, refused: { [weak self] _ in
            self?.secret.clear()
        })
    }

    /// "Choose file": the system's document picker, or in a simulator fixture the file it names.
    func pickFile() {
        guard mode.changes else { return }
        if let url = fixtureFile() {
            chooseFile(url)
        } else {
            choosingFile = true
        }
    }

    /// A file over 1 MB is refused here with the server's sentence, and its bytes are never held or sent.
    func chooseFile(_ url: URL) {
        guard mode.changes else { return }
        switch TeamSecurityRules.readMetadataFile(url) {
        case let .file(file):
            saml.file = file
            errors["saml"] = nil
        case .tooLarge:
            saml.file = nil
            errors["saml"] = TeamSecurityRules.fileRefusal
        case .unreadable:
            saml.file = nil
            errors["saml"] = TeamSecurityRules.fileUnreadable
        }
    }

    func clearFile() {
        saml.file = nil
    }

    func saveSAML() {
        guard mode.changes, !busy.contains("saml") else { return }
        switch TeamSecurityRules.samlSave(saml) {
        case let .refused(message):
            errors["saml"] = message
        case let .send(fields, file):
            send(.saveSAML(fields, file: file), done: { [weak self] _, _ in
                self?.resetForm()
            })
        }
    }

    func askRemoveProvider() {
        guard mode.changes, read?.provider?.saved == true else { return }
        errors["remove_provider"] = nil
        question = .removeProvider
    }

    // MARK: Copy

    /// Copy puts the value exactly as the server sent it on the clipboard.
    func copy(_ key: TeamSecurityCopy) {
        guard let value = TeamSecurityRules.copyValue(read, key) else { return }
        pasteboard(value)
        dialog?.showStatus(NBLocalization.text("Copied"))
    }

    // MARK: The test sign in

    /// "Try it" opens the test sign in in a browser sheet that shares the system browser's cookies: it signs the owner
    /// in at the provider and never signs the app in or out. When the sheet closes the tab reads again, and while the
    /// tab shows it reads every 5 seconds until a read carries a newer test.
    func tryTest() {
        guard let provider = read?.provider, let url = TeamSecurityRules.testAddress(provider, mode: mode) else { return }
        watch = TeamSecurityWatch(started: clock(), before: provider.test.dateText)
        let browser = self.browser ?? makeBrowser()
        self.browser = browser
        let opened = browser.open(url, callbackScheme: TeamSecurityRules.testCallbackScheme) { [weak self] _, _ in
            self?.testSheetClosed()
        }
        if !opened {
            watch = nil
            pollGeneration += 1
            return
        }
        watchTest()
    }

    private func testSheetClosed() {
        guard shown else { return }
        load()
    }

    /// While a test started here is waited on, the tab reads again every 5 seconds while it shows; once the read
    /// carries a newer test, or 10 minutes have passed, the watch ends.
    private func watchTest() {
        pollGeneration += 1
        guard TeamSecurityRules.testWaiting(watch, read: read, now: clock()) else {
            watch = nil
            return
        }
        guard shown else { return }
        let generation = pollGeneration
        schedule(TeamSecurityRules.testPollSeconds) { [weak self] in
            guard let self, generation == self.pollGeneration, self.shown else { return }
            self.load()
        }
    }

    // MARK: Joining (TeamSecurityPolicyView.swift)

    /// A press on Joining's switch. On asks first, in the server's words; Off is sent at once, since it ends nobody's
    /// seat. Pressing what it already says closes a question left open.
    func switchJoining(_ on: Bool) {
        guard mode.changes, let joining = read?.joining, !busy.contains(TeamSecurityChange.joining(on).key) else { return }
        if on == (pendingJoining ?? joining.on) {
            if asking == .joiningOn { asking = nil }
            return
        }
        guard on else {
            asking = nil
            sendJoining(false)
            return
        }
        guard joining.confirmMessage != nil else { return }
        errors[TeamSecurityChange.joining(on).key] = nil
        asking = .joiningOn
    }

    /// "Let them join".
    func confirmJoining() {
        guard asking == .joiningOn else { return }
        sendJoining(true)
    }

    /// The switch shows the choice while it is out, and what is saved once the answer is in, so a refusal puts it back;
    /// a question stays open with the refusal under it.
    private func sendJoining(_ on: Bool) {
        let change = TeamSecurityChange.joining(on)
        guard mode.changes, !busy.contains(change.key) else { return }
        pendingJoining = on
        send(change, done: { [weak self] _, _ in
            self?.pendingJoining = nil
            if self?.asking == .joiningOn { self?.asking = nil }
        }, refused: { [weak self] _ in
            self?.pendingJoining = nil
        })
    }

    // MARK: Require single sign-on

    /// A press on Require single sign-on's switch asks its question: on only while the server says it can turn on.
    func switchRequire(_ on: Bool) {
        guard mode.changes, let require = read?.requireSSO, !busy.contains(TeamSecurityChange.requireSSO(on).key) else { return }
        let view = TeamSecurityRules.requireView(require, owner: role == "owner", pending: pendingRequire, formats: formats)
        if on == view.on {
            if asking == .requireOn || asking == .requireOff { asking = nil }
            return
        }
        if on, !view.canTurnOn { return }
        guard (on ? require.confirmMessage : require.offConfirmMessage) != nil else { return }
        errors[TeamSecurityChange.requireSSO(on).key] = nil
        asking = on ? .requireOn : .requireOff
    }

    /// "Require it" or "Stop requiring it".
    func confirmRequire() {
        guard asking == .requireOn || asking == .requireOff, let require = read?.requireSSO else { return }
        let on = asking == .requireOn
        if on, !TeamSecurityRules.requireView(require, owner: role == "owner", pending: nil, formats: formats).canTurnOn { return }
        let change = TeamSecurityChange.requireSSO(on)
        guard mode.changes, !busy.contains(change.key) else { return }
        pendingRequire = on
        send(change, done: { [weak self] _, _ in
            self?.pendingRequire = nil
            if self?.asking == .requireOn || self?.asking == .requireOff { self?.asking = nil }
        }, refused: { [weak self] _ in
            self?.pendingRequire = nil
        })
    }

    func cancelAsking() {
        asking = nil
    }

    // MARK: Sessions

    /// What the days field shows: what was typed, or what is saved.
    var daysShown: String {
        daysDraft ?? read?.sessions.map(TeamSecurityRules.daysText) ?? ""
    }

    /// Saves the session length once the field says something other than what is saved. What isn't empty or a whole
    /// number in the server's range is refused here, in the server's words, and never sent; the field keeps what was
    /// typed, as it does when the server refuses it.
    func saveDays() {
        let key = TeamSecurityChange.sessionDays("").key
        guard let sessions = read?.sessions, TeamSecurityRules.daysOpen(sessions, mode: mode, busy: busy.contains(key)),
              let min = sessions.minDays, let max = sessions.maxDays else { return }
        let typed = daysShown
        switch TeamSecurityRules.sessionDays(typed, min: min, max: max) {
        case let .refused(message):
            errors[key] = message
        case let .send(days):
            if days == TeamSecurityRules.daysText(sessions) {
                errors[key] = nil
                daysDraft = nil
                return
            }
            send(.sessionDays(days), done: { [weak self] _, _ in
                // TeamSecurityView.swift: what was typed while the save was out stays.
                if self?.daysDraft == typed { self?.daysDraft = nil }
            })
        }
    }

    // MARK: SCIM

    /// "Make a token" makes the first one at once; "Make a new token" stops the old one, so it asks first.
    func makeToken() {
        guard mode.changes, let scim = read?.scim, TeamSecurityRules.scimTokenOpen(scim, mode: mode, busy: busy) else { return }
        if scim.on {
            errors[TeamSecurityChange.scimToken.key] = nil
            asking = .scimNew
            return
        }
        requestToken()
    }

    /// "Make a new token" in its question.
    func confirmNewToken() {
        guard asking == .scimNew else { return }
        requestToken()
    }

    /// POST /team/sso/scim_token answers the whole read with the token beside it, this once. The read the tab keeps
    /// never holds it (TeamSecurityRead reads no scim_token); the answer's token goes to its sheet alone.
    private func requestToken() {
        guard mode.changes, let scim = read?.scim, TeamSecurityRules.scimTokenOpen(scim, mode: mode, busy: busy) else { return }
        // TeamSecurityView.swift: the token hint the tab shows as the request goes out, "" with SCIM off.
        let hintBefore = scim.on ? scim.tokenHint ?? "" : ""
        send(.scimToken, done: { [weak self] answer, _ in
            guard let self else { return }
            if self.asking == .scimNew { self.asking = nil }
            self.showToken(answer["scim_token"] as? String)
        }, refused: { [weak self] answer in
            // TeamSecurityView.swift: a refusal is the server's own answer, so no token was made and nothing is
            // remembered. A request that got no answer may have made one: the first read kept after it decides
            // (checkTokenHint), against the oldest such hint still waiting.
            guard let self, answer["code"] == nil, self.tokenCheckHint == nil else { return }
            self.tokenCheckHint = hintBefore
        })
    }

    func askScimOff() {
        guard mode.changes, read?.scim?.on == true, !busy.contains(TeamSecurityChange.scimOff.key) else { return }
        errors[TeamSecurityChange.scimOff.key] = nil
        asking = .scimOff
    }

    /// "Turn off" in its question.
    func confirmScimOff() {
        guard asking == .scimOff, mode.changes, read?.scim != nil else { return }
        send(.scimOff, done: { [weak self] _, _ in
            if self?.asking == .scimOff { self?.asking = nil }
            // TeamSecurityView.swift: with SCIM off no token works, so a token made and not shown is nothing to act on.
            if self?.tokenMissed == true { self?.tokenMissed = false }
            self?.tokenCheckHint = nil
        })
    }

    // MARK: The SCIM token

    /// A new token takes the old one's place. It is held only while its sheet can be drawn: the tab shown and the
    /// reader able to change things; otherwise it is dropped at once, and the token's row says a new one was made
    /// (tokenMissed) until a token is shown.
    private func showToken(_ value: String?) {
        tokenHolder.clear()
        tokenCopied = false
        guard let value, !value.isEmpty else {
            if tokenShown { tokenShown = false }
            return
        }
        // TeamSecurityView.swift: either way the newest token is known now, so a request that got no answer before it
        // (tokenCheckHint) has nothing left to tell.
        tokenCheckHint = nil
        guard shown, mode.changes else {
            if tokenShown { tokenShown = false }
            if !tokenMissed { tokenMissed = true }
            return
        }
        if tokenMissed { tokenMissed = false }
        help = nil
        tokenHolder.hold(value)
        tokenShown = true
    }

    /// Done, the sheet dismissed any other way, leaving the tab, another team, or a kept read that says SCIM is off or
    /// leaves the reader unable to change things: the token goes and its sheet closes.
    func closeToken() {
        tokenHolder.clear()
        if tokenShown { tokenShown = false }
        if tokenCopied { tokenCopied = false }
    }

    /// Copy puts the token exactly as it was sent on the clipboard.
    func copyToken() {
        guard let value = tokenHolder.value else { return }
        pasteboard(value)
        tokenCopied = true
    }
}

// MARK: - The client secret's field

/// TeamSecurityView.swift: the one place a typed client secret lives, the secure field on screen. The model reaches it
/// only to take what is typed as a save goes out, emptying it, or to empty it; nothing is copied anywhere else.
@MainActor final class TeamSecretInput {
    weak var field: UITextField?

    func take() -> String {
        let typed = field?.text ?? ""
        field?.text = ""
        return typed
    }

    func clear() {
        field?.text = ""
    }
}

/// A secure text field whose text is held by the field alone, emptied as it leaves the screen. Its content type is a
/// one-time code's, so the system never offers to keep it as a password.
struct TeamSecretField: UIViewRepresentable {
    let input: TeamSecretInput
    var disabled = false

    func makeUIView(context: Context) -> UITextField {
        let field = UITextField()
        field.isSecureTextEntry = true
        field.textContentType = .oneTimeCode
        field.autocorrectionType = .no
        field.autocapitalizationType = .none
        field.spellCheckingType = .no
        field.smartDashesType = .no
        field.smartQuotesType = .no
        field.smartInsertDeleteType = .no
        field.font = UIFontMetrics(forTextStyle: .body).scaledFont(for: UIFont(name: "WhitneySSm-Book", size: 16) ?? .systemFont(ofSize: 16))
        field.adjustsFontForContentSizeCategory = true
        field.accessibilityLabel = NBLocalization.text("Client secret")
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        // TeamSecurityView.swift: Done puts the keyboard away, as the tab's other fields do, so Save under it can be reached.
        field.returnKeyType = .done
        field.addTarget(field, action: #selector(UIResponder.resignFirstResponder), for: .editingDidEndOnExit)
        input.field = field
        return field
    }

    func updateUIView(_ field: UITextField, context: Context) {
        field.isEnabled = !disabled
        field.textColor = UIColor(TeamSheetLook.text)
        input.field = field
    }

    static func dismantleUIView(_ field: UITextField, coordinator: ()) {
        field.text = ""
    }
}

// MARK: - The tab

struct TeamSecurityTab: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var model: TeamSecurityModel
    let team: TeamDialogTeam

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if let read = model.read {
                loaded(read)
            } else if let error = model.readError {
                readError(error)
            } else {
                ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
            }
        }
        .alert(Text(verbatim: questionText.title), isPresented: Binding(
            get: { model.question != nil }, set: { if !$0 { model.question = nil } })) {
            Button(NBLocalization.text("Cancel"), role: .cancel) { model.question = nil }
            Button(questionText.button, role: .destructive) { model.confirmQuestion() }
        } message: {
            if let message = questionText.message { Text(verbatim: message) }
        }
        .fileImporter(isPresented: $model.choosingFile, allowedContentTypes: [.xml, .data]) { result in
            if case let .success(url) = result { model.chooseFile(url) }
        }
        // TeamSecurityView.swift: one sheet at a time, a setup help or the SCIM token's (TeamSecurityPolicyView.swift).
        // A token that comes while a help is open takes its place; a sheet swiped away lets go of what it showed.
        .sheet(item: Binding(get: { model.tokenShown ? TeamSecuritySheetItem.token : model.help.map(TeamSecuritySheetItem.help) },
                             set: { item in
                                 guard item == nil else { return }
                                 if model.tokenShown { model.closeToken() } else { model.help = nil }
                             })) { item in
            switch item {
            case let .help(provider): TeamSecurityHelpView(model: model, provider: provider)
            case .token: TeamSecurityTokenSheet(model: model)
            }
        }
    }

    private var questionText: (title: String, message: String?, button: String) {
        switch model.question {
        case let .removeDomain(domainId)?:
            guard let domain = model.read?.domain(domainId) else { return ("", nil, NBLocalization.text("Remove")) }
            return (TeamSecurityRules.removeDomainQuestion(domain), nil, NBLocalization.text("Remove"))
        case .removeProvider?:
            let words = TeamSecurityRules.removeProviderQuestion(model.read)
            return (words.title, words.message, NBLocalization.text("Remove it"))
        case nil:
            return ("", nil, "")
        }
    }

    private func readError(_ message: String) -> some View {
        TeamNotice(kind: .error, title: nil, text: message) {
            TeamButton(title: NBLocalization.text("Try again"), style: .primary) { model.retryRead() }
        }
    }

    @ViewBuilder private func loaded(_ read: TeamSecurityRead) -> some View {
        let mode = model.mode
        let formats = model.formats
        if let error = model.readError { readError(error) }
        if mode.card { enterpriseCard(mode) }
        if mode.kind == .ended, let notice = mode.notice, !notice.isEmpty {
            TeamNotice(kind: .warning, title: nil, text: notice)
        }
        if mode.readOnlyLine {
            TeamNotice(kind: .info, title: nil, text: NBLocalization.text("Only the team's owner can change these settings."))
        }
        VStack(alignment: .leading, spacing: 20) {
            TeamSecurityDomainsGroup(model: model, read: read, mode: mode, formats: formats)
            TeamSecurityProviderGroup(model: model, read: read, mode: mode, formats: formats)
            testGroup(read, mode: mode, formats: formats)
            // TeamSecurityView.swift: the second half (TeamSecurityPolicyView.swift). A group whose key the read lacks,
            // or which the reader's role doesn't get, is left out.
            if let joining = read.joining {
                TeamSecurityJoiningGroup(dialog: dialog, model: model, joining: joining, mode: mode, team: team)
            }
            if let require = read.requireSSO {
                TeamSecurityRequireGroup(model: model, require: require, mode: mode)
            }
            if let sessions = read.sessions {
                TeamSecuritySessionsGroup(model: model, sessions: sessions, mode: mode)
            }
            if let scim = read.scim, TeamSecurityRules.scimShown(read, role: model.role) {
                TeamSecurityScimGroup(model: model, scim: scim, mode: mode)
            }
        }
        // TeamSecurityView.swift: on Premium Team the groups are a preview, drawn as they would be with nothing in them
        // to press, focus or type in.
        .disabled(mode.disabled)
        .opacity(mode.disabled ? 0.5 : 1)
        .accessibilityIdentifier("team-security-groups")
    }

    /// On Premium Team, what Premium Team Enterprise adds, and for the owner the way to Billing, where the team's plan
    /// is changed (TeamBillingTabView).
    private func enterpriseCard(_ mode: TeamSecurityMode) -> some View {
        TeamNotice(kind: .accent, title: NBLocalization.text("Single sign-on is part of Premium Team Enterprise"),
                   text: NBLocalization.text("Sign in with Okta, Microsoft Entra ID, Google Workspace, OneLogin or any SAML or OpenID Connect provider, verify your domains, and add and remove teammates from your directory.")) {
            if mode.switchPlan, TeamDialogRules.tabs(team).contains(.billing) {
                TeamButton(title: NBLocalization.text("Switch to Premium Team Enterprise"), style: .primary) { dialog.select(.billing) }
            }
        }
    }

    private func testGroup(_ read: TeamSecurityRead, mode: TeamSecurityMode, formats: TeamSecurityFormats) -> some View {
        TeamGroup(title: NBLocalization.text("Test sign in")) {
            VStack(alignment: .leading, spacing: 8) {
                TeamSecurityRowTitle(text: NBLocalization.text("Try signing in"))
                TeamSecurityQuiet(text: NBLocalization.text("Sign in through your provider. Nothing changes for your team."))
                ForEach(Array(TeamSecurityRules.testLines(read.provider, formats: formats).enumerated()), id: \.offset) { _, line in
                    TeamSecurityLineView(line: line, marks: true)
                }
                if TeamSecurityRules.testAddress(read.provider, mode: mode) != nil {
                    TeamButton(title: NBLocalization.text("Try it"), style: .secondary) { model.tryTest() }
                        .accessibilityIdentifier("team-security-try")
                }
            }
            .padding(14)
        }
    }
}

// MARK: - Domains

struct TeamSecurityDomainsGroup: View {
    @ObservedObject var model: TeamSecurityModel
    let read: TeamSecurityRead
    let mode: TeamSecurityMode
    let formats: TeamSecurityFormats

    var body: some View {
        TeamGroup(title: NBLocalization.text("Domains")) {
            TeamSecurityQuiet(text: NBLocalization.text("Verify the domains your teammates' work emails use.")).padding(14)
            if read.domains.isEmpty {
                TeamSecurityQuiet(text: NBLocalization.text("No domains yet.")).padding([.horizontal, .bottom], 14)
            }
            ForEach(read.domains) { domain in
                TeamRowDivider()
                domainRow(domain)
            }
            if mode.controls {
                TeamRowDivider()
                addRow
            }
        }
        .accessibilityIdentifier("team-security-domains")
    }

    private func domainRow(_ domain: TeamSecurityDomain) -> some View {
        let row = TeamSecurityRules.domainRow(domain, changes: mode.changes, formats: formats)
        let open = model.openRecords.contains(domain.id)
        let verifying = model.busy.contains(TeamSecurityChange.verify(domainId: domain.id).key)
        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 10) {
                TeamNotifyMark(tone: row.tone).padding(.top, 2)
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: row.name)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                    ForEach(Array(row.lines.enumerated()), id: \.offset) { _, line in
                        TeamSecurityLineView(line: line, quiet: true)
                    }
                }
            }
            if row.verify || row.record || row.remove {
                TeamSecurityButtons {
                    if row.verify {
                        TeamButton(title: verifying ? NBLocalization.text("Checking...") : NBLocalization.text("Verify"), style: .secondary,
                                   disabled: !model.verifyOpen(domain.id)) { model.verify(domain.id) }
                    }
                    if row.record {
                        TeamButton(title: open ? NBLocalization.text("Hide its DNS record") : NBLocalization.text("Show its DNS record"),
                                   style: .plain) { model.toggleRecord(domain.id) }
                    }
                    if row.remove {
                        TeamButton(title: NBLocalization.text("Remove"), style: .plain) { model.askRemoveDomain(domain.id) }
                    }
                }
            }
            TeamErrorText(text: model.errors[TeamSecurityChange.verify(domainId: domain.id).key] ??
                          model.errors[TeamSecurityChange.removeDomain(domainId: domain.id).key])
            if row.record, open { record(domain) }
        }
        .padding(14)
        .accessibilityIdentifier("team-security-domain-\(domain.id)")
    }

    /// The TXT record to add, its name and value each with Copy, copied exactly as sent.
    private func record(_ domain: TeamSecurityDomain) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(verbatim: NBLocalization.text("Add this TXT record at your DNS provider, then press Verify."))
                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                .foregroundColor(TeamSheetLook.text)
                .fixedSize(horizontal: false, vertical: true)
            TeamSecurityCopyRow(label: NBLocalization.text("Name"), value: domain.recordName ?? "") { model.copy(.recordName(domain.id)) }
            TeamSecurityCopyRow(label: NBLocalization.text("Value"), value: domain.recordValue ?? "") { model.copy(.recordValue(domain.id)) }
            TeamSecurityQuiet(text: NBLocalization.text("DNS changes can take a few minutes to show up."))
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
    }

    private var addRow: some View {
        let busy = model.busy.contains("add")
        let typed = !model.domainDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return VStack(alignment: .leading, spacing: 8) {
            if TeamSecurityRules.domainsFull(read) {
                TeamSecurityQuiet(text: TeamSecurityRules.limitLine(read))
            } else {
                TeamSecurityRowTitle(text: NBLocalization.text("Add a domain"))
                HStack(spacing: 8) {
                    TextField(text: $model.domainDraft, prompt: Text(verbatim: "acme.com")) {
                        Text(verbatim: NBLocalization.text("Add a domain"))
                    }
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                    .submitLabel(.done)
                    .onSubmit { model.addDomain() }
                    .teamField()
                    TeamButton(title: busy ? NBLocalization.text("Adding...") : NBLocalization.text("Add"), style: .primary,
                               disabled: busy || !typed) { model.addDomain() }
                }
                TeamErrorText(text: model.errors["add"])
            }
        }
        .padding(14)
    }
}

// MARK: - The identity provider

struct TeamSecurityProviderGroup: View {
    @ObservedObject var model: TeamSecurityModel
    let read: TeamSecurityRead
    let mode: TeamSecurityMode
    let formats: TeamSecurityFormats

    var body: some View {
        let provider = read.provider
        let form = TeamSecurityRules.formShown(provider, mode: mode, editing: model.editing)
        return TeamGroup(title: NBLocalization.text("Identity provider")) {
            TeamSecurityQuiet(text: NBLocalization.text("Connect the provider your teammates sign in with.")).padding(14)
            if mode.controls {
                TeamRowDivider()
                protocolRow(provider)
            }
            if provider == nil, !mode.controls {
                TeamSecurityQuiet(text: NBLocalization.text("No provider chosen yet.")).padding([.horizontal, .bottom], 14)
            }
            if let provider {
                if !TeamSecurityRules.detailRows(provider).isEmpty {
                    TeamRowDivider()
                    detailsRow(provider)
                }
                if form, provider.kind == "oidc" {
                    TeamRowDivider()
                    oidcForm(provider)
                } else if form, provider.kind == "saml" {
                    TeamRowDivider()
                    samlForm(provider)
                } else if provider.saved {
                    TeamRowDivider()
                    savedRow(provider)
                } else if !form {
                    TeamRowDivider()
                    TeamSecurityQuiet(text: NBLocalization.text("Its settings aren't saved yet.")).padding(14)
                }
            }
        }
        .accessibilityIdentifier("team-security-provider")
    }

    // MARK: Protocol

    private func protocolRow(_ provider: TeamSecurityProvider?) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            TeamSecurityRowTitle(text: NBLocalization.text("Protocol"))
            HStack(alignment: .top, spacing: 10) {
                protocolCard("saml", name: "SAML 2.0", symbol: "checkmark.seal",
                             line: NBLocalization.text("Okta, Microsoft Entra ID, Google Workspace, OneLogin and most others"), provider: provider)
                protocolCard("oidc", name: "OpenID Connect", symbol: "key",
                             line: NBLocalization.text("Providers that give you a client ID and secret"), provider: provider)
            }
            if provider?.saved == true {
                TeamSecurityQuiet(text: NBLocalization.text("Remove this provider to choose the other kind."))
            }
            TeamErrorText(text: model.errors["protocol"])
        }
        .padding(14)
    }

    private func protocolCard(_ kind: String, name: String, symbol: String, line: String, provider: TeamSecurityProvider?) -> some View {
        let chosen = provider?.kind == kind
        let open = TeamSecurityRules.protocolChoosable(provider, kind)
        return Button { model.choose(kind) } label: {
            VStack(spacing: 6) {
                Image(systemName: symbol)
                    .font(.system(size: 24, weight: .medium))
                    .foregroundColor(chosen ? TeamSheetLook.accent : TeamSheetLook.detail)
                    .frame(height: 30)
                Text(verbatim: name)
                    .font(TeamSheetLook.font(chosen ? "WhitneySSm-Medium" : "WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Text(verbatim: line)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 12, .caption))
                    .foregroundColor(TeamSheetLook.detail)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity)
            .padding(12)
            .background(RoundedRectangle(cornerRadius: 10).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(chosen ? TeamSheetLook.accent : TeamSheetLook.separator,
                                                                lineWidth: chosen ? 2 : 1))
            .opacity(open || chosen ? 1 : 0.45)
        }
        .buttonStyle(.plain)
        // TeamSecurityView.swift: the chosen card stays on so it isn't drawn faded; choose(_:) sends nothing for it.
        .disabled((!open && !chosen) || model.busy.contains("protocol"))
        .accessibilityAddTraits(chosen ? [.isSelected, .isButton] : .isButton)
        .accessibilityIdentifier("team-security-protocol-\(kind)")
    }

    // MARK: NewsBlur's details

    private func detailsRow(_ provider: TeamSecurityProvider) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            TeamSecurityRowTitle(text: NBLocalization.text("NewsBlur's details for your provider"))
            ForEach(TeamSecurityRules.detailRows(provider), id: \.key) { row in
                TeamSecurityCopyRow(label: row.label, value: provider.details[row.key] ?? "") { model.copy(.detail(row.key)) }
            }
            if provider.kind == "saml" {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(TeamSecurityRules.helpProviders, id: \.self) { name in
                        if let sheet = TeamSecurityRules.helpSheet(name) {
                            TeamButton(title: String(format: NBLocalization.text("How to set this up in %@"), sheet.name), style: .plain) {
                                model.help = name
                            }
                            .accessibilityIdentifier("team-security-help-\(name)")
                        }
                    }
                }
            }
        }
        .padding(14)
    }

    // MARK: The forms

    private func oidcForm(_ provider: TeamSecurityProvider) -> some View {
        let busy = model.busy.contains("oidc")
        let secrets = read.clientSecretsAvailable
        let replacing = !provider.clientSecretSaved || model.replaceSecret
        return VStack(alignment: .leading, spacing: 10) {
            TeamSecurityRowTitle(text: NBLocalization.text("Your provider's settings"))
            TeamSecurityTextField(label: NBLocalization.text("Issuer URL"), text: $model.oidc.issuer, placeholder: "https://acme.okta.com",
                                  url: true)
            TeamSecurityTextField(label: NBLocalization.text("Client ID"), text: $model.oidc.clientId)
            VStack(alignment: .leading, spacing: 4) {
                TeamFieldLabel(text: NBLocalization.text("Client secret"))
                if replacing {
                    TeamSecretField(input: model.secret, disabled: !secrets || busy)
                        .frame(height: 24)
                        .teamField()
                        .accessibilityIdentifier("team-security-secret")
                } else {
                    HStack(spacing: 10) {
                        Text(verbatim: TeamSecurityRules.secretSaved(provider))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                        TeamButton(title: NBLocalization.text("Replace"), style: .plain) { model.startReplacingSecret() }
                    }
                }
            }
            if !secrets {
                TeamSecurityLineView(line: .ours(NBLocalization.text("Client secrets can't be saved yet. Try again later."), tone: .wait))
            }
            formButtons(provider, busy: busy, saveDisabled: busy || !secrets) { model.saveOIDC() }
            TeamErrorText(text: model.errors["oidc"])
        }
        .padding(14)
    }

    private func samlForm(_ provider: TeamSecurityProvider) -> some View {
        let busy = model.busy.contains("saml")
        return VStack(alignment: .leading, spacing: 12) {
            TeamSecurityRowTitle(text: NBLocalization.text("Your provider's settings"))
            TeamSecurityChips(options: [("url", NBLocalization.text("Metadata URL")), ("file", NBLocalization.text("Metadata file")),
                                        ("hand", NBLocalization.text("Enter by hand"))],
                              selected: model.saml.way) { model.saml.way = $0 }
                .accessibilityLabel(NBLocalization.text("How to give NewsBlur your provider's settings"))
            samlWay
            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
            VStack(alignment: .leading, spacing: 8) {
                TeamFieldLabel(text: NBLocalization.text("Who is each person"))
                TeamSecurityRadio(title: NBLocalization.text("The NameID (usually the email)"), selected: model.saml.subject != "attribute") {
                    model.saml.subject = "nameid"
                }
                TeamSecurityRadio(title: NBLocalization.text("An attribute"), selected: model.saml.subject == "attribute") {
                    model.saml.subject = "attribute"
                }
                if model.saml.subject == "attribute" {
                    TeamSecurityTextField(label: NBLocalization.text("Attribute name"), text: $model.saml.attribute)
                }
                TeamSecurityQuiet(text: NBLocalization.text("Pick a value that never changes, like the user's ID. If it changes, the person has to link their account again."))
            }
            formButtons(provider, busy: busy, saveDisabled: busy) { model.saveSAML() }
            TeamErrorText(text: model.errors["saml"])
        }
        .padding(14)
    }

    @ViewBuilder private var samlWay: some View {
        switch model.saml.way {
        case "file":
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 10) {
                    TeamButton(title: NBLocalization.text("Choose file"), style: .secondary) { model.pickFile() }
                    if let file = model.saml.file {
                        Text(verbatim: file.name)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.text)
                            .lineLimit(2)
                        TeamButton(title: NBLocalization.text("Clear"), style: .plain) { model.clearFile() }
                    } else {
                        TeamSecurityQuiet(text: NBLocalization.text("No file chosen"))
                    }
                }
                TeamFieldLabel(text: NBLocalization.text("Or paste the metadata XML"))
                TeamSecurityEditor(text: $model.saml.xml, height: 110)
            }
        case "hand":
            VStack(alignment: .leading, spacing: 10) {
                TeamSecurityTextField(label: NBLocalization.text("Provider entity ID"), text: $model.saml.entityId)
                TeamSecurityTextField(label: NBLocalization.text("Sign in URL"), text: $model.saml.signInURL, placeholder: "https://...", url: true)
                VStack(alignment: .leading, spacing: 4) {
                    TeamFieldLabel(text: NBLocalization.text("Signing certificate"))
                    TeamSecurityEditor(text: $model.saml.certificate, height: 140)
                }
            }
        default:
            TeamSecurityTextField(label: NBLocalization.text("Metadata URL"), text: $model.saml.url, placeholder: "https://...", url: true)
        }
    }

    private func formButtons(_ provider: TeamSecurityProvider, busy: Bool, saveDisabled: Bool, save: @escaping () -> Void) -> some View {
        HStack(spacing: 10) {
            TeamButton(title: busy ? NBLocalization.text("Saving...") : NBLocalization.text("Save"), style: .primary, disabled: saveDisabled,
                       action: save)
                .accessibilityIdentifier("team-security-save")
            if provider.saved {
                TeamButton(title: NBLocalization.text("Cancel"), style: .secondary, disabled: busy) { model.cancelChange() }
            }
        }
    }

    // MARK: Saved

    private func savedRow(_ provider: TeamSecurityProvider) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            TeamSecurityRowTitle(text: NBLocalization.text("Your provider"))
            ForEach(Array(TeamSecurityRules.providerLines(provider, formats: formats).enumerated()), id: \.offset) { _, line in
                TeamSecurityLineView(line: line)
            }
            if mode.changes {
                TeamSecurityButtons {
                    TeamButton(title: NBLocalization.text("Change"), style: .plain) { model.startChange() }
                    TeamButton(title: NBLocalization.text("Remove this provider"), style: .plain) { model.askRemoveProvider() }
                }
            }
            TeamErrorText(text: model.errors["remove_provider"])
        }
        .padding(14)
    }
}

// MARK: - The setup help

/// One provider's setup help, as a sheet over the dialog: where to go, each of its fields with the NewsBlur value to
/// paste (each with Copy), what else to set, and where its metadata is.
struct TeamSecurityHelpView: View {
    @ObservedObject var model: TeamSecurityModel
    let provider: String
    @Environment(\.dismiss) private var dismiss
    @State private var copied = false

    var body: some View {
        let sheet = TeamSecurityRules.helpSheet(provider)
        return VStack(spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: String(format: NBLocalization.text("Setting up %@"), sheet?.name ?? ""))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 20, .title3))
                    .foregroundColor(TeamSheetLook.text)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                if copied {
                    Text(verbatim: NBLocalization.text("Copied"))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                        .foregroundColor(TeamSheetLook.accent)
                }
                Button(NBLocalization.text("Close")) { dismiss() }
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.accent)
            }
            .padding(20)
            Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5)
            ScrollView {
                if let sheet {
                    VStack(alignment: .leading, spacing: 14) {
                        lines(sheet.whereLines)
                        ForEach(Array(sheet.fields.enumerated()), id: \.offset) { _, field in
                            // TeamSecurityView.swift: a SAML help's field takes a SAML detail, a SCIM help's the base URL.
                            if let value = TeamSecurityRules.helpValue(model.read, sheet: sheet, key: field.key) {
                                TeamSecurityCopyRow(label: String(format: NBLocalization.text("Paste into %@"), field.field), value: value) {
                                    model.copy(TeamSecurityRules.helpCopy(sheet, key: field.key))
                                    copied = true
                                }
                            }
                        }
                        lines(sheet.settings)
                        lines(sheet.metadata)
                    }
                    .padding(20)
                    .frame(maxWidth: 700, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .background(TeamSheetLook.background.ignoresSafeArea())
    }

    private func lines(_ lines: [TeamSecurityLine]) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                Text(verbatim: line.text)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

// MARK: - Pieces

/// A row's name, as TeamRow draws one.
struct TeamSecurityRowTitle: View {
    let text: String

    var body: some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
            .foregroundColor(TeamSheetLook.text)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// A quiet line: a group's hint, or what a row says when it has nothing to show.
struct TeamSecurityQuiet: View {
    let text: String

    var body: some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
            .foregroundColor(TeamSheetLook.detail)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// A line of the tab in its tone's colour, with a state mark when marks is set. Values the server sent are bold where
/// the web makes them bold (a provider's host, a test's email).
struct TeamSecurityLineView: View {
    let line: TeamSecurityLine
    var marks = false
    var quiet = false

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            if marks, let tone = line.tone {
                TeamNotifyMark(tone: tone, size: 16).padding(.top, 1)
            }
            Text(line.sentence.attributed(regular: TeamSheetLook.font("WhitneySSm-Book", 14, .callout),
                                          bold: TeamSheetLook.font("WhitneySSm-Medium", 14, .callout)))
                .foregroundColor(color)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var color: Color {
        switch line.tone {
        case .some(.wait): return TeamFolderLook.amber
        case .some(.bad): return TeamSheetLook.refusal
        default: return quiet ? TeamSheetLook.detail : TeamSheetLook.text
        }
    }
}

/// A value to paste somewhere else, in a monospaced box that keeps it left to right, with its own Copy.
struct TeamSecurityCopyRow: View {
    let label: String
    let value: String
    let copy: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            TeamFieldLabel(text: label)
            HStack(alignment: .center, spacing: 8) {
                Text(verbatim: value)
                    .font(.system(.footnote, design: .monospaced))
                    .foregroundColor(TeamSheetLook.text)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(8)
                    .background(RoundedRectangle(cornerRadius: 6).fill(TeamSheetLook.rowBackground))
                    .environment(\.layoutDirection, .leftToRight)
                TeamButton(title: NBLocalization.text("Copy"), style: .secondary, action: copy)
            }
        }
    }
}

/// A labelled text field of the provider's form. Addresses and names are typed as they are, never capitalized or
/// corrected.
struct TeamSecurityTextField: View {
    let label: String
    @Binding var text: String
    var placeholder = ""
    var url = false

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            TeamFieldLabel(text: label)
            TextField(text: $text, prompt: Text(verbatim: placeholder)) { Text(verbatim: label) }
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(url ? .URL : .default)
                .textContentType(nil)
                .teamField()
        }
    }
}

/// Pasted metadata or a certificate: many lines, typed as they are.
struct TeamSecurityEditor: View {
    @Binding var text: String
    let height: CGFloat

    var body: some View {
        TextEditor(text: $text)
            .font(.system(.footnote, design: .monospaced))
            .foregroundColor(TeamSheetLook.text)
            .scrollContentBackground(.hidden)
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled()
            .padding(6)
            .frame(height: height)
            .background(RoundedRectangle(cornerRadius: 8).fill(TeamSheetLook.background))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(TeamSheetLook.separator, lineWidth: 1))
    }
}

/// Buttons side by side, or one under another when they don't fit (a narrow sheet, the largest text sizes).
struct TeamSecurityButtons<Content: View>: View {
    @ViewBuilder let content: () -> Content

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 12) { content() }
            VStack(alignment: .leading, spacing: 6) { content() }
        }
    }
}

/// The ways to give NewsBlur the SAML settings, as option chips, stacked when they don't fit side by side.
struct TeamSecurityChips: View {
    let options: [(value: String, title: String)]
    let selected: String
    let picked: (String) -> Void

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 8) { chips }
            VStack(alignment: .leading, spacing: 8) { chips }
        }
    }

    private var chips: some View {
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
            .accessibilityAddTraits(isSelected ? [.isSelected, .isButton] : .isButton)
        }
    }
}

/// One choice of "Who is each person".
struct TeamSecurityRadio: View {
    let title: String
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                    .foregroundColor(selected ? TeamSheetLook.accent : TeamSheetLook.detail)
                Text(verbatim: title)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
    }
}
