import UserNotifications
import XCTest

@testable import NewsBlur

/// NotificationDeviceTests.swift checks how the app reports itself as a device notifications can reach, registers its
/// token for story pushes and forgets the device on sign out (NotificationDevice.swift, POST /notifications/device,
/// /notifications/apns_token/ and /notifications/device/forget in apps/notifications/views.py), with the server and the
/// system answered by the test and the install's store in a folder of the test's own. The ways it can go wrong: the
/// wrong platform from a Mac or from an iPad app on a Mac; a permission word the server refuses; a device id that
/// changes or that the server refuses; an id or token a backup carries to another phone; no report after the
/// permission prompt; a report on every return to the foreground with nothing changed; a new token not reported, or
/// reported in a case or form the server keeps apart; a token Apple changed never learned because one is remembered; a
/// report at launch that drops the token the server holds; an older server's 404 asked again on every foreground, or a
/// failed report never sent again; a forget sent once the login is gone, or never; a forget the server takes before a
/// report still on its way; a report during sign out that gives the device back to the account signing out; a sign
/// out held up by a forget that hangs; the token left out of the account's list after signing out and in again.
@MainActor final class Test_NotificationDevice: XCTestCase {
    private var folder: URL!
    private var clock = Date(timeIntervalSince1970: 1_796_500_000)
    private var requests: DeviceRequests!
    private var system: DeviceSystem!

    override func setUp() {
        super.setUp()
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("NotificationDeviceTests-\(UUID().uuidString)")
        requests = DeviceRequests()
        system = DeviceSystem()
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
        super.tearDown()
    }

    /// A store at this install's file, read afresh as a new launch reads it.
    private func installStore(_ name: String = "device.plist", legacy: UserDefaults? = nil) -> InstallOnlyStore {
        InstallOnlyStore(url: folder.appendingPathComponent(name), legacyDefaults: legacy)
    }

    /// The app as one launch of this install has it.
    private func makeDevice(forgetDeadline: TimeInterval = 5, store: InstallOnlyStore? = nil) -> NotificationDevice {
        NotificationDevice(requests: requests, system: system, store: store ?? installStore(),
                           now: { [unowned self] in self.clock }, forgetDeadline: forgetDeadline)
    }

    private var reports: [[String: String]] {
        requests.sent.filter { $0.path == NotificationDevice.reportPath }.map(\.parameters)
    }

    private var tokenRegistrations: [[String: String]] {
        requests.sent.filter { $0.path == NotificationDevice.tokenPath }.map(\.parameters)
    }

    /// The server answers every request still out, and any each answer leads to.
    private func answerAll() {
        while let open = requests.sent.first(where: { !$0.answered }) { open.done(.answered) }
    }

    /// Rule: Mac Catalyst and an iPhone and iPad app running on a Mac report platform "mac", an iPhone or iPad "ios",
    /// with a device id the server takes, made once and kept by every later launch.
    func test_aReportSaysMacFromAMacAndIOSOtherwise_withTheSameDeviceIdEveryLaunch() throws {
        for (catalyst, iOSAppOnMac, platform) in [(false, false, "ios"), (true, false, "mac"), (false, true, "mac")] {
            system.isMacCatalystApp = catalyst
            system.isiOSAppOnMac = iOSAppOnMac
            makeDevice().signedIn()
            let report = try XCTUnwrap(reports.last)
            XCTAssertEqual(report["platform"], platform, "Catalyst \(catalyst), an iOS app on a Mac \(iOSAppOnMac)")
            let id = try XCTUnwrap(report["device_id"])
            XCTAssertNotNil(id.range(of: "^[A-Za-z0-9._:-]{1,64}$", options: .regularExpression), id)
        }
        XCTAssertEqual(Set(reports.compactMap { $0["device_id"] }).count, 1, "One install keeps one device id")
    }

