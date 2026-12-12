import XCTest

@testable import NewsBlur

/// TeamMenusTests.swift checks the team's feed list menus (TeamMenus.swift): which items each row gets for someone who
/// may change the team's folders and someone who may not, what the app leaves out, what each change sends, what a
/// refusal says, where a folder or site can go, and the Move to team sheet's rules (TeamMoveToTeam.swift): what it
/// sends, that it moves only on the preview of exactly that, and how it follows a change made elsewhere. The rules are
/// the web's (media/js/newsblur/common/team_feed_list.js, reader/reader_move_to_team.js and
/// node/tests/team_feed_list.test.js).
@MainActor final class Test_TeamMenus: XCTestCase {
    private func root(canEdit: Bool, role: String, id: Int? = 1) -> TeamFolderEntry {
        TeamFolderEntry(id: id, path: ["Harbor Dispatch"], canEdit: canEdit, isRoot: true, teamId: 1,
                        teamName: "Harbor Dispatch", role: role)
    }

    private func folder(_ id: Int, _ path: [String], mode: String = "shared") -> TeamFolderEntry {
        TeamFolderEntry(id: id, path: ["Harbor Dispatch"] + path, readMode: mode, canEdit: true)
    }

    private var cityHall: TeamFolderEntry { folder(2, ["City Hall"]) }

    private func menu(_ kind: TeamMenuPlace.Kind, team: TeamFolderEntry?, folder: TeamFolderEntry? = nil,
                      teamSite: Bool = false, exception: Bool = false) -> TeamMenuAnswer? {
        TeamMenus.menu(TeamMenuPlace(kind: kind, team: team, folder: folder, teamSite: teamSite, exception: exception))
    }

    // MARK: - Which items

    func test_whoMayChangeTheTeamsFoldersComesFromCanEditAlone_theTopLevelFolderIsNeverMovedRenamedOrDeleted() {
        let siteBase: [TeamMenuKey] = [.markRead, .reload, .separator, .stats, .siteSettings, .teamNotifications, .notifications,
                                       .separator, .teamNote, .train, .mute, .rename, .separator]
        let editors = [root(canEdit: true, role: "owner"), root(canEdit: true, role: "manager"),
                       // TeamMenusTests.swift: a member of a team that lets members edit its folders.
                       root(canEdit: true, role: "member")]
        for team in editors {
            let role = team.role ?? ""
            XCTAssertEqual(menu(.folder, team: team, folder: cityHall), .items([
                .markRead, .teamAddSite, .teamAddFolder, .separator, .folderSettings, .teamSettings, .teamNotifications,
                .separator, .teamMove, .teamRename, .teamDelete]), role)
            XCTAssertEqual(menu(.folder, team: team, folder: team), .items([
                .markRead, .teamAddSite, .teamAddFolder, .separator, .folderSettings, .teamSettings, .teamNotifications]), role)
            XCTAssertEqual(menu(.site, team: team, folder: cityHall, teamSite: true),
                           .items(siteBase + [.teamChangeFolders, .teamRemove]), role)
            XCTAssertEqual(menu(.folder, team: team), .extra([.moveToTeam]), role)
            XCTAssertEqual(menu(.site, team: team), .extra([.moveToTeam]), role)
            XCTAssertEqual(menu(.site, team: team, folder: cityHall, teamSite: true, exception: true),
                           .items([.exception, .separator] + siteBase + [.teamChangeFolders, .teamRemove]), role)
        }

        // TeamMenusTests.swift: a member while the team keeps its folders to the owner and managers, and a manager
        // whose answer says otherwise is read the same way: the server's can_edit decides.
        for team in [root(canEdit: false, role: "member"), root(canEdit: false, role: "manager")] {
            let managed: TeamMenuAnswer = .items([.markRead, .separator, .folderSettings, .teamNotifications, .separator, .managed])
            XCTAssertEqual(menu(.folder, team: team, folder: cityHall), managed)
            XCTAssertEqual(menu(.folder, team: team, folder: team), managed)
            XCTAssertEqual(menu(.site, team: team, folder: cityHall, teamSite: true), .items(siteBase + [.managed]))
            XCTAssertEqual(menu(.site, team: team, folder: cityHall, teamSite: true, exception: true), .items(siteBase + [.managed]))
            XCTAssertNil(menu(.folder, team: team), "No Move to team for someone who may not change the team's folders")
            XCTAssertNil(menu(.site, team: team))
        }
    }

