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
 * Test_TeamAdminSecurity.kt: unit tests for Step 23 (Admin and security, Section 17) Android
 * models, defensive JSON parsers, validation & Enterprise gating rules (TeamAdminSecurityRules),
 * request/URL builders (TeamAdminSecurityRequests + TeamDialogRequests.invite preselections),
 * typed API service (TeamAdminSecurityService), flat-team tab visibility, and all 13 Step 23
 * activity log sentences.
 *
 * Ways it can fail:
 * - Invite preselections drop `folder_ids[]` / `group_ids[]` or break existing invite params when empty
 * - Saving a group omits `members_present=1` / `folders_present=1` (preventing clearing members/folders) or auto-retries create
 * - Creating a workspace auto-retries, drops any of the 4 ID arrays, or crashes on malformed workspace hex color
 * - Usage dashboard mishandles `days` clamping or negative counts/percentages
 * - OIDC validator accepts invalid domains/tenants/providers or leaves tenant_id on Google/Off requests
 * - TOTP 2FA start/confirm/disable auto-retries (regenerating secrets or tripping replay guard) or rejects spaced codes / recovery codes
 * - Enterprise gating enables compliance on non-Enterprise or inactive teams, or hides GROUPS/USAGE/SECURITY from non-owners
 * - SIEM validator accepts `http://` or private/localhost URLs, or sends blank `auth_token` overwriting the sealed token
 * - IP allowlist parser accepts invalid IPv4/IPv6 CIDRs, hostnames, >100 entries, or blocks clearing the list
 * - Retention validator accepts <30 or >3650 days, or fails to encode Forever (`null`) as empty string
 * - Any of the 13 Step 23 activity sentences diverges from web reader_team.js or falls through to generic fallback
 */
