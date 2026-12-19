import XCTest

@testable import NewsBlur

/// TeamReadStatusTests.swift checks the rules a teammate meets while reading (TeamReadStatus.swift, TeamFeedList.swift):
/// who a story row and the open story name, what the banner promises, when a bulk mark asks first and what follows it,
/// how a teammate's live read and bulk mark are taken in, and where the team's folders sit in the feed list. Each rule
/// is the web's (media/js/newsblur/common/team_read_status.js, team_feed_list.js), whose node tests say them in words.
final class Test_TeamReadStatus: XCTestCase {
    private let maya = TeamMember(userId: 23, username: "maya")
    private let devon = TeamMember(userId: 24, username: "devon")
    private let priya = TeamMember(userId: 25, username: "priya")
    private let jordan = TeamMember(userId: 26, username: "jordan")
    private let noor = TeamMember(userId: 27, username: "noor")
    private var members: [TeamMember] { [maya, devon, priya, jordan, noor] }

    private func folder(_ path: [String], mode: String = "shared", audience: [Int]? = nil, assignees: [Int] = [],
                        root: Bool = false) -> TeamFolderEntry {
        TeamFolderEntry(id: path.count, path: path, readMode: mode, audience: audience, assignees: assignees,
                        canEdit: true, isRoot: root, teamId: root ? 1 : nil, teamName: root ? "Harbor Dispatch" : nil,
                        members: root ? members : [])
    }

    // MARK: - Who read a story

    func test_aStoryRowNamesItsFirstReaderAndCountsTheRest_aReceiptsRowCountsOnlyWhoGetsTheSite_aPersonalRowSaysNothing() {
        // TeamReadStatusTests.swift: the server lists readers in any order; the first reader by time is the one named.
        let reads: [[Any]] = [[25, 2000], [24, 1000], [27, 3000]]
        let shared = TeamReadStatus.pill(reads, members: members, viewerId: 23, mode: "shared", receivers: nil)
        XCTAssertEqual(shared?.readers.map(\.userId), [24, 25, 27])
        XCTAssertEqual(shared?.readers.first?.name, "devon")
        XCTAssertEqual(shared?.text, "Read by devon and 2 others")
        XCTAssertFalse(shared?.isReceipts ?? true)
        // TeamReadStatusTests.swift: the count picks the plural form (Localizable.stringsdict), so one more reader
        // reads as "1 other".
        XCTAssertEqual(TeamReadStatus.pill([[24, 1], [25, 2]], members: members, viewerId: 23, mode: "shared", receivers: nil)?.text,
                       "Read by devon and 1 other")

        // TeamReadStatusTests.swift: the viewer reads as "you", and a reader the team no longer lists by the name the
        // story list gave, or as a former teammate.
        let mine = TeamReadStatus.pill([[23, 10]], members: members, viewerId: 23, mode: "shared", receivers: nil)
        XCTAssertEqual(mine?.text, "Read by you")
        let left = TeamReadStatus.readers([[90, 1], [91, 2]], members: members, viewerId: 23, formerNames: ["90": "sam"])
        XCTAssertEqual(left.map(\.name), ["sam", "a former teammate"])
        XCTAssertEqual(left.map(\.isFormer), [true, true])

        // TeamReadStatusTests.swift: "2 of 5 read" counts the readers among those who get the site, the viewer like
        // anyone; someone who read it and no longer gets it is neither counted nor named.
        let receipts = TeamReadStatus.pill([[23, 1], [25, 2], [99, 3]], members: members, viewerId: 23,
                                           mode: "receipts", receivers: [23, 24, 25, 26, 27])
        XCTAssertEqual(receipts?.readers.map(\.userId), [23, 25])
        XCTAssertEqual(receipts?.text, "2 of 5 read")
        XCTAssertTrue(receipts?.isReceipts ?? false)
        XCTAssertNil(TeamReadStatus.pill([[99, 3]], members: members, viewerId: 23, mode: "receipts", receivers: [23, 24]))

        XCTAssertNil(TeamReadStatus.pill(reads, members: members, viewerId: 23, mode: "personal", receivers: nil))
        XCTAssertNil(TeamReadStatus.pill([], members: members, viewerId: 23, mode: "shared", receivers: nil))
        XCTAssertNil(TeamReadStatus.pill(nil, members: members, viewerId: 23, mode: "shared", receivers: nil),
                     "A story without team_reads is no team story, as every story of an account on no team")
    }

