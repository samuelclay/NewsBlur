import UIKit
import XCTest

@testable import NewsBlur

/// TeamMacMenuBarTests.swift checks the Mac top menu bar's Team menu and macOS NSStatusBar snapshot rules
/// (TeamMacMenuBar.swift): tree ordering, deduplicated unread aggregation across nested team folders,
/// empty/no-team handling, status bar preference persistence, AppKit payload serialization, menu actions,
/// and status bar folder navigation notifications.
@MainActor final class Test_TeamMacMenuBar: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        TeamMacMenuBar.openFolderHandler = nil
    }

    override func tearDown() {
        TeamMacMenuBar.openFolderHandler = nil
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    private func makeEntry(
        id: Int?,
        path: [String],
        readMode: String = "shared",
        root: Bool = false,
        teamName: String? = nil
    ) -> TeamFolderEntry {
        TeamFolderEntry(
            id: id,
            path: path,
            readMode: readMode,
            canEdit: true,
            isRoot: root,
            teamId: root ? 1 : nil,
            teamName: teamName ?? (root ? path.first : nil)
        )
    }

    func test_snapshotOrdersRootFirstThenTreeOrderAndAggregatesUnreadWithoutDoubleCounting() {
        let entries = [
            makeEntry(id: 5, path: ["Harbor Dispatch", "Schools"], readMode: "personal"),
            makeEntry(id: 3, path: ["Harbor Dispatch", "City Hall", "Planning"], readMode: "receipts"),
            makeEntry(id: 4, path: ["Harbor Dispatch", "City Hall", "Budget"], readMode: "shared"),
            makeEntry(id: 2, path: ["Harbor Dispatch", "City Hall"], readMode: "shared"),
            makeEntry(id: 1, path: ["Harbor Dispatch"], readMode: "shared", root: true, teamName: "Harbor Dispatch"),
        ]

        // TeamMacMenuBarTests.swift mixes native (" ▸ ") and flat (" - ") keys and shares feed "10" across two folders
        // to prove neither parent-child nesting nor cross-folder placement double-counts totalUnread.
        let folderFeeds: [String: [String]] = [
            "Harbor Dispatch": ["10", "11", "12", "13"],
            "Harbor Dispatch ▸ City Hall": ["10", "11", "12"],
            "Harbor Dispatch ▸ City Hall ▸ Budget": ["11"],
            "Harbor Dispatch - City Hall - Planning": ["12"],
            "Harbor Dispatch ▸ Schools": ["10", "13"],
            "Personal Tech": ["99"],
        ]
        let feedUnreadCounts: [String: Int] = [
            "10": 3,
            "11": 2,
            "12": 1,
            "13": 0,
            "99": 50,
        ]

        let snapshot = TeamMacMenuSnapshot.build(
            entries: entries,
            folderFeeds: folderFeeds,
            feedUnreadCounts: feedUnreadCounts,
            showInStatusBar: true
        )

        XCTAssertEqual(snapshot.teamName, "Harbor Dispatch")
        XCTAssertEqual(snapshot.totalUnread, 6)
        XCTAssertTrue(snapshot.showInStatusBar)
        XCTAssertFalse(snapshot.isEmpty)

        XCTAssertEqual(snapshot.folders.map(\.path), [
            "Harbor Dispatch",
            "Harbor Dispatch - City Hall",
            "Harbor Dispatch - City Hall - Budget",
            "Harbor Dispatch - City Hall - Planning",
            "Harbor Dispatch - Schools",
        ])
        XCTAssertEqual(snapshot.folders.map(\.title), [
            "Harbor Dispatch",
            "City Hall",
            "Budget",
            "Planning",
            "Schools",
        ])
        XCTAssertEqual(snapshot.folders.map(\.depth), [0, 1, 2, 2, 1])
        XCTAssertEqual(snapshot.folders.map(\.unreadCount), [6, 6, 2, 1, 3])
        XCTAssertEqual(snapshot.folders.map(\.readMode), ["shared", "shared", "shared", "receipts", "personal"])
        XCTAssertEqual(snapshot.folders[1].displayTitle, "City Hall (6)")
    }

    func test_snapshotHandlesNoTeamStateAndZeroUnreadCleanly() {
        let empty = TeamMacMenuSnapshot.build(
            entries: [],
            folderFeeds: ["Personal": ["1"]],
            feedUnreadCounts: ["1": 12],
            showInStatusBar: true
        )

        XCTAssertTrue(empty.isEmpty)
        XCTAssertEqual(empty.teamName, "")
        XCTAssertEqual(empty.totalUnread, 0)
        XCTAssertTrue(empty.folders.isEmpty)

        let payload = empty.statusBarPayload()
        XCTAssertEqual(payload["enabled"] as? Bool, false)
        XCTAssertEqual(payload["teamName"] as? String, "")
        XCTAssertEqual(payload["totalUnread"] as? Int, 0)
        XCTAssertEqual((payload["folders"] as? [[String: Any]])?.count, 0)

        let quietTeam = TeamMacMenuSnapshot.build(
            entries: [makeEntry(id: nil, path: ["Harbor Dispatch"], root: true)],
            folderFeeds: ["Harbor Dispatch": ["1"]],
            feedUnreadCounts: ["1": -4],
            showInStatusBar: true
        )
        XCTAssertEqual(quietTeam.totalUnread, 0)
        XCTAssertEqual(quietTeam.folders.first?.id, "Harbor Dispatch")
        XCTAssertEqual(quietTeam.folders.first?.displayTitle, "Harbor Dispatch")
    }

    func test_statusBarPreferenceDefaultsTrueAndPersistsToggle() throws {
        let suite = "TeamMacMenuBarTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }

        XCTAssertTrue(TeamMacMenuBar.showStatusBarItem(defaults: defaults))

        TeamMacMenuBar.setShowStatusBarItem(false, defaults: defaults)
        XCTAssertFalse(TeamMacMenuBar.showStatusBarItem(defaults: defaults))
        XCTAssertEqual(defaults.object(forKey: TeamMacMenuBar.preferenceKey) as? Bool, false)

        TeamMacMenuBar.setShowStatusBarItem(true, defaults: defaults)
        XCTAssertTrue(TeamMacMenuBar.showStatusBarItem(defaults: defaults))
    }

    func test_statusBarPayloadSerializesFoldersAndRespectsDisableFlag() throws {
        let entries = [
            makeEntry(id: 1, path: ["Harbor Dispatch"], root: true),
            makeEntry(id: 2, path: ["Harbor Dispatch", "City Hall"]),
        ]
        let feeds = ["Harbor Dispatch": ["1"], "Harbor Dispatch - City Hall": ["1"]]
        let counts = ["1": 4]

        let enabledSnapshot = TeamMacMenuSnapshot.build(
            entries: entries,
            folderFeeds: feeds,
            feedUnreadCounts: counts,
            showInStatusBar: true
        )
        let enabledPayload = enabledSnapshot.statusBarPayload()
        XCTAssertEqual(enabledPayload["enabled"] as? Bool, true)
        XCTAssertEqual(enabledPayload["teamName"] as? String, "Harbor Dispatch")
        XCTAssertEqual(enabledPayload["totalUnread"] as? Int, 4)
        let toolTip = try XCTUnwrap(enabledPayload["toolTip"] as? String)
        XCTAssertEqual(toolTip, "Harbor Dispatch, 4 unread")
        XCTAssertFalse(toolTip.contains("—"), "Status bar tooltip must not use an em dash")
        XCTAssertEqual(enabledPayload["openTeamSettingsTitle"] as? String, "Open Team Settings…")
        XCTAssertEqual(enabledPayload["openNewsBlurTitle"] as? String, "Open NewsBlur")

        let quietSnapshot = TeamMacMenuSnapshot.build(
            entries: entries,
            folderFeeds: feeds,
            feedUnreadCounts: [:],
            showInStatusBar: true
        )
        XCTAssertEqual(quietSnapshot.statusBarPayload()["toolTip"] as? String, "Harbor Dispatch")

        let folderPayloads = try XCTUnwrap(enabledPayload["folders"] as? [[String: Any]])
        XCTAssertEqual(folderPayloads.count, 2)
        XCTAssertEqual(folderPayloads[0]["path"] as? String, "Harbor Dispatch")
        XCTAssertEqual(folderPayloads[0]["depth"] as? Int, 0)
        XCTAssertEqual(folderPayloads[1]["path"] as? String, "Harbor Dispatch - City Hall")
        XCTAssertEqual(folderPayloads[1]["title"] as? String, "City Hall")
        XCTAssertEqual(folderPayloads[1]["depth"] as? Int, 1)
        XCTAssertEqual(folderPayloads[1]["unreadCount"] as? Int, 4)

        let disabledSnapshot = TeamMacMenuSnapshot.build(
            entries: entries,
            folderFeeds: feeds,
            feedUnreadCounts: counts,
            showInStatusBar: false
        )
        let disabledPayload = disabledSnapshot.statusBarPayload()
        XCTAssertEqual(disabledPayload["enabled"] as? Bool, false)
        XCTAssertEqual(disabledPayload["teamName"] as? String, "")
        XCTAssertEqual(disabledPayload["totalUnread"] as? Int, 0)
        XCTAssertEqual(disabledPayload["toolTip"] as? String, "")
        XCTAssertEqual((disabledPayload["folders"] as? [[String: Any]])?.count, 0)
    }

    func test_menuBarElementAndMenuElementsExposeFoldersSettingsAndStatusBarToggle() throws {
        let menu = TeamMacMenuBar.menuBarElement()
        XCTAssertEqual(menu.identifier, UIMenu.Identifier("com.newsblur.team.folders"))
        XCTAssertEqual(menu.title, "Team")

        let snapshot = TeamMacMenuSnapshot(
            teamName: "Harbor Dispatch",
            totalUnread: 4,
            folders: [
                TeamMacMenuFolderItem(id: "1", path: "Harbor Dispatch", title: "Harbor Dispatch", depth: 0, unreadCount: 4, readMode: "shared"),
                TeamMacMenuFolderItem(id: "2", path: "Harbor Dispatch - City Hall", title: "City Hall", depth: 1, unreadCount: 4, readMode: "shared"),
                TeamMacMenuFolderItem(id: "3", path: "Harbor Dispatch - Schools", title: "Schools", depth: 1, unreadCount: 0, readMode: "personal"),
            ],
            showInStatusBar: true
        )

        let macElements = TeamMacMenuBar.menuElements(for: snapshot, includeStatusBarToggle: true)
        XCTAssertEqual(macElements.count, 4)

        let folderActions = macElements.prefix(3).compactMap { $0 as? UIAction }
        XCTAssertEqual(folderActions.map(\.title), [
            "Harbor Dispatch (4)",
            "City Hall (4)",
            "Schools",
        ])

        let footerMenu = try XCTUnwrap(macElements.last as? UIMenu)
        XCTAssertTrue(footerMenu.options.contains(.displayInline))
        let footerActions = footerMenu.children.compactMap { $0 as? UIAction }
        XCTAssertEqual(footerActions.map(\.title), [
            "Team Settings…",
            "Show Team Folders in Menu Bar",
        ])
        XCTAssertEqual(footerActions[1].state, .on)

        let iosElements = TeamMacMenuBar.menuElements(for: snapshot, includeStatusBarToggle: false)
        let iosFooter = try XCTUnwrap(iosElements.last as? UIMenu)
        XCTAssertEqual(iosFooter.children.compactMap { ($0 as? UIAction)?.title }, ["Team Settings…"])

        XCTAssertTrue(TeamMacMenuBar.menuElements(for: .empty, includeStatusBarToggle: true).isEmpty)
    }

    func test_openTeamFolderNotificationRoutesClickedStatusBarPath() {
        TeamMacMenuBar.installObserversIfNeeded()
        var openedPaths: [String] = []
        TeamMacMenuBar.openFolderHandler = { path in
            openedPaths.append(path)
        }

        NotificationCenter.default.post(
            name: TeamMacMenuBar.openFolderNotification,
            object: nil,
            userInfo: ["path": "Harbor Dispatch - City Hall"]
        )

        XCTAssertEqual(openedPaths, ["Harbor Dispatch - City Hall"])
    }
}
