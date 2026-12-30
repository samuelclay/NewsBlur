//
//  TeamIntegrationsTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamIntegrationsTests.swift verifies Step 25 ("Integrations", Section 19) on iOS and macOS:
/// overview JSON parsing & team-switch isolation, Team API key scope/folder/one-time rawKey lifecycle
/// and secret hygiene, dynamic 8-provider outbound connector validation & request encoding, story push
/// request encoding & history, Zapier/IFTTT/n8n hook URL validation & CRUD, Microsoft Teams Workflows
/// URL validation & manifest URL resolution, On-Duty .ics/webcal calendar feed URL/rotation parsing,
/// and all 8 Step 25 Activity Log sentences verbatim against media/js/newsblur/reader/reader_team.js.
@MainActor final class TeamIntegrationsTests: XCTestCase {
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

    private func sampleOverviewJSON() -> [String: Any] {
        [
            "code": 1,
            "can_edit": true,
            "api_keys": [[
                "id": 101,
                "name": "CI Reader Bot",
                "key_prefix": "nb_team_ab12cd34",
                "scopes": ["read", "triage"],
                "folder_ids": [12, 18],
                "folders": [
                    ["folder_id": 12, "title": "City Hall"],
                    ["folder_id": 18, "title": "Harbor"],
                ],
                "enabled": true,
                "request_count": 42,
                "last_used_at": 1765100000,
                "created_by": "maya",
                "created_at": 1765000000,
                "revoked_at": NSNull(),
            ]],
            "mcp_config": [
                "mcp_url": "https://newsblur.com/mcp",
                "api_base_url": "https://newsblur.com/team/api/v1",
                "trigger_stories_url": "https://newsblur.com/team/integrations/triggers/stories",
                "mcp_json": "{\"mcpServers\":{\"newsblur-team\":{\"url\":\"https://newsblur.com/mcp\"}}}",
                "cli_example": "curl -H \"Authorization: Bearer YOUR_TEAM_API_KEY\" \"https://newsblur.com/team/api/v1/stories?limit=20\"",
            ],
            "connectors": [[
                "id": 201,
                "provider": "linear",
                "provider_label": "Linear",
                "category": "ticketing",
                "name": "Engineering Linear",
                "config": ["team_id": "lin-team-uuid-1"],
                "credential_hint": "lin_…4321",
                "has_credentials": true,
                "enabled": true,
                "push_count": 7,
                "last_pushed_at": 1765102000,
                "last_status": "ok",
                "last_error": "",
                "created_at": 1765001000,
            ]],
            "connector_providers": [
                [
                    "provider": "jira",
                    "label": "Jira",
                    "category": "ticketing",
                    "config_fields": [
                        ["key": "site_url", "label": "Jira Site URL", "placeholder": "https://your-org.atlassian.net", "required": true],
                        ["key": "email", "label": "Atlassian Email", "placeholder": "bot@company.com", "required": true],
                        ["key": "project_key", "label": "Project Key", "placeholder": "INTEL", "required": true],
                        ["key": "issue_type", "label": "Issue Type", "placeholder": "Task", "required": false],
                    ],
                    "secret_fields": [
                        ["key": "api_token", "label": "API Token", "placeholder": "Atlassian API token", "required": true],
                    ],
                ],
                [
                    "provider": "linear",
                    "label": "Linear",
                    "category": "ticketing",
                    "config_fields": [
                        ["key": "team_id", "label": "Linear Team ID", "placeholder": "UUID of Linear team", "required": true],
                    ],
                    "secret_fields": [
                        ["key": "api_key", "label": "API Key", "placeholder": "lin_api_...", "required": true],
                    ],
                ],
            ],
            "automation_hooks": [[
                "id": 301,
                "platform": "n8n",
                "event": "new_story",
                "name": "Newsroom n8n",
                "folder_id": 12,
                "folder_title": "City Hall",
                "target_hint": "https://n8n.example.org/webhook/news…hook1",
                "enabled": true,
                "trigger_count": 9,
                "last_triggered_at": 1765103000,
                "last_error": "",
                "created_at": 1765002000,
            ]],
            "hook_platforms": [
                ["value": "zapier", "label": "Zapier"],
                ["value": "ifttt", "label": "IFTTT"],
                ["value": "n8n", "label": "n8n"],
                ["value": "custom", "label": "Custom"],
            ],
            "hook_events": [
                ["value": "new_story", "label": "New story"],
                ["value": "focus_story", "label": "Focus story"],
                ["value": "story_claimed", "label": "Story claimed"],
                ["value": "story_flagged", "label": "Story flagged"],
                ["value": "story_saved", "label": "Story saved"],
            ],
            "calendar_feed": [
                "https_url": "https://newsblur.com/team/calendar/tok_old_12345.ics",
                "webcal_url": "webcal://newsblur.com/team/calendar/tok_old_12345.ics",
                "schedule_count": 2,
                "folder_feeds": [[
                    "folder_id": 12,
                    "title": "City Hall",
                    "https_url": "https://newsblur.com/team/calendar/tok_old_12345.ics?folder_id=12",
                    "webcal_url": "webcal://newsblur.com/team/calendar/tok_old_12345.ics?folder_id=12",
                ]],
            ],
            "ms_teams": [
                "channels": [[
                    "id": 401,
                    "name": "Security Alerts Teams",
                    "address_hint": "prod-12.westus.logic.azure.com …voke",
                    "status": "active",
                    "channel_label": "#intel-alerts",
                ]],
                "manifest_url": "/team/integrations/ms_teams/manifest?team_id=4",
            ],
        ]
    }

