// DescribeSearchTests.swift: parsing of the /discover/describe/* payloads (apps/describe/models.py to_payload and
// usage.py snapshot) and the Describe tab's start, poll and reconcile cycle in DiscoverSitesViewModel.swift.
import XCTest

@testable import NewsBlur

final class Test_DescribeSearchParsing: XCTestCase {
    private var savedTZ: String?

    // DescribeSearchTests.swift: the device sits west of UTC, so a Describe date only lands on the expected instant
    // when it is read as UTC, the zone apps/describe/models.py writes it in without saying so. TimeZone.current
    // follows the TZ variable once the system zone is reset, and not NSTimeZone.default.
    override func setUp() {
        super.setUp()
        savedTZ = getenv("TZ").map { String(cString: $0) }
        setenv("TZ", "America/New_York", 1)
        NSTimeZone.resetSystemTimeZone()
    }

    override func tearDown() {
        if let savedTZ { setenv("TZ", savedTZ, 1) } else { unsetenv("TZ") }
        NSTimeZone.resetSystemTimeZone()
        super.tearDown()
    }

    static func feedDict(id: Int, title: String, subscribers: Int) -> [String: Any] {
        [
            "id": id, "feed_title": title, "feed_address": "https://\(title.lowercased()).example/feed",
            "feed_link": "https://\(title.lowercased()).example", "num_subscribers": subscribers,
            "average_stories_per_month": 60, "last_story_date": "2026-11-03T18:00:00", "favicon_color": "ffffff"
        ]
    }

    static func judgedRow(feedId: Int = 42, score: Int = 9) -> [String: Any] {
        [
            "feed_id": feedId, "feed_title": "MacStories", "feed_address": "https://macstories.example/feed",
            "feed_link": "https://macstories.example", "source": "index", "matched_query": "iOS app reviews",
            "similarity": 0.8123, "score": score, "reason": "Long-form iOS app reviews with screenshots.", "judged": true,
            "stories": [
                ["story_title": "Review: Things 4", "story_permalink": "https://macstories.example/things-4",
                 "story_date": "2026-11-03T18:00:00"],
                ["story_title": "", "story_permalink": "https://macstories.example/empty", "story_date": NSNull()],
            ],
            "feed": feedDict(id: feedId, title: "MacStories", subscribers: 1240),
        ]
    }

    static func pendingRow(feedId: Int = 77) -> [String: Any] {
        [
            "feed_id": feedId, "feed_title": "AppAdvice", "feed_address": "https://appadvice.example/feed",
            "feed_link": "https://appadvice.example", "source": "web", "matched_query": "", "similarity": NSNull(),
            "score": NSNull(), "reason": NSNull(), "judged": false, "stories": [],
            "feed": feedDict(id: feedId, title: "AppAdvice", subscribers: 3),
        ]
    }

    static func payload(status: String = "running", phase: String = "judging", results: [[String: Any]]) -> [String: Any] {
        [
            "id": "6720f0c1c3b2a4d5e6f70001", "prompt": "reviews of iOS App Store apps with lots of screenshots",
            "status": status, "phase": phase, "phase_message": status == "complete" ? "" : "Judging 12 feeds…",
            "created_date": "2026-11-04T09:15:00.123456", "completed_date": NSNull(), "result_count": results.count,
            "request_id": "3F2504E0-4F89-11D3-9A0C-0305E82C3301", "sub_queries": ["iOS app reviews", "App Store screenshots"],
            "error": NSNull(), "stats": ["note": "Searched the web twice."], "results": results,
        ]
    }