    func test_aPrivatePlacementActsForTheTeamWhileItsFoldersStayThePersonsOwn() {
        for team in [root(canEdit: true, role: "manager"), root(canEdit: false, role: "member")] {
            guard case let .items(keys)? = menu(.site, team: team, folder: nil, teamSite: true) else {
                return XCTFail("A team site placed in one of the person's own folders gets the team's site menu")
            }
            XCTAssertEqual(Array(keys.suffix(2)), [.changeFolders, .delete])
            XCTAssertTrue(keys.contains(.train) && keys.contains(.mute) && keys.contains(.rename))
            XCTAssertFalse(keys.contains(.teamChangeFolders) || keys.contains(.teamRemove) || keys.contains(.managed))
        }
    }

    func test_anAccountOnNoTeamKeepsItsOwnMenusWithNothingAdded() {
        for kind in [TeamMenuPlace.Kind.folder, .site] {
            XCTAssertNil(menu(kind, team: nil))
            XCTAssertNil(menu(kind, team: nil, folder: cityHall, teamSite: true))
        }
    }

    func test_theAppLeavesOutWhatItHasNoScreenForAndKeepsTheWebsGroups() {
        guard case let .items(keys)? = menu(.site, team: root(canEdit: true, role: "manager"), folder: cityHall,
                                             teamSite: true, exception: true) else { return XCTFail() }
        XCTAssertEqual(TeamMenus.groups(keys), [
            [.markRead, .reload], [.stats, .teamNotifications, .notifications], [.teamNote, .train, .mute, .rename],
            [.teamChangeFolders, .teamRemove],
        ])
    }

    // MARK: - What each item says

    func test_markingSaysForTheTeamOnlyWhereReadsAreShared_andAMutedSiteSaysWhoMutedIt() {
        let team = root(canEdit: true, role: "manager")
        let place = TeamMenuPlace(kind: .site, team: team, folder: cityHall, teamSite: true)
        XCTAssertEqual(TeamMenus.item(.markRead, place: place, shared: true).title, "Mark as read for the team…")
        XCTAssertEqual(TeamMenus.item(.markRead, place: place, shared: false).title, "Mark as read…")

        let muted = TeamMenus.item(.mute, place: place, siteActive: false, mutedBy: "devon")
        XCTAssertEqual(muted.title, "Unmute for the team")
        XCTAssertEqual(muted.subtitle, "Muted for the team by devon")
        XCTAssertNil(TeamMenus.item(.mute, place: place, siteActive: true, mutedBy: "devon").subtitle)

        let remove = TeamMenus.item(.teamRemove, place: place)
        XCTAssertEqual(remove.title, "Remove from City Hall…")
        XCTAssertEqual(remove.subtitle, "For everyone")
        XCTAssertTrue(remove.destructive)
        XCTAssertTrue(TeamMenus.item(.teamNote, place: place).note, "The team note is a line, not something to choose")

        let ownFolder = TeamMenuPlace(kind: .folder, team: team)
        XCTAssertEqual(TeamMenus.item(.moveToTeam, place: ownFolder).subtitle, "Make it a Harbor Dispatch folder")
        XCTAssertEqual(TeamMenus.item(.managed, place: TeamMenuPlace(kind: .folder, team: team, folder: cityHall)).subtitle,
                       "The owner and managers change this team's folders")
        XCTAssertEqual(TeamMenus.item(.managed, place: place).subtitle, "The owner and managers move and remove this team's sites")
        XCTAssertTrue(TeamMenus.deleteQuestion(cityHall).message.contains("City Hall"))
        XCTAssertTrue(TeamMenus.removeQuestion(siteTitle: "MakeUseOf", folder: cityHall).message.contains("MakeUseOf"))
    }

    // MARK: - What each change sends

