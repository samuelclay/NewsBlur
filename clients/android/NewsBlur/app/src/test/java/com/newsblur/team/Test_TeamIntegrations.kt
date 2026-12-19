package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_TeamIntegrations.kt: unit tests for Step 25 (Integrations, Section 19) Android models,
 * defensive Gson parsers, API key & 8-provider connector validation, SSRF & MS Teams host suffix
 * validation, hook & calendar URL safety, request builders (with retry=false on non-idempotent
 * writes), typed API service mapping, flat-team access, and all 8 Step 25 activity sentences
 * verbatim against web reader_team.js lines 1640-1681.
 *
 * Ways it can fail:
 * - Overview parser drops folder scopes, MCP/CLI snippets, connector config maps, hooks, MS Teams channels, or calendar feeds
 * - Scope normalizer fails to expand implied lower scopes or API key validator allows blank names / >50 keys
 * - Connector validator accepts SSRF/private URLs, misses Google Sheets webhook-vs-OAuth rules, or blocks edits with blank secrets
 * - MS Teams validator accepts lookalike/non-Microsoft hosts or rejects valid Workflows hosts
 * - Automation hook or calendar/external URL helpers accept http://, localhost, private IPs, javascript:, or protocol-relative //
 * - Non-idempotent write requests auto-retry (creating duplicate keys/connectors/tickets/hooks or double-rotating tokens)
 * - API service discards the upstream `push.error` payload on `connector_push_failed` or mis-maps testConnector failures
 * - Any of the 8 Step 25 activity sentences diverges from web reader_team.js lines 1640-1681
 */