    func test_theOpenStoryLineListsEveryReaderFirstReaderFirstWithHowLongAgo() {
        let line = TeamReadStatus.readByLine([[25, 10_000 - 3 * 3600], [24, 10_000 - 30]], members: members, viewerId: 23,
                                             now: 10_000, mode: "shared", receivers: nil)
        XCTAssertEqual(line.map(\.reader.name), ["priya", "devon"])
        XCTAssertEqual(line.last?.when, "just now")
        XCTAssertEqual(line.first?.when, "3 hours ago")
        XCTAssertEqual(TeamReadStatus.relativeTime(3600), "1 hour ago")
        XCTAssertTrue(TeamReadStatus.readByLine([[25, 1]], members: members, viewerId: 23, now: 10, mode: "personal",
                                                receivers: nil).isEmpty)
    }

    func test_aTeammatesReadMessageNamesThemOnceAndEveryReaderKeepsTheirFirstRead() {
        // TeamReadStatusTests.swift: a story hash holds a colon, so the hashes are everything after the time.
        let heard = TeamReadStatus.readerMessage("team:read:24:1796077155:459:e8cf0d,12:b057dd")
        XCTAssertEqual(heard, TeamReaderMessage(isRead: true, userId: 24, time: 1796077155, storyHashes: ["459:e8cf0d", "12:b057dd"]))
        XCTAssertEqual(TeamReadStatus.readerMessage("team:unread:24:5:459:e8cf0d")?.isRead, false)
        XCTAssertNil(TeamReadStatus.readerMessage("story:read:459:e8cf0d"))
        XCTAssertNil(TeamReadStatus.readerMessage("team:read:devon:5:459:e8cf0d"))

        XCTAssertEqual(TeamReadStatus.withReader([[25, 100]], userId: 24, time: 200), [[25, 100], [24, 200]])
        XCTAssertNil(TeamReadStatus.withReader([[24, 100]], userId: 24, time: 200),
                     "The viewer's own read, listed when they read it, isn't listed again when its message arrives")
        XCTAssertNil(TeamReadStatus.withReader(nil, userId: 24, time: 200))
    }

    // MARK: - The banner

    func test_theBannerSaysWhoseFolderItIsCountsItsAudienceAndNamesWhoIsAssigned() {
        let cityHall = folder(["Harbor Dispatch", "City Hall"], assignees: [23, 24])
        let banner = TeamReadStatus.banner(isSite: false, entry: cityHall, mode: "shared", people: nil,
                                           teamName: "Harbor Dispatch", members: members, viewerId: 23, canEdit: true)
        XCTAssertEqual(banner?.title, "Team folder of Harbor Dispatch.")
        XCTAssertTrue(banner?.sentences.first?.contains("5") == true, banner?.sentences.first ?? "nil")
        XCTAssertEqual(banner?.assigned, "Assigned to you and devon.")

        // TeamReadStatusTests.swift: a folder shared with chosen teammates counts them, not the whole team.
        let competitors = folder(["Harbor Dispatch", "Competitors"], audience: [23, 24, 26])
        let chosen = TeamReadStatus.banner(isSite: false, entry: competitors, mode: "shared", people: nil,
                                           teamName: "Harbor Dispatch", members: members, viewerId: 25, canEdit: false)
        XCTAssertTrue(chosen?.sentences.first?.contains("all 3 of you") == true, chosen?.sentences.first ?? "nil")
        XCTAssertNil(chosen?.assigned)

        let site = TeamReadStatus.banner(isSite: true, entry: cityHall, mode: "shared", people: 2,
                                         teamName: "Harbor Dispatch", members: members, viewerId: 23, canEdit: true)
        XCTAssertEqual(site?.title, "Team site of Harbor Dispatch, in City Hall.")
        XCTAssertEqual(site?.sentences.first, "Reads, training and saved stories here are the team's, so a story either of you reads is read for both of you.")
        let rootSite = TeamReadStatus.banner(isSite: true, entry: folder(["Harbor Dispatch"], root: true), mode: "personal",
                                             people: 5, teamName: "Harbor Dispatch", members: members, viewerId: 23, canEdit: true)
        XCTAssertEqual(rootSite?.title, "Team site of Harbor Dispatch.")
        XCTAssertNil(TeamReadStatus.banner(isSite: true, entry: cityHall, mode: "unknown", people: 2,
                                           teamName: "Harbor Dispatch", members: members, viewerId: 23, canEdit: true),
                     "A mode a newer server adds draws no banner rather than a wrong sentence")
    }

