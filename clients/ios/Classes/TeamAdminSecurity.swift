//
//  TeamAdminSecurity.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Darwin
import Foundation

/// TeamAdminSecurity.swift: Models, pure validation/parsing/formatting helpers, request/URL builders, and observable
/// network state for Step 23 ("Admin and security", Section 17) on iOS and macOS, mirroring
/// apps/team/{groups_workspaces,auth_security,compliance}.py and apps/team/views.py.
///
/// Flat-team principle: strictly Owner + Member (no Manager, billing-only, folder-editor, or viewer roles).
/// Every active teammate has full access to Groups, Workspaces, Invite preselections, Usage Dashboard,
/// Google Workspace / Microsoft Entra OIDC, Built-in TOTP 2FA, and Enterprise Compliance (Enterprise-only
/// items surface a "Premium Team Enterprise" badge when `enterpriseEligible == false`).

// MARK: - Models: Team Groups & IdP Sync

/// Compact teammate reference inside a TeamAdminGroup or TeamClientWorkspace.
struct TeamGroupMemberRef: Equatable, Identifiable {
    let userId: Int
    let username: String

    var id: Int { userId }

    init(userId: Int, username: String) {
        self.userId = userId
        self.username = username
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.userId = userId
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "user-\(userId)"
    }
}

/// Compact team folder reference inside a TeamAdminGroup or TeamClientWorkspace.
struct TeamGroupFolderRef: Equatable, Identifiable {
    let folderId: Int
    let title: String

    var id: Int { folderId }

    init(folderId: Int, title: String) {
        self.folderId = folderId
        self.title = title
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let folderId = TeamReadStatus.intValue(dict["folder_id"]) else { return nil }
        self.folderId = folderId
        self.title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Folder #\(folderId)"
    }
}

/// One TeamGroup used to share folders with a group of teammates (GET /team/groups, POST /team/groups/save).
struct TeamAdminGroup: Equatable, Identifiable {
    let id: Int
    let name: String
    let description: String
    let externalId: String
    let syncedFromIdp: Bool
    let memberIds: [Int]
    let members: [TeamGroupMemberRef]
    let folderIds: [Int]
    let folders: [TeamGroupFolderRef]
    let createdAt: Int?

