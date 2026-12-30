//
//  TeamDigestsTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamDigestsTests.swift verifies Step 20 ("Digests and reports", Section 14) on iOS and macOS:
/// branding & Enterprise-only White Label gating, scheduled email digests (parsing, validation, recipients,
/// request payloads, live preview, send now, open/click stats), daily AI team briefing, weekly reports &
/// PDF/Excel/CSV export URLs, per-folder publishing toggles/snippets/rotation, and all 7 Step 20 activity log sentences.
@MainActor final class TeamDigestsTests: XCTestCase {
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

    // MARK: - Branding & Enterprise White Label

    func test_brandingParsingValidationAndEnterpriseWhiteLabelGating() throws {
        XCTAssertTrue(TeamDigestRules.isValidAccentColor("#3B6B46"))
        XCTAssertTrue(TeamDigestRules.isValidAccentColor("#abcdef"))
        XCTAssertFalse(TeamDigestRules.isValidAccentColor("3B6B46"))
        XCTAssertFalse(TeamDigestRules.isValidAccentColor("#FFF"))
        XCTAssertFalse(TeamDigestRules.isValidAccentColor("#GGGGGG"))

        XCTAssertEqual(TeamDigestRules.normalizeAccentColor("  #2f5d8c "), "#2F5D8C")
        XCTAssertEqual(TeamDigestRules.normalizeAccentColor("   "), "")
        XCTAssertNil(TeamDigestRules.normalizeAccentColor("blue"))

        let rgb = try XCTUnwrap(TeamDigestRules.parseHexRGB("#FF8000"))
        XCTAssertEqual(rgb.red, 1.0, accuracy: 0.001)
        XCTAssertEqual(rgb.green, 128.0 / 255.0, accuracy: 0.001)
        XCTAssertEqual(rgb.blue, 0.0, accuracy: 0.001)
        XCTAssertNil(TeamDigestRules.parseHexRGB("not-a-color"))

        XCTAssertNil(TeamDigestRules.validateLogoUrl(""))
        XCTAssertNil(TeamDigestRules.validateLogoUrl("https://cdn.example.com/logo.png"))
        XCTAssertNil(TeamDigestRules.validateLogoUrl("data:image/png;base64,iVBORw0KGgo="))
        XCTAssertNotNil(TeamDigestRules.validateLogoUrl("http://insecure.example.com/logo.png"))
        XCTAssertNotNil(TeamDigestRules.validateLogoUrl("javascript:alert(1)"))
        XCTAssertNotNil(TeamDigestRules.validateLogoUrl("data:image/png,notbase64"))

        // Flat-team principle: non-Enterprise teammate edits branding, but White Label is strictly Enterprise-only.
        let standard = try XCTUnwrap(TeamBranding(json: [
            "logo_url": "https://cdn.example.com/harbor.png",
            "accent_color": "#2f5d8c",
            "sender_name": "Harbor Desk",
            "white_label": false,
            "white_label_active": false,
            "white_label_eligible": false,
            "can_edit": true,
        ]))
        XCTAssertEqual(standard.accentColor, "#2F5D8C")
        XCTAssertTrue(standard.canEdit)
        XCTAssertFalse(TeamDigestRules.canToggleWhiteLabel(standard))
        XCTAssertNotNil(TeamDigestRules.validateBranding(
            logoUrl: standard.logoUrl, clearLogo: false, accentColor: standard.accentColor,
            senderName: standard.senderName, whiteLabel: true, whiteLabelEligible: false
        ))
        XCTAssertNil(TeamDigestRules.validateBranding(
            logoUrl: standard.logoUrl, clearLogo: false, accentColor: standard.accentColor,
            senderName: standard.senderName, whiteLabel: false, whiteLabelEligible: false
        ))

        let enterprise = try XCTUnwrap(TeamBranding(json: [
            "logo_url": "",
            "accent_color": "#3B6B46",
            "sender_name": "Harbor Enterprise",
            "white_label": true,
            "white_label_active": true,
            "white_label_eligible": true,
            "can_edit": true,
        ]))
        XCTAssertTrue(TeamDigestRules.canToggleWhiteLabel(enterprise))
        XCTAssertNil(TeamDigestRules.validateBranding(
            logoUrl: "", clearLogo: false, accentColor: "#3B6B46",
            senderName: "Harbor Enterprise", whiteLabel: true, whiteLabelEligible: true
        ))

        XCTAssertNil(TeamBranding(json: ["code": -1, "message": "Not found"]))
        XCTAssertNil(TeamBranding(json: NSNull()))
    }

