//
//  TeamAdminSecurityTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamAdminSecurityTests.swift verifies Step 23 ("Admin and security", Section 17) on iOS and macOS:
/// invite folder/group preselection encoding, Team Groups & Enterprise IdP sync, Client Workspaces,
/// Usage Dashboard (all team plans), Google/Microsoft OIDC & Built-in TOTP 2FA enrollment/confirm/disable,
/// Enterprise Compliance Suite (Audit CSV, write-only SIEM, Sign-in history, IP allowlist CIDR validation,
/// Data retention, Full ZIP export, Enterprise gating flags), and all 13 Step 23 activity log sentences.
@MainActor final class TeamAdminSecurityTests: XCTestCase {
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

    // MARK: - Invite Preselections (Folders & Groups)

    func test_invitePreselectionsEncodeListsAndClearAfterSuccess() throws {
        // Without preselections, lists stays empty so existing invite behavior is untouched.
        let plainReq = TeamDialogRules.request(.invite(emails: "a@example.com", role: "member"), teamId: 4)
        XCTAssertEqual(plainReq.path, "/team/invite")
        XCTAssertEqual(plainReq.parameters, ["team_id": "4", "emails": "a@example.com", "role": "member"])
        XCTAssertTrue(plainReq.lists.isEmpty)

        // With folder and group preselections, lists encodes deduplicated sorted IDs.
        let preReq = TeamDialogRules.request(
            .invite(emails: "newbie@example.com", role: "member", folderIds: [12, 5, 12], groupIds: [9, 2]),
            teamId: 4
        )
        XCTAssertEqual(preReq.path, "/team/invite")
        XCTAssertEqual(preReq.lists["folder_ids"], ["5", "12"])
        XCTAssertEqual(preReq.lists["group_ids"], ["2", "9"])

        // End-to-end through TeamDialogModel sends lists and clears inviteFolderIds/inviteGroupIds on success.
        let requests = Requests()
        let dialog = TeamDialogModel(tab: .members, viewer: TeamDialogViewer(userId: 23, username: "maya"), requests: requests)
        dialog.reload()
        let teamJSON: [String: Any] = [
            "id": 4, "name": "Harbor Dispatch", "plan": "team", "status": "active", "role": "member",
            "members": [["user_id": 23, "username": "maya", "role": "member"]],
            "invites": [[
                "id": 7, "email": "waiting@example.com", "role": "member",
                "folder_ids": [5, 12], "group_ids": [2],
            ]],
        ]
        try XCTUnwrap(requests.last("/team/")).done(["code": 1, "team": teamJSON])
        XCTAssertEqual(dialog.team?.invites?.first?.folderIds, [5, 12])
        XCTAssertEqual(dialog.team?.invites?.first?.groupIds, [2])

        dialog.inviteEmails = "newbie@example.com"
        dialog.inviteFolderIds = [5, 12]
        dialog.inviteGroupIds = [2]
        dialog.send(.invite(
            emails: dialog.inviteEmails,
            role: "member",
            folderIds: Array(dialog.inviteFolderIds).sorted(),
            groupIds: Array(dialog.inviteGroupIds).sorted()
        ))

        let invReq = try XCTUnwrap(requests.last("/team/invite"))
        XCTAssertEqual(invReq.method, "POST")
        XCTAssertEqual(invReq.lists["folder_ids"], ["5", "12"])
        XCTAssertEqual(invReq.lists["group_ids"], ["2"])
        invReq.done(["code": 1, "team": teamJSON])
        XCTAssertEqual(dialog.inviteEmails, "")
        XCTAssertTrue(dialog.inviteFolderIds.isEmpty)
        XCTAssertTrue(dialog.inviteGroupIds.isEmpty)
    }

    // MARK: - Team Groups & Enterprise IdP Sync

