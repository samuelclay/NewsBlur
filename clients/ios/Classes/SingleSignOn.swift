//
//  SingleSignOn.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import AuthenticationServices
import CryptoKit
import Foundation
import Security
import UIKit

/// SingleSignOn.swift: "Sign in with single sign-on" on the login screen (OnboardingAccountViewController.swift), for a
/// Premium Team Enterprise team whose teammates sign in through the team's identity provider. It follows the app's
/// Google sign in. The person types their work email in the app; each press of Continue makes a new verifier from the
/// system's secure random, kept in memory alone, and sends only its SHA-256 (the challenge) with the email and the
/// platform to POST /api/sso/start (apps/api/sso.py). The answer's address opens in ASWebAuthenticationSession
/// (callback scheme newsblur-auth, not ephemeral, so the browser's own cookies serve an emailed link and a NewsBlur
/// sign in there), and everything the person is asked happens on the server's pages in that sheet. The sheet, or the
/// app's ordinary URL handler while a sign in this app started is pending (NewsBlurAppDelegate.m openURL:), lands on
/// newsblur-auth://sso?handoff=..., and the app finishes with the handoff and the verifier at POST /api/sso/complete,
/// which signs the app in as Apple and Google do; or on newsblur-auth://sso?reason=... from a page that already said
/// why the sign in ended. Nothing here is written to disk, to preferences, to the keychain or to a log.

// MARK: - What the rules give

/// Where a sign in came back to: a handoff to finish with, or the reason a page in the sheet ended it.
enum SingleSignOnLanding: Equatable {
    case handoff(String)
    case reason(String)
}

/// What the login screen shows once a sign in has its answer.
enum SingleSignOnOutcome: Equatable {
    /// Nothing more: the person closed the sheet, or a page in it already said why the sign in ended.
    case nothing
    /// A sentence under the work email field.
    case message(String)
    /// An account a team's single sign-on closed: the server's sentence, and the one time key for "Email me my
    /// sites" when one came.
    case closed(message: String, sitesKey: String?)
    /// Signed in, as a finished Apple or Google sign in is; created is true when this sign in made the account.
    case signedIn(created: Bool)
}

enum SingleSignOnRules {
    /// The scheme and host the sheet comes back on (contract, "The apps"), and the platform the app names.
    static let callbackScheme = "newsblur-auth"
    static let callbackHost = "sso"
    static let platform = "ios"
    /// How long a verifier is held: the server keeps the start's token and the landing's handoff ten minutes.
    static let lifetime: TimeInterval = 10 * 60
    static let startPath = "/api/sso/start"
    static let completePath = "/api/sso/complete"
    static let closedSitesPath = "/team/sso/closed_sites"

    /// The system's secure random, count bytes of it, or nil when it can't give them.
    static func secureRandom(_ count: Int) -> [UInt8]? {
        var bytes = [UInt8](repeating: 0, count: count)
        return SecRandomCopyBytes(kSecRandomDefault, count, &bytes) == errSecSuccess ? bytes : nil
    }

    /// A new verifier for one sign in: 32 bytes of the system's secure random as URL safe base64 without padding, or
    /// nil when there are none.
    static func makeVerifier(random: (Int) -> [UInt8]?) -> String? {
        guard let bytes = random(32), bytes.count == 32 else { return nil }
        return Data(bytes).base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }

