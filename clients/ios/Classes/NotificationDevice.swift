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
    /// The server the app talks to, so a token registered with one is not taken as registered with another.
    var server: String? { get }
    var isMacCatalystApp: Bool { get }
    /// An iPhone and iPad app running on a Mac with Apple silicon.
    var isiOSAppOnMac: Bool { get }
    var name: String { get }
    var appVersion: String { get }
    /// Hears the notification permission as getNotificationSettings has it.
    func readPermission(_ done: @escaping (UNAuthorizationStatus) -> Void)
    /// Shows the permission prompt when it was never answered; done hears whether asking went without an error.
    func askPermission(_ done: @escaping (Bool) -> Void)
    /// Asks the system for this install's APNs token, which comes to the app delegate.
    func registerForToken()
}

/// Where NotificationDevice.swift keeps what belongs to this install alone, so NewsBlurTests can give it a store of its
/// own.
@MainActor protocol NotificationDeviceStore: AnyObject {
    func value(forKey key: String) -> Any?
    func set(_ value: Any?, forKey key: String)
}

/// NotificationDevice.swift reports this install to the server as a device notifications can reach
/// (POST /notifications/device, apps/notifications/views.py), registers its APNs token in the signed in account's list
/// that story pushes go to (POST /notifications/apns_token/), and forgets the device on sign out
/// (POST /notifications/device/forget). NewsBlurAppDelegate.m only says when: the feed list says who is signed in, the
/// app comes to the foreground, the permission prompt is answered, the APNs token arrives, and sign out starts.
/// A report that would send what the server already took is not sent again within a day; a 404 from an older server
/// is taken as nothing to do, and nothing about a report ever shows.
@MainActor @objc final class NotificationDevice: NSObject {
    static let reportPath = "/notifications/device"
    static let forgetPath = "/notifications/device/forget"
    static let tokenPath = "/notifications/apns_token/"
    /// How long a report the server took stands for the same values.
    static let reportsAgainAfter: TimeInterval = 24 * 60 * 60
    /// How long sign out waits for the forget, and for a request still out before it, before it goes on without them.
    nonisolated static let forgetDeadline: TimeInterval = 5

    static let deviceIdKey = "notification_device_id"
    static let tokenKey = "notification_device_token"
    static let reportedKey = "notification_device_reported"
    static let reportedDateKey = "notification_device_reported_date"
    static let registeredKey = "notification_device_registered"

    @objc static let shared = NotificationDevice(requests: AppNotificationDeviceRequests(),
                                                 system: AppNotificationDeviceSystem(),
                                                 store: InstallOnlyStore.app())

    private let requests: NotificationDeviceRequesting
    private let system: NotificationDeviceSystem
    private let store: NotificationDeviceStore
    private let now: () -> Date
    private let forgetDeadline: TimeInterval
    /// A report is out; another asked for meanwhile goes once it answers, with what is true then.
    private var reporting = false
    private var reportAgain = false
    /// The token registration that is out: one at a time, so none of an older token answers after a newer one, or
    /// after a forget.
    private var registeringRecord: [String: String]?
    /// A token arrived while a registration was out: the token kept then, the newest, goes once that one answers.
    private var registerAgain = false
    /// The system was asked for the token in this launch, so a token Apple changed is learned once per launch.
    private var askedForTokenThisLaunch = false
    /// From the start of sign out until the next feed list says who is signed in: a report now would give the
    /// signed out account this device back.
    private var signingOut = false
    /// The sign out waiting on its forget, and which sign out it is, so a late answer or deadline of an earlier one
    /// never signs out a later one.
    private var signOutWaiting: ((String) -> Void)?
    private var signOutGeneration = 0
    /// The sign out whose forget waits for a request still out, so the server never takes the forget first and that
    /// request after it.
    private var forgetWaiting: Int?

    init(requests: NotificationDeviceRequesting, system: NotificationDeviceSystem, store: NotificationDeviceStore,
         now: @escaping () -> Date = Date.init, forgetDeadline: TimeInterval = NotificationDevice.forgetDeadline) {
        self.requests = requests
        self.system = system
        self.store = store
        self.now = now
        self.forgetDeadline = forgetDeadline
    }

    /// This install's id, made once and kept for as long as the app is installed on this device.
    var deviceId: String {
        if let id = store.value(forKey: Self.deviceIdKey) as? String, !id.isEmpty { return id }
        let id = UUID().uuidString
        store.set(id, forKey: Self.deviceIdKey)
        return id
    }