    func test_eachChangeSendsTheTeamFolderItNames_andLeavesOutTheTopLevelFolder() {
        let top = root(canEdit: true, role: "manager", id: 1)
        let unmade = root(canEdit: true, role: "manager", id: nil)
        XCTAssertEqual(TeamMenus.request(.create(parent: top, title: "Zz"), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/create", parameters: ["team_id": "1", "title": "Zz"]))
        XCTAssertEqual(TeamMenus.request(.create(parent: cityHall, title: "Zz"), teamId: 1).parameters,
                       ["team_id": "1", "title": "Zz", "parent_id": "2"])
        XCTAssertEqual(TeamMenus.request(.rename(cityHall, title: "City Desk"), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/rename", parameters: ["team_id": "1", "folder_id": "2", "title": "City Desk"]))
        XCTAssertEqual(TeamMenus.request(.move(folder(5, ["Port", "Labor"]), to: top), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/move", parameters: ["team_id": "1", "folder_id": "5"]))
        XCTAssertEqual(TeamMenus.request(.move(folder(5, ["Labor"]), to: cityHall), teamId: 1).parameters["parent_id"], "2")
        XCTAssertEqual(TeamMenus.request(.delete(cityHall), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/delete", parameters: ["team_id": "1", "folder_id": "2"]))
        XCTAssertEqual(TeamMenus.request(.addSite(to: unmade, url: "https://example.com/feed"), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/add_site", parameters: ["team_id": "1", "url": "https://example.com/feed"]))
        XCTAssertEqual(TeamMenus.request(.removeSite(feedId: "84", from: cityHall), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/remove_site", parameters: ["team_id": "1", "feed_id": "84", "folder_id": "2"]))
        XCTAssertEqual(TeamMenus.request(.moveSite(feedId: "84", from: top, to: cityHall), teamId: 1),
                       TeamMenuRequest(path: "/team/folders/move_site", parameters: ["team_id": "1", "feed_id": "84", "to_folder_id": "2"]))
        XCTAssertEqual(TeamMenus.muteRequest(feedId: "84", mute: false),
                       TeamMenuRequest(path: "/reader/set_feed_mute", parameters: ["feed_id": "84", "mute": "false"]))
    }

    func test_aRefusalKeepsTheServersWords_andOneForSomethingNoLongerThereSaysSo() {
        XCTAssertEqual(TeamMenus.outcome(["code": 1, "folder_id": 31]), .done(folderId: 31))
        XCTAssertEqual(TeamMenus.outcome(["code": -1, "reason": "folder_title_taken",
                                          "message": "There's already a folder with that name in the same place."]),
                       .refused(message: "There's already a folder with that name in the same place.", notThere: false))
        XCTAssertEqual(TeamMenus.outcome(["code": -1, "reason": "not_found", "message": "That team folder or site wasn't found."]),
                       .refused(message: "That team folder or site wasn't found.", notThere: true))
        XCTAssertEqual(TeamMenus.outcome(nil), .refused(message: "That didn't work. Please try again.", notThere: false))
    }

    // MARK: - Where things can go

    func test_destinationsListTheTopLevelFolderFirst_andAFolderMovesAnywhereButIntoItself() {
        let top = root(canEdit: true, role: "manager")
        let entries = [folder(6, ["agenda"]), folder(2, ["City Hall"]), folder(5, ["Port", "Labor"]), top,
                       folder(4, ["Port"]), folder(9, ["City Hall Annex"]), folder(10, ["City Hall", "Zoning"])]
        XCTAssertEqual(TeamMenus.destinations(entries).map(\.entry.id),
                       [1, 6, 2, 10, 9, 4, 5], "Top level first, then depth first, alphabetically without regard to case")
        XCTAssertEqual(TeamMenus.folderMoveDestinations(entries, moving: cityHall).map(\.entry.id), [1, 6, 9, 4, 5],
                       "City Hall can't go into itself or Zoning, while City Hall Annex is a folder of its own")
    }

    // MARK: - Move to team

    @MainActor private final class Requests: TeamRequesting {
        var sent: [(path: String, parameters: [String: String], done: (Any?) -> Void)] = []
        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append((path, parameters, done))
        }
        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append((path, parameters, done))
        }
    }

    private func preview(_ actions: [String], foldersGo: Bool = true) -> [String: Any] {
        ["code": 1, "kind": "folder", "problem": NSNull(),
         "folders": [["path": ["Zz"], "team_path": foldersGo ? ["Zz"] as Any : NSNull()]],
         "sites": actions.enumerated().map { ["feed_id": 100 + $0.offset, "feed_title": "Site \($0.offset)", "action": $0.element] }]
    }

    private func waitUntil(_ condition: () -> Bool) {
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while !condition() && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.01))
        }
    }

    func test_moveToTeamMovesOnlyOnThePreviewOfExactlyWhatItSends() throws {
        let requests = Requests()
        let entries = [root(canEdit: true, role: "owner"), cityHall]
        let model = TeamMoveToTeamModel(subject: .folder(path: ["Zz iOS own", "News/Notes"]), teamId: 1, teamName: "Harbor Dispatch",
                                        entries: entries, requests: requests)
        model.titleDelay = 0
        XCTAssertEqual(model.choice, .new, "A folder starts on a new team folder named after itself")
        XCTAssertEqual(model.parameters(), ["team_id": "1", "folder_path": #"["Zz iOS own","News/Notes"]"#, "title": "News/Notes"])

        model.loadPreview()
        let first = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(first.path, "/team/folders/move_to_team_preview")
        XCTAssertFalse(model.canMove, "Nothing moves before the preview is in")

        // TeamMenusTests.swift: the name is changed while that preview is out. Its answer, arriving late, describes
        // the earlier name, so it is dropped and the button stays off.
        model.titleChanged("Zz iOS team")
        first.done(preview(["moves"]))
        XCTAssertNil(model.preview)
        XCTAssertFalse(model.canMove)

        // TeamMenusTests.swift: the preview for the typed name is asked for once typing pauses.
        waitUntil { requests.sent.count == 2 }
        let second = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(second.parameters["title"], "Zz iOS team")
        second.done(preview(["moves", "stays_private"]))
        XCTAssertTrue(model.canMove)

        model.choose(.existing(cityHall))
        XCTAssertFalse(model.canMove, "A new choice needs its own preview")
        let third = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(third.parameters["to_folder_id"], "2")
        XCTAssertNil(third.parameters["title"])
        third.done(preview(["already_in_folder"], foldersGo: false))
        XCTAssertFalse(model.canMove, "A folder whose sites are all there already, and none of whose folders goes, moves nothing")

        model.choose(.new)
        try XCTUnwrap(requests.sent.last).done(["code": -1, "reason": "folder_title_taken", "message": "Taken."])
        XCTAssertEqual(model.error, "Taken.")
        XCTAssertFalse(model.canMove)
        model.loadPreview()
        try XCTUnwrap(requests.sent.last).done(preview(["moves"]))

        var movedInto: Int?
        model.moved = { movedInto = $0 }
        model.move()
        let move = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(move.path, "/team/folders/move_to_team")
        XCTAssertEqual(move.parameters, model.parameters())
        move.done(["code": 1, "folder_id": 31])
        XCTAssertEqual(movedInto, 31)
    }

    func test_aSiteStartsOnTheTopLevelFolder_aFolderCannotJoinOneTheTeamHasNotMade() {
        let unmade = root(canEdit: true, role: "owner", id: nil)
        let site = TeamMoveToTeamModel(subject: .site(feedId: "373", title: "Ars"), teamId: 1, teamName: "Harbor Dispatch",
                                       entries: [unmade], requests: Requests())
        XCTAssertEqual(site.choice, .existing(unmade))
        XCTAssertEqual(site.parameters(), ["team_id": "1", "feed_id": "373"], "The top level folder is the team's default")
        let folder = TeamMoveToTeamModel(subject: .folder(path: ["Reading"]), teamId: 1, teamName: "Harbor Dispatch",
                                         entries: [unmade], requests: Requests())
        XCTAssertTrue(folder.destinations.isEmpty)
    }

    func test_aChangeMadeElsewhereWhileTheSheetIsOpenIsFollowed() throws {
        let requests = Requests()
        let owner = root(canEdit: true, role: "owner")
        let zz = folder(31, ["Zz iOS check"])
        let model = TeamMoveToTeamModel(subject: .site(feedId: "373", title: "Ars"), teamId: 1, teamName: "Harbor Dispatch",
                                        entries: [owner, cityHall, zz], requests: requests)
        model.choose(.existing(zz))
        var gone = false
        model.gone = { gone = true }

        model.teamFoldersChanged([owner, cityHall], root: owner)
        XCTAssertEqual(model.choice, .existing(owner), "A folder picked that is gone gives way to the first one left")
        XCTAssertEqual(model.destinations.map(\.entry.id), [1, 2])
        XCTAssertEqual(try XCTUnwrap(requests.sent.last).parameters["feed_id"], "373", "and the preview is asked for again")
        XCTAssertFalse(gone)

        model.teamFoldersChanged([owner, cityHall], root: root(canEdit: false, role: "member"))
        XCTAssertTrue(gone, "Someone who may no longer change the team's folders has nothing left to do here")
    }

    func test_aRefreshThatPutsTheViewerOnAnotherTeamClosesTheMoveSheet_neverMovingIntoThatTeam() throws {
        let requests = Requests()
        let owner = root(canEdit: true, role: "owner")
        let model = TeamMoveToTeamModel(subject: .folder(path: ["Reading"]), teamId: 1, teamName: "Harbor Dispatch",
                                        entries: [owner, cityHall], requests: requests)
        var gone = false
        model.gone = { gone = true }
        model.loadPreview()
        let asked = requests.sent.count

        let otherTeam = TeamFolderEntry(id: 90, path: ["Night Desk"], canEdit: true, isRoot: true, teamId: 2,
                                        teamName: "Night Desk", role: "owner")
        model.teamFoldersChanged([otherTeam], root: otherTeam)
        XCTAssertTrue(gone, "A sheet showing one team's name never moves into another")
        XCTAssertEqual(model.teamId, 1)
        XCTAssertEqual(requests.sent.count, asked, "Nothing is asked of the other team")
        try XCTUnwrap(requests.sent.last).done(preview(["moves"]))
        XCTAssertFalse(model.canMove, "An answer for the team it showed no longer moves anything")
    }

    func test_aPrivatePlacementMovesBetweenOwnFoldersByTheirWholePaths() {
        XCTAssertEqual(TeamMenus.ownChangeFoldersRequest(feedId: "103", fromFolder: "Work \u{25B8} News", toFolder: "Home \u{25B8} News"),
                       TeamMenuRequest(path: "/reader/move_feed_to_folders",
                                       parameters: ["feed_id": "103", "in_folder_paths": #"[["Work","News"]]"#,
                                                    "to_folder_paths": #"[["Home","News"]]"#]))
        XCTAssertEqual(TeamMenus.ownChangeFoldersRequest(feedId: "103", fromFolder: "everything", toFolder: "Reading").parameters["in_folder_paths"],
                       "[[]]", "The top level is the empty path")
        XCTAssertEqual(TeamMenus.ownChangeFoldersRequest(feedId: "103", fromFolder: "Reading", toFolder: "").parameters["to_folder_paths"], "[[]]")
    }

    func test_eachSiteInThePreviewSaysWhatHappensToIt() throws {
        let answer = try XCTUnwrap(TeamMovePreview(json: [
            "code": 1, "problem": ["reason": "folder_title_taken", "message": "Taken."],
            "sites": [
                ["feed_id": 84, "feed_title": "MakeUseOf", "action": "already_in_folder",
                 "in_team_folders": [["Harbor Dispatch", "City Hall"]], "also_leaves": [["Weekend"], ["Desk", "Later"]]],
                ["feed_id": 90, "feed_title": "Letters", "action": "stays_private", "message": "Newsletters arrive at one person's own address."],
                ["feed_id": 12, "feed_title": "Nieman Lab", "action": "moves"],
            ],
        ]))
        XCTAssertEqual(answer.problem, "Taken.")
        let statuses = answer.sites.map(TeamMoveSiteStatus.of)
        XCTAssertEqual(statuses.map(\.kind), [.alreadyThere, .staysPrivate, .moves])
        XCTAssertEqual(statuses[0].label, "Already in City Hall")
        XCTAssertEqual(statuses[0].detail, "Also leaves Weekend and Later")
        XCTAssertEqual(statuses[1].detail, "Newsletters arrive at one person's own address.")
        XCTAssertNil(TeamMovePreview(json: ["code": -1, "message": "Managed by your team"]))
    }
}
