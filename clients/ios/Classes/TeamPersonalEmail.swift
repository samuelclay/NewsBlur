//
//  TeamPersonalEmail.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamPersonalEmail.swift: the personal email a team that requires single sign-on asks its teammates for, so a
/// password reset, or a closed account's sites, can reach them once they leave (the contract's "A personal email, and
/// a closed account's sites", apps/team/sso_recovery.py). The line that shows it (TeamPersonalEmailView.swift) follows
/// the web's Account row (media/js/newsblur/common/team_security.js personal_email_view, where 'row') and is drawn from
/// GET /team/sso/personal_email alone. The server's sentences are shown as it sent them: the ask, each answer's and
/// each refusal's. Add, Send again and Remove each post at once, through one path that draws only the newest answer.

/// What GET /team/sso/personal_email, and every answer to a change, says of the account's personal email.
struct TeamPersonalEmailState: Equatable {
    /// The account holds a seat on a team that requires single sign-on now and is asked for one.
    let asked: Bool
    /// The server's sentence asking for one, nil when not asked.
    let message: String?
    /// The confirmed address, nil when none is confirmed.
    let email: String?
    /// An address waiting for its link, nil when none is.
    let pending: String?

    init?(json: Any?) {
        guard let state = json as? [String: Any] else { return nil }
        asked = (state["asked"] as? NSNumber)?.boolValue == true
        message = Self.text(state["message"])
        email = (state["confirmed"] as? NSNumber)?.boolValue == true ? Self.text(state["email"]) : nil
        pending = Self.text(state["pending_email"])
    }

    private static func text(_ value: Any?) -> String? {
        (value as? String).flatMap { $0.isEmpty ? nil : $0 }
    }
}

/// The server's sentence from the last answer to a change, with the waiting address that answer left, if any.
struct TeamPersonalEmailNotice: Equatable {
    let message: String
    let email: String?
}

/// One line the personal email says: the server's sentence as it sent it, or one of the app's own about an address.
enum TeamPersonalEmailSaying: Equatable {
    case server(String)
    /// The address waiting for its link.
    case waiting(String)
    /// The confirmed address, which keeps working while a new one waits.
    case stays(String)

    /// The line as a sentence, with the address set in bold.
    var sentence: TeamSentence {
        switch self {
        case let .server(message):
            return TeamSentence(format: "%@", arguments: [.text(message)])
        case let .waiting(email):
            return TeamSentence(format: NBLocalization.text("%@ is waiting to be confirmed. Open the link we sent."), arguments: [.name(email)])
        case let .stays(email):
            return TeamSentence(format: NBLocalization.text("%@ stays your personal email until the new one is confirmed."),
                                arguments: [.name(email)])
        }
    }
}

/// What the line shows: the server's ask over the field while no address is confirmed, the lines it says now, the
/// confirmed address on its own, the email field with Add, the waiting address Send again sends, and whether "Use a
/// different address", Change, Remove and Cancel show.
struct TeamPersonalEmailShown: Equatable {
    var hint: String?
    var lines: [TeamPersonalEmailSaying] = []
    var address: String?
    var field = false
    var sendAgain: String?
    var otherAddress = false
    var change = false
    var remove = false
    var cancel = false
}

/// What an answer to Add, Send again or Remove says: the personal email as it is now with the server's sentence, or
/// the refusal's sentence as sent, or the app's own when no answer came.
enum TeamPersonalEmailAnswer: Equatable {
    case done(TeamPersonalEmailState, notice: TeamPersonalEmailNotice?)
    case refused(String)
}

enum TeamPersonalEmailRules {
    static let readPath = "/team/sso/personal_email"
    static let addPath = "/team/sso/personal_email/add"
    static let removePath = "/team/sso/personal_email/remove"

    /// What the line shows (team_security.js personal_email_view, where 'row'), or nil when nothing does: a read that
    /// failed or hasn't come, or an account that isn't asked, holds no address and has had no answer to show. editing is
    /// true once Change or "Use a different address" opened the field. Someone not asked can't add an address (the
    /// server refuses it, not_asked), so they get Remove alone.
    static func shown(_ state: TeamPersonalEmailState?, editing: Bool, notice: TeamPersonalEmailNotice?) -> TeamPersonalEmailShown? {
        guard let state else { return nil }
        let email = state.email
        let pending = state.pending
        if !state.asked, email == nil, pending == nil, notice == nil { return nil }
        var shown = TeamPersonalEmailShown()
        // TeamPersonalEmail.swift: the server's sentence about the address now waiting says what the waiting line would,
        // and more exactly, so it takes that line's place; any other sentence (a removal) comes first.
        let aboutPending = notice != nil && pending != nil && notice?.email == pending
        if let notice, !aboutPending { shown.lines.append(.server(notice.message)) }
        if let pending, !editing {
            if aboutPending, let notice {
                shown.lines.append(.server(notice.message))
            } else {
                shown.lines.append(.waiting(pending))
            }
            if let email { shown.lines.append(.stays(email)) }
            shown.sendAgain = state.asked ? pending : nil
            shown.otherAddress = state.asked
            shown.remove = !state.asked || email != nil
            return shown
        }
        if let email, !editing {
            shown.address = email
            shown.change = state.asked
            shown.remove = true
            return shown
        }
        guard state.asked else { return shown }
        if let email { shown.lines.append(.stays(email)) }
        shown.hint = email == nil ? state.message : nil
        shown.field = true
        shown.cancel = editing && (email != nil || pending != nil)
        return shown
    }

    /// What Add sends (POST /team/sso/personal_email/add): the address typed, trimmed, and nothing else, or nil for an
    /// empty field, which sends nothing. The server checks the address.
    static func addParameters(_ typed: String) -> [String: String]? {
        let email = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        return email.isEmpty ? nil : ["email": email]
    }

