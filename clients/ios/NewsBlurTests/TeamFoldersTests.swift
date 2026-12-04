import SwiftUI
import UIKit
import XCTest

@testable import NewsBlur

/// TeamFoldersTests.swift checks the team dialog's Folders tab, a folder's settings and Coverage (TeamFolders.swift,
/// TeamCoverage.swift, TeamFoldersView.swift): what each viewer may change from the listing's flags, the read status
/// question for each switch and the switch while it is out, what narrowing who gets a folder ends, Coverage's rows for
/// each read mode and their order, what each control sends, and what a refusal leaves. The rules are the web's
/// (media/js/newsblur/reader/reader_team.js, common/team_coverage.js), whose node tests (node/tests/team_folders_tab.test.js,
/// team_coverage.test.js) say them in words. Payloads have the shapes apps/team/views.py sends for the demo team.
@MainActor final class Test_TeamFolders: XCTestCase {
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
            let method: String
            let path: String
            let parameters: [String: String]
            let lists: [String: [String]]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, lists: [:], done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, lists: [:], done: done))
        }

        func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, lists: lists, done: done))
        }

        func last(_ path: String) -> Sent? { sent.last { $0.path == path } }
    }

    // MARK: - Payloads

    private let members: [[String: Any]] = [
        ["user_id": 23, "username": "maya", "photo_url": NSNull(), "role": "owner"],
        ["user_id": 24, "username": "devon", "photo_url": NSNull(), "role": "manager"],
        ["user_id": 25, "username": "priya", "photo_url": NSNull(), "role": "member"],
        ["user_id": 26, "username": "jordan", "photo_url": NSNull(), "role": "member"],
        ["user_id": 27, "username": "noor", "photo_url": NSNull(), "role": "member"],
    ]

    private func site(_ feedId: Int, _ title: String, alsoIn: [Int] = []) -> [String: Any] {
        ["feed_id": feedId, "feed_title": title, "stories_per_month": 30, "also_in": alsoIn, "muted": false, "muted_by": NSNull()]
    }

    private func folder(_ id: Int, _ parentId: Int?, _ path: [String], mode: String = "shared", audience: [Int]? = nil,
                        effective: [Int]? = nil, assignees: [Int] = [], sites: [[String: Any]] = []) -> [String: Any] {
        ["id": id, "parent_id": parentId.map { $0 as Any } ?? NSNull(), "title": path.last ?? "Harbor Dispatch", "path": path,
         "icon": NSNull(), "read_mode": mode, "audience": audience.map { $0 as Any } ?? "everyone",
         "effective_audience": (effective ?? audience).map { $0 as Any } ?? "everyone", "assignees": assignees, "sites": sites]
    }

    /// GET /team/folders for the demo team, as apps/team/folders.py team_folder_listing answers it: Zz, given to maya,
    /// devon and priya, holds Zz sub; MetaFilter is in Courts and in Zz.
    private func listingJSON(canEdit: Bool = true, zzMode: String = "shared", zzAssignees: [Int] = [25],
                             subAssignees: [Int] = [25]) -> [String: Any] {
        ["code": 1, "team_id": 1, "can_edit": canEdit, "members": members, "folders": [
            folder(1, nil, []),
            folder(2, 1, ["City Hall"], assignees: [23, 24], sites: [site(41, "LessWrong")]),
            folder(3, 1, ["Courts"], assignees: [25], sites: [site(74, "MetaFilter", alsoIn: [9])]),
            folder(9, 1, ["Zz"], mode: zzMode, audience: [23, 24, 25], assignees: zzAssignees,
                   sites: [site(74, "MetaFilter", alsoIn: [3]), site(195, "Slickdeals")]),
            folder(10, 9, ["Zz", "Zz sub"], effective: [23, 24, 25], assignees: subAssignees, sites: [site(310, "HN")]),
        ]]
    }

    /// The demo listing with one more folder, as a create answers it with the new folder's id.
    private func listingWith(_ added: [String: Any], madeId: Int? = nil) -> [String: Any] {
        var json = listingJSON()
        json["folders"] = (json["folders"] as! [[String: Any]]) + [added]
        if let madeId { json["folder_id"] = madeId }
        return json
    }

    private func listing(canEdit: Bool = true, zzMode: String = "shared") -> TeamFolderListing {
        TeamFolderListing(json: listingJSON(canEdit: canEdit, zzMode: zzMode))!
    }

    private func teamJSON(_ role: String, status: String = "active", membersEdit: Bool = true) -> [String: Any] {
        ["id": 1, "name": "Harbor Dispatch", "name_needs_confirming": false, "plan": "team", "status": status, "seat_limit": 10,
         "seats_used": 5, "role": role, "members": [], "transfer": NSNull(), "members_edit_folders": membersEdit,
         "can_change_members_edit_folders": role != "member", "can_edit_folders": role != "member" || membersEdit]
    }

    /// A dialog that read GET /team/ as this role and the folders as the listing says.
    private func loadedFolders(_ role: String, viewerId: Int, requests: Requests, listing: [String: Any]? = nil,
                               tab: TeamDialogTab = .folders, folderId: Int? = nil) -> TeamDialogModel {
        let dialog = TeamDialogModel(tab: tab, folderId: folderId, viewer: TeamDialogViewer(userId: viewerId, username: nil),
                                     requests: requests)
        dialog.reload()
        requests.last("/team/")?.done(["code": 1, "team": teamJSON(role)])
        if tab == .folders { requests.last("/team/folders")?.done(listing ?? listingJSON()) }
        return dialog
    }

    private func coverageFolder(_ id: Int, _ parentId: Int?, _ title: String, mode: String = "shared", assignees: [Int] = [],
                                audience: [Int]? = nil, ownSites: Int = 1, unread: [String: Int]? = ["ps": 2, "nt": 5, "ng": 1],
                                lastRead: [String: Any]? = nil, stale: Bool = false, staleAssignees: [Int] = [],
                                backlogs: [[String: Any]]? = nil, unassigned: Bool? = nil) -> [String: Any] {
        var json: [String: Any] = [
            "id": id, "parent_id": parentId.map { $0 as Any } ?? NSNull(), "title": title, "read_mode": mode, "assignees": assignees,
            "audience": audience.map { $0 as Any } ?? NSNull(), "own_sites": ownSites, "stale": stale,
            "stale_assignees": staleAssignees, "unassigned": unassigned ?? (assignees.isEmpty && ownSites > 0),
            "shows_reading": mode == "shared", "last_read": lastRead ?? NSNull(),
        ]
        // TeamFoldersTests.swift: every folder carries counts here, so a mode whose reading isn't shown is left out by
        // shows_reading alone, whatever else the answer holds; backlogs come only in read receipts.
        if let unread { json["unread"] = unread }
        if let backlogs { json["backlogs"] = backlogs }
        return json
    }

    private let asOf = 1_796_120_242
    private let day = 24 * 60 * 60

    /// GET /team/coverage for the demo team: a shared, a read receipts and a personal folder, as maya reads it.
    private func coverageJSON(canEdit: Bool = true) -> [String: Any] {
        ["code": 1, "team_id": 1, "as_of": asOf, "can_edit": canEdit, "stale_days": 7, "stale_days_editors": [23, 24],
         "people": [
            ["user_id": 23, "username": "maya", "role": "owner", "photo_url": NSNull(), "assigned": [2], "last_read": asOf - 3600],
            ["user_id": 24, "username": "devon", "role": "manager", "photo_url": NSNull(), "assigned": [2, 3], "last_read": NSNull()],
            ["user_id": 25, "username": "priya", "role": "member", "photo_url": NSNull(), "assigned": [3, 4], "last_read": NSNull()],
            ["user_id": 26, "username": "jordan", "role": "member", "photo_url": NSNull(), "assigned": [], "last_read": NSNull()],
         ],
         "folders": [
            coverageFolder(1, nil, "Harbor Dispatch", ownSites: 0),
            coverageFolder(2, 1, "City Hall", assignees: [23, 24],
                           lastRead: ["user_id": 24, "date": asOf - 8 * day, "username": "devon"], stale: true),
            coverageFolder(3, 1, "Courts", mode: "receipts", assignees: [24, 25], staleAssignees: [25], backlogs: [
                ["user_id": 24, "unread": ["ps": 0, "nt": 0, "ng": 3], "recount_pending": false, "last_read": asOf - day,
                 "caught_up": true, "stale": false],
                ["user_id": 25, "unread": ["ps": 1, "nt": 4, "ng": 0], "recount_pending": true, "last_read": asOf - 9 * day,
                 "caught_up": false, "stale": true],
            ]),
            coverageFolder(4, 1, "Schools", mode: "personal", assignees: [25], audience: [23, 25]),
            coverageFolder(5, 1, "Labor", ownSites: 2),
         ]]
    }

    private func coverage(canEdit: Bool = true) -> TeamCoverage { TeamCoverage(json: coverageJSON(canEdit: canEdit))! }

    // MARK: - What each viewer may change

    func test_whatAViewerMayChangeComesFromTheListingsFlag_neverTheRole() {
        let editing = listing(canEdit: true), reading = listing(canEdit: false)
        let zz = editing.folder(9)!, root = editing.root!
        XCTAssertEqual(TeamFolderRules.controls(editing, zz, teamActive: true),
                       TeamFolderControls(editable: true, root: false, rename: true, move: true, delete: true, audience: true,
                                          icon: true, assignees: true, sites: true),
                       "The owner, a manager, and a member while the team lets members edit all get can_edit")
        XCTAssertEqual(TeamFolderRules.controls(reading, reading.folder(9), teamActive: true), TeamFolderControls(root: false),
                       "A member while the team doesn't let them gets nothing that would be refused")
        XCTAssertEqual(TeamFolderRules.controls(editing, root, teamActive: true),
                       TeamFolderControls(editable: true, root: true, rename: false, move: false, delete: false, audience: false,
                                          icon: true, assignees: true, sites: true),
                       "The top level folder takes the team's name and goes to everyone, but takes assignees and sites")
        XCTAssertEqual(TeamFolderRules.controls(editing, zz, teamActive: false), TeamFolderControls(root: false),
                       "A team whose plan ended changes no folder")

        // TeamFoldersTests.swift: who edits the team's folders is the owner's and managers' to choose, and a member reads it.
        let owner = TeamDialogTeam(json: teamJSON("owner"))!, member = TeamDialogTeam(json: teamJSON("member", membersEdit: false))!
        XCTAssertEqual(TeamFolderRules.membersEditSetting(owner, pending: nil), TeamMembersEditSetting(allowed: true, canChange: true))
        XCTAssertEqual(TeamFolderRules.membersEditSetting(owner, pending: false), TeamMembersEditSetting(allowed: false, canChange: true),
                       "A choice whose save is out shows at once")
        XCTAssertEqual(TeamFolderRules.membersEditSetting(member, pending: nil), TeamMembersEditSetting(allowed: false, canChange: false))

        // TeamFoldersTests.swift: a teammate the folder doesn't go to has a dash in Coverage, never a ring to press.
        let cov = coverage()
        let jordan = cov.person(26)!, schools = cov.folder(4)!
        XCTAssertEqual(TeamCoverageRules.cell(cov, person: jordan, folder: schools), TeamCoverageCell(state: .none, pressable: false))
        XCTAssertEqual(TeamCoverageRules.cell(cov, person: cov.person(25)!, folder: schools), TeamCoverageCell(state: .assigned, pressable: true))
        XCTAssertEqual(TeamCoverageRules.cell(coverage(canEdit: false), person: cov.person(23)!, folder: schools),
                       TeamCoverageCell(state: .open, pressable: false), "Only those who may edit folders assign from Coverage")
    }

    func test_changingWhoEditsFoldersShowsAtOnce_andReadsTheFoldersAgainForWhatIsNowAllowed() {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let foldersRead = requests.sent.filter { $0.path == "/team/folders" }.count
        dialog.send(.membersEditFolders(allowed: false))
        XCTAssertEqual(dialog.pendingMembersEdit, false)
        let post = requests.last("/team/members_edit_folders")
        XCTAssertEqual(post?.parameters, ["team_id": "1", "allowed": "false"])
        post?.done(["code": 1, "team": teamJSON("owner", membersEdit: false)])
        XCTAssertNil(dialog.pendingMembersEdit)
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/folders" }.count, foldersRead + 1,
                       "Every folder's controls depend on the setting, so the folders are read again")
    }

    // MARK: - Read status

    func test_theQuestionBeforeEachOfTheSixSwitchesSaysWhatHappensToEveryonesReading() {
        let q = { (from: String, to: String, people: Int) in
            TeamFolderRules.readModeQuestion(from: from, to: to, folderTitle: "Zz", people: people)
        }
        XCTAssertEqual(q("shared", "receipts", 3), "Switch Zz to read receipts? The 3 teammates who get it each start from the team's read status and read on their own from then on, and see who has read each story.")
        XCTAssertEqual(q("shared", "personal", 3), "Switch Zz to personal read status? The 3 teammates who get it each start from the team's read status and read on their own from then on, and nobody sees what anyone reads.")
        XCTAssertEqual(q("receipts", "personal", 3), "Switch Zz to personal read status? The 3 teammates who get it keep their read status as it is. Only what is shown changes: nobody sees who has read each story any more.")
        XCTAssertEqual(q("personal", "receipts", 3), "Switch Zz to read receipts? The 3 teammates who get it keep their read status as it is. Only what is shown changes: from now on everyone sees who has read each story.")
        XCTAssertEqual(q("receipts", "shared", 3), "Switch Zz back to shared read status? Any story one of the 3 teammates who get it has read becomes read for all of them.",
                       "Returning to shared, a story anyone who gets the folder has read is read for the team")
        XCTAssertEqual(q("personal", "shared", 3), "Switch Zz back to shared read status? Any story one of the 3 teammates who get it has read becomes read for all of them, with nobody named as its reader.")
        XCTAssertEqual(q("shared", "receipts", 1), "Switch Zz to read receipts? The one person who gets it starts from the team's read status and reads on their own from then on, and sees who has read each story.")
        XCTAssertEqual(TeamFolderRules.people(listing(), listing().folder(9)!), 3, "The folder's own people, not the whole team")
        XCTAssertEqual(TeamFolderRules.moreSharedText(TeamFolderRules.moreSharedSites(listing(zzMode: "personal"), listing(zzMode: "personal").folder(9)!)[0]),
                       "MetaFilter is also in Courts, so everyone who gets this folder reads it with shared read status.",
                       "A site in two team folders takes the more shared mode, and the card says so")
    }

    func test_aSwitchIsAskedFirst_andWhileItIsOutTheCardsSayItIsUnderWayAndOfferNoSecond() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let model = dialog.folders
        let zz = try XCTUnwrap(model.listing?.folder(9))
        model.ask(.readMode(folderId: 9, isRoot: false, mode: "shared"))
        XCTAssertNil(model.question, "The mode already chosen asks nothing")
        model.ask(.readMode(folderId: 9, isRoot: false, mode: "receipts"))
        XCTAssertNil(requests.last("/team/folders/read_mode"), "Nothing is sent before the question is answered")
        XCTAssertEqual(model.question?.button, "Switch")
        model.confirm()
        let post = try XCTUnwrap(requests.last("/team/folders/read_mode"))
        XCTAssertEqual(post.parameters, ["team_id": "1", "folder_id": "9", "read_mode": "receipts"])
        XCTAssertEqual(model.switchingTo(zz), "receipts", "The picked card says the switch is under way")
        XCTAssertEqual(model.shownReadMode(zz), "receipts")
        model.ask(.readMode(folderId: 9, isRoot: false, mode: "personal"))
        XCTAssertNil(model.question, "No second switch is offered while one is out")
        post.done(listingJSON(zzMode: "receipts"))
        XCTAssertNil(model.switchingTo(zz))
        XCTAssertEqual(model.listing?.folder(9)?.readMode, "receipts", "The answer's listing is drawn")
    }

    // MARK: - Who gets a folder

    func test_narrowingWhoGetsAFolderSaysWhichAssignmentsEndBeforeItIsSent() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let model = dialog.folders
        model.ask(.audience(folderId: 9, isRoot: false, audience: [23, 24]))
        XCTAssertNil(requests.last("/team/folders/audience"))
        XCTAssertEqual(model.question?.title, "2 assignments end, because priya wouldn't get folders they are assigned to any more.",
                       "priya is assigned to Zz and to Zz sub inside it, and loses both")
        model.cancelQuestion()

        model.ask(.audience(folderId: 9, isRoot: false, audience: [23, 25]))
        XCTAssertNil(model.question, "Leaving out devon ends no assignment, so it is sent at once")
        let post = try XCTUnwrap(requests.last("/team/folders/audience"))
        XCTAssertEqual(post.parameters, ["team_id": "1", "folder_id": "9", "audience": "chosen"])
        XCTAssertEqual(post.lists, ["user_ids": ["23", "25"]])

        // TeamFoldersTests.swift: a member who leaves themselves out loses the folder at once, which is said first.
        let one = TeamFolderListing(json: listingJSON(subAssignees: []))!
        XCTAssertEqual(TeamFolderRules.audienceQuestion(one, one.folder(9)!, audience: [23, 24], viewerId: 25, role: "member"),
                       "You won't get Zz any more, and your assignment to it ends. Only the owner or a manager can give it back to you.")
        XCTAssertNil(TeamFolderRules.audienceQuestion(one, one.folder(9)!, audience: [23, 24, 25, 26], viewerId: 25, role: "member"))
    }

    // MARK: - Coverage

    func test_coverageShowsReadingForSharedAndReceiptsFolders_andOnlyWhoIsAssignedForAPersonalOne() throws {
        let cov = coverage()
        let shared = try XCTUnwrap(cov.folder(2)), receipts = try XCTUnwrap(cov.folder(3)), personal = try XCTUnwrap(cov.folder(4))
        XCTAssertEqual(TeamCoverageRules.stillToRead(shared, .neutral), 7, "Focus and unscored stories, as the feed list counts them")
        XCTAssertEqual(TeamCoverageRules.stillToRead(shared, .positive), 2)
        XCTAssertEqual(TeamCoverageRules.stillToRead(shared, .negative), 8)
        XCTAssertNil(TeamCoverageRules.stillToRead(personal, .neutral), "A personal folder carries no reading")
        XCTAssertNil(TeamCoverageRules.lastReader(personal, viewerId: 23))
        XCTAssertNil(TeamCoverageRules.caughtUpLine(personal))
        XCTAssertNil(TeamCoverageRules.stillToRead(receipts, .neutral), "Read receipts has no one count for the team")
        XCTAssertEqual(TeamCoverageRules.caughtUpLine(receipts)?.count, 1, "devon is caught up; priya's count waits for her visit")
        XCTAssertEqual(TeamCoverageRules.caughtUpText(try XCTUnwrap(TeamCoverageRules.caughtUpLine(receipts))), "1 of 2 caught up")
        XCTAssertEqual(TeamCoverageRules.backlogView(try XCTUnwrap(TeamCoverageRules.backlog(receipts, 25)), .neutral),
                       TeamBacklogView(userId: 25, count: 5, caughtUp: false, pending: true, lastRead: asOf - 9 * day, stale: true))

        let rows = TeamCoverageRules.personRows(cov, .neutral)
        let priya = try XCTUnwrap(rows.first { $0.person.userId == 25 })
        XCTAssertEqual(priya.folders.map(\.folderId), [3, 4])
        XCTAssertEqual(priya.stillToRead, 5, "Her own backlog in Courts; Schools is personal and adds nothing")
        XCTAssertTrue(priya.pending)
        XCTAssertEqual(priya.stale, [3])
        XCTAssertEqual(priya.lastRead, asOf - 9 * day, "Her last read is the latest of the team's answer and her own backlogs")
        let devon = try XCTUnwrap(rows.first { $0.person.userId == 24 })
        XCTAssertEqual(devon.stillToRead, 7, "City Hall's team count and his own caught up Courts")
        XCTAssertEqual(TeamCoverageRules.chipText(cov, receipts, person: priya.person, stale: true), "Courts, 9 days")
        XCTAssertEqual(TeamCoverageRules.legend(TeamCoverageRules.columns(cov)).map(\.shows), ["team", "each", "assigned"])
    }

    func test_whatTheCalloutSaysCountsWholeDaysFromTheAnswersOwnTime() throws {
        XCTAssertEqual(TeamCoverageRules.daysBetween(asOf, asOf - 7 * day), 7)
        XCTAssertEqual(TeamCoverageRules.daysBetween(asOf, asOf - 7 * day + 1), 6, "A second short of the seventh day is still six")
        XCTAssertEqual(TeamCoverageRules.daysBetween(asOf, asOf + 60), 0, "A read after the answer is never days in the future")

        let cov = coverage()
        let needs = TeamCoverageRules.needs(cov)
        XCTAssertEqual(needs.map(\.folder.folderId), [2, 3, 5], "Called out in the grid's order")
        XCTAssertEqual(TeamCoverageRules.needSentences(cov, needs[0]), ["Nobody has read City Hall in 8 days.", "maya and devon are assigned."])
        XCTAssertEqual(TeamCoverageRules.needSentences(cov, needs[1]), ["priya hasn't read Courts in 9 days."],
                       "In read receipts each assignee who is behind is named")
        XCTAssertEqual(TeamCoverageRules.needSentences(cov, needs[2]), ["Labor has no one assigned."])
        XCTAssertEqual(TeamCoverageRules.calloutTitle(1), "1 folder needs someone")
        XCTAssertEqual(TeamCoverageRules.staleDaysText(coverage(canEdit: false)).value, "After 7 days")
        XCTAssertEqual(TeamCoverageRules.dayChoices(10), [3, 7, 10, 14, 30], "The team's own number is offered too")
    }

    func test_theArrangementsKeepTheServersOrder_andTheGridIsOfferedOnlyWhereItFits() {
        let cov = coverage()
        XCTAssertEqual(TeamCoverageRules.columns(cov).map(\.folderId), [2, 3, 4, 5],
                       "The server's order, the top level folder left out while no site sits directly in it")
        XCTAssertEqual(TeamCoverageRules.personRows(cov, .neutral).map(\.person.username), ["maya", "devon", "priya", "jordan"])
        XCTAssertEqual(TeamCoverageRules.arrangement(picked: nil, wide: true), .grid)
        XCTAssertEqual(TeamCoverageRules.arrangement(picked: nil, wide: false), .folder)
        XCTAssertEqual(TeamCoverageRules.arrangement(picked: .grid, wide: false), .folder, "A phone never draws the grid")
        XCTAssertEqual(TeamCoverageRules.arrangement(picked: .person, wide: true), .person)
        XCTAssertEqual(TeamCoverageRules.arrangements(wide: false), [.folder, .person])
    }

    func test_assigningFromCoverageSendsTheFoldersWholeList_andFollowsTheAnswerWithoutReadingCoverageAgain() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests, tab: .coverage)
        requests.last("/team/coverage")?.done(coverageJSON())
        let model = dialog.folders
        let coverageReads = requests.sent.filter { $0.path == "/team/coverage" }.count
        model.coverageAssign(try XCTUnwrap(model.coverage?.folder(2)), userId: 26)
        let post = try XCTUnwrap(requests.last("/team/folders/assignees"))
        XCTAssertEqual(post.parameters, ["team_id": "1", "folder_id": "2"])
        XCTAssertEqual(post.lists, ["user_ids": ["23", "24", "26"]])
        XCTAssertEqual(model.shownAssignees(key: "2", saved: [23, 24]), [23, 24, 26], "The cell shows the assignment at once")
        var answer = listingJSON()
        var folders = answer["folders"] as! [[String: Any]]
        folders[1]["assignees"] = [23, 24, 26]
        folders[2]["assignees"] = [99]
        answer["folders"] = folders
        post.done(answer)
        XCTAssertEqual(model.coverage?.folder(2)?.assignees, [23, 24, 26])
        XCTAssertEqual(model.coverage?.folder(3)?.assignees, [24, 25], "Only the assigned folder is taken from the answer, by id")
        XCTAssertEqual(model.coverage?.person(26)?.assigned, [2])
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/coverage" }.count, coverageReads, "A shared folder needs no new read")

        model.coverageAssign(try XCTUnwrap(model.coverage?.folder(3)), userId: 23)
        requests.last("/team/folders/assignees")?.done(listingJSON())
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/coverage" }.count, coverageReads + 1,
                       "Someone newly assigned to read receipts has a backlog only Coverage answers")
    }

    // MARK: - What each control sends

    func test_eachFolderControlSendsWhatItsEndpointTakes() {
        let expected: [(TeamFolderSettingChange, String, [String: String], [String: [String]])] = [
            (.create(title: "Zz", parentId: nil), "/team/folders/create", ["title": "Zz"], [:]),
            (.create(title: "Zz sub", parentId: 9), "/team/folders/create", ["title": "Zz sub", "parent_id": "9"], [:]),
            (.rename(folderId: 9, title: "Zz 2"), "/team/folders/rename", ["folder_id": "9", "title": "Zz 2"], [:]),
            (.move(folderId: 10, parentId: 1, parentIsRoot: true), "/team/folders/move", ["folder_id": "10"], [:]),
            (.move(folderId: 10, parentId: 3, parentIsRoot: false), "/team/folders/move", ["folder_id": "10", "parent_id": "3"], [:]),
            (.delete(folderId: 9), "/team/folders/delete", ["folder_id": "9"], [:]),
            (.audience(folderId: 9, isRoot: false, audience: nil), "/team/folders/audience", ["folder_id": "9", "audience": "everyone"],
             ["user_ids": []]),
            (.assignees(folderId: 1, isRoot: true, userIds: []), "/team/folders/assignees", [:], ["user_ids": []]),
            (.readMode(folderId: 1, isRoot: true, mode: "personal"), "/team/folders/read_mode", ["read_mode": "personal"], [:]),
            (.addSite(folderId: 9, isRoot: false, url: "https://www.metafilter.com"), "/team/folders/add_site",
             ["folder_id": "9", "url": "https://www.metafilter.com"], [:]),
            (.removeSite(folderId: 9, isRoot: false, feedId: 74), "/team/folders/remove_site", ["folder_id": "9", "feed_id": "74"], [:]),
            (.moveSite(feedId: 74, fromId: 9, fromRoot: false, toId: 1, toRoot: true), "/team/folders/move_site",
             ["feed_id": "74", "from_folder_id": "9"], [:]),
        ]
        for (change, path, parameters, lists) in expected {
            let request = TeamFolderRules.request(change, teamId: 1)
            XCTAssertEqual(request.path, path, "\(change)")
            XCTAssertEqual(request.parameters, parameters.merging(["team_id": "1"]) { $1 }, "\(change)")
            XCTAssertEqual(request.lists, lists, "\(change)")
        }
        XCTAssertEqual(TeamCoverageRules.staleDaysRequest(teamId: 1, days: 14),
                       TeamMenuRequest(path: "/team/coverage/stale_days", parameters: ["team_id": "1", "days": "14"]))
    }

    func test_aNewFolderOpensItsSettings_andDeletingSaysWhatGoesWithItFirst() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let model = dialog.folders
        model.send(.create(title: "  ", parentId: nil))
        XCTAssertEqual(model.errors["new_folder"], "Give the folder a name.")
        XCTAssertNil(requests.last("/team/folders/create"))
        model.send(.create(title: "Zz", parentId: nil))
        var answer = listingJSON()
        answer["folder_id"] = 9
        requests.last("/team/folders/create")?.done(answer)
        XCTAssertEqual(model.opened, TeamOpenFolder(folderId: 9, fromCoverage: false))

        model.ask(.delete(folderId: 9))
        XCTAssertNil(requests.last("/team/folders/delete"))
        XCTAssertEqual(model.question?.title, "Delete Zz for everyone?")
        XCTAssertEqual(model.question?.message, "It leaves everyone's feed list, and so does the folder inside it. 2 sites go with it. MetaFilter stays in Courts, where it is too. Anyone who also follows one of these sites in their own folders keeps it there.")
        model.confirm()
        var gone = listingJSON()
        gone["folders"] = Array((gone["folders"] as! [[String: Any]]).prefix(3))
        requests.last("/team/folders/delete")?.done(gone)
        XCTAssertNil(model.opened, "Back to the list once the folder is gone")
        XCTAssertEqual(model.goneNotice, "Zz was deleted.")
    }

    // MARK: - Refusals and the newest answer

    func test_aRefusalShowsTheServersWords_andPutsTheControlBack() throws {
        let requests = Requests()
        let dialog = loadedFolders("member", viewerId: 25, requests: requests)
        let model = dialog.folders
        let zz = try XCTUnwrap(model.listing?.folder(9))
        model.send(.assignees(folderId: 9, isRoot: false, userIds: [25, 23]))
        XCTAssertEqual(model.shownAssignees(key: "9", saved: zz.assignees), [25, 23])
        XCTAssertEqual(dialog.status, "Saving...")
        requests.last("/team/folders/assignees")?.done(["code": -1, "message": "Only the owner and managers change this team's folders.",
                                                       "reason": "not_allowed"])
        XCTAssertEqual(model.errors["assignees:9"], "Only the owner and managers change this team's folders.")
        XCTAssertEqual(model.shownAssignees(key: "9", saved: zz.assignees), [25], "The chips go back to what was saved")
        XCTAssertFalse(model.busy.contains("assignees:9"))
        XCTAssertNil(dialog.status)

        var heard = 0
        model.after = { _ in heard += 1 }
        let reads = requests.sent.filter { $0.path == "/team/folders" }.count
        model.send(.rename(folderId: 9, title: "Zz 2"))
        requests.last("/team/folders/rename")?.done(["code": -1, "message": "That folder is gone.", "reason": "not_found"])
        XCTAssertEqual(heard, 1, "A folder gone elsewhere reads the feed list again")
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/folders" }.count, reads + 1, "and the folders")
    }

    // MARK: - A folder's icon

    /// Rule: a team folder's icon goes to the team's own endpoint with the team and the folder (the top level folder
    /// with none), in the payload the web sends, and never into the person's own folder icons. While it is out the
    /// folder shows the icon chosen; once it is in the folders and the feed list are drawn from the answer; a refusal
    /// says the server's words under the icon and the icon goes back.
    func test_aFoldersIconGoesToTheTeam_showsWhileItIsOut_andARefusalPutsItBack() throws {
        let requests = Requests()
        let dialog = loadedFolders("member", viewerId: 25, requests: requests)
        let model = dialog.folders
        var heard: [TeamFolderSettingChange] = []
        model.after = { heard.append($0) }
        let zz = try XCTUnwrap(model.listing?.folder(9))
        let landmark = TeamFolderIcon(type: "preset", data: "landmark", color: "#1e88e5", set: "lucide")

        model.send(.icon(folderId: 9, isRoot: false, icon: landmark))
        let sent = try XCTUnwrap(requests.last("/team/folders/icon"))
        XCTAssertEqual(sent.parameters, ["team_id": "1", "folder_id": "9", "icon_type": "preset", "icon_data": "landmark",
                                         "icon_color": "#1e88e5", "icon_set": "lucide"])
        XCTAssertNil(requests.sent.first { $0.path.hasPrefix("/reader/") }, "Nothing goes to the person's own folder icons")
        XCTAssertEqual(TeamFolderIcon(model.shownIcon(zz)), landmark, "The icon chosen shows while it is out")
        XCTAssertTrue(model.busy.contains("folder_icon:9"))

        var answer = listingJSON()
        var folders = answer["folders"] as! [[String: Any]]
        folders[3]["icon"] = ["icon_type": "preset", "icon_data": "landmark", "icon_color": "#1e88e5", "icon_set": "lucide"]
        answer["folders"] = folders
        sent.done(answer)
        XCTAssertEqual(TeamFolderIcon(model.listing?.folder(9)?.icon), landmark, "The folders are drawn from the answer")
        XCTAssertEqual(heard, [.icon(folderId: 9, isRoot: false, icon: landmark)], "and the feed list is read again")

        let shown = try XCTUnwrap(model.listing?.folder(9))
        model.send(.icon(folderId: 9, isRoot: false, icon: nil))
        XCTAssertEqual(requests.last("/team/folders/icon")?.parameters,
                       ["team_id": "1", "folder_id": "9", "icon_type": "none", "icon_data": "", "icon_color": "", "icon_set": "lucide"],
                       "The plain icon takes the team's away")
        XCTAssertNil(model.shownIcon(shown))
        requests.last("/team/folders/icon")?.done(["code": -1, "reason": "invalid_icon", "message": "That icon can't be used."])
        XCTAssertEqual(model.errors["folder_icon:9"], "That icon can't be used.")
        XCTAssertEqual(TeamFolderIcon(model.shownIcon(shown)), landmark, "A refused change puts the icon back")

        XCTAssertEqual(TeamFolderRules.request(.icon(folderId: 1, isRoot: true, icon: landmark), teamId: 1).parameters["folder_id"], nil,
                       "The top level folder is named by no folder")
        let upload = TeamFolderRules.request(.iconUpload(folderId: 9, isRoot: false, png: Data([1, 2, 3])), teamId: 1)
        XCTAssertEqual(upload.path, "/team/folders/icon")
        XCTAssertEqual(upload.parameters, ["team_id": "1", "folder_id": "9"])
        XCTAssertEqual(upload.file?.name, "photo", "The image goes where the team endpoint reads it")
    }

    /// Rule: the chooser's picks build on the icon being chosen as the web's do: a preset or an emoji keeps the color
    /// picked, a color keeps the icon, and a color picked with no icon gives the open folder in it.
    func test_theChoosersPicksBuildOnTheIconBeingChosen() {
        let red = TeamFolderIconRules.color("#e53935", current: nil)
        XCTAssertEqual(red, TeamFolderIcon(type: "preset", data: "folder-open", color: "#e53935", set: "lucide"))
        let star = TeamFolderIconRules.preset("star", set: "heroicons-solid", current: red)
        XCTAssertEqual(star, TeamFolderIcon(type: "preset", data: "star", color: "#e53935", set: "heroicons-solid"))
        XCTAssertEqual(TeamFolderIconRules.color("#1e88e5", current: star).data, "star")
        let plain = TeamFolderIconRules.preset("star", set: "lucide", current: nil)
        XCTAssertEqual(plain.color, TeamFolderIcon.noColor, "A preset with no color picked takes the web's default")
        XCTAssertTrue(CustomIconRenderer.takesThemeTextColor(iconType: plain.type, iconColor: plain.color),
                      "which is drawn in the theme's text color")
        XCTAssertEqual(TeamFolderIconRules.emoji("📰", current: red), TeamFolderIcon(type: "emoji", data: "📰", color: "#e53935"))
    }

    /// Rule: with an emoji chosen, a color tapped changes nothing the folder would show, since the server keeps no
    /// color on an emoji, so Save stays off. The color is kept for the next preset picked, as the web's picker keeps
    /// it (reader_team.js pick_folder_icon), and that preset turns Save on.
    func test_aColorTappedOverAnEmojiLeavesSaveOff_andIsKeptForTheNextPreset() {
        var draft = TeamFolderIconDraft(current: TeamFolderIcon(type: "emoji", data: "📰"))
        XCTAssertFalse(draft.changed)
        draft.pickColor("#e53935")
        XCTAssertEqual(draft.icon?.type, "emoji", "The emoji stays")
        XCTAssertFalse(draft.changed, "A color on an emoji is nothing to save")
        draft.pickPreset("star", set: "lucide")
        XCTAssertEqual(draft.icon, TeamFolderIcon(type: "preset", data: "star", color: "#e53935", set: "lucide"),
                       "The next preset takes the color tapped")
        XCTAssertTrue(draft.changed)

        var picked = TeamFolderIconDraft(current: nil)
        picked.pickEmoji("🐶")
        XCTAssertTrue(picked.changed, "A new emoji is something to save")
        picked.pickColor("#1e88e5")
        XCTAssertTrue(picked.changed)
        var recolored = TeamFolderIconDraft(current: TeamFolderIcon(type: "preset", data: "star", color: "#e53935", set: "lucide"))
        recolored.pickColor("#1e88e5")
        XCTAssertTrue(recolored.changed, "A color on a preset changes it")
    }

    /// Rule: a photo still loading never replaces a newer choice. Every pick after a photo, and a second photo, makes
    /// its load stale, and a stale load changes nothing, not even to say it couldn't be read.
    func test_aPhotoStillLoadingNeverReplacesANewerChoice() {
        let png = Data([0x89, 0x50, 0x4E, 0x47])
        var draft = TeamFolderIconDraft(current: nil)
        let slow = draft.startPhoto()
        draft.pickPreset("landmark", set: "lucide")
        XCTAssertEqual(draft.finishPhoto(png, choice: slow), .stale)
        XCTAssertEqual(draft.icon?.data, "landmark", "The preset picked while the photo loaded stays")
        XCTAssertNil(draft.image, "and Save sends the preset, not the photo")
        XCTAssertEqual(draft.finishPhoto(nil, choice: slow), .stale, "A stale photo that can't be read says nothing")

        let first = draft.startPhoto()
        let second = draft.startPhoto()
        XCTAssertEqual(draft.finishPhoto(png, choice: first), .stale, "A second photo picked replaces the first")
        XCTAssertEqual(draft.finishPhoto(png, choice: second), .applied)
        XCTAssertEqual(draft.image, png)
        XCTAssertEqual(draft.icon?.type, "upload")
        XCTAssertTrue(draft.changed)

        let unreadable = draft.startPhoto()
        XCTAssertEqual(draft.finishPhoto(nil, choice: unreadable), .unreadable)
        XCTAssertEqual(draft.image, png, "A photo that can't be read leaves the choice before it")
        draft.pickColor("#e53935")
        XCTAssertNil(draft.image, "A pick after a photo replaces it")
        XCTAssertEqual(draft.icon, TeamFolderIcon(type: "preset", data: "folder-open", color: "#e53935", set: "lucide"))
    }

    /// Rule: a photo load stopped before it started reads nothing. A preset picked straight after the photo, with no
    /// turn of the main actor between them, stops the load before its task first runs, so the photo is never read.
    func test_aPhotoLoadStoppedBeforeItStartsNeverReadsThePhoto() {
        let conversions = PhotoConversions()
        let model = TeamFolderIconChooserModel(current: nil, makeIcon: { conversions.make($0) })
        var reads = 0
        let load = model.pickPhoto {
            reads += 1
            return Data([1, 2, 3])
        }
        model.pickPreset("landmark", set: "lucide")
        waitForEnd(of: load)

        XCTAssertEqual(reads, 0, "The stopped photo is never read")
        XCTAssertEqual(conversions.made, [], "nor made into an icon")
        XCTAssertEqual(model.draft.icon?.data, "landmark", "and the preset picked stays")
        XCTAssertNil(model.draft.image)
    }

    /// Rule: a photo something newer replaced is never made into an icon. A preset picked while the photo is still
    /// being read stops its load, so the data that arrives afterwards starts no conversion, and the preset stays.
    func test_aPhotoLoadStoppedBeforeItsDataArrivesStartsNoConversion() {
        let conversions = PhotoConversions()
        let model = TeamFolderIconChooserModel(current: nil, makeIcon: { conversions.make($0) })
        let photo = PhotoRead()
        let load = model.pickPhoto { await photo.data() }
        wait(for: [photo.asked], timeout: SimulatorTestTiming.realWorkTimeout)

        model.pickPreset("landmark", set: "lucide")
        photo.arrive(Data([1, 2, 3]))
        waitForEnd(of: load)

        XCTAssertEqual(conversions.made, [], "The stopped photo is never made into an icon")
        XCTAssertEqual(model.draft.icon?.data, "landmark", "and the preset picked stays")
        XCTAssertNil(model.draft.image)
    }

    /// Rule: one photo load at most is out. A second photo picked while the first is still being read stops the first,
    /// so only the second is made into an icon, and it is what Save sends.
    func test_aSecondPhotoPickedWhileTheFirstLoadsIsTheOnlyOneMadeIntoAnIcon() {
        let conversions = PhotoConversions()
        let model = TeamFolderIconChooserModel(current: nil, makeIcon: { conversions.make($0) })
        let first = PhotoRead()
        let second = PhotoRead()
        let firstLoad = model.pickPhoto { await first.data() }
        wait(for: [first.asked], timeout: SimulatorTestTiming.realWorkTimeout)
        let secondLoad = model.pickPhoto { await second.data() }
        wait(for: [second.asked], timeout: SimulatorTestTiming.realWorkTimeout)

        first.arrive(Data([1]))
        second.arrive(Data([2]))
        waitForEnd(of: firstLoad)
        waitForEnd(of: secondLoad)

        XCTAssertEqual(conversions.made, [Data([2])], "Only the second photo is made into an icon")
        XCTAssertEqual(model.choiceToSave(), .image(PhotoConversions.icon(Data([2]))))
    }

    /// Rule: closing the chooser stops a photo still loading. Cancel and Save close it, and so does the sheet swiped
    /// away, which this test does by taking the chooser off the screen.
    func test_closingTheChooserStopsAPhotoStillLoading() throws {
        let conversions = PhotoConversions()
        let model = TeamFolderIconChooserModel(current: nil, makeIcon: { conversions.make($0) })
        let chooser = TeamFolderIconChooser(folderTitle: "City Hall", isRoot: false, current: nil, model: model,
                                            close: {}, save: { _ in })
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first(where: \.isKeyWindow)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 430, height: 900)
        let host = UIHostingController(rootView: chooser)
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer {
            window.isHidden = true
            previousWindow?.makeKeyAndVisible()
        }
        XCTAssertTrue(runUntil { host.view.layoutIfNeeded(); return TeamDrawn.draws(host.view, identifier: "team-icon-preview") },
                      "The chooser is on the screen")

        let photo = PhotoRead()
        let load = model.pickPhoto { await photo.data() }
        wait(for: [photo.asked], timeout: SimulatorTestTiming.realWorkTimeout)
        window.rootViewController = nil
        XCTAssertTrue(runUntil { load.isCancelled }, "Closing the chooser stops the photo's load")

        photo.arrive(Data([1, 2, 3]))
        waitForEnd(of: load)
        XCTAssertEqual(conversions.made, [], "and the photo is never made into an icon")
    }

    /// Waits for a photo's load to end, stopped or not.
    private func waitForEnd(of load: Task<Void, Never>) {
        let ended = expectation(description: "the photo's load ended")
        Task {
            await load.value
            ended.fulfill()
        }
        wait(for: [ended], timeout: SimulatorTestTiming.realWorkTimeout)
    }

    /// Runs the main run loop until the condition holds, for work the test doesn't schedule itself (SwiftUI drawing and
    /// its appearance callbacks).
    private func runUntil(_ condition: () -> Bool) -> Bool {
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while !condition() && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    /// Rule: a connection that can't send files sends nothing for an image and answers that nothing came, so the
    /// folder's icon stays as it was. The test doubles here send no files.
    func test_aConnectionThatCantSendFilesSendsNothing_andTheIconStays() throws {
        let requests = Requests()
        let dialog = loadedFolders("member", viewerId: 25, requests: requests)
        let model = dialog.folders
        let zz = try XCTUnwrap(model.listing?.folder(9))
        let sentBefore = requests.sent.count

        model.send(.iconUpload(folderId: 9, isRoot: false, png: Data([1, 2, 3])))
        XCTAssertEqual(requests.sent.count, sentBefore, "Nothing is sent without the file")
        XCTAssertNil(model.shownIcon(zz), "The folder keeps the icon it had")
        XCTAssertFalse(model.busy.contains("folder_icon:9"))
        XCTAssertEqual(model.errors["folder_icon:9"], TeamMenus.failedMessage)
    }

    /// Rule: the chooser offers only icons the app draws: every outline and filled icon it lists is bundled.
    func test_everyIconTheChooserOffersIsOneTheAppDraws() {
        for (categories, set) in [(TeamFolderIconPalette.outline, "lucide"), (TeamFolderIconPalette.filled, "heroicons-solid")] {
            for name in categories.flatMap(\.items) {
                XCTAssertNotNil(TeamFolderLook.presetTemplate(name, set: set), "\(set)/\(name)")
            }
        }
        XCTAssertEqual(TeamFolderIconPalette.colors.count, 84)
        XCTAssertTrue(TeamFolderIconPalette.matches("folder open", name: "folder-open", category: "Files"))
        XCTAssertFalse(TeamFolderIconPalette.matches("pizza", name: "folder-open", category: "Files"))

        // TeamFoldersTests.swift: an image from the library is made small before it is sent, off the main thread,
        // where the chooser makes it, and a small one keeps its size.
        func photo(_ width: CGFloat, _ height: CGFloat) -> Data {
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            return UIGraphicsImageRenderer(size: CGSize(width: width, height: height), format: format).pngData { context in
                UIColor.red.setFill()
                context.fill(CGRect(x: 0, y: 0, width: width, height: height))
            }
        }
        let wide = photo(1000, 500)
        var made: Data?
        let done = expectation(description: "made small off the main thread")
        DispatchQueue.global(qos: .userInitiated).async {
            made = TeamFolderIconPalette.iconImage(wide)
            done.fulfill()
        }
        wait(for: [done], timeout: SimulatorTestTiming.realWorkTimeout)
        let png = made.flatMap(UIImage.init(data:))
        XCTAssertEqual(png.map { $0.size.width * $0.scale }, 256)
        XCTAssertEqual(png.map { $0.size.height * $0.scale }, 128)
        let small = TeamFolderIconPalette.iconImage(photo(100, 50)).flatMap(UIImage.init(data:))
        XCTAssertEqual(small.map { $0.size.width * $0.scale }, 100, "A small image is never made larger")
        XCTAssertEqual(small.map { $0.size.height * $0.scale }, 50)
        XCTAssertNil(TeamFolderIconPalette.iconImage(Data("not an image".utf8)))
    }

    // MARK: - One for the team

    private func mutedSite(_ feedId: Int, _ title: String, by username: String?) -> [String: Any] {
        ["feed_id": feedId, "feed_title": title, "stories_per_month": 30, "also_in": [], "muted": true,
         "muted_by": username.map { ["user_id": 24, "username": $0] as Any } ?? NSNull()]
    }

    /// Rule: what is one for the team on a site in a folder lists reads only in a shared folder, and its example names
    /// the teammate who muted one of its sites, or says what anyone's reading or saving does.
    func test_oneForTheTeamListsReadsOnlyInASharedFolder_andItsExampleNamesWhoMuted() throws {
        let shared = try XCTUnwrap(TeamListedFolder(json: folder(9, 1, ["Zz"], sites: [site(195, "Slickdeals")])))
        let sharedText = TeamFolderRules.oneForTheTeam(shared, readMode: "shared")
        XCTAssertEqual(sharedText.items, ["Reads", "Saved stories", "Training", "Mutes", "Notifications", "Site names", "View settings"])
        XCTAssertEqual(sharedText.example,
                       "A story anyone reads here is read for all of you, and a site anyone renames is renamed for all of you.")
        for mode in ["receipts", "personal"] {
            let own = TeamFolderRules.oneForTheTeam(shared, readMode: mode)
            XCTAssertFalse(own.items.contains("Reads"), "\(mode): each person keeps their own reads")
            XCTAssertEqual(own.items.count, 6)
            XCTAssertEqual(own.example,
                           "A story anyone saves here is saved for all of you, and a site anyone renames is renamed for all of you.")
        }
        let muted = try XCTUnwrap(TeamListedFolder(json: folder(9, 1, ["Zz"], sites: [
            mutedSite(74, "MetaFilter", by: nil), mutedSite(195, "Slickdeals", by: "devon"),
        ])))
        XCTAssertEqual(TeamFolderRules.oneForTheTeam(muted, readMode: "receipts").example,
                       "devon muted Slickdeals, so it is muted for all of you.",
                       "The example names a teammate who muted a site, never a mute with nobody to name")
    }

    func test_aFolderReadAskedBeforeAChangeWentThroughNeverDrawsOverIt() {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let model = dialog.folders
        model.loadListing()
        let staleRead = requests.sent.last!
        model.send(.rename(folderId: 9, title: "Zz 2"))
        var renamed = listingJSON()
        var folders = renamed["folders"] as! [[String: Any]]
        folders[3]["title"] = "Zz 2"
        renamed["folders"] = folders
        requests.last("/team/folders/rename")?.done(renamed)
        staleRead.done(listingJSON())
        XCTAssertEqual(model.listing?.folder(9)?.title, "Zz 2")
    }

    /// Rule: the days before Coverage calls a folder out are saved like any other change, so a Coverage read asked before
    /// the save went through never puts the old number back, and Coverage is read again once the save is in.
    func test_aCoverageReadAskedBeforeTheCallOutDaysWereSavedNeverPutsTheOldNumberBack() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests, tab: .coverage)
        requests.last("/team/coverage")?.done(coverageJSON())
        let model = dialog.folders
        model.loadCoverage()
        let staleRead = try XCTUnwrap(requests.sent.last)
        let reads = requests.sent.filter { $0.path == "/team/coverage" }.count
        model.setStaleDays(14)
        XCTAssertEqual(model.shownStaleDays, 14, "The pick shows at once while it saves")
        var saved = coverageJSON()
        saved["stale_days"] = 14
        try XCTUnwrap(requests.last("/team/coverage/stale_days")).done(saved)
        staleRead.done(coverageJSON())
        XCTAssertEqual(model.coverage?.staleDays, 14, "The older read is dropped")
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/coverage" }.count, reads + 1,
                       "Coverage is read again once nothing is out")
    }

    /// Rule: a folder made from a field empties that field, and the new folder's settings open with nothing typed in
    /// them. The top level folder's settings make a folder in the top level folder, as the list's New folder does, so
    /// the field is told apart by where it was typed, not by the folder it made the new one in.
    func test_aFolderMadeEmptiesTheFieldItWasTypedIn_andTheNewFolderOpensWithNothingTyped() throws {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests)
        let model = dialog.folders
        let root = try XCTUnwrap(model.listing?.root)
        model.open(root.folderId, fromCoverage: false)
        model.subfolderTitle = "Zz new"
        model.make(model.subfolderTitle, parentId: nil, from: .settings)
        let made = try XCTUnwrap(requests.last("/team/folders/create"))
        XCTAssertEqual(made.parameters, ["team_id": "1", "title": "Zz new"], "The top level folder takes no parent_id")
        model.send(.assignees(folderId: root.folderId, isRoot: true, userIds: [23]))
        made.done(listingWith(folder(99, 1, ["Zz new"]), madeId: 99))
        XCTAssertEqual(model.subfolderTitle, "",
                       "The top level folder's own field is emptied, though a later change kept its answer from being drawn")
        try XCTUnwrap(requests.last("/team/folders/assignees")).done(listingWith(folder(99, 1, ["Zz new"])))

        model.open(9, fromCoverage: false)
        model.subfolderTitle = "Half typed"
        model.backToList()
        model.newFolderOpen = true
        model.newFolderTitle = "Zz list"
        model.make(model.newFolderTitle, parentId: nil, from: .list)
        try XCTUnwrap(requests.last("/team/folders/create")).done(listingWith(folder(98, 1, ["Zz list"]), madeId: 98))
        XCTAssertEqual(model.opened, TeamOpenFolder(folderId: 98, fromCoverage: false))
        XCTAssertEqual(model.newFolderTitle, "")
        XCTAssertFalse(model.newFolderOpen)
        XCTAssertEqual(model.subfolderTitle, "", "Nothing typed for another folder shows in the new folder's settings")
    }

    // MARK: - Where the tab is

    func test_settingsOpenedFromCoverageLeadBackToCoverage_andAFolderAskedForBeforeTheFoldersArriveOpensOnceTheyDo() {
        let requests = Requests()
        let dialog = loadedFolders("owner", viewerId: 23, requests: requests, tab: .coverage)
        requests.last("/team/coverage")?.done(coverageJSON())
        dialog.openFolder(3, fromCoverage: true)
        XCTAssertEqual(dialog.tab, .folders)
        XCTAssertNil(dialog.folders.opened, "The folders aren't read yet")
        requests.last("/team/folders")?.done(listingJSON())
        XCTAssertEqual(dialog.folders.opened, TeamOpenFolder(folderId: 3, fromCoverage: true))
        dialog.folders.backToCoverage()
        XCTAssertEqual(dialog.tab, .coverage)
        XCTAssertNil(dialog.folders.opened)

        let menus = Requests()
        let fromMenu = loadedFolders("member", viewerId: 25, requests: menus, folderId: 10)
        XCTAssertEqual(fromMenu.folders.opened, TeamOpenFolder(folderId: 10, fromCoverage: false),
                       "Team folder settings in a menu, and the banner's Folder settings, open that folder")
    }
}