class Test_TeamAdminSecurity {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 400L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-17 10:15:00",
        )

    @Test
    fun test_invitePreselectionsEncodingAndBackwardCompatibility() {
        val team = TeamPayload(id = 4L, name = "Harbor", plan = "team", status = "active", role = "member")

        // Empty preselections keep exact legacy parameter list.
        val plain = TeamDialogRequests.invite(team, "a@example.com", "member")
        assertEquals("/team/invite", plain.path)
        assertTrue(plain.post)
        assertFalse(plain.params.any { it.first == "folder_ids[]" || it.first == "group_ids[]" })

        // Preselected folders and groups encode sorted distinct positive IDs under folder_ids[] and group_ids[].
        val preselected =
            TeamAdminSecurityRequests.inviteWithPreselections(
                team = team,
                emails = "  new@example.com, second@example.com ",
                folderIds = listOf(22L, 10L, 10L, 0L, -3L),
                groupIds = listOf(7L, 3L, 7L, -1L),
            )
        assertEquals("/team/invite", preselected.path)
        assertEquals("member", preselected.params.toMap()["role"])
        assertEquals("new@example.com, second@example.com", preselected.params.toMap()["emails"])
        assertEquals(listOf("10", "22"), preselected.params.filter { it.first == "folder_ids[]" }.map { it.second })
        assertEquals(listOf("3", "7"), preselected.params.filter { it.first == "group_ids[]" }.map { it.second })
    }

    @Test
    fun test_groupsParsingValidationIdpSyncAndRequests() {
        val payload =
            TeamGroupsPayload.from(
                json(
                    """{"code":1,"idp_sync_eligible":true,"can_edit":true,"groups":[
                      {"id":11,"name":"Policy Desk","description":"Regulatory beats","external_id":"grp-policy",
                       "synced_from_idp":true,
                       "member_ids":[23,24],
                       "members":[{"user_id":23,"username":"maya"},{"user_id":24,"username":"devon"}],
                       "folder_ids":[100],
                       "folders":[{"folder_id":100,"title":"Policy"}],
                       "created_at":1780050000}
                    ]}""",
                ),
            )
        assertNotNull(payload)
        assertTrue(payload!!.idpSyncEligible)
        assertTrue(payload.canEdit)
        assertEquals(1, payload.groups.size)
        val grp = payload.groups.single()
        assertEquals("Policy Desk", grp.name)
        assertTrue(grp.syncedFromIdp)
        assertEquals("grp-policy", grp.externalId)
        assertEquals(listOf(23L, 24L), grp.memberIds)
        assertEquals(listOf("maya", "devon"), grp.members.map { it.username })
        assertEquals(listOf(100L), grp.folderIds)
        assertEquals("Policy", grp.folders.single().title)

        // Validation.
        assertTrue(TeamAdminSecurityRules.validateGroup(TeamGroupDraft(name = "Policy Desk")).ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.GROUP_NAME_REQUIRED,
            TeamAdminSecurityRules.validateGroup(TeamGroupDraft(name = "   ")).error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.GROUP_NAME_TOO_LONG,
            TeamAdminSecurityRules.validateGroup(TeamGroupDraft(name = "g".repeat(81))).error,
        )

        // IdP sync JSON validation.
        assertTrue(TeamAdminSecurityRules.validateIdpSyncJson("""[{"external_id":"1","name":"Editors","members":[]}]""").ok)
        assertTrue(TeamAdminSecurityRules.validateIdpSyncJson("[]").ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IDP_SYNC_JSON_INVALID,
            TeamAdminSecurityRules.validateIdpSyncJson("""{"not":"an array"}""").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IDP_SYNC_JSON_INVALID,
            TeamAdminSecurityRules.validateIdpSyncJson("not json").error,
        )

        // Requests: create never auto-retries; edit is idempotent; members_present & folders_present always sent.
        val createReq =
            TeamAdminSecurityRequests.saveGroup(
                4L,
                TeamGroupDraft(name = "  Policy   Desk ", description = "Beats", memberIds = setOf(24L, 23L), folderIds = setOf(100L)),
            )
        assertEquals("/team/groups/save", createReq.path)
        assertTrue(createReq.post)
        assertFalse("Creating a group must never auto-retry", createReq.retry)
        assertTrue(("name" to "Policy Desk") in createReq.params)
        assertTrue(("members_present" to "1") in createReq.params)
        assertTrue(("folders_present" to "1") in createReq.params)
        assertEquals(listOf("23", "24"), createReq.params.filter { it.first == "member_ids[]" }.map { it.second })
        assertEquals(listOf("100"), createReq.params.filter { it.first == "folder_ids[]" }.map { it.second })

        val clearReq = TeamAdminSecurityRequests.saveGroup(4L, TeamGroupDraft(groupId = 11L, name = "Policy Desk"))
        assertTrue("Updating an existing group is idempotent", clearReq.retry)
        assertTrue(("group_id" to "11") in clearReq.params)
        assertTrue(("members_present" to "1") in clearReq.params)
        assertTrue(("folders_present" to "1") in clearReq.params)
        assertFalse(clearReq.params.any { it.first == "member_ids[]" || it.first == "folder_ids[]" })

        val deleteReq = TeamAdminSecurityRequests.deleteGroup(4L, 11L)
        assertEquals("/team/groups/delete", deleteReq.path)
        assertTrue(("group_id" to "11") in deleteReq.params)

        val syncReq = TeamAdminSecurityRequests.syncIdpGroups(4L, """[{"external_id":"g1","name":"Editors"}]""")
        assertEquals("/team/groups/idp_sync", syncReq.path)
        assertFalse(syncReq.retry)
        assertTrue(syncReq.params.any { it.first == "groups_json" })

        val syncRes =
            TeamIdpGroupSyncResult.from(
                json("""{"code":1,"synced_count":2,"removed_count":1,"idp_sync_eligible":true,"can_edit":true,"groups":[]}"""),
            )
        assertNotNull(syncRes)
        assertEquals(2, syncRes!!.syncedCount)
        assertEquals(1, syncRes.removedCount)
    }

    @Test
    fun test_workspacesParsingColorValidationAndRequests() {
        val payload =
            TeamWorkspacesPayload.from(
                json(
                    """{"code":1,"can_edit":true,"workspaces":[
                      {"id":3,"name":"Acme Monitoring","client_name":"Acme Corp","description":"Daily briefs",
                       "color":"#2b6cb0",
                       "folder_ids":[10,11],"folders":[{"folder_id":10,"title":"Press"},{"folder_id":11,"title":"Competitors"}],
                       "channel_ids":[5],"channels":[{"channel_id":5,"name":"#acme-alerts"}],
                       "member_ids":[23],"members":[{"user_id":23,"username":"maya"}],
                       "group_ids":[11],"groups":[{"group_id":11,"name":"Policy Desk"}],
                       "created_at":1780060000}
                    ]}""",
                ),
            )
        assertNotNull(payload)
        assertEquals(1, payload!!.workspaces.size)
        val ws = payload.workspaces.single()
        assertEquals("Acme Monitoring", ws.name)
        assertEquals("Acme Corp", ws.clientName)
        assertEquals("#2B6CB0", ws.color)
        assertEquals(listOf(10L, 11L), ws.folderIds)
        assertEquals(listOf(5L), ws.channelIds)
        assertEquals(listOf(23L), ws.memberIds)
        assertEquals(listOf(11L), ws.groupIds)

        // Pure JVM color parsing (zero android.graphics.Color dependency).
        assertEquals(0xFF2B6CB0.toInt(), TeamAdminSecurityRules.parseWorkspaceColor("#2b6cb0", 0xFF000000.toInt()))
        assertEquals(0xFF112233.toInt(), TeamAdminSecurityRules.parseWorkspaceColor("bad-hex", 0xFF112233.toInt()))
        assertEquals(TeamAdminSecurityRules.DEFAULT_WORKSPACE_COLOR, TeamAdminSecurityRules.normalizeWorkspaceColor("green"))

        // Validation.
        assertTrue(TeamAdminSecurityRules.validateWorkspace(TeamWorkspaceDraft(name = "Acme", color = "#3B6B46")).ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.WORKSPACE_NAME_REQUIRED,
            TeamAdminSecurityRules.validateWorkspace(TeamWorkspaceDraft(name = "  ")).error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.WORKSPACE_NAME_TOO_LONG,
            TeamAdminSecurityRules.validateWorkspace(TeamWorkspaceDraft(name = "w".repeat(121))).error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.WORKSPACE_COLOR_INVALID,
            TeamAdminSecurityRules.validateWorkspace(TeamWorkspaceDraft(name = "Acme", color = "#ZZZZZZ")).error,
        )

        // Requests.
        val createReq =
            TeamAdminSecurityRequests.saveWorkspace(
                4L,
                TeamWorkspaceDraft(
                    name = "  Acme  ",
                    clientName = " Acme Corp ",
                    description = "Scope",
                    color = "#2b6cb0",
                    folderIds = setOf(11L, 10L),
                    channelIds = setOf(5L),
                    memberIds = setOf(23L),
                    groupIds = setOf(11L),
                ),
            )
        assertEquals("/team/workspaces/save", createReq.path)
        assertFalse("Creating a workspace must never auto-retry", createReq.retry)
        assertTrue(("name" to "Acme") in createReq.params)
        assertTrue(("client_name" to "Acme Corp") in createReq.params)
        assertTrue(("color" to "#2B6CB0") in createReq.params)
        assertEquals(listOf("10", "11"), createReq.params.filter { it.first == "folder_ids[]" }.map { it.second })
        assertEquals(listOf("5"), createReq.params.filter { it.first == "channel_ids[]" }.map { it.second })
        assertEquals(listOf("23"), createReq.params.filter { it.first == "member_ids[]" }.map { it.second })
        assertEquals(listOf("11"), createReq.params.filter { it.first == "group_ids[]" }.map { it.second })

        val updateReq = TeamAdminSecurityRequests.saveWorkspace(4L, TeamWorkspaceDraft(workspaceId = 3L, name = "Acme"))
        assertTrue(updateReq.retry)
        assertTrue(("workspace_id" to "3") in updateReq.params)

        val deleteReq = TeamAdminSecurityRequests.deleteWorkspace(4L, 3L)
        assertEquals("/team/workspaces/delete", deleteReq.path)
        assertTrue(("workspace_id" to "3") in deleteReq.params)
    }

    @Test
    fun test_usageDashboardParsingAndRequest() {
        val dashboard =
            TeamUsageDashboard.fromBody(
                json(
                    """{"code":1,"dashboard":{
                      "days":30,
                      "summary":{"total_teammates":4,"active_teammates":3,"active_pct":75.0,
                                 "total_sites":18,"most_read_count":2,"unread_sites_count":1},
                      "teammates":[
                        {"user_id":23,"username":"maya","active":true,"actions":14,"last_active_at":1780070000},
                        {"user_id":25,"username":"priya","active":false,"actions":0,"last_active_at":null}
                      ],
                      "most_read_sites":[
                        {"feed_id":501,"title":"Policy Wire","feed_address":"https://policy.example.com/rss",
                         "folder_id":10,"folder_title":"Policy","stories_received":40,"reads":28,"last_story_at":1780069000}
                      ],
                      "unread_sites":[
                        {"feed_id":502,"title":"Silent Blog","feed_address":"https://silent.example.com/rss",
                         "folder_id":10,"folder_title":"Policy","stories_received":12,"reads":0,"last_story_at":1780068000}
                      ]
                    }}""",
                ),
            )
        assertNotNull(dashboard)
        assertEquals(30, dashboard!!.days)
        assertEquals(4, dashboard.summary.totalTeammates)
        assertEquals(3, dashboard.summary.activeTeammates)
        assertEquals(75.0, dashboard.summary.activePct, 0.01)
        assertEquals(18, dashboard.summary.totalSites)
        assertEquals(2, dashboard.teammates.size)
        assertTrue(dashboard.teammates[0].active)
        assertFalse(dashboard.teammates[1].active)
        assertNull(dashboard.teammates[1].lastActiveAt)
        assertEquals("Policy Wire", dashboard.mostReadSites.single().title)
        assertEquals(28, dashboard.mostReadSites.single().reads)
        assertEquals("Silent Blog", dashboard.unreadSites.single().title)
        assertEquals(0, dashboard.unreadSites.single().reads)

        val req = TeamAdminSecurityRequests.getUsageDashboard(4L, days = 365)
        assertEquals("/team/usage_dashboard", req.path)
        assertFalse(req.post)
        assertTrue(("days" to "90") in req.params)

        assertEquals("75%", TeamAdminSecurityRules.formatPercent(75.0))
        assertEquals("66.7%", TeamAdminSecurityRules.formatPercent(66.7))
        assertEquals("0%", TeamAdminSecurityRules.formatPercent(-5.0))
    }

    @Test
    fun test_authOidcAndTotpTwoFactorParsingValidationAndRequests() {
        val auth =
            TeamAuthSecurityPayload.fromBody(
                json(
                    """{"code":1,"auth":{
                      "can_edit":true,"two_factor_available":true,"require_two_factor":true,
                      "viewer_two_factor_enabled":true,"viewer_recovery_codes_remaining":7,
                      "enrolled_count":2,"member_count":4,
                      "teammates":[
                        {"user_id":23,"username":"maya","two_factor_enabled":true},
                        {"user_id":24,"username":"devon","two_factor_enabled":false}
                      ],
                      "social_oidc":{
                        "provider":"microsoft","provider_name":"Microsoft Entra ID",
                        "domain":"harbor.news","tenant_id":"contoso-tenant",
                        "discovery_url":"https://login.microsoftonline.com/contoso-tenant/v2.0/.well-known/openid-configuration",
                        "providers":[
                          {"provider":"google","display_name":"Google Workspace"},
                          {"provider":"microsoft","display_name":"Microsoft Entra ID"}
                        ]
                      }
                    }}""",
                ),
            )
        assertNotNull(auth)
        assertTrue(auth!!.requireTwoFactor)
        assertTrue(auth.viewerTwoFactorEnabled)
        assertEquals(7, auth.viewerRecoveryCodesRemaining)
        assertEquals(50.0, auth.enrolledPct, 0.01)
        assertEquals("microsoft", auth.socialOidc.provider)
        assertTrue(auth.socialOidc.isEnabled)
        assertEquals("harbor.news", auth.socialOidc.domain)
        assertEquals("contoso-tenant", auth.socialOidc.tenantId)

        val startRes =
            TeamTwoFactorStartResult.fromBody(
                json("""{"code":1,"two_factor":{"enabled":false,"secret":"JBSWY3DPEHPK3PXP","otpauth_uri":"otpauth://totp/NewsBlur:maya?secret=JBSWY3DPEHPK3PXP"}}"""),
            )
        assertNotNull(startRes)
        assertEquals("JBSWY3DPEHPK3PXP", startRes!!.secret)
        assertTrue(startRes.otpauthUri.startsWith("otpauth://totp/"))

        val confirmRes =
            TeamTwoFactorConfirmResult.fromBody(
                json(
                    """{"code":1,"two_factor":{"enabled":true,
                      "recovery_codes":["A1B2-C3D4","E5F6-7890","1111-2222","3333-4444","5555-6666","7777-8888","9999-AAAA","BBBB-CCCC"],
                      "recovery_codes_remaining":8}}""",
                ),
            )
        assertNotNull(confirmRes)
        assertTrue(confirmRes!!.enabled)
        assertEquals(8, confirmRes.recoveryCodes.size)
        assertEquals(8, confirmRes.recoveryCodesRemaining)

        // OIDC validation.
        assertTrue(TeamAdminSecurityRules.validateSocialOidc("", "", "").ok)
        assertTrue(TeamAdminSecurityRules.validateSocialOidc("google", "harbor.news", "").ok)
        assertTrue(TeamAdminSecurityRules.validateSocialOidc("microsoft", "harbor.news", "contoso.onmicrosoft.com").ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.OIDC_PROVIDER_INVALID,
            TeamAdminSecurityRules.validateSocialOidc("okta", "harbor.news", "").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.OIDC_DOMAIN_INVALID,
            TeamAdminSecurityRules.validateSocialOidc("google", "https://harbor.news", "").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.OIDC_TENANT_INVALID,
            TeamAdminSecurityRules.validateSocialOidc("microsoft", "harbor.news", "bad tenant!").error,
        )

        // TOTP & disable-code validation.
        assertTrue(TeamAdminSecurityRules.validateTotpCode("123456").ok)
        assertTrue(TeamAdminSecurityRules.validateTotpCode("123 456").ok)
        assertTrue(TeamAdminSecurityRules.validateTotpCode("123-456").ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.TOTP_CODE_INVALID,
            TeamAdminSecurityRules.validateTotpCode("12345").error,
        )
        assertTrue(TeamAdminSecurityRules.validateTwoFactorDisableCode("123456").ok)
        assertTrue(TeamAdminSecurityRules.validateTwoFactorDisableCode("A1B2-C3D4").ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.DISABLE_2FA_CODE_INVALID,
            TeamAdminSecurityRules.validateTwoFactorDisableCode("short").error,
        )

        // Requests: tenant cleared on Google; domain & tenant cleared on Off; 2FA start/confirm/disable never retry.
        val googleReq = TeamAdminSecurityRequests.saveSocialOidc(4L, "google", "Harbor.News", "ignored-tenant")
        assertEquals("/team/security/social_oidc", googleReq.path)
        assertEquals("harbor.news", googleReq.params.toMap()["domain"])
        assertEquals("", googleReq.params.toMap()["tenant_id"])

        val offReq = TeamAdminSecurityRequests.saveSocialOidc(4L, "", "harbor.news", "tenant")
        assertEquals("", offReq.params.toMap()["provider"])
        assertEquals("", offReq.params.toMap()["domain"])
        assertEquals("", offReq.params.toMap()["tenant_id"])

        val req2fa = TeamAdminSecurityRequests.setRequireTwoFactor(4L, true)
        assertEquals("/team/security/two_factor/require", req2fa.path)
        assertEquals("1", req2fa.params.toMap()["required"])

        val startReq = TeamAdminSecurityRequests.startTwoFactorSetup()
        assertEquals("/team/security/two_factor/start", startReq.path)
        assertFalse("Starting 2FA must never auto-retry", startReq.retry)

        val confirmReq = TeamAdminSecurityRequests.confirmTwoFactorSetup("123-456")
        assertEquals("/team/security/two_factor/confirm", confirmReq.path)
        assertFalse("Confirming 2FA must never auto-retry", confirmReq.retry)
        assertEquals("123456", confirmReq.params.toMap()["code"])

        val disableReq = TeamAdminSecurityRequests.disableTwoFactor("A1B2-C3D4")
        assertEquals("/team/security/two_factor/disable", disableReq.path)
        assertFalse("Disabling 2FA must never auto-retry", disableReq.retry)
        assertEquals("A1B2-C3D4", disableReq.params.toMap()["code"])
    }

    @Test
    fun test_enterpriseGatingFlatTeamVisibilityAndComplianceSuite() {
        // Enterprise gating: active team_enterprise only.
        assertTrue(TeamAdminSecurityRules.isEnterpriseEligible(TeamPayload(id = 1L, plan = "team_enterprise", status = "active")))
        assertFalse(TeamAdminSecurityRules.isEnterpriseEligible(TeamPayload(id = 1L, plan = "team_enterprise", status = "inactive")))
        assertFalse(TeamAdminSecurityRules.isEnterpriseEligible(TeamPayload(id = 1L, plan = "team", status = "active")))
        assertFalse(TeamAdminSecurityRules.isEnterpriseEligible(null))

        // Flat-team principle: GROUPS, USAGE, and SECURITY tabs are visible to owner, manager, and member alike.
        for (role in listOf("owner", "manager", "member")) {
            val payload = TeamPayload(role = role)
            assertTrue("GROUPS tab must be visible to $role", TeamDialogRules.tabShown("GROUPS", payload))
            assertTrue("USAGE tab must be visible to $role", TeamDialogRules.tabShown("USAGE", payload))
            assertTrue("SECURITY tab must be visible to $role", TeamDialogRules.tabShown("SECURITY", payload))
        }

        // Compliance overview parsing.
        val overview =
            TeamComplianceOverview.from(
                json(
                    """{"code":1,"enterprise_eligible":true,
                      "siem":{"configured":true,"eligible":true,"endpoint_url":"https://siem.company.com/events",
                              "token_hint":"tok_...9999","format":"cef","enabled":true,"events_sent":42,
                              "last_sent_at":1780080000,"last_status_code":200,"last_error":""},
                      "ip_allowlist":{"eligible":true,"cidrs":["203.0.113.0/24","2001:db8::/32"],"enforced":true},
                      "retention":{"eligible":true,"retention_days":365,"min_days":30,"max_days":3650},
                      "sign_in_history":[
                        {"id":9,"user_id":23,"username":"maya","method":"google","ip_address":"203.0.113.5",
                         "user_agent":"NewsBlur/Android","success":true,"blocked_reason":"","created_at":1780080100},
                        {"id":10,"user_id":24,"username":"devon","method":"password","ip_address":"198.51.100.7",
                         "user_agent":"Chrome","success":false,"blocked_reason":"ip_not_allowed","created_at":1780080200}
                      ]}""",
                ),
            )
        assertNotNull(overview)
        assertTrue(overview!!.enterpriseEligible)
        assertTrue(overview.siem.configured)
        assertEquals("cef", overview.siem.format)
        assertEquals("tok_...9999", overview.siem.tokenHint)
        assertEquals(42, overview.siem.eventsSent)
        assertTrue(overview.ipAllowlist.enforced)
        assertEquals(2, overview.ipAllowlist.cidrs.size)
        assertEquals(365, overview.retention.retentionDays)
        assertFalse(overview.retention.isForever)
        assertEquals(2, overview.signInHistory.size)
        assertTrue(overview.signInHistory[0].success)
        assertFalse(overview.signInHistory[1].success)
        assertEquals("ip_not_allowed", overview.signInHistory[1].blockedReason)

        // SIEM validation & write-only token preservation.
        assertTrue(TeamAdminSecurityRules.validateSiemStream("https://siem.company.com/events", "json").ok)
        assertTrue(TeamAdminSecurityRules.validateSiemStream("https://siem.company.com/events", "cef").ok)
        assertEquals(
            TeamAdminSecurityRules.ValidationError.SIEM_URL_INVALID,
            TeamAdminSecurityRules.validateSiemStream("http://siem.company.com/events", "json").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.SIEM_URL_UNSAFE,
            TeamAdminSecurityRules.validateSiemStream("https://127.0.0.1/events", "json").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.SIEM_URL_UNSAFE,
            TeamAdminSecurityRules.validateSiemStream("https://localhost/events", "json").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.SIEM_URL_UNSAFE,
            TeamAdminSecurityRules.validateSiemStream("https://10.0.0.5/events", "json").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.SIEM_FORMAT_INVALID,
            TeamAdminSecurityRules.validateSiemStream("https://siem.company.com/events", "xml").error,
        )

        val saveSiemNoToken = TeamAdminSecurityRequests.saveSiemStream(4L, "https://siem.company.com/events", authToken = "", format = "cef", enabled = true)
        assertEquals("/team/compliance/siem/save", saveSiemNoToken.path)
        assertFalse(saveSiemNoToken.retry)
        assertFalse("Blank auth_token must be omitted to keep existing sealed token", saveSiemNoToken.params.any { it.first == "auth_token" })

        val saveSiemWithToken = TeamAdminSecurityRequests.saveSiemStream(4L, "https://siem.company.com/events", authToken = "secret-bearer", format = "json", enabled = false)
        assertEquals("secret-bearer", saveSiemWithToken.params.toMap()["auth_token"])
        assertEquals("0", saveSiemWithToken.params.toMap()["enabled"])

        assertFalse(TeamAdminSecurityRequests.testSiemStream(4L).retry)
        assertFalse(TeamAdminSecurityRequests.deleteSiemStream(4L).retry)

        // IP allowlist parsing & validation (IPv4, IPv6, CIDR, empty clears, rejects invalid/limit).
        val parsedIps = TeamAdminSecurityRules.parseIpAllowlist("203.0.113.0/24, 198.51.100.42\n2001:db8::/32; 203.0.113.0/24")
        assertTrue(parsedIps.ok)
        assertEquals(listOf("203.0.113.0/24", "198.51.100.42/32", "2001:db8::/32"), parsedIps.cidrs)

        assertTrue(TeamAdminSecurityRules.parseIpAllowlist("   ").ok)
        assertTrue(TeamAdminSecurityRules.parseIpAllowlist("   ").cidrs.isEmpty())
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IP_ALLOWLIST_INVALID,
            TeamAdminSecurityRules.validateIpAllowlist("203.0.113.0/33").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IP_ALLOWLIST_INVALID,
            TeamAdminSecurityRules.validateIpAllowlist("example.com").error,
        )
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IP_ALLOWLIST_INVALID,
            TeamAdminSecurityRules.validateIpAllowlist("999.1.1.1").error,
        )
        val tooMany = (1..101).joinToString("\n") { "203.0.113.$it/32" }
        assertEquals(
            TeamAdminSecurityRules.ValidationError.IP_ALLOWLIST_TOO_MANY,
            TeamAdminSecurityRules.validateIpAllowlist(tooMany).error,
        )

        val ipReq = TeamAdminSecurityRequests.saveIpAllowlist(4L, listOf("203.0.113.0/24"))
        assertEquals("/team/compliance/ip_allowlist", ipReq.path)
        assertEquals("203.0.113.0/24", ipReq.params.toMap()["cidrs"])

        // Data retention validation & requests.
        assertTrue(TeamAdminSecurityRules.validateRetentionDays(null).ok)
        assertTrue(TeamAdminSecurityRules.validateRetentionDays(30).ok)
        assertTrue(TeamAdminSecurityRules.validateRetentionDays(3650).ok)
        assertEquals(TeamAdminSecurityRules.ValidationError.RETENTION_DAYS_INVALID, TeamAdminSecurityRules.validateRetentionDays(29).error)
        assertEquals(TeamAdminSecurityRules.ValidationError.RETENTION_DAYS_INVALID, TeamAdminSecurityRules.validateRetentionDays(3651).error)
        assertEquals(TeamAdminSecurityRules.ValidationError.RETENTION_DAYS_INVALID, TeamAdminSecurityRules.validateRetentionDays(0).error)

        assertEquals("", TeamAdminSecurityRequests.saveRetentionPolicy(4L, null).params.toMap()["retention_days"])
        assertEquals("180", TeamAdminSecurityRequests.saveRetentionPolicy(4L, 180).params.toMap()["retention_days"])

        // Sign-in history & export URL/filename builders.
        val signInsReq = TeamAdminSecurityRequests.listSignInHistory(4L, userId = 23L, limit = 500)
        assertEquals("/team/compliance/sign_ins", signInsReq.path)
        assertFalse(signInsReq.post)
        assertEquals("23", signInsReq.params.toMap()["user_id"])
        assertEquals("200", signInsReq.params.toMap()["limit"])

        assertEquals("/team/compliance/audit_csv?team_id=4&days=90", TeamAdminSecurityRules.auditCsvPath(4L, 90))
        assertEquals("/team/compliance/audit_csv?team_id=4&days=3650", TeamAdminSecurityRules.auditCsvPath(4L, 9999))
        assertEquals("/team/compliance/full_export?team_id=4", TeamAdminSecurityRules.fullExportPath(4L))
        assertEquals("harbor-dispatch-audit-log-2026-12-17.csv", TeamAdminSecurityRules.auditCsvFilename("Harbor Dispatch!", "2026-12-17"))
        assertEquals("harbor-dispatch-full-export-2026-12-17.zip", TeamAdminSecurityRules.fullExportFilename("Harbor Dispatch!", "2026-12-17"))
    }

    @Test
    fun test_apiServiceMapsSuccessAndEnterpriseRefusal() =
        runBlocking {
            val captured = mutableListOf<TeamRequests.Request>()
            val service =
                TeamAdminSecurityService { req ->
                    captured += req
                    when (req.path) {
                        "/team/groups" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"idp_sync_eligible":false,"can_edit":true,"groups":[]}"""))
                        "/team/compliance/siem/save" ->
                            TeamApi.Answer(-1, "enterprise_only", "Premium Team Enterprise required.", null)
                        else -> TeamApi.Answer(1, null, null, json("""{"code":1}"""))
                    }
                }

            val groupsOut = service.listGroups(4L)
            assertTrue(groupsOut.ok)
            assertNotNull(groupsOut.data)
            assertFalse(groupsOut.data!!.idpSyncEligible)

            val siemOut = service.saveSiemStream(4L, "https://siem.company.com/events")
            assertFalse(siemOut.ok)
            assertEquals("enterprise_only", siemOut.reason)
            assertEquals("Premium Team Enterprise required.", siemOut.message)
            assertEquals(listOf("/team/groups", "/team/compliance/siem/save"), captured.map { it.path })
        }

    @Test
    fun test_allThirteenStep23ActivitySentencesRenderInWebWords() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        // 1. group_created
        assertEquals(
            "maya created the group Policy Desk",
            say(TeamActivityText.sentence(activityEntry("group_created", """{"name":"Policy Desk"}"""), members, "member")),
        )
        assertEquals(
            "maya created the group Untitled",
            say(TeamActivityText.sentence(activityEntry("group_created", """{}"""), members, "member")),
        )

        // 2. group_changed
        assertEquals(
            "maya updated the group Policy Desk",
            say(TeamActivityText.sentence(activityEntry("group_changed", """{"name":"Policy Desk"}"""), members, "member")),
        )

        // 3. group_deleted
        assertEquals(
            "maya deleted the group Policy Desk",
            say(TeamActivityText.sentence(activityEntry("group_deleted", """{"name":"Policy Desk"}"""), members, "member")),
        )

        // 4. idp_groups_synced (singular & plural)
        assertEquals(
            "maya synced 1 group from the identity provider",
            say(TeamActivityText.sentence(activityEntry("idp_groups_synced", """{"synced_count":1}"""), members, "member")),
        )
        assertEquals(
            "maya synced 3 groups from the identity provider",
            say(TeamActivityText.sentence(activityEntry("idp_groups_synced", """{"synced_count":3}"""), members, "member")),
        )

        // 5. workspace_created
        assertEquals(
            "maya created the client workspace Acme Corp",
            say(TeamActivityText.sentence(activityEntry("workspace_created", """{"name":"Acme Corp"}"""), members, "member")),
        )
        assertEquals(
            "maya created the client workspace Untitled",
            say(TeamActivityText.sentence(activityEntry("workspace_created", """{}"""), members, "member")),
        )

        // 6. workspace_changed
        assertEquals(
            "maya updated the client workspace Acme Corp",
            say(TeamActivityText.sentence(activityEntry("workspace_changed", """{"name":"Acme Corp"}"""), members, "member")),
        )

        // 7. workspace_deleted
        assertEquals(
            "maya deleted the client workspace Acme Corp",
            say(TeamActivityText.sentence(activityEntry("workspace_deleted", """{"name":"Acme Corp"}"""), members, "member")),
        )

        // 8. social_signin_changed (enabled & turned off)
        assertEquals(
            "maya enabled sign in with Google Workspace",
            say(
                TeamActivityText.sentence(
                    activityEntry("social_signin_changed", """{"provider":"google","provider_name":"Google Workspace"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya turned off Google and Microsoft team sign-in",
            say(TeamActivityText.sentence(activityEntry("social_signin_changed", """{"provider":""}"""), members, "member")),
        )

        // 9. two_factor_policy_changed (required true & false)
        assertEquals(
            "maya required two-factor authentication for the team",
            say(TeamActivityText.sentence(activityEntry("two_factor_policy_changed", """{"required":true}"""), members, "member")),
        )
        assertEquals(
            "maya turned off the team two-factor requirement",
            say(TeamActivityText.sentence(activityEntry("two_factor_policy_changed", """{"required":false}"""), members, "member")),
        )

        // 10. siem_stream_changed (updated & turned off)
        assertEquals(
            "maya updated SIEM audit streaming",
            say(TeamActivityText.sentence(activityEntry("siem_stream_changed", """{"enabled":true}"""), members, "member")),
        )
        assertEquals(
            "maya updated SIEM audit streaming",
            say(TeamActivityText.sentence(activityEntry("siem_stream_changed", """{}"""), members, "member")),
        )
        assertEquals(
            "maya turned off SIEM audit streaming",
            say(TeamActivityText.sentence(activityEntry("siem_stream_changed", """{"enabled":false}"""), members, "member")),
        )

        // 11. ip_allowlist_changed (0 cleared, 1 singular, N plural)
        assertEquals(
            "maya cleared the team IP allowlist",
            say(TeamActivityText.sentence(activityEntry("ip_allowlist_changed", """{"count":0}"""), members, "member")),
        )
        assertEquals(
            "maya updated the team IP allowlist (1 range)",
            say(TeamActivityText.sentence(activityEntry("ip_allowlist_changed", """{"count":1}"""), members, "member")),
        )
        assertEquals(
            "maya updated the team IP allowlist (3 ranges)",
            say(TeamActivityText.sentence(activityEntry("ip_allowlist_changed", """{"count":3}"""), members, "member")),
        )

        // 12. retention_policy_changed (days & keep forever)
        assertEquals(
            "maya set team data retention to 365 days",
            say(TeamActivityText.sentence(activityEntry("retention_policy_changed", """{"retention_days":365}"""), members, "member")),
        )
        assertEquals(
            "maya set team data retention to keep forever",
            say(TeamActivityText.sentence(activityEntry("retention_policy_changed", """{"retention_days":null}"""), members, "member")),
        )

        // 13. full_team_exported
        assertEquals(
            "maya downloaded a full team export",
            say(TeamActivityText.sentence(activityEntry("full_team_exported", """{}"""), members, "member")),
        )
    }
}