class Test_TeamIntegrations {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 600L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-17 21:00:00",
        )

    @Test
    fun test_overviewParsingAndDefensiveFallbacks() {
        val overview =
            TeamIntegrationsOverview.from(
                json(
                    """{"code":1,
                      "can_edit":true,
                      "api_keys":[
                        {"id":10,"name":"Claude MCP Bot","key_prefix":"nb_team_a1b2c3d4",
                         "scopes":["read","triage"],"folder_ids":[5,9],
                         "folders":[{"folder_id":5,"title":"City Hall"},{"folder_id":9,"title":"Transit"}],
                         "enabled":true,"request_count":42,"last_used_at":1790001000,
                         "created_by":"maya","created_at":1790000000,"revoked_at":null}
                      ],
                      "mcp_config":{
                        "mcp_url":"https://newsblur.com/mcp",
                        "api_base_url":"https://newsblur.com/team/api/v1",
                        "trigger_stories_url":"https://newsblur.com/team/integrations/triggers/stories",
                        "mcp_json":"{\"mcpServers\":{\"newsblur-team\":{\"url\":\"https://newsblur.com/mcp\"}}}",
                        "cli_example":"curl -H \"Authorization: Bearer YOUR_TEAM_API_KEY\" \"https://newsblur.com/team/api/v1/stories?limit=20\""
                      },
                      "connectors":[
                        {"id":21,"provider":"linear","provider_label":"Linear","category":"ticketing",
                         "name":"Engineering Linear","config":{"team_id":"lin-team-1"},
                         "credential_hint":"lin_…4321","has_credentials":true,"enabled":true,
                         "push_count":7,"last_pushed_at":1790002000,"last_status":"ok","last_error":"","created_at":1790000500}
                      ],
                      "connector_providers":[
                        {"provider":"linear","label":"Linear","category":"ticketing",
                         "config_fields":[{"key":"team_id","label":"Linear Team ID","placeholder":"UUID","required":true}],
                         "secret_fields":[{"key":"api_key","label":"API Key","placeholder":"lin_api_...","required":true}]}
                      ],
                      "automation_hooks":[
                        {"id":31,"platform":"n8n","event":"focus_story","name":"n8n Focus",
                         "folder_id":5,"folder_title":"City Hall",
                         "target_hint":"https://n8n.example.org/webhook/newsblur",
                         "enabled":true,"trigger_count":14,"last_triggered_at":1790003000,"last_error":"","created_at":1790000600}
                      ],
                      "hook_platforms":[{"value":"zapier","label":"Zapier"},{"value":"n8n","label":"n8n"}],
                      "hook_events":[{"value":"new_story","label":"New story"},{"value":"focus_story","label":"Focus story"}],
                      "calendar_feed":{
                        "https_url":"https://newsblur.com/team/calendar/tok123.ics",
                        "webcal_url":"webcal://newsblur.com/team/calendar/tok123.ics",
                        "schedule_count":2,
                        "folder_feeds":[
                          {"folder_id":5,"title":"City Hall",
                           "https_url":"https://newsblur.com/team/calendar/tok123.ics?folder_id=5",
                           "webcal_url":"webcal://newsblur.com/team/calendar/tok123.ics?folder_id=5"}
                        ]
                      },
                      "ms_teams":{
                        "manifest_url":"/team/integrations/ms_teams/manifest?team_id=4",
                        "channels":[
                          {"id":41,"name":"Security Alerts Teams","address_hint":"prod-12.westus.logic.azure.com/…",
                           "status":"active","channel_label":"#Security"}
                        ]
                      }
                    }""",
                ),
            )
        assertNotNull(overview)
        val data = overview!!
        assertTrue(data.canEdit)

        assertEquals(1, data.apiKeys.size)
        val key = data.apiKeys[0]
        assertEquals("Claude MCP Bot", key.name)
        assertEquals("nb_team_a1b2c3d4", key.keyPrefix)
        assertEquals(listOf("read", "triage"), key.scopes)
        assertEquals("triage", key.highestScope)
        assertEquals(listOf(5L, 9L), key.folderIds)
        assertEquals("City Hall", key.folders[0].title)
        assertEquals(42L, key.requestCount)
        assertEquals("maya", key.createdBy)

        assertNotNull(data.mcpConfig)
        assertEquals("https://newsblur.com/mcp", data.mcpConfig!!.mcpUrl)
        assertEquals("https://newsblur.com/team/integrations/triggers/stories", data.mcpConfig!!.triggerStoriesUrl)

        assertEquals(1, data.connectors.size)
        val conn = data.connectors[0]
        assertEquals("linear", conn.provider)
        assertEquals("lin-team-1", conn.config["team_id"])
        assertEquals("lin_…4321", conn.credentialHint)
        assertTrue(conn.hasCredentials)
        assertEquals(7L, conn.pushCount)
        assertEquals("ok", conn.lastStatus)

        assertEquals(1, data.automationHooks.size)
        val hook = data.automationHooks[0]
        assertEquals("n8n", hook.platform)
        assertEquals("focus_story", hook.event)
        assertEquals(5L, hook.folderId)
        assertEquals(14L, hook.triggerCount)

        assertNotNull(data.calendarFeed)
        assertEquals(2, data.calendarFeed!!.scheduleCount)
        assertEquals("webcal://newsblur.com/team/calendar/tok123.ics", data.calendarFeed!!.webcalUrl)
        assertEquals(1, data.calendarFeed!!.folderFeeds.size)
        assertEquals("City Hall", data.calendarFeed!!.folderFeeds[0].title)

        assertEquals("/team/integrations/ms_teams/manifest?team_id=4", data.msTeams.manifestUrl)
        assertEquals(1, data.msTeams.channels.size)
        assertEquals("#Security", data.msTeams.channels[0].channelLabel)
        assertEquals("active", data.msTeams.channels[0].status)

        // Sparse payload falls back cleanly to all 8 default providers, 4 hook platforms, 5 hook events.
        val sparse = TeamIntegrationsOverview.from(json("""{"code":1,"api_keys":[],"connectors":[]}"""))
        assertNotNull(sparse)
        assertEquals(8, sparse!!.connectorProviders.size)
        assertEquals(4, sparse.hookPlatforms.size)
        assertEquals(5, sparse.hookEvents.size)
        assertNull(sparse.mcpConfig)
        assertNull(sparse.calendarFeed)
        assertNull(TeamIntegrationsOverview.from(json("""{"code":1}""")))
    }

    @Test
    fun test_apiKeyScopesAndValidation() {
        assertEquals(listOf("read"), TeamIntegrationsRules.normalizeScopes(emptyList()))
        assertEquals(listOf("read"), TeamIntegrationsRules.normalizeScopes(listOf("unknown")))
        assertEquals(listOf("read", "triage"), TeamIntegrationsRules.normalizeScopes(listOf("TRIAGE")))
        assertEquals(listOf("read", "triage", "write"), TeamIntegrationsRules.normalizeScopes(listOf("write")))
        assertEquals("write", TeamIntegrationsRules.highestScope(listOf("write")))

        assertTrue(TeamIntegrationsRules.validateApiKey(TeamApiKeyDraft(name = "CI Bot", topScope = "triage")).ok)
        assertEquals(
            TeamIntegrationsRules.ValidationError.API_KEY_NAME_REQUIRED,
            TeamIntegrationsRules.validateApiKey(TeamApiKeyDraft(name = "   ", topScope = "read")).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_API_KEY_SCOPE,
            TeamIntegrationsRules.validateApiKey(TeamApiKeyDraft(name = "CI Bot", topScope = "admin")).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.TOO_MANY_API_KEYS,
            TeamIntegrationsRules.validateApiKey(TeamApiKeyDraft(name = "Key 51", topScope = "read"), existingCount = 50).error,
        )
    }

    @Test
    fun test_connectorValidationAllProvidersSsrfAndEditMode() {
        // Valid Jira create.
        assertTrue(
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "jira",
                    name = "Intel Jira",
                    config = mapOf("site_url" to "https://acme.atlassian.net", "email" to "bot@acme.com", "project_key" to "INTEL"),
                    credentials = mapOf("api_token" to "atlassian_secret"),
                ),
            ).ok,
        )
        // SSRF blocked on Jira site_url & Salesforce instance_url.
        for (badUrl in listOf(
            "https://127.0.0.1",
            "https://localhost",
            "https://169.254.169.254",
            "https://10.0.0.8",
            "https://192.168.1.5",
            "https://172.16.0.1",
            "https://[::1]",
            "https://internal.local",
            "http://acme.atlassian.net",
            "https://user:pass@acme.atlassian.net",
        )) {
            assertEquals(
                "Must block $badUrl on Jira",
                TeamIntegrationsRules.ValidationError.UNSAFE_CONNECTOR_URL,
                TeamIntegrationsRules.validateConnector(
                    TeamConnectorDraft(
                        provider = "jira",
                        name = "Bad Jira",
                        config = mapOf("site_url" to badUrl, "email" to "a@b.com", "project_key" to "INT"),
                        credentials = mapOf("api_token" to "tok"),
                    ),
                ).error,
            )
        }
        assertEquals(
            TeamIntegrationsRules.ValidationError.UNSAFE_CONNECTOR_URL,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "salesforce",
                    name = "Bad SF",
                    config = mapOf("instance_url" to "https://127.0.0.1:8443"),
                    credentials = mapOf("access_token" to "tok"),
                ),
            ).error,
        )

        // Missing required secret on create fails, but blank secret on edit succeeds (preserves sealed credentials).
        assertEquals(
            TeamIntegrationsRules.ValidationError.CONNECTOR_SECRET_REQUIRED,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "trello",
                    name = "Trello Board",
                    config = mapOf("list_id" to "lst_1"),
                    credentials = mapOf("api_key" to "tk"),
                ),
            ).error,
        )
        assertTrue(
            "Editing existing connector with blank secrets must preserve sealed credentials",
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    connectorId = 21L,
                    provider = "trello",
                    name = "Trello Board Updated",
                    config = mapOf("list_id" to "lst_2"),
                    credentials = emptyMap(),
                ),
            ).ok,
        )

        // Google Sheets: accepts webhook_url alone OR access_token + spreadsheet_id; rejects neither or OAuth without spreadsheet_id.
        assertTrue(
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "google_sheets",
                    name = "Leads Sheet",
                    credentials = mapOf("webhook_url" to "https://script.google.com/macros/s/abc/exec"),
                ),
            ).ok,
        )
        assertTrue(
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "google_sheets",
                    name = "OAuth Sheet",
                    config = mapOf("spreadsheet_id" to "1BxiMVs0XRA"),
                    credentials = mapOf("access_token" to "ya29.token"),
                ),
            ).ok,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.GOOGLE_SHEETS_CREDENTIALS_REQUIRED,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(provider = "google_sheets", name = "Empty Sheets"),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.GOOGLE_SHEETS_SPREADSHEET_REQUIRED,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "google_sheets",
                    name = "OAuth Missing ID",
                    credentials = mapOf("access_token" to "ya29.token"),
                ),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.UNSAFE_CONNECTOR_URL,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "google_sheets",
                    name = "SSRF Sheets",
                    credentials = mapOf("webhook_url" to "https://10.20.30.40/hook"),
                ),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.TOO_MANY_CONNECTORS,
            TeamIntegrationsRules.validateConnector(
                TeamConnectorDraft(
                    provider = "hubspot",
                    name = "HubSpot 41",
                    credentials = mapOf("access_token" to "pat-1"),
                ),
                existingCount = 40,
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_CONNECTOR_PROVIDER,
            TeamIntegrationsRules.validateConnector(TeamConnectorDraft(provider = "unknown", name = "Bad")).error,
        )
    }

    @Test
    fun test_msTeamsHostValidationAndManifestFilename() {
        // Valid Power Automate / Logic Apps / Office Workflows hosts.
        for (goodUrl in listOf(
            "https://prod-12.westus.logic.azure.com/workflows/abc/triggers/manual/paths/invoke",
            "https://default1234.environment.api.powerplatform.com:443/powerautomate/automations/direct/workflows/xyz",
            "https://acme.webhook.office.com/webhookb2/1234",
        )) {
            assertTrue("Must accept $goodUrl", TeamIntegrationsRules.isValidMsTeamsWebhookUrl(goodUrl))
            assertTrue(
                TeamIntegrationsRules.validateMsTeamsChannel(TeamMsTeamsChannelDraft(name = "Teams", address = goodUrl)).ok,
            )
        }

        // Rejected hosts: non-Microsoft, lookalike suffix, bare suffix domain, HTTP, loopback.
        for (badUrl in listOf(
            "https://evil.example.org/hook",
            "https://evil-logic.azure.com/workflows/abc",
            "https://logic.azure.com/workflows/abc",
            "https://webhook.office.com/webhookb2/123",
            "https://prod-12.westus.logic.azure.com.evil.org/hook",
            "http://prod-12.westus.logic.azure.com/workflows/abc",
            "https://127.0.0.1/workflows/abc",
            "",
        )) {
            assertFalse("Must reject $badUrl", TeamIntegrationsRules.isValidMsTeamsWebhookUrl(badUrl))
            assertEquals(
                TeamIntegrationsRules.ValidationError.INVALID_MS_TEAMS_URL,
                TeamIntegrationsRules.validateMsTeamsChannel(TeamMsTeamsChannelDraft(name = "Teams", address = badUrl)).error,
            )
        }
        assertEquals(
            TeamIntegrationsRules.ValidationError.MS_TEAMS_NAME_REQUIRED,
            TeamIntegrationsRules.validateMsTeamsChannel(
                TeamMsTeamsChannelDraft(name = "   ", address = "https://prod-12.westus.logic.azure.com/workflows/abc"),
            ).error,
        )

        assertEquals("/team/integrations/ms_teams/manifest?team_id=4", TeamIntegrationsRules.manifestPath(4L))
        assertEquals("harbor-news-desk-ms-teams-manifest.json", TeamIntegrationsRules.manifestFilename("Harbor News Desk!"))
        assertEquals("team-ms-teams-manifest.json", TeamIntegrationsRules.manifestFilename("   "))
    }

    @Test
    fun test_hooksCalendarUrlsFlatTeamAccessAndStoryPushValidation() {
        // Automation hooks validation.
        assertTrue(
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "zapier", event = "new_story", targetUrl = "https://hooks.zapier.com/hooks/catch/1/abc/"),
            ).ok,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_HOOK_URL,
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "n8n", event = "new_story", targetUrl = "https://127.0.0.1/hook"),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_HOOK_URL,
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "ifttt", event = "new_story", targetUrl = "http://maker.ifttt.com/trigger/x"),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_HOOK_PLATFORM,
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "bogus", event = "new_story", targetUrl = "https://hooks.zapier.com/x"),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.INVALID_HOOK_EVENT,
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "zapier", event = "unknown_evt", targetUrl = "https://hooks.zapier.com/x"),
            ).error,
        )
        assertEquals(
            TeamIntegrationsRules.ValidationError.TOO_MANY_HOOKS,
            TeamIntegrationsRules.validateAutomationHook(
                TeamAutomationHookDraft(platform = "zapier", event = "new_story", targetUrl = "https://hooks.zapier.com/x"),
                existingCount = 50,
            ).error,
        )

        // Calendar URL safety.
        assertEquals(
            "webcal://newsblur.com/team/calendar/tok.ics",
            TeamIntegrationsRules.resolveCalendarUrl("webcal://newsblur.com/team/calendar/tok.ics", allowWebcal = true),
        )
        assertNull(TeamIntegrationsRules.resolveCalendarUrl("webcal://newsblur.com/team/calendar/tok.ics", allowWebcal = false))
        assertEquals(
            "https://newsblur.com/team/calendar/tok.ics",
            TeamIntegrationsRules.resolveCalendarUrl("https://newsblur.com/team/calendar/tok.ics", allowWebcal = false),
        )
        assertNull(TeamIntegrationsRules.resolveCalendarUrl("http://newsblur.com/team/calendar/tok.ics"))
        assertNull(TeamIntegrationsRules.resolveCalendarUrl("javascript:alert(1)"))
        assertNull(TeamIntegrationsRules.resolveCalendarUrl("file:///etc/passwd"))
        assertNull(TeamIntegrationsRules.resolveCalendarUrl("//evil.example/a.ics"))

        // External URL safety.
        val resolver: (String) -> String = { path -> "https://newsblur.com$path" }
        assertEquals(
            "https://linear.app/eng/issue/ENG-42",
            TeamIntegrationsRules.resolveExternalUrl("https://linear.app/eng/issue/ENG-42", resolver),
        )
        assertEquals(
            "https://newsblur.com/team/integrations/ms_teams/manifest?team_id=4",
            TeamIntegrationsRules.resolveExternalUrl("/team/integrations/ms_teams/manifest?team_id=4", resolver),
        )
        assertNull(TeamIntegrationsRules.resolveExternalUrl("javascript:alert(1)", resolver))
        assertNull(TeamIntegrationsRules.resolveExternalUrl("//evil.example/phish", resolver))
        assertNull(TeamIntegrationsRules.resolveExternalUrl("intent://evil", resolver))

        // Story push validation.
        assertTrue(TeamIntegrationsRules.validateStoryPush(21L, "123:abcdef").ok)
        assertEquals(TeamIntegrationsRules.ValidationError.PUSH_CONNECTOR_REQUIRED, TeamIntegrationsRules.validateStoryPush(null, "123:abcdef").error)
        assertEquals(TeamIntegrationsRules.ValidationError.PUSH_STORY_REQUIRED, TeamIntegrationsRules.validateStoryPush(21L, "badhash").error)

        // Flat-team principle: Owner and Member on both Team plans see and edit active Integrations.
        for (plan in listOf("team", "team_enterprise")) {
            for (role in listOf("owner", "member")) {
                val activeTeam = TeamPayload(id = 4L, plan = plan, status = "active", role = role)
                assertTrue("$plan / $role must see INTEGRATIONS tab", TeamDialogRules.tabShown("INTEGRATIONS", activeTeam))
                assertTrue("$plan / $role must be able to edit Integrations", TeamIntegrationsRules.canEdit(activeTeam, TeamIntegrationsOverview(canEdit = true)))
            }
        }
        assertFalse(TeamIntegrationsRules.canEdit(TeamPayload(id = 4L, status = "inactive", role = "owner"), TeamIntegrationsOverview(canEdit = true)))
        assertFalse(TeamIntegrationsRules.canEdit(TeamPayload(id = 4L, status = "active", role = "owner"), TeamIntegrationsOverview(canEdit = false)))
    }

    @Test
    fun test_requestBuildersMatchFrozenStep25ContractAndDisableWriteRetries() {
        val ov = TeamIntegrationsRequests.getOverview(4L)
        assertEquals("/team/integrations", ov.path)
        assertFalse(ov.post)
        assertEquals("4", ov.params.toMap()["team_id"])

        val createKey =
            TeamIntegrationsRequests.createApiKey(
                4L,
                TeamApiKeyDraft(name = "  CI   Bot  ", topScope = "triage", folderIds = setOf(9L, 5L)),
            )
        assertEquals("/team/integrations/api_keys/create", createKey.path)
        assertTrue(createKey.post)
        assertFalse("Creating an API key must never auto-retry", createKey.retry)
        assertEquals("CI Bot", createKey.params.first { it.first == "name" }.second)
        assertEquals(listOf("read", "triage"), createKey.params.filter { it.first == "scopes[]" }.map { it.second })
        assertEquals(listOf("5", "9"), createKey.params.filter { it.first == "folder_ids[]" }.map { it.second })

        val revokeKey = TeamIntegrationsRequests.revokeApiKey(4L, 10L)
        assertEquals("/team/integrations/api_keys/revoke", revokeKey.path)
        assertTrue(revokeKey.post)
        assertFalse(revokeKey.retry)
        assertEquals("10", revokeKey.params.toMap()["key_id"])

        val saveConn =
            TeamIntegrationsRequests.saveConnector(
                4L,
                TeamConnectorDraft(
                    connectorId = 21L,
                    provider = "JIRA",
                    name = "  Intel  Jira ",
                    enabled = true,
                    config = mapOf("site_url" to "https://acme.atlassian.net/", "email" to "b@acme.com", "project_key" to "INT"),
                    credentials = mapOf("api_token" to "secret_tok"),
                ),
            )
        assertEquals("/team/integrations/connectors/save", saveConn.path)
        assertTrue(saveConn.post)
        assertFalse(saveConn.retry)
        val scMap = saveConn.params.toMap()
        assertEquals("21", scMap["connector_id"])
        assertEquals("jira", scMap["provider"])
        assertEquals("Intel Jira", scMap["name"])
        assertEquals("1", scMap["enabled"])
        assertEquals("https://acme.atlassian.net", json(scMap["config_json"]!!).get("site_url").asString)
        assertEquals("secret_tok", json(scMap["credentials_json"]!!).get("api_token").asString)

        val delConn = TeamIntegrationsRequests.deleteConnector(4L, 21L)
        assertEquals("/team/integrations/connectors/delete", delConn.path)
        assertFalse(delConn.retry)
        assertEquals("21", delConn.params.toMap()["connector_id"])

        val testConn = TeamIntegrationsRequests.testConnector(4L, 21L)
        assertEquals("/team/integrations/connectors/test", testConn.path)
        assertFalse(testConn.retry)

        val pushReq = TeamIntegrationsRequests.pushStory(4L, 21L, "123:abc", note = "  Follow up  ")
        assertEquals("/team/integrations/connectors/push", pushReq.path)
        assertTrue(pushReq.post)
        assertFalse("Pushing a story must never auto-retry", pushReq.retry)
        val pushMap = pushReq.params.toMap()
        assertEquals("21", pushMap["connector_id"])
        assertEquals("123:abc", pushMap["story_hash"])
        assertEquals("Follow up", pushMap["note"])

        val pushesReq = TeamIntegrationsRequests.getConnectorPushes(4L, storyHash = "123:abc", connectorId = 21L)
        assertEquals("/team/integrations/connectors/pushes", pushesReq.path)
        assertFalse(pushesReq.post)
        assertEquals("123:abc", pushesReq.params.toMap()["story_hash"])
        assertEquals("21", pushesReq.params.toMap()["connector_id"])

        val subHook =
            TeamIntegrationsRequests.subscribeHook(
                4L,
                TeamAutomationHookDraft(
                    platform = "N8N",
                    event = "FOCUS_STORY",
                    targetUrl = "https://n8n.example.org/webhook/1",
                    folderId = 5L,
                    name = "Focus Hook",
                ),
            )
        assertEquals("/team/integrations/hooks/subscribe", subHook.path)
        assertTrue(subHook.post)
        assertFalse(subHook.retry)
        val subMap = subHook.params.toMap()
        assertEquals("n8n", subMap["platform"])
        assertEquals("focus_story", subMap["event"])
        assertEquals("https://n8n.example.org/webhook/1", subMap["target_url"])
        assertEquals("5", subMap["folder_id"])
        assertEquals("Focus Hook", subMap["name"])

        val unsubHook = TeamIntegrationsRequests.unsubscribeHook(4L, 31L)
        assertEquals("/team/integrations/hooks/unsubscribe", unsubHook.path)
        assertFalse(unsubHook.retry)
        assertEquals("31", unsubHook.params.toMap()["hook_id"])

        val msTeams =
            TeamIntegrationsRequests.connectMsTeamsChannel(
                4L,
                TeamMsTeamsChannelDraft(
                    name = "Security Teams",
                    address = "https://prod-12.westus.logic.azure.com/workflows/abc",
                    channelLabel = "#Security",
                ),
            )
        assertEquals("/team/channels/provider", msTeams.path)
        assertTrue(msTeams.post)
        assertFalse(msTeams.retry)
        val msMap = msTeams.params.toMap()
        assertEquals("ms_teams", msMap["kind"])
        assertEquals("Security Teams", msMap["name"])
        assertEquals("https://prod-12.westus.logic.azure.com/workflows/abc", msMap["address"])
        assertEquals("#Security", msMap["channel_label"])

        val manifestReq = TeamIntegrationsRequests.getMsTeamsManifest(4L)
        assertEquals("/team/integrations/ms_teams/manifest", manifestReq.path)
        assertFalse(manifestReq.post)

        val rotateCal = TeamIntegrationsRequests.rotateCalendarToken(4L)
        assertEquals("/team/integrations/calendar/rotate", rotateCal.path)
        assertTrue(rotateCal.post)
        assertFalse("Rotating calendar token must never auto-retry", rotateCal.retry)
    }

    @Test
    fun test_apiServiceMapsSuccessFailuresAndPreservesPushErrorPayload() =
        runBlocking {
            val paths = mutableListOf<String>()
            var failNextPush = false
            val service =
                TeamIntegrationsService { req ->
                    paths += req.path
                    when (req.path) {
                        "/team/integrations" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"can_edit":true,"api_keys":[],"connectors":[],"automation_hooks":[]}"""),
                            )
                        "/team/integrations/api_keys/create" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"raw_key":"nb_team_secret123","api_key":{"id":10,"name":"Bot","key_prefix":"nb_team_secret12","scopes":["read"]},"api_keys":[{"id":10,"name":"Bot","key_prefix":"nb_team_secret12","scopes":["read"]}]}"""),
                            )
                        "/team/integrations/api_keys/revoke" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"api_keys":[]}"""))
                        "/team/integrations/connectors/save" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"connector":{"id":21,"provider":"linear","provider_label":"Linear","name":"Eng","enabled":true},"connectors":[{"id":21,"provider":"linear","provider_label":"Linear","name":"Eng","enabled":true}]}"""),
                            )
                        "/team/integrations/connectors/test" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"ok":false,"status_code":401,"error":"HTTP 401: Unauthorized","connectors":[{"id":21,"provider":"linear","provider_label":"Linear","name":"Eng","last_status":"error","last_error":"HTTP 401: Unauthorized"}]}"""),
                            )
                        "/team/integrations/connectors/push" ->
                            if (!failNextPush) {
                                TeamApi.Answer(
                                    1,
                                    null,
                                    null,
                                    json("""{"code":1,"push":{"id":50,"connector_id":21,"connector_name":"Eng","provider":"linear","story_hash":"123:abc","external_id":"ENG-42","external_url":"https://linear.app/eng/issue/ENG-42","status":"ok"},"pushes":[{"id":50,"connector_id":21,"connector_name":"Eng","provider":"linear","story_hash":"123:abc","external_id":"ENG-42","external_url":"https://linear.app/eng/issue/ENG-42","status":"ok"}]}"""),
                                )
                            } else {
                                TeamApi.Answer(
                                    -1,
                                    "connector_push_failed",
                                    "That integration returned an error.",
                                    json("""{"code":-1,"reason":"connector_push_failed","push":{"id":51,"connector_id":21,"status":"error","error":"HTTP 403: Forbidden"}}"""),
                                )
                            }
                        "/team/integrations/connectors/pushes" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"pushes":[{"id":50,"connector_id":21,"status":"ok","external_id":"ENG-42"}]}"""))
                        "/team/integrations/connectors/delete" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"connectors":[]}"""))
                        "/team/integrations/hooks/subscribe" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"hook":{"id":31,"platform":"zapier","event":"new_story","name":"Zapier"},"hooks":[{"id":31,"platform":"zapier","event":"new_story","name":"Zapier"}]}"""),
                            )
                        "/team/integrations/hooks/unsubscribe" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"hooks":[]}"""))
                        "/team/channels/provider" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"channel_id":41}"""))
                        "/team/integrations/calendar/rotate" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"calendar_feed":{"https_url":"https://newsblur.com/team/calendar/newtok.ics","webcal_url":"webcal://newsblur.com/team/calendar/newtok.ics","schedule_count":1,"folder_feeds":[]}}"""),
                            )
                        else -> TeamApi.Answer(-1, "not_found", "Not found", null)
                    }
                }

            assertTrue(service.getOverview(4L).ok)

            val created = service.createApiKey(4L, TeamApiKeyDraft("Bot", "read"))
            assertTrue(created.ok)
            assertEquals("nb_team_secret123", created.data!!.rawKey)
            assertEquals(1, created.data!!.apiKeys.size)

            assertTrue(service.revokeApiKey(4L, 10L).data!!.isEmpty())

            val saved = service.saveConnector(4L, TeamConnectorDraft(provider = "linear", name = "Eng"))
            assertEquals("Eng", saved.data?.connector?.name)

            // Upstream test failure still maps updated connector list and error message.
            val tested = service.testConnector(4L, 21L)
            assertTrue(tested.ok)
            assertFalse(tested.data!!.ok)
            assertEquals("HTTP 401: Unauthorized", tested.data!!.error)
            assertEquals("error", tested.data!!.connectors.single().lastStatus)

            // Push success.
            val pushed = service.pushStory(4L, 21L, "123:abc", "Note")
            assertTrue(pushed.ok)
            assertEquals("ENG-42", pushed.data!!.push!!.externalId)

            // Push failure preserves failed push object with upstream error.
            failNextPush = true
            val pushFailed = service.pushStory(4L, 21L, "123:abc")
            assertFalse(pushFailed.ok)
            assertEquals("connector_push_failed", pushFailed.reason)
            assertEquals("HTTP 403: Forbidden", pushFailed.data?.push?.error)

            assertEquals(1, service.getConnectorPushes(4L, storyHash = "123:abc").data!!.size)
            assertTrue(service.deleteConnector(4L, 21L).data!!.isEmpty())

            val sub = service.subscribeHook(4L, TeamAutomationHookDraft("zapier", "new_story", "https://hooks.zapier.com/1"))
            assertEquals(1, sub.data!!.hooks.size)
            assertTrue(service.unsubscribeHook(4L, 31L).data!!.isEmpty())

            assertTrue(service.connectMsTeamsChannel(4L, TeamMsTeamsChannelDraft("Teams", "https://prod-1.westus.logic.azure.com/w")).ok)

            val rotated = service.rotateCalendarToken(4L)
            assertTrue(rotated.ok)
            assertEquals("https://newsblur.com/team/calendar/newtok.ics", rotated.data!!.httpsUrl)
            assertEquals(13, paths.size)
        }

    @Test
    fun test_allEightStep25ActivitySentencesMatchWebVerbatim() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        // 1. api_key_created (named & unnamed)
        assertEquals(
            "maya created Team API key Claude MCP Bot",
            say(TeamActivityText.sentence(activityEntry("api_key_created", """{"name":"Claude MCP Bot"}"""), members, "member")),
        )
        assertEquals(
            "maya created a Team API key",
            say(TeamActivityText.sentence(activityEntry("api_key_created", """{}"""), members, "member")),
        )

        // 2. api_key_revoked (named & unnamed)
        assertEquals(
            "maya revoked Team API key Old CI Key",
            say(TeamActivityText.sentence(activityEntry("api_key_revoked", """{"name":"Old CI Key"}"""), members, "member")),
        )
        assertEquals(
            "maya revoked a Team API key",
            say(TeamActivityText.sentence(activityEntry("api_key_revoked", """{}"""), members, "member")),
        )

        // 3. connector_saved (with provider_label, provider fallback, & unnamed)
        assertEquals(
            "maya saved Linear integration Engineering Linear",
            say(
                TeamActivityText.sentence(
                    activityEntry("connector_saved", """{"provider":"linear","provider_label":"Linear","name":"Engineering Linear"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya saved jira integration Intel Jira",
            say(TeamActivityText.sentence(activityEntry("connector_saved", """{"provider":"jira","name":"Intel Jira"}"""), members, "member")),
        )
        assertEquals(
            "maya updated a team integration",
            say(TeamActivityText.sentence(activityEntry("connector_saved", """{}"""), members, "member")),
        )

        // 4. connector_deleted (named & unnamed)
        assertEquals(
            "maya removed Notion integration Research Wiki",
            say(
                TeamActivityText.sentence(
                    activityEntry("connector_deleted", """{"provider":"notion","provider_label":"Notion","name":"Research Wiki"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya removed a team integration",
            say(TeamActivityText.sentence(activityEntry("connector_deleted", """{}"""), members, "member")),
        )

        // 5. story_pushed (named connector & unnamed)
        assertEquals(
            "maya sent a story to Engineering Linear",
            say(TeamActivityText.sentence(activityEntry("story_pushed", """{"connector_name":"Engineering Linear"}"""), members, "member")),
        )
        assertEquals(
            "maya sent a story to an integration",
            say(TeamActivityText.sentence(activityEntry("story_pushed", """{}"""), members, "member")),
        )

        // 6. automation_hook_created (platform & fallback)
        assertEquals(
            "maya added a n8n automation hook",
            say(TeamActivityText.sentence(activityEntry("automation_hook_created", """{"platform":"n8n"}"""), members, "member")),
        )
        assertEquals(
            "maya added a automation automation hook",
            say(TeamActivityText.sentence(activityEntry("automation_hook_created", """{}"""), members, "member")),
        )

        // 7. automation_hook_deleted (platform & fallback)
        assertEquals(
            "maya removed a zapier automation hook",
            say(TeamActivityText.sentence(activityEntry("automation_hook_deleted", """{"platform":"zapier"}"""), members, "member")),
        )
        assertEquals(
            "maya removed a automation automation hook",
            say(TeamActivityText.sentence(activityEntry("automation_hook_deleted", """{}"""), members, "member")),
        )

        // 8. calendar_token_rotated
        assertEquals(
            "maya rotated the on-duty schedule calendar link",
            say(TeamActivityText.sentence(activityEntry("calendar_token_rotated", """{}"""), members, "member")),
        )
    }
}