    // MARK: - Overview JSON Parsing & Team-Switch Stale Isolation

    func test_overviewParsingAndStaleTeamResponseIsolation() throws {
        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)

        model.load(teamId: 4)
        let firstReq = try XCTUnwrap(requests.last("/team/integrations"))
        XCTAssertEqual(firstReq.method, "GET")
        XCTAssertEqual(firstReq.parameters, ["team_id": "4"])
        XCTAssertTrue(model.loading)

        firstReq.done(sampleOverviewJSON())
        XCTAssertFalse(model.loading)
        XCTAssertTrue(model.loaded)
        XCTAssertNil(model.loadError)
        XCTAssertTrue(model.canEdit)

        XCTAssertEqual(model.apiKeys.count, 1)
        XCTAssertEqual(model.apiKeys[0].name, "CI Reader Bot")
        XCTAssertEqual(model.apiKeys[0].keyPrefix, "nb_team_ab12cd34")
        XCTAssertEqual(model.apiKeys[0].scopes, ["read", "triage"])
        XCTAssertEqual(model.apiKeys[0].folderIds, [12, 18])
        XCTAssertEqual(model.apiKeys[0].folders.map(\.title), ["City Hall", "Harbor"])
        XCTAssertEqual(model.apiKeys[0].requestCount, 42)
        XCTAssertEqual(model.apiKeys[0].createdBy, "maya")

        let mcp = try XCTUnwrap(model.mcpConfig)
        XCTAssertEqual(mcp.mcpUrl, "https://newsblur.com/mcp")
        XCTAssertEqual(mcp.apiBaseUrl, "https://newsblur.com/team/api/v1")
        XCTAssertEqual(mcp.triggerStoriesUrl, "https://newsblur.com/team/integrations/triggers/stories")

        XCTAssertEqual(model.connectors.count, 1)
        XCTAssertEqual(model.connectors[0].provider, "linear")
        XCTAssertEqual(model.connectors[0].providerLabel, "Linear")
        XCTAssertEqual(model.connectors[0].config["team_id"], "lin-team-uuid-1")
        XCTAssertEqual(model.connectors[0].credentialHint, "lin_…4321")
        XCTAssertTrue(model.connectors[0].hasCredentials)
        XCTAssertEqual(model.connectors[0].pushCount, 7)

        XCTAssertEqual(model.automationHooks.count, 1)
        XCTAssertEqual(model.automationHooks[0].platform, "n8n")
        XCTAssertEqual(model.automationHooks[0].event, "new_story")
        XCTAssertEqual(model.automationHooks[0].folderId, 12)
        XCTAssertEqual(model.automationHooks[0].folderTitle, "City Hall")

        let cal = try XCTUnwrap(model.calendarFeed)
        XCTAssertEqual(cal.httpsUrl, "https://newsblur.com/team/calendar/tok_old_12345.ics")
        XCTAssertEqual(cal.webcalUrl, "webcal://newsblur.com/team/calendar/tok_old_12345.ics")
        XCTAssertEqual(cal.scheduleCount, 2)
        XCTAssertEqual(cal.folderFeeds.first?.folderId, 12)

        XCTAssertEqual(model.msTeams.channels.count, 1)
        XCTAssertEqual(model.msTeams.channels[0].channelLabel, "#intel-alerts")
        XCTAssertEqual(model.msTeams.manifestUrl, "/team/integrations/ms_teams/manifest?team_id=4")