    func test_payloadParsesSummaryResultsAndStories() throws {
        let search = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow(), Self.pendingRow()])))

        XCTAssertEqual(search.id, "6720f0c1c3b2a4d5e6f70001")
        XCTAssertEqual(search.prompt, "reviews of iOS App Store apps with lots of screenshots")
        XCTAssertEqual(search.status, "running")
        XCTAssertEqual(search.phase, "judging")
        XCTAssertTrue(search.isRunning)
        XCTAssertFalse(search.isFinished)
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        XCTAssertEqual(try XCTUnwrap(search.summary.createdDate).timeIntervalSince1970,
                       try XCTUnwrap(iso.date(from: "2026-11-04T09:15:00.123Z")).timeIntervalSince1970, accuracy: 0.001,
                       "created_date is UTC")
        XCTAssertNil(search.summary.completedDate)
        XCTAssertEqual(search.summary.resultCount, 2)
        XCTAssertEqual(search.subQueries, ["iOS app reviews", "App Store screenshots"])
        XCTAssertEqual(search.statsNote, "Searched the web twice.")
        XCTAssertEqual(search.statusMessage, "Judging 12 feeds…")
        XCTAssertEqual(search.results.map(\.feedId), [42, 77])

        let judged = search.results[0]
        XCTAssertEqual(judged.feed.id, "42")
        XCTAssertEqual(judged.feed.rawFeedDict["id"] as? Int, 42)
        XCTAssertEqual(judged.feed.feedTitle, "MacStories")
        XCTAssertEqual(judged.feed.numSubscribers, 1240)
        XCTAssertEqual(judged.feed.freshness()?.status, .active)
        XCTAssertEqual(judged.score, 9)
        XCTAssertEqual(judged.similarity ?? 0, 0.8123, accuracy: 0.0001)
        XCTAssertTrue(judged.judged)
        XCTAssertEqual(judged.scoreTone, .high)
        XCTAssertEqual(judged.scoreLabel, "9/10")
        XCTAssertFalse(judged.isFromWeb)
        XCTAssertEqual(judged.reasonLabel, "Long-form iOS app reviews with screenshots.")
        XCTAssertEqual(judged.stories.count, 1, "Stories without a title are dropped")
        XCTAssertEqual(judged.stories.first?.title, "Review: Things 4")
        XCTAssertEqual(judged.stories.first?.date, ISO8601DateFormatter().date(from: "2026-11-03T18:00:00Z"), "story_date is UTC")

        let pending = search.results[1]
        XCTAssertEqual(pending.scoreTone, .pending)
        XCTAssertEqual(pending.scoreLabel, NBLocalization.text("Judging…"))
        XCTAssertTrue(pending.isFromWeb)
        XCTAssertNil(pending.score)
        XCTAssertNil(pending.reason)
        XCTAssertEqual(pending.reasonLabel, NBLocalization.text("Waiting for a verdict…"))
        XCTAssertTrue(pending.stories.isEmpty)
    }

    func test_resultsWithoutHydratedFeedsAndDuplicatesAreHandled() throws {
        var bare = Self.pendingRow(feedId: 5)
        bare["feed"] = nil
        let search = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [bare, Self.pendingRow(feedId: 5), ["feed_id": 0]])))

        XCTAssertEqual(search.results.map(\.feedId), [5], "One card per feed, and rows without a feed id are skipped")
        XCTAssertEqual(search.results.first?.feed.feedTitle, "AppAdvice")
        XCTAssertEqual(search.results.first?.feed.feedAddress, "https://appadvice.example/feed")
    }

    // DescribeSearchTests.swift: a feed found on the web is not saved until someone subscribes, so its row carries a
    // negative key in feed_id and a feed dictionary without an id (make_result_row in apps/describe/models.py).
    static func unsavedWebRow(rowKey: Int = -1, title: String = "Pixel Envy") -> [String: Any] {
        let address = "https://\(title.lowercased().replacingOccurrences(of: " ", with: "")).example/feed.xml"
        let link = "https://\(title.lowercased().replacingOccurrences(of: " ", with: "")).example"
        return [
            "feed_id": rowKey, "feed_title": title, "feed_address": address, "feed_link": link, "source": "web",
            "unsaved": true, "matched_query": "", "similarity": NSNull(), "score": NSNull(), "reason": NSNull(), "judged": false,
            "stories": [["story_title": "A week with the new iPad", "story_permalink": "\(link)/ipad", "story_date": NSNull()]],
            "feed": ["feed_title": title, "feed_address": address, "feed_link": link, "num_subscribers": 0,
                     "tagline": "Design and technology commentary."] as [String: Any],
        ]
    }

    func test_unsavedWebRowParsesAndIsKeyedByItsAddress() throws {
        let result = try XCTUnwrap(DescribeResult(dict: Self.unsavedWebRow()), "A negative row key is not a missing feed")

        XCTAssertEqual(result.feedId, -1, "The row keeps the server's key for this search")
        XCTAssertEqual(result.id, -1)
        XCTAssertTrue(result.isFromWeb)
        XCTAssertEqual(result.feed.feedTitle, "Pixel Envy")
        XCTAssertEqual(result.feed.feedAddress, "https://pixelenvy.example/feed.xml")
        XCTAssertEqual(result.feed.feedLink, "https://pixelenvy.example")
        XCTAssertEqual(result.feed.numSubscribers, 0)
        XCTAssertEqual(result.stories.map(\.title), ["A week with the new iPad"])
        XCTAssertEqual(result.feed.id, "https://pixelenvy.example/feed.xml", "An unsaved feed is keyed by its address")
        XCTAssertNil(Int(result.feed.id), "The row key must never pass for a NewsBlur feed id")
        XCTAssertEqual(result.feed.rawFeedDict["id"] as? String, "https://pixelenvy.example/feed.xml")
        XCTAssertNil(result.feed.rawFeedDict["id"] as? Int)
    }

    func test_unsavedWebRowUsesTheRealFeedIdOnceTheFeedExists() throws {
        var row = Self.unsavedWebRow(rowKey: -3)
        var feed = try XCTUnwrap(row["feed"] as? [String: Any])
        feed["id"] = 9001
        row["feed"] = feed
        let result = try XCTUnwrap(DescribeResult(dict: row))

        XCTAssertEqual(result.feedId, -3, "The row key stays negative for the life of the search")
        XCTAssertEqual(result.feed.id, "9001")
        XCTAssertEqual(result.feed.rawFeedDict["id"] as? Int, 9001)
        XCTAssertEqual(result.feed.feedAddress, "https://pixelenvy.example/feed.xml")
    }

    func test_rowsWithoutAKeyOrAnyWayToReachTheFeedAreRejected() throws {
        XCTAssertNil(DescribeResult(dict: ["feed_id": 0, "feed_address": "https://zero.example/feed"]))
        XCTAssertNil(DescribeResult(dict: ["feed_address": "https://missing.example/feed", "feed": ["id": 12]]))
        XCTAssertNil(DescribeResult(dict: ["feed_id": NSNull(), "feed_address": "https://null.example/feed"]))
        XCTAssertNil(DescribeResult(dict: ["feed_id": -4, "feed_title": "No address", "feed": ["feed_title": "No address"]]),
                     "An unsaved feed without an address can be neither previewed nor subscribed to")

        var bare = Self.unsavedWebRow(rowKey: -5)
        bare["feed"] = nil
        let result = try XCTUnwrap(DescribeResult(dict: bare), "The row's own address is enough")
        XCTAssertEqual(result.feed.id, "https://pixelenvy.example/feed.xml")
    }

    func test_negativeRowKeysKeepOrderIdentityVerdictsAndRemovals() throws {
        let first = Self.unsavedWebRow(rowKey: -1, title: "Pixel Envy")
        let second = Self.unsavedWebRow(rowKey: -2, title: "Six Colors")
        let running = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [first, Self.judgedRow(), second, first])))

        XCTAssertEqual(running.results.map(\.feedId), [-1, 42, -2], "Server order is kept, with one card per row key")
        XCTAssertEqual(running.results.map(\.feed.id),
                       ["https://pixelenvy.example/feed.xml", "42", "https://sixcolors.example/feed.xml"])
        XCTAssertEqual(running.resultsSignature, "-1:-,42:9,-2:-")

        var verdict = second
        verdict["judged"] = true
        verdict["score"] = 8
        verdict["reason"] = "Daily Apple coverage with hands-on reviews."
        let judged = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [first, Self.judgedRow(), verdict])))
        XCTAssertTrue(judged.differs(from: running), "A verdict on a negative key is a change")
        XCTAssertEqual(judged.results.map(\.feedId), [-1, 42, -2], "The verdict lands on the same card")
        XCTAssertEqual(judged.results[2].scoreTone, .high)
        XCTAssertEqual(judged.resultsSignature, "-1:-,42:9,-2:8")

        let pruned = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow(), verdict])))
        XCTAssertTrue(pruned.differs(from: judged))
        XCTAssertEqual(pruned.results.map(\.feedId), [42, -2], "Removing a negative key drops only that card")
    }

    func test_signatureTracksVerdictsPhasesAndPrunedFeeds() throws {
        let running = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow(), Self.pendingRow()])))
        let unchanged = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow(), Self.pendingRow()])))
        XCTAssertFalse(unchanged.differs(from: running), "An identical poll must not rebuild the list")

        var verdict = Self.pendingRow()
        verdict["judged"] = true
        verdict["score"] = 4
        verdict["reason"] = "Mostly deals, few reviews."
        let judged = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow(), verdict])))
        XCTAssertTrue(judged.differs(from: running))
        XCTAssertEqual(judged.results[1].scoreTone, .low)

        let pruned = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [Self.judgedRow()])))
        XCTAssertTrue(pruned.differs(from: running))

        let complete = try XCTUnwrap(DescribeSearch(dict: Self.payload(status: "complete", phase: "complete",
                                                                        results: [Self.judgedRow(), verdict])))
        XCTAssertTrue(complete.isFinished)
        XCTAssertEqual(complete.statusMessage, NBLocalization.plural("Found %@ feeds that match your description", groupedCount: 2))
        XCTAssertEqual(complete.statusMessage, "Found 2 feeds that match your description")
        let single = try XCTUnwrap(DescribeSearch(dict: Self.payload(status: "complete", phase: "complete",
                                                                      results: [Self.judgedRow()])))
        XCTAssertEqual(single.statusMessage, "Found 1 feed that matches your description")

        var failed = Self.payload(status: "error", phase: "error", results: [])
        failed["error"] = "The judge timed out."
        let errored = try XCTUnwrap(DescribeSearch(dict: failed))
        XCTAssertEqual(errored.statusMessage, "The judge timed out.")
        XCTAssertEqual(errored.summary.metaLabel, NBLocalization.text("Failed"))
    }

    // DescribeSearchTests.swift: a story title NewsBlur stores can hold character references and tags. A site the web
    // hunt read without saving it (unsaved) sends its titles as plain text (apps/describe/web_preview.py clean_text),
    // and they stay that way once the feed is saved, as describe_feeds_view.js card_stories reads them.
    func test_storyTitlesAreTextWhetherStoredOrReadOffTheWeb() throws {
        var stored = Self.judgedRow()
        stored["stories"] = [
            ["story_title": "Labs &amp; Notes", "story_permalink": "https://macstories.example/labs", "story_date": NSNull()],
            ["story_title": "It&#8217;s <em>finally</em> here", "story_permalink": "https://macstories.example/here",
             "story_date": NSNull()],
            ["story_title": "Why x < 10 and y > 5", "story_permalink": "https://macstories.example/math", "story_date": NSNull()],
        ]
        let webStories: [[String: Any]] = [
            ["story_title": "Using <video> & <audio> on the web", "story_permalink": "https://pixelenvy.example/media",
             "story_date": NSNull()],
        ]
        var found = Self.unsavedWebRow(rowKey: -1)
        found["stories"] = webStories
        var savedSince = Self.unsavedWebRow(rowKey: -2, title: "Six Colors")
        savedSince["stories"] = webStories
        var savedFeed = try XCTUnwrap(savedSince["feed"] as? [String: Any])
        savedFeed["id"] = 9001
        savedSince["feed"] = savedFeed

        let search = try XCTUnwrap(DescribeSearch(dict: Self.payload(results: [stored, found, savedSince])))

        XCTAssertEqual(search.results.map(\.feedId), [42, -1, -2])
        XCTAssertEqual(search.results[0].stories.map(\.title), ["Labs & Notes", "It\u{2019}s finally here", "Why x < 10 and y > 5"])
        XCTAssertEqual(search.results[1].stories.map(\.title), ["Using <video> & <audio> on the web"])
        XCTAssertEqual(search.results[2].stories.map(\.title), ["Using <video> & <audio> on the web"])
    }

    func test_scoreTonesFollowTheWebThresholds() throws {
        for (score, tone) in [(10, DescribeResult.ScoreTone.high), (8, .high), (7, .medium), (5, .medium), (4, .low), (0, .low)] {
            let result = try XCTUnwrap(DescribeResult(dict: Self.judgedRow(score: score)))
            XCTAssertEqual(result.scoreTone, tone, "score \(score)")
        }
    }

    // DescribeSearchTests.swift: a site found on the web has no feed record, so no last_story_date. Its card dates it by
    // the newest story the search read (describe_feeds_view.js make_card), read in UTC like every Describe date,
    // instead of saying "No stories yet" above its own headlines. A feed NewsBlur has keeps its own date.
    func test_webFindIsDatedByItsNewestStoryInUTC() throws {
        let stories: [[String: Any]] = [
            ["story_title": "Older", "story_date": "2026-11-20T09:00:00"],
            ["story_title": "Newest", "story_date": "2026-11-27T12:00:00"],
            ["story_title": "Middle", "story_date": "2026-11-25T08:00:00"],
            ["story_title": "Undated", "story_date": NSNull()],
        ]
        var webRow = Self.unsavedWebRow()
        webRow["stories"] = stories
        let found = try XCTUnwrap(DescribeResult(dict: webRow))
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-11-28T14:00:00Z"))
        XCTAssertEqual(found.feed.freshness(now: now)?.label, "Updated 1 day ago",
                       "26 hours after the newest story in UTC, not 21 hours after it read as New York time")

        var indexRow = Self.judgedRow()
        indexRow["stories"] = stories
        let indexed = try XCTUnwrap(DescribeResult(dict: indexRow))
        XCTAssertEqual(indexed.feed.freshness(now: now)?.label, "Updated 3 weeks ago")
    }

    // DescribeSearchTests.swift: a Describe row carries the site's tagline where other Discover feeds carry a
    // description, and the card shows it in the same place. A saved feed's tagline is text as NewsBlur stores it, so its
    // markup and character references are cleaned; an unsaved web find's arrives as plain text and is shown as sent.
    func test_cardsShowTheTaglineAsTheirDescription() throws {
        var indexRow = Self.judgedRow()
        var feed = try XCTUnwrap(indexRow["feed"] as? [String: Any])
        feed["tagline"] = "Reviews &amp; <em>hands-on</em> notes"
        indexRow["feed"] = feed
        let indexed = try XCTUnwrap(DescribeResult(dict: indexRow))
        XCTAssertEqual(indexed.feed.rawFeedDict["description"] as? String, "Reviews & hands-on notes")

        var webRow = Self.unsavedWebRow()
        var webFeed = try XCTUnwrap(webRow["feed"] as? [String: Any])
        webFeed["tagline"] = nil
        webRow["feed"] = webFeed
        webRow["tagline"] = "Tips on <canvas> & WebGL"
        let found = try XCTUnwrap(DescribeResult(dict: webRow))
        XCTAssertEqual(found.feed.rawFeedDict["description"] as? String, "Tips on <canvas> & WebGL")
    }

    // DescribeSearchTests.swift: add_site_view.js render_feed_card leaves the count out when nobody subscribes, so a
    // web find is not introduced as "0 subscribers" on any Discover card.
    func test_subscriberCountIsLeftOutWhenNobodySubscribes() throws {
        let found = try XCTUnwrap(DescribeResult(dict: Self.unsavedWebRow()))
        XCTAssertNil(found.feed.subscriberLabel)

        let indexed = try XCTUnwrap(DescribeResult(dict: Self.judgedRow()))
        XCTAssertNotNil(indexed.feed.subscriberLabel, "A feed with subscribers still shows its count")
    }

    func test_historySummaryLabelsAndRelativeDates() throws {
        let now = ISO8601DateFormatter().date(from: "2026-11-04T12:00:00Z")!
        var dict: [String: Any] = ["id": "abc", "prompt": "indie games", "status": "complete", "phase": "complete",
                                   "created_date": "2026-11-04T09:00:00Z", "result_count": 1]
        var summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertEqual(summary.metaLabel, "1 feed")
        XCTAssertEqual(summary.relativeDateLabel(now: now), NBLocalization.text("Today"))

        dict["created_date"] = "2026-11-01T09:00:00Z"
        dict["result_count"] = 12
        summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertEqual(summary.metaLabel, "12 feeds")
        XCTAssertEqual(summary.relativeDateLabel(now: now), "3d ago")

        dict["created_date"] = "2026-10-20T09:00:00Z"
        summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertEqual(summary.relativeDateLabel(now: now), "2w ago")

        // apps/describe/models.py sends created_date in UTC without a zone; a date that names its zone keeps it.
        dict["created_date"] = "2026-11-03T10:00:00"
        summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertEqual(summary.relativeDateLabel(now: now), "1d ago", "26 hours before now")
        dict["created_date"] = "2026-11-03T10:00:00-05:00"
        summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertEqual(summary.relativeDateLabel(now: now), NBLocalization.text("Today"), "21 hours before now")

        dict["status"] = "running"
        dict["phase"] = "searching"
        summary = try XCTUnwrap(DescribeSearchSummary(dict: dict))
        XCTAssertTrue(summary.isRunning)
        XCTAssertEqual(summary.metaLabel, NBLocalization.text("Searching…"))
        XCTAssertNil(DescribeSearchSummary(dict: ["prompt": "no id"]))
    }

    // DescribeSearchTests.swift: Describe is for Premium Archive and Premium Pro (apps/describe/usage.py), so every other
    // plan gets a zero limit and is locked. A reader who can search sees no count at all, even on their last search.
    func test_usageLocksPlansWithoutDescribeAndShowsNoCount() throws {
        for tier in ["free", "premium"] {
            let locked = try XCTUnwrap(DescribeUsage(dict: ["tier": tier, "limit": 0, "used": 0, "remaining": 0]))
            XCTAssertTrue(locked.isLocked, tier)
            XCTAssertEqual(locked.label, NBLocalization.text("Premium Archive feature"), tier)
        }

        let searchable: [[String: Any]] = [
            ["tier": "archive", "limit": 10, "used": 2, "remaining": 8, "resets_in": "4 hours"],
            ["tier": "pro", "limit": 10, "used": 9, "remaining": 1],
            ["tier": "archive", "limit": 10, "used": 10, "remaining": 0],
            ["tier": "pro", "limit": NSNull(), "used": 3, "remaining": NSNull()],
        ]
        for dict in searchable {
            let usage = try XCTUnwrap(DescribeUsage(dict: dict))
            XCTAssertFalse(usage.isLocked, "\(dict)")
            XCTAssertNil(usage.label, "\(dict)")
        }
        XCTAssertNil(DescribeUsage(dict: nil))
        XCTAssertNil(DescribeUsage(dict: "usage"))
    }

    @MainActor
    func test_addSiteOffersDescribeForDescriptionsOnly() {
        XCTAssertEqual(AddSiteViewModel.describePrompt(for: "  reviews of iOS apps  "), "reviews of iOS apps")
        XCTAssertEqual(AddSiteViewModel.describePrompt(for: "a b"), "a b")
        XCTAssertNil(AddSiteViewModel.describePrompt(for: "ab"), "Too short")
        XCTAssertNil(AddSiteViewModel.describePrompt(for: "macstories.net"), "An address has no spaces")
        XCTAssertNil(AddSiteViewModel.describePrompt(for: "https://example.com/some feed"), "A URL is still a URL")
        XCTAssertNil(AddSiteViewModel.describePrompt(for: "HTTP: my feed"), "A scheme is an address")
        XCTAssertNil(AddSiteViewModel.describePrompt(for: "   "))
        let model = AddSiteViewModel(appEnvironment: DescribeTestEnvironment())
        model.searchText = "long essays about cities"
        XCTAssertEqual(model.describePrompt, "long essays about cities")
    }
}