    /// The token the system handed this install, in this launch or an earlier one, or "" before it ever did.
    private var token: String {
        store.value(forKey: Self.tokenKey) as? String ?? ""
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

    /// The feed list said who is signed in: reports start again after a sign out, the token goes in this account's
    /// list if it isn't there yet, and the report goes.
    @objc func signedIn() {
        signingOut = false
        registerToken()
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
        askPermission(answered: {})
    }

    /// The same, and answered hears when the system has answered, for a screen that shows the permission
    /// (TeamNotifyYours.swift, this device's line in "Your checkup").
    func askPermission(answered: @escaping () -> Void) {
        system.askPermission { [weak self] asked in
            guard let self else { return }
            if asked {
                self.askedForTokenThisLaunch = true
                self.system.registerForToken()
            }
            self.report()
            answered()
        }
    }

    /// The system handed this install its APNs token: it goes in the account's list unless it is there already, and a
    /// new one is kept and reported.
    @objc func tokenArrived(_ token: Data) {
        let push = Self.hex(token)
        let changed = push != self.token
        if changed { store.set(push, forKey: Self.tokenKey) }
        registerToken()
        if changed { report() }
    }

    /// The sign out request's path and query: the app's own `api=1`, and this install's id, so the server forgets the
    /// device as it signs the account out (GET /reader/logout, apps/reader/views.py), forget sent before it or not.
    static func signOutRequest(deviceId: String) -> String {
        var request = URLComponents()
        request.path = "/reader/logout"
        request.queryItems = [URLQueryItem(name: "api", value: "1"), URLQueryItem(name: "device_id", value: deviceId)]
        return request.string ?? "/reader/logout?api=1"
    }

    /// Sign out: forgets this device while the login still holds, then signs out once the server answered, or after
    /// forgetDeadline whatever happened to it. A report or token registration still out goes first, so the server
    /// never takes the forget before it; if it has not answered by the deadline, sign out goes on without the forget.
    /// Either way the sign out request signOut hears names this device (signOutRequest), so the server forgets it with
    /// the sign out. What the server took is forgotten here too, so the next sign in reports again and registers the
    /// token again, and nothing is reported or registered until then.
    @objc(forgetThenSignOut:) func forget(thenSignOut signOut: @escaping (String) -> Void) {
        signingOut = true
        reportAgain = false
        registerAgain = false
        store.set(nil, forKey: Self.reportedKey)
        store.set(nil, forKey: Self.reportedDateKey)
        store.set(nil, forKey: Self.registeredKey)
        signOutGeneration += 1
        let generation = signOutGeneration
        signOutWaiting = signOut
        forgetWaiting = generation
        sendForgetOnceNothingIsOut()
        DispatchQueue.main.asyncAfter(deadline: .now() + forgetDeadline) { [weak self] in
            MainActor.assumeIsolated { self?.finishSignOut(generation) }
        }
    }

    /// Sends the waiting forget once no report or token registration is out.
    private func sendForgetOnceNothingIsOut() {
        guard let generation = forgetWaiting, !reporting, registeringRecord == nil else { return }
        forgetWaiting = nil
        requests.post(Self.forgetPath, ["device_id": deviceId]) { [weak self] _ in
            self?.finishSignOut(generation)
        }
    }

    /// The forget answered or its time ran out, whichever came first: sign out goes on, once, and a forget still
    /// waiting is not sent after the login is gone.
    private func finishSignOut(_ generation: Int) {
        guard generation == signOutGeneration, let signOut = signOutWaiting else { return }
        signOutWaiting = nil
        forgetWaiting = nil
        signOut(Self.signOutRequest(deviceId: deviceId))
    }

    /// Puts this install's token in the signed in account's list on this server, which the story sender reads, unless
    /// the server already took it for that account. The server takes it out again when the device is forgotten. One
    /// registration is out at a time: a token that arrives meanwhile is kept and goes once that one answered, unless
    /// sign out started.
    private func registerToken() {
        guard !signingOut, let account = system.account, !token.isEmpty else { return }
        let record = ["token": token, "account": account, "server": system.server ?? ""]
        guard store.value(forKey: Self.registeredKey) as? [String: String] != record else { return }
        guard registeringRecord == nil else {
            if registeringRecord != record { registerAgain = true }
            return
        }
        registeringRecord = record
        // NotificationDevice.swift sends the token in upper case, as the app always registered it there.
        requests.post(Self.tokenPath, ["apns_token": token.uppercased()]) { [weak self] answer in
            guard let self else { return }
            self.registeringRecord = nil
            if answer == .answered, !self.signingOut, self.system.account == account {
                self.store.set(record, forKey: Self.registeredKey)
            }
            if self.registerAgain {
                self.registerAgain = false
                self.registerToken()
            }
            self.sendForgetOnceNothingIsOut()
        }
    }

    private func send(permission status: UNAuthorizationStatus) {
        guard !signingOut, let account = system.account else { return finishReport() }
        if !askedForTokenThisLaunch, status == .authorized || status == .provisional {
            askedForTokenThisLaunch = true
            system.registerForToken()
        }
        let parameters = [
            "device_id": deviceId,
            "platform": system.isMacCatalystApp || system.isiOSAppOnMac ? "mac" : "ios",
            "permission": Self.permissionWord(status),
            "push": token,
            "name": system.name,
            "app_version": system.appVersion,
        ]
        let record = parameters.merging(["account": account, "server": system.server ?? ""]) { $1 }
        if let taken = store.value(forKey: Self.reportedKey) as? [String: String], taken == record,
           let date = store.value(forKey: Self.reportedDateKey) as? Date {
            let age = now().timeIntervalSince(date)
            if age >= 0, age < Self.reportsAgainAfter { return finishReport() }
        }
        requests.post(Self.reportPath, parameters) { [weak self] answer in
            guard let self else { return }
            if answer != .failed, !self.signingOut, self.system.account == account {
                self.store.set(record, forKey: Self.reportedKey)
                self.store.set(self.now(), forKey: Self.reportedDateKey)
            }
            self.finishReport()
        }
    }

    private func finishReport() {
        reporting = false
        if forgetWaiting != nil { return sendForgetOnceNothingIsOut() }
        guard reportAgain else { return }
        reportAgain = false
        report()
    }
}

/// NotificationDevice.swift keeps this install's id, its token and what the server took of them in a property list
/// in Application Support marked as excluded from backup. A backup of the phone leaves it out, so a phone restored from
/// that backup makes its own id and learns its own token from the system instead of taking another phone's, and the
/// file goes when the app is deleted, as an install's id should. An install whose store has no id makes a new one.
/// What this piece once kept in user defaults is removed and never read, since a backup may have brought it from
/// another phone.
@MainActor final class InstallOnlyStore: NotificationDeviceStore {
    private static let legacyKeys = [NotificationDevice.deviceIdKey, NotificationDevice.tokenKey,
                                     NotificationDevice.reportedKey, NotificationDevice.reportedDateKey]

