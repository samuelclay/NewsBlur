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

/// Payloads shaped like apps/reorganize/views.py's answers on a team (the team's status, its summaries), cut down to
/// what each test reads (ReorganizeTeam.swift).
enum ReorganizeTeamFixturesForTests {
    static let teamName = "Harbor Dispatch"
    static let devon: [String: Any] = ["user_id": 8, "username": "devon"]
    static let me: [String: Any] = ["user_id": 7, "username": "maya"]

    static func limits(sitesLeft: Int = 9_986) -> [String: Any] {
        ["can_apply": true, "limit": 10, "remaining": 9, "sites_left": sitesLeft, "team_name": teamName]
    }

    /// A person's own status for an owner or manager (team_run set), or for a member (team_run null).
    static func ownStatus(manager: Bool, proposal: Any = NSNull(), teamFolder: Bool = true) -> [String: Any] {
        var setup = ReorganizeFixtures.setup(own: [], unlocked: [["Tech"]])
        if teamFolder { setup["team_folder"] = ["name": teamName, "sites": 12] }
        return ["code": 1, "user_id": 7, "limits": limits(), "locks": ["keep": [], "skip": []], "setup": setup, "proposal": proposal,
                "team_run": manager ? ["team_id": 1, "team_name": teamName] as Any : NSNull()]
    }

    /// The team's status: Archive is under the team's own "keep" lock, Ledger is read personally and left out of
    /// every run, Metro is open.
    static func teamStatus(proposal: Any = NSNull(), sitesLeft: Int = 9_986) -> [String: Any] {
        let rows: [[String: Any]] = [
            ["path": ["Archive"], "name": "Archive", "depth": 0, "sites": 1, "lock": "own"],
            ["path": ["Ledger"], "name": "Ledger", "depth": 0, "sites": 2, "lock": "own"],
            ["path": ["Metro"], "name": "Metro", "depth": 0, "sites": 5, "lock": NSNull()],
        ]
        return ["code": 1, "scope": "team", "user_id": 7, "team_run": ["team_id": 1, "team_name": teamName],
                "limits": limits(sitesLeft: sitesLeft),
                "tree": [["path": [], "feed_ids": [], "left_out": NSNull()], ["path": ["Archive"], "feed_ids": [3], "left_out": NSNull()],
                         ["path": ["Ledger"], "feed_ids": [1, 2], "left_out": "read_mode"],
                         ["path": ["Metro"], "feed_ids": [4, 5, 6, 7, 8], "left_out": NSNull()]],
                "pinned_feed_ids": [1, 2], "locks": ["keep": [["Archive"]], "skip": []],
                "setup": ["folders": rows, "sites_sent": 5, "total_sites": 8], "proposal": proposal, "superseded_undo": NSNull()]
    }

    static func teamProposal(_ id: String = "t1", status: String = "ready", version: Int = 3, decidedBy: [String: Any]? = nil,
                             review: [String: Any]? = ReorganizeFixtures.review(m1: false, m2: false)) -> [String: Any] {
        var proposal: [String: Any] = ["id": id, "status": status, "scope": "team", "team_id": 1, "level": "reorganize",
                                       "made_by": devon, "decisions_version": version, "decided_by": decidedBy ?? NSNull()]
        if let review, status == "ready" { proposal["review"] = review }
        if status == "applied" {
            proposal["can_undo"] = true
            proposal["applied_by"] = devon
        }
        return proposal
    }
}

