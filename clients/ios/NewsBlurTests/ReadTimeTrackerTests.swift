import XCTest

@testable import NewsBlur

final class ReadTimeTrackerTests: XCTestCase {
    override func setUp() {
        super.setUp()
        ReadTimeTracker.shared.resetForTesting()
    }

    override func tearDown() {
        ReadTimeTracker.shared.resetForTesting()
        super.tearDown()
    }

    func test_tickForTestingAccumulatesReadTimeForTrackedStory() {
        let tracker = ReadTimeTracker.shared

        tracker.startTracking(storyHash: "story:1")
        tracker.tickForTesting()

        XCTAssertEqual(tracker.getAndResetReadTime(storyHash: "story:1"), 1)
    }

    func test_flushReadTimesRestoresQueuedTimesAfterFailure() throws {
        let tracker = ReadTimeTracker.shared

        tracker.queueReadTime(storyHash: "story:1", seconds: 5)
        tracker.postReadTimesHandler = { _, _, _, failure in
            failure()
        }

        tracker.flushReadTimes()

        let json = try XCTUnwrap(tracker.consumeQueuedReadTimesJSON())
        let data = try XCTUnwrap(json.data(using: .utf8))
        let object = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Int])

        XCTAssertEqual(object["story:1"], 5)
    }
}

final class TimelessReadsTelemetryTests: XCTestCase {
    private var appDelegate: NewsBlurAppDelegate!
    private var previousActiveStory: [AnyHashable: Any]?

    override func setUp() {
        super.setUp()
        appDelegate = NewsBlurAppDelegate.shared()
        previousActiveStory = appDelegate.activeStory
        TimelessReadsStore.shared.resetTelemetryForTesting()
    }

    override func tearDown() {
        TimelessReadsStore.shared.resetTelemetryForTesting()
        appDelegate.activeStory = previousActiveStory
        super.tearDown()
    }

    private func makeTimelessStory(hash: String, starred: Bool = false, shared: Bool = false) -> [AnyHashable: Any] {
        return [
            "story_hash": hash,
            "starred": starred,
            "shared": shared,
            "timeless": ["theme": "ai", "reading_minutes": 8],
        ]
    }

    func test_briefSaveAndLeaveFlushesSavedTelemetry() {
        let store = TimelessReadsStore.shared
        var posted: [(String, [String: Any])] = []
        store.postTelemetryHandler = { url, params in posted.append((url, params)) }

        let story = makeTimelessStory(hash: "2851:save01")
        appDelegate.activeStory = story
        store.startReading(story: story as NSDictionary, appDelegate: appDelegate)
        store.recordSaved(true, forStoryHash: "2851:save01", appDelegate: appDelegate)
        store.flushTelemetry(appDelegate: appDelegate)

        XCTAssertEqual(posted.count, 1)
        XCTAssertTrue(posted[0].0.hasSuffix("/timeless/telemetry"))
        XCTAssertEqual(posted[0].1["story_hash"] as? String, "2851:save01")
        XCTAssertEqual(posted[0].1["saved"] as? String, "true")
        XCTAssertEqual(posted[0].1["shared"] as? String, "false")
    }

    func test_saveThenUnsaveBeforeBriefLeaveDoesNotFlush() {
        let store = TimelessReadsStore.shared
        var posted: [(String, [String: Any])] = []
        store.postTelemetryHandler = { url, params in posted.append((url, params)) }

        let story = makeTimelessStory(hash: "2851:unsave")
        appDelegate.activeStory = story
        store.startReading(story: story as NSDictionary, appDelegate: appDelegate)
        store.recordSaved(true, forStoryHash: "2851:unsave", appDelegate: appDelegate)
        store.recordSaved(false, forStoryHash: "2851:unsave", appDelegate: appDelegate)
        store.flushTelemetry(appDelegate: appDelegate)

        XCTAssertTrue(posted.isEmpty)
    }

    func test_alreadySavedStoryIgnoresBriefTapButReportsSavedOnDwell() {
        let store = TimelessReadsStore.shared
        var posted: [(String, [String: Any])] = []
        store.postTelemetryHandler = { url, params in posted.append((url, params)) }

        let story = makeTimelessStory(hash: "2851:oldsave", starred: true)
        appDelegate.activeStory = story
        store.startReading(story: story as NSDictionary, appDelegate: appDelegate)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertTrue(posted.isEmpty)

        store.startReading(story: story as NSDictionary, appDelegate: appDelegate)
        store.advanceActiveSecondsForTesting(2.0)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 1)
        XCTAssertEqual(posted[0].1["saved"] as? String, "true")
        XCTAssertEqual(posted[0].1["shared"] as? String, "false")
    }

    func test_shareCompletionDuringOrRightAfterReadingEmitsSharedOnce() {
        let store = TimelessReadsStore.shared
        var posted: [(String, [String: Any])] = []
        store.postTelemetryHandler = { url, params in posted.append((url, params)) }

        // Share completing while still reading flushes even on a brief session.
        let storyA = makeTimelessStory(hash: "2851:share1")
        appDelegate.activeStory = storyA
        store.startReading(story: storyA as NSDictionary, appDelegate: appDelegate)
        store.recordShared(true, forStoryHash: "2851:share1", appDelegate: appDelegate)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 1)
        XCTAssertEqual(posted[0].1["shared"] as? String, "true")

        // Share completing right after a brief exit still emits shared=true exactly once.
        let storyB = makeTimelessStory(hash: "2851:share2")
        appDelegate.activeStory = storyB
        store.startReading(story: storyB as NSDictionary, appDelegate: appDelegate)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 1)

        store.recordShared(true, forStoryHash: "2851:share2", appDelegate: appDelegate)
        store.recordShared(true, forStoryHash: "2851:share2", appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 2)
        XCTAssertEqual(posted[1].1["story_hash"] as? String, "2851:share2")
        XCTAssertEqual(posted[1].1["shared"] as? String, "true")
        XCTAssertEqual(posted[1].1["saved"] as? String, "false")
    }
}
