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

        // Share completing right after a brief (unsent) exit emits a single non-followup POST,
        // and a second distinct action (save) within the 15s window sends followup=true so the
        // server patches the same trace entry in place.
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
        XCTAssertNil(posted[1].1["followup"])

        store.recordSaved(true, forStoryHash: "2851:share2", appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 3)
        XCTAssertEqual(posted[2].1["story_hash"] as? String, "2851:share2")
        XCTAssertEqual(posted[2].1["saved"] as? String, "true")
        XCTAssertEqual(posted[2].1["shared"] as? String, "true")
        XCTAssertEqual(posted[2].1["followup"] as? String, "true")

        // Share completing right after an already-sent read marks followup=true so the server
        // patches the existing trace event instead of appending a duplicate read.
        var clock = Date(timeIntervalSince1970: 1_000)
        store.nowProvider = { clock }
        let storyC = makeTimelessStory(hash: "2851:share3")
        appDelegate.activeStory = storyC
        store.startReading(story: storyC as NSDictionary, appDelegate: appDelegate)
        store.advanceActiveSecondsForTesting(2.0)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 4)
        XCTAssertNil(posted[3].1["followup"])

        clock = clock.addingTimeInterval(2.0)
        store.recordShared(true, forStoryHash: "2851:share3", appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 5)
        XCTAssertEqual(posted[4].1["followup"] as? String, "true")
        XCTAssertEqual(posted[4].1["shared"] as? String, "true")

        // Stale saves/shares outside the 15s post-exit window must not emit a follow-up.
        let storyD = makeTimelessStory(hash: "2851:share4")
        appDelegate.activeStory = storyD
        store.startReading(story: storyD as NSDictionary, appDelegate: appDelegate)
        store.advanceActiveSecondsForTesting(2.0)
        store.flushTelemetry(appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 6)

        clock = clock.addingTimeInterval(30.0)
        store.recordSaved(true, forStoryHash: "2851:share4", appDelegate: appDelegate)
        XCTAssertEqual(posted.count, 6)
    }

    func test_storyHeaderHTMLUsesNativePluralizationForSavesAndMinutes() {
        let oneSaveStory: NSDictionary = [
            "story_hash": "2851:plural1",
            "timeless": [
                "theme": "ai",
                "theme_name": "AI",
                "reading_minutes": 8,
                "saves_count": 1,
                "hook": "Why simplicity compounds.",
            ],
        ]
        let htmlOne = TimelessReadsStore.storyHeaderHTML(for: oneSaveStory)
        XCTAssertTrue(htmlOne.contains("8 min read"))
        XCTAssertTrue(htmlOne.contains("1 save"))
        XCTAssertFalse(htmlOne.contains("1 saves"))

        let manySavesStory: NSDictionary = [
            "story_hash": "2851:plural2",
            "timeless": [
                "theme": "ai",
                "theme_name": "AI",
                "reading_minutes": 12,
                "saves_count": 1240,
                "hook": "Why simplicity compounds.",
            ],
        ]
        let htmlMany = TimelessReadsStore.storyHeaderHTML(for: manySavesStory)
        XCTAssertTrue(htmlMany.contains("12 min read"))
        XCTAssertTrue(htmlMany.contains("1,240 saves"))
    }

    func test_filterBarEmptySubmissionRoutesToClearSearch() {
        XCTAssertTrue(TimelessFilterBarView.shouldClearSearchOnSubmit(""))
        XCTAssertTrue(TimelessFilterBarView.shouldClearSearchOnSubmit("   \n\t "))
        XCTAssertFalse(TimelessFilterBarView.shouldClearSearchOnSubmit("craft"))
    }

    func test_parseRecentSearchesDeduplicatesCaseInsensitivelyAndTrims() {
        let raw: [Any] = [
            ["query": "  why housing became unaffordable ", "semantic_active": true, "result_count": 12],
            ["query": "Why Housing Became Unaffordable", "semantic_active": true, "result_count": 9],
            ["query": "   "],
            "typography and book craft",
        ]
        XCTAssertEqual(
            TimelessReadsStore.parseRecentSearches(raw),
            ["why housing became unaffordable", "typography and book craft"]
        )
    }

    func test_resetForAccountChangeClearsPrivateStateAndBlocksStaleResponses() {
        let store = TimelessReadsStore.shared
        defer { store.resetForAccountChange() }

        store.resetForAccountChange()
        _ = store.requestURL(
            baseURL: "https://newsblur.com",
            folder: TimelessReadsStore.rootFolderKey,
            page: 1,
            order: "newest",
            readFilter: "all",
            query: "cities"
        )
        store.recentSearches = ["private query"]
        store.customInterests = ["urbanism"]
        store.boostedThemes = ["cities"]
        store.mutedThemes = ["sports"]
        store.isArchive = true

        // Account switches while the earlier request is still in flight.
        store.resetForAccountChange()
        XCTAssertTrue(store.recentSearches.isEmpty)
        XCTAssertTrue(store.customInterests.isEmpty)
        XCTAssertTrue(store.boostedThemes.isEmpty)
        XCTAssertTrue(store.mutedThemes.isEmpty)
        XCTAssertFalse(store.isArchive)

        // Late response from the previous account must not repopulate private state.
        let staleResponse: NSDictionary = [
            "is_archive": true,
            "recent_searches": [["query": "leaked previous query"]],
            "profile": [
                "custom_interests": ["leaked interest"],
                "boosted_themes": ["ai"],
                "muted_themes": ["games"],
            ],
        ]
        store.updateFromResponse(staleResponse)
        let exp = expectation(description: "drain main queue")
        DispatchQueue.main.async { exp.fulfill() }
        wait(for: [exp], timeout: 1.0)

        XCTAssertTrue(store.recentSearches.isEmpty)
        XCTAssertTrue(store.customInterests.isEmpty)
        XCTAssertTrue(store.boostedThemes.isEmpty)
        XCTAssertTrue(store.mutedThemes.isEmpty)
        XCTAssertFalse(store.isArchive)
    }

    func test_fetchThemesRespectsStaffVisibilityGatePopulatesCountsAndClearsOnAccountChange() {
        let store = TimelessReadsStore.shared
        let appDelegate = NewsBlurAppDelegate()
        let defaults = UserDefaults.standard
        let originalShowPref = defaults.object(forKey: "show_timeless_reads")
        defer {
            store.getThemesHandler = nil
            store.nowProvider = { Date() }
            store.resetForAccountChange()
            if let originalShowPref {
                defaults.set(originalShowPref, forKey: "show_timeless_reads")
            } else {
                defaults.removeObject(forKey: "show_timeless_reads")
            }
        }

        store.resetForAccountChange()
        defaults.removeObject(forKey: "show_timeless_reads")
        let expectedThemesURL = "\(appDelegate.url ?? "")/timeless/themes"

        var clock = Date(timeIntervalSince1970: 5_000)
        store.nowProvider = { clock }
        var requestedURLs: [String] = []
        var pendingSuccess: ((NSDictionary?) -> Void)?
        store.getThemesHandler = { url, onSuccess, _ in
            requestedURLs.append(url)
            pendingSuccess = onSuccess
        }

        // Non-staff users must never trigger /timeless/themes.
        appDelegate.isStaff = false
        store.fetchThemesIfNeeded(appDelegate: appDelegate, force: true)
        XCTAssertTrue(requestedURLs.isEmpty)

        // Staff users who turned off Timeless Reads must also skip fetching.
        appDelegate.isStaff = true
        defaults.set(false, forKey: "show_timeless_reads")
        store.fetchThemesIfNeeded(appDelegate: appDelegate, force: true)
        XCTAssertTrue(requestedURLs.isEmpty)

        // Enabled staff fetch loads both formats and themes and notifies the feed list.
        defaults.set(true, forKey: "show_timeless_reads")
        let updateExp = expectation(forNotification: TimelessReadsStore.themesDidUpdateNotification, object: store)
        store.fetchThemesIfNeeded(appDelegate: appDelegate, force: false)
        XCTAssertEqual(requestedURLs, [expectedThemesURL])

        // In-flight guard prevents duplicate overlapping fetches.
        store.fetchThemesIfNeeded(appDelegate: appDelegate, force: true)
        XCTAssertEqual(requestedURLs.count, 1)

        pendingSuccess?([
            "code": 1,
            "themes": [
                ["slug": "ai", "count": NSNumber(value: 306)],
                ["slug": "society", "count": NSNumber(value: 6736)],
                ["slug": "games", "count": NSNumber(value: 0)],
            ],
            "formats": [
                ["slug": "deep-dives", "count": NSNumber(value: 2379)],
                ["slug": "short-reads", "count": NSNumber(value: 3710)],
            ],
        ])
        wait(for: [updateExp], timeout: 1.0)

        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:ai"), 306)
        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:society"), 6736)
        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:deep-dives"), 2379)
        XCTAssertEqual(TimelessReadsStore.formattedThemeCount(for: "timeless:ai"), "306")
        XCTAssertEqual(TimelessReadsStore.formattedThemeCount(for: "timeless:society"), "6,736")
        XCTAssertEqual(TimelessReadsStore.formattedThemeCount(for: "timeless:deep-dives"), "2,379")
        XCTAssertNil(TimelessReadsStore.formattedThemeCount(for: "timeless:games"))

        // Non-forced foreground check within throttle window does not refetch.
        clock = clock.addingTimeInterval(20.0)
        store.fetchThemesIfNeeded(appDelegate: appDelegate, force: false)
        XCTAssertEqual(requestedURLs.count, 1)

        // Nested themes payload from /timeless/stories also updates counts.
        _ = store.requestURL(
            baseURL: "https://newsblur.com",
            folder: TimelessReadsStore.rootFolderKey,
            page: 1,
            order: "newest",
            readFilter: "all",
            query: nil
        )
        let storiesUpdateExp = expectation(forNotification: TimelessReadsStore.themesDidUpdateNotification, object: store)
        store.updateFromResponse([
            "themes": [
                "themes": [
                    ["slug": "ai", "count": 412],
                ],
                "formats": [
                    ["slug": "deep-dives", "count": 2400],
                ],
            ],
        ])
        wait(for: [storiesUpdateExp], timeout: 1.0)
        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:ai"), 412)
        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:deep-dives"), 2400)

        // Resetting account clears counts cleanly.
        store.resetForAccountChange()
        XCTAssertEqual(TimelessReadsStore.themeCount(for: "timeless:ai"), 0)
        XCTAssertNil(TimelessReadsStore.formattedThemeCount(for: "timeless:ai"))
    }
}