    func test_groupsParsingCRUDAndEnterpriseIdpSyncGating() throws {
        // Validation rejects blank names and >80 char names.
        XCTAssertNotNil(TeamAdminSecurityRules.validateGroup(name: "   "))
        XCTAssertNotNil(TeamAdminSecurityRules.validateGroup(name: String(repeating: "g", count: 81)))
        XCTAssertNil(TeamAdminSecurityRules.validateGroup(name: "Market Desk", description: "Competitor tracking"))
        XCTAssertNotNil(TeamAdminSecurityRules.validateIdpSyncJSON("{not-array}"))
        XCTAssertNil(TeamAdminSecurityRules.validateIdpSyncJSON("[{\"external_id\":\"okta-1\",\"name\":\"Eng\"}]"))

        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        // Load groups on regular Team -> idpSyncEligible == false.
        model.loadGroups(teamId: 10)
        let listReq = try XCTUnwrap(requests.last("/team/groups"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "10"])
        let groupJSON: [String: Any] = [
            "id": 31,
            "name": "Market Desk",
            "description": "Competitor monitoring",
            "external_id": "",
            "synced_from_idp": false,
            "member_ids": [23, 24],
            "members": [
                ["user_id": 23, "username": "rosa"],
                ["user_id": 24, "username": "marta"],
            ],
            "folder_ids": [12],
            "folders": [["folder_id": 12, "title": "Competitors"]],
            "created_at": 1765001000,
        ]
        listReq.done([
            "code": 1,
            "groups": [groupJSON],
            "idp_sync_eligible": false,
            "can_edit": true,
        ])
        XCTAssertEqual(model.groups.count, 1)
        XCTAssertFalse(model.idpSyncEligible)
        XCTAssertEqual(model.groups[0].memberIds, [23, 24])
        XCTAssertEqual(model.groups[0].folders.first?.title, "Competitors")

        // Saving a group with empty members/folders still sends members_present=1 and folders_present=1 so server clears them.
        var clearDraft = TeamGroupDraft(group: model.groups[0])
        clearDraft.memberIds = []
        clearDraft.folderIds = []
        model.saveGroup(clearDraft)
        let saveReq = try XCTUnwrap(requests.last("/team/groups/save"))
        XCTAssertEqual(saveReq.method, "POST")
        XCTAssertEqual(saveReq.parameters["group_id"], "31")
        XCTAssertEqual(saveReq.parameters["members_present"], "1")
        XCTAssertEqual(saveReq.parameters["folders_present"], "1")
        XCTAssertNil(saveReq.lists["member_ids"])
        XCTAssertNil(saveReq.lists["folder_ids"])
        saveReq.done(["code": 1, "group": groupJSON, "groups": [groupJSON], "idp_sync_eligible": true, "can_edit": true])
        XCTAssertTrue(model.idpSyncEligible)

        // Saving a group with members & folders sends them via lists.
        let populatedDraft = TeamGroupDraft(
            name: "  City   Hall ",
            description: "Municipal beat",
            memberIds: [24, 23],
            folderIds: [15, 12]
        )
        let popReq = TeamAdminSecurityRules.groupSaveRequest(teamId: 10, draft: populatedDraft)
        XCTAssertEqual(popReq.parameters["name"], "City Hall")
        XCTAssertEqual(popReq.lists["member_ids"], ["23", "24"])
        XCTAssertEqual(popReq.lists["folder_ids"], ["12", "15"])

        // Enterprise IdP sync sends groups_json and parses synced_count & removed_count.
        let payloadJSON = "[{\"external_id\":\"okta-eng\",\"name\":\"Engineering\",\"members\":[\"marta\"]}]"
        model.syncIdpGroups(groupsJSON: payloadJSON)
        let syncReq = try XCTUnwrap(requests.last("/team/groups/idp_sync"))
        XCTAssertEqual(syncReq.parameters, ["team_id": "10", "groups_json": payloadJSON])
        syncReq.done([
            "code": 1,
            "synced_count": 1,
            "removed_count": 2,
            "idp_sync_eligible": true,
            "can_edit": true,
            "groups": [[
                "id": 32,
                "name": "Engineering",
                "description": "",
                "external_id": "okta-eng",
                "synced_from_idp": true,
                "member_ids": [24],
                "members": [["user_id": 24, "username": "marta"]],
                "folder_ids": [],
                "folders": [],
            ]],
        ])
        XCTAssertEqual(model.idpSyncResult?.syncedCount, 1)
        XCTAssertEqual(model.idpSyncResult?.removedCount, 2)
        XCTAssertEqual(model.groups.first?.syncedFromIdp, true)

        // Delete group.
        model.deleteGroup(groupId: 32)
        let delReq = try XCTUnwrap(requests.last("/team/groups/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "10", "group_id": "32"])
        delReq.done(["code": 1, "groups": [], "idp_sync_eligible": true, "can_edit": true])
        XCTAssertTrue(model.groups.isEmpty)
    }

    // MARK: - Client Workspaces

    func test_clientWorkspacesValidationColorNormalizationAndCRUD() throws {
        XCTAssertNotNil(TeamAdminSecurityRules.validateWorkspace(name: "  "))
        XCTAssertNotNil(TeamAdminSecurityRules.validateWorkspace(name: String(repeating: "w", count: 121)))
        XCTAssertNil(TeamAdminSecurityRules.validateWorkspace(name: "Acme Corp Launch", clientName: "Acme Corp"))

        XCTAssertEqual(TeamAdminSecurityRules.normalizeWorkspaceColor("#2e6f95"), "#2E6F95")
        XCTAssertEqual(TeamAdminSecurityRules.normalizeWorkspaceColor("not-a-color"), "#3B6B46")

        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        model.loadWorkspaces(teamId: 12)
        let listReq = try XCTUnwrap(requests.last("/team/workspaces"))
        XCTAssertEqual(listReq.method, "GET")
        XCTAssertEqual(listReq.parameters, ["team_id": "12"])
        listReq.done(["code": 1, "workspaces": [], "can_edit": true])
        XCTAssertTrue(model.workspaces.isEmpty)

        let draft = TeamWorkspaceDraft(
            name: "Acme Corp Launch",
            clientName: "Acme Corp",
            description: "Press & regulators",
            color: "#2e6f95",
            folderIds: [12],
            channelIds: [7],
            memberIds: [23, 24],
            groupIds: [31]
        )
        model.saveWorkspace(draft)
        let saveReq = try XCTUnwrap(requests.last("/team/workspaces/save"))
        XCTAssertEqual(saveReq.method, "POST")
        XCTAssertEqual(saveReq.parameters["name"], "Acme Corp Launch")
        XCTAssertEqual(saveReq.parameters["client_name"], "Acme Corp")
        XCTAssertEqual(saveReq.parameters["color"], "#2E6F95")
        XCTAssertEqual(saveReq.lists["folder_ids"], ["12"])
        XCTAssertEqual(saveReq.lists["channel_ids"], ["7"])
        XCTAssertEqual(saveReq.lists["member_ids"], ["23", "24"])
        XCTAssertEqual(saveReq.lists["group_ids"], ["31"])

        let wsJSON: [String: Any] = [
            "id": 41,
            "name": "Acme Corp Launch",
            "client_name": "Acme Corp",
            "description": "Press & regulators",
            "color": "#2E6F95",
            "folder_ids": [12],
            "folders": [["folder_id": 12, "title": "City Hall"]],
            "channel_ids": [7],
            "channels": [["channel_id": 7, "name": "Acme Alerts"]],
            "member_ids": [23, 24],
            "members": [["user_id": 23, "username": "rosa"], ["user_id": 24, "username": "marta"]],
            "group_ids": [31],
            "groups": [["group_id": 31, "name": "Market Desk"]],
            "created_at": 1765001200,
        ]
        saveReq.done(["code": 1, "workspace": wsJSON, "workspaces": [wsJSON]])
        XCTAssertEqual(model.workspaces.count, 1)
        XCTAssertEqual(model.workspaces[0].channels.first?.name, "Acme Alerts")
        XCTAssertEqual(model.workspaces[0].groups.first?.name, "Market Desk")

        model.deleteWorkspace(workspaceId: 41)
        let delReq = try XCTUnwrap(requests.last("/team/workspaces/delete"))
        XCTAssertEqual(delReq.parameters, ["team_id": "12", "workspace_id": "41"])
        delReq.done(["code": 1, "workspaces": []])
        XCTAssertTrue(model.workspaces.isEmpty)
    }

    // MARK: - Usage Dashboard (All Team Plans)

    func test_usageDashboardParsingAndWindowClamping() throws {
        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        model.loadUsageDashboard(teamId: 14, days: 90)
        let req = try XCTUnwrap(requests.last("/team/usage_dashboard"))
        XCTAssertEqual(req.method, "GET")
        XCTAssertEqual(req.parameters, ["team_id": "14", "days": "90"])

        req.done([
            "code": 1,
            "dashboard": [
                "days": 90,
                "summary": [
                    "total_teammates": 4,
                    "active_teammates": 3,
                    "active_pct": 75.0,
                    "total_sites": 18,
                    "most_read_count": 10,
                    "unread_sites_count": 8,
                ],
                "teammates": [
                    ["user_id": 23, "username": "rosa", "active": true, "actions": 19, "last_active_at": 1765002000],
                    ["user_id": 25, "username": "priya", "active": false, "actions": 0, "last_active_at": NSNull()],
                ],
                "most_read_sites": [[
                    "feed_id": 501,
                    "title": "City Desk",
                    "feed_address": "https://citydesk.example/rss",
                    "folder_id": 12,
                    "folder_title": "City Hall",
                    "stories_received": 42,
                    "reads": 31,
                    "last_story_at": 1765001900,
                ]],
                "unread_sites": [[
                    "feed_id": 502,
                    "title": "Noisy Wire",
                    "feed_address": "https://noisy.example/rss",
                    "folder_id": 12,
                    "folder_title": "City Hall",
                    "stories_received": 120,
                    "reads": 0,
                    "last_story_at": 1765001800,
                ]],
            ],
        ])

        let dash = try XCTUnwrap(model.usageDashboard)
        XCTAssertEqual(dash.days, 90)
        XCTAssertEqual(dash.summary.activeTeammates, 3)
        XCTAssertEqual(dash.summary.activePct, 75.0)
        XCTAssertEqual(TeamAdminSecurityRules.formatPercentage(dash.summary.activePct), "75%")
        XCTAssertEqual(dash.teammates.count, 2)
        XCTAssertEqual(dash.mostReadSites.first?.reads, 31)
        XCTAssertEqual(dash.unreadSites.first?.title, "Noisy Wire")
        XCTAssertEqual(dash.unreadSites.first?.reads, 0)

        // Clamping out-of-range days.
        XCTAssertEqual(TeamAdminSecurityRules.usageDashboardRequest(teamId: 14, days: 999).parameters["days"], "90")
        XCTAssertEqual(TeamAdminSecurityRules.usageDashboardRequest(teamId: 14, days: 0).parameters["days"], "1")
    }

    // MARK: - Auth & Security (Google / Microsoft OIDC + Built-in TOTP 2FA)

    func test_socialOIDCAndBuiltInTwoFactorEnrollmentConfirmDisable() throws {
        // Social OIDC validation.
        XCTAssertNotNil(TeamAdminSecurityRules.validateSocialOIDC(provider: "github", domain: "acme.com"))
        XCTAssertNotNil(TeamAdminSecurityRules.validateSocialOIDC(provider: "google", domain: "not a domain"))
        XCTAssertNil(TeamAdminSecurityRules.validateSocialOIDC(provider: "google", domain: "acme.com"))
        XCTAssertNil(TeamAdminSecurityRules.validateSocialOIDC(provider: "microsoft", domain: "acme.com", tenantId: "common"))
        XCTAssertNil(TeamAdminSecurityRules.validateSocialOIDC(provider: "", domain: ""))

        // Request builder clears tenant_id for google and clears domain/tenant when provider is off.
        let gReq = TeamAdminSecurityRules.socialOIDCSaveRequest(teamId: 5, provider: "google", domain: "Acme.COM", tenantId: "ignored")
        XCTAssertEqual(gReq.parameters["domain"], "acme.com")
        XCTAssertEqual(gReq.parameters["tenant_id"], "")
        let offReq = TeamAdminSecurityRules.socialOIDCSaveRequest(teamId: 5, provider: "", domain: "acme.com", tenantId: "t1")
        XCTAssertEqual(offReq.parameters["provider"], "")
        XCTAssertEqual(offReq.parameters["domain"], "")
        XCTAssertEqual(offReq.parameters["tenant_id"], "")

        // TOTP code validation.
        XCTAssertNotNil(TeamAdminSecurityRules.validateTwoFactorCode("12345", allowRecoveryCode: false))
        XCTAssertNil(TeamAdminSecurityRules.validateTwoFactorCode("123 456", allowRecoveryCode: false))
        XCTAssertNotNil(TeamAdminSecurityRules.validateTwoFactorCode("ABCD-1234", allowRecoveryCode: false))
        XCTAssertNil(TeamAdminSecurityRules.validateTwoFactorCode("ABCD-1234", allowRecoveryCode: true))

        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        let authJSON: [String: Any] = [
            "can_edit": true,
            "two_factor_available": true,
            "require_two_factor": false,
            "viewer_two_factor_enabled": false,
            "viewer_recovery_codes_remaining": 0,
            "enrolled_count": 1,
            "member_count": 3,
            "teammates": [
                ["user_id": 23, "username": "rosa", "two_factor_enabled": false],
                ["user_id": 24, "username": "marta", "two_factor_enabled": true],
            ],
            "social_oidc": [
                "provider": "microsoft",
                "provider_name": "Microsoft Entra ID",
                "domain": "harbor.org",
                "tenant_id": "contoso-tenant",
                "discovery_url": "https://login.microsoftonline.com/contoso-tenant/v2.0/.well-known/openid-configuration",
                "providers": [
                    ["provider": "google", "display_name": "Google Workspace"],
                    ["provider": "microsoft", "display_name": "Microsoft Entra ID"],
                ],
            ],
        ]

        model.loadAuthSecurity(teamId: 5)
        try XCTUnwrap(requests.last("/team/security/auth")).done(["code": 1, "auth": authJSON])
        XCTAssertEqual(model.authState?.socialOidc.provider, "microsoft")
        XCTAssertEqual(model.authState?.enrolledCount, 1)
        XCTAssertEqual(model.authState?.memberCount, 3)

        // Toggle require_two_factor.
        model.setRequireTwoFactor(true)
        let reqToggle = try XCTUnwrap(requests.last("/team/security/two_factor/require"))
        XCTAssertEqual(reqToggle.parameters, ["team_id": "5", "required": "1"])
        var requiredAuth = authJSON
        requiredAuth["require_two_factor"] = true
        reqToggle.done(["code": 1, "auth": requiredAuth])
        XCTAssertTrue(model.authState?.requireTwoFactor == true)

        // Start 2FA enrollment -> receives secret & otpauth URI.
        model.startTwoFactorEnrollment()
        let startReq = try XCTUnwrap(requests.last("/team/security/two_factor/start"))
        XCTAssertEqual(startReq.method, "POST")
        startReq.done([
            "code": 1,
            "two_factor": [
                "enabled": false,
                "secret": "JBSWY3DPEHPK3PXP",
                "otpauth_uri": "otpauth://totp/NewsBlur:rosa%40harbor.org?secret=JBSWY3DPEHPK3PXP&issuer=NewsBlur",
            ],
        ])
        XCTAssertEqual(model.pendingEnrollment?.secret, "JBSWY3DPEHPK3PXP")

        // Confirm with valid 6-digit code clears pendingEnrollment, surfaces recovery codes, and refreshes auth.
        model.confirmTwoFactorEnrollment(code: "654321")
        let confirmReq = try XCTUnwrap(requests.last("/team/security/two_factor/confirm"))
        XCTAssertEqual(confirmReq.parameters, ["code": "654321"])
        confirmReq.done([
            "code": 1,
            "two_factor": [
                "enabled": true,
                "recovery_codes": ["AAAA-1111", "BBBB-2222"],
                "recovery_codes_remaining": 2,
            ],
        ])
        XCTAssertNil(model.pendingEnrollment)
        XCTAssertEqual(model.confirmedRecoveryCodes, ["AAAA-1111", "BBBB-2222"])
        // Refresh GET /team/security/auth was fired automatically.
        XCTAssertEqual(requests.sent.last?.path, "/team/security/auth")

        // Disable 2FA accepts a recovery code.
        model.disableTwoFactor(code: "AAAA-1111")
        let disableReq = try XCTUnwrap(requests.last("/team/security/two_factor/disable"))
        XCTAssertEqual(disableReq.parameters, ["code": "AAAA-1111"])
        disableReq.done(["code": 1, "enabled": false])
        XCTAssertTrue(model.confirmedRecoveryCodes.isEmpty)
    }

    // MARK: - Enterprise Compliance Suite & Gating

    func test_enterpriseComplianceGatingExportsSIEMIPAllowlistAndRetention() throws {
        // Export path and URL builders.
        XCTAssertEqual(
            TeamAdminSecurityRules.auditCSVExportPath(teamId: 7, days: 90),
            "/team/compliance/audit_csv?team_id=7&days=90"
        )
        XCTAssertEqual(
            TeamAdminSecurityRules.auditCSVExportURL(baseURL: "https://newsblur.com/", teamId: 7, days: 90)?.absoluteString,
            "https://newsblur.com/team/compliance/audit_csv?team_id=7&days=90"
        )
        XCTAssertEqual(
            TeamAdminSecurityRules.fullExportPath(teamId: 7),
            "/team/compliance/full_export?team_id=7"
        )
        XCTAssertEqual(
            TeamAdminSecurityRules.fullExportURL(baseURL: "https://newsblur.com", teamId: 7)?.absoluteString,
            "https://newsblur.com/team/compliance/full_export?team_id=7"
        )

        // SIEM URL validation rejects http:// and accepts https://; write-only omits blank auth_token.
        XCTAssertNotNil(TeamAdminSecurityRules.validateSIEMStream(endpointUrl: "http://siem.example/ingest", format: .json))
        XCTAssertNil(TeamAdminSecurityRules.validateSIEMStream(endpointUrl: "https://siem.example/ingest", format: .cef))
        let noTokenReq = TeamAdminSecurityRules.siemSaveRequest(
            teamId: 7, endpointUrl: "https://siem.example/ingest", authToken: "   ", format: .cef, enabled: true
        )
        XCTAssertNil(noTokenReq.parameters["auth_token"])
        XCTAssertEqual(noTokenReq.parameters["format"], "cef")
        let withTokenReq = TeamAdminSecurityRules.siemSaveRequest(
            teamId: 7, endpointUrl: "https://siem.example/ingest", authToken: "secret-bearer-token", format: .json, enabled: true
        )
        XCTAssertEqual(withTokenReq.parameters["auth_token"], "secret-bearer-token")

        // IP allowlist parser validates IPv4/IPv6 CIDR ranges and rejects malformed entries.
        let validIPs = TeamAdminSecurityRules.parseIPAllowlist("203.0.113.0/24, 198.51.100.10\n2001:db8::/32; 203.0.113.0/24")
        XCTAssertNil(validIPs.error)
        XCTAssertEqual(validIPs.cidrs, ["203.0.113.0/24", "198.51.100.10", "2001:db8::/32"])
        XCTAssertNotNil(TeamAdminSecurityRules.parseIPAllowlist("999.0.0.1").error)
        XCTAssertNotNil(TeamAdminSecurityRules.parseIPAllowlist("203.0.113.0/33").error)
        XCTAssertNotNil(TeamAdminSecurityRules.parseIPAllowlist("2001:db8::/129").error)

        // Data retention validation (30...3650 or nil for forever).
        XCTAssertNil(TeamAdminSecurityRules.validateRetentionDays(nil))
        XCTAssertNil(TeamAdminSecurityRules.validateRetentionDays(30))
        XCTAssertNil(TeamAdminSecurityRules.validateRetentionDays(3650))
        XCTAssertNotNil(TeamAdminSecurityRules.validateRetentionDays(29))
        XCTAssertNotNil(TeamAdminSecurityRules.validateRetentionDays(3651))
        XCTAssertEqual(TeamAdminSecurityRules.retentionSaveRequest(teamId: 7, retentionDays: nil).parameters["retention_days"], "")
        XCTAssertEqual(TeamAdminSecurityRules.retentionSaveRequest(teamId: 7, retentionDays: 180).parameters["retention_days"], "180")

        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        // Regular team gets enterprise_eligible == false across compliance cards.
        model.loadCompliance(teamId: 7)
        let loadReq = try XCTUnwrap(requests.last("/team/compliance"))
        loadReq.done([
            "code": 1,
            "enterprise_eligible": false,
            "siem": ["configured": false, "eligible": false, "endpoint_url": "", "token_hint": "", "format": "json", "enabled": false, "events_sent": 0],
            "ip_allowlist": ["eligible": false, "cidrs": [], "enforced": false],
            "retention": ["eligible": false, "retention_days": NSNull(), "min_days": 30, "max_days": 3650],
            "sign_in_history": [],
        ])
        XCTAssertEqual(model.compliance?.enterpriseEligible, false)
        XCTAssertEqual(model.compliance?.siem.eligible, false)
        XCTAssertEqual(model.compliance?.ipAllowlist.eligible, false)
        XCTAssertEqual(model.compliance?.retention.eligible, false)

        // Enterprise team parses full compliance overview and supports SIEM test, sign-in filter, IP allowlist & retention updates.
        model.loadCompliance(teamId: 7)
        try XCTUnwrap(requests.last("/team/compliance")).done([
            "code": 1,
            "enterprise_eligible": true,
            "siem": [
                "configured": true, "eligible": true, "endpoint_url": "https://siem.example/ingest",
                "token_hint": "secr...oken", "format": "json", "enabled": true,
                "events_sent": 12, "last_sent_at": 1765001500, "last_status_code": 200, "last_error": "",
            ],
            "ip_allowlist": ["eligible": true, "cidrs": ["203.0.113.0/24"], "enforced": true],
            "retention": ["eligible": true, "retention_days": 365, "min_days": 30, "max_days": 3650],
            "sign_in_history": [[
                "id": 91, "user_id": 23, "username": "rosa", "method": "google",
                "ip_address": "203.0.113.5", "user_agent": "NewsBlur iOS",
                "success": true, "blocked_reason": "", "created_at": 1765001600,
            ]],
        ])
        XCTAssertEqual(model.compliance?.enterpriseEligible, true)
        XCTAssertEqual(model.compliance?.siem.tokenHint, "secr...oken")
        XCTAssertEqual(model.compliance?.ipAllowlist.enforced, true)
        XCTAssertEqual(model.compliance?.retention.retentionDays, 365)
        XCTAssertEqual(model.signIns.count, 1)

        // Test SIEM stream.
        model.testSIEMStream()
        let testReq = try XCTUnwrap(requests.last("/team/compliance/siem/test"))
        XCTAssertEqual(testReq.parameters, ["team_id": "7"])
        testReq.done([
            "code": 1, "ok": true, "status_code": 202, "error": "",
            "stream": [
                "configured": true, "eligible": true, "endpoint_url": "https://siem.example/ingest",
                "token_hint": "secr...oken", "format": "json", "enabled": true,
                "events_sent": 13, "last_sent_at": 1765001700, "last_status_code": 202, "last_error": "",
            ],
        ])
        XCTAssertEqual(model.lastSIEMTest?.ok, true)
        XCTAssertEqual(model.compliance?.siem.eventsSent, 13)

        // Filter sign-in history by user_id.
        model.loadSignInHistory(teamId: 7, userId: 23, limit: 50)
        let signInReq = try XCTUnwrap(requests.last("/team/compliance/sign_ins"))
        XCTAssertEqual(signInReq.parameters, ["team_id": "7", "user_id": "23", "limit": "50"])
        signInReq.done([
            "code": 1,
            "events": [[
                "id": 92, "user_id": 23, "username": "rosa", "method": "password",
                "ip_address": "198.51.100.7", "user_agent": "Safari",
                "success": false, "blocked_reason": "ip_not_allowed", "created_at": 1765001800,
            ]],
        ])
        XCTAssertEqual(model.signIns.first?.success, false)
        XCTAssertEqual(model.signIns.first?.blockedReason, "ip_not_allowed")

        // Save IP allowlist and retention policy.
        model.saveIPAllowlist(rawText: "203.0.113.0/24\n198.51.100.10")
        let ipReq = try XCTUnwrap(requests.last("/team/compliance/ip_allowlist"))
        XCTAssertEqual(ipReq.parameters, ["team_id": "7", "cidrs": "203.0.113.0/24\n198.51.100.10"])
        ipReq.done(["code": 1, "ip_allowlist": ["eligible": true, "cidrs": ["203.0.113.0/24", "198.51.100.10"], "enforced": true]])
        XCTAssertEqual(model.compliance?.ipAllowlist.cidrs.count, 2)

        model.saveRetentionPolicy(days: 90)
        let retReq = try XCTUnwrap(requests.last("/team/compliance/retention"))
        XCTAssertEqual(retReq.parameters, ["team_id": "7", "retention_days": "90"])
        retReq.done(["code": 1, "retention": ["eligible": true, "retention_days": 90, "min_days": 30, "max_days": 3650]])
        XCTAssertEqual(model.compliance?.retention.retentionDays, 90)

        // Delete SIEM stream.
        model.deleteSIEMStream()
        let delSiemReq = try XCTUnwrap(requests.last("/team/compliance/siem/delete"))
        XCTAssertEqual(delSiemReq.parameters, ["team_id": "7"])
        delSiemReq.done(["code": 1, "siem": ["configured": false, "eligible": true, "endpoint_url": "", "token_hint": "", "format": "json", "enabled": false, "events_sent": 0]])
        XCTAssertEqual(model.compliance?.siem.configured, false)
    }

    // MARK: - Activity Log Sentences (All 13 Step 23 Actions, Verbatim Match with Web)

    func test_allThirteenStep23ActivityLogActionsReadAsExpectedSentences() {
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
            ("group_created", ["name": "Market Desk"], "rosa created the group Market Desk"),
            ("group_created", [:], "rosa created the group Untitled"),
            ("group_changed", ["name": "Market Desk"], "rosa updated the group Market Desk"),
            ("group_deleted", ["name": "Market Desk"], "rosa deleted the group Market Desk"),
            ("idp_groups_synced", ["synced_count": 1], "rosa synced 1 group from the identity provider"),
            ("idp_groups_synced", ["synced_count": 3], "rosa synced 3 groups from the identity provider"),
            ("idp_groups_synced", [:], "rosa synced 0 groups from the identity provider"),
            ("workspace_created", ["name": "Acme Corp Launch"], "rosa created the client workspace Acme Corp Launch"),
            ("workspace_created", [:], "rosa created the client workspace Untitled"),
            ("workspace_changed", ["name": "Acme Corp Launch"], "rosa updated the client workspace Acme Corp Launch"),
            ("workspace_deleted", ["name": "Acme Corp Launch"], "rosa deleted the client workspace Acme Corp Launch"),
            ("social_signin_changed", ["provider": "google", "provider_name": "Google Workspace"], "rosa enabled sign in with Google Workspace"),
            ("social_signin_changed", ["provider": "microsoft"], "rosa enabled sign in with microsoft"),
            ("social_signin_changed", ["provider": ""], "rosa turned off Google and Microsoft team sign-in"),
            ("two_factor_policy_changed", ["required": true], "rosa required two-factor authentication for the team"),
            ("two_factor_policy_changed", ["required": false], "rosa turned off the team two-factor requirement"),
            ("siem_stream_changed", ["enabled": true], "rosa updated SIEM audit streaming"),
            ("siem_stream_changed", ["enabled": false], "rosa turned off SIEM audit streaming"),
            ("ip_allowlist_changed", ["count": 1], "rosa updated the team IP allowlist (1 range)"),
            ("ip_allowlist_changed", ["count": 4], "rosa updated the team IP allowlist (4 ranges)"),
            ("ip_allowlist_changed", ["count": 0], "rosa cleared the team IP allowlist"),
            ("retention_policy_changed", ["retention_days": 365], "rosa set team data retention to 365 days"),
            ("retention_policy_changed", ["retention_days": NSNull()], "rosa set team data retention to keep forever"),
            ("full_team_exported", [:], "rosa downloaded a full team export"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }

    func test_splitLoadersRequestOnlyTheirOwnEndpointsAndResetOnTeamSwitch() throws {
        let requests = Requests()
        let model = TeamAdminSecurityModel(requests: requests)

        model.loadGroupsAndWorkspaces(teamId: 10)
        XCTAssertEqual(requests.sent.map(\.path), ["/team/groups", "/team/workspaces"])

        let beforeUsage = requests.sent.count
        model.loadUsage(teamId: 10)
        XCTAssertEqual(Array(requests.sent.dropFirst(beforeUsage).map(\.path)), ["/team/usage_dashboard"])

        let beforeSecurity = requests.sent.count
        model.loadSecurity(teamId: 10)
        XCTAssertEqual(Array(requests.sent.dropFirst(beforeSecurity).map(\.path)), ["/team/security/auth", "/team/compliance"])

        // Populate groups for team 10, then switch to team 11 via loadUsage -> stale team 10 state resets.
        try XCTUnwrap(requests.last("/team/groups")).done([
            "code": 1,
            "groups": [["id": 1, "name": "Desk"]],
            "idp_sync_eligible": false,
            "can_edit": true,
        ])
        XCTAssertEqual(model.groups.count, 1)

        model.loadUsage(teamId: 11)
        XCTAssertEqual(model.teamId, 11)
        XCTAssertTrue(model.groups.isEmpty)
        XCTAssertEqual(requests.sent.last?.path, "/team/usage_dashboard")
        XCTAssertEqual(requests.sent.last?.parameters["team_id"], "11")
    }
}
