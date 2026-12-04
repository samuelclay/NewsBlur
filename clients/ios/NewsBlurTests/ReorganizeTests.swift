// ReorganizeTests.swift: Reorganize with AI on iOS (Classes/Reorganize). The decision queue and its optimistic
// controls in ReorganizeViewModel.swift, lock saves, the sentences ReorganizeWords.swift builds from the server's
// codes and counts, and which layout ReorganizeViewController.swift picks for a sheet.
import XCTest

@testable import NewsBlur

/// ReorganizeTests.swift answers the view model's requests by hand, so a test decides when each one lands.
final class ReorganizeFakeTransport: ReorganizeTransport {
    struct Request {
        let path: String
        let parameters: [String: String]
        let completion: (ReorganizeFields?) -> Void
    }

    private(set) var requests: [Request] = []

    func get(_ path: String, completion: @escaping (ReorganizeFields?) -> Void) {
        requests.append(Request(path: path, parameters: [:], completion: completion))
    }

    func post(_ path: String, parameters: [String: String], completion: @escaping (ReorganizeFields?) -> Void) {
        requests.append(Request(path: path, parameters: parameters, completion: completion))
    }

    func sent(_ path: String) -> [Request] {
        requests.filter { $0.path == path }
    }

    /// Answers `request` and waits until ReorganizeViewModel.swift has taken the answer: it is read on
    /// ReorganizeAnswerReader's queue and taken on the main thread after, so the test looks only then.
    func answer(_ request: Request, _ payload: [String: Any]?) {
        request.completion(payload.map { ReorganizeFields($0) })
        ReorganizeAnswerReader.queue.sync {}
        let taken = XCTestExpectation(description: "the answer is taken on the main thread")
        DispatchQueue.main.async { taken.fulfill() }
        XCTWaiter().wait(for: [taken], timeout: 5)
    }
}

/// Payloads shaped like apps/reorganize/views.py's, cut down to what each test reads.
enum ReorganizeFixtures {
    static func side(_ label: String, folder: String, pressed: Bool) -> [String: Any] {
        ["label": label, "folder_id": folder, "jump": true, "folder_locked": false, "chooser": label == "to",
         "pill": NSNull(), "choices": true, "pressed": pressed, "declined": pressed]
    }

    static func move(_ id: String, feedId: Int, turnedDown: Bool) -> [String: Any] {
        ["id": id, "feed_id": feedId, "source_id": "[\"Old\"]", "proposed_id": "[\"New\"]", "destination_id": "[\"New\"]",
         "redirected": false, "removes_copy": false, "outcome": turnedDown ? "stay" : "move", "offered": true,
         "happens": !turnedDown, "turned_down": turnedDown, "filters": ["all"], "reason": "Fits with the others.",
         "merge_from": NSNull(), "kept_in": NSNull(), "merge_governs": false, "fate": NSNull(), "stale": NSNull(),
         "in": side("from", folder: "[\"Old\"]", pressed: turnedDown), "out": side("to", folder: "[\"New\"]", pressed: turnedDown),
         "route": ["buttons": ["move", "both", "stay"], "pressed": turnedDown ? "stay" : "move", "move_disabled": false]]
    }

    /// A review whose moves m1 and m2 are turned down or not, as the server last saved them.
    static func review(m1: Bool, m2: Bool) -> [String: Any] {
        let rejected = [m1, m2].filter { $0 }.count
        return ["level": "none", "titles": ["11": "Daring Fireball", "12": "Six Colors"],
                "folders": [:], "moves": [move("m1", feedId: 11, turnedDown: m1), move("m2", feedId: 12, turnedDown: m2)],
                "ops": [], "dead": [], "adds": [], "cards": [], "unchanged": [],
                "tally": ["approved": 2 - rejected, "rejected": rejected, "open": 0],
                "dead_groups": [], "suggest": ["shown": 0, "total": 0, "counts": [:], "level": "none", "room": NSNull(), "adding": 0],
                "outline": [], "preview": ["folders": [], "foot": [:]], "chooser": [], "can_apply": true]
    }

