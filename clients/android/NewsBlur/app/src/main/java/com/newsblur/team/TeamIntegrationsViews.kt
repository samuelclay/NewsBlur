package com.newsblur.team

import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Typeface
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
import com.newsblur.design.AiClassifierPalette
import com.newsblur.network.APIConstants
import com.newsblur.util.UIUtils
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * TeamIntegrationsViews.kt: Step 25 (Integrations, Section 19) Android UI tab rendered inside
 * TeamDialogActivity.kt.
 *
 * Uses ONLY centralized NewsBlur theme palette tokens (AiClassifierPalette.Colors, TeamSheetViews,
 * and TeamAlertsViews.themedSwitch) for full Light, Sepia (Sapia), Dark, and Black coverage — zero
 * raw hex color literals.
 *
 * Flat-team principle: every active teammate (Owner and Member) sees and manages Integrations:
 *  1. Team API Keys (independent of individual teammates, shown once on creation with sensitive
 *     clipboard copy) + MCP server & CLI snippets
 *  2. Outbound Story Push Connectors (Jira, Linear, Asana, Trello, Notion, Google Sheets,
 *     Salesforce, HubSpot) + reusable companion showPushStoryDialog helper
 *  3. Zapier, IFTTT & n8n REST Hooks + Polling Trigger endpoint
 *  4. Microsoft Teams Workflows Adaptive Card channels + downloadable App Manifest v1.17
 *  5. Live On-Duty Schedule Calendar Feed (.ics / webcal://) with Copy, Subscribe & Rotate
 */
class TeamIntegrationsViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val service by lazy { TeamIntegrationsService { activity.send(it) } }

    private var loadJob: Job? = null
    private var loading = false
    private var loadError: String? = null

    var overview: TeamIntegrationsOverview? = null
        private set

    // One-time newly created Team API key (memory-only, cleared on tabLeft / clearTeamState).
    private var createdRawKey: String? = null
    private var apiKeyBusy = false
    private var apiKeyError: String? = null

    // Connectors state.
    private var connectorBusy = false
    private var testingConnectorId: Long? = null
    private var connectorError: String? = null

    // Automation hooks state.
    private var hookBusy = false
    private var hookError: String? = null

    // Microsoft Teams state.
    private var msTeamsBusy = false
    private var msTeamsError: String? = null

    // Calendar feed state.
    private var calendarBusy = false
    private var calendarError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun locale(): Locale = activity.resources.configuration.locales[0]

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String = activity.resources.getQuantityString(id, quantity, *args)

    private fun isEditable(): Boolean = TeamIntegrationsRules.canEdit(activity.team, overview)

    private fun selectableFolders(): List<Pair<Long, String>> =
        activity.folderListing()?.folders.orEmpty().mapNotNull { folder ->
            val id = folder.id ?: return@mapNotNull null
            val label = folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
            id to label
        }

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        loading = false
        loadError = null
        overview = null
        createdRawKey = null
        apiKeyBusy = false
        apiKeyError = null
        connectorBusy = false
        testingConnectorId = null
        connectorError = null
        hookBusy = false
        hookError = null
        msTeamsBusy = false
        msTeamsError = null
        calendarBusy = false
        calendarError = null
    }

    /** Clears one-time raw API key secret from memory whenever the user navigates away from Integrations. */
    fun tabLeft() {
        createdRawKey = null
    }

    /** Loads GET /team/integrations?team_id=<id> when the Integrations tab is shown or refreshed. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadError = null
        loadJob =
            activity.lifecycleScope.launch {
                val res = service.getOverview(teamId)
                loading = false
                if (activity.team?.id != teamId) return@launch
                if (res.ok && res.data != null) {
                    overview = res.data
                    loadError = null
                } else if (overview == null) {
                    loadError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_integrations_load_error)
                }
                activity.render()
            }
    }

    fun render(content: LinearLayout) {
        renderApiKeysAndMcpCard(content)
        renderConnectorsCard(content)
        renderAutomationHooksCard(content)
        renderMsTeamsCard(content)
        renderCalendarFeedCard(content)
    }

    // ===== Card 1: Team API Keys & MCP / CLI =====

    private fun renderApiKeysAndMcpCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_integrations_api_keys_group))
        val data = overview
        val editable = isEditable()

        val introRow = views.row(group, null, string(R.string.team_integrations_api_keys_hint))
        if (data == null && loading) {
            introRow.addView(views.secondary(string(R.string.team_loading)))
            return
        }
        if (data == null && loadError != null) {
            introRow.addView(views.error(loadError!!))
            views.buttons(
                introRow,
                views.button(string(R.string.team_try_again)) {
                    load()
                    activity.render()
                },
            )
            return
        }

        // One-time newly created raw key secret banner (never persisted, sensitive clipboard copy).
        createdRawKey?.takeIf { it.isNotBlank() }?.let { rawKey ->
            val notice =
                views.notice(
                    introRow,
                    string(R.string.team_integrations_api_key_once_title),
                    string(R.string.team_integrations_api_key_once_body),
                    warning = true,
                )
            notice.addView(selectableMonoValue(rawKey))
            views.buttons(
                notice,
                views.button(string(R.string.team_integrations_api_key_copy_action), TeamSheetViews.Kind.MAIN) {
                    copySensitiveWithPill(
                        string(R.string.team_integrations_api_key_once_title),
                        rawKey,
                        R.string.team_integrations_api_key_copied,
                    )
                },
                views.button(string(R.string.team_integrations_api_key_dismiss)) {
                    createdRawKey = null
                    activity.render()
                },
            )
        }

        val apiKeys = data?.apiKeys.orEmpty()
        if (editable) {
            val canAddMore = apiKeys.size < TeamIntegrationsRules.MAX_API_KEYS_PER_TEAM
            views.buttons(
                introRow,
                views.button(
                    string(R.string.team_integrations_api_key_create_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !apiKeyBusy && canAddMore,
                ) {
                    showCreateApiKeyDialog()
                },
            )
            if (!canAddMore) {
                introRow.addView(
                    views.secondary(string(R.string.team_integrations_api_key_limit_reached)).apply {
                        setPadding(0, dp(4), 0, 0)
                    },
                )
            }
        }
        apiKeyError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        if (apiKeys.isEmpty()) {
            listRow.addView(views.secondary(string(R.string.team_integrations_api_key_empty)))
        } else {
            apiKeys.forEach { key ->
                val box = surfaceBox()
                box.addView(
                    views.line(
                        views.fill(key.name, 14f, bold = true),
                        scopeBadge(key.highestScope),
                    ),
                )
                if (key.keyPrefix.isNotBlank()) {
                    box.addView(selectableMonoValue("${key.keyPrefix}…"))
                }
                if (key.folders.isNotEmpty()) {
                    renderReadOnlyChips(box, key.folders.map { it.title })
                } else {
                    box.addView(
                        views.secondary(string(R.string.team_integrations_api_key_all_folders)).apply {
                            setPadding(0, dp(4), 0, 0)
                        },
                    )
                }
                val lastUsedText =
                    key.lastUsedAt?.let {
                        string(R.string.team_integrations_api_key_last_used, TeamIntegrationsRules.formatUnixDateTime(it, locale()))
                    } ?: string(R.string.team_integrations_api_key_never_used)
                val metaParts =
                    listOfNotNull(
                        plural(R.plurals.team_integrations_requests_count, key.requestCount.toInt(), key.requestCount.toInt()),
                        lastUsedText,
                        key.createdBy?.takeIf { it.isNotBlank() }?.let { string(R.string.team_integrations_api_key_created_by, it) },
                    )
                box.addView(views.secondary(metaParts.joinToString("  ·  ")).apply { setPadding(0, dp(4), 0, 0) })
                if (editable) {
                    box.addView(
                        views.line(
                            views.action(string(R.string.team_integrations_api_key_revoke_action), key.name, !apiKeyBusy) {
                                confirmRevokeApiKey(key)
                            },
                        ).apply { setPadding(0, dp(2), 0, 0) },
                    )
                }
                listRow.addView(box, surfaceBoxParams())
            }
        }

        data?.mcpConfig?.let { mcp ->
            val mcpRow =
                views.row(
                    group,
                    string(R.string.team_integrations_mcp_row_title),
                    string(R.string.team_integrations_mcp_row_hint),
                )
            if (mcp.mcpUrl.isNotBlank()) {
                mcpRow.addView(fieldLabel(R.string.team_integrations_mcp_url_label))
                mcpRow.addView(selectableMonoValue(mcp.mcpUrl))
            }
            if (mcp.apiBaseUrl.isNotBlank()) {
                mcpRow.addView(fieldLabel(R.string.team_integrations_api_base_label))
                mcpRow.addView(selectableMonoValue(mcp.apiBaseUrl))
            }
            if (mcp.mcpJson.isNotBlank()) {
                mcpRow.addView(fieldLabel(R.string.team_integrations_mcp_json_label))
                mcpRow.addView(selectableMonoValue(mcp.mcpJson))
            }
            if (mcp.cliExample.isNotBlank()) {
                mcpRow.addView(fieldLabel(R.string.team_integrations_cli_label))
                mcpRow.addView(selectableMonoValue(mcp.cliExample))
            }
            val copyButtons = mutableListOf<View>()
            if (mcp.mcpJson.isNotBlank()) {
                copyButtons +=
                    views.button(string(R.string.team_integrations_copy_mcp_json)) {
                        copySensitiveWithPill(
                            string(R.string.team_integrations_mcp_json_label),
                            mcp.mcpJson,
                            R.string.team_integrations_mcp_copied,
                        )
                    }
            }
            if (mcp.cliExample.isNotBlank()) {
                copyButtons +=
                    views.button(string(R.string.team_integrations_copy_cli)) {
                        copySensitiveWithPill(
                            string(R.string.team_integrations_cli_label),
                            mcp.cliExample,
                            R.string.team_integrations_cli_copied,
                        )
                    }
            }
            if (copyButtons.isNotEmpty()) {
                views.buttons(mcpRow, *copyButtons.toTypedArray())
            }
        }
    }

    private fun showCreateApiKeyDialog() {
        val teamId = activity.team?.id ?: return
        val folderChoices = selectableFolders()
        var draft = TeamApiKeyDraft()
        var saving = false

        val body = dialogBody()
        val scroll = dialogScroll(body)
        val scopeTipView = views.secondary(string(TeamIntegrationsRules.scopeTipRes(draft.topScope)))
        val errorView = views.error("").apply { visibility = View.GONE }

        fun showDialogError(message: String?) {
            if (message.isNullOrBlank()) {
                errorView.visibility = View.GONE
            } else {
                errorView.text = message
                errorView.visibility = View.VISIBLE
            }
        }

        body.addView(fieldLabel(R.string.team_integrations_api_key_name_label))
        val nameInput =
            views.input(draft.name, R.string.team_integrations_api_key_name_hint) {
                draft = draft.copy(name = it)
            }
        body.addView(nameInput)

        body.addView(fieldLabel(R.string.team_integrations_api_key_scope_label))
        val scopeChips =
            views.chips(
                body,
                TeamIntegrationsRules.SCOPES.map { scope ->
                    TeamSheetViews.ChipItem(
                        label = string(TeamIntegrationsRules.scopeLabelRes(scope)),
                        checked = draft.topScope == scope,
                        enabled = true,
                    ) { checked ->
                        if (checked) {
                            draft = draft.copy(topScope = scope)
                            scopeTipView.text = string(TeamIntegrationsRules.scopeTipRes(scope))
                        }
                    }
                },
                dark = activity.dark,
                single = true,
            )
        body.addView(scopeTipView.apply { setPadding(0, dp(4), 0, 0) })

        var folderChips: ChipGroup? = null
        if (folderChoices.isNotEmpty()) {
            body.addView(fieldLabel(R.string.team_integrations_api_key_folders_label))
            body.addView(views.secondary(string(R.string.team_integrations_api_key_folders_hint)))
            folderChips =
                views.chips(
                    body,
                    folderChoices.map { (folderId, label) ->
                        TeamSheetViews.ChipItem(
                            label = label,
                            checked = folderId in draft.folderIds,
                            enabled = true,
                        ) { checked ->
                            val next = draft.folderIds.toMutableSet()
                            if (checked) next += folderId else next -= folderId
                            draft = draft.copy(folderIds = next)
                        }
                    },
                    dark = activity.dark,
                    single = false,
                )
        }

        body.addView(errorView)

        fun setControlsEnabled(enabled: Boolean) {
            nameInput.isEnabled = enabled
            for (i in 0 until scopeChips.childCount) scopeChips.getChildAt(i).isEnabled = enabled
            folderChips?.let { group ->
                for (i in 0 until group.childCount) group.getChildAt(i).isEnabled = enabled
            }
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_integrations_api_key_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_integrations_api_key_create_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            positive.setOnClickListener {
                if (saving) return@setOnClickListener
                val existingCount = overview?.apiKeys?.size ?: 0
                val check = TeamIntegrationsRules.validateApiKey(draft, existingCount)
                if (!check.ok && check.error != null) {
                    showDialogError(string(check.error.messageRes))
                    return@setOnClickListener
                }
                saving = true
                apiKeyBusy = true
                showDialogError(null)
                setControlsEnabled(false)
                positive.isEnabled = false
                activity.lifecycleScope.launch {
                    val res = service.createApiKey(teamId, draft)
                    saving = false
                    apiKeyBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(apiKeys = res.data.apiKeys)
                        createdRawKey = res.data.rawKey.takeIf { it.isNotBlank() }
                        apiKeyError = null
                        activity.showPill(string(R.string.team_integrations_api_key_created_pill))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        setControlsEnabled(true)
                        positive.isEnabled = true
                        showDialogError(res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused))
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmRevokeApiKey(key: TeamApiKey) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_integrations_api_key_revoke_title)
            .setMessage(string(R.string.team_integrations_api_key_revoke_confirm, key.name, key.keyPrefix))
            .setPositiveButton(R.string.team_integrations_api_key_revoke_action) { _, _ ->
                apiKeyBusy = true
                apiKeyError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.revokeApiKey(teamId, key.id)
                    apiKeyBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(apiKeys = res.data ?: current.apiKeys.filterNot { it.id == key.id })
                        activity.showPill(string(R.string.team_integrations_api_key_revoked_pill))
                        activity.markActivityStale()
                    } else {
                        apiKeyError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== Card 2: Outbound Story Push Connectors (8 Providers) =====

    private fun renderConnectorsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_integrations_connectors_group))
        val data = overview
        val editable = isEditable()
        val connectors = data?.connectors.orEmpty()

        val introRow = views.row(group, null, string(R.string.team_integrations_connectors_hint))
        if (editable) {
            val canAddMore = connectors.size < TeamIntegrationsRules.MAX_CONNECTORS_PER_TEAM
            views.buttons(
                introRow,
                views.button(
                    string(R.string.team_integrations_connector_add_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !connectorBusy && canAddMore,
                ) {
                    showConnectorDialog(existing = null)
                },
            )
            if (!canAddMore) {
                introRow.addView(
                    views.secondary(string(R.string.team_integrations_connector_limit_reached)).apply {
                        setPadding(0, dp(4), 0, 0)
                    },
                )
            }
        }
        connectorError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            connectors.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_integrations_connector_empty)))
            else -> {
                connectors.forEach { conn ->
                    val box = surfaceBox()
                    val badges =
                        mutableListOf<View>(
                            views.fill(conn.name, 14f, bold = true),
                            badge(
                                conn.providerLabel.ifBlank { TeamIntegrationsRules.providerLabel(conn.provider) },
                                colors.billingBackground,
                                colors.billingBorder,
                                colors.textPrimary,
                            ),
                            connectorStatusBadge(conn),
                        )
                    box.addView(views.line(*badges.toTypedArray()))

                    val configPreview =
                        conn.config.entries
                            .filter { it.value.isNotBlank() }
                            .take(3)
                            .joinToString("  ·  ") { "${it.key}: ${it.value}" }
                    if (configPreview.isNotBlank()) {
                        box.addView(views.secondary(configPreview).apply { setPadding(0, dp(4), 0, 0) })
                    }

                    val statsParts = mutableListOf<String>()
                    if (conn.hasCredentials && conn.credentialHint.isNotBlank()) {
                        statsParts += string(R.string.team_integrations_connector_creds_hint, conn.credentialHint)
                    }
                    if (conn.pushCount > 0L) {
                        statsParts += plural(R.plurals.team_integrations_pushes_count, conn.pushCount.toInt(), conn.pushCount.toInt())
                    }
                    conn.lastPushedAt?.let { ts ->
                        statsParts +=
                            string(R.string.team_integrations_connector_last_pushed, TeamIntegrationsRules.formatUnixDateTime(ts, locale()))
                    }
                    if (statsParts.isNotEmpty()) {
                        box.addView(views.secondary(statsParts.joinToString("  ·  ")).apply { setPadding(0, dp(2), 0, 0) })
                    }
                    if (conn.lastStatus == "error" && conn.lastError.isNotBlank()) {
                        box.addView(views.error(conn.lastError))
                    }

                    val actions = mutableListOf<View>()
                    val isTesting = testingConnectorId == conn.id
                    if (editable) {
                        actions +=
                            views.action(
                                string(
                                    if (isTesting) {
                                        R.string.team_integrations_connector_testing_action
                                    } else {
                                        R.string.team_integrations_connector_test_action
                                    },
                                ),
                                conn.name,
                                !connectorBusy && testingConnectorId == null,
                            ) {
                                runConnectorTest(conn)
                            }
                    }
                    actions +=
                        views.action(string(R.string.team_integrations_connector_pushes_action), conn.name, true) {
                            showConnectorPushesDialog(conn)
                        }
                    if (editable) {
                        actions +=
                            views.action(string(R.string.team_integrations_connector_edit_action), conn.name, !connectorBusy) {
                                showConnectorDialog(existing = conn)
                            }
                        actions +=
                            views.action(string(R.string.team_admin_remove), conn.name, !connectorBusy) {
                                confirmDeleteConnector(conn)
                            }
                    }
                    box.addView(views.line(*actions.toTypedArray()).apply { setPadding(0, dp(4), 0, 0) })
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showConnectorDialog(existing: TeamConnector?) {
        val teamId = activity.team?.id ?: return
        val providers = overview?.connectorProviders?.takeIf { it.isNotEmpty() } ?: TeamIntegrationsRules.DEFAULT_CONNECTOR_PROVIDERS
        val isEdit = existing != null
        var selectedSpec =
            providers.firstOrNull { it.provider == existing?.provider } ?: providers.first()
        var nameDraft = existing?.name.orEmpty()
        var enabledDraft = existing?.enabled ?: true
        val configDraft = LinkedHashMap<String, String>(existing?.config.orEmpty())
        val secretsDraft = LinkedHashMap<String, String>()
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()

            body.addView(fieldLabel(R.string.team_integrations_connector_provider_label))
            if (isEdit) {
                body.addView(
                    views.text(
                        "${selectedSpec.label} (${string(TeamIntegrationsRules.categoryLabelRes(selectedSpec.category))})",
                        14f,
                        colors.textPrimary,
                        bold = true,
                    ),
                )
            } else {
                body.addView(
                    views.picker(
                        "${selectedSpec.label} — ${string(TeamIntegrationsRules.categoryLabelRes(selectedSpec.category))}",
                        enabled = !saving,
                    ) {
                        val labels =
                            providers
                                .map { spec ->
                                    "${spec.label} (${string(TeamIntegrationsRules.categoryLabelRes(spec.category))})"
                                }.toTypedArray()
                        val idx = providers.indexOfFirst { it.provider == selectedSpec.provider }.coerceAtLeast(0)
                        MaterialAlertDialogBuilder(activity)
                            .setTitle(R.string.team_integrations_connector_provider_picker_title)
                            .setSingleChoiceItems(labels, idx) { picker, which ->
                                selectedSpec = providers[which]
                                configDraft.clear()
                                secretsDraft.clear()
                                dialogError = null
                                picker.dismiss()
                                rebuild()
                            }.setNegativeButton(R.string.team_cancel, null)
                            .show()
                    },
                )
            }

            body.addView(fieldLabel(R.string.team_integrations_connector_name_label))
            body.addView(
                views.input(nameDraft, R.string.team_integrations_connector_name_hint) {
                    nameDraft = it
                }.apply { isEnabled = !saving },
            )

            body.addView(
                TeamAlertsViews
                    .themedSwitch(
                        activity,
                        views,
                        string(R.string.team_integrations_connector_enabled_switch),
                        enabledDraft,
                        !saving,
                    ) { checked -> enabledDraft = checked }
                    .apply { setPadding(0, dp(8), 0, dp(4)) },
            )

            if (selectedSpec.configFields.isNotEmpty()) {
                body.addView(
                    views.text(string(R.string.team_integrations_connector_config_section), 13f, colors.accent, bold = true).apply {
                        setPadding(0, dp(8), 0, dp(2))
                    },
                )
                selectedSpec.configFields.forEach { field ->
                    body.addView(fieldLabelText(if (field.required) "${field.label} *" else field.label))
                    if (selectedSpec.provider == TeamIntegrationsRules.PROVIDER_SALESFORCE && field.key == "object_type") {
                        val currentType =
                            configDraft[field.key]?.takeIf { it in TeamIntegrationsRules.SALESFORCE_OBJECT_TYPES } ?: "Task"
                        configDraft[field.key] = currentType
                        views.chips(
                            body,
                            TeamIntegrationsRules.SALESFORCE_OBJECT_TYPES.map { objType ->
                                TeamSheetViews.ChipItem(
                                    label = objType,
                                    checked = currentType == objType,
                                    enabled = !saving,
                                ) { checked ->
                                    if (checked) configDraft[field.key] = objType
                                }
                            },
                            dark = activity.dark,
                            single = true,
                        )
                    } else {
                        val input =
                            views.input(configDraft[field.key].orEmpty(), R.string.team_integrations_connector_name_hint) {
                                configDraft[field.key] = it
                            }.apply {
                                hint = field.placeholder
                                inputType =
                                    when (field.key) {
                                        "site_url", "instance_url" -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                                        "email" -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
                                        else -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                                    }
                                isEnabled = !saving
                            }
                        body.addView(input)
                    }
                }
            }

            if (selectedSpec.secretFields.isNotEmpty()) {
                body.addView(
                    views.text(string(R.string.team_integrations_connector_secrets_section), 13f, colors.accent, bold = true).apply {
                        setPadding(0, dp(10), 0, dp(2))
                    },
                )
                if (isEdit) {
                    body.addView(views.secondary(string(R.string.team_integrations_connector_secrets_edit_hint)))
                }
                selectedSpec.secretFields.forEach { field ->
                    val label = if (!isEdit && field.required) "${field.label} *" else field.label
                    body.addView(fieldLabelText(label))
                    val input =
                        views.input(secretsDraft[field.key].orEmpty(), R.string.team_integrations_connector_name_hint) {
                            secretsDraft[field.key] = it
                        }.apply {
                            hint = field.placeholder
                            inputType =
                                if (field.key == "webhook_url") {
                                    InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                                } else {
                                    InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
                                }
                            isEnabled = !saving
                        }
                    body.addView(input)
                }
            }

            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(if (isEdit) R.string.team_integrations_connector_dialog_edit_title else R.string.team_integrations_connector_dialog_add_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_integrations_connector_save_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            positive.setOnClickListener {
                if (saving) return@setOnClickListener
                val draft =
                    TeamConnectorDraft(
                        connectorId = existing?.id,
                        provider = selectedSpec.provider,
                        name = nameDraft,
                        enabled = enabledDraft,
                        config = LinkedHashMap(configDraft),
                        credentials = LinkedHashMap(secretsDraft),
                    )
                val check = TeamIntegrationsRules.validateConnector(draft, providers, overview?.connectors?.size ?: 0)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                connectorBusy = true
                dialogError = null
                positive.isEnabled = false
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.saveConnector(teamId, draft)
                    saving = false
                    connectorBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(connectors = res.data.connectors)
                        connectorError = null
                        activity.showPill(string(R.string.team_integrations_connector_saved_pill))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        positive.isEnabled = true
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun runConnectorTest(connector: TeamConnector) {
        val teamId = activity.team?.id ?: return
        testingConnectorId = connector.id
        connectorError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.testConnector(teamId, connector.id)
            testingConnectorId = null
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                val current = overview ?: TeamIntegrationsOverview()
                if (res.data.connectors.isNotEmpty()) {
                    overview = current.copy(connectors = res.data.connectors)
                }
                if (res.data.ok) {
                    val pillText =
                        res.data.externalId.takeIf { it.isNotBlank() }?.let {
                            string(R.string.team_integrations_connector_test_ok_ref, it)
                        } ?: string(R.string.team_integrations_connector_test_ok)
                    activity.showPill(pillText)
                } else {
                    connectorError =
                        string(
                            R.string.team_integrations_connector_test_failed,
                            res.data.error.ifBlank { string(R.string.team_menu_refused) },
                        )
                }
            } else {
                connectorError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteConnector(connector: TeamConnector) {
        val teamId = activity.team?.id ?: return
        val providerLabel = connector.providerLabel.ifBlank { TeamIntegrationsRules.providerLabel(connector.provider) }
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_integrations_connector_delete_title)
            .setMessage(string(R.string.team_integrations_connector_delete_confirm, providerLabel, connector.name))
            .setPositiveButton(R.string.team_admin_remove) { _, _ ->
                connectorBusy = true
                connectorError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.deleteConnector(teamId, connector.id)
                    connectorBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(connectors = res.data ?: current.connectors.filterNot { it.id == connector.id })
                        activity.showPill(string(R.string.team_integrations_connector_deleted_pill))
                        activity.markActivityStale()
                    } else {
                        connectorError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun showConnectorPushesDialog(connector: TeamConnector) {
        val teamId = activity.team?.id ?: return
        val body = dialogBody()
        val scroll = dialogScroll(body)
        body.addView(views.secondary(string(R.string.team_loading)))

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_integrations_pushes_dialog_title, connector.name))
                .setView(scroll)
                .setPositiveButton(R.string.team_join_close, null)
                .create()
        dialog.show()

        activity.lifecycleScope.launch {
            val res = service.getConnectorPushes(teamId, connectorId = connector.id)
            if (activity.team?.id != teamId || !dialog.isShowing) return@launch
            body.removeAllViews()
            if (!res.ok) {
                body.addView(views.error(res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)))
                return@launch
            }
            val pushes = res.data.orEmpty()
            if (pushes.isEmpty()) {
                body.addView(views.secondary(string(R.string.team_integrations_pushes_empty)))
                return@launch
            }
            pushes.forEach { push ->
                renderPushRow(body, push, views, colors, activity) { url -> openExternalUrl(url) }
            }
        }
    }

    // ===== Card 3: Zapier, IFTTT & n8n Automation Hooks & Polling Trigger =====

    private fun renderAutomationHooksCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_integrations_hooks_group))
        val data = overview
        val editable = isEditable()
        val hooks = data?.automationHooks.orEmpty()

        val introRow = views.row(group, null, string(R.string.team_integrations_hooks_hint))
        data?.mcpConfig?.triggerStoriesUrl?.takeIf { it.isNotBlank() }?.let { triggerUrl ->
            introRow.addView(fieldLabel(R.string.team_integrations_trigger_url_label))
            introRow.addView(selectableMonoValue(triggerUrl))
            views.buttons(
                introRow,
                views.button(string(R.string.team_integrations_copy_trigger_url)) {
                    copySensitiveWithPill(
                        string(R.string.team_integrations_trigger_url_label),
                        triggerUrl,
                        R.string.team_integrations_copied,
                    )
                },
            )
        }

        if (editable) {
            val canAddMore = hooks.size < TeamIntegrationsRules.MAX_HOOKS_PER_TEAM
            views.buttons(
                introRow,
                views.button(
                    string(R.string.team_integrations_hook_add_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !hookBusy && canAddMore,
                ) {
                    showAddHookDialog()
                },
            )
            if (!canAddMore) {
                introRow.addView(
                    views.secondary(string(R.string.team_integrations_hook_limit_reached)).apply {
                        setPadding(0, dp(4), 0, 0)
                    },
                )
            }
        }
        hookError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            hooks.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_integrations_hook_empty)))
            else -> {
                val platforms = data?.hookPlatforms ?: TeamIntegrationsRules.DEFAULT_HOOK_PLATFORMS
                val events = data?.hookEvents ?: TeamIntegrationsRules.DEFAULT_HOOK_EVENTS
                hooks.forEach { hook ->
                    val box = surfaceBox()
                    box.addView(
                        views.line(
                            views.fill(hook.name, 14f, bold = true),
                            badge(
                                TeamIntegrationsRules.platformLabel(hook.platform, platforms),
                                colors.billingBackground,
                                colors.billingBorder,
                                colors.textPrimary,
                            ),
                            badge(
                                TeamIntegrationsRules.eventLabel(hook.event, events),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            ),
                        ),
                    )
                    if (hook.targetHint.isNotBlank()) {
                        box.addView(selectableMonoValue(hook.targetHint))
                    }
                    val metaParts =
                        listOfNotNull(
                            hook.folderTitle.takeIf { it.isNotBlank() }
                                ?: string(R.string.team_integrations_api_key_all_folders),
                            plural(R.plurals.team_integrations_triggers_count, hook.triggerCount.toInt(), hook.triggerCount.toInt()),
                            hook.lastTriggeredAt?.let {
                                string(R.string.team_integrations_hook_last_triggered, TeamIntegrationsRules.formatUnixDateTime(it, locale()))
                            },
                        )
                    box.addView(views.secondary(metaParts.joinToString("  ·  ")).apply { setPadding(0, dp(4), 0, 0) })
                    if (hook.lastError.isNotBlank()) {
                        box.addView(views.error(hook.lastError))
                    }
                    if (editable) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_admin_remove), hook.name, !hookBusy) {
                                    confirmDeleteHook(hook)
                                },
                            ).apply { setPadding(0, dp(2), 0, 0) },
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showAddHookDialog() {
        val teamId = activity.team?.id ?: return
        val platforms = overview?.hookPlatforms?.takeIf { it.isNotEmpty() } ?: TeamIntegrationsRules.DEFAULT_HOOK_PLATFORMS
        val events = overview?.hookEvents?.takeIf { it.isNotEmpty() } ?: TeamIntegrationsRules.DEFAULT_HOOK_EVENTS
        val folderChoices = selectableFolders()
        var draft =
            TeamAutomationHookDraft(
                platform = platforms.first().value,
                event = events.first().value,
            )
        var saving = false

        val body = dialogBody()
        val scroll = dialogScroll(body)
        val errorView = views.error("").apply { visibility = View.GONE }

        fun showDialogError(message: String?) {
            if (message.isNullOrBlank()) {
                errorView.visibility = View.GONE
            } else {
                errorView.text = message
                errorView.visibility = View.VISIBLE
            }
        }

        body.addView(fieldLabel(R.string.team_integrations_hook_platform_label))
        val platformChips =
            views.chips(
                body,
                platforms.map { option ->
                    TeamSheetViews.ChipItem(
                        label = option.label,
                        checked = draft.platform == option.value,
                        enabled = true,
                    ) { checked ->
                        if (checked) draft = draft.copy(platform = option.value)
                    }
                },
                dark = activity.dark,
                single = true,
            )

        body.addView(fieldLabel(R.string.team_integrations_hook_event_label))
        val eventChips =
            views.chips(
                body,
                events.map { option ->
                    TeamSheetViews.ChipItem(
                        label = option.label,
                        checked = draft.event == option.value,
                        enabled = true,
                    ) { checked ->
                        if (checked) draft = draft.copy(event = option.value)
                    }
                },
                dark = activity.dark,
                single = true,
            )

        body.addView(fieldLabel(R.string.team_integrations_hook_folder_label))
        val allFoldersLabel = string(R.string.team_integrations_api_key_all_folders)
        var folderPickerButton: View? = null
        val pickerBtn =
            views.picker(allFoldersLabel, enabled = true) {
                val labels = (listOf(allFoldersLabel) + folderChoices.map { it.second }).toTypedArray()
                val currentIdx =
                    draft.folderId?.let { id ->
                        val found = folderChoices.indexOfFirst { it.first == id }
                        if (found >= 0) found + 1 else 0
                    } ?: 0
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_integrations_hook_folder_picker_title)
                    .setSingleChoiceItems(labels, currentIdx) { picker, which ->
                        if (which == 0) {
                            draft = draft.copy(folderId = null)
                            (folderPickerButton as? TextView)?.text = allFoldersLabel
                        } else {
                            val chosen = folderChoices[which - 1]
                            draft = draft.copy(folderId = chosen.first)
                            (folderPickerButton as? TextView)?.text = chosen.second
                        }
                        picker.dismiss()
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            }
        folderPickerButton = pickerBtn
        body.addView(pickerBtn)

        body.addView(fieldLabel(R.string.team_integrations_hook_url_label))
        val urlInput =
            views.input(draft.targetUrl, R.string.team_integrations_hook_url_hint) {
                draft = draft.copy(targetUrl = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            }
        body.addView(urlInput)

        body.addView(fieldLabel(R.string.team_integrations_hook_name_label))
        val nameInput =
            views.input(draft.name, R.string.team_integrations_hook_name_hint) {
                draft = draft.copy(name = it)
            }
        body.addView(nameInput)
        body.addView(errorView)

        fun setControlsEnabled(enabled: Boolean) {
            urlInput.isEnabled = enabled
            nameInput.isEnabled = enabled
            pickerBtn.isEnabled = enabled
            for (i in 0 until platformChips.childCount) platformChips.getChildAt(i).isEnabled = enabled
            for (i in 0 until eventChips.childCount) eventChips.getChildAt(i).isEnabled = enabled
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_integrations_hook_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_integrations_hook_subscribe_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            positive.setOnClickListener {
                if (saving) return@setOnClickListener
                val check =
                    TeamIntegrationsRules.validateAutomationHook(
                        draft,
                        allowedPlatforms = platforms,
                        allowedEvents = events,
                        existingCount = overview?.automationHooks?.size ?: 0,
                    )
                if (!check.ok && check.error != null) {
                    showDialogError(string(check.error.messageRes))
                    return@setOnClickListener
                }
                saving = true
                hookBusy = true
                showDialogError(null)
                setControlsEnabled(false)
                positive.isEnabled = false
                activity.lifecycleScope.launch {
                    val res = service.subscribeHook(teamId, draft)
                    saving = false
                    hookBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(automationHooks = res.data.hooks)
                        hookError = null
                        activity.showPill(string(R.string.team_integrations_hook_added_pill))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        setControlsEnabled(true)
                        positive.isEnabled = true
                        showDialogError(res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused))
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteHook(hook: TeamAutomationHook) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_integrations_hook_delete_title)
            .setMessage(string(R.string.team_integrations_hook_delete_confirm, hook.name))
            .setPositiveButton(R.string.team_admin_remove) { _, _ ->
                hookBusy = true
                hookError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.unsubscribeHook(teamId, hook.id)
                    hookBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(automationHooks = res.data ?: current.automationHooks.filterNot { it.id == hook.id })
                        activity.showPill(string(R.string.team_integrations_hook_removed_pill))
                        activity.markActivityStale()
                    } else {
                        hookError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== Card 4: Microsoft Teams App & Adaptive Cards =====

    private fun renderMsTeamsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_integrations_ms_teams_group))
        val data = overview
        val editable = isEditable()
        val msTeams = data?.msTeams ?: TeamMsTeamsInfo()

        val introRow = views.row(group, null, string(R.string.team_integrations_ms_teams_hint))
        val buttons = mutableListOf<View>()
        if (editable) {
            buttons +=
                views.button(
                    string(R.string.team_integrations_ms_teams_connect_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !msTeamsBusy,
                ) {
                    showAddMsTeamsChannelDialog()
                }
        }
        buttons +=
            views.button(string(R.string.team_integrations_ms_teams_manifest_button)) {
                downloadMsTeamsManifest()
            }
        views.buttons(introRow, *buttons.toTypedArray())
        msTeamsError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            msTeams.channels.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_integrations_ms_teams_empty)))
            else -> {
                msTeams.channels.forEach { channel ->
                    val box = surfaceBox()
                    box.addView(
                        views.line(
                            views.fill(channel.name, 14f, bold = true),
                            msTeamsStatusBadge(channel.status),
                        ),
                    )
                    val meta =
                        listOfNotNull(
                            channel.channelLabel.takeIf { it.isNotBlank() },
                            channel.addressHint.takeIf { it.isNotBlank() },
                        )
                    if (meta.isNotEmpty()) {
                        box.addView(views.secondary(meta.joinToString("  ·  ")).apply { setPadding(0, dp(3), 0, 0) })
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
                listRow.addView(
                    views.link(string(R.string.team_integrations_ms_teams_manage_rules)) {
                        activity.selectTab(TeamDialogActivity.Tab.NOTIFICATIONS, read = true)
                    },
                )
            }
        }
    }

    private fun showAddMsTeamsChannelDialog() {
        val teamId = activity.team?.id ?: return
        var draft = TeamMsTeamsChannelDraft()
        var saving = false

        val body = dialogBody()
        val scroll = dialogScroll(body)
        val errorView = views.error("").apply { visibility = View.GONE }

        fun showDialogError(message: String?) {
            if (message.isNullOrBlank()) {
                errorView.visibility = View.GONE
            } else {
                errorView.text = message
                errorView.visibility = View.VISIBLE
            }
        }

        body.addView(fieldLabel(R.string.team_integrations_ms_teams_name_label))
        val nameInput =
            views.input(draft.name, R.string.team_integrations_ms_teams_name_hint) {
                draft = draft.copy(name = it)
            }
        body.addView(nameInput)

        body.addView(fieldLabel(R.string.team_integrations_ms_teams_channel_label))
        val labelInput =
            views.input(draft.channelLabel, R.string.team_integrations_ms_teams_channel_label_hint) {
                draft = draft.copy(channelLabel = it)
            }
        body.addView(labelInput)

        body.addView(fieldLabel(R.string.team_integrations_ms_teams_url_label))
        val urlInput =
            views.input(draft.address, R.string.team_integrations_ms_teams_url_hint) {
                draft = draft.copy(address = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            }
        body.addView(urlInput)
        body.addView(views.secondary(string(R.string.team_integrations_ms_teams_url_help)).apply { setPadding(0, dp(4), 0, 0) })
        body.addView(errorView)

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_integrations_ms_teams_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_integrations_ms_teams_connect_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            positive.setOnClickListener {
                if (saving) return@setOnClickListener
                val check = TeamIntegrationsRules.validateMsTeamsChannel(draft)
                if (!check.ok && check.error != null) {
                    showDialogError(string(check.error.messageRes))
                    return@setOnClickListener
                }
                saving = true
                msTeamsBusy = true
                showDialogError(null)
                listOf(nameInput, labelInput, urlInput).forEach { it.isEnabled = false }
                positive.isEnabled = false
                activity.lifecycleScope.launch {
                    val res = service.connectMsTeamsChannel(teamId, draft)
                    saving = false
                    msTeamsBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok) {
                        msTeamsError = null
                        activity.showPill(string(R.string.team_integrations_ms_teams_connected_pill))
                        activity.markActivityStale()
                        dialog.dismiss()
                        load()
                        activity.render()
                    } else {
                        listOf(nameInput, labelInput, urlInput).forEach { it.isEnabled = true }
                        positive.isEnabled = true
                        showDialogError(res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused))
                    }
                }
            }
        }
        dialog.show()
    }

    private fun downloadMsTeamsManifest() {
        val team = activity.team ?: return
        val path =
            overview?.msTeams?.manifestUrl?.takeIf { it.startsWith("/") && !it.startsWith("//") }
                ?: TeamIntegrationsRules.manifestPath(team.id)
        val filename = TeamIntegrationsRules.manifestFilename(team.name)
        val url = APIConstants.buildUrl(path)
        val cookie = activity.prefsRepo.getCookie()
        val manager = activity.getSystemService(DownloadManager::class.java)
        if (manager != null && !cookie.isNullOrBlank()) {
            try {
                val request =
                    DownloadManager
                        .Request(url.toUri())
                        .setMimeType("application/json")
                        .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                        .addRequestHeader("Cookie", cookie)
                        .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                        .setTitle(filename)
                manager.enqueue(request)
                activity.showPill(string(R.string.team_integrations_ms_teams_manifest_downloading))
                activity.render()
                return
            } catch (_: Exception) {
                // Fall back to opening the authenticated server URL in the browser.
            }
        }
        TeamBillingTab.openOnServer(activity, activity.prefsRepo, path)
    }

    // ===== Card 5: On-Duty Schedule Calendar Feed (.ics / webcal://) =====

    private fun renderCalendarFeedCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_integrations_calendar_group))
        val data = overview
        val editable = isEditable()
        val feed = data?.calendarFeed

        val introRow = views.row(group, null, string(R.string.team_integrations_calendar_hint))
        if (data == null && loading) {
            introRow.addView(views.secondary(string(R.string.team_loading)))
            return
        }
        if (feed == null) return

        val scheduleText =
            if (feed.scheduleCount > 0) {
                plural(R.plurals.team_integrations_calendar_schedules, feed.scheduleCount, feed.scheduleCount)
            } else {
                string(R.string.team_integrations_calendar_no_schedules)
            }
        introRow.addView(views.secondary(scheduleText))

        introRow.addView(fieldLabel(R.string.team_integrations_calendar_all_label))
        introRow.addView(selectableMonoValue(feed.httpsUrl))

        val feedButtons = mutableListOf<View>()
        feedButtons +=
            views.button(string(R.string.team_integrations_calendar_copy_ics), TeamSheetViews.Kind.MAIN) {
                copySensitiveWithPill(
                    string(R.string.team_integrations_calendar_all_label),
                    feed.httpsUrl,
                    R.string.team_integrations_calendar_copied,
                )
            }
        if (feed.webcalUrl.isNotBlank()) {
            feedButtons +=
                views.button(string(R.string.team_integrations_calendar_subscribe)) {
                    openCalendarSubscription(feed.webcalUrl, feed.httpsUrl)
                }
        }
        if (editable) {
            feedButtons +=
                views.button(string(R.string.team_integrations_calendar_rotate), enabled = !calendarBusy) {
                    confirmRotateCalendarToken()
                }
        }
        views.buttons(introRow, *feedButtons.toTypedArray())
        calendarError?.let { introRow.addView(views.error(it)) }

        if (feed.folderFeeds.isNotEmpty()) {
            val foldersRow = views.row(group, string(R.string.team_integrations_calendar_folders_label))
            feed.folderFeeds.forEach { folderFeed ->
                val box = surfaceBox()
                box.addView(views.text(folderFeed.title, 14f, colors.textPrimary, bold = true))
                val actions = mutableListOf<View>()
                actions +=
                    views.action(string(R.string.team_integrations_calendar_copy_short), folderFeed.title, true) {
                        copySensitiveWithPill(folderFeed.title, folderFeed.httpsUrl, R.string.team_integrations_calendar_copied)
                    }
                if (folderFeed.webcalUrl.isNotBlank()) {
                    actions +=
                        views.action(string(R.string.team_integrations_calendar_subscribe_short), folderFeed.title, true) {
                            openCalendarSubscription(folderFeed.webcalUrl, folderFeed.httpsUrl)
                        }
                }
                box.addView(views.line(*actions.toTypedArray()).apply { setPadding(0, dp(2), 0, 0) })
                foldersRow.addView(box, surfaceBoxParams())
            }
        }
    }

    private fun confirmRotateCalendarToken() {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_integrations_calendar_rotate_title)
            .setMessage(R.string.team_integrations_calendar_rotate_confirm)
            .setPositiveButton(R.string.team_integrations_calendar_rotate) { _, _ ->
                calendarBusy = true
                calendarError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.rotateCalendarToken(teamId)
                    calendarBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamIntegrationsOverview()
                        overview = current.copy(calendarFeed = res.data)
                        activity.showPill(string(R.string.team_integrations_calendar_rotated_pill))
                        activity.markActivityStale()
                    } else {
                        calendarError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== Clipboard & Safe URL Opening =====

    private fun copySensitiveWithPill(
        label: String,
        secret: String,
        @StringRes pillRes: Int,
    ) {
        activity.copySensitiveText(label, secret)
        activity.showPill(string(pillRes))
        activity.render()
    }

    private fun openCalendarSubscription(
        webcalUrl: String,
        httpsFallback: String,
    ) {
        val safeUrl = TeamIntegrationsRules.resolveCalendarUrl(webcalUrl, allowWebcal = true) ?: return
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, safeUrl.toUri()))
        } catch (_: ActivityNotFoundException) {
            activity.copySensitiveText(string(R.string.team_integrations_calendar_all_label), httpsFallback)
            activity.showPill(string(R.string.team_integrations_calendar_webcal_fallback))
            activity.render()
        }
    }

    private fun openExternalUrl(rawUrl: String) {
        val resolved =
            TeamIntegrationsRules.resolveExternalUrl(rawUrl) { relativePath ->
                APIConstants.buildUrl(relativePath)
            } ?: return
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, resolved.toUri()))
        } catch (_: ActivityNotFoundException) {
            activity.showPill(string(R.string.team_integrations_browser_unavailable))
            activity.render()
        }
    }

    // ===== Shared Themed UI Helpers (Zero Raw Hex Color Literals) =====

    private fun scopeBadge(scope: String): TextView {
        val label = string(TeamIntegrationsRules.scopeLabelRes(scope))
        return when (scope) {
            TeamIntegrationsRules.SCOPE_WRITE ->
                badge(label, colors.warningBackground, colors.warningBorder, colors.warningText)
            TeamIntegrationsRules.SCOPE_TRIAGE ->
                badge(label, colors.focusBackground, colors.matchBorder, colors.focusText)
            else ->
                badge(label, colors.neutralBackground, colors.cardBorder, colors.neutralText)
        }
    }

    private fun connectorStatusBadge(conn: TeamConnector): TextView =
        when {
            !conn.enabled ->
                badge(
                    string(R.string.team_integrations_connector_status_disabled),
                    colors.neutralBackground,
                    colors.cardBorder,
                    colors.neutralText,
                )
            conn.lastStatus == "error" ->
                badge(
                    string(R.string.team_integrations_connector_status_error),
                    colors.pausedBackground,
                    colors.pausedBorder,
                    colors.pausedText,
                )
            conn.lastStatus == "ok" ->
                badge(
                    string(R.string.team_integrations_connector_status_ok),
                    colors.focusBackground,
                    colors.matchBorder,
                    colors.focusText,
                )
            else ->
                badge(
                    string(R.string.team_integrations_connector_status_enabled),
                    colors.focusBackground,
                    colors.matchBorder,
                    colors.focusText,
                )
        }

    private fun msTeamsStatusBadge(status: String): TextView =
        when (status) {
            "active" ->
                badge(
                    string(R.string.team_integrations_ms_teams_status_active),
                    colors.focusBackground,
                    colors.matchBorder,
                    colors.focusText,
                )
            "paused" ->
                badge(
                    string(R.string.team_integrations_ms_teams_status_paused),
                    colors.warningBackground,
                    colors.warningBorder,
                    colors.warningText,
                )
            else ->
                badge(
                    string(R.string.team_integrations_ms_teams_status_broken),
                    colors.pausedBackground,
                    colors.pausedBorder,
                    colors.pausedText,
                )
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
    ): TextView = fieldLabelText(string(resId))

    private fun fieldLabelText(label: CharSequence): TextView =
        views.text(label, 13f, colors.textSecondary, bold = true).apply {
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

    companion object {
        /**
         * Reusable themed dialog to push any visible team story to a configured outbound connector
         * (Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, HubSpot).
         * Works across Light, Sepia (Sapia), Dark, and Black themes with zero raw hex colors.
         */
        fun showPushStoryDialog(
            context: Context,
            scope: CoroutineScope,
            teamId: Long,
            storyHash: String,
            storyTitle: String?,
            colors: AiClassifierPalette.Colors,
            dark: Boolean,
            send: suspend (TeamRequests.Request) -> TeamApi.Answer,
            connectors: List<TeamConnector>? = null,
            onPushed: ((TeamConnectorPush) -> Unit)? = null,
        ) {
            val sheet = TeamSheetViews(context, colors)
            val service = TeamIntegrationsService(send)
            val dp = { v: Int -> UIUtils.dp2px(context, v) }

            var enabledConnectors: List<TeamConnector> = connectors?.filter { it.enabled }.orEmpty()
            var loadingConnectors = connectors == null
            var selectedId: Long? = enabledConnectors.firstOrNull()?.id
            var noteDraft = ""
            var sending = false
            var statusMessage: String? = null
            var errorMessage: String? = null
            var existingPushes: List<TeamConnectorPush> = emptyList()

            val body =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setBackgroundColor(colors.cardBackground)
                    setPadding(dp(18), dp(12), dp(18), dp(12))
                }
            val scroll =
                ScrollView(context).apply {
                    setBackgroundColor(colors.cardBackground)
                    addView(body)
                }

            fun openUrl(rawUrl: String) {
                val resolved =
                    TeamIntegrationsRules.resolveExternalUrl(rawUrl) { relativePath ->
                        APIConstants.buildUrl(relativePath)
                    } ?: return
                try {
                    context.startActivity(Intent(Intent.ACTION_VIEW, resolved.toUri()))
                } catch (_: ActivityNotFoundException) {
                    // Ignore when no browser app is installed.
                }
            }

            lateinit var rebuild: () -> Unit
            var positiveButton: View? = null

            rebuild = {
                body.removeAllViews()
                storyTitle?.takeIf { it.isNotBlank() }?.let { title ->
                    body.addView(sheet.text(title, 14f, colors.textPrimary, bold = true).apply { setPadding(0, 0, 0, dp(6)) })
                }

                when {
                    loadingConnectors -> {
                        body.addView(sheet.secondary(context.getString(R.string.team_loading)))
                    }
                    enabledConnectors.isEmpty() -> {
                        body.addView(sheet.secondary(context.getString(R.string.team_integrations_push_no_connectors)))
                    }
                    else -> {
                        if (selectedId == null || enabledConnectors.none { it.id == selectedId }) {
                            selectedId = enabledConnectors.first().id
                        }
                        body.addView(
                            sheet.text(context.getString(R.string.team_integrations_push_connector_label), 13f, colors.textSecondary, bold = true)
                                .apply { setPadding(0, dp(4), 0, dp(2)) },
                        )
                        sheet.chips(
                            body,
                            enabledConnectors.map { conn ->
                                val providerName = conn.providerLabel.ifBlank { TeamIntegrationsRules.providerLabel(conn.provider) }
                                TeamSheetViews.ChipItem(
                                    label = "${conn.name} ($providerName)",
                                    checked = selectedId == conn.id,
                                    enabled = !sending,
                                ) { checked ->
                                    if (checked) {
                                        selectedId = conn.id
                                        errorMessage = null
                                    }
                                }
                            },
                            dark = dark,
                            single = true,
                        )

                        body.addView(
                            sheet.text(context.getString(R.string.team_integrations_push_note_label), 13f, colors.textSecondary, bold = true)
                                .apply { setPadding(0, dp(8), 0, dp(2)) },
                        )
                        body.addView(
                            sheet.input(noteDraft, R.string.team_integrations_push_note_hint, lines = 2) {
                                noteDraft = it
                            }.apply {
                                inputType =
                                    InputType.TYPE_CLASS_TEXT or
                                        InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                                        InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                                isEnabled = !sending
                            },
                        )
                    }
                }

                statusMessage?.let { msg ->
                    body.addView(
                        sheet.text(msg, 13f, colors.focusText, bold = true).apply {
                            setPadding(0, dp(8), 0, 0)
                        },
                    )
                }
                errorMessage?.let { body.addView(sheet.error(it)) }

                if (existingPushes.isNotEmpty()) {
                    body.addView(
                        sheet.text(context.getString(R.string.team_integrations_push_history_label), 13f, colors.textSecondary, bold = true)
                            .apply { setPadding(0, dp(12), 0, dp(2)) },
                    )
                    existingPushes.forEach { push ->
                        renderPushRow(body, push, sheet, colors, context) { url -> openUrl(url) }
                    }
                }
                positiveButton?.isEnabled = !loadingConnectors && !sending && enabledConnectors.isNotEmpty()
            }
            rebuild()

            val dialog =
                MaterialAlertDialogBuilder(context)
                    .setTitle(R.string.team_integrations_push_dialog_title)
                    .setView(scroll)
                    .setPositiveButton(R.string.team_integrations_push_send_action, null)
                    .setNegativeButton(R.string.team_join_close, null)
                    .create()

            dialog.setOnShowListener {
                val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                positiveButton = positive
                positive.isEnabled = !loadingConnectors && !sending && enabledConnectors.isNotEmpty()
                positive.setOnClickListener {
                    if (sending) return@setOnClickListener
                    val chosen = enabledConnectors.firstOrNull { it.id == selectedId }
                    val check = TeamIntegrationsRules.validateStoryPush(chosen?.id, storyHash)
                    if (!check.ok && check.error != null) {
                        errorMessage = context.getString(check.error.messageRes)
                        rebuild()
                        return@setOnClickListener
                    }
                    sending = true
                    errorMessage = null
                    statusMessage = null
                    positive.text = context.getString(R.string.team_integrations_push_sending)
                    rebuild()
                    scope.launch {
                        val res = service.pushStory(teamId, chosen!!.id, storyHash, noteDraft)
                        sending = false
                        positive.text = context.getString(R.string.team_integrations_push_send_action)
                        if (!dialog.isShowing) return@launch
                        if (res.ok && res.data != null) {
                            existingPushes = res.data.pushes.ifEmpty { listOfNotNull(res.data.push) + existingPushes }
                            noteDraft = ""
                            val ref = res.data.push?.externalId.orEmpty()
                            statusMessage =
                                if (ref.isNotBlank()) {
                                    context.getString(R.string.team_integrations_push_sent_ref, chosen.name, ref)
                                } else {
                                    context.getString(R.string.team_integrations_push_sent, chosen.name)
                                }
                            res.data.push?.let { onPushed?.invoke(it) }
                        } else {
                            val pushErr = res.data?.push?.error?.takeIf { it.isNotBlank() }
                            errorMessage = pushErr ?: res.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_menu_refused)
                        }
                        rebuild()
                    }
                }
            }
            dialog.show()

            scope.launch {
                if (loadingConnectors) {
                    val ovRes = service.getOverview(teamId)
                    loadingConnectors = false
                    if (ovRes.ok && ovRes.data != null) {
                        enabledConnectors = ovRes.data.connectors.filter { it.enabled }
                        selectedId = enabledConnectors.firstOrNull()?.id
                    } else {
                        errorMessage = ovRes.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_integrations_load_error)
                    }
                    if (dialog.isShowing) rebuild()
                }
                val pushesRes = service.getConnectorPushes(teamId, storyHash = storyHash)
                if (pushesRes.ok && pushesRes.data != null) {
                    existingPushes = pushesRes.data
                    if (dialog.isShowing) rebuild()
                }
            }
        }

        private fun renderPushRow(
            parent: ViewGroup,
            push: TeamConnectorPush,
            sheet: TeamSheetViews,
            colors: AiClassifierPalette.Colors,
            context: Context,
            onOpenUrl: (String) -> Unit,
        ) {
            val dp = { v: Int -> UIUtils.dp2px(context, v) }
            val locale = context.resources.configuration.locales[0]
            val box =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    background = sheet.rounded(colors.inputBackground, colors.cardBorder, 8)
                    setPadding(dp(10), dp(8), dp(10), dp(8))
                }
            val title = push.storyTitle.ifBlank { push.connectorName.ifBlank { push.storyHash } }
            val statusLabel =
                if (push.isOk) {
                    push.externalId.ifBlank { context.getString(R.string.team_integrations_connector_status_ok) }
                } else {
                    context.getString(R.string.team_integrations_connector_status_error)
                }
            val statusBadge =
                sheet.word(statusLabel, 11f, if (push.isOk) colors.focusText else colors.pausedText, bold = true).apply {
                    background =
                        if (push.isOk) {
                            sheet.rounded(colors.focusBackground, colors.matchBorder, 6)
                        } else {
                            sheet.rounded(colors.pausedBackground, colors.pausedBorder, 6)
                        }
                    setPadding(dp(8), dp(2), dp(8), dp(2))
                }
            box.addView(sheet.line(sheet.fill(title, 13f, bold = true), statusBadge))

            val metaParts =
                listOfNotNull(
                    push.connectorName.takeIf { it.isNotBlank() },
                    push.pushedBy?.takeIf { it.isNotBlank() }?.let { context.getString(R.string.team_integrations_pushes_by, it) },
                    push.createdAt?.let { TeamIntegrationsRules.formatUnixDateTime(it, locale) },
                )
            if (metaParts.isNotEmpty()) {
                box.addView(sheet.secondary(metaParts.joinToString("  ·  ")).apply { setPadding(0, dp(2), 0, 0) })
            }
            if (!push.isOk && push.error.isNotBlank()) {
                box.addView(sheet.error(push.error))
            }
            if (push.externalUrl.isNotBlank()) {
                val labelProvider = TeamIntegrationsRules.providerLabel(push.provider).ifBlank { push.connectorName }
                box.addView(
                    sheet.line(
                        sheet.action(
                            context.getString(R.string.team_integrations_pushes_open_external, labelProvider),
                            push.externalId.ifBlank { title },
                            true,
                        ) {
                            onOpenUrl(push.externalUrl)
                        },
                    ).apply { setPadding(0, dp(2), 0, 0) },
                )
            }
            parent.addView(
                box,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6)
                },
            )
        }
    }
}