    func test_aRiversBannerNeverPromisesMorePrivacyThanItsLeastPrivateSite() {
        let root = folder(["Harbor Dispatch"], root: true)
        let schools = folder(["Harbor Dispatch", "Schools"], mode: "personal")
        let folders = [root, schools, folder(["Harbor Dispatch", "City Hall"])]
        let everyone = [23, 24, 25, 26, 27]

        // TeamReadStatusTests.swift: a personal folder holding a site the viewer also gets in a shared folder reads
        // that site with the team, so the folder can't say nobody sees what you read.
        let mixed = TeamReadStatus.riverReading(schools, folders: folders, feedIds: ["103", "84", "84"],
                                                teamSites: ["84": "shared"], siteReaders: ["84": everyone])
        XCTAssertEqual(mixed, TeamRiverReading(mode: "mixed", shared: 1, people: nil))
        let sentence = TeamReadStatus.readSentence(mode: mixed.mode, people: 5, shared: mixed.shared) ?? ""
        XCTAssertFalse(sentence.contains("nobody sees"), sentence)

        let personal = TeamReadStatus.riverReading(schools, folders: folders, feedIds: ["103", "123"], teamSites: [:], siteReaders: [:])
        XCTAssertEqual(personal.mode, "personal")
        XCTAssertTrue(TeamReadStatus.readSentence(mode: personal.mode, people: 5, shared: 0)?.contains("nobody sees") == true)

        // TeamReadStatusTests.swift: a number of people is said only when every site is read with the same teammates.
        let same = TeamReadStatus.riverReading(schools, folders: folders, feedIds: ["1", "2"], teamSites: ["1": "shared", "2": "shared"],
                                               siteReaders: ["1": [23, 24, 25], "2": [25, 24, 23]])
        XCTAssertEqual(same, TeamRiverReading(mode: "shared", shared: 2, people: 3))
        let differ = TeamReadStatus.riverReading(schools, folders: folders, feedIds: ["1", "2"], teamSites: ["1": "shared", "2": "shared"],
                                                 siteReaders: ["1": [23, 24, 25], "2": everyone])
        XCTAssertEqual(differ.mode, "shared_by_site")

        let receiptsBesidePersonal = TeamReadStatus.riverReading(schools, folders: folders, feedIds: ["1", "2"],
                                                                 teamSites: ["1": "receipts"], siteReaders: [:])
        XCTAssertEqual(receiptsBesidePersonal.mode, "own")

        // TeamReadStatusTests.swift: a folder with no sites yet goes by its folders' modes.
        XCTAssertEqual(TeamReadStatus.riverReading(root, folders: folders, feedIds: [], teamSites: [:], siteReaders: [:]).mode, "mixed")
    }

    func test_aPersonalFoldersMarkCountsItsOwnSitesTheViewerReadsInAMoreSharedWay() {
        XCTAssertEqual(TeamReadStatus.moreSharedCount(mode: "personal", feedIds: ["84", "103", "84"], teamSites: ["84": "shared"]), 1)
        XCTAssertEqual(TeamReadStatus.moreSharedCount(mode: "receipts", feedIds: ["69"], teamSites: ["69": "receipts"]), 0,
                       "A read receipts folder's own receipts site is no exception")
        XCTAssertNil(TeamReadStatus.modeMark(mode: "shared", moreShared: 0))
        XCTAssertEqual(TeamReadStatus.modeMark(mode: "receipts", moreShared: 0)?.isReceipts, true)
        XCTAssertTrue(TeamReadStatus.modeMark(mode: "personal", moreShared: 2)?.detail.contains("except on 2") == true)
        XCTAssertFalse(TeamReadStatus.modeMark(mode: "personal", moreShared: 0)?.detail.contains("except") ?? true)
    }

    // MARK: - Marking