    /// The same review as a request without `preview=1` gets it (apps/reorganize/views.py _wants_preview).
    static func reviewWithoutPreview(m1: Bool, m2: Bool) -> [String: Any] {
        var review = review(m1: m1, m2: m2)
        review.removeValue(forKey: "preview")
        return review
    }

    static func setup(own: [[String]], unlocked: [[String]]) -> [String: Any] {
        let rows = (own.map { ($0, "own") } + unlocked.map { ($0, nil as String?) }).map { path, lock -> [String: Any] in
            ["path": path, "name": path.last ?? "", "depth": path.count - 1, "sites": 5, "lock": lock ?? NSNull()]
        }
        return ["folders": rows, "sites_sent": 40, "total_sites": 40]
    }

    static func status(review: [String: Any]?, setup: [String: Any] = setup(own: [], unlocked: [["Tech"]]),
                       locks: [String: Any] = ["keep": [], "skip": []]) -> [String: Any] {
        var proposal: Any = NSNull()
        if let review {
            proposal = ["id": "p1", "status": "ready", "level": "reorganize", "sites": 40, "review": review] as [String: Any]
        }
        return ["code": 1, "limits": ["can_apply": true, "limit": 10, "remaining": 9], "locks": locks, "setup": setup,
                "proposal": proposal]
    }

    static func saved(_ review: [String: Any]) -> [String: Any] {
        ["code": 1, "decisions": [:], "review": review]
    }

    static func actions(_ request: ReorganizeFakeTransport.Request) -> [[String: String]] {
        let data = Data((request.parameters["actions"] ?? "[]").utf8)
        return (try? JSONSerialization.jsonObject(with: data) as? [[String: String]]) ?? []
    }

    static func paths(_ json: String?) -> Set<[String]> {
        let data = Data((json ?? "[]").utf8)
        return Set((try? JSONSerialization.jsonObject(with: data) as? [[String]]) ?? [])
    }
}

@MainActor
final class Test_ReorganizeDecisionQueue: XCTestCase {
    private var transport: ReorganizeFakeTransport!
    private var viewModel: ReorganizeViewModel!

    override func setUp() {
        super.setUp()
        transport = ReorganizeFakeTransport()
        viewModel = ReorganizeViewModel(transport: transport, subscribesToSocket: false)
        viewModel.start()
        transport.answer(transport.sent("/reorganize/status")[0], ReorganizeFixtures.status(review: ReorganizeFixtures.review(m1: false, m2: false)))
    }

    override func tearDown() {
        viewModel.close()
        viewModel = nil
        transport = nil
        super.tearDown()
    }

    private func turnedDown(_ moveId: String) -> Bool {
        guard let move = viewModel.review?.movesById[moveId] else {
            XCTFail("\(moveId) is missing from the review")
            return false
        }
        return viewModel.sidePressed(move, move.outSide)
    }