@MainActor
final class Test_DescribeSearchPolling: XCTestCase {
    private var previousInterval: TimeInterval = 2.5

    override func setUp() {
        super.setUp()
        previousInterval = DiscoverSitesViewModel.describePollInterval
        DiscoverSitesViewModel.describePollInterval = 0.05
    }

    override func tearDown() {
        DiscoverSitesViewModel.describePollInterval = previousInterval
        DescribeURLProtocol.handler = nil
        super.tearDown()
    }

    private func makeModel() -> DiscoverSitesViewModel {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [DescribeURLProtocol.self]
        return DiscoverSitesViewModel(appEnvironment: DescribeTestEnvironment(), session: URLSession(configuration: configuration))
    }

    private func respond(_ request: URLRequest, _ json: [String: Any]) throws -> (HTTPURLResponse, Data) {
        let response = try XCTUnwrap(HTTPURLResponse(url: try XCTUnwrap(request.url), statusCode: 200, httpVersion: nil, headerFields: nil))
        return (response, try JSONSerialization.data(withJSONObject: json))
    }

    private func waitUntil(timeout: TimeInterval = 10, _ condition: () -> Bool) async {
        let deadline = Date().addingTimeInterval(timeout)
        while !condition() && Date() < deadline {
            try? await Task.sleep(nanoseconds: 20_000_000)
        }
    }

