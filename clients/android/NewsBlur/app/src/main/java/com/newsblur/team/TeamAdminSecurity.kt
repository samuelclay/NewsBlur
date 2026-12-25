package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.net.URISyntaxException
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * TeamAdminSecurity.kt: Step 23 (Admin and security, Section 17) Android models, defensive Gson
 * parsers, pure validation & formatting rules (TeamAdminSecurityRules), request/URL builders
 * (TeamAdminSecurityRequests), and typed API service (TeamAdminSecurityService) matching
 * apps/team/groups_workspaces.py, apps/team/auth_security.py, apps/team/compliance.py, and
 * apps/team/views.py. Rendered by TeamAdminSecurityViews.kt.
 */

// ===== 1. Team Groups =====

data class TeamGroupMemberRef(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamGroupMemberRef? {
            if (obj == null) return null
            val uid = obj.secLong("user_id") ?: return null
            return TeamGroupMemberRef(
                userId = uid,
                username = obj.secString("username") ?: "user-$uid",
            )
        }

        fun listFrom(array: JsonArray?): List<TeamGroupMemberRef> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamGroupFolderRef(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("title") val title: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamGroupFolderRef? {
            if (obj == null) return null
            val fid = obj.secLong("folder_id") ?: return null
            return TeamGroupFolderRef(
                folderId = fid,
                title = obj.secString("title") ?: "Folder #$fid",
            )
        }

        fun listFrom(array: JsonArray?): List<TeamGroupFolderRef> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamGroup(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("external_id") val externalId: String = "",
    @SerializedName("synced_from_idp") val syncedFromIdp: Boolean = false,
    @SerializedName("member_ids") val memberIds: List<Long> = emptyList(),
    @SerializedName("members") val members: List<TeamGroupMemberRef> = emptyList(),
    @SerializedName("folder_ids") val folderIds: List<Long> = emptyList(),
    @SerializedName("folders") val folders: List<TeamGroupFolderRef> = emptyList(),
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    fun toDraft(): TeamGroupDraft =
        TeamGroupDraft(
            groupId = id.takeIf { it > 0L },
            name = name,
            description = description,
            memberIds = memberIds.toSet(),
            folderIds = folderIds.toSet(),
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamGroup? {
            if (obj == null) return null
            val id = obj.secLong("id") ?: return null
            val name = obj.secString("name") ?: return null
            val members = TeamGroupMemberRef.listFrom(obj.get("members") as? JsonArray)
            val folders = TeamGroupFolderRef.listFrom(obj.get("folders") as? JsonArray)
            val memberIds = obj.secLongs("member_ids").ifEmpty { members.map { it.userId } }
            val folderIds = obj.secLongs("folder_ids").ifEmpty { folders.map { it.folderId } }
            return TeamGroup(
                id = id,
                name = name,
                description = obj.secStringAllowEmpty("description").orEmpty(),
                externalId = obj.secStringAllowEmpty("external_id").orEmpty(),
                syncedFromIdp = obj.secBool("synced_from_idp", false),
                memberIds = memberIds,
                members = members,
                folderIds = folderIds,
                folders = folders,
                createdAt = obj.secLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamGroup? = fromJson(body?.get("group") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamGroup> =
            (body?.get("groups") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamGroupDraft(
    val groupId: Long? = null,
    val name: String = "",
    val description: String = "",
    val memberIds: Set<Long> = emptySet(),
    val folderIds: Set<Long> = emptySet(),
)

data class TeamGroupsPayload(
    @SerializedName("groups") val groups: List<TeamGroup> = emptyList(),
    @SerializedName("idp_sync_eligible") val idpSyncEligible: Boolean = false,
    @SerializedName("can_edit") val canEdit: Boolean = true,
) {
    companion object {
        fun from(body: JsonObject?): TeamGroupsPayload? {
            if (body == null) return null
            if (!body.has("groups") && !body.has("idp_sync_eligible") && !body.has("can_edit")) return null
            return TeamGroupsPayload(
                groups = TeamGroup.listFrom(body),
                idpSyncEligible = body.secBool("idp_sync_eligible", false),
                canEdit = body.secBool("can_edit", true),
            )
        }
    }
}

data class TeamIdpGroupSyncResult(
    @SerializedName("synced_count") val syncedCount: Int = 0,
    @SerializedName("removed_count") val removedCount: Int = 0,
    val payload: TeamGroupsPayload = TeamGroupsPayload(),
) {
    companion object {
        fun from(body: JsonObject?): TeamIdpGroupSyncResult? {
            if (body == null) return null
            if (!body.has("synced_count") && !body.has("groups")) return null
            return TeamIdpGroupSyncResult(
                syncedCount = (body.secInt("synced_count") ?: 0).coerceAtLeast(0),
                removedCount = (body.secInt("removed_count") ?: 0).coerceAtLeast(0),
                payload = TeamGroupsPayload.from(body) ?: TeamGroupsPayload(),
            )
        }
    }
}

// ===== 2. Client Workspaces =====

data class TeamWorkspaceChannelRef(
    @SerializedName("channel_id") val channelId: Long = 0L,
    @SerializedName("name") val name: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWorkspaceChannelRef? {
            if (obj == null) return null
            val cid = obj.secLong("channel_id") ?: return null
            return TeamWorkspaceChannelRef(
                channelId = cid,
                name = obj.secString("name") ?: "Channel #$cid",
            )
        }

        fun listFrom(array: JsonArray?): List<TeamWorkspaceChannelRef> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamWorkspaceGroupRef(
    @SerializedName("group_id") val groupId: Long = 0L,
    @SerializedName("name") val name: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWorkspaceGroupRef? {
            if (obj == null) return null
            val gid = obj.secLong("group_id") ?: return null
            return TeamWorkspaceGroupRef(
                groupId = gid,
                name = obj.secString("name") ?: "Group #$gid",
            )
        }

        fun listFrom(array: JsonArray?): List<TeamWorkspaceGroupRef> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamWorkspace(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("client_name") val clientName: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("color") val color: String = TeamAdminSecurityRules.DEFAULT_WORKSPACE_COLOR,
    @SerializedName("folder_ids") val folderIds: List<Long> = emptyList(),
    @SerializedName("folders") val folders: List<TeamGroupFolderRef> = emptyList(),
    @SerializedName("channel_ids") val channelIds: List<Long> = emptyList(),
    @SerializedName("channels") val channels: List<TeamWorkspaceChannelRef> = emptyList(),
    @SerializedName("member_ids") val memberIds: List<Long> = emptyList(),
    @SerializedName("members") val members: List<TeamGroupMemberRef> = emptyList(),
    @SerializedName("group_ids") val groupIds: List<Long> = emptyList(),
    @SerializedName("groups") val groups: List<TeamWorkspaceGroupRef> = emptyList(),
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    fun toDraft(): TeamWorkspaceDraft =
        TeamWorkspaceDraft(
            workspaceId = id.takeIf { it > 0L },
            name = name,
            clientName = clientName,
            description = description,
            color = TeamAdminSecurityRules.normalizeWorkspaceColor(color),
            folderIds = folderIds.toSet(),
            channelIds = channelIds.toSet(),
            memberIds = memberIds.toSet(),
            groupIds = groupIds.toSet(),
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamWorkspace? {
            if (obj == null) return null
            val id = obj.secLong("id") ?: return null
            val name = obj.secString("name") ?: return null
            val folders = TeamGroupFolderRef.listFrom(obj.get("folders") as? JsonArray)
            val channels = TeamWorkspaceChannelRef.listFrom(obj.get("channels") as? JsonArray)
            val members = TeamGroupMemberRef.listFrom(obj.get("members") as? JsonArray)
            val groups = TeamWorkspaceGroupRef.listFrom(obj.get("groups") as? JsonArray)
            return TeamWorkspace(
                id = id,
                name = name,
                clientName = obj.secStringAllowEmpty("client_name").orEmpty(),
                description = obj.secStringAllowEmpty("description").orEmpty(),
                color = TeamAdminSecurityRules.normalizeWorkspaceColor(obj.secString("color")),
                folderIds = obj.secLongs("folder_ids").ifEmpty { folders.map { it.folderId } },
                folders = folders,
                channelIds = obj.secLongs("channel_ids").ifEmpty { channels.map { it.channelId } },
                channels = channels,
                memberIds = obj.secLongs("member_ids").ifEmpty { members.map { it.userId } },
                members = members,
                groupIds = obj.secLongs("group_ids").ifEmpty { groups.map { it.groupId } },
                groups = groups,
                createdAt = obj.secLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamWorkspace? = fromJson(body?.get("workspace") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamWorkspace> =
            (body?.get("workspaces") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamWorkspaceDraft(
    val workspaceId: Long? = null,
    val name: String = "",
    val clientName: String = "",
    val description: String = "",
    val color: String = TeamAdminSecurityRules.DEFAULT_WORKSPACE_COLOR,
    val folderIds: Set<Long> = emptySet(),
    val channelIds: Set<Long> = emptySet(),
    val memberIds: Set<Long> = emptySet(),
    val groupIds: Set<Long> = emptySet(),
)

data class TeamWorkspacesPayload(
    @SerializedName("workspaces") val workspaces: List<TeamWorkspace> = emptyList(),
    @SerializedName("can_edit") val canEdit: Boolean = true,
) {
    companion object {
        fun from(body: JsonObject?): TeamWorkspacesPayload? {
            if (body == null) return null
            if (!body.has("workspaces") && !body.has("can_edit")) return null
            return TeamWorkspacesPayload(
                workspaces = TeamWorkspace.listFrom(body),
                canEdit = body.secBool("can_edit", true),
            )
        }
    }
}

// ===== 3. Usage Dashboard (all team plans) =====

data class TeamUsageDashboardSummary(
    @SerializedName("total_teammates") val totalTeammates: Int = 0,
    @SerializedName("active_teammates") val activeTeammates: Int = 0,
    @SerializedName("active_pct") val activePct: Double = 0.0,
    @SerializedName("total_sites") val totalSites: Int = 0,
    @SerializedName("most_read_count") val mostReadCount: Int = 0,
    @SerializedName("unread_sites_count") val unreadSitesCount: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamUsageDashboardSummary {
            if (obj == null) return TeamUsageDashboardSummary()
            val total = (obj.secInt("total_teammates") ?: 0).coerceAtLeast(0)
            val active = (obj.secInt("active_teammates") ?: 0).coerceAtLeast(0)
            val fallbackPct = if (total > 0) (100.0 * active / total).coerceIn(0.0, 100.0) else 0.0
            return TeamUsageDashboardSummary(
                totalTeammates = total,
                activeTeammates = active,
                activePct = (obj.secDouble("active_pct") ?: fallbackPct).coerceIn(0.0, 100.0),
                totalSites = (obj.secInt("total_sites") ?: 0).coerceAtLeast(0),
                mostReadCount = (obj.secInt("most_read_count") ?: 0).coerceAtLeast(0),
                unreadSitesCount = (obj.secInt("unread_sites_count") ?: 0).coerceAtLeast(0),
            )
        }
    }
}

data class TeamUsageDashboardTeammate(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("active") val active: Boolean = false,
    @SerializedName("actions") val actions: Int = 0,
    @SerializedName("last_active_at") val lastActiveAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamUsageDashboardTeammate? {
            if (obj == null) return null
            val uid = obj.secLong("user_id") ?: return null
            return TeamUsageDashboardTeammate(
                userId = uid,
                username = obj.secString("username") ?: "user-$uid",
                active = obj.secBool("active", false),
                actions = (obj.secInt("actions") ?: 0).coerceAtLeast(0),
                lastActiveAt = obj.secLong("last_active_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamUsageDashboardTeammate> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamUsageDashboardSite(
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("title") val title: String = "",
    @SerializedName("feed_address") val feedAddress: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("stories_received") val storiesReceived: Int = 0,
    @SerializedName("reads") val reads: Int = 0,
    @SerializedName("last_story_at") val lastStoryAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamUsageDashboardSite? {
            if (obj == null) return null
            val fid = obj.secLong("feed_id") ?: return null
            return TeamUsageDashboardSite(
                feedId = fid,
                title = obj.secString("title") ?: obj.secString("feed_address") ?: "Feed #$fid",
                feedAddress = obj.secStringAllowEmpty("feed_address").orEmpty(),
                folderId = obj.secLong("folder_id"),
                folderTitle = obj.secStringAllowEmpty("folder_title").orEmpty(),
                storiesReceived = (obj.secInt("stories_received") ?: 0).coerceAtLeast(0),
                reads = (obj.secInt("reads") ?: 0).coerceAtLeast(0),
                lastStoryAt = obj.secLong("last_story_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamUsageDashboardSite> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamUsageDashboard(
    @SerializedName("days") val days: Int = 30,
    @SerializedName("summary") val summary: TeamUsageDashboardSummary = TeamUsageDashboardSummary(),
    @SerializedName("teammates") val teammates: List<TeamUsageDashboardTeammate> = emptyList(),
    @SerializedName("most_read_sites") val mostReadSites: List<TeamUsageDashboardSite> = emptyList(),
    @SerializedName("unread_sites") val unreadSites: List<TeamUsageDashboardSite> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamUsageDashboard? {
            if (obj == null) return null
            if (!obj.has("summary") && !obj.has("teammates") && !obj.has("most_read_sites") && !obj.has("unread_sites")) {
                return null
            }
            return TeamUsageDashboard(
                days = (obj.secInt("days") ?: 30).coerceIn(1, 90),
                summary = TeamUsageDashboardSummary.fromJson(obj.get("summary") as? JsonObject),
                teammates = TeamUsageDashboardTeammate.listFrom(obj.get("teammates") as? JsonArray),
                mostReadSites = TeamUsageDashboardSite.listFrom(obj.get("most_read_sites") as? JsonArray),
                unreadSites = TeamUsageDashboardSite.listFrom(obj.get("unread_sites") as? JsonArray),
            )
        }

        fun fromBody(body: JsonObject?): TeamUsageDashboard? = fromJson(body?.get("dashboard") as? JsonObject)
    }
}

// ===== 4. Auth & Security (Google/Microsoft OIDC + Built-in TOTP 2FA) =====

data class TeamSocialOidcProviderOption(
    @SerializedName("provider") val provider: String = "",
    @SerializedName("display_name") val displayName: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSocialOidcProviderOption? {
            if (obj == null) return null
            val prov = obj.secString("provider")?.lowercase(Locale.US) ?: return null
            return TeamSocialOidcProviderOption(
                provider = prov,
                displayName = obj.secString("display_name") ?: TeamAdminSecurityRules.oidcProviderFallbackName(prov),
            )
        }
    }
}

data class TeamSocialOidcConfig(
    @SerializedName("provider") val provider: String = "",
    @SerializedName("provider_name") val providerName: String = "",
    @SerializedName("domain") val domain: String = "",
    @SerializedName("tenant_id") val tenantId: String = "",
    @SerializedName("discovery_url") val discoveryUrl: String = "",
    @SerializedName("providers") val providers: List<TeamSocialOidcProviderOption> = TeamAdminSecurityRules.DEFAULT_OIDC_PROVIDERS,
) {
    val isEnabled: Boolean get() = provider.isNotBlank()

    companion object {
        fun fromJson(obj: JsonObject?): TeamSocialOidcConfig {
            if (obj == null) return TeamSocialOidcConfig()
            val prov = obj.secStringAllowEmpty("provider")?.trim()?.lowercase(Locale.US).orEmpty()
            val providers =
                (obj.get("providers") as? JsonArray)
                    ?.mapNotNull { TeamSocialOidcProviderOption.fromJson(it as? JsonObject) }
                    ?.takeIf { it.isNotEmpty() }
                    ?: TeamAdminSecurityRules.DEFAULT_OIDC_PROVIDERS
            return TeamSocialOidcConfig(
                provider = prov,
                providerName =
                    obj.secString("provider_name")
                        ?: if (prov.isNotBlank()) TeamAdminSecurityRules.oidcProviderFallbackName(prov) else "",
                domain = obj.secStringAllowEmpty("domain").orEmpty(),
                tenantId = obj.secStringAllowEmpty("tenant_id").orEmpty(),
                discoveryUrl = obj.secStringAllowEmpty("discovery_url").orEmpty(),
                providers = providers,
            )
        }
    }
}

data class TeamTwoFactorTeammate(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("two_factor_enabled") val twoFactorEnabled: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTwoFactorTeammate? {
            if (obj == null) return null
            val uid = obj.secLong("user_id") ?: return null
            return TeamTwoFactorTeammate(
                userId = uid,
                username = obj.secString("username") ?: "user-$uid",
                twoFactorEnabled = obj.secBool("two_factor_enabled", false),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamTwoFactorTeammate> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamAuthSecurityPayload(
    @SerializedName("can_edit") val canEdit: Boolean = true,
    @SerializedName("two_factor_available") val twoFactorAvailable: Boolean = true,
    @SerializedName("require_two_factor") val requireTwoFactor: Boolean = false,
    @SerializedName("viewer_two_factor_enabled") val viewerTwoFactorEnabled: Boolean = false,
    @SerializedName("viewer_recovery_codes_remaining") val viewerRecoveryCodesRemaining: Int = 0,
    @SerializedName("enrolled_count") val enrolledCount: Int = 0,
    @SerializedName("member_count") val memberCount: Int = 0,
    @SerializedName("teammates") val teammates: List<TeamTwoFactorTeammate> = emptyList(),
    @SerializedName("social_oidc") val socialOidc: TeamSocialOidcConfig = TeamSocialOidcConfig(),
) {
    val enrolledPct: Double
        get() =
            if (memberCount > 0) {
                (100.0 * enrolledCount.coerceAtMost(memberCount) / memberCount).coerceIn(0.0, 100.0)
            } else {
                0.0
            }

    companion object {
        fun fromJson(obj: JsonObject?): TeamAuthSecurityPayload? {
            if (obj == null) return null
            if (!obj.has("social_oidc") && !obj.has("require_two_factor") && !obj.has("teammates")) return null
            val teammates = TeamTwoFactorTeammate.listFrom(obj.get("teammates") as? JsonArray)
            return TeamAuthSecurityPayload(
                canEdit = obj.secBool("can_edit", true),
                twoFactorAvailable = obj.secBool("two_factor_available", true),
                requireTwoFactor = obj.secBool("require_two_factor", false),
                viewerTwoFactorEnabled = obj.secBool("viewer_two_factor_enabled", false),
                viewerRecoveryCodesRemaining = (obj.secInt("viewer_recovery_codes_remaining") ?: 0).coerceAtLeast(0),
                enrolledCount = (obj.secInt("enrolled_count") ?: teammates.count { it.twoFactorEnabled }).coerceAtLeast(0),
                memberCount = (obj.secInt("member_count") ?: teammates.size).coerceAtLeast(0),
                teammates = teammates,
                socialOidc = TeamSocialOidcConfig.fromJson(obj.get("social_oidc") as? JsonObject),
            )
        }

        fun fromBody(body: JsonObject?): TeamAuthSecurityPayload? = fromJson(body?.get("auth") as? JsonObject)
    }
}

/** One-time TOTP setup payload returned by POST /team/security/two_factor/start. Never persisted to SavedInstanceState. */
data class TeamTwoFactorStartResult(
    @SerializedName("enabled") val enabled: Boolean = false,
    @SerializedName("secret") val secret: String = "",
    @SerializedName("otpauth_uri") val otpauthUri: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTwoFactorStartResult? {
            if (obj == null) return null
            val secret = obj.secString("secret") ?: return null
            return TeamTwoFactorStartResult(
                enabled = obj.secBool("enabled", false),
                secret = secret,
                otpauthUri = obj.secStringAllowEmpty("otpauth_uri").orEmpty(),
            )
        }

        fun fromBody(body: JsonObject?): TeamTwoFactorStartResult? = fromJson(body?.get("two_factor") as? JsonObject)
    }
}

/** One-time recovery codes returned once on POST /team/security/two_factor/confirm. Never persisted to SavedInstanceState. */
data class TeamTwoFactorConfirmResult(
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("recovery_codes") val recoveryCodes: List<String> = emptyList(),
    @SerializedName("recovery_codes_remaining") val recoveryCodesRemaining: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTwoFactorConfirmResult? {
            if (obj == null) return null
            if (!obj.has("enabled") && !obj.has("recovery_codes")) return null
            val codes = obj.secStrings("recovery_codes")
            return TeamTwoFactorConfirmResult(
                enabled = obj.secBool("enabled", true),
                recoveryCodes = codes,
                recoveryCodesRemaining = (obj.secInt("recovery_codes_remaining") ?: codes.size).coerceAtLeast(0),
            )
        }

        fun fromBody(body: JsonObject?): TeamTwoFactorConfirmResult? = fromJson(body?.get("two_factor") as? JsonObject)
    }
}

// ===== 5. Enterprise Compliance Suite =====

/** Write-only SIEM stream metadata; plaintext Bearer token is never returned, only [tokenHint]. */
data class TeamSiemStream(
    @SerializedName("configured") val configured: Boolean = false,
    @SerializedName("eligible") val eligible: Boolean = false,
    @SerializedName("endpoint_url") val endpointUrl: String = "",
    @SerializedName("token_hint") val tokenHint: String = "",
    @SerializedName("format") val format: String = TeamAdminSecurityRules.SIEM_FORMAT_JSON,
    @SerializedName("enabled") val enabled: Boolean = false,
    @SerializedName("events_sent") val eventsSent: Int = 0,
    @SerializedName("last_sent_at") val lastSentAt: Long? = null,
    @SerializedName("last_status_code") val lastStatusCode: Int? = null,
    @SerializedName("last_error") val lastError: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSiemStream {
            if (obj == null) return TeamSiemStream()
            val fmt =
                obj.secString("format")?.lowercase(Locale.US)?.takeIf { it in TeamAdminSecurityRules.SIEM_FORMATS }
                    ?: TeamAdminSecurityRules.SIEM_FORMAT_JSON
            return TeamSiemStream(
                configured = obj.secBool("configured", false),
                eligible = obj.secBool("eligible", false),
                endpointUrl = obj.secStringAllowEmpty("endpoint_url").orEmpty(),
                tokenHint = obj.secStringAllowEmpty("token_hint").orEmpty(),
                format = fmt,
                enabled = obj.secBool("enabled", false),
                eventsSent = (obj.secInt("events_sent") ?: 0).coerceAtLeast(0),
                lastSentAt = obj.secLong("last_sent_at"),
                lastStatusCode = obj.secInt("last_status_code"),
                lastError = obj.secStringAllowEmpty("last_error").orEmpty(),
            )
        }

        fun fromBody(body: JsonObject?): TeamSiemStream? {
            val obj = (body?.get("siem") as? JsonObject) ?: (body?.get("stream") as? JsonObject) ?: return null
            return fromJson(obj)
        }
    }
}

data class TeamSiemTestResult(
    @SerializedName("ok") val ok: Boolean = false,
    @SerializedName("status_code") val statusCode: Int? = null,
    @SerializedName("error") val error: String = "",
    @SerializedName("stream") val stream: TeamSiemStream? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamSiemTestResult? {
            if (body == null) return null
            if (!body.has("ok") && !body.has("stream")) return null
            return TeamSiemTestResult(
                ok = body.secBool("ok", false),
                statusCode = body.secInt("status_code"),
                error = body.secStringAllowEmpty("error").orEmpty(),
                stream = (body.get("stream") as? JsonObject)?.let { TeamSiemStream.fromJson(it) },
            )
        }
    }
}

data class TeamIpAllowlist(
    @SerializedName("eligible") val eligible: Boolean = false,
    @SerializedName("cidrs") val cidrs: List<String> = emptyList(),
    @SerializedName("enforced") val enforced: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamIpAllowlist {
            if (obj == null) return TeamIpAllowlist()
            return TeamIpAllowlist(
                eligible = obj.secBool("eligible", false),
                cidrs = obj.secStrings("cidrs"),
                enforced = obj.secBool("enforced", false),
            )
        }

        fun fromBody(body: JsonObject?): TeamIpAllowlist? =
            (body?.get("ip_allowlist") as? JsonObject)?.let { fromJson(it) }
    }
}

data class TeamRetentionPolicy(
    @SerializedName("eligible") val eligible: Boolean = false,
    @SerializedName("retention_days") val retentionDays: Int? = null,
    @SerializedName("min_days") val minDays: Int = TeamAdminSecurityRules.MIN_RETENTION_DAYS,
    @SerializedName("max_days") val maxDays: Int = TeamAdminSecurityRules.MAX_RETENTION_DAYS,
) {
    val isForever: Boolean get() = retentionDays == null

    companion object {
        fun fromJson(obj: JsonObject?): TeamRetentionPolicy {
            if (obj == null) return TeamRetentionPolicy()
            return TeamRetentionPolicy(
                eligible = obj.secBool("eligible", false),
                retentionDays = obj.secInt("retention_days")?.takeIf { it > 0 },
                minDays = (obj.secInt("min_days") ?: TeamAdminSecurityRules.MIN_RETENTION_DAYS).coerceAtLeast(1),
                maxDays = (obj.secInt("max_days") ?: TeamAdminSecurityRules.MAX_RETENTION_DAYS).coerceAtLeast(30),
            )
        }

        fun fromBody(body: JsonObject?): TeamRetentionPolicy? =
            (body?.get("retention") as? JsonObject)?.let { fromJson(it) }
    }
}

data class TeamSignInEvent(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("user_id") val userId: Long? = null,
    @SerializedName("username") val username: String = "",
    @SerializedName("method") val method: String = "password",
    @SerializedName("ip_address") val ipAddress: String = "",
    @SerializedName("user_agent") val userAgent: String = "",
    @SerializedName("success") val success: Boolean = true,
    @SerializedName("blocked_reason") val blockedReason: String = "",
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSignInEvent? {
            if (obj == null) return null
            val id = obj.secLong("id") ?: return null
            return TeamSignInEvent(
                id = id,
                userId = obj.secLong("user_id"),
                username = obj.secString("username").orEmpty(),
                method = obj.secString("method")?.lowercase(Locale.US) ?: "password",
                ipAddress = obj.secStringAllowEmpty("ip_address").orEmpty(),
                userAgent = obj.secStringAllowEmpty("user_agent").orEmpty(),
                success = obj.secBool("success", true),
                blockedReason = obj.secStringAllowEmpty("blocked_reason").orEmpty(),
                createdAt = obj.secLong("created_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamSignInEvent> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamSignInEvent> =
            listFrom((body?.get("events") as? JsonArray) ?: (body?.get("sign_in_history") as? JsonArray))
    }
}

data class TeamComplianceOverview(
    @SerializedName("enterprise_eligible") val enterpriseEligible: Boolean = false,
    @SerializedName("siem") val siem: TeamSiemStream = TeamSiemStream(),
    @SerializedName("ip_allowlist") val ipAllowlist: TeamIpAllowlist = TeamIpAllowlist(),
    @SerializedName("retention") val retention: TeamRetentionPolicy = TeamRetentionPolicy(),
    @SerializedName("sign_in_history") val signInHistory: List<TeamSignInEvent> = emptyList(),
) {
    companion object {
        fun from(body: JsonObject?): TeamComplianceOverview? {
            if (body == null) return null
            if (!body.has("enterprise_eligible") && !body.has("siem") && !body.has("ip_allowlist") && !body.has("retention")) {
                return null
            }
            return TeamComplianceOverview(
                enterpriseEligible = body.secBool("enterprise_eligible", false),
                siem = TeamSiemStream.fromJson(body.get("siem") as? JsonObject),
                ipAllowlist = TeamIpAllowlist.fromJson(body.get("ip_allowlist") as? JsonObject),
                retention = TeamRetentionPolicy.fromJson(body.get("retention") as? JsonObject),
                signInHistory = TeamSignInEvent.listFrom(body.get("sign_in_history") as? JsonArray),
            )
        }
    }
}

// ===== 6. Validation, Enterprise Gating, Parsing & Formatting Rules =====

object TeamAdminSecurityRules {
    const val PLAN_TEAM_ENTERPRISE = "team_enterprise"

    const val MAX_GROUP_NAME = 80
    const val MAX_GROUP_DESCRIPTION = 240
    const val MAX_GROUPS_PER_TEAM = 100

    const val MAX_WORKSPACE_NAME = 120
    const val MAX_WORKSPACE_CLIENT = 120
    const val MAX_WORKSPACE_DESCRIPTION = 1000
    const val MAX_WORKSPACES_PER_TEAM = 100
    const val DEFAULT_WORKSPACE_COLOR = "#3B6B46"

    /** Server-format workspace badge hex colors sent to POST /team/workspaces/save. */
    val WORKSPACE_COLOR_SWATCHES =
        listOf(
            "#3B6B46",
            "#2B6CB0",
            "#805AD5",
            "#C05621",
            "#B83280",
            "#2C7A7B",
            "#975A16",
            "#4A5568",
        )

    val USAGE_DAY_OPTIONS = listOf(7, 30, 90)

    const val OIDC_PROVIDER_NONE = ""
    const val OIDC_PROVIDER_GOOGLE = "google"
    const val OIDC_PROVIDER_MICROSOFT = "microsoft"
    val OIDC_PROVIDERS = setOf(OIDC_PROVIDER_NONE, OIDC_PROVIDER_GOOGLE, OIDC_PROVIDER_MICROSOFT)

    val DEFAULT_OIDC_PROVIDERS =
        listOf(
            TeamSocialOidcProviderOption(OIDC_PROVIDER_GOOGLE, "Google Workspace"),
            TeamSocialOidcProviderOption(OIDC_PROVIDER_MICROSOFT, "Microsoft Entra ID"),
        )

    const val TOTP_DIGITS = 6

    const val SIEM_FORMAT_JSON = "json"
    const val SIEM_FORMAT_CEF = "cef"
    val SIEM_FORMATS = listOf(SIEM_FORMAT_JSON, SIEM_FORMAT_CEF)
    const val MAX_SIEM_URL_LENGTH = 764

    const val MAX_IP_ALLOWLIST_ENTRIES = 100
    const val MIN_RETENTION_DAYS = 30
    const val MAX_RETENTION_DAYS = 3650
    val RETENTION_PRESETS: List<Int?> = listOf(null, 30, 90, 180, 365, 730, 1825, 3650)
    val AUDIT_CSV_DAY_OPTIONS = listOf(30, 90, 365)

    private val WHITESPACE_RE = Regex("\\s+")
    private val HEX_COLOR_RE = Regex("^#[0-9A-Fa-f]{6}$")
    private val DOMAIN_RE = Regex("^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
    private val TENANT_RE = Regex("^[A-Za-z0-9._-]{2,120}$")
    private val CODE_STRIP_RE = Regex("[\\s-]+")
    private val TOTP_RE = Regex("^\\d{6}$")
    private val RECOVERY_CODE_RE = Regex("^[A-Za-z0-9]{8}$")
    private val CIDR_SPLIT_RE = Regex("[,;\\n\\r]+")
    private val SLUG_RE = Regex("[^a-zA-Z0-9_-]+")
    private val IPV4_OCTET_RE = Regex("^\\d{1,3}$")
    private val IPV6_GROUP_RE = Regex("^[0-9A-Fa-f]{1,4}$")

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        GROUP_NAME_REQUIRED(R.string.team_admin_error_group_name),
        GROUP_NAME_TOO_LONG(R.string.team_admin_error_group_name_long),
        IDP_SYNC_JSON_INVALID(R.string.team_admin_error_idp_sync_json),
        WORKSPACE_NAME_REQUIRED(R.string.team_admin_error_workspace_name),
        WORKSPACE_NAME_TOO_LONG(R.string.team_admin_error_workspace_name_long),
        WORKSPACE_COLOR_INVALID(R.string.team_admin_error_workspace_color),
        OIDC_PROVIDER_INVALID(R.string.team_admin_error_oidc_provider),
        OIDC_DOMAIN_INVALID(R.string.team_admin_error_oidc_domain),
        OIDC_TENANT_INVALID(R.string.team_admin_error_oidc_tenant),
        TOTP_CODE_INVALID(R.string.team_admin_error_totp_code),
        DISABLE_2FA_CODE_INVALID(R.string.team_admin_error_disable_2fa_code),
        SIEM_URL_INVALID(R.string.team_admin_error_siem_url),
        SIEM_URL_UNSAFE(R.string.team_admin_error_siem_url_unsafe),
        SIEM_FORMAT_INVALID(R.string.team_admin_error_siem_format),
        IP_ALLOWLIST_INVALID(R.string.team_admin_error_ip_allowlist),
        IP_ALLOWLIST_TOO_MANY(R.string.team_admin_error_ip_allowlist_limit),
        RETENTION_DAYS_INVALID(R.string.team_admin_error_retention_days),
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

    data class IpAllowlistParseResult(
        val cidrs: List<String> = emptyList(),
        val error: ValidationError? = null,
    ) {
        val ok: Boolean get() = error == null
    }

    /** Matches apps/team/compliance.py is_enterprise_active. */
    fun isEnterpriseEligible(team: TeamPayload?): Boolean =
        team != null && team.plan == PLAN_TEAM_ENTERPRISE && team.isActive

    fun collapseWhitespace(raw: String?): String = raw?.trim()?.replace(WHITESPACE_RE, " ").orEmpty()

    fun normalizeWorkspaceColor(raw: String?): String {
        val trimmed = raw?.trim().orEmpty()
        return if (HEX_COLOR_RE.matches(trimmed)) trimmed.uppercase(Locale.US) else DEFAULT_WORKSPACE_COLOR
    }

    /**
     * Pure JVM-safe `#RRGGBB` parser into Android ARGB int (no `android.graphics.Color` dependency,
     * keeping TeamAdminSecurityViews.kt free of raw hex literals and testable on the JVM).
     */
    fun parseWorkspaceColor(
        rawHex: String?,
        fallback: Int,
    ): Int {
        val trimmed = rawHex?.trim().orEmpty()
        if (!HEX_COLOR_RE.matches(trimmed)) return fallback
        val rgb = trimmed.substring(1).toIntOrNull(16) ?: return fallback
        return (0xFF shl 24) or rgb
    }

    // ---- Validators ----

    /** Matches apps/team/groups_workspaces.py save_group. */
    fun validateGroup(draft: TeamGroupDraft): ValidationResult {
        val cleanName = collapseWhitespace(draft.name)
        if (cleanName.isEmpty()) return ValidationResult.fail(ValidationError.GROUP_NAME_REQUIRED)
        if (cleanName.length > MAX_GROUP_NAME) return ValidationResult.fail(ValidationError.GROUP_NAME_TOO_LONG)
        return ValidationResult.VALID
    }

    /** Matches apps/team/views.py team_groups_idp_sync_view + groups_workspaces.sync_idp_groups. */
    fun validateIdpSyncJson(rawJson: String?): ValidationResult {
        val text = rawJson?.trim().orEmpty()
        if (text.isEmpty()) return ValidationResult.fail(ValidationError.IDP_SYNC_JSON_INVALID)
        val parsed =
            try {
                JsonParser.parseString(text)
            } catch (_: JsonParseException) {
                return ValidationResult.fail(ValidationError.IDP_SYNC_JSON_INVALID)
            } catch (_: IllegalStateException) {
                return ValidationResult.fail(ValidationError.IDP_SYNC_JSON_INVALID)
            }
        if (!parsed.isJsonArray) return ValidationResult.fail(ValidationError.IDP_SYNC_JSON_INVALID)
        return ValidationResult.VALID
    }

    /** Matches apps/team/groups_workspaces.py save_workspace. */
    fun validateWorkspace(draft: TeamWorkspaceDraft): ValidationResult {
        val cleanName = collapseWhitespace(draft.name)
        if (cleanName.isEmpty()) return ValidationResult.fail(ValidationError.WORKSPACE_NAME_REQUIRED)
        if (cleanName.length > MAX_WORKSPACE_NAME) return ValidationResult.fail(ValidationError.WORKSPACE_NAME_TOO_LONG)
        val rawColor = draft.color.trim()
        if (rawColor.isNotEmpty() && !HEX_COLOR_RE.matches(rawColor)) {
            return ValidationResult.fail(ValidationError.WORKSPACE_COLOR_INVALID)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/auth_security.py save_social_oidc. */
    fun validateSocialOidc(
        provider: String?,
        domain: String?,
        tenantId: String?,
    ): ValidationResult {
        val prov = provider?.trim()?.lowercase(Locale.US).orEmpty()
        if (prov !in OIDC_PROVIDERS) return ValidationResult.fail(ValidationError.OIDC_PROVIDER_INVALID)
        if (prov.isEmpty()) return ValidationResult.VALID
        val cleanDomain = domain?.trim()?.lowercase(Locale.US).orEmpty()
        if (cleanDomain.isNotEmpty() && !DOMAIN_RE.matches(cleanDomain)) {
            return ValidationResult.fail(ValidationError.OIDC_DOMAIN_INVALID)
        }
        if (prov == OIDC_PROVIDER_MICROSOFT) {
            val cleanTenant = tenantId?.trim().orEmpty()
            if (cleanTenant.isNotEmpty() && !TENANT_RE.matches(cleanTenant)) {
                return ValidationResult.fail(ValidationError.OIDC_TENANT_INVALID)
            }
        }
        return ValidationResult.VALID
    }

    /** Strips spaces and hyphens from a TOTP code before validation or submission. */
    fun cleanTotpCode(code: String?): String = code?.replace(CODE_STRIP_RE, "").orEmpty()

    /** Matches apps/team/auth_security.py verify_totp_code (exactly 6 digits). */
    fun validateTotpCode(code: String?): ValidationResult {
        val clean = cleanTotpCode(code)
        return if (TOTP_RE.matches(clean)) {
            ValidationResult.VALID
        } else {
            ValidationResult.fail(ValidationError.TOTP_CODE_INVALID)
        }
    }

    /** Matches apps/team/auth_security.py disable_two_factor (6-digit TOTP or 8-char recovery code). */
    fun validateTwoFactorDisableCode(code: String?): ValidationResult {
        val clean = cleanTotpCode(code)
        return if (TOTP_RE.matches(clean) || RECOVERY_CODE_RE.matches(clean)) {
            ValidationResult.VALID
        } else {
            ValidationResult.fail(ValidationError.DISABLE_2FA_CODE_INVALID)
        }
    }

    /** Matches apps/team/compliance.py save_siem_stream. */
    fun validateSiemStream(
        endpointUrl: String?,
        format: String?,
    ): ValidationResult {
        val url = endpointUrl?.trim().orEmpty()
        if (!url.startsWith("https://") || url.length > MAX_SIEM_URL_LENGTH) {
            return ValidationResult.fail(ValidationError.SIEM_URL_INVALID)
        }
        val host =
            try {
                URI(url).host?.lowercase(Locale.US)
            } catch (_: URISyntaxException) {
                null
            }
        if (host.isNullOrBlank()) {
            return ValidationResult.fail(ValidationError.SIEM_URL_INVALID)
        }
        if (isPrivateOrLocalHost(host)) {
            return ValidationResult.fail(ValidationError.SIEM_URL_UNSAFE)
        }
        val fmt = format?.trim()?.lowercase(Locale.US).orEmpty()
        if (fmt !in SIEM_FORMATS) {
            return ValidationResult.fail(ValidationError.SIEM_FORMAT_INVALID)
        }
        return ValidationResult.VALID
    }

    private fun isPrivateOrLocalHost(rawHost: String): Boolean {
        val host = rawHost.removePrefix("[").removeSuffix("]").lowercase(Locale.US)
        if (host == "localhost" || host.endsWith(".localhost") || host.endsWith(".local") || host.endsWith(".internal")) {
            return true
        }
        if (host == "::1" || host == "::" || host.startsWith("fe80:") || host.startsWith("fc") || host.startsWith("fd")) {
            return true
        }
        val v4 = parseIpv4(host) ?: return false
        val a = v4[0]
        val b = v4[1]
        return a == 127 || a == 10 || a == 0 || (a == 192 && b == 168) || (a == 172 && b in 16..31) || (a == 169 && b == 254)
    }

    /**
     * Pure deterministic IPv4/IPv6 CIDR parser (zero DNS lookups) matching
     * apps/team/compliance.py parse_ip_allowlist. Empty input clears the allowlist.
     */
    fun parseIpAllowlist(raw: String?): IpAllowlistParseResult {
        val text = raw?.trim().orEmpty()
        if (text.isEmpty()) return IpAllowlistParseResult(emptyList(), null)
        val parts = text.split(CIDR_SPLIT_RE).map { it.trim() }.filter { it.isNotEmpty() }
        val out = mutableListOf<String>()
        val seen = linkedSetOf<String>()
        for (item in parts) {
            val normalized = normalizeCidrEntry(item) ?: return IpAllowlistParseResult(emptyList(), ValidationError.IP_ALLOWLIST_INVALID)
            if (seen.add(normalized)) {
                out += normalized
                if (out.size > MAX_IP_ALLOWLIST_ENTRIES) {
                    return IpAllowlistParseResult(emptyList(), ValidationError.IP_ALLOWLIST_TOO_MANY)
                }
            }
        }
        return IpAllowlistParseResult(out, null)
    }

    fun validateIpAllowlist(raw: String?): ValidationResult {
        val parsed = parseIpAllowlist(raw)
        return if (parsed.ok) ValidationResult.VALID else ValidationResult.fail(parsed.error!!)
    }

    private fun normalizeCidrEntry(entry: String): String? {
        val slash = entry.indexOf('/')
        val addrPart: String
        val prefixPart: String?
        if (slash >= 0) {
            if (entry.indexOf('/', slash + 1) >= 0) return null
            addrPart = entry.substring(0, slash)
            prefixPart = entry.substring(slash + 1)
        } else {
            addrPart = entry
            prefixPart = null
        }
        val v4 = parseIpv4(addrPart)
        if (v4 != null) {
            val prefix =
                if (prefixPart == null) {
                    32
                } else {
                    prefixPart.toIntOrNull()?.takeIf { it in 0..32 } ?: return null
                }
            return "${v4.joinToString(".")}/$prefix"
        }
        if (isValidIpv6(addrPart)) {
            val prefix =
                if (prefixPart == null) {
                    128
                } else {
                    prefixPart.toIntOrNull()?.takeIf { it in 0..128 } ?: return null
                }
            return "${addrPart.lowercase(Locale.US)}/$prefix"
        }
        return null
    }

    private fun parseIpv4(addr: String): List<Int>? {
        val octets = addr.split('.')
        if (octets.size != 4) return null
        val nums = mutableListOf<Int>()
        for (part in octets) {
            if (!IPV4_OCTET_RE.matches(part)) return null
            val n = part.toIntOrNull() ?: return null
            if (n !in 0..255) return null
            nums += n
        }
        return nums
    }

    private fun isValidIpv6(addr: String): Boolean {
        if (!addr.contains(':') || addr.contains(":::")) return false
        val halves = addr.split("::")
        if (halves.size > 2) return false
        val left = if (halves[0].isEmpty()) emptyList() else halves[0].split(':')
        val right = if (halves.size == 1 || halves[1].isEmpty()) emptyList() else halves[1].split(':')
        val allGroups = left + right
        if (allGroups.any { !IPV6_GROUP_RE.matches(it) }) return false
        return if (halves.size == 2) {
            allGroups.size < 8
        } else {
            allGroups.size == 8
        }
    }

    /** Matches apps/team/compliance.py save_retention_policy (null = forever, else 30..3650). */
    fun validateRetentionDays(days: Int?): ValidationResult {
        if (days == null) return ValidationResult.VALID
        return if (days in MIN_RETENTION_DAYS..MAX_RETENTION_DAYS) {
            ValidationResult.VALID
        } else {
            ValidationResult.fail(ValidationError.RETENTION_DAYS_INVALID)
        }
    }

    // ---- Export Paths, Filenames & Formatters ----

    fun auditCsvPath(
        teamId: Long,
        days: Int = 90,
    ): String = "/team/compliance/audit_csv?team_id=$teamId&days=${days.coerceIn(1, MAX_RETENTION_DAYS)}"

    fun fullExportPath(teamId: Long): String = "/team/compliance/full_export?team_id=$teamId"

    fun slugTeamName(teamName: String?): String =
        teamName
            ?.let { SLUG_RE.replace(it, "-") }
            ?.trim('-')
            ?.lowercase(Locale.US)
            ?.takeIf { it.isNotEmpty() }
            ?: "team"

    fun auditCsvFilename(
        teamName: String?,
        dateIso: String,
    ): String = "${slugTeamName(teamName)}-audit-log-$dateIso.csv"

    fun fullExportFilename(
        teamName: String?,
        dateIso: String,
    ): String = "${slugTeamName(teamName)}-full-export-$dateIso.zip"

    fun formatPercent(pct: Double): String {
        val safe = if (pct.isNaN() || pct.isInfinite()) 0.0 else pct.coerceIn(0.0, 100.0)
        val roundedInt = safe.roundToInt()
        return if (abs(safe - roundedInt) < 0.05) {
            "$roundedInt%"
        } else {
            String.format(Locale.US, "%.1f%%", safe)
        }
    }

    fun oidcProviderFallbackName(provider: String?): String =
        when (provider?.trim()?.lowercase(Locale.US)) {
            OIDC_PROVIDER_GOOGLE -> "Google Workspace"
            OIDC_PROVIDER_MICROSOFT -> "Microsoft Entra ID"
            else -> provider?.trim().orEmpty()
        }

    @StringRes
    fun signInMethodLabelRes(method: String?): Int =
        when (method?.trim()?.lowercase(Locale.US)) {
            "google" -> R.string.team_admin_signin_method_google
            "microsoft" -> R.string.team_admin_signin_method_microsoft
            "sso", "oidc", "saml" -> R.string.team_admin_signin_method_sso
            "totp" -> R.string.team_admin_signin_method_totp
            "recovery_code" -> R.string.team_admin_signin_method_recovery
            else -> R.string.team_admin_signin_method_password
        }

    @StringRes
    fun siemFormatLabelRes(format: String?): Int =
        if (format?.trim()?.lowercase(Locale.US) == SIEM_FORMAT_CEF) {
            R.string.team_admin_siem_format_cef
        } else {
            R.string.team_admin_siem_format_json
        }
}

// ===== 7. Request Builders =====

object TeamAdminSecurityRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    // ---- 1. Preselected Folders & Groups on Invite ----

    fun inviteWithPreselections(
        team: TeamPayload,
        emails: String,
        folderIds: List<Long> = emptyList(),
        groupIds: List<Long> = emptyList(),
    ): Request = TeamDialogRequests.invite(team, emails, TeamDialogRules.ROLE_MEMBER, folderIds, groupIds)

    // ---- 2. Team Groups ----

    fun listGroups(teamId: Long) = Request("/team/groups", base(teamId), post = false)

    fun saveGroup(
        teamId: Long,
        draft: TeamGroupDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.groupId?.let { params += "group_id" to it.toString() }
        params += "name" to TeamAdminSecurityRules.collapseWhitespace(draft.name).take(TeamAdminSecurityRules.MAX_GROUP_NAME)
        params += "description" to draft.description.trim().take(TeamAdminSecurityRules.MAX_GROUP_DESCRIPTION)
        params += "members_present" to "1"
        params += "folders_present" to "1"
        draft.memberIds.filter { it > 0L }.sorted().forEach { uid -> params += "member_ids[]" to uid.toString() }
        draft.folderIds.filter { it > 0L }.sorted().forEach { fid -> params += "folder_ids[]" to fid.toString() }
        return Request("/team/groups/save", params, post = true, retry = draft.groupId != null)
    }

    fun deleteGroup(
        teamId: Long,
        groupId: Long,
    ) = Request("/team/groups/delete", base(teamId) + ("group_id" to groupId.toString()), post = true)

    fun syncIdpGroups(
        teamId: Long,
        groupsJson: String,
    ) = Request(
        "/team/groups/idp_sync",
        base(teamId) + ("groups_json" to groupsJson.trim()),
        post = true,
        retry = false,
    )

    // ---- 3. Client Workspaces ----

    fun listWorkspaces(teamId: Long) = Request("/team/workspaces", base(teamId), post = false)

    fun saveWorkspace(
        teamId: Long,
        draft: TeamWorkspaceDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.workspaceId?.let { params += "workspace_id" to it.toString() }
        params += "name" to TeamAdminSecurityRules.collapseWhitespace(draft.name).take(TeamAdminSecurityRules.MAX_WORKSPACE_NAME)
        params += "client_name" to TeamAdminSecurityRules.collapseWhitespace(draft.clientName).take(TeamAdminSecurityRules.MAX_WORKSPACE_CLIENT)
        params += "description" to draft.description.trim().take(TeamAdminSecurityRules.MAX_WORKSPACE_DESCRIPTION)
        params += "color" to TeamAdminSecurityRules.normalizeWorkspaceColor(draft.color)
        draft.folderIds.filter { it > 0L }.sorted().forEach { fid -> params += "folder_ids[]" to fid.toString() }
        draft.channelIds.filter { it > 0L }.sorted().forEach { cid -> params += "channel_ids[]" to cid.toString() }
        draft.memberIds.filter { it > 0L }.sorted().forEach { uid -> params += "member_ids[]" to uid.toString() }
        draft.groupIds.filter { it > 0L }.sorted().forEach { gid -> params += "group_ids[]" to gid.toString() }
        return Request("/team/workspaces/save", params, post = true, retry = draft.workspaceId != null)
    }

    fun deleteWorkspace(
        teamId: Long,
        workspaceId: Long,
    ) = Request("/team/workspaces/delete", base(teamId) + ("workspace_id" to workspaceId.toString()), post = true)

    // ---- 4. Usage Dashboard ----

    fun getUsageDashboard(
        teamId: Long,
        days: Int = 30,
    ) = Request(
        "/team/usage_dashboard",
        base(teamId) + ("days" to days.coerceIn(1, 90).toString()),
        post = false,
    )

    // ---- 5. Auth & Security ----

    fun getAuthSecurity(teamId: Long) = Request("/team/security/auth", base(teamId), post = false)

    fun saveSocialOidc(
        teamId: Long,
        provider: String,
        domain: String = "",
        tenantId: String = "",
    ): Request {
        val prov = provider.trim().lowercase(Locale.US)
        val cleanDomain = if (prov.isNotEmpty()) domain.trim().lowercase(Locale.US) else ""
        val cleanTenant = if (prov == TeamAdminSecurityRules.OIDC_PROVIDER_MICROSOFT) tenantId.trim() else ""
        return Request(
            "/team/security/social_oidc",
            base(teamId) +
                listOf(
                    "provider" to prov,
                    "domain" to cleanDomain,
                    "tenant_id" to cleanTenant,
                ),
            post = true,
        )
    }

    fun setRequireTwoFactor(
        teamId: Long,
        required: Boolean,
    ) = Request(
        "/team/security/two_factor/require",
        base(teamId) + ("required" to if (required) "1" else "0"),
        post = true,
    )

    fun startTwoFactorSetup() = Request("/team/security/two_factor/start", emptyList(), post = true, retry = false)

    fun confirmTwoFactorSetup(code: String) =
        Request(
            "/team/security/two_factor/confirm",
            listOf("code" to TeamAdminSecurityRules.cleanTotpCode(code)),
            post = true,
            retry = false,
        )

    fun disableTwoFactor(code: String) =
        Request(
            "/team/security/two_factor/disable",
            listOf("code" to code.trim()),
            post = true,
            retry = false,
        )

    // ---- 6. Enterprise Compliance Suite ----

    fun getComplianceOverview(teamId: Long) = Request("/team/compliance", base(teamId), post = false)

    fun saveSiemStream(
        teamId: Long,
        endpointUrl: String,
        authToken: String = "",
        format: String = TeamAdminSecurityRules.SIEM_FORMAT_JSON,
        enabled: Boolean = true,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "endpoint_url" to endpointUrl.trim()
        authToken.trim().takeIf { it.isNotEmpty() }?.let { params += "auth_token" to it }
        params += "format" to format.trim().lowercase(Locale.US)
        params += "enabled" to if (enabled) "1" else "0"
        return Request("/team/compliance/siem/save", params, post = true, retry = false)
    }

    fun deleteSiemStream(teamId: Long) = Request("/team/compliance/siem/delete", base(teamId), post = true, retry = false)

    fun testSiemStream(teamId: Long) = Request("/team/compliance/siem/test", base(teamId), post = true, retry = false)

    fun listSignInHistory(
        teamId: Long,
        userId: Long? = null,
        limit: Int = 100,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        userId?.takeIf { it > 0L }?.let { params += "user_id" to it.toString() }
        params += "limit" to limit.coerceIn(1, 200).toString()
        return Request("/team/compliance/sign_ins", params, post = false)
    }

    fun saveIpAllowlist(
        teamId: Long,
        cidrs: List<String>,
    ) = Request(
        "/team/compliance/ip_allowlist",
        base(teamId) + ("cidrs" to cidrs.joinToString("\n")),
        post = true,
    )

    fun saveRetentionPolicy(
        teamId: Long,
        retentionDays: Int?,
    ) = Request(
        "/team/compliance/retention",
        base(teamId) + ("retention_days" to (retentionDays?.toString() ?: "")),
        post = true,
    )
}

// ===== 8. Typed API Service =====

class TeamAdminSecurityService(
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

    suspend fun listGroups(teamId: Long): Outcome<TeamGroupsPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.listGroups(teamId)), TeamGroupsPayload::from)

    suspend fun saveGroup(
        teamId: Long,
        draft: TeamGroupDraft,
    ): Outcome<TeamGroupsPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.saveGroup(teamId, draft)), TeamGroupsPayload::from)

    suspend fun deleteGroup(
        teamId: Long,
        groupId: Long,
    ): Outcome<TeamGroupsPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.deleteGroup(teamId, groupId)), TeamGroupsPayload::from)

    suspend fun syncIdpGroups(
        teamId: Long,
        groupsJson: String,
    ): Outcome<TeamIdpGroupSyncResult> =
        mapAnswer(send(TeamAdminSecurityRequests.syncIdpGroups(teamId, groupsJson)), TeamIdpGroupSyncResult::from)

    suspend fun listWorkspaces(teamId: Long): Outcome<TeamWorkspacesPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.listWorkspaces(teamId)), TeamWorkspacesPayload::from)

    suspend fun saveWorkspace(
        teamId: Long,
        draft: TeamWorkspaceDraft,
    ): Outcome<TeamWorkspacesPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.saveWorkspace(teamId, draft)), TeamWorkspacesPayload::from)

    suspend fun deleteWorkspace(
        teamId: Long,
        workspaceId: Long,
    ): Outcome<TeamWorkspacesPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.deleteWorkspace(teamId, workspaceId)), TeamWorkspacesPayload::from)

    suspend fun getUsageDashboard(
        teamId: Long,
        days: Int = 30,
    ): Outcome<TeamUsageDashboard> =
        mapAnswer(send(TeamAdminSecurityRequests.getUsageDashboard(teamId, days)), TeamUsageDashboard::fromBody)

    suspend fun getAuthSecurity(teamId: Long): Outcome<TeamAuthSecurityPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.getAuthSecurity(teamId)), TeamAuthSecurityPayload::fromBody)

    suspend fun saveSocialOidc(
        teamId: Long,
        provider: String,
        domain: String = "",
        tenantId: String = "",
    ): Outcome<TeamAuthSecurityPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.saveSocialOidc(teamId, provider, domain, tenantId)), TeamAuthSecurityPayload::fromBody)

    suspend fun setRequireTwoFactor(
        teamId: Long,
        required: Boolean,
    ): Outcome<TeamAuthSecurityPayload> =
        mapAnswer(send(TeamAdminSecurityRequests.setRequireTwoFactor(teamId, required)), TeamAuthSecurityPayload::fromBody)

    suspend fun startTwoFactorSetup(): Outcome<TeamTwoFactorStartResult> =
        mapAnswer(send(TeamAdminSecurityRequests.startTwoFactorSetup()), TeamTwoFactorStartResult::fromBody)

    suspend fun confirmTwoFactorSetup(code: String): Outcome<TeamTwoFactorConfirmResult> =
        mapAnswer(send(TeamAdminSecurityRequests.confirmTwoFactorSetup(code)), TeamTwoFactorConfirmResult::fromBody)

    suspend fun disableTwoFactor(code: String): Outcome<Boolean> =
        mapAnswer(send(TeamAdminSecurityRequests.disableTwoFactor(code))) { true }

    suspend fun getComplianceOverview(teamId: Long): Outcome<TeamComplianceOverview> =
        mapAnswer(send(TeamAdminSecurityRequests.getComplianceOverview(teamId)), TeamComplianceOverview::from)

    suspend fun saveSiemStream(
        teamId: Long,
        endpointUrl: String,
        authToken: String = "",
        format: String = TeamAdminSecurityRules.SIEM_FORMAT_JSON,
        enabled: Boolean = true,
    ): Outcome<TeamSiemStream> =
        mapAnswer(send(TeamAdminSecurityRequests.saveSiemStream(teamId, endpointUrl, authToken, format, enabled)), TeamSiemStream::fromBody)

    suspend fun deleteSiemStream(teamId: Long): Outcome<TeamSiemStream> =
        mapAnswer(send(TeamAdminSecurityRequests.deleteSiemStream(teamId)), TeamSiemStream::fromBody)

    suspend fun testSiemStream(teamId: Long): Outcome<TeamSiemTestResult> =
        mapAnswer(send(TeamAdminSecurityRequests.testSiemStream(teamId)), TeamSiemTestResult::fromBody)

    suspend fun listSignInHistory(
        teamId: Long,
        userId: Long? = null,
        limit: Int = 100,
    ): Outcome<List<TeamSignInEvent>> =
        mapAnswer(send(TeamAdminSecurityRequests.listSignInHistory(teamId, userId, limit)), TeamSignInEvent::listFromBody)

    suspend fun saveIpAllowlist(
        teamId: Long,
        cidrs: List<String>,
    ): Outcome<TeamIpAllowlist> =
        mapAnswer(send(TeamAdminSecurityRequests.saveIpAllowlist(teamId, cidrs)), TeamIpAllowlist::fromBody)

    suspend fun saveRetentionPolicy(
        teamId: Long,
        retentionDays: Int?,
    ): Outcome<TeamRetentionPolicy> =
        mapAnswer(send(TeamAdminSecurityRequests.saveRetentionPolicy(teamId, retentionDays)), TeamRetentionPolicy::fromBody)
}

// ===== Private JSON Helpers =====

private fun JsonObject.secString(key: String): String? =
    get(key)
        ?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }
        ?.asString
        ?.takeIf { it.isNotEmpty() }

private fun JsonObject.secStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

private fun JsonObject.secLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

private fun JsonObject.secInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

private fun JsonObject.secDouble(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble

private fun JsonObject.secBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

private fun JsonObject.secStrings(key: String): List<String> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString }
        .orEmpty()

private fun JsonObject.secLongs(key: String): List<Long> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }
        .orEmpty()