    // Rule: one request at a time, and every tap made while it answers goes in the next request's one
    // `actions` list. Sending each tap as it happens lets two saves race and land out of order.
    func test_tapsMadeDuringASaveGoTogetherInTheNextRequest() {
        viewModel.decide(.toggleMove(id: "m1"))
        viewModel.decide(.toggleMove(id: "m2"))
        viewModel.decide(.route(id: "m1", value: "both"))

        let first = transport.sent("/reorganize/decisions")
        XCTAssertEqual(first.count, 1, "the later taps wait for the first save")
        XCTAssertEqual(first[0].parameters["proposal_id"], "p1")
        XCTAssertEqual(ReorganizeFixtures.actions(first[0]), [["do": "toggle_move", "id": "m1"]])

        transport.answer(first[0], ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: false)))

        let all = transport.sent("/reorganize/decisions")
        XCTAssertEqual(all.count, 2)
        XCTAssertEqual(ReorganizeFixtures.actions(all[1]), [["do": "toggle_move", "id": "m2"],
                                                            ["do": "route", "id": "m1", "value": "both"]])
    }

    // Rule: a tap flips its own control at once and keeps it until the answer to the last queued tap, which
    // is then the truth. Rendering an earlier answer flips the newer tap back for a moment; keeping the
    // overlay after the last answer flips a saved tap back.
    func test_tappedControlsHoldUntilTheLastAnswerThenTheServerDecides() {
        viewModel.decide(.toggleMove(id: "m1"))
        XCTAssertTrue(turnedDown("m1"), "the tapped ✗ shows pressed before the server answers")

        viewModel.decide(.toggleMove(id: "m2"))
        let first = transport.sent("/reorganize/decisions")[0]
        transport.answer(first, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: false)))
        XCTAssertTrue(turnedDown("m2"), "an answer that predates the m2 tap doesn't undo it on screen")

        let second = transport.sent("/reorganize/decisions")[1]
        transport.answer(second, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: true)))
        XCTAssertTrue(turnedDown("m1"))
        XCTAssertTrue(turnedDown("m2"))
        XCTAssertEqual(viewModel.review?.tally["rejected"], 2, "the server's tally is shown")

        // The server may answer differently than the tap guessed; its answer wins.
        viewModel.decide(.toggleMove(id: "m1"))
        let third = transport.sent("/reorganize/decisions")[2]
        transport.answer(third, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: true)))
        XCTAssertTrue(turnedDown("m1"))
    }

    // Rule: a refused save drops every tap not yet saved and shows the review the refusal carries, with
    // the error. Keeping the queue would send taps made against a review the server no longer has.
    func test_refusedSaveDropsUnsavedTapsAndShowsTheServersReview() {
        viewModel.decide(.toggleMove(id: "m1"))
        viewModel.decide(.toggleMove(id: "m2"))

        let first = transport.sent("/reorganize/decisions")[0]
        transport.answer(first, ["code": -1, "reason": "invalid_decisions", "review": ReorganizeFixtures.review(m1: false, m2: false)])

        XCTAssertFalse(turnedDown("m1"))
        XCTAssertFalse(turnedDown("m2"))
        XCTAssertEqual(viewModel.reviewError, "decisions_failed")
        XCTAssertEqual(transport.sent("/reorganize/decisions").count, 1, "the dropped m2 tap is never sent")
        XCTAssertEqual(transport.sent("/reorganize/status").count, 2, "the screen reloads what the server has")
    }

    // Rule: a refusal because another device replaced the proposal says so, rather than a generic failure.
    func test_refusalForAReplacedProposalSaysSo() {
        viewModel.decide(.toggleMove(id: "m1"))
        transport.answer(transport.sent("/reorganize/decisions")[0], ["code": -1, "reason": "replaced"])
        XCTAssertEqual(viewModel.reviewError, "replaced")
    }

    // Rule: the server sends the Final preview only to requests with preview=1, so switching to it
    // fetches it once, and every save made while it shows asks for it again. A save without it answers
    // a review with no preview, and the Final preview would empty out under the reader's tap.
    func test_finalPreviewIsAskedForOnlyWhileItShows() {
        viewModel.loadStatus()
        transport.answer(transport.sent("/reorganize/status")[1],
                         ReorganizeFixtures.status(review: ReorganizeFixtures.reviewWithoutPreview(m1: false, m2: false)))
        viewModel.decide(.toggleMove(id: "m1"))
        let folderSave = transport.sent("/reorganize/decisions")[0]
        XCTAssertNil(folderSave.parameters["preview"], "By folder doesn't pay for the preview")
        transport.answer(folderSave, ReorganizeFixtures.saved(ReorganizeFixtures.reviewWithoutPreview(m1: true, m2: false)))

        viewModel.setReviewView("preview")
        let fetch = transport.sent("/reorganize/status?preview=1")
        XCTAssertEqual(fetch.count, 1, "the switch fetches the preview the review in hand lacks")
        XCTAssertTrue(viewModel.previewPending)
        transport.answer(fetch[0], ReorganizeFixtures.status(review: ReorganizeFixtures.review(m1: true, m2: false)))
        XCTAssertFalse(viewModel.previewPending)

        viewModel.decide(.toggleMove(id: "m2"))
        let previewSave = transport.sent("/reorganize/decisions")[1]
        XCTAssertEqual(previewSave.parameters["preview"], "1")
        transport.answer(previewSave, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: true)))
        XCTAssertFalse(viewModel.previewPending)
        XCTAssertEqual(transport.sent("/reorganize/status?preview=1").count, 1, "an answer with the preview needs no fetch")
    }

    // Rule: Apply waits for every decision still being saved, so it applies the reader's latest choices.
    func test_applyWaitsForTheDecisionsBeingSaved() {
        viewModel.decide(.toggleMove(id: "m1"))
        viewModel.apply()
        XCTAssertTrue(transport.sent("/reorganize/apply").isEmpty, "apply runs only after the save lands")

        transport.answer(transport.sent("/reorganize/decisions")[0], ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: false)))
        let apply = transport.sent("/reorganize/apply")
        XCTAssertEqual(apply.count, 1)
        XCTAssertEqual(apply.first?.parameters["proposal_id"], "p1")
    }

    // Rule: a save that fails while Apply waits cancels the apply, since the review it would apply changed.
    func test_failedSaveCancelsTheWaitingApply() {
        viewModel.decide(.toggleMove(id: "m1"))
        viewModel.apply()
        transport.answer(transport.sent("/reorganize/decisions")[0], nil)

        XCTAssertTrue(transport.sent("/reorganize/apply").isEmpty)
        XCTAssertFalse(viewModel.applying)
    }
}