    func test_startPollsUntilCompleteAndReconcilesResultsByFeedId() async throws {
        let model = makeModel()
        var statusCalls = 0
        var startBody = ""
        DescribeURLProtocol.handler = { [self] request in
            switch request.url?.path {
            case "/discover/describe/start":
                startBody = String(data: DescribeURLProtocol.body(of: request) ?? Data(), encoding: .utf8) ?? ""
                let search = Test_DescribeSearchParsing.payload(status: "queued", phase: "queued",
                                                                results: [Test_DescribeSearchParsing.pendingRow(feedId: 42)])
                return try respond(request, ["code": 1, "search": search,
                                             "usage": ["tier": "archive", "limit": 10, "used": 1, "remaining": 9, "resets_in": "20 hours"]])
            case "/discover/describe/status":
                statusCalls += 1
                XCTAssertEqual(request.url?.query, "search_id=6720f0c1c3b2a4d5e6f70001")
                if statusCalls == 1 {
                    let search = Test_DescribeSearchParsing.payload(results: [
                        Test_DescribeSearchParsing.judgedRow(feedId: 42), Test_DescribeSearchParsing.pendingRow(feedId: 77)
                    ])
                    return try respond(request, ["code": 1, "search": search])
                }
                let search = Test_DescribeSearchParsing.payload(status: "complete", phase: "complete",
                                                                results: [Test_DescribeSearchParsing.judgedRow(feedId: 77, score: 6)])
                return try respond(request, ["code": 1, "search": search])
            default:
                XCTFail("Unexpected request \(request.url?.absoluteString ?? "")")
                return try respond(request, ["code": -1])
            }
        }

        model.startDescribeSearch(prompt: "  reviews of iOS App Store apps with lots of screenshots  ")
        XCTAssertTrue(model.describeState.isStarting)
        await waitUntil { model.describeState.search != nil }

        XCTAssertTrue(startBody.contains("prompt=reviews%20of%20iOS%20App%20Store%20apps%20with%20lots%20of%20screenshots"))
        XCTAssertTrue(startBody.contains("request_id="))
        XCTAssertFalse(startBody.contains("search_id="))
        XCTAssertFalse(model.describeState.isStarting)
        XCTAssertEqual(model.describeState.prompt, "reviews of iOS App Store apps with lots of screenshots")
        XCTAssertEqual(model.describeState.usage?.limit, 10)
        XCTAssertNil(model.describeState.usage?.label, "No count is shown to a reader who can search")
        XCTAssertEqual(model.describeState.search?.results.map(\.feedId), [42])
        XCTAssertEqual(model.describeState.history.map(\.id), ["6720f0c1c3b2a4d5e6f70001"])
        XCTAssertTrue(model.describeState.history[0].isRunning)

        await waitUntil { model.describeState.search?.results.count == 2 }
        XCTAssertEqual(model.describeState.search?.results[0].score, 9, "The first poll fills in the verdict in place")
        XCTAssertEqual(model.describeState.search?.phase, "judging")

        await waitUntil { model.describeState.search?.isFinished == true }
        XCTAssertEqual(model.describeState.search?.status, "complete")
        XCTAssertEqual(model.describeState.search?.results.map(\.feedId), [77], "Pruned feeds leave the list")
        XCTAssertEqual(model.describeState.search?.results.first?.scoreTone, .medium)
        XCTAssertEqual(model.describeState.history.first?.status, "complete")
        XCTAssertEqual(model.describeState.history.first?.resultCount, 1)

        let callsAfterCompletion = statusCalls
        try await Task.sleep(nanoseconds: 200_000_000)
        XCTAssertEqual(statusCalls, callsAfterCompletion, "Polling stops once the search is finished")

        model.searchDescribeAgain()
        await waitUntil { startBody.contains("search_id=") }
        XCTAssertTrue(startBody.contains("search_id=6720f0c1c3b2a4d5e6f70001"), "Search again re-runs the same history entry")
        model.stopDescribePolling()
    }

