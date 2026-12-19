package com.newsblur.team

import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Environment
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.core.net.toUri
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamAdminSecurityViews.kt: Step 23 (Admin and security, Section 17) Android UI tab inside
 * TeamDialogActivity.kt. Renders five themed cards (Light, Sepia/Sapia, Dark, Black via
 * AiClassifierPalette.Colors, TeamSheetViews, and TeamAlertsViews.themedSwitch — zero raw hex
 * color literals):
 *  1. Team Groups (create/edit/delete groups with teammates & shared folders, plus Enterprise IdP/SCIM sync)
 *  2. Client Workspaces (bundle folders, delivery channels, teammates, and groups per client/project)
 *  3. Usage Dashboard (all team plans: 7d/30d/90d active teammates, most-read sites, sites nobody reads)
 *  4. Sign-in & Two-Factor Authentication (Google Workspace / Microsoft Entra OIDC + Built-in TOTP 2FA)
 *  5. Enterprise Compliance Suite (Audit CSV export, SIEM streaming, Sign-in history, IP allowlist,
 *     Data retention policy, Full Team Export .zip; shows "Premium Team Enterprise" badge when locked)
 */
class TeamAdminSecurityViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val service by lazy { TeamAdminSecurityService { activity.send(it) } }

    private var groupsWorkspacesJob: Job? = null
    private var groupsOnlyJob: Job? = null
    private var usageJob: Job? = null
    private var securityJob: Job? = null
    private var signInsJob: Job? = null
    private var groupsWorkspacesLoading = false
    private var securityLoading = false

    // Loaded server state.
    var groupsPayload: TeamGroupsPayload? = null
        private set
    val groups: List<TeamGroup>?
        get() = groupsPayload?.groups
    var workspacesPayload: TeamWorkspacesPayload? = null
        private set
    var usageDashboard: TeamUsageDashboard? = null
        private set
    var authSecurity: TeamAuthSecurityPayload? = null
        private set
    var complianceOverview: TeamComplianceOverview? = null
        private set
    var signInHistory: List<TeamSignInEvent>? = null
        private set

    // Card 1 & 2 state.
    private var groupsBusy = false
    private var groupsError: String? = null
    private var workspacesBusy = false
    private var workspacesError: String? = null

    // Card 3: Usage Dashboard state.
    private var usageDays: Int = 30
    private var usageLoading = false
    private var usageError: String? = null

    // Card 4: Auth & 2FA state.
    private var oidcProviderDraft = TeamAdminSecurityRules.OIDC_PROVIDER_NONE
    private var oidcDomainDraft = ""
    private var oidcTenantDraft = ""
    private var oidcInitialized = false
    private var oidcSaving = false
    private var oidcError: String? = null

    private var twoFactorPolicyBusy = false
    private var twoFactorBusy = false
    private var twoFactorError: String? = null

    // One-time TOTP enrollment & recovery codes (memory only — never saved to SavedInstanceState).
    private var twoFactorSetup: TeamTwoFactorStartResult? = null
    private var twoFactorCodeDraft = ""
    private var twoFactorRecoveryCodes: List<String>? = null

    // Card 5: Enterprise Compliance state.
    private var auditCsvDays: Int = 90
    private var siemUrlDraft = ""
    private var siemFormatDraft = TeamAdminSecurityRules.SIEM_FORMAT_JSON
    private var siemTokenDraft = ""
    private var siemEnabledDraft = true
    private var siemInitialized = false
    private var siemBusy = false
    private var siemTesting = false
    private var siemError: String? = null

    private var signInFilterUserId: Long? = null
    private var signInsLoading = false
    private var signInsError: String? = null

    private var ipAllowlistDraft = ""
    private var ipInitialized = false
    private var ipSaving = false
    private var ipError: String? = null

    private var retentionDaysDraft: String = ""
    private var retentionInitialized = false
    private var retentionSaving = false
    private var retentionError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String = activity.resources.getQuantityString(id, quantity, *args)

    private fun isTeamActive(): Boolean = activity.team?.isActive == true

    private fun isEnterpriseEligible(): Boolean =
        complianceOverview?.enterpriseEligible ?: TeamAdminSecurityRules.isEnterpriseEligible(activity.team)

    private fun teamFolders(): List<TeamListedFolder> = activity.folderListing()?.folders.orEmpty()

    private fun selectableFolders(): List<TeamListedFolder> = teamFolders().filter { it.id != null }

    private fun teamMembers(): List<TeamPayloadMember> = activity.team?.members.orEmpty()

    private fun teamChannels(): List<TeamChannel> = activity.teamChannels()

    private fun folderLabel(folder: TeamListedFolder): String =
        if (folder.root) {
            activity.team?.name?.takeIf { it.isNotBlank() } ?: string(R.string.team_admin_top_folder)
        } else {
            folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
        }

    fun clearTeamState() {
        groupsWorkspacesJob?.cancel()
        groupsWorkspacesJob = null
        groupsOnlyJob?.cancel()
        groupsOnlyJob = null
        usageJob?.cancel()
        usageJob = null
        securityJob?.cancel()
        securityJob = null
        signInsJob?.cancel()
        signInsJob = null
        groupsWorkspacesLoading = false
        securityLoading = false
        groupsPayload = null
        workspacesPayload = null
        usageDashboard = null
        authSecurity = null
        complianceOverview = null
        signInHistory = null
        groupsBusy = false
        groupsError = null
        workspacesBusy = false
        workspacesError = null
        usageDays = 30
        usageLoading = false
        usageError = null
        oidcProviderDraft = TeamAdminSecurityRules.OIDC_PROVIDER_NONE
        oidcDomainDraft = ""
        oidcTenantDraft = ""
        oidcInitialized = false
        oidcSaving = false
        oidcError = null
        twoFactorPolicyBusy = false
        twoFactorBusy = false
        twoFactorError = null
        twoFactorSetup = null
        twoFactorCodeDraft = ""
        twoFactorRecoveryCodes = null
        auditCsvDays = 90
        siemUrlDraft = ""
        siemFormatDraft = TeamAdminSecurityRules.SIEM_FORMAT_JSON
        siemTokenDraft = ""
        siemEnabledDraft = true
        siemInitialized = false
        siemBusy = false
        siemTesting = false
        siemError = null
        signInFilterUserId = null
        signInsLoading = false
        signInsError = null
        ipAllowlistDraft = ""
        ipInitialized = false
        ipSaving = false
        ipError = null
        retentionDaysDraft = ""
        retentionInitialized = false
        retentionSaving = false
        retentionError = null
    }

    /** Loads groups alone for the Members tab's Invite teammate preselection chips. */
    fun loadGroupsIfNeeded() {
        if (groupsPayload != null || groupsOnlyJob?.isActive == true) return
        val teamId = activity.team?.id ?: return
        groupsOnlyJob =
            activity.lifecycleScope.launch {
                val res = service.listGroups(teamId)
                if (activity.team?.id != teamId) return@launch
                if (res.ok && res.data != null) {
                    groupsPayload = res.data
                    activity.render()
                }
            }
    }

    /** Loads groups and workspaces in parallel when the Groups & Workspaces tab is shown. */
    fun loadGroupsAndWorkspaces() {
        val teamId = activity.team?.id ?: return
        groupsWorkspacesJob?.cancel()
        groupsWorkspacesLoading = true
        groupsWorkspacesJob =
            activity.lifecycleScope.launch {
                val groupsDeferred = async { service.listGroups(teamId) }
                val workspacesDeferred = async { service.listWorkspaces(teamId) }
                val groupsRes = groupsDeferred.await()
                val workspacesRes = workspacesDeferred.await()
                groupsWorkspacesLoading = false
                if (activity.team?.id != teamId) return@launch
                if (groupsRes.ok && groupsRes.data != null) {
                    groupsPayload = groupsRes.data
                    groupsError = null
                }
                if (workspacesRes.ok && workspacesRes.data != null) {
                    workspacesPayload = workspacesRes.data
                    workspacesError = null
                }
                activity.render()
            }
    }

    /** Loads the Usage Dashboard payload when the Usage tab is shown. */
    fun loadUsage() {
        reloadUsageDashboard(renderImmediately = false)
    }

    /** Loads Sign-in & 2FA plus Enterprise Compliance payloads in parallel when the Security tab is shown. */
    fun loadSecurity() {
        val teamId = activity.team?.id ?: return
        securityJob?.cancel()
        securityLoading = true
        securityJob =
            activity.lifecycleScope.launch {
                val authDeferred = async { service.getAuthSecurity(teamId) }
                val complianceDeferred = async { service.getComplianceOverview(teamId) }
                val authRes = authDeferred.await()
                val complianceRes = complianceDeferred.await()
                securityLoading = false
                if (activity.team?.id != teamId) return@launch
                if (authRes.ok && authRes.data != null) {
                    applyAuthPayload(authRes.data, resetDrafts = !oidcInitialized)
                    oidcError = null
                }
                if (complianceRes.ok && complianceRes.data != null) {
                    applyCompliancePayload(complianceRes.data)
                }
                activity.render()
            }
    }

    /** Loads all Step 23 Admin & Security payloads in parallel. */
    fun load() {
        loadGroupsAndWorkspaces()
        loadUsage()
        loadSecurity()
    }

    private fun applyAuthPayload(
        payload: TeamAuthSecurityPayload,
        resetDrafts: Boolean,
    ) {
        authSecurity = payload
        if (resetDrafts) {
            oidcProviderDraft = payload.socialOidc.provider
            oidcDomainDraft = payload.socialOidc.domain
            oidcTenantDraft = payload.socialOidc.tenantId
            oidcInitialized = true
        }
    }

    private fun applyCompliancePayload(overview: TeamComplianceOverview) {
        complianceOverview = overview
        if (signInFilterUserId == null) {
            signInHistory = overview.signInHistory
        }
        if (!siemInitialized) {
            siemUrlDraft = overview.siem.endpointUrl
            siemFormatDraft = overview.siem.format
            siemEnabledDraft = if (overview.siem.configured) overview.siem.enabled else true
            siemInitialized = true
        }
        if (!ipInitialized) {
            ipAllowlistDraft = overview.ipAllowlist.cidrs.joinToString("\n")
            ipInitialized = true
        }
        if (!retentionInitialized) {
            retentionDaysDraft = overview.retention.retentionDays?.toString().orEmpty()
            retentionInitialized = true
        }
    }

    /** Renders Team Groups and Client Workspaces for the Groups & Workspaces tab. */
    fun renderGroupsAndWorkspaces(content: LinearLayout) {
        renderGroupsCard(content)
        renderWorkspacesCard(content)
    }

    /** Renders the Usage Dashboard card for the Usage tab. */
    fun renderUsage(content: LinearLayout) {
        renderUsageDashboardCard(content)
    }

    /** Renders Sign-in & Two-Factor Authentication for the Security tab. */
    fun renderAuthAndTwoFactor(content: LinearLayout) {
        renderAuthAndTwoFactorCard(content)
    }

    /** Renders the Enterprise Compliance Suite for the Security tab. */
    fun renderEnterpriseCompliance(content: LinearLayout) {
        renderEnterpriseComplianceCard(content)
    }

    fun render(content: LinearLayout) {
        renderGroupsAndWorkspaces(content)
        renderUsage(content)
        renderAuthAndTwoFactor(content)
        renderEnterpriseCompliance(content)
    }

    // ===== 1. Team Groups =====

    private fun renderGroupsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_admin_groups_group))
        val payload = groupsPayload
        val editable = isTeamActive() && (payload?.canEdit != false)
        val idpEligible = payload?.idpSyncEligible ?: isEnterpriseEligible()

        val introRow = views.row(group, null, string(R.string.team_admin_groups_hint))
        val buttons = mutableListOf<View>()
        if (editable) {
            buttons +=
                views.button(string(R.string.team_admin_groups_new_button), TeamSheetViews.Kind.MAIN, enabled = !groupsBusy) {
                    showGroupDialog(existing = null)
                }
        }
        buttons +=
            views.button(string(R.string.team_admin_groups_idp_sync_button), enabled = editable && idpEligible && !groupsBusy) {
                showIdpSyncDialog()
            }
        views.buttons(introRow, *buttons.toTypedArray())

        if (!idpEligible) {
            introRow.addView(
                views.line(
                    enterpriseBadge(),
                    views.fill(string(R.string.team_admin_groups_idp_enterprise_note), 12f, colors.textSecondary),
                ).apply { setPadding(0, dp(6), 0, 0) },
            )
        }
        groupsError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            payload == null && groupsWorkspacesLoading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            payload == null || payload.groups.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_admin_groups_empty)))
            else -> {
                payload.groups.forEach { item ->
                    val box = surfaceBox()
                    val titlePieces = mutableListOf<View>(views.fill(item.name, 14f, bold = true))
                    if (item.syncedFromIdp) {
                        titlePieces += badge(string(R.string.team_admin_groups_idp_badge), colors.billingBackground, colors.billingBorder, colors.textPrimary)
                    }
                    box.addView(views.line(*titlePieces.toTypedArray()))
                    if (item.description.isNotBlank()) {
                        box.addView(views.secondary(item.description).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    box.addView(
                        views.secondary(string(R.string.team_admin_groups_counts, item.members.size, item.folders.size)).apply {
                            setPadding(0, dp(4), 0, 0)
                        },
                    )
                    if (item.members.isNotEmpty()) {
                        renderReadOnlyChips(box, item.members.map { it.username })
                    }
                    if (item.folders.isNotEmpty()) {
                        renderReadOnlyChips(box, item.folders.map { it.title })
                    }
                    if (editable) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_admin_edit), item.name, !groupsBusy) {
                                    showGroupDialog(existing = item)
                                },
                                views.action(string(R.string.team_admin_delete), item.name, !groupsBusy) {
                                    confirmDeleteGroup(item)
                                },
                            ),
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showGroupDialog(existing: TeamGroup?) {
        val teamId = activity.team?.id ?: return
        var draft = existing?.toDraft() ?: TeamGroupDraft()
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_admin_groups_field_name))
            body.addView(
                views.input(draft.name, R.string.team_admin_groups_field_name_hint) { draft = draft.copy(name = it) }.apply {
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_admin_groups_field_description))
            body.addView(
                views.input(draft.description, R.string.team_admin_groups_field_description_hint, lines = 2) {
                    draft = draft.copy(description = it)
                }.apply { isEnabled = !saving },
            )
            body.addView(fieldLabel(R.string.team_admin_groups_field_members))
            val members = teamMembers()
            if (members.isNotEmpty()) {
                views.chips(
                    body,
                    members.map { m ->
                        TeamSheetViews.ChipItem(m.username, m.userId in draft.memberIds, !saving) { checked ->
                            val next = draft.memberIds.toMutableSet()
                            if (checked) next += m.userId else next -= m.userId
                            draft = draft.copy(memberIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }
            body.addView(fieldLabel(R.string.team_admin_groups_field_folders))
            val folders = selectableFolders()
            if (folders.isEmpty()) {
                body.addView(views.secondary(string(R.string.team_admin_groups_no_folders)))
            } else {
                views.chips(
                    body,
                    folders.mapNotNull { folder ->
                        val fid = folder.id ?: return@mapNotNull null
                        TeamSheetViews.ChipItem(folderLabel(folder), fid in draft.folderIds, !saving) { checked ->
                            val next = draft.folderIds.toMutableSet()
                            if (checked) next += fid else next -= fid
                            draft = draft.copy(folderIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(
                    if (existing == null) R.string.team_admin_groups_dialog_add_title else R.string.team_admin_groups_dialog_edit_title,
                ).setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamAdminSecurityRules.validateGroup(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                groupsBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.saveGroup(teamId, draft)
                    saving = false
                    groupsBusy = false
                    if (res.ok) {
                        res.data?.let { groupsPayload = it }
                        activity.showPill(string(R.string.team_admin_groups_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteGroup(item: TeamGroup) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_admin_groups_delete_title)
            .setMessage(string(R.string.team_admin_groups_delete_confirm, item.name))
            .setPositiveButton(R.string.team_admin_delete) { _, _ ->
                groupsBusy = true
                groupsError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.deleteGroup(teamId, item.id)
                    groupsBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        res.data?.let { groupsPayload = it }
                        activity.showPill(string(R.string.team_admin_groups_deleted))
                        activity.markActivityStale()
                    } else {
                        groupsError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun showIdpSyncDialog() {
        val teamId = activity.team?.id ?: return
        var jsonDraft = ""
        var syncing = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(views.secondary(string(R.string.team_admin_groups_idp_dialog_hint)))
            body.addView(
                views.input(jsonDraft, R.string.team_admin_groups_idp_json_hint, lines = 5) { jsonDraft = it }.apply {
                    typeface = Typeface.MONOSPACE
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !syncing
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_admin_groups_idp_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_admin_groups_idp_sync_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (syncing) return@setOnClickListener
                val check = TeamAdminSecurityRules.validateIdpSyncJson(jsonDraft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                syncing = true
                groupsBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.syncIdpGroups(teamId, jsonDraft)
                    syncing = false
                    groupsBusy = false
                    if (res.ok && res.data != null) {
                        groupsPayload = res.data.payload
                        activity.showPill(string(R.string.team_admin_groups_idp_synced, res.data.syncedCount, res.data.removedCount))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    // ===== 2. Client Workspaces =====

    private fun renderWorkspacesCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_admin_workspaces_group))
        val payload = workspacesPayload
        val editable = isTeamActive() && (payload?.canEdit != false)

        val introRow = views.row(group, null, string(R.string.team_admin_workspaces_hint))
        if (editable) {
            views.buttons(
                introRow,
                views.button(string(R.string.team_admin_workspaces_new_button), TeamSheetViews.Kind.MAIN, enabled = !workspacesBusy) {
                    showWorkspaceDialog(existing = null)
                },
            )
        }
        workspacesError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            payload == null && groupsWorkspacesLoading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            payload == null || payload.workspaces.isEmpty() ->
                listRow.addView(views.secondary(string(R.string.team_admin_workspaces_empty)))
            else -> {
                payload.workspaces.forEach { ws ->
                    val box = surfaceBox()
                    val swatchColor = TeamAdminSecurityRules.parseWorkspaceColor(ws.color, colors.accent)
                    val dot = colorSwatchDot(swatchColor, sizeDp = 12, selected = false)
                    val headPieces = mutableListOf<View>(dot, views.fill(ws.name, 14f, bold = true))
                    if (ws.clientName.isNotBlank()) {
                        headPieces += badge(ws.clientName, colors.billingBackground, colors.billingBorder, colors.textPrimary)
                    }
                    box.addView(views.line(*headPieces.toTypedArray()))
                    if (ws.description.isNotBlank()) {
                        box.addView(views.secondary(ws.description).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    box.addView(
                        views.secondary(
                            string(
                                R.string.team_admin_workspaces_summary,
                                ws.folders.size,
                                ws.channels.size,
                                ws.members.size,
                                ws.groups.size,
                            ),
                        ).apply { setPadding(0, dp(4), 0, 0) },
                    )
                    val tags =
                        ws.folders.map { it.title } +
                            ws.channels.map { it.name } +
                            ws.groups.map { it.name }
                    if (tags.isNotEmpty()) {
                        renderReadOnlyChips(box, tags)
                    }
                    if (editable) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_admin_edit), ws.name, !workspacesBusy) {
                                    showWorkspaceDialog(existing = ws)
                                },
                                views.action(string(R.string.team_admin_delete), ws.name, !workspacesBusy) {
                                    confirmDeleteWorkspace(ws)
                                },
                            ),
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showWorkspaceDialog(existing: TeamWorkspace?) {
        val teamId = activity.team?.id ?: return
        var draft = existing?.toDraft() ?: TeamWorkspaceDraft()
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_admin_workspaces_field_name))
            body.addView(
                views.input(draft.name, R.string.team_admin_workspaces_field_name_hint) { draft = draft.copy(name = it) }.apply {
                    isEnabled = !saving
                },
            )
            body.addView(fieldLabel(R.string.team_admin_workspaces_field_client))
            body.addView(
                views.input(draft.clientName, R.string.team_admin_workspaces_field_client_hint) {
                    draft = draft.copy(clientName = it)
                }.apply { isEnabled = !saving },
            )
            body.addView(fieldLabel(R.string.team_admin_workspaces_field_description))
            body.addView(
                views.input(draft.description, R.string.team_admin_workspaces_field_description_hint, lines = 2) {
                    draft = draft.copy(description = it)
                }.apply { isEnabled = !saving },
            )
            body.addView(fieldLabel(R.string.team_admin_workspaces_field_color))
            val swatchRow =
                LinearLayout(activity).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(0, dp(4), 0, dp(4))
                }
            TeamAdminSecurityRules.WORKSPACE_COLOR_SWATCHES.forEachIndexed { idx, hex ->
                val selected = draft.color.equals(hex, ignoreCase = true)
                val dot =
                    colorSwatchDot(
                        TeamAdminSecurityRules.parseWorkspaceColor(hex, colors.accent),
                        sizeDp = 28,
                        selected = selected,
                    ).apply {
                        isClickable = !saving
                        isFocusable = !saving
                        contentDescription = hex
                        setOnClickListener {
                            if (!saving) {
                                draft = draft.copy(color = hex)
                                rebuild()
                            }
                        }
                    }
                swatchRow.addView(
                    dot,
                    LinearLayout.LayoutParams(dp(28), dp(28)).apply { if (idx > 0) marginStart = dp(8) },
                )
            }
            body.addView(swatchRow)

            body.addView(fieldLabel(R.string.team_admin_workspaces_field_folders))
            val folders = selectableFolders()
            if (folders.isEmpty()) {
                body.addView(views.secondary(string(R.string.team_admin_groups_no_folders)))
            } else {
                views.chips(
                    body,
                    folders.mapNotNull { folder ->
                        val fid = folder.id ?: return@mapNotNull null
                        TeamSheetViews.ChipItem(folderLabel(folder), fid in draft.folderIds, !saving) { checked ->
                            val next = draft.folderIds.toMutableSet()
                            if (checked) next += fid else next -= fid
                            draft = draft.copy(folderIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }

            body.addView(fieldLabel(R.string.team_admin_workspaces_field_channels))
            val channels = teamChannels()
            if (channels.isEmpty()) {
                body.addView(views.secondary(string(R.string.team_admin_workspaces_no_channels)))
            } else {
                views.chips(
                    body,
                    channels.map { ch ->
                        TeamSheetViews.ChipItem(ch.title, ch.channelId in draft.channelIds, !saving) { checked ->
                            val next = draft.channelIds.toMutableSet()
                            if (checked) next += ch.channelId else next -= ch.channelId
                            draft = draft.copy(channelIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }

            body.addView(fieldLabel(R.string.team_admin_workspaces_field_members))
            val members = teamMembers()
            if (members.isNotEmpty()) {
                views.chips(
                    body,
                    members.map { m ->
                        TeamSheetViews.ChipItem(m.username, m.userId in draft.memberIds, !saving) { checked ->
                            val next = draft.memberIds.toMutableSet()
                            if (checked) next += m.userId else next -= m.userId
                            draft = draft.copy(memberIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }

            body.addView(fieldLabel(R.string.team_admin_workspaces_field_groups))
            val allGroups = groups.orEmpty()
            if (allGroups.isEmpty()) {
                body.addView(views.secondary(string(R.string.team_admin_workspaces_no_groups)))
            } else {
                views.chips(
                    body,
                    allGroups.map { g ->
                        TeamSheetViews.ChipItem(g.name, g.id in draft.groupIds, !saving) { checked ->
                            val next = draft.groupIds.toMutableSet()
                            if (checked) next += g.id else next -= g.id
                            draft = draft.copy(groupIds = next)
                        }
                    },
                    activity.dark,
                    single = false,
                )
            }
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(
                    if (existing == null) R.string.team_admin_workspaces_dialog_add_title else R.string.team_admin_workspaces_dialog_edit_title,
                ).setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamAdminSecurityRules.validateWorkspace(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                workspacesBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.saveWorkspace(teamId, draft)
                    saving = false
                    workspacesBusy = false
                    if (res.ok) {
                        res.data?.let { workspacesPayload = it }
                        activity.showPill(string(R.string.team_admin_workspaces_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteWorkspace(ws: TeamWorkspace) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_admin_workspaces_delete_title)
            .setMessage(string(R.string.team_admin_workspaces_delete_confirm, ws.name))
            .setPositiveButton(R.string.team_admin_delete) { _, _ ->
                workspacesBusy = true
                workspacesError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.deleteWorkspace(teamId, ws.id)
                    workspacesBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        res.data?.let { workspacesPayload = it }
                        activity.showPill(string(R.string.team_admin_workspaces_deleted))
                        activity.markActivityStale()
                    } else {
                        workspacesError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 3. Usage Dashboard (all team plans) =====

    private fun renderUsageDashboardCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_admin_usage_group))
        val controlsRow = views.row(group, null, string(R.string.team_admin_usage_hint))
        views.chips(
            controlsRow,
            TeamAdminSecurityRules.USAGE_DAY_OPTIONS.map { d ->
                TeamSheetViews.ChipItem(string(R.string.team_admin_days_short, d), usageDays == d, !usageLoading) { checked ->
                    if (checked && usageDays != d) {
                        usageDays = d
                        reloadUsageDashboard()
                    }
                }
            },
            activity.dark,
            single = true,
        )
        usageError?.let { controlsRow.addView(views.error(it)) }

        val dash = usageDashboard
        val bodyRow = views.row(group, null)
        when {
            usageLoading -> {
                bodyRow.addView(views.secondary(string(R.string.team_loading)))
                return
            }
            dash == null -> {
                if (usageError == null) bodyRow.addView(views.secondary(string(R.string.team_loading)))
                return
            }
        }

        val summary = dash.summary
        val pctLabel = TeamAdminSecurityRules.formatPercent(summary.activePct)
        bodyRow.addView(
            kpiPair(
                kpiTile(
                    string(R.string.team_admin_usage_kpi_active),
                    string(R.string.team_admin_usage_kpi_active_value, summary.activeTeammates, summary.totalTeammates, pctLabel),
                ),
                kpiTile(string(R.string.team_admin_usage_kpi_sites), summary.totalSites.toString()),
            ),
        )
        bodyRow.addView(
            kpiPair(
                kpiTile(string(R.string.team_admin_usage_kpi_most_read), summary.mostReadCount.toString()),
                kpiTile(
                    string(R.string.team_admin_usage_kpi_unread),
                    summary.unreadSitesCount.toString(),
                    warning = summary.unreadSitesCount > 0,
                ),
            ).apply { setPadding(0, dp(8), 0, 0) },
        )
        renderProgressBar(bodyRow, summary.activePct, useAccent = true)

        // Teammates breakdown.
        if (dash.teammates.isNotEmpty()) {
            val matesRow = views.row(group, string(R.string.team_admin_usage_teammates_heading))
            dash.teammates.forEach { mate ->
                val box = surfaceBox()
                val statusBadge =
                    if (mate.active) {
                        badge(string(R.string.team_admin_usage_active_badge), colors.matchBackground, colors.matchBorder, colors.matchText)
                    } else {
                        badge(string(R.string.team_admin_usage_inactive_badge), colors.neutralBackground, colors.cardBorder, colors.neutralText)
                    }
                box.addView(views.line(views.fill(mate.username, 14f, bold = true), statusBadge))
                val lastStr =
                    mate.lastActiveAt?.let { string(R.string.team_admin_usage_last_active, views.moment(it * 1000L)) }
                        ?: string(R.string.team_admin_usage_never_active)
                val actionsStr = plural(R.plurals.team_admin_usage_actions, mate.actions, mate.actions)
                box.addView(views.secondary("$actionsStr · $lastStr").apply { setPadding(0, dp(2), 0, 0) })
                matesRow.addView(box, surfaceBoxParams())
            }
        }

        // Most-read sites.
        val mostReadRow = views.row(group, string(R.string.team_admin_usage_most_read_heading))
        if (dash.mostReadSites.isEmpty()) {
            mostReadRow.addView(views.secondary(string(R.string.team_admin_usage_most_read_empty)))
        } else {
            dash.mostReadSites.forEach { site ->
                val box = surfaceBox()
                box.addView(views.text(site.title, 14f, bold = true))
                val folder = site.folderTitle.ifBlank { string(R.string.team_admin_top_folder) }
                box.addView(
                    views.secondary(string(R.string.team_admin_usage_site_meta, folder, site.reads, site.storiesReceived)).apply {
                        setPadding(0, dp(2), 0, 0)
                    },
                )
                mostReadRow.addView(box, surfaceBoxParams())
            }
        }

        // Sites nobody reads.
        val unreadRow = views.row(group, string(R.string.team_admin_usage_unread_heading))
        if (dash.unreadSites.isEmpty()) {
            unreadRow.addView(views.secondary(string(R.string.team_admin_usage_unread_empty)))
        } else {
            dash.unreadSites.forEach { site ->
                val box = surfaceBox()
                box.addView(views.text(site.title, 14f, bold = true))
                val folder = site.folderTitle.ifBlank { string(R.string.team_admin_top_folder) }
                box.addView(
                    views.secondary(string(R.string.team_admin_usage_unread_meta, folder, site.storiesReceived)).apply {
                        setPadding(0, dp(2), 0, 0)
                    },
                )
                unreadRow.addView(box, surfaceBoxParams())
            }
        }
    }

    private fun reloadUsageDashboard(renderImmediately: Boolean = true) {
        val teamId = activity.team?.id ?: return
        usageJob?.cancel()
        usageLoading = true
        usageError = null
        if (renderImmediately) activity.render()
        usageJob =
            activity.lifecycleScope.launch {
                val res = service.getUsageDashboard(teamId, usageDays)
                usageLoading = false
                if (activity.team?.id != teamId) return@launch
                if (res.ok && res.data != null) {
                    usageDashboard = res.data
                    usageError = null
                } else {
                    usageError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    // ===== 4. Sign-in & Two-Factor Authentication (all team plans) =====

    private fun renderAuthAndTwoFactorCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_admin_auth_group))
        val auth = authSecurity
        if (auth == null && securityLoading) {
            views.row(group, null).addView(views.secondary(string(R.string.team_loading)))
            return
        }
        val editable = isTeamActive() && (auth?.canEdit != false)

        // Subsection A: Google Workspace / Microsoft Entra OIDC.
        val oidcRow = views.row(group, string(R.string.team_admin_oidc_heading), string(R.string.team_admin_oidc_hint))
        val providerOptions =
            listOf(
                TeamAdminSecurityRules.OIDC_PROVIDER_NONE to string(R.string.team_admin_oidc_off),
                TeamAdminSecurityRules.OIDC_PROVIDER_GOOGLE to string(R.string.team_admin_oidc_google),
                TeamAdminSecurityRules.OIDC_PROVIDER_MICROSOFT to string(R.string.team_admin_oidc_microsoft),
            )
        views.chips(
            oidcRow,
            providerOptions.map { (code, label) ->
                TeamSheetViews.ChipItem(label, oidcProviderDraft == code, editable && !oidcSaving) { checked ->
                    if (checked && oidcProviderDraft != code) {
                        oidcProviderDraft = code
                        oidcError = null
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )
        if (oidcProviderDraft.isNotBlank()) {
            oidcRow.addView(fieldLabel(R.string.team_admin_oidc_domain_label))
            oidcRow.addView(
                views.input(oidcDomainDraft, R.string.team_admin_oidc_domain_hint) { oidcDomainDraft = it }.apply {
                    tag = "admin_oidc_domain"
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = editable && !oidcSaving
                },
            )
            if (oidcProviderDraft == TeamAdminSecurityRules.OIDC_PROVIDER_MICROSOFT) {
                oidcRow.addView(fieldLabel(R.string.team_admin_oidc_tenant_label))
                oidcRow.addView(
                    views.input(oidcTenantDraft, R.string.team_admin_oidc_tenant_hint) { oidcTenantDraft = it }.apply {
                        tag = "admin_oidc_tenant"
                        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                        isEnabled = editable && !oidcSaving
                    },
                )
            }
        }
        val discoveryUrl = auth?.socialOidc?.discoveryUrl.orEmpty()
        if (discoveryUrl.isNotBlank()) {
            oidcRow.addView(fieldLabel(R.string.team_admin_oidc_discovery_label))
            oidcRow.addView(selectableMonoValue(discoveryUrl))
        }
        if (editable) {
            views.buttons(
                oidcRow,
                views.button(
                    if (oidcSaving) string(R.string.team_admin_oidc_saving) else string(R.string.team_admin_oidc_save_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !oidcSaving,
                ) { saveSocialOidc() },
            )
        }
        oidcError?.let { oidcRow.addView(views.error(it)) }

        // Subsection B: Built-in TOTP Two-Factor Authentication.
        val tfRow = views.row(group, string(R.string.team_admin_2fa_heading), string(R.string.team_admin_2fa_hint))
        val available = auth?.twoFactorAvailable != false
        if (!available) {
            views.notice(
                tfRow,
                string(R.string.team_admin_2fa_unavailable_title),
                string(R.string.team_admin_2fa_unavailable_body),
                warning = true,
            )
        }

        // Team-wide require 2FA toggle.
        tfRow.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_admin_2fa_require_switch),
                auth?.requireTwoFactor == true,
                editable && !twoFactorPolicyBusy,
            ) { checked -> toggleRequireTwoFactor(checked) },
        )

        // Enrollment compliance summary & progress bar.
        if (auth != null) {
            val pctStr = TeamAdminSecurityRules.formatPercent(auth.enrolledPct)
            tfRow.addView(
                views.text(
                    string(R.string.team_admin_2fa_enrolled_summary, auth.enrolledCount, auth.memberCount, pctStr),
                    13f,
                    colors.textSecondary,
                    bold = true,
                ).apply { setPadding(0, dp(6), 0, 0) },
            )
            renderProgressBar(tfRow, auth.enrolledPct, useAccent = true)
            auth.teammates.forEach { mate ->
                val box = surfaceBox()
                val statusBadge =
                    if (mate.twoFactorEnabled) {
                        badge(string(R.string.team_admin_2fa_enrolled_badge), colors.matchBackground, colors.matchBorder, colors.matchText)
                    } else {
                        badge(string(R.string.team_admin_2fa_not_enrolled_badge), colors.warningBackground, colors.warningBorder, colors.warningText)
                    }
                box.addView(views.line(views.fill(mate.username, 14f, bold = true), statusBadge))
                tfRow.addView(box, surfaceBoxParams())
            }
        }

        // Viewer's own 2FA enrollment controls.
        val selfBox = surfaceBox()
        selfBox.addView(views.text(string(R.string.team_admin_2fa_your_status_heading), 14f, bold = true))
        val viewerEnabled = auth?.viewerTwoFactorEnabled == true
        val remainingCodes = auth?.viewerRecoveryCodesRemaining ?: 0
        selfBox.addView(
            views.secondary(
                if (viewerEnabled) {
                    string(R.string.team_admin_2fa_enabled_status, remainingCodes)
                } else {
                    string(R.string.team_admin_2fa_disabled_status)
                },
            ).apply { setPadding(0, dp(2), 0, dp(4)) },
        )

        // Show one-time recovery codes immediately after enrollment confirmation.
        val recovery = twoFactorRecoveryCodes
        if (!recovery.isNullOrEmpty()) {
            val notice =
                views.notice(
                    selfBox,
                    string(R.string.team_admin_2fa_recovery_title),
                    string(R.string.team_admin_2fa_recovery_body),
                    warning = true,
                )
            notice.addView(selectableMonoValue(recovery.joinToString("\n")))
            views.buttons(
                notice,
                views.button(string(R.string.team_admin_2fa_copy_codes), TeamSheetViews.Kind.MAIN) {
                    activity.copySensitiveText(string(R.string.team_admin_2fa_recovery_title), recovery.joinToString("\n"))
                    activity.showPill(string(R.string.team_admin_copied))
                    activity.render()
                },
                views.button(string(R.string.team_admin_2fa_done_codes)) {
                    twoFactorRecoveryCodes = null
                    activity.render()
                },
            )
        }

        val pendingSetup = twoFactorSetup
        when {
            viewerEnabled -> {
                views.buttons(
                    selfBox,
                    views.button(string(R.string.team_admin_2fa_disable_button), enabled = !twoFactorBusy) {
                        showDisableTwoFactorDialog()
                    },
                )
            }
            pendingSetup != null -> {
                selfBox.addView(fieldLabel(R.string.team_admin_2fa_secret_label))
                selfBox.addView(selectableMonoValue(pendingSetup.secret))
                val setupButtons = mutableListOf<View>()
                setupButtons +=
                    views.button(string(R.string.team_admin_copy)) {
                        activity.copySensitiveText(string(R.string.team_admin_2fa_secret_label), pendingSetup.secret)
                        activity.showPill(string(R.string.team_admin_copied))
                        activity.render()
                    }
                if (pendingSetup.otpauthUri.isNotBlank()) {
                    setupButtons +=
                        views.button(string(R.string.team_admin_2fa_open_app_button)) {
                            openOtpauthUri(pendingSetup.otpauthUri)
                        }
                }
                views.buttons(selfBox, *setupButtons.toTypedArray())

                selfBox.addView(fieldLabel(R.string.team_admin_2fa_code_label))
                selfBox.addView(
                    views.input(twoFactorCodeDraft, R.string.team_admin_2fa_code_hint, numeric = true) {
                        twoFactorCodeDraft = it
                    }.apply {
                        tag = "admin_2fa_code"
                        isEnabled = !twoFactorBusy
                    },
                )
                views.buttons(
                    selfBox,
                    views.button(string(R.string.team_admin_2fa_confirm_button), TeamSheetViews.Kind.MAIN, enabled = !twoFactorBusy) {
                        confirmTwoFactorEnrollment()
                    },
                    views.button(string(R.string.team_cancel), enabled = !twoFactorBusy) {
                        twoFactorSetup = null
                        twoFactorCodeDraft = ""
                        twoFactorError = null
                        activity.render()
                    },
                )
            }
            else -> {
                views.buttons(
                    selfBox,
                    views.button(
                        string(R.string.team_admin_2fa_setup_button),
                        TeamSheetViews.Kind.MAIN,
                        enabled = available && !twoFactorBusy,
                    ) { startTwoFactorEnrollment() },
                )
            }
        }
        twoFactorError?.let { selfBox.addView(views.error(it)) }
        tfRow.addView(selfBox, surfaceBoxParams())
    }

    private fun saveSocialOidc() {
        val teamId = activity.team?.id ?: return
        val check = TeamAdminSecurityRules.validateSocialOidc(oidcProviderDraft, oidcDomainDraft, oidcTenantDraft)
        if (!check.ok && check.error != null) {
            oidcError = string(check.error.messageRes)
            activity.render()
            return
        }
        oidcSaving = true
        oidcError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.saveSocialOidc(teamId, oidcProviderDraft, oidcDomainDraft, oidcTenantDraft)
            oidcSaving = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                applyAuthPayload(res.data, resetDrafts = true)
                activity.showPill(string(R.string.team_admin_oidc_saved))
                activity.markActivityStale()
            } else {
                oidcError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun toggleRequireTwoFactor(required: Boolean) {
        val teamId = activity.team?.id ?: return
        twoFactorPolicyBusy = true
        twoFactorError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.setRequireTwoFactor(teamId, required)
            twoFactorPolicyBusy = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                applyAuthPayload(res.data, resetDrafts = false)
                activity.showPill(string(R.string.team_admin_2fa_policy_saved))
                activity.markActivityStale()
            } else {
                twoFactorError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun startTwoFactorEnrollment() {
        val teamId = activity.team?.id ?: return
        twoFactorBusy = true
        twoFactorError = null
        twoFactorRecoveryCodes = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.startTwoFactorSetup()
            twoFactorBusy = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                twoFactorSetup = res.data
                twoFactorCodeDraft = ""
            } else {
                twoFactorError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmTwoFactorEnrollment() {
        val teamId = activity.team?.id ?: return
        val check = TeamAdminSecurityRules.validateTotpCode(twoFactorCodeDraft)
        if (!check.ok && check.error != null) {
            twoFactorError = string(check.error.messageRes)
            activity.render()
            return
        }
        twoFactorBusy = true
        twoFactorError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.confirmTwoFactorSetup(twoFactorCodeDraft)
            twoFactorBusy = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                twoFactorSetup = null
                twoFactorCodeDraft = ""
                twoFactorRecoveryCodes = res.data.recoveryCodes
                activity.showPill(string(R.string.team_admin_2fa_enabled_pill))
                val refreshed = service.getAuthSecurity(teamId)
                if (refreshed.ok && refreshed.data != null) {
                    applyAuthPayload(refreshed.data, resetDrafts = false)
                }
            } else {
                twoFactorError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun showDisableTwoFactorDialog() {
        val teamId = activity.team?.id ?: return
        var codeDraft = ""
        var busy = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(views.secondary(string(R.string.team_admin_2fa_disable_dialog_hint)))
            body.addView(
                views.input(codeDraft, R.string.team_admin_2fa_disable_code_hint) { codeDraft = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !busy
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_admin_2fa_disable_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_admin_2fa_disable_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (busy) return@setOnClickListener
                val check = TeamAdminSecurityRules.validateTwoFactorDisableCode(codeDraft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                busy = true
                twoFactorBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.disableTwoFactor(codeDraft)
                    busy = false
                    twoFactorBusy = false
                    if (res.ok) {
                        twoFactorRecoveryCodes = null
                        activity.showPill(string(R.string.team_admin_2fa_disabled_pill))
                        val refreshed = service.getAuthSecurity(teamId)
                        if (refreshed.ok && refreshed.data != null) {
                            applyAuthPayload(refreshed.data, resetDrafts = false)
                        }
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun openOtpauthUri(uri: String) {
        if (!uri.startsWith("otpauth://")) return
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, uri.toUri()))
        } catch (_: ActivityNotFoundException) {
            // No authenticator app handles otpauth:// on this device; user can copy the secret above.
        }
    }

    // ===== 5. Enterprise Compliance Suite =====

    private fun renderEnterpriseComplianceCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_admin_compliance_group))
        val overview = complianceOverview
        val enterprise = isEnterpriseEligible()

        if (!enterprise) {
            val badgeRow = views.row(group, null)
            badgeRow.addView(views.line(enterpriseBadge()))
            val upgradeBox =
                views.notice(
                    badgeRow,
                    string(R.string.team_admin_compliance_enterprise_title),
                    string(R.string.team_admin_compliance_enterprise_body),
                    warning = false,
                )
            if (activity.billingShown()) {
                views.buttons(
                    upgradeBox,
                    views.button(string(R.string.team_admin_compliance_open_billing), TeamSheetViews.Kind.MAIN) {
                        activity.openBillingTab()
                    },
                )
            }
        }

        if (overview == null && securityLoading) {
            views.row(group, null).addView(views.secondary(string(R.string.team_loading)))
            return
        }

        // Sub-section A: Audit Log CSV Export.
        renderAuditCsvSubsection(group, enterprise)

        // Sub-section B: SIEM Audit Log Streaming.
        renderSiemSubsection(group, overview?.siem ?: TeamSiemStream(), enterprise)

        // Sub-section C: Sign-in History.
        renderSignInHistorySubsection(group, enterprise)

        // Sub-section D: IP Allowlist (CIDR).
        renderIpAllowlistSubsection(group, overview?.ipAllowlist ?: TeamIpAllowlist(), enterprise)

        // Sub-section E: Data Retention Policy.
        renderRetentionSubsection(group, overview?.retention ?: TeamRetentionPolicy(), enterprise)

        // Sub-section F: Full Team Export (.zip).
        renderFullExportSubsection(group, enterprise)
    }

    private fun renderAuditCsvSubsection(
        group: LinearLayout,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_audit_csv_heading), string(R.string.team_admin_audit_csv_hint))
        if (!enterprise) row.addView(views.line(enterpriseBadge()))
        views.chips(
            row,
            TeamAdminSecurityRules.AUDIT_CSV_DAY_OPTIONS.map { d ->
                TeamSheetViews.ChipItem(string(R.string.team_admin_days_short, d), auditCsvDays == d, enterprise) { checked ->
                    if (checked && auditCsvDays != d) {
                        auditCsvDays = d
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )
        views.buttons(
            row,
            views.button(string(R.string.team_admin_audit_csv_button), TeamSheetViews.Kind.MAIN, enabled = enterprise) {
                downloadAuditCsv()
            },
        )
    }

    private fun renderSiemSubsection(
        group: LinearLayout,
        siem: TeamSiemStream,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_siem_heading), string(R.string.team_admin_siem_hint))
        val statusPieces = mutableListOf<View>()
        if (!enterprise) statusPieces += enterpriseBadge()
        statusPieces +=
            when {
                !siem.configured -> badge(string(R.string.team_admin_siem_status_unconfigured), colors.neutralBackground, colors.cardBorder, colors.neutralText)
                siem.enabled -> badge(string(R.string.team_admin_siem_status_active), colors.matchBackground, colors.matchBorder, colors.matchText)
                else -> badge(string(R.string.team_admin_siem_status_paused), colors.warningBackground, colors.warningBorder, colors.warningText)
            }
        if (siem.configured) {
            val meta =
                listOfNotNull(
                    string(R.string.team_admin_siem_events_sent, siem.eventsSent),
                    siem.lastStatusCode?.let { string(R.string.team_admin_siem_last_status, it) },
                    siem.lastSentAt?.let { views.moment(it * 1000L) }?.takeIf { it.isNotBlank() },
                ).joinToString(" · ")
            statusPieces += views.fill(meta, 12f, colors.textSecondary)
        }
        row.addView(views.line(*statusPieces.toTypedArray()))
        if (siem.lastError.isNotBlank()) {
            row.addView(views.error(siem.lastError))
        }

        row.addView(fieldLabel(R.string.team_admin_siem_url_label))
        row.addView(
            views.input(siemUrlDraft, R.string.team_admin_siem_url_hint) { siemUrlDraft = it }.apply {
                tag = "admin_siem_url"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = enterprise && !siemBusy
            },
        )

        row.addView(fieldLabel(R.string.team_admin_siem_format_label))
        views.chips(
            row,
            TeamAdminSecurityRules.SIEM_FORMATS.map { fmt ->
                TeamSheetViews.ChipItem(string(TeamAdminSecurityRules.siemFormatLabelRes(fmt)), siemFormatDraft == fmt, enterprise && !siemBusy) { checked ->
                    if (checked && siemFormatDraft != fmt) {
                        siemFormatDraft = fmt
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        row.addView(fieldLabel(R.string.team_admin_siem_token_label))
        val tokenHintText =
            if (siem.tokenHint.isNotBlank()) {
                string(R.string.team_admin_siem_token_keep_hint, siem.tokenHint)
            } else {
                string(R.string.team_admin_siem_token_hint)
            }
        row.addView(
            views.input(siemTokenDraft, R.string.team_admin_siem_token_hint) { siemTokenDraft = it }.apply {
                tag = "admin_siem_token"
                hint = tokenHintText
                importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
                isEnabled = enterprise && !siemBusy
            },
        )

        row.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_admin_siem_enabled_switch),
                siemEnabledDraft,
                enterprise && !siemBusy,
            ) { siemEnabledDraft = it },
        )

        val actionButtons = mutableListOf<View>()
        actionButtons +=
            views.button(string(R.string.team_admin_siem_save_button), TeamSheetViews.Kind.MAIN, enabled = enterprise && !siemBusy) {
                saveSiemStream()
            }
        if (siem.configured) {
            actionButtons +=
                views.button(
                    if (siemTesting) string(R.string.team_admin_siem_testing) else string(R.string.team_admin_siem_test_button),
                    enabled = enterprise && !siemBusy && !siemTesting,
                ) { testSiemStream() }
            actionButtons +=
                views.button(string(R.string.team_admin_remove), enabled = enterprise && !siemBusy && !siemTesting) {
                    confirmDeleteSiemStream()
                }
        }
        views.buttons(row, *actionButtons.toTypedArray())
        siemError?.let { row.addView(views.error(it)) }
    }

    private fun renderSignInHistorySubsection(
        group: LinearLayout,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_signins_heading), string(R.string.team_admin_signins_hint))
        if (!enterprise) row.addView(views.line(enterpriseBadge()))

        val currentFilterLabel =
            signInFilterUserId?.let { uid -> teamMembers().firstOrNull { it.userId == uid }?.username }
                ?: string(R.string.team_admin_signins_all_teammates)
        views.buttons(
            row,
            views.picker(currentFilterLabel, enabled = enterprise && !signInsLoading) {
                pickSignInTeammateDialog()
            },
            views.button(string(R.string.team_admin_refresh), enabled = enterprise && !signInsLoading) {
                reloadSignInHistory()
            },
        )
        signInsError?.let { row.addView(views.error(it)) }

        val events = signInHistory.orEmpty()
        when {
            !enterprise -> {}
            signInsLoading -> row.addView(views.secondary(string(R.string.team_loading)))
            events.isEmpty() -> row.addView(views.secondary(string(R.string.team_admin_signins_empty)))
            else -> {
                events.forEach { ev ->
                    val box = surfaceBox()
                    val statusBadge =
                        if (ev.success) {
                            badge(string(R.string.team_admin_signins_success_badge), colors.matchBackground, colors.matchBorder, colors.matchText)
                        } else {
                            badge(string(R.string.team_admin_signins_blocked_badge), colors.pausedBackground, colors.pausedBorder, colors.pausedText)
                        }
                    box.addView(views.line(views.fill(ev.username.ifBlank { string(R.string.team_activity_someone) }, 14f, bold = true), statusBadge))
                    val meta =
                        listOfNotNull(
                            string(TeamAdminSecurityRules.signInMethodLabelRes(ev.method)),
                            ev.ipAddress.takeIf { it.isNotBlank() },
                            ev.createdAt?.let { views.moment(it * 1000L) }?.takeIf { it.isNotBlank() },
                        ).joinToString(" · ")
                    box.addView(views.secondary(meta).apply { setPadding(0, dp(2), 0, 0) })
                    if (ev.blockedReason.isNotBlank()) {
                        box.addView(views.text(ev.blockedReason, 12f, colors.pausedText).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (ev.userAgent.isNotBlank()) {
                        box.addView(views.secondary(ev.userAgent.take(90)).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    row.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun renderIpAllowlistSubsection(
        group: LinearLayout,
        allowlist: TeamIpAllowlist,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_ip_heading), string(R.string.team_admin_ip_hint))
        val pieces = mutableListOf<View>()
        if (!enterprise) pieces += enterpriseBadge()
        pieces +=
            if (allowlist.enforced) {
                badge(string(R.string.team_admin_ip_enforced_badge), colors.matchBackground, colors.matchBorder, colors.matchText)
            } else {
                badge(string(R.string.team_admin_ip_open_badge), colors.neutralBackground, colors.cardBorder, colors.neutralText)
            }
        row.addView(views.line(*pieces.toTypedArray()))

        row.addView(
            views.input(ipAllowlistDraft, R.string.team_admin_ip_input_hint, lines = 3) { ipAllowlistDraft = it }.apply {
                tag = "admin_ip_allowlist"
                typeface = Typeface.MONOSPACE
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = enterprise && !ipSaving
            },
        )
        val buttons = mutableListOf<View>()
        buttons +=
            views.button(string(R.string.team_admin_ip_save_button), TeamSheetViews.Kind.MAIN, enabled = enterprise && !ipSaving) {
                saveIpAllowlist()
            }
        if (allowlist.enforced || ipAllowlistDraft.isNotBlank()) {
            buttons +=
                views.button(string(R.string.team_admin_ip_clear_button), enabled = enterprise && !ipSaving) {
                    confirmClearIpAllowlist()
                }
        }
        views.buttons(row, *buttons.toTypedArray())
        ipError?.let { row.addView(views.error(it)) }
    }

    private fun renderRetentionSubsection(
        group: LinearLayout,
        retention: TeamRetentionPolicy,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_retention_heading), string(R.string.team_admin_retention_hint))
        if (!enterprise) row.addView(views.line(enterpriseBadge()))

        val currentParsed = retentionDaysDraft.trim().toIntOrNull()
        views.chips(
            row,
            TeamAdminSecurityRules.RETENTION_PRESETS.map { preset ->
                val label =
                    if (preset == null) {
                        string(R.string.team_admin_retention_forever)
                    } else {
                        string(R.string.team_admin_days_short, preset)
                    }
                val selected = (preset == null && retentionDaysDraft.isBlank()) || (preset != null && currentParsed == preset)
                TeamSheetViews.ChipItem(label, selected, enterprise && !retentionSaving) { checked ->
                    if (checked) {
                        retentionDaysDraft = preset?.toString().orEmpty()
                        retentionError = null
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = false,
        )

        row.addView(fieldLabel(R.string.team_admin_retention_custom_label))
        row.addView(
            views.input(retentionDaysDraft, R.string.team_admin_retention_custom_hint, numeric = true) {
                retentionDaysDraft = it
            }.apply {
                tag = "admin_retention_days"
                isEnabled = enterprise && !retentionSaving
            },
        )
        views.buttons(
            row,
            views.button(string(R.string.team_admin_retention_save_button), TeamSheetViews.Kind.MAIN, enabled = enterprise && !retentionSaving) {
                saveRetentionPolicy()
            },
        )
        retentionError?.let { row.addView(views.error(it)) }
    }

    private fun renderFullExportSubsection(
        group: LinearLayout,
        enterprise: Boolean,
    ) {
        val row = views.row(group, string(R.string.team_admin_export_heading), string(R.string.team_admin_export_hint))
        if (!enterprise) row.addView(views.line(enterpriseBadge()))
        views.buttons(
            row,
            views.button(string(R.string.team_admin_export_button), TeamSheetViews.Kind.MAIN, enabled = enterprise) {
                downloadFullTeamExport()
            },
        )
    }

    private fun saveSiemStream() {
        val teamId = activity.team?.id ?: return
        val check = TeamAdminSecurityRules.validateSiemStream(siemUrlDraft, siemFormatDraft)
        if (!check.ok && check.error != null) {
            siemError = string(check.error.messageRes)
            activity.render()
            return
        }
        siemBusy = true
        siemError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.saveSiemStream(teamId, siemUrlDraft, siemTokenDraft, siemFormatDraft, siemEnabledDraft)
            siemBusy = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                complianceOverview = (complianceOverview ?: TeamComplianceOverview(enterpriseEligible = true)).copy(siem = res.data)
                siemTokenDraft = ""
                activity.showPill(string(R.string.team_admin_siem_saved))
                activity.markActivityStale()
            } else {
                siemError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun testSiemStream() {
        val teamId = activity.team?.id ?: return
        siemTesting = true
        siemError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.testSiemStream(teamId)
            siemTesting = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                res.data.stream?.let { updated ->
                    complianceOverview = (complianceOverview ?: TeamComplianceOverview(enterpriseEligible = true)).copy(siem = updated)
                }
                if (res.data.ok) {
                    activity.showPill(string(R.string.team_admin_siem_test_passed))
                } else {
                    val err = res.data.error.ifBlank { res.data.statusCode?.let { "HTTP $it" } ?: string(R.string.team_menu_refused) }
                    siemError = string(R.string.team_admin_siem_test_failed, err)
                }
            } else {
                siemError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteSiemStream() {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_admin_siem_delete_title)
            .setMessage(R.string.team_admin_siem_delete_confirm)
            .setPositiveButton(R.string.team_admin_remove) { _, _ ->
                siemBusy = true
                siemError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.deleteSiemStream(teamId)
                    siemBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val updated = res.data ?: TeamSiemStream(eligible = isEnterpriseEligible())
                        complianceOverview = (complianceOverview ?: TeamComplianceOverview(enterpriseEligible = true)).copy(siem = updated)
                        siemUrlDraft = ""
                        siemTokenDraft = ""
                        siemFormatDraft = TeamAdminSecurityRules.SIEM_FORMAT_JSON
                        siemEnabledDraft = true
                        activity.showPill(string(R.string.team_admin_siem_deleted))
                        activity.markActivityStale()
                    } else {
                        siemError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun pickSignInTeammateDialog() {
        val options = mutableListOf<Pair<Long?, String>>(null to string(R.string.team_admin_signins_all_teammates))
        teamMembers().forEach { m -> options += m.userId to m.username }
        val labels = options.map { it.second }.toTypedArray()
        val checkedIndex = options.indexOfFirst { it.first == signInFilterUserId }.coerceAtLeast(0)
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_admin_signins_choose_teammate)
            .setSingleChoiceItems(labels, checkedIndex) { dialog, which ->
                dialog.dismiss()
                signInFilterUserId = options[which].first
                reloadSignInHistory()
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun reloadSignInHistory() {
        val teamId = activity.team?.id ?: return
        signInsJob?.cancel()
        signInsLoading = true
        signInsError = null
        activity.render()
        signInsJob =
            activity.lifecycleScope.launch {
                val res = service.listSignInHistory(teamId, userId = signInFilterUserId, limit = 100)
                signInsLoading = false
                if (activity.team?.id != teamId) return@launch
                if (res.ok) {
                    signInHistory = res.data.orEmpty()
                    signInsError = null
                } else {
                    signInsError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun saveIpAllowlist() {
        val teamId = activity.team?.id ?: return
        val parsed = TeamAdminSecurityRules.parseIpAllowlist(ipAllowlistDraft)
        if (!parsed.ok && parsed.error != null) {
            ipError = string(parsed.error.messageRes)
            activity.render()
            return
        }
        ipSaving = true
        ipError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.saveIpAllowlist(teamId, parsed.cidrs)
            ipSaving = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                complianceOverview = (complianceOverview ?: TeamComplianceOverview(enterpriseEligible = true)).copy(ipAllowlist = res.data)
                ipAllowlistDraft = res.data.cidrs.joinToString("\n")
                activity.showPill(string(R.string.team_admin_ip_saved))
                activity.markActivityStale()
            } else {
                ipError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmClearIpAllowlist() {
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_admin_ip_clear_title)
            .setMessage(R.string.team_admin_ip_clear_confirm)
            .setPositiveButton(R.string.team_admin_ip_clear_button) { _, _ ->
                ipAllowlistDraft = ""
                saveIpAllowlist()
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun saveRetentionPolicy() {
        val teamId = activity.team?.id ?: return
        val raw = retentionDaysDraft.trim()
        val days: Int? =
            if (raw.isEmpty()) {
                null
            } else {
                val parsed = raw.toIntOrNull()
                if (parsed == null) {
                    retentionError = string(R.string.team_admin_error_retention_days)
                    activity.render()
                    return
                }
                parsed
            }
        val check = TeamAdminSecurityRules.validateRetentionDays(days)
        if (!check.ok && check.error != null) {
            retentionError = string(check.error.messageRes)
            activity.render()
            return
        }
        retentionSaving = true
        retentionError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.saveRetentionPolicy(teamId, days)
            retentionSaving = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                complianceOverview = (complianceOverview ?: TeamComplianceOverview(enterpriseEligible = true)).copy(retention = res.data)
                retentionDaysDraft = res.data.retentionDays?.toString().orEmpty()
                activity.showPill(string(R.string.team_admin_retention_saved))
                activity.markActivityStale()
            } else {
                retentionError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun todayIsoUtc(): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date())

    private fun downloadAuditCsv() {
        val team = activity.team ?: return
        val path = TeamAdminSecurityRules.auditCsvPath(team.id, auditCsvDays)
        val filename = TeamAdminSecurityRules.auditCsvFilename(team.name, todayIsoUtc())
        enqueueDownloadOrOpen(path, filename, "text/csv", R.string.team_admin_audit_csv_downloading)
    }

    private fun downloadFullTeamExport() {
        val team = activity.team ?: return
        val path = TeamAdminSecurityRules.fullExportPath(team.id)
        val filename = TeamAdminSecurityRules.fullExportFilename(team.name, todayIsoUtc())
        enqueueDownloadOrOpen(path, filename, "application/zip", R.string.team_admin_export_downloading)
        activity.markActivityStale()
    }

    private fun enqueueDownloadOrOpen(
        path: String,
        filename: String,
        mimeType: String,
        @StringRes downloadingPillRes: Int,
    ) {
        val url = APIConstants.buildUrl(path)
        val cookie = activity.prefsRepo.getCookie()
        val manager = activity.getSystemService(DownloadManager::class.java)
        if (manager != null && !cookie.isNullOrBlank()) {
            try {
                val request =
                    DownloadManager
                        .Request(url.toUri())
                        .setMimeType(mimeType)
                        .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                        .addRequestHeader("Cookie", cookie)
                        .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                        .setTitle(filename)
                manager.enqueue(request)
                activity.showPill(string(downloadingPillRes))
                activity.render()
                return
            } catch (_: Exception) {
                // Fall back to opening the authenticated server URL in the browser.
            }
        }
        TeamBillingTab.openOnServer(activity, activity.prefsRepo, path)
    }

    // ===== Shared Themed UI Helpers (Zero Raw Hex Colors) =====

    private fun enterpriseBadge(): TextView =
        badge(
            string(R.string.team_admin_enterprise_badge),
            colors.upgradeBackground,
            colors.upgradeBorder,
            colors.upgradeText,
        )

    private fun colorSwatchDot(
        fillColor: Int,
        sizeDp: Int,
        selected: Boolean,
    ): View {
        val strokeColor = if (selected) colors.accent else colors.cardBorder
        return View(activity).apply {
            background =
                GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(fillColor)
                    setStroke(dp(if (selected) 3 else 1), strokeColor)
                }
            layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
        }
    }

    private fun renderReadOnlyChips(
        parent: ViewGroup,
        labels: List<String>,
    ) {
        val chipGroup =
            ChipGroup(activity).apply {
                chipSpacingVertical = dp(2)
                chipSpacingHorizontal = dp(6)
            }
        labels.forEach { text ->
            chipGroup.addView(
                Chip(activity).apply {
                    this.text = text
                    isCheckable = false
                    isClickable = false
                    setTextColor(colors.neutralText)
                    chipBackgroundColor = ColorStateList.valueOf(colors.neutralBackground)
                    chipStrokeColor = ColorStateList.valueOf(colors.cardBorder)
                    chipStrokeWidth = dp(1).toFloat()
                    textSize = 12f
                },
            )
        }
        parent.addView(
            chipGroup,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(4)
            },
        )
    }

    private fun kpiPair(
        left: View,
        right: View,
    ): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(left, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            addView(
                right,
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(8) },
            )
        }

    private fun kpiTile(
        label: String,
        value: String,
        warning: Boolean = false,
    ): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background =
                if (warning) {
                    views.rounded(colors.warningBackground, colors.warningBorder, 8)
                } else {
                    views.rounded(colors.inputBackground, colors.cardBorder, 8)
                }
            setPadding(dp(10), dp(8), dp(10), dp(8))
            addView(views.secondary(label))
            addView(
                views.text(value, 14f, if (warning) colors.warningText else colors.textPrimary, bold = true).apply {
                    setPadding(0, dp(2), 0, 0)
                },
            )
        }

    private fun renderProgressBar(
        parent: ViewGroup,
        pct: Double,
        heightDp: Int = 8,
        useAccent: Boolean = false,
    ) {
        val clamped = if (pct.isNaN() || pct.isInfinite()) 0.0 else pct.coerceIn(0.0, 100.0)
        val fillColor =
            when {
                useAccent -> colors.accent
                clamped >= 95.0 -> colors.meterOut
                clamped >= 75.0 -> colors.meterWarn
                else -> colors.meterOk
            }
        val track =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                background = views.rounded(colors.meterTrack, colors.cardBorder, 4)
            }
        val fillFraction = (clamped / 100.0).toFloat()
        if (fillFraction > 0f) {
            track.addView(
                View(activity).apply { background = views.rounded(fillColor, fillColor, 4) },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, fillFraction),
            )
        }
        val remFraction = (1f - fillFraction).coerceAtLeast(0f)
        if (remFraction > 0f) {
            track.addView(
                View(activity),
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, remFraction),
            )
        }
        parent.addView(
            track,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(heightDp)).apply {
                topMargin = dp(4)
            },
        )
    }

    private fun dialogBody(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(colors.cardBackground)
            setPadding(dp(18), dp(12), dp(18), dp(12))
        }

    private fun dialogScroll(body: LinearLayout): ScrollView =
        ScrollView(activity).apply {
            setBackgroundColor(colors.cardBackground)
            addView(body)
        }

    private fun fieldLabel(
        @StringRes resId: Int,
    ): TextView =
        views.text(string(resId), 13f, colors.textSecondary, bold = true).apply {
            setPadding(0, dp(8), 0, dp(2))
        }

    private fun surfaceBox(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
            setPadding(dp(10), dp(8), dp(10), dp(8))
        }

    private fun surfaceBoxParams(): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(8)
        }

    private fun selectableMonoValue(value: String): TextView =
        views.text(value, 12f, colors.accent).apply {
            typeface = Typeface.MONOSPACE
            setTextIsSelectable(true)
            textDirection = View.TEXT_DIRECTION_LTR
            background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4)
                }
        }

    private fun badge(
        label: String,
        bgColor: Int,
        borderColor: Int,
        textColor: Int,
    ): TextView =
        views.word(label, 11f, textColor, bold = true).apply {
            background = views.rounded(bgColor, borderColor, 6)
            setPadding(dp(8), dp(2), dp(8), dp(2))
            gravity = Gravity.CENTER_VERTICAL
        }
}