@MainActor
final class Test_ReorganizeLocks: XCTestCase {
    private var transport: ReorganizeFakeTransport!
    private var viewModel: ReorganizeViewModel!

    override func setUp() {
        super.setUp()
        transport = ReorganizeFakeTransport()
        viewModel = ReorganizeViewModel(transport: transport, subscribesToSocket: false)
        viewModel.start()
    }

    override func tearDown() {
        viewModel.close()
        viewModel = nil
        transport = nil
        super.tearDown()
    }

    // Rule: a lock save sends every folder the setup rows show locked on their own as `skip`, and `keep`
    // empty, so a legacy keep lock (which the server reports in `locks.keep`) is folded into skip, not lost.
    func test_lockSaveSendsEveryOwnLockAsSkip() {
        let setup = ReorganizeFixtures.setup(own: [["Tech"]], unlocked: [["News"], ["News", "World"]])
        transport.answer(transport.sent("/reorganize/status")[0],
                         ReorganizeFixtures.status(review: nil, setup: setup, locks: ["keep": [["Tech"]], "skip": []]))

        viewModel.toggleLock(["News"])

        let save = transport.sent("/reorganize/locks")
        XCTAssertEqual(save.count, 1)
        XCTAssertEqual(save[0].parameters["keep"], "[]")
        XCTAssertEqual(ReorganizeFixtures.paths(save[0].parameters["skip"]), [["Tech"], ["News"]])
        XCTAssertTrue(viewModel.isLockedWithParent(["News", "World"]), "a subfolder shows locked with its parent at once")
    }

    // Rule: toggles made while a lock save answers go out after it as one save with the latest locks.
    // Two saves in flight can land out of order and leave the older set of locks stored.
    func test_lockTogglesDuringASaveGoOutAfterItWithTheLatestLocks() {
        let setup = ReorganizeFixtures.setup(own: [], unlocked: [["News"], ["Sports"], ["Music"]])
        transport.answer(transport.sent("/reorganize/status")[0], ReorganizeFixtures.status(review: nil, setup: setup))

        viewModel.toggleLock(["News"])
        viewModel.toggleLock(["Sports"])
        viewModel.toggleLock(["Music"])
        viewModel.toggleLock(["Sports"])
        XCTAssertEqual(transport.sent("/reorganize/locks").count, 1)

        let answered = ReorganizeFixtures.setup(own: [["News"]], unlocked: [["Sports"], ["Music"]])
        transport.answer(transport.sent("/reorganize/locks")[0], ["code": 1, "setup": answered, "review": NSNull()])

        let saves = transport.sent("/reorganize/locks")
        XCTAssertEqual(saves.count, 2)
        XCTAssertEqual(ReorganizeFixtures.paths(saves[1].parameters["skip"]), [["News"], ["Music"]])
        XCTAssertTrue(viewModel.isOwnLock(["Music"]), "the newer toggle isn't undone by the older answer")
    }
}