        // Switching to another team resets all state and drops late responses from the previous team.
        model.load(teamId: 99)
        XCTAssertTrue(model.apiKeys.isEmpty)
        XCTAssertTrue(model.connectors.isEmpty)
        XCTAssertTrue(model.automationHooks.isEmpty)
        XCTAssertNil(model.calendarFeed)
        XCTAssertFalse(model.loaded)
        firstReq.done(sampleOverviewJSON())
        XCTAssertTrue(model.apiKeys.isEmpty, "Late response from team 4 must be ignored after switching to team 99")
    }

    // MARK: - Team API Keys: Scopes, Folder Restrictions & Secret Hygiene

    func test_apiKeyLifecycleScopesFoldersAndSecretHygiene() throws {
        // Scope hierarchy normalization mirrors apps/team/api_keys.py _normalize_scopes.
        XCTAssertEqual(TeamIntegrationsRules.normalizeScopes([]), ["read"])
        XCTAssertEqual(TeamIntegrationsRules.normalizeScopes(["read"]), ["read"])
        XCTAssertEqual(TeamIntegrationsRules.normalizeScopes(["triage"]), ["read", "triage"])
        XCTAssertEqual(TeamIntegrationsRules.normalizeScopes(["write"]), ["read", "triage", "write"])
        XCTAssertEqual(TeamIntegrationsRules.normalizeScopes(["unknown"]), ["read"])

        // Validation guards.
        XCTAssertNotNil(TeamIntegrationsRules.validateAPIKey(name: "   ", scopes: ["read"]))
        XCTAssertNotNil(TeamIntegrationsRules.validateAPIKey(name: String(repeating: "k", count: 81), scopes: ["read"]))
        XCTAssertNotNil(TeamIntegrationsRules.validateAPIKey(name: "Key", scopes: ["admin"]))
        XCTAssertNotNil(TeamIntegrationsRules.validateAPIKey(name: "Key", scopes: ["read"], existingCount: 50))
        XCTAssertNil(TeamIntegrationsRules.validateAPIKey(name: "AI Triage Agent", scopes: ["triage"], existingCount: 1))

        // Request encoding deduplicates & sorts folder_ids and expands scopes.
        let reqDef = TeamIntegrationsRules.createAPIKeyRequest(
            teamId: 4, name: "  CI   Bot ", scopes: ["triage"], folderIds: [18, 12, 18, 0]
        )
        XCTAssertEqual(reqDef.path, "/team/integrations/api_keys/create")
        XCTAssertEqual(reqDef.parameters, ["team_id": "4", "name": "CI Bot"])
        XCTAssertEqual(reqDef.lists["scopes"], ["read", "triage"])
        XCTAssertEqual(reqDef.lists["folder_ids"], ["12", "18"])

        let unscopedReq = TeamIntegrationsRules.createAPIKeyRequest(
            teamId: 4, name: "All Folders Key", scopes: ["write"], folderIds: []
        )
        XCTAssertEqual(unscopedReq.lists["scopes"], ["read", "triage", "write"])
        XCTAssertNil(unscopedReq.lists["folder_ids"])

        // End-to-end model create -> one-time rawKey shown -> cleared on dismiss / sheet close / revoke.
        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        var createdRaw: String?
        model.createAPIKey(name: "Agent Bot", scopes: ["write"], folderIds: [12]) { _, raw, err in
            XCTAssertNil(err)
            createdRaw = raw
        }
        let createReq = try XCTUnwrap(requests.last("/team/integrations/api_keys/create"))
        XCTAssertEqual(createReq.method, "POST")
        XCTAssertEqual(createReq.lists["scopes"], ["read", "triage", "write"])
        XCTAssertEqual(createReq.lists["folder_ids"], ["12"])

        let rawSecret = "nb_team_0123456789abcdef0123456789abcdef0123456789abcdef"
        createReq.done([
            "code": 1,
            "raw_key": rawSecret,
            "api_key": [
                "id": 102,
                "name": "Agent Bot",
                "key_prefix": "nb_team_01234567",
                "scopes": ["read", "triage", "write"],
                "folder_ids": [12],
                "folders": [["folder_id": 12, "title": "City Hall"]],
                "enabled": true,
            ],
            "api_keys": [
                [
                    "id": 102,
                    "name": "Agent Bot",
                    "key_prefix": "nb_team_01234567",
                    "scopes": ["read", "triage", "write"],
                    "folder_ids": [12],
                    "folders": [["folder_id": 12, "title": "City Hall"]],
                    "enabled": true,
                ],
            ],
        ])
        XCTAssertEqual(createdRaw, rawSecret)
        XCTAssertEqual(model.newlyCreatedRawKey, rawSecret)
        XCTAssertEqual(model.newlyCreatedKeyName, "Agent Bot")
        XCTAssertEqual(model.apiKeys.first?.id, 102)
        XCTAssertNotEqual(model.apiKeys.first?.keyPrefix, rawSecret)

        // Revoking the just-created key immediately clears the one-time rawKey from memory.
        model.revokeAPIKey(keyId: 102)
        let revokeReq = try XCTUnwrap(requests.last("/team/integrations/api_keys/revoke"))
        XCTAssertEqual(revokeReq.parameters, ["team_id": "4", "key_id": "102"])
        revokeReq.done(["code": 1, "api_keys": []])
        XCTAssertTrue(model.apiKeys.isEmpty)
        XCTAssertNil(model.newlyCreatedRawKey, "Revoking a newly created key must wipe its transient rawKey")

        // Sheet close also wipes transient rawKey.
        model.createAPIKey(name: "Second Key", scopes: ["read"])
        try XCTUnwrap(requests.last("/team/integrations/api_keys/create")).done([
            "code": 1,
            "raw_key": "nb_team_tempsecret9999999999999999",
            "api_key": ["id": 103, "name": "Second Key", "key_prefix": "nb_team_tempsecr", "scopes": ["read"]],
            "api_keys": [["id": 103, "name": "Second Key", "key_prefix": "nb_team_tempsecr", "scopes": ["read"]]],
        ])
        XCTAssertNotNil(model.newlyCreatedRawKey)
        model.sheetClosed()
        XCTAssertNil(model.newlyCreatedRawKey, "Closing the Integrations sheet must wipe any displayed rawKey")
    }

    // MARK: - Dynamic 8-Provider Connectors Validation, Encoding, Test & Delete

    func test_allEightConnectorsValidationRequestEncodingTestAndDelete() throws {
        // Default fallback catalog covers all 8 frozen providers.
        XCTAssertEqual(
            TeamIntegrationsRules.defaultConnectorProviders.map(\.provider),
            ["jira", "linear", "asana", "trello", "notion", "google_sheets", "salesforce", "hubspot"]
        )

        // Valid drafts for all 8 providers pass validation.
        let validDrafts: [TeamConnectorDraft] = [
            TeamConnectorDraft(
                provider: "jira", name: "Intel Jira",
                config: ["site_url": "https://acme.atlassian.net/", "email": "bot@acme.com", "project_key": "INT", "issue_type": "Task"],
                credentials: ["api_token": "jira_tok_1"]
            ),
            TeamConnectorDraft(
                provider: "linear", name: "Eng Linear",
                config: ["team_id": "lin-uuid-1"],
                credentials: ["api_key": "lin_api_1"]
            ),
            TeamConnectorDraft(
                provider: "asana", name: "Newsroom Asana",
                config: ["project_gid": "120000001"],
                credentials: ["access_token": "asa_pat_1"]
            ),
            TeamConnectorDraft(
                provider: "trello", name: "Beat Trello",
                config: ["list_id": "list_abc"],
                credentials: ["api_key": "tr_key", "token": "tr_tok"]
            ),
            TeamConnectorDraft(
                provider: "notion", name: "Research Notion",
                config: ["database_id": "db_uuid_1", "title_property": "Name"],
                credentials: ["api_token": "secret_ntn_1"]
            ),
            TeamConnectorDraft(
                provider: "google_sheets", name: "Leads Sheet (Webhook)",
                config: [:],
                credentials: ["webhook_url": "https://script.google.com/macros/s/abc/exec"]
            ),
            TeamConnectorDraft(
                provider: "google_sheets", name: "Leads Sheet (OAuth)",
                config: ["spreadsheet_id": "1BxiMVs0XRA", "sheet_name": "Leads"],
                credentials: ["access_token": "ya29.token"]
            ),
            TeamConnectorDraft(
                provider: "salesforce", name: "Sales CRM",
                config: ["instance_url": "https://acme.my.salesforce.com", "object_type": "Case"],
                credentials: ["access_token": "sf_bearer_1"]
            ),
            TeamConnectorDraft(
                provider: "hubspot", name: "HubSpot Notes",
                config: ["association_note": "Competitive Intel"],
                credentials: ["access_token": "pat-na1-abc"]
            ),
        ]
        for draft in validDrafts {
            XCTAssertNil(TeamIntegrationsRules.validateConnector(draft), "Valid \(draft.provider) draft should pass")
        }

        // SSRF / non-HTTPS / private URL rejections on Jira, Salesforce, and Google Sheets.
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "jira", name: "Bad Jira",
            config: ["site_url": "https://127.0.0.1", "email": "a@b.com", "project_key": "INT"],
            credentials: ["api_token": "tok"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "jira", name: "HTTP Jira",
            config: ["site_url": "http://acme.atlassian.net", "email": "a@b.com", "project_key": "INT"],
            credentials: ["api_token": "tok"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "salesforce", name: "Private SF",
            config: ["instance_url": "https://10.0.0.5", "object_type": "Task"],
            credentials: ["access_token": "sf"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "salesforce", name: "Bad Object SF",
            config: ["instance_url": "https://acme.my.salesforce.com", "object_type": "Opportunity"],
            credentials: ["access_token": "sf"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "google_sheets", name: "No Creds Sheets"
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "google_sheets", name: "OAuth Missing Spreadsheet ID",
            credentials: ["access_token": "ya29.abc"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "google_sheets", name: "SSRF Sheets",
            credentials: ["webhook_url": "https://192.168.1.20/exec"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "trello", name: "Missing Second Secret",
            config: ["list_id": "lst1"],
            credentials: ["api_key": "k"]
        )))
        XCTAssertNotNil(TeamIntegrationsRules.validateConnector(TeamConnectorDraft(
            provider: "unknown_vendor", name: "Unknown"
        )))

        // Editing an existing connector preserves server credentials when secret fields are blank.
        let editDraft = TeamConnectorDraft(
            connectorId: 201, provider: "jira", name: "Updated Jira", enabled: false,
            config: ["site_url": "https://acme.atlassian.net/", "email": "bot@acme.com", "project_key": "SEC"],
            credentials: [:]
        )
        XCTAssertNil(TeamIntegrationsRules.validateConnector(editDraft))
        let saveReqDef = TeamIntegrationsRules.saveConnectorRequest(teamId: 4, draft: editDraft)
        XCTAssertEqual(saveReqDef.path, "/team/integrations/connectors/save")
        XCTAssertEqual(saveReqDef.parameters["connector_id"], "201")
        XCTAssertEqual(saveReqDef.parameters["provider"], "jira")
        XCTAssertEqual(saveReqDef.parameters["enabled"], "0")
        XCTAssertEqual(saveReqDef.parameters["credentials_json"], "{}")
        let decodedCfg = try XCTUnwrap(
            JSONSerialization.jsonObject(with: Data(try XCTUnwrap(saveReqDef.parameters["config_json"]).utf8)) as? [String: String]
        )
        XCTAssertEqual(decodedCfg["site_url"], "https://acme.atlassian.net")
        XCTAssertEqual(decodedCfg["project_key"], "SEC")

        // End-to-end model save -> test -> delete.
        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        model.testConnector(connectorId: 201)
        let testReq = try XCTUnwrap(requests.last("/team/integrations/connectors/test"))
        XCTAssertEqual(testReq.parameters, ["team_id": "4", "connector_id": "201"])
        testReq.done([
            "code": 1,
            "ok": true,
            "status_code": 200,
            "external_id": "ENG-99",
            "external_url": "https://linear.app/eng/issue/ENG-99",
            "error": "",
        ])
        XCTAssertEqual(model.lastConnectorTest[201]?.ok, true)
        XCTAssertEqual(model.lastConnectorTest[201]?.externalId, "ENG-99")

        model.deleteConnector(connectorId: 201)
        let delReq = try XCTUnwrap(requests.last("/team/integrations/connectors/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "4", "connector_id": "201"])
        delReq.done(["code": 1, "connectors": []])
        XCTAssertTrue(model.connectors.isEmpty)
        XCTAssertNil(model.lastConnectorTest[201])
    }

    // MARK: - Story Push Validation, Request Encoding & History

    func test_storyPushValidationRequestEncodingAndHistory() throws {
        XCTAssertNotNil(TeamIntegrationsRules.validateStoryPush(connectorId: 0, storyHash: "12:abc"))
        XCTAssertNotNil(TeamIntegrationsRules.validateStoryPush(connectorId: 201, storyHash: "badhash"))
        XCTAssertNotNil(TeamIntegrationsRules.validateStoryPush(connectorId: 201, storyHash: "12:abc", note: String(repeating: "n", count: 1001)))
        XCTAssertNil(TeamIntegrationsRules.validateStoryPush(connectorId: 201, storyHash: "12:abc", note: "Follow up Friday"))

        let pushReqDef = TeamIntegrationsRules.pushStoryRequest(
            teamId: 4, connectorId: 201, storyHash: "12:abc123", note: "  Check impact  "
        )
        XCTAssertEqual(pushReqDef.path, "/team/integrations/connectors/push")
        XCTAssertEqual(pushReqDef.parameters, [
            "team_id": "4",
            "connector_id": "201",
            "story_hash": "12:abc123",
            "note": "Check impact",
        ])

        let listReqDef = TeamIntegrationsRules.connectorPushesRequest(teamId: 4, storyHash: "12:abc123", connectorId: 201)
        XCTAssertEqual(listReqDef.path, "/team/integrations/connectors/pushes")
        XCTAssertEqual(listReqDef.parameters, ["team_id": "4", "story_hash": "12:abc123", "connector_id": "201"])

        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        model.pushStory(connectorId: 201, storyHash: "12:abc123", note: "Urgent")
        let postPush = try XCTUnwrap(requests.last("/team/integrations/connectors/push"))
        XCTAssertEqual(postPush.method, "POST")
        let pushJSON: [String: Any] = [
            "id": 501,
            "connector_id": 201,
            "connector_name": "Engineering Linear",
            "provider": "linear",
            "story_hash": "12:abc123",
            "story_title": "Major Regulatory Filing",
            "story_url": "https://example.org/filing",
            "external_id": "ENG-42",
            "external_url": "https://linear.app/eng/issue/ENG-42",
            "status": "ok",
            "error": "",
            "pushed_by": "maya",
            "created_at": 1765105000,
        ]
        postPush.done(["code": 1, "push": pushJSON, "pushes": [pushJSON]])
        XCTAssertNil(model.pushError)
        XCTAssertEqual(model.lastPush?.externalId, "ENG-42")
        XCTAssertEqual(model.pushes.count, 1)

        // Destination failure returns code -1 with failed push payload & surfaces destination error cleanly.
        model.pushStory(connectorId: 201, storyHash: "12:abc123")
        try XCTUnwrap(requests.last("/team/integrations/connectors/push")).done([
            "code": -1,
            "reason": "connector_push_failed",
            "message": "The destination service rejected that story push.",
            "push": [
                "id": 502,
                "connector_id": 201,
                "connector_name": "Engineering Linear",
                "provider": "linear",
                "story_hash": "12:abc123",
                "status": "error",
                "error": "HTTP 401: Invalid Linear API key",
            ],
        ])
        XCTAssertEqual(model.pushError, "HTTP 401: Invalid Linear API key")
        XCTAssertEqual(model.lastPush?.isOK, false)

        // Load push history for a story.
        model.loadPushes(storyHash: "12:abc123")
        let getPushes = try XCTUnwrap(requests.last("/team/integrations/connectors/pushes"))
        XCTAssertEqual(getPushes.method, "GET")
        XCTAssertEqual(getPushes.parameters, ["team_id": "4", "story_hash": "12:abc123"])
        getPushes.done(["code": 1, "pushes": [pushJSON]])
        XCTAssertEqual(model.pushes.map(\.id), [501])
    }

    // MARK: - Automation Hooks (Zapier / IFTTT / n8n) Validation & CRUD

    func test_automationHooksValidationAndSubscribeUnsubscribe() throws {
        // Valid public HTTPS webhook passes.
        XCTAssertNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "zapier", event: "new_story", name: "Zap", targetUrl: "https://hooks.zapier.com/hooks/catch/123/abc")
        ))
        // Reject HTTP, loopback, RFC1918 private IPs, bare hosts, invalid platform/event, >50 hooks.
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "zapier", event: "new_story", targetUrl: "http://hooks.zapier.com/catch")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "n8n", event: "new_story", targetUrl: "https://127.0.0.1/hook")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "n8n", event: "new_story", targetUrl: "https://localhost/hook")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "n8n", event: "new_story", targetUrl: "https://172.16.0.10/hook")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "n8n", event: "new_story", targetUrl: "https://169.254.169.254/latest/meta-data")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "make", event: "new_story", targetUrl: "https://example.org/hook")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "zapier", event: "bad_event", targetUrl: "https://example.org/hook")
        ))
        XCTAssertNotNil(TeamIntegrationsRules.validateAutomationHook(
            TeamAutomationHookDraft(platform: "zapier", event: "new_story", targetUrl: "https://example.org/hook"),
            existingCount: 50
        ))

        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        model.subscribeHook(TeamAutomationHookDraft(
            platform: "ifttt", event: "focus_story", name: "IFTTT Focus",
            targetUrl: "https://maker.ifttt.com/trigger/nb/with/key/abc", folderId: 12
        ))
        let subReq = try XCTUnwrap(requests.last("/team/integrations/hooks/subscribe"))
        XCTAssertEqual(subReq.parameters, [
            "team_id": "4",
            "platform": "ifttt",
            "event": "focus_story",
            "target_url": "https://maker.ifttt.com/trigger/nb/with/key/abc",
            "folder_id": "12",
            "name": "IFTTT Focus",
        ])
        subReq.done([
            "code": 1,
            "hook": [
                "id": 302,
                "platform": "ifttt",
                "event": "focus_story",
                "name": "IFTTT Focus",
                "folder_id": 12,
                "folder_title": "City Hall",
                "target_hint": "https://maker.ifttt.com/trigger/nb…/abc",
            ],
            "hooks": [
                ["id": 302, "platform": "ifttt", "event": "focus_story", "name": "IFTTT Focus", "folder_id": 12, "folder_title": "City Hall"],
            ],
        ])
        XCTAssertEqual(model.automationHooks.map(\.id), [302])

        model.unsubscribeHook(hookId: 302)
        let unsubReq = try XCTUnwrap(requests.last("/team/integrations/hooks/unsubscribe"))
        XCTAssertEqual(unsubReq.parameters, ["team_id": "4", "hook_id": "302"])
        unsubReq.done(["code": 1, "hooks": []])
        XCTAssertTrue(model.automationHooks.isEmpty)
    }

    // MARK: - Microsoft Teams Workflows URL Validation, Channels & Manifest URL

    func test_msTeamsWebhookValidationChannelCRUDAndManifestURL() throws {
        // Allowed Microsoft Teams Power Automate / Workflows host suffixes.
        XCTAssertTrue(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://prod-12.westus.logic.azure.com/workflows/abc/triggers/manual/paths/invoke"))
        XCTAssertTrue(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://default123.environment.api.powerplatform.com/powerautomate/automations/direct/workflows/1"))
        XCTAssertTrue(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://contoso.webhook.office.com/webhookb2/abc"))

        // Rejected hosts, schemes, ports, userinfo, and bare suffix hosts.
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://evil.example.org/hook"))
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("http://prod-12.westus.logic.azure.com/workflows/abc"))
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://prod-12.westus.logic.azure.com:8443/workflows/abc"))
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://user:pass@prod-12.westus.logic.azure.com/workflows/abc"))
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://.logic.azure.com/workflows/abc"))
        XCTAssertFalse(TeamIntegrationsRules.isValidMSTeamsWebhookURL("https://127.0.0.1/workflows/abc"))

        // Manifest URL resolution.
        let info = TeamMSTeamsInfo(channels: [], manifestUrl: "/team/integrations/ms_teams/manifest?team_id=4")
        XCTAssertEqual(
            TeamIntegrationsRules.msTeamsManifestURL(info: info, teamId: 4, baseURL: "https://newsblur.com/")?.absoluteString,
            "https://newsblur.com/team/integrations/ms_teams/manifest?team_id=4"
        )
        XCTAssertEqual(
            TeamIntegrationsRules.msTeamsManifestURL(info: TeamMSTeamsInfo(), teamId: 4, baseURL: "https://newsblur.com")?.absoluteString,
            "https://newsblur.com/team/integrations/ms_teams/manifest?team_id=4"
        )
        XCTAssertNil(TeamIntegrationsRules.resolveServerURL("javascript:alert(1)", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamIntegrationsRules.resolveServerURL("file:///etc/passwd", baseURL: "https://newsblur.com"))

        // Connect and remove MS Teams channel via model.
        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        model.addMSTeamsChannel(TeamMSTeamsChannelDraft(
            name: "Breaking News Teams",
            address: "https://prod-99.eastus.logic.azure.com/workflows/xyz/triggers/manual/paths/invoke",
            channelLabel: "#breaking"
        ))
        let addReq = try XCTUnwrap(requests.last("/team/channels/provider"))
        XCTAssertEqual(addReq.parameters, [
            "team_id": "4",
            "kind": "ms_teams",
            "name": "Breaking News Teams",
            "address": "https://prod-99.eastus.logic.azure.com/workflows/xyz/triggers/manual/paths/invoke",
            "channel_label": "#breaking",
        ])
        addReq.done([
            "code": 1,
            "channel_id": 402,
            "channels": [
                ["id": 99, "kind": "slack", "name": "#general", "status": "active"],
                [
                    "id": 402,
                    "kind": "ms_teams",
                    "name": "Breaking News Teams",
                    "address_hint": "prod-99.eastus.logic.azure.com …voke",
                    "status": "active",
                    "extra_config": ["channel_label": "#breaking"],
                ],
            ],
        ])
        XCTAssertEqual(model.msTeams.channels.map(\.id), [402])
        XCTAssertEqual(model.msTeams.channels.first?.channelLabel, "#breaking")
        XCTAssertEqual(model.msTeams.manifestUrl, "/team/integrations/ms_teams/manifest?team_id=4",
                       "Manifest URL must be preserved when channel list updates")

        model.removeMSTeamsChannel(channelId: 402)
        let remReq = try XCTUnwrap(requests.last("/team/channels/remove"))
        XCTAssertEqual(remReq.parameters, ["team_id": "4", "channel_id": "402"])
        remReq.done(["code": 1, "channels": []])
        XCTAssertTrue(model.msTeams.channels.isEmpty)
    }

    // MARK: - On-Duty Calendar Feed URLs & Token Rotation

    func test_calendarFeedURLResolutionAndRotation() throws {
        XCTAssertEqual(
            TeamIntegrationsRules.webcalURL(from: "https://newsblur.com/team/calendar/abc.ics"),
            "webcal://newsblur.com/team/calendar/abc.ics"
        )
        XCTAssertEqual(
            TeamIntegrationsRules.resolveCalendarURL("webcal://newsblur.com/team/calendar/abc.ics")?.absoluteString,
            "webcal://newsblur.com/team/calendar/abc.ics"
        )
        XCTAssertEqual(
            TeamIntegrationsRules.resolveCalendarURL("https://newsblur.com/team/calendar/abc.ics")?.absoluteString,
            "https://newsblur.com/team/calendar/abc.ics"
        )
        XCTAssertNil(TeamIntegrationsRules.resolveCalendarURL("javascript:alert(1)"))
        XCTAssertNil(TeamIntegrationsRules.resolveCalendarURL("file:///tmp/a.ics"))
        XCTAssertNil(TeamIntegrationsRules.resolveCalendarURL("   "))

        let requests = Requests()
        let model = TeamIntegrationsModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/integrations")).done(sampleOverviewJSON())

        model.rotateCalendarToken()
        let rotReq = try XCTUnwrap(requests.last("/team/integrations/calendar/rotate"))
        XCTAssertEqual(rotReq.method, "POST")
        XCTAssertEqual(rotReq.parameters, ["team_id": "4"])
        rotReq.done([
            "code": 1,
            "calendar_feed": [
                "https_url": "https://newsblur.com/team/calendar/tok_new_99999.ics",
                "webcal_url": "webcal://newsblur.com/team/calendar/tok_new_99999.ics",
                "schedule_count": 2,
                "folder_feeds": [[
                    "folder_id": 12,
                    "title": "City Hall",
                    "https_url": "https://newsblur.com/team/calendar/tok_new_99999.ics?folder_id=12",
                    "webcal_url": "webcal://newsblur.com/team/calendar/tok_new_99999.ics?folder_id=12",
                ]],
            ],
        ])
        XCTAssertEqual(model.calendarFeed?.httpsUrl, "https://newsblur.com/team/calendar/tok_new_99999.ics")
        XCTAssertEqual(model.calendarFeed?.webcalUrl, "webcal://newsblur.com/team/calendar/tok_new_99999.ics")
        XCTAssertEqual(model.calendarFeed?.folderFeeds.first?.httpsUrl,
                       "https://newsblur.com/team/calendar/tok_new_99999.ics?folder_id=12")
    }

    // MARK: - Activity Log Sentences (All 8 Step 25 Actions, Verbatim Match with Web)

    func test_allEightStep25ActivityLogActionsReadAsExpectedSentences() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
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
            ("api_key_created", ["name": "CI Reader Bot"], "maya created Team API key CI Reader Bot"),
            ("api_key_created", [:], "maya created a Team API key"),
            ("api_key_revoked", ["name": "CI Reader Bot"], "maya revoked Team API key CI Reader Bot"),
            ("api_key_revoked", [:], "maya revoked a Team API key"),
            ("connector_saved", ["provider": "linear", "provider_label": "Linear", "name": "Engineering Linear"],
             "maya saved Linear integration Engineering Linear"),
            ("connector_saved", ["provider": "jira", "name": "Ops Jira"],
             "maya saved jira integration Ops Jira"),
            ("connector_saved", [:], "maya updated a team integration"),
            ("connector_deleted", ["provider": "linear", "provider_label": "Linear", "name": "Engineering Linear"],
             "maya removed Linear integration Engineering Linear"),
            ("connector_deleted", [:], "maya removed a team integration"),
            ("story_pushed", ["connector_name": "Engineering Linear"], "maya sent a story to Engineering Linear"),
            ("story_pushed", [:], "maya sent a story to an integration"),
            ("automation_hook_created", ["platform": "zapier"], "maya added a zapier automation hook"),
            ("automation_hook_created", [:], "maya added a automation automation hook"),
            ("automation_hook_deleted", ["platform": "n8n"], "maya removed a n8n automation hook"),
            ("automation_hook_deleted", [:], "maya removed a automation automation hook"),
            ("calendar_token_rotated", [:], "maya rotated the on-duty schedule calendar link"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }
}