    /// Rule: the permission is sent in the server's own words, which it checks before storing anything.
    func test_eachPermissionIsReportedInAWordTheServerTakes() throws {
        let words: [(UNAuthorizationStatus, String)] = [(.notDetermined, "not_asked"), (.denied, "denied"),
                                                         (.authorized, "allowed"), (.provisional, "provisional")]
        for (status, word) in words {
            system.status = status
            makeDevice().signedIn()
            XCTAssertEqual(try XCTUnwrap(reports.last)["permission"], word)
        }
        XCTAssertTrue(reports.allSatisfy { ["allowed", "provisional", "denied", "not_asked", "unknown"].contains($0["permission"] ?? "") })
    }

    /// Rule: what the server took is not sent again within a day when nothing in it changed, however often the app
    /// comes back to the foreground; a day later, or once anything in it changed, it goes again. Nothing goes before
    /// the feed list says who is signed in.
    func test_aReportIsNotRepeatedWithinADayWhenNothingChanged() {
        system.account = nil
        let device = makeDevice()
        device.report()
        XCTAssertTrue(requests.sent.isEmpty, "No report before anyone is signed in")

        system.account = "priya"
        device.signedIn()
        requests.sent.last?.done(.answered)
        for hours in [0.0, 1, 23] {
            clock = Date(timeIntervalSince1970: 1_796_500_000 + hours * 3600)
            device.report()
        }
        XCTAssertEqual(reports.count, 1, "Returning to the foreground with nothing changed sends nothing")

        clock = Date(timeIntervalSince1970: 1_796_500_000 + 25 * 3600)
        device.report()
        XCTAssertEqual(reports.count, 2, "A day later the same report goes again")
        requests.sent.last?.done(.answered)

        system.appVersion = "17.4 (362)"
        device.report()
        XCTAssertEqual(reports.count, 3, "A new version is reported at once")
        XCTAssertEqual(reports.last?["app_version"], "17.4 (362)")
    }

    /// Rule: the answer to the permission prompt is reported right away, and asking for the token follows a yes.
    func test_thePermissionPromptsAnswerIsReported() {
        let device = makeDevice()
        device.signedIn()
        requests.sent.last?.done(.answered)
        XCTAssertEqual(reports.last?["permission"], "not_asked")

        device.askPermission()
        XCTAssertEqual(system.prompts, 1)
        XCTAssertEqual(reports.count, 2)
        XCTAssertEqual(reports.last?["permission"], "allowed")
        XCTAssertGreaterThan(system.tokenRequests, 0, "A yes asks the system for the token")
    }

    /// Rule: a new APNs token is reported at once as lower case hex, the same token again is not, and a later launch
    /// reports the token it kept rather than none, which would drop it on the server.
    func test_aNewTokenIsReportedInLowerCaseHexAndKeptForLaterLaunches() {
        system.status = .authorized
        let device = makeDevice()
        device.signedIn()
        requests.sent.last?.done(.answered)
        XCTAssertEqual(reports.last?["push"], "", "Before the token comes, the report says there is none")
        XCTAssertEqual(system.tokenRequests, 1, "An allowed device asks the system for its token")

        device.tokenArrived(Data([0xAB, 0x01, 0xFF, 0x7C]))
        XCTAssertEqual(reports.count, 2)
        XCTAssertEqual(reports.last?["push"], "ab01ff7c")
        requests.sent.last?.done(.answered)
        device.tokenArrived(Data([0xAB, 0x01, 0xFF, 0x7C]))
        XCTAssertEqual(reports.count, 2, "The same token is not reported again")

        clock = Date(timeIntervalSince1970: 1_796_500_000 + 25 * 3600)
        makeDevice().signedIn()
        XCTAssertEqual(reports.last?["push"], "ab01ff7c", "A later launch reports the token it kept")
    }

