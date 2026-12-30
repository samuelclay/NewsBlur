//
//  TeamSourcesTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamSourcesTests.swift verifies Step 21 ("Sources", Section 15) on iOS and macOS:
/// source-kind classification (RSS, Reddit, YouTube, Podcast, Newsletter, Web Feed, Page Watcher),
/// Team Library & flat-team Site Suggestions, Team Newsletter Addresses & rotation, Page Change Watchers &
/// Shared Web Feeds, Google Alerts & Team Folder OPML import/export, Starter Folders & folder-based
/// suggested sites, Reddit/YouTube/podcast source addition & team-searchable transcripts, and all 15
/// Step 21 activity log sentences.
@MainActor final class TeamSourcesTests: XCTestCase {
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

    // MARK: - Source Classification, Labels & Symbols

    func test_sourceClassificationNormalizesRedditYouTubePodcastAndRejectsUnsafeURLs() throws {
        // Every source kind has a non-empty label and SF Symbol.
        for kind in TeamSourceKind.allCases {
            XCTAssertFalse(TeamSourceRules.sourceKindLabel(kind).isEmpty, kind.rawValue)
            XCTAssertFalse(TeamSourceRules.sourceKindSymbol(kind).isEmpty, kind.rawValue)
        }

        // detectSourceKind matches synthetic & standard addresses.
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "newsletter:team:5:abc"), .newsletter)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "webfeed:https://example.org"), .webfeed)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "pagewatch://team/5/12"), .pageWatcher)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "https://www.reddit.com/r/netsec/.rss"), .reddit)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "https://www.youtube.com/feeds/videos.xml?channel_id=UC1234567890"), .youtube)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "https://feeds.transistor.fm/harbor"), .podcast)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "https://example.org/feed.xml", feedTitle: "Harbor Podcast"), .podcast)
        XCTAssertEqual(TeamSourceRules.detectSourceKind(feedAddress: "https://example.org/rss.xml"), .rss)

        // Reddit shorthand and full URLs normalize to .rss.
        let rdShort = try XCTUnwrap(TeamSourceRules.classifySourcePreview("r/netsec"))
        XCTAssertEqual(rdShort.kind, .reddit)
        XCTAssertEqual(rdShort.normalizedUrl, "https://www.reddit.com/r/netsec/.rss")
        XCTAssertEqual(rdShort.defaultTitle, "r/netsec")

        let rdUrl = try XCTUnwrap(TeamSourceRules.classifySourcePreview("https://old.reddit.com/r/swift/top"))
        XCTAssertEqual(rdUrl.kind, .reddit)
        XCTAssertEqual(rdUrl.normalizedUrl, "https://www.reddit.com/r/swift/.rss")

        // YouTube channel, playlist, and @handle.
        let ytChannel = try XCTUnwrap(TeamSourceRules.classifySourcePreview("https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw"))
        XCTAssertEqual(ytChannel.kind, .youtube)
        XCTAssertEqual(ytChannel.normalizedUrl, "https://www.youtube.com/feeds/videos.xml?channel_id=UC_x5XG1OV2P6uZZ5FSM9Ttw")

        let ytPlaylist = try XCTUnwrap(TeamSourceRules.classifySourcePreview("https://www.youtube.com/playlist?list=PL1234567890"))
        XCTAssertEqual(ytPlaylist.kind, .youtube)
        XCTAssertEqual(ytPlaylist.normalizedUrl, "https://www.youtube.com/feeds/videos.xml?playlist_id=PL1234567890")

        let ytHandle = try XCTUnwrap(TeamSourceRules.classifySourcePreview("https://www.youtube.com/@veritasium"))
        XCTAssertEqual(ytHandle.kind, .youtube)
        XCTAssertEqual(ytHandle.normalizedUrl, "https://www.youtube.com/@veritasium")
        XCTAssertEqual(ytHandle.defaultTitle, "@veritasium")

        // Apple Podcasts and RSS podcasts.
        let applePod = try XCTUnwrap(TeamSourceRules.classifySourcePreview("https://podcasts.apple.com/us/podcast/darknet-diaries/id1296350485"))
        XCTAssertEqual(applePod.kind, .podcast)
        XCTAssertEqual(applePod.defaultTitle, "Podcast #1296350485")

        let rssPod = try XCTUnwrap(TeamSourceRules.classifySourcePreview("feeds.simplecast.com/abc123"))
        XCTAssertEqual(rssPod.kind, .podcast)
        XCTAssertEqual(rssPod.normalizedUrl, "https://feeds.simplecast.com/abc123")

        // Unsafe / loopback / non-http schemes rejected.
        XCTAssertNil(TeamSourceRules.classifySourcePreview(""))
        XCTAssertNil(TeamSourceRules.classifySourcePreview("http://127.0.0.1:8000/feed.xml"))
        XCTAssertNil(TeamSourceRules.classifySourcePreview("http://169.254.169.254/latest/meta-data/"))
        XCTAssertNil(TeamSourceRules.classifySourcePreview("http://localhost/internal"))
        XCTAssertNil(TeamSourceRules.classifySourcePreview("javascript:alert(1)"))
    }

    // MARK: - Team Library & Flat-Team Suggestions

    func test_libraryAndFlatTeamSuggestionsParsingRequestsAndMutations() throws {
        XCTAssertTrue(TeamSourceRules.libraryPrivacyNote.lowercased().contains("never appear"))

        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)

        model.loadLibrary(teamId: 8, query: "security", category: "Security", status: "pending")
        let loadReq = try XCTUnwrap(requests.last("/team/library"))
        XCTAssertEqual(loadReq.method, "GET")
        XCTAssertEqual(loadReq.parameters, [
            "team_id": "8",
            "q": "security",
            "category": "Security",
            "status": "pending",
        ])

        loadReq.done([
            "code": 1,
            "library": [
                "items": [[
                    "entry_id": 41,
                    "feed_id": 502,
                    "feed_address": "https://krebsonsecurity.com/feed/",
                    "feed_link": "https://krebsonsecurity.com/",
                    "title": "Krebs on Security",
                    "description": "In-depth security reporting",
                    "category": "Security",
                    "source_kind": "rss",
                    "in_team_folders": [["folder_id": 12, "title": "Security"]],
                    "submitted_by": "rosa",
                    "can_remove": true,
                ]],
                "categories": ["Security"],
                "can_edit": true,
            ],
            "suggestions": [[
                "id": 91,
                "url": "https://example.org/regulatory.xml",
                "title": "Regulatory Wire",
                "note": "Weekly enforcement updates",
                "status": "pending",
                "folder_id": 12,
                "folder_title": "Security",
                "feed_id": NSNull(),
                "source_kind": "rss",
                "suggested_by": "rosa",
                "resolved_by": NSNull(),
                "created_at": 1765001000,
                "resolved_at": NSNull(),
            ]],
        ])

        XCTAssertEqual(model.library?.items.count, 1)
        XCTAssertEqual(model.library?.items.first?.entryId, 41)
        XCTAssertEqual(model.library?.items.first?.inTeamFolders.first?.title, "Security")
        XCTAssertEqual(model.library?.categories, ["Security"])
        XCTAssertEqual(model.suggestions.count, 1)
        XCTAssertEqual(model.suggestions.first?.status, .pending)
        XCTAssertEqual(model.suggestions.first?.suggestedBy, "rosa")

        // Submit site to library.
        model.submitToLibrary(url: "https://example.org/eng.xml", title: "Example Eng",
                              description: "Systems blog", category: "Engineering")
        let submitReq = try XCTUnwrap(requests.last("/team/library/submit"))
        XCTAssertEqual(submitReq.parameters["team_id"], "8")
        XCTAssertEqual(submitReq.parameters["url"], "https://example.org/eng.xml")
        XCTAssertEqual(submitReq.parameters["category"], "Engineering")

        // One-click add to team folder.
        model.addLibrarySiteToFolder(folderId: 12, entryId: 41)
        let addReq = try XCTUnwrap(requests.last("/team/library/add_to_folder"))
        XCTAssertEqual(addReq.parameters, ["team_id": "8", "folder_id": "12", "entry_id": "41"])

        // Remove submitted library entry.
        model.removeFromLibrary(entryId: 41)
        let remReq = try XCTUnwrap(requests.last("/team/library/remove"))
        XCTAssertEqual(remReq.parameters, ["team_id": "8", "entry_id": "41"])

        // Flat-team create suggestion & approve / dismiss.
        model.suggestSite(url: "r/netsec", folderId: 12, title: "NetSec", note: "Great alerts")
        let suggCreate = try XCTUnwrap(requests.last("/team/suggestions/create"))
        XCTAssertEqual(suggCreate.parameters["url"], "r/netsec")
        XCTAssertEqual(suggCreate.parameters["folder_id"], "12")
        XCTAssertEqual(suggCreate.parameters["note"], "Great alerts")

        model.resolveSuggestion(suggestionId: 91, decision: .approve, folderId: 12)
        let approveReq = try XCTUnwrap(requests.last("/team/suggestions/resolve"))
        XCTAssertEqual(approveReq.parameters, [
            "team_id": "8",
            "suggestion_id": "91",
            "decision": "approve",
            "folder_id": "12",
        ])

        model.resolveSuggestion(suggestionId: 92, decision: .dismiss)
        let dismissReq = try XCTUnwrap(requests.last("/team/suggestions/resolve"))
        XCTAssertEqual(dismissReq.parameters, [
            "team_id": "8",
            "suggestion_id": "92",
            "decision": "dismiss",
        ])

        // Unsafe URL blocked client-side before sending.
        var unsafeErr: String?
        let countBefore = requests.sent.count
        model.submitToLibrary(url: "http://127.0.0.1/secret.xml") { unsafeErr = $0 }
        XCTAssertNotNil(unsafeErr)
        XCTAssertEqual(requests.sent.count, countBefore)
    }

    // MARK: - Team Newsletter Addresses & Rotation

    func test_newsletterAddressesLoadSaveRotateAndDelete() throws {
        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)

        model.loadNewsletters(teamId: 5)
        let listReq = try XCTUnwrap(requests.last("/team/newsletters"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "5"])

        let defaultJSON: [String: Any] = [
            "id": 10,
            "is_default": true,
            "folder_id": NSNull(),
            "default_folder_id": 21,
            "target_folder_id": 21,
            "target_folder_title": "City Hall",
            "email": "team-harbor+tok_initial_123456@newsletters.newsblur.com",
            "label": "Harbor Newsletters",
            "enabled": true,
            "received_count": 4,
            "last_received_at": 1765002000,
        ]
        listReq.done(["code": 1, "addresses": [defaultJSON]])
        XCTAssertEqual(model.newsletters.count, 1)
        XCTAssertTrue(model.newsletters[0].isDefault)
        XCTAssertEqual(model.newsletters[0].receivedCount, 4)

        // Create per-folder newsletter address.
        model.saveNewsletterAddress(folderId: 22, label: "Competitors Mail", enabled: true)
        let saveReq = try XCTUnwrap(requests.last("/team/newsletters/save"))
        XCTAssertEqual(saveReq.parameters, [
            "team_id": "5",
            "folder_id": "22",
            "label": "Competitors Mail",
            "enabled": "1",
        ])

        // Rotate address updates the email immediately.
        model.rotateNewsletterAddress(addressId: 10)
        let rotReq = try XCTUnwrap(requests.last("/team/newsletters/rotate"))
        XCTAssertEqual(rotReq.parameters, ["team_id": "5", "address_id": "10"])
        var rotatedJSON = defaultJSON
        rotatedJSON["email"] = "team-harbor+tok_rotated_987654@newsletters.newsblur.com"
        rotReq.done(["code": 1, "address": rotatedJSON, "addresses": [rotatedJSON]])
        XCTAssertEqual(model.newsletters.first?.email, "team-harbor+tok_rotated_987654@newsletters.newsblur.com")

        // Delete per-folder address.
        model.deleteNewsletterAddress(addressId: 11)
        let delReq = try XCTUnwrap(requests.last("/team/newsletters/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "5", "address_id": "11"])
    }

    // MARK: - Page Change Watchers & Shared Web Feeds

    func test_pageWatchersValidationIntervalsCheckNowAndSharedWebFeeds() throws {
        // Allowed intervals: 60, 360, 1440, 10080 only.
        XCTAssertEqual(TeamSourceRules.allowedWatcherIntervals, [60, 360, 1440, 10080])
        XCTAssertTrue(TeamSourceRules.isValidWatcherInterval(60))
        XCTAssertTrue(TeamSourceRules.isValidWatcherInterval(360))
        XCTAssertTrue(TeamSourceRules.isValidWatcherInterval(1440))
        XCTAssertTrue(TeamSourceRules.isValidWatcherInterval(10080))
        XCTAssertFalse(TeamSourceRules.isValidWatcherInterval(30))
        XCTAssertFalse(TeamSourceRules.isValidWatcherInterval(120))

        XCTAssertEqual(TeamSourceRules.watcherIntervalLabel(60), "Hourly")
        XCTAssertEqual(TeamSourceRules.watcherIntervalLabel(360), "Every 6 hours")
        XCTAssertEqual(TeamSourceRules.watcherIntervalLabel(1440), "Daily")
        XCTAssertEqual(TeamSourceRules.watcherIntervalLabel(10080), "Weekly")

        var draft = TeamPageWatcherDraft()
        XCTAssertNotNil(TeamSourceRules.validateWatcher(draft: draft), "Empty name rejected")
        draft.name = "Competitor Pricing"
        XCTAssertNotNil(TeamSourceRules.validateWatcher(draft: draft), "Empty URL rejected")
        draft.url = "http://169.254.169.254/latest/meta-data/"
        XCTAssertNotNil(TeamSourceRules.validateWatcher(draft: draft), "SSRF URL rejected")
        draft.url = "https://example.org/pricing"
        draft.cssSelector = "#pricing"
        draft.checkIntervalMinutes = 45
        XCTAssertNotNil(TeamSourceRules.validateWatcher(draft: draft), "Unsupported interval rejected")
        draft.checkIntervalMinutes = 60
        draft.minChangeChars = 6000
        XCTAssertNotNil(TeamSourceRules.validateWatcher(draft: draft), "min_change_chars > 5000 rejected")
        draft.minChangeChars = 25
        draft.folderId = 7
        XCTAssertNil(TeamSourceRules.validateWatcher(draft: draft))

        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)

        model.loadWatchers(teamId: 6)
        requests.last("/team/watchers")?.done([
            "code": 1,
            "watchers": [[
                "id": 31,
                "name": "Competitor Pricing",
                "url": "https://example.org/pricing",
                "css_selector": "#pricing",
                "folder_id": 7,
                "folder_title": "Competitors",
                "feed_id": 901,
                "check_interval_minutes": 60,
                "min_change_chars": 25,
                "enabled": true,
                "has_baseline": true,
                "change_count": 3,
                "last_checked_at": 1765003000,
                "last_changed_at": 1765002500,
                "last_error": "",
            ]],
            "webfeeds": [[
                "feed_id": 888,
                "title": "Example Releases",
                "url": "https://example.org/releases",
                "feed_address": "webfeed:https://example.org/releases",
                "mark_unread_on_change": true,
                "staleness_days": 14,
                "folders": [["folder_id": 7, "title": "Competitors"]],
            ]],
        ])
        XCTAssertEqual(model.watchers.count, 1)
        XCTAssertEqual(model.watchers.first?.cssSelector, "#pricing")
        XCTAssertEqual(model.watchers.first?.changeCount, 3)
        XCTAssertEqual(model.webfeeds.count, 1)
        XCTAssertEqual(model.webfeeds.first?.feedId, 888)
        XCTAssertTrue(model.webfeeds.first?.markUnreadOnChange == true)

        model.saveWatcher(draft)
        let saveReq = try XCTUnwrap(requests.last("/team/watchers/save"))
        XCTAssertEqual(saveReq.parameters["name"], "Competitor Pricing")
        XCTAssertEqual(saveReq.parameters["css_selector"], "#pricing")
        XCTAssertEqual(saveReq.parameters["check_interval_minutes"], "60")
        XCTAssertEqual(saveReq.parameters["min_change_chars"], "25")
        XCTAssertEqual(saveReq.parameters["folder_id"], "7")

        model.checkWatcherNow(watcherId: 31)
        let checkReq = try XCTUnwrap(requests.last("/team/watchers/check"))
        XCTAssertEqual(checkReq.parameters, ["team_id": "6", "watcher_id": "31"])
        checkReq.done([
            "code": 1,
            "result": ["checked": true, "changed": true, "baseline_set": false, "story_hash": "901:abc", "error": ""],
            "watchers": [],
        ])
        XCTAssertEqual(model.lastWatcherCheckNotice, "Change detected and published to the team folder.")

        model.deleteWatcher(watcherId: 31)
        let delReq = try XCTUnwrap(requests.last("/team/watchers/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "6", "watcher_id": "31"])

        model.shareWebFeed(feedId: 888, folderId: 7)
        let shareReq = try XCTUnwrap(requests.last("/team/webfeeds/share"))
        XCTAssertEqual(shareReq.parameters, ["team_id": "6", "feed_id": "888", "folder_id": "7"])
    }

    // MARK: - Google Alerts & Team Folder OPML Import / Export

    func test_googleAlertsExtractionPreviewOPMLValidationExportURLsAndImports() throws {
        XCTAssertTrue(TeamSourceRules.isGoogleAlertsURL("https://www.google.com/alerts/feeds/12345/67890"))
        XCTAssertTrue(TeamSourceRules.isGoogleAlertsURL("https://google.co.uk/alerts/feeds/12345/67890"))
        XCTAssertFalse(TeamSourceRules.isGoogleAlertsURL("https://example.org/alerts/feeds/12345/67890"))
        XCTAssertFalse(TeamSourceRules.isGoogleAlertsURL("https://www.google.com/search?q=newsblur"))

        // Plain list with label prefix, duplicates, and invalid URLs.
        let plainInput = """
        Harbor Policy: https://www.google.com/alerts/feeds/12345/11111
        https://www.google.com/alerts/feeds/12345/11111
        https://www.google.com/alerts/feeds/12345/22222
        https://not-google.example.com/feed.xml
        """
        let preview = TeamSourceRules.extractGoogleAlertsPreview(plainInput)
        XCTAssertEqual(preview.valid, [
            TeamGoogleAlertEntry(url: "https://www.google.com/alerts/feeds/12345/11111", label: "Harbor Policy"),
            TeamGoogleAlertEntry(url: "https://www.google.com/alerts/feeds/12345/22222", label: ""),
        ])
        XCTAssertEqual(preview.invalid, ["https://not-google.example.com/feed.xml"])

        // Google Alerts OPML extraction.
        let gaOpml = """
        <opml version="2.0"><body>
          <outline text="Maritime" xmlUrl="https://www.google.com/alerts/feeds/12345/33333" />
        </body></opml>
        """
        let opmlPreview = TeamSourceRules.extractGoogleAlertsPreview(gaOpml)
        XCTAssertEqual(opmlPreview.valid.count, 1)
        XCTAssertEqual(opmlPreview.valid.first?.label, "Maritime")

        // OPML validation blocks XXE/DOCTYPE and malformed docs.
        XCTAssertNil(TeamSourceRules.validateOPML("<opml version=\"2.0\"><body></body></opml>"))
        XCTAssertNotNil(TeamSourceRules.validateOPML("<!DOCTYPE foo [<!ENTITY xxe SYSTEM \"file:///etc/passwd\">]><opml><body></body></opml>"))
        XCTAssertNotNil(TeamSourceRules.validateOPML("not xml at all"))

        // OPML export path & absolute URL builder.
        XCTAssertEqual(TeamSourceRules.opmlExportPath(teamId: 12), "/team/opml/export?team_id=12")
        XCTAssertEqual(TeamSourceRules.opmlExportPath(teamId: 12, folderId: 44), "/team/opml/export?team_id=12&folder_id=44")
        XCTAssertEqual(
            TeamSourceRules.opmlExportURL(baseURL: "https://newsblur.com/", teamId: 12, folderId: 44)?.absoluteString,
            "https://newsblur.com/team/opml/export?team_id=12&folder_id=44"
        )
        XCTAssertNil(TeamSourceRules.opmlExportURL(baseURL: "  ", teamId: 12))

        // Model import calls & TeamImportSummary parsing.
        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)
        model.loadNewsletters(teamId: 12) // sets teamId = 12

        model.importGoogleAlerts(folderId: 44, urls: plainInput)
        let gaReq = try XCTUnwrap(requests.last("/team/imports/google_alerts"))
        XCTAssertEqual(gaReq.parameters["team_id"], "12")
        XCTAssertEqual(gaReq.parameters["folder_id"], "44")
        gaReq.done([
            "code": 1,
            "result": [
                "added_count": 2,
                "existing_count": 0,
                "invalid_count": 1,
                "invalid": ["https://not-google.example.com/feed.xml"],
                "folder_id": 44,
            ],
        ])
        XCTAssertEqual(model.lastImportSummary?.kind, .googleAlerts)
        XCTAssertEqual(model.lastImportSummary?.addedCount, 2)
        XCTAssertEqual(model.lastImportSummary?.invalidCount, 1)

        let validOpml = "<opml version=\"2.0\"><body><outline text=\"Transit\"><outline xmlUrl=\"https://example.org/a.rss\" /></outline></body></opml>"
        model.importOPML(folderId: 44, opmlXml: validOpml)
        let opmlReq = try XCTUnwrap(requests.last("/team/opml/import"))
        XCTAssertEqual(opmlReq.parameters["team_id"], "12")
        XCTAssertEqual(opmlReq.parameters["folder_id"], "44")
        opmlReq.done([
            "code": 1,
            "result": [
                "folders_created": 1,
                "feeds_added": 2,
                "feeds_existing": 0,
                "errors": 0,
                "folder_id": 44,
            ],
        ])
        XCTAssertEqual(model.lastImportSummary?.kind, .opml)
        XCTAssertEqual(model.lastImportSummary?.foldersCreated, 1)
        XCTAssertEqual(model.lastImportSummary?.addedCount, 2)
    }

    // MARK: - Starter Folders & Folder-Based Suggestions

    func test_starterPacksAndFolderSuggestionsLoadInstallAndOneClickAdd() throws {
        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)

        model.loadStarterPacks(teamId: 4)
        requests.last("/team/starter_folders")?.done([
            "code": 1,
            "packs": [[
                "slug": "security_advisories",
                "title": "Security Advisories",
                "description": "Vulnerability alerts and threat intelligence.",
                "category": "Security",
                "site_count": 2,
                "sites": [
                    ["title": "CISA Advisories", "url": "https://www.cisa.gov/cybersecurity-advisories/all.xml", "description": "US CISA", "source_kind": "rss"],
                    ["title": "r/netsec", "url": "https://www.reddit.com/r/netsec/.rss", "description": "NetSec community", "source_kind": "reddit"],
                ],
            ]],
        ])
        XCTAssertEqual(model.starterPacks.count, 1)
        XCTAssertEqual(model.starterPacks.first?.sites.last?.sourceKind, .reddit)

        var installedOut: TeamStarterInstallResult?
        var installErr: String? = "pending"
        model.installStarterPack(
            packSlug: "security_advisories",
            parentFolderId: 9,
            folderTitle: "SecOps",
            feedUrls: ["https://www.cisa.gov/cybersecurity-advisories/all.xml"]
        ) { result, err in
            installedOut = result
            installErr = err
        }
        let instReq = try XCTUnwrap(requests.last("/team/starter_folders/install"))
        XCTAssertEqual(instReq.parameters, [
            "team_id": "4",
            "pack_slug": "security_advisories",
            "parent_folder_id": "9",
            "folder_title": "SecOps",
        ])
        XCTAssertEqual(instReq.lists["feed_urls"], ["https://www.cisa.gov/cybersecurity-advisories/all.xml"])

        instReq.done([
            "code": 1,
            "installed": [
                "pack_slug": "security_advisories",
                "folder_id": 55,
                "folder_title": "SecOps",
                "added_count": 1,
            ],
        ])
        XCTAssertNil(installErr)
        XCTAssertEqual(installedOut?.folderId, 55)
        XCTAssertEqual(installedOut?.folderTitle, "SecOps")
        XCTAssertEqual(installedOut?.addedCount, 1)

        model.loadFolderSuggestions(teamId: 4, folderId: 55, limit: 10)
        let sugReq = try XCTUnwrap(requests.last("/team/folders/suggestions"))
        XCTAssertEqual(sugReq.parameters, ["team_id": "4", "folder_id": "55", "limit": "10"])
        sugReq.done([
            "code": 1,
            "folder_id": 55,
            "folder_title": "SecOps",
            "suggestions": [[
                "title": "Threatpost Extra",
                "url": "https://threatpost.example.org/feed/",
                "description": "Security analysis",
                "category": "Security",
                "source_kind": "rss",
                "reason": "Matches Security sources in SecOps",
            ]],
        ])
        let firstSug = try XCTUnwrap(model.folderSuggestions?.suggestions.first)
        XCTAssertEqual(firstSug.title, "Threatpost Extra")
        XCTAssertEqual(firstSug.reason, "Matches Security sources in SecOps")

        model.addFolderSuggestion(folderId: 55, suggestion: firstSug)
        let addSugReq = try XCTUnwrap(requests.last("/team/library/add_to_folder"))
        XCTAssertEqual(addSugReq.parameters, [
            "team_id": "4",
            "folder_id": "55",
            "feed_address": "https://threatpost.example.org/feed/",
        ])
        addSugReq.done(["code": 1, "added": ["feed_id": 77, "title": "Threatpost Extra", "folder_id": 55]])
        XCTAssertTrue(model.folderSuggestions?.suggestions.isEmpty == true)
    }

    // MARK: - Media Sources & Team Transcript Search

    func test_mediaSourceAdditionTimestampFormattingTranscribeAndSearch() throws {
        XCTAssertEqual(TeamSourceRules.formatTimestamp(0), "00:00")
        XCTAssertEqual(TeamSourceRules.formatTimestamp(-10), "00:00")
        XCTAssertEqual(TeamSourceRules.formatTimestamp(134), "02:14")
        XCTAssertEqual(TeamSourceRules.formatTimestamp(3665), "1:01:05")
        XCTAssertEqual(TeamSourceRules.formatTimestamp(134.8), "02:14")

        let requests = Requests()
        let model = TeamSourcesModel(requests: requests)
        model.loadNewsletters(teamId: 3)

        model.addMediaSource(folderId: 19, url: "r/netsec", title: "NetSec")
        let addReq = try XCTUnwrap(requests.last("/team/sources/add_media"))
        XCTAssertEqual(addReq.parameters, [
            "team_id": "3",
            "folder_id": "19",
            "url": "r/netsec",
            "title": "NetSec",
        ])
        addReq.done([
            "code": 1,
            "source": [
                "feed_id": 701,
                "feed_address": "https://www.reddit.com/r/netsec/.rss",
                "title": "NetSec",
                "source_kind": "reddit",
                "folder_id": 19,
            ],
        ])
        XCTAssertEqual(model.lastAddedMedia?.sourceKind, .reddit)
        XCTAssertEqual(model.lastAddedMedia?.feedAddress, "https://www.reddit.com/r/netsec/.rss")

        model.transcribeStory(
            storyHash: "701:ep01",
            feedId: 701,
            storyTitle: "Harbor Podcast Episode 1",
            mediaKind: .podcast,
            mediaUrl: "https://cdn.example.org/ep01.mp3",
            transcriptText: "The port authority approved zero-emission cranes.",
            segmentsJson: "[{\"start\": 134, \"text\": \"The port authority approved zero-emission cranes.\"}]",
            durationSeconds: 900
        )
        let trReq = try XCTUnwrap(requests.last("/team/transcripts/transcribe"))
        XCTAssertEqual(trReq.parameters["story_hash"], "701:ep01")
        XCTAssertEqual(trReq.parameters["feed_id"], "701")
        XCTAssertEqual(trReq.parameters["media_kind"], "podcast")
        XCTAssertEqual(trReq.parameters["duration_seconds"], "900")
        XCTAssertTrue(trReq.parameters["segments_json"]?.contains("134") == true)

        model.searchTranscripts(teamId: 3, query: "zero-emission cranes", folderId: 19, mediaKind: .podcast)
        let searchReq = try XCTUnwrap(requests.last("/team/transcripts/search"))
        XCTAssertEqual(searchReq.method, "GET")
        XCTAssertEqual(searchReq.parameters, [
            "team_id": "3",
            "q": "zero-emission cranes",
            "folder_id": "19",
            "media_kind": "podcast",
            "limit": "30",
        ])
        searchReq.done([
            "code": 1,
            "query": "zero-emission cranes",
            "results": [[
                "id": 501,
                "feed_id": 701,
                "feed_title": "Harbor Podcast",
                "story_hash": "701:ep01",
                "story_title": "Harbor Podcast Episode 1",
                "story_permalink": "https://harbor.example.org/ep01",
                "media_kind": "podcast",
                "media_url": "https://cdn.example.org/ep01.mp3",
                "transcript_text": "The port authority approved zero-emission cranes.",
                "segments": [["start": 134.0, "text": "The port authority approved zero-emission cranes."]],
                "duration_seconds": 900,
                "duration_label": "15:00",
                "model": "manual",
                "snippet": "The port authority approved zero-emission cranes.",
                "matched_start": 134.0,
                "matched_timestamp": "02:14",
                "created_at": 1765004000,
            ]],
        ])
        let hit = try XCTUnwrap(model.transcriptHits.first)
        XCTAssertEqual(hit.feedTitle, "Harbor Podcast")
        XCTAssertEqual(hit.matchedTimestamp, "02:14")
        XCTAssertEqual(hit.durationLabel, "15:00")
        XCTAssertEqual(hit.segments.first?.timestampLabel, "02:14")
    }

    // MARK: - Activity Log Sentences (All 15 Step 21 Actions)

    func test_allFifteenStep21ActivityLogActionsReadAsExpectedSentences() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
            let entry = TeamActivityEntry(json: [
                "id": 1,
                "action": action,
                "actor": actor as Any,
                "actor_id": 23,
                "details": details,
                "date": "2026-12-16 12:00:00.000000",
            ])!
            return TeamActivityLog.sentence(entry, members: [], viewerRole: "member").text
        }

        let fallback = say("unknown_action_xyz", [:])

        let cases: [(String, [String: Any], String)] = [
            ("library_site_added", ["title": "Krebs on Security"], "maya added Krebs on Security to the team library"),
            ("library_site_added", [:], "maya added a site to the team library"),
            ("library_site_removed", ["title": "Krebs on Security"], "maya removed Krebs on Security from the team library"),
            ("site_suggested", ["title": "Regulatory Wire"], "maya suggested Regulatory Wire for the team"),
            ("site_suggestion_approved", ["title": "Regulatory Wire"], "maya approved and added Regulatory Wire"),
            ("site_suggestion_approved", [:], "maya approved and added a suggested site"),
            ("site_suggestion_dismissed", ["title": "Noisy Blog"], "maya dismissed the suggestion for Noisy Blog"),
            ("newsletter_address_changed", ["enabled": true], "maya updated a team newsletter address"),
            ("newsletter_address_changed", ["enabled": false], "maya turned off a team newsletter address"),
            ("newsletter_address_changed", [:], "maya updated a team newsletter address"),
            ("newsletter_address_rotated", ["address_id": 10], "maya rotated a team newsletter address"),
            ("page_watcher_created", ["name": "Competitor Pricing"], "maya started watching Competitor Pricing for changes"),
            ("page_watcher_changed", ["name": "Competitor Pricing"], "maya updated page watcher Competitor Pricing"),
            ("page_watcher_deleted", ["name": "Competitor Pricing"], "maya removed page watcher Competitor Pricing"),
            ("google_alerts_imported", ["added_count": 1], "maya imported 1 Google Alert into the team"),
            ("google_alerts_imported", ["added_count": 4], "maya imported 4 Google Alerts into the team"),
            ("team_opml_imported", ["feeds_added": 1], "maya imported 1 site from OPML"),
            ("team_opml_imported", ["feeds_added": 7], "maya imported 7 sites from OPML"),
            ("starter_folder_installed", ["folder_title": "Security Advisories"], "maya installed the Security Advisories starter folder"),
            ("starter_folder_installed", [:], "maya installed the Starter starter folder"),
            ("media_source_added", ["feed_title": "r/netsec"], "maya added r/netsec to the team"),
            ("media_source_added", [:], "maya added a media source to the team"),
            ("story_transcribed", ["story_title": "Harbor Podcast Episode 1"], "maya saved a transcript for Harbor Podcast Episode 1"),
            ("story_transcribed", [:], "maya saved a transcript for a story"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }
}