@MainActor
final class Test_ReorganizeWords: XCTestCase {
    // ReorganizeTests.swift checks English sentences, so it pins the interface language while each test runs.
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

    // Rule: counts pick the singular or plural sentence from Localizable.stringsdict and group their digits.
    // A key that drifts from its stringsdict entry shows "1 changes"; a selector-only count (%1) that is
    // also printed shows the raw number twice.
    func test_countsPickTheirPluralSentence() {
        XCTAssertEqual(ReorganizeWords.applyButton(1), "Apply 1 change")
        XCTAssertEqual(ReorganizeWords.applyButton(1_200), "Apply 1,200 changes")
        XCTAssertEqual(ReorganizeWords.cardCount(before: 12, after: 1), "12 → 1 site")
        XCTAssertEqual(ReorganizeWords.cardCount(before: 1, after: 1_500), "1 → 1,500 sites")
        XCTAssertEqual(ReorganizeWords.cardCount(before: 4, after: 4), "4 sites")
    }

    // Rule: a skipped change names the top level (a null folder) and a folder the proposal doesn't know
    // ("") as the web does, and a site the reader no longer follows (a null site) in words.
    func test_skippedChangesNameTheTopLevelAndUnknownFolders() {
        func item(_ what: String, _ names: [String: Any]) -> ReorganizeSkippedItem {
            ReorganizeSkippedItem(ReorganizeFields(["id": "m1", "what": what, "names": names, "reason": "locked"]))
        }
        XCTAssertEqual(ReorganizeWords.skippedTitle(item("move", ["site": "Daring Fireball", "folder": NSNull()])),
                       "Move Daring Fireball to Top level")
        XCTAssertEqual(ReorganizeWords.skippedTitle(item("nest", ["folder": "", "parent": "Tech"])),
                       "Put a folder inside Tech")
        XCTAssertEqual(ReorganizeWords.skippedTitle(item("mute", ["site": NSNull()])),
                       "Mute a site you no longer follow")
    }

    // Rule: a skip code the app doesn't know yet still reads as a sentence, never as the raw code.
    func test_unknownSkipReasonFallsBackToASentence() {
        XCTAssertEqual(ReorganizeWords.skipReason("a_code_from_a_newer_server"), "This change couldn't be made.")
    }
}

final class Test_ReorganizeLayout: XCTestCase {
    // Rule: phones always get the stacked layout with the Overview sheet (even sideways, where the sheet is
    // wide but too short for a sidebar), and an iPad or Mac sheet gets the list beside the sidebar unless
    // its window is narrow.
    func test_phonesStackAndWideSheetsSitSideBySide() {
        XCTAssertFalse(ReorganizeLayout.isRegular(width: 402, isPhone: true), "iPhone 17 Pro upright")
        XCTAssertFalse(ReorganizeLayout.isRegular(width: 956, isPhone: true), "iPhone 17 Pro Max sideways")
        XCTAssertTrue(ReorganizeLayout.isRegular(width: 744, isPhone: false), "iPad mini upright")
        XCTAssertTrue(ReorganizeLayout.isRegular(width: 1_366, isPhone: false), "iPad Pro 13-inch sideways")
        XCTAssertFalse(ReorganizeLayout.isRegular(width: 507, isPhone: false), "iPad in a half-width split")
    }
}

final class Test_ReorganizePrompt: XCTestCase {
    // Rule: the growth prompt's "your N sites" counts every site the reader follows, muted ones included, as
    // the web and Android do, since a proposal covers muted sites too. Counting only the flat feed list's
    // "feeds" leaves out the muted sites it keeps in "inactive_feeds".
    func test_promptCountsMutedSitesToo() {
        let results: [AnyHashable: Any] = [
            "feeds": ["1": ["id": 1, "active": true], "2": ["id": 2, "active": true]],
            "inactive_feeds": ["3": ["id": 3, "active": false]],
            "organize_prompt_due": true,
        ]
        XCTAssertEqual(ReorganizePrompt.siteCount(in: results), 3)
    }
}
