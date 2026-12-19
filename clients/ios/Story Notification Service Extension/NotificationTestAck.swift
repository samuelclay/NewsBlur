import Foundation

/// NotificationTestAck.swift answers a test push for the Story Notification Service Extension (NotificationService.m).
/// A push whose payload has type "test" is handled here before any story lookup: nothing is fetched for it, its
/// acknowledgement is posted to the push's own ack_url (POST /notifications/test_ack, apps/notifications/views.py) with
/// test_id, device_id, ack and shown=true, and the notification is handed over once the server answers or the deadline
/// passes, whichever comes first. A test push without ack_url, or without what the acknowledgement needs, posts nowhere.
/// Every other push is left to NotificationService.m.
@objc(NotificationTestAck) final class NotificationTestAck: NSObject {
    /// How long the acknowledgement may hold the notification, well inside the extension's 30 seconds.
    static let deadline: TimeInterval = 5

    /// Handles a test push and answers true, or answers false and does nothing for any other push.
    @objc(handle:session:deliver:)
    static func handle(_ userInfo: [AnyHashable: Any], session: URLSession,
                       deliver: @escaping @Sendable () -> Void) -> Bool {
        handle(userInfo, session: session, deadline: deadline, deliver: deliver)
    }

    static func handle(_ userInfo: [AnyHashable: Any], session: URLSession, deadline: TimeInterval,
                       deliver: @escaping @Sendable () -> Void) -> Bool {
        guard userInfo["type"] as? String == "test" else { return false }
        guard let request = acknowledgement(userInfo, timeout: deadline) else {
            deliver()
            return true
        }
        let once = DeliverOnce(deliver)
        let task = session.dataTask(with: request) { _, _, _ in once.run() }
        task.resume()
        DispatchQueue.global().asyncAfter(deadline: .now() + deadline) {
            task.cancel()
            once.run()
        }
        return true
    }

    /// The acknowledgement a test push asks for, or nil when it names no http or https ack_url or lacks a field.
    static func acknowledgement(_ userInfo: [AnyHashable: Any], timeout: TimeInterval) -> URLRequest? {
        guard let address = userInfo["ack_url"] as? String, let url = URL(string: address),
              let scheme = url.scheme?.lowercased(), scheme == "https" || scheme == "http",
              let host = url.host, !host.isEmpty else { return nil }
        var fields: [(String, String)] = []
        for name in ["test_id", "device_id", "ack"] {
            guard let value = text(userInfo[name]), !value.isEmpty else { return nil }
            fields.append((name, value))
        }
        fields.append(("shown", "true"))
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.httpBody = fields.map { "\(formEncoded($0.0))=\(formEncoded($0.1))" }
            .joined(separator: "&").data(using: .utf8)
        return request
    }

    /// A payload value as the push carried it: text as it is, a number as its digits.
    private static func text(_ value: Any?) -> String? {
        if let string = value as? String { return string }
        if let number = value as? NSNumber { return number.stringValue }
        return nil
    }

    /// Form encoding that keeps a value's "+", "/" and "=" as they are once the server decodes it.
    private static func formEncoded(_ value: String) -> String {
        let allowed = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
        return value.addingPercentEncoding(withAllowedCharacters: allowed) ?? value
    }
}

/// Hands the notification over once, on the main queue, whichever of the answer and the deadline comes first.
private final class DeliverOnce: @unchecked Sendable {
    private let lock = NSLock()
    private var deliver: (@Sendable () -> Void)?

    init(_ deliver: @escaping @Sendable () -> Void) {
        self.deliver = deliver
    }

    func run() {
        lock.lock()
        let deliver = self.deliver
        self.deliver = nil
        lock.unlock()
        guard let deliver else { return }
        DispatchQueue.main.async(execute: deliver)
    }
}
