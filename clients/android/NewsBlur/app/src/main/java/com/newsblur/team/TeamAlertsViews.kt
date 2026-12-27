package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.widget.SwitchCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import java.util.Locale
import java.util.TimeZone

/**
 * TeamAlertsViews.kt: Step 19 (Alerts and delivery) Android UI sections and dialogs for the team
 * dialog's Notifications tab (TeamNotifyViews.kt, TeamChannelViews.kt) and personal quiet hours
 * dialog helper for TeamNotifyYoursViews.kt. Covers:
 *  - Keyword & spike alerts list + add/edit/delete dialog
 *  - Quiet hours (team-wide and personal) with start/end time, timezone picker, and bypass note
 *  - Alert settings (duplicate story collapsing, broken feed alerts + channels, active outages)
 *  - Provider channel connect dialog (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list)
 *  - Channel delivery log (last 50 deliveries) with manual Replay
 * All colors route through AiClassifierPalette.Colors (light, sepia/Sapia, dark, black) via TeamSheetViews.
 */
class TeamAlertsViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private var loadJob: Job? = null
    private var loading = false

    var quietHours: TeamQuietHoursPayload? = null
        private set
    var alertSettings: TeamAlertSettings? = null
        private set
    var keywordAlerts: List<TeamKeywordAlert>? = null
        private set

    // TeamAlertsViews.kt: quiet hours drafts kept across activity.render() redraws.
    private var teamQuietStartDraft: String? = null
    private var teamQuietEndDraft: String? = null
    private var teamQuietTzDraft: String? = null
    private var personalQuietStartDraft: String? = null
    private var personalQuietEndDraft: String? = null
    private var personalQuietTzDraft: String? = null

    private var quietSavingTeam = false
    private var quietSavingPersonal = false
    private var quietErrorTeam: String? = null
    private var quietErrorPersonal: String? = null

    private var settingsSaving = false
    private var settingsError: String? = null

    private var keywordSaving = false
    private var keywordError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun isTeamActive(): Boolean = activity.team?.isActive == true

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        loading = false
        quietHours = null
        alertSettings = null
        keywordAlerts = null
        teamQuietStartDraft = null
        teamQuietEndDraft = null
        teamQuietTzDraft = null
        personalQuietStartDraft = null
        personalQuietEndDraft = null
        personalQuietTzDraft = null
        quietSavingTeam = false
        quietSavingPersonal = false
        quietErrorTeam = null
        quietErrorPersonal = null
        settingsSaving = false
        settingsError = null
        keywordSaving = false
        keywordError = null
    }

    /** Loads quiet hours, alert settings, and keyword/spike alerts in parallel for the active team. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadJob =
            activity.lifecycleScope.launch {
                val quietDeferred = async { activity.send(TeamAlertRequests.getQuietHours(teamId)) }
                val settingsDeferred = async { activity.send(TeamAlertRequests.getAlertSettings(teamId)) }
                val keywordsDeferred = async { activity.send(TeamAlertRequests.listKeywordAlerts(teamId)) }

                val quietAns = quietDeferred.await()
                val settingsAns = settingsDeferred.await()
                val keywordsAns = keywordsDeferred.await()
                loading = false
                if (activity.team?.id != teamId) return@launch

                if (quietAns.ok) {
                    TeamQuietHoursPayload.from(quietAns.body)?.let { loaded ->
                        quietHours = loaded
                        syncQuietDrafts(loaded)
                    }
                }
                if (settingsAns.ok) {
                    TeamAlertSettings.from(settingsAns.body)?.let { alertSettings = it }
                }
                if (keywordsAns.ok) {
                    keywordAlerts = TeamKeywordAlert.listFrom(keywordsAns.body)
                }
                activity.render()
            }
    }

    private fun syncQuietDrafts(payload: TeamQuietHoursPayload) {
        val defaultTz = TimeZone.getDefault().id
        if (!quietSavingTeam) {
            teamQuietStartDraft = payload.team?.let { TeamAlertRules.formatMinute(it.startMinute) } ?: "22:00"
            teamQuietEndDraft = payload.team?.let { TeamAlertRules.formatMinute(it.endMinute) } ?: "07:00"
            teamQuietTzDraft = payload.team?.timezone ?: defaultTz
        }
        if (!quietSavingPersonal) {
            personalQuietStartDraft = payload.personal?.let { TeamAlertRules.formatMinute(it.startMinute) } ?: "22:00"
            personalQuietEndDraft = payload.personal?.let { TeamAlertRules.formatMinute(it.endMinute) } ?: "07:00"
            personalQuietTzDraft = payload.personal?.timezone ?: defaultTz
        }
    }

    // ===== Keyword & Spike Alerts Section =====

    fun renderKeywordAlertsSection(content: LinearLayout) {
        val alerts = keywordAlerts
        val group = views.group(content, string(R.string.team_alerts_keyword_group))
        val editable = isTeamActive()
        if (alerts == null) {
            if (loading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            } else {
                group.addView(views.secondary(string(R.string.team_alerts_keyword_empty)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
        } else if (alerts.isEmpty()) {
            val row = views.row(group, null)
            row.addView(views.secondary(string(R.string.team_alerts_keyword_empty)))
        } else {
            for (alert in alerts) {
                val row = views.row(group, null)
                val headerPieces = mutableListOf<View>(views.fill(alert.name, 15f, bold = true))
                if (alert.isSpike) {
                    headerPieces += badge(string(R.string.team_alerts_keyword_spike_badge), colors.focusBackground, colors.accent, colors.focusText)
                }
                if (!alert.enabled) {
                    headerPieces += badge(string(R.string.team_alerts_keyword_paused_badge), colors.neutralBackground, colors.cardBorder, colors.neutralText)
                }
                row.addView(views.line(*headerPieces.toTypedArray()))
                row.addView(views.secondary(TeamAlertRules.keywordAlertSummary(alert)).apply { setPadding(0, dp(2), 0, dp(4)) })
                if (editable) {
                    views.buttons(
                        row,
                        views.button(string(R.string.team_alerts_keyword_edit), enabled = !keywordSaving) {
                            showKeywordAlertDialog(alert)
                        },
                        views.button(string(R.string.team_remove), enabled = !keywordSaving) {
                            confirmDeleteKeywordAlert(alert)
                        },
                    )
                }
            }
        }
        keywordError?.let { group.addView(views.error(it)) }
        if (editable) {
            val foot = views.row(group, null)
            views.buttons(
                foot,
                views.button(string(R.string.team_alerts_keyword_add), TeamSheetViews.Kind.MAIN, enabled = !keywordSaving) {
                    showKeywordAlertDialog(null)
                },
            )
        }
    }

    private fun confirmDeleteKeywordAlert(alert: TeamKeywordAlert) {
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_alerts_keyword_delete)
            .setMessage(string(R.string.team_alerts_keyword_delete_confirm, alert.name))
            .setPositiveButton(R.string.team_remove) { _, _ -> deleteKeywordAlert(alert.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun deleteKeywordAlert(alertId: Long) {
        val teamId = activity.team?.id ?: return
        keywordSaving = true
        keywordError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamAlertRequests.deleteKeywordAlert(teamId, alertId))
            keywordSaving = false
            if (answer.ok) {
                keywordAlerts = TeamKeywordAlert.listFrom(answer.body)
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                keywordError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    fun showKeywordAlertDialog(existing: TeamKeywordAlert?) {
        val teamId = activity.team?.id ?: return
        activity.loadFoldersIfNeeded()
        val defaultTz = TimeZone.getDefault().id
        val initial = existing?.toDraft() ?: TeamKeywordAlertDraft()

        var nameText = initial.name
        var queryText = initial.query
        var isRegex = initial.isRegex
        var enabled = initial.enabled
        var matchFields = initial.matchFields.toMutableSet()
        var folderId = initial.folderId
        var spikeEnabled = initial.spikeCount != null
        var spikeCountText = (initial.spikeCount ?: 5).toString()
        var spikeWindowText = (initial.spikeWindowMinutes ?: 60).toString()
        var spikeCooldownText = initial.spikeCooldownMinutes.toString()
        var audience = initial.audience
        var chosenUsers = initial.userIds.toMutableSet()
        var phone = initial.phone
        var browser = initial.browser
        var email = initial.email
        var channelIds = initial.channelIds.toMutableSet()
        var activeEnabled = initial.activeSchedule != null
        var activeDays = initial.activeSchedule?.days ?: TeamAlertRules.WEEKDAYS_MASK
        var activeStartText = initial.activeSchedule?.let { TeamAlertRules.formatMinute(it.startMinute) } ?: "09:00"
        var activeEndText = initial.activeSchedule?.let { TeamAlertRules.formatMinute(it.endMinute) } ?: "17:00"
        var activeTz = initial.activeSchedule?.timezone ?: defaultTz
        var dialogError: String? = null
        var saving = false

        val container =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(18), dp(12), dp(18), dp(12))
            }
        val scroll =
            ScrollView(activity).apply {
                setBackgroundColor(colors.cardBackground)
                addView(container)
            }

        val members = activity.team?.members.orEmpty()
        val folders = activity.folderListing()?.folders.orEmpty().filter { it.id != null }
        val teamChannels = activity.notify.channels?.shown.orEmpty()

        lateinit var rebuild: () -> Unit
        rebuild = {
            container.removeAllViews()
            container.addView(views.text(string(R.string.team_alerts_keyword_name_label), 13f, colors.textSecondary, bold = true))
            container.addView(views.input(nameText, R.string.team_alerts_keyword_name_hint) { nameText = it }.apply { isEnabled = !saving })

            container.addView(views.text(string(R.string.team_alerts_keyword_query_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            container.addView(
                views.input(queryText, R.string.team_alerts_keyword_query_hint) { queryText = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                },
            )
            container.addView(
                themedSwitch(activity, views, string(R.string.team_alerts_keyword_regex_switch), isRegex, !saving) { checked ->
                    isRegex = checked
                },
            )
            container.addView(
                themedSwitch(activity, views, string(R.string.team_alerts_keyword_enabled_switch), enabled, !saving) { checked ->
                    enabled = checked
                },
            )

            // Match fields
            container.addView(views.text(string(R.string.team_alerts_keyword_fields_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            val fieldItems =
                listOf(
                    "title" to R.string.team_alerts_field_title,
                    "text" to R.string.team_alerts_field_text,
                    "tags" to R.string.team_alerts_field_tags,
                    "author" to R.string.team_alerts_field_author,
                ).map { (key, labelRes) ->
                    TeamSheetViews.ChipItem(string(labelRes), key in matchFields, !saving) { checked ->
                        if (checked) matchFields += key else matchFields -= key
                    }
                }
            views.chips(container, fieldItems, activity.dark)

            // Folder scope picker
            container.addView(views.text(string(R.string.team_alerts_keyword_folder_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            val currentFolderLabel =
                if (folderId == null) {
                    string(R.string.team_alerts_keyword_all_folders)
                } else {
                    folders.firstOrNull { it.id == folderId }?.title?.takeIf { it.isNotBlank() }
                        ?: existing?.folderTitle?.takeIf { it.isNotBlank() }
                        ?: string(R.string.team_notify_top_folder)
                }
            views.buttons(
                container,
                views.picker(currentFolderLabel, enabled = !saving) {
                    val options: List<Pair<Long?, String>> =
                        listOf(null to string(R.string.team_alerts_keyword_all_folders)) +
                            folders.map { f ->
                                val title = if (f.root || f.title.isBlank()) string(R.string.team_notify_top_folder) else f.title
                                f.id to title
                            }
                    val labels = options.map { it.second }.toTypedArray()
                    val selectedIdx = options.indexOfFirst { it.first == folderId }.coerceAtLeast(0)
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_alerts_keyword_folder_label)
                        .setSingleChoiceItems(labels, selectedIdx) { pickerDialog, which ->
                            pickerDialog.dismiss()
                            folderId = options[which].first
                            rebuild()
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
            )

            // Spike threshold section
            container.addView(
                themedSwitch(activity, views, string(R.string.team_alerts_keyword_spike_switch), spikeEnabled, !saving) { checked ->
                    spikeEnabled = checked
                    rebuild()
                }.apply { setPadding(0, dp(8), 0, 0) },
            )
            if (spikeEnabled) {
                container.addView(views.text(string(R.string.team_alerts_keyword_spike_count_hint), 12f, colors.textSecondary))
                container.addView(views.input(spikeCountText, R.string.team_alerts_keyword_spike_count_hint, numeric = true) { spikeCountText = it }.apply { isEnabled = !saving })
                container.addView(views.text(string(R.string.team_alerts_keyword_spike_window_hint), 12f, colors.textSecondary).apply { setPadding(0, dp(4), 0, 0) })
                container.addView(views.input(spikeWindowText, R.string.team_alerts_keyword_spike_window_hint, numeric = true) { spikeWindowText = it }.apply { isEnabled = !saving })
                container.addView(views.text(string(R.string.team_alerts_keyword_spike_cooldown_hint), 12f, colors.textSecondary).apply { setPadding(0, dp(4), 0, 0) })
                container.addView(views.input(spikeCooldownText, R.string.team_alerts_keyword_spike_cooldown_hint, numeric = true) { spikeCooldownText = it }.apply { isEnabled = !saving })
            }

            // Audience
            container.addView(views.text(string(R.string.team_alerts_keyword_audience_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            val audienceOptions =
                listOf(
                    "everyone" to R.string.team_alerts_audience_everyone,
                    "assigned" to R.string.team_alerts_audience_assigned,
                    "on_duty" to R.string.team_alerts_audience_on_duty,
                    "chosen" to R.string.team_alerts_audience_chosen,
                    "none" to R.string.team_alerts_audience_none,
                )
            views.chips(
                container,
                audienceOptions.map { (wire, labelRes) ->
                    TeamSheetViews.ChipItem(string(labelRes), audience == wire, !saving) { checked ->
                        if (checked && audience != wire) {
                            audience = wire
                            rebuild()
                        }
                    }
                },
                activity.dark,
                single = true,
            )
            if (audience == "chosen" && members.isNotEmpty()) {
                views.chips(
                    container,
                    members.map { member ->
                        TeamSheetViews.ChipItem(member.username, member.userId in chosenUsers, !saving, face = member.username) { checked ->
                            if (checked) chosenUsers += member.userId else chosenUsers -= member.userId
                        }
                    },
                    activity.dark,
                )
            }
            if (audience != "none") {
                container.addView(views.text(string(R.string.team_alerts_keyword_ways_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                views.chips(
                    container,
                    listOf(
                        TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName(TeamNotifyRules.PHONE)), phone, !saving) { phone = it },
                        TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName(TeamNotifyRules.BROWSER)), browser, !saving) { browser = it },
                        TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName(TeamNotifyRules.EMAIL)), email, !saving) { email = it },
                    ),
                    activity.dark,
                )
            }

            // Team channels picker
            if (teamChannels.isNotEmpty()) {
                container.addView(views.text(string(R.string.team_alerts_keyword_channels_label), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                views.chips(
                    container,
                    teamChannels.map { ch ->
                        val note =
                            when {
                                ch.isCriticalChannel -> string(R.string.team_channels_bypasses_quiet_hours)
                                ch.awaitingVerification -> string(R.string.team_channels_awaiting_verification)
                                ch.paused -> string(R.string.team_rule_post_paused)
                                else -> null
                            }
                        TeamSheetViews.ChipItem(ch.title, ch.channelId in channelIds, !saving, note = note) { checked ->
                            if (checked) channelIds += ch.channelId else channelIds -= ch.channelId
                        }
                    },
                    activity.dark,
                )
            }

            // Active hours schedule
            container.addView(
                themedSwitch(activity, views, string(R.string.team_rule_active_hours_switch), activeEnabled, !saving) { checked ->
                    activeEnabled = checked
                    rebuild()
                }.apply { setPadding(0, dp(8), 0, 0) },
            )
            if (activeEnabled) {
                val locale = TeamScheduleRules.localeOf(activity)
                views.chips(
                    container,
                    TeamScheduleRules.DAYS_OF_WEEK.map { day ->
                        TeamSheetViews.ChipItem(TeamScheduleRules.shortDayName(day, locale), (activeDays and day.bit) != 0, !saving) { checked ->
                            activeDays = if (checked) (activeDays or day.bit) else (activeDays and day.bit.inv())
                        }
                    },
                    activity.dark,
                )
                container.addView(views.text(string(R.string.team_schedule_start_time), 12f, colors.textSecondary))
                container.addView(
                    views.input(activeStartText, R.string.team_schedule_start_time) { activeStartText = it }.apply {
                        inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                        isEnabled = !saving
                    },
                )
                container.addView(views.text(string(R.string.team_schedule_end_time), 12f, colors.textSecondary).apply { setPadding(0, dp(4), 0, 0) })
                container.addView(
                    views.input(activeEndText, R.string.team_schedule_end_time) { activeEndText = it }.apply {
                        inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                        isEnabled = !saving
                    },
                )
                val tzChoices = (listOf(defaultTz, activeTz) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
                views.buttons(
                    container,
                    views.picker(activeTz, enabled = !saving) {
                        val labels = tzChoices.toTypedArray()
                        MaterialAlertDialogBuilder(activity)
                            .setTitle(R.string.team_rule_active_hours_timezone)
                            .setSingleChoiceItems(labels, tzChoices.indexOf(activeTz).coerceAtLeast(0)) { tzDialog, which ->
                                tzDialog.dismiss()
                                activeTz = tzChoices[which]
                                rebuild()
                            }.setNegativeButton(R.string.team_cancel, null)
                            .show()
                    },
                )
            }

            dialogError?.let { container.addView(views.error(it)) }
        }

        rebuild()

        val builder =
            MaterialAlertDialogBuilder(activity)
                .setTitle(if (existing != null) R.string.team_alerts_keyword_edit_title else R.string.team_alerts_keyword_new_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
        if (existing != null) {
            builder.setNeutralButton(R.string.team_remove) { _, _ -> confirmDeleteKeywordAlert(existing) }
        }
        val dialog = builder.create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val activeSchedule =
                    if (activeEnabled) {
                        val sMin = TeamAlertRules.parseTime(activeStartText) ?: -1
                        val eMin = TeamAlertRules.parseTime(activeEndText) ?: -1
                        TeamActiveSchedule(activeDays, sMin, eMin, activeTz)
                    } else {
                        null
                    }
                val draft =
                    TeamKeywordAlertDraft(
                        alertId = existing?.id,
                        name = nameText,
                        query = queryText,
                        isRegex = isRegex,
                        matchFields = TeamAlertRules.MATCH_FIELDS.filter { it in matchFields },
                        folderId = folderId,
                        enabled = enabled,
                        spikeCount = if (spikeEnabled) (spikeCountText.trim().toIntOrNull() ?: -1) else null,
                        spikeWindowMinutes = if (spikeEnabled) (spikeWindowText.trim().toIntOrNull() ?: -1) else null,
                        spikeCooldownMinutes = if (spikeEnabled) (spikeCooldownText.trim().toIntOrNull() ?: -1) else 60,
                        audience = audience,
                        userIds = chosenUsers.sorted(),
                        phone = phone,
                        browser = browser,
                        email = email,
                        channelIds = channelIds.sorted(),
                        activeSchedule = activeSchedule,
                    )
                val check = TeamAlertRules.validateKeywordAlert(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamAlertRequests.saveKeywordAlert(teamId, draft))
                    saving = false
                    if (answer.ok) {
                        keywordAlerts = TeamKeywordAlert.listFrom(answer.body)
                        activity.showPill(string(R.string.team_saved))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    // ===== Quiet Hours Section (Team-wide + Personal) =====

    fun renderQuietHoursSection(content: LinearLayout) {
        val payload = quietHours
        val group = views.group(content, string(R.string.team_alerts_quiet_hours_group))
        group.addView(views.secondary(string(R.string.team_alerts_quiet_hours_bypass_note)).apply { setPadding(0, dp(4), 0, dp(2)) })
        if (payload == null) {
            if (loading) group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            return
        }
        val defaultTz = TimeZone.getDefault().id
        val teamEditable = payload.canEditTeam && isTeamActive()
        renderQuietWindowRow(
            group = group,
            title = string(R.string.team_alerts_quiet_hours_team_title),
            hint = string(R.string.team_alerts_quiet_hours_team_hint),
            saved = payload.team,
            startDraft = teamQuietStartDraft ?: "22:00",
            endDraft = teamQuietEndDraft ?: "07:00",
            tzDraft = teamQuietTzDraft ?: defaultTz,
            tagPrefix = "quiet_team",
            editable = teamEditable,
            saving = quietSavingTeam,
            error = quietErrorTeam,
            onStartChange = { teamQuietStartDraft = it },
            onEndChange = { teamQuietEndDraft = it },
            onTzChange = {
                teamQuietTzDraft = it
                activity.render()
            },
            onSave = { startText, endText, tz -> saveQuietHours(isTeam = true, startText = startText, endText = endText, tz = tz) },
            onClear = { clearQuietHours(isTeam = true) },
        )

        renderQuietWindowRow(
            group = group,
            title = string(R.string.team_alerts_quiet_hours_personal_title),
            hint = string(R.string.team_alerts_quiet_hours_personal_hint),
            saved = payload.personal,
            startDraft = personalQuietStartDraft ?: "22:00",
            endDraft = personalQuietEndDraft ?: "07:00",
            tzDraft = personalQuietTzDraft ?: defaultTz,
            tagPrefix = "quiet_personal",
            editable = isTeamActive(),
            saving = quietSavingPersonal,
            error = quietErrorPersonal,
            onStartChange = { personalQuietStartDraft = it },
            onEndChange = { personalQuietEndDraft = it },
            onTzChange = {
                personalQuietTzDraft = it
                activity.render()
            },
            onSave = { startText, endText, tz -> saveQuietHours(isTeam = false, startText = startText, endText = endText, tz = tz) },
            onClear = { clearQuietHours(isTeam = false) },
        )
    }

    private fun renderQuietWindowRow(
        group: LinearLayout,
        title: String,
        hint: String,
        saved: TeamQuietHoursWindow?,
        startDraft: String,
        endDraft: String,
        tzDraft: String,
        tagPrefix: String,
        editable: Boolean,
        saving: Boolean,
        error: String?,
        onStartChange: (String) -> Unit,
        onEndChange: (String) -> Unit,
        onTzChange: (String) -> Unit,
        onSave: (String, String, String) -> Unit,
        onClear: () -> Unit,
    ) {
        val row = views.row(group, title, hint)
        val summary = TeamAlertRules.quietHoursSummary(saved) ?: string(R.string.team_alerts_quiet_hours_off)
        row.addView(
            views.text(
                summary,
                14f,
                if (saved != null) colors.accent else colors.textSecondary,
                bold = saved != null,
            ).apply { setPadding(0, dp(2), 0, dp(4)) },
        )
        if (!editable) return

        val defaultTz = TimeZone.getDefault().id
        row.addView(views.text(string(R.string.team_schedule_start_time), 12f, colors.textSecondary))
        row.addView(
            views.input(startDraft, R.string.team_schedule_start_time, onChange = onStartChange).apply {
                tag = "${tagPrefix}_start"
                inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                isEnabled = !saving
            },
        )
        row.addView(views.text(string(R.string.team_schedule_end_time), 12f, colors.textSecondary).apply { setPadding(0, dp(4), 0, 0) })
        row.addView(
            views.input(endDraft, R.string.team_schedule_end_time, onChange = onEndChange).apply {
                tag = "${tagPrefix}_end"
                inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                isEnabled = !saving
            },
        )
        val tzChoices = (listOf(defaultTz, tzDraft) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
        views.buttons(
            row,
            views.picker(tzDraft, enabled = !saving) {
                val labels = tzChoices.toTypedArray()
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_rule_active_hours_timezone)
                    .setSingleChoiceItems(labels, tzChoices.indexOf(tzDraft).coerceAtLeast(0)) { dialog, which ->
                        dialog.dismiss()
                        onTzChange(tzChoices[which])
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            },
        )
        val buttons = mutableListOf<View>()
        buttons +=
            views.button(string(if (saving) R.string.team_saving else R.string.team_alerts_quiet_hours_save), TeamSheetViews.Kind.MAIN, enabled = !saving) {
                val latestStart = if (tagPrefix == "quiet_team") (teamQuietStartDraft ?: startDraft) else (personalQuietStartDraft ?: startDraft)
                val latestEnd = if (tagPrefix == "quiet_team") (teamQuietEndDraft ?: endDraft) else (personalQuietEndDraft ?: endDraft)
                val latestTz = if (tagPrefix == "quiet_team") (teamQuietTzDraft ?: tzDraft) else (personalQuietTzDraft ?: tzDraft)
                onSave(latestStart, latestEnd, latestTz)
            }
        if (saved != null) {
            buttons += views.button(string(R.string.team_alerts_quiet_hours_clear), enabled = !saving, onClick = onClear)
        }
        views.buttons(row, *buttons.toTypedArray())
        error?.let { row.addView(views.error(it)) }
    }

    private fun saveQuietHours(
        isTeam: Boolean,
        startText: String,
        endText: String,
        tz: String,
    ) {
        val teamId = activity.team?.id ?: return
        val startMin = TeamAlertRules.parseTime(startText)
        val endMin = TeamAlertRules.parseTime(endText)
        val check = TeamAlertRules.validateWindow(startMin, endMin, tz)
        if (!check.ok && check.error != null) {
            if (isTeam) quietErrorTeam = string(check.error.messageRes) else quietErrorPersonal = string(check.error.messageRes)
            activity.render()
            return
        }
        if (isTeam) {
            quietSavingTeam = true
            quietErrorTeam = null
        } else {
            quietSavingPersonal = true
            quietErrorPersonal = null
        }
        activity.render()
        val request =
            if (isTeam) {
                TeamAlertRequests.saveTeamQuietHours(teamId, startMin, endMin, tz)
            } else {
                TeamAlertRequests.savePersonalQuietHours(teamId, startMin, endMin, tz)
            }
        activity.lifecycleScope.launch {
            val answer = activity.send(request)
            if (isTeam) quietSavingTeam = false else quietSavingPersonal = false
            if (answer.ok) {
                TeamQuietHoursPayload.from(answer.body)?.let { updated ->
                    quietHours = updated
                    syncQuietDrafts(updated)
                }
                activity.showPill(string(R.string.team_saved))
                if (isTeam) activity.markActivityStale()
            } else {
                val msg = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                if (isTeam) quietErrorTeam = msg else quietErrorPersonal = msg
            }
            activity.render()
        }
    }

    private fun clearQuietHours(isTeam: Boolean) {
        val teamId = activity.team?.id ?: return
        if (isTeam) {
            quietSavingTeam = true
            quietErrorTeam = null
        } else {
            quietSavingPersonal = true
            quietErrorPersonal = null
        }
        activity.render()
        val request =
            if (isTeam) {
                TeamAlertRequests.saveTeamQuietHours(teamId, null, null, null)
            } else {
                TeamAlertRequests.savePersonalQuietHours(teamId, null, null, null)
            }
        activity.lifecycleScope.launch {
            val answer = activity.send(request)
            if (isTeam) quietSavingTeam = false else quietSavingPersonal = false
            if (answer.ok) {
                TeamQuietHoursPayload.from(answer.body)?.let { updated ->
                    quietHours = updated
                    syncQuietDrafts(updated)
                }
                activity.showPill(string(R.string.team_saved))
                if (isTeam) activity.markActivityStale()
            } else {
                val msg = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                if (isTeam) quietErrorTeam = msg else quietErrorPersonal = msg
            }
            activity.render()
        }
    }

    // ===== Alert Settings Section (Duplicate Collapsing + Broken Feed Alerts) =====

    fun renderAlertSettingsSection(content: LinearLayout) {
        val settings = alertSettings
        val group = views.group(content, string(R.string.team_alerts_settings_group))
        if (settings == null) {
            if (loading) group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            return
        }
        val editable = settings.canEdit && isTeamActive()

        val dedupRow = views.row(group, string(R.string.team_alerts_dedup_title), string(R.string.team_alerts_dedup_hint))
        dedupRow.addView(
            themedSwitch(activity, views, string(R.string.team_alerts_dedup_switch), settings.dedupAlerts, editable && !settingsSaving) { checked ->
                if (checked != settings.dedupAlerts) saveAlertSettings(dedupAlerts = checked)
            },
        )

        val brokenRow = views.row(group, string(R.string.team_alerts_broken_feeds_title), string(R.string.team_alerts_broken_feeds_hint))
        brokenRow.addView(
            themedSwitch(activity, views, string(R.string.team_alerts_broken_feeds_switch), settings.brokenFeedAlerts, editable && !settingsSaving) { checked ->
                if (checked != settings.brokenFeedAlerts) saveAlertSettings(brokenFeedAlerts = checked)
            },
        )

        val channels = activity.notify.channels?.shown.orEmpty()
        if (settings.brokenFeedAlerts && channels.isNotEmpty()) {
            brokenRow.addView(views.text(string(R.string.team_alerts_broken_feeds_channels_title), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
            views.chips(
                brokenRow,
                channels.map { ch ->
                    val on = ch.channelId in settings.brokenFeedChannelIds
                    TeamSheetViews.ChipItem(ch.title, on, editable && !settingsSaving) { checked ->
                        val next =
                            if (checked) {
                                (settings.brokenFeedChannelIds + ch.channelId).distinct().sorted()
                            } else {
                                settings.brokenFeedChannelIds.filter { it != ch.channelId }
                            }
                        saveAlertSettings(brokenFeedChannelIds = next)
                    }
                },
                activity.dark,
            )
        }

        val outagesRow = views.row(group, string(R.string.team_alerts_broken_feeds_active_title))
        if (settings.brokenFeeds.isEmpty()) {
            outagesRow.addView(views.secondary(string(R.string.team_alerts_broken_feeds_healthy)))
        } else {
            for (item in settings.brokenFeeds) {
                val silent = item.reason == "silent"
                val box =
                    LinearLayout(activity).apply {
                        orientation = LinearLayout.VERTICAL
                        background =
                            if (silent) {
                                views.rounded(colors.warningBackground, colors.warningBorder, 8)
                            } else {
                                views.rounded(colors.pausedBackground, colors.pausedBorder, 8)
                            }
                        setPadding(dp(10), dp(8), dp(10), dp(8))
                    }
                box.addView(views.text(item.feedTitle, 14f, if (silent) colors.warningText else colors.pausedText, bold = true))
                box.addView(views.text(TeamAlertRules.brokenFeedSummary(item), 13f, colors.textPrimary).apply { setPadding(0, dp(2), 0, 0) })
                outagesRow.addView(
                    box,
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(6)
                    },
                )
            }
        }

        settingsError?.let { group.addView(views.error(it)) }
    }

    private fun saveAlertSettings(
        dedupAlerts: Boolean? = null,
        brokenFeedAlerts: Boolean? = null,
        brokenFeedChannelIds: List<Long>? = null,
    ) {
        val teamId = activity.team?.id ?: return
        settingsSaving = true
        settingsError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamAlertRequests.saveAlertSettings(teamId, dedupAlerts, brokenFeedAlerts, brokenFeedChannelIds))
            settingsSaving = false
            if (answer.ok) {
                TeamAlertSettings.from(answer.body)?.let { alertSettings = it }
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                settingsError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== Provider Channel Connect Dialog =====

    fun showConnectProviderDialog(initialKind: TeamAlertProviderKind = TeamAlertProviderKind.DISCORD) {
        val teamId = activity.team?.id ?: return
        var kind = initialKind
        var nameText = ""
        var addressText = ""
        var botTokenText = ""
        var chatIdText = ""
        var routingKeyText = ""
        var severity = "error"
        var apiKeyText = ""
        var region = "us"
        var priority = "P2"
        var emailText = ""
        var dialogError: String? = null
        var connecting = false

        val container =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(18), dp(12), dp(18), dp(12))
            }
        val scroll =
            ScrollView(activity).apply {
                setBackgroundColor(colors.cardBackground)
                addView(container)
            }

        lateinit var rebuild: () -> Unit
        rebuild = {
            container.removeAllViews()
            val meta = TeamAlertRules.providerMetadata(kind)

            container.addView(views.text(string(R.string.team_alerts_provider_choose_label), 13f, colors.textSecondary, bold = true))
            views.chips(
                container,
                TeamAlertProviderKind.entries.map { entry ->
                    val entryMeta = TeamAlertRules.providerMetadata(entry)
                    TeamSheetViews.ChipItem(string(entryMeta.labelRes), entry == kind, !connecting) { checked ->
                        if (checked && kind != entry) {
                            kind = entry
                            dialogError = null
                            rebuild()
                        }
                    }
                },
                activity.dark,
                single = true,
            )

            container.addView(views.secondary(string(meta.descriptionRes)).apply { setPadding(0, dp(4), 0, dp(4)) })
            if (meta.bypassesQuietHours) {
                container.addView(
                    badge(string(R.string.team_channels_bypasses_quiet_hours), colors.warningBackground, colors.warningBorder, colors.warningText).apply {
                        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                            bottomMargin = dp(6)
                        }
                    },
                )
            }
            meta.verificationNoteRes?.let { noteRes ->
                views.notice(container, null, string(noteRes), warning = false)
            }

            container.addView(views.text(string(R.string.team_channels_name), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            container.addView(views.input(nameText, R.string.team_alerts_provider_name_hint) { nameText = it }.apply { isEnabled = !connecting })

            val uriInputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            val secretInputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS

            when (kind) {
                TeamAlertProviderKind.DISCORD -> {
                    container.addView(views.text(string(R.string.team_channels_address), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(addressText, R.string.team_alerts_provider_discord_url_hint) { addressText = it }.apply {
                            inputType = uriInputType
                            isEnabled = !connecting
                        },
                    )
                }
                TeamAlertProviderKind.GOOGLE_CHAT -> {
                    container.addView(views.text(string(R.string.team_channels_address), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(addressText, R.string.team_alerts_provider_google_chat_url_hint) { addressText = it }.apply {
                            inputType = uriInputType
                            isEnabled = !connecting
                        },
                    )
                }
                TeamAlertProviderKind.TELEGRAM -> {
                    container.addView(views.text(string(R.string.team_alerts_provider_telegram_token_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(botTokenText, R.string.team_alerts_provider_telegram_token_hint) { botTokenText = it }.apply {
                            inputType = secretInputType
                            isEnabled = !connecting
                        },
                    )
                    container.addView(views.text(string(R.string.team_alerts_provider_telegram_chat_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(chatIdText, R.string.team_alerts_provider_telegram_chat_hint) { chatIdText = it }.apply {
                            inputType = secretInputType
                            isEnabled = !connecting
                        },
                    )
                }
                TeamAlertProviderKind.PAGERDUTY -> {
                    container.addView(views.text(string(R.string.team_alerts_provider_pagerduty_key_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(routingKeyText, R.string.team_alerts_provider_pagerduty_key_hint) { routingKeyText = it }.apply {
                            inputType = secretInputType
                            isEnabled = !connecting
                        },
                    )
                    container.addView(views.text(string(R.string.team_alerts_provider_pagerduty_severity), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    views.chips(
                        container,
                        TeamAlertRules.PAGERDUTY_SEVERITIES.map { sev ->
                            TeamSheetViews.ChipItem(sev.replaceFirstChar { it.uppercase(Locale.US) }, severity == sev, !connecting) { checked ->
                                if (checked) severity = sev
                            }
                        },
                        activity.dark,
                        single = true,
                    )
                }
                TeamAlertProviderKind.OPSGENIE -> {
                    container.addView(views.text(string(R.string.team_alerts_provider_opsgenie_key_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(apiKeyText, R.string.team_alerts_provider_opsgenie_key_hint) { apiKeyText = it }.apply {
                            inputType = secretInputType
                            isEnabled = !connecting
                        },
                    )
                    container.addView(views.text(string(R.string.team_alerts_provider_opsgenie_region), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    views.chips(
                        container,
                        TeamAlertRules.OPSGENIE_REGIONS.map { reg ->
                            TeamSheetViews.ChipItem(reg.uppercase(Locale.US), region == reg, !connecting) { checked ->
                                if (checked) region = reg
                            }
                        },
                        activity.dark,
                        single = true,
                    )
                    container.addView(views.text(string(R.string.team_alerts_provider_opsgenie_priority), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    views.chips(
                        container,
                        TeamAlertRules.OPSGENIE_PRIORITIES.map { prio ->
                            TeamSheetViews.ChipItem(prio, priority == prio, !connecting) { checked ->
                                if (checked) priority = prio
                            }
                        },
                        activity.dark,
                        single = true,
                    )
                }
                TeamAlertProviderKind.EMAIL_LIST -> {
                    container.addView(views.text(string(R.string.team_alerts_provider_email_list_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                    container.addView(
                        views.input(emailText, R.string.team_alerts_provider_email_list_hint) { emailText = it }.apply {
                            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
                            isEnabled = !connecting
                        },
                    )
                }
            }

            dialogError?.let { container.addView(views.error(it)) }
        }

        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_alerts_provider_connect_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_alerts_provider_connect_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (connecting) return@setOnClickListener
                val credentials: TeamProviderCredentials =
                    when (kind) {
                        TeamAlertProviderKind.DISCORD -> TeamProviderCredentials.Discord(addressText)
                        TeamAlertProviderKind.GOOGLE_CHAT -> TeamProviderCredentials.GoogleChat(addressText)
                        TeamAlertProviderKind.TELEGRAM -> TeamProviderCredentials.Telegram(botTokenText, chatIdText)
                        TeamAlertProviderKind.PAGERDUTY -> TeamProviderCredentials.PagerDuty(routingKeyText, severity)
                        TeamAlertProviderKind.OPSGENIE -> TeamProviderCredentials.Opsgenie(apiKeyText, region, priority)
                        TeamAlertProviderKind.EMAIL_LIST -> TeamProviderCredentials.EmailList(emailText)
                    }
                val check = TeamAlertRules.validateProviderCredentials(nameText, credentials)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                connecting = true
                dialogError = null
                rebuild()
                activity.notify.channelChangeSent()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamAlertRequests.connectProvider(teamId, nameText, credentials))
                    connecting = false
                    val fresh = TeamChannelList.from(answer)
                    activity.notify.channelChangeAnswered(fresh)
                    if (fresh != null) {
                        activity.channels.closeSheet()
                        activity.showPill(string(R.string.team_channels_connected_pill))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    // ===== Channel Delivery Log Dialog =====

    fun showDeliveryLogDialog(
        channel: TeamChannel,
        canReplayAction: Boolean,
    ) {
        val teamId = activity.team?.id ?: return
        var deliveries: List<TeamChannelDelivery>? = null
        var loadingLog = true
        var logError: String? = null
        var replayingId: Long? = null

        val container =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(16), dp(10), dp(16), dp(10))
            }
        val scroll =
            ScrollView(activity).apply {
                setBackgroundColor(colors.cardBackground)
                addView(container)
            }

        lateinit var rebuild: () -> Unit
        lateinit var fetchLog: () -> Unit

        fun replayRow(row: TeamChannelDelivery) {
            if (replayingId != null) return
            replayingId = row.id
            logError = null
            rebuild()
            activity.lifecycleScope.launch {
                val answer = activity.send(TeamAlertRequests.replayDelivery(teamId, channel.channelId, row.id))
                replayingId = null
                if (answer.ok) {
                    deliveries = TeamChannelDelivery.listFrom(answer.body)
                    activity.showPill(string(R.string.team_alerts_delivery_replayed))
                    activity.render()
                } else {
                    logError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                rebuild()
            }
        }

        rebuild = {
            container.removeAllViews()
            logError?.let { container.addView(views.error(it)) }
            val rows = deliveries
            when {
                loadingLog && rows == null -> container.addView(views.secondary(string(R.string.team_loading)))
                rows.isNullOrEmpty() -> container.addView(views.secondary(string(R.string.team_alerts_delivery_log_empty)))
                else -> {
                    for (row in rows) {
                        val card =
                            LinearLayout(activity).apply {
                                orientation = LinearLayout.VERTICAL
                                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                                setPadding(dp(10), dp(8), dp(10), dp(8))
                            }
                        val status = TeamAlertRules.deliveryStatus(row)
                        val (bg, border, fg) =
                            when (status.tone) {
                                Tone.GOOD -> Triple(colors.matchBackground, colors.matchBorder, colors.matchText)
                                Tone.WAIT -> Triple(colors.warningBackground, colors.warningBorder, colors.warningText)
                                else -> Triple(colors.pausedBackground, colors.pausedBorder, colors.pausedText)
                            }
                        val statusBadge = badge(string(status.labelRes), bg, border, fg)
                        val metaParts =
                            listOfNotNull(
                                row.event.takeIf { it.isNotBlank() },
                                status.httpText,
                                status.durationText,
                            ).joinToString(" · ")
                        card.addView(views.line(statusBadge, views.fill(metaParts, 12f, colors.textSecondary)))
                        if (row.summary.isNotBlank()) {
                            card.addView(views.text(row.summary, 14f).apply { setPadding(0, dp(4), 0, 0) })
                        }
                        row.at?.let { ts ->
                            card.addView(views.secondary(views.moment(ts * 1000L)).apply { setPadding(0, dp(2), 0, 0) })
                        }
                        if (row.canReplay && canReplayAction && isTeamActive()) {
                            val busyThis = replayingId == row.id
                            views.buttons(
                                card,
                                views.button(
                                    string(if (busyThis) R.string.team_alerts_delivery_replaying else R.string.team_alerts_delivery_replay),
                                    enabled = replayingId == null,
                                ) { replayRow(row) },
                            )
                        }
                        container.addView(
                            card,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                topMargin = dp(8)
                            },
                        )
                    }
                }
            }
        }

        fetchLog = {
            loadingLog = true
            logError = null
            rebuild()
            activity.lifecycleScope.launch {
                val answer = activity.send(TeamAlertRequests.listDeliveries(teamId, channel.channelId))
                loadingLog = false
                if (answer.ok) {
                    deliveries = TeamChannelDelivery.listFrom(answer.body)
                } else {
                    logError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                rebuild()
            }
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_alerts_delivery_log_title, channel.title))
                .setView(scroll)
                .setPositiveButton(R.string.team_alerts_close, null)
                .setNeutralButton(R.string.team_alerts_delivery_log_refresh, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener { fetchLog() }
            fetchLog()
        }
        dialog.show()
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
        /** Shared themed SwitchCompat helper routing all colors through AiClassifierPalette.Colors. */
        fun themedSwitch(
            context: Context,
            views: TeamSheetViews,
            label: CharSequence,
            checked: Boolean,
            enabled: Boolean,
            onToggle: (Boolean) -> Unit,
        ): SwitchCompat {
            val colors = views.colors
            return SwitchCompat(context).apply {
                text = label
                setTextColor(colors.textPrimary)
                isChecked = checked
                isEnabled = enabled
                val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
                thumbTintList = ColorStateList(states, intArrayOf(colors.accent, colors.textSecondary))
                trackTintList = ColorStateList(states, intArrayOf(colors.focusBackground, colors.cardBorder))
                setOnCheckedChangeListener { _, isChecked -> onToggle(isChecked) }
            }
        }

        /** Reusable themed dialog for editing Personal quiet hours from TeamNotifyYoursViews.kt. */
        fun showQuietHoursDialog(
            context: Context,
            views: TeamSheetViews,
            title: String,
            current: TeamQuietHoursWindow?,
            onSave: (Int, Int, String) -> Unit,
            onClear: () -> Unit,
        ) {
            val colors = views.colors
            val dp = { v: Int -> UIUtils.dp2px(context, v) }
            val defaultTz = TimeZone.getDefault().id
            var startText = current?.let { TeamAlertRules.formatMinute(it.startMinute) } ?: "22:00"
            var endText = current?.let { TeamAlertRules.formatMinute(it.endMinute) } ?: "07:00"
            var tz = current?.timezone ?: defaultTz
            var errorText: String? = null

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

            lateinit var rebuild: () -> Unit
            rebuild = {
                body.removeAllViews()
                body.addView(views.secondary(context.getString(R.string.team_alerts_quiet_hours_bypass_note)))
                body.addView(views.text(context.getString(R.string.team_schedule_start_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                body.addView(
                    views.input(startText, R.string.team_schedule_start_time) { startText = it }.apply {
                        inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                    },
                )
                body.addView(views.text(context.getString(R.string.team_schedule_end_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                body.addView(
                    views.input(endText, R.string.team_schedule_end_time) { endText = it }.apply {
                        inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                    },
                )
                body.addView(views.text(context.getString(R.string.team_rule_active_hours_timezone), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
                val tzChoices = (listOf(defaultTz, tz) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
                views.buttons(
                    body,
                    views.picker(tz, enabled = true) {
                        val labels = tzChoices.toTypedArray()
                        MaterialAlertDialogBuilder(context)
                            .setTitle(R.string.team_rule_active_hours_timezone)
                            .setSingleChoiceItems(labels, tzChoices.indexOf(tz).coerceAtLeast(0)) { tzDialog, which ->
                                tzDialog.dismiss()
                                tz = tzChoices[which]
                                rebuild()
                            }.setNegativeButton(R.string.team_cancel, null)
                            .show()
                    },
                )
                errorText?.let { body.addView(views.error(it)) }
            }
            rebuild()

            val builder =
                MaterialAlertDialogBuilder(context)
                    .setTitle(title)
                    .setView(scroll)
                    .setPositiveButton(R.string.team_alerts_quiet_hours_save, null)
                    .setNegativeButton(R.string.team_cancel, null)
            if (current != null) {
                builder.setNeutralButton(R.string.team_alerts_quiet_hours_clear) { _, _ -> onClear() }
            }
            val dialog = builder.create()
            dialog.setOnShowListener {
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                    val startMin = TeamAlertRules.parseTime(startText)
                    val endMin = TeamAlertRules.parseTime(endText)
                    val check = TeamAlertRules.validateWindow(startMin, endMin, tz)
                    if (!check.ok && check.error != null) {
                        errorText = context.getString(check.error.messageRes)
                        rebuild()
                        return@setOnClickListener
                    }
                    dialog.dismiss()
                    onSave(requireNotNull(startMin), requireNotNull(endMin), tz)
                }
            }
            dialog.show()
        }
    }
}