    // DescribeSearchTests.swift: the negative row key of an unsaved web find never reaches the server. Previewing links
    // the feed by its address (/discover/link_popular_feed) and subscribing posts the address to /reader/add_url.
    // DescribeSearchTests.swift: one search runs per reader (apps/describe/views.py start_search), so the tab offers no
    // new search from the moment one starts until it finishes or fails, as describe_feeds_view.js start_search refuses.
    func test_newSearchIsLockedUntilTheRunningSearchEnds() async throws {
        for ending in ["complete", "error"] {
            let model = makeModel()
            // DescribeSearchTests.swift: the status handler runs on the URL loading thread, so the flag the test
            // flips to end the search is read and written under a lock.
            let lock = NSLock()
            var finished = false
            let finishSearch = {
                lock.lock()
                finished = true
                lock.unlock()
            }
            DescribeURLProtocol.handler = { [self] request in
                switch request.url?.path {
                case "/discover/describe/start":
                    let search = Test_DescribeSearchParsing.payload(status: "queued", phase: "queued", results: [])
                    return try respond(request, ["code": 1, "search": search])
                case "/discover/describe/status":
                    lock.lock()
                    let isFinished = finished
                    lock.unlock()
                    let search = isFinished
                        ? Test_DescribeSearchParsing.payload(status: ending, phase: ending, results: [])
                        : Test_DescribeSearchParsing.payload(results: [Test_DescribeSearchParsing.pendingRow(feedId: 42)])
                    return try respond(request, ["code": 1, "search": search])
                default:
                    XCTFail("Unexpected request \(request.url?.absoluteString ?? "")")
                    return try respond(request, ["code": -1])
                }
            }
            XCTAssertTrue(model.describeState.canStartSearch)

            model.startDescribeSearch(prompt: "film photography")
            XCTAssertFalse(model.describeState.canStartSearch, "Locked while the search starts")
            await waitUntil { model.describeState.search?.results.count == 1 }
            XCTAssertEqual(model.describeState.search?.isRunning, true)
            XCTAssertFalse(model.describeState.canStartSearch, "Locked while the search runs")

            finishSearch()
            await waitUntil { model.describeState.search?.isFinished == true }
            XCTAssertTrue(model.describeState.canStartSearch, "Unlocked once the search ends: \(ending)")
            model.stopDescribePolling()
        }
    }