    /// Rule: an older server's 404 is nothing to do, so it is not asked again on the next foreground; a report that
    /// failed is sent again on the next one.
    func test_anOlderServerIsNotAskedAgain_butAFailedReportIsSentAgain() {
        let device = makeDevice()
        device.signedIn()
        requests.sent.last?.done(.missing)
        device.report()
        XCTAssertEqual(reports.count, 1, "A 404 is not asked again on every foreground")

        let failing = DeviceRequests()
        let retried = NotificationDevice(requests: failing, system: system, store: installStore("failed.plist"),
                                         now: { [unowned self] in self.clock })
        retried.signedIn()
        failing.sent.last?.done(.failed)
        retried.report()
        XCTAssertEqual(failing.sent.count, 2, "A report that failed goes again on the next foreground")
    }

    /// Rule: sign out forgets this device while the login still holds, and signs out only once the forget answered;
    /// nothing is reported meanwhile, and the next sign in reports again although nothing else changed.
    func test_signOutForgetsTheDeviceBeforeTheLoginGoes_andTheNextSignInReportsAgain() throws {
        let device = makeDevice()
        device.signedIn()
        requests.sent.last?.done(.answered)
        let deviceId = try XCTUnwrap(reports.last?["device_id"])
        var signedOut = 0
        device.forget { _ in signedOut += 1 }

        let forget = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(forget.path, NotificationDevice.forgetPath)
        XCTAssertEqual(forget.parameters, ["device_id": deviceId])
        XCTAssertEqual(signedOut, 0, "The login stays until the forget answered")
        device.report()
        XCTAssertEqual(requests.sent.count, 2, "No report while signing out, which would give the device back")

        forget.done(.answered)
        XCTAssertEqual(signedOut, 1)
        device.signedIn()
        XCTAssertEqual(reports.count, 2, "The next sign in reports again")
    }

    /// Rule: a forget that fails, or never answers, still lets sign out go on: at once, or by the deadline.
    func test_aForgetThatFailsOrHangsStillSignsOut() {
        let failed = makeDevice()
        var signedOutAfterFailure = 0
        failed.forget { _ in signedOutAfterFailure += 1 }
        requests.sent.last?.done(.failed)
        XCTAssertEqual(signedOutAfterFailure, 1)

        let hung = makeDevice(forgetDeadline: 0.2)
        let signedOut = expectation(description: "signed out although the forget never answered")
        hung.forget { _ in signedOut.fulfill() }
        wait(for: [signedOut], timeout: SimulatorTestTiming.realWorkTimeout)
    }

