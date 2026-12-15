import XCTest

@testable import NewsBlur

/// Runs scheduled work by hand, so count batching can be checked without waiting on real timers.
@MainActor private final class ManualScheduler {
    var now = Date(timeIntervalSince1970: 1_000_000)
    private var tasks: [(id: Int, fireDate: Date, work: () -> Void)] = []
    private var nextId = 0

    func schedule(_ delay: TimeInterval, _ work: @escaping () -> Void) -> () -> Void {
        nextId += 1
        let id = nextId
        tasks.append((id, now.addingTimeInterval(delay), work))
        return { [weak self] in self?.tasks.removeAll { $0.id == id } }
    }

    func advance(by seconds: TimeInterval) {
        let target = now.addingTimeInterval(seconds)
        while let next = tasks.filter({ $0.fireDate <= target }).min(by: { $0.fireDate < $1.fireDate }) {
            tasks.removeAll { $0.id == next.id }
            now = next.fireDate
            next.work()
        }
        now = target
    }
}

@MainActor final class Test_RealtimeUpdates: XCTestCase {
    // node/unread_counts.coffee emits (channel, message). Handing handlers only the first argument, as Ask AI's
    // handlers expect, would drop every story:read and feed: message.
    func test_realtimeHandlersGetChannelAndMessageWhileAskAIStillGetsItsPayload() async {
        let socket = NewsBlurSocketClient(serverURLProvider: { nil })
        let userUpdate = expectation(description: "user:update arguments")
        let askAIChunk = expectation(description: "ask_ai:chunk payload")
        var arguments: [Any] = []
        var chunk: [String: Any]?
        socket.subscribeArguments(event: "user:update") { received in
            arguments = received
            userUpdate.fulfill()
        }
        socket.subscribe(event: "ask_ai:chunk") { payload in
            chunk = payload as? [String: Any]
            askAIChunk.fulfill()
        }

        socket.receive(frame: #"42["user:update","samuel","story:read:42:a1b2c3"]"#)
        socket.receive(frame: #"42["ask_ai:chunk",{"chunk":"Hello"}]"#)

        await fulfillment(of: [userUpdate, askAIChunk], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertEqual(arguments as? [String], ["samuel", "story:read:42:a1b2c3"])
        XCTAssertEqual(chunk?["chunk"] as? String, "Hello")
    }

    // Story hashes contain a colon, apps/analyzer/views.py joins feed ids with commas, and blurblog counts are
    // filed under social:<id>. Splitting any of these wrong flips the wrong story or refreshes the wrong feed.
    func test_userMessagesKeepWholeHashesAndEveryFeedId() {
        XCTAssertEqual(RealtimeUserMessage("story:read:42:a1b2c3"), .storyRead(hash: "42:a1b2c3"))
        XCTAssertEqual(RealtimeUserMessage("story:unread:42:a1b2c3"), .storyUnread(hash: "42:a1b2c3"))
        XCTAssertEqual(RealtimeUserMessage("story:starred:42:a1b2c3"), .starred(hash: "42:a1b2c3"))
        XCTAssertEqual(RealtimeUserMessage("feed:12,34,56"), .feedCounts(feedIds: ["12", "34", "56"]))
        XCTAssertEqual(RealtimeUserMessage("social:99"), .socialCounts(feedId: "social:99"))
        XCTAssertEqual(RealtimeUserMessage("reload:feeds"), .reloadFeeds)
        XCTAssertEqual(RealtimeUserMessage("notification:42:a1b2c3,A title"), .ignored)
    }

    // A burst of reads elsewhere must cost one request, not one per feed.
    func test_countRefreshesDueTogetherShareOneRequest() {
        let scheduler = ManualScheduler()
        var requests: [[String]] = []
        let queue = RealtimeCountRefreshQueue(now: { scheduler.now }, schedule: scheduler.schedule) { requests.append($0) }

        queue.enqueue(["12"], delay: 1)
        queue.enqueue(["34"], delay: 1.5)
        queue.enqueue(["56"], delay: 30)
        scheduler.advance(by: 1)
        XCTAssertEqual(requests, [["12", "34"]])

        scheduler.advance(by: 30)
        XCTAssertEqual(requests, [["12", "34"], ["56"]])
    }

    // A popular feed's long subscriber delay must not postpone a refresh the user's own read already asked for.
    func test_feedAskedForAgainKeepsItsEarlierTime() {
        let scheduler = ManualScheduler()
        var requests: [[String]] = []
        let queue = RealtimeCountRefreshQueue(now: { scheduler.now }, schedule: scheduler.schedule) { requests.append($0) }

        queue.enqueue(["12"], delay: 1)
        queue.enqueue(["12"], delay: 50)
        scheduler.advance(by: 1)

        XCTAssertEqual(requests, [["12"]])
        XCTAssertTrue(queue.pendingFeedIds.isEmpty)
    }

    // A reload:feeds after an OPML import can name hundreds of feeds, which must split under the URL limit.
    func test_largeRefreshSplitsIntoBoundedRequests() {
        let scheduler = ManualScheduler()
        var requests: [[String]] = []
        let queue = RealtimeCountRefreshQueue(now: { scheduler.now }, schedule: scheduler.schedule) { requests.append($0) }
        let feedIds = (1...250).map(String.init)

        queue.enqueue(feedIds, delay: 0)
        scheduler.advance(by: 0)

        XCTAssertTrue(requests.allSatisfy { $0.count <= RealtimeCountRefreshQueue.maximumFeedsPerRequest })
        XCTAssertEqual(Set(requests.flatMap { $0 }), Set(feedIds))
    }

    private func storyList(oldestFirst: Bool = false, unreadOnly: Bool = true, intelligence: Int = 0,
                           loadedLastPage: Bool = false) -> RealtimeStoryList {
        RealtimeStoryList(key: "feed:12", feedIds: ["12", "34"], oldestFirst: oldestFirst, unreadOnly: unreadOnly,
                          intelligence: intelligence, showHiddenStories: false, loadedLastPage: loadedLastPage)
    }

    // Fetching announcements the list can't use costs every client a request for nothing.
    func test_onlyAnnouncementsThatBelongAtTheListsEdgeAreFetched() {
        let now = Date(timeIntervalSince1970: 1_000_000)
        let listed: [TimeInterval] = [999_000, 998_000]
        func fetches(_ hash: String = "12:new", feedId: String = "12", timestamp: TimeInterval = 999_500,
                     list: RealtimeStoryList? = nil) -> Bool {
            RealtimeNewStories.shouldFetch(storyHash: hash, feedId: feedId, timestamp: timestamp, list: list ?? storyList(),
                                           knownHashes: ["12:old"], listedTimestamps: listed, now: now)
        }

        XCTAssertTrue(fetches())
        XCTAssertFalse(fetches(feedId: "78"), "a feed outside the open list")
        XCTAssertFalse(fetches("12:old"), "a story already listed")
        XCTAssertFalse(fetches(timestamp: 1_000_000 + 2 * 60 * 60), "dated hours ahead")
        XCTAssertFalse(fetches(timestamp: 997_000), "older than every loaded story; a later page brings it")
        XCTAssertFalse(fetches(list: storyList(oldestFirst: true)), "oldest first, before its last page loads")
        XCTAssertTrue(fetches(list: storyList(oldestFirst: true, loadedLastPage: true)))
    }

    // An unread list must not gain a story another device already read, and the stories join in the list's order.
    func test_fetchedStoriesJoinInListOrderWithoutReadOnesOrOtherFeeds() {
        let stories: [[String: Any]] = [
            ["story_hash": "12:a", "story_feed_id": 12, "story_timestamp": "100", "read_status": 0],
            ["story_hash": "34:b", "story_feed_id": 34, "story_timestamp": "300", "read_status": 0],
            ["story_hash": "12:c", "story_feed_id": 12, "story_timestamp": "200", "read_status": 1],
            ["story_hash": "78:d", "story_feed_id": 78, "story_timestamp": "400", "read_status": 0],
            ["story_hash": "12:e", "story_feed_id": 12, "story_timestamp": "250", "read_status": 0],
        ]

        let newestFirst = RealtimeNewStories.insertable(stories, list: storyList(), knownHashes: ["12:e"])
        XCTAssertEqual(newestFirst.compactMap { $0["story_hash"] as? String }, ["34:b", "12:a"])

        let everything = RealtimeNewStories.insertable(stories, list: storyList(oldestFirst: true, unreadOnly: false),
                                                       knownHashes: [])
        XCTAssertEqual(everything.compactMap { $0["story_hash"] as? String }, ["12:a", "12:c", "12:e", "34:b"])
    }

    // In Focus the pill must not promise stories the list hides.
    func test_pillCountsOnlyStoriesTheListShows() {
        let stories: [[String: Any]] = [
            ["story_hash": "12:liked", "intelligence": ["feed": 1, "author": 0, "tags": 0, "title": 0]],
            ["story_hash": "12:neutral", "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0]],
            ["story_hash": "12:disliked", "intelligence": ["feed": -1, "author": 0, "tags": 0, "title": 0]],
        ]

        XCTAssertEqual(RealtimeNewStories.visibleCount(stories, list: storyList(intelligence: 1)), 1)
        XCTAssertEqual(RealtimeNewStories.visibleCount(stories, list: storyList(intelligence: 0)), 2)
    }

    // A story the reader's classifiers hide (a disliked tag, author or title) must never arrive through the pill,
    // even at the All level or with hidden stories shown, which list hidden stories too: Sam's Android phone
    // offered two Hoodline stories his tag filters hide.
    func test_pillNeverOffersHiddenStories() {
        let stories: [[String: Any]] = [
            ["story_hash": "12:neutral", "story_feed_id": 12, "story_timestamp": "200", "read_status": 0,
             "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0]],
            ["story_hash": "12:hidden-by-tag", "story_feed_id": 12, "story_timestamp": "300", "read_status": 0,
             "intelligence": ["feed": 0, "author": 0, "tags": -1, "title": 0]],
        ]
        let showingHidden = RealtimeStoryList(key: "feed:12", feedIds: ["12"], oldestFirst: false, unreadOnly: true,
                                              intelligence: -1, showHiddenStories: true, loadedLastPage: false)

        XCTAssertEqual(RealtimeNewStories.visibleCount(stories, list: storyList(intelligence: -1)), 1)
        XCTAssertEqual(RealtimeNewStories.visibleCount(stories, list: showingHidden), 1)
        let inserted = RealtimeNewStories.insertable(stories, list: showingHidden, knownHashes: [])
        XCTAssertEqual(inserted.compactMap { $0["story_hash"] as? String }, ["12:neutral"])
    }

    // Stories the pill holds go where the reader is looking, the top of a newest-first list or the end of an
    // oldest-first one, even one published before stories already listed; a story already listed isn't listed twice.
    func test_insertedStoriesJoinTheListsNewEndWhateverTheirDates() {
        let collection = StoriesCollection()
        let newestFirst = collection.activeOrder != "oldest"
        func story(_ hash: String, _ timestamp: Int) -> [String: Any] {
            ["story_hash": hash, "story_feed_id": 12, "story_timestamp": "\(timestamp)", "read_status": 0,
             "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0]]
        }
        let loaded = [story("12:c", 300), story("12:b", 200), story("12:a", 100)]
        collection.setStories(newestFirst ? loaded : loaded.reversed())

        let inserted = collection.insertRealtimeStories([story("12:d", 250), story("12:b", 200), story("12:e", 400)])

        XCTAssertEqual(inserted, 2)
        let hashes = (collection.activeFeedStories ?? []).compactMap { ($0 as? [String: Any])?["story_hash"] as? String }
        let expected = ["12:e", "12:d", "12:c", "12:b", "12:a"]
        XCTAssertEqual(hashes, newestFirst ? expected : expected.reversed())
        XCTAssertEqual(Int(collection.storyCount), expected.count)
    }


    private func story(_ hash: String, _ timestamp: Int) -> [String: Any] {
        ["story_hash": hash, "story_feed_id": 12, "story_timestamp": "\(timestamp)", "read_status": 0,
         "intelligence": ["feed": 0, "author": 0, "tags": 0, "title": 0]]
    }

    private func hashes(_ stories: [[String: Any]]) -> [String] {
        stories.compactMap { $0["story_hash"] as? String }
    }

    // A list left open overnight must stop fetching once the pill holds 20, yet still count what arrives after.
    func test_pillStopsFetchingAtTheCapButKeepsCounting() {
        var buffer = RealtimeNewStoryBuffer()
        let list = storyList(unreadOnly: true)
        var fetched = 0
        for index in 0..<(RealtimeNewStories.prefetchCap + 5) where buffer.announce("12:s\(index)", list: list) {
            fetched += 1
        }
        XCTAssertEqual(fetched, RealtimeNewStories.prefetchCap)
        let pending = buffer.takePending(limit: 100)
        _ = buffer.addFetched(pending.enumerated().map { story($1, 1000 + $0) }, userProfiles: [], list: list,
                              listedHashes: [])

        XCTAssertEqual(buffer.pillCount(list: list), RealtimeNewStories.prefetchCap + 5)
        XCTAssertTrue(buffer.needsNewestPage(list: list), "anything unfetched shows the newest stories instead")
        XCTAssertFalse(buffer.announce("12:more", list: list))
    }

    // A story read elsewhere must leave the count whether it was fetched or only counted.
    func test_storiesReadElsewhereLeaveThePillCount() {
        var buffer = RealtimeNewStoryBuffer()
        let list = storyList(unreadOnly: true)
        for index in 0...RealtimeNewStories.prefetchCap { _ = buffer.announce("12:s\(index)", list: list) }
        _ = buffer.addFetched([story("12:s0", 100)], userProfiles: [], list: list, listedHashes: [])
        let before = buffer.pillCount(list: list)

        buffer.setReadState(storyHash: "12:s0", read: true, list: list)
        buffer.setReadState(storyHash: "12:s\(RealtimeNewStories.prefetchCap)", read: true, list: list)

        XCTAssertEqual(buffer.pillCount(list: list), before - 2)
    }

    // A few stories under the cap go straight in; only an overflow shows the newest stories instead.
    func test_fewStoriesInsertDirectly() {
        var buffer = RealtimeNewStoryBuffer()
        let list = storyList(unreadOnly: true)
        _ = buffer.announce("12:a", list: list)
        _ = buffer.addFetched([story("12:a", 100)], userProfiles: [], list: list, listedHashes: [])
        XCTAssertFalse(buffer.needsNewestPage(list: list))
    }

    // Past the cap a tap shows the 20 newest-dated waiting stories, fetched or only counted: a newer arrival takes the
    // place of the oldest one kept, and an older one is left out. An oldest-first list takes the oldest instead.
    func test_tapPastTheCapPicksTheNewestDatedWaitingStories() {
        let list = storyList(unreadOnly: true)
        let cap = RealtimeNewStories.prefetchCap
        var buffer = RealtimeNewStoryBuffer()
        for index in 0..<cap { _ = buffer.announce("12:f\(index)", timestamp: TimeInterval(1_000 + index), list: list) }
        _ = buffer.addFetched((0..<cap).map { story("12:f\($0)", 1_000 + $0) }, userProfiles: [], list: list,
                              listedHashes: [], requested: buffer.takePending(limit: 100))
        _ = buffer.announce("12:older", timestamp: 500, list: list)
        _ = buffer.announce("12:newer", timestamp: 2_000, list: list)

        let newest = buffer.newestWaiting(limit: cap, oldestFirst: false)
        XCTAssertEqual(newest.unfetchedHashes, ["12:newer"])
        XCTAssertEqual(Set(hashes(newest.fetched)), Set((1..<cap).map { "12:f\($0)" }), "12:f0 was the oldest kept")

        let oldest = buffer.newestWaiting(limit: cap, oldestFirst: true)
        XCTAssertEqual(oldest.unfetchedHashes, ["12:older"])
        XCTAssertFalse(hashes(oldest.fetched).contains("12:f\(cap - 1)"))
    }

    /// Announces a story and, when the buffer fetches it, lands it at once, as a fetch that answers immediately would.
    private func announceAndLand(_ buffer: inout RealtimeNewStoryBuffer, _ hash: String, _ timestamp: Int,
                                 list: RealtimeStoryList) -> Bool {
        let fetches = buffer.announce(hash, timestamp: TimeInterval(timestamp), list: list)
        landPending(&buffer, list: list, timestamps: [hash: timestamp])
        return fetches
    }

    private func landPending(_ buffer: inout RealtimeNewStoryBuffer, list: RealtimeStoryList, timestamps: [String: Int]) {
        let requested = buffer.takePending(limit: 100)
        guard !requested.isEmpty else { return }
        _ = buffer.addFetched(requested.map { story($0, timestamps[$0] ?? 0) }, userProfiles: [], list: list,
                              listedHashes: [], requested: requested)
    }

    // Sam: past the cap the pill always holds the 20 a tap shows, loaded, so the tap doesn't wait on the network. A list
    // left open hears 25 stories, each newer than the last: the 20 newest end up loaded and the 5 oldest only counted.
    func test_pastTheCapTheNewestStoriesStayLoadedAndOlderOnesAreCounted() {
        let list = storyList(unreadOnly: true)
        let cap = RealtimeNewStories.prefetchCap
        var buffer = RealtimeNewStoryBuffer()
        for index in 0..<(cap + 5) { _ = announceAndLand(&buffer, "12:s\(index)", 1_000 + index, list: list) }

        XCTAssertEqual(Set(hashes(buffer.stories)), Set((5..<(cap + 5)).map { "12:s\($0)" }))
        XCTAssertEqual(Set(buffer.unfetchedHashes), Set((0..<5).map { "12:s\($0)" }))
        XCTAssertEqual(buffer.pillCount(list: list), cap + 5)
        XCTAssertTrue(buffer.needsNewestPage(list: list))
        XCTAssertEqual(buffer.newestWaiting(limit: cap, oldestFirst: false).unfetchedHashes, [],
                       "the tap shows the loaded 20 without fetching a story")
    }

    // A story newer than the 20 held is fetched right away, and once it lands the oldest of them drops to a count.
    func test_newerArrivalPastTheCapIsFetchedAndEvictsTheOldest() {
        let list = storyList(unreadOnly: true)
        let cap = RealtimeNewStories.prefetchCap
        var buffer = RealtimeNewStoryBuffer()
        for index in 0..<cap { _ = announceAndLand(&buffer, "12:s\(index)", 1_000 + index, list: list) }

        XCTAssertTrue(buffer.announce("12:newer", timestamp: 2_000, list: list), "the newer story is fetched")
        XCTAssertEqual(buffer.stories.count, cap, "the oldest stays loaded until the newer one lands")
        landPending(&buffer, list: list, timestamps: ["12:newer": 2_000])

        XCTAssertTrue(hashes(buffer.stories).contains("12:newer"))
        XCTAssertFalse(hashes(buffer.stories).contains("12:s0"))
        XCTAssertEqual(buffer.stories.count, cap)
        XCTAssertEqual(buffer.unfetchedHashes, ["12:s0"])
        XCTAssertEqual(buffer.pillCount(list: list), cap + 1)
        XCTAssertEqual(buffer.newestWaiting(limit: cap, oldestFirst: false).unfetchedHashes, [])
    }

    // A story older than the 20 held isn't fetched, only counted.
    func test_olderArrivalPastTheCapIsOnlyCounted() {
        let list = storyList(unreadOnly: true)
        let cap = RealtimeNewStories.prefetchCap
        var buffer = RealtimeNewStoryBuffer()
        for index in 0..<cap { _ = announceAndLand(&buffer, "12:s\(index)", 1_000 + index, list: list) }

        XCTAssertFalse(buffer.announce("12:older", timestamp: 500, list: list))
        XCTAssertTrue(buffer.pendingHashes.isEmpty)
        XCTAssertEqual(Set(hashes(buffer.stories)), Set((0..<cap).map { "12:s\($0)" }))
        XCTAssertEqual(buffer.unfetchedHashes, ["12:older"])
        XCTAssertEqual(buffer.pillCount(list: list), cap + 1)
    }

    // A loaded story read on another device leaves an unread list's pill, and the newest of the counted stories is
    // fetched in its place so the tap still needs no fetch.
    func test_aLoadedStoryReadElsewhereIsRefilledFromTheCountedOnes() {
        let list = storyList(unreadOnly: true)
        let cap = RealtimeNewStories.prefetchCap
        var buffer = RealtimeNewStoryBuffer()
        for index in 0..<cap { _ = announceAndLand(&buffer, "12:s\(index)", 1_000 + index, list: list) }
        _ = buffer.announce("12:o600", timestamp: 600, list: list)
        _ = buffer.announce("12:o700", timestamp: 700, list: list)

        buffer.setReadState(storyHash: "12:s19", read: true, list: list)

        XCTAssertEqual(buffer.pendingHashes, ["12:o700"], "the newest counted story is fetched to refill")
        landPending(&buffer, list: list, timestamps: ["12:o700": 700])
        XCTAssertEqual(buffer.stories.count, cap)
        XCTAssertTrue(hashes(buffer.stories).contains("12:o700"))
        XCTAssertEqual(buffer.unfetchedHashes, ["12:o600"])
        XCTAssertEqual(buffer.newestWaiting(limit: cap, oldestFirst: false).unfetchedHashes, [])
    }

    // The tap shows the loaded newest stories at once, before the list's first page answers, and the first page joins
    // below them when it does.
    func test_tapPastTheCapShowsLoadedStoriesBeforeTheFirstPageAnswers() {
        let (controller, collection) = makeStreamController(stories: (0..<30).map { story("12:old\($0)", 100 - $0) })
        collection.feedPage = 4
        let newest = (0..<RealtimeNewStories.prefetchCap).map { story("12:new\($0)", 1_000 - $0) }
        let load = NewestStoriesLoad(fetched: newest, needsDetails: false, profiles: [], list: storyList())
        controller.newestStoriesLoad = load

        controller.completeNewestStories(load)
        XCTAssertEqual(hashes(collection.activeFeedStories as? [[String: Any]] ?? []), hashes(newest),
                       "the newest stories show without waiting for the first page")
        XCTAssertTrue(controller.pageFetching, "the list's paging waits for the first page")

        load.firstPage = ["stories": [story("12:new0", 1_000), story("12:old0", 100), story("12:page", 99)]]
        load.firstPageDone = true
        controller.completeNewestStories(load)
        XCTAssertEqual(hashes(collection.activeFeedStories as? [[String: Any]] ?? []),
                       hashes(newest) + ["12:old0", "12:page"])
        XCTAssertEqual(collection.feedPage, 1)
        XCTAssertFalse(controller.pageFetching)
        XCTAssertNil(controller.newestStoriesLoad)
    }

    // A story announced again, as the server does when a feed refetches, must count once.
    func test_repeatedAnnouncementsCountOnce() {
        let list = storyList()
        let now = Date().timeIntervalSince1970
        withNewStoriesSetting(nil) {
            let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
            for index in 0...RealtimeNewStories.prefetchCap {
                updates.receiveNewStory(storyHash: "12:s\(index)", feedId: "12", timestamp: now - Double(index),
                                        list: list, listedStories: [])
            }
            updates.receiveNewStory(storyHash: "12:s\(RealtimeNewStories.prefetchCap)", feedId: "12", timestamp: now,
                                    list: list, listedStories: [])
            updates.receiveNewStory(storyHash: "12:s0", feedId: "12", timestamp: now, list: list, listedStories: [])
            XCTAssertEqual(updates.newStoriesWaiting(for: list), RealtimeNewStories.prefetchCap + 1)
            updates.storyListDidReload()
        }
    }

    // The first scroll away from the pill starts a five-second countdown, and nothing the reader does next moves it:
    // scrolling toward the pill, stopping, or scrolling on.
    func test_firstScrollAwayTucksThePillAwayFiveSecondsLater() {
        var presence = NewStoriesPillPresence()
        XCTAssertNil(presence.scrolled(awayFromPill: false, at: 10), "scrolling toward the pill starts nothing")
        XCTAssertEqual(presence.scrolled(awayFromPill: true, at: 12), 12 + NewStoriesPillPresence.hideAfterScrollingAway)
        XCTAssertNil(presence.scrolled(awayFromPill: true, at: 13), "only the first scroll away starts the countdown")
        XCTAssertNil(presence.scrolled(awayFromPill: false, at: 14))

        XCTAssertFalse(presence.hideTimerFired(at: 16.9))
        XCTAssertTrue(presence.hideTimerFired(at: 17))
        XCTAssertTrue(presence.isHiddenByScrolling)
    }

    // A tucked-away pill stays away for three full minutes after it hides, even when the scroll that started the
    // countdown was the last one, and every later scroll restarts the wait.
    func test_tuckedAwayPillReturnsAfterThreeIdleMinutes() {
        var presence = NewStoriesPillPresence()
        let hide = NewStoriesPillPresence.hideAfterScrollingAway
        let idle = NewStoriesPillPresence.returnAfterIdle
        _ = presence.scrolled(awayFromPill: true, at: 0)
        _ = presence.hideTimerFired(at: hide)
        XCTAssertFalse(presence.shouldReturn(at: idle + 1), "three minutes from the last scroll, but not from hiding")
        XCTAssertTrue(presence.shouldReturn(at: hide + idle))

        // Scrolling toward the pill also restarts the wait, and doesn't start another countdown.
        XCTAssertNil(presence.scrolled(awayFromPill: false, at: 60))
        XCTAssertNil(presence.scrolled(awayFromPill: true, at: 60))
        XCTAssertFalse(presence.shouldReturn(at: hide + idle))
        XCTAssertTrue(presence.shouldReturn(at: 60 + idle))
    }

    // The inline row tops the list whenever stories wait, so the floating pill shows only while the row is off screen,
    // and stays away after scrolling dismissed it until the idle wait starts it over.
    func test_pillFloatsOnlyWhileTheRowIsOffScreenAndNotDismissed() {
        var presence = NewStoriesPillPresence()
        XCTAssertFalse(presence.showsPill(waiting: 3, rowOnScreen: true), "the row shows the stories already")
        XCTAssertTrue(presence.showsPill(waiting: 3, rowOnScreen: false))
        XCTAssertFalse(presence.showsPill(waiting: 0, rowOnScreen: false), "nothing waiting")

        _ = presence.scrolled(awayFromPill: true, at: 0)
        _ = presence.hideTimerFired(at: NewStoriesPillPresence.hideAfterScrollingAway)
        XCTAssertFalse(presence.showsPill(waiting: 3, rowOnScreen: false), "dismissed by scrolling")

        // The pill coming back after the idle wait starts its presence over.
        presence = NewStoriesPillPresence()
        XCTAssertTrue(presence.showsPill(waiting: 3, rowOnScreen: false))
    }

    // A Mac's mouse wheel and trackpad move the list without UIKit's tracking, dragging or decelerating flags; that
    // scrolling must count as scrolling away from the pill, or the pill never tucks away on the Mac.
    func test_scrollingWithoutTouchCountsTowardHidingThePill() {
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 320, height: 480))
        let scrollView = UIScrollView(frame: window.bounds)
        scrollView.contentSize = CGSize(width: 320, height: 4_000)
        window.addSubview(scrollView)
        window.isHidden = false
        defer { window.isHidden = true }
        var moves: [CGFloat] = []
        let watch = NewStoriesPillScrollWatch(scrollView: scrollView, filter: NewStoriesPillScrollFilter(contentSize: .zero),
                                              isListMovingItself: { false }, onReaderScroll: { moves.append($0) },
                                              onLost: {})

        scrollView.contentOffset.y = 40
        scrollView.contentOffset.y = 100
        XCTAssertEqual(moves, [40, 60])

        // The pill code's own scroll to the top isn't the reader's.
        watch.listScrollsItself(at: CACurrentMediaTime())
        scrollView.contentOffset.y = 0
        XCTAssertEqual(moves, [40, 60])
        watch.stop()
    }

    // Reloads, lazy layout and the pill's own scrolls move the list too; counting them would hide the pill while the
    // reader sits still.
    func test_listsOwnMovesDontCountAsScrolling() {
        var filter = NewStoriesPillScrollFilter(contentSize: CGSize(width: 320, height: 4_000))
        XCTAssertEqual(filter.readerScroll(from: 0, to: 30, contentSize: CGSize(width: 320, height: 4_000), at: 10), 30)
        XCTAssertNil(filter.readerScroll(from: 30, to: 90, contentSize: CGSize(width: 320, height: 4_600), at: 10.1),
                     "a move that comes with a new content size is layout")
        XCTAssertEqual(filter.readerScroll(from: 90, to: 120, contentSize: CGSize(width: 320, height: 4_600), at: 10.2), 30)

        filter.listScrollsItself(at: 20)
        XCTAssertNil(filter.readerScroll(from: 120, to: 0, contentSize: CGSize(width: 320, height: 4_600), at: 20.3))
        XCTAssertEqual(filter.readerScroll(from: 0, to: 25, contentSize: CGSize(width: 320, height: 4_600),
                                           at: 20 + NewStoriesPillScrollFilter.ownScrollGrace + 0.01), 25)
    }

    private func withNewStoriesSetting(_ enabled: Bool?, _ body: () -> Void) {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        if let enabled { defaults.set(enabled, forKey: RealtimeNewStories.settingKey) }
        else { defaults.removeObject(forKey: RealtimeNewStories.settingKey) }
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }
        body()
    }

    // With "Show new stories as they arrive" off, announcements must not be held for the pill or fetched; the
    // setting is on unless turned off.
    func test_newStoriesSettingOffIgnoresAnnouncements() {
        let list = storyList()
        let now = Date().timeIntervalSince1970
        withNewStoriesSetting(false) {
            let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
            updates.receiveNewStory(storyHash: "12:off", feedId: "12", timestamp: now, list: list, listedStories: [])
            XCTAssertEqual(updates.newStoriesWaiting(for: list), 0)
            XCTAssertFalse(updates.isNewStoryFetchScheduled)
        }
        withNewStoriesSetting(nil) {
            let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
            updates.receiveNewStory(storyHash: "12:on", feedId: "12", timestamp: now, list: list, listedStories: [])
            XCTAssertEqual(updates.newStoriesWaiting(for: list), 1)
            XCTAssertTrue(updates.isNewStoryFetchScheduled)
            updates.storyListDidReload()
        }
    }

    // Turning the setting off while stories wait must drop them and the fetch, not leave a pill to come back.
    func test_turningNewStoriesOffDropsWhatThePillHeld() {
        let list = storyList()
        withNewStoriesSetting(nil) {
            let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
            updates.receiveNewStory(storyHash: "12:waiting", feedId: "12", timestamp: Date().timeIntervalSince1970,
                                    list: list, listedStories: [])
            UserDefaults.standard.set(false, forKey: RealtimeNewStories.settingKey)
            updates.newStoriesSettingDidChange()
            XCTAssertEqual(updates.newStoriesWaiting(for: list), 0)
            XCTAssertFalse(updates.isNewStoryFetchScheduled)
        }
    }


    // /reader/river_stories?h= answers with a placeholder unread state. A story read on another device while it waited
    // to be fetched, or while the fetch was on its way, must not come back as unread: an unread list doesn't count it,
    // and a list of every story gets it as read.
    func test_storyReadElsewhereBeforeItsFetchLandsIsNotOfferedAsUnread() {
        let unreadList = storyList(unreadOnly: true)
        var buffer = RealtimeNewStoryBuffer()
        _ = buffer.announce("12:in-flight", list: unreadList)
        _ = buffer.announce("12:pending", list: unreadList)
        let firstFetch = buffer.takePending(limit: 1)
        buffer.setReadState(storyHash: "12:in-flight", read: true, list: unreadList)
        buffer.setReadState(storyHash: "12:pending", read: true, list: unreadList)
        _ = buffer.addFetched([story("12:in-flight", 100)], userProfiles: [], list: unreadList, listedHashes: [],
                              requested: firstFetch)
        let secondFetch = buffer.takePending(limit: 1)
        _ = buffer.addFetched([story("12:pending", 200)], userProfiles: [], list: unreadList, listedHashes: [],
                              requested: secondFetch)
        XCTAssertEqual(buffer.pillCount(list: unreadList), 0)

        let everyStory = storyList(unreadOnly: false)
        var all = RealtimeNewStoryBuffer()
        _ = all.announce("12:a", list: everyStory)
        let fetch = all.takePending(limit: 1)
        all.setReadState(storyHash: "12:a", read: true, list: everyStory)
        _ = all.addFetched([story("12:a", 100)], userProfiles: [], list: everyStory, listedHashes: [], requested: fetch)
        XCTAssertEqual(all.stories.first?["read_status"] as? Int, 1)
    }

    private func makeStreamController(stories: [[String: Any]]) -> (NewStoriesStreamTestController, StoriesCollection) {
        let app = NewsBlurAppDelegate()
        app.selectedIntelligence = 0
        app.recentlyReadStories = NSMutableDictionary()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.setStories(stories)
        app.storiesCollection = collection
        let controller = NewStoriesStreamTestController()
        controller.appDelegate = app
        controller.storiesCollection = collection
        return (controller, collection)
    }

    // Past the cap a newest-first list shows exactly the newest waiting stories, as if it had just opened: everything
    // loaded before is dropped, and the list's first page follows without the stories already shown.
    func test_tapPastTheCapShowsTheNewestStoriesAndPagesFromTheFirstPage() {
        let (controller, collection) = makeStreamController(stories: (0..<30).map { story("12:old\($0)", 100 - $0) })
        collection.feedPage = 4
        let newest = (0..<RealtimeNewStories.prefetchCap).map { story("12:new\($0)", 1_000 - $0) }
        let firstPage: [String: Any] = ["stories": [story("12:new0", 1_000), story("12:new1", 999), story("12:old0", 100),
                                                    story("12:page", 99)]]

        controller.replaceWithNewestStories(newest, firstPage: firstPage, profiles: [])

        XCTAssertEqual(hashes(collection.activeFeedStories as? [[String: Any]] ?? []),
                       hashes(newest) + ["12:old0", "12:page"])
        XCTAssertEqual(collection.feedPage, 1, "the list pages on from its second page")
        XCTAssertFalse(controller.pageFinished)
    }

    // A tap's stories load after the scroll to the top. If the reader opens another list meanwhile, which drops the
    // load as resetFeedDetail does, they must not land in the new list or move its paging.
    func test_newestStoriesForAListTheReaderLeftLandNowhere() {
        let (controller, collection) = makeStreamController(stories: [story("12:b", 200), story("12:a", 100)])
        collection.feedPage = 3
        let load = NewestStoriesLoad(fetched: [story("12:c", 300)], needsDetails: false, profiles: [], list: storyList())
        load.firstPageDone = true
        controller.newestStoriesLoad = load
        controller.cancelNewestStories()

        controller.completeNewestStories(load)
        XCTAssertEqual(hashes(collection.activeFeedStories as? [[String: Any]] ?? []), ["12:b", "12:a"])
        XCTAssertEqual(collection.feedPage, 3)

        controller.newestStoriesLoad = load
        controller.completeNewestStories(load)
        XCTAssertEqual(hashes(collection.activeFeedStories as? [[String: Any]] ?? []), ["12:c"],
                       "the list the reader is still in shows them")
    }

    // A folder opened while feed 2 had no unread stories leaves feed 2 out of the folder's feed list, yet the pill takes
    // feed 2's new stories. The list's fresh paging after a tap past the cap must ask for feed 2 too.
    func test_pagingAfterATapPastTheCapAsksForEveryFeedThePillTakesStoriesFrom() throws {
        let (controller, collection) = makeStreamController(stories: [story("12:a", 100)])
        let app = try XCTUnwrap(controller.appDelegate)
        app.dictFeeds = NSMutableDictionary(dictionary: ["1": ["id": 1, "active": 1], "2": ["id": 2, "active": 1]])
        app.dictFolders = ["Tech": [1, 2]]
        collection.isRiverView = true
        collection.activeFolder = "Tech"
        collection.activeFolderFeeds = [1]

        controller.showNewestStories(fetched: [story("1:a", 200)], unfetchedHashes: [], profiles: [],
                                     list: storyList())

        let url = try XCTUnwrap(controller.requestedURLs.first)
        XCTAssertTrue(url.contains("f=1&f=2"), url)
    }

    func test_subscriptionFeedIdsExcludesInactiveAndSortsSocialFeeds() {
        let app = NewsBlurAppDelegate()
        app.dictFeeds = NSMutableDictionary(dictionary: [
            "10": ["id": 10, "active": 1],
            "2": ["id": 2, "active": 1],
            "3": ["id": 3, "active": 0],
            "4": ["id": 4, "active": 1],
        ])
        app.dictInactiveFeeds = NSMutableDictionary(dictionary: [
            "4": ["id": 4, "active": 0],
        ])
        app.dictSocialFeeds = [
            "social:9": ["id": "social:9"],
            "social:1": ["id": "social:1"],
            "ignored": ["id": "ignored"],
        ]

        XCTAssertEqual(RealtimeUpdates.subscriptionFeedIds(app), ["10", "2", "social:1", "social:9"])
    }

    func test_loadedStoryUnreadStateTracksReadTransitionsInObjectiveC() {
        let app = NewsBlurAppDelegate()
        app.recentlyReadStories = NSMutableDictionary()
        app.unreadStoryHashes = NSMutableDictionary()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.setStories([
            ["story_hash": "1:unread", "read_status": 0, "story_feed_id": 1],
            ["story_hash": "1:read", "read_status": 1, "story_feed_id": 1],
        ])

        XCTAssertEqual(collection.loadedStoryUnreadState(forHash: "1:missing"), -1)
        XCTAssertEqual(collection.loadedStoryUnreadState(forHash: "1:unread"), 1)
        XCTAssertEqual(collection.loadedStoryUnreadState(forHash: "1:read"), 0)

        let unread = collection.activeFeedStory(withHash: "1:unread")!
        collection.markStoryRead(unread)
        XCTAssertEqual(collection.loadedStoryUnreadState(forHash: "1:unread"), 0)

        let nowRead = collection.activeFeedStory(withHash: "1:unread")!
        collection.markStoryUnread(nowRead)
        XCTAssertEqual(collection.loadedStoryUnreadState(forHash: "1:unread"), 1)
    }

    func test_remoteReadFollowedImmediatelyByUnreadKeepsHashInDatabase() throws {
        final class QueueRecordingDatabaseQueue: FMDatabaseQueue {
            let queueKey = DispatchSpecificKey<Bool>()
            private let lock = NSLock()
            private var recording = false
            private var callQueues: [Bool] = []

            func setRecording(_ enabled: Bool) {
                lock.lock()
                recording = enabled
                lock.unlock()
            }

            func recordedQueues() -> [Bool] {
                lock.lock()
                defer { lock.unlock() }
                return callQueues
            }

            private func recordQueue() {
                lock.lock()
                if recording {
                    callQueues.append(DispatchQueue.getSpecific(key: queueKey) == true)
                }
                lock.unlock()
            }

            func unrecordedInDatabase(_ block: @escaping (FMDatabase?) -> Void) {
                super.inDatabase(block)
            }

            override func inDatabase(_ block: ((FMDatabase?) -> Void)!) {
                recordQueue()
                super.inDatabase(block)
            }

            override func inTransaction(_ block: ((FMDatabase?, UnsafeMutablePointer<ObjCBool>?) -> Void)!) {
                recordQueue()
                super.inTransaction(block)
            }
        }

        let dbURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("nb-realtime-order-\(UUID().uuidString).sqlite")
        defer { try? FileManager.default.removeItem(at: dbURL) }
        let database = try XCTUnwrap(QueueRecordingDatabaseQueue(path: dbURL.path))
        defer { database.close() }

        let writerQueue = try XCTUnwrap(StoriesCollection.readStateDatabaseQueue())
        writerQueue.setSpecific(key: database.queueKey, value: true)
        defer { writerQueue.setSpecific(key: database.queueKey, value: nil) }

        database.inDatabase { db in
            db?.executeUpdate("CREATE TABLE stories (story_hash TEXT PRIMARY KEY, story_json TEXT)", withArgumentsIn: [])
            db?.executeUpdate("CREATE TABLE unread_hashes (story_hash TEXT, story_feed_id TEXT, story_timestamp INTEGER)", withArgumentsIn: [])
            db?.executeUpdate("CREATE TABLE unread_counts (feed_id TEXT PRIMARY KEY, ps INTEGER, nt INTEGER, ng INTEGER)", withArgumentsIn: [])
            db?.executeUpdate("CREATE TABLE audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, op TEXT, ts INTEGER)", withArgumentsIn: [])
            db?.executeUpdate("INSERT INTO unread_hashes (story_hash, story_feed_id, story_timestamp) VALUES (?, ?, ?)",
                              withArgumentsIn: ["1:race", "1", 100])
            db?.executeUpdate("INSERT INTO unread_counts (feed_id, ps, nt, ng) VALUES (?, ?, ?, ?)",
                              withArgumentsIn: ["1", 0, 0, 0])
            db?.executeUpdate("""
                CREATE TRIGGER log_unread_delete AFTER DELETE ON unread_hashes
                BEGIN INSERT INTO audit(op, ts) VALUES ('delete', OLD.story_timestamp); END
                """, withArgumentsIn: [])
            db?.executeUpdate("""
                CREATE TRIGGER log_unread_insert AFTER INSERT ON unread_hashes
                BEGIN INSERT INTO audit(op, ts) VALUES ('insert', NEW.story_timestamp); END
                """, withArgumentsIn: [])
        }

        let app = NewsBlurAppDelegate()
        app.database = database
        app.recentlyReadStories = NSMutableDictionary()
        app.unreadStoryHashes = NSMutableDictionary(dictionary: ["1:race": true])
        app.dictFeeds = NSMutableDictionary(dictionary: ["1": ["id": 1, "active": 1]])
        app.dictUnreadCounts = NSMutableDictionary(dictionary: ["1": ["ps": 0, "nt": 0, "ng": 0]])
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.setStories([])
        app.storiesCollection = collection

        let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
        database.setRecording(true)
        updates.applyRemoteReadState(storyHash: "1:race", read: true, appDelegate: app)
        let story: [AnyHashable: Any] = [
            "story_hash": "1:race",
            "story_feed_id": 1,
            "story_timestamp": 200,
            "read_status": 1,
            "intelligence": ["feed": 0, "title": 0, "tags": 0, "author": 0],
        ]
        collection.markStoryUnread(story, feed: ["id": 1])

        writerQueue.sync {}

        var ops: [String] = []
        var timestamps: [Int] = []
        database.unrecordedInDatabase { db in
            if let rs = db?.executeQuery("SELECT op FROM audit ORDER BY seq ASC", withArgumentsIn: []) {
                while rs.next() {
                    ops.append(rs.string(forColumnIndex: 0) ?? "")
                }
                rs.close()
            }
            if let rs = db?.executeQuery("SELECT story_timestamp FROM unread_hashes WHERE story_hash = ?", withArgumentsIn: ["1:race"]) {
                while rs.next() {
                    timestamps.append(Int(rs.int(forColumnIndex: 0)))
                }
                rs.close()
            }
        }
        database.setRecording(false)
        let recorded = database.recordedQueues()
        XCTAssertGreaterThanOrEqual(recorded.count, 2, "Expected both remote DELETE and local INSERT database calls to be recorded.")
        XCTAssertTrue(recorded.allSatisfy { $0 }, "All remote DELETE and local markStoryUnread INSERT calls must run on readStateDatabaseQueue.")
        XCTAssertEqual(ops, ["delete", "insert"], "Remote DELETE must execute before the subsequent markStoryUnread INSERT.")
        XCTAssertEqual(timestamps, [200], "Inserted unread hash must remain on disk with its new timestamp.")
    }

    func test_feedIdsOutsideOpenListFiltersFolderBatchUsingActiveMembership() {
        final class OpenListFeedDetail: FeedDetailViewController {
            let stubView = UIView()
            override var viewIfLoaded: UIView? { stubView }
        }
        final class OpenListAppDelegate: NewsBlurAppDelegate {
            var stubFeedDetail: FeedDetailViewController?
            override var feedDetailViewController: FeedDetailViewController? { stubFeedDetail }
        }

        let app = OpenListAppDelegate()
        app.isPremium = true
        app.dictFeeds = NSMutableDictionary(dictionary: [
            "1": ["id": 1, "active": 1],
            "2": ["id": 2, "active": 1],
            "3": ["id": 3, "active": 0],
            "9": ["id": 9, "active": 1],
        ])
        app.dictFolders = ["Tech": [1, 2, 3]]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.isRiverView = true
        collection.activeFolder = "Tech"
        app.storiesCollection = collection

        let window = UIWindow(frame: .zero)
        let feedDetail = OpenListFeedDetail()
        feedDetail.appDelegate = app
        feedDetail.storiesCollection = collection
        window.addSubview(feedDetail.stubView)
        defer { feedDetail.stubView.removeFromSuperview() }
        app.stubFeedDetail = feedDetail

        let updates = RealtimeUpdates(socket: NewsBlurSocketClient(serverURLProvider: { nil }))
        XCTAssertEqual(updates.feedIdsOutsideOpenList(["1"], appDelegate: app), [])
        XCTAssertEqual(updates.feedIdsOutsideOpenList(["3"], appDelegate: app), ["3"])
        XCTAssertEqual(updates.feedIdsOutsideOpenList(["9"], appDelegate: app), ["9"])
        XCTAssertEqual(
            updates.feedIdsOutsideOpenList(["1", "9", "2", "3", "social:5"], appDelegate: app),
            ["9", "3", "social:5"]
        )
    }

    // RealtimeUpdatesTests.swift: backgrounding on iOS must keep buffered pill stories and pause only
    // the debounce timer so a return can reconcile read state and merge newly arrived stories.
    func test_backgroundingPreservesBufferedNewStoriesAcrossReturn() {
        withNewStoriesSetting(nil) {
            let harness = CatchUpTestHarness(feedIds: ["12"], isRiver: false)
            defer { harness.tearDown() }
            harness.updates.feedListDidLoad()
            let list = harness.openList()
            harness.updates.receiveNewStory(storyHash: "12:waiting", feedId: "12",
                                            timestamp: harness.now.timeIntervalSince1970 - 10,
                                            list: list, listedStories: [])
            XCTAssertEqual(harness.updates.newStoriesWaiting(for: list), 1)
            XCTAssertTrue(harness.updates.isNewStoryFetchScheduled)

            harness.updates.applicationDidEnterBackground()

            XCTAssertEqual(harness.updates.newStoriesWaiting(for: list), 1,
                           "Backgrounding should keep buffered stories instead of calling clearNewStories()")
            #if !targetEnvironment(macCatalyst)
            XCTAssertFalse(harness.updates.isNewStoryFetchScheduled,
                           "Backgrounding should pause the scheduled fetch debounce timer")
            XCTAssertTrue(harness.updates.pendingCountCatchUp,
                          "Backgrounding must mark count catch-up even when the socket was not connected")
            XCTAssertTrue(harness.updates.pendingStoryListCatchUp,
                          "Backgrounding must mark open-story-list catch-up even when the socket was not connected")
            #endif
        }
    }

    // RealtimeUpdatesTests.swift: a recent Engine.IO ping keeps an open socket alive on activation, while
    // silence past pingInterval + staleActivityGrace or a stuck handshake triggers an immediate reconnect.
    func test_socketReconnectIfNeededKeepsFreshSocketAndReconnectsStaleOrStuckSocket() async {
        let clockLock = NSLock()
        var wallClock = Date(timeIntervalSince1970: 1_000_000)
        func readClock() -> Date {
            clockLock.lock()
            defer { clockLock.unlock() }
            return wallClock
        }
        func advanceClock(by seconds: TimeInterval) {
            clockLock.lock()
            wallClock = wallClock.addingTimeInterval(seconds)
            clockLock.unlock()
        }

        let firstConnect = expectation(description: "first websocket connect")
        let staleReconnect = expectation(description: "stale immediate reconnect")
        let stuckReconnect = expectation(description: "stuck handshake reconnect")
        var connectCount = 0

        let socket = NewsBlurSocketClient(
            serverURLProvider: { "https://newsblur.example" },
            nowProvider: readClock,
            webSocketConnector: { _, _ in
                connectCount += 1
                if connectCount == 1 { firstConnect.fulfill() }
                else if connectCount == 2 { staleReconnect.fulfill() }
                else if connectCount == 3 { stuckReconnect.fulfill() }
            }
        )

        let opened = expectation(description: "socket opened")
        let dropped = expectation(description: "stale socket notified disconnect")
        var connectionEvents: [Bool] = []
        socket.onConnectionChange = { connected in
            connectionEvents.append(connected)
            if connected { opened.fulfill() }
            else { dropped.fulfill() }
        }

        socket.connect(username: "samuel", feeds: ["12"])
        await fulfillment(of: [firstConnect], timeout: SimulatorTestTiming.realWorkTimeout)

        socket.receive(frame: #"0{"sid":"abc","pingInterval":30000,"pingTimeout":120000}"#)
        socket.receive(frame: "40")
        await fulfillment(of: [opened], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertTrue(socket.connected)

        // Engine.IO ping refreshes lastActivityDate; 40s later is still within 30s + 15s grace.
        advanceClock(by: 25)
        socket.receive(frame: "2")
        _ = socket.connected
        advanceClock(by: 40)
        socket.reconnectIfNeeded()
        XCTAssertTrue(socket.connected, "A socket within pingInterval + staleActivityGrace must stay open")
        XCTAssertEqual(connectCount, 1)
        XCTAssertEqual(connectionEvents, [true])

        // Crossing 30s + 15s grace tears down, emits disconnect, and reconnects with zero backoff.
        advanceClock(by: 6)
        socket.reconnectIfNeeded()
        await fulfillment(of: [dropped, staleReconnect], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertFalse(socket.connected)
        XCTAssertEqual(connectCount, 2)
        XCTAssertEqual(connectionEvents, [true, false])

        // A handshake that never receives Engine.IO open past stuckConnectingTimeout restarts immediately.
        advanceClock(by: NewsBlurSocketClient.stuckConnectingTimeout + 1)
        socket.reconnectIfNeeded()
        await fulfillment(of: [stuckReconnect], timeout: SimulatorTestTiming.realWorkTimeout)
        XCTAssertEqual(connectCount, 3)

        socket.disconnect()
    }

    // RealtimeUpdatesTests.swift: reloading the feed list refreshes feed counts but not the open story list,
    // so `feedListDidLoad()` must clear `needsCatchUp` without dropping `needsStoryListCatchUp`.
    func test_feedListDidLoadPreservesPendingStoryListCatchUp() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(feedIds: ["12"], isRiver: false)
        defer { harness.tearDown() }

        await harness.connectSocket()
        await harness.dropSocket()
        XCTAssertTrue(harness.updates.pendingCountCatchUp)
        XCTAssertTrue(harness.updates.pendingStoryListCatchUp)

        await harness.waitForConnect { harness.updates.feedListDidLoad() }
        XCTAssertFalse(harness.updates.pendingCountCatchUp)
        XCTAssertTrue(harness.updates.pendingStoryListCatchUp)

        await harness.completeSocketHandshake()
        XCTAssertEqual(harness.app.requests.map(\.path), ["/reader/unread_story_hashes"])
        XCTAssertEqual(harness.feedsController.refreshCount, 0)
    }

    // RealtimeUpdatesTests.swift: unread folder catch-up filters listed/older stories, prunes buffered reads
    // without false-pruning past a 500-hash feed cap, fetches only the top 20, defers pill updates until
    // river_stories verifies them, rejects hidden stories permanently, and limits overflow to > newestListed.
    func test_unreadFolderCatchUpFiltersPrunesRespectsCapAndDefersPillUntilVerified() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(
            feedIds: ["1", "2"],
            isRiver: true,
            folder: "Tech",
            listedStories: [
                story("1:listed", 2_100, feedId: 1),
                story("1:oldest", 1_000, feedId: 1),
            ]
        )
        defer { harness.tearDown() }
        harness.now = Date(timeIntervalSince1970: 10_000)

        // Seed three already-fetched buffered stories via an initial catch-up.
        await harness.connectSocket()
        await harness.reconnectSocket()
        let seedHashesRequest = harness.popRequest()
        XCTAssertEqual(seedHashesRequest?.path, "/reader/unread_story_hashes")
        seedHashesRequest?.succeed([
            "unread_feed_story_hashes": [
                "1": [["1:readElsewhere", 2_200]],
                "2": [["2:outsideCap", 1_500], ["2:insideCap", 1_800]],
            ],
        ])
        let seedStoriesRequest = harness.popRequest()
        seedStoriesRequest?.succeed([
            "stories": [
                story("1:readElsewhere", 2_200, feedId: 1),
                story("2:outsideCap", 1_500, feedId: 2),
                story("2:insideCap", 1_800, feedId: 2),
            ],
        ])
        let list = harness.openList()
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: list), 3)
        harness.pillUpdates.removeAll()

        // Build feed 2 with exactly 500 hashes from 1600..2100 skipping 1800 (`2:insideCap`).
        // `2:outsideCap` (1500) is older than minTs (1600), so it cannot be proven read.
        var feed2Entries: [[Any]] = []
        for ts in 1_600...2_100 where ts != 1_800 {
            feed2Entries.append(["2:cap\(ts)", ts])
        }
        XCTAssertEqual(feed2Entries.count, RealtimeUpdates.unreadHashesPerFeedLimit)

        var feed1Entries: [[Any]] = [
            ["1:listed", 2_100],
            ["1:olderPage2", 500],
            ["1:betweenOldAndNew", 1_500],
        ]
        for index in 1...25 {
            feed1Entries.append(["1:new\(index)", 3_000 + index])
        }

        harness.now = harness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await harness.reconnectSocket()

        let hashesRequest = harness.popRequest()
        XCTAssertEqual(hashesRequest?.path, "/reader/unread_story_hashes")
        XCTAssertEqual(hashesRequest?.parameters["feed_id"] as? [String], ["1", "2"])
        hashesRequest?.succeed([
            "unread_feed_story_hashes": [
                "1": feed1Entries,
                "2": feed2Entries,
            ],
        ])

        // Before river_stories responds, only the top 20 candidates are requested and neither overflow nor pill updates happen.
        let riverRequest = harness.popRequest()
        XCTAssertEqual(riverRequest?.path, "/reader/river_stories")
        let requestedHashes = riverRequest?.parameters["h"] as? [String] ?? []
        XCTAssertEqual(requestedHashes.count, RealtimeNewStories.prefetchCap)
        XCTAssertEqual(requestedHashes.first, "1:new25")
        XCTAssertEqual(requestedHashes.last, "1:new6")
        XCTAssertTrue(harness.pillUpdates.isEmpty, "Pill must wait until river_stories verifies candidates")
        XCTAssertTrue(harness.updates.bufferedUnfetchedHashes.isEmpty,
                      "Overflow must not be added before river_stories succeeds")
        XCTAssertEqual(hashes(harness.updates.bufferedNewStories), ["2:outsideCap"],
                       "readElsewhere and insideCap must be pruned while outsideCap stays")

        // 19 accepted + 1 hidden story (`1:new25`) rejected.
        var fetchedStories: [[String: Any]] = [
            story("1:new25", 3_025, feedId: 1, tagScore: -1),
        ]
        for index in 6...24 {
            fetchedStories.append(story("1:new\(index)", 3_000 + index, feedId: 1))
        }
        riverRequest?.succeed(["stories": fetchedStories])

        XCTAssertEqual(harness.updates.bufferedNewStories.count, RealtimeNewStories.prefetchCap)
        XCTAssertTrue(hashes(harness.updates.bufferedNewStories).contains("2:outsideCap"))
        XCTAssertFalse(hashes(harness.updates.bufferedNewStories).contains("1:new25"))
        XCTAssertEqual(Set(harness.updates.bufferedUnfetchedHashes),
                       Set((1...5).map { "1:new\($0)" }),
                       "Only candidates strictly newer than newestListed (2100) enter overflow")
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: list), 25)
        XCTAssertEqual(harness.pillUpdates.map(\.count), [25])

        // A later catch-up must not re-fetch the rejected hidden story `1:new25`.
        harness.now = harness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await harness.reconnectSocket()
        let secondHashes = harness.popRequest()
        secondHashes?.succeed([
            "unread_feed_story_hashes": [
                "1": [["1:new25", 3_025]],
            ],
        ])
        XCTAssertNil(harness.app.requests.first { $0.path == "/reader/river_stories" },
                     "Rejected hidden catch-up hash must not be re-fetched")
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: list), 0,
                       "Pruning all remaining buffered stories hides the pill without calling river_stories")
    }

    // RealtimeUpdatesTests.swift: a single feed with zero new unread stories must not hit river_stories,
    // and keeps the pill hidden.
    func test_singleFeedCatchUpWithNoNewStoriesSkipsRiverStoriesAndHidesPill() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(
            feedIds: ["12"],
            isRiver: false,
            listedStories: [story("12:listed", 1_000, feedId: 12)]
        )
        defer { harness.tearDown() }
        harness.now = Date(timeIntervalSince1970: 10_000)

        await harness.connectSocket()
        await harness.reconnectSocket()

        let hashesRequest = harness.popRequest()
        XCTAssertEqual(hashesRequest?.path, "/reader/unread_story_hashes")
        XCTAssertEqual(hashesRequest?.parameters["feed_id"] as? [String], ["12"])
        hashesRequest?.succeed([
            "unread_feed_story_hashes": ["12": [["12:listed", 1_000]]],
        ])

        XCTAssertTrue(harness.app.requests.isEmpty, "Zero new candidates must not call /reader/river_stories")
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: harness.openList()), 0)
        XCTAssertEqual(harness.pillUpdates.map(\.count), [0])
    }

    // RealtimeUpdatesTests.swift: Focus mode must never add unverified neutral unreads to overflow,
    // keeping the pill hidden when all 25 candidates are neutral and showing 1 when one is Focus.
    func test_focusCatchUpShowsNoPillForNeutralUnreadsAndCountsOnlyFocusStories() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(
            feedIds: ["12"],
            isRiver: true,
            folder: "Tech",
            intelligence: 1,
            listedStories: [story("12:listed", 1_000, feedId: 12, feedScore: 1)]
        )
        defer { harness.tearDown() }
        harness.now = Date(timeIntervalSince1970: 10_000)

        let neutralEntries: [[Any]] = (1...25).map { ["12:n\($0)", 2_000 + $0] }
        await harness.connectSocket()
        await harness.reconnectSocket()

        harness.popRequest()?.succeed(["unread_feed_story_hashes": ["12": neutralEntries]])
        let firstRiver = harness.popRequest()
        let firstRequested = firstRiver?.parameters["h"] as? [String] ?? []
        XCTAssertEqual(firstRequested.count, RealtimeNewStories.prefetchCap)
        firstRiver?.succeed([
            "stories": firstRequested.enumerated().map { story($1, 2_025 - $0, feedId: 12, feedScore: 0) },
        ])

        let list = harness.openList()
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: list), 0)
        XCTAssertTrue(harness.updates.bufferedUnfetchedHashes.isEmpty)
        XCTAssertTrue(harness.pillUpdates.allSatisfy { $0.count == 0 })

        harness.now = harness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await harness.reconnectSocket()
        harness.popRequest()?.succeed([
            "unread_feed_story_hashes": ["12": neutralEntries + [["12:focus", 3_000]]],
        ])
        let secondRiver = harness.popRequest()
        secondRiver?.succeed([
            "stories": [
                story("12:focus", 3_000, feedId: 12, feedScore: 1),
                story("12:n5", 2_005, feedId: 12, feedScore: 0),
            ],
        ])

        XCTAssertEqual(harness.updates.newStoriesPillCount(for: list), 1)
        XCTAssertTrue(harness.updates.bufferedUnfetchedHashes.isEmpty)
        XCTAssertEqual(harness.pillUpdates.last?.count, 1)
    }

    // RealtimeUpdatesTests.swift: All view catch-up pulls latest page with dashboard=true, accepts newly
    // arrived read stories, syncs read state on buffered stories, and rejects negative-score stories.
    func test_allViewCatchUpIncludesReadStoriesUpdatesBufferedReadStateAndSendsDashboard() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(
            feedIds: ["1", "2"],
            isRiver: true,
            folder: "Tech",
            readFilter: "all",
            listedStories: [story("1:listed", 1_000, feedId: 1)]
        )
        defer { harness.tearDown() }
        harness.now = Date(timeIntervalSince1970: 10_000)

        // Seed an unread buffered story `1:buf`.
        await harness.connectSocket()
        await harness.reconnectSocket()
        let seed = harness.popRequest()
        XCTAssertEqual(seed?.method, "GET")
        XCTAssertEqual(seed?.path, "/reader/river_stories")
        XCTAssertEqual(seed?.parameters["dashboard"] as? String, "true")
        XCTAssertEqual(seed?.parameters["read_filter"] as? String, "all")
        XCTAssertEqual(seed?.parameters["feeds"] as? [String], ["1", "2"])
        XCTAssertNil(seed?.parameters["f[]"])
        seed?.succeed(["stories": [story("1:buf", 2_000, feedId: 1, readStatus: 0)]])
        XCTAssertEqual(harness.updates.bufferedNewStories.first?["read_status"] as? Int, 0)

        // Next catch-up marks `1:buf` read, adds a newly arrived read story, and excludes a hidden one.
        harness.now = harness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await harness.reconnectSocket()
        let catchUp = harness.popRequest()
        catchUp?.succeed([
            "stories": [
                story("1:hidden", 2_200, feedId: 1, readStatus: 0, tagScore: -1),
                story("1:newRead", 2_100, feedId: 1, readStatus: 1),
                story("1:buf", 2_000, feedId: 1, readStatus: 1),
            ],
        ])

        XCTAssertEqual(hashes(harness.updates.bufferedNewStories), ["1:newRead", "1:buf"])
        let buf = harness.updates.bufferedNewStories.first { $0["story_hash"] as? String == "1:buf" }
        XCTAssertEqual(buf?["read_status"] as? Int, 1)
        XCTAssertEqual(harness.updates.newStoriesPillCount(for: harness.openList()), 2)

        // Large folders (> 100 feeds) POST /reader/river_stories, "everything" omits "feeds",
        // and non-premium single feeds use /reader/feed/<id>.
        let largeFeedIds = (1...105).map(String.init)
        let largeHarness = CatchUpTestHarness(feedIds: largeFeedIds, isRiver: true, folder: "Big", readFilter: "all")
        defer { largeHarness.tearDown() }
        largeHarness.updates.catchUpOpenStoryList()
        let largeRequest = largeHarness.popRequest()
        XCTAssertEqual(largeRequest?.method, "POST")
        XCTAssertEqual(largeRequest?.path, "/reader/river_stories")
        XCTAssertEqual(largeRequest?.parameters["dashboard"] as? String, "true")
        XCTAssertEqual((largeRequest?.parameters["feeds"] as? [String])?.count, 105)

        let everythingHarness = CatchUpTestHarness(feedIds: ["1", "2"], isRiver: true, folder: "everything", readFilter: "all")
        defer { everythingHarness.tearDown() }
        everythingHarness.updates.catchUpOpenStoryList()
        let everythingRequest = everythingHarness.popRequest()
        XCTAssertEqual(everythingRequest?.method, "GET")
        XCTAssertEqual(everythingRequest?.path, "/reader/river_stories")
        XCTAssertEqual(everythingRequest?.parameters["dashboard"] as? String, "true")
        XCTAssertNil(everythingRequest?.parameters["feeds"])

        let freeSingleHarness = CatchUpTestHarness(feedIds: ["12"], isRiver: false, readFilter: "all", isPremium: false)
        defer { freeSingleHarness.tearDown() }
        freeSingleHarness.updates.catchUpOpenStoryList()
        let freeSingleRequest = freeSingleHarness.popRequest()
        XCTAssertEqual(freeSingleRequest?.method, "GET")
        XCTAssertEqual(freeSingleRequest?.path, "/reader/feed/12")
        XCTAssertEqual(freeSingleRequest?.parameters["read_filter"] as? String, "all")
    }

    // RealtimeUpdatesTests.swift: 30s cooldown and the user preference both suppress catch-up requests,
    // and skipping due to cooldown still resumes pending announcements paused across backgrounding.
    func test_catchUpRespectsCooldownAndSettingAndResumesPausedPendingFetch() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        let harness = CatchUpTestHarness(feedIds: ["12"], isRiver: false)
        defer { harness.tearDown() }
        harness.now = Date(timeIntervalSince1970: 10_000)

        await harness.connectSocket()
        harness.updates.storyListDidReload()
        let list = harness.openList()

        harness.now = harness.now.addingTimeInterval(5)
        harness.updates.receiveNewStory(storyHash: "12:pending", feedId: "12",
                                        timestamp: harness.now.timeIntervalSince1970,
                                        list: list, listedStories: [])
        XCTAssertTrue(harness.updates.isNewStoryFetchScheduled)

        harness.now = harness.now.addingTimeInterval(1)
        harness.updates.applicationDidEnterBackground()
        #if !targetEnvironment(macCatalyst)
        await harness.waitUntil { !harness.updates.connected }
        XCTAssertFalse(harness.updates.isNewStoryFetchScheduled)
        #endif

        // Reconnect inside the 30s cooldown window: no unread_story_hashes, and paused pending fetch resumes.
        harness.now = harness.now.addingTimeInterval(10)
        #if !targetEnvironment(macCatalyst)
        await harness.waitForConnect { harness.updates.applicationWillEnterForeground() }
        await harness.completeSocketHandshake()
        #else
        await harness.reconnectSocket()
        #endif
        await harness.waitUntil {
            harness.app.requests.contains { $0.path == "/reader/river_stories" }
        }
        XCTAssertFalse(harness.app.requests.contains { $0.path == "/reader/unread_story_hashes" },
                       "Cooldown must suppress /reader/unread_story_hashes")
        let resumedFetch = harness.app.requests.first { $0.path == "/reader/river_stories" }
        XCTAssertEqual(resumedFetch?.parameters["h"] as? [String], ["12:pending"],
                       "Cooldown skip must resume pending announcements paused during backgrounding")
        harness.app.requests.removeAll()

        // Turning off "Show new stories as they arrive" suppresses catch-up even past cooldown.
        defaults.set(false, forKey: RealtimeNewStories.settingKey)
        harness.updates.newStoriesSettingDidChange()
        harness.now = harness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 10)
        await harness.reconnectSocket()
        XCTAssertTrue(harness.app.requests.isEmpty, "Disabled setting must suppress catch-up")
    }

    // RealtimeUpdatesTests.swift: capped 500-hash responses can split equal-timestamp stories across the page
    // boundary, so omitted hashes tied with minTimestamp (newest) or maxTimestamp (oldest) must stay buffered.
    func test_catchUpKeepsBufferedStoriesTiedAt500HashBoundaryInBothSortOrders() async {
        let defaults = UserDefaults.standard
        let previous = defaults.object(forKey: RealtimeNewStories.settingKey)
        defaults.removeObject(forKey: RealtimeNewStories.settingKey)
        defer { defaults.set(previous, forKey: RealtimeNewStories.settingKey) }

        // Newest-first: 500 entries in 1600...2099 omitting 1601 and duplicating boundary 1600.
        let newestHarness = CatchUpTestHarness(
            feedIds: ["2"],
            isRiver: false,
            order: "newest",
            listedStories: [story("2:listed", 1_000, feedId: 2)]
        )
        defer { newestHarness.tearDown() }
        newestHarness.now = Date(timeIntervalSince1970: 10_000)

        await newestHarness.connectSocket()
        await newestHarness.reconnectSocket()
        newestHarness.popRequest()?.succeed([
            "unread_feed_story_hashes": [
                "2": [["2:tiedAtMin", 1_600], ["2:insideMin", 1_601]],
            ],
        ])
        newestHarness.popRequest()?.succeed([
            "stories": [
                story("2:tiedAtMin", 1_600, feedId: 2),
                story("2:insideMin", 1_601, feedId: 2),
            ],
        ])
        XCTAssertEqual(hashes(newestHarness.updates.bufferedNewStories), ["2:insideMin", "2:tiedAtMin"])

        var newestEntries: [[Any]] = [["2:dupMin", 1_600]]
        for ts in 1_600...2_099 where ts != 1_601 {
            newestEntries.append(["2:n\(ts)", ts])
        }
        XCTAssertEqual(newestEntries.count, RealtimeUpdates.unreadHashesPerFeedLimit)

        newestHarness.now = newestHarness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await newestHarness.reconnectSocket()
        newestHarness.popRequest()?.succeed(["unread_feed_story_hashes": ["2": newestEntries]])
        XCTAssertEqual(hashes(newestHarness.updates.bufferedNewStories), ["2:tiedAtMin"],
                       "Newest-first catch-up must keep omitted hash tied at minTimestamp and prune strictly newer hash")

        // Oldest-first: 500 entries in 1600...2099 omitting 2098 and duplicating boundary 2099.
        let oldestHarness = CatchUpTestHarness(
            feedIds: ["2"],
            isRiver: false,
            order: "oldest",
            listedStories: [story("2:listed", 1_000, feedId: 2)]
        )
        defer { oldestHarness.tearDown() }
        oldestHarness.feedDetail.pageFinished = true
        oldestHarness.now = Date(timeIntervalSince1970: 10_000)

        await oldestHarness.connectSocket()
        await oldestHarness.reconnectSocket()
        oldestHarness.popRequest()?.succeed([
            "unread_feed_story_hashes": [
                "2": [["2:insideMax", 2_098], ["2:tiedAtMax", 2_099]],
            ],
        ])
        oldestHarness.popRequest()?.succeed([
            "stories": [
                story("2:insideMax", 2_098, feedId: 2),
                story("2:tiedAtMax", 2_099, feedId: 2),
            ],
        ])
        XCTAssertEqual(hashes(oldestHarness.updates.bufferedNewStories), ["2:insideMax", "2:tiedAtMax"])

        var oldestEntries: [[Any]] = [["2:dupMax", 2_099]]
        for ts in 1_600...2_099 where ts != 2_098 {
            oldestEntries.append(["2:o\(ts)", ts])
        }
        XCTAssertEqual(oldestEntries.count, RealtimeUpdates.unreadHashesPerFeedLimit)

        oldestHarness.now = oldestHarness.now.addingTimeInterval(RealtimeUpdates.storyCatchUpCooldown + 1)
        await oldestHarness.reconnectSocket()
        oldestHarness.popRequest()?.succeed(["unread_feed_story_hashes": ["2": oldestEntries]])
        XCTAssertEqual(hashes(oldestHarness.updates.bufferedNewStories), ["2:tiedAtMax"],
                       "Oldest-first catch-up must keep omitted hash tied at maxTimestamp and prune strictly older hash")
    }

    // RealtimeUpdatesTests.swift: realtime stories keep their image_urls from /reader/river_stories?h=, so
    // thumbnails must wait until the reader taps "N new stories" (saving bandwidth if they leave) and then be
    // handed to cacheImagesForStories: so every story list style displays them.
    func test_tappingNewStoriesPillCachesThumbnailsOnlyOnInsert() async {
        let harness = CatchUpTestHarness(feedIds: ["1"], isRiver: false,
                                         listedStories: [story("1:old", 100, feedId: 1)])
        harness.app.stubStoryPages = CatchUpTestHarness.StubStoryPagesViewController()
        defer { harness.tearDown() }

        await harness.connectSocket()
        let arrivingTs = Int(harness.now.timeIntervalSince1970)
        var arriving = story("1:newWithImg", arrivingTs, feedId: 1)
        arriving["image_urls"] = ["https://example.com/photo.jpg"]
        harness.socket.receive(frame: #"42["feed:story:new","1:story","1:newWithImg,\#(arrivingTs)"]"#)
        await harness.waitUntil { !harness.app.requests.isEmpty }
        harness.popRequest()?.succeed(["stories": [arriving]])

        XCTAssertEqual(hashes(harness.updates.bufferedNewStories), ["1:newWithImg"])
        XCTAssertTrue(harness.feedDetail.cachedImageStoryHashes.isEmpty,
                      "Buffering stories for the pill must not download thumbnails before the reader taps to insert them")

        harness.updates.insertBufferedStories()

        XCTAssertEqual(harness.feedDetail.cachedImageStoryHashes, ["1:newWithImg"],
                       "Tapping the new stories pill must kick off thumbnail caching for inserted realtime stories")
    }

    // Past the cap, both the newest stories that replace the list and the first page that joins below them
    // bypass renderStories:, so both must trigger cacheImagesForStories:.
    func test_tapPastTheCapCachesThumbnailsForNewestAndFirstPageStories() {
        let (controller, _) = makeStreamController(stories: [story("12:old", 100)])
        var newestStory = story("12:new0", 1_000)
        newestStory["image_urls"] = ["https://example.com/newest.jpg"]
        var firstPageStory = story("12:page0", 500)
        firstPageStory["image_urls"] = ["https://example.com/page.jpg"]

        controller.replaceWithNewestStories([newestStory], firstPage: nil, profiles: [])
        XCTAssertEqual(controller.cachedImageStoryHashes, ["12:new0"],
                       "Replacing the list with newest realtime stories must cache their thumbnails")

        controller.appendFirstPageBelowNewestStories(["stories": [newestStory, firstPageStory]])
        XCTAssertTrue(controller.cachedImageStoryHashes.contains("12:page0"),
                      "Appending the first page below newest realtime stories must cache its thumbnails")
    }

    private func story(_ hash: String, _ timestamp: Int, feedId: Int, readStatus: Int = 0,
                       feedScore: Int = 0, tagScore: Int = 0) -> [String: Any] {
        [
            "story_hash": hash,
            "story_feed_id": feedId,
            "story_timestamp": "\(timestamp)",
            "read_status": readStatus,
            "intelligence": ["feed": feedScore, "author": 0, "tags": tagScore, "title": 0],
        ]
    }
}