    func test_aBulkMarkAsksOnlyWhenItReachesAnotherTeammateCountingEachOnce() {
        let readers: [String: [Int]] = ["84": [23, 24, 25, 26, 27], "113": [23, 24, 25, 26, 27], "74": [23, 24, 26]]
        let cityHall = TeamReadStatus.markQuestion(feedIds: ["84", "113"], siteReaders: readers, viewerId: 23, title: "City Hall")
        XCTAssertEqual(cityHall?.teammates, 4)
        XCTAssertEqual(cityHall?.isMixed, false)
        XCTAssertEqual(cityHall?.text, "Mark City Hall read for you and the 4 teammates who read it? You can undo it for 7 days.")

        // TeamReadStatusTests.swift: a mark that takes the person's own sites too says the team part is the team sites'.
        let everything = TeamReadStatus.markQuestion(feedIds: ["84", "324", "74"], siteReaders: readers, viewerId: 24, title: "All Site Stories")
        XCTAssertEqual(everything?.teammates, 4)
        XCTAssertEqual(everything?.isMixed, true)
        XCTAssertTrue(everything?.text.hasPrefix("Mark All Site Stories read? Team sites in it are read for the 4 teammates") == true)
        XCTAssertTrue(TeamReadStatus.markQuestion(feedIds: ["84"], siteReaders: readers, viewerId: 23, title: nil)?
            .text.hasPrefix("Mark these stories read for you and the 4 teammates") == true)

        XCTAssertNil(TeamReadStatus.markQuestion(feedIds: ["324"], siteReaders: readers, viewerId: 23, title: "Work"))
        XCTAssertNil(TeamReadStatus.markQuestion(feedIds: ["9"], siteReaders: ["9": [23]], viewerId: 23, title: "Alone"),
                     "Nobody but the viewer reads it")
        XCTAssertNil(TeamReadStatus.markQuestion(feedIds: ["69"], siteReaders: readers, viewerId: 23, title: "Courts"),
                     "A read receipts or personal site is in no team_site_readers list, so its mark is the person's own")
        XCTAssertNil(TeamReadStatus.markQuestion(feedIds: ["84"], siteReaders: [:], viewerId: 23, title: "City Hall"),
                     "On no team nothing asks")
    }

    func test_theNoticeAfterAMarkOffersUndoOnlyWhenTheServerKeptOneAndItReachedATeammate() {
        let context = TeamMarkContext(scope: .all, title: "City Hall", reach: 4)
        let notice = TeamReadStatus.markNotice(["code": 1, "team_undo_id": 12, "teammates": 4], context: context)
        XCTAssertEqual(notice?.undoId, 12)
        XCTAssertEqual(notice?.text, "Marked City Hall read for you and 4 teammates")
        XCTAssertEqual(notice?.later, "Anyone on the team can undo it from the team's Activity tab for 7 days.")
        XCTAssertEqual(TeamReadStatus.markNotice(["code": 1, "team_undo_id": 12, "teammates": 1], context: context)?.text,
                       "Marked City Hall read for you and 1 teammate")
        XCTAssertEqual(TeamReadStatus.markNotice(["code": 1, "team_undo_id": 12, "teammates": 3],
                                                 context: TeamMarkContext(scope: .everything, title: nil, reach: 3))?.text,
                       "Marked everything read for you and 3 teammates")

        XCTAssertNil(TeamReadStatus.markNotice(["code": 1], context: context), "A mark that changed no team site")
        XCTAssertNil(TeamReadStatus.markNotice(["code": 1, "team_undo_id": 12, "teammates": 0], context: context),
                     "A mark that reached no other teammate asked nothing, so it says nothing")
        XCTAssertNil(TeamReadStatus.markNotice(["code": -1, "team_undo_id": 12, "teammates": 4], context: context))
        XCTAssertNil(TeamReadStatus.markNotice(nil, context: context))
    }

    func test_undoSaysWhatItPutBackOrTheServersOwnReasonOrOffersToTryAgain() {
        let missing = TeamReadStatus.undoResult(nil)
        XCTAssertFalse(missing.ok)
        XCTAssertTrue(missing.retry)
        let refused = TeamReadStatus.undoResult(["code": -1, "reason": "already_undone", "message": "That change was already undone."])
        XCTAssertEqual(refused, TeamUndoResult(ok: false, retry: false, text: "That change was already undone."))
        XCTAssertEqual(TeamReadStatus.undoResult(["code": 1, "restored_feed_ids": [84, 113], "unchanged_feed_ids": []]).text,
                       "Undone. Those stories are unread again for everyone.")
        XCTAssertEqual(TeamReadStatus.undoResult(["code": 1, "restored_feed_ids": [], "unchanged_feed_ids": [84]]).text,
                       "Nothing was undone: someone read those sites again since.")
        XCTAssertTrue(TeamReadStatus.undoResult(["code": 1, "restored_feed_ids": [113], "unchanged_feed_ids": [84, 12]])
            .text.hasPrefix("Undone, except on 2 "))
    }

    // MARK: - Following a teammate's bulk mark

