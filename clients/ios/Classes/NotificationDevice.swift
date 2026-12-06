import UIKit
import UserNotifications

/// What the server made of a request NotificationDevice.swift sent.
enum NotificationDeviceAnswer: Equatable {
    /// The server answered, a refusal included: sending the same again would get the same answer.
    case answered
    /// HTTP 404 from a server without the endpoint: there is nothing to do.
    case missing
    /// No answer, or one saying the request was not taken (signed out, a server error): worth sending again later.
    case failed
}

/// How NotificationDevice.swift reaches the server, so NewsBlurTests can answer for it.
@MainActor protocol NotificationDeviceRequesting: AnyObject {
    func post(_ path: String, _ parameters: [String: String], done: @escaping (NotificationDeviceAnswer) -> Void)
}

/// What NotificationDevice.swift reads from the app and the system, so NewsBlurTests can say it.
@MainActor protocol NotificationDeviceSystem: AnyObject {
    /// The signed in account, or nil before the feed list says who it is.
    var account: String? { get }
    /// Mac Catalyst, or an iPhone and iPad app running on a Mac.
    var isMac: Bool { get }
    var name: String { get }
    var appVersion: String { get }
    /// Hears the notification permission as getNotificationSettings has it.
    func readPermission(_ done: @escaping (UNAuthorizationStatus) -> Void)
    /// Shows the permission prompt when it was never answered; done hears whether asking went without an error.
    func askPermission(_ done: @escaping (Bool) -> Void)
    /// Asks the system for this install's APNs token, which comes to the app delegate.
    func registerForToken()
}

/// NotificationDevice.swift reports this install to the server as a device notifications can reach
/// (POST /notifications/device, apps/notifications/views.py) and forgets it on sign out
/// (POST /notifications/device/forget). NewsBlurAppDelegate.m only says when: the feed list says who is signed in,
/// the app comes to the foreground, the permission prompt is answered, the APNs token arrives, and sign out starts.
/// A report that would send what the server already took is not sent again within a day; a 404 from an older server
/// is taken as nothing to do, and nothing about a report ever shows.
@MainActor @objc final class NotificationDevice: NSObject {
    static let reportPath = "/notifications/device"
    static let forgetPath = "/notifications/device/forget"
    /// How long a report the server took stands for the same values.
    static let reportsAgainAfter: TimeInterval = 24 * 60 * 60
    /// How long sign out waits for the forget before it goes on without it.
    nonisolated static let forgetDeadline: TimeInterval = 5

    static let deviceIdKey = "notification_device_id"
    static let tokenKey = "notification_device_token"
    static let reportedKey = "notification_device_reported"
    static let reportedDateKey = "notification_device_reported_date"

    @objc static let shared = NotificationDevice(requests: AppNotificationDeviceRequests(),
                                                 system: AppNotificationDeviceSystem())

    private let requests: NotificationDeviceRequesting
    private let system: NotificationDeviceSystem
    private let defaults: UserDefaults
    private let now: () -> Date
    private let forgetDeadline: TimeInterval
    /// A report is out; another asked for meanwhile goes once it answers, with what is true then.
    private var reporting = false
    private var reportAgain = false
    /// From the start of sign out until the next feed list says who is signed in: a report now would give the
    /// signed out account this device back.
    private var signingOut = false
    /// The sign out waiting on its forget, and which sign out it is, so a late answer or deadline of an earlier one
    /// never signs out a later one.
    private var signOutWaiting: (() -> Void)?
    private var signOutGeneration = 0

    init(requests: NotificationDeviceRequesting, system: NotificationDeviceSystem, defaults: UserDefaults = .standard,
         now: @escaping () -> Date = Date.init, forgetDeadline: TimeInterval = NotificationDevice.forgetDeadline) {
        self.requests = requests
        self.system = system
        self.defaults = defaults
        self.now = now
        self.forgetDeadline = forgetDeadline
    }

    /// This install's id, made once and kept for as long as the app is installed.
    var deviceId: String {
        if let id = defaults.string(forKey: Self.deviceIdKey), !id.isEmpty { return id }
        let id = UUID().uuidString
        defaults.set(id, forKey: Self.deviceIdKey)
        return id
    }

    /// The contract's word for a notification permission. An app clip's temporary permission, and any status a
    /// later system adds, read as unknown.
    static func permissionWord(_ status: UNAuthorizationStatus) -> String {
        switch status {
        case .authorized: return "allowed"
        case .provisional: return "provisional"
        case .denied: return "denied"
        case .notDetermined: return "not_asked"
        default: return "unknown"
        }
    }

    /// An APNs token as the server keeps it: each byte as two lower case hex digits.
    static func hex(_ token: Data) -> String {
        token.map { String(format: "%02x", $0) }.joined()
    }

    /// The feed list said who is signed in: reports start again after a sign out, and this one goes.
    @objc func signedIn() {
        signingOut = false
        report()
    }

    /// Reports the device unless the server took the same values within the last day.
    @objc func report() {
        guard !signingOut, system.account != nil else { return }
        guard !reporting else {
            reportAgain = true
            return
        }
        reporting = true
        system.readPermission { [weak self] status in
            self?.send(permission: status)
        }
    }