/// Captures GET/POST requests sent by RealtimeUpdates.swift during unit tests without hitting the network.
@MainActor private final class CatchUpTestHarness {
    final class RecordedRequest {
        let method: String
        let path: String
        let parameters: [String: Any]
        private let onSuccess: ((URLSessionDataTask?, Any?) -> Void)?
        private let onFailure: ((URLSessionDataTask?, Error?) -> Void)?

        init(method: String, url: String, parameters: Any?,
             success: ((URLSessionDataTask?, Any?) -> Void)?,
             failure: ((URLSessionDataTask?, Error?) -> Void)?) {
            self.method = method
            self.path = URLComponents(string: url)?.path ?? url
            self.parameters = parameters as? [String: Any] ?? [:]
            self.onSuccess = success
            self.onFailure = failure
        }

        func succeed(_ payload: [String: Any]) {
            onSuccess?(nil, payload)
        }
    }

    final class StubFeedDetail: FeedDetailViewController {
        let stubView = UIView()
        var cachedImageStoryHashes: [String] = []
        override var viewIfLoaded: UIView? { stubView }
        override var isLegacyTable: Bool { true }
        override func reloadTable() {}
        override func reloadImmediately() {}

        override func cacheImages(forStories stories: [Any]!) {
            let list = stories as? [[String: Any]] ?? []
            cachedImageStoryHashes.append(contentsOf: list.compactMap { $0["story_hash"] as? String })
        }
    }

