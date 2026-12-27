package com.newsblur.team

import android.app.DownloadManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Typeface
import android.net.Uri
import android.os.Environment
import android.text.InputType
import android.text.method.LinkMovementMethod
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.core.net.toUri
import androidx.core.text.HtmlCompat
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import java.util.Locale
import java.util.TimeZone

/**
 * TeamDigestsViews.kt: Step 20 (Digests and reports) Android UI tab inside TeamDialogActivity.kt.
 * Renders five themed cards (Light, Sepia/Sapia, Dark, Black via AiClassifierPalette.Colors and
 * TeamSheetViews — zero hardcoded raw hex colors):
 *  - Branding & Enterprise White Label (logo URL + clear, accent color, sender name, Enterprise toggle)
 *  - Scheduled Email Digests (list, 3-layout digest builder, HTML/plain preview, send now, open/click stats)
 *  - Daily AI Team Briefing (settings, folder scope, generate now, readable latest briefing)
 *  - Weekly Report (7/14/30-day window, KPI summary, folder breakdown, PDF/Excel/CSV export)
 *  - Folder Publishing (independent per-folder Public page, RSS/JSON feeds, and Intranet embed widget
 *    toggles, copy URL/snippets, rotate links, and public-metadata-only privacy notice)
 */
class TeamDigestsViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private var loadJob: Job? = null
    private var reportJob: Job? = null
    private var loading = false

    var branding: TeamBranding? = null
        private set
    var digests: List<TeamDigest>? = null
        private set
    var briefingPayload: TeamBriefingPayload? = null
        private set
    var weeklyReport: TeamWeeklyReport? = null
        private set
    var publishes: List<TeamFolderPublish>? = null
        private set

    // Branding drafts preserved across activity.render() redraws.
    private var brandLogoDraft: String? = null
    private var brandLogoTouched = false
    private var brandAccentDraft: String? = null
    private var brandSenderDraft: String? = null
    private var brandWhiteLabelDraft: Boolean? = null
    private var brandSaving = false
    private var brandError: String? = null

    // Digests state.
    private var digestBusy = false
    private var digestError: String? = null

    // Briefing settings drafts & selection.
    private var briefingEnabledDraft: Boolean? = null
    private var briefingFoldersDraft: MutableSet<Long>? = null
    private var briefingHourDraft: Int? = null
    private var briefingTzDraft: String? = null
    private var briefingEmailDraft: Boolean? = null
    private var selectedBriefingId: Long? = null
    private var briefingSaving = false
    private var briefingGenerating = false
    private var briefingError: String? = null

    // Weekly report state.
    private var reportDays = 7
    private var reportLoading = false
    private var reportError: String? = null

    // Folder publishing state.
    private val expandedPublishFolders = mutableSetOf<Long>()
    private var publishInitializedExpansion = false
    private var publishSavingFolderId: Long? = null
    private var publishError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun isTeamActive(): Boolean = activity.team?.isActive == true

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        reportJob?.cancel()
        reportJob = null
        loading = false
        branding = null
        digests = null
        briefingPayload = null
        weeklyReport = null
        publishes = null
        brandLogoDraft = null
        brandLogoTouched = false
        brandAccentDraft = null
        brandSenderDraft = null
        brandWhiteLabelDraft = null
        brandSaving = false
        brandError = null
        digestBusy = false
        digestError = null
        briefingEnabledDraft = null
        briefingFoldersDraft = null
        briefingHourDraft = null
        briefingTzDraft = null
        briefingEmailDraft = null
        selectedBriefingId = null
        briefingSaving = false
        briefingGenerating = false
        briefingError = null
        reportDays = 7
        reportLoading = false
        reportError = null
        expandedPublishFolders.clear()
        publishInitializedExpansion = false
        publishSavingFolderId = null
        publishError = null
    }

    /** Loads digests + branding, daily team briefing, weekly report, and folder publishes in parallel. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadJob =
            activity.lifecycleScope.launch {
                val digestsDeferred = async { activity.send(TeamDigestRequests.listDigests(teamId)) }
                val briefingDeferred = async { activity.send(TeamDigestRequests.getBriefing(teamId)) }
                val reportDeferred = async { activity.send(TeamDigestRequests.getWeeklyReport(teamId, reportDays)) }
                val publishDeferred = async { activity.send(TeamDigestRequests.listFolderPublishes(teamId)) }

                val digestsAns = digestsDeferred.await()
                val briefingAns = briefingDeferred.await()
                val reportAns = reportDeferred.await()
                val publishAns = publishDeferred.await()
                loading = false
                if (activity.team?.id != teamId) return@launch

                if (digestsAns.ok) {
                    TeamDigestsPayload.from(digestsAns.body)?.let { loaded ->
                        digests = loaded.digests
                        loaded.branding?.let { syncBranding(it) }
                    }
                }
                if (briefingAns.ok) {
                    TeamBriefingPayload.from(briefingAns.body)?.let { loaded ->
                        briefingPayload = loaded
                        syncBriefingDrafts(loaded.settings)
                        if (selectedBriefingId == null || loaded.briefings.none { it.id == selectedBriefingId }) {
                            selectedBriefingId = loaded.latest?.id ?: loaded.briefings.firstOrNull()?.id
                        }
                    }
                }
                if (reportAns.ok) {
                    TeamWeeklyReport.fromBody(reportAns.body)?.let { weeklyReport = it }
                    reportError = null
                }
                if (publishAns.ok) {
                    val loadedPublishes = TeamFolderPublish.listFrom(publishAns.body)
                    publishes = loadedPublishes
                    if (!publishInitializedExpansion && loadedPublishes.isNotEmpty()) {
                        publishInitializedExpansion = true
                        val active = loadedPublishes.filter { TeamDigestRules.activeSurfaceCount(it) > 0 }
                        if (active.isNotEmpty()) {
                            expandedPublishFolders += active.map { it.folderId }
                        } else {
                            expandedPublishFolders += loadedPublishes.first().folderId
                        }
                    }
                }
                activity.render()
            }
    }

    private fun syncBranding(loaded: TeamBranding) {
        branding = loaded
        if (!brandSaving) {
            brandLogoDraft = if (loaded.hasUploadedLogo) "" else loaded.logoUrl
            brandLogoTouched = false
            brandAccentDraft = loaded.accentColor
            brandSenderDraft = loaded.senderName
            brandWhiteLabelDraft = loaded.whiteLabel && loaded.whiteLabelEligible
        }
    }

    private fun syncBriefingDrafts(settings: TeamBriefingSettings) {
        if (!briefingSaving) {
            briefingEnabledDraft = settings.enabled
            briefingFoldersDraft = settings.folderIds.toMutableSet()
            briefingHourDraft = settings.hour
            briefingTzDraft = settings.timezone.ifBlank { TimeZone.getDefault().id }
            briefingEmailDraft = settings.emailTeammates
        }
    }

    fun render(content: LinearLayout) {
        renderBrandingCard(content)
        renderDigestsCard(content)
        renderBriefingCard(content)
        renderWeeklyReportCard(content)
        renderPublishingCard(content)
    }

    // ===== 1. Branding & Enterprise White Label =====

    private fun renderBrandingCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_digests_branding_group))
        group.addView(views.secondary(string(R.string.team_digests_branding_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })
        val current = branding
        if (current == null) {
            if (loading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            return
        }
        val editable = current.canEdit && isTeamActive()
        val logoDraft = brandLogoDraft ?: if (current.hasUploadedLogo) "" else current.logoUrl
        val accentDraft = brandAccentDraft ?: current.accentColor
        val senderDraft = brandSenderDraft ?: current.senderName
        val whiteLabelDraft = (brandWhiteLabelDraft ?: current.whiteLabel) && current.whiteLabelEligible

        // Logo URL row
        val logoHint = if (current.hasUploadedLogo) string(R.string.team_digests_branding_logo_uploaded) else null
        val logoRow = views.row(group, string(R.string.team_digests_branding_logo_title), logoHint)
        val logoInput =
            views.input(logoDraft, R.string.team_digests_branding_logo_hint) { typed ->
                brandLogoDraft = typed
                brandLogoTouched = true
            }.apply {
                tag = "digests_brand_logo"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                isEnabled = editable && !brandSaving
            }
        logoRow.addView(logoInput)
        if (editable && current.hasLogo) {
            views.buttons(
                logoRow,
                views.button(string(R.string.team_digests_branding_logo_clear), enabled = !brandSaving) {
                    saveBranding(clearLogo = true)
                },
            )
        }

        // Accent color row with live swatch preview
        val accentRow = views.row(group, string(R.string.team_digests_branding_accent_title))
        val swatch =
            View(activity).apply {
                val parsedColor = TeamDigestRules.parseHexColorArgb(accentDraft) ?: colors.accent
                background = views.rounded(parsedColor, colors.cardBorder, 6)
                layoutParams = LinearLayout.LayoutParams(dp(34), dp(34))
            }
        val accentInput =
            views.input(accentDraft, R.string.team_digests_branding_accent_hint) { typed ->
                brandAccentDraft = typed
                val nextColor = TeamDigestRules.parseHexColorArgb(typed) ?: colors.accent
                swatch.background = views.rounded(nextColor, colors.cardBorder, 6)
            }.apply {
                tag = "digests_brand_accent"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                isEnabled = editable && !brandSaving
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        accentRow.addView(views.line(swatch, accentInput).apply { setPadding(0, dp(4), 0, 0) })

        // Sender display name row
        val senderRow =
            views.row(
                group,
                string(R.string.team_digests_branding_sender_title),
                string(R.string.team_digests_branding_sender_hint),
            )
        senderRow.addView(
            views.input(senderDraft, R.string.team_digests_branding_sender_placeholder) { brandSenderDraft = it }.apply {
                tag = "digests_brand_sender"
                isEnabled = editable && !brandSaving
            },
        )

        // Enterprise-only White Label row
        val wlRow =
            views.row(
                group,
                string(R.string.team_digests_branding_white_label_title),
                string(R.string.team_digests_branding_white_label_hint),
            )
        if (current.whiteLabelActive) {
            wlRow.addView(
                badge(
                    string(R.string.team_digests_branding_white_label_active),
                    colors.matchBackground,
                    colors.matchBorder,
                    colors.matchText,
                ).apply {
                    layoutParams =
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                            bottomMargin = dp(4)
                        }
                },
            )
        }
        wlRow.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_digests_branding_white_label_switch),
                checked = whiteLabelDraft,
                enabled = editable && current.whiteLabelEligible && !brandSaving,
            ) { checked ->
                brandWhiteLabelDraft = checked
            },
        )
        if (!current.whiteLabelEligible) {
            val box =
                LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    background = views.rounded(colors.upgradeBackground, colors.upgradeBorder, 8)
                    setPadding(dp(12), dp(8), dp(12), dp(8))
                }
            box.addView(views.text(string(R.string.team_digests_branding_white_label_enterprise), 13f, colors.upgradeText, bold = true))
            wlRow.addView(
                box,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6)
                },
            )
        }

        brandError?.let { group.addView(views.error(it)) }
        if (editable) {
            val foot = views.row(group, null)
            views.buttons(
                foot,
                views.button(
                    string(if (brandSaving) R.string.team_saving else R.string.team_digests_branding_save),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !brandSaving,
                ) { saveBranding(clearLogo = false) },
            )
        }
    }

    private fun saveBranding(clearLogo: Boolean) {
        val teamId = activity.team?.id ?: return
        val current = branding ?: return
        val logoParam: String? =
            when {
                clearLogo -> null
                current.hasUploadedLogo && !brandLogoTouched -> null
                else -> (brandLogoDraft ?: "").trim()
            }
        val draft =
            TeamBrandingDraft(
                logoUrl = logoParam,
                clearLogo = clearLogo,
                accentColor = (brandAccentDraft ?: current.accentColor).trim(),
                senderName = (brandSenderDraft ?: current.senderName).trim(),
                whiteLabel = (brandWhiteLabelDraft ?: current.whiteLabel) && current.whiteLabelEligible,
            )
        val check = TeamDigestRules.validateBrandingDraft(draft, current.whiteLabelEligible)
        if (!check.ok && check.error != null) {
            brandError = string(check.error.messageRes)
            activity.render()
            return
        }
        brandSaving = true
        brandError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.saveBranding(teamId, draft, current.whiteLabelEligible))
            brandSaving = false
            if (answer.ok) {
                TeamBranding.fromBody(answer.body)?.let { syncBranding(it) }
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                brandError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 2. Scheduled Email Digests =====

    private fun renderDigestsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_digests_email_group))
        val items = digests
        val editable = isTeamActive()
        if (items == null) {
            if (loading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            } else {
                group.addView(views.secondary(string(R.string.team_digests_email_empty)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
        } else if (items.isEmpty()) {
            val row = views.row(group, null)
            row.addView(views.secondary(string(R.string.team_digests_email_empty)))
        } else {
            for (digest in items) {
                val row = views.row(group, null)
                val headPieces =
                    mutableListOf<View>(
                        views.fill(digest.name, 15f, bold = true),
                        badge(
                            string(TeamDigestRules.layoutLabelRes(digest.layout)),
                            colors.focusBackground,
                            colors.accent,
                            colors.focusText,
                        ),
                    )
                if (!digest.enabled) {
                    headPieces +=
                        badge(
                            string(R.string.team_digests_paused_badge),
                            colors.neutralBackground,
                            colors.cardBorder,
                            colors.neutralText,
                        )
                }
                row.addView(views.line(*headPieces.toTypedArray()))

                val folderLabel =
                    digest.folderTitle?.takeIf { it.isNotBlank() }
                        ?: digest.folderId?.let { activity.folderTitle(it) }
                        ?: string(R.string.team_digests_field_all_folders)
                val recipLabel =
                    if (digest.unsubscribedCount > 0) {
                        string(R.string.team_digests_recipients_unsub_summary, digest.activeRecipientCount, digest.unsubscribedCount)
                    } else {
                        string(R.string.team_digests_recipients_summary, digest.activeRecipientCount)
                    }
                val lastSentLabel =
                    digest.lastSentAt?.let { ts -> string(R.string.team_digests_last_sent, views.moment(ts * 1000L)) }
                        ?: string(R.string.team_digests_never_sent)
                val summary =
                    listOf(
                        folderLabel,
                        TeamDigestRules.scheduleSummary(digest),
                        recipLabel,
                        string(R.string.team_digests_stories_cap, digest.maxStories),
                        lastSentLabel,
                    ).joinToString(" · ")
                row.addView(views.secondary(summary).apply { setPadding(0, dp(3), 0, dp(4)) })

                val primaryButtons = mutableListOf<View>()
                if (editable) {
                    primaryButtons +=
                        views.button(string(R.string.team_digests_edit), enabled = !digestBusy) {
                            showDigestBuilderDialog(digest)
                        }
                }
                primaryButtons +=
                    views.button(string(R.string.team_digests_preview), enabled = !digestBusy) {
                        val teamId = activity.team?.id ?: return@button
                        showDigestPreviewDialog(digest.name, TeamDigestRequests.previewDigest(teamId, digest.id))
                    }
                if (editable) {
                    primaryButtons +=
                        views.button(string(R.string.team_digests_send_now), enabled = !digestBusy) {
                            confirmSendDigest(digest)
                        }
                }
                views.buttons(row, *primaryButtons.toTypedArray())

                val secondaryButtons =
                    mutableListOf<View>(
                        views.button(string(R.string.team_digests_stats), enabled = !digestBusy) {
                            showDigestStatsDialog(digest)
                        },
                    )
                if (editable) {
                    secondaryButtons +=
                        views.button(string(R.string.team_remove), enabled = !digestBusy) {
                            confirmDeleteDigest(digest)
                        }
                }
                views.buttons(row, *secondaryButtons.toTypedArray())
            }
        }
        digestError?.let { group.addView(views.error(it)) }
        if (editable) {
            val foot = views.row(group, null)
            views.buttons(
                foot,
                views.button(string(R.string.team_digests_new), TeamSheetViews.Kind.MAIN, enabled = !digestBusy) {
                    showDigestBuilderDialog(null)
                },
            )
        }
    }

    private fun confirmSendDigest(digest: TeamDigest) {
        if (digest.activeRecipientCount <= 0) {
            digestError = string(R.string.team_digests_send_no_recipients)
            activity.render()
            return
        }
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_digests_send_confirm_title)
            .setMessage(string(R.string.team_digests_send_confirm_body, digest.name, digest.activeRecipientCount))
            .setPositiveButton(R.string.team_digests_send_now) { _, _ -> sendDigestNow(digest.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun sendDigestNow(digestId: Long) {
        val teamId = activity.team?.id ?: return
        digestBusy = true
        digestError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.sendDigest(teamId, digestId))
            digestBusy = false
            if (answer.ok) {
                digests = TeamDigest.listFrom(answer.body)
                val summary = TeamDigestSendSummary.fromBody(answer.body)
                if (summary != null) {
                    activity.showPill(string(R.string.team_digests_sent, summary.recipientCount, summary.storyCount))
                } else {
                    activity.showPill(string(R.string.team_saved))
                }
                activity.markActivityStale()
            } else {
                digestError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmDeleteDigest(digest: TeamDigest) {
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_digests_delete_title)
            .setMessage(string(R.string.team_digests_delete_confirm, digest.name))
            .setPositiveButton(R.string.team_remove) { _, _ -> deleteDigest(digest.id) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun deleteDigest(digestId: Long) {
        val teamId = activity.team?.id ?: return
        digestBusy = true
        digestError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.deleteDigest(teamId, digestId))
            digestBusy = false
            if (answer.ok) {
                digests = TeamDigest.listFrom(answer.body)
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                digestError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    fun showDigestBuilderDialog(existing: TeamDigest?) {
        val teamId = activity.team?.id ?: return
        activity.loadFoldersIfNeeded()
        val defaultTz = TimeZone.getDefault().id
        val initial = existing?.toDraft() ?: TeamDigestDraft(timezone = defaultTz)

        var nameText = initial.name
        var folderId = initial.folderId
        var layout = initial.layout
        var cadence = initial.cadence
        var sendDay = initial.sendDay
        var sendHour = initial.sendHour
        var timezone = initial.timezone.ifBlank { defaultTz }
        var maxStoriesText = initial.maxStories.toString()
        var introNote = initial.introNote
        var recipientsText = initial.recipientsText
        var includeAiSummary = initial.includeAiSummary
        var trackOpensClicks = initial.trackOpensClicks
        var enabled = initial.enabled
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

        val folders = activity.folderListing()?.folders.orEmpty().filter { it.id != null }

        fun currentDraft(): TeamDigestDraft =
            TeamDigestDraft(
                digestId = existing?.id,
                name = nameText,
                folderId = folderId,
                layout = layout,
                cadence = cadence,
                sendDay = sendDay,
                sendHour = sendHour,
                timezone = timezone,
                maxStories = maxStoriesText.trim().toIntOrNull() ?: -1,
                introNote = introNote,
                includeAiSummary = TeamDigestRules.effectiveIncludeAiSummary(layout, includeAiSummary),
                trackOpensClicks = trackOpensClicks,
                enabled = enabled,
                recipientsText = recipientsText,
            )

        lateinit var rebuild: () -> Unit
        rebuild = {
            container.removeAllViews()

            // Name
            container.addView(views.text(string(R.string.team_digests_field_name), 13f, colors.textSecondary, bold = true))
            container.addView(views.input(nameText, R.string.team_digests_field_name_hint) { nameText = it }.apply { isEnabled = !saving })

            // Folder scope picker
            container.addView(views.text(string(R.string.team_digests_field_folder), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            val folderLabel =
                if (folderId == null) {
                    string(R.string.team_digests_field_all_folders)
                } else {
                    folders.firstOrNull { it.id == folderId }?.title?.takeIf { it.isNotBlank() }
                        ?: existing?.folderTitle?.takeIf { it.isNotBlank() }
                        ?: string(R.string.team_notify_top_folder)
                }
            views.buttons(
                container,
                views.picker(folderLabel, enabled = !saving) {
                    val options: List<Pair<Long?, String>> =
                        listOf(null to string(R.string.team_digests_field_all_folders)) +
                            folders.map { f ->
                                val title = if (f.root || f.title.isBlank()) string(R.string.team_notify_top_folder) else f.title
                                f.id to title
                            }
                    val labels = options.map { it.second }.toTypedArray()
                    val selectedIdx = options.indexOfFirst { it.first == folderId }.coerceAtLeast(0)
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_digests_field_folder)
                        .setSingleChoiceItems(labels, selectedIdx) { pickerDialog, which ->
                            pickerDialog.dismiss()
                            folderId = options[which].first
                            rebuild()
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
            )

            // 3 Layouts: Magazine / Compact / Executive
            container.addView(views.text(string(R.string.team_digests_field_layout), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            views.chips(
                container,
                TeamDigestRules.LAYOUTS.map { key ->
                    TeamSheetViews.ChipItem(string(TeamDigestRules.layoutLabelRes(key)), layout == key, !saving) { checked ->
                        if (checked && layout != key) {
                            layout = key
                            if (key == TeamDigestRules.LAYOUT_EXECUTIVE) includeAiSummary = true
                            rebuild()
                        }
                    }
                },
                activity.dark,
                single = true,
            )
            container.addView(views.secondary(string(TeamDigestRules.layoutDescriptionRes(layout))).apply { setPadding(0, dp(2), 0, dp(4)) })

            // Cadence
            container.addView(views.text(string(R.string.team_digests_field_cadence), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            views.chips(
                container,
                TeamDigestRules.CADENCES.map { key ->
                    TeamSheetViews.ChipItem(string(TeamDigestRules.cadenceLabelRes(key)), cadence == key, !saving) { checked ->
                        if (checked && cadence != key) {
                            cadence = key
                            rebuild()
                        }
                    }
                },
                activity.dark,
                single = true,
            )

            // Day of week (for weekly)
            if (cadence == TeamDigestRules.CADENCE_WEEKLY) {
                container.addView(views.text(string(R.string.team_digests_field_day), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
                val locale = TeamScheduleRules.localeOf(activity)
                views.chips(
                    container,
                    TeamScheduleRules.DAYS_OF_WEEK.map { day ->
                        TeamSheetViews.ChipItem(TeamScheduleRules.shortDayName(day, locale), sendDay == day.index, !saving) { checked ->
                            if (checked) sendDay = day.index
                        }
                    },
                    activity.dark,
                    single = true,
                )
            }

            // Hour & Timezone pickers
            container.addView(views.text(string(R.string.team_digests_field_hour), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            val hours = (0..23).toList()
            val tzChoices = (listOf(defaultTz, timezone) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
            views.buttons(
                container,
                views.picker(TeamDigestRules.formatHour(sendHour), enabled = !saving) {
                    val labels = hours.map { TeamDigestRules.formatHour(it) }.toTypedArray()
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_digests_field_hour)
                        .setSingleChoiceItems(labels, sendHour.coerceIn(0, 23)) { pickerDialog, which ->
                            pickerDialog.dismiss()
                            sendHour = hours[which]
                            rebuild()
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
                views.picker(timezone, enabled = !saving) {
                    val labels = tzChoices.toTypedArray()
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_digests_field_timezone)
                        .setSingleChoiceItems(labels, tzChoices.indexOf(timezone).coerceAtLeast(0)) { pickerDialog, which ->
                            pickerDialog.dismiss()
                            timezone = tzChoices[which]
                            rebuild()
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
            )

            // Max stories
            container.addView(views.text(string(R.string.team_digests_field_max_stories), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            container.addView(views.input(maxStoriesText, R.string.team_digests_field_max_stories, numeric = true) { maxStoriesText = it }.apply { isEnabled = !saving })

            // Intro note
            container.addView(views.text(string(R.string.team_digests_field_intro), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            container.addView(
                views.input(introNote, R.string.team_digests_field_intro_hint, lines = 2) { introNote = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    isEnabled = !saving
                },
            )

            // Recipients
            container.addView(views.text(string(R.string.team_digests_field_recipients), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            container.addView(views.secondary(string(R.string.team_digests_field_recipients_hint)))
            container.addView(views.input(recipientsText, R.string.team_digests_field_recipients, lines = 3) { recipientsText = it }.apply { isEnabled = !saving })

            // Toggles
            val isExecutive = layout == TeamDigestRules.LAYOUT_EXECUTIVE
            container.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_field_ai_summary),
                    checked = isExecutive || includeAiSummary,
                    enabled = !saving && !isExecutive,
                ) { includeAiSummary = it }.apply { setPadding(0, dp(8), 0, 0) },
            )
            if (isExecutive) {
                container.addView(views.secondary(string(R.string.team_digests_field_ai_summary_executive_note)))
            }
            container.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_field_tracking),
                    checked = trackOpensClicks,
                    enabled = !saving,
                ) { trackOpensClicks = it },
            )
            container.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_field_enabled),
                    checked = enabled,
                    enabled = !saving,
                ) { enabled = it },
            )

            dialogError?.let { container.addView(views.error(it)) }
        }

        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(if (existing != null) R.string.team_digests_edit_title else R.string.team_digests_new_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNeutralButton(R.string.team_digests_preview, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener {
                val draft = currentDraft()
                val title = draft.name.trim().ifEmpty { activity.team?.name.orEmpty() }
                showDigestPreviewDialog(title, TeamDigestRequests.previewDigestDraft(teamId, draft))
            }
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val draft = currentDraft()
                val check = TeamDigestRules.validateDigestDraft(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamDigestRequests.saveDigest(teamId, draft))
                    saving = false
                    if (answer.ok) {
                        digests = TeamDigest.listFrom(answer.body)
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

    private fun showDigestPreviewDialog(
        title: String,
        request: TeamRequests.Request,
    ) {
        var preview: TeamDigestPreview? = null
        var loadingPreview = true
        var previewError: String? = null
        var showPlain = false
        var webView: WebView? = null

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
        rebuild = {
            webView?.destroy()
            webView = null
            container.removeAllViews()
            previewError?.let { container.addView(views.error(it)) }
            val loaded = preview
            when {
                loadingPreview && loaded == null -> container.addView(views.secondary(string(R.string.team_loading)))
                loaded != null -> {
                    container.addView(
                        views.secondary(string(R.string.team_digests_preview_stories, loaded.storyCount)).apply {
                            setPadding(0, 0, 0, dp(6))
                        },
                    )
                    if (loaded.aiSummary.isNotBlank()) {
                        val aiBox =
                            LinearLayout(activity).apply {
                                orientation = LinearLayout.VERTICAL
                                background = views.rounded(colors.focusBackground, colors.accent, 8)
                                setPadding(dp(12), dp(8), dp(12), dp(8))
                            }
                        aiBox.addView(views.text(string(R.string.team_digests_preview_ai_label), 12f, colors.focusText, bold = true))
                        aiBox.addView(views.text(loaded.aiSummary, 13f, colors.textPrimary).apply { setPadding(0, dp(3), 0, 0) })
                        container.addView(
                            aiBox,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                bottomMargin = dp(8)
                            },
                        )
                    }
                    views.chips(
                        container,
                        listOf(
                            TeamSheetViews.ChipItem(string(R.string.team_digests_preview_html), !showPlain, true) { checked ->
                                if (checked && showPlain) {
                                    showPlain = false
                                    rebuild()
                                }
                            },
                            TeamSheetViews.ChipItem(string(R.string.team_digests_preview_plain), showPlain, true) { checked ->
                                if (checked && !showPlain) {
                                    showPlain = true
                                    rebuild()
                                }
                            },
                        ),
                        activity.dark,
                        single = true,
                    )
                    if (showPlain) {
                        val plainView =
                            views.text(loaded.plain, 13f, colors.textPrimary).apply {
                                typeface = Typeface.MONOSPACE
                                setTextIsSelectable(true)
                                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                                setPadding(dp(12), dp(10), dp(12), dp(10))
                            }
                        container.addView(
                            plainView,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                topMargin = dp(8)
                            },
                        )
                    } else {
                        val wv =
                            WebView(activity).apply {
                                settings.javaScriptEnabled = false
                                settings.allowFileAccess = false
                                settings.allowContentAccess = false
                                setBackgroundColor(colors.cardBackground)
                                loadDataWithBaseURL(null, loaded.html, "text/html", "utf-8", null)
                            }
                        webView = wv
                        container.addView(
                            wv,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(420)).apply {
                                topMargin = dp(8)
                            },
                        )
                    }
                }
            }
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_digests_preview_title, title))
                .setView(scroll)
                .setPositiveButton(R.string.team_alerts_close, null)
                .create()
        dialog.setOnDismissListener {
            webView?.destroy()
            webView = null
        }
        dialog.setOnShowListener {
            rebuild()
            activity.lifecycleScope.launch {
                val answer = activity.send(request)
                loadingPreview = false
                if (answer.ok) {
                    preview = TeamDigestPreview.from(answer.body)
                    if (preview == null) previewError = string(R.string.team_menu_refused)
                } else {
                    previewError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                rebuild()
            }
        }
        dialog.show()
    }

    private fun showDigestStatsDialog(digest: TeamDigest) {
        val teamId = activity.team?.id ?: return
        var stats: TeamDigestStats? = null
        var loadingStats = true
        var statsError: String? = null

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
        lateinit var fetchStats: () -> Unit

        rebuild = {
            container.removeAllViews()
            statsError?.let { container.addView(views.error(it)) }
            val loaded = stats
            when {
                loadingStats && loaded == null -> container.addView(views.secondary(string(R.string.team_loading)))
                loaded != null -> {
                    val trackingBadge =
                        if (loaded.trackOpensClicks) {
                            badge(
                                string(R.string.team_digests_stats_tracking_on),
                                colors.matchBackground,
                                colors.matchBorder,
                                colors.matchText,
                            )
                        } else {
                            badge(
                                string(R.string.team_digests_stats_tracking_off),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                        }
                    container.addView(
                        trackingBadge.apply {
                            layoutParams =
                                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                    bottomMargin = dp(8)
                                }
                        },
                    )

                    container.addView(views.text(string(R.string.team_digests_stats_sends_heading), 13f, colors.textSecondary, bold = true))
                    if (loaded.sends.isEmpty()) {
                        container.addView(views.secondary(string(R.string.team_digests_stats_no_sends)).apply { setPadding(0, dp(4), 0, dp(8)) })
                    } else {
                        for (send in loaded.sends) {
                            val card =
                                LinearLayout(activity).apply {
                                    orientation = LinearLayout.VERTICAL
                                    background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                                    setPadding(dp(10), dp(8), dp(10), dp(8))
                                }
                            card.addView(views.text(send.subject, 14f, bold = true))
                            val counts =
                                listOfNotNull(
                                    send.sentAt?.let { views.moment(it * 1000L) },
                                    string(R.string.team_digests_stats_send_counts, send.recipientCount, send.storyCount),
                                ).joinToString(" · ")
                            card.addView(views.secondary(counts).apply { setPadding(0, dp(2), 0, 0) })
                            val rates =
                                string(
                                    R.string.team_digests_stats_send_rates,
                                    send.uniqueOpens,
                                    TeamDigestRules.formatRate(send.openRate),
                                    send.uniqueClicks,
                                    TeamDigestRules.formatRate(send.clickRate),
                                )
                            card.addView(views.text(rates, 13f, colors.accent, bold = true).apply { setPadding(0, dp(3), 0, 0) })
                            container.addView(
                                card,
                                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                    topMargin = dp(6)
                                },
                            )
                        }
                    }

                    container.addView(
                        views.text(string(R.string.team_digests_stats_recipients_heading), 13f, colors.textSecondary, bold = true).apply {
                            setPadding(0, dp(12), 0, dp(4))
                        },
                    )
                    if (loaded.recipients.isEmpty()) {
                        container.addView(views.secondary(string(R.string.team_digests_stats_no_recipients)))
                    } else {
                        for (rec in loaded.recipients) {
                            val card =
                                LinearLayout(activity).apply {
                                    orientation = LinearLayout.VERTICAL
                                    background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                                    setPadding(dp(10), dp(8), dp(10), dp(8))
                                }
                            val title = if (rec.name.isNotBlank()) "${rec.name} <${rec.email}>" else rec.email
                            val pieces = mutableListOf<View>(views.fill(title, 13f, bold = true))
                            if (rec.unsubscribed) {
                                pieces +=
                                    badge(
                                        string(R.string.team_digests_stats_unsubscribed),
                                        colors.pausedBackground,
                                        colors.pausedBorder,
                                        colors.pausedText,
                                    )
                            }
                            card.addView(views.line(*pieces.toTypedArray()))
                            card.addView(
                                views.secondary(string(R.string.team_digests_stats_recipient_counts, rec.opens, rec.clicks)).apply {
                                    setPadding(0, dp(2), 0, 0)
                                },
                            )
                            container.addView(
                                card,
                                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                    topMargin = dp(6)
                                },
                            )
                        }
                    }
                }
            }
        }

        fetchStats = {
            loadingStats = true
            statsError = null
            rebuild()
            activity.lifecycleScope.launch {
                val answer = activity.send(TeamDigestRequests.digestStats(teamId, digest.id))
                loadingStats = false
                if (answer.ok) {
                    stats = TeamDigestStats.fromBody(answer.body)
                    if (stats == null) statsError = string(R.string.team_menu_refused)
                } else {
                    statsError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                rebuild()
            }
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(string(R.string.team_digests_stats_title, digest.name))
                .setView(scroll)
                .setPositiveButton(R.string.team_alerts_close, null)
                .setNeutralButton(R.string.team_alerts_delivery_log_refresh, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener { fetchStats() }
            fetchStats()
        }
        dialog.show()
    }

    // ===== 3. Daily AI Team Briefing =====

    private fun renderBriefingCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_digests_briefing_group))
        group.addView(views.secondary(string(R.string.team_digests_briefing_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })
        val payload = briefingPayload
        if (payload == null) {
            if (loading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            return
        }
        val editable = payload.settings.canEdit && isTeamActive()
        val enabled = briefingEnabledDraft ?: payload.settings.enabled
        val selectedFolders = briefingFoldersDraft ?: payload.settings.folderIds.toMutableSet()
        val hour = briefingHourDraft ?: payload.settings.hour
        val defaultTz = TimeZone.getDefault().id
        val timezone = briefingTzDraft ?: payload.settings.timezone.ifBlank { defaultTz }
        val emailTeammates = briefingEmailDraft ?: payload.settings.emailTeammates

        val settingsRow = views.row(group, null)
        settingsRow.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_digests_briefing_enabled_switch),
                checked = enabled,
                enabled = editable && !briefingSaving,
            ) { checked ->
                briefingEnabledDraft = checked
            },
        )

        // Folder scope chips
        val folders = activity.folderListing()?.folders.orEmpty().filter { it.id != null }
        if (folders.isNotEmpty()) {
            settingsRow.addView(
                views.text(string(R.string.team_digests_briefing_folders_title), 13f, colors.textSecondary, bold = true).apply {
                    setPadding(0, dp(6), 0, 0)
                },
            )
            val folderChips = mutableListOf<TeamSheetViews.ChipItem>()
            folderChips +=
                TeamSheetViews.ChipItem(
                    string(R.string.team_digests_field_all_folders),
                    selectedFolders.isEmpty(),
                    editable && !briefingSaving,
                ) { checked ->
                    if (checked) {
                        briefingFoldersDraft = mutableSetOf()
                        activity.render()
                    }
                }
            for (folder in folders) {
                val fid = folder.id ?: continue
                val title = if (folder.root || folder.title.isBlank()) string(R.string.team_notify_top_folder) else folder.title
                folderChips +=
                    TeamSheetViews.ChipItem(title, fid in selectedFolders, editable && !briefingSaving) { checked ->
                        val next = (briefingFoldersDraft ?: selectedFolders).toMutableSet()
                        if (checked) next += fid else next -= fid
                        briefingFoldersDraft = next
                        activity.render()
                    }
            }
            views.chips(settingsRow, folderChips, activity.dark)
        }

        // Hour & timezone pickers
        settingsRow.addView(
            views.text(string(R.string.team_digests_briefing_schedule_title), 13f, colors.textSecondary, bold = true).apply {
                setPadding(0, dp(6), 0, 0)
            },
        )
        val hours = (0..23).toList()
        val tzChoices = (listOf(defaultTz, timezone) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
        views.buttons(
            settingsRow,
            views.picker(TeamDigestRules.formatHour(hour), enabled = editable && !briefingSaving) {
                val labels = hours.map { TeamDigestRules.formatHour(it) }.toTypedArray()
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_digests_field_hour)
                    .setSingleChoiceItems(labels, hour.coerceIn(0, 23)) { dialog, which ->
                        dialog.dismiss()
                        briefingHourDraft = hours[which]
                        activity.render()
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            },
            views.picker(timezone, enabled = editable && !briefingSaving) {
                val labels = tzChoices.toTypedArray()
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_digests_field_timezone)
                    .setSingleChoiceItems(labels, tzChoices.indexOf(timezone).coerceAtLeast(0)) { dialog, which ->
                        dialog.dismiss()
                        briefingTzDraft = tzChoices[which]
                        activity.render()
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            },
        )

        settingsRow.addView(
            TeamAlertsViews.themedSwitch(
                activity,
                views,
                string(R.string.team_digests_briefing_email_switch),
                checked = emailTeammates,
                enabled = editable && !briefingSaving,
            ) { checked ->
                briefingEmailDraft = checked
            }.apply { setPadding(0, dp(4), 0, 0) },
        )

        if (editable) {
            views.buttons(
                settingsRow,
                views.button(
                    string(if (briefingSaving) R.string.team_saving else R.string.team_digests_briefing_save),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !briefingSaving && !briefingGenerating,
                ) { saveBriefingSettings() },
                views.button(
                    string(if (briefingGenerating) R.string.team_digests_briefing_generating else R.string.team_digests_briefing_generate),
                    enabled = !briefingSaving && !briefingGenerating,
                ) { generateBriefingNow() },
            )
        }
        briefingError?.let { settingsRow.addView(views.error(it)) }

        // Readable latest / recent briefing
        val latestRow = views.row(group, string(R.string.team_digests_briefing_latest_title))
        val briefings = payload.briefings
        val selected = briefings.firstOrNull { it.id == selectedBriefingId } ?: payload.latest ?: briefings.firstOrNull()
        if (selected == null) {
            latestRow.addView(views.secondary(string(R.string.team_digests_briefing_empty)))
        } else {
            if (briefings.size > 1) {
                views.chips(
                    latestRow,
                    briefings.take(7).map { item ->
                        TeamSheetViews.ChipItem(item.date.ifBlank { item.title }, item.id == selected.id, true) { checked ->
                            if (checked && selectedBriefingId != item.id) {
                                selectedBriefingId = item.id
                                activity.render()
                            }
                        }
                    },
                    activity.dark,
                    single = true,
                )
            }
            val card =
                LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                    setPadding(dp(12), dp(10), dp(12), dp(10))
                }
            val titlePieces = mutableListOf<View>(views.fill(selected.title, 15f, bold = true))
            if (selected.model.isNotBlank()) {
                titlePieces += badge(selected.model, colors.neutralBackground, colors.cardBorder, colors.neutralText)
            }
            card.addView(views.line(*titlePieces.toTypedArray()))
            card.addView(
                views.secondary(string(R.string.team_digests_briefing_issue_meta, selected.date, selected.storyCount)).apply {
                    setPadding(0, dp(2), 0, dp(6))
                },
            )
            val bodyView =
                views.text(
                    HtmlCompat.fromHtml(selected.summaryHtml, HtmlCompat.FROM_HTML_MODE_COMPACT),
                    14f,
                    colors.textPrimary,
                ).apply {
                    setLinkTextColor(colors.accent)
                    movementMethod = LinkMovementMethod.getInstance()
                    setTextIsSelectable(true)
                }
            card.addView(bodyView)
            latestRow.addView(
                card,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6)
                },
            )
        }
    }

    private fun saveBriefingSettings() {
        val teamId = activity.team?.id ?: return
        val current = briefingPayload?.settings ?: TeamBriefingSettings()
        val next =
            TeamBriefingSettings(
                enabled = briefingEnabledDraft ?: current.enabled,
                folderIds = (briefingFoldersDraft ?: current.folderIds.toMutableSet()).sorted(),
                hour = briefingHourDraft ?: current.hour,
                timezone = (briefingTzDraft ?: current.timezone).ifBlank { "UTC" },
                emailTeammates = briefingEmailDraft ?: current.emailTeammates,
                canEdit = current.canEdit,
            )
        val check = TeamDigestRules.validateBriefingSettings(next)
        if (!check.ok && check.error != null) {
            briefingError = string(check.error.messageRes)
            activity.render()
            return
        }
        briefingSaving = true
        briefingError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.saveBriefingSettings(teamId, next))
            briefingSaving = false
            if (answer.ok) {
                val saved = TeamBriefingSettings.fromBody(answer.body) ?: next
                briefingPayload =
                    (briefingPayload ?: TeamBriefingPayload(saved, emptyList(), null)).copy(settings = saved)
                syncBriefingDrafts(saved)
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                briefingError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun generateBriefingNow() {
        val teamId = activity.team?.id ?: return
        briefingGenerating = true
        briefingError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.generateBriefing(teamId))
            briefingGenerating = false
            if (answer.ok) {
                val list = TeamBriefing.listFrom(answer.body)
                val generated = TeamBriefing.fromJson(answer.body?.get("briefing") as? JsonObject)
                val latest = generated ?: list.firstOrNull()
                val existingSettings = briefingPayload?.settings ?: TeamBriefingSettings(canEdit = isTeamActive())
                briefingPayload =
                    TeamBriefingPayload(
                        settings = existingSettings,
                        briefings = list.ifEmpty { listOfNotNull(generated) },
                        latest = latest,
                    )
                selectedBriefingId = latest?.id
                activity.showPill(string(R.string.team_digests_briefing_generated))
            } else {
                briefingError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 4. Weekly Report =====

    private fun renderWeeklyReportCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_digests_report_group))
        group.addView(views.secondary(string(R.string.team_digests_report_hint)).apply { setPadding(0, dp(4), 0, dp(2)) })

        val windowRow = views.row(group, null)
        val dayLabels =
            listOf(
                7 to R.string.team_digests_report_7d,
                14 to R.string.team_digests_report_14d,
                30 to R.string.team_digests_report_30d,
            )
        views.chips(
            windowRow,
            dayLabels.map { (days, labelRes) ->
                TeamSheetViews.ChipItem(string(labelRes), reportDays == days, !reportLoading) { checked ->
                    if (checked && reportDays != days) {
                        reportDays = days
                        loadWeeklyReport(days)
                    }
                }
            },
            activity.dark,
            single = true,
        )

        val report = weeklyReport
        if (report == null) {
            if (loading || reportLoading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            } else {
                group.addView(views.secondary(string(R.string.team_digests_report_empty)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            reportError?.let { group.addView(views.error(it)) }
            return
        }

        val periodPieces =
            mutableListOf<View>(
                views.fill(string(R.string.team_digests_report_period, report.periodStart, report.periodEnd), 13f, colors.textSecondary, bold = true),
            )
        if (report.branding.whiteLabel) {
            periodPieces +=
                badge(
                    string(R.string.team_digests_branding_white_label_active),
                    colors.matchBackground,
                    colors.matchBorder,
                    colors.matchText,
                )
        }
        windowRow.addView(views.line(*periodPieces.toTypedArray()).apply { setPadding(0, dp(4), 0, dp(4)) })

        // KPI grid (2 tiles per row)
        val s = report.summary
        val kpiItems =
            listOf(
                Triple(string(R.string.team_digests_report_kpi_received), s.storiesReceived.toString(), null),
                Triple(string(R.string.team_digests_report_kpi_read), "${s.storiesRead} (${TeamDigestRules.formatRate(s.readPct)})", null),
                Triple(string(R.string.team_digests_report_kpi_folders_feeds), "${s.folders} / ${s.feeds}", null),
                Triple(string(R.string.team_digests_report_kpi_teammates), s.teammates.toString(), null),
                Triple(
                    string(R.string.team_digests_report_kpi_digests),
                    s.digestsSent.toString(),
                    string(R.string.team_digests_report_kpi_digests_sub, s.digestOpens, s.digestClicks),
                ),
                Triple(string(R.string.team_digests_report_kpi_broken), s.brokenFeedAlerts.toString(), null),
            )
        kpiItems.chunked(2).forEach { pair ->
            val gridRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
            pair.forEachIndexed { idx, (label, value, sub) ->
                val tile =
                    LinearLayout(activity).apply {
                        orientation = LinearLayout.VERTICAL
                        background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                        setPadding(dp(10), dp(8), dp(10), dp(8))
                    }
                tile.addView(views.text(label, 11f, colors.textSecondary, bold = true))
                tile.addView(views.text(value, 16f, colors.textPrimary, bold = true).apply { setPadding(0, dp(2), 0, 0) })
                sub?.let { tile.addView(views.text(it, 11f, colors.textSecondary).apply { setPadding(0, dp(1), 0, 0) }) }
                gridRow.addView(
                    tile,
                    LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                        if (idx > 0) marginStart = dp(8)
                    },
                )
            }
            windowRow.addView(
                gridRow,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6)
                },
            )
        }

        // Folder breakdown
        if (report.folders.isNotEmpty()) {
            val foldersRow = views.row(group, string(R.string.team_digests_report_folders_heading))
            for (folder in report.folders) {
                val meta =
                    string(
                        R.string.team_digests_report_folder_meta,
                        folder.feedCount,
                        folder.storiesRead,
                        folder.storiesReceived,
                        TeamDigestRules.formatRate(folder.readPct),
                    )
                foldersRow.addView(views.text(folder.title, 14f, bold = true).apply { setPadding(0, dp(4), 0, 0) })
                foldersRow.addView(views.secondary(meta))
            }
        }

        // Top feeds
        if (report.topFeeds.isNotEmpty()) {
            val feedsRow = views.row(group, string(R.string.team_digests_report_top_feeds_heading))
            for (feed in report.topFeeds.take(5)) {
                feedsRow.addView(
                    views.line(
                        views.fill(feed.title, 13f),
                        views.word(string(R.string.team_digests_report_top_feed_stories, feed.stories), 12f, colors.textSecondary),
                    ).apply { setPadding(0, dp(3), 0, 0) },
                )
            }
        }

        // Teammates activity
        if (report.teammates.isNotEmpty()) {
            val membersRow = views.row(group, string(R.string.team_digests_report_teammates_heading))
            for (member in report.teammates) {
                membersRow.addView(views.text(member.username, 14f, bold = true).apply { setPadding(0, dp(4), 0, 0) })
                membersRow.addView(
                    views.secondary(
                        string(
                            R.string.team_digests_report_teammate_meta,
                            member.actions,
                            member.claims,
                            member.comments,
                            member.saves,
                        ),
                    ),
                )
            }
        }

        // Download buttons: PDF, Excel, CSV
        val exportRow = views.row(group, null)
        views.buttons(
            exportRow,
            views.button(string(R.string.team_digests_report_download_pdf), TeamSheetViews.Kind.MAIN) {
                downloadWeeklyReport(TeamReportExportFormat.PDF)
            },
            views.button(string(R.string.team_digests_report_download_xlsx)) {
                downloadWeeklyReport(TeamReportExportFormat.XLSX)
            },
        )
        views.buttons(
            exportRow,
            views.button(string(R.string.team_digests_report_download_csv)) {
                downloadWeeklyReport(TeamReportExportFormat.CSV)
            },
        )
        reportError?.let { group.addView(views.error(it)) }
    }

    private fun loadWeeklyReport(days: Int) {
        val teamId = activity.team?.id ?: return
        reportJob?.cancel()
        reportLoading = true
        reportError = null
        activity.render()
        reportJob =
            activity.lifecycleScope.launch {
                val answer = activity.send(TeamDigestRequests.getWeeklyReport(teamId, days))
                reportLoading = false
                if (activity.team?.id != teamId) return@launch
                if (answer.ok) {
                    TeamWeeklyReport.fromBody(answer.body)?.let { weeklyReport = it }
                } else {
                    reportError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                }
                activity.render()
            }
    }

    private fun downloadWeeklyReport(format: TeamReportExportFormat) {
        val team = activity.team ?: return
        val path = TeamDigestRules.weeklyReportExportPath(team.id, format, reportDays)
        val url = APIConstants.buildUrl(path)
        val cookie = activity.prefsRepo.getCookie()
        val manager = activity.getSystemService(DownloadManager::class.java)
        val filename =
            TeamDigestRules.weeklyReportFilename(
                teamName = weeklyReport?.teamName?.ifBlank { team.name } ?: team.name,
                periodEnd = weeklyReport?.periodEnd.orEmpty(),
                format = format,
            )
        if (manager != null && !cookie.isNullOrBlank()) {
            try {
                val request =
                    DownloadManager
                        .Request(url.toUri())
                        .setMimeType(format.mimeType)
                        .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                        .addRequestHeader("Cookie", cookie)
                        .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                        .setTitle(filename)
                manager.enqueue(request)
                activity.showPill(string(R.string.team_digests_report_downloading, format.extension.uppercase(Locale.US)))
                activity.render()
                return
            } catch (_: Exception) {
                // Fall back to opening the authenticated server URL in the browser.
            }
        }
        TeamBillingTab.openOnServer(activity, activity.prefsRepo, path)
    }

    // ===== 5. Folder Publishing =====

    private fun renderPublishingCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_digests_publish_group))
        views.notice(
            group,
            string(R.string.team_digests_publish_privacy_title),
            string(R.string.team_digests_publish_privacy_body),
            warning = false,
        )
        val items = publishes
        if (items == null) {
            if (loading) {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, dp(4)) })
            }
            return
        }
        if (items.isEmpty()) {
            val row = views.row(group, null)
            row.addView(views.secondary(string(R.string.team_digests_publish_empty)))
            return
        }

        val editable = isTeamActive()
        for (pub in items) {
            val row = views.row(group, null)
            val activeCount = TeamDigestRules.activeSurfaceCount(pub)
            val expanded = pub.folderId in expandedPublishFolders
            val savingThis = publishSavingFolderId == pub.folderId

            val statusBadge =
                if (activeCount > 0) {
                    badge(
                        string(R.string.team_digests_publish_active_count, activeCount),
                        colors.matchBackground,
                        colors.matchBorder,
                        colors.matchText,
                    )
                } else {
                    badge(
                        string(R.string.team_digests_publish_all_off),
                        colors.neutralBackground,
                        colors.cardBorder,
                        colors.neutralText,
                    )
                }
            val toggleLabel = string(if (expanded) R.string.team_digests_publish_collapse else R.string.team_digests_publish_expand)
            row.addView(
                views.line(
                    views.fill(pub.folderTitle.ifBlank { string(R.string.team_notify_top_folder) }, 15f, bold = true),
                    statusBadge,
                    views.action(toggleLabel, null, enabled = true) {
                        if (expanded) expandedPublishFolders -= pub.folderId else expandedPublishFolders += pub.folderId
                        activity.render()
                    },
                ),
            )

            if (!expanded) continue

            // Surface 1: Public read-only page
            val pageBox = surfaceBox()
            pageBox.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_publish_public_page_switch),
                    checked = pub.publicPageEnabled,
                    enabled = editable && pub.canEdit && !savingThis,
                ) { checked ->
                    if (checked != pub.publicPageEnabled) {
                        saveFolderPublish(pub.toDraft().copy(publicPageEnabled = checked))
                    }
                },
            )
            pageBox.addView(views.secondary(string(R.string.team_digests_publish_public_page_hint)))
            if (pub.publicPageEnabled && !pub.publicPageUrl.isNullOrBlank()) {
                pageBox.addView(selectableUrl(pub.publicPageUrl))
                val pageButtons =
                    mutableListOf<View>(
                        views.button(string(R.string.team_digests_publish_copy_url)) {
                            copyToClipboard(string(R.string.team_digests_publish_public_page_switch), pub.publicPageUrl)
                        },
                        views.button(string(R.string.team_digests_publish_open)) {
                            UIUtils.handleUri(activity, activity.prefsRepo, Uri.parse(pub.publicPageUrl))
                        },
                    )
                views.buttons(pageBox, *pageButtons.toTypedArray())
                if (editable && pub.canEdit) {
                    views.buttons(
                        pageBox,
                        views.button(string(R.string.team_digests_publish_customize), enabled = !savingThis) {
                            showCustomizePublicPageDialog(pub)
                        },
                        views.button(string(R.string.team_digests_publish_rotate), enabled = !savingThis) {
                            confirmRotatePublish(pub, TeamPublishSurface.PUBLIC_PAGE)
                        },
                    )
                }
            }
            row.addView(pageBox, surfaceBoxParams())

            // Surface 2: RSS & JSON output feeds
            val feedBox = surfaceBox()
            feedBox.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_publish_feed_switch),
                    checked = pub.feedEnabled,
                    enabled = editable && pub.canEdit && !savingThis,
                ) { checked ->
                    if (checked != pub.feedEnabled) {
                        saveFolderPublish(pub.toDraft().copy(feedEnabled = checked))
                    }
                },
            )
            feedBox.addView(views.secondary(string(R.string.team_digests_publish_feed_hint)))
            if (pub.feedEnabled) {
                pub.rssUrl?.takeIf { it.isNotBlank() }?.let { feedBox.addView(selectableUrl(it)) }
                pub.jsonUrl?.takeIf { it.isNotBlank() }?.let { feedBox.addView(selectableUrl(it)) }
                val feedButtons = mutableListOf<View>()
                pub.rssUrl?.takeIf { it.isNotBlank() }?.let { rss ->
                    feedButtons +=
                        views.button(string(R.string.team_digests_publish_copy_rss)) {
                            copyToClipboard(string(R.string.team_digests_publish_copy_rss), rss)
                        }
                }
                pub.jsonUrl?.takeIf { it.isNotBlank() }?.let { jsonUrl ->
                    feedButtons +=
                        views.button(string(R.string.team_digests_publish_copy_json)) {
                            copyToClipboard(string(R.string.team_digests_publish_copy_json), jsonUrl)
                        }
                }
                if (feedButtons.isNotEmpty()) views.buttons(feedBox, *feedButtons.toTypedArray())
                if (editable && pub.canEdit) {
                    views.buttons(
                        feedBox,
                        views.button(string(R.string.team_digests_publish_rotate), enabled = !savingThis) {
                            confirmRotatePublish(pub, TeamPublishSurface.FEED)
                        },
                    )
                }
            }
            row.addView(feedBox, surfaceBoxParams())

            // Surface 3: Intranet embed widget
            val widgetBox = surfaceBox()
            widgetBox.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_publish_widget_switch),
                    checked = pub.widgetEnabled,
                    enabled = editable && pub.canEdit && !savingThis,
                ) { checked ->
                    if (checked != pub.widgetEnabled) {
                        saveFolderPublish(pub.toDraft().copy(widgetEnabled = checked))
                    }
                },
            )
            widgetBox.addView(views.secondary(string(R.string.team_digests_publish_widget_hint)))
            if (pub.widgetEnabled) {
                widgetBox.addView(
                    views.text(string(R.string.team_digests_publish_widget_theme), 12f, colors.textSecondary, bold = true).apply {
                        setPadding(0, dp(6), 0, 0)
                    },
                )
                views.chips(
                    widgetBox,
                    TeamDigestRules.WIDGET_THEMES.map { themeKey ->
                        TeamSheetViews.ChipItem(
                            string(TeamDigestRules.widgetThemeLabelRes(themeKey)),
                            pub.widgetTheme == themeKey,
                            editable && pub.canEdit && !savingThis,
                        ) { checked ->
                            if (checked && pub.widgetTheme != themeKey) {
                                saveFolderPublish(pub.toDraft().copy(widgetTheme = themeKey))
                            }
                        }
                    },
                    activity.dark,
                    single = true,
                )
                val iframe = TeamDigestRules.iframeSnippet(pub)
                val script = TeamDigestRules.scriptSnippet(pub)
                iframe?.let { widgetBox.addView(selectableSnippet(it)) }
                script?.let { widgetBox.addView(selectableSnippet(it)) }

                val snippetButtons = mutableListOf<View>()
                iframe?.let { code ->
                    snippetButtons +=
                        views.button(string(R.string.team_digests_publish_copy_iframe)) {
                            copyToClipboard(string(R.string.team_digests_publish_copy_iframe), code)
                        }
                }
                script?.let { code ->
                    snippetButtons +=
                        views.button(string(R.string.team_digests_publish_copy_script)) {
                            copyToClipboard(string(R.string.team_digests_publish_copy_script), code)
                        }
                }
                if (snippetButtons.isNotEmpty()) views.buttons(widgetBox, *snippetButtons.toTypedArray())

                val widgetActions = mutableListOf<View>()
                pub.widgetUrl?.takeIf { it.isNotBlank() }?.let { url ->
                    widgetActions +=
                        views.button(string(R.string.team_digests_publish_copy_url)) {
                            copyToClipboard(string(R.string.team_digests_publish_widget_switch), url)
                        }
                }
                if (editable && pub.canEdit) {
                    widgetActions +=
                        views.button(string(R.string.team_digests_publish_widget_options), enabled = !savingThis) {
                            showWidgetOptionsDialog(pub)
                        }
                    views.buttons(widgetBox, *widgetActions.toTypedArray())
                    views.buttons(
                        widgetBox,
                        views.button(string(R.string.team_digests_publish_rotate), enabled = !savingThis) {
                            confirmRotatePublish(pub, TeamPublishSurface.WIDGET)
                        },
                    )
                } else if (widgetActions.isNotEmpty()) {
                    views.buttons(widgetBox, *widgetActions.toTypedArray())
                }
            }
            row.addView(widgetBox, surfaceBoxParams())
        }

        publishError?.let { group.addView(views.error(it)) }
    }

    private fun showCustomizePublicPageDialog(pub: TeamFolderPublish) {
        var pageTitle = pub.publicPageTitle
        var pageDesc = pub.publicPageDescription
        var dialogError: String? = null

        val body =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(18), dp(12), dp(18), dp(12))
            }
        val scroll =
            ScrollView(activity).apply {
                setBackgroundColor(colors.cardBackground)
                addView(body)
            }

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(views.text(string(R.string.team_digests_publish_page_title_label), 13f, colors.textSecondary, bold = true))
            body.addView(views.input(pageTitle, R.string.team_digests_publish_page_title_hint) { pageTitle = it })
            body.addView(
                views.text(string(R.string.team_digests_publish_page_desc_label), 13f, colors.textSecondary, bold = true).apply {
                    setPadding(0, dp(8), 0, 0)
                },
            )
            body.addView(
                views.input(pageDesc, R.string.team_digests_publish_page_desc_hint, lines = 3) { pageDesc = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_digests_publish_customize_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val draft =
                    pub.toDraft().copy(
                        publicPageTitle = pageTitle,
                        publicPageDescription = pageDesc,
                    )
                val check = TeamDigestRules.validateFolderPublish(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                dialog.dismiss()
                saveFolderPublish(draft)
            }
        }
        dialog.show()
    }

    private fun showWidgetOptionsDialog(pub: TeamFolderPublish) {
        var theme = pub.widgetTheme
        var maxStoriesText = pub.widgetMaxStories.toString()
        var showSummaries = pub.widgetShowSummaries
        var dialogError: String? = null

        val body =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(18), dp(12), dp(18), dp(12))
            }
        val scroll =
            ScrollView(activity).apply {
                setBackgroundColor(colors.cardBackground)
                addView(body)
            }

        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(views.text(string(R.string.team_digests_publish_widget_theme), 13f, colors.textSecondary, bold = true))
            views.chips(
                body,
                TeamDigestRules.WIDGET_THEMES.map { key ->
                    TeamSheetViews.ChipItem(string(TeamDigestRules.widgetThemeLabelRes(key)), theme == key, true) { checked ->
                        if (checked) theme = key
                    }
                },
                activity.dark,
                single = true,
            )
            body.addView(
                views.text(string(R.string.team_digests_publish_widget_max_stories), 13f, colors.textSecondary, bold = true).apply {
                    setPadding(0, dp(8), 0, 0)
                },
            )
            body.addView(views.input(maxStoriesText, R.string.team_digests_publish_widget_max_stories, numeric = true) { maxStoriesText = it })
            body.addView(
                TeamAlertsViews.themedSwitch(
                    activity,
                    views,
                    string(R.string.team_digests_publish_widget_summaries),
                    checked = showSummaries,
                    enabled = true,
                ) { showSummaries = it }.apply { setPadding(0, dp(8), 0, 0) },
            )
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_digests_publish_widget_options_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_menu_save, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val draft =
                    pub.toDraft().copy(
                        widgetTheme = theme,
                        widgetMaxStories = maxStoriesText.trim().toIntOrNull() ?: -1,
                        widgetShowSummaries = showSummaries,
                    )
                val check = TeamDigestRules.validateFolderPublish(draft)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                dialog.dismiss()
                saveFolderPublish(draft)
            }
        }
        dialog.show()
    }

    private fun saveFolderPublish(draft: TeamFolderPublishDraft) {
        val teamId = activity.team?.id ?: return
        val check = TeamDigestRules.validateFolderPublish(draft)
        if (!check.ok && check.error != null) {
            publishError = string(check.error.messageRes)
            activity.render()
            return
        }
        publishSavingFolderId = draft.folderId
        publishError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.saveFolderPublish(teamId, draft))
            publishSavingFolderId = null
            if (answer.ok) {
                val list = TeamFolderPublish.listFrom(answer.body)
                if (list.isNotEmpty()) {
                    publishes = list
                } else {
                    TeamFolderPublish.fromBody(answer.body)?.let { updated ->
                        publishes = publishes.orEmpty().map { if (it.folderId == updated.folderId) updated else it }
                    }
                }
                activity.showPill(string(R.string.team_saved))
                activity.markActivityStale()
            } else {
                publishError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    private fun confirmRotatePublish(
        pub: TeamFolderPublish,
        surface: TeamPublishSurface,
    ) {
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_digests_publish_rotate_title)
            .setMessage(string(R.string.team_digests_publish_rotate_confirm, string(surface.labelRes)))
            .setPositiveButton(R.string.team_digests_publish_rotate) { _, _ -> rotateFolderPublish(pub.folderId, surface) }
            .setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun rotateFolderPublish(
        folderId: Long,
        surface: TeamPublishSurface,
    ) {
        val teamId = activity.team?.id ?: return
        publishSavingFolderId = folderId
        publishError = null
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamDigestRequests.rotateFolderPublish(teamId, folderId, surface))
            publishSavingFolderId = null
            if (answer.ok) {
                val list = TeamFolderPublish.listFrom(answer.body)
                if (list.isNotEmpty()) {
                    publishes = list
                } else {
                    TeamFolderPublish.fromBody(answer.body)?.let { updated ->
                        publishes = publishes.orEmpty().map { if (it.folderId == updated.folderId) updated else it }
                    }
                }
                activity.showPill(string(R.string.team_digests_publish_rotated))
            } else {
                publishError = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== Shared Helpers =====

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

    private fun selectableUrl(url: String): TextView =
        views.text(url, 12f, colors.accent).apply {
            setTextIsSelectable(true)
            textDirection = View.TEXT_DIRECTION_LTR
            setPadding(0, dp(4), 0, 0)
        }

    private fun selectableSnippet(snippet: String): TextView =
        views.text(snippet, 11f, colors.textPrimary).apply {
            typeface = Typeface.MONOSPACE
            setTextIsSelectable(true)
            textDirection = View.TEXT_DIRECTION_LTR
            background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6)
                }
        }

    private fun copyToClipboard(
        label: String,
        value: String,
    ) {
        val clipboard = activity.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        clipboard?.setPrimaryClip(ClipData.newPlainText(label, value))
        activity.showPill(string(R.string.team_digests_copied))
        activity.render()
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