    func test_brandingModelLoadsSavesAndClearsLogo() throws {
        let requests = Requests()
        let model = TeamDigestsModel(requests: requests)

        model.loadBranding(teamId: 9)
        let getReq = try XCTUnwrap(requests.last("/team/branding"))
        XCTAssertEqual(getReq.method, "GET")
        XCTAssertEqual(getReq.parameters, ["team_id": "9"])
        getReq.done([
            "code": 1,
            "branding": [
                "logo_url": "https://cdn.example.com/old.png",
                "accent_color": "#3B6B46",
                "sender_name": "Harbor",
                "white_label": false,
                "white_label_active": false,
                "white_label_eligible": true,
                "can_edit": true,
            ],
        ])
        XCTAssertEqual(model.branding?.logoUrl, "https://cdn.example.com/old.png")
        XCTAssertEqual(model.branding?.whiteLabelEligible, true)

        var savedErr: String? = "pending"
        model.saveBranding(logoUrl: "https://cdn.example.com/new.png", accentColor: "#1f2937",
                           senderName: "Harbor Brief", whiteLabel: true) { savedErr = $0 }
        let postReq = try XCTUnwrap(requests.last("/team/branding"))
        XCTAssertEqual(postReq.method, "POST")
        XCTAssertEqual(postReq.parameters, [
            "team_id": "9",
            "logo_url": "https://cdn.example.com/new.png",
            "accent_color": "#1F2937",
            "sender_name": "Harbor Brief",
            "white_label": "1",
        ])
        postReq.done([
            "code": 1,
            "branding": [
                "logo_url": "https://cdn.example.com/new.png",
                "accent_color": "#1F2937",
                "sender_name": "Harbor Brief",
                "white_label": true,
                "white_label_active": true,
                "white_label_eligible": true,
                "can_edit": true,
            ],
        ])
        XCTAssertNil(savedErr)
        XCTAssertEqual(model.branding?.whiteLabelActive, true)

        model.saveBranding(clearLogo: true)
        let clearReq = try XCTUnwrap(requests.last("/team/branding"))
        XCTAssertEqual(clearReq.parameters["clear_logo"], "1")
        XCTAssertNil(clearReq.parameters["logo_url"])
    }

    // MARK: - Recipients, Digest Validation, Requests & Stats

    func test_recipientParsingDeduplicationAndFormatting() {
        let raw = "Alice <alice@example.com>, bob@example.com;\n\"Carol Smith\" <CAROL@example.com>\nalice@example.com, bad-email"
        let result = TeamDigestRules.parseRecipients(raw)
        XCTAssertEqual(result.recipients, [
            TeamParsedRecipient(email: "alice@example.com", name: "Alice"),
            TeamParsedRecipient(email: "bob@example.com", name: ""),
            TeamParsedRecipient(email: "carol@example.com", name: "Carol Smith"),
        ])
        XCTAssertEqual(result.invalid, ["bad-email"])

        let formatted = TeamDigestRules.formatRecipients([
            TeamDigestRecipient(id: 1, email: "alice@example.com", name: "Alice"),
            TeamDigestRecipient(id: 2, email: "bob@example.com"),
        ])
        XCTAssertEqual(formatted, "Alice <alice@example.com>\nbob@example.com")
    }

