import XCTest

@testable import NewsBlur

/// RelevanceTests.swift checks Sort by relevance in the app (RelevanceOrder.swift, RelevancePress.swift): who may choose
/// the order and what the others see, the groups from a page of the server's answer, paging by cursor, collapsed
/// groups, a group's Mark as read, the presses and what each sends, Undo, and stories moving after a press. The rules
/// are the web's (media/js/newsblur/common/relevance_order.js, relevance_press.js), whose node tests
/// (node/tests/relevance_order.test.js, relevance_press.test.js) say them in words; the answers have the shapes
/// apps/relevance/order.py and apps/relevance/views.py send.
@MainActor final class Test_Relevance: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let path: String
            let parameters: [String: String]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(path: path, parameters: parameters, done: done))
        }
    }

    private let span = RelevanceRules.tierSpan

    /// A card of the relevance layouts, with nothing but its identity and hash.
    private struct Card: RelevanceCard {
        let id: String
        let hash: String
    }

    /// A story of a page in relevance order: its group and rank, read or not.
    private func story(_ hash: String, tier: Int, rank: Double? = nil, read: Bool = false, hidden: Bool = false) -> [AnyHashable: Any] {
        var story: [AnyHashable: Any] = ["story_hash": hash, "story_feed_id": 74, "relevance_tier": tier,
                                         "relevance_rank": rank ?? (Double(tier + 2) * span + 1000), "read_status": read ? 1 : 0]
        if hidden { story["intelligence"] = ["feed": 0, "author": -1, "tags": 0, "title": 0] }
        return story
    }

    /// The first page's answer of a folder in relevance order, as apps/relevance/order.py RelevanceList.respond sends it.
    private func firstPage(cursor: String? = "200000000000123:74:aaa000") -> [String: Any] {
        var answer: [String: Any] = ["code": 1, "order": "relevance", "relevance_snapshot": "5f1c2a9e3b",
                                     "relevance_counts": ["2": 3, "1": 0, "0": 12, "-1": 4, "-2": 6],
                                     "relevance_hidden": 2, "relevance_older": false, "relevance_unranked": 0,
                                     "relevance_ranking": 0]
        answer["relevance_cursor"] = cursor.map { $0 as Any } ?? NSNull()
        return answer
    }

    // MARK: - The order

    /// Rule: Relevance is for Premium Archive and up, on a person's own sites and folders. An account without the plan
    /// sees it offered but saving it saves nothing and the list is asked for in Newest first; other lists never are.
    func test_onlyAnAccountWithThePlanGetsRelevance_andOthersAreOfferedThePlanWithNothingAsked() {
        XCTAssertTrue(RelevanceRules.hasPlan(isArchive: true))
        XCTAssertFalse(RelevanceRules.hasPlan(isArchive: false), "Premium alone has no relevance")
        XCTAssertEqual(RelevanceRules.choose("relevance", hasPlan: false).upsell, true)
        XCTAssertNil(RelevanceRules.choose("relevance", hasPlan: false).save, "Nothing is saved for an account without the plan")
        XCTAssertEqual(RelevanceRules.choose("relevance", hasPlan: true).save, "relevance")
        XCTAssertEqual(RelevanceRules.choose("oldest", hasPlan: false).save, "oldest")

        let own = RelevanceListKind(ownSitesOrRiver: true, other: false)
        XCTAssertTrue(RelevanceRules.offersRelevance(own))
        XCTAssertFalse(RelevanceRules.offersRelevance(RelevanceListKind(ownSitesOrRiver: true, other: true)),
                       "Saved, Read, blurblogs, trending, the briefing, a widget, a dashboard and search never are")
        XCTAssertEqual(RelevanceRules.activeOrder(saved: "relevance", hasPlan: true, offers: true), "relevance")
        XCTAssertEqual(RelevanceRules.activeOrder(saved: "relevance", hasPlan: false, offers: true), "newest",
                       "An account that lost the plan with Relevance saved is asked for Newest first")
        XCTAssertEqual(RelevanceRules.activeOrder(saved: "relevance", hasPlan: true, offers: false), "newest")
        XCTAssertEqual(RelevanceRules.activeOrder(saved: "oldest", hasPlan: true, offers: true), "oldest")
        XCTAssertEqual(RelevanceRules.dateOrder("relevance"), "newest", "Mark newer and older go by dates")
    }

    // MARK: - The groups

    /// Rule: a page's answer gives the list its snapshot, cursor and counts; the rows are a header before the first
    /// story of each group, in the server's order, newest first inside; a group with no stories has no header; the
    /// bottom group says how many training hides; a refused page ends the list.
    func test_theGroupsComeFromThePagesAnswer() {
        let state = RelevanceListState(key: "folder:News:order")
        XCTAssertTrue(RelevanceRules.takeAnswer(state, firstPage()))
        XCTAssertEqual(state.snapshot, "5f1c2a9e3b")
        XCTAssertEqual(state.cursor, "200000000000123:74:aaa000")
        XCTAssertFalse(state.done)
        XCTAssertEqual(state.counts, [2: 3, 1: 0, 0: 12, -1: 4, -2: 6])
        XCTAssertEqual(state.hidden, 2)

        XCTAssertEqual(RelevanceRules.rows(state, visible: [2, 2, 0, -2], counts: state.counts),
                       [.header(tier: 2), .story(0), .story(1), .header(tier: 0), .story(2), .header(tier: -2), .story(3)],
                       "Likely relevant and Less relevant hold no loaded story, so they have no header")
        let bottom = RelevanceRules.header(state, tier: -2, counts: state.counts, hidden: state.hidden)
        XCTAssertEqual(bottom.label, "Not at all relevant")
        XCTAssertEqual(bottom.count, 6)
        XCTAssertEqual(bottom.hiddenText, "2 hidden by training")
        XCTAssertEqual(bottom.level, 0)
        XCTAssertEqual(RelevanceRules.header(state, tier: 2, counts: state.counts, hidden: state.hidden).level, 4)

        XCTAssertFalse(RelevanceRules.takeAnswer(RelevanceListState(key: "x"), ["code": 1, "order": "newest"]),
                       "A list served by date (no plan, a search) isn't grouped")
        let refused = RelevanceListState(key: "x")
        RelevanceRules.takeAnswer(refused, ["code": -1, "relevance_reason": "snapshot_expired", "message": "Refresh to see the latest order."])
        XCTAssertEqual(refused.refused, "snapshot_expired")
        XCTAssertTrue(refused.done)
    }

    /// Rule: a collapsed group shows only its header, where its stories would be once paging has passed it, and only
    /// with unread stories; paging walks the open groups only; collapsing is kept per list as tiers or "none".
    func test_aCollapsedGroupShowsItsHeaderOnly_andIsRememberedAsTheWebKeepsIt() {
        let state = RelevanceListState(key: "74:order", collapsed: [1])
        RelevanceRules.takeAnswer(state, firstPage(cursor: nil))
        XCTAssertEqual(RelevanceRules.rows(state, visible: [2, 0], counts: [2: 3, 1: 5, 0: 12]),
                       [.header(tier: 2), .story(0), .header(tier: 1), .header(tier: 0), .story(1)])
        XCTAssertEqual(RelevanceRules.rows(state, visible: [2, 0], counts: [2: 3, 1: 0, 0: 12]),
                       [.header(tier: 2), .story(0), .header(tier: 0), .story(1)], "No header for a collapsed group with nothing unread")
        let paging = RelevanceListState(key: "74:order", collapsed: [-1])
        RelevanceRules.takeAnswer(paging, firstPage(cursor: "200000000000123:74:aaa000"))
        XCTAssertEqual(RelevanceRules.rows(paging, visible: [2], counts: [2: 3, -1: 4]), [.header(tier: 2), .story(0)],
                       "Paging hasn't passed Less relevant yet")

        XCTAssertEqual(RelevanceRules.collapsed(from: "1,-2"), [1, -2])
        XCTAssertEqual(RelevanceRules.collapsed(from: "none"), [])
        XCTAssertEqual(RelevanceRules.collapsedValue([-2, 1]), "1,-2")
        XCTAssertEqual(RelevanceRules.collapsedValue([]), "none")
        XCTAssertEqual(RelevanceRules.tiersParameter([1]), "2,0,-1,-2")
        XCTAssertNil(RelevanceRules.tiersParameter([]))
        XCTAssertEqual(RelevanceRules.tiersParameter(Set(RelevanceRules.tiers)), "none")

        XCTAssertTrue(RelevanceRules.hides(state, story("a", tier: 1)), "Out of the list, next and previous, and mark read on scroll")
        XCTAssertFalse(RelevanceRules.hides(state, story("b", tier: 2)))
    }

    // MARK: - Paging

    /// Rule: the first page takes a snapshot; every later page names it and the last cursor, so no story shows twice
    /// or goes missing. A page that brings nothing asks for the next up to three times, then waits; the server's
    /// cursor alone ends the list.
    func test_pagingFollowsTheCursor_soNoStoryShowsTwiceOrGoesMissing() {
        let state = RelevanceListState(key: "folder:News:order")
        XCTAssertEqual(RelevanceRules.pageParameters(state, page: 1), [:], "The first page names no snapshot")
        RelevanceRules.takeAnswer(state, firstPage())
        XCTAssertEqual(RelevanceRules.pageParameters(state, page: 2),
                       ["relevance_snapshot": "5f1c2a9e3b", "relevance_cursor": "200000000000123:74:aaa000"])
        state.collapsed = [-2]
        XCTAssertEqual(RelevanceRules.pageParameters(state, page: 2)["relevance_tiers"], "2,1,0,-1")

        XCTAssertEqual(RelevanceRules.follow(state, brought: 0), "next")
        XCTAssertEqual(RelevanceRules.follow(state, brought: 0), "next")
        XCTAssertEqual(RelevanceRules.follow(state, brought: 0), "next")
        XCTAssertEqual(RelevanceRules.follow(state, brought: 0), "wait")
        XCTAssertNil(RelevanceRules.follow(state, brought: 4), "A page that adds stories starts the count again")
        XCTAssertEqual(RelevanceRules.follow(state, brought: 0), "next")
        RelevanceRules.takeAnswer(state, firstPage(cursor: nil))
        XCTAssertTrue(state.done)
        XCTAssertNil(RelevanceRules.follow(state, brought: 0), "The end of the list asks for nothing")
    }

    // MARK: - Counts and marking

    /// Rule: a group's count starts at the server's and follows what the reader reads, and a group's Mark as read marks
    /// that group's unread stories in the open list, nothing else.
    func test_countsFollowReading_andAGroupsMarkAsReadMarksOnlyItsUnreadStories() {
        let state = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(state, firstPage())
        let loaded = [story("a", tier: 2), story("b", tier: 2), story("c", tier: 0, read: true), story("d", tier: -2, hidden: true)]
        RelevanceRules.noteStories(state, loaded)
        var now = loaded
        now[0]["read_status"] = 1
        now[3]["read_status"] = 1
        let tallied = RelevanceRules.counts(state, now)
        XCTAssertEqual(tallied.counts[2], 2, "A story read since it loaded lowers its group")
        XCTAssertEqual(tallied.counts[-2], 5)
        XCTAssertEqual(tallied.hidden, 1, "and the hidden count when training hides it")

        XCTAssertEqual(RelevanceRules.groupMarks(tier: 2, stories: now).compactMap { $0["story_hash"] as? String }, ["b"])
        XCTAssertEqual(RelevanceRules.groupMarks(tier: 0, stories: now).count, 0, "A read story isn't marked again")
    }

    // MARK: - Presses

    /// Rule: one press; a press of the other switches in one request; a press of the same clears. Each sends the
    /// story and the value it leaves, with the snapshot and the reader's story in a list in relevance order. Undo is a
    /// press of the value from before, saying what the press moved.
    func test_thePressesThreeStatesAndWhatEachSends_withUndo() throws {
        XCTAssertEqual(RelevancePressRules.nextValue(current: 0, pressed: 1), 1)
        XCTAssertEqual(RelevancePressRules.nextValue(current: 1, pressed: -1), -1, "The other one switches")
        XCTAssertEqual(RelevancePressRules.nextValue(current: -1, pressed: -1), 0, "The same one clears")

        var press = RelevancePress(storyHash: "74:aaa000", before: 0, after: 1)
        XCTAssertEqual(RelevancePressRules.parameters(press), ["story_hash": "74:aaa000", "value": "1"])
        press.snapshot = "5f1c2a9e3b"
        press.afterStoryHash = "74:aaa000"
        XCTAssertEqual(RelevancePressRules.parameters(press),
                       ["story_hash": "74:aaa000", "value": "1", "snapshot": "5f1c2a9e3b", "after_story_hash": "74:aaa000"])
        let answer: [String: Any] = ["code": 1, "value": 1, "moved": [["story_hash": "74:bbb111", "tier": 2, "rank": 4.0e14 + 9]]]
        let undo = RelevancePressRules.undo(press, answer: answer)
        XCTAssertEqual(undo.after, 0)
        XCTAssertTrue(undo.undo)
        let moved = try JSONSerialization.jsonObject(with: Data(try XCTUnwrap(undo.undoMoved).utf8)) as? [[String: Any]]
        XCTAssertEqual(moved?.first?["story_hash"] as? String, "74:bbb111")

        XCTAssertEqual(RelevancePressRules.savedText(press, answer: answer), "Got it. 1 similar story moved up.")
        XCTAssertEqual(RelevancePressRules.savedText(RelevancePress(storyHash: "x", before: 0, after: -1), answer: [:]),
                       "Got it. We'll show less like this.")
        XCTAssertEqual(RelevancePressRules.savedText(RelevancePress(storyHash: "x", before: 1, after: 0), answer: [:]),
                       "Cleared More like this.")
        XCTAssertEqual(RelevancePressRules.savedText(undo, answer: [:]), "Undone.")
        XCTAssertEqual(RelevancePressRules.failedText(["code": -1, "message": "That story is no longer available."]).text,
                       "That story is no longer available.")
        XCTAssertTrue(RelevancePressRules.failedText(nil).retry)
    }

    /// Rule: on a team site the press is the team's, said that way, and a chosen one says who chose it; a person's own
    /// site names no one.
    func test_aPressOnATeamSiteIsTheTeams_andSaysWhoChoseIt() {
        let own = RelevancePressRules.button(1, current: 1, onTeam: false, votedBy: nil, viewer: "maya")
        XCTAssertEqual(own.title, "More like this")
        XCTAssertEqual(own.label, "Clear More like this")
        XCTAssertEqual(own.subtitle, "Chosen. Choose it again to clear")
        let team = RelevancePressRules.button(-1, current: -1, onTeam: true, votedBy: "devon", viewer: "maya")
        XCTAssertEqual(team.title, "Less like this for the team")
        XCTAssertEqual(team.label, "Clear Less like this for the team")
        XCTAssertEqual(team.subtitle, "devon chose it for the team. Choose it again to clear")
        XCTAssertEqual(RelevancePressRules.button(-1, current: -1, onTeam: true, votedBy: "maya", viewer: "maya").subtitle,
                       "You chose it for the team. Choose it again to clear")
        XCTAssertNil(RelevancePressRules.button(1, current: -1, onTeam: true, votedBy: "devon", viewer: "maya").subtitle)

        let heard = RelevancePressRules.voteMessage("relevance:vote:74:aaa000:-1:12:de:von")
        XCTAssertEqual(heard?.storyHash, "74:aaa000", "The story hash holds a colon of its own")
        XCTAssertEqual(heard?.value, -1)
        XCTAssertEqual(heard?.username, "de:von", "The username comes last, so a colon in it breaks nothing")
        XCTAssertNil(RelevancePressRules.voteMessage("relevance:vote:74:aaa000:5:12:devon"))
    }

    /// Rule: a press shows at once, the latest press decides when answers come back out of order, a refused or
    /// unanswered press puts the story back, and Undo sends the value from before.
    func test_aPressShowsAtOnce_aFailedOneGoesBack_andUndoSendsWhatWasBefore() throws {
        let requests = Requests()
        let presser = RelevancePresser(requests: requests)
        var shown: [Int] = []
        var notices: [(String, String?)] = []
        var undo: (() -> Void)?
        presser.showPress = { _, value, _ in shown.append(value) }
        presser.notify = { text, action in
            notices.append((text, action?.title))
            undo = action?.action
        }
        presser.press(storyHash: "74:aaa000", current: 0, pressed: 1, snapshot: nil, afterStoryHash: nil)
        XCTAssertEqual(shown, [1], "Shown before the server answers")
        presser.press(storyHash: "74:aaa000", current: 1, pressed: -1, snapshot: nil, afterStoryHash: nil)
        requests.sent[0].done(nil)
        XCTAssertEqual(shown, [1, -1], "An earlier press failing doesn't undo the later one")
        XCTAssertEqual(notices.last?.1, "Retry")
        requests.sent[1].done(["code": 1, "story_hash": "74:aaa000", "value": -1])
        XCTAssertEqual(notices.last?.0, "Got it. We'll show less like this.")
        XCTAssertEqual(notices.last?.1, "Undo")
        try XCTUnwrap(undo)()
        XCTAssertEqual(requests.sent.last?.parameters["value"], "1", "Undo puts back the value from before")

        presser.press(storyHash: "74:ccc222", current: 0, pressed: 1, snapshot: nil, afterStoryHash: nil)
        presser.heard("relevance:vote:74:ccc222:-1:12:devon")
        XCTAssertEqual(shown.last, 1, "A press heard live while this person's own waits doesn't replace it")
        requests.sent.last?.done(["code": -1, "message": "That story is no longer available."])
        XCTAssertEqual(shown.suffix(2), [1, 0], "A refused press goes back to what the story had")
        XCTAssertEqual(notices.last?.0, "That story is no longer available.")
        presser.heard("relevance:vote:74:ccc222:-1:12:devon")
        XCTAssertEqual(shown.last, -1, "A teammate's press heard live shows on the story")
    }

    // MARK: - After a press

    /// Rule: after a press, similar unread stories below the reader move to their new group as the server says, the
    /// rows above the reader stay put, a story whose new place is past where paging has got to leaves until paging
    /// brings it, and the counts are the server's after the press.
    func test_storiesAPressMovedGoToTheirNewGroup_belowTheReaderOnly() {
        let state = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(state, firstPage(cursor: "\(Int(1 * span + 500)):74:zzz999"))
        let stories = [story("top", tier: 2, rank: 4 * span + 50), story("reader", tier: 2, rank: 4 * span + 40),
                       story("n1", tier: 0, rank: 2 * span + 30), story("n2", tier: 0, rank: 2 * span + 20),
                       story("l1", tier: -1, rank: 1 * span + 900)]
        RelevanceRules.noteStories(state, stories)
        let moved: [[String: Any]] = [["story_hash": "n2", "tier": 2, "rank": 4 * span + 10],
                                      ["story_hash": "n1", "tier": -2, "rank": 0 * span + 5],
                                      ["story_hash": "top", "tier": -1, "rank": 1 * span + 1]]
        let hashes = Set(stories.compactMap { $0["story_hash"] as? String })
        let places = RelevanceRules.movePlaces(state, moved: moved, isLoaded: { hashes.contains($0) })
        XCTAssertEqual(places.map(\.place), [.move, .leave, .leave])
        let after = RelevanceRules.applyMoves(stories, places: places, afterHash: "reader")
        XCTAssertEqual(after.compactMap { $0["story_hash"] as? String }, ["top", "reader", "n2", "l1"],
                       "n2 rises to Highly relevant below the reader, n1 leaves for paging, and nothing above the reader moves")
        XCTAssertEqual(RelevanceRules.tier(of: after[2]), 2)
        XCTAssertEqual(RelevanceRules.tier(of: after[0]), 2, "The story above the reader keeps its group on screen")

        RelevanceRules.takeMoves(state, answer: ["relevance_counts": ["2": 4, "1": 0, "0": 11, "-1": 4, "-2": 7], "relevance_hidden": 2],
                                 places: places, remaining: Set(after.compactMap { $0["story_hash"] as? String }))
        XCTAssertEqual(state.counts[2], 4)
        XCTAssertNil(state.loaded["n1"], "A row that left counts from the server's totals until a page brings it")
        XCTAssertEqual(state.loaded["n2"]?.tier, 2)
        XCTAssertEqual(state.loaded["top"]?.tier, -1, "A row kept above the reader counts in its new group, as the totals do")

        let collapsedState = RelevanceListState(key: "74:order", collapsed: [2])
        XCTAssertEqual(RelevanceRules.movePlaces(collapsedState, moved: [["story_hash": "n2", "tier": 2, "rank": 4 * span]],
                                                 isLoaded: { _ in true }).first?.place, .collapsed)
    }

    // MARK: - Round 60

    /// Rule: building a page's request changes nothing (the titles list builds a first page's request only to compare
    /// it). A first page's answer in relevance order starts the list afresh; a later page moves on the list of its own
    /// snapshot; another list's answer leaves this one's paging alone.
    func test_buildingARequestChangesNothing_andOnlyAFirstPageAnswerStartsTheListAfresh() {
        let list = RelevanceList()
        let key = "folder:Relevance request test:order"
        XCTAssertEqual(list.requestParameters(page: 1, key: key), "", "A first page names no snapshot")
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        let second = list.requestParameters(page: 2, key: key)
        XCTAssertEqual(second, "&relevance_cursor=200000000000123%3A74%3Aaaa000&relevance_snapshot=5f1c2a9e3b")
        _ = list.requestParameters(page: 1, key: key)
        XCTAssertEqual(list.requestParameters(page: 2, key: key), second, "Building a first page's request changed nothing")

        XCTAssertFalse(list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: "dashboard:folder:News:order", page: 1))
        XCTAssertEqual(list.requestParameters(page: 2, key: key), second, "A dashboard's first page leaves this list's paging")
        var stale = firstPage(cursor: "100000000000001:74:old000")
        stale["relevance_snapshot"] = "0a0a0a0a0a"
        XCTAssertFalse(list.takeAnswer(stale, key: key, page: 2), "A later page of another snapshot isn't this list's")
        XCTAssertEqual(list.requestParameters(page: 2, key: key), second)
        XCTAssertTrue(list.takeAnswer(firstPage(cursor: "100000000000999:74:bbb111"), key: key, page: 2))
        XCTAssertEqual(list.requestParameters(page: 2, key: key),
                       "&relevance_cursor=100000000000999%3A74%3Abbb111&relevance_snapshot=5f1c2a9e3b")
    }

    /// Rule: a page's answer is read by the page its request was sent for. A page two answer arriving while the list
    /// says page one (a refresh began) moves on its own snapshot and never starts the list afresh from it.
    func test_aPagesAnswerIsReadByThePageItsRequestWasSentFor() throws {
        let collection = StoriesCollection()
        collection.isRiverView = true
        collection.activeFolder = "Relevance page test"
        let key = try XCTUnwrap(collection.orderKey)
        let list = RelevanceList()
        collection.feedPage = 1
        XCTAssertTrue(list.takeAnswer(firstPage(), page: 1, collection: collection))
        var late = firstPage(cursor: "100000000000777:74:ddd333")
        late["relevance_snapshot"] = "0a0a0a0a0a"
        XCTAssertFalse(list.takeAnswer(late, page: 2, collection: collection),
                       "Another snapshot's page two isn't taken for a first page")
        XCTAssertEqual(list.requestParameters(page: 2, key: key),
                       "&relevance_cursor=200000000000123%3A74%3Aaaa000&relevance_snapshot=5f1c2a9e3b")
        collection.feedPage = 1
        XCTAssertTrue(list.takeAnswer(firstPage(cursor: "100000000000999:74:bbb111"), page: 2, collection: collection))
        XCTAssertEqual(list.requestParameters(page: 2, key: key),
                       "&relevance_cursor=100000000000999%3A74%3Abbb111&relevance_snapshot=5f1c2a9e3b",
                       "Its own page two moves the cursor on")
    }

    /// Rule: the card and grid layouts read every header from one pass over the list: those above each story by its
    /// hash, and a collapsed group's header after the last story when its place is below every loaded one.
    func test_theHeadersAreWorkedOutOnceForEveryStory_andACollapsedGroupFollowsTheLastCard() {
        let state = RelevanceListState(key: "74:order", collapsed: [-2])
        RelevanceRules.takeAnswer(state, firstPage(cursor: nil))
        let visible = [story("a", tier: 2), story("b", tier: 2), story("c", tier: 0)]
        let plan = RelevanceRules.headerPlan(state, visible: visible, all: visible)
        XCTAssertEqual(plan.before.keys.sorted(), ["a", "c"])
        XCTAssertEqual(plan.before["a"]?.map(\.tier), [2])
        XCTAssertEqual(plan.before["c"]?.map(\.tier), [0])
        XCTAssertEqual(plan.trailing.map(\.tier), [-2], "Its header follows the last card, so it can be opened again")
        XCTAssertEqual(plan.trailing.first?.count, 6)

        let only = RelevanceListState(key: "74:order", collapsed: [0])
        RelevanceRules.takeAnswer(only, ["code": 1, "order": "relevance", "relevance_snapshot": "5f1c2a9e3b",
                                         "relevance_cursor": NSNull(), "relevance_counts": ["0": 12]])
        XCTAssertEqual(RelevanceRules.headerPlan(only, visible: [], all: []).trailing.map(\.tier), [0],
                       "The only group with stories, collapsed, still shows its header")
    }

    /// Rule: the wide layouts, which show the open story in the story view between the cards, draw every header of
    /// the list once wherever the open story sits: above the story view when the open story is first, or alone, in its
    /// group.
    func test_theWideLayoutsDrawEveryHeaderOnce_alsoWhenTheOpenStoryIsFirstInItsGroup() {
        let state = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(state, firstPage(cursor: nil))
        let loaded = [story("74:a", tier: 2), story("74:b", tier: 0), story("74:c", tier: 0), story("74:d", tier: -1)]
        let plan = RelevanceRules.headerPlan(state, visible: loaded, all: loaded)
        // RelevanceTests.swift: plain cards with their hashes, so the test reads nothing the app has loaded (a card Story
        // looks up its site in the app's feed list).
        let cards = loaded.compactMap { ($0["story_hash"] as? String).map { Card(id: $0, hash: $0) } }
        func drawn(_ layout: RelevanceWideLayout<Card>) -> [Int] {
            (layout.before.flatMap(\.headers) + layout.openStory + layout.after.flatMap(\.headers) + plan.trailing).map(\.tier)
        }

        let first = RelevanceWideLayout<Card>.layout(before: [cards[0]], selected: cards[1], after: [cards[2], cards[3]], plan: plan)
        XCTAssertEqual(first.openStory.map(\.tier), [0], "Neutral's header sits above the open story, its first")
        XCTAssertEqual(drawn(first), [2, 0, -1], "Every header once, in order")
        XCTAssertEqual(first.after.first?.headers ?? [], [], "The rest of Neutral follows the open story under no second header")

        let alone = RelevanceWideLayout<Card>.layout(before: Array(cards[0...2]), selected: cards[3], after: [], plan: plan)
        XCTAssertEqual(alone.openStory.map(\.tier), [-1], "A group whose only loaded story is open keeps its header")
        XCTAssertEqual(drawn(alone), [2, 0, -1])

        let middle = RelevanceWideLayout<Card>.layout(before: Array(cards[0...1]), selected: cards[2], after: [cards[3]], plan: plan)
        XCTAssertEqual(middle.openStory, [])
        XCTAssertEqual(drawn(middle), [2, 0, -1])
    }

    /// Rule: collapsing the only group that has stories leaves the titles list its header, with no story to show.
    func test_collapsingTheOnlyGroupWithStoriesLeavesItsHeaderInTheTitlesList() throws {
        let collection = StoriesCollection()
        collection.isRiverView = true
        collection.activeFolder = "Relevance collapse test"
        collection.feedPage = 1
        let key = try XCTUnwrap(collection.orderKey)
        let collapsedKey = RelevanceList.collapsedKey(key)
        UserDefaults.standard.set("0", forKey: collapsedKey)
        let list = RelevanceList.shared
        defer {
            UserDefaults.standard.removeObject(forKey: collapsedKey)
            _ = list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: key, page: 1)
        }
        XCTAssertTrue(list.takeAnswer(["code": 1, "order": "relevance", "relevance_snapshot": "5f1c2a9e3b",
                                       "relevance_cursor": NSNull(), "relevance_counts": ["0": 12], "stories": []],
                                      key: key, page: 1))
        let controller = FeedDetailViewController()
        controller.storiesCollection = collection
        XCTAssertEqual(collection.storyLocationsCount, 0)
        let rows = try XCTUnwrap(controller.perform(NSSelectorFromString("buildVisibleStoryRows"))?.takeUnretainedValue()
            as? [[String: Any]])
        XCTAssertEqual(rows.compactMap { $0["relevance_tier"] as? Int }, [0], "Neutral's header, to open it again")
    }

    /// The open list as a group's Mark as read sees it, kept here: each story by hash and each site's unread count,
    /// which the app's own marks of one story move by one. A read of a clustered story also reads its copies, as the
    /// app's mark does with cluster marking on; an unread puts back only the story itself.
    @MainActor private final class GroupMarkList {
        var stories: [String: [AnyHashable: Any]]
        var counts: [String: Int]

        init(_ stories: [[AnyHashable: Any]], counts: [String: Int]) {
            self.stories = Dictionary(uniqueKeysWithValues: stories.compactMap { story in
                (story["story_hash"] as? String).map { ($0, story) }
            })
            self.counts = counts
        }

        func read(_ hash: String) -> Bool { TeamReadStatus.intValue(stories[hash]?["read_status"]) == 1 }

        func children(_ hash: String) -> [Int] {
            ((stories[hash]?["cluster_stories"] as? [[AnyHashable: Any]]) ?? []).map { TeamReadStatus.intValue($0["read_status"]) ?? 0 }
        }

        func set(_ story: [AnyHashable: Any], read: Bool) {
            guard let hash = story["story_hash"] as? String, var current = stories[hash] else { return }
            current["read_status"] = read ? 1 : 0
            if read, let children = current["cluster_stories"] as? [[AnyHashable: Any]] {
                current["cluster_stories"] = children.map { child -> [AnyHashable: Any] in
                    var copy = child
                    copy["read_status"] = 1
                    return copy
                }
            }
            stories[hash] = current
            let site = String(describing: current["story_feed_id"] ?? "")
            counts[site, default: 0] += read ? -1 : 1
        }

        var store: RelevanceGroupMarkStore {
            RelevanceGroupMarkStore(story: { [unowned self] in self.stories[$0] },
                                    isUnread: { TeamReadStatus.intValue($0["read_status"]) != 1 },
                                    isReadOffList: { _ in false },
                                    heldOffList: { _ in nil },
                                    markRead: { [unowned self] in self.set($0, read: true) },
                                    markUnread: { [unowned self] in self.set($0, read: false) },
                                    putInList: { [unowned self] story in
                if let hash = story["story_hash"] as? String, self.stories[hash] != nil { self.stories[hash] = story }
            }, recordCopies: { _ in }, redraw: {})
        }
    }

    /// Rule: a group's Mark as read is one bulk read the team can undo, the first time and on every retry. Each try
    /// marks on the device only the group's stories unread at that moment, so a site's count moves once per story
    /// that changed. A try the server didn't take puts back exactly what that try changed, a clustered story's copies
    /// as they were, and offers Retry; nothing goes through the queue of single unsent reads.
    func test_aGroupsMarkIsOneBulkReadOnEveryTry_andPutsBackOnlyWhatEachTryChanged() throws {
        let list = GroupMarkList([["story_hash": "74:aaa000", "story_feed_id": 74, "read_status": 0],
                                  ["story_hash": "75:bbb111", "story_feed_id": 75, "read_status": 0],
                                  ["story_hash": "74:ccc222", "story_feed_id": 74, "read_status": 0,
                                   "cluster_stories": [["story_hash": "76:ccc333", "read_status": 0],
                                                       ["story_hash": "77:ccc444", "read_status": 1]]],
                                  ["story_hash": "74:ddd333", "story_feed_id": 74, "read_status": 1]],
                                 counts: ["74": 2, "75": 1])
        let group = ["74:aaa000", "75:bbb111", "74:ccc222", "74:ddd333"]
        var posted: [[String: Any]] = []
        var pending: [(Bool) -> Void] = []
        var retry: (() -> Void)?
        var sent = 0
        RelevanceGroupMark.attempt(group, store: list.store, post: { parameters, done in
            posted.append(parameters)
            pending.append(done)
        }, offerRetry: { retry = $0 }, sent: { sent += 1 })
        XCTAssertEqual(list.counts, ["74": 0, "75": 0], "The group's unread stories are read on the device at once")
        XCTAssertEqual(list.children("74:ccc222"), [1, 1])
        XCTAssertEqual(posted.last?["story_hash"] as? [String], group)
        XCTAssertEqual(posted.last?["team_bulk"] as? String, "1", "One bulk read the team can undo")

        pending.removeFirst()(false)
        XCTAssertEqual(list.counts, ["74": 2, "75": 1], "A failure puts back what the try changed")
        XCTAssertEqual(list.children("74:ccc222"), [0, 1], "and the clustered copies as they were")
        XCTAssertTrue(list.read("74:ddd333"), "A story read before the mark stays read")

        list.set(list.stories["75:bbb111"]!, read: true)
        try XCTUnwrap(retry, "Retry is offered")()
        XCTAssertEqual(list.counts, ["74": 0, "75": 0], "Retry marks only what is unread now, so no count moves twice")
        XCTAssertEqual(posted.last?["story_hash"] as? [String], group, "Retry sends the same bulk read")
        XCTAssertEqual(posted.last?["team_bulk"] as? String, "1")

        list.set(list.stories["74:aaa000"]!, read: false)
        pending.removeFirst()(false)
        XCTAssertEqual(list.counts, ["74": 2, "75": 0],
                       "The put back skips a story already unread again and one this try didn't change")
        XCTAssertTrue(list.read("75:bbb111"), "The reader's own read stands")

        try XCTUnwrap(retry)()
        pending.removeFirst()(true)
        XCTAssertEqual(sent, 1)
        XCTAssertEqual(list.counts, ["74": 0, "75": 0])
        XCTAssertEqual(posted.count, 3)
    }

    /// The story list a group's Mark as read draws again; nothing else of it is used.
    @MainActor private final class GroupMarkTitles: FeedDetailViewController {
        override func reload() {}
    }

    /// An app whose server address is a fixture's, so the first page cache it records into is its own.
    @MainActor private final class GroupMarkApp: NewsBlurAppDelegate {
        override var url: String! { "https://relevance-put-back.invalid" }
    }

    /// The offline story table's rows (StoriesCollection.m writes them as it marks): each story's saved copy by hash,
    /// and the hashes it keeps as unread.
    private func offlineRows(_ database: FMDatabaseQueue) -> (stories: [String: [String: Any]], unread: Set<String>) {
        var stories: [String: [String: Any]] = [:]
        var unread: Set<String> = []
        database.inDatabase { db in
            guard let db else { return }
            if let rows = db.executeQuery("SELECT story_hash, story_json FROM stories", withArgumentsIn: []) {
                while rows.next() {
                    let data = rows.string(forColumn: "story_json")?.data(using: .utf8) ?? Data()
                    stories[rows.string(forColumn: "story_hash") ?? ""] = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
                }
                rows.close()
            }
            if let rows = db.executeQuery("SELECT story_hash FROM unread_hashes", withArgumentsIn: []) {
                while rows.next() { unread.insert(rows.string(forColumn: "story_hash") ?? "") }
                rows.close()
            }
        }
        return (stories, unread)
    }

    /// Waits for the offline writes StoriesCollection.m makes on a background queue to reach the condition.
    private func waitForOfflineRows(_ database: FMDatabaseQueue, _ description: String,
                                    until condition: ((stories: [String: [String: Any]], unread: Set<String>)) -> Bool) {
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while !condition(offlineRows(database)), Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        XCTAssertTrue(condition(offlineRows(database)), description)
    }

    /// Rule: a group's Mark as read the server didn't take is put back on the device in the app's own list for every
    /// story the try read that is still read, also one that has left the open list, but not one marked unread since.
    /// Only the read states the try changed go back, in the story as the device holds it now: the list's copy, the
    /// story still open, or the offline copy, so a save and a copy added or removed meanwhile stay. The offline copy is
    /// written with the copies put back, and the first page cache gets back every copy the try read, also one a refresh
    /// took out of its cluster.
    func test_aFailedGroupMarkPutsBackStoriesThatLeftTheList_andOnlyTheCopiesItRead_offlineToo() throws {
        let app = GroupMarkApp()
        let account = "relevance-put-back-" + UUID().uuidString
        app.activeUsername = account
        app.dictFeeds = ["74": ["id": 74, "feed_title": "Harbor notes"], "75": ["id": 75, "feed_title": "Dock log"]]
        app.dictUnreadCounts = ["74": ["ps": 0, "nt": 4, "ng": 0], "75": ["ps": 0, "nt": 1, "ng": 0]]
        app.recentlyReadFeeds = []
        app.recentlyReadStories = [:]
        app.unreadStoryHashes = [:]
        app.isPremiumArchive = true
        app.dictUserProfile = ["preferences": ["cluster_mark_read": true]]
        let collection = StoriesCollection()
        collection.appDelegate = app
        app.storiesCollection = collection
        let neutral = ["feed": 0, "author": 0, "tags": 0, "title": 0]
        let first: [AnyHashable: Any] = ["story_hash": "74:aaa000", "story_feed_id": 74, "story_timestamp": 3,
                                         "read_status": 0, "intelligence": neutral]
        let second: [AnyHashable: Any] = ["story_hash": "75:bbb111", "story_feed_id": 75, "story_timestamp": 2,
                                          "read_status": 0, "intelligence": neutral]
        let clustered: [AnyHashable: Any] = ["story_hash": "74:ccc222", "story_feed_id": 74, "story_timestamp": 1,
                                             "read_status": 0, "intelligence": neutral,
                                             "cluster_stories": [["story_hash": "76:ccc333", "read_status": 0],
                                                                 ["story_hash": "77:ccc444", "read_status": 1]]]
        let offList: [AnyHashable: Any] = ["story_hash": "74:eee444", "story_feed_id": 74, "story_timestamp": 0,
                                           "read_status": 0, "intelligence": neutral,
                                           "cluster_stories": [["story_hash": "80:eee555", "read_status": 0],
                                                               ["story_hash": "81:eee666", "read_status": 0]]]
        collection.activeFeedStories = [first, second, clustered, offList]
        app.activeStory = first
        let database = try XCTUnwrap(FMDatabaseQueue(path: ":memory:"))
        app.database = database
        defer {
            app.database = nil
            database.close()
        }
        database.inDatabase { db in
            guard let db else { return XCTFail("No offline database") }
            for statement in ["CREATE TABLE stories (story_hash TEXT PRIMARY KEY, story_feed_id INTEGER, story_timestamp INTEGER, story_json TEXT)",
                              "CREATE TABLE unread_hashes (story_hash TEXT PRIMARY KEY, story_feed_id INTEGER, story_timestamp INTEGER)",
                              "CREATE TABLE unread_counts (feed_id INTEGER PRIMARY KEY, ps INTEGER, nt INTEGER, ng INTEGER)"] {
                XCTAssertTrue(db.executeUpdate(statement, withArgumentsIn: []))
            }
            for story in [first, second, clustered, offList] {
                let json = String(data: try! JSONSerialization.data(withJSONObject: story), encoding: .utf8)!
                let row: [Any] = [story["story_hash"]!, story["story_feed_id"]!, story["story_timestamp"]!]
                XCTAssertTrue(db.executeUpdate("INSERT INTO stories VALUES (?, ?, ?, ?)", withArgumentsIn: row + [json]))
                XCTAssertTrue(db.executeUpdate("INSERT INTO unread_hashes VALUES (?, ?, ?)", withArgumentsIn: row))
            }
        }
        func count(_ site: String) -> Int? { (app.dictUnreadCounts[site] as? [String: Any]).flatMap { TeamReadStatus.intValue($0["nt"]) } }
        func copies(_ story: [AnyHashable: Any]?) -> [String: Int] {
            var states: [String: Int] = [:]
            for case let copy as [AnyHashable: Any] in (story?["cluster_stories"] as? [Any]) ?? [] {
                if let hash = copy["story_hash"] as? String { states[hash] = TeamReadStatus.intValue(copy["read_status"]) ?? 0 }
            }
            return states
        }
        let request = try XCTUnwrap(StoryFirstPageRequest(account: account, host: app.url, url: app.url + "/reader/feed/74?page=1"))
        func cachedRead(_ hash: String) -> Int? {
            let answer = StoryFirstPageCache.shared.overlay(["stories": [["story_hash": hash, "read_status": -1]]],
                                                            request: request, revision: 0)
            return TeamReadStatus.intValue((answer["stories"] as? [[String: Any]])?.first?["read_status"])
        }
        let group = ["74:aaa000", "75:bbb111", "74:ccc222", "74:eee444"]
        var pending: [(Bool) -> Void] = []
        RelevanceGroupMark.attempt(group, store: .live(app: app, collection: collection, controller: GroupMarkTitles()),
                                   post: { _, done in pending.append(done) }, offerRetry: { _ in }, sent: {})
        XCTAssertEqual([count("74"), count("75")], [1, 0])
        XCTAssertEqual(copies(collection.activeFeedStory(withHash: "74:ccc222")), ["76:ccc333": 1, "77:ccc444": 1])
        XCTAssertEqual(["80:eee555", "81:eee666"].map(cachedRead), [1, 1])
        waitForOfflineRows(database, "The marks are written offline") { $0.unread.isEmpty }

        // RelevanceTests.swift: before the answer comes, the reader saves the first story, which stays open; opens a
        // list with the clustered story, which a refresh gave another copy, and none of the others; and marks the
        // second story unread from elsewhere. Another list writes the last story's offline copy, saved, with one
        // clustered copy gone and another added.
        var open = try XCTUnwrap(app.activeStory)
        open["starred"] = 1
        app.activeStory = open
        var refreshed = try XCTUnwrap(collection.activeFeedStory(withHash: "74:ccc222"))
        refreshed["cluster_stories"] = ((refreshed["cluster_stories"] as? [Any]) ?? []) + [["story_hash": "78:ccc555", "read_status": 0]]
        collection.activeFeedStories = [refreshed, ["story_hash": "79:ddd999", "story_feed_id": 79, "read_status": 0]]
        collection.markStoryUnread(second)
        XCTAssertEqual(count("75"), 1)
        var elsewhere = try XCTUnwrap(offlineRows(database).stories["74:eee444"])
        elsewhere["starred"] = 1
        elsewhere["cluster_stories"] = [["story_hash": "80:eee555", "read_status": 1], ["story_hash": "82:eee777", "read_status": 1]]
        database.inDatabase { db in
            let json = String(data: try! JSONSerialization.data(withJSONObject: elsewhere), encoding: .utf8)!
            XCTAssertEqual(db?.executeUpdate("UPDATE stories SET story_json = ? WHERE story_hash = '74:eee444'", withArgumentsIn: [json]), true)
        }
        waitForOfflineRows(database, "The second story's unread is written offline") { $0.unread == ["75:bbb111"] }

        try XCTUnwrap(pending.first)(false)
        XCTAssertEqual(count("74"), 4, "The site's stories are unread again, those that left the list too")
        XCTAssertEqual(count("75"), 1, "A story marked unread since is not put back a second time")
        XCTAssertTrue(collection.isStoryUnread(first))
        XCTAssertEqual(TeamReadStatus.intValue(app.activeStory["read_status"]), 0)
        XCTAssertEqual(TeamReadStatus.intValue(app.activeStory["starred"]), 1, "The open story keeps what changed since the try")
        let restored = collection.activeFeedStory(withHash: "74:ccc222")
        XCTAssertEqual(TeamReadStatus.intValue(restored?["read_status"]), 0)
        XCTAssertEqual(copies(restored), ["76:ccc333": 0, "77:ccc444": 1, "78:ccc555": 0],
                       "Only the copy the try read is unread again; the copy read before stays read, the added one stays")
        XCTAssertEqual(["76:ccc333", "80:eee555", "81:eee666"].map(cachedRead), [0, 0, 0],
                       "The first page cache gets back every copy the try read, the one taken out of its cluster too")
        waitForOfflineRows(database, "The put back is written offline") { $0.unread == Set(group) }
        let offline = offlineRows(database).stories
        XCTAssertEqual(TeamReadStatus.intValue(offline["74:aaa000"]?["read_status"]), 0)
        XCTAssertEqual(TeamReadStatus.intValue(offline["74:aaa000"]?["starred"]), 1)
        XCTAssertEqual(TeamReadStatus.intValue(offline["74:ccc222"]?["read_status"]), 0)
        XCTAssertEqual(copies(offline["74:ccc222"]), ["76:ccc333": 0, "77:ccc444": 1, "78:ccc555": 0],
                       "The offline copy has the clustered copies as the list has them")
        XCTAssertEqual(TeamReadStatus.intValue(offline["74:eee444"]?["read_status"]), 0)
        XCTAssertEqual(TeamReadStatus.intValue(offline["74:eee444"]?["starred"]), 1)
        XCTAssertEqual(copies(offline["74:eee444"]), ["80:eee555": 0, "82:eee777": 1],
                       "A story off the list is put back in its offline copy as it is now, the removed copy left out")
    }

    /// Rule: each story's press is its own, and in a list the newest press decides each row it moved and the counts.
    /// Two quick presses on different stories answered out of order leave each row where the newer press put it and
    /// still move what only the earlier one moved; when the newer one fails, the earlier one's moves and counts stand;
    /// a press answered after the list opened again moves nothing.
    func test_eachStorysPressIsItsOwn_andTheNewestPressDecidesEachRowItMoved() throws {
        let requests = Requests()
        let presser = RelevancePresser(requests: requests)
        var snapshot: String? = "5f1c2a9e3b"
        presser.listSnapshot = { snapshot }
        var shown: [String: Int] = [:]
        presser.showPress = { hash, value, _ in shown[hash] = value }
        var taken: [[String: Any]] = []
        presser.moved = { answer, _ in taken.append(answer) }
        func movedHashes(_ answer: [String: Any]?) -> [String] {
            ((answer?["moved"] as? [[String: Any]]) ?? []).compactMap { $0["story_hash"] as? String }
        }

        presser.press(storyHash: "74:aaa000", current: 0, pressed: 1, snapshot: "5f1c2a9e3b", afterStoryHash: "74:aaa000")
        presser.press(storyHash: "74:bbb111", current: 0, pressed: -1, snapshot: "5f1c2a9e3b", afterStoryHash: "74:bbb111")
        requests.sent[1].done(["code": 1, "value": -1, "relevance_counts": ["2": 3],
                               "moved": [["story_hash": "74:xxx000", "tier": -1, "rank": 1.0e14]]])
        requests.sent[0].done(["code": 1, "value": 1, "relevance_counts": ["2": 4],
                               "moved": [["story_hash": "74:xxx000", "tier": 2, "rank": 4.0e14],
                                         ["story_hash": "74:yyy111", "tier": 2, "rank": 4.0e14]]])
        XCTAssertEqual(shown, ["74:aaa000": 1, "74:bbb111": -1], "Each story keeps its own press")
        XCTAssertEqual(movedHashes(taken.last), ["74:yyy111"], "The earlier press still moves what only it moved")
        XCTAssertNil(taken.last?["relevance_counts"], "The newer press's counts stand")

        presser.press(storyHash: "74:ccc222", current: 0, pressed: 1, snapshot: "5f1c2a9e3b", afterStoryHash: "74:ccc222")
        presser.press(storyHash: "74:ddd333", current: 0, pressed: 1, snapshot: "5f1c2a9e3b", afterStoryHash: "74:ddd333")
        requests.sent[3].done(nil)
        requests.sent[2].done(["code": 1, "value": 1, "relevance_counts": ["2": 5],
                               "moved": [["story_hash": "74:zzz222", "tier": 2, "rank": 4.0e14]]])
        XCTAssertEqual(shown["74:ccc222"], 1, "The earlier story's press stands when the newer one fails")
        XCTAssertEqual(shown["74:ddd333"], 0)
        XCTAssertEqual(movedHashes(taken.last), ["74:zzz222"])
        XCTAssertNotNil(taken.last?["relevance_counts"], "With the newer one failed, the earlier one's counts stand")

        let count = taken.count
        presser.press(storyHash: "74:eee444", current: 0, pressed: 1, snapshot: "5f1c2a9e3b", afterStoryHash: "74:eee444")
        snapshot = "9e8d7c6b5a"
        requests.sent[4].done(["code": 1, "value": 1, "moved": []])
        XCTAssertEqual(taken.count, count, "A press made before the list opened again moves nothing")
    }


    // MARK: - Piece 8: the first run card and new stories placed in their groups

    /// An account as the card's dismissal sees it: its profile, as the app holds it, changed in place.
    private final class Account {
        var profile: [AnyHashable: Any]?

        init(preferences: Any?) {
            profile = preferences.map { ["preferences": $0] }
        }
    }

    private func introStore(_ account: Account, _ requests: Requests) -> RelevanceIntroStore {
        RelevanceIntroStore(profile: { account.profile }, setProfile: { account.profile = $0 }, requests: { requests })
    }

    /// An open folder in relevance order holding these stories, as StoriesCollection.m holds a page's stories.
    private func openFolder(_ name: String, stories: [[AnyHashable: Any]]) throws -> (NewsBlurAppDelegate, StoriesCollection, String) {
        let app = NewsBlurAppDelegate()
        app.selectedIntelligence = 0
        app.recentlyReadStories = NSMutableDictionary()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.isRiverView = true
        collection.activeFolder = name
        collection.setStories(stories)
        return (app, collection, try XCTUnwrap(collection.orderKey))
    }

    /// A new story as /reader/river_stories?h= answers it with the list's snapshot: with its group and rank when the
    /// server placed it (apps/relevance/order.py _arrive), without them when it didn't.
    private func arrival(_ hash: String, tier: Int? = nil, rank: Double? = nil, timestamp: Int = 1_733_000_000) -> [String: Any] {
        var story: [String: Any] = ["story_hash": hash, "story_feed_id": 74, "read_status": 0, "story_timestamp": "\(timestamp)"]
        if let tier { story["relevance_tier"] = tier }
        if let rank { story["relevance_rank"] = rank }
        return story
    }

    /// Rule: the card above a list in relevance order says what Relevance does and links what it has learned; with
    /// nothing to go on yet (every unread story Neutral and none still ranking) it says so and links how it learns, and
    /// once dismissed a quiet line says so instead. Only a list served in relevance order, for an account with the plan,
    /// has it.
    func test_theFirstRunCardsCases_andOnlyAListInRelevanceOrderWithThePlanHasIt() throws {
        let state = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(state, firstPage())
        let first = try XCTUnwrap(RelevanceRules.intro(state, [], dismissed: false))
        XCTAssertEqual(first, RelevanceIntro(card: .first, line: nil))
        XCTAssertEqual(first.linkTitle, "What it has learned")
        XCTAssertNil(RelevanceRules.intro(state, [], dismissed: true), "Dismissed, with stories sorted, nothing shows")

        let neutral: [String: Any] = ["code": 1, "order": "relevance", "relevance_snapshot": "5f1c2a9e3b",
                                      "relevance_cursor": NSNull(), "relevance_counts": ["0": 12, "2": 0],
                                      "relevance_ranking": 0, "relevance_unranked": 0]
        let nothing = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(nothing, neutral)
        let card = try XCTUnwrap(RelevanceRules.intro(nothing, [], dismissed: false))
        XCTAssertEqual(card, RelevanceIntro(card: .nothing, line: nil))
        XCTAssertEqual(card.linkTitle, "How it learns")
        XCTAssertEqual(RelevanceRules.intro(nothing, [], dismissed: true)?.lineText,
                       "Nothing to go on yet, so every story is Neutral for now.")
        let ranking = RelevanceListState(key: "74:order")
        var stillRanking = neutral
        stillRanking["relevance_ranking"] = 40
        RelevanceRules.takeAnswer(ranking, stillRanking)
        XCTAssertEqual(RelevanceRules.intro(ranking, [], dismissed: false)?.card, .first,
                       "Stories still ranking may sort yet, so it isn't nothing to go on")

        let collection = StoriesCollection()
        collection.isRiverView = true
        collection.activeFolder = "Relevance card test"
        let key = try XCTUnwrap(collection.orderKey)
        let list = RelevanceList()
        list.introStore = introStore(Account(preferences: [:]), Requests())
        list.hasPlanNow = { true }
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        XCTAssertEqual(list.intro(collection)?.card, .first)
        list.hasPlanNow = { false }
        XCTAssertNil(list.intro(collection), "An account without the plan never sees the card")
        list.hasPlanNow = { true }
        XCTAssertFalse(list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: key, page: 1))
        XCTAssertNil(list.intro(collection), "A list in another order has no card")
    }

    /// Rule: the titles list starts with the card's row only above a list drawn in its groups, and not once the card is
    /// dismissed with nothing else to say.
    func test_theTitlesListStartsWithTheCardsRow_onlyInRelevanceOrder() throws {
        let (app, collection, key) = try openFolder("Relevance card row test", stories: [story("74:a", tier: 2)])
        let list = RelevanceList.shared
        let account = Account(preferences: [:])
        list.introStore = introStore(account, Requests())
        list.hasPlanNow = { true }
        defer {
            list.introStore = RelevanceIntroStore.live
            list.hasPlanNow = { RelevanceList.hasPlan }
            _ = list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: key, page: 1)
        }
        let controller = FeedDetailViewController()
        controller.appDelegate = app
        controller.storiesCollection = collection
        func rows() throws -> [[String: Any]] {
            try XCTUnwrap(controller.perform(NSSelectorFromString("buildVisibleStoryRows"))?.takeUnretainedValue()
                as? [[String: Any]])
        }
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        let grouped = try rows()
        XCTAssertNil(grouped.first?["relevance_tier"], "The card's row comes first")
        XCTAssertNil(grouped.first?["story_location"])
        XCTAssertEqual(grouped.dropFirst().first?["relevance_tier"] as? Int, 2, "Then the first group's header")

        account.profile = ["preferences": ["relevance_intro_dismissed": true]]
        XCTAssertEqual(try rows().first?["relevance_tier"] as? Int, 2, "Dismissed, the list starts at its first group")

        account.profile = ["preferences": [:]]
        XCTAssertFalse(list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: key, page: 1))
        XCTAssertEqual(try rows().first?["story_location"] as? Int, 0, "Another order's list starts with its first story")
    }

    /// Rule: "Got it" keeps the dismissal where the web keeps it, the account preference relevance_intro_dismissed, so
    /// a card dismissed in the app stays dismissed on the web and the other way round. The card goes at once.
    func test_gotItKeepsTheDismissalInTheAccountPreference_whereTheWebReadsIt() throws {
        let collection = StoriesCollection()
        collection.isRiverView = true
        collection.activeFolder = "Relevance got it test"
        let key = try XCTUnwrap(collection.orderKey)
        let requests = Requests()
        // RelevanceTests.swift: /reader/feeds sends the preferences as JSON text.
        let account = Account(preferences: "{\"timezone\": \"America/New_York\"}")
        let list = RelevanceList()
        list.introStore = introStore(account, requests)
        list.hasPlanNow = { true }
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        XCTAssertNotNil(list.intro(collection)?.card)

        list.dismissIntro()
        XCTAssertEqual(requests.sent.map(\.path), ["/profile/set_preference"])
        XCTAssertEqual(requests.sent.first?.parameters, ["relevance_intro_dismissed": "true"])
        XCTAssertNil(list.intro(collection), "The card goes before the server answers")
        let preferences = account.profile?["preferences"] as? [String: Any]
        XCTAssertEqual(preferences?["timezone"] as? String, "America/New_York", "The other preferences are kept")

        let dismissedOnTheWeb: [Any] = [["relevance_intro_dismissed": true], "{\"relevance_intro_dismissed\": true}"]
        for preferences in dismissedOnTheWeb {
            list.introStore = introStore(Account(preferences: preferences), Requests())
            XCTAssertNil(list.intro(collection), "Dismissed on the web: \(preferences)")
        }
    }

    /// Rule: in relevance order the request for new stories by hash carries the list's order, snapshot and sites, so the
    /// server places each one in its group; in any other order the request and which stories are fetched and offered
    /// stay as they were.
    func test_newStoriesAreAskedForWithTheSnapshotInRelevanceOrder_andAsBeforeInAnyOther() throws {
        let relevance = RealtimeStoryList(key: "folder:News|relevance|unread|0|false|5f1c2a9e3b", feedIds: ["74", "75"],
                                          oldestFirst: false, unreadOnly: true, intelligence: 0, showHiddenStories: false,
                                          loadedLastPage: false, relevanceSnapshot: "5f1c2a9e3b", relevanceFeeds: ["74", "75"])
        let asked = RealtimeNewStories.fetchParameters(hashes: ["74:n1", "75:n2"], list: relevance)
        XCTAssertEqual(asked["h"] as? [String], ["74:n1", "75:n2"])
        XCTAssertEqual(asked["include_hidden"] as? String, "true")
        XCTAssertEqual(asked["order"] as? String, "relevance")
        XCTAssertEqual(asked["relevance_snapshot"] as? String, "5f1c2a9e3b")
        XCTAssertEqual(asked["feeds"] as? [String], ["74", "75"])
        var site = relevance
        site.relevanceFeeds = []
        XCTAssertNil(RealtimeNewStories.fetchParameters(hashes: ["74:n1"], list: site)["feeds"],
                     "A site's pages name no sites, so neither does its request")

        let newest = RealtimeStoryList(key: "folder:News|newest|unread|0|false", feedIds: ["74", "75"], oldestFirst: false,
                                       unreadOnly: true, intelligence: 0, showHiddenStories: false, loadedLastPage: false)
        let before = RealtimeNewStories.fetchParameters(hashes: ["74:n1"], list: newest)
        XCTAssertEqual(before.keys.sorted(), ["h", "include_hidden"])

        let now = Date(timeIntervalSince1970: 1_000_000)
        func fetches(_ list: RealtimeStoryList) -> Bool {
            RealtimeNewStories.shouldFetch(storyHash: "74:old", feedId: "74", timestamp: 900_000, list: list, knownHashes: [],
                                           listedTimestamps: [999_000], now: now)
        }
        XCTAssertTrue(fetches(relevance), "The server places a story by its rank, not its date")
        XCTAssertFalse(fetches(newest), "Newest first still leaves an older story to paging")
        let hiddenByTraining: [String: Any] = ["story_hash": "74:h", "intelligence": ["feed": 0, "author": -1, "tags": 0, "title": 0]]
        XCTAssertTrue(RealtimeNewStories.isOffered(hiddenByTraining, list: relevance), "Relevance hides nothing by training")
        XCTAssertFalse(RealtimeNewStories.isOffered(hiddenByTraining, list: newest))
    }

    /// Rule: a new story the server placed above where the list's paging has reached joins the open list once, at its
    /// rank in its group, and nothing listed moves; one placed below waits for paging, one the list holds already or one
    /// without a place goes nowhere. The answer's counts, hidden count and newest date become the list's, so the group
    /// headers count the new stories.
    func test_aNewStoryAboveWherePagingReachedJoinsItsGroupAtItsRank_andOneBelowWaitsForPaging() throws {
        let loaded = [story("74:a", tier: 2, rank: 4 * span + 500), story("74:b", tier: 2, rank: 4 * span + 100),
                      story("74:c", tier: 0, rank: 2 * span + 900)]
        let (app, collection, key) = try openFolder("Relevance arrival test", stories: loaded)
        _ = app
        let list = RelevanceList()
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        let held = Set(["74:a", "74:b", "74:c"])
        let answer: [String: Any] = [
            "code": 1, "order": "relevance", "relevance_hidden": 3, "relevance_newest": 1_733_000_100,
            "relevance_counts": ["2": 5, "1": 1, "0": 13, "-1": 4, "-2": 6],
            "stories": [arrival("74:n1", tier: 2, rank: 4 * span + 300, timestamp: 1_733_000_500),
                        arrival("74:low", tier: 0, rank: 2 * span + 50, timestamp: 1_733_000_900),
                        arrival("74:b", tier: 2, rank: 4 * span + 100),
                        arrival("74:n3", tier: 1, rank: 3 * span + 10),
                        arrival("74:gone", timestamp: 1_733_009_999)],
        ]
        XCTAssertNil(list.takeArrivals(answer, snapshot: "0a0a0a0a0a", held: held), "Another snapshot's answer isn't this list's")
        let waiting = try XCTUnwrap(list.takeArrivals(answer, snapshot: "5f1c2a9e3b", held: held))
        XCTAssertEqual(waiting.compactMap { $0["story_hash"] as? String }, ["74:n1", "74:n3"],
                       "Below the cursor's rank waits for paging; a held or unplaced story goes nowhere")
        let state = try XCTUnwrap(list.state)
        XCTAssertEqual(state.counts[2], 5)
        XCTAssertEqual(state.hidden, 3)
        XCTAssertEqual(state.newest, 1_733_000_900, "Each placed story joined the snapshot; an unplaced one didn't")

        XCTAssertEqual(list.insertArrivals(waiting, collection: collection), ["74:n1", "74:n3"])
        let order = RelevanceList.stories(collection).compactMap { $0["story_hash"] as? String }
        XCTAssertEqual(order, ["74:a", "74:n1", "74:b", "74:n3", "74:c"])
        let all = RelevanceList.stories(collection)
        XCTAssertEqual(list.header(tier: 2, all: all)?.count, 5, "Highly relevant counts the new story")
        XCTAssertEqual(list.header(tier: 1, all: all)?.count, 1)
        XCTAssertEqual(list.insertArrivals(waiting, collection: collection), [], "A story the list holds joins it once")
        XCTAssertEqual(RelevanceList.stories(collection).count, 5)

        let ended = RelevanceListState(key: "74:order")
        RelevanceRules.takeAnswer(ended, firstPage(cursor: nil))
        XCTAssertEqual(RelevanceRules.arrivalPlaces(ended, [arrival("74:any", tier: -2, rank: 10)], held: []), [.insert],
                       "Once paging has reached the end, every placed story joins at its place")
    }

    /// Rule: the server refusing a new story's place, or a page, because the list's order is out of date places nothing
    /// and changes no count; the list says "New stories arrived after this order was made." above its first group with
    /// Refresh, whether or not the card was dismissed.
    func test_aRefusedOrderPlacesNothing_andSaysItIsOutOfDateWithRefresh() throws {
        let collection = StoriesCollection()
        collection.isRiverView = true
        collection.activeFolder = "Relevance refusal test"
        let key = try XCTUnwrap(collection.orderKey)
        let list = RelevanceList()
        list.introStore = introStore(Account(preferences: ["relevance_intro_dismissed": true]), Requests())
        list.hasPlanNow = { true }
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        XCTAssertNil(list.intro(collection))

        let refused: [String: Any] = ["code": -1, "relevance_reason": "expired", "message": "Refresh to see the latest order.",
                                      "relevance_counts": ["2": 99],
                                      "stories": [arrival("74:n1", tier: 2, rank: 4 * span + 300)]]
        XCTAssertEqual(list.takeArrivals(refused, snapshot: "5f1c2a9e3b", held: [])?.count, 0, "Nothing is placed")
        XCTAssertEqual(list.state?.counts[2], 3, "The counts stay the list's")
        let intro = try XCTUnwrap(list.intro(collection))
        XCTAssertEqual(intro.lineText, "New stories arrived after this order was made.")
        XCTAssertEqual(intro.lineAction, "Refresh")

        let paged = RelevanceList()
        paged.introStore = introStore(Account(preferences: [:]), Requests())
        paged.hasPlanNow = { true }
        XCTAssertTrue(paged.takeAnswer(firstPage(), key: key, page: 1))
        XCTAssertTrue(paged.takeAnswer(["code": -1, "relevance_reason": "expired", "stories": []], key: key, page: 2))
        XCTAssertTrue(paged.listEnded, "A refused page ends the list where it is")
        XCTAssertEqual(paged.intro(collection), RelevanceIntro(card: .first, line: .stale))
    }

    // MARK: - Round 71: the new stories request and row, and three list behaviours

    /// Rule: in relevance order the fetch of new stories names every site of the folder's pages, so it goes as a POST
    /// with every parameter in its body, the arrays as the h[] and feeds[] fields the river endpoint reads; any other
    /// list's fetch stays a GET.
    func test_newStoriesInRelevanceOrderAreAskedForInAPostBody_andWithAGetInAnyOther() throws {
        let feeds = (1...800).map(String.init)
        let relevance = RealtimeStoryList(key: "folder:Big|relevance|unread|0|false|5f1c2a9e3b", feedIds: Set(feeds),
                                          oldestFirst: false, unreadOnly: true, intelligence: 0, showHiddenStories: false,
                                          loadedLastPage: false, relevanceSnapshot: "5f1c2a9e3b", relevanceFeeds: feeds)
        XCTAssertTrue(RealtimeNewStories.fetchIsPost(list: relevance))
        let parameters = RealtimeNewStories.fetchParameters(hashes: ["74:n1", "75:n2"], list: relevance)
        var error: NSError?
        let request = AFHTTPRequestSerializer().request(withMethod: "POST", urlString: "https://localhost/reader/river_stories",
                                                        parameters: parameters, error: &error)
        XCTAssertNil(error)
        XCTAssertNil(request.url?.query, "Nothing rides in the address")
        let fields = String(decoding: try XCTUnwrap(request.httpBody), as: UTF8.self).split(separator: "&")
            .compactMap { String($0).removingPercentEncoding }
        XCTAssertEqual(fields.filter { $0.hasPrefix("feeds[]=") }.count, 800)
        XCTAssertEqual(fields.filter { $0.hasPrefix("h[]=") }, ["h[]=74:n1", "h[]=75:n2"])
        for field in ["include_hidden=true", "order=relevance", "relevance_snapshot=5f1c2a9e3b"] {
            XCTAssertTrue(fields.contains(field), field)
        }

        let newest = RealtimeStoryList(key: "folder:Big|newest|unread|0|false", feedIds: Set(feeds), oldestFirst: false,
                                       unreadOnly: true, intelligence: 0, showHiddenStories: false, loadedLastPage: false)
        XCTAssertFalse(RealtimeNewStories.fetchIsPost(list: newest), "Any other order asks with a GET, as before")
    }

    /// Rule: while new stories wait, a list drawn in its groups leads with the inline "N new stories" row, once, above
    /// the first run card and the first group, where the web puts it; with nothing waiting the row isn't there.
    func test_aGroupedListLeadsWithTheNewStoriesRowWhileStoriesWait_aboveTheCard() throws {
        let (newStories, group, intro) = (2, 3, 4)
        let (app, collection, key) = try openFolder("Relevance new stories row test", stories: [story("74:a", tier: 2)])
        let list = RelevanceList.shared
        list.introStore = introStore(Account(preferences: [:]), Requests())
        list.hasPlanNow = { true }
        defer {
            list.introStore = RelevanceIntroStore.live
            list.hasPlanNow = { RelevanceList.hasPlan }
            _ = list.takeAnswer(["code": 1, "order": "newest", "stories": []], key: key, page: 1)
        }
        let controller = WaitingStoriesController()
        controller.appDelegate = app
        controller.storiesCollection = collection
        func rows() throws -> [[String: Any]] {
            try XCTUnwrap(controller.perform(NSSelectorFromString("buildVisibleStoryRows"))?.takeUnretainedValue()
                as? [[String: Any]])
        }
        func types() throws -> [Int] { try rows().map { $0["type"] as? Int ?? -1 } }
        XCTAssertTrue(list.takeAnswer(firstPage(), key: key, page: 1))
        controller.waiting = 3
        let waiting = try types()
        XCTAssertEqual(Array(waiting.prefix(3)), [newStories, intro, group], "The row leads, then the card, then the groups")
        XCTAssertEqual(waiting.filter { $0 == newStories }.count, 1)

        // RelevanceTests.swift: scroll reading asks which story each row comes before (FeedDetailObjCViewController.m).
        controller.setValue(try rows(), forKey: "visibleStoryRows")
        let selector = NSSelectorFromString("storyLocationForScrollingAtIndexPath:")
        typealias Location = @convention(c) (AnyObject, Selector, NSIndexPath) -> Int
        let location = unsafeBitCast(controller.method(for: selector), to: Location.self)
        XCTAssertEqual(location(controller, selector, IndexPath(row: 1, section: 0) as NSIndexPath), 0,
                       "The card under the row comes before the first story, so scrolling to it marks nothing read")

        controller.waiting = 0
        XCTAssertEqual(try types().first, intro, "Nothing waiting, no row")
    }

    /// Rule: in the card and grid layouts a new story placed in its group is brought into view, the first placed when
    /// several are, and the cards the list passes on its way stay unread when scrolling meets them again, until the list
    /// opens again. Stories pinned at the top of any other list ask for no such scroll and hold nothing.
    func test_cardsBringTheFirstPlacedStoryIntoView_andLeaveTheCardsTheyPassUnread() async throws {
        let controller = CardsController()
        controller.view = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: 780))
        let arrivals = controller.storyCache.newStoryArrivals
        func settled() async throws {
            let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while arrivals.isSettling, Date() < deadline { try await Task.sleep(nanoseconds: 20_000_000) }
            XCTAssertFalse(arrivals.isSettling, "The cards settle")
        }
        controller.presentNewStories(atBottom: false, inPlace: false, insert: { ["74:top"] }, reload: {})
        XCTAssertNil(controller.storyCache.placedArrival, "A story pinned at the top asks for no scroll to it")
        XCTAssertFalse(arrivals.marksOnScroll("74:pushed"), "Cards settle while they slide")
        try await settled()
        XCTAssertTrue(arrivals.marksOnScroll("74:pushed"), "In any other list a card is marked once the cards settle")

        controller.presentNewStories(atBottom: false, inPlace: true, insert: { ["74:n1", "74:n3"] }, reload: {})
        XCTAssertEqual(controller.storyCache.placedArrival?.hash, "74:n1", "The first story placed comes into view")
        XCTAssertFalse(arrivals.marksOnScroll("74:passed"), "No card is marked read while the list moves")
        try await settled()
        XCTAssertFalse(arrivals.marksOnScroll("74:passed"), "A card the list passed stays unread when scrolling meets it again")
        XCTAssertTrue(arrivals.marksOnScroll("74:other"), "A card the reader scrolls past is marked as before")

        controller.cancelNewStoriesArrival()
        XCTAssertTrue(arrivals.marksOnScroll("74:passed"), "Once the list opens again, nothing is held")
    }

    /// Rule: a list that just opened in relevance order never opens its first story by itself on the iPad, so opening
    /// it marks nothing read; in any other order the iPad opens it as before, and the phone follows its setting.
    func test_theIPadOpensNoStoryByItselfInRelevanceOrder_andTheFirstStoryInAnyOther() {
        func opens(relevance: Bool, phone: Bool = false, overlay: Bool = false, preference: String? = nil) -> Bool {
            StoryInitialSelectionDecision.shouldAutomaticallyOpenFirstStory(feedOpeningPreference: preference, isPhone: phone,
                                                                            isDashboard: false, usesOverlay: overlay,
                                                                            inRelevanceOrder: relevance)
        }
        XCTAssertFalse(opens(relevance: true))
        XCTAssertFalse(opens(relevance: true, overlay: true), "Nor in the overlay layout")
        XCTAssertFalse(opens(relevance: true, preference: "story"))
        XCTAssertTrue(opens(relevance: false), "Any other order opens the first story on the iPad, as before")
        XCTAssertTrue(opens(relevance: false, overlay: true))
        XCTAssertEqual(opens(relevance: true, phone: true, preference: "story"), opens(relevance: false, phone: true, preference: "story"),
                       "The phone follows its setting in every order")
    }
}

/// RelevanceTests.swift: a story list with new stories waiting, which shows the inline row (NewStoriesPill.swift).
@MainActor private final class WaitingStoriesController: FeedDetailViewController {
    var waiting = 0
    override var newStoriesRowCount: Int { waiting }
    override var newStoriesRowAtBottom: Bool { false }
    override var isLegacyTable: Bool { true }
}

/// RelevanceTests.swift: a story list in the card or grid layout.
@MainActor private final class CardsController: FeedDetailViewController {
    override var isLegacyTable: Bool { false }
}