    final class StubStoryPagesViewController: StoryPagesViewController {
        override func setNextPreviousButtons() {}
    }

    final class StubFeedsViewController: FeedsViewController {
        var refreshCount = 0
        override func refreshFeedList() {
            refreshCount += 1
        }
    }

    final class StubStoriesCollection: StoriesCollection {
        var stubOrder = "newest"
        var stubReadFilter = "unread"
        var stubActiveFeedId: String?
        override var activeOrder: String! { stubOrder }
        override var activeReadFilter: String! { stubReadFilter }
        override var activeFeedIdStr: String! { stubActiveFeedId ?? super.activeFeedIdStr }
    }

    final class StubAppDelegate: NewsBlurAppDelegate {
        var stubFeedDetail: FeedDetailViewController?
        var stubStoryPages: StoryPagesViewController?
        var requests: [RecordedRequest] = []

        override var url: String! { "https://newsblur.example" }
        override var feedDetailViewController: FeedDetailViewController? { stubFeedDetail }
        override var storyPagesViewController: StoryPagesViewController? { stubStoryPages }

        override func get(_ urlString: String!, parameters: Any!,
                          success: ((URLSessionDataTask?, Any?) -> Void)!,
                          failure: ((URLSessionDataTask?, Error?) -> Void)!) {
            requests.append(RecordedRequest(method: "GET", url: urlString, parameters: parameters,
                                            success: success, failure: failure))
        }

