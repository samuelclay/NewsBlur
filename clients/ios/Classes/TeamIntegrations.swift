//
//  TeamIntegrations.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamIntegrations.swift: Models, pure validation/parsing/URL helpers, request builders, and observable
/// network state for Step 25 ("Integrations", Section 19 — Team API keys, MCP/CLI config, 8-provider
/// outbound story connectors, Zapier/IFTTT/n8n automation hooks & polling triggers, Microsoft Teams
/// Workflows Adaptive Card channels & App Manifest v1.17, and live On-Duty .ics/webcal calendar feed)
/// on iOS and macOS, mirroring apps/team/{api_keys,connectors,calendar_feed,channel_providers,views}.py.
///
/// Flat-team principle: every active teammate (Owner and Member) sees and manages Integrations and can
/// push visible team stories to configured connectors. Secret hygiene: one-time raw Team API keys
/// (`nb_team_...`) live strictly in transient memory and are cleared on dismiss, sheet close, team switch,
/// or key revocation; connector credentials and hook URLs are write-only and never echoed back.

// MARK: - Models: API Keys & MCP / CLI Config

/// Permission scope for a Team API key (`apps/team/models.py` TeamAPIKey.SCOPES).
/// Higher scopes implicitly include lower scopes (`write` > `triage` > `read`).
enum TeamAPIKeyScope: String, CaseIterable, Identifiable, Equatable {
    case read = "read"
    case triage = "triage"
    case write = "write"

    var id: String { rawValue }

    var rank: Int {
        switch self {
        case .read: return 1
        case .triage: return 2
        case .write: return 3
        }
    }

    var displayName: String {
        switch self {
        case .read: return NBLocalization.text("Read")
        case .triage: return NBLocalization.text("Triage")
        case .write: return NBLocalization.text("Write")
        }
    }

    var summary: String {
        switch self {
        case .read: return NBLocalization.text("List folders, read stories, search archive, and check coverage.")
        case .triage: return NBLocalization.text("Includes Read, plus claim stories, set status, mark must-read, and comment.")
        case .write: return NBLocalization.text("Includes Read and Triage, plus manage automation hooks and push to connectors.")
        }
    }
}

/// One folder attached to a folder-scoped Team API key (`api_keys[].folders[]`).
struct TeamAPIKeyFolderRef: Equatable, Identifiable {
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
        let rawTitle = (dict["title"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.title = rawTitle.isEmpty ? String(format: NBLocalization.text("Folder #%d"), folderId) : rawTitle
    }
}

/// One active team-owned API key returned by `GET /team/integrations` or `POST /team/integrations/api_keys/create`.
/// Never contains the raw secret key (`nb_team_...`).
struct TeamAPIKeyItem: Equatable, Identifiable {
    let id: Int
    let name: String
    let keyPrefix: String
    let scopes: [String]
    let folderIds: [Int]
    let folders: [TeamAPIKeyFolderRef]
    let enabled: Bool
    let requestCount: Int
    let lastUsedAt: Int?
    let createdBy: String?
    let createdAt: Int?
    let revokedAt: Int?