    func test_anOpenListFollowsAWholeSiteChangeButNotASingleReadASiteOfOnesOwnOrAStoryChangedHereJustNow() {
        var messages = TeamSiteMessages()
        let start = Date(timeIntervalSince1970: 1_000)
        // TeamReadStatusTests.swift: a single read sends story:read and then its site's feed:.
        messages.heardStory(feedId: "84", unread: false, now: start)
        XCTAssertTrue(messages.feedIsSingleRead(feedId: "84", now: start.addingTimeInterval(0.5)))
        // TeamReadStatusTests.swift: a bulk mark sends feed: alone, and each story message pairs with one feed: only.
        XCTAssertFalse(messages.feedIsSingleRead(feedId: "84", now: start.addingTimeInterval(1)))
        XCTAssertFalse(messages.feedIsSingleRead(feedId: "113", now: start))
        messages.heardStory(feedId: "12", unread: false, now: start)
        XCTAssertFalse(messages.feedIsSingleRead(feedId: "12", now: start.addingTimeInterval(TeamReadStatus.storyMessageWindow + 1)))
        // TeamReadStatusTests.swift: an unread sends feed: first, and its story:unread right after belongs to it.
        XCTAssertFalse(messages.feedIsSingleRead(feedId: "459", now: start))
        messages.heardStory(feedId: "459", unread: true, now: start.addingTimeInterval(0.2))
        XCTAssertFalse(messages.feedIsSingleRead(feedId: "459", now: start.addingTimeInterval(0.4)),
                       "A later bulk feed: is followed, since the unread's story message already paired with its feed:")

        XCTAssertEqual(TeamReadStatus.bulkChangeSites(["84", "324", "999", "84"], openFeedIds: ["84", "324"], teamSites: ["84": "shared"]), ["84"])
        XCTAssertEqual(TeamReadStatus.bulkChangeSites(nil, openFeedIds: ["84", "113", "324"], teamSites: ["84": "shared", "113": "receipts"]),
                       ["84", "113"])
        XCTAssertTrue(TeamReadStatus.bulkChangeSites(nil, openFeedIds: ["324"], teamSites: [:]).isEmpty,
                      "On no team no site is followed and nothing new is asked")

        let answer = TeamReadStatus.unreadAnswer([["84:aaa", 300], ["84:bbb", 200]], oldestFirst: false)
        let now = Date(timeIntervalSince1970: 5_000)
        XCTAssertEqual(TeamReadStatus.followedReadStatus(storyHash: "84:aaa", timestamp: 300, isRead: true, changedLocallyAt: nil,
                                                         answer: answer, now: now), false)
        XCTAssertEqual(TeamReadStatus.followedReadStatus(storyHash: "84:ccc", timestamp: 250, isRead: false, changedLocallyAt: nil,
                                                         answer: answer, now: now), true)
        XCTAssertNil(TeamReadStatus.followedReadStatus(storyHash: "84:ccc", timestamp: 250, isRead: false,
                                                       changedLocallyAt: now.addingTimeInterval(-2), answer: answer, now: now),
                     "A story read or unread here a moment ago keeps what this device did")
        let full = TeamReadStatus.unreadAnswer((0..<TeamReadStatus.unreadHashesPerSite).map { ["84:\($0)", 1_000 - $0] as [Any] }, oldestFirst: false)
        XCTAssertNil(TeamReadStatus.followedReadStatus(storyHash: "84:old", timestamp: 10, isRead: false, changedLocallyAt: nil,
                                                       answer: full, now: now),
                     "A full answer says nothing of stories beyond its last one")
    }

    // MARK: - The feed list

    private func feedList(withTeam: Bool, siteModes: Bool = true) -> [AnyHashable: Any] {
        var results: [AnyHashable: Any] = ["user_id": 25, "feeds": [:]]
        guard withTeam else { return results }
        results["team_folders"] = [
            "Harbor Dispatch": ["id": 1, "path": ["Harbor Dispatch"], "read_mode": "shared", "audience": "everyone", "assignees": [],
                                "can_edit": false, "root": true, "team_id": 1, "team_name": "Harbor Dispatch", "role": "member",
                                "members": [["user_id": 23, "username": "maya"], ["user_id": 25, "username": "priya"]]],
            "Harbor Dispatch - City Hall": ["id": 2, "path": ["Harbor Dispatch", "City Hall"], "read_mode": "shared",
                                            "audience": "everyone", "assignees": [23], "can_edit": false],
            "Harbor Dispatch - Schools": ["id": 7, "path": ["Harbor Dispatch", "Schools"], "read_mode": "personal",
                                          "audience": [23, 25], "assignees": [], "can_edit": false],
        ]
        results["team_sites"] = ["84": "shared"]
        results["team_site_readers"] = ["84": [23, 25]]
        results["team_site_receivers"] = [:]
        if siteModes { results["team_site_modes"] = ["84": "shared", "103": "personal"] }
        return results
    }