    func test_unsavedWebResultPreviewsAndSubscribesByAddress() async throws {
        let model = makeModel()
        let address = "https://pixelenvy.example/feed.xml"
        var requests: [String] = []
        var linkedURL: String?
        var addBody = ""
        DescribeURLProtocol.handler = { [self] request in
            let body = String(data: DescribeURLProtocol.body(of: request) ?? Data(), encoding: .utf8) ?? ""
            requests.append("\(request.url?.absoluteString ?? "") \(body)")
            switch request.url?.path {
            case "/discover/link_popular_feed":
                let items = URLComponents(url: try XCTUnwrap(request.url), resolvingAgainstBaseURL: false)?.queryItems ?? []
                XCTAssertEqual(items.map(\.name), ["feed_url"])
                linkedURL = items.first?.value
                return try respond(request, ["code": 1, "feed_id": 9001])
            case "/reader/add_url":
                addBody = body
                return try respond(request, ["code": 1])
            default:
                XCTFail("Unexpected request \(request.url?.absoluteString ?? "")")
                return try respond(request, ["code": -1])
            }
        }
        let result = try XCTUnwrap(DescribeResult(dict: Test_DescribeSearchParsing.unsavedWebRow()))

        let resolved = await model.resolvePreviewFeed(result.feed)
        XCTAssertEqual(linkedURL, address, "An unsaved feed is linked by its address before it can be previewed")
        XCTAssertEqual(resolved?.id, "9001")
        XCTAssertEqual(resolved?.rawFeedDict["id"] as? Int, 9001)
        XCTAssertEqual(resolved?.feedTitle, "Pixel Envy")

        model.addFeed(url: result.feed.feedAddress)
        await waitUntil { model.addedSuccess }
        XCTAssertTrue(model.addedSuccess)
        XCTAssertTrue(model.addedFeedURLs.contains(address), "The card shows as subscribed by its address")
        let addItems = URLComponents(string: "?\(addBody)")?.queryItems ?? []
        XCTAssertEqual(addItems.first { $0.name == "url" }?.value, address)
        XCTAssertEqual(requests.count, 2)
        XCTAssertFalse(requests.contains { $0.contains("-1") || $0.contains("feed_id") }, "The row key is never sent: \(requests)")
    }