    /// The challenge the start sends: the SHA-256 of the verifier's UTF-8 bytes as 64 lowercase hex characters, which
    /// apps/api/sso.py compares with the verifier complete sends.
    static func challenge(_ verifier: String) -> String {
        SHA256.hash(data: Data(verifier.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    /// The work email as it is sent: what was typed, without spaces around it.
    static func workEmail(_ typed: String) -> String {
        typed.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// POST /api/sso/start's fields. The verifier itself is never among them.
    static func startParameters(email: String, challenge: String) -> [String: String] {
        ["email": email, "platform": platform, "challenge": challenge]
    }

    static func completeParameters(handoff: String, verifier: String) -> [String: String] {
        ["handoff": handoff, "verifier": verifier]
    }

    /// Whether an address is a single sign-on landing, newsblur-auth://sso, whatever it carries.
    static func isLanding(_ url: URL?) -> Bool {
        url?.scheme?.lowercased() == callbackScheme && url?.host?.lowercased() == callbackHost
    }

    /// Where a landing came back to: exactly one of a handoff and a reason on newsblur-auth://sso, or nil for any
    /// other address.
    static func landing(_ url: URL?) -> SingleSignOnLanding? {
        guard let url, isLanding(url), let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems else {
            return nil
        }
        let handoff = items.first { $0.name == "handoff" }?.value
        let reason = items.first { $0.name == "reason" }?.value
        switch (handoff, reason) {
        case let (handoff?, nil) where !handoff.isEmpty: return .handoff(handoff)
        case let (nil, reason?) where !reason.isEmpty: return .reason(reason)
        default: return nil
        }
    }

    /// The address a successful start answered with, to open in the sheet, or nil when the answer is no success or
    /// carries no web address.
    static func sheetAddress(_ answer: [String: Any]?) -> URL? {
        guard let answer, answer["code"] as? Int == 1, let address = answer["url"] as? String,
              let url = URL(string: address), url.scheme?.lowercased() == "https", url.host != nil else { return nil }
        return url
    }

    /// The app's own sentence for an answer that never came or couldn't be read.
    static var failedSentence: String { NBLocalization.text("The request failed. Please try again.") }

    /// What the app says when a sign in ran out of its ten minutes, or the sheet landed on expired.
    static var expiredSentence: String { NBLocalization.text("This sign in expired. Try again.") }

    /// A refusal's sentence exactly as the server sent it, or the app's own when there was none.
    static func refusalMessage(_ answer: [String: Any]?) -> String {
        (answer?["message"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? failedSentence
    }

    /// The one time key for "Email me my sites" an answer carries (contract, "Email me my sites"), or nil.
    static func closedSitesKey(_ answer: [String: Any]?) -> String? {
        (answer?["closed_sites_key"] as? String).flatMap { $0.isEmpty ? nil : $0 }
    }

    /// What complete's answer leads to: signed in, a closed account with its key, or the refusal's sentence as sent.
    static func completeOutcome(_ answer: [String: Any]?) -> SingleSignOnOutcome {
        if let answer, answer["code"] as? Int == 1 {
            return .signedIn(created: answer["created"] as? Bool == true)
        }
        if let key = closedSitesKey(answer) {
            return .closed(message: refusalMessage(answer), sitesKey: key)
        }
        return .message(refusalMessage(answer))
    }

    /// What a landing's reason leads to. refused and cancelled end on a page that already said why, so the app shows
    /// nothing more; expired says so. A reason this app doesn't know ended on a page that said why too.
    static func reasonOutcome(_ reason: String) -> SingleSignOnOutcome {
        reason == "expired" ? .message(expiredSentence) : .nothing
    }
}

// MARK: - The requests and the sheet

/// Posts form fields to the app's server. done hears the answer's JSON whatever its HTTP status, so a refusal's reason
/// and keys are read, or nil when no readable answer came.
@MainActor protocol SingleSignOnRequesting: AnyObject {
    func post(_ path: String, _ parameters: [String: String], done: @escaping ([String: Any]?) -> Void)
}

/// The browser sheet a sign in opens. completion hears where it came back to, or nil with the error it closed with;
/// open answers false when the sheet couldn't open. close puts the sheet away, and its completion is never heard.
@MainActor protocol SingleSignOnBrowsing: AnyObject {
    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool
    func close()
}

/// The app's own HTTP client, the one /api/social/complete goes through (OnboardingAPI.session): form fields, the
/// app's User-Agent and language, and no Origin or Referer.
@MainActor final class SingleSignOnAppRequests: SingleSignOnRequesting {
    func post(_ path: String, _ parameters: [String: String], done: @escaping ([String: Any]?) -> Void) {
        Task { @MainActor in
            done(try? await OnboardingAPI.answer(path, body: parameters))
        }
    }
}

/// The sheet: ASWebAuthenticationSession over the login screen, as Google's sign in opens it, never ephemeral.
@MainActor final class SingleSignOnSheet: NSObject, SingleSignOnBrowsing, ASWebAuthenticationPresentationContextProviding {
    private let anchor: () -> UIWindow?
    private var session: ASWebAuthenticationSession?
    private var opened: UUID?

    init(anchor: @escaping () -> UIWindow?) {
        self.anchor = anchor
    }

    /// The session for an address. Not ephemeral: it shares the system browser's cookies, so a proof by an emailed
    /// link opened there, and "Use single sign-on with your account" for a NewsBlur sign in there, can finish.
    static func makeSession(_ url: URL, callbackScheme: String,
                            completion: @escaping ASWebAuthenticationSession.CompletionHandler) -> ASWebAuthenticationSession {
        let session = ASWebAuthenticationSession(url: url, callbackURLScheme: callbackScheme, completionHandler: completion)
        session.prefersEphemeralWebBrowserSession = false
        return session
    }

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        close()
        let id = UUID()
        let session = Self.makeSession(url, callbackScheme: callbackScheme) { [weak self] callbackURL, error in
            Task { @MainActor in
                guard let self, self.opened == id else { return }
                self.opened = nil
                self.session = nil
                completion(callbackURL, error)
            }
        }
        session.presentationContextProvider = self
        opened = id
        self.session = session
        return session.start()
    }

    func close() {
        let open = session
        opened = nil
        session = nil
        open?.cancel()
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        anchor() ?? ASPresentationAnchor()
    }
}

// MARK: - One sign in

/// The sign in the login screen waits on, from Continue to its answer. It holds the verifier in memory for that one
/// sign in and throws it away when complete answers, when the sheet ends with a reason or is closed, when start
/// refuses, when the person goes back, and after ten minutes. A landing, or an answer, for a sign in it no longer
/// waits on is ignored: no request, nothing shown.
@MainActor final class SingleSignOnSignIn {
    private struct Pending {
        let attempt: UUID
        let verifier: String
        let started: Date
        /// The sheet is open: before that no landing can be this sign in's.
        var sheetOpened = false
    }

    /// The sign in the app's URL handler hands a landing to (SingleSignOnLandings).
    private(set) static weak var current: SingleSignOnSignIn?

    let requests: SingleSignOnRequesting
    private let browser: SingleSignOnBrowsing
    private let now: () -> Date
    private let random: (Int) -> [UInt8]?
    private var pending: Pending?
    /// The sign in the person waits on: its start, its sheet, or its finish.
    private var attempt: UUID?
    private var expiry: Task<Void, Never>?
    /// What the login screen hears, once for each Continue that sent a start.
    var finished: ((SingleSignOnOutcome) -> Void)?

    init(requests: SingleSignOnRequesting, browser: SingleSignOnBrowsing, now: @escaping () -> Date = Date.init,
         random: @escaping (Int) -> [UInt8]? = SingleSignOnRules.secureRandom) {
        self.requests = requests
        self.browser = browser
        self.now = now
        self.random = random
    }

    /// Whether a sign in is under way: its start, its sheet or its finish.
    var isWaiting: Bool { attempt != nil }

    /// Whether a verifier is held now.
    var holdsVerifier: Bool { pending != nil }

    /// Continue: a new verifier, and its challenge sent with the work email. Nothing happens, and false comes back,
    /// for an empty email or while a sign in is under way.
    @discardableResult func start(email typed: String) -> Bool {
        let email = SingleSignOnRules.workEmail(typed)
        guard !email.isEmpty, attempt == nil, let verifier = SingleSignOnRules.makeVerifier(random: random) else { return false }
        let id = UUID()
        attempt = id
        pending = Pending(attempt: id, verifier: verifier, started: now())
        Self.current = self
        scheduleExpiry(id)
        let parameters = SingleSignOnRules.startParameters(email: email, challenge: SingleSignOnRules.challenge(verifier))
        requests.post(SingleSignOnRules.startPath, parameters) { [weak self] answer in
            self?.started(id, answer)
        }
        return true
    }

    /// start answered: a refusal ends the sign in with its sentence; a success opens the sheet.
    private func started(_ id: UUID, _ answer: [String: Any]?) {
        guard attempt == id, pending?.attempt == id else { return }
        guard let url = SingleSignOnRules.sheetAddress(answer) else {
            return end(id, .message(SingleSignOnRules.refusalMessage(answer)))
        }
        pending?.sheetOpened = true
        let opened = browser.open(url, callbackScheme: SingleSignOnRules.callbackScheme) { [weak self] callback, _ in
            self?.sheetReturned(id, callback)
        }
        if !opened { end(id, .message(SingleSignOnRules.failedSentence)) }
    }

    /// The sheet came back, with where it landed, or with nothing when the person closed it.
    private func sheetReturned(_ id: UUID, _ callback: URL?) {
        guard attempt == id, pending?.attempt == id else { return }
        guard let callback else { return end(id, .nothing) }
        land(callback, attempt: id)
    }

    /// A landing from the app's ordinary URL handler (an emailed link finished in the system browser). Taken only
    /// while this app's sign in has its sheet open; the sheet then closes, and anything else is ignored.
    func landed(_ url: URL) {
        guard let pending, pending.sheetOpened, SingleSignOnRules.landing(url) != nil else { return }
        land(url, attempt: pending.attempt)
    }

    private func land(_ url: URL, attempt id: UUID) {
        guard attempt == id, let held = pending, held.attempt == id else { return }
        browser.close()
        if now().timeIntervalSince(held.started) > SingleSignOnRules.lifetime {
            return end(id, .message(SingleSignOnRules.expiredSentence))
        }
        switch SingleSignOnRules.landing(url) {
        case let .reason(reason)?:
            end(id, SingleSignOnRules.reasonOutcome(reason))
        case let .handoff(handoff)?:
            // The verifier goes with this one finish and is forgotten here, whatever complete answers.
            pending = nil
            expiry?.cancel()
            let parameters = SingleSignOnRules.completeParameters(handoff: handoff, verifier: held.verifier)
            requests.post(SingleSignOnRules.completePath, parameters) { [weak self] answer in
                self?.end(id, SingleSignOnRules.completeOutcome(answer))
            }
        case nil:
            end(id, .message(SingleSignOnRules.failedSentence))
        }
    }

    /// The person left the work email step, or the login screen dropped the sign in: whatever it waited on is
    /// forgotten, its sheet put away, and nothing is said.
    func cancel() {
        guard attempt != nil || pending != nil else { return }
        browser.close()
        attempt = nil
        pending = nil
        expiry?.cancel()
        expiry = nil
    }

    /// "Email me my sites": the key alone, posted once; done hears the answer's sentence, or the app's own when none
    /// came.
    func askForSites(key: String, done: @escaping (String) -> Void) {
        requests.post(SingleSignOnRules.closedSitesPath, ["key": key]) { answer in
            done(SingleSignOnRules.refusalMessage(answer))
        }
    }

    private func end(_ id: UUID, _ outcome: SingleSignOnOutcome) {
        guard attempt == id else { return }
        attempt = nil
        pending = nil
        expiry?.cancel()
        expiry = nil
        finished?(outcome)
    }

    /// Ten minutes on, a sign in still holding its verifier ends: the sheet closes and the app says it expired. One
    /// already finishing keeps going, since its verifier was sent in time.
    private func scheduleExpiry(_ id: UUID) {
        expiry?.cancel()
        expiry = Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(SingleSignOnRules.lifetime * 1_000_000_000))
            guard !Task.isCancelled else { return }
            self?.expire(id)
        }
    }

    /// The ten minutes are up for this sign in (also called by NewsBlurTests in place of waiting).
    func expire(_ id: UUID? = nil) {
        guard let held = pending, id == nil || held.attempt == id else { return }
        browser.close()
        end(held.attempt, .message(SingleSignOnRules.expiredSentence))
    }
}

/// NewsBlurAppDelegate.m openURL: hands every newsblur-auth://sso address here. The sign in this app started takes it
/// while its sheet is open; any other time it is ignored. Either way no other handler opens it.
@MainActor @objcMembers final class SingleSignOnLandings: NSObject {
    @objc(openLanding:) static func open(landing url: URL) -> Bool {
        guard SingleSignOnRules.isLanding(url) else { return false }
        SingleSignOnSignIn.current?.landed(url)
        return true
    }
}

// MARK: - Fixtures

/// SingleSignOn.swift: in a simulator build with the user default sso_fixture set (a launch argument,
/// -sso_fixture <state>, sets it for one launch), the answers come from the app itself, in the contract's shapes, and
/// no request of the sign in leaves the app. No team on a local stack has a provider, so these draw every screen the
/// real server can't. The states:
/// - start-rate-limited, start-bad-platform, start-bad-challenge, start-bad-email, start-no-team: start refuses.
/// - sheet: start answers with a made up address on sso.example and the real sheet opens (the system asks first).
/// - landing-refused, landing-cancelled, landing-expired: the sheet comes back by itself with that reason, loading
///   nothing; landing-closed: it closes as if the person closed it.
/// - complete-ok, complete-created, complete-expired, complete-bad-verifier, complete-not-allowed,
///   complete-rate-limited, complete-closed-no-key (account_closed without closed_sites_key, as "Not now" on a
///   closed account's join step answers): the sheet lands with a made up handoff and complete answers so.
/// - login-covered: the password sign in (POST /api/login) is refused as a teammate whose team requires single
///   sign-on. The typed password is not sent.
/// - closed-sent, closed-sent-today, closed-no-personal-email, closed-expired, closed-try-later: the password sign in
///   and complete both answer a closed account with a made up key, and "Email me my sites" answers sites_sent,
///   sites_sent_today, sites_no_personal_email, sites_expired or sites_try_later.
/// - join, join-sso: the join screen (TeamJoin.swift) reads a made up invite to Harbor Dispatch for any token, and
///   Join answers without and with sso_message.
enum SingleSignOnFixtures {
    static let key = "sso_fixture"

    static var state: String? {
        #if targetEnvironment(simulator)
        return UserDefaults.standard.string(forKey: key)
        #else
        return nil
        #endif
    }

    @MainActor static func requests() -> SingleSignOnRequesting {
        #if targetEnvironment(simulator)
        if let state, !state.hasPrefix("join") { return SingleSignOnFixtureRequests(state: state) }
        #endif
        return SingleSignOnAppRequests()
    }

    @MainActor static func browser(anchor: @escaping () -> UIWindow?) -> SingleSignOnBrowsing {
        #if targetEnvironment(simulator)
        if let state, state.hasPrefix("landing") || state.hasPrefix("complete") || state.hasPrefix("closed") {
            return SingleSignOnFixtureBrowser(state: state)
        }
        #endif
        return SingleSignOnSheet(anchor: anchor)
    }

    /// The requests the join screen sends (TeamJoinScreen).
    @MainActor static func joinRequests() -> TeamRequesting {
        #if targetEnvironment(simulator)
        if let state, state.hasPrefix("join") { return SingleSignOnJoinFixtureRequests(state: state) }
        #endif
        return AppTeamRequests()
    }

    /// The password sign in's answer in the login-covered and closed states (OnboardingAPI.request), or nil, which
    /// sends the request as always.
    static func passwordAnswer(_ path: String) -> [String: Any]? {
        #if targetEnvironment(simulator)
        guard path == "/api/login", let state else { return nil }
        if state == "login-covered" {
            return ["code": -1, "errors": ["__all__": [
                "Harbor Dispatch signs in with single sign-on. Use \"Sign in with single sign-on\" and your work email. You'll find \"Sign in with single sign-on\" on the login screen. If it isn't there, update the NewsBlur app."
            ]]]
        }
        if state.hasPrefix("closed") {
            return ["code": -1, "errors": ["__all__": [closedSentence]], "closed_sites_key": madeUpSitesKey]
        }
        #endif
        return nil
    }

    static let closedSentence = "This account was made by Harbor Dispatch's single sign-on and closed when you left the team. Your sites and folders are kept."
    static let madeUpSitesKey = "made-up-closed-sites-key"
}

#if targetEnvironment(simulator)
/// The fixture answers for the sign in's three endpoints; nothing is sent.
@MainActor final class SingleSignOnFixtureRequests: SingleSignOnRequesting {
    let state: String

    init(state: String) {
        self.state = state
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping ([String: Any]?) -> Void) {
        let answer: [String: Any]
        switch path {
        case SingleSignOnRules.startPath: answer = start(parameters)
        case SingleSignOnRules.completePath: answer = complete()
        case SingleSignOnRules.closedSitesPath: answer = closedSites(parameters)
        default: answer = refusal("not_found", "That team or teammate wasn't found.")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { done(answer) }
    }

    private func refusal(_ reason: String, _ message: String) -> [String: Any] {
        ["code": -1, "reason": reason, "message": message]
    }

    private func start(_ parameters: [String: String]) -> [String: Any] {
        let domain = parameters["email"]?.split(separator: "@").last.map(String.init) ?? ""
        switch state {
        case "start-rate-limited": return refusal("rate_limited", "Please wait a minute before trying again.")
        case "start-bad-platform": return refusal("bad_platform", "Single sign-on can't start from this app.")
        case "start-bad-challenge": return refusal("bad_challenge", "Single sign-on couldn't start. Try again.")
        case "start-bad-email": return refusal("bad_email", "That isn't an email address. Type the email you use at work.")
        case "start-no-team":
            return refusal("no_team", "No team signs in with single sign-on at \(domain). Sign in with your password, or with Apple or Google, instead.")
        default:
            return ["code": 1, "url": "https://sso.example/sso/start/made-up-team?app=made-up-app-token"]
        }
    }

    private func complete() -> [String: Any] {
        switch state {
        case "complete-ok": return ["code": 1, "username": "priya", "created": false]
        case "complete-created": return ["code": 1, "username": "priya", "created": true]
        case "complete-expired": return refusal("expired", "This sign in expired or was already used. Try signing in again.")
        case "complete-bad-verifier": return refusal("bad_verifier", "This sign in couldn't be finished in this app. Try signing in again.")
        case "complete-not-allowed": return refusal("not_allowed", "Single sign-on can't sign you in to this account now. Ask your team's owner.")
        case "complete-rate-limited": return refusal("rate_limited", "Please wait a minute before trying again.")
        case "complete-closed-no-key": return refusal("account_closed", SingleSignOnFixtures.closedSentence)
        default:
            var closed = refusal("account_closed", SingleSignOnFixtures.closedSentence)
            closed["closed_sites_key"] = SingleSignOnFixtures.madeUpSitesKey
            return closed
        }
    }

    private func closedSites(_ parameters: [String: String]) -> [String: Any] {
        guard parameters == ["key": SingleSignOnFixtures.madeUpSitesKey] else {
            return refusal("sites_expired", "That took too long. Sign in again to ask for your sites.")
        }
        switch state {
        case "closed-sent-today":
            return refusal("sites_sent_today", "We sent your sites to the personal email you added in the last day. You can ask again tomorrow.")
        case "closed-no-personal-email":
            return refusal("sites_no_personal_email", "There's no personal email on this account to send your sites to. Write to samuel@newsblur.com and we'll help.")
        case "closed-expired": return refusal("sites_expired", "That took too long. Sign in again to ask for your sites.")
        case "closed-try-later": return refusal("sites_try_later", "Too many tries from here. Wait a minute and try again.")
        default: return ["code": 1, "reason": "sites_sent", "message": "We sent your sites to the personal email you added."]
        }
    }
}

/// A stand in for the sheet that loads nothing and comes back by itself, as the state says.
@MainActor final class SingleSignOnFixtureBrowser: SingleSignOnBrowsing {
    let state: String
    private var opened: UUID?

    init(state: String) {
        self.state = state
    }

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        let id = UUID()
        opened = id
        let back: URL?
        switch state {
        case "landing-refused": back = URL(string: "newsblur-auth://sso?reason=refused")
        case "landing-cancelled": back = URL(string: "newsblur-auth://sso?reason=cancelled")
        case "landing-expired": back = URL(string: "newsblur-auth://sso?reason=expired")
        case "landing-closed": back = nil
        default: back = URL(string: "newsblur-auth://sso?handoff=made-up-handoff")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { [weak self] in
            guard let self, self.opened == id else { return }
            self.opened = nil
            completion(back, back == nil ? ASWebAuthenticationSessionError(.canceledLogin) : nil)
        }
        return true
    }

    func close() {
        opened = nil
    }
}

/// The join screen's fixture answers: a made up invite to Harbor Dispatch for any token, and Join's answer with
/// sso_message (join-sso) or without it (join). Every other request is answered by nothing and nothing is sent.
@MainActor final class SingleSignOnJoinFixtureRequests: TeamRequesting {
    let state: String

    init(state: String) {
        self.state = state
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        let invite: [String: Any] = ["team_name": "Harbor Dispatch", "member_count": 6, "inviter": "maya", "role": "member",
                                     "kind": "link", "relation": ["kind": "none"]]
        answer(done, path == "/team/invite_preview" ? ["code": 1, "invite": invite] : nil)
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        guard path == "/team/accept_invite" else { return answer(done, nil) }
        let sso: Any = state == "join-sso"
            ? "Harbor Dispatch requires single sign-on, so from now on you sign in with \"Sign in with single sign-on\" and your work email."
            : NSNull()
        answer(done, ["code": 1, "sso_message": sso])
    }

    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        answer(done, nil)
    }

    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
        answer(done, nil)
    }

    func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { done(nil, nil) }
    }

    private func answer(_ done: @escaping (Any?) -> Void, _ response: [String: Any]?) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { done(response) }
    }
}
#endif
