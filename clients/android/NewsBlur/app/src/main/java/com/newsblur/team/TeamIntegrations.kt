package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.Gson
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.net.URISyntaxException
import java.text.DateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamIntegrations.kt: Step 25 (Integrations, Section 19) Android models, defensive Gson parsers,
 * pure validation & URL safety rules (TeamIntegrationsRules), request builders
 * (TeamIntegrationsRequests), and typed API service (TeamIntegrationsService) matching
 * apps/team/api_keys.py, apps/team/connectors.py, apps/team/calendar_feed.py,
 * apps/team/channel_providers.py (ms_teams), and apps/team/views.py.
 *
 * Flat-team principle: every active teammate (Owner and Member) sees and manages Integrations
 * (Team API keys, MCP/CLI snippets, 8-provider story connectors, Zapier/IFTTT/n8n hooks,
 * Microsoft Teams Adaptive Card channels & manifest, and live on-duty .ics/webcal feeds) and can
 * push visible team stories to configured connectors.
 */

// ===== 1. Models & Defensive Parsers =====

data class TeamApiKeyFolder(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("title") val title: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamApiKeyFolder? {
            if (obj == null) return null
            val folderId = obj.intgLong("folder_id") ?: return null
            val title = obj.intgString("title") ?: "Folder #$folderId"
            return TeamApiKeyFolder(folderId = folderId, title = title)
        }

        fun listFrom(array: JsonArray?): List<TeamApiKeyFolder> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamApiKey(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("key_prefix") val keyPrefix: String = "",
    @SerializedName("scopes") val scopes: List<String> = listOf(TeamIntegrationsRules.SCOPE_READ),
    @SerializedName("folder_ids") val folderIds: List<Long> = emptyList(),
    @SerializedName("folders") val folders: List<TeamApiKeyFolder> = emptyList(),
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("request_count") val requestCount: Long = 0L,
    @SerializedName("last_used_at") val lastUsedAt: Long? = null,
    @SerializedName("created_by") val createdBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
    @SerializedName("revoked_at") val revokedAt: Long? = null,
) {
    val highestScope: String
        get() = TeamIntegrationsRules.highestScope(scopes)

    companion object {
        fun fromJson(obj: JsonObject?): TeamApiKey? {
            if (obj == null) return null
            val id = obj.intgLong("id") ?: return null
            val name = obj.intgString("name") ?: return null
            val normalizedScopes = TeamIntegrationsRules.normalizeScopes(obj.intgStrings("scopes"))
            val parsedFolders = TeamApiKeyFolder.listFrom(obj.get("folders") as? JsonArray)
            val parsedFolderIds =
                obj.intgLongs("folder_ids").ifEmpty {
                    parsedFolders.map { it.folderId }
                }
            return TeamApiKey(
                id = id,
                name = name,
                keyPrefix = obj.intgStringAllowEmpty("key_prefix").orEmpty(),
                scopes = normalizedScopes,
                folderIds = parsedFolderIds,
                folders = parsedFolders,
                enabled = obj.intgBool("enabled", true),
                requestCount = (obj.intgLong("request_count") ?: 0L).coerceAtLeast(0L),
                lastUsedAt = obj.intgLong("last_used_at"),
                createdBy = obj.intgString("created_by"),
                createdAt = obj.intgLong("created_at"),
                revokedAt = obj.intgLong("revoked_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamApiKey> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamApiKey> =
            listFrom(body?.get("api_keys") as? JsonArray)
    }
}

data class TeamApiKeyDraft(
    val name: String = "",
    val topScope: String = TeamIntegrationsRules.SCOPE_READ,
    val folderIds: Set<Long> = emptySet(),
)

data class TeamApiKeyCreateResult(
    val apiKey: TeamApiKey? = null,
    val rawKey: String = "",
    val apiKeys: List<TeamApiKey> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamApiKeyCreateResult? {
            if (body == null) return null
            if (!body.has("raw_key") && !body.has("api_key") && !body.has("api_keys")) return null
            return TeamApiKeyCreateResult(
                apiKey = TeamApiKey.fromJson(body.get("api_key") as? JsonObject),
                rawKey = body.intgStringAllowEmpty("raw_key").orEmpty(),
                apiKeys = TeamApiKey.listFromBody(body),
            )
        }
    }
}

data class TeamMcpConfig(
    @SerializedName("mcp_url") val mcpUrl: String = "",
    @SerializedName("api_base_url") val apiBaseUrl: String = "",
    @SerializedName("trigger_stories_url") val triggerStoriesUrl: String = "",
    @SerializedName("mcp_json") val mcpJson: String = "",
    @SerializedName("cli_example") val cliExample: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamMcpConfig? {
            if (obj == null) return null
            val mcpUrl = obj.intgStringAllowEmpty("mcp_url").orEmpty()
            val apiBaseUrl = obj.intgStringAllowEmpty("api_base_url").orEmpty()
            val triggerStoriesUrl = obj.intgStringAllowEmpty("trigger_stories_url").orEmpty()
            val mcpJson = obj.intgStringAllowEmpty("mcp_json").orEmpty()
            val cliExample = obj.intgStringAllowEmpty("cli_example").orEmpty()
            if (mcpUrl.isEmpty() && apiBaseUrl.isEmpty() && mcpJson.isEmpty() && cliExample.isEmpty()) {
                return null
            }
            return TeamMcpConfig(
                mcpUrl = mcpUrl,
                apiBaseUrl = apiBaseUrl,
                triggerStoriesUrl = triggerStoriesUrl,
                mcpJson = mcpJson,
                cliExample = cliExample,
            )
        }
    }
}

data class TeamConnectorFieldSpec(
    @SerializedName("key") val key: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("placeholder") val placeholder: String = "",
    @SerializedName("required") val required: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamConnectorFieldSpec? {
            if (obj == null) return null
            val key = obj.intgString("key") ?: return null
            return TeamConnectorFieldSpec(
                key = key,
                label = obj.intgString("label") ?: key,
                placeholder = obj.intgStringAllowEmpty("placeholder").orEmpty(),
                required = obj.intgBool("required", false),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamConnectorFieldSpec> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamConnectorProviderSpec(
    @SerializedName("provider") val provider: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("category") val category: String = TeamIntegrationsRules.CATEGORY_OTHER,
    @SerializedName("config_fields") val configFields: List<TeamConnectorFieldSpec> = emptyList(),
    @SerializedName("secret_fields") val secretFields: List<TeamConnectorFieldSpec> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamConnectorProviderSpec? {
            if (obj == null) return null
            val provider = obj.intgString("provider")?.trim()?.lowercase(Locale.US) ?: return null
            val fallback = TeamIntegrationsRules.DEFAULT_CONNECTOR_PROVIDERS.firstOrNull { it.provider == provider }
            return TeamConnectorProviderSpec(
                provider = provider,
                label = obj.intgString("label") ?: fallback?.label ?: provider,
                category =
                    obj.intgString("category")?.trim()?.lowercase(Locale.US)
                        ?: fallback?.category
                        ?: TeamIntegrationsRules.CATEGORY_OTHER,
                configFields =
                    TeamConnectorFieldSpec.listFrom(obj.get("config_fields") as? JsonArray).ifEmpty {
                        fallback?.configFields.orEmpty()
                    },
                secretFields =
                    TeamConnectorFieldSpec.listFrom(obj.get("secret_fields") as? JsonArray).ifEmpty {
                        fallback?.secretFields.orEmpty()
                    },
            )
        }

        fun listFrom(array: JsonArray?): List<TeamConnectorProviderSpec> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamConnector(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("provider") val provider: String = "",
    @SerializedName("provider_label") val providerLabel: String = "",
    @SerializedName("category") val category: String = TeamIntegrationsRules.CATEGORY_OTHER,
    @SerializedName("name") val name: String = "",
    @SerializedName("config") val config: Map<String, String> = emptyMap(),
    @SerializedName("credential_hint") val credentialHint: String = "",
    @SerializedName("has_credentials") val hasCredentials: Boolean = false,
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("push_count") val pushCount: Long = 0L,
    @SerializedName("last_pushed_at") val lastPushedAt: Long? = null,
    @SerializedName("last_status") val lastStatus: String = "",
    @SerializedName("last_error") val lastError: String = "",
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    fun toDraft(): TeamConnectorDraft =
        TeamConnectorDraft(
            connectorId = id,
            provider = provider,
            name = name,
            enabled = enabled,
            config = LinkedHashMap(config),
            credentials = emptyMap(),
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamConnector? {
            if (obj == null) return null
            val id = obj.intgLong("id") ?: return null
            val provider = obj.intgString("provider")?.trim()?.lowercase(Locale.US) ?: return null
            val name = obj.intgString("name") ?: return null
            return TeamConnector(
                id = id,
                provider = provider,
                providerLabel = obj.intgString("provider_label") ?: TeamIntegrationsRules.providerLabel(provider),
                category = obj.intgString("category")?.trim()?.lowercase(Locale.US) ?: TeamIntegrationsRules.CATEGORY_OTHER,
                name = name,
                config = obj.intgStringMap("config"),
                credentialHint = obj.intgStringAllowEmpty("credential_hint").orEmpty(),
                hasCredentials = obj.intgBool("has_credentials", false),
                enabled = obj.intgBool("enabled", true),
                pushCount = (obj.intgLong("push_count") ?: 0L).coerceAtLeast(0L),
                lastPushedAt = obj.intgLong("last_pushed_at"),
                lastStatus = obj.intgStringAllowEmpty("last_status").orEmpty().lowercase(Locale.US),
                lastError = obj.intgStringAllowEmpty("last_error").orEmpty(),
                createdAt = obj.intgLong("created_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamConnector> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamConnector> =
            listFrom(body?.get("connectors") as? JsonArray)
    }
}

data class TeamConnectorDraft(
    val connectorId: Long? = null,
    val provider: String = TeamIntegrationsRules.PROVIDER_JIRA,
    val name: String = "",
    val enabled: Boolean = true,
    val config: Map<String, String> = emptyMap(),
    val credentials: Map<String, String> = emptyMap(),
)

data class TeamConnectorSaveResult(
    val connector: TeamConnector? = null,
    val connectors: List<TeamConnector> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamConnectorSaveResult? {
            if (body == null) return null
            if (!body.has("connector") && !body.has("connectors")) return null
            return TeamConnectorSaveResult(
                connector = TeamConnector.fromJson(body.get("connector") as? JsonObject),
                connectors = TeamConnector.listFromBody(body),
            )
        }
    }
}

data class TeamConnectorTestResult(
    val ok: Boolean = false,
    val statusCode: Int? = null,
    val externalId: String = "",
    val externalUrl: String = "",
    val error: String = "",
    val connector: TeamConnector? = null,
    val connectors: List<TeamConnector> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamConnectorTestResult? {
            if (body == null) return null
            if (!body.has("ok") && !body.has("connector") && !body.has("connectors")) return null
            return TeamConnectorTestResult(
                ok = body.intgBool("ok", false),
                statusCode = body.intgInt("status_code"),
                externalId = body.intgStringAllowEmpty("external_id").orEmpty(),
                externalUrl = body.intgStringAllowEmpty("external_url").orEmpty(),
                error = body.intgStringAllowEmpty("error").orEmpty(),
                connector = TeamConnector.fromJson(body.get("connector") as? JsonObject),
                connectors = TeamConnector.listFromBody(body),
            )
        }
    }
}

data class TeamConnectorPush(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("connector_id") val connectorId: Long = 0L,
    @SerializedName("connector_name") val connectorName: String = "",
    @SerializedName("provider") val provider: String = "",
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("story_title") val storyTitle: String = "",
    @SerializedName("story_url") val storyUrl: String = "",
    @SerializedName("external_id") val externalId: String = "",
    @SerializedName("external_url") val externalUrl: String = "",
    @SerializedName("status") val status: String = "ok",
    @SerializedName("error") val error: String = "",
    @SerializedName("pushed_by") val pushedBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    val isOk: Boolean get() = status == "ok"

    companion object {
        fun fromJson(obj: JsonObject?): TeamConnectorPush? {
            if (obj == null) return null
            val id = obj.intgLong("id") ?: return null
            val connectorId = obj.intgLong("connector_id") ?: 0L
            return TeamConnectorPush(
                id = id,
                connectorId = connectorId,
                connectorName = obj.intgStringAllowEmpty("connector_name").orEmpty(),
                provider = obj.intgStringAllowEmpty("provider").orEmpty().lowercase(Locale.US),
                storyHash = obj.intgStringAllowEmpty("story_hash").orEmpty(),
                storyTitle = obj.intgStringAllowEmpty("story_title").orEmpty(),
                storyUrl = obj.intgStringAllowEmpty("story_url").orEmpty(),
                externalId = obj.intgStringAllowEmpty("external_id").orEmpty(),
                externalUrl = obj.intgStringAllowEmpty("external_url").orEmpty(),
                status = obj.intgString("status")?.trim()?.lowercase(Locale.US) ?: "ok",
                error = obj.intgStringAllowEmpty("error").orEmpty(),
                pushedBy = obj.intgString("pushed_by"),
                createdAt = obj.intgLong("created_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamConnectorPush> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamConnectorPush> =
            listFrom(body?.get("pushes") as? JsonArray)
    }
}

data class TeamConnectorPushResult(
    val push: TeamConnectorPush? = null,
    val pushes: List<TeamConnectorPush> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamConnectorPushResult? {
            if (body == null) return null
            if (!body.has("push") && !body.has("pushes")) return null
            return TeamConnectorPushResult(
                push = TeamConnectorPush.fromJson(body.get("push") as? JsonObject),
                pushes = TeamConnectorPush.listFromBody(body),
            )
        }
    }
}

data class TeamChoiceOption(
    @SerializedName("value") val value: String = "",
    @SerializedName("label") val label: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamChoiceOption? {
            if (obj == null) return null
            val value = obj.intgString("value")?.trim()?.lowercase(Locale.US) ?: return null
            return TeamChoiceOption(
                value = value,
                label = obj.intgString("label") ?: value,
            )
        }

        fun listFrom(array: JsonArray?): List<TeamChoiceOption> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamAutomationHook(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("platform") val platform: String = TeamIntegrationsRules.PLATFORM_ZAPIER,
    @SerializedName("event") val event: String = TeamIntegrationsRules.EVENT_NEW_STORY,
    @SerializedName("name") val name: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("target_hint") val targetHint: String = "",
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("trigger_count") val triggerCount: Long = 0L,
    @SerializedName("last_triggered_at") val lastTriggeredAt: Long? = null,
    @SerializedName("last_error") val lastError: String = "",
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamAutomationHook? {
            if (obj == null) return null
            val id = obj.intgLong("id") ?: return null
            val platform = obj.intgString("platform")?.trim()?.lowercase(Locale.US) ?: TeamIntegrationsRules.PLATFORM_ZAPIER
            val event = obj.intgString("event")?.trim()?.lowercase(Locale.US) ?: TeamIntegrationsRules.EVENT_NEW_STORY
            return TeamAutomationHook(
                id = id,
                platform = platform,
                event = event,
                name = obj.intgString("name") ?: "${TeamIntegrationsRules.platformLabel(platform)} (${TeamIntegrationsRules.eventLabel(event)})",
                folderId = obj.intgLong("folder_id"),
                folderTitle = obj.intgStringAllowEmpty("folder_title").orEmpty(),
                targetHint = obj.intgStringAllowEmpty("target_hint").orEmpty(),
                enabled = obj.intgBool("enabled", true),
                triggerCount = (obj.intgLong("trigger_count") ?: 0L).coerceAtLeast(0L),
                lastTriggeredAt = obj.intgLong("last_triggered_at"),
                lastError = obj.intgStringAllowEmpty("last_error").orEmpty(),
                createdAt = obj.intgLong("created_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamAutomationHook> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamAutomationHook> =
            listFrom((body?.get("hooks") ?: body?.get("automation_hooks")) as? JsonArray)
    }
}

data class TeamAutomationHookDraft(
    val platform: String = TeamIntegrationsRules.PLATFORM_ZAPIER,
    val event: String = TeamIntegrationsRules.EVENT_NEW_STORY,
    val targetUrl: String = "",
    val folderId: Long? = null,
    val name: String = "",
)

data class TeamAutomationHookSubscribeResult(
    val hook: TeamAutomationHook? = null,
    val hooks: List<TeamAutomationHook> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamAutomationHookSubscribeResult? {
            if (body == null) return null
            if (!body.has("hook") && !body.has("hooks") && !body.has("automation_hooks")) return null
            return TeamAutomationHookSubscribeResult(
                hook = TeamAutomationHook.fromJson(body.get("hook") as? JsonObject),
                hooks = TeamAutomationHook.listFromBody(body),
            )
        }
    }
}

data class TeamCalendarFolderFeed(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("title") val title: String = "",
    @SerializedName("https_url") val httpsUrl: String = "",
    @SerializedName("webcal_url") val webcalUrl: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamCalendarFolderFeed? {
            if (obj == null) return null
            val folderId = obj.intgLong("folder_id") ?: return null
            val httpsUrl = obj.intgString("https_url") ?: return null
            return TeamCalendarFolderFeed(
                folderId = folderId,
                title = obj.intgString("title") ?: "Folder #$folderId",
                httpsUrl = httpsUrl,
                webcalUrl = obj.intgStringAllowEmpty("webcal_url").orEmpty(),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamCalendarFolderFeed> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamCalendarFeedInfo(
    @SerializedName("https_url") val httpsUrl: String = "",
    @SerializedName("webcal_url") val webcalUrl: String = "",
    @SerializedName("folder_feeds") val folderFeeds: List<TeamCalendarFolderFeed> = emptyList(),
    @SerializedName("schedule_count") val scheduleCount: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamCalendarFeedInfo? {
            if (obj == null) return null
            val httpsUrl = obj.intgString("https_url") ?: return null
            return TeamCalendarFeedInfo(
                httpsUrl = httpsUrl,
                webcalUrl = obj.intgStringAllowEmpty("webcal_url").orEmpty(),
                folderFeeds = TeamCalendarFolderFeed.listFrom(obj.get("folder_feeds") as? JsonArray),
                scheduleCount = (obj.intgInt("schedule_count") ?: 0).coerceAtLeast(0),
            )
        }

        fun fromBody(body: JsonObject?): TeamCalendarFeedInfo? =
            fromJson(body?.get("calendar_feed") as? JsonObject)
    }
}

data class TeamMsTeamsChannel(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("address_hint") val addressHint: String = "",
    @SerializedName("status") val status: String = "active",
    @SerializedName("channel_label") val channelLabel: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamMsTeamsChannel? {
            if (obj == null) return null
            val id = obj.intgLong("id") ?: return null
            val name = obj.intgString("name") ?: return null
            return TeamMsTeamsChannel(
                id = id,
                name = name,
                addressHint = obj.intgStringAllowEmpty("address_hint").orEmpty(),
                status = obj.intgString("status")?.trim()?.lowercase(Locale.US) ?: "active",
                channelLabel = obj.intgStringAllowEmpty("channel_label").orEmpty(),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamMsTeamsChannel> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamMsTeamsInfo(
    @SerializedName("channels") val channels: List<TeamMsTeamsChannel> = emptyList(),
    @SerializedName("manifest_url") val manifestUrl: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamMsTeamsInfo {
            if (obj == null) return TeamMsTeamsInfo()
            return TeamMsTeamsInfo(
                channels = TeamMsTeamsChannel.listFrom(obj.get("channels") as? JsonArray),
                manifestUrl = obj.intgStringAllowEmpty("manifest_url").orEmpty(),
            )
        }
    }
}

data class TeamMsTeamsChannelDraft(
    val name: String = "",
    val address: String = "",
    val channelLabel: String = "",
)

data class TeamIntegrationsOverview(
    @SerializedName("can_edit") val canEdit: Boolean = true,
    @SerializedName("api_keys") val apiKeys: List<TeamApiKey> = emptyList(),
    @SerializedName("mcp_config") val mcpConfig: TeamMcpConfig? = null,
    @SerializedName("connectors") val connectors: List<TeamConnector> = emptyList(),
    @SerializedName("connector_providers") val connectorProviders: List<TeamConnectorProviderSpec> =
        TeamIntegrationsRules.DEFAULT_CONNECTOR_PROVIDERS,
    @SerializedName("automation_hooks") val automationHooks: List<TeamAutomationHook> = emptyList(),
    @SerializedName("hook_platforms") val hookPlatforms: List<TeamChoiceOption> =
        TeamIntegrationsRules.DEFAULT_HOOK_PLATFORMS,
    @SerializedName("hook_events") val hookEvents: List<TeamChoiceOption> =
        TeamIntegrationsRules.DEFAULT_HOOK_EVENTS,
    @SerializedName("calendar_feed") val calendarFeed: TeamCalendarFeedInfo? = null,
    @SerializedName("ms_teams") val msTeams: TeamMsTeamsInfo = TeamMsTeamsInfo(),
) {
    companion object {
        fun from(body: JsonObject?): TeamIntegrationsOverview? {
            if (body == null) return null
            val hasAnySection =
                body.has("api_keys") ||
                    body.has("mcp_config") ||
                    body.has("connectors") ||
                    body.has("automation_hooks") ||
                    body.has("calendar_feed") ||
                    body.has("ms_teams")
            if (!hasAnySection) return null
            val parsedProviders = TeamConnectorProviderSpec.listFrom(body.get("connector_providers") as? JsonArray)
            val parsedPlatforms = TeamChoiceOption.listFrom(body.get("hook_platforms") as? JsonArray)
            val parsedEvents = TeamChoiceOption.listFrom(body.get("hook_events") as? JsonArray)
            return TeamIntegrationsOverview(
                canEdit = body.intgBool("can_edit", true),
                apiKeys = TeamApiKey.listFrom(body.get("api_keys") as? JsonArray),
                mcpConfig = TeamMcpConfig.fromJson(body.get("mcp_config") as? JsonObject),
                connectors = TeamConnector.listFrom(body.get("connectors") as? JsonArray),
                connectorProviders = parsedProviders.ifEmpty { TeamIntegrationsRules.DEFAULT_CONNECTOR_PROVIDERS },
                automationHooks = TeamAutomationHook.listFrom(body.get("automation_hooks") as? JsonArray),
                hookPlatforms = parsedPlatforms.ifEmpty { TeamIntegrationsRules.DEFAULT_HOOK_PLATFORMS },
                hookEvents = parsedEvents.ifEmpty { TeamIntegrationsRules.DEFAULT_HOOK_EVENTS },
                calendarFeed = TeamCalendarFeedInfo.fromJson(body.get("calendar_feed") as? JsonObject),
                msTeams = TeamMsTeamsInfo.fromJson(body.get("ms_teams") as? JsonObject),
            )
        }
    }
}

// ===== 2. Pure Validation, SSRF & URL Safety, and Formatting Rules =====

object TeamIntegrationsRules {
    const val MAX_API_KEYS_PER_TEAM = 50
    const val MAX_CONNECTORS_PER_TEAM = 40
    const val MAX_HOOKS_PER_TEAM = 50
    const val MAX_NAME_LENGTH = 80
    const val MAX_CONFIG_VALUE_LENGTH = 400
    const val MAX_CONNECTOR_URL_LENGTH = 512
    const val MAX_HOOK_URL_LENGTH = 764
    const val KEY_PREFIX = "nb_team_"
    const val CHANNEL_KIND_MS_TEAMS = "ms_teams"

    const val SCOPE_READ = "read"
    const val SCOPE_TRIAGE = "triage"
    const val SCOPE_WRITE = "write"
    val SCOPES = listOf(SCOPE_READ, SCOPE_TRIAGE, SCOPE_WRITE)
    private val SCOPE_RANK = mapOf(SCOPE_READ to 1, SCOPE_TRIAGE to 2, SCOPE_WRITE to 3)

    const val PROVIDER_JIRA = "jira"
    const val PROVIDER_LINEAR = "linear"
    const val PROVIDER_ASANA = "asana"
    const val PROVIDER_TRELLO = "trello"
    const val PROVIDER_NOTION = "notion"
    const val PROVIDER_GOOGLE_SHEETS = "google_sheets"
    const val PROVIDER_SALESFORCE = "salesforce"
    const val PROVIDER_HUBSPOT = "hubspot"

    const val CATEGORY_TICKETING = "ticketing"
    const val CATEGORY_KNOWLEDGE = "knowledge"
    const val CATEGORY_CRM = "crm"
    const val CATEGORY_OTHER = "other"

    val SALESFORCE_OBJECT_TYPES = listOf("Task", "Case", "Note")

    const val PLATFORM_ZAPIER = "zapier"
    const val PLATFORM_IFTTT = "ifttt"
    const val PLATFORM_N8N = "n8n"
    const val PLATFORM_CUSTOM = "custom"

    const val EVENT_NEW_STORY = "new_story"
    const val EVENT_FOCUS_STORY = "focus_story"
    const val EVENT_STORY_CLAIMED = "story_claimed"
    const val EVENT_STORY_FLAGGED = "story_flagged"
    const val EVENT_STORY_SAVED = "story_saved"

    /** Exact host suffixes enforced by apps/team/channel_providers.py MS_TEAMS_HOST_SUFFIXES. */
    val MS_TEAMS_HOST_SUFFIXES =
        listOf(
            ".logic.azure.com",
            ".environment.api.powerplatform.com",
            ".webhook.office.com",
        )

    /** Fallback 8-provider catalog matching apps/team/connectors.py CONNECTOR_PROVIDERS. */
    val DEFAULT_CONNECTOR_PROVIDERS: List<TeamConnectorProviderSpec> =
        listOf(
            TeamConnectorProviderSpec(
                provider = PROVIDER_JIRA,
                label = "Jira",
                category = CATEGORY_TICKETING,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("site_url", "Jira Site URL", "https://your-org.atlassian.net", true),
                        TeamConnectorFieldSpec("email", "Atlassian Email", "bot@company.com", true),
                        TeamConnectorFieldSpec("project_key", "Project Key", "INTEL", true),
                        TeamConnectorFieldSpec("issue_type", "Issue Type", "Task", false),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("api_token", "API Token", "Atlassian API token", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_LINEAR,
                label = "Linear",
                category = CATEGORY_TICKETING,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("team_id", "Linear Team ID", "UUID of Linear team", true),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("api_key", "API Key", "lin_api_...", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_ASANA,
                label = "Asana",
                category = CATEGORY_TICKETING,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("project_gid", "Project GID", "1200000000000", true),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("access_token", "Personal Access Token", "Asana PAT", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_TRELLO,
                label = "Trello",
                category = CATEGORY_TICKETING,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("list_id", "List ID", "Trello list ID", true),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("api_key", "API Key", "Trello API key", true),
                        TeamConnectorFieldSpec("token", "API Token", "Trello token", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_NOTION,
                label = "Notion",
                category = CATEGORY_KNOWLEDGE,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("database_id", "Database ID", "Notion database UUID", true),
                        TeamConnectorFieldSpec("title_property", "Title Property", "Name", false),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("api_token", "Internal Integration Token", "secret_...", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_GOOGLE_SHEETS,
                label = "Google Sheets",
                category = CATEGORY_KNOWLEDGE,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("spreadsheet_id", "Spreadsheet ID (optional if using webhook)", "1BxiMVs0XRA...", false),
                        TeamConnectorFieldSpec("sheet_name", "Sheet Name", "Sheet1", false),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec(
                            "webhook_url",
                            "Apps Script / Webhook URL (or leave blank to use Access Token)",
                            "https://script.google.com/macros/s/.../exec",
                            false,
                        ),
                        TeamConnectorFieldSpec("access_token", "Google OAuth Access Token (optional)", "ya29...", false),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_SALESFORCE,
                label = "Salesforce",
                category = CATEGORY_CRM,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("instance_url", "Instance URL", "https://your-org.my.salesforce.com", true),
                        TeamConnectorFieldSpec("object_type", "Object Type (Task, Case, or Note)", "Task", false),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("access_token", "Access Token", "Salesforce Bearer token", true),
                    ),
            ),
            TeamConnectorProviderSpec(
                provider = PROVIDER_HUBSPOT,
                label = "HubSpot",
                category = CATEGORY_CRM,
                configFields =
                    listOf(
                        TeamConnectorFieldSpec("association_note", "Default Tag / Prefix", "Competitive Intel", false),
                    ),
                secretFields =
                    listOf(
                        TeamConnectorFieldSpec("access_token", "Private App Token", "pat-na1-...", true),
                    ),
            ),
        )

    val DEFAULT_HOOK_PLATFORMS: List<TeamChoiceOption> =
        listOf(
            TeamChoiceOption(PLATFORM_ZAPIER, "Zapier"),
            TeamChoiceOption(PLATFORM_IFTTT, "IFTTT"),
            TeamChoiceOption(PLATFORM_N8N, "n8n"),
            TeamChoiceOption(PLATFORM_CUSTOM, "Custom"),
        )

    val DEFAULT_HOOK_EVENTS: List<TeamChoiceOption> =
        listOf(
            TeamChoiceOption(EVENT_NEW_STORY, "New story"),
            TeamChoiceOption(EVENT_FOCUS_STORY, "Focus story"),
            TeamChoiceOption(EVENT_STORY_CLAIMED, "Story claimed"),
            TeamChoiceOption(EVENT_STORY_FLAGGED, "Story flagged"),
            TeamChoiceOption(EVENT_STORY_SAVED, "Story saved"),
        )

    private val WHITESPACE_RE = Regex("\\s+")
    private val SLUG_RE = Regex("[^a-zA-Z0-9_-]+")
    private val IPV4_RE = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$")
    private val URL_CONFIG_KEYS = setOf("site_url", "instance_url")

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        API_KEY_NAME_REQUIRED(R.string.team_integrations_error_api_key_name),
        INVALID_API_KEY_SCOPE(R.string.team_integrations_error_api_key_scope),
        TOO_MANY_API_KEYS(R.string.team_integrations_error_api_key_limit),
        INVALID_CONNECTOR_PROVIDER(R.string.team_integrations_error_connector_provider),
        CONNECTOR_NAME_REQUIRED(R.string.team_integrations_error_connector_name),
        CONNECTOR_CONFIG_REQUIRED(R.string.team_integrations_error_connector_config),
        CONNECTOR_SECRET_REQUIRED(R.string.team_integrations_error_connector_secret),
        UNSAFE_CONNECTOR_URL(R.string.team_integrations_error_connector_url),
        TOO_MANY_CONNECTORS(R.string.team_integrations_error_connector_limit),
        GOOGLE_SHEETS_CREDENTIALS_REQUIRED(R.string.team_integrations_error_sheets_creds),
        GOOGLE_SHEETS_SPREADSHEET_REQUIRED(R.string.team_integrations_error_sheets_spreadsheet),
        INVALID_HOOK_PLATFORM(R.string.team_integrations_error_hook_platform),
        INVALID_HOOK_EVENT(R.string.team_integrations_error_hook_event),
        INVALID_HOOK_URL(R.string.team_integrations_error_hook_url),
        TOO_MANY_HOOKS(R.string.team_integrations_error_hook_limit),
        MS_TEAMS_NAME_REQUIRED(R.string.team_integrations_error_ms_teams_name),
        INVALID_MS_TEAMS_URL(R.string.team_integrations_error_ms_teams_url),
        PUSH_CONNECTOR_REQUIRED(R.string.team_integrations_error_push_connector),
        PUSH_STORY_REQUIRED(R.string.team_integrations_error_push_story),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    /** Flat-team principle: every active teammate (Owner and Member) sees and manages Integrations. */
    fun canEdit(
        team: TeamPayload?,
        overview: TeamIntegrationsOverview?,
    ): Boolean = team?.isActive == true && (overview?.canEdit != false)

    fun collapseWhitespace(raw: String?): String = raw?.trim()?.replace(WHITESPACE_RE, " ").orEmpty()

    /** Matches apps/team/api_keys.py _normalize_scopes: higher scopes imply lower scopes in canonical order. */
    fun normalizeScopes(rawScopes: Collection<String>?): List<String> {
        val clean =
            rawScopes
                .orEmpty()
                .map { it.trim().lowercase(Locale.US) }
                .filter { it in SCOPE_RANK }
        if (clean.isEmpty()) return listOf(SCOPE_READ)
        val top = clean.maxOf { SCOPE_RANK.getValue(it) }
        return SCOPES.filter { SCOPE_RANK.getValue(it) <= top }
    }

    fun highestScope(rawScopes: Collection<String>?): String =
        normalizeScopes(rawScopes).lastOrNull() ?: SCOPE_READ

    // ---- SSRF & URL Safety Guards ----

    /**
     * Validates a user-supplied outbound HTTPS URL (connector site/instance/webhook URL, automation hook target):
     * - Must be `https://` with valid host, no userinfo, no embedded whitespace, and within [maxLength].
     * - Blocks loopback, private RFC1918, CGNAT, link-local/metadata, multicast, and `.local`/`.internal`/`.localhost` hosts.
     */
    fun isSafePublicHttpsUrl(
        rawUrl: String?,
        maxLength: Int = MAX_HOOK_URL_LENGTH,
    ): Boolean {
        val trimmed = rawUrl?.trim().orEmpty()
        if (trimmed.isEmpty() || trimmed.length > maxLength) return false
        if (trimmed.any { it.isWhitespace() || it.code < 0x20 }) return false
        if (!trimmed.startsWith("https://", ignoreCase = true)) return false
        val uri =
            try {
                URI(trimmed)
            } catch (_: URISyntaxException) {
                return false
            }
        if (!uri.scheme.equals("https", ignoreCase = true)) return false
        if (!uri.rawUserInfo.isNullOrEmpty()) return false
        val host = uri.host?.trim()?.lowercase(Locale.US)?.takeIf { it.isNotEmpty() } ?: return false
        return isPublicHost(host)
    }

    private fun isPublicHost(rawHost: String): Boolean {
        val host = rawHost.removePrefix("[").removeSuffix("]")
        if (host.isEmpty()) return false
        if (
            host == "localhost" ||
            host.endsWith(".localhost") ||
            host.endsWith(".local") ||
            host.endsWith(".internal") ||
            host == "ip6-localhost" ||
            host == "ip6-loopback"
        ) {
            return false
        }
        // IPv6 check: block loopback, unspecified, link-local, unique-local, and IPv4-mapped private addresses.
        if (host.contains(':')) {
            val lower = host.lowercase(Locale.US)
            if (lower == "::1" || lower == "::" || lower.startsWith("fe8") || lower.startsWith("fe9") ||
                lower.startsWith("fea") || lower.startsWith("feb") || lower.startsWith("fc") || lower.startsWith("fd") ||
                lower.startsWith("ff") || lower.startsWith("0:")
            ) {
                return false
            }
            if (lower.startsWith("::ffff:")) {
                val mappedV4 = lower.removePrefix("::ffff:")
                return isPublicIpv4(mappedV4) == true
            }
            return true
        }
        // IPv4 literal check.
        isPublicIpv4(host)?.let { return it }
        // Domain name check: must have at least two non-empty labels.
        if (host.startsWith(".") || host.endsWith(".") || !host.contains('.')) return false
        val labels = host.split('.')
        return labels.size >= 2 && labels.all { it.isNotEmpty() && !it.startsWith("-") && !it.endsWith("-") }
    }

    /** Returns null if [host] is not an IPv4 dotted quad; true if public; false if private/loopback/reserved/invalid. */
    private fun isPublicIpv4(host: String): Boolean? {
        val match = IPV4_RE.matchEntire(host) ?: return null
        val a = match.groupValues[1].toIntOrNull() ?: return false
        val b = match.groupValues[2].toIntOrNull() ?: return false
        val c = match.groupValues[3].toIntOrNull() ?: return false
        val d = match.groupValues[4].toIntOrNull() ?: return false
        if (a > 255 || b > 255 || c > 255 || d > 255) return false
        if (a == 0 || a == 10 || a == 127 || a >= 224) return false
        if (a == 100 && b in 64..127) return false
        if (a == 169 && b == 254) return false
        if (a == 172 && b in 16..31) return false
        if (a == 192 && b == 168) return false
        if (a == 192 && b == 0 && c in listOf(0, 2)) return false
        if (a == 198 && b in 18..19) return false
        return true
    }

    /**
     * Validates a Microsoft Teams Power Automate Workflows webhook URL matching
     * apps/team/channel_providers.py MS_TEAMS_HOST_SUFFIXES.
     */
    fun isValidMsTeamsWebhookUrl(rawUrl: String?): Boolean {
        if (!isSafePublicHttpsUrl(rawUrl, MAX_HOOK_URL_LENGTH)) return false
        val host =
            try {
                URI(rawUrl!!.trim()).host?.lowercase(Locale.US).orEmpty()
            } catch (_: URISyntaxException) {
                return false
            }
        return MS_TEAMS_HOST_SUFFIXES.any { suffix ->
            host.endsWith(suffix) && host.length > suffix.length && host[host.length - suffix.length - 1] != '.'
        }
    }

    /**
     * Safely resolves an external ticket/manifest URL (relative `/...`, `https://`, or `http://`)
     * while blocking `javascript:`, `file:`, `data:`, `intent:`, and protocol-relative `//` URLs.
     */
    fun resolveExternalUrl(
        rawUrl: String?,
        buildServerUrl: (String) -> String,
    ): String? {
        val trimmed = rawUrl?.trim().orEmpty()
        if (trimmed.isEmpty() || trimmed.startsWith("//") || trimmed.any { it.isWhitespace() || it.code < 0x20 }) return null
        if (trimmed.startsWith("/")) return buildServerUrl(trimmed)
        val lower = trimmed.lowercase(Locale.US)
        if (!lower.startsWith("https://") && !lower.startsWith("http://")) return null
        return try {
            val uri = URI(trimmed)
            if (uri.host.isNullOrBlank()) null else trimmed
        } catch (_: URISyntaxException) {
            null
        }
    }

    /**
     * Validates a server-provided on-duty calendar feed URL (`https://` or `webcal://` when [allowWebcal] is true)
     * before launching ACTION_VIEW. Blocks `http://`, `javascript:`, `file:`, `data:`, and `//`.
     */
    fun resolveCalendarUrl(
        rawUrl: String?,
        allowWebcal: Boolean = true,
    ): String? {
        val trimmed = rawUrl?.trim().orEmpty()
        if (trimmed.isEmpty() || trimmed.startsWith("//") || trimmed.any { it.isWhitespace() || it.code < 0x20 }) return null
        val lower = trimmed.lowercase(Locale.US)
        val schemeOk = lower.startsWith("https://") || (allowWebcal && lower.startsWith("webcal://"))
        if (!schemeOk) return null
        return try {
            val uri = URI(trimmed)
            if (uri.host.isNullOrBlank() || !uri.rawUserInfo.isNullOrEmpty()) null else trimmed
        } catch (_: URISyntaxException) {
            null
        }
    }

    fun manifestPath(teamId: Long): String = "/team/integrations/ms_teams/manifest?team_id=$teamId"

    /** Matches apps/team/views.py integrations_ms_teams_manifest_view filename slug. */
    fun manifestFilename(teamName: String?): String {
        val slug = SLUG_RE.replace(teamName.orEmpty(), "-").trim('-').lowercase(Locale.US).ifEmpty { "team" }
        return "$slug-ms-teams-manifest.json"
    }

    // ---- Validators ----

    fun validateApiKey(
        draft: TeamApiKeyDraft,
        existingCount: Int = 0,
    ): ValidationResult {
        if (existingCount >= MAX_API_KEYS_PER_TEAM) return ValidationResult.fail(ValidationError.TOO_MANY_API_KEYS)
        if (collapseWhitespace(draft.name).isEmpty()) return ValidationResult.fail(ValidationError.API_KEY_NAME_REQUIRED)
        val scope = draft.topScope.trim().lowercase(Locale.US)
        if (scope !in SCOPE_RANK) return ValidationResult.fail(ValidationError.INVALID_API_KEY_SCOPE)
        return ValidationResult.VALID
    }

    fun validateConnector(
        draft: TeamConnectorDraft,
        providers: List<TeamConnectorProviderSpec> = DEFAULT_CONNECTOR_PROVIDERS,
        existingCount: Int = 0,
    ): ValidationResult {
        val isCreate = draft.connectorId == null
        if (isCreate && existingCount >= MAX_CONNECTORS_PER_TEAM) {
            return ValidationResult.fail(ValidationError.TOO_MANY_CONNECTORS)
        }
        val provider = draft.provider.trim().lowercase(Locale.US)
        val spec =
            providers.ifEmpty { DEFAULT_CONNECTOR_PROVIDERS }.firstOrNull { it.provider == provider }
                ?: return ValidationResult.fail(ValidationError.INVALID_CONNECTOR_PROVIDER)
        if (collapseWhitespace(draft.name).isEmpty()) {
            return ValidationResult.fail(ValidationError.CONNECTOR_NAME_REQUIRED)
        }
        for (field in spec.configFields) {
            val value = draft.config[field.key]?.trim().orEmpty()
            if (field.required && value.isEmpty()) {
                return ValidationResult.fail(ValidationError.CONNECTOR_CONFIG_REQUIRED)
            }
            if (field.key in URL_CONFIG_KEYS && value.isNotEmpty()) {
                if (!isSafePublicHttpsUrl(value.trimEnd('/'), MAX_CONNECTOR_URL_LENGTH)) {
                    return ValidationResult.fail(ValidationError.UNSAFE_CONNECTOR_URL)
                }
            }
        }
        if (provider == PROVIDER_GOOGLE_SHEETS) {
            val webhookUrl = draft.credentials["webhook_url"]?.trim().orEmpty()
            val accessToken = draft.credentials["access_token"]?.trim().orEmpty()
            val spreadsheetId = draft.config["spreadsheet_id"]?.trim().orEmpty()
            if (webhookUrl.isNotEmpty() && !isSafePublicHttpsUrl(webhookUrl.trimEnd('/'), MAX_CONNECTOR_URL_LENGTH)) {
                return ValidationResult.fail(ValidationError.UNSAFE_CONNECTOR_URL)
            }
            if (isCreate) {
                if (webhookUrl.isEmpty() && accessToken.isEmpty()) {
                    return ValidationResult.fail(ValidationError.GOOGLE_SHEETS_CREDENTIALS_REQUIRED)
                }
                if (accessToken.isNotEmpty() && spreadsheetId.isEmpty()) {
                    return ValidationResult.fail(ValidationError.GOOGLE_SHEETS_SPREADSHEET_REQUIRED)
                }
            }
        } else if (isCreate) {
            for (field in spec.secretFields) {
                if (field.required && draft.credentials[field.key]?.trim().isNullOrEmpty()) {
                    return ValidationResult.fail(ValidationError.CONNECTOR_SECRET_REQUIRED)
                }
            }
        }
        return ValidationResult.VALID
    }

    fun validateAutomationHook(
        draft: TeamAutomationHookDraft,
        allowedPlatforms: List<TeamChoiceOption> = DEFAULT_HOOK_PLATFORMS,
        allowedEvents: List<TeamChoiceOption> = DEFAULT_HOOK_EVENTS,
        existingCount: Int = 0,
    ): ValidationResult {
        if (existingCount >= MAX_HOOKS_PER_TEAM) return ValidationResult.fail(ValidationError.TOO_MANY_HOOKS)
        val platform = draft.platform.trim().lowercase(Locale.US)
        val validPlatforms = allowedPlatforms.ifEmpty { DEFAULT_HOOK_PLATFORMS }.map { it.value }.toSet()
        if (platform !in validPlatforms) return ValidationResult.fail(ValidationError.INVALID_HOOK_PLATFORM)
        val event = draft.event.trim().lowercase(Locale.US)
        val validEvents = allowedEvents.ifEmpty { DEFAULT_HOOK_EVENTS }.map { it.value }.toSet()
        if (event !in validEvents) return ValidationResult.fail(ValidationError.INVALID_HOOK_EVENT)
        if (!isSafePublicHttpsUrl(draft.targetUrl, MAX_HOOK_URL_LENGTH)) {
            return ValidationResult.fail(ValidationError.INVALID_HOOK_URL)
        }
        return ValidationResult.VALID
    }

    fun validateMsTeamsChannel(draft: TeamMsTeamsChannelDraft): ValidationResult {
        if (collapseWhitespace(draft.name).isEmpty()) return ValidationResult.fail(ValidationError.MS_TEAMS_NAME_REQUIRED)
        if (!isValidMsTeamsWebhookUrl(draft.address)) return ValidationResult.fail(ValidationError.INVALID_MS_TEAMS_URL)
        return ValidationResult.VALID
    }

    fun validateStoryPush(
        connectorId: Long?,
        storyHash: String?,
    ): ValidationResult {
        if (connectorId == null || connectorId <= 0L) return ValidationResult.fail(ValidationError.PUSH_CONNECTOR_REQUIRED)
        val hash = storyHash?.trim().orEmpty()
        if (hash.isEmpty() || !hash.contains(':')) return ValidationResult.fail(ValidationError.PUSH_STORY_REQUIRED)
        return ValidationResult.VALID
    }

    // ---- Display & Formatting Helpers ----

    fun providerLabel(
        provider: String?,
        providers: List<TeamConnectorProviderSpec> = DEFAULT_CONNECTOR_PROVIDERS,
    ): String {
        val clean = provider?.trim()?.lowercase(Locale.US).orEmpty()
        return providers.firstOrNull { it.provider == clean }?.label
            ?: DEFAULT_CONNECTOR_PROVIDERS.firstOrNull { it.provider == clean }?.label
            ?: clean
    }

    fun platformLabel(
        platform: String?,
        platforms: List<TeamChoiceOption> = DEFAULT_HOOK_PLATFORMS,
    ): String {
        val clean = platform?.trim()?.lowercase(Locale.US).orEmpty()
        return platforms.firstOrNull { it.value == clean }?.label
            ?: DEFAULT_HOOK_PLATFORMS.firstOrNull { it.value == clean }?.label
            ?: clean
    }

    fun eventLabel(
        event: String?,
        events: List<TeamChoiceOption> = DEFAULT_HOOK_EVENTS,
    ): String {
        val clean = event?.trim()?.lowercase(Locale.US).orEmpty()
        return events.firstOrNull { it.value == clean }?.label
            ?: DEFAULT_HOOK_EVENTS.firstOrNull { it.value == clean }?.label
            ?: clean
    }

    @StringRes
    fun categoryLabelRes(category: String?): Int =
        when (category?.trim()?.lowercase(Locale.US)) {
            CATEGORY_TICKETING -> R.string.team_integrations_category_ticketing
            CATEGORY_KNOWLEDGE -> R.string.team_integrations_category_knowledge
            CATEGORY_CRM -> R.string.team_integrations_category_crm
            else -> R.string.team_integrations_category_other
        }

    @StringRes
    fun scopeLabelRes(scope: String?): Int =
        when (scope?.trim()?.lowercase(Locale.US)) {
            SCOPE_WRITE -> R.string.team_integrations_scope_write
            SCOPE_TRIAGE -> R.string.team_integrations_scope_triage
            else -> R.string.team_integrations_scope_read
        }

    @StringRes
    fun scopeTipRes(scope: String?): Int =
        when (scope?.trim()?.lowercase(Locale.US)) {
            SCOPE_WRITE -> R.string.team_integrations_scope_write_tip
            SCOPE_TRIAGE -> R.string.team_integrations_scope_triage_tip
            else -> R.string.team_integrations_scope_read_tip
        }

    fun formatUnixDateTime(
        unixSeconds: Long?,
        locale: Locale = Locale.getDefault(),
        zone: TimeZone = TimeZone.getDefault(),
    ): String =
        unixSeconds
            ?.let {
                DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT, locale)
                    .apply { timeZone = zone }
                    .format(Date(it * 1000L))
            }.orEmpty()
}

// ===== 3. Request Builders =====

object TeamIntegrationsRequests {
    private val gson = Gson()

    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    fun getOverview(teamId: Long) = Request("/team/integrations", base(teamId), post = false)

    /** Creating a Team API key generates a brand-new secret — never auto-retry. */
    fun createApiKey(
        teamId: Long,
        draft: TeamApiKeyDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "name" to TeamIntegrationsRules.collapseWhitespace(draft.name).take(TeamIntegrationsRules.MAX_NAME_LENGTH)
        for (scope in TeamIntegrationsRules.normalizeScopes(listOf(draft.topScope))) {
            params += "scopes[]" to scope
        }
        for (folderId in draft.folderIds.filter { it > 0L }.sorted()) {
            params += "folder_ids[]" to folderId.toString()
        }
        return Request("/team/integrations/api_keys/create", params, post = true, retry = false)
    }

    fun revokeApiKey(
        teamId: Long,
        keyId: Long,
    ) = Request(
        "/team/integrations/api_keys/revoke",
        base(teamId) + ("key_id" to keyId.toString()),
        post = true,
        retry = false,
    )

    /** Saving a connector seals credentials and creates rows when connectorId is null — never auto-retry. */
    fun saveConnector(
        teamId: Long,
        draft: TeamConnectorDraft,
    ): Request {
        val provider = draft.provider.trim().lowercase(Locale.US)
        val cleanConfig = LinkedHashMap<String, String>()
        draft.config.forEach { (key, raw) ->
            var value = raw.trim().take(TeamIntegrationsRules.MAX_CONFIG_VALUE_LENGTH)
            if (key == "site_url" || key == "instance_url") {
                value = value.trimEnd('/')
            }
            if (provider == TeamIntegrationsRules.PROVIDER_SALESFORCE && key == "object_type" && value.isNotEmpty()) {
                value = if (value in TeamIntegrationsRules.SALESFORCE_OBJECT_TYPES) value else "Task"
            }
            if (value.isNotEmpty()) cleanConfig[key] = value
        }
        val cleanCreds = LinkedHashMap<String, String>()
        draft.credentials.forEach { (key, raw) ->
            var value = raw.trim()
            if (provider == TeamIntegrationsRules.PROVIDER_GOOGLE_SHEETS && key == "webhook_url") {
                value = value.trimEnd('/')
            }
            if (value.isNotEmpty()) cleanCreds[key] = value
        }
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.connectorId?.let { params += "connector_id" to it.toString() }
        params += "provider" to provider
        params += "name" to TeamIntegrationsRules.collapseWhitespace(draft.name).take(TeamIntegrationsRules.MAX_NAME_LENGTH)
        params += "enabled" to if (draft.enabled) "1" else "0"
        params += "config_json" to gson.toJson(cleanConfig)
        params += "credentials_json" to gson.toJson(cleanCreds)
        return Request("/team/integrations/connectors/save", params, post = true, retry = false)
    }

    fun deleteConnector(
        teamId: Long,
        connectorId: Long,
    ) = Request(
        "/team/integrations/connectors/delete",
        base(teamId) + ("connector_id" to connectorId.toString()),
        post = true,
        retry = false,
    )

    /** Testing sends an outbound test ticket/item — never auto-retry. */
    fun testConnector(
        teamId: Long,
        connectorId: Long,
    ) = Request(
        "/team/integrations/connectors/test",
        base(teamId) + ("connector_id" to connectorId.toString()),
        post = true,
        retry = false,
    )

    /** Pushing a story creates a ticket/card/row in an external tool — never auto-retry. */
    fun pushStory(
        teamId: Long,
        connectorId: Long,
        storyHash: String,
        note: String = "",
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "connector_id" to connectorId.toString()
        params += "story_hash" to storyHash.trim()
        note.trim().takeIf { it.isNotEmpty() }?.let { params += "note" to it }
        return Request("/team/integrations/connectors/push", params, post = true, retry = false)
    }

    fun getConnectorPushes(
        teamId: Long,
        storyHash: String? = null,
        connectorId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        storyHash?.trim()?.takeIf { it.isNotEmpty() }?.let { params += "story_hash" to it }
        connectorId?.takeIf { it > 0L }?.let { params += "connector_id" to it.toString() }
        return Request("/team/integrations/connectors/pushes", params, post = false)
    }

    /** Subscribing a webhook creates a new row on every call — never auto-retry. */
    fun subscribeHook(
        teamId: Long,
        draft: TeamAutomationHookDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "platform" to draft.platform.trim().lowercase(Locale.US)
        params += "event" to draft.event.trim().lowercase(Locale.US)
        params += "target_url" to draft.targetUrl.trim()
        draft.folderId?.takeIf { it > 0L }?.let { params += "folder_id" to it.toString() }
        TeamIntegrationsRules
            .collapseWhitespace(draft.name)
            .take(TeamIntegrationsRules.MAX_NAME_LENGTH)
            .takeIf { it.isNotEmpty() }
            ?.let { params += "name" to it }
        return Request("/team/integrations/hooks/subscribe", params, post = true, retry = false)
    }

    fun unsubscribeHook(
        teamId: Long,
        hookId: Long,
    ) = Request(
        "/team/integrations/hooks/unsubscribe",
        base(teamId) + ("hook_id" to hookId.toString()),
        post = true,
        retry = false,
    )

    /** Connecting a Microsoft Teams Workflows channel creates a new TeamChannel — never auto-retry. */
    fun connectMsTeamsChannel(
        teamId: Long,
        draft: TeamMsTeamsChannelDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "kind" to TeamIntegrationsRules.CHANNEL_KIND_MS_TEAMS
        params += "name" to TeamIntegrationsRules.collapseWhitespace(draft.name).take(TeamIntegrationsRules.MAX_NAME_LENGTH)
        params += "address" to draft.address.trim()
        TeamIntegrationsRules
            .collapseWhitespace(draft.channelLabel)
            .take(TeamIntegrationsRules.MAX_NAME_LENGTH)
            .takeIf { it.isNotEmpty() }
            ?.let { params += "channel_label" to it }
        return Request("/team/channels/provider", params, post = true, retry = false)
    }

    fun getMsTeamsManifest(teamId: Long) =
        Request("/team/integrations/ms_teams/manifest", base(teamId), post = false)

    /** Rotating the calendar token immediately invalidates the old .ics URL — never auto-retry. */
    fun rotateCalendarToken(teamId: Long) =
        Request("/team/integrations/calendar/rotate", base(teamId), post = true, retry = false)
}

// ===== 4. Typed API Service =====

class TeamIntegrationsService(
    private val send: suspend (Request) -> TeamApi.Answer,
) {
    data class Outcome<T>(
        val ok: Boolean,
        val data: T? = null,
        val reason: String? = null,
        val message: String? = null,
    )

    private inline fun <T> mapAnswer(
        answer: TeamApi.Answer,
        parse: (JsonObject?) -> T?,
    ): Outcome<T> =
        if (answer.ok) {
            Outcome(ok = true, data = parse(answer.body), reason = answer.reason, message = answer.message)
        } else {
            Outcome(ok = false, data = null, reason = answer.reason, message = answer.message)
        }

    suspend fun getOverview(teamId: Long): Outcome<TeamIntegrationsOverview> =
        mapAnswer(send(TeamIntegrationsRequests.getOverview(teamId)), TeamIntegrationsOverview::from)

    suspend fun createApiKey(
        teamId: Long,
        draft: TeamApiKeyDraft,
    ): Outcome<TeamApiKeyCreateResult> =
        mapAnswer(send(TeamIntegrationsRequests.createApiKey(teamId, draft)), TeamApiKeyCreateResult::fromBody)

    suspend fun revokeApiKey(
        teamId: Long,
        keyId: Long,
    ): Outcome<List<TeamApiKey>> =
        mapAnswer(send(TeamIntegrationsRequests.revokeApiKey(teamId, keyId)), TeamApiKey::listFromBody)

    suspend fun saveConnector(
        teamId: Long,
        draft: TeamConnectorDraft,
    ): Outcome<TeamConnectorSaveResult> =
        mapAnswer(send(TeamIntegrationsRequests.saveConnector(teamId, draft)), TeamConnectorSaveResult::fromBody)

    suspend fun deleteConnector(
        teamId: Long,
        connectorId: Long,
    ): Outcome<List<TeamConnector>> =
        mapAnswer(send(TeamIntegrationsRequests.deleteConnector(teamId, connectorId)), TeamConnector::listFromBody)

    suspend fun testConnector(
        teamId: Long,
        connectorId: Long,
    ): Outcome<TeamConnectorTestResult> =
        mapAnswer(send(TeamIntegrationsRequests.testConnector(teamId, connectorId)), TeamConnectorTestResult::fromBody)

    /** Preserves the server's failed `push` record on refusal so callers can display the upstream error. */
    suspend fun pushStory(
        teamId: Long,
        connectorId: Long,
        storyHash: String,
        note: String = "",
    ): Outcome<TeamConnectorPushResult> {
        val answer = send(TeamIntegrationsRequests.pushStory(teamId, connectorId, storyHash, note))
        return Outcome(
            ok = answer.ok,
            data = TeamConnectorPushResult.fromBody(answer.body),
            reason = answer.reason,
            message = answer.message,
        )
    }

    suspend fun getConnectorPushes(
        teamId: Long,
        storyHash: String? = null,
        connectorId: Long? = null,
    ): Outcome<List<TeamConnectorPush>> =
        mapAnswer(send(TeamIntegrationsRequests.getConnectorPushes(teamId, storyHash, connectorId)), TeamConnectorPush::listFromBody)

    suspend fun subscribeHook(
        teamId: Long,
        draft: TeamAutomationHookDraft,
    ): Outcome<TeamAutomationHookSubscribeResult> =
        mapAnswer(send(TeamIntegrationsRequests.subscribeHook(teamId, draft)), TeamAutomationHookSubscribeResult::fromBody)

    suspend fun unsubscribeHook(
        teamId: Long,
        hookId: Long,
    ): Outcome<List<TeamAutomationHook>> =
        mapAnswer(send(TeamIntegrationsRequests.unsubscribeHook(teamId, hookId)), TeamAutomationHook::listFromBody)

    suspend fun connectMsTeamsChannel(
        teamId: Long,
        draft: TeamMsTeamsChannelDraft,
    ): Outcome<JsonObject> =
        mapAnswer(send(TeamIntegrationsRequests.connectMsTeamsChannel(teamId, draft))) { it }

    suspend fun rotateCalendarToken(teamId: Long): Outcome<TeamCalendarFeedInfo> =
        mapAnswer(send(TeamIntegrationsRequests.rotateCalendarToken(teamId)), TeamCalendarFeedInfo::fromBody)
}

// ===== Private JSON Helpers =====

private fun JsonObject.intgString(key: String): String? =
    get(key)
        ?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }
        ?.asString
        ?.takeIf { it.isNotEmpty() }

private fun JsonObject.intgStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

private fun JsonObject.intgLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

private fun JsonObject.intgInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

private fun JsonObject.intgBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

private fun JsonObject.intgStrings(key: String): List<String> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString }
        .orEmpty()

private fun JsonObject.intgLongs(key: String): List<Long> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }
        .orEmpty()

private fun JsonObject.intgStringMap(key: String): Map<String, String> {
    val obj = get(key) as? JsonObject ?: return emptyMap()
    val out = LinkedHashMap<String, String>()
    for ((k, v) in obj.entrySet()) {
        if (v != null && v.isJsonPrimitive) {
            out[k] = v.asString
        }
    }
    return out
}