    /// Rule: a forget never goes while a report is out, so the server cannot take it before that report; it goes once
    /// the report answered. When the report hangs past the sign out's bound, sign out goes on, and no forget follows
    /// once the login is gone. Either way the sign out request names this device, so the server forgets it with the
    /// sign out.
    func test_theForgetWaitsForAReportStillOut_andSignOutGoesOnWhenItHangs() throws {
        let device = makeDevice()
        device.signedIn()
        let report = try XCTUnwrap(requests.sent.last)
        let deviceId = try XCTUnwrap(report.parameters["device_id"])
        var signOutRequests: [String] = []
        device.forget { signOutRequests.append($0) }
        XCTAssertFalse(requests.sent.contains { $0.path == NotificationDevice.forgetPath }, "The forget waits for the report")
        report.done(.answered)
        let forget = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(forget.path, NotificationDevice.forgetPath, "and goes once it answered")
        XCTAssertEqual(signOutRequests, [])
        forget.done(.answered)
        XCTAssertEqual(signOutRequests, ["/reader/logout?api=1&device_id=\(deviceId)"])

        let hangingRequests = DeviceRequests()
        let hanging = NotificationDevice(requests: hangingRequests, system: system, store: installStore("hanging.plist"),
                                         now: { [unowned self] in self.clock }, forgetDeadline: 0.2)
        hanging.signedIn()
        let hangingId = try XCTUnwrap(hangingRequests.sent.first?.parameters["device_id"])
        let signedOutAnyway = expectation(description: "signed out although the report never answered")
        var hangingSignOut: String?
        hanging.forget { request in
            hangingSignOut = request
            signedOutAnyway.fulfill()
        }
        wait(for: [signedOutAnyway], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertEqual(hangingSignOut, "/reader/logout?api=1&device_id=\(hangingId)",
                       "The sign out request itself names the device the forget never reached")
        hangingRequests.sent.first?.done(.answered)
        XCTAssertFalse(hangingRequests.sent.contains { $0.path == NotificationDevice.forgetPath },
                       "No forget once the login is gone")
    }

    /// Rule: the forget takes this install's token out of the account's list on the server, so signing in again, to
    /// the same account or another, registers it again although the system hands back the same token. A second launch
    /// as the same account does not register it again.
    func test_signingOutAndInAgainRegistersTheTokenAgain_butASecondLaunchDoesNot() {
        system.status = .authorized
        let token = Data([0xAB, 0x01, 0xFF, 0x7C])
        let device = makeDevice()
        device.signedIn()
        device.tokenArrived(token)
        answerAll()
        XCTAssertEqual(tokenRegistrations, [["apns_token": "AB01FF7C"]])

        for (account, registrations) in [("priya", 2), ("maya", 3)] {
            device.forget { _ in }
            answerAll()
            system.account = account
            device.signedIn()
            device.tokenArrived(token)
            answerAll()
            XCTAssertEqual(tokenRegistrations.count, registrations, "Signed out and in again as \(account)")
        }

        let secondLaunch = makeDevice()
        secondLaunch.signedIn()
        secondLaunch.tokenArrived(token)
        answerAll()
        XCTAssertEqual(tokenRegistrations.count, 3, "A second launch as the same account does not register it again")
    }

    /// Rule: the install's id and token live in a store a backup leaves out. Two installs started from copies of the
    /// same user defaults, as a phone and one restored from its backup are, each make an id of their own and report no
    /// token until the system hands one over; what user defaults held is removed and never read. An install keeps its
    /// own id from launch to launch.
    func test_theIdAndTokenLiveOutsideBackups_andTwoInstallsFromTheSameUserDefaultsGetTheirOwnIds() throws {
        var ids: [String] = []
        for install in ["phone", "restored"] {
            let suite = "NotificationDeviceTests-legacy-\(install)-\(UUID().uuidString)"
            let legacy = try XCTUnwrap(UserDefaults(suiteName: suite))
            defer { legacy.removePersistentDomain(forName: suite) }
            legacy.set("3F2A9C1E-OLD", forKey: NotificationDevice.deviceIdKey)
            legacy.set("deadbeef", forKey: NotificationDevice.tokenKey)

            let store = installStore("\(install).plist", legacy: legacy)
            makeDevice(store: store).signedIn()
            let id = try XCTUnwrap(reports.last?["device_id"])
            XCTAssertNotEqual(id, "3F2A9C1E-OLD", "\(install): the id user defaults held is never read")
            XCTAssertEqual(reports.last?["push"], "", "\(install): a token user defaults held may be another phone's")
            XCTAssertNil(legacy.object(forKey: NotificationDevice.deviceIdKey), install)
            XCTAssertNil(legacy.object(forKey: NotificationDevice.tokenKey), install)
            XCTAssertEqual(makeDevice(store: installStore("\(install).plist", legacy: legacy)).deviceId, id,
                           "\(install): the next launch keeps the install's own id")
            let saved = try store.url.resourceValues(forKeys: [.isExcludedFromBackupKey])
            XCTAssertEqual(saved.isExcludedFromBackup, true, "\(install): a backup leaves the store out")
            ids.append(id)
        }
        XCTAssertNotEqual(ids[0], ids[1], "Two installs from the same user defaults get different ids")

        answerAll()
        let fresh = makeDevice(store: installStore("phone.plist"))
        fresh.tokenArrived(Data([0x0C, 0xA7]))
        XCTAssertEqual(reports.last?["push"], "0ca7", "The token the system handed over is reported")
    }

    /// Rule: one token registration is out at a time. A token that arrives meanwhile goes once that one answered, the
    /// newest of those waiting; once sign out starts, none waiting goes, the forget waits for the one out, and nothing
    /// is registered after the forget.
    func test_oneTokenRegistrationIsOutAtATime_andNoneGoesAfterTheForget() throws {
        system.status = .authorized
        let device = makeDevice()
        device.signedIn()
        answerAll()
        device.tokenArrived(Data([0xAA, 0x01]))
        device.tokenArrived(Data([0xBB, 0x02]))
        XCTAssertEqual(tokenRegistrations, [["apns_token": "AA01"]], "The second token waits for the first registration")

        device.tokenArrived(Data([0xCC, 0x03]))
        let first = try XCTUnwrap(requests.sent.last { $0.path == NotificationDevice.tokenPath })
        first.done(.answered)
        XCTAssertEqual(tokenRegistrations, [["apns_token": "AA01"], ["apns_token": "CC03"]], "Then only the newest goes")

        device.tokenArrived(Data([0xDD, 0x04]))
        device.forget { _ in }
        XCTAssertFalse(requests.sent.contains { $0.path == NotificationDevice.forgetPath }, "The forget waits for it")
        answerAll()
        let forgetIndex = try XCTUnwrap(requests.sent.firstIndex { $0.path == NotificationDevice.forgetPath })
        XCTAssertEqual(tokenRegistrations.count, 2, "The token waiting at sign out is not registered")
        XCTAssertFalse(requests.sent[forgetIndex...].contains { $0.path == NotificationDevice.tokenPath },
                       "Nothing is registered after the forget")
    }

    /// Rule: while notifications are allowed, each launch asks the system for its token once, a token remembered or
    /// not, so a token Apple changed is learned; the changed token is reported at once.
    func test_eachLaunchAsksForTheTokenOnceEvenWithOneRemembered_andAChangedTokenIsReported() {
        system.status = .authorized
        let first = makeDevice()
        first.signedIn()
        first.tokenArrived(Data([0xAB, 0x01]))
        answerAll()
        XCTAssertEqual(system.tokenRequests, 1)

        let next = makeDevice()
        next.signedIn()
        answerAll()
        next.report()
        XCTAssertEqual(system.tokenRequests, 2, "The next launch asks once, with a token remembered")
        next.tokenArrived(Data([0xCD, 0x02]))
        XCTAssertEqual(reports.last?["push"], "cd02", "A changed token is reported at once")
    }
}

@MainActor private final class DeviceRequests: NotificationDeviceRequesting {
    @MainActor final class Sent {
        let path: String
        let parameters: [String: String]
        private let handler: (NotificationDeviceAnswer) -> Void
        private(set) var answered = false

