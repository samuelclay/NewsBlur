import CryptoKit
import Security
import XCTest

@testable import NewsBlur

/// SingleSignOnTests.swift checks "Sign in with single sign-on" on the login screen (SingleSignOn.swift and
/// OnboardingAccountViewController.swift): the verifier made for each Continue, held in memory alone and sent only to
/// complete; the challenge; start's refusals; the sheet; every landing, from the sheet or from the app's URL handler,
/// taken only while the sign in the app just started waits on it; complete's answers; a closed account's "Email me my
/// sites"; and the login screen after each. The answers have the shapes apps/api/sso.py sends (the single sign-on
/// client contract, "The apps"). No request leaves the test, and nothing here needs a signed in app.
@MainActor final class Test_SingleSignOn: XCTestCase {
    private let startRefusal: [String: Any] = [
        "code": -1, "reason": "no_team",
        "message": "No team signs in with single sign-on at harbor.example. Sign in with your password, or with Apple or Google, instead."
    ]
    private let startSuccess: [String: Any] = ["code": 1, "url": "https://sso.example/sso/start/made-up-team?app=made-up-app-token"]
    private let handoffLanding = URL(string: "newsblur-auth://sso?handoff=made-up-handoff")!

    private func makeSignIn(_ requests: RecordedSignInRequests, _ sheet: RecordedSheet, clock: TestClock = TestClock())
        -> (SingleSignOnSignIn, OutcomeLog) {
        let signIn = SingleSignOnSignIn(requests: requests, browser: sheet, now: { clock.now })
        let log = OutcomeLog()
        signIn.finished = { log.outcomes.append($0) }
        return (signIn, log)
    }