    func test_digestValidationScheduleSummariesAndPayloads() throws {
        var draft = TeamDigestDraft()
        XCTAssertNotNil(TeamDigestRules.validateDigest(draft: draft), "Empty name rejected")
        draft.name = "Executive Monday Brief"
        draft.layout = .executive
        draft.cadence = .weekly
        draft.sendDay = 0
        draft.sendHour = 8
        draft.timezone = "America/New_York"
        draft.maxStories = 15
        draft.introNote = "Top developments this week."
        draft.includeAiSummary = false
        draft.trackOpensClicks = true
        draft.recipientsText = "ceo@example.com, VP Ops <ops@example.com>"
        XCTAssertNil(TeamDigestRules.validateDigest(draft: draft))

        draft.maxStories = 0
        XCTAssertNotNil(TeamDigestRules.validateDigest(draft: draft), "max_stories < 1 rejected")
        draft.maxStories = 51
        XCTAssertNotNil(TeamDigestRules.validateDigest(draft: draft), "max_stories > 50 rejected")
        draft.maxStories = 15
        draft.timezone = "Mars/Phobos"
        XCTAssertNotNil(TeamDigestRules.validateDigest(draft: draft), "Invalid timezone rejected")
        draft.timezone = "America/New_York"
        draft.recipientsText = "not-an-email"
        XCTAssertNotNil(TeamDigestRules.validateDigest(draft: draft), "Invalid recipient rejected")
        draft.recipientsText = "ceo@example.com, VP Ops <ops@example.com>"

        XCTAssertEqual(
            TeamDigestRules.scheduleSummary(cadence: .daily, sendDay: 0, sendHour: 7, timezone: "UTC"),
            "Daily at 07:00 (UTC)"
        )
        XCTAssertEqual(
            TeamDigestRules.scheduleSummary(cadence: .weekdays, sendDay: 0, sendHour: 9, timezone: "America/New_York"),
            "Weekdays at 09:00 (America/New_York)"
        )
        XCTAssertEqual(
            TeamDigestRules.scheduleSummary(cadence: .weekly, sendDay: 4, sendHour: 16, timezone: "Europe/London"),
            "Weekly on Friday at 16:00 (Europe/London)"
        )

        // Executive layout forces include_ai_summary = 1 in save and preview requests.
        let saveReq = TeamDigestRules.digestSaveRequest(teamId: 3, draft: draft)
        XCTAssertEqual(saveReq.path, "/team/digests/save")
        XCTAssertEqual(saveReq.parameters["team_id"], "3")
        XCTAssertEqual(saveReq.parameters["name"], "Executive Monday Brief")
        XCTAssertEqual(saveReq.parameters["layout"], "executive")
        XCTAssertEqual(saveReq.parameters["cadence"], "weekly")
        XCTAssertEqual(saveReq.parameters["send_day"], "0")
        XCTAssertEqual(saveReq.parameters["send_hour"], "8")
        XCTAssertEqual(saveReq.parameters["timezone"], "America/New_York")
        XCTAssertEqual(saveReq.parameters["max_stories"], "15")
        XCTAssertEqual(saveReq.parameters["include_ai_summary"], "1")
        XCTAssertEqual(saveReq.parameters["track_opens_clicks"], "1")
        XCTAssertEqual(saveReq.parameters["enabled"], "1")
        XCTAssertEqual(saveReq.parameters["recipients"], "ceo@example.com, VP Ops <ops@example.com>")
        XCTAssertNil(saveReq.parameters["digest_id"])

        let previewDraftReq = TeamDigestRules.digestPreviewRequest(teamId: 3, draft: draft)
        XCTAssertEqual(previewDraftReq.path, "/team/digests/preview")
        XCTAssertEqual(previewDraftReq.parameters["layout"], "executive")
        XCTAssertEqual(previewDraftReq.parameters["include_ai_summary"], "1")
        XCTAssertNil(previewDraftReq.parameters["digest_id"])

        let previewSavedReq = TeamDigestRules.digestPreviewRequest(teamId: 3, digestId: 42)
        XCTAssertEqual(previewSavedReq.parameters, ["team_id": "3", "digest_id": "42"])
    }