        override func post(_ urlString: String!, parameters: Any!,
                           success: ((URLSessionDataTask?, Any?) -> Void)!,
                           failure: ((URLSessionDataTask?, Error?) -> Void)!) {
            requests.append(RecordedRequest(method: "POST", url: urlString, parameters: parameters,
                                            success: success, failure: failure))
        }
    }

    var now = Date(timeIntervalSince1970: 1_000_000)
    let window = UIWindow(frame: .zero)
    let app = StubAppDelegate()
    let collection = StubStoriesCollection()
    let feedDetail = StubFeedDetail()
    let feedsController = StubFeedsViewController()
    let socket: NewsBlurSocketClient
    private(set) var updates: RealtimeUpdates!
    var pillUpdates: [(count: Int, atBottom: Bool)] = []
    private var connectContinuation: CheckedContinuation<Void, Never>?

    init(feedIds: [String], isRiver: Bool, folder: String? = nil, order: String = "newest",
         readFilter: String = "unread", intelligence: Int = 0, isPremium: Bool = true,
         listedStories: [[String: Any]] = []) {
        app.activeUsername = "samuel"
        app.isPremium = isPremium
        app.selectedIntelligence = intelligence
        app.recentlyReadStories = NSMutableDictionary()
        let dictFeeds = NSMutableDictionary()
        for feedId in feedIds {
            dictFeeds[feedId] = ["id": Int(feedId) ?? 0, "active": 1]
        }
        app.dictFeeds = dictFeeds
        if let folder, folder != "everything", folder != "infrequent" {
            app.dictFolders = [folder: feedIds.compactMap(Int.init)]
        }

        collection.appDelegate = app
        collection.isRiverView = isRiver
        collection.activeFolder = folder
        if !isRiver, let first = feedIds.first {
            collection.activeFeed = ["id": Int(first) ?? 0]
            collection.stubActiveFeedId = first
        }
        collection.stubOrder = order
        collection.stubReadFilter = readFilter
        collection.setStories(listedStories)
        app.storiesCollection = collection

        feedDetail.appDelegate = app
        feedDetail.storiesCollection = collection
        window.addSubview(feedDetail.stubView)
        app.stubFeedDetail = feedDetail
        app.feedsViewController = feedsController

        var onConnect: (() -> Void)?
        socket = NewsBlurSocketClient(
            serverURLProvider: { "https://newsblur.example" },
            webSocketConnector: { _, _ in
                DispatchQueue.main.async { onConnect?() }
            }
        )
        onConnect = { [weak self] in
            self?.connectContinuation?.resume()
            self?.connectContinuation = nil
        }

        updates = RealtimeUpdates(
            socket: socket,
            appDelegateProvider: { [weak app] in app },
            nowProvider: { [weak self] in self?.now ?? Date() },
            onPillUpdate: { [weak self] count, atBottom in
                self?.pillUpdates.append((count, atBottom))
            }
        )
    }

