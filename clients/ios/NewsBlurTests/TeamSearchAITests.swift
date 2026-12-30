//
//  TeamSearchAITests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamSearchAITests.swift verifies Step 22 ("Search and AI", Section 16) on iOS and macOS:
/// shared AI prompt filters, Ask AI across a team folder with citations & shared history,
/// team-cached story translation across 20 languages, unified team archive search & shared saved searches,
/// company/person/topic entity trackers & alias parsing & matches, pooled AI & Listen usage breakdown & formatters,
/// write-only Bring Your Own AI Keys (BYOK), and all 12 Step 22 activity log sentences.
@MainActor final class TeamSearchAITests: XCTestCase {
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

    // MARK: - Shared AI Prompt Filters

    func test_promptFilterValidationParsingAndCRUD() throws {
        // Validation rejects missing folder, blank prompt, and prompts > 500 chars.
        XCTAssertNotNil(TeamSearchAIRules.validatePromptFilter(folderId: nil, prompt: "Focus on transit", classifierType: .focus))
        XCTAssertNotNil(TeamSearchAIRules.validatePromptFilter(folderId: 12, prompt: "   \n ", classifierType: .focus))
        XCTAssertNotNil(TeamSearchAIRules.validatePromptFilter(
            folderId: 12,
            prompt: String(repeating: "a", count: 501),
            classifierType: .hidden
        ))
        XCTAssertNil(TeamSearchAIRules.validatePromptFilter(
            folderId: 12,
            prompt: "Highlight municipal bond issuances and transit grants",
            classifierType: .focus
        ))
        XCTAssertEqual(TeamSearchAIRules.promptFilterTypeLabel(.focus), "Focus")
        XCTAssertEqual(TeamSearchAIRules.promptFilterTypeLabel(.hidden), "Hide")

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadPromptFilters(teamId: 8, folderId: 12)
        let listReq = try XCTUnwrap(requests.last("/team/ai/prompts"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "8", "folder_id": "12"])
        listReq.done([
            "code": 1,
            "can_edit": true,
            "filters": [[
                "id": "6760a1b2c3d4e5f60718293a",
                "folder_id": 12,
                "folder_title": "City Hall",
                "folder_key": "Harbor - City Hall",
                "prompt": "Highlight municipal bond issuances",
                "classifier_type": "focus",
                "include_images": true,
                "created_at": 1765001000,
            ]],
        ])
        XCTAssertEqual(model.promptFilters.count, 1)
        XCTAssertEqual(model.promptFilters[0].folderId, 12)
        XCTAssertEqual(model.promptFilters[0].classifierType, .focus)
        XCTAssertTrue(model.promptFilters[0].includeImages)

        // Invalid prompt blocked client-side before sending.
        var clientErr: String?
        let beforeCount = requests.sent.count
        model.savePromptFilter(folderId: 12, prompt: "   ", classifierType: .hidden) { _, err in clientErr = err }
        XCTAssertNotNil(clientErr)
        XCTAssertEqual(requests.sent.count, beforeCount)

        // Save valid Hide prompt filter.
        var savedFilter: TeamPromptFilter?
        model.savePromptFilter(
            folderId: 12,
            prompt: "  Hide   routine   press releases ",
            classifierType: .hidden,
            includeImages: false
        ) { filter, _ in savedFilter = filter }
        let saveReq = try XCTUnwrap(requests.last("/team/ai/prompts/save"))
        XCTAssertEqual(saveReq.method, "POST")
        XCTAssertEqual(saveReq.parameters, [
            "team_id": "8",
            "folder_id": "12",
            "prompt": "Hide routine press releases",
            "classifier_type": "hidden",
            "include_images": "0",
        ])
        let hideJSON: [String: Any] = [
            "id": "6760a1b2c3d4e5f60718293b",
            "folder_id": 12,
            "folder_title": "City Hall",
            "folder_key": "Harbor - City Hall",
            "prompt": "Hide routine press releases",
            "classifier_type": "hidden",
            "include_images": false,
            "created_at": 1765002000,
        ]
        saveReq.done(["code": 1, "filter": hideJSON, "filters": [hideJSON]])
        XCTAssertEqual(savedFilter?.classifierType, .hidden)
        XCTAssertEqual(model.promptFilters.count, 1)

        // Delete filter.
        model.deletePromptFilter(filterId: "6760a1b2c3d4e5f60718293b")
        let delReq = try XCTUnwrap(requests.last("/team/ai/prompts/delete"))
        XCTAssertEqual(delReq.parameters, [
            "team_id": "8",
            "filter_id": "6760a1b2c3d4e5f60718293b",
        ])
        delReq.done(["code": 1, "filters": []])
        XCTAssertTrue(model.promptFilters.isEmpty)
    }