        init(path: String, parameters: [String: String], handler: @escaping (NotificationDeviceAnswer) -> Void) {
            self.path = path
            self.parameters = parameters
            self.handler = handler
        }

        /// The server's answer, given once.
        func done(_ answer: NotificationDeviceAnswer) {
            guard !answered else { return }
            answered = true
            handler(answer)
        }
    }

    var sent: [Sent] = []

    func post(_ path: String, _ parameters: [String: String], done: @escaping (NotificationDeviceAnswer) -> Void) {
        sent.append(Sent(path: path, parameters: parameters, handler: done))
    }
}

@MainActor private final class DeviceSystem: NotificationDeviceSystem {
    var account: String? = "priya"
    var server: String? = "https://localhost:8586"
    var isMacCatalystApp = false
    var isiOSAppOnMac = false
    var name = "iPhone"
    var appVersion = "17.3 (361)"
    var status = UNAuthorizationStatus.notDetermined
    var prompts = 0
    var tokenRequests = 0

    func readPermission(_ done: @escaping (UNAuthorizationStatus) -> Void) {
        done(status)
    }

    /// The prompt shows only while the permission was never answered, and the reader says yes.
    func askPermission(_ done: @escaping (Bool) -> Void) {
        if status == .notDetermined {
            prompts += 1
            status = .authorized
        }
        done(true)
    }

    func registerForToken() {
        tokenRequests += 1
    }
}