    /// Shows the permission prompt if it was never answered, asks for the APNs token, and reports what was answered.
    @objc func askPermission() {
        system.askPermission { [weak self] asked in
            guard let self else { return }
            if asked { self.system.registerForToken() }
            self.report()
        }
    }

    /// The APNs token arrived: a new one is kept and reported.
    @objc func tokenArrived(_ token: Data) {
        let push = Self.hex(token)
        guard push != defaults.string(forKey: Self.tokenKey) else { return }
        defaults.set(push, forKey: Self.tokenKey)
        report()
    }

    /// Sign out: forgets this device while the login still holds, then signs out once the server answered, or
    /// after forgetDeadline whatever happened to it. Nothing is reported again until the next sign in.
    @objc(forgetThenSignOut:) func forget(thenSignOut signOut: @escaping () -> Void) {
        signingOut = true
        reportAgain = false
        defaults.removeObject(forKey: Self.reportedKey)
        defaults.removeObject(forKey: Self.reportedDateKey)
        signOutGeneration += 1
        let generation = signOutGeneration
        signOutWaiting = signOut
        requests.post(Self.forgetPath, ["device_id": deviceId]) { [weak self] _ in
            self?.finishSignOut(generation)
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + forgetDeadline) { [weak self] in
            MainActor.assumeIsolated { self?.finishSignOut(generation) }
        }
    }

    /// The forget answered or its time ran out, whichever came first: sign out goes on, once.
    private func finishSignOut(_ generation: Int) {
        guard generation == signOutGeneration, let signOut = signOutWaiting else { return }
        signOutWaiting = nil
        signOut()
    }

    private func send(permission status: UNAuthorizationStatus) {
        guard !signingOut, let account = system.account else { return finishReport() }
        let token = defaults.string(forKey: Self.tokenKey) ?? ""
        if token.isEmpty, status == .authorized || status == .provisional {
            system.registerForToken()
        }
        let parameters = [
            "device_id": deviceId,
            "platform": system.isMac ? "mac" : "ios",
            "permission": Self.permissionWord(status),
            "push": token,
            "name": system.name,
            "app_version": system.appVersion,
        ]
        let record = parameters.merging(["account": account]) { $1 }
        if let taken = defaults.dictionary(forKey: Self.reportedKey) as? [String: String], taken == record,
           let date = defaults.object(forKey: Self.reportedDateKey) as? Date {
            let age = now().timeIntervalSince(date)
            if age >= 0, age < Self.reportsAgainAfter { return finishReport() }
        }
        requests.post(Self.reportPath, parameters) { [weak self] answer in
            guard let self else { return }
            if answer != .failed, !self.signingOut, self.system.account == account {
                self.defaults.set(record, forKey: Self.reportedKey)
                self.defaults.set(self.now(), forKey: Self.reportedDateKey)
            }
            self.finishReport()
        }
    }

    private func finishReport() {
        reporting = false
        guard reportAgain else { return }
        reportAgain = false
        report()
    }
}

/// The app's own connection, with the signed in account's session. A 404 is told apart so an older server is left
/// alone.
@MainActor final class AppNotificationDeviceRequests: NotificationDeviceRequesting {
    func post(_ path: String, _ parameters: [String: String], done: @escaping (NotificationDeviceAnswer) -> Void) {
        guard let app = NewsBlurAppDelegate.shared, let host = app.url else { return done(.failed) }
        app.post("\(host)\(path)", parameters: parameters, success: { _, _ in
            MainActor.assumeIsolated { done(.answered) }
        }, failure: { task, _ in
            let status = (task?.response as? HTTPURLResponse)?.statusCode
            MainActor.assumeIsolated { done(status == 404 ? .missing : .failed) }
        })
    }
}

/// What the app and the system say about this install.
@MainActor final class AppNotificationDeviceSystem: NotificationDeviceSystem {
    var account: String? { NewsBlurAppDelegate.shared?.activeUsername }

    var isMac: Bool { ProcessInfo.processInfo.isMacCatalystApp }

    var name: String { UIDevice.current.name }

    var appVersion: String {
        let info = Bundle.main.infoDictionary
        let version = info?["CFBundleShortVersionString"] as? String ?? ""
        let build = info?["CFBundleVersion"] as? String ?? ""
        return build.isEmpty ? version : "\(version) (\(build))"
    }

    func readPermission(_ done: @escaping (UNAuthorizationStatus) -> Void) {
        UNUserNotificationCenter.current().getNotificationSettings { settings in
            let status = settings.authorizationStatus
            DispatchQueue.main.async { done(status) }
        }
    }

    func askPermission(_ done: @escaping (Bool) -> Void) {
        UNUserNotificationCenter.current().requestAuthorization(options: [.sound, .alert, .badge]) { _, error in
            let asked = error == nil
            DispatchQueue.main.async { done(asked) }
        }
    }

    func registerForToken() {
        UIApplication.shared.registerForRemoteNotifications()
    }
}