    private func challenge(of verifier: String) -> String {
        SHA256.hash(data: Data(verifier.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    // MARK: The verifier and the challenge

    func test_continueSendsOnlyTheEmailIosAndAChallengeAndANewVerifierEachTime() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)

        XCTAssertFalse(signIn.start(email: "   "), "An empty field does nothing")
        XCTAssertTrue(requests.sent.isEmpty)

        requests.answers[SingleSignOnRules.startPath] = startRefusal
        XCTAssertTrue(signIn.start(email: "  priya@harbor.example "))
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        requests.answers[SingleSignOnRules.completePath] = ["code": 1, "username": "priya", "created": false]
        XCTAssertTrue(signIn.start(email: "priya@harbor.example"))
        sheet.land(handoffLanding)

        let starts = requests.sent.filter { $0.path == SingleSignOnRules.startPath }
        XCTAssertEqual(starts.count, 2)
        for start in starts {
            XCTAssertEqual(Set(start.parameters.keys), ["email", "platform", "challenge"], "Nothing else goes with the start")
            XCTAssertEqual(start.parameters["email"], "priya@harbor.example")
            XCTAssertEqual(start.parameters["platform"], "ios")
        }
        XCTAssertNotEqual(starts[0].parameters["challenge"], starts[1].parameters["challenge"],
                          "Every press of Continue makes a new verifier")
        let complete = requests.sent.filter { $0.path == SingleSignOnRules.completePath }
        XCTAssertEqual(complete.count, 1)
        let verifier = complete[0].parameters["verifier"] ?? ""
        XCTAssertEqual(verifier.count, 43, "32 random bytes as URL safe base64 without padding")
        XCTAssertNil(verifier.range(of: "[^A-Za-z0-9_-]", options: .regularExpression))
        XCTAssertEqual(challenge(of: verifier), starts[1].parameters["challenge"], "complete sends the verifier of this sign in's challenge")
        XCTAssertFalse(starts.flatMap { $0.parameters.values }.contains(verifier), "The verifier is never sent at the start")
        XCTAssertEqual(log.outcomes, [.message(startRefusal["message"] as! String), .signedIn(created: false)])
    }

    func test_theChallengeIsTheLowercaseHexSHA256OfTheVerifier() {
        XCTAssertEqual(SingleSignOnRules.challenge("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        let verifier = SingleSignOnRules.makeVerifier { count in [UInt8](repeating: 0xfb, count: count) }
        XCTAssertEqual(verifier, "-_v7-_v7-_v7-_v7-_v7-_v7-_v7-_v7-_v7-_v7-_s")
        XCTAssertNil(SingleSignOnRules.makeVerifier { _ in nil }, "No secure random, no verifier")
        let challenge = SingleSignOnRules.challenge(verifier ?? "")
        XCTAssertEqual(challenge.count, 64)
        XCTAssertNil(challenge.range(of: "[^0-9a-f]", options: .regularExpression))
    }

    func test_theVerifierIsHeldInMemoryAloneAndSentOnlyToComplete() throws {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, _) = makeSignIn(requests, sheet)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        XCTAssertTrue(signIn.start(email: "priya@harbor.example"))
        XCTAssertTrue(signIn.holdsVerifier)
        sheet.land(handoffLanding)
        let verifier = try XCTUnwrap(requests.sent.last?.parameters["verifier"])
        XCTAssertEqual(requests.sent.last?.path, SingleSignOnRules.completePath)
        XCTAssertFalse(signIn.holdsVerifier, "The verifier goes with its one finish")

        let defaults = UserDefaults.standard.dictionaryRepresentation().values.map { String(describing: $0) }
        XCTAssertFalse(defaults.contains { $0.contains(verifier) }, "Never in preferences")
        var found: CFTypeRef?
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecMatchLimit as String: kSecMatchLimitAll,
                                    kSecReturnData as String: true]
        if SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess {
            let items = (found as? [Data]) ?? []
            XCTAssertFalse(items.contains { String(decoding: $0, as: UTF8.self).contains(verifier) }, "Never in the keychain")
        }
    }

    // MARK: start

    func test_aStartRefusalShowsTheServersSentenceAndKeepsNothing() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        for refusal in [startRefusal,
                        ["code": -1, "reason": "rate_limited", "message": "Please wait a minute before trying again."],
                        ["code": -1, "reason": "bad_email", "message": "That isn't an email address. Type the email you use at work."]] {
            requests.answers[SingleSignOnRules.startPath] = refusal
            XCTAssertTrue(signIn.start(email: "priya@harbor.example"))
            XCTAssertEqual(log.outcomes.last, .message(refusal["message"] as! String), "The refusal's sentence, as sent")
            XCTAssertFalse(signIn.holdsVerifier)
            XCTAssertFalse(signIn.isWaiting)
        }
        requests.answers[SingleSignOnRules.startPath] = nil
        requests.silent.insert(SingleSignOnRules.startPath)
        XCTAssertTrue(signIn.start(email: "priya@harbor.example"))
        XCTAssertEqual(log.outcomes.last, .message(SingleSignOnRules.failedSentence), "No answer: the app's own sentence")
        XCTAssertTrue(sheet.opened.isEmpty)
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath }, "A landing after a refusal is ignored")
    }

    func test_aLateStartAnswerAfterGoingBackOpensNoSheet() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        XCTAssertTrue(signIn.start(email: "priya@harbor.example"))
        signIn.cancel()
        requests.answerHeld(SingleSignOnRules.startPath, startSuccess)
        XCTAssertTrue(sheet.opened.isEmpty, "Nobody waits on that sign in any more")
        XCTAssertTrue(log.outcomes.isEmpty)
        XCTAssertFalse(signIn.holdsVerifier)
    }

    // MARK: The sheet and its landings

    func test_theSheetIsNeverEphemeralAndComesBackOnTheAppsScheme() {
        let session = SingleSignOnSheet.makeSession(URL(string: "https://sso.example/sso/start/made-up-team")!,
                                                    callbackScheme: SingleSignOnRules.callbackScheme) { _, _ in }
        XCTAssertFalse(session.prefersEphemeralWebBrowserSession, "The emailed link and a NewsBlur sign in in the browser need its cookies")
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, _) = makeSignIn(requests, sheet)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        signIn.start(email: "priya@harbor.example")
        XCTAssertEqual(sheet.opened.map { $0.url.absoluteString }, [startSuccess["url"] as! String], "The answer's address, as sent")
        XCTAssertEqual(sheet.opened.map { $0.scheme }, ["newsblur-auth"])
        requests.answers[SingleSignOnRules.startPath] = ["code": 1, "url": "javascript:alert(1)"]
        signIn.cancel()
        signIn.start(email: "priya@harbor.example")
        XCTAssertEqual(sheet.opened.count, 1, "Only a web address opens")
    }

    func test_aHandoffFinishesWithTheVerifierOnceEvenWhenItLandsTwice() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        signIn.start(email: "priya@harbor.example")
        // SingleSignOnTests.swift: an emailed link finished in the system browser, so the app's URL handler hears the
        // landing first; the sheet then closes, and the same landing from the sheet changes nothing.
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        sheet.land(handoffLanding)
        XCTAssertEqual(sheet.closes, 1)
        XCTAssertEqual(requests.sent.filter { $0.path == SingleSignOnRules.completePath }.map { $0.parameters["handoff"] }, ["made-up-handoff"],
                       "The handoff is posted once")
        requests.answerHeld(SingleSignOnRules.completePath, ["code": 1, "username": "priya", "created": true])
        XCTAssertEqual(log.outcomes, [.signedIn(created: true)])
    }

    func test_reasonsEndTheSignInAndOnlyExpiredSaysSo() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        for reason in ["refused", "cancelled", "expired", "something_newer"] {
            signIn.start(email: "priya@harbor.example")
            sheet.land(URL(string: "newsblur-auth://sso?reason=\(reason)")!)
            XCTAssertFalse(signIn.holdsVerifier, reason)
            XCTAssertFalse(signIn.isWaiting, reason)
        }
        XCTAssertEqual(log.outcomes, [.nothing, .nothing, .message("This sign in expired. Try again."), .nothing],
                       "A page in the sheet already said why; only expired gets the app's sentence")
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath })
    }

    func test_aClosedSheetShowsNothingAndALaterLandingIsIgnored() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        signIn.start(email: "priya@harbor.example")
        sheet.land(nil)
        XCTAssertEqual(log.outcomes, [.nothing])
        XCTAssertFalse(signIn.holdsVerifier)
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath }, "Closed by the person: nothing finishes it")
    }

    func test_landingsTheAppDidNotStartOrNoLongerWaitsOnAreIgnored() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let (signIn, log) = makeSignIn(requests, sheet)
        XCTAssertFalse(SingleSignOnLandings.open(landing: URL(string: "newsblur-auth://complete?handoff=made-up-handoff")!))
        XCTAssertFalse(SingleSignOnLandings.open(landing: URL(string: "newsblur-auth://team-slack?handoff=made-up-handoff")!))
        XCTAssertFalse(SingleSignOnLandings.open(landing: URL(string: "https://localhost/sso?handoff=made-up-handoff")!))
        XCTAssertNil(SingleSignOnRules.landing(URL(string: "newsblur-auth://sso?handoff=one&reason=refused")))

        // SingleSignOnTests.swift: while start is still on its way, no sheet is open, so no landing can be this one's.
        signIn.start(email: "priya@harbor.example")
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        XCTAssertTrue(signIn.holdsVerifier)
        requests.answerHeld(SingleSignOnRules.startPath, startSuccess)

        // The person went back and pressed Continue again: the first sheet's landing belongs to nobody now.
        signIn.cancel()
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        signIn.start(email: "priya@harbor.example")
        sheet.land(handoffLanding, sheet: 0)
        sheet.land(URL(string: "newsblur-auth://complete?ticket=made-up-ticket")!, sheet: 1)
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath })
        XCTAssertEqual(log.outcomes, [.message(SingleSignOnRules.failedSentence)], "A sheet that came back anywhere else finishes nothing")
    }

    func test_aSignInEndsAfterTenMinutes() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let clock = TestClock()
        let (signIn, log) = makeSignIn(requests, sheet, clock: clock)
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        signIn.start(email: "priya@harbor.example")
        clock.now += 10 * 60 + 1
        sheet.land(handoffLanding)
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath }, "Its verifier is no longer held")
        XCTAssertEqual(log.outcomes, [.message("This sign in expired. Try again.")])

        signIn.start(email: "priya@harbor.example")
        signIn.expire()
        XCTAssertEqual(sheet.closes, 2, "The ten minutes close a sheet still open")
        XCTAssertFalse(signIn.holdsVerifier)
        XCTAssertTrue(SingleSignOnLandings.open(landing: handoffLanding))
        XCTAssertFalse(requests.sent.contains { $0.path == SingleSignOnRules.completePath })
    }

    // MARK: complete

    func test_completeAnswersAsSentAndAClosedAccountKeepsItsKey() {
        XCTAssertEqual(SingleSignOnRules.completeOutcome(["code": 1, "username": "priya"]), .signedIn(created: false),
                       "An answer without created is no new account")
        for (reason, message) in [("expired", "This sign in expired or was already used. Try signing in again."),
                                  ("bad_verifier", "This sign in couldn't be finished in this app. Try signing in again."),
                                  ("not_allowed", "Single sign-on can't sign you in to this account now. Ask your team's owner."),
                                  ("account_closed", "This account was made by Harbor Dispatch's single sign-on and closed when you left the team. Your sites and folders are kept.")] {
            XCTAssertEqual(SingleSignOnRules.completeOutcome(["code": -1, "reason": reason, "message": message]), .message(message), reason)
        }
        let closed = "This account was made by Harbor Dispatch's single sign-on and closed when you left the team. Your sites and folders are kept."
        XCTAssertEqual(SingleSignOnRules.completeOutcome(["code": -1, "reason": "account_closed", "message": closed,
                                                          "closed_sites_key": "made-up-closed-sites-key"]),
                       .closed(message: closed, sitesKey: "made-up-closed-sites-key"))
        XCTAssertEqual(SingleSignOnRules.completeOutcome(nil), .message(SingleSignOnRules.failedSentence))
    }

    // MARK: The login screen

    func test_signedInFinishesAsAppleAndGoogleDo() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        var finished: [(String, Bool)] = []
        let model = OnboardingAccountModel(authenticationFinished: { finished.append(($0, $1)) },
                                           singleSignOn: SingleSignOnSignIn(requests: requests, browser: sheet))
        model.openSingleSignOn()
        model.workEmail = "  "
        model.continueSingleSignOn()
        XCTAssertTrue(requests.sent.isEmpty, "Continue with an empty field does nothing")
        XCTAssertFalse(model.busy)

        requests.answers[SingleSignOnRules.startPath] = startSuccess
        requests.answers[SingleSignOnRules.completePath] = ["code": 1, "username": "priya", "created": true]
        model.workEmail = "priya@harbor.example"
        model.continueSingleSignOn()
        XCTAssertTrue(model.busy, "Busy while the sheet is open")
        sheet.land(handoffLanding)
        XCTAssertEqual(finished.map { $0.0 }, ["sso"])
        XCTAssertEqual(finished.map { $0.1 }, [true], "created is passed on as Apple's and Google's is")
        XCTAssertEqual(model.lastUsed, "sso")
        XCTAssertFalse(model.busy)
        XCTAssertFalse(model.singleSignOn)
        XCTAssertNil(model.message)
    }

    func test_expiredKeepsTheEmailAndRefusedCancelledOrClosedSayNothing() {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        var finished = 0
        let model = OnboardingAccountModel(authenticationFinished: { _, _ in finished += 1 },
                                           singleSignOn: SingleSignOnSignIn(requests: requests, browser: sheet))
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        model.openSingleSignOn()
        model.workEmail = "priya@harbor.example"
        for landing in [URL(string: "newsblur-auth://sso?reason=refused"), URL(string: "newsblur-auth://sso?reason=cancelled"), nil] {
            model.continueSingleSignOn()
            sheet.land(landing)
            XCTAssertNil(model.message, landing?.absoluteString ?? "closed")
            XCTAssertFalse(model.busy)
        }
        model.continueSingleSignOn()
        sheet.land(URL(string: "newsblur-auth://sso?reason=expired"))
        XCTAssertEqual(model.message, "This sign in expired. Try again.")
        XCTAssertEqual(model.workEmail, "priya@harbor.example", "The email stays in its field")
        XCTAssertTrue(model.singleSignOn)

        requests.answers[SingleSignOnRules.startPath] = startRefusal
        model.continueSingleSignOn()
        XCTAssertEqual(model.message, startRefusal["message"] as? String)
        XCTAssertEqual(model.workEmail, "priya@harbor.example", "no_team keeps what was typed")
        XCTAssertEqual(finished, 0)
    }

    func test_aClosedAccountsKeyIsSentOnceAloneAndThenForgotten() throws {
        let requests = RecordedSignInRequests()
        let sheet = RecordedSheet()
        let model = OnboardingAccountModel(authenticationFinished: { _, _ in XCTFail("A closed account stays signed out") },
                                           singleSignOn: SingleSignOnSignIn(requests: requests, browser: sheet))
        let closed = "This account was made by Harbor Dispatch's single sign-on and closed when you left the team. Your sites and folders are kept."
        requests.answers[SingleSignOnRules.startPath] = startSuccess
        requests.answers[SingleSignOnRules.completePath] = ["code": -1, "reason": "account_closed", "message": closed,
                                                            "closed_sites_key": "made-up-closed-sites-key"]
        requests.answers[SingleSignOnRules.closedSitesPath] = ["code": 1, "reason": "sites_sent",
                                                               "message": "We sent your sites to the personal email you added."]
        model.openSingleSignOn()
        model.workEmail = "priya@harbor.example"
        model.continueSingleSignOn()
        sheet.land(handoffLanding)
        XCTAssertEqual(model.closedAccount?.message, closed, "The closed sentence as sent")
        XCTAssertNil(model.message)

        model.emailMySites()
        model.emailMySites()
        let asked = requests.sent.filter { $0.path == SingleSignOnRules.closedSitesPath }
        XCTAssertEqual(asked.map { $0.parameters }, [["key": "made-up-closed-sites-key"]], "The key alone, once")
        let shown = try XCTUnwrap(model.closedAccount)
        XCTAssertNil(shown.sitesKey, "Used once and kept nowhere")
        XCTAssertEqual(shown.answer, "We sent your sites to the personal email you added.")
    }
}