    init(id: Int, name: String, description: String = "", externalId: String = "", syncedFromIdp: Bool = false,
         memberIds: [Int] = [], members: [TeamGroupMemberRef] = [], folderIds: [Int] = [],
         folders: [TeamGroupFolderRef] = [], createdAt: Int? = nil) {
        self.id = id
        self.name = name
        self.description = description
        self.externalId = externalId
        self.syncedFromIdp = syncedFromIdp
        self.memberIds = memberIds
        self.members = members
        self.folderIds = folderIds
        self.folders = folders
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.name = name
        self.description = (dict["description"] as? String) ?? ""
        self.externalId = (dict["external_id"] as? String) ?? ""
        self.syncedFromIdp = (dict["synced_from_idp"] as? NSNumber)?.boolValue == true
        let parsedMembers = (dict["members"] as? [Any] ?? []).compactMap(TeamGroupMemberRef.init(json:))
        let parsedMemberIds = (dict["member_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.members = parsedMembers
        self.memberIds = parsedMemberIds.isEmpty ? parsedMembers.map(\.userId) : parsedMemberIds
        let parsedFolders = (dict["folders"] as? [Any] ?? []).compactMap(TeamGroupFolderRef.init(json:))
        let parsedFolderIds = (dict["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.folders = parsedFolders
        self.folderIds = parsedFolderIds.isEmpty ? parsedFolders.map(\.folderId) : parsedFolderIds
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Response wrapper for GET /team/groups.
struct TeamGroupsPayload: Equatable {
    let groups: [TeamAdminGroup]
    let idpSyncEligible: Bool
    let canEdit: Bool

    init(groups: [TeamAdminGroup] = [], idpSyncEligible: Bool = false, canEdit: Bool = true) {
        self.groups = groups
        self.idpSyncEligible = idpSyncEligible
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], dict["groups"] is [Any] else { return nil }
        self.groups = (dict["groups"] as? [Any] ?? []).compactMap(TeamAdminGroup.init(json:))
        self.idpSyncEligible = (dict["idp_sync_eligible"] as? NSNumber)?.boolValue == true
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// Result returned by POST /team/groups/idp_sync (Enterprise-only).
struct TeamIdpSyncResult: Equatable {
    let syncedCount: Int
    let removedCount: Int
    let groups: [TeamAdminGroup]
    let idpSyncEligible: Bool
    let canEdit: Bool

    init(syncedCount: Int, removedCount: Int, groups: [TeamAdminGroup] = [],
         idpSyncEligible: Bool = true, canEdit: Bool = true) {
        self.syncedCount = max(0, syncedCount)
        self.removedCount = max(0, removedCount)
        self.groups = groups
        self.idpSyncEligible = idpSyncEligible
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let syncedCount = TeamReadStatus.intValue(dict["synced_count"]) else { return nil }
        self.syncedCount = max(0, syncedCount)
        self.removedCount = max(0, TeamReadStatus.intValue(dict["removed_count"]) ?? 0)
        self.groups = (dict["groups"] as? [Any] ?? []).compactMap(TeamAdminGroup.init(json:))
        self.idpSyncEligible = (dict["idp_sync_eligible"] as? NSNumber)?.boolValue ?? true
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// Editable draft for creating or updating a TeamAdminGroup.
struct TeamGroupDraft: Equatable {
    var groupId: Int? = nil
    var name: String = ""
    var description: String = ""
    var memberIds: Set<Int> = []
    var folderIds: Set<Int> = []

    init(groupId: Int? = nil, name: String = "", description: String = "",
         memberIds: Set<Int> = [], folderIds: Set<Int> = []) {
        self.groupId = groupId
        self.name = name
        self.description = description
        self.memberIds = memberIds
        self.folderIds = folderIds
    }

    init(group: TeamAdminGroup) {
        self.groupId = group.id
        self.name = group.name
        self.description = group.description
        self.memberIds = Set(group.memberIds)
        self.folderIds = Set(group.folderIds)
    }
}

// MARK: - Models: Client Workspaces

/// Compact channel reference inside a TeamClientWorkspace.
struct TeamWorkspaceChannelRef: Equatable, Identifiable {
    let channelId: Int
    let name: String

    var id: Int { channelId }

    init(channelId: Int, name: String) {
        self.channelId = channelId
        self.name = name
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let channelId = TeamReadStatus.intValue(dict["channel_id"]) else { return nil }
        self.channelId = channelId
        self.name = (dict["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Channel #\(channelId)"
    }
}

/// Compact group reference inside a TeamClientWorkspace.
struct TeamWorkspaceGroupRef: Equatable, Identifiable {
    let groupId: Int
    let name: String

    var id: Int { groupId }

    init(groupId: Int, name: String) {
        self.groupId = groupId
        self.name = name
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let groupId = TeamReadStatus.intValue(dict["group_id"]) else { return nil }
        self.groupId = groupId
        self.name = (dict["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Group #\(groupId)"
    }
}

/// One Client Workspace inside one team bundling folders, channels, teammates, and groups (GET /team/workspaces).
struct TeamClientWorkspace: Equatable, Identifiable {
    let id: Int
    let name: String
    let clientName: String
    let description: String
    let color: String
    let folderIds: [Int]
    let folders: [TeamGroupFolderRef]
    let channelIds: [Int]
    let channels: [TeamWorkspaceChannelRef]
    let memberIds: [Int]
    let members: [TeamGroupMemberRef]
    let groupIds: [Int]
    let groups: [TeamWorkspaceGroupRef]
    let createdAt: Int?

    init(id: Int, name: String, clientName: String = "", description: String = "",
         color: String = TeamAdminSecurityRules.defaultWorkspaceColor,
         folderIds: [Int] = [], folders: [TeamGroupFolderRef] = [],
         channelIds: [Int] = [], channels: [TeamWorkspaceChannelRef] = [],
         memberIds: [Int] = [], members: [TeamGroupMemberRef] = [],
         groupIds: [Int] = [], groups: [TeamWorkspaceGroupRef] = [], createdAt: Int? = nil) {
        self.id = id
        self.name = name
        self.clientName = clientName
        self.description = description
        self.color = TeamAdminSecurityRules.normalizeWorkspaceColor(color)
        self.folderIds = folderIds
        self.folders = folders
        self.channelIds = channelIds
        self.channels = channels
        self.memberIds = memberIds
        self.members = members
        self.groupIds = groupIds
        self.groups = groups
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.name = name
        self.clientName = (dict["client_name"] as? String) ?? ""
        self.description = (dict["description"] as? String) ?? ""
        self.color = TeamAdminSecurityRules.normalizeWorkspaceColor(dict["color"] as? String)
        let parsedFolders = (dict["folders"] as? [Any] ?? []).compactMap(TeamGroupFolderRef.init(json:))
        let parsedFolderIds = (dict["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.folders = parsedFolders
        self.folderIds = parsedFolderIds.isEmpty ? parsedFolders.map(\.folderId) : parsedFolderIds

        let parsedChannels = (dict["channels"] as? [Any] ?? []).compactMap(TeamWorkspaceChannelRef.init(json:))
        let parsedChannelIds = (dict["channel_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.channels = parsedChannels
        self.channelIds = parsedChannelIds.isEmpty ? parsedChannels.map(\.channelId) : parsedChannelIds

        let parsedMembers = (dict["members"] as? [Any] ?? []).compactMap(TeamGroupMemberRef.init(json:))
        let parsedMemberIds = (dict["member_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.members = parsedMembers
        self.memberIds = parsedMemberIds.isEmpty ? parsedMembers.map(\.userId) : parsedMemberIds

        let parsedGroups = (dict["groups"] as? [Any] ?? []).compactMap(TeamWorkspaceGroupRef.init(json:))
        let parsedGroupIds = (dict["group_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.groups = parsedGroups
        self.groupIds = parsedGroupIds.isEmpty ? parsedGroups.map(\.groupId) : parsedGroupIds

        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Response wrapper for GET /team/workspaces.
struct TeamWorkspacesPayload: Equatable {
    let workspaces: [TeamClientWorkspace]
    let canEdit: Bool

    init(workspaces: [TeamClientWorkspace] = [], canEdit: Bool = true) {
        self.workspaces = workspaces
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], dict["workspaces"] is [Any] else { return nil }
        self.workspaces = (dict["workspaces"] as? [Any] ?? []).compactMap(TeamClientWorkspace.init(json:))
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// Editable draft for creating or updating a TeamClientWorkspace.
struct TeamWorkspaceDraft: Equatable {
    var workspaceId: Int? = nil
    var name: String = ""
    var clientName: String = ""
    var description: String = ""
    var color: String = TeamAdminSecurityRules.defaultWorkspaceColor
    var folderIds: Set<Int> = []
    var channelIds: Set<Int> = []
    var memberIds: Set<Int> = []
    var groupIds: Set<Int> = []

    init(workspaceId: Int? = nil, name: String = "", clientName: String = "", description: String = "",
         color: String = TeamAdminSecurityRules.defaultWorkspaceColor,
         folderIds: Set<Int> = [], channelIds: Set<Int> = [], memberIds: Set<Int> = [], groupIds: Set<Int> = []) {
        self.workspaceId = workspaceId
        self.name = name
        self.clientName = clientName
        self.description = description
        self.color = color
        self.folderIds = folderIds
        self.channelIds = channelIds
        self.memberIds = memberIds
        self.groupIds = groupIds
    }

    init(workspace: TeamClientWorkspace) {
        self.workspaceId = workspace.id
        self.name = workspace.name
        self.clientName = workspace.clientName
        self.description = workspace.description
        self.color = workspace.color
        self.folderIds = Set(workspace.folderIds)
        self.channelIds = Set(workspace.channelIds)
        self.memberIds = Set(workspace.memberIds)
        self.groupIds = Set(workspace.groupIds)
    }
}

// MARK: - Models: Usage Dashboard (All Team Plans)

/// Top-level summary counters of GET /team/usage_dashboard.
struct TeamUsageDashboardSummary: Equatable {
    let totalTeammates: Int
    let activeTeammates: Int
    let activePct: Double
    let totalSites: Int
    let mostReadCount: Int
    let unreadSitesCount: Int

    var activeFraction: Double {
        min(1.0, max(0.0, activePct / 100.0))
    }

    init(totalTeammates: Int = 0, activeTeammates: Int = 0, activePct: Double = 0,
         totalSites: Int = 0, mostReadCount: Int = 0, unreadSitesCount: Int = 0) {
        self.totalTeammates = max(0, totalTeammates)
        self.activeTeammates = max(0, activeTeammates)
        self.activePct = max(0, min(100, activePct))
        self.totalSites = max(0, totalSites)
        self.mostReadCount = max(0, mostReadCount)
        self.unreadSitesCount = max(0, unreadSitesCount)
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.totalTeammates = max(0, TeamReadStatus.intValue(dict["total_teammates"]) ?? 0)
        self.activeTeammates = max(0, TeamReadStatus.intValue(dict["active_teammates"]) ?? 0)
        self.activePct = max(0, min(100, (dict["active_pct"] as? NSNumber)?.doubleValue ?? 0))
        self.totalSites = max(0, TeamReadStatus.intValue(dict["total_sites"]) ?? 0)
        self.mostReadCount = max(0, TeamReadStatus.intValue(dict["most_read_count"]) ?? 0)
        self.unreadSitesCount = max(0, TeamReadStatus.intValue(dict["unread_sites_count"]) ?? 0)
    }
}

/// One teammate's activity row inside TeamUsageDashboard.
struct TeamUsageDashboardTeammate: Equatable, Identifiable {
    let userId: Int
    let username: String
    let active: Bool
    let actions: Int
    let lastActiveAt: Int?

    var id: Int { userId }

    init(userId: Int, username: String, active: Bool = false, actions: Int = 0, lastActiveAt: Int? = nil) {
        self.userId = userId
        self.username = username
        self.active = active
        self.actions = max(0, actions)
        self.lastActiveAt = lastActiveAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.userId = userId
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "user-\(userId)"
        self.active = (dict["active"] as? NSNumber)?.boolValue == true
        self.actions = max(0, TeamReadStatus.intValue(dict["actions"]) ?? 0)
        self.lastActiveAt = TeamReadStatus.intValue(dict["last_active_at"])
    }
}

/// One team site row inside TeamUsageDashboard (most_read_sites or unread_sites).
struct TeamUsageDashboardSite: Equatable, Identifiable {
    let feedId: Int
    let title: String
    let feedAddress: String
    let folderId: Int?
    let folderTitle: String
    let storiesReceived: Int
    let reads: Int
    let lastStoryAt: Int?

    var id: Int { feedId }

    init(feedId: Int, title: String, feedAddress: String = "", folderId: Int? = nil, folderTitle: String = "",
         storiesReceived: Int = 0, reads: Int = 0, lastStoryAt: Int? = nil) {
        self.feedId = feedId
        self.title = title
        self.feedAddress = feedAddress
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.storiesReceived = max(0, storiesReceived)
        self.reads = max(0, reads)
        self.lastStoryAt = lastStoryAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let feedId = TeamReadStatus.intValue(dict["feed_id"]) else { return nil }
        self.feedId = feedId
        self.title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Feed #\(feedId)"
        self.feedAddress = (dict["feed_address"] as? String) ?? ""
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.storiesReceived = max(0, TeamReadStatus.intValue(dict["stories_received"]) ?? 0)
        self.reads = max(0, TeamReadStatus.intValue(dict["reads"]) ?? 0)
        self.lastStoryAt = TeamReadStatus.intValue(dict["last_story_at"])
    }
}

/// Complete Usage Dashboard response from GET /team/usage_dashboard?team_id=<id>&days=<7|30|90>.
struct TeamUsageDashboard: Equatable {
    let days: Int
    let summary: TeamUsageDashboardSummary
    let teammates: [TeamUsageDashboardTeammate]
    let mostReadSites: [TeamUsageDashboardSite]
    let unreadSites: [TeamUsageDashboardSite]

    init(days: Int = 30, summary: TeamUsageDashboardSummary = TeamUsageDashboardSummary(),
         teammates: [TeamUsageDashboardTeammate] = [], mostReadSites: [TeamUsageDashboardSite] = [],
         unreadSites: [TeamUsageDashboardSite] = []) {
        self.days = max(1, min(90, days))
        self.summary = summary
        self.teammates = teammates
        self.mostReadSites = mostReadSites
        self.unreadSites = unreadSites
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["summary"] is [String: Any] || dict["teammates"] is [Any] else { return nil }
        self.days = max(1, min(90, TeamReadStatus.intValue(dict["days"]) ?? 30))
        self.summary = TeamUsageDashboardSummary(json: dict["summary"])
        self.teammates = (dict["teammates"] as? [Any] ?? []).compactMap(TeamUsageDashboardTeammate.init(json:))
        self.mostReadSites = (dict["most_read_sites"] as? [Any] ?? []).compactMap(TeamUsageDashboardSite.init(json:))
        self.unreadSites = (dict["unread_sites"] as? [Any] ?? []).compactMap(TeamUsageDashboardSite.init(json:))
    }
}

// MARK: - Models: Auth & Security (Google/Microsoft OIDC & Built-in TOTP 2FA)

/// Supported social OIDC provider choice (Google Workspace or Microsoft Entra ID).
struct TeamSocialOIDCProviderOption: Equatable, Identifiable {
    let provider: String
    let displayName: String

    var id: String { provider }

    init(provider: String, displayName: String) {
        self.provider = provider
        self.displayName = displayName
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let provider = (dict["provider"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !provider.isEmpty else { return nil }
        self.provider = provider
        self.displayName = (dict["display_name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? provider
    }
}

/// Configured Google Workspace or Microsoft Entra OIDC sign-in for a team (all team plans).
struct TeamSocialOIDCConfig: Equatable {
    let provider: String
    let providerName: String
    let domain: String
    let tenantId: String
    let discoveryUrl: String
    let providers: [TeamSocialOIDCProviderOption]

    var isEnabled: Bool { !provider.isEmpty }

    init(provider: String = "", providerName: String = "", domain: String = "", tenantId: String = "",
         discoveryUrl: String = "", providers: [TeamSocialOIDCProviderOption] = TeamAdminSecurityRules.defaultSocialOIDCProviders) {
        self.provider = provider
        self.providerName = providerName
        self.domain = domain
        self.tenantId = tenantId
        self.discoveryUrl = discoveryUrl
        self.providers = providers.isEmpty ? TeamAdminSecurityRules.defaultSocialOIDCProviders : providers
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.provider = (dict["provider"] as? String) ?? ""
        self.providerName = (dict["provider_name"] as? String) ?? ""
        self.domain = (dict["domain"] as? String) ?? ""
        self.tenantId = (dict["tenant_id"] as? String) ?? ""
        self.discoveryUrl = (dict["discovery_url"] as? String) ?? ""
        let parsed = (dict["providers"] as? [Any] ?? []).compactMap(TeamSocialOIDCProviderOption.init(json:))
        self.providers = parsed.isEmpty ? TeamAdminSecurityRules.defaultSocialOIDCProviders : parsed
    }
}

/// Per-teammate 2FA enrollment compliance row inside TeamAuthSecurityState.
struct TeamTwoFactorTeammateStatus: Equatable, Identifiable {
    let userId: Int
    let username: String
    let twoFactorEnabled: Bool

    var id: Int { userId }

    init(userId: Int, username: String, twoFactorEnabled: Bool) {
        self.userId = userId
        self.username = username
        self.twoFactorEnabled = twoFactorEnabled
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        self.userId = userId
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "user-\(userId)"
        self.twoFactorEnabled = (dict["two_factor_enabled"] as? NSNumber)?.boolValue == true
    }
}

/// Complete response from GET /team/security/auth (and POST /team/security/social_oidc, /two_factor/require).
struct TeamAuthSecurityState: Equatable {
    let canEdit: Bool
    let twoFactorAvailable: Bool
    let requireTwoFactor: Bool
    let viewerTwoFactorEnabled: Bool
    let viewerRecoveryCodesRemaining: Int
    let enrolledCount: Int
    let memberCount: Int
    let teammates: [TeamTwoFactorTeammateStatus]
    let socialOidc: TeamSocialOIDCConfig

    var enrolledFraction: Double {
        guard memberCount > 0 else { return 0 }
        return min(1.0, max(0.0, Double(enrolledCount) / Double(memberCount)))
    }

    init(canEdit: Bool = true, twoFactorAvailable: Bool = true, requireTwoFactor: Bool = false,
         viewerTwoFactorEnabled: Bool = false, viewerRecoveryCodesRemaining: Int = 0,
         enrolledCount: Int = 0, memberCount: Int = 0,
         teammates: [TeamTwoFactorTeammateStatus] = [],
         socialOidc: TeamSocialOIDCConfig = TeamSocialOIDCConfig()) {
        self.canEdit = canEdit
        self.twoFactorAvailable = twoFactorAvailable
        self.requireTwoFactor = requireTwoFactor
        self.viewerTwoFactorEnabled = viewerTwoFactorEnabled
        self.viewerRecoveryCodesRemaining = max(0, viewerRecoveryCodesRemaining)
        self.enrolledCount = max(0, enrolledCount)
        self.memberCount = max(0, memberCount)
        self.teammates = teammates
        self.socialOidc = socialOidc
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["social_oidc"] is [String: Any] || dict["require_two_factor"] != nil || dict["teammates"] is [Any] else {
            return nil
        }
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        self.twoFactorAvailable = (dict["two_factor_available"] as? NSNumber)?.boolValue ?? true
        self.requireTwoFactor = (dict["require_two_factor"] as? NSNumber)?.boolValue == true
        self.viewerTwoFactorEnabled = (dict["viewer_two_factor_enabled"] as? NSNumber)?.boolValue == true
        self.viewerRecoveryCodesRemaining = max(0, TeamReadStatus.intValue(dict["viewer_recovery_codes_remaining"]) ?? 0)
        self.enrolledCount = max(0, TeamReadStatus.intValue(dict["enrolled_count"]) ?? 0)
        self.memberCount = max(0, TeamReadStatus.intValue(dict["member_count"]) ?? 0)
        self.teammates = (dict["teammates"] as? [Any] ?? []).compactMap(TeamTwoFactorTeammateStatus.init(json:))
        self.socialOidc = TeamSocialOIDCConfig(json: dict["social_oidc"])
    }
}

/// One-time TOTP enrollment secret & otpauth URI returned by POST /team/security/two_factor/start.
/// Held transiently in memory during setup and cleared on confirm, cancel, or team switch.
struct TeamTwoFactorEnrollment: Equatable {
    let enabled: Bool
    let secret: String
    let otpauthUri: String

    init(enabled: Bool = false, secret: String, otpauthUri: String) {
        self.enabled = enabled
        self.secret = secret
        self.otpauthUri = otpauthUri
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let secret = (dict["secret"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !secret.isEmpty,
              let uri = (dict["otpauth_uri"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !uri.isEmpty else { return nil }
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue == true
        self.secret = secret
        self.otpauthUri = uri
    }
}

/// One-time recovery codes returned by POST /team/security/two_factor/confirm.
struct TeamTwoFactorConfirmResult: Equatable {
    let enabled: Bool
    let recoveryCodes: [String]
    let recoveryCodesRemaining: Int

    init(enabled: Bool = true, recoveryCodes: [String], recoveryCodesRemaining: Int? = nil) {
        self.enabled = enabled
        self.recoveryCodes = recoveryCodes
        self.recoveryCodesRemaining = max(0, recoveryCodesRemaining ?? recoveryCodes.count)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let codes = (dict["recovery_codes"] as? [Any] ?? []).compactMap {
            ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
        guard (dict["enabled"] as? NSNumber)?.boolValue == true || !codes.isEmpty else { return nil }
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.recoveryCodes = codes
        self.recoveryCodesRemaining = max(0, TeamReadStatus.intValue(dict["recovery_codes_remaining"]) ?? codes.count)
    }
}

// MARK: - Models: Enterprise Compliance Suite

/// Wire format for Enterprise SIEM audit log webhook streaming (apps/team/models.py TeamSIEMStream).
enum TeamSIEMFormat: String, CaseIterable, Identifiable, Equatable {
    case json = "json"
    case cef = "cef"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .json: return "JSON"
        case .cef: return "CEF"
        }
    }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamSIEMFormat(rawValue: normalized) ?? .json
    }
}

/// Enterprise SIEM webhook stream configuration & delivery status (write-only auth token, hint only).
struct TeamSIEMStreamConfig: Equatable {
    let configured: Bool
    let eligible: Bool
    let endpointUrl: String
    let tokenHint: String
    let format: TeamSIEMFormat
    let enabled: Bool
    let eventsSent: Int
    let lastSentAt: Int?
    let lastStatusCode: Int?
    let lastError: String

    init(configured: Bool = false, eligible: Bool = false, endpointUrl: String = "", tokenHint: String = "",
         format: TeamSIEMFormat = .json, enabled: Bool = false, eventsSent: Int = 0,
         lastSentAt: Int? = nil, lastStatusCode: Int? = nil, lastError: String = "") {
        self.configured = configured
        self.eligible = eligible
        self.endpointUrl = endpointUrl
        self.tokenHint = tokenHint
        self.format = format
        self.enabled = enabled
        self.eventsSent = max(0, eventsSent)
        self.lastSentAt = lastSentAt
        self.lastStatusCode = lastStatusCode
        self.lastError = lastError
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.configured = (dict["configured"] as? NSNumber)?.boolValue == true
        self.eligible = (dict["eligible"] as? NSNumber)?.boolValue == true
        self.endpointUrl = (dict["endpoint_url"] as? String) ?? ""
        self.tokenHint = (dict["token_hint"] as? String) ?? ""
        self.format = TeamSIEMFormat(rawOrDefault: dict["format"] as? String)
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue == true
        self.eventsSent = max(0, TeamReadStatus.intValue(dict["events_sent"]) ?? 0)
        self.lastSentAt = TeamReadStatus.intValue(dict["last_sent_at"])
        self.lastStatusCode = TeamReadStatus.intValue(dict["last_status_code"])
        self.lastError = (dict["last_error"] as? String) ?? ""
    }
}

/// Result returned by POST /team/compliance/siem/test.
struct TeamSIEMTestResult: Equatable {
    let ok: Bool
    let statusCode: Int?
    let error: String
    let stream: TeamSIEMStreamConfig?

    init(ok: Bool, statusCode: Int? = nil, error: String = "", stream: TeamSIEMStreamConfig? = nil) {
        self.ok = ok
        self.statusCode = statusCode
        self.error = error
        self.stream = stream
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], dict["ok"] != nil else { return nil }
        self.ok = (dict["ok"] as? NSNumber)?.boolValue == true
        self.statusCode = TeamReadStatus.intValue(dict["status_code"])
        self.error = (dict["error"] as? String) ?? ""
        self.stream = dict["stream"] is [String: Any] ? TeamSIEMStreamConfig(json: dict["stream"]) : nil
    }
}

/// Enterprise IP allowlist configuration (CIDR ranges).
struct TeamIPAllowlistConfig: Equatable {
    let eligible: Bool
    let cidrs: [String]
    let enforced: Bool

    init(eligible: Bool = false, cidrs: [String] = [], enforced: Bool = false) {
        self.eligible = eligible
        self.cidrs = cidrs
        self.enforced = enforced
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.eligible = (dict["eligible"] as? NSNumber)?.boolValue == true
        self.cidrs = (dict["cidrs"] as? [Any] ?? []).compactMap {
            ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
        self.enforced = (dict["enforced"] as? NSNumber)?.boolValue == true
    }
}

/// Enterprise data retention policy (30...3650 days or nil for keep forever).
struct TeamRetentionPolicyConfig: Equatable {
    let eligible: Bool
    let retentionDays: Int?
    let minDays: Int
    let maxDays: Int

    init(eligible: Bool = false, retentionDays: Int? = nil,
         minDays: Int = TeamAdminSecurityRules.minRetentionDays,
         maxDays: Int = TeamAdminSecurityRules.maxRetentionDays) {
        self.eligible = eligible
        self.retentionDays = retentionDays
        self.minDays = minDays
        self.maxDays = maxDays
    }

    init(json: Any?) {
        let dict = json as? [String: Any] ?? [:]
        self.eligible = (dict["eligible"] as? NSNumber)?.boolValue == true
        self.retentionDays = TeamReadStatus.intValue(dict["retention_days"])
        self.minDays = TeamReadStatus.intValue(dict["min_days"]) ?? TeamAdminSecurityRules.minRetentionDays
        self.maxDays = TeamReadStatus.intValue(dict["max_days"]) ?? TeamAdminSecurityRules.maxRetentionDays
    }
}

/// One teammate sign-in history record (GET /team/compliance, GET /team/compliance/sign_ins).
struct TeamSignInEventItem: Equatable, Identifiable {
    let id: Int
    let userId: Int?
    let username: String
    let method: String
    let ipAddress: String
    let userAgent: String
    let success: Bool
    let blockedReason: String
    let createdAt: Int?

    init(id: Int, userId: Int? = nil, username: String, method: String = "password",
         ipAddress: String = "", userAgent: String = "", success: Bool = true,
         blockedReason: String = "", createdAt: Int? = nil) {
        self.id = id
        self.userId = userId
        self.username = username
        self.method = method
        self.ipAddress = ipAddress
        self.userAgent = userAgent
        self.success = success
        self.blockedReason = blockedReason
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]) else { return nil }
        self.id = id
        self.userId = TeamReadStatus.intValue(dict["user_id"])
        self.username = (dict["username"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? NBLocalization.text("Unknown")
        self.method = (dict["method"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "password"
        self.ipAddress = (dict["ip_address"] as? String) ?? ""
        self.userAgent = (dict["user_agent"] as? String) ?? ""
        self.success = (dict["success"] as? NSNumber)?.boolValue ?? true
        self.blockedReason = (dict["blocked_reason"] as? String) ?? ""
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Complete Enterprise compliance overview from GET /team/compliance.
struct TeamComplianceOverview: Equatable {
    let enterpriseEligible: Bool
    let siem: TeamSIEMStreamConfig
    let ipAllowlist: TeamIPAllowlistConfig
    let retention: TeamRetentionPolicyConfig
    let signInHistory: [TeamSignInEventItem]

    init(enterpriseEligible: Bool = false, siem: TeamSIEMStreamConfig = TeamSIEMStreamConfig(),
         ipAllowlist: TeamIPAllowlistConfig = TeamIPAllowlistConfig(),
         retention: TeamRetentionPolicyConfig = TeamRetentionPolicyConfig(),
         signInHistory: [TeamSignInEventItem] = []) {
        self.enterpriseEligible = enterpriseEligible
        self.siem = siem
        self.ipAllowlist = ipAllowlist
        self.retention = retention
        self.signInHistory = signInHistory
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              dict["enterprise_eligible"] != nil || dict["siem"] is [String: Any] else { return nil }
        self.enterpriseEligible = (dict["enterprise_eligible"] as? NSNumber)?.boolValue == true
        self.siem = TeamSIEMStreamConfig(json: dict["siem"])
        self.ipAllowlist = TeamIPAllowlistConfig(json: dict["ip_allowlist"])
        self.retention = TeamRetentionPolicyConfig(json: dict["retention"])
        self.signInHistory = (dict["sign_in_history"] as? [Any] ?? []).compactMap(TeamSignInEventItem.init(json:))
    }
}

// MARK: - Pure Rules, Validation, Formatting & Request Builders

enum TeamAdminSecurityRules {
    static let maxGroupNameLength = 80
    static let maxGroupDescriptionLength = 240
    static let maxWorkspaceNameLength = 120
    static let maxWorkspaceDescriptionLength = 1000
    static let defaultWorkspaceColor = "#3B6B46"
    static let workspaceColorSwatches = [
        "#3B6B46", "#2E6F95", "#7A4E9F", "#B85D3B",
        "#B48224", "#4A6572", "#9E3E54", "#3D7A72",
    ]
    static let usageWindowOptions = [7, 30, 90]
    static let auditCSVDayOptions = [30, 90, 365, 3650]
    static let retentionPresets: [Int?] = [nil, 30, 90, 180, 365, 2555]
    static let minRetentionDays = 30
    static let maxRetentionDays = 3650
    static let maxIpAllowlistEntries = 100
    static let maxSiemUrlLength = 764

    static let defaultSocialOIDCProviders: [TeamSocialOIDCProviderOption] = [
        TeamSocialOIDCProviderOption(provider: "google", displayName: "Google Workspace"),
        TeamSocialOIDCProviderOption(provider: "microsoft", displayName: "Microsoft Entra ID"),
    ]

    static var enterpriseBadgeText: String {
        NBLocalization.text("Premium Team Enterprise")
    }

    // MARK: Text & Color Normalization

    static func collapseWhitespace(_ raw: String) -> String {
        raw.components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
    }

    static func isValidHexColor(_ raw: String?) -> Bool {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              trimmed.count == 7,
              trimmed.hasPrefix("#") else { return false }
        return trimmed.dropFirst().allSatisfy { $0.isHexDigit }
    }

    static func normalizeWorkspaceColor(_ raw: String?) -> String {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              isValidHexColor(trimmed) else { return defaultWorkspaceColor }
        return trimmed.uppercased()
    }

    static func formatPercentage(_ value: Double) -> String {
        let clamped = max(0, min(100, value))
        if abs(clamped - clamped.rounded()) < 0.05 {
            return "\(Int(clamped.rounded()))%"
        }
        return String(format: "%.1f%%", clamped)
    }

    static func formatRetentionLabel(_ days: Int?) -> String {
        guard let days, days > 0 else {
            return NBLocalization.text("Keep forever")
        }
        if days == 2555 {
            return NBLocalization.text("7 years (2,555 days)")
        }
        return String(format: NBLocalization.text("%d days"), days)
    }

    static func signInMethodLabel(_ method: String) -> String {
        switch method.lowercased() {
        case "password": return NBLocalization.text("Password")
        case "sso", "saml", "oidc": return NBLocalization.text("Enterprise SSO")
        case "google": return NBLocalization.text("Google Workspace")
        case "microsoft": return NBLocalization.text("Microsoft Entra ID")
        case "2fa", "totp": return NBLocalization.text("Password + 2FA")
        case "recovery_code": return NBLocalization.text("Recovery code")
        default: return method
        }
    }

    // MARK: Validation

    static func validateGroup(name: String, description: String = "") -> String? {
        let clean = collapseWhitespace(name)
        if clean.isEmpty || clean.count > maxGroupNameLength {
            return NBLocalization.text("Give the group a name of up to 80 characters.")
        }
        if description.trimmingCharacters(in: .whitespacesAndNewlines).count > maxGroupDescriptionLength {
            return NBLocalization.text("Keep the group description under 240 characters.")
        }
        return nil
    }

    static func validateIdpSyncJSON(_ raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let data = trimmed.data(using: .utf8),
              let parsed = try? JSONSerialization.jsonObject(with: data),
              parsed is [Any] else {
            return NBLocalization.text("Enter a valid JSON array of groups to sync from your identity provider.")
        }
        return nil
    }

    static func validateWorkspace(name: String, clientName: String = "", description: String = "") -> String? {
        let clean = collapseWhitespace(name)
        if clean.isEmpty || clean.count > maxWorkspaceNameLength {
            return NBLocalization.text("Give the client workspace a name of up to 120 characters.")
        }
        if collapseWhitespace(clientName).count > maxWorkspaceNameLength {
            return NBLocalization.text("Keep the client name under 120 characters.")
        }
        if description.trimmingCharacters(in: .whitespacesAndNewlines).count > maxWorkspaceDescriptionLength {
            return NBLocalization.text("Keep the workspace description under 1,000 characters.")
        }
        return nil
    }

    private static let domainRegex = try? NSRegularExpression(
        pattern: "^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
    )
    private static let tenantRegex = try? NSRegularExpression(pattern: "^[A-Za-z0-9._-]{2,120}$")

    static func validateSocialOIDC(provider: String, domain: String = "", tenantId: String = "") -> String? {
        let cleanProv = provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !cleanProv.isEmpty && cleanProv != "google" && cleanProv != "microsoft" {
            return NBLocalization.text("Choose Google Workspace or Microsoft Entra ID with a valid domain.")
        }
        let cleanDomain = domain.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !cleanDomain.isEmpty {
            let range = NSRange(cleanDomain.startIndex..<cleanDomain.endIndex, in: cleanDomain)
            if domainRegex?.firstMatch(in: cleanDomain, range: range) == nil {
                return NBLocalization.text("Choose Google Workspace or Microsoft Entra ID with a valid domain.")
            }
        }
        let cleanTenant = tenantId.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanProv == "microsoft" && !cleanTenant.isEmpty {
            let range = NSRange(cleanTenant.startIndex..<cleanTenant.endIndex, in: cleanTenant)
            if tenantRegex?.firstMatch(in: cleanTenant, range: range) == nil {
                return NBLocalization.text("Enter a valid Microsoft Entra tenant ID or leave blank for common.")
            }
        }
        return nil
    }

    static func validateTwoFactorCode(_ raw: String, allowRecoveryCode: Bool = false) -> String? {
        let compact = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: " ", with: "")
            .replacingOccurrences(of: "-", with: "")
        if compact.count == 6, compact.allSatisfy(\.isNumber) {
            return nil
        }
        if allowRecoveryCode, compact.count >= 6, compact.count <= 16, compact.allSatisfy({ $0.isLetter || $0.isNumber }) {
            return nil
        }
        return NBLocalization.text("That 6-digit authenticator code or recovery code isn't valid.")
    }

    static func validateSIEMStream(endpointUrl: String, format: TeamSIEMFormat) -> String? {
        let trimmed = endpointUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.lowercased().hasPrefix("https://"),
              trimmed.count <= maxSiemUrlLength,
              let url = URL(string: trimmed),
              let host = url.host,
              !host.isEmpty else {
            return NBLocalization.text("Enter a public https:// SIEM endpoint URL and choose JSON or CEF format.")
        }
        _ = format
        return nil
    }

    /// Parses comma, semicolon, or newline separated IPv4/IPv6 addresses and CIDR ranges.
    static func parseIPAllowlist(_ raw: String) -> (cidrs: [String], error: String?) {
        let separators = CharacterSet(charactersIn: ",;\r\n")
        let tokens = raw.components(separatedBy: separators)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        var seen: Set<String> = []
        var result: [String] = []
        for token in tokens {
            guard isValidIPOrCIDR(token) else {
                return ([], NBLocalization.text("Enter valid IPv4 or IPv6 addresses or CIDR ranges (e.g. 203.0.113.0/24)."))
            }
            if !seen.contains(token) {
                seen.insert(token)
                result.append(token)
            }
        }
        if result.count > maxIpAllowlistEntries {
            return ([], NBLocalization.text("Enter up to 100 IP addresses or CIDR ranges."))
        }
        return (result, nil)
    }

    static func isValidIPOrCIDR(_ entry: String) -> Bool {
        let parts = entry.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count == 1 || parts.count == 2 else { return false }
        let address = String(parts[0])
        var v4 = in_addr()
        var v6 = in6_addr()
        let isV4 = address.withCString { inet_pton(AF_INET, $0, &v4) } == 1
        let isV6 = !isV4 && address.withCString { inet_pton(AF_INET6, $0, &v6) } == 1
        guard isV4 || isV6 else { return false }
        if parts.count == 1 { return true }
        guard let prefix = Int(parts[1]), prefix >= 0 else { return false }
        return isV4 ? prefix <= 32 : prefix <= 128
    }

    static func validateRetentionDays(_ retentionDays: Int?) -> String? {
        guard let days = retentionDays else { return nil }
        if days < minRetentionDays || days > maxRetentionDays {
            return NBLocalization.text("Choose between 30 and 3,650 days, or leave blank to keep forever.")
        }
        return nil
    }

    // MARK: Request & Export URL Builders

    static func groupsListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/groups", parameters: ["team_id": String(teamId)])
    }

    static func groupSaveRequest(teamId: Int, draft: TeamGroupDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": collapseWhitespace(draft.name),
            "description": draft.description.trimmingCharacters(in: .whitespacesAndNewlines),
            "members_present": "1",
            "folders_present": "1",
        ]
        if let groupId = draft.groupId {
            params["group_id"] = String(groupId)
        }
        var lists: [String: [String]] = [:]
        if !draft.memberIds.isEmpty {
            lists["member_ids"] = draft.memberIds.sorted().map(String.init)
        }
        if !draft.folderIds.isEmpty {
            lists["folder_ids"] = draft.folderIds.sorted().map(String.init)
        }
        return TeamMenuRequest(path: "/team/groups/save", parameters: params, lists: lists)
    }

    static func groupDeleteRequest(teamId: Int, groupId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/groups/delete", parameters: [
            "team_id": String(teamId),
            "group_id": String(groupId),
        ])
    }

    static func groupsIdpSyncRequest(teamId: Int, groupsJSON: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/groups/idp_sync", parameters: [
            "team_id": String(teamId),
            "groups_json": groupsJSON.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
    }

    static func workspacesListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/workspaces", parameters: ["team_id": String(teamId)])
    }

    static func workspaceSaveRequest(teamId: Int, draft: TeamWorkspaceDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": collapseWhitespace(draft.name),
            "client_name": collapseWhitespace(draft.clientName),
            "description": draft.description.trimmingCharacters(in: .whitespacesAndNewlines),
            "color": normalizeWorkspaceColor(draft.color),
        ]
        if let workspaceId = draft.workspaceId {
            params["workspace_id"] = String(workspaceId)
        }
        var lists: [String: [String]] = [:]
        if !draft.folderIds.isEmpty {
            lists["folder_ids"] = draft.folderIds.sorted().map(String.init)
        }
        if !draft.channelIds.isEmpty {
            lists["channel_ids"] = draft.channelIds.sorted().map(String.init)
        }
        if !draft.memberIds.isEmpty {
            lists["member_ids"] = draft.memberIds.sorted().map(String.init)
        }
        if !draft.groupIds.isEmpty {
            lists["group_ids"] = draft.groupIds.sorted().map(String.init)
        }
        return TeamMenuRequest(path: "/team/workspaces/save", parameters: params, lists: lists)
    }

    static func workspaceDeleteRequest(teamId: Int, workspaceId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/workspaces/delete", parameters: [
            "team_id": String(teamId),
            "workspace_id": String(workspaceId),
        ])
    }

    static func usageDashboardRequest(teamId: Int, days: Int = 30) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/usage_dashboard", parameters: [
            "team_id": String(teamId),
            "days": String(max(1, min(90, days))),
        ])
    }

    static func authSecurityGetRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/security/auth", parameters: ["team_id": String(teamId)])
    }

    static func socialOIDCSaveRequest(teamId: Int, provider: String, domain: String = "",
                                      tenantId: String = "") -> TeamMenuRequest {
        let cleanProv = provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return TeamMenuRequest(path: "/team/security/social_oidc", parameters: [
            "team_id": String(teamId),
            "provider": cleanProv,
            "domain": cleanProv.isEmpty ? "" : domain.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
            "tenant_id": cleanProv == "microsoft" ? tenantId.trimmingCharacters(in: .whitespacesAndNewlines) : "",
        ])
    }

    static func requireTwoFactorRequest(teamId: Int, required: Bool) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/security/two_factor/require", parameters: [
            "team_id": String(teamId),
            "required": required ? "1" : "0",
        ])
    }

    static func twoFactorStartRequest() -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/security/two_factor/start", parameters: [:])
    }

    static func twoFactorConfirmRequest(code: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/security/two_factor/confirm", parameters: [
            "code": code.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
    }

    static func twoFactorDisableRequest(code: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/security/two_factor/disable", parameters: [
            "code": code.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
    }

    static func complianceOverviewRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/compliance", parameters: ["team_id": String(teamId)])
    }

    /// Relative download path for GET /team/compliance/audit_csv?team_id=<id>&days=<days>.
    static func auditCSVExportPath(teamId: Int, days: Int = 90) -> String {
        let clamped = max(1, min(maxRetentionDays, days))
        return "/team/compliance/audit_csv?team_id=\(teamId)&days=\(clamped)"
    }

    /// Absolute download URL for Enterprise audit log CSV export.
    static func auditCSVExportURL(baseURL: String, teamId: Int, days: Int = 90) -> URL? {
        let trimmed = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let cleanBase = trimmed.hasSuffix("/") ? String(trimmed.dropLast()) : trimmed
        return URL(string: cleanBase + auditCSVExportPath(teamId: teamId, days: days))
    }

    /// Write-only SIEM save request: omits `auth_token` when blank so updating preserves the sealed server token.
    static func siemSaveRequest(teamId: Int, endpointUrl: String, authToken: String = "",
                                format: TeamSIEMFormat = .json, enabled: Bool = true) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "endpoint_url": endpointUrl.trimmingCharacters(in: .whitespacesAndNewlines),
            "format": format.rawValue,
            "enabled": enabled ? "1" : "0",
        ]
        let cleanToken = authToken.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanToken.isEmpty {
            params["auth_token"] = cleanToken
        }
        return TeamMenuRequest(path: "/team/compliance/siem/save", parameters: params)
    }

    static func siemDeleteRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/compliance/siem/delete", parameters: ["team_id": String(teamId)])
    }

    static func siemTestRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/compliance/siem/test", parameters: ["team_id": String(teamId)])
    }

    static func signInHistoryRequest(teamId: Int, userId: Int? = nil, limit: Int = 100) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "limit": String(max(1, min(200, limit))),
        ]
        if let userId {
            params["user_id"] = String(userId)
        }
        return TeamMenuRequest(path: "/team/compliance/sign_ins", parameters: params)
    }

    static func ipAllowlistSaveRequest(teamId: Int, cidrs: [String]) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/compliance/ip_allowlist", parameters: [
            "team_id": String(teamId),
            "cidrs": cidrs.joined(separator: "\n"),
        ])
    }

    static func retentionSaveRequest(teamId: Int, retentionDays: Int?) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/compliance/retention", parameters: [
            "team_id": String(teamId),
            "retention_days": retentionDays.map(String.init) ?? "",
        ])
    }

    /// Relative download path for GET /team/compliance/full_export?team_id=<id>.
    static func fullExportPath(teamId: Int) -> String {
        "/team/compliance/full_export?team_id=\(teamId)"
    }

    /// Absolute download URL for Enterprise full team ZIP export.
    static func fullExportURL(baseURL: String, teamId: Int) -> URL? {
        let trimmed = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let cleanBase = trimmed.hasSuffix("/") ? String(trimmed.dropLast()) : trimmed
        return URL(string: cleanBase + fullExportPath(teamId: teamId))
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing all Step 23 Admin & Security endpoints for one team (matching TeamSearchAIModel).
@MainActor final class TeamAdminSecurityModel: ObservableObject {
    // Team Groups & Enterprise IdP Group Sync
    @Published private(set) var groups: [TeamAdminGroup] = []
    @Published private(set) var groupsLoaded = false
    @Published private(set) var idpSyncEligible = false
    @Published private(set) var groupsCanEdit = true
    @Published private(set) var groupsLoading = false
    @Published private(set) var groupSaving = false
    @Published private(set) var groupsError: String?
    @Published private(set) var groupBusyIds: Set<Int> = []
    @Published private(set) var idpSyncing = false
    @Published private(set) var idpSyncResult: TeamIdpSyncResult?
    @Published private(set) var idpSyncError: String?

    // Client Workspaces
    @Published private(set) var workspaces: [TeamClientWorkspace] = []
    @Published private(set) var workspacesCanEdit = true
    @Published private(set) var workspacesLoading = false
    @Published private(set) var workspaceSaving = false
    @Published private(set) var workspacesError: String?
    @Published private(set) var workspaceBusyIds: Set<Int> = []

    // Usage Dashboard (all team plans)
    @Published private(set) var usageDashboard: TeamUsageDashboard?
    @Published private(set) var usageDays: Int = 30
    @Published private(set) var usageLoading = false
    @Published private(set) var usageError: String?

    // Auth & Security (Google/Microsoft OIDC & Built-in TOTP 2FA)
    @Published private(set) var authState: TeamAuthSecurityState?
    @Published private(set) var authLoading = false
    @Published private(set) var authSaving = false
    @Published private(set) var authError: String?
    @Published private(set) var twoFactorBusy = false
    @Published private(set) var twoFactorError: String?
    @Published private(set) var pendingEnrollment: TeamTwoFactorEnrollment?
    @Published private(set) var confirmedRecoveryCodes: [String] = []

    // Enterprise Compliance Suite
    @Published private(set) var compliance: TeamComplianceOverview?
    @Published private(set) var complianceLoading = false
    @Published private(set) var complianceError: String?
    @Published private(set) var siemSaving = false
    @Published private(set) var siemTesting = false
    @Published private(set) var siemError: String?
    @Published private(set) var lastSIEMTest: TeamSIEMTestResult?
    @Published private(set) var signIns: [TeamSignInEventItem] = []
    @Published private(set) var signInsLoading = false
    @Published private(set) var signInsError: String?
    @Published private(set) var signInsFilterUserId: Int? = nil
    @Published private(set) var ipAllowlistSaving = false
    @Published private(set) var ipAllowlistError: String?
    @Published private(set) var retentionSaving = false
    @Published private(set) var retentionError: String?

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    private func prepareTeam(_ teamId: Int) {
        if self.teamId != teamId {
            reset(teamId: teamId)
        }
    }

    func loadGroupsAndWorkspaces(teamId: Int) {
        prepareTeam(teamId)
        loadGroups(teamId: teamId)
        loadWorkspaces(teamId: teamId)
    }

    func loadUsage(teamId: Int) {
        prepareTeam(teamId)
        loadUsageDashboard(teamId: teamId, days: usageDays)
    }

    func loadSecurity(teamId: Int) {
        prepareTeam(teamId)
        loadAuthSecurity(teamId: teamId)
        loadCompliance(teamId: teamId)
    }

    func load(teamId: Int) {
        loadGroupsAndWorkspaces(teamId: teamId)
        loadUsage(teamId: teamId)
        loadSecurity(teamId: teamId)
    }

    private func reset(teamId: Int) {
        self.teamId = teamId
        groups = []
        groupsLoaded = false
        idpSyncEligible = false
        groupsCanEdit = true
        groupsError = nil
        groupBusyIds = []
        idpSyncResult = nil
        idpSyncError = nil

        workspaces = []
        workspacesCanEdit = true
        workspacesError = nil
        workspaceBusyIds = []

        usageDashboard = nil
        usageDays = 30
        usageError = nil

        authState = nil
        authError = nil
        twoFactorError = nil
        pendingEnrollment = nil
        confirmedRecoveryCodes = []

        compliance = nil
        complianceError = nil
        siemError = nil
        lastSIEMTest = nil
        signIns = []
        signInsError = nil
        signInsFilterUserId = nil
        ipAllowlistError = nil
        retentionError = nil
    }

    // MARK: Team Groups & IdP Group Sync

    func loadGroups(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        groupsLoading = true
        groupsError = nil
        let req = TeamAdminSecurityRules.groupsListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.groupsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let payload = TeamGroupsPayload(json: dict) else {
                self.groupsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.groups = payload.groups
            self.groupsLoaded = true
            self.idpSyncEligible = payload.idpSyncEligible
            self.groupsCanEdit = payload.canEdit
        }
    }

    func saveGroup(_ draft: TeamGroupDraft, completion: ((TeamAdminGroup?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateGroup(name: draft.name, description: draft.description) {
            groupsError = err
            completion?(nil, err)
            return
        }
        if let gid = draft.groupId { groupBusyIds.insert(gid) }
        groupSaving = true
        groupsError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.groupSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let gid = draft.groupId { self.groupBusyIds.remove(gid) }
            self.groupSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.groupsError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let payload = TeamGroupsPayload(json: dict) {
                self.groups = payload.groups
                self.groupsLoaded = true
                self.idpSyncEligible = payload.idpSyncEligible
                self.groupsCanEdit = payload.canEdit
            }
            let saved = TeamAdminGroup(json: dict["group"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Group saved"))
            completion?(saved, nil)
        }
    }

    func deleteGroup(groupId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        groupBusyIds.insert(groupId)
        groupsError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamAdminSecurityRules.groupDeleteRequest(teamId: teamId, groupId: groupId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.groupBusyIds.remove(groupId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.groupsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let payload = TeamGroupsPayload(json: dict) {
                self.groups = payload.groups
                self.idpSyncEligible = payload.idpSyncEligible
                self.groupsCanEdit = payload.canEdit
            } else {
                self.groups.removeAll { $0.id == groupId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Group removed"))
            completion?(nil)
        }
    }

    func syncIdpGroups(groupsJSON: String, completion: ((TeamIdpSyncResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateIdpSyncJSON(groupsJSON) {
            idpSyncError = err
            completion?(nil, err)
            return
        }
        idpSyncing = true
        idpSyncError = nil
        dialog?.showSaving(NBLocalization.text("Syncing groups..."))
        let req = TeamAdminSecurityRules.groupsIdpSyncRequest(teamId: teamId, groupsJSON: groupsJSON)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.idpSyncing = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let result = TeamIdpSyncResult(json: dict) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.idpSyncError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.idpSyncResult = result
            self.groups = result.groups
            self.groupsLoaded = true
            self.idpSyncEligible = result.idpSyncEligible
            self.groupsCanEdit = result.canEdit
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("IdP groups synced"))
            completion?(result, nil)
        }
    }

    // MARK: Client Workspaces

    func loadWorkspaces(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        workspacesLoading = true
        workspacesError = nil
        let req = TeamAdminSecurityRules.workspacesListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.workspacesLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let payload = TeamWorkspacesPayload(json: dict) else {
                self.workspacesError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.workspaces = payload.workspaces
            self.workspacesCanEdit = payload.canEdit
        }
    }

    func saveWorkspace(_ draft: TeamWorkspaceDraft, completion: ((TeamClientWorkspace?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateWorkspace(
            name: draft.name, clientName: draft.clientName, description: draft.description
        ) {
            workspacesError = err
            completion?(nil, err)
            return
        }
        if let wid = draft.workspaceId { workspaceBusyIds.insert(wid) }
        workspaceSaving = true
        workspacesError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.workspaceSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let wid = draft.workspaceId { self.workspaceBusyIds.remove(wid) }
            self.workspaceSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.workspacesError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["workspaces"] as? [Any] {
                self.workspaces = list.compactMap(TeamClientWorkspace.init(json:))
            }
            let saved = TeamClientWorkspace(json: dict["workspace"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Workspace saved"))
            completion?(saved, nil)
        }
    }

    func deleteWorkspace(workspaceId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        workspaceBusyIds.insert(workspaceId)
        workspacesError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamAdminSecurityRules.workspaceDeleteRequest(teamId: teamId, workspaceId: workspaceId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.workspaceBusyIds.remove(workspaceId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.workspacesError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["workspaces"] as? [Any] {
                self.workspaces = list.compactMap(TeamClientWorkspace.init(json:))
            } else {
                self.workspaces.removeAll { $0.id == workspaceId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Workspace removed"))
            completion?(nil)
        }
    }

    // MARK: Usage Dashboard (All Team Plans)

    func loadUsageDashboard(teamId: Int? = nil, days: Int = 30) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let clampedDays = max(1, min(90, days))
        usageDays = clampedDays
        usageLoading = true
        usageError = nil
        let req = TeamAdminSecurityRules.usageDashboardRequest(teamId: targetTeamId, days: clampedDays)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.usageLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamUsageDashboard(json: dict["dashboard"]) else {
                self.usageError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.usageDashboard = parsed
        }
    }

    // MARK: Auth & Security (Google/Microsoft OIDC & Built-in TOTP 2FA)

    func loadAuthSecurity(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        authLoading = true
        authError = nil
        let req = TeamAdminSecurityRules.authSecurityGetRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.authLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamAuthSecurityState(json: dict["auth"]) else {
                self.authError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.authState = parsed
        }
    }

    func saveSocialOIDC(provider: String, domain: String = "", tenantId: String = "",
                        completion: ((TeamAuthSecurityState?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateSocialOIDC(
            provider: provider, domain: domain, tenantId: tenantId
        ) {
            authError = err
            completion?(nil, err)
            return
        }
        authSaving = true
        authError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.socialOIDCSaveRequest(
            teamId: teamId, provider: provider, domain: domain, tenantId: tenantId
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.authSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamAuthSecurityState(json: dict["auth"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.authError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.authState = parsed
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Sign-in updated"))
            completion?(parsed, nil)
        }
    }

    func setRequireTwoFactor(_ required: Bool,
                             completion: ((TeamAuthSecurityState?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        authSaving = true
        authError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.requireTwoFactorRequest(teamId: teamId, required: required)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.authSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamAuthSecurityState(json: dict["auth"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.authError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.authState = parsed
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("2FA policy updated"))
            completion?(parsed, nil)
        }
    }

    func startTwoFactorEnrollment(completion: ((TeamTwoFactorEnrollment?, String?) -> Void)? = nil) {
        twoFactorBusy = true
        twoFactorError = nil
        confirmedRecoveryCodes = []
        let req = TeamAdminSecurityRules.twoFactorStartRequest()
        requests.post(req) { [weak self] response in
            guard let self else { return }
            self.twoFactorBusy = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let enrollment = TeamTwoFactorEnrollment(json: dict["two_factor"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.twoFactorError = err
                completion?(nil, err)
                return
            }
            self.pendingEnrollment = enrollment
            completion?(enrollment, nil)
        }
    }

    func cancelTwoFactorEnrollment() {
        pendingEnrollment = nil
        twoFactorError = nil
    }

    func dismissRecoveryCodes() {
        confirmedRecoveryCodes = []
    }

    func confirmTwoFactorEnrollment(code: String,
                                    completion: ((TeamTwoFactorConfirmResult?, String?) -> Void)? = nil) {
        if let err = TeamAdminSecurityRules.validateTwoFactorCode(code, allowRecoveryCode: false) {
            twoFactorError = err
            completion?(nil, err)
            return
        }
        twoFactorBusy = true
        twoFactorError = nil
        let req = TeamAdminSecurityRules.twoFactorConfirmRequest(code: code)
        requests.post(req) { [weak self] response in
            guard let self else { return }
            self.twoFactorBusy = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let result = TeamTwoFactorConfirmResult(json: dict["two_factor"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.twoFactorError = err
                completion?(nil, err)
                return
            }
            self.pendingEnrollment = nil
            self.confirmedRecoveryCodes = result.recoveryCodes
            self.dialog?.showStatus(NBLocalization.text("2FA enabled"))
            if let teamId = self.teamId {
                self.loadAuthSecurity(teamId: teamId)
            }
            completion?(result, nil)
        }
    }

    func disableTwoFactor(code: String, completion: ((String?) -> Void)? = nil) {
        if let err = TeamAdminSecurityRules.validateTwoFactorCode(code, allowRecoveryCode: true) {
            twoFactorError = err
            completion?(err)
            return
        }
        twoFactorBusy = true
        twoFactorError = nil
        let req = TeamAdminSecurityRules.twoFactorDisableRequest(code: code)
        requests.post(req) { [weak self] response in
            guard let self else { return }
            self.twoFactorBusy = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.twoFactorError = err
                completion?(err)
                return
            }
            self.pendingEnrollment = nil
            self.confirmedRecoveryCodes = []
            self.dialog?.showStatus(NBLocalization.text("2FA disabled"))
            if let teamId = self.teamId {
                self.loadAuthSecurity(teamId: teamId)
            }
            completion?(nil)
        }
    }

    // MARK: Enterprise Compliance Suite

    func loadCompliance(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        complianceLoading = true
        complianceError = nil
        let req = TeamAdminSecurityRules.complianceOverviewRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.complianceLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamComplianceOverview(json: dict) else {
                self.complianceError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.compliance = parsed
            self.signIns = parsed.signInHistory
        }
    }

    func saveSIEMStream(endpointUrl: String, authToken: String = "", format: TeamSIEMFormat = .json,
                        enabled: Bool = true, completion: ((TeamSIEMStreamConfig?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateSIEMStream(endpointUrl: endpointUrl, format: format) {
            siemError = err
            completion?(nil, err)
            return
        }
        siemSaving = true
        siemError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.siemSaveRequest(
            teamId: teamId, endpointUrl: endpointUrl, authToken: authToken, format: format, enabled: enabled
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.siemSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.siemError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let updated = TeamSIEMStreamConfig(json: dict["siem"])
            self.updateComplianceSIEM(updated)
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("SIEM stream saved"))
            completion?(updated, nil)
        }
    }

    func deleteSIEMStream(completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        siemSaving = true
        siemError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamAdminSecurityRules.siemDeleteRequest(teamId: teamId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.siemSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.siemError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            let updated = TeamSIEMStreamConfig(json: dict["siem"])
            self.lastSIEMTest = nil
            self.updateComplianceSIEM(updated)
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("SIEM stream removed"))
            completion?(nil)
        }
    }

    func testSIEMStream(completion: ((TeamSIEMTestResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        siemTesting = true
        siemError = nil
        dialog?.showSaving(NBLocalization.text("Testing SIEM..."))
        let req = TeamAdminSecurityRules.siemTestRequest(teamId: teamId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.siemTesting = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let result = TeamSIEMTestResult(json: dict) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.siemError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.lastSIEMTest = result
            if let updated = result.stream {
                self.updateComplianceSIEM(updated)
            }
            self.dialog?.showStatus(result.ok ? NBLocalization.text("SIEM test delivered") : NBLocalization.text("SIEM test failed"))
            completion?(result, nil)
        }
    }

    func loadSignInHistory(teamId: Int? = nil, userId: Int? = nil, limit: Int = 100) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        signInsFilterUserId = userId
        signInsLoading = true
        signInsError = nil
        let req = TeamAdminSecurityRules.signInHistoryRequest(teamId: targetTeamId, userId: userId, limit: limit)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.signInsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.signInsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.signIns = (dict["events"] as? [Any] ?? []).compactMap(TeamSignInEventItem.init(json:))
        }
    }

    func saveIPAllowlist(rawText: String, completion: ((TeamIPAllowlistConfig?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        let parsed = TeamAdminSecurityRules.parseIPAllowlist(rawText)
        if let err = parsed.error {
            ipAllowlistError = err
            completion?(nil, err)
            return
        }
        ipAllowlistSaving = true
        ipAllowlistError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.ipAllowlistSaveRequest(teamId: teamId, cidrs: parsed.cidrs)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.ipAllowlistSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.ipAllowlistError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let updated = TeamIPAllowlistConfig(json: dict["ip_allowlist"])
            self.updateComplianceIPAllowlist(updated)
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("IP allowlist saved"))
            completion?(updated, nil)
        }
    }

    func saveRetentionPolicy(days: Int?, completion: ((TeamRetentionPolicyConfig?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAdminSecurityRules.validateRetentionDays(days) {
            retentionError = err
            completion?(nil, err)
            return
        }
        retentionSaving = true
        retentionError = nil
        dialog?.showSaving()
        let req = TeamAdminSecurityRules.retentionSaveRequest(teamId: teamId, retentionDays: days)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.retentionSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.retentionError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let updated = TeamRetentionPolicyConfig(json: dict["retention"])
            self.updateComplianceRetention(updated)
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Retention saved"))
            completion?(updated, nil)
        }
    }

    private func updateComplianceSIEM(_ siem: TeamSIEMStreamConfig) {
        guard let current = compliance else { return }
        compliance = TeamComplianceOverview(
            enterpriseEligible: current.enterpriseEligible,
            siem: siem,
            ipAllowlist: current.ipAllowlist,
            retention: current.retention,
            signInHistory: current.signInHistory
        )
    }

    private func updateComplianceIPAllowlist(_ ipAllowlist: TeamIPAllowlistConfig) {
        guard let current = compliance else { return }
        compliance = TeamComplianceOverview(
            enterpriseEligible: current.enterpriseEligible,
            siem: current.siem,
            ipAllowlist: ipAllowlist,
            retention: current.retention,
            signInHistory: current.signInHistory
        )
    }

    private func updateComplianceRetention(_ retention: TeamRetentionPolicyConfig) {
        guard let current = compliance else { return }
        compliance = TeamComplianceOverview(
            enterpriseEligible: current.enterpriseEligible,
            siem: current.siem,
            ipAllowlist: current.ipAllowlist,
            retention: retention,
            signInHistory: current.signInHistory
        )
    }
}