    init(id: Int, name: String, keyPrefix: String, scopes: [String] = ["read"], folderIds: [Int] = [],
         folders: [TeamAPIKeyFolderRef] = [], enabled: Bool = true, requestCount: Int = 0,
         lastUsedAt: Int? = nil, createdBy: String? = nil, createdAt: Int? = nil, revokedAt: Int? = nil) {
        self.id = id
        self.name = name
        self.keyPrefix = keyPrefix
        self.scopes = TeamIntegrationsRules.normalizeScopes(scopes)
        self.folderIds = folderIds
        self.folders = folders
        self.enabled = enabled
        self.requestCount = max(0, requestCount)
        self.lastUsedAt = lastUsedAt
        self.createdBy = createdBy
        self.createdAt = createdAt
        self.revokedAt = revokedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.name = name
        self.keyPrefix = (dict["key_prefix"] as? String) ?? ""
        let rawScopes = (dict["scopes"] as? [Any] ?? []).compactMap { $0 as? String }
        self.scopes = TeamIntegrationsRules.normalizeScopes(rawScopes)
        let parsedFolders = (dict["folders"] as? [Any] ?? []).compactMap(TeamAPIKeyFolderRef.init(json:))
        self.folders = parsedFolders
        let rawIds = (dict["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.folderIds = rawIds.isEmpty ? parsedFolders.map(\.folderId) : rawIds
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.requestCount = max(0, TeamReadStatus.intValue(dict["request_count"]) ?? 0)
        self.lastUsedAt = TeamReadStatus.intValue(dict["last_used_at"])
        self.createdBy = (dict["created_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
        self.revokedAt = TeamReadStatus.intValue(dict["revoked_at"])
    }
}

/// Copy-ready MCP server, REST API, polling trigger, and CLI snippets (`GET /team/integrations` `mcp_config`).
struct TeamMCPConfig: Equatable {
    let mcpUrl: String
    let apiBaseUrl: String
    let triggerStoriesUrl: String
    let mcpJson: String
    let cliExample: String

    init(mcpUrl: String = "", apiBaseUrl: String = "", triggerStoriesUrl: String = "",
         mcpJson: String = "", cliExample: String = "") {
        self.mcpUrl = mcpUrl
        self.apiBaseUrl = apiBaseUrl
        self.triggerStoriesUrl = triggerStoriesUrl
        self.mcpJson = mcpJson
        self.cliExample = cliExample
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        self.mcpUrl = (dict["mcp_url"] as? String) ?? ""
        self.apiBaseUrl = (dict["api_base_url"] as? String) ?? ""
        self.triggerStoriesUrl = (dict["trigger_stories_url"] as? String) ?? ""
        self.mcpJson = (dict["mcp_json"] as? String) ?? ""
        self.cliExample = (dict["cli_example"] as? String) ?? ""
        if mcpUrl.isEmpty && apiBaseUrl.isEmpty && triggerStoriesUrl.isEmpty && mcpJson.isEmpty && cliExample.isEmpty {
            return nil
        }
    }
}

// MARK: - Models: Outbound Story Connectors (8 Providers) & Story Push Records

/// Field descriptor inside `connector_providers[].config_fields` or `secret_fields`.
struct TeamConnectorFieldSpec: Equatable, Identifiable {
    let key: String
    let label: String
    let placeholder: String
    let required: Bool

    var id: String { key }

    init(key: String, label: String, placeholder: String = "", required: Bool = false) {
        self.key = key
        self.label = label
        self.placeholder = placeholder
        self.required = required
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let key = (dict["key"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !key.isEmpty else { return nil }
        self.key = key
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? key
        self.placeholder = (dict["placeholder"] as? String) ?? ""
        self.required = (dict["required"] as? NSNumber)?.boolValue == true
    }
}

/// Provider schema metadata returned in `connector_providers` (Jira, Linear, Asana, Trello, Notion,
/// Google Sheets, Salesforce, HubSpot).
struct TeamConnectorProviderSpec: Equatable, Identifiable {
    let provider: String
    let label: String
    let category: String
    let configFields: [TeamConnectorFieldSpec]
    let secretFields: [TeamConnectorFieldSpec]

    var id: String { provider }

    init(provider: String, label: String, category: String,
         configFields: [TeamConnectorFieldSpec], secretFields: [TeamConnectorFieldSpec]) {
        self.provider = provider
        self.label = label
        self.category = category
        self.configFields = configFields
        self.secretFields = secretFields
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let provider = (dict["provider"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !provider.isEmpty else { return nil }
        self.provider = provider
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? provider
        self.category = (dict["category"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "other"
        self.configFields = (dict["config_fields"] as? [Any] ?? []).compactMap(TeamConnectorFieldSpec.init(json:))
        self.secretFields = (dict["secret_fields"] as? [Any] ?? []).compactMap(TeamConnectorFieldSpec.init(json:))
    }
}

/// One configured outbound story connector (`GET /team/integrations` `connectors`).
/// Credentials are write-only on the server and never returned in responses.
struct TeamConnectorItem: Equatable, Identifiable {
    let id: Int
    let provider: String
    let providerLabel: String
    let category: String
    let name: String
    let config: [String: String]
    let credentialHint: String
    let hasCredentials: Bool
    let enabled: Bool
    let pushCount: Int
    let lastPushedAt: Int?
    let lastStatus: String
    let lastError: String
    let createdAt: Int?

    init(id: Int, provider: String, providerLabel: String? = nil, category: String = "other",
         name: String, config: [String: String] = [:], credentialHint: String = "",
         hasCredentials: Bool = true, enabled: Bool = true, pushCount: Int = 0,
         lastPushedAt: Int? = nil, lastStatus: String = "", lastError: String = "",
         createdAt: Int? = nil) {
        self.id = id
        self.provider = provider
        self.providerLabel = providerLabel ?? TeamIntegrationsRules.providerLabel(for: provider)
        self.category = category
        self.name = name
        self.config = config
        self.credentialHint = credentialHint
        self.hasCredentials = hasCredentials
        self.enabled = enabled
        self.pushCount = max(0, pushCount)
        self.lastPushedAt = lastPushedAt
        self.lastStatus = lastStatus
        self.lastError = lastError
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let provider = (dict["provider"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !provider.isEmpty,
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.provider = provider
        self.providerLabel = (dict["provider_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamIntegrationsRules.providerLabel(for: provider)
        self.category = (dict["category"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "other"
        self.name = name
        var parsedConfig: [String: String] = [:]
        if let rawConfig = dict["config"] as? [String: Any] {
            for (k, v) in rawConfig {
                if let s = v as? String {
                    parsedConfig[k] = s
                } else if let n = v as? NSNumber {
                    parsedConfig[k] = n.stringValue
                }
            }
        }
        self.config = parsedConfig
        self.credentialHint = (dict["credential_hint"] as? String) ?? ""
        self.hasCredentials = (dict["has_credentials"] as? NSNumber)?.boolValue ?? !credentialHint.isEmpty
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.pushCount = max(0, TeamReadStatus.intValue(dict["push_count"]) ?? 0)
        self.lastPushedAt = TeamReadStatus.intValue(dict["last_pushed_at"])
        self.lastStatus = (dict["last_status"] as? String) ?? ""
        self.lastError = (dict["last_error"] as? String) ?? ""
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Editable draft for creating or updating an outbound story connector (`POST /team/integrations/connectors/save`).
struct TeamConnectorDraft: Equatable {
    var connectorId: Int? = nil
    var provider: String = "jira"
    var name: String = ""
    var enabled: Bool = true
    var config: [String: String] = [:]
    var credentials: [String: String] = [:]

    init(connectorId: Int? = nil, provider: String = "jira", name: String = "", enabled: Bool = true,
         config: [String: String] = [:], credentials: [String: String] = [:]) {
        self.connectorId = connectorId
        self.provider = provider
        self.name = name
        self.enabled = enabled
        self.config = config
        self.credentials = credentials
    }

    /// Editing an existing connector preserves server-side credentials when `credentials` is left empty.
    init(connector: TeamConnectorItem) {
        self.connectorId = connector.id
        self.provider = connector.provider
        self.name = connector.name
        self.enabled = connector.enabled
        self.config = connector.config
        self.credentials = [:]
    }
}

/// Outcome returned by `POST /team/integrations/connectors/test`.
struct TeamConnectorTestResult: Equatable {
    let ok: Bool
    let statusCode: Int?
    let externalId: String
    let externalUrl: String
    let error: String

    init(ok: Bool, statusCode: Int? = nil, externalId: String = "", externalUrl: String = "", error: String = "") {
        self.ok = ok
        self.statusCode = statusCode
        self.externalId = externalId
        self.externalUrl = externalUrl
        self.error = error
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let ok = (dict["ok"] as? NSNumber)?.boolValue else { return nil }
        self.ok = ok
        self.statusCode = TeamReadStatus.intValue(dict["status_code"])
        self.externalId = (dict["external_id"] as? String) ?? ""
        self.externalUrl = (dict["external_url"] as? String) ?? ""
        self.error = (dict["error"] as? String) ?? ""
    }
}

/// One pushed story record returned by `POST /team/integrations/connectors/push` or
/// `GET /team/integrations/connectors/pushes`.
struct TeamConnectorPushItem: Equatable, Identifiable {
    let id: Int
    let connectorId: Int
    let connectorName: String
    let provider: String
    let storyHash: String
    let storyTitle: String
    let storyUrl: String
    let externalId: String
    let externalUrl: String
    let status: String
    let error: String
    let pushedBy: String?
    let createdAt: Int?

    var isOK: Bool { status.lowercased() == "ok" }

    init(id: Int, connectorId: Int, connectorName: String = "", provider: String = "",
         storyHash: String, storyTitle: String = "", storyUrl: String = "",
         externalId: String = "", externalUrl: String = "", status: String = "ok",
         error: String = "", pushedBy: String? = nil, createdAt: Int? = nil) {
        self.id = id
        self.connectorId = connectorId
        self.connectorName = connectorName
        self.provider = provider
        self.storyHash = storyHash
        self.storyTitle = storyTitle
        self.storyUrl = storyUrl
        self.externalId = externalId
        self.externalUrl = externalUrl
        self.status = status
        self.error = error
        self.pushedBy = pushedBy
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let connectorId = TeamReadStatus.intValue(dict["connector_id"]),
              let storyHash = (dict["story_hash"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !storyHash.isEmpty else { return nil }
        self.id = id
        self.connectorId = connectorId
        self.connectorName = (dict["connector_name"] as? String) ?? ""
        self.provider = (dict["provider"] as? String) ?? ""
        self.storyHash = storyHash
        self.storyTitle = (dict["story_title"] as? String) ?? ""
        self.storyUrl = (dict["story_url"] as? String) ?? ""
        self.externalId = (dict["external_id"] as? String) ?? ""
        self.externalUrl = (dict["external_url"] as? String) ?? ""
        self.status = (dict["status"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "ok"
        self.error = (dict["error"] as? String) ?? ""
        self.pushedBy = (dict["pushed_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

// MARK: - Models: Automation Hooks (Zapier / IFTTT / n8n)

/// Key-value choice metadata returned in `hook_platforms` and `hook_events`.
struct TeamIntegrationOption: Equatable, Identifiable {
    let value: String
    let label: String

    var id: String { value }

    init(value: String, label: String) {
        self.value = value
        self.label = label
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let value = (dict["value"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !value.isEmpty else { return nil }
        self.value = value
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? value
    }
}

/// One registered Zapier / IFTTT / n8n / Custom REST Hook (`GET /team/integrations` `automation_hooks`).
struct TeamAutomationHookItem: Equatable, Identifiable {
    let id: Int
    let platform: String
    let event: String
    let name: String
    let folderId: Int?
    let folderTitle: String
    let targetHint: String
    let enabled: Bool
    let triggerCount: Int
    let lastTriggeredAt: Int?
    let lastError: String
    let createdAt: Int?

    init(id: Int, platform: String, event: String, name: String, folderId: Int? = nil,
         folderTitle: String = "All team folders", targetHint: String = "", enabled: Bool = true,
         triggerCount: Int = 0, lastTriggeredAt: Int? = nil, lastError: String = "",
         createdAt: Int? = nil) {
        self.id = id
        self.platform = platform
        self.event = event
        self.name = name
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.targetHint = targetHint
        self.enabled = enabled
        self.triggerCount = max(0, triggerCount)
        self.lastTriggeredAt = lastTriggeredAt
        self.lastError = lastError
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let platform = (dict["platform"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !platform.isEmpty,
              let event = (dict["event"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !event.isEmpty else { return nil }
        self.id = id
        self.platform = platform
        self.event = event
        let rawName = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.name = rawName.isEmpty
            ? "\(TeamIntegrationsRules.hookPlatformLabel(platform)) (\(TeamIntegrationsRules.hookEventLabel(event)))"
            : rawName
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? NBLocalization.text("All team folders")
        self.targetHint = (dict["target_hint"] as? String) ?? ""
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.triggerCount = max(0, TeamReadStatus.intValue(dict["trigger_count"]) ?? 0)
        self.lastTriggeredAt = TeamReadStatus.intValue(dict["last_triggered_at"])
        self.lastError = (dict["last_error"] as? String) ?? ""
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Editable draft for registering a new automation hook (`POST /team/integrations/hooks/subscribe`).
struct TeamAutomationHookDraft: Equatable {
    var platform: String = "zapier"
    var event: String = "new_story"
    var name: String = ""
    var targetUrl: String = ""
    var folderId: Int? = nil

    init(platform: String = "zapier", event: String = "new_story", name: String = "",
         targetUrl: String = "", folderId: Int? = nil) {
        self.platform = platform
        self.event = event
        self.name = name
        self.targetUrl = targetUrl
        self.folderId = folderId
    }
}

// MARK: - Models: Microsoft Teams & On-Duty Calendar Feed

/// One connected Microsoft Teams Workflows Adaptive Card channel (`GET /team/integrations` `ms_teams.channels`).
struct TeamMSTeamsChannelItem: Equatable, Identifiable {
    let id: Int
    let name: String
    let addressHint: String
    let status: String
    let channelLabel: String

    init(id: Int, name: String, addressHint: String = "", status: String = "active", channelLabel: String = "") {
        self.id = id
        self.name = name
        self.addressHint = addressHint
        self.status = status
        self.channelLabel = channelLabel
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = (dict["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        self.id = id
        self.name = name
        self.addressHint = (dict["address_hint"] as? String)
            ?? (dict["address"] as? String)
            ?? ""
        self.status = (dict["status"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "active"
        let directLabel = (dict["channel_label"] as? String) ?? ""
        let extraLabel = ((dict["extra_config"] as? [String: Any])?["channel_label"] as? String) ?? ""
        self.channelLabel = directLabel.isEmpty ? extraLabel : directLabel
    }
}

/// Microsoft Teams channels + downloadable Teams App Manifest v1.17 URL (`GET /team/integrations` `ms_teams`).
struct TeamMSTeamsInfo: Equatable {
    let channels: [TeamMSTeamsChannelItem]
    let manifestUrl: String

    init(channels: [TeamMSTeamsChannelItem] = [], manifestUrl: String = "") {
        self.channels = channels
        self.manifestUrl = manifestUrl
    }

    init(json: Any?) {
        guard let dict = json as? [String: Any] else {
            self.channels = []
            self.manifestUrl = ""
            return
        }
        self.channels = (dict["channels"] as? [Any] ?? []).compactMap(TeamMSTeamsChannelItem.init(json:))
        self.manifestUrl = (dict["manifest_url"] as? String) ?? ""
    }
}

/// Editable draft for connecting a Microsoft Teams Workflows Adaptive Card channel (`POST /team/channels/provider`).
struct TeamMSTeamsChannelDraft: Equatable {
    var name: String = ""
    var address: String = ""
    var channelLabel: String = ""

    init(name: String = "", address: String = "", channelLabel: String = "") {
        self.name = name
        self.address = address
        self.channelLabel = channelLabel
    }
}

/// One per-folder calendar feed inside `calendar_feed.folder_feeds`.
struct TeamCalendarFolderFeed: Equatable, Identifiable {
    let folderId: Int
    let title: String
    let httpsUrl: String
    let webcalUrl: String

    var id: Int { folderId }

    init(folderId: Int, title: String, httpsUrl: String, webcalUrl: String) {
        self.folderId = folderId
        self.title = title
        self.httpsUrl = httpsUrl
        self.webcalUrl = webcalUrl
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let folderId = TeamReadStatus.intValue(dict["folder_id"]),
              let httpsUrl = (dict["https_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !httpsUrl.isEmpty else { return nil }
        self.folderId = folderId
        let rawTitle = (dict["title"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.title = rawTitle.isEmpty ? String(format: NBLocalization.text("Folder #%d"), folderId) : rawTitle
        self.httpsUrl = httpsUrl
        let rawWebcal = (dict["webcal_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.webcalUrl = rawWebcal.isEmpty ? TeamIntegrationsRules.webcalURL(from: httpsUrl) : rawWebcal
    }
}

/// Live on-duty `.ics` / `webcal://` calendar subscription info (`GET /team/integrations` `calendar_feed`).
struct TeamCalendarFeedInfo: Equatable {
    let httpsUrl: String
    let webcalUrl: String
    let folderFeeds: [TeamCalendarFolderFeed]
    let scheduleCount: Int

    init(httpsUrl: String, webcalUrl: String = "", folderFeeds: [TeamCalendarFolderFeed] = [], scheduleCount: Int = 0) {
        self.httpsUrl = httpsUrl
        self.webcalUrl = webcalUrl.isEmpty ? TeamIntegrationsRules.webcalURL(from: httpsUrl) : webcalUrl
        self.folderFeeds = folderFeeds
        self.scheduleCount = max(0, scheduleCount)
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let httpsUrl = (dict["https_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !httpsUrl.isEmpty else { return nil }
        self.httpsUrl = httpsUrl
        let rawWebcal = (dict["webcal_url"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        self.webcalUrl = rawWebcal.isEmpty ? TeamIntegrationsRules.webcalURL(from: httpsUrl) : rawWebcal
        self.folderFeeds = (dict["folder_feeds"] as? [Any] ?? []).compactMap(TeamCalendarFolderFeed.init(json:))
        self.scheduleCount = max(0, TeamReadStatus.intValue(dict["schedule_count"]) ?? folderFeeds.count)
    }
}

/// Complete payload returned by `GET /team/integrations?team_id=<id>`.
struct TeamIntegrationsOverview: Equatable {
    let canEdit: Bool
    let apiKeys: [TeamAPIKeyItem]
    let mcpConfig: TeamMCPConfig?
    let connectors: [TeamConnectorItem]
    let connectorProviders: [TeamConnectorProviderSpec]
    let automationHooks: [TeamAutomationHookItem]
    let hookPlatforms: [TeamIntegrationOption]
    let hookEvents: [TeamIntegrationOption]
    let calendarFeed: TeamCalendarFeedInfo?
    let msTeams: TeamMSTeamsInfo

    init(canEdit: Bool = true,
         apiKeys: [TeamAPIKeyItem] = [],
         mcpConfig: TeamMCPConfig? = nil,
         connectors: [TeamConnectorItem] = [],
         connectorProviders: [TeamConnectorProviderSpec] = TeamIntegrationsRules.defaultConnectorProviders,
         automationHooks: [TeamAutomationHookItem] = [],
         hookPlatforms: [TeamIntegrationOption] = TeamIntegrationsRules.defaultHookPlatforms,
         hookEvents: [TeamIntegrationOption] = TeamIntegrationsRules.defaultHookEvents,
         calendarFeed: TeamCalendarFeedInfo? = nil,
         msTeams: TeamMSTeamsInfo = TeamMSTeamsInfo()) {
        self.canEdit = canEdit
        self.apiKeys = apiKeys
        self.mcpConfig = mcpConfig
        self.connectors = connectors
        self.connectorProviders = connectorProviders.isEmpty ? TeamIntegrationsRules.defaultConnectorProviders : connectorProviders
        self.automationHooks = automationHooks
        self.hookPlatforms = hookPlatforms.isEmpty ? TeamIntegrationsRules.defaultHookPlatforms : hookPlatforms
        self.hookEvents = hookEvents.isEmpty ? TeamIntegrationsRules.defaultHookEvents : hookEvents
        self.calendarFeed = calendarFeed
        self.msTeams = msTeams
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        if let code = TeamReadStatus.intValue(dict["code"]), code < 0 { return nil }
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        self.apiKeys = (dict["api_keys"] as? [Any] ?? []).compactMap(TeamAPIKeyItem.init(json:))
        self.mcpConfig = TeamMCPConfig(json: dict["mcp_config"])
        self.connectors = (dict["connectors"] as? [Any] ?? []).compactMap(TeamConnectorItem.init(json:))
        let parsedProviders = (dict["connector_providers"] as? [Any] ?? []).compactMap(TeamConnectorProviderSpec.init(json:))
        self.connectorProviders = parsedProviders.isEmpty ? TeamIntegrationsRules.defaultConnectorProviders : parsedProviders
        self.automationHooks = (dict["automation_hooks"] as? [Any] ?? []).compactMap(TeamAutomationHookItem.init(json:))
        let parsedPlatforms = (dict["hook_platforms"] as? [Any] ?? []).compactMap(TeamIntegrationOption.init(json:))
        self.hookPlatforms = parsedPlatforms.isEmpty ? TeamIntegrationsRules.defaultHookPlatforms : parsedPlatforms
        let parsedEvents = (dict["hook_events"] as? [Any] ?? []).compactMap(TeamIntegrationOption.init(json:))
        self.hookEvents = parsedEvents.isEmpty ? TeamIntegrationsRules.defaultHookEvents : parsedEvents
        self.calendarFeed = TeamCalendarFeedInfo(json: dict["calendar_feed"])
        self.msTeams = TeamMSTeamsInfo(json: dict["ms_teams"])
    }
}

// MARK: - Pure Rules, Validation, URL Safety & Request Builders

enum TeamIntegrationsRules {
    static let maxAPIKeysPerTeam = 50
    static let maxConnectorsPerTeam = 40
    static let maxHooksPerTeam = 50
    static let maxNameLength = 80
    static let maxHookUrlLength = 764
    static let maxConnectorUrlLength = 512
    static let maxConnectorFieldLength = 400
    static let maxMSTeamsAddressLength = 2000
    static let maxPushNoteLength = 1000

    static let msTeamsHostSuffixes = [
        ".logic.azure.com",
        ".environment.api.powerplatform.com",
        ".webhook.office.com",
    ]
    static let salesforceObjectTypes = ["Task", "Case", "Note"]

    /// Fallback 8-provider schema mirroring `apps/team/connectors.py CONNECTOR_PROVIDERS`.
    static let defaultConnectorProviders: [TeamConnectorProviderSpec] = [
        TeamConnectorProviderSpec(
            provider: "jira",
            label: "Jira",
            category: "ticketing",
            configFields: [
                TeamConnectorFieldSpec(key: "site_url", label: "Jira Site URL", placeholder: "https://your-org.atlassian.net", required: true),
                TeamConnectorFieldSpec(key: "email", label: "Atlassian Email", placeholder: "bot@company.com", required: true),
                TeamConnectorFieldSpec(key: "project_key", label: "Project Key", placeholder: "INTEL", required: true),
                TeamConnectorFieldSpec(key: "issue_type", label: "Issue Type", placeholder: "Task", required: false),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "api_token", label: "API Token", placeholder: "Atlassian API token", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "linear",
            label: "Linear",
            category: "ticketing",
            configFields: [
                TeamConnectorFieldSpec(key: "team_id", label: "Linear Team ID", placeholder: "UUID of Linear team", required: true),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "api_key", label: "API Key", placeholder: "lin_api_...", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "asana",
            label: "Asana",
            category: "ticketing",
            configFields: [
                TeamConnectorFieldSpec(key: "project_gid", label: "Project GID", placeholder: "1200000000000", required: true),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "access_token", label: "Personal Access Token", placeholder: "Asana PAT", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "trello",
            label: "Trello",
            category: "ticketing",
            configFields: [
                TeamConnectorFieldSpec(key: "list_id", label: "List ID", placeholder: "Trello list ID", required: true),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "api_key", label: "API Key", placeholder: "Trello API key", required: true),
                TeamConnectorFieldSpec(key: "token", label: "API Token", placeholder: "Trello token", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "notion",
            label: "Notion",
            category: "knowledge",
            configFields: [
                TeamConnectorFieldSpec(key: "database_id", label: "Database ID", placeholder: "Notion database UUID", required: true),
                TeamConnectorFieldSpec(key: "title_property", label: "Title Property", placeholder: "Name", required: false),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "api_token", label: "Internal Integration Token", placeholder: "secret_...", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "google_sheets",
            label: "Google Sheets",
            category: "knowledge",
            configFields: [
                TeamConnectorFieldSpec(key: "spreadsheet_id", label: "Spreadsheet ID (optional if using webhook)", placeholder: "1BxiMVs0XRA...", required: false),
                TeamConnectorFieldSpec(key: "sheet_name", label: "Sheet Name", placeholder: "Sheet1", required: false),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "webhook_url", label: "Apps Script / Webhook URL (or leave blank to use Access Token)", placeholder: "https://script.google.com/macros/s/.../exec", required: false),
                TeamConnectorFieldSpec(key: "access_token", label: "Google OAuth Access Token (optional)", placeholder: "ya29...", required: false),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "salesforce",
            label: "Salesforce",
            category: "crm",
            configFields: [
                TeamConnectorFieldSpec(key: "instance_url", label: "Instance URL", placeholder: "https://your-org.my.salesforce.com", required: true),
                TeamConnectorFieldSpec(key: "object_type", label: "Object Type (Task, Case, or Note)", placeholder: "Task", required: false),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "access_token", label: "Access Token", placeholder: "Salesforce Bearer token", required: true),
            ]
        ),
        TeamConnectorProviderSpec(
            provider: "hubspot",
            label: "HubSpot",
            category: "crm",
            configFields: [
                TeamConnectorFieldSpec(key: "association_note", label: "Default Tag / Prefix", placeholder: "Competitive Intel", required: false),
            ],
            secretFields: [
                TeamConnectorFieldSpec(key: "access_token", label: "Private App Token", placeholder: "pat-na1-...", required: true),
            ]
        ),
    ]

    static let defaultHookPlatforms: [TeamIntegrationOption] = [
        TeamIntegrationOption(value: "zapier", label: "Zapier"),
        TeamIntegrationOption(value: "ifttt", label: "IFTTT"),
        TeamIntegrationOption(value: "n8n", label: "n8n"),
        TeamIntegrationOption(value: "custom", label: "Custom"),
    ]

    static let defaultHookEvents: [TeamIntegrationOption] = [
        TeamIntegrationOption(value: "new_story", label: "New story"),
        TeamIntegrationOption(value: "focus_story", label: "Focus story"),
        TeamIntegrationOption(value: "story_claimed", label: "Story claimed"),
        TeamIntegrationOption(value: "story_flagged", label: "Story flagged"),
        TeamIntegrationOption(value: "story_saved", label: "Story saved"),
    ]

    // MARK: Normalization & Labels

    static func collapseWhitespace(_ raw: String) -> String {
        raw.components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
    }

    /// Expands scopes to match `apps/team/api_keys.py _normalize_scopes` (canonical implied hierarchy).
    static func normalizeScopes(_ rawScopes: [String]) -> [String] {
        let matched = rawScopes.compactMap { TeamAPIKeyScope(rawValue: $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()) }
        guard let top = matched.map(\.rank).max() else {
            return [TeamAPIKeyScope.read.rawValue]
        }
        return TeamAPIKeyScope.allCases.filter { $0.rank <= top }.map(\.rawValue)
    }

    static func highestScope(in scopes: [String]) -> TeamAPIKeyScope {
        let matched = scopes.compactMap { TeamAPIKeyScope(rawValue: $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()) }
        return matched.max(by: { $0.rank < $1.rank }) ?? .read
    }

    static func providerSpec(for provider: String,
                             in providers: [TeamConnectorProviderSpec] = defaultConnectorProviders) -> TeamConnectorProviderSpec? {
        let clean = provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return providers.first { $0.provider == clean }
            ?? defaultConnectorProviders.first { $0.provider == clean }
    }

    static func providerLabel(for provider: String,
                              in providers: [TeamConnectorProviderSpec] = defaultConnectorProviders) -> String {
        providerSpec(for: provider, in: providers)?.label ?? provider
    }

    static func categoryLabel(_ category: String) -> String {
        switch category.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "ticketing": return NBLocalization.text("Ticketing")
        case "knowledge": return NBLocalization.text("Knowledge & Sheets")
        case "crm": return NBLocalization.text("CRM")
        default: return NBLocalization.text("Integration")
        }
    }

    static func hookPlatformLabel(_ value: String, in platforms: [TeamIntegrationOption] = defaultHookPlatforms) -> String {
        let clean = value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return platforms.first { $0.value == clean }?.label
            ?? defaultHookPlatforms.first { $0.value == clean }?.label
            ?? clean
    }

    static func hookEventLabel(_ value: String, in events: [TeamIntegrationOption] = defaultHookEvents) -> String {
        let clean = value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return events.first { $0.value == clean }?.label
            ?? defaultHookEvents.first { $0.value == clean }?.label
            ?? clean
    }

    static func formatUnixMoment(_ timestamp: Int?) -> String? {
        guard let timestamp, timestamp > 0 else { return nil }
        let formatted = TeamDialogDates.moment(Date(timeIntervalSince1970: TimeInterval(timestamp)))
        return formatted.isEmpty ? nil : formatted
    }

    // MARK: URL Validation & Resolution

    /// Checks whether a host is loopback, link-local, RFC 1918 private, or local-only (client-side SSRF guard).
    static func isPrivateOrLocalHost(_ rawHost: String) -> Bool {
        var host = rawHost.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if host.hasPrefix("[") && host.hasSuffix("]") {
            host = String(host.dropFirst().dropLast())
        }
        if host.hasSuffix(".") {
            host = String(host.dropLast())
        }
        if host.isEmpty || host == "localhost" || host.hasSuffix(".localhost")
            || host.hasSuffix(".local") || host.hasSuffix(".internal") {
            return true
        }
        if host == "::1" || host == "::" || host.hasPrefix("fe80:") || host.hasPrefix("fc") || host.hasPrefix("fd") {
            return true
        }
        // Check IPv4 dotted quad.
        let octets = host.split(separator: ".", omittingEmptySubsequences: false)
        if octets.count == 4, octets.allSatisfy({ !$0.isEmpty && $0.allSatisfy(\.isNumber) }),
           let a = Int(octets[0]), let b = Int(octets[1]), let c = Int(octets[2]), let d = Int(octets[3]),
           (0...255).contains(a), (0...255).contains(b), (0...255).contains(c), (0...255).contains(d) {
            if a == 0 || a == 10 || a == 127 { return true }
            if a == 169 && b == 254 { return true }
            if a == 172 && (16...31).contains(b) { return true }
            if a == 192 && b == 168 { return true }
            if a == 100 && (64...127).contains(b) { return true }
            return false
        }
        // Require a dot in public domain names (reject bare hostnames like `intranet` or `redis`).
        if !host.contains(".") {
            return true
        }
        return false
    }

    /// Validates a public `https://` URL (no spaces/control characters, no userinfo, no private/loopback host).
    static func isPublicHTTPSURL(_ raw: String, maxLength: Int = maxHookUrlLength, requireStandardPort: Bool = false) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.count <= maxLength else { return false }
        guard !trimmed.unicodeScalars.contains(where: { $0.value < 32 || CharacterSet.whitespacesAndNewlines.contains($0) }) else {
            return false
        }
        guard trimmed.lowercased().hasPrefix("https://"),
              let components = URLComponents(string: trimmed),
              components.scheme?.lowercased() == "https",
              components.user == nil,
              components.password == nil,
              let host = components.host, !host.isEmpty else {
            return false
        }
        if requireStandardPort, let port = components.port, port != 443 {
            return false
        }
        return !isPrivateOrLocalHost(host)
    }

    /// Validates a Microsoft Teams Power Automate Workflows webhook URL (`apps/team/channel_providers.py`).
    static func isValidMSTeamsWebhookURL(_ raw: String) -> Bool {
        guard isPublicHTTPSURL(raw, maxLength: maxMSTeamsAddressLength, requireStandardPort: true),
              let host = URLComponents(string: raw.trimmingCharacters(in: .whitespacesAndNewlines))?.host?.lowercased() else {
            return false
        }
        let cleanHost = host.hasSuffix(".") ? String(host.dropLast()) : host
        return msTeamsHostSuffixes.contains { suffix in
            cleanHost.hasSuffix(suffix) && cleanHost.count > suffix.count
        }
    }

    /// Converts an `https://` or `http://` calendar URL to `webcal://`.
    static func webcalURL(from raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.lowercased().hasPrefix("https://") {
            return "webcal://" + trimmed.dropFirst("https://".count)
        }
        if trimmed.lowercased().hasPrefix("http://") {
            return "webcal://" + trimmed.dropFirst("http://".count)
        }
        return trimmed
    }

    /// Resolves a calendar subscription URL (`https://`, `http://`, or `webcal://`) while blocking dangerous schemes.
    static func resolveCalendarURL(_ raw: String?) -> URL? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        guard let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http" || scheme == "webcal",
              let host = url.host, !host.isEmpty else {
            return nil
        }
        return url
    }

    /// Resolves a relative server path (such as `/team/integrations/ms_teams/manifest?team_id=4`) or an absolute
    /// `https://` / `http://` URL against `baseURL`, rejecting unsafe schemes (`javascript:`, `file:`, `data:`).
    static func resolveServerURL(_ raw: String?, fallbackPath: String? = nil, baseURL: String?) -> URL? {
        let candidate = (raw?.trimmingCharacters(in: .whitespacesAndNewlines)).flatMap { $0.isEmpty ? nil : $0 }
            ?? fallbackPath
        guard let trimmed = candidate?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        let lower = trimmed.lowercased()
        if lower.hasPrefix("https://") || lower.hasPrefix("http://") {
            guard let url = URL(string: trimmed),
                  let scheme = url.scheme?.lowercased(),
                  scheme == "https" || scheme == "http",
                  let host = url.host, !host.isEmpty else { return nil }
            return url
        }
        if trimmed.contains("://") || (trimmed.first != "/" && trimmed.contains(":")) {
            return nil
        }
        guard let base = baseURL?.trimmingCharacters(in: .whitespacesAndNewlines), !base.isEmpty else {
            return nil
        }
        let cleanBase = base.hasSuffix("/") ? String(base.dropLast()) : base
        let cleanPath = trimmed.hasPrefix("/") ? trimmed : "/" + trimmed
        guard let url = URL(string: cleanBase + cleanPath),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              let host = url.host, !host.isEmpty else { return nil }
        return url
    }

    static func msTeamsManifestURL(info: TeamMSTeamsInfo, teamId: Int, baseURL: String?) -> URL? {
        resolveServerURL(
            info.manifestUrl,
            fallbackPath: "/team/integrations/ms_teams/manifest?team_id=\(teamId)",
            baseURL: baseURL
        )
    }

    // MARK: Validation

    static func validateAPIKey(name: String, scopes: [String], existingCount: Int = 0) -> String? {
        let cleanName = collapseWhitespace(name)
        if cleanName.isEmpty {
            return NBLocalization.text("Enter a name for the Team API key.")
        }
        if cleanName.count > maxNameLength {
            return NBLocalization.text("Keep the API key name under 80 characters.")
        }
        if existingCount >= maxAPIKeysPerTeam {
            return NBLocalization.text("A team can have up to 50 active API keys. Revoke one first.")
        }
        let validScopes = scopes.filter { TeamAPIKeyScope(rawValue: $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()) != nil }
        if !scopes.isEmpty && validScopes.isEmpty {
            return NBLocalization.text("Choose a valid permission scope (Read, Triage, or Write).")
        }
        return nil
    }

    static func validateConnector(_ draft: TeamConnectorDraft,
                                  providers: [TeamConnectorProviderSpec] = defaultConnectorProviders,
                                  existingCount: Int = 0) -> String? {
        guard let spec = providerSpec(for: draft.provider, in: providers) else {
            return NBLocalization.text("Choose a supported integration provider.")
        }
        let cleanName = collapseWhitespace(draft.name)
        if cleanName.isEmpty {
            return NBLocalization.text("Give this integration a name.")
        }
        if cleanName.count > maxNameLength {
            return NBLocalization.text("Keep the integration name under 80 characters.")
        }
        if draft.connectorId == nil && existingCount >= maxConnectorsPerTeam {
            return NBLocalization.text("A team can have up to 40 outbound connectors. Remove one first.")
        }

        for field in spec.configFields {
            let value = (draft.config[field.key] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if field.required && value.isEmpty {
                return String(format: NBLocalization.text("Enter %@."), field.label)
            }
            if value.count > maxConnectorFieldLength {
                return String(format: NBLocalization.text("Keep %@ under 400 characters."), field.label)
            }
            if (field.key == "site_url" || field.key == "instance_url") && !value.isEmpty {
                if !isPublicHTTPSURL(value, maxLength: maxConnectorUrlLength) {
                    return String(format: NBLocalization.text("%@ must be a public https:// URL."), field.label)
                }
            }
            if spec.provider == "salesforce" && field.key == "object_type" && !value.isEmpty {
                if !salesforceObjectTypes.contains(value) {
                    return NBLocalization.text("Salesforce object type must be Task, Case, or Note.")
                }
            }
        }

        // Validate Google Sheets webhook URL whenever supplied.
        let sheetsWebhook = (draft.credentials["webhook_url"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if spec.provider == "google_sheets" && !sheetsWebhook.isEmpty {
            if !isPublicHTTPSURL(sheetsWebhook, maxLength: maxConnectorUrlLength) {
                return NBLocalization.text("Google Sheets webhook URL must be a public https:// URL.")
            }
        }

        // New connectors require credentials; editing preserves existing sealed credentials when blank.
        if draft.connectorId == nil {
            if spec.provider == "google_sheets" {
                let accessToken = (draft.credentials["access_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let spreadsheetId = (draft.config["spreadsheet_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if sheetsWebhook.isEmpty && accessToken.isEmpty {
                    return NBLocalization.text("Enter either a Google Apps Script webhook URL or a Google OAuth Access Token.")
                }
                if !accessToken.isEmpty && sheetsWebhook.isEmpty && spreadsheetId.isEmpty {
                    return NBLocalization.text("Enter a Spreadsheet ID when connecting Google Sheets with an Access Token.")
                }
            } else {
                for secret in spec.secretFields where secret.required {
                    let value = (draft.credentials[secret.key] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    if value.isEmpty {
                        return String(format: NBLocalization.text("Enter %@."), secret.label)
                    }
                }
            }
        }
        return nil
    }

    static func validateStoryPush(connectorId: Int, storyHash: String, note: String = "") -> String? {
        if connectorId <= 0 {
            return NBLocalization.text("Choose a connector destination.")
        }
        let cleanHash = storyHash.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanHash.isEmpty || !cleanHash.contains(":") {
            return NBLocalization.text("Select a valid team story to send.")
        }
        if note.trimmingCharacters(in: .whitespacesAndNewlines).count > maxPushNoteLength {
            return NBLocalization.text("Keep the note under 1,000 characters.")
        }
        return nil
    }

    static func validateAutomationHook(_ draft: TeamAutomationHookDraft,
                                       platforms: [TeamIntegrationOption] = defaultHookPlatforms,
                                       events: [TeamIntegrationOption] = defaultHookEvents,
                                       existingCount: Int = 0) -> String? {
        if existingCount >= maxHooksPerTeam {
            return NBLocalization.text("A team can have up to 50 automation hooks. Remove one first.")
        }
        let cleanPlatform = draft.platform.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let allowedPlatforms = platforms.isEmpty ? defaultHookPlatforms : platforms
        if !allowedPlatforms.contains(where: { $0.value == cleanPlatform }) {
            return NBLocalization.text("Choose a supported automation platform.")
        }
        let cleanEvent = draft.event.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let allowedEvents = events.isEmpty ? defaultHookEvents : events
        if !allowedEvents.contains(where: { $0.value == cleanEvent }) {
            return NBLocalization.text("Choose a supported trigger event.")
        }
        if !isPublicHTTPSURL(draft.targetUrl, maxLength: maxHookUrlLength) {
            return NBLocalization.text("Enter a public https:// webhook URL (up to 764 characters).")
        }
        if collapseWhitespace(draft.name).count > maxNameLength {
            return NBLocalization.text("Keep the hook name under 80 characters.")
        }
        return nil
    }

    static func validateMSTeamsChannel(_ draft: TeamMSTeamsChannelDraft) -> String? {
        let cleanName = collapseWhitespace(draft.name)
        if cleanName.isEmpty || cleanName.count > maxNameLength {
            return NBLocalization.text("Give the Microsoft Teams channel a name of up to 80 characters.")
        }
        if !isValidMSTeamsWebhookURL(draft.address) {
            return NBLocalization.text("Enter a Microsoft Teams Power Automate Workflows HTTPS URL (*.logic.azure.com, *.environment.api.powerplatform.com, or *.webhook.office.com).")
        }
        if collapseWhitespace(draft.channelLabel).count > maxNameLength {
            return NBLocalization.text("Keep the Teams channel label under 80 characters.")
        }
        return nil
    }

    // MARK: JSON Encoding Helper

    static func encodeJSONObject(_ dict: [String: String]) -> String {
        guard !dict.isEmpty else { return "{}" }
        guard let data = try? JSONSerialization.data(withJSONObject: dict, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }

    // MARK: Request Builders (13 Frozen Step 25 Endpoints)

    static func overviewRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations", parameters: ["team_id": String(teamId)])
    }

    static func createAPIKeyRequest(teamId: Int, name: String, scopes: [String], folderIds: [Int]) -> TeamMenuRequest {
        let cleanName = String(collapseWhitespace(name).prefix(maxNameLength))
        let normScopes = normalizeScopes(scopes)
        let cleanFolders = Array(Set(folderIds.filter { $0 > 0 })).sorted().map(String.init)
        var lists: [String: [String]] = ["scopes": normScopes]
        if !cleanFolders.isEmpty {
            lists["folder_ids"] = cleanFolders
        }
        return TeamMenuRequest(
            path: "/team/integrations/api_keys/create",
            parameters: [
                "team_id": String(teamId),
                "name": cleanName,
            ],
            lists: lists
        )
    }

    static func revokeAPIKeyRequest(teamId: Int, keyId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations/api_keys/revoke", parameters: [
            "team_id": String(teamId),
            "key_id": String(keyId),
        ])
    }

    static func saveConnectorRequest(teamId: Int, draft: TeamConnectorDraft,
                                     providers: [TeamConnectorProviderSpec] = defaultConnectorProviders) -> TeamMenuRequest {
        let cleanProvider = draft.provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let spec = providerSpec(for: cleanProvider, in: providers)
        var cleanConfig: [String: String] = [:]
        if let spec {
            for field in spec.configFields {
                var val = (draft.config[field.key] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if val.count > maxConnectorFieldLength {
                    val = String(val.prefix(maxConnectorFieldLength))
                }
                if (field.key == "site_url" || field.key == "instance_url") && val.hasSuffix("/") {
                    while val.hasSuffix("/") { val.removeLast() }
                }
                if spec.provider == "salesforce" && field.key == "object_type" && !val.isEmpty {
                    val = salesforceObjectTypes.contains(val) ? val : "Task"
                }
                if !val.isEmpty {
                    cleanConfig[field.key] = val
                }
            }
        }
        var cleanCreds: [String: String] = [:]
        if let spec {
            for secret in spec.secretFields {
                var val = (draft.credentials[secret.key] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if spec.provider == "google_sheets" && secret.key == "webhook_url" {
                    while val.hasSuffix("/") { val.removeLast() }
                }
                if !val.isEmpty {
                    cleanCreds[secret.key] = val
                }
            }
        }

        var params: [String: String] = [
            "team_id": String(teamId),
            "provider": cleanProvider,
            "name": String(collapseWhitespace(draft.name).prefix(maxNameLength)),
            "enabled": draft.enabled ? "1" : "0",
            "config_json": encodeJSONObject(cleanConfig),
            "credentials_json": encodeJSONObject(cleanCreds),
        ]
        if let connectorId = draft.connectorId {
            params["connector_id"] = String(connectorId)
        }
        return TeamMenuRequest(path: "/team/integrations/connectors/save", parameters: params)
    }

    static func deleteConnectorRequest(teamId: Int, connectorId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations/connectors/delete", parameters: [
            "team_id": String(teamId),
            "connector_id": String(connectorId),
        ])
    }

    static func testConnectorRequest(teamId: Int, connectorId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations/connectors/test", parameters: [
            "team_id": String(teamId),
            "connector_id": String(connectorId),
        ])
    }

    static func pushStoryRequest(teamId: Int, connectorId: Int, storyHash: String, note: String = "") -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "connector_id": String(connectorId),
            "story_hash": storyHash.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        let cleanNote = String(note.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxPushNoteLength))
        if !cleanNote.isEmpty {
            params["note"] = cleanNote
        }
        return TeamMenuRequest(path: "/team/integrations/connectors/push", parameters: params)
    }

    static func connectorPushesRequest(teamId: Int, storyHash: String? = nil, connectorId: Int? = nil) -> TeamMenuRequest {
        var params: [String: String] = ["team_id": String(teamId)]
        if let storyHash = storyHash?.trimmingCharacters(in: .whitespacesAndNewlines), !storyHash.isEmpty {
            params["story_hash"] = storyHash
        }
        if let connectorId, connectorId > 0 {
            params["connector_id"] = String(connectorId)
        }
        return TeamMenuRequest(path: "/team/integrations/connectors/pushes", parameters: params)
    }

    static func subscribeHookRequest(teamId: Int, draft: TeamAutomationHookDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "platform": draft.platform.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
            "event": draft.event.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
            "target_url": draft.targetUrl.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let folderId = draft.folderId, folderId > 0 {
            params["folder_id"] = String(folderId)
        }
        let cleanName = String(collapseWhitespace(draft.name).prefix(maxNameLength))
        if !cleanName.isEmpty {
            params["name"] = cleanName
        }
        return TeamMenuRequest(path: "/team/integrations/hooks/subscribe", parameters: params)
    }

    static func unsubscribeHookRequest(teamId: Int, hookId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations/hooks/unsubscribe", parameters: [
            "team_id": String(teamId),
            "hook_id": String(hookId),
        ])
    }

    static func addMSTeamsChannelRequest(teamId: Int, draft: TeamMSTeamsChannelDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "kind": "ms_teams",
            "name": String(collapseWhitespace(draft.name).prefix(maxNameLength)),
            "address": draft.address.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        let label = String(collapseWhitespace(draft.channelLabel).prefix(maxNameLength))
        if !label.isEmpty {
            params["channel_label"] = label
        }
        return TeamMenuRequest(path: "/team/channels/provider", parameters: params)
    }

    static func removeMSTeamsChannelRequest(teamId: Int, channelId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/channels/remove", parameters: [
            "team_id": String(teamId),
            "channel_id": String(channelId),
        ])
    }

    static func rotateCalendarTokenRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/integrations/calendar/rotate", parameters: [
            "team_id": String(teamId),
        ])
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing all Step 25 Integrations endpoints for one team, with strict secret hygiene
/// for one-time Team API keys and stale-response isolation across team switches.
@MainActor final class TeamIntegrationsModel: ObservableObject {
    @Published private(set) var canEdit = true
    @Published private(set) var apiKeys: [TeamAPIKeyItem] = []
    @Published private(set) var mcpConfig: TeamMCPConfig?
    @Published private(set) var connectors: [TeamConnectorItem] = []
    @Published private(set) var connectorProviders: [TeamConnectorProviderSpec] = TeamIntegrationsRules.defaultConnectorProviders
    @Published private(set) var automationHooks: [TeamAutomationHookItem] = []
    @Published private(set) var hookPlatforms: [TeamIntegrationOption] = TeamIntegrationsRules.defaultHookPlatforms
    @Published private(set) var hookEvents: [TeamIntegrationOption] = TeamIntegrationsRules.defaultHookEvents
    @Published private(set) var calendarFeed: TeamCalendarFeedInfo?
    @Published private(set) var msTeams = TeamMSTeamsInfo()

    /// One-time raw Team API key (`nb_team_...`) shown immediately after creation and cleared on dismiss,
    /// sheet close, team switch, or revocation. Never persisted to disk or UserDefaults.
    @Published private(set) var newlyCreatedRawKey: String?
    @Published private(set) var newlyCreatedKeyName: String?
    private var newlyCreatedKeyId: Int?

    @Published private(set) var loading = false
    @Published private(set) var loaded = false
    @Published private(set) var loadError: String?

    @Published private(set) var apiKeySaving = false
    @Published private(set) var apiKeyBusyIds: Set<Int> = []
    @Published private(set) var apiKeyError: String?

    @Published private(set) var connectorSaving = false
    @Published private(set) var connectorBusyIds: Set<Int> = []
    @Published private(set) var connectorTestingIds: Set<Int> = []
    @Published private(set) var connectorError: String?
    @Published private(set) var lastConnectorTest: [Int: TeamConnectorTestResult] = [:]

    @Published private(set) var pushing = false
    @Published private(set) var pushError: String?
    @Published private(set) var pushesLoading = false
    @Published private(set) var pushes: [TeamConnectorPushItem] = []
    @Published private(set) var lastPush: TeamConnectorPushItem?

    @Published private(set) var hookSaving = false
    @Published private(set) var hookBusyIds: Set<Int> = []
    @Published private(set) var hookError: String?

    @Published private(set) var msTeamsSaving = false
    @Published private(set) var msTeamsBusyIds: Set<Int> = []
    @Published private(set) var msTeamsError: String?

    @Published private(set) var calendarRotating = false
    @Published private(set) var calendarError: String?

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?
    private var loadGeneration = 0
    private var pushesGeneration = 0

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    var enabledConnectors: [TeamConnectorItem] {
        connectors.filter(\.enabled)
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            reset(teamId: teamId)
        }
        loadGeneration += 1
        let generation = loadGeneration
        loading = true
        loadError = nil
        let req = TeamIntegrationsRules.overviewRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId, self.loadGeneration == generation else { return }
            self.loading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let overview = TeamIntegrationsOverview(json: dict) else {
                self.loadError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.applyOverview(overview)
            self.loaded = true
        }
    }

    private func applyOverview(_ overview: TeamIntegrationsOverview) {
        canEdit = overview.canEdit
        apiKeys = overview.apiKeys
        mcpConfig = overview.mcpConfig
        connectors = overview.connectors
        connectorProviders = overview.connectorProviders
        automationHooks = overview.automationHooks
        hookPlatforms = overview.hookPlatforms
        hookEvents = overview.hookEvents
        calendarFeed = overview.calendarFeed
        msTeams = overview.msTeams
    }

    /// Secret hygiene: clears the transient one-time raw Team API key from memory immediately.
    func clearOneTimeRawKey() {
        newlyCreatedRawKey = nil
        newlyCreatedKeyName = nil
        newlyCreatedKeyId = nil
    }

    /// Called when the Integrations sheet closes or switches away so one-time secrets never linger.
    func sheetClosed() {
        clearOneTimeRawKey()
    }

    private func reset(teamId: Int) {
        self.teamId = teamId
        canEdit = true
        apiKeys = []
        mcpConfig = nil
        connectors = []
        connectorProviders = TeamIntegrationsRules.defaultConnectorProviders
        automationHooks = []
        hookPlatforms = TeamIntegrationsRules.defaultHookPlatforms
        hookEvents = TeamIntegrationsRules.defaultHookEvents
        calendarFeed = nil
        msTeams = TeamMSTeamsInfo()
        clearOneTimeRawKey()
        loading = false
        loaded = false
        loadError = nil
        apiKeySaving = false
        apiKeyBusyIds = []
        apiKeyError = nil
        connectorSaving = false
        connectorBusyIds = []
        connectorTestingIds = []
        connectorError = nil
        lastConnectorTest = [:]
        pushing = false
        pushError = nil
        pushesLoading = false
        pushes = []
        lastPush = nil
        hookSaving = false
        hookBusyIds = []
        hookError = nil
        msTeamsSaving = false
        msTeamsBusyIds = []
        msTeamsError = nil
        calendarRotating = false
        calendarError = nil
    }

    // MARK: Team API Keys

    func createAPIKey(name: String, scopes: [String], folderIds: [Int] = [],
                      completion: ((TeamAPIKeyItem?, String?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamIntegrationsRules.validateAPIKey(name: name, scopes: scopes, existingCount: apiKeys.count) {
            apiKeyError = err
            completion?(nil, nil, err)
            return
        }
        clearOneTimeRawKey()
        apiKeySaving = true
        apiKeyError = nil
        dialog?.showSaving(NBLocalization.text("Creating API key..."))
        let req = TeamIntegrationsRules.createAPIKeyRequest(teamId: teamId, name: name, scopes: scopes, folderIds: folderIds)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.apiKeySaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.apiKeyError = err
                self.dialog?.clearStatus()
                completion?(nil, nil, err)
                return
            }
            let created = TeamAPIKeyItem(json: dict["api_key"])
            let rawKey = (dict["raw_key"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
            if let list = dict["api_keys"] as? [Any] {
                self.apiKeys = list.compactMap(TeamAPIKeyItem.init(json:))
            } else if let created {
                self.apiKeys.insert(created, at: 0)
            }
            if let rawKey, !rawKey.isEmpty {
                self.newlyCreatedRawKey = rawKey
                self.newlyCreatedKeyName = created?.name ?? TeamIntegrationsRules.collapseWhitespace(name)
                self.newlyCreatedKeyId = created?.id
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("API key created"))
            completion?(created, rawKey, nil)
        }
    }

    func revokeAPIKey(keyId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        apiKeyBusyIds.insert(keyId)
        apiKeyError = nil
        dialog?.showSaving(NBLocalization.text("Revoking..."))
        let req = TeamIntegrationsRules.revokeAPIKeyRequest(teamId: teamId, keyId: keyId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.apiKeyBusyIds.remove(keyId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.apiKeyError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["api_keys"] as? [Any] {
                self.apiKeys = list.compactMap(TeamAPIKeyItem.init(json:))
            } else {
                self.apiKeys.removeAll { $0.id == keyId }
            }
            if self.newlyCreatedKeyId == keyId {
                self.clearOneTimeRawKey()
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("API key revoked"))
            completion?(nil)
        }
    }

    // MARK: Outbound Story Connectors

    func saveConnector(_ draft: TeamConnectorDraft,
                       completion: ((TeamConnectorItem?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamIntegrationsRules.validateConnector(
            draft, providers: connectorProviders, existingCount: connectors.count
        ) {
            connectorError = err
            completion?(nil, err)
            return
        }
        connectorSaving = true
        connectorError = nil
        dialog?.showSaving()
        let req = TeamIntegrationsRules.saveConnectorRequest(teamId: teamId, draft: draft, providers: connectorProviders)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.connectorSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.connectorError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let saved = TeamConnectorItem(json: dict["connector"])
            if let list = dict["connectors"] as? [Any] {
                self.connectors = list.compactMap(TeamConnectorItem.init(json:))
            } else if let saved {
                if let idx = self.connectors.firstIndex(where: { $0.id == saved.id }) {
                    self.connectors[idx] = saved
                } else {
                    self.connectors.append(saved)
                }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Integration saved"))
            completion?(saved, nil)
        }
    }

    func deleteConnector(connectorId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        connectorBusyIds.insert(connectorId)
        connectorError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamIntegrationsRules.deleteConnectorRequest(teamId: teamId, connectorId: connectorId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.connectorBusyIds.remove(connectorId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.connectorError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["connectors"] as? [Any] {
                self.connectors = list.compactMap(TeamConnectorItem.init(json:))
            } else {
                self.connectors.removeAll { $0.id == connectorId }
            }
            self.lastConnectorTest[connectorId] = nil
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Integration removed"))
            completion?(nil)
        }
    }

    func testConnector(connectorId: Int, completion: ((TeamConnectorTestResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        connectorTestingIds.insert(connectorId)
        connectorError = nil
        let req = TeamIntegrationsRules.testConnectorRequest(teamId: teamId, connectorId: connectorId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.connectorTestingIds.remove(connectorId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.connectorError = err
                completion?(nil, err)
                return
            }
            let result = TeamConnectorTestResult(json: dict)
            if let result {
                self.lastConnectorTest[connectorId] = result
            }
            if let list = dict["connectors"] as? [Any] {
                self.connectors = list.compactMap(TeamConnectorItem.init(json:))
            } else if let updated = TeamConnectorItem(json: dict["connector"]),
                      let idx = self.connectors.firstIndex(where: { $0.id == updated.id }) {
                self.connectors[idx] = updated
            }
            completion?(result, nil)
        }
    }

    func pushStory(connectorId: Int, storyHash: String, note: String = "",
                   completion: ((TeamConnectorPushItem?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamIntegrationsRules.validateStoryPush(connectorId: connectorId, storyHash: storyHash, note: note) {
            pushError = err
            completion?(nil, err)
            return
        }
        pushing = true
        pushError = nil
        let req = TeamIntegrationsRules.pushStoryRequest(
            teamId: teamId, connectorId: connectorId, storyHash: storyHash, note: note
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.pushing = false
            let dict = response as? [String: Any] ?? [:]
            let pushItem = TeamConnectorPushItem(json: dict["push"])
            if TeamReadStatus.intValue(dict["code"]) != 1 {
                let serverMsg = TeamDialogRules.refusalMessage(dict)
                let detailed = (pushItem?.error.isEmpty == false) ? pushItem!.error : serverMsg
                self.pushError = detailed
                if let pushItem {
                    self.lastPush = pushItem
                    self.pushes.insert(pushItem, at: 0)
                }
                completion?(pushItem, detailed)
                return
            }
            if let list = dict["pushes"] as? [Any] {
                self.pushes = list.compactMap(TeamConnectorPushItem.init(json:))
            } else if let pushItem {
                self.pushes.insert(pushItem, at: 0)
            }
            self.lastPush = pushItem
            self.dialog?.markActivityStale()
            completion?(pushItem, nil)
        }
    }

    func loadPushes(storyHash: String? = nil, connectorId: Int? = nil,
                    completion: (([TeamConnectorPushItem], String?) -> Void)? = nil) {
        guard let teamId else { return }
        pushesGeneration += 1
        let generation = pushesGeneration
        pushesLoading = true
        let req = TeamIntegrationsRules.connectorPushesRequest(
            teamId: teamId, storyHash: storyHash, connectorId: connectorId
        )
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId, self.pushesGeneration == generation else { return }
            self.pushesLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                completion?(self.pushes, err)
                return
            }
            let parsed = (dict["pushes"] as? [Any] ?? []).compactMap(TeamConnectorPushItem.init(json:))
            self.pushes = parsed
            completion?(parsed, nil)
        }
    }

    // MARK: Zapier / IFTTT / n8n Automation Hooks

    func subscribeHook(_ draft: TeamAutomationHookDraft,
                       completion: ((TeamAutomationHookItem?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamIntegrationsRules.validateAutomationHook(
            draft, platforms: hookPlatforms, events: hookEvents, existingCount: automationHooks.count
        ) {
            hookError = err
            completion?(nil, err)
            return
        }
        hookSaving = true
        hookError = nil
        dialog?.showSaving()
        let req = TeamIntegrationsRules.subscribeHookRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.hookSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.hookError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let created = TeamAutomationHookItem(json: dict["hook"])
            if let list = dict["hooks"] as? [Any] {
                self.automationHooks = list.compactMap(TeamAutomationHookItem.init(json:))
            } else if let created {
                self.automationHooks.insert(created, at: 0)
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Automation hook added"))
            completion?(created, nil)
        }
    }

    func unsubscribeHook(hookId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        hookBusyIds.insert(hookId)
        hookError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamIntegrationsRules.unsubscribeHookRequest(teamId: teamId, hookId: hookId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.hookBusyIds.remove(hookId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.hookError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["hooks"] as? [Any] {
                self.automationHooks = list.compactMap(TeamAutomationHookItem.init(json:))
            } else {
                self.automationHooks.removeAll { $0.id == hookId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Automation hook removed"))
            completion?(nil)
        }
    }

    // MARK: Microsoft Teams Adaptive Card Channels

    func addMSTeamsChannel(_ draft: TeamMSTeamsChannelDraft,
                           completion: ((TeamMSTeamsChannelItem?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamIntegrationsRules.validateMSTeamsChannel(draft) {
            msTeamsError = err
            completion?(nil, err)
            return
        }
        msTeamsSaving = true
        msTeamsError = nil
        dialog?.showSaving()
        let req = TeamIntegrationsRules.addMSTeamsChannelRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.msTeamsSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.msTeamsError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let createdId = TeamReadStatus.intValue(dict["channel_id"])
            if let rawChannels = dict["channels"] as? [Any] {
                let msChannels = rawChannels.compactMap { item -> TeamMSTeamsChannelItem? in
                    guard let chDict = item as? [String: Any],
                          (chDict["kind"] as? String)?.lowercased() == "ms_teams" else { return nil }
                    return TeamMSTeamsChannelItem(json: chDict)
                }
                self.msTeams = TeamMSTeamsInfo(channels: msChannels, manifestUrl: self.msTeams.manifestUrl)
            }
            let created = self.msTeams.channels.first { $0.id == createdId } ?? self.msTeams.channels.last
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Microsoft Teams channel connected"))
            completion?(created, nil)
        }
    }

    func removeMSTeamsChannel(channelId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        msTeamsBusyIds.insert(channelId)
        msTeamsError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamIntegrationsRules.removeMSTeamsChannelRequest(teamId: teamId, channelId: channelId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.msTeamsBusyIds.remove(channelId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.msTeamsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let rawChannels = dict["channels"] as? [Any] {
                let msChannels = rawChannels.compactMap { item -> TeamMSTeamsChannelItem? in
                    guard let chDict = item as? [String: Any],
                          (chDict["kind"] as? String)?.lowercased() == "ms_teams" else { return nil }
                    return TeamMSTeamsChannelItem(json: chDict)
                }
                self.msTeams = TeamMSTeamsInfo(channels: msChannels, manifestUrl: self.msTeams.manifestUrl)
            } else {
                let remaining = self.msTeams.channels.filter { $0.id != channelId }
                self.msTeams = TeamMSTeamsInfo(channels: remaining, manifestUrl: self.msTeams.manifestUrl)
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Microsoft Teams channel removed"))
            completion?(nil)
        }
    }

    // MARK: On-Duty Calendar Feed Rotation

    func rotateCalendarToken(completion: ((TeamCalendarFeedInfo?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        calendarRotating = true
        calendarError = nil
        dialog?.showSaving(NBLocalization.text("Rotating link..."))
        let req = TeamIntegrationsRules.rotateCalendarTokenRequest(teamId: teamId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.calendarRotating = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let updated = TeamCalendarFeedInfo(json: dict["calendar_feed"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.calendarError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.calendarFeed = updated
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Calendar link rotated"))
            completion?(updated, nil)
        }
    }
}