    func test_theTeamsFoldersSitRightAfterAllSiteStoriesInTheirOwnOrderAndAnAccountOnNoTeamKeepsItsOrder() {
        let team = TeamFeedList()
        let names = ["dashboard", "discover_sites", "daily_briefing", "infrequent", "everything",
                     "Alpha", "Harbor Dispatch", "Harbor Dispatch Notes", "Harbor Dispatch ▸ City Hall", "Harbor Dispatch ▸ Schools", "Work",
                     "read_stories"]
        team.update(fromFeedList: feedList(withTeam: true))
        XCTAssertEqual(team.orderedFolderNames(names),
                       ["dashboard", "discover_sites", "daily_briefing", "infrequent", "everything",
                        "Harbor Dispatch", "Harbor Dispatch ▸ City Hall", "Harbor Dispatch ▸ Schools",
                        "Alpha", "Harbor Dispatch Notes", "Work", "read_stories"])
        XCTAssertTrue(team.isTeamRootFolder("Harbor Dispatch"))
        XCTAssertFalse(team.isTeamFolder("Harbor Dispatch Notes"), "A folder of one's own named like the team stays theirs")

        // TeamReadStatusTests.swift: an answer without the team keys, from an account on no team or an older server,
        // leaves nothing of a team behind.
        team.update(fromFeedList: feedList(withTeam: false))
        XCTAssertFalse(team.isOnTeam)
        XCTAssertEqual(team.orderedFolderNames(names), names)
        XCTAssertFalse(team.isTeamSite("84"))
        XCTAssertNil(team.mutedText(forFeed: ["team_muted_by": ["username": "devon"]]))
    }

    func test_aSitesModeComesFromTeamSiteModesAndAFeedListWithoutItKeepsTodaysAnswers() {
        let team = TeamFeedList()
        team.update(fromFeedList: feedList(withTeam: true))
        XCTAssertEqual(team.siteMode("103"), "personal", "A site in a personal folder only is still the team's")
        XCTAssertTrue(team.isTeamSite("103"))
        XCTAssertNil(team.readMode("103"), "It is read on one's own, so it asks nothing and names nobody")
        XCTAssertTrue(team.privateCopyDescription(feedId: "103", folderTitles: ["Schools"])?.contains("what you read stays your own") == true)
        XCTAssertTrue(team.privateCopyDescription(feedId: "84", folderTitles: ["City Hall"])?.hasPrefix("Also in the team folder City Hall. Reading") == true)

        team.update(fromFeedList: feedList(withTeam: true, siteModes: false))
        XCTAssertNil(team.siteMode("103"))
        XCTAssertEqual(team.siteMode("84"), "shared")
        XCTAssertEqual(team.mutedText(forFeed: ["team_muted_by": ["user_id": 24, "username": "devon"]]), "Muted for the team by devon")
        XCTAssertEqual(team.assignedText(forNativeFolder: "Harbor Dispatch ▸ City Hall"), "Assigned to maya.")
    }

    // MARK: - Marks of visible stories, and following a teammate's whole-site change

    @MainActor func test_markingTheVisibleStoriesAsksFirstWhenItReachesTeammates_withoutPromisingAnUndo() throws {
        defer { TeamFeedList.shared.update(fromFeedList: nil) }
        TeamFeedList.shared.update(fromFeedList: [
            "user_id": 23,
            "team_folders": ["Harbor Dispatch": ["id": 1, "path": ["Harbor Dispatch"], "root": true, "team_id": 1, "can_edit": true]],
            "team_sites": ["84": "shared"], "team_site_readers": ["84": [23, 24, 25]],
        ])
        // TeamReadStatusTests.swift: the open list's unread stories name the sites the mark reaches, each once.
        let visible = TeamMarkRead.visibleUnreadFeedIds([
            ["story_hash": "84:a", "story_feed_id": 84, "read_status": 0],
            ["story_hash": "84:b", "story_feed_id": 84, "read_status": 0],
            ["story_hash": "12:c", "story_feed_id": 12, "read_status": 0],
            ["story_hash": "9:d", "story_feed_id": 9, "read_status": 1],
        ])
        XCTAssertEqual(visible, ["84", "12"])
        let question = try XCTUnwrap(TeamMarkRead.storiesQuestion(feedIds: visible))
        XCTAssertEqual(question.text, "Mark these stories read? Team sites among them are read for the 2 teammates who read them too.")
        XCTAssertEqual(TeamMarkRead.storiesQuestion(feedIds: ["84"])?.text,
                       "Mark these stories read for you and the 2 teammates who read them?")
        XCTAssertFalse(question.text.contains("undo"), "Stories marked one by one keep no undo record")
        XCTAssertNil(TeamMarkRead.storiesQuestion(feedIds: ["12"]), "Stories of one's own sites ask nothing")
    }