    // DescribeSearchTests.swift: free and plain Premium accounts are refused with the upgrade offer, and the tab shows
    // the server's own words for it.
    func test_freeAccountsSeeTheUpgradeStateInsteadOfAnError() async throws {
        let refusal = "Describing the feeds you want is a Premium Archive feature. Upgrade to search by description."
        for tier in ["free", "premium"] {
            let model = makeModel()
            DescribeURLProtocol.handler = { [self] request in
                try respond(request, ["code": -1, "message": refusal, "upgrade": true,
                                      "usage": ["tier": tier, "limit": 0, "used": 0, "remaining": 0, "resets_in": NSNull()]])
            }

            model.startDescribeSearch(prompt: "indie game developers")
            await waitUntil { !model.describeState.isStarting }

            XCTAssertEqual(model.describeState.upgradeMessage, refusal, tier)
            XCTAssertTrue(model.describeState.showsUpgrade, tier)
            XCTAssertNil(model.describeState.errorMessage, tier)
            XCTAssertNil(model.describeState.search, tier)
            XCTAssertTrue(model.describeState.usage?.isLocked == true, tier)
        }
    }

    // DescribeSearchTests.swift: a reader who has used the day's searches is told so by the server when the next one is
    // refused; the tab shows that message, since it shows no count of its own.
    func test_spentAllowanceShowsTheServersRefusal() async throws {
        let refusal = "You've used all 10 Describe searches today. Your limit resets in 5 hours."
        let model = makeModel()
        DescribeURLProtocol.handler = { [self] request in
            try respond(request, ["code": -1, "message": refusal,
                                  "usage": ["tier": "archive", "limit": 10, "used": 10, "remaining": 0, "resets_in": "5 hours"]])
        }

        model.startDescribeSearch(prompt: "indie game developers")
        await waitUntil { !model.describeState.isStarting }

        XCTAssertEqual(model.describeState.errorMessage, refusal)
        XCTAssertFalse(model.describeState.showsUpgrade)
        XCTAssertNil(model.describeState.usage?.label)
    }

    // DescribeSearchTests.swift: the tab locks Find feeds while a search runs (DescribeTabState.canStartSearch), but the
    // server allows one search per user and has the last word. A second start it turns down must leave the running
    // search polling, or the tab shows it unfinished forever.
    func test_rejectedStartKeepsPollingTheRunningSearch() async throws {
        try await assertRunningSearchSurvivesSecondStart(failsInTransport: false)
    }

    func test_failedStartKeepsPollingTheRunningSearch() async throws {
        try await assertRunningSearchSurvivesSecondStart(failsInTransport: true)
    }