    // MARK: - Ask AI Across a Team Folder & HTML-to-Plain Extraction

    func test_folderAskValidationCitationsHTMLPlainExtractionAndHistory() throws {
        // Question validation bounds (1...1000).
        XCTAssertNotNil(TeamSearchAIRules.validateAskQuestion(""))
        XCTAssertNotNil(TeamSearchAIRules.validateAskQuestion("   "))
        XCTAssertNotNil(TeamSearchAIRules.validateAskQuestion(String(repeating: "x", count: 1001)))
        XCTAssertNil(TeamSearchAIRules.validateAskQuestion("What happened with ferry funding this week?"))

        // HTML-to-plain extractor decodes entities, strips tags, preserves paragraphs when asked, and truncates cleanly.
        let html = "<p>Based on <strong>2</strong> stories &amp; notes:</p><ul><li>Harbor &quot;Electric&quot; Ferry &#39;Q3&#39;</li><li>Port &#x2014; Cranes</li></ul>"
        let flat = TeamSearchAIRules.extractPlainText(fromHTML: html)
        XCTAssertEqual(flat, "Based on 2 stories & notes: Harbor \"Electric\" Ferry 'Q3' Port — Cranes")
        let para = TeamSearchAIRules.extractPlainText(fromHTML: html, preserveParagraphs: true)
        XCTAssertTrue(para.contains("\n\n"))
        XCTAssertTrue(para.contains("• Harbor \"Electric\" Ferry 'Q3'"))
        let truncated = TeamSearchAIRules.extractPlainText(fromHTML: html, maxChars: 20)
        XCTAssertLessThanOrEqual(truncated.count, 20)
        XCTAssertTrue(truncated.hasSuffix("…"))

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadAskHistory(teamId: 5, folderId: 12)
        let histReq = try XCTUnwrap(requests.last("/team/ai/ask"))
        XCTAssertEqual(histReq.method, "GET")
        XCTAssertEqual(histReq.parameters, ["team_id": "5", "folder_id": "12"])
        histReq.done(["code": 1, "history": []])
        XCTAssertTrue(model.askHistory.isEmpty)

        // Ask AI across folder with 14-day window.
        var returnedEntry: TeamFolderAskEntry?
        model.askFolder(question: "What happened with ferry funding?", folderId: 12, days: 14) { entry, _ in
            returnedEntry = entry
        }
        let runReq = try XCTUnwrap(requests.last("/team/ai/ask/run"))
        XCTAssertEqual(runReq.method, "POST")
        XCTAssertEqual(runReq.parameters, [
            "team_id": "5",
            "question": "What happened with ferry funding?",
            "folder_id": "12",
            "days": "14",
        ])

        let askJSON: [String: Any] = [
            "id": 77,
            "folder_id": 12,
            "folder_title": "City Hall",
            "question": "What happened with ferry funding?",
            "days": 14,
            "answer_html": "<p>The board approved <strong>$40M</strong> for electric ferries [1].</p>",
            "answer_text": "",
            "citations": [[
                "story_hash": "101:ferry1",
                "title": "Harbor Ferry Electrification Grant Approved",
                "feed_title": "City Desk",
                "permalink": "https://example.org/ferry",
                "published_at": 1765001000,
            ]],
            "story_count": 6,
            "model": "claude-haiku-4-5",
            "used_byok": true,
            "asked_by": "rosa",
            "created_at": 1765001500,
        ]
        runReq.done(["code": 1, "ask": askJSON, "history": [askJSON]])

        let entry = try XCTUnwrap(returnedEntry)
        XCTAssertEqual(entry.id, 77)
        XCTAssertTrue(entry.usedByok)
        XCTAssertEqual(entry.storyCount, 6)
        XCTAssertEqual(entry.citations.count, 1)
        XCTAssertEqual(entry.citations[0].storyHash, "101:ferry1")
        XCTAssertEqual(entry.displayAnswer, "The board approved $40M for electric ferries [1].")
        XCTAssertEqual(model.latestAsk?.id, 77)
        XCTAssertEqual(model.askHistory.count, 1)

        // Delete Ask AI entry clears latestAsk and history.
        model.deleteAskEntry(askId: 77)
        let delReq = try XCTUnwrap(requests.last("/team/ai/ask/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "5", "ask_id": "77"])
        delReq.done(["code": 1, "history": []])
        XCTAssertNil(model.latestAsk)
        XCTAssertTrue(model.askHistory.isEmpty)
    }

    // MARK: - Team Story Translation (20 Languages & Team Cache)

    func test_storyTranslationTwentyLanguagesAndCachedVsFreshParsing() throws {
        // Built-in fallback matches server's 20 supported languages.
        XCTAssertEqual(TeamSearchAIRules.supportedLanguages.count, 20)
        XCTAssertEqual(TeamSearchAIRules.languageName(for: "es"), "Spanish")
        XCTAssertEqual(TeamSearchAIRules.languageName(for: "zh-Hans"), "Chinese (Simplified)")

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadTranslations(teamId: 9, storyHash: "101:ferry1")
        let listReq = try XCTUnwrap(requests.last("/team/ai/translate"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "9", "story_hash": "101:ferry1"])
        listReq.done([
            "code": 1,
            "languages": [
                ["code": "en", "name": "English"],
                ["code": "es", "name": "Spanish"],
                ["code": "ja", "name": "Japanese"],
            ],
            "translations": [[
                "id": 3,
                "story_hash": "101:ferry1",
                "feed_id": 101,
                "target_language": "ja",
                "target_language_name": "Japanese",
                "source_language": "en",
                "translated_title": "フェリー電動化補助金が承認",
                "translated_html": "<p>委員会は4000万ドルを承認しました。</p>",
                "model": "claude-haiku-4-5",
                "used_byok": true,
                "translated_by": "marta",
                "created_at": 1765001600,
            ]],
        ])
        XCTAssertEqual(model.translationLanguages.count, 3)
        XCTAssertEqual(model.storyTranslations.count, 1)
        XCTAssertTrue(model.storyTranslations[0].cached)
        XCTAssertEqual(model.storyTranslations[0].translatedPlainBody, "委員会は4000万ドルを承認しました。")

        // First call returns fresh translation (cached = false).
        model.translateStory(storyHash: "101:ferry1", targetLanguage: "es", feedId: 101, force: false)
        let runReq = try XCTUnwrap(requests.last("/team/ai/translate/run"))
        XCTAssertEqual(runReq.method, "POST")
        XCTAssertEqual(runReq.parameters, [
            "team_id": "9",
            "story_hash": "101:ferry1",
            "target_language": "es",
            "feed_id": "101",
            "force": "0",
        ])
        let esJSON: [String: Any] = [
            "id": 4,
            "story_hash": "101:ferry1",
            "feed_id": 101,
            "target_language": "es",
            "target_language_name": "Spanish",
            "source_language": "en",
            "translated_title": "Aprobada subvencion de ferris",
            "translated_html": "<p>La junta aprobo <b>$40M</b>.</p><p>Comienza en Q3.</p>",
            "model": "claude-haiku-4-5",
            "used_byok": true,
            "translated_by": "marta",
            "created_at": 1765001700,
        ]
        runReq.done(["code": 1, "cached": false, "translation": esJSON])
        XCTAssertEqual(model.activeTranslation?.translatedTitle, "Aprobada subvencion de ferris")
        XCTAssertFalse(model.activeTranslation?.cached ?? true)
        XCTAssertEqual(model.activeTranslation?.translatedPlainBody, "La junta aprobo $40M.\n\nComienza en Q3.")
        XCTAssertEqual(model.storyTranslations.count, 2)

        // Second call hits team cache (cached = true) and supports force=1.
        model.translateStory(storyHash: "101:ferry1", targetLanguage: "es", force: true)
        let forceReq = try XCTUnwrap(requests.last("/team/ai/translate/run"))
        XCTAssertEqual(forceReq.parameters["force"], "1")
        forceReq.done(["code": 1, "cached": true, "translation": esJSON])
        XCTAssertTrue(model.activeTranslation?.cached == true)
    }

    // MARK: - Unified Team Archive Search & Shared Saved Searches

    func test_archiveSearchAndSharedSavedSearches() throws {
        XCTAssertTrue(TeamSearchAIRules.archiveSearchPrivacyNote.lowercased().contains("never included"))
        XCTAssertNotNil(TeamSearchAIRules.validateSavedSearch(name: "", query: "quantum"))
        XCTAssertNotNil(TeamSearchAIRules.validateSavedSearch(name: "Quantum Watch", query: "  "))
        XCTAssertNil(TeamSearchAIRules.validateSavedSearch(name: "Quantum Watch", query: "quantum battery"))

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.searchArchive(teamId: 4, query: "quantum battery", folderId: 12, days: 180, includeTranscripts: true)
        let searchReq = try XCTUnwrap(requests.last("/team/search"))
        XCTAssertEqual(searchReq.method, "GET")
        XCTAssertEqual(searchReq.parameters, [
            "team_id": "4",
            "q": "quantum battery",
            "folder_id": "12",
            "days": "180",
            "include_transcripts": "1",
            "limit": "40",
        ])
        searchReq.done([
            "code": 1,
            "query": "quantum battery",
            "folder_id": 12,
            "total_stories": 1,
            "total_transcripts": 1,
            "stories": [[
                "story_hash": "501:qb1",
                "feed_id": 501,
                "feed_title": "City Desk",
                "title": "ACME Launches Quantum Battery",
                "permalink": "https://example.org/qb1",
                "author": "Reporter",
                "snippet": "Acme Labs unveiled a new solid-state pack.",
                "published_at": 1755001000,
            ]],
            "transcripts": [[
                "id": 9,
                "feed_id": 501,
                "feed_title": "Energy Podcast",
                "story_hash": "501:pod77",
                "story_title": "Energy Podcast Ep 77",
                "story_permalink": "https://example.org/pod77",
                "media_kind": "podcast",
                "transcript_text": "Interview on quantum battery costs.",
                "duration_seconds": 600,
                "snippet": "Interview on quantum battery costs.",
                "matched_start": 125.0,
                "matched_timestamp": "02:05",
            ]],
        ])
        let res = try XCTUnwrap(model.searchResult)
        XCTAssertEqual(res.totalStories, 1)
        XCTAssertEqual(res.totalTranscripts, 1)
        XCTAssertEqual(res.stories.first?.storyHash, "501:qb1")
        XCTAssertEqual(res.transcripts.first?.matchedTimestamp, "02:05")

        // Save, list, and delete shared saved search.
        let draft = TeamSavedSearchDraft(
            name: "Quantum Watch",
            query: "quantum battery",
            folderId: 12,
            includeTranscripts: true,
            pinned: true
        )
        model.saveSavedSearch(draft)
        let saveReq = try XCTUnwrap(requests.last("/team/saved_searches/save"))
        XCTAssertEqual(saveReq.parameters, [
            "team_id": "4",
            "name": "Quantum Watch",
            "query": "quantum battery",
            "folder_id": "12",
            "include_transcripts": "1",
            "pinned": "1",
        ])
        let ssJSON: [String: Any] = [
            "id": 15,
            "name": "Quantum Watch",
            "query": "quantum battery",
            "folder_id": 12,
            "folder_title": "City Hall",
            "include_transcripts": true,
            "pinned": true,
            "created_by": "rosa",
            "created_at": 1765001800,
        ]
        saveReq.done(["code": 1, "saved_search": ssJSON, "saved_searches": [ssJSON]])
        XCTAssertEqual(model.savedSearches.count, 1)
        XCTAssertTrue(model.savedSearches[0].pinned)
        XCTAssertEqual(model.savedSearches[0].folderTitle, "City Hall")

        model.deleteSavedSearch(searchId: 15)
        let delReq = try XCTUnwrap(requests.last("/team/saved_searches/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "4", "search_id": "15"])
        delReq.done(["code": 1, "saved_searches": []])
        XCTAssertTrue(model.savedSearches.isEmpty)
    }

    // MARK: - Company, Person & Topic Entity Trackers

    func test_entityTrackerAliasParsingValidationAndMatches() throws {
        // Alias parsing splits on commas/semicolons/newlines, collapses whitespace, deduplicates case-insensitively, caps at 20.
        let parsed = TeamSearchAIRules.parseAliases("ACME, acme; Acme   Labs\nAAPL, , aapl")
        XCTAssertEqual(parsed, ["ACME", "Acme Labs", "AAPL"])

        let manyRaw = (1...25).map { "Alias\($0)" }.joined(separator: ", ")
        XCTAssertEqual(TeamSearchAIRules.parseAliases(manyRaw).count, 20)

        for kind in TeamEntityKind.allCases {
            XCTAssertFalse(TeamSearchAIRules.entityKindLabel(kind).isEmpty)
            XCTAssertFalse(TeamSearchAIRules.entityKindSymbol(kind).isEmpty)
        }
        XCTAssertNotNil(TeamSearchAIRules.validateEntityTracker(name: "  ", kind: .company))
        XCTAssertNil(TeamSearchAIRules.validateEntityTracker(name: "Acme Corp", kind: .company, notes: "Key competitor"))

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadTrackers(teamId: 6, kind: .company)
        let listReq = try XCTUnwrap(requests.last("/team/trackers"))
        XCTAssertEqual(listReq.parameters, ["team_id": "6", "include_counts": "1", "kind": "company"])

        let trackerJSON: [String: Any] = [
            "id": 21,
            "name": "Acme Corp",
            "kind": "company",
            "aliases": ["ACME", "Acme Labs"],
            "notes": "Key rival",
            "folder_id": 12,
            "folder_title": "City Hall",
            "enabled": true,
            "created_by": "rosa",
            "created_at": 1765001900,
            "recent_matches": 3,
        ]
        listReq.done(["code": 1, "trackers": [trackerJSON]])
        XCTAssertEqual(model.trackers.count, 1)
        XCTAssertEqual(model.trackers[0].aliases, ["ACME", "Acme Labs"])
        XCTAssertEqual(model.trackers[0].recentMatches, 3)

        // Save tracker sends normalized aliases.
        let draft = TeamEntityTrackerDraft(
            name: "Acme Corp",
            kind: .company,
            aliasesText: "ACME; acme, Acme Labs",
            notes: "Key rival",
            folderId: 12,
            enabled: true
        )
        model.saveTracker(draft)
        let saveReq = try XCTUnwrap(requests.last("/team/trackers/save"))
        XCTAssertEqual(saveReq.parameters, [
            "team_id": "6",
            "name": "Acme Corp",
            "kind": "company",
            "aliases": "ACME, Acme Labs",
            "notes": "Key rival",
            "folder_id": "12",
            "enabled": "1",
        ])
        saveReq.done(["code": 1, "tracker": trackerJSON, "trackers": [trackerJSON]])

        // Load matches for tracker.
        model.loadTrackerMatches(teamId: 6, trackerId: 21, days: 180)
        let matchReq = try XCTUnwrap(requests.last("/team/trackers/matches"))
        XCTAssertEqual(matchReq.method, "GET")
        XCTAssertEqual(matchReq.parameters, ["team_id": "6", "tracker_id": "21", "days": "180"])
        matchReq.done([
            "code": 1,
            "tracker": trackerJSON,
            "days": 180,
            "match_count": 1,
            "matches": [[
                "story_hash": "501:qb1",
                "feed_id": 501,
                "feed_title": "City Desk",
                "title": "ACME Launches Quantum Battery",
                "permalink": "https://example.org/qb1",
                "matched_term": "ACME",
                "snippet": "ACME unveiled a new solid-state pack.",
                "published_at": 1755001000,
            ]],
        ])
        let matches = try XCTUnwrap(model.trackerMatches)
        XCTAssertEqual(matches.matchCount, 1)
        XCTAssertEqual(matches.matches.first?.matchedTerm, "ACME")

        // Delete tracker.
        model.deleteTracker(trackerId: 21)
        let delReq = try XCTUnwrap(requests.last("/team/trackers/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "6", "tracker_id": "21"])
        delReq.done(["code": 1, "trackers": []])
        XCTAssertTrue(model.trackers.isEmpty)
    }

    // MARK: - Pooled AI & Listen Usage Breakdown & Formatters

    func test_pooledUsageParsingAndDurationTokenUSDFormatters() throws {
        // Duration formatting mirrors usage_breakdown._format_hours_minutes.
        XCTAssertEqual(TeamSearchAIRules.formatDuration(0), "0m")
        XCTAssertEqual(TeamSearchAIRules.formatDuration(-30), "0m")
        XCTAssertEqual(TeamSearchAIRules.formatDuration(2400), "40m")
        XCTAssertEqual(TeamSearchAIRules.formatDuration(5400), "1h 30m")
        XCTAssertEqual(TeamSearchAIRules.formatDuration(36000), "10h 0m")

        // Token formatting.
        XCTAssertEqual(TeamSearchAIRules.formatTokens(0), "0")
        XCTAssertEqual(TeamSearchAIRules.formatTokens(850), "850")
        XCTAssertEqual(TeamSearchAIRules.formatTokens(1000), "1K")
        XCTAssertEqual(TeamSearchAIRules.formatTokens(1300), "1.3K")
        XCTAssertEqual(TeamSearchAIRules.formatTokens(2_500_000), "2.5M")

        // USD formatting preserves micro-spend below $0.01.
        XCTAssertEqual(TeamSearchAIRules.formatUSD(0), "$0.00")
        XCTAssertEqual(TeamSearchAIRules.formatUSD(0.0025), "$0.0025")
        XCTAssertEqual(TeamSearchAIRules.formatUSD(1.45), "$1.45")

        // Percentage formatting.
        XCTAssertEqual(TeamSearchAIRules.formatPercentage(0), "0%")
        XCTAssertEqual(TeamSearchAIRules.formatPercentage(66.7), "66.7%")
        XCTAssertEqual(TeamSearchAIRules.formatPercentage(100), "100%")

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadUsage(teamId: 7, days: 30)
        let req = try XCTUnwrap(requests.last("/team/usage"))
        XCTAssertEqual(req.method, "GET")
        XCTAssertEqual(req.parameters, ["team_id": "7", "days": "30"])
        req.done([
            "code": 1,
            "usage": [
                "days": 30,
                "byok_active": true,
                "byok_providers": ["anthropic"],
                "ai": [
                    "daily_limit": 200,
                    "today_used": 3,
                    "window_requests": 14,
                    "window_transcriptions": 2,
                    "window_tokens": 1300,
                    "window_cost_usd": 0.0025,
                    "credits": ["included": 5000, "used": 120, "remaining": 4880, "is_paused": false],
                    "by_feature": [[
                        "feature": "team_ask",
                        "calls": 3,
                        "tokens": 1300,
                        "cost_usd": 0.0025,
                    ]],
                    "teammates": [[
                        "user_id": 10,
                        "username": "marta",
                        "ask_ai_requests": 2,
                        "ask_ai_today": 2,
                        "transcriptions": 0,
                        "transcription_minutes": 0.0,
                        "llm_calls": 1,
                        "tokens": 1300,
                        "cost_usd": 0.0025,
                        "share_pct": 66.7,
                    ]],
                ],
                "listen": [
                    "weekly_allowance_seconds": 36000,
                    "weekly_allowance_label": "10h 0m",
                    "weekly_used_seconds": 2400,
                    "weekly_used_label": "40m",
                    "weekly_remaining_seconds": 33600,
                    "weekly_remaining_label": "9h 20m",
                    "weekly_pct": 6.7,
                    "window_fresh_seconds": 2400,
                    "window_cached_seconds": 300,
                    "window_total_label": "45m",
                    "teammates": [[
                        "user_id": 1,
                        "username": "owner",
                        "stories": 2,
                        "fresh_seconds": 1800,
                        "cached_seconds": 300,
                        "total_seconds": 2100,
                        "total_label": "35m",
                        "fresh_label": "30m",
                        "week_fresh_seconds": 1800,
                        "share_pct": 77.8,
                    ]],
                ],
            ],
        ])

        let usage = try XCTUnwrap(model.usage)
        XCTAssertEqual(usage.days, 30)
        XCTAssertTrue(usage.byokActive)
        XCTAssertEqual(usage.byokProviders, ["anthropic"])
        XCTAssertEqual(usage.ai.windowRequests, 14)
        XCTAssertEqual(usage.ai.windowTokens, 1300)
        XCTAssertEqual(usage.ai.credits.remaining, 4880)
        XCTAssertEqual(usage.ai.byFeature.first?.feature, "team_ask")
        XCTAssertEqual(usage.ai.teammates.first?.username, "marta")
        XCTAssertEqual(usage.listen.weeklyUsedLabel, "40m")
        XCTAssertEqual(usage.listen.weeklyAllowanceLabel, "10h 0m")
        XCTAssertEqual(usage.listen.windowCachedSeconds, 300)
        XCTAssertEqual(usage.listen.teammates.first?.freshLabel, "30m")
    }

    // MARK: - Bring Your Own AI Key (BYOK, Write-Only)

    func test_byokKeyValidationWriteOnlyRequestsTestAndDelete() throws {
        XCTAssertTrue(TeamSearchAIRules.byokPrivacyNote.lowercased().contains("write-only"))

        // Masking matches server mask_key_hint.
        XCTAssertEqual(TeamSearchAIRules.maskKeyHint("short"), "••••")
        XCTAssertEqual(TeamSearchAIRules.maskKeyHint("sk-ant-api03-SUPERSECRETKEY1234567890"), "sk-ant...7890")

        // Validation enforces required key on create, allows empty key when updating existing metadata, blocks short/whitespace keys.
        XCTAssertNotNil(TeamSearchAIRules.validateAIKey(provider: .anthropic, apiKey: "", isUpdatingExisting: false))
        XCTAssertNil(TeamSearchAIRules.validateAIKey(provider: .anthropic, apiKey: "", isUpdatingExisting: true))
        XCTAssertNotNil(TeamSearchAIRules.validateAIKey(provider: .anthropic, apiKey: "short123", isUpdatingExisting: false))
        XCTAssertNotNil(TeamSearchAIRules.validateAIKey(provider: .openai, apiKey: "sk-key with spaces 12345", isUpdatingExisting: false))
        XCTAssertNil(TeamSearchAIRules.validateAIKey(provider: .anthropic, apiKey: "sk-ant-api03-1234567890abcdef", isUpdatingExisting: false))

        let requests = Requests()
        let model = TeamSearchAIModel(requests: requests)

        model.loadAIKeys(teamId: 11)
        let listReq = try XCTUnwrap(requests.last("/team/ai/keys"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "11"])
        listReq.done([
            "code": 1,
            "ai_keys": [
                "available": true,
                "can_edit": true,
                "providers": [
                    ["provider": "anthropic", "display_name": "Anthropic", "default_model": "claude-haiku-4-5"],
                    ["provider": "openai", "display_name": "OpenAI", "default_model": "gpt-4o-mini"],
                    ["provider": "google", "display_name": "Google Gemini", "default_model": "gemini-2.0-flash"],
                    ["provider": "xai", "display_name": "xAI", "default_model": "grok-3-mini"],
                ],
                "keys": [],
            ],
        ])
        XCTAssertEqual(model.aiKeys?.providers.count, 4)
        XCTAssertTrue(model.aiKeys?.keys.isEmpty == true)

        // Save new Anthropic key.
        model.saveAIKey(
            provider: .anthropic,
            apiKey: "sk-ant-api03-SUPERSECRETKEY1234567890",
            label: "Team Anthropic",
            enabled: true,
            isDefault: true,
            isUpdatingExisting: false
        )
        let saveReq = try XCTUnwrap(requests.last("/team/ai/keys/save"))
        XCTAssertEqual(saveReq.parameters["provider"], "anthropic")
        XCTAssertEqual(saveReq.parameters["api_key"], "sk-ant-api03-SUPERSECRETKEY1234567890")
        XCTAssertEqual(saveReq.parameters["is_default"], "1")

        let keyJSON: [String: Any] = [
            "id": 5,
            "provider": "anthropic",
            "provider_name": "Anthropic",
            "key_hint": "sk-ant...7890",
            "label": "Team Anthropic",
            "enabled": true,
            "is_default": true,
            "last_tested_at": NSNull(),
            "last_test_ok": NSNull(),
            "last_test_error": "",
            "updated_by": "marta",
            "updated_at": 1765002100,
        ]
        saveReq.done([
            "code": 1,
            "key": keyJSON,
            "ai_keys": ["available": true, "can_edit": true, "keys": [keyJSON]],
        ])
        let stored = try XCTUnwrap(model.aiKeys?.key(for: .anthropic))
        XCTAssertEqual(stored.keyHint, "sk-ant...7890")
        XCTAssertNil(stored.lastTestOk)
        XCTAssertTrue(stored.isDefault)

        // Write-only metadata update omits api_key completely so server preserves sealed key.
        model.saveAIKey(
            provider: .anthropic,
            apiKey: "",
            label: "Primary Claude Key",
            enabled: true,
            isDefault: true,
            isUpdatingExisting: true
        )
        let updateReq = try XCTUnwrap(requests.last("/team/ai/keys/save"))
        XCTAssertNil(updateReq.parameters["api_key"])
        XCTAssertEqual(updateReq.parameters["label"], "Primary Claude Key")

        // Test key transitions lastTestOk to true.
        model.testAIKey(provider: .anthropic)
        let testReq = try XCTUnwrap(requests.last("/team/ai/keys/test"))
        XCTAssertEqual(testReq.parameters, ["team_id": "11", "provider": "anthropic"])
        var testedJSON = keyJSON
        testedJSON["last_test_ok"] = true
        testedJSON["last_tested_at"] = 1765002200
        testReq.done([
            "code": 1,
            "key": testedJSON,
            "ai_keys": ["available": true, "can_edit": true, "keys": [testedJSON]],
        ])
        XCTAssertEqual(model.lastTestedKey?.lastTestOk, true)
        XCTAssertEqual(model.aiKeys?.key(for: .anthropic)?.lastTestOk, true)

        // Delete key removes it cleanly.
        model.deleteAIKey(provider: .anthropic)
        let delReq = try XCTUnwrap(requests.last("/team/ai/keys/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "11", "provider": "anthropic"])
        delReq.done(["code": 1, "ai_keys": ["available": true, "can_edit": true, "keys": []]])
        XCTAssertNil(model.aiKeys?.key(for: .anthropic))
    }

    // MARK: - Activity Log Sentences (All 12 Step 22 Actions)

    func test_allTwelveStep22ActivityLogActionsReadAsExpectedSentences() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "rosa") -> String {
            let entry = TeamActivityEntry(json: [
                "id": 1,
                "action": action,
                "actor": actor as Any,
                "actor_id": 23,
                "details": details,
                "date": "2026-12-17 12:00:00.000000",
            ])!
            return TeamActivityLog.sentence(entry, members: [], viewerRole: "member").text
        }

        let fallback = say("unknown_action_xyz", [:])

        let cases: [(String, [String: Any], String)] = [
            ("ai_prompt_filter_saved", ["folder_title": "City Hall", "classifier_type": "focus"], "rosa added an AI focus filter on City Hall"),
            ("ai_prompt_filter_saved", ["folder_title": "Competitors", "classifier_type": "hidden"], "rosa added an AI hide filter on Competitors"),
            ("ai_prompt_filter_saved", [:], "rosa added an AI focus filter on a team folder"),
            ("ai_prompt_filter_deleted", ["folder_title": "City Hall"], "rosa removed an AI prompt filter from City Hall"),
            ("ai_prompt_filter_deleted", [:], "rosa removed an AI prompt filter from a team folder"),
            ("team_folder_asked", ["folder_title": "City Hall"], "rosa asked AI about City Hall"),
            ("team_folder_asked", [:], "rosa asked AI about the team"),
            ("story_translated", ["story_title": "Harbor Ferry Grant", "target_language": "es", "target_language_name": "Spanish"], "rosa translated Harbor Ferry Grant to Spanish"),
            ("story_translated", ["story_title": "Harbor Ferry Grant", "target_language": "fr"], "rosa translated Harbor Ferry Grant to fr"),
            ("story_translated", [:], "rosa translated a story to another language"),
            ("saved_search_created", ["name": "Quantum Watch"], "rosa saved the team search Quantum Watch"),
            ("saved_search_created", [:], "rosa saved the team search Untitled"),
            ("saved_search_changed", ["name": "Quantum Watch"], "rosa updated the team search Quantum Watch"),
            ("saved_search_deleted", ["name": "Quantum Watch"], "rosa removed the team search Quantum Watch"),
            ("entity_tracker_created", ["name": "Acme Corp"], "rosa started tracking Acme Corp"),
            ("entity_tracker_created", [:], "rosa started tracking an entity"),
            ("entity_tracker_changed", ["name": "Acme Corp"], "rosa updated tracker Acme Corp"),
            ("entity_tracker_deleted", ["name": "Acme Corp"], "rosa stopped tracking Acme Corp"),
            ("ai_key_saved", ["provider": "anthropic", "provider_name": "Anthropic"], "rosa saved a custom Anthropic AI key"),
            ("ai_key_saved", ["provider": "xai"], "rosa saved a custom xai AI key"),
            ("ai_key_saved", [:], "rosa saved a custom AI AI key"),
            ("ai_key_removed", ["provider": "anthropic", "provider_name": "Anthropic"], "rosa removed the custom Anthropic AI key"),
            ("ai_key_removed", [:], "rosa removed the custom AI AI key"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }
}