    func test_aSiteTheUnreadAnswerLeavesOutIsAskedAgain_neverTakenAsHavingNothingUnread() {
        let answer = TeamBulkFollow.split(sites: ["84", "12", "9"], byFeed: ["84": [["84:a", 100]], "9": []])
        XCTAssertEqual(answer.answered.keys.sorted(), ["84", "9"])
        XCTAssertEqual(answer.answered["9"]?.count, 0, "A site listed with no stories has nothing unread")
        XCTAssertEqual(answer.missing, ["12"])
    }

    func test_anOlderUnreadAnswerNeverOverwritesANewerChange() {
        var follow = TeamBulkFollow()
        let mark = follow.begin(["84", "12"])
        let undo = follow.begin(["84"])
        XCTAssertEqual(follow.current(["84", "12"], token: mark), ["12"], "The mark's answer still speaks for 12, not for 84")
        XCTAssertEqual(follow.current(["84"], token: undo), ["84"])

        // TeamReadStatusTests.swift: a story's own message after the request went out keeps the state it set.
        let sent = Date(timeIntervalSince1970: 1000)
        follow.heardStory("84:a", at: sent.addingTimeInterval(-1))
        follow.heardStory("84:b", at: sent.addingTimeInterval(1))
        XCTAssertFalse(follow.storyChanged("84:a", since: sent))
        XCTAssertTrue(follow.storyChanged("84:b", since: sent))
    }

    func test_aWholeSiteChangeRedrawsTheListOnce() {
        var applied: [String] = []
        var redraws = 0
        TeamBulkFollow.applyBatch([("84:a", true), ("84:b", true), ("84:c", false)], apply: { hash, _ in
            applied.append(hash)
            return hash != "84:c"
        }, redraw: { redraws += 1 })
        XCTAssertEqual(applied, ["84:a", "84:b", "84:c"])
        XCTAssertEqual(redraws, 1)
        TeamBulkFollow.applyBatch([("84:c", false)], apply: { _, _ in false }, redraw: { redraws += 1 })
        XCTAssertEqual(redraws, 1, "Nothing changed on screen, nothing redrawn")
    }

    @MainActor func test_theUndoNoticeActsOnlyForTheAccountThatMadeTheMark() throws {
        let notice = TeamMarkNotice(undoId: 41, text: "Marked City Hall read for you and 4 teammates", later: "")
        let target = TeamUndoTarget(account: "maya", host: "https://localhost:8586", teamId: 1)
        XCTAssertEqual(TeamMarkRead.undoRequest(notice, target: target, account: "maya", host: "https://localhost:8586"),
                       TeamMenuRequest(path: "/team/undo_mark_read", parameters: ["team_id": "1", "undo_id": "41"]))
        XCTAssertNil(TeamMarkRead.undoRequest(notice, target: target, account: "devon", host: "https://localhost:8586"))
        XCTAssertNil(TeamMarkRead.undoRequest(notice, target: target, account: "maya", host: "https://other.example"))
    }

    @MainActor func test_markingInfrequentSiteStoriesCountsOnlyTheInfrequentSites() {
        let feeds: [AnyHashable: Any] = ["84": ["average_stories_per_month": 12], "12": ["average_stories_per_month": 90],
                                         "9": ["average_stories_per_month": 30]]
        let infrequent = RealtimeUpdates.infrequentFeedIds(["84", "12", "9"], feeds: feeds, threshold: 30)
        XCTAssertEqual(infrequent, ["84", "9"])
        XCTAssertEqual(TeamMarkRead.markedFeedIds(["infrequent"], allFeedIds: ["84", "12", "9"], infrequentFeedIds: infrequent),
                       ["84", "9"])
        XCTAssertEqual(TeamMarkRead.markedFeedIds(["everything"], allFeedIds: ["84", "12", "9"], infrequentFeedIds: infrequent),
                       ["84", "12", "9"])
        XCTAssertEqual(TeamMarkRead.markedFeedIds(["12"], allFeedIds: ["84", "12", "9"], infrequentFeedIds: infrequent), ["12"])
    }