/// TeamFoldersTests.swift: a photo's data that arrives when the test says so, as a slow read from the photo library
/// would (TeamFolderIconChooserModel.pickPhoto).
@MainActor private final class PhotoRead {
    let asked = XCTestExpectation(description: "the photo is being read")
    private var waiting: CheckedContinuation<Data?, Never>?
    private var arrived: Data??

    func data() async -> Data? {
        asked.fulfill()
        if let arrived {
            return arrived
        }
        return await withCheckedContinuation { waiting = $0 }
    }

    func arrive(_ data: Data?) {
        arrived = .some(data)
        waiting?.resume(returning: data)
        waiting = nil
    }
}

/// TeamFoldersTests.swift: the conversion of a photo into the icon's PNG, which records each photo it is handed. It
/// runs off the main actor, so the record is kept under a lock.
private final class PhotoConversions: @unchecked Sendable {
    private let lock = NSLock()
    private var inputs: [Data] = []

    var made: [Data] {
        lock.lock()
        defer { lock.unlock() }
        return inputs
    }

    static func icon(_ data: Data) -> Data { Data([0x89, 0x50]) + data }

    func make(_ data: Data) -> Data? {
        lock.lock()
        inputs.append(data)
        lock.unlock()
        return Self.icon(data)
    }
}