    let url: URL
    private var values: [String: Any]

    /// The app's own store, in Application Support/NotificationDevice/device.plist.
    static func app() -> InstallOnlyStore {
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first ??
            URL(fileURLWithPath: NSTemporaryDirectory())
        return InstallOnlyStore(url: support.appendingPathComponent("NotificationDevice/device.plist"),
                                legacyDefaults: .standard)
    }

    /// legacyDefaults: the user defaults this piece once wrote to, whose keys are removed unread.
    init(url: URL, legacyDefaults: UserDefaults?) {
        self.url = url
        if let legacyDefaults { Self.legacyKeys.forEach(legacyDefaults.removeObject(forKey:)) }
        if let data = try? Data(contentsOf: url),
           let stored = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any] {
            values = stored
            return
        }
        values = [:]
        save()
    }

    func value(forKey key: String) -> Any? {
        values[key]
    }

    func set(_ value: Any?, forKey key: String) {
        values[key] = value
        save()
    }

    private func save() {
        let folder = url.deletingLastPathComponent()
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let data = try PropertyListSerialization.data(fromPropertyList: values, format: .binary, options: 0)
            try data.write(to: url, options: .atomic)
            var excluded = URLResourceValues()
            excluded.isExcludedFromBackup = true
            var folderURL = folder
            try folderURL.setResourceValues(excluded)
            var fileURL = url
            try fileURL.setResourceValues(excluded)
        } catch {
            NSLog("NotificationDevice.swift could not save its store: %@", error.localizedDescription)
        }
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

    var server: String? { NewsBlurAppDelegate.shared?.url }

    var isMacCatalystApp: Bool { ProcessInfo.processInfo.isMacCatalystApp }

    var isiOSAppOnMac: Bool { ProcessInfo.processInfo.isiOSAppOnMac }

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
