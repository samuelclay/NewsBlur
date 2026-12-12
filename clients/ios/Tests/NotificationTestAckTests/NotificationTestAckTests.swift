import Foundation
import os
import XCTest
@testable import NotificationTestAck

/// NotificationTestAckTests.swift checks how the Story Notification Service Extension answers a push
/// (NotificationTestAck.swift, called first by NotificationService.m), against a stubbed session that answers every
/// request itself, so nothing reaches a server. The ways it can go wrong: a test push treated as a story (no
/// acknowledgement, and NotificationService.m going on to fetch its icon), an acknowledgement posted for a story or a
/// summary push, a test push without ack_url posting somewhere, the notification held past its time when the post hangs
/// or never shown when the post fails, and the acknowledgement's fields changed on the way.
final class Test_NotificationTestAck: XCTestCase {
    /// A test push as apps/notifications sends it to iOS and macOS (notifications contract, section 6).
    private let testPush: [AnyHashable: Any] = [
        "aps": ["alert": ["title": "Test notification",
                          "body": "If you can read this, notifications reach this device."],
                "mutable-content": 1],
        "type": "test", "test_id": "6750a1b2c3d4e5f6a7b8c9d0", "device_id": "3F2A9C1E-ios",
        "ack": "q+/z=Ab9", "ack_url": "https://localhost:8586/notifications/test_ack",
    ]

    override func setUp() {
        super.setUp()
        AckStub.recorder.reset(.answer)
    }

    private func stubbedSession() -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [AckStub.self]
        return URLSession(configuration: configuration)
    }

    /// Rule: a test push is handled here, not as a story: it is acknowledged at its own ack_url with a form of
    /// test_id, device_id and ack as the push carried them and shown=true, nothing else is requested, and the
    /// notification is handed over once the server answered.
    func test_aTestPushIsAcknowledgedAtItsOwnAddressAndShown() {
        let shown = expectation(description: "The notification is handed over")
        XCTAssertTrue(NotificationTestAck.handle(testPush, session: stubbedSession(), deadline: 5) { shown.fulfill() },
                      "A test push must never reach the story path, which fetches the site's icon")
        wait(for: [shown], timeout: 5)

        let requests = AckStub.recorder.requests
        XCTAssertEqual(requests.map(\.url), ["https://localhost:8586/notifications/test_ack"])
        XCTAssertEqual(requests.first?.method, "POST")
        XCTAssertEqual(requests.first?.contentType, "application/x-www-form-urlencoded")
        XCTAssertEqual(form(requests.first?.body), ["test_id": "6750a1b2c3d4e5f6a7b8c9d0", "device_id": "3F2A9C1E-ios",
                                                    "ack": "q+/z=Ab9", "shown": "true"])
    }

    /// Rule: a story push and a summary push are NotificationService.m's, as before: nothing is posted for them and
    /// nothing is handed over here.
    func test_storyAndSummaryPushesAreLeftToTheStoryPath() {
        let story: [AnyHashable: Any] = [
            "aps": ["alert": ["title": "The Verge", "body": "A story"], "category": "STORY_CATEGORY", "mutable-content": 1],
            "story_hash": "42:6f1a2b", "story_feed_id": 42, "image_url": "https://example.com/story.jpg",
        ]
        let summary: [AnyHashable: Any] = [
            "aps": ["alert": ["title": "The Verge", "body": "3 new stories"], "mutable-content": 1],
            "type": "summary", "story_feed_id": 42, "story_hash": "42:6f1a2b", "count": 3,
        ]
        for (label, payload) in [("story", story), ("summary", summary)] {
            let notShown = expectation(description: "\(label) is not handed over here")
            notShown.isInverted = true
            XCTAssertFalse(NotificationTestAck.handle(payload, session: stubbedSession(), deadline: 5) { notShown.fulfill() },
                           label)
            wait(for: [notShown], timeout: 0.3)
        }
        XCTAssertTrue(AckStub.recorder.requests.isEmpty, "Nothing is acknowledged for a story or a summary")
    }

    /// Rule: a test push without an ack_url, or with one that is no web address, posts nowhere and is shown at once.
    func test_aTestPushWithoutAnAckURLPostsNowhereAndIsShown() {
        for address in [nil, "", "localhost:8586/notifications/test_ack", "file:///tmp/test_ack"] as [String?] {
            var push = testPush
            push["ack_url"] = address
            let shown = expectation(description: "shown without ack_url \(address ?? "nil")")
            XCTAssertTrue(NotificationTestAck.handle(push, session: stubbedSession(), deadline: 5) { shown.fulfill() })
            wait(for: [shown], timeout: 2)
        }
        XCTAssertTrue(AckStub.recorder.requests.isEmpty, "No fixed host stands in for a missing ack_url")
    }

    /// Rule: the notification is handed over once whatever happens to the post: at once when it fails, and by the
    /// deadline, well inside the extension's 30 seconds, when the server answers so slowly that the request itself
    /// never times out.
    func test_aFailedOrHungAcknowledgementStillShowsTheNotificationInTime() {
        AckStub.recorder.reset(.fail)
        let shownAfterFailure = expectation(description: "shown after the post failed")
        _ = NotificationTestAck.handle(testPush, session: stubbedSession(), deadline: 5) { shownAfterFailure.fulfill() }
        wait(for: [shownAfterFailure], timeout: 2)

        AckStub.recorder.reset(.trickle)
        let shownWhileTrickling = expectation(description: "shown although the answer never ends")
        let started = Date()
        _ = NotificationTestAck.handle(testPush, session: stubbedSession(), deadline: 0.5) { shownWhileTrickling.fulfill() }
        wait(for: [shownWhileTrickling], timeout: 5)
        XCTAssertLessThan(Date().timeIntervalSince(started), 3, "The deadline, not the post, decides when it shows")
        XCTAssertEqual(AckStub.recorder.requests.count, 1)
    }

    private func form(_ body: Data?) -> [String: String] {
        guard let body, let text = String(data: body, encoding: .utf8) else { return [:] }
        var fields: [String: String] = [:]
        for pair in text.components(separatedBy: "&") {
            let parts = pair.components(separatedBy: "=")
            guard parts.count == 2 else { return ["malformed": pair] }
            let decode = { (value: String) in
                value.replacingOccurrences(of: "+", with: " ").removingPercentEncoding ?? value
            }
            fields[decode(parts[0])] = decode(parts[1])
        }
        return fields
    }
}