    func openList() -> RealtimeStoryList {
        updates.openStoryList()!
    }

    func popRequest() -> RecordedRequest? {
        guard !app.requests.isEmpty else { return nil }
        return app.requests.removeFirst()
    }

    func waitForConnect(_ trigger: () -> Void) async {
        await withCheckedContinuation { continuation in
            connectContinuation = continuation
            trigger()
        }
    }

    func connectSocket() async {
        await waitForConnect { updates.feedListDidLoad() }
        await completeSocketHandshake()
    }

    func reconnectSocket() async {
        await dropSocket()
        await waitForConnect { socket.reconnectIfNeeded() }
        await completeSocketHandshake()
    }

    func completeSocketHandshake() async {
        socket.receive(frame: #"0{"sid":"s","pingInterval":30000,"pingTimeout":120000}"#)
        socket.receive(frame: "40")
        await waitUntil { self.updates.connected }
    }

    func dropSocket() async {
        socket.receive(frame: "41")
        await waitUntil { !self.updates.connected }
    }

    func waitUntil(_ condition: @escaping () -> Bool) async {
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while !condition() && Date() < deadline {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
    }

    func tearDown() {
        updates.stop()
        feedDetail.stubView.removeFromSuperview()
    }
}

/// RealtimeUpdatesTests.swift records the list's page requests instead of sending them.
@MainActor private final class NewStoriesStreamTestController: FeedDetailViewController {
    var requestedURLs: [String] = []
    var cachedImageStoryHashes: [String] = []
    override var isLegacyTable: Bool { true }
    override func reloadTable() {}

    override func newestStoriesRequestURL(forPage page: Int) -> String! {
        requestedURLs.append(super.newestStoriesRequestURL(forPage: page) ?? "")
        return nil
    }

    override func cacheImages(forStories stories: [Any]!) {
        let list = stories as? [[String: Any]] ?? []
        cachedImageStoryHashes.append(contentsOf: list.compactMap { $0["story_hash"] as? String })
    }
}
