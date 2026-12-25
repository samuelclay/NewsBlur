// WidgetSourceTests.swift covers independent selections, nested folders, and safe cache boundaries.
import XCTest
@testable import WidgetTimeline

final class Test_WidgetSource: XCTestCase {
    func test_tapsRoundTripTheConfiguredSourceAndUnsubscribedStoryDetails() throws {
        func query(_ link: WidgetLink, source: String) throws -> [String: String] {
            let url = link.url(source: source)
            XCTAssertEqual(url.scheme, "newsblurwidget")
            let items = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false)).queryItems ?? []
            return Dictionary(uniqueKeysWithValues: items.compactMap { item in
                item.value.map { (item.name, $0) }
            })
        }

        let title = "Arts & Culture"
        let address = "https://example.com/feed?a=1&b=2"
        let story = WidgetLink.story(feedID: "42", hash: "42:abc", site: ["feed_title": title, "feed_address": address])
        let sources = ["all", "folder:Science & Art - 宇宙#1", "feed:42"] + WidgetStorySource.allCases.map(\.rawValue)
        for source in sources {
            XCTAssertEqual(try query(.background, source: source), ["source": source])
            XCTAssertEqual(try query(story, source: source), [
                "source": source, "feedId": "42", "storyHash": "42:abc",
                "siteTitle": title, "siteAddress": address
            ])
        }
        XCTAssertEqual(try query(.status("noStories"), source: "infrequent"),
                       ["source": "infrequent", "error": "noStories"])
    }

    func test_largePickerListsStayLightweightAndMatchingSitesKeepTheirIcons() {
        let icon = Data(repeating: 123, count: 8_192)
        let encoded = icon.base64EncodedString()
        let feeds = Dictionary(uniqueKeysWithValues: (1...200).map {
            (String($0), ["feed_title": "Site \($0)", "favicon": encoded])
        })
        let catalog = WidgetSourceCatalog(dictionary: ["feeds": feeds])
        let sites = catalog.pickerSites(matching: "")
        XCTAssertEqual(sites.count, feeds.count)
        XCTAssertLessThanOrEqual(sites.reduce(0) { $0 + ($1.favicon?.count ?? 0) }, 128 * 1024)
        let matches = catalog.pickerSites(matching: "site 200")
        XCTAssertEqual(matches.map(\.id), ["200"])
        XCTAssertEqual(matches.first?.favicon, icon)
    }

    func test_faviconsSurviveAppCatalogReplacementAndStayWithinTheirAccount() throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let host = "https://newsblur.com"
        defaults.set("alice", forKey: "share:username")
        defaults.set(host, forKey: "share:host")
        let icon = Data(base64Encoded: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=")!
        WidgetSourceCatalog.store(dictionary: ["feeds": ["1": ["feed_title": "First"]]], username: "alice", host: host, defaults: defaults)
        WidgetSourceCatalog.storeFavicons(["1": icon.base64EncodedString(), "9": icon.base64EncodedString(), "authenticated": true, "user_id": 1, "result": "ok"], username: "alice", host: host, defaults: defaults)
        XCTAssertEqual(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "1"), icon)
        XCTAssertNil(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "9"))

        // WidgetSourceTests.swift reproduces the main app's iconless catalog replacement.
        let replacement = try JSONSerialization.data(withJSONObject: ["username": "alice", "host": host, "feeds": ["1": ["feed_title": "Renamed"]]])
        defaults.set(replacement, forKey: WidgetSourceCatalog.key)
        XCTAssertEqual(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "1"), icon)
        defaults.set("bob", forKey: "share:username")
        WidgetSourceCatalog.store(dictionary: ["feeds": ["1": ["feed_title": "Bob's site"]]], username: "bob", host: host, defaults: defaults)
        XCTAssertNil(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "1"))
        WidgetSourceCatalog.storeFavicons(["1": icon.base64EncodedString()], username: "alice", host: host, defaults: defaults)
        XCTAssertNil(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "1"), "Late responses from a previous account must be ignored")
        defaults.set("https://other.example", forKey: "share:host")
        XCTAssertNil(WidgetSourceCatalog.load(defaults: defaults).favicon(for: "1"))
    }

    func test_invalidFaviconFallsBackWithoutDiscardingTheCatalog() throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("alice", forKey: "share:username")
        defaults.set("https://newsblur.com", forKey: "share:host")
        WidgetSourceCatalog.store(dictionary: ["feeds": ["1": ["feed_title": "First"]]], username: "alice", host: "https://newsblur.com", defaults: defaults)
        WidgetSourceCatalog.storeFavicons(["1": "bad image!"], username: "alice", host: "https://newsblur.com", defaults: defaults)
        let loaded = WidgetSourceCatalog.load(defaults: defaults)
        XCTAssertEqual(loaded.feedIDs(for: "all"), ["1"])
        XCTAssertNil(loaded.favicon(for: "1"))
    }

    func test_pickerReturnsCachedCatalogWithoutWaitingForNetwork() async throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("alice", forKey: "share:username")
        defaults.set("https://newsblur.com", forKey: "share:host")
        for feeds: [String: [String: String]] in [["1": ["feed_title": "Cached Site"]], [:]] {
            let data = try JSONSerialization.data(withJSONObject: ["username": "alice", "host": "https://newsblur.com", "feeds": feeds])
            defaults.set(data, forKey: WidgetSourceCatalog.key)
            var refreshes = 0
            let loaded = await WidgetSourceCatalog.loadForPicker(defaults: defaults) { refreshes += 1 }
            XCTAssertEqual(refreshes, 0, "WidgetSourceTests.swift requires both populated and empty cached accounts to open immediately.")
            XCTAssertEqual(loaded.feeds.count, feeds.count)
        }
    }

    func test_pickerLoadsNetworkOnlyWhenAccountCatalogIsMissing() async throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("alice", forKey: "share:username")
        defaults.set("https://newsblur.com", forKey: "share:host")
        var refreshes = 0
        let loaded = await WidgetSourceCatalog.loadForPicker(defaults: defaults) {
            refreshes += 1
            let data = try! JSONSerialization.data(withJSONObject: ["username": "alice", "host": "https://newsblur.com", "feeds": ["2": ["feed_title": "Fetched Site"]]])
            defaults.set(data, forKey: WidgetSourceCatalog.key)
        }
        XCTAssertEqual(refreshes, 1)
        XCTAssertEqual(loaded.feedIDs(for: "all"), ["2"])
    }

    let catalog = WidgetSourceCatalog(dictionary: [
        "feeds": ["1": ["feed_title": "First"], "2": ["feed_title": "Second"], "3": ["feed_title": "Third"]],
        "flat_folders": [" ": [3], "Science": [1], "Science - Space": [2, 1], "Science Fiction": [3], "Empty": []]
    ])

    func test_separateWidgetsResolveOnlyTheirSelectedSources() {
        XCTAssertEqual(catalog.feedIDs(for: "folder:Science"), ["1", "2"])
        XCTAssertEqual(catalog.feedIDs(for: "feed:3"), ["3"])
        XCTAssertEqual(catalog.feedIDs(for: "folder:Science - Space"), ["1", "2"])
        XCTAssertEqual(catalog.feedIDs(for: "all"), ["1", "2", "3"])
        XCTAssertNil(catalog.folders[" "])
    }

    func test_builtinSourcesAndIdenticallyNamedFoldersRequestDifferentStories() throws {
        let catalog = WidgetSourceCatalog(dictionary: [
            "feeds": ["1": ["feed_title": "One"], "2": ["feed_title": "Two"]],
            "flat_folders": ["Good Reads": [2]],
        ])
        func request(_ source: String) throws -> URLComponents {
            let path = WidgetStorySource.requestPath(source: source, feedIDs: catalog.feedIDs(for: source),
                                                    page: 2, limit: 6, storiesPerMonth: 15)
            return try XCTUnwrap(URLComponents(string: path))
        }
        let folder = try request("folder:Good Reads")
        XCTAssertEqual(folder.queryItems?.filter { $0.name == "f" }.compactMap(\.value), ["2"])
        let infrequent = try request("infrequent")
        XCTAssertEqual(infrequent.queryItems?.filter { $0.name == "f" }.compactMap(\.value), ["1", "2"])
        XCTAssertEqual(infrequent.queryItems?.first { $0.name == "infrequent" }?.value, "15")
        for type in ["well_read", "long_reads", "good_reads"] {
            let trending = try request("trending:" + type)
            XCTAssertNotEqual(trending.path, folder.path)
            XCTAssertEqual(trending.queryItems?.first { $0.name == "trending_type" }?.value, type)
            XCTAssertFalse(trending.queryItems?.contains { $0.name == "f" } ?? true)
        }
    }

    func test_emptyOrDeletedSelectionNeverFallsBackToAllStories() {
        for source in ["folder:Empty", "folder:Deleted", "feed:99", "invalid"] {
            XCTAssertEqual(catalog.feedIDs(for: source), [])
        }
    }

    func test_cachedStoriesCannotCrossAccountsServersSelectionsOrChangedMembership() {
        func key(_ host: String = "https://newsblur.com", _ user: String = "alice", _ source: String = "folder:Science", _ feeds: [String] = ["1", "2"]) -> String {
            WidgetSourceCatalog.cacheFilename(host: host, username: user, source: source, feedIDs: feeds)
        }
        let base = key()
        XCTAssertEqual(base, key("https://newsblur.com", "alice", "folder:Science", ["2", "1"]))
        XCTAssertNotEqual(base, key("https://other.example"))
        XCTAssertNotEqual(base, key("https://newsblur.com", "bob"))
        XCTAssertNotEqual(base, key("https://newsblur.com", "alice", "feed:1"))
        XCTAssertNotEqual(base, key("https://newsblur.com", "alice", "folder:Science", ["1"]))
    }

    func test_catalogFromPreviousAccountIsRejected() throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("bob", forKey: "share:username")
        defaults.set("https://newsblur.com", forKey: "share:host")
        let data = try JSONSerialization.data(withJSONObject: ["username": "alice", "host": "https://newsblur.com", "feeds": catalog.feeds])
        defaults.set(data, forKey: WidgetSourceCatalog.key)
        XCTAssertTrue(WidgetSourceCatalog.load(defaults: defaults).feeds.isEmpty)
    }

    func test_teamFoldersRoundTripSeparateFromPersonalFoldersAndResolveNestedFeeds() throws {
        let suite = "WidgetSourceTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let host = "https://newsblur.com"
        defaults.set("maya", forKey: "share:username")
        defaults.set(host, forKey: "share:host")

        let serverPayload: [String: Any] = [
            "feeds": [
                "10": ["feed_title": "City Desk"],
                "11": ["feed_title": "Zoning Board"],
                "12": ["feed_title": "School Board"],
                "20": ["feed_title": "Personal Blog"],
                "21": ["feed_title": "Harbor Lookalike"],
            ],
            "flat_folders": [
                " ": [20],
                "Tech": [20],
                "Harbor Dispatch Extra": [21],
                "Harbor Dispatch": [],
                "Harbor Dispatch - Schools": [12],
                "Harbor Dispatch - City Hall": [10],
                "Harbor Dispatch - City Hall - Planning": [11],
            ],
            "team_folders": [
                "Harbor Dispatch": [
                    "id": 1,
                    "path": ["Harbor Dispatch"],
                    "read_mode": "shared",
                    "root": true,
                    "team_name": "Harbor Dispatch",
                    "members": [["user_id": 23, "username": "maya", "photo_url": NSNull()]],
                ],
                "Harbor Dispatch - City Hall": [
                    "id": 2,
                    "path": ["Harbor Dispatch", "City Hall"],
                    "read_mode": "shared",
                ],
                "Harbor Dispatch - City Hall - Planning": [
                    "id": 3,
                    "path": ["Harbor Dispatch", "City Hall", "Planning"],
                    "read_mode": "receipts",
                ],
                "Harbor Dispatch - Schools": [
                    "id": 4,
                    "path": ["Harbor Dispatch", "Schools"],
                    "read_mode": "personal",
                ],
            ],
        ]

        WidgetSourceCatalog.store(dictionary: serverPayload, username: "maya", host: host, defaults: defaults)
        let loaded = WidgetSourceCatalog.load(defaults: defaults)

        // WidgetSourceTests.swift verifies root comes first, then nested folders in tree order, with zero overlap in personal folders.
        XCTAssertEqual(loaded.teamFolderNames, [
            "Harbor Dispatch",
            "Harbor Dispatch - City Hall",
            "Harbor Dispatch - City Hall - Planning",
            "Harbor Dispatch - Schools",
        ])
        XCTAssertEqual(loaded.personalFolderNames, [
            "Harbor Dispatch Extra",
            "Tech",
        ])
        XCTAssertTrue(Set(loaded.teamFolderNames).isDisjoint(with: loaded.personalFolderNames))

        XCTAssertTrue(loaded.isTeamFolder(source: "folder:Harbor Dispatch"))
        XCTAssertTrue(loaded.isTeamFolder(source: "folder:Harbor Dispatch - City Hall"))
        XCTAssertTrue(loaded.isTeamFolder(source: "folder:Harbor Dispatch - City Hall - Planning"))
        XCTAssertFalse(loaded.isTeamFolder(source: "folder:Tech"))
        XCTAssertFalse(loaded.isTeamFolder(source: "folder:Harbor Dispatch Extra"))
        XCTAssertFalse(loaded.isTeamFolder(source: "feed:10"))
        XCTAssertFalse(loaded.isTeamFolder(source: "all"))

        XCTAssertEqual(loaded.teamFolderTitle(for: "folder:Harbor Dispatch"), "Harbor Dispatch")
        XCTAssertEqual(loaded.teamFolderTitle(for: "folder:Harbor Dispatch - City Hall"), "City Hall")
        XCTAssertEqual(loaded.teamFolderTitle(for: "folder:Harbor Dispatch - City Hall - Planning"), "Planning")
        XCTAssertNil(loaded.teamFolderTitle(for: "folder:Tech"))

        XCTAssertEqual(loaded.teamFolderBadge(for: "folder:Harbor Dispatch"), "Team")
        XCTAssertEqual(loaded.teamFolderBadge(for: "folder:Harbor Dispatch - City Hall"), "Harbor Dispatch")
        XCTAssertEqual(loaded.teamFolderBadge(for: "folder:Harbor Dispatch - City Hall - Planning"), "Harbor Dispatch · Read receipts")
        XCTAssertEqual(loaded.teamFolderBadge(for: "folder:Harbor Dispatch - Schools"), "Harbor Dispatch · Personal")
        XCTAssertNil(loaded.teamFolderBadge(for: "folder:Tech"))

        // WidgetSourceTests.swift checks root and nested team folder feed resolution without pulling in prefix lookalikes.
        XCTAssertEqual(loaded.feedIDs(for: "folder:Harbor Dispatch"), ["10", "11", "12"])
        XCTAssertEqual(loaded.feedIDs(for: "folder:Harbor Dispatch - City Hall"), ["10", "11"])
        XCTAssertEqual(loaded.feedIDs(for: "folder:Harbor Dispatch - City Hall - Planning"), ["11"])
        XCTAssertEqual(loaded.feedIDs(for: "folder:Harbor Dispatch - Schools"), ["12"])
        XCTAssertEqual(loaded.feedIDs(for: "folder:Harbor Dispatch Extra"), ["21"])
    }

    func test_teamFoldersArrayFormatAndEmptyRootStillResolveDescendants() {
        let catalog = WidgetSourceCatalog(dictionary: [
            "feeds": ["1": ["feed_title": "Desk A"], "2": ["feed_title": "Desk B"]],
            "flat_folders": [
                "Harbor Dispatch - Breaking": [1],
                "Harbor Dispatch - Breaking - Alerts": [2],
            ],
            "team_folders": [
                ["id": 10, "flat_name": "Harbor Dispatch", "title": "Harbor Dispatch", "team_name": "Harbor Dispatch", "read_mode": "shared", "root": true],
                ["id": 11, "flat_name": "Harbor Dispatch - Breaking", "title": "Breaking", "team_name": "Harbor Dispatch", "read_mode": "receipts"],
                ["id": 12, "flat_name": "Harbor Dispatch - Breaking - Alerts", "title": "Alerts", "read_mode": "personal"],
            ],
        ])

        XCTAssertTrue(catalog.isTeamFolder(source: "folder:Harbor Dispatch"))
        XCTAssertEqual(catalog.feedIDs(for: "folder:Harbor Dispatch"), ["1", "2"])
        XCTAssertEqual(catalog.feedIDs(for: "folder:Harbor Dispatch - Breaking"), ["1", "2"])
        XCTAssertEqual(catalog.teamFolderTitle(for: "folder:Harbor Dispatch - Breaking - Alerts"), "Alerts")
        XCTAssertEqual(catalog.teamFolderBadge(for: "folder:Harbor Dispatch - Breaking - Alerts"), "Harbor Dispatch · Personal")
        XCTAssertEqual(catalog.teamFolderNames, [
            "Harbor Dispatch - Breaking",
            "Harbor Dispatch - Breaking - Alerts",
        ])
    }
}