/// The sign in's requests, recorded: an answer set for a path is given at once, a path in silent is answered with
/// nothing, and any other is held until the test answers it. OnboardingTests.swift uses it too.
@MainActor final class RecordedSignInRequests: SingleSignOnRequesting {
    var sent: [(path: String, parameters: [String: String])] = []
    var answers: [String: [String: Any]] = [:]
    var silent: Set<String> = []
    private var held: [(path: String, done: ([String: Any]?) -> Void)] = []

    func post(_ path: String, _ parameters: [String: String], done: @escaping ([String: Any]?) -> Void) {
        sent.append((path, parameters))
        if let answer = answers[path] { return done(answer) }
        if silent.contains(path) { return done(nil) }
        held.append((path, done))
    }

    func answerHeld(_ path: String, _ answer: [String: Any]?) {
        guard let index = held.firstIndex(where: { $0.path == path }) else { return XCTFail("Nothing held for \(path)") }
        held.remove(at: index).done(answer)
    }
}

/// The browser sheet, recorded: what it opened, and the test lands it.
@MainActor final class RecordedSheet: SingleSignOnBrowsing {
    var opened: [(url: URL, scheme: String)] = []
    var closes = 0
    private var completions: [(URL?, Error?) -> Void] = []

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        opened.append((url, callbackScheme))
        completions.append(completion)
        return true
    }

    func close() {
        closes += 1
    }

    /// The newest sheet, or the one named, comes back to the address, or closes when it is nil.
    func land(_ url: URL?, sheet index: Int? = nil) {
        guard let completion = index.map({ completions[$0] }) ?? completions.last else { return XCTFail("No sheet was opened") }
        completion(url, url == nil ? NSError(domain: "com.apple.AuthenticationServices.WebAuthenticationSession", code: 1) : nil)
    }
}

@MainActor private final class OutcomeLog {
    var outcomes: [SingleSignOnOutcome] = []
}

private final class TestClock {
    var now = Date(timeIntervalSince1970: 1_800_000_000)
}