    // MARK: - F4 Folder Header (Quiet Status Bar + Conditional Alert Line)

    @MainActor func test_f4BannerHidesConditionalAlertStripWhenClear_andTogglesExplainerPanelAndHeight() throws {
        let cityHall = folder(["Harbor Dispatch", "City Hall"], mode: "receipts", assignees: [23, 24])
        var banner = try XCTUnwrap(TeamReadStatus.banner(
            isSite: false, entry: cityHall, mode: "receipts", people: nil,
            teamName: "Harbor Dispatch", members: members, viewerId: 23, canEdit: true
        ))
        XCTAssertEqual(banner.teamName, "Harbor Dispatch")
        XCTAssertEqual(banner.compactModeLabel, "Read receipts")
        XCTAssertEqual(TeamReadStatus.compactReadModeLabel("shared"), "Shared")
        XCTAssertEqual(TeamReadStatus.compactReadModeLabel("personal"), "Personal")
        XCTAssertEqual(TeamReadStatus.compactReadModeLabel("mixed"), "Mixed")

        // When all clear, the conditional alert strip is suppressed completely.
        XCTAssertFalse(banner.hasConditionalAlerts)
        XCTAssertFalse(banner.hasUrgentAlert)

        let clearView = TeamBannerView(banner: banner)
        clearView.resize(toWidth: 375)
        XCTAssertFalse(clearView.isAlertStripVisible)
        XCTAssertFalse(clearView.isInfoExpanded)
        XCTAssertTrue(clearView.isInfoPanelHidden)
        let collapsedHeight = clearView.frame.height
        XCTAssertGreaterThan(collapsedHeight, 0)

        // Tapping "?" expands the inline explainer with full title + sentences and grows height, then collapses back.
        clearView.toggleInfo()
        XCTAssertTrue(clearView.isInfoExpanded)
        XCTAssertFalse(clearView.isInfoPanelHidden)
        XCTAssertGreaterThan(clearView.frame.height, collapsedHeight)

        clearView.toggleInfo()
        XCTAssertFalse(clearView.isInfoExpanded)
        XCTAssertTrue(clearView.isInfoPanelHidden)
        XCTAssertEqual(clearView.frame.height, collapsedHeight, accuracy: 1.0)

        // Calm alert (presence or ranked-for-team) reveals the flat alert strip without urgent warm tint.
        banner.presenceText = "devon is reading this folder now."
        XCTAssertTrue(banner.hasConditionalAlerts)
        XCTAssertFalse(banner.hasUrgentAlert)

        banner.presenceText = nil
        banner.isRankedForTeam = true
        XCTAssertTrue(banner.hasConditionalAlerts)
        XCTAssertFalse(banner.hasUrgentAlert)

        // Urgent alerts (unacked must-read or schedule gap) enable urgent warm tint and build the alert strip.
        banner.isRankedForTeam = false
        banner.mustReadCount = 1
        XCTAssertTrue(banner.hasConditionalAlerts)
        XCTAssertTrue(banner.hasUrgentAlert)
        let alertView = TeamBannerView(banner: banner)
        alertView.resize(toWidth: 375)
        XCTAssertTrue(alertView.isAlertStripVisible)
        XCTAssertGreaterThan(alertView.frame.height, collapsedHeight)

        // Compact notifications badge formats "2/2" when checkup reach is available, "On" without reach, nil when off.
        let sendingWithReach = TeamNotifyBannerLine(
            ruleId: 9, sends: true, sentences: ["Team notifications: every new story."],
            reach: "Reaching 2 of 2 teammates.", failing: false, reachingCount: 2, totalCount: 2
        )
        XCTAssertEqual(sendingWithReach.compactBadgeText, "2/2")
        let sendingNoCheckup = TeamNotifyBannerLine(
            ruleId: 9, sends: true, sentences: ["Team notifications: every new story."],
            reach: nil, failing: false
        )
        XCTAssertEqual(sendingNoCheckup.compactBadgeText, "On")
        let offRule = TeamNotifyBannerLine(
            ruleId: nil, sends: false, sentences: ["No team notifications."],
            reach: nil, failing: false
        )
        XCTAssertNil(offRule.compactBadgeText)
    }
}