    private func assertRunningSearchSurvivesSecondStart(failsInTransport: Bool) async throws {
        let model = makeModel()
        let rejection = "You already have a search running."
        var startCalls = 0
        var statusCalls = 0
        var workerFinished = false
        DescribeURLProtocol.handler = { [self] request in
            switch request.url?.path {
            case "/discover/describe/start":
                startCalls += 1
                if startCalls == 1 {
                    let search = Test_DescribeSearchParsing.payload(results: [Test_DescribeSearchParsing.pendingRow(feedId: 42)])
                    return try respond(request, ["code": 1, "search": search])
                }
                if failsInTransport { throw URLError(.notConnectedToInternet) }
                return try respond(request, ["code": -1, "message": rejection])
            case "/discover/describe/status":
                statusCalls += 1
                let search = workerFinished
                    ? Test_DescribeSearchParsing.payload(status: "complete", phase: "complete",
                                                         results: [Test_DescribeSearchParsing.judgedRow(feedId: 42)])
                    : Test_DescribeSearchParsing.payload(results: [Test_DescribeSearchParsing.pendingRow(feedId: 42)])
                return try respond(request, ["code": 1, "search": search])
            default:
                XCTFail("Unexpected request \(request.url?.absoluteString ?? "")")
                return try respond(request, ["code": -1])
            }
        }

        model.startDescribeSearch(prompt: "reviews of iOS App Store apps with lots of screenshots")
        await waitUntil { statusCalls >= 1 }
        XCTAssertEqual(model.describeState.search?.isRunning, true)

        model.startDescribeSearch(prompt: "indie game developers")
        await waitUntil { startCalls == 2 && !model.describeState.isStarting }
        XCTAssertEqual(startCalls, 2)
        if failsInTransport {
            XCTAssertNotNil(model.describeState.errorMessage, "The failure is still reported")
        } else {
            XCTAssertEqual(model.describeState.errorMessage, rejection, "The server's refusal is still shown")
        }
        XCTAssertEqual(model.describeState.search?.id, "6720f0c1c3b2a4d5e6f70001", "The running search stays on screen")

        workerFinished = true
        await waitUntil { model.describeState.search?.isFinished == true }
        XCTAssertEqual(model.describeState.search?.status, "complete", "The running search is still polled to completion")
        XCTAssertEqual(model.describeState.search?.results.first?.score, 9)
        XCTAssertEqual(model.describeState.history.first?.status, "complete")
        model.stopDescribePolling()
    }

    func test_historyLoadsReplaysAndDeletes() async throws {
        let model = makeModel()
        var history: [[String: Any]] = [
            ["id": "a1", "prompt": "older", "status": "complete", "phase": "complete", "created_date": "2026-11-01T09:00:00", "result_count": 3],
            ["id": "b2", "prompt": "oldest", "status": "error", "phase": "error", "created_date": "2026-10-30T09:00:00", "result_count": 0],
        ]
        DescribeURLProtocol.handler = { [self] request in
            switch request.url?.path {
            case "/discover/describe/history":
                return try respond(request, ["code": 1, "searches": history,
                                             "usage": ["tier": "pro", "limit": 10, "used": 0, "remaining": 10]])
            case "/discover/describe/status":
                var search = Test_DescribeSearchParsing.payload(status: "complete", phase: "complete",
                                                                results: [Test_DescribeSearchParsing.judgedRow()])
                search["id"] = "a1"
                search["prompt"] = "older"
                return try respond(request, ["code": 1, "search": search])
            case "/discover/describe/delete":
                let body = String(data: DescribeURLProtocol.body(of: request) ?? Data(), encoding: .utf8) ?? ""
                XCTAssertEqual(body, "search_id=a1")
                history.removeAll { ($0["id"] as? String) == "a1" }
                return try respond(request, ["code": 1, "searches": history])
            default:
                XCTFail("Unexpected request \(request.url?.absoluteString ?? "")")
                return try respond(request, ["code": -1])
            }
        }

        model.onTabSelected(.describe)
        await waitUntil { model.describeState.isHistoryLoaded }
        XCTAssertEqual(model.describeState.history.map(\.id), ["a1", "b2"])
        XCTAssertEqual(model.describeState.usage?.limit, 10)
        XCTAssertNil(model.describeState.usage?.label)

        model.openDescribeSearch(id: "a1")
        XCTAssertTrue(model.describeState.isOpening)
        await waitUntil { model.describeState.search != nil }
        XCTAssertFalse(model.describeState.isOpening)
        XCTAssertEqual(model.describeState.search?.id, "a1")
        XCTAssertEqual(model.describeState.prompt, "older")
        XCTAssertEqual(model.describeState.search?.results.map(\.feedId), [42])

        model.deleteDescribeSearch(id: "a1")
        await waitUntil { model.describeState.history.map(\.id) == ["b2"] }
        XCTAssertNil(model.describeState.search, "Deleting the open search starts a new one")
        XCTAssertEqual(model.describeState.prompt, "")
        XCTAssertTrue(model.describeState.deletingSearchIDs.isEmpty)
    }
}

private final class DescribeTestEnvironment: AddSiteViewModelAppEnvironment {
    var url: String? { "https://example.com" }
    var dictFoldersArray: Any? { ["Tech"] }
}

private final class DescribeURLProtocol: URLProtocol {
    static var handler: ((URLRequest) throws -> (HTTPURLResponse, Data))?

    static func body(of request: URLRequest) -> Data? {
        if let body = request.httpBody { return body }
        guard let stream = request.httpBodyStream else { return nil }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 1024)
        while stream.hasBytesAvailable {
            let read = stream.read(&buffer, maxLength: buffer.count)
            guard read > 0 else { break }
            data.append(buffer, count: read)
        }
        return data
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let handler = Self.handler else {
            client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
            return
        }
        do {
            let (response, data) = try handler(request)
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}
}