/// Answers every request of a stubbed session itself and records it: with {"code": 1}, a failure, or a byte at a
/// time for ten seconds, never idle long enough for the request to time out.
final class AckStub: URLProtocol, @unchecked Sendable {
    enum Mode { case answer, fail, trickle }

    struct Seen {
        let url: String
        let method: String
        let contentType: String?
        let body: Data?
    }

    final class Recorder: @unchecked Sendable {
        private let lock = NSLock()
        private var seen: [Seen] = []
        private var currentMode = Mode.answer

        var requests: [Seen] { lock.withLock { seen } }
        var mode: Mode { lock.withLock { currentMode } }

        func reset(_ mode: Mode) { lock.withLock { seen = []; currentMode = mode } }
        func record(_ request: Seen) { lock.withLock { seen.append(request) } }
    }

    static let recorder = Recorder()

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        Self.recorder.record(Seen(url: request.url?.absoluteString ?? "", method: request.httpMethod ?? "",
                                  contentType: request.value(forHTTPHeaderField: "Content-Type"),
                                  body: request.httpBody ?? Self.read(request.httpBodyStream)))
        switch Self.recorder.mode {
        case .answer:
            let response = HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: "HTTP/1.1",
                                           headerFields: ["Content-Type": "application/json"])!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: Data(#"{"code": 1}"#.utf8))
            client?.urlProtocolDidFinishLoading(self)
        case .fail:
            client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet))
        case .trickle:
            let response = HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: nil)!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            trickle(remaining: 50)
        }
    }

    override func stopLoading() {
        stopped.withLock { $0 = true }
    }

    private let stopped = OSAllocatedUnfairLock(initialState: false)

    private func trickle(remaining: Int) {
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) { [self] in
            guard !stopped.withLock({ $0 }) else { return }
            guard remaining > 0 else { return client?.urlProtocolDidFinishLoading(self) ?? () }
            client?.urlProtocol(self, didLoad: Data(" ".utf8))
            trickle(remaining: remaining - 1)
        }
    }

    private static func read(_ stream: InputStream?) -> Data? {
        guard let stream else { return nil }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 1024)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            guard count > 0 else { break }
            data.append(buffer, count: count)
        }
        return data
    }
}