@MainActor
final class Test_ReorganizeTeamRun: XCTestCase {
    private var transport: ReorganizeFakeTransport!
    private var viewModel: ReorganizeViewModel!
    private var previousLanguage: Any?
    private typealias Team = ReorganizeTeamFixturesForTests

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        transport = ReorganizeFakeTransport()
        viewModel = ReorganizeViewModel(transport: transport, subscribesToSocket: false)
        viewModel.start()
    }

    override func tearDown() {
        viewModel.close()
        viewModel = nil
        transport = nil
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    private func lastRequest(_ path: String) -> ReorganizeFakeTransport.Request? {
        transport.sent(path).last
    }

    /// Opens Team folders for a manager: their own status, the switch, and the team's status with `proposal`.
    private func openTeamFolders(proposal: Any = NSNull(), sitesLeft: Int = 9_986) {
        transport.answer(transport.sent("/reorganize/status")[0], Team.ownStatus(manager: true))
        viewModel.switchScope(.team)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: proposal, sitesLeft: sitesLeft))
    }

    // Rule: a teammate's own Set up shows the team's folder as its first, locked row, which is no lock the app saves,
    // and a lock save's answer, which carries no team folder, keeps it; a status without it drops it. Taking a lock
    // save's setup as it is drops the band at the first toggle.
    func test_aTeammatesOwnSetUpKeepsTheTeamFolderBandOutOfItsLocksAndThroughALockSave() {
        transport.answer(transport.sent("/reorganize/status")[0], Team.ownStatus(manager: false))
        XCTAssertEqual(viewModel.setup?.teamFolder?.name, Team.teamName)
        XCTAssertEqual(viewModel.setup?.teamFolder?.sites, 12)
        XCTAssertEqual(viewModel.sitesSent, 40, "the team's sites are never among the sites sent")

        viewModel.toggleLock(["Tech"])
        let save = transport.sent("/reorganize/locks")[0]
        XCTAssertEqual(ReorganizeFixtures.paths(save.parameters["skip"]), [["Tech"]], "the band is never a lock")
        XCTAssertEqual(save.parameters["keep"], "[]")
        XCTAssertEqual(viewModel.lockedFolderCount, 1)
        transport.answer(save, ["code": 1, "setup": ReorganizeFixtures.setup(own: [["Tech"]], unlocked: []), "review": NSNull()])
        XCTAssertEqual(viewModel.setup?.teamFolder?.name, Team.teamName, "a lock save's answer has no band, and the band stays")
        XCTAssertEqual(viewModel.setup?.ownLockPaths, [["Tech"]])

        viewModel.loadStatus()
        transport.answer(transport.sent("/reorganize/status").last!, Team.ownStatus(manager: false, teamFolder: false))
        XCTAssertNil(viewModel.setup?.teamFolder, "a status without the team's folder, as after leaving the team, drops it")
    }

    // Rule: only an owner or manager (team_run set) gets My folders and Team folders; a member, an account on no team
    // and an answer from an older server without the team's keys get nothing new and send nothing team shaped.
    func test_onlyAnOwnerOrManagerGetsTheSwitchAndAnAnswerWithoutTeamKeysChangesNothing() {
        transport.answer(transport.sent("/reorganize/status")[0], Team.ownStatus(manager: false))
        XCTAssertNil(viewModel.teamRun, "a member has no switch")
        viewModel.switchScope(.team)
        XCTAssertEqual(viewModel.scope, .personal)
        XCTAssertTrue(transport.requests.allSatisfy { !$0.path.contains("scope=team") && $0.parameters["scope"] == nil })

        let older = ReorganizeFixtures.status(review: nil)
        viewModel.loadStatus()
        transport.answer(transport.sent("/reorganize/status").last!, older)
        XCTAssertNil(viewModel.teamRun)
        XCTAssertNil(viewModel.setup?.teamFolder)
        XCTAssertNil(viewModel.limits?.teamName)
        XCTAssertNil(viewModel.proposeRefusal, "an older answer's Set up reads as today")
        viewModel.toggleLock(["Tech"])
        XCTAssertNil(transport.sent("/reorganize/locks")[0].parameters["scope"])
        XCTAssertTrue(transport.requests.allSatisfy { !$0.path.contains("scope=team") && $0.parameters["scope"] == nil })

        transport.answer(transport.sent("/reorganize/locks")[0], ["code": 1, "setup": ReorganizeFixtures.setup(own: [["Tech"]], unlocked: []), "review": NSNull()])
        viewModel.loadStatus()
        transport.answer(transport.sent("/reorganize/status").last!, Team.ownStatus(manager: true))
        XCTAssertEqual(viewModel.teamRun?.teamName, Team.teamName, "an owner or manager gets the switch")
    }

    // Rule: on Team folders every request carries scope=team, the team's "keep" locks still locked go back as "keep",
    // a folder no run covers takes no lock, and the apply sends the version of the choices on screen; on My folders no
    // request carries it. A request without it acts on the reader's own folders.
    func test_everyRequestOnTeamFoldersCarriesScopeTeamAndNoneOnMyFolders() {
        let personal: [String: Any] = ["id": "p1", "status": "ready", "level": "reorganize", "review": ReorganizeFixtures.review(m1: false, m2: false)]
        transport.answer(transport.sent("/reorganize/status")[0], Team.ownStatus(manager: true, proposal: personal))
        viewModel.decide(.toggleMove(id: "m1"))
        XCTAssertNil(lastRequest("/reorganize/decisions")?.parameters["scope"])
        transport.answer(lastRequest("/reorganize/decisions")!, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: false)))

        viewModel.switchScope(.team)
        XCTAssertEqual(transport.sent("/reorganize/status?scope=team").count, 1)
        transport.answer(transport.sent("/reorganize/status?scope=team")[0], Team.teamStatus(proposal: Team.teamProposal()))
        XCTAssertEqual(viewModel.proposal?.id, "t1")

        viewModel.decide(.toggleMove(id: "m2"))
        XCTAssertEqual(lastRequest("/reorganize/decisions")?.parameters["scope"], "team")
        transport.answer(lastRequest("/reorganize/decisions")!, ["code": 1, "decisions": [:], "decisions_version": 4,
                                                                  "review": ReorganizeFixtures.review(m1: false, m2: true)])

        XCTAssertNil(viewModel.leftOutReason(["Metro"]))
        XCTAssertEqual(viewModel.leftOutReason(["Ledger"]), "read_mode")
        viewModel.toggleLock(["Ledger"])
        XCTAssertTrue(transport.sent("/reorganize/locks").isEmpty, "a folder no run covers takes no lock")
        viewModel.toggleLock(["Metro"])
        let save = lastRequest("/reorganize/locks")!
        XCTAssertEqual(save.parameters["scope"], "team")
        XCTAssertEqual(ReorganizeFixtures.paths(save.parameters["keep"]), [["Archive"]], "the team's keep lock stays keep")
        XCTAssertEqual(ReorganizeFixtures.paths(save.parameters["skip"]), [["Metro"]])
        transport.answer(save, ["code": 1, "locks": ["keep": [["Archive"]], "skip": [["Metro"]]], "review": NSNull()])

        viewModel.apply()
        let apply = lastRequest("/reorganize/apply")!
        XCTAssertEqual(apply.parameters["scope"], "team")
        XCTAssertEqual(apply.parameters["decisions_version"], "4", "the apply sends the version of the choices on screen")
    }

    // Rule: switching between My folders and Team folders never mixes one run into the other: an answer to a request
    // sent for the scope the reader left is dropped, and each scope's status brings its own proposal back.
    func test_switchingScopesNeverMixesOneRunIntoTheOther() {
        let personal: [String: Any] = ["id": "p1", "status": "ready", "level": "reorganize", "review": ReorganizeFixtures.review(m1: false, m2: false)]
        transport.answer(transport.sent("/reorganize/status")[0], Team.ownStatus(manager: true, proposal: personal))
        viewModel.decide(.toggleMove(id: "m1"))
        let ownSave = lastRequest("/reorganize/decisions")!
        viewModel.loadStatus(quiet: true)
        let ownStatus = transport.sent("/reorganize/status").last!

        viewModel.switchScope(.team)
        XCTAssertNil(viewModel.proposal)
        XCTAssertNil(viewModel.review)
        transport.answer(ownSave, ReorganizeFixtures.saved(ReorganizeFixtures.review(m1: true, m2: true)))
        XCTAssertNil(viewModel.review, "the personal save's answer, landing after the switch, shows nothing")
        XCTAssertEqual(viewModel.screen, .loading)

        transport.answer(transport.sent("/reorganize/status?scope=team")[0], Team.teamStatus(proposal: Team.teamProposal()))
        XCTAssertEqual(viewModel.proposal?.id, "t1")
        transport.answer(ownStatus, Team.ownStatus(manager: true, proposal: personal))
        XCTAssertEqual(viewModel.proposal?.id, "t1", "My folders' status, landing after the switch, shows nothing")
        XCTAssertEqual(viewModel.review?.tally["rejected"], 0, "the team's review is the team's")
        XCTAssertEqual(viewModel.leftOutReason(["Ledger"]), "read_mode")

        viewModel.switchScope(.personal)
        XCTAssertNil(viewModel.teamStatus)
        transport.answer(transport.sent("/reorganize/status").last!, Team.ownStatus(manager: true, proposal: personal))
        XCTAssertEqual(viewModel.proposal?.id, "p1", "My folders comes back as it was left")
        XCTAssertNil(viewModel.leftOutReason(["Ledger"]))
    }

    // Rule: the version of the team proposal's choices is only ever the one of the review on screen: an older status
    // answering after a save is left out, and an apply refused because a teammate changed the choices draws the review
    // again from the refusal's proposal, says who, and applies that version next.
    func test_aSecondManagersApplySendsTheVersionOnScreenAndRedrawsWhenATeammateChangedTheChoices() {
        openTeamFolders(proposal: Team.teamProposal(version: 3))
        viewModel.loadStatus(quiet: true)
        let olderStatus = transport.sent("/reorganize/status?scope=team").last!
        viewModel.decide(.toggleMove(id: "m1"))
        transport.answer(lastRequest("/reorganize/decisions")!, ["code": 1, "decisions": [:], "decisions_version": 5,
                                                                  "review": ReorganizeFixtures.review(m1: true, m2: false)])
        transport.answer(olderStatus, Team.teamStatus(proposal: Team.teamProposal(version: 4)))
        XCTAssertEqual(viewModel.review?.tally["rejected"], 1, "a status older than the save shows nothing of its review")

        viewModel.askToApply()
        XCTAssertEqual(viewModel.screen, .confirm)
        viewModel.apply()
        XCTAssertEqual(lastRequest("/reorganize/apply")?.parameters["decisions_version"], "5")
        let changed = Team.teamProposal(version: 6, decidedBy: Team.devon, review: ReorganizeFixtures.review(m1: true, m2: true))
        transport.answer(lastRequest("/reorganize/apply")!, ["code": -1, "reason": "decisions_changed", "proposal": changed, "limits": Team.limits()])
        XCTAssertEqual(viewModel.screen, .review)
        XCTAssertEqual(viewModel.review?.tally["rejected"], 2, "the review is drawn again from the refusal's proposal")
        XCTAssertEqual(viewModel.notice?.text, "devon changed some choices since you looked. Check them and apply again.")

        viewModel.apply()
        XCTAssertEqual(lastRequest("/reorganize/apply")?.parameters["decisions_version"], "6")
    }

    // Rule: a refusal of a team request is shown with the server's sentence when it sends one, else the team's own,
    // never the raw code or a person's own sentence; one that says the reader no longer runs the team's
    // reorganization takes them to My folders.
    func test_aTeamRefusalSaysTheTeamsSentenceAndLeavingTheTeamGoesBackToMyFolders() {
        openTeamFolders(proposal: Team.teamProposal(status: "applied"))
        XCTAssertEqual(viewModel.screen, .applied)
        viewModel.undo()
        transport.answer(lastRequest("/reorganize/undo")!, ["code": -1, "reason": "superseded", "message": "A later change stands."])
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal(status: "applied")))
        XCTAssertEqual(viewModel.notice?.text, "A later change stands.", "the team undo's own sentence, as the server sent it")

        viewModel.undo()
        transport.answer(lastRequest("/reorganize/undo")!, ["code": -1, "reason": "handed_over"])
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal(status: "applied")))
        XCTAssertEqual(viewModel.notice?.text, "The team has had a new owner since this was applied, so it can no longer be undone.")

        viewModel.undo()
        transport.answer(lastRequest("/reorganize/undo")!, ["code": -1, "reason": "not_allowed"])
        XCTAssertEqual(viewModel.scope, .personal)
        XCTAssertNil(viewModel.teamRun)
        XCTAssertEqual(viewModel.notice?.text, "Only the team's owner and managers can reorganize the team's folders.")
        XCTAssertEqual(transport.requests.last?.path, "/reorganize/status", "My folders loads the reader's own status")
    }

    // Rule: the team's undo opens the undone screen with what it put back, from its answer when the summary carries
    // no outcome, and never says a person's "Your folders are back".
    func test_theTeamsUndoShowsWhatItPutBackOnTheUndoneScreen() {
        openTeamFolders(proposal: Team.teamProposal(status: "applied"))
        viewModel.undo()
        var undone = Team.teamProposal(status: "undone")
        undone["can_undo"] = false
        transport.answer(lastRequest("/reorganize/undo")!, ["code": 1, "proposal": undone, "folders": [], "put_back": 4, "replaced": 1,
                                                            "left": 1, "left_items": [["kind": "site", "feed_id": 3, "reason": "left_team"]],
                                                            "renamed": []])
        XCTAssertEqual(viewModel.screen, .undone)
        XCTAssertNil(viewModel.notice)
        let lines = TeamReorganize.undoLines(viewModel.undoOutcome ?? [:]).map(\.text)
        XCTAssertEqual(lines.first, "4 folders and sites went back to how they were")
        XCTAssertEqual(lines.count, 3)
    }

    // Rule: on a team a new start asks before the team's ready proposal is set aside, and names it in set_aside only
    // once the reader says so. Sending set_aside on its own throws away the choices teammates made on it.
    func test_aNewStartOnTheTeamAsksBeforeSettingAsideTheReadyProposal() {
        openTeamFolders(proposal: Team.teamProposal())
        viewModel.visit(.setup)
        viewModel.propose()
        XCTAssertTrue(transport.sent("/reorganize/propose").isEmpty)
        guard let offer = viewModel.setAsideOffer else { return XCTFail("the reader is asked about the ready proposal first") }
        XCTAssertEqual(offer.id, "t1")
        XCTAssertEqual(ReorganizeTeamWords.setAsideQuestion(offer, userId: viewModel.userId),
                       "Start a new proposal? The one devon made, with the choices made on it, will be set aside.")

        viewModel.confirmSetAside()
        let propose = transport.sent("/reorganize/propose")
        XCTAssertEqual(propose.count, 1)
        XCTAssertEqual(propose[0].parameters["set_aside"], "t1")
        XCTAssertEqual(propose[0].parameters["scope"], "team")
    }

    // Rule: the team's room for suggested sites is the limits' sites_left, the team's, plus what the apply frees; an
    // older answer's `room` without `frees` is read as it is; and the line says what may happen, naming the team.
    func test_theTeamsRoomAddsWhatTheApplyFreesAndReadsAnOlderRoomAsItIs() {
        func suggest(_ raw: [String: Any]) -> ReorganizeSuggest { ReorganizeSuggest(ReorganizeFields(raw)) }
        let limits = ReorganizeLimits(ReorganizeFields(Team.limits(sitesLeft: 1)))
        XCTAssertEqual(ReorganizeTeamWords.room(suggest(["room": NSNull(), "frees": 2]), limits: limits), 3)
        XCTAssertEqual(ReorganizeTeamWords.room(suggest(["room": 4]), limits: limits), 4)
        var cannotApply = limits
        cannotApply.canApply = false
        XCTAssertNil(ReorganizeTeamWords.room(suggest(["room": NSNull(), "frees": 2]), limits: cannotApply))

        XCTAssertEqual(ReorganizeTeamWords.roomSentence(room: 3, adding: 5, team: Team.teamName),
                       "Harbor Dispatch has room for 3 more sites. Some suggested sites may be left out.")
        XCTAssertEqual(ReorganizeTeamWords.roomSentence(room: 1, adding: 2, team: Team.teamName),
                       "Harbor Dispatch has room for 1 more site. Some suggested sites may be left out.")
        XCTAssertEqual(ReorganizeTeamWords.roomSentence(room: 0, adding: 2, team: Team.teamName),
                       "Harbor Dispatch has no room for more sites, so suggested sites may not be added.")
        XCTAssertNil(ReorganizeTeamWords.roomSentence(room: 3, adding: 3, team: Team.teamName))

        openTeamFolders(proposal: Team.teamProposal(review: {
            var review = ReorganizeFixtures.review(m1: false, m2: false)
            review["suggest"] = ["shown": 1, "total": 2, "counts": [:], "level": "some", "room": NSNull(), "adding": 2, "frees": 1]
            return review
        }()), sitesLeft: 0)
        XCTAssertEqual(reorganizeRoomSentence(viewModel, suggest: viewModel.review?.suggest, adding: 2),
                       "Harbor Dispatch has room for 1 more site. Some suggested sites may be left out.")
    }

    // Rule: the team's screens say who and when, and the team's confirm and applied lines speak of the team, never of
    // the reader's own folders and subscriptions.
    func test_theTeamsSentencesSayWhoAndWhenAndSpeakOfTheTeam() {
        // Noon UTC, so the revision an hour before falls on the same day in every time zone a test machine uses.
        let now = ReorganizeWords.parseDate("2026-12-11T12:00:00Z")!
        var revision = Team.teamProposal()
        revision["revises"] = "t0"
        revision["made_date"] = "2026-12-01T15:00:00Z"
        revision["revised_by"] = Team.me
        revision["revised_date"] = "2026-12-11T11:00:00Z"
        let made = ReorganizeWords.date("2026-12-01T15:00:00Z", withTime: false)!
        let time = ReorganizeTeamWords.time("2026-12-11T11:00:00Z")!
        XCTAssertEqual(ReorganizeTeamWords.madeBy(ReorganizeSummary(ReorganizeFields(revision)), now: now),
                       "Made by devon on \(made), revised by maya at \(time).")
        revision["made_date"] = NSNull()
        XCTAssertEqual(ReorganizeTeamWords.madeBy(ReorganizeSummary(ReorganizeFields(revision)), now: now),
                       "Made by devon, revised by maya at \(time).", "a revision kept before made_date leaves the date out")

        let superseded = ReorganizeSupersededUndo(ReorganizeFields(["applied_by": Team.me, "date": "2026-12-05T20:57:35Z"]))
        let day = ReorganizeWords.date("2026-12-05T20:57:35Z", withTime: false)!
        XCTAssertEqual(ReorganizeTeamWords.confirmLines(team: Team.teamName, superseded: superseded, userId: "7"), [
            "These changes apply for everyone on Harbor Dispatch. You or any manager can undo them from the team's Activity for 7 days.",
            "Once this is applied, your reorganization from \(day) can no longer be undone.",
        ])
        XCTAssertEqual(ReorganizeTeamWords.confirmLines(team: Team.teamName, superseded: superseded, userId: "8").last,
                       "Once this is applied, maya's reorganization from \(day) can no longer be undone.")

        let tally = ReorganizeTally(ReorganizeFields(["added": 2, "unsubscribed": 1]))
        XCTAssertEqual(ReorganizeWords.confirmLines(tally, team: true).map(\.text),
                       ["The team stops following 1 dead site", "The team starts following 2 new sites"])
        let applied = ReorganizeApplied(ReorganizeFields(["lines": ["added": 1], "skipped_adds": ["site_limit": 2]]))
        XCTAssertEqual(ReorganizeWords.appliedLines(applied, team: Team.teamName).map(\.text),
                       ["The team started following 1 new site", "2 suggested sites weren't added because Harbor Dispatch has no room for more sites."])
    }

    /// A quiet load of the team's status answering that the reader no longer runs the team's reorganization, which
    /// takes them to My folders (leaveTeamRun), then My folders' status.
    private func leaveForMyFolders() {
        viewModel.loadStatus(quiet: true)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, ["code": -1, "reason": "not_allowed"])
        XCTAssertEqual(viewModel.scope, .personal)
        transport.answer(transport.sent("/reorganize/status").last!, Team.ownStatus(manager: true))
    }

    private var statusRequests: Int { transport.requests.filter { $0.path.hasPrefix("/reorganize/status") }.count }

    private let leftSentence = "Only the team's owner and managers can reorganize the team's folders."

    // Rule: the "Start a new proposal?" question names the team's ready proposal it asked about, and goes once that
    // is no longer the ready one, so Propose works again and asks afresh. Kept, it holds Propose off and sends a
    // set_aside the server refuses.
    func test_theSetAsideQuestionGoesOnceTheProposalItNamesIsNoLongerTheReadyOne() {
        openTeamFolders(proposal: Team.teamProposal())
        viewModel.visit(.setup)
        viewModel.propose()
        XCTAssertEqual(viewModel.setAsideOffer?.id, "t1")

        viewModel.loadStatus(quiet: true)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal()))
        XCTAssertEqual(viewModel.setAsideOffer?.id, "t1", "the same ready proposal keeps the question")

        viewModel.loadStatus(quiet: true)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal(status: "applied")))
        XCTAssertNil(viewModel.setAsideOffer, "a teammate applied it")
        viewModel.propose()
        let start = transport.sent("/reorganize/propose")
        XCTAssertEqual(start.count, 1, "Propose works again")
        XCTAssertNil(start.first?.parameters["set_aside"])
        transport.answer(start[0], ["code": -1, "reason": "run_failed", "limits": Team.limits()])

        viewModel.loadStatus(quiet: true)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal()))
        viewModel.visit(.setup)
        viewModel.propose()
        XCTAssertEqual(viewModel.setAsideOffer?.id, "t1")
        viewModel.loadStatus(quiet: true)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal("t2")))
        XCTAssertNil(viewModel.setAsideOffer, "a teammate's new run replaced it")
        viewModel.visit(.setup)
        viewModel.propose()
        XCTAssertEqual(viewModel.setAsideOffer?.id, "t2", "the next press asks about what is ready now")
        XCTAssertEqual(transport.sent("/reorganize/propose").count, 1)
    }

    // Rule: a team apply answered after the run left for My folders tells the feed list and draws nothing of the
    // team's there, nor asks My folders' status about the team's proposal. The switch holds during an apply, but
    // leaving the team's run does not.
    func test_aTeamApplyAnsweredAfterTheRunLeftForMyFoldersDrawsNothingOfTheTeams() {
        var feedLoads = 0
        viewModel.onFoldersChanged = { feedLoads += 1 }
        openTeamFolders(proposal: Team.teamProposal())
        viewModel.apply()
        let apply = transport.sent("/reorganize/apply").last!
        leaveForMyFolders()
        transport.answer(apply, ["code": 1, "proposal": Team.teamProposal(status: "applied"), "folders": [], "limits": Team.limits()])
        XCTAssertEqual(feedLoads, 1, "the feed list still loads what the apply changed")
        XCTAssertNil(viewModel.proposal, "My folders shows nothing of the team's applied proposal")
        XCTAssertEqual(viewModel.screen, .setup)
        XCTAssertFalse(viewModel.applying)

        viewModel.switchScope(.team)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal()))
        viewModel.apply()
        let refused = transport.sent("/reorganize/apply").last!
        leaveForMyFolders()
        let asked = statusRequests
        transport.answer(refused, ["code": -1, "reason": "already_applied", "limits": Team.limits()])
        XCTAssertEqual(feedLoads, 2, "already_applied may be a teammate's, so the feed list loads")
        XCTAssertEqual(statusRequests, asked, "nothing is asked about the team's proposal from My folders")
        XCTAssertEqual(viewModel.notice?.text, leftSentence)
    }

    // Rule: the same for a team undo answered after the run left for My folders.
    func test_aTeamUndoAnsweredAfterTheRunLeftForMyFoldersDrawsNothingOfTheTeams() {
        var feedLoads = 0
        viewModel.onFoldersChanged = { feedLoads += 1 }
        openTeamFolders(proposal: Team.teamProposal(status: "applied"))
        viewModel.undo()
        let undo = transport.sent("/reorganize/undo").last!
        leaveForMyFolders()
        var undone = Team.teamProposal(status: "undone")
        undone["can_undo"] = false
        transport.answer(undo, ["code": 1, "proposal": undone, "folders": [], "put_back": 4, "replaced": 0, "left": 0,
                                "left_items": [], "renamed": []])
        XCTAssertEqual(feedLoads, 1, "the feed list still loads what the undo put back")
        XCTAssertNil(viewModel.proposal, "My folders shows nothing of the team's undone proposal")
        XCTAssertNil(viewModel.undoOutcome)
        XCTAssertEqual(viewModel.screen, .setup)
        XCTAssertFalse(viewModel.undoing)

        viewModel.switchScope(.team)
        transport.answer(transport.sent("/reorganize/status?scope=team").last!, Team.teamStatus(proposal: Team.teamProposal(status: "applied")))
        viewModel.undo()
        let refused = transport.sent("/reorganize/undo").last!
        leaveForMyFolders()
        let asked = statusRequests
        transport.answer(refused, ["code": -1, "reason": "already_undone", "message": "That change was already undone."])
        XCTAssertEqual(feedLoads, 2, "another manager may have undone it first, so the feed list loads")
        XCTAssertEqual(statusRequests, asked, "nothing is asked about the team's proposal from My folders")
        XCTAssertEqual(viewModel.notice?.text, leftSentence)
    }

    // Rule: a team revision answered after the run left for My folders frees the switch and draws nothing of the
    // team's. Leaving it marked as revising holds the switch and the revise box until the screen closes.
    func test_aTeamRevisionAnsweredAfterTheRunLeftForMyFoldersFreesTheSwitch() {
        openTeamFolders(proposal: Team.teamProposal())
        viewModel.reviseText = "Put the harbor with the city."
        viewModel.revise()
        let revise = transport.sent("/reorganize/revise").last!
        XCTAssertTrue(viewModel.scopeLocked)
        leaveForMyFolders()
        transport.answer(revise, ["code": 1, "limits": Team.limits(),
                                  "proposal": ["id": "t2", "status": "working", "scope": "team", "revises": "t1", "made_by": Team.devon]])
        XCTAssertFalse(viewModel.revising)
        XCTAssertFalse(viewModel.scopeLocked, "the switch is free again")
        XCTAssertNil(viewModel.proposal, "My folders shows nothing of the team's revision")
    }
}