    /// What Send again sends: the waiting address exactly as the server sent it, never what the field holds.
    static func sendAgainParameters(_ state: TeamPersonalEmailState?) -> [String: String]? {
        guard let state, state.asked, let pending = state.pending else { return nil }
        return ["email": pending]
    }

    static func answer(_ response: Any?) -> TeamPersonalEmailAnswer {
        let answer = response as? [String: Any] ?? [:]
        if TeamReadStatus.intValue(answer["code"]) == 1, let fresh = TeamPersonalEmailState(json: answer["personal_email"]) {
            let notice = (answer["message"] as? String).flatMap { $0.isEmpty ? nil : TeamPersonalEmailNotice(message: $0, email: fresh.pending) }
            return .done(fresh, notice: notice)
        }
        if TeamReadStatus.intValue(answer["code"]) == -1, let message = answer["message"] as? String, !message.isEmpty {
            return .refused(message)
        }
        return .refused(TeamDialogRules.failedMessage)
    }
}

/// The personal email line's state. It reads GET /team/sso/personal_email when a screen it sits on opens for an account
/// on a team (open), never at launch; a failed read draws nothing. Add, Send again and Remove go through send, which
/// draws only the newest answer, so an answer that comes after a later request is not drawn over it. Remove asks first.
/// Every place that draws the line (the team dialog's Members tab and Preferences' Account) takes the one model of the
/// signed in account (signedIn), so a change made in one is what the other shows, and each opening reads the server
/// again. Every answer reaches it weakly.
@MainActor final class TeamPersonalEmailModel: ObservableObject {
    enum Sending: Equatable {
        case add, again, remove
    }

    @Published private(set) var state: TeamPersonalEmailState?
    /// Change or "Use a different address" opened the field.
    @Published private(set) var editing = false
    @Published private(set) var notice: TeamPersonalEmailNotice?
    /// The last change's refusal, in the server's words, or the app's when no answer came.
    @Published private(set) var error: String?
    /// The change whose answer the line waits for, which turns its controls off.
    @Published private(set) var sending: Sending?
    @Published private(set) var askingRemove = false
    @Published var draft = ""

    let requests: TeamRequesting
    /// Moves on with every request, so only the newest one's answer is drawn.
    private var newest = 0

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    /// TeamPersonalEmail.swift: the model of the account last asked for, which every place drawing the line takes.
    private static var current: (account: String, model: TeamPersonalEmailModel)?

    /// The one model for an account: the same for every place that asks while that account is signed in, and a new one,
    /// sending through requests, once another account asks.
    static func shared(account: String, requests: () -> TeamRequesting) -> TeamPersonalEmailModel {
        if let current, current.account == account { return current.model }
        let model = TeamPersonalEmailModel(requests: requests())
        current = (account, model)
        return model
    }

    /// The signed in account's model, sending through the team dialog's connection (TeamBillingFixtures.requests: the
    /// server, or a simulator fixture).
    static func signedIn() -> TeamPersonalEmailModel {
        shared(account: NewsBlurAppDelegate.shared?.activeUsername ?? "", requests: { TeamBillingFixtures.requests() })
    }

    var shown: TeamPersonalEmailShown? { TeamPersonalEmailRules.shown(state, editing: editing, notice: notice) }

    /// A screen showing the line opened for an account on a team: what the line was doing is let go, nothing is drawn
    /// until GET /team/sso/personal_email answers, and a failed read leaves nothing drawn.
    func open() {
        state = nil
        editing = false
        notice = nil
        error = nil
        sending = nil
        askingRemove = false
        draft = ""
        newest += 1
        let read = newest
        requests.get(TeamPersonalEmailRules.readPath, [:]) { [weak self] response in
            guard let self, read == self.newest, let answer = response as? [String: Any],
                  TeamReadStatus.intValue(answer["code"]) == 1,
                  let fresh = TeamPersonalEmailState(json: answer["personal_email"]) else { return }
            self.state = fresh
        }
    }

    func add() {
        guard let parameters = TeamPersonalEmailRules.addParameters(draft) else { return }
        send(.add, TeamPersonalEmailRules.addPath, parameters)
    }

    func sendAgain() {
        guard let parameters = TeamPersonalEmailRules.sendAgainParameters(state) else { return }
        send(.again, TeamPersonalEmailRules.addPath, parameters)
    }

    /// Remove asks first, in place.
    func askRemove() {
        guard shown?.remove == true else { return }
        askingRemove = true
        error = nil
    }

    func cancelRemove() {
        askingRemove = false
    }

    func confirmRemove() {
        guard askingRemove else { return }
        askingRemove = false
        send(.remove, TeamPersonalEmailRules.removePath, [:])
    }

    /// Change and "Use a different address" open the field; Cancel closes it.
    func edit(_ editing: Bool) {
        self.editing = editing
        error = nil
        askingRemove = false
    }

    private func send(_ kind: Sending, _ path: String, _ parameters: [String: String]) {
        guard state != nil else { return }
        newest += 1
        let request = newest
        sending = kind
        error = nil
        requests.post(path, parameters) { [weak self] response in
            guard let self, request == self.newest else { return }
            self.sending = nil
            switch TeamPersonalEmailRules.answer(response) {
            case let .done(fresh, notice):
                self.state = fresh
                self.editing = false
                self.notice = notice
                // TeamPersonalEmail.swift: what was typed while the address was out stays, unless it is the address sent.
                if kind == .add, TeamPersonalEmailRules.addParameters(self.draft) == parameters { self.draft = "" }
            case let .refused(message):
                self.error = message
                self.notice = nil
            }
        }
    }
}
