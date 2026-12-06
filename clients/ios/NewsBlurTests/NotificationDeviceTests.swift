import UserNotifications
import XCTest

@testable import NewsBlur

/// NotificationDeviceTests.swift checks how the app reports itself as a device notifications can reach and forgets it on
/// sign out (NotificationDevice.swift, POST /notifications/device and /notifications/device/forget in
/// apps/notifications/views.py), with the server and the system answered by the test. The ways it can go wrong: the
/// wrong platform from a Mac; a permission word the server refuses; a device id that changes or that the server
/// refuses; no report after the permission prompt; a report on every return to the foreground with nothing changed;
/// a new token not reported, or reported in a case or form the server keeps apart; a report at launch that drops the
/// token the server holds; an older server's 404 asked again on every foreground, or a failed report never sent again;
/// a forget sent once the login is gone, or never; a report during sign out that gives the device back to the account
/// signing out; a sign out held up by a forget that hangs.
@MainActor final class Test_NotificationDevice: XCTestCase {
    private var defaults: UserDefaults!
    private var suiteName = ""
    private var clock = Date(timeIntervalSince1970: 1_796_500_000)
    private var requests: DeviceRequests!
    private var system: DeviceSystem!

    override func setUp() {
        super.setUp()
        suiteName = "NotificationDeviceTests-\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suiteName)
        requests = DeviceRequests()
        system = DeviceSystem()
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suiteName)
        super.tearDown()
    }

    private func makeDevice(forgetDeadline: TimeInterval = 5) -> NotificationDevice {
        NotificationDevice(requests: requests, system: system, defaults: defaults, now: { [unowned self] in self.clock },
                           forgetDeadline: forgetDeadline)
    }

    private var reports: [[String: String]] {
        requests.sent.filter { $0.path == NotificationDevice.reportPath }.map(\.parameters)
    }

    /// Rule: a Mac reports platform "mac" and an iPhone or iPad "ios", with a device id the server takes, made once and
    /// kept by every later launch.
    func test_aReportSaysMacFromAMacAndIOSOtherwise_withTheSameDeviceIdEveryLaunch() throws {
        for isMac in [false, true] {
            system.isMac = isMac
            makeDevice().signedIn()
            let report = try XCTUnwrap(reports.last)
            XCTAssertEqual(report["platform"], isMac ? "mac" : "ios")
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
        XCTAssertEqual(system.tokenRequests, 1, "An allowed device without a token asks for one")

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
        let retried = NotificationDevice(requests: failing, system: system, defaults: UserDefaults(suiteName: "\(suiteName)-failed")!,
                                         now: { [unowned self] in self.clock })
        defer { UserDefaults().removePersistentDomain(forName: "\(suiteName)-failed") }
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
        device.forget { signedOut += 1 }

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
        failed.forget { signedOutAfterFailure += 1 }
        requests.sent.last?.done(.failed)
        XCTAssertEqual(signedOutAfterFailure, 1)

        let hung = makeDevice(forgetDeadline: 0.2)
        let signedOut = expectation(description: "signed out although the forget never answered")
        hung.forget { signedOut.fulfill() }
        wait(for: [signedOut], timeout: SimulatorTestTiming.realWorkTimeout)
    }
}

@MainActor private final class DeviceRequests: NotificationDeviceRequesting {
    struct Sent {
        let path: String
        let parameters: [String: String]
        let done: (NotificationDeviceAnswer) -> Void
    }

    var sent: [Sent] = []

    func post(_ path: String, _ parameters: [String: String], done: @escaping (NotificationDeviceAnswer) -> Void) {
        sent.append(Sent(path: path, parameters: parameters, done: done))
    }
}

@MainActor private final class DeviceSystem: NotificationDeviceSystem {
    var account: String? = "priya"
    var isMac = false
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