    func test_digestModelCRUDPreviewSendAndStatsFormatting() throws {
        let requests = Requests()
        let model = TeamDigestsModel(requests: requests)

        let digestJSON: [String: Any] = [
            "id": 12,
            "name": "Competitor Watch",
            "folder_id": 5,
            "folder_title": "Competitors",
            "layout": "magazine",
            "cadence": "weekdays",
            "send_day": 0,
            "send_hour": 8,
            "timezone": "America/New_York",
            "max_stories": 10,
            "intro_note": "Morning brief",
            "include_ai_summary": false,
            "track_opens_clicks": true,
            "enabled": true,
            "recipients": [
                ["id": 101, "email": "exec@example.com", "name": "Alex", "unsubscribed": false],
                ["id": 102, "email": "past@example.com", "name": "", "unsubscribed": true],
            ],
            "active_recipient_count": 1,
            "last_sent_at": 1765001000,
            "last_send_id": 7,
            "send_count": 2,
        ]

        model.loadDigests(teamId: 4)
        requests.last("/team/digests")?.done([
            "code": 1,
            "digests": [digestJSON],
            "branding": ["accent_color": "#3B6B46", "white_label_eligible": false, "can_edit": true],
        ])
        XCTAssertEqual(model.digests.count, 1)
        XCTAssertEqual(model.digests.first?.layout, .magazine)
        XCTAssertEqual(model.digests.first?.cadence, .weekdays)
        XCTAssertEqual(model.digests.first?.activeRecipientCount, 1)
        XCTAssertEqual(model.digests.first?.recipients.count, 2)
        XCTAssertEqual(model.branding?.accentColor, "#3B6B46")

        model.previewDigest(digestId: 12)
        requests.last("/team/digests/preview")?.done([
            "code": 1,
            "html": "<html><body><h1>Competitor Watch</h1></body></html>",
            "plain": "Competitor Watch\n- Story 1",
            "story_count": 4,
            "ai_summary": "Four key competitor launches this morning.",
        ])
        XCTAssertEqual(model.preview?.storyCount, 4)
        XCTAssertEqual(model.preview?.aiSummary, "Four key competitor launches this morning.")

        model.sendDigest(digestId: 12)
        requests.last("/team/digests/send")?.done([
            "code": 1,
            "send": [
                "id": 8,
                "subject": "Competitor Watch — Dec 16, 2026",
                "story_count": 4,
                "recipient_count": 1,
                "sent_at": 1765005000,
            ],
            "digests": [digestJSON],
        ])
        XCTAssertEqual(model.lastSendNotice, "Sent 4 stories to 1 recipients.")

        model.loadDigestStats(digestId: 12)
        let statsReq = try XCTUnwrap(requests.last("/team/digests/stats"))
        XCTAssertEqual(statsReq.parameters, ["team_id": "4", "digest_id": "12"])
        statsReq.done([
            "code": 1,
            "stats": [
                "digest_id": 12,
                "name": "Competitor Watch",
                "track_opens_clicks": true,
                "sends": [[
                    "id": 8,
                    "subject": "Competitor Watch — Dec 16, 2026",
                    "sent_at": 1765005000,
                    "story_count": 4,
                    "recipient_count": 3,
                    "opens": 5,
                    "unique_opens": 2,
                    "open_rate": 66.7,
                    "clicks": 2,
                    "unique_clicks": 1,
                    "click_rate": 33.3,
                ]],
                "recipients": [[
                    "id": 101,
                    "email": "exec@example.com",
                    "name": "Alex",
                    "unsubscribed": false,
                    "opens": 3,
                    "clicks": 1,
                ]],
            ],
        ])
        let stats = try XCTUnwrap(model.stats)
        XCTAssertEqual(stats.sends.count, 1)
        XCTAssertEqual(TeamDigestRules.formatRate(0.0), "0%")
        XCTAssertEqual(TeamDigestRules.formatRate(66.7), "66.7%")
        XCTAssertEqual(TeamDigestRules.formatRate(100.0), "100%")
        XCTAssertEqual(
            TeamDigestRules.sendEngagementSummary(stats.sends[0]),
            "2/3 opened (66.7%) · 1 clicked (33.3%)"
        )
        XCTAssertEqual(stats.recipients.first?.opens, 3)
        XCTAssertEqual(stats.recipients.first?.clicks, 1)

        model.deleteDigest(digestId: 12)
        let delReq = try XCTUnwrap(requests.last("/team/digests/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "4", "digest_id": "12"])
        delReq.done(["code": 1, "digests": []])
        XCTAssertTrue(model.digests.isEmpty)
    }

    // MARK: - Daily AI Team Briefing

    func test_briefingParsingSettingsListsAndGeneration() throws {
        let requests = Requests()
        let model = TeamDigestsModel(requests: requests)

        model.loadBriefing(teamId: 7)
        requests.last("/team/briefing")?.done([
            "code": 1,
            "settings": [
                "enabled": true,
                "folder_ids": [11, 5],
                "hour": 7,
                "timezone": "America/New_York",
                "email_teammates": true,
                "can_edit": true,
            ],
            "briefings": [[
                "id": 31,
                "date": "2026-12-16",
                "title": "Harbor Dispatch Daily Briefing — Dec 16, 2026",
                "summary_html": "<p><strong>Overview:</strong> Big day for shipping &amp; ports.</p><h3>Ports</h3><ul><li>Bridge reopens</li></ul>",
                "sections": [[
                    "folder_id": 5,
                    "folder_title": "Ports",
                    "stories": [[
                        "story_hash": "12:xyz",
                        "feed_id": 12,
                        "feed_title": "Port Wire",
                        "title": "Bridge reopens",
                        "permalink": "https://portwire.example/bridge",
                        "excerpt": "Traffic resumed at dawn.",
                        "published_at": 1765001000,
                    ]],
                ]],
                "story_count": 1,
                "folder_ids": [5],
                "model": "claude-haiku-4-5",
                "created_at": 1765001200,
            ]],
        ])

        XCTAssertEqual(model.briefingSettings?.enabled, true)
        XCTAssertEqual(model.briefingSettings?.folderIds, [5, 11])
        XCTAssertEqual(model.latestBriefing?.storyCount, 1)
        XCTAssertEqual(model.latestBriefing?.sections.first?.stories.first?.title, "Bridge reopens")
        XCTAssertEqual(
            model.latestBriefing?.plainSummary,
            "Overview: Big day for shipping & ports.\n\nPorts\n• Bridge reopens"
        )

        let updated = TeamBriefingSettings(enabled: true, folderIds: [5, 11], hour: 8,
                                           timezone: "UTC", emailTeammates: false, canEdit: true)
        model.saveBriefingSettings(updated)
        let saveReq = try XCTUnwrap(requests.last("/team/briefing/settings"))
        XCTAssertEqual(saveReq.parameters, [
            "team_id": "7",
            "enabled": "1",
            "hour": "8",
            "timezone": "UTC",
            "email_teammates": "0",
        ])
        XCTAssertEqual(saveReq.lists["folder_ids"], ["5", "11"])

        model.generateBriefing(sendEmail: true)
        let genReq = try XCTUnwrap(requests.last("/team/briefing/generate"))
        XCTAssertEqual(genReq.parameters, ["team_id": "7", "send_email": "1"])
        genReq.done([
            "code": 1,
            "briefing": [
                "id": 32,
                "date": "2026-12-17",
                "title": "Harbor Dispatch Daily Briefing — Dec 17, 2026",
                "summary_html": "<p>Quiet morning.</p>",
                "story_count": 0,
            ],
        ])
        XCTAssertEqual(model.latestBriefing?.id, 32)
        XCTAssertEqual(model.briefings.first?.id, 32)
    }

    // MARK: - Weekly Report & Export URLs

    func test_weeklyReportParsingAndExportURLConstruction() throws {
        XCTAssertEqual(
            TeamDigestRules.weeklyReportExportPath(teamId: 5, format: .pdf, days: 7),
            "/team/reports/weekly/export?team_id=5&format=pdf&days=7"
        )
        XCTAssertEqual(
            TeamDigestRules.weeklyReportExportPath(teamId: 5, format: .xlsx, days: 14),
            "/team/reports/weekly/export?team_id=5&format=xlsx&days=14"
        )
        XCTAssertEqual(
            TeamDigestRules.weeklyReportExportPath(teamId: 5, format: .csv, days: 120),
            "/team/reports/weekly/export?team_id=5&format=csv&days=90"
        )
        XCTAssertEqual(
            TeamDigestRules.weeklyReportExportURL(baseURL: "https://newsblur.com/", teamId: 5, format: .pdf, days: 30)?.absoluteString,
            "https://newsblur.com/team/reports/weekly/export?team_id=5&format=pdf&days=30"
        )
        XCTAssertNil(TeamDigestRules.weeklyReportExportURL(baseURL: "  ", teamId: 5, format: .pdf, days: 7))

        let requests = Requests()
        let model = TeamDigestsModel(requests: requests)
        model.loadWeeklyReport(teamId: 5, days: 14)
        let req = try XCTUnwrap(requests.last("/team/reports/weekly"))
        XCTAssertEqual(req.parameters, ["team_id": "5", "days": "14"])
        req.done([
            "code": 1,
            "report": [
                "team_name": "Harbor Dispatch",
                "period_start": "2026-12-02",
                "period_end": "2026-12-16",
                "days": 14,
                "branding": [
                    "white_label": true,
                    "show_newsblur_branding": false,
                    "accent_color": "#2F5D8C",
                    "logo_url": "",
                ],
                "summary": [
                    "folders": 2,
                    "feeds": 8,
                    "teammates": 4,
                    "stories_received": 100,
                    "stories_read": 75,
                    "read_pct": 75.0,
                    "broken_feed_alerts": 1,
                    "digests_sent": 3,
                    "digest_opens": 9,
                    "digest_clicks": 4,
                ],
                "folders": [[
                    "folder_id": 10,
                    "title": "Maritime",
                    "feed_count": 5,
                    "stories_received": 60,
                    "stories_read": 48,
                    "read_pct": 80.0,
                    "read_mode": "shared",
                ]],
                "top_feeds": [[
                    "feed_id": 22,
                    "title": "Maritime Journal",
                    "stories": 35,
                ]],
                "teammates": [[
                    "user_id": 23,
                    "username": "maya",
                    "actions": 12,
                    "claims": 2,
                    "comments": 5,
                    "saves": 3,
                ]],
            ],
        ])

        let report = try XCTUnwrap(model.weeklyReport)
        XCTAssertEqual(report.teamName, "Harbor Dispatch")
        XCTAssertEqual(report.days, 14)
        XCTAssertTrue(report.branding.whiteLabel)
        XCTAssertFalse(report.branding.showNewsBlurBranding)
        XCTAssertEqual(report.summary.readPct, 75.0)
        XCTAssertEqual(report.folders.first?.title, "Maritime")
        XCTAssertEqual(report.topFeeds.first?.stories, 35)
        XCTAssertEqual(report.teammates.first?.username, "maya")
    }

    // MARK: - Per-Folder Publishing

    func test_folderPublishParsingSnippetsValidationSaveAndRotate() throws {
        XCTAssertTrue(TeamDigestRules.publishingPrivacyNote.lowercased().contains("never published"))
        XCTAssertNil(TeamDigestRules.validateFolderPublish(widgetMaxStories: 10, publicPageSlug: "harbor-wire"))
        XCTAssertNotNil(TeamDigestRules.validateFolderPublish(widgetMaxStories: 0))
        XCTAssertNotNil(TeamDigestRules.validateFolderPublish(widgetMaxStories: 51))
        XCTAssertNotNil(TeamDigestRules.validateFolderPublish(widgetMaxStories: 10, publicPageSlug: "Bad Slug!"))

        let requests = Requests()
        let model = TeamDigestsModel(requests: requests)
        model.loadFolderPublishes(teamId: 6)
        let getReq = try XCTUnwrap(requests.last("/team/folders/publish"))
        XCTAssertEqual(getReq.parameters, ["team_id": "6"])

        let pubJSON: [String: Any] = [
            "folder_id": 15,
            "folder_title": "Competitors",
            "public_page_enabled": true,
            "public_page_url": "https://newsblur.com/team/public/tok_page_1",
            "public_page_slug": "",
            "public_page_title": "Competitor Radar",
            "public_page_description": "Curated stories",
            "feed_enabled": true,
            "rss_url": "https://newsblur.com/team/feed/tok_feed_1/rss",
            "json_url": "https://newsblur.com/team/feed/tok_feed_1/json",
            "widget_enabled": true,
            "widget_url": "https://newsblur.com/team/widget/tok_widget_1/",
            "widget_theme": "dark",
            "widget_max_stories": 12,
            "widget_show_summaries": false,
            "iframe_snippet": "<iframe src=\"https://newsblur.com/team/widget/tok_widget_1/\" style=\"width:100%;min-height:480px;border:0;\" loading=\"lazy\"></iframe>",
            "script_snippet": "<script async src=\"https://newsblur.com/team/widget/tok_widget_1/embed.js\"></script>",
            "can_edit": true,
        ]
        getReq.done(["code": 1, "publishes": [pubJSON]])
        let pub = try XCTUnwrap(model.folderPublishes.first)
        XCTAssertEqual(pub.activeSurfaceCount, 3)
        XCTAssertEqual(pub.widgetTheme, .dark)
        XCTAssertEqual(pub.widgetMaxStories, 12)
        XCTAssertFalse(pub.widgetShowSummaries)
        XCTAssertTrue(pub.iframeSnippet?.contains("<iframe") == true)
        XCTAssertTrue(pub.scriptSnippet?.contains("<script") == true)

        var edited = pub
        edited.feedEnabled = false
        edited.widgetTheme = .light
        edited.widgetShowSummaries = true
        model.saveFolderPublish(edited)
        let saveReq = try XCTUnwrap(requests.last("/team/folders/publish"))
        XCTAssertEqual(saveReq.method, "POST")
        XCTAssertEqual(saveReq.parameters["folder_id"], "15")
        XCTAssertEqual(saveReq.parameters["public_page_enabled"], "1")
        XCTAssertEqual(saveReq.parameters["feed_enabled"], "0")
        XCTAssertEqual(saveReq.parameters["widget_enabled"], "1")
        XCTAssertEqual(saveReq.parameters["widget_theme"], "light")
        XCTAssertEqual(saveReq.parameters["widget_max_stories"], "12")
        XCTAssertEqual(saveReq.parameters["widget_show_summaries"], "1")

        model.rotateFolderPublish(folderId: 15, surface: .widget)
        let rotateReq = try XCTUnwrap(requests.last("/team/folders/publish/rotate"))
        XCTAssertEqual(rotateReq.parameters, ["team_id": "6", "folder_id": "15", "surface": "widget"])
        var rotatedJSON = pubJSON
        rotatedJSON["widget_url"] = "https://newsblur.com/team/widget/tok_widget_2/"
        rotateReq.done(["code": 1, "publish": rotatedJSON, "publishes": [rotatedJSON]])
        XCTAssertEqual(model.folderPublishes.first?.widgetUrl, "https://newsblur.com/team/widget/tok_widget_2/")
    }

    // MARK: - Activity Log Sentences (All 7 Step 20 Actions)

    func test_allSevenStep20ActivityLogActionsReadAsExpectedSentences() {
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
            ("branding_changed", ["white_label": false], "maya updated the team branding"),
            ("branding_changed", ["white_label": true], "maya updated the team branding with White Label"),
            ("digest_created", ["name": "Morning Brief"], "maya created the digest Morning Brief"),
            ("digest_changed", ["name": "Morning Brief"], "maya updated the digest Morning Brief"),
            ("digest_deleted", ["name": "Morning Brief"], "maya removed the digest Morning Brief"),
            ("digest_sent", ["name": "Morning Brief"], "maya sent the digest Morning Brief"),
            ("briefing_settings_changed", ["enabled": true], "maya updated the daily team briefing settings"),
            ("briefing_settings_changed", ["enabled": false], "maya turned off the daily team briefing"),
            ("folder_publish_changed", ["folder_title": "Competitors"], "maya updated publishing settings for Competitors"),
            ("folder_publish_changed", [:], "maya updated publishing settings for a folder"),
            ("digest_created", [:], "maya created the digest Untitled"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }
}
