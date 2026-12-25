package com.newsblur.team

import android.graphics.Typeface
import android.text.InputType
import android.text.SpannableStringBuilder
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import androidx.annotation.StringRes
import com.google.android.material.chip.ChipGroup
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamChannelsSource.Asking
import com.newsblur.team.TeamChannelsSource.Editing
import com.newsblur.team.TeamChannelsSource.Sheet
import com.newsblur.team.TeamChannelsSource.TestState
import com.newsblur.util.UIUtils
import java.text.NumberFormat

/**
 * TeamChannelViews.kt: the Channels group of the team dialog's Notifications tab (TeamNotifyViews.kt), drawn for
 * everyone holding a seat from the list TeamNotifySource.kt read, in the words and colours TeamChannels.kt,
 * TeamChannelActions.kt and TeamChannelSlack.kt decide: the paused notice, what "Add to Slack" said when it connected
 * nothing, a line for each Slack workspace with its actions, a row for each channel with its state, the places posting
 * there, who added it and its actions (a field or a question opening in the row), "Add a channel", and the sheet under
 * the list (the Slack or webhook choice, a webhook's form, a signing secret shown once, "Which folders post here?", the
 * picker, how a post looks). What each control does is TeamChannelsSource.kt's. No address, hint or token is ever shown.
 */
class TeamChannelViews(
    private val activity: TeamDialogActivity,
    private val notifyViews: TeamNotifyViews,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val source get() = activity.channels
    private val editor get() = activity.ruleEditor

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun said(sentence: Sentence): CharSequence = views.sentence(sentence)

    private fun joined(sentences: List<Sentence>): CharSequence = sentences.map(::said).joinTo(SpannableStringBuilder(), " ")

    private val words by lazy { TeamNotifyRules.PlaceWords(string(R.string.team_notify_a_site), string(R.string.team_notify_top_folder)) }

    private val formats by lazy { TeamNotifyViews.formats(activity) }

    private val memberIds: Set<Long> get() = activity.team?.members.orEmpty().map { it.userId }.toSet()

    fun render(
        content: LinearLayout,
        list: TeamChannelList,
    ) {
        val group = views.group(content, string(R.string.team_channels_title))
        group.tag = TAG_GROUP
        val now = System.currentTimeMillis()
        TeamChannelRules.pausedNotice(list)?.let { renderPausedNotice(group, it) }
        source.slackLanding?.let { landing ->
            views.notice(group, null, landing.message ?: string(landing.text), warning = true).apply {
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        }
        if (!list.canChange) group.addView(views.secondary(string(R.string.team_channels_plan_ended)).apply { setPadding(0, dp(6), 0, 0) })
        for (workspace in list.shownWorkspaces) renderWorkspace(group, list, workspace, now)
        val channels = list.shown
        if (channels.isEmpty()) {
            views.row(group, null).addView(views.secondary(string(TeamChannelRules.emptyLine(list))))
        }
        for (channel in channels) renderChannel(group, list, channel, now)
        renderFoot(group, list)
        renderSheet(group, list, now)
        if (source.takeSheetScroll()) activity.scrollToTag(TAG_SHEET)
    }

    private fun renderPausedNotice(
        group: LinearLayout,
        notice: Sentence,
    ) {
        val box =
            views.text(said(notice), 14f, colors.pausedText).apply {
                background = views.rounded(colors.pausedBackground, colors.pausedBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        group.addView(box, wide().apply { topMargin = dp(8) })
    }

    private fun wide() = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)

    // ====================
    // = A Slack workspace =
    // ====================

    // TeamChannelViews.kt: "Harbor Dispatch Slack", who connected it and when, or, revoked, a red mark and what mends it;
    // then Add a Slack channel, Reconnect Slack and Disconnect, with its question in place, while Slack is offered.
    private fun renderWorkspace(
        group: LinearLayout,
        list: TeamChannelList,
        workspace: TeamChannelWorkspace,
        now: Long,
    ) {
        val row = views.row(group, null)
        val title = string(R.string.team_channels_workspace, workspace.name.orEmpty())
        row.addView(views.line(slackGlyph(), views.fill(title, 15f, bold = true)))
        val sentences = TeamChannelRules.workspaceSentences(workspace, memberIds, now, formats)
        if (workspace.revoked) {
            sentences.firstOrNull()?.let { first ->
                val tone = TeamNotifyRules.Tone.BAD
                val line = views.line(notifyViews.mark(tone), views.fill(said(first), 13f, notifyViews.toneColor(tone)))
                row.addView(line.apply { setPadding(0, dp(4), 0, 0) })
            }
            sentences.drop(1).forEach { row.addView(views.secondary(said(it))) }
        } else {
            sentences.forEach { row.addView(views.secondary(said(it)).apply { setPadding(0, dp(2), 0, 0) }) }
        }
        if (!list.slackAvailable) return
        val key = TeamChannelsSource.workspaceKey(workspace.workspaceId)
        val busy = key in source.busy
        val flow = flow(row)
        if (source.slackOffered) {
            val reconnect = string(R.string.team_channels_action_reconnect_slack)
            val installing = TeamChannelsSource.SLACK in source.busy
            if (workspace.revoked) {
                flow.addView(views.button(reconnect, enabled = !installing) { source.addToSlack() })
            } else {
                val add = string(R.string.team_channels_add_slack_channel)
                flow.addView(views.action(add, null, !busy) { source.openPicker(workspace.workspaceId) })
                flow.addView(views.action(reconnect, null, !installing) { source.addToSlack() })
            }
        }
        flow.addView(views.action(string(R.string.team_channels_disconnect), null, !busy) { source.askDisconnect(workspace.workspaceId) })
        if (source.asking == Asking.Disconnect(workspace.workspaceId)) {
            source.disconnectQuestion(workspace, words)?.let { question ->
                val error = source.error(key)?.message
                renderQuestion(row, question, busy, error, { source.disconnect(workspace.workspaceId) }, source::cancelAsk)
                return
            }
        }
        source.error(key)?.let { row.addView(views.error(it.message)) }
    }

    // =============
    // = A channel =
    // =============

    private fun renderChannel(
        group: LinearLayout,
        list: TeamChannelList,
        channel: TeamChannel,
        now: Long,
    ) {
        val row = views.row(group, null)
        row.tag = TeamChannelsSource.key(channel.channelId)
        val glyph =
            if (channel.isSlack) {
                slackGlyph()
            } else {
                views.glyph(R.drawable.ic_team_channel_webhook, colors.textSecondary, 18).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                    contentDescription = string(TeamAlertRules.channelKindLabelRes(channel.kind))
                }
            }
        val pieces = mutableListOf(glyph, views.fill(channel.title, 15f, bold = true))
        if (!channel.isSlack && !channel.isWebhook) {
            pieces +=
                views.word(string(TeamAlertRules.channelKindLabelRes(channel.kind)), 11f, colors.neutralText, bold = true).apply {
                    background = views.rounded(colors.neutralBackground, colors.cardBorder, 6)
                    setPadding(dp(7), dp(2), dp(7), dp(2))
                }
        }
        if (channel.isSlack && channel.isPrivate == true) {
            pieces +=
                views.glyph(R.drawable.ic_team_channel_lock, colors.textSecondary, 16).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                    contentDescription = string(R.string.team_channels_private)
                }
        }
        row.addView(views.line(*pieces.toTypedArray()))
        if (channel.isCriticalChannel || channel.awaitingVerification) {
            val badgesFlow = flow(row)
            if (channel.isCriticalChannel) {
                badgesFlow.addView(
                    views.word(string(R.string.team_channels_bypasses_quiet_hours), 11f, colors.warningText, bold = true).apply {
                        background = views.rounded(colors.warningBackground, colors.warningBorder, 6)
                        setPadding(dp(8), dp(2), dp(8), dp(2))
                    },
                )
            }
            if (channel.awaitingVerification) {
                badgesFlow.addView(
                    views.word(string(R.string.team_channels_awaiting_verification), 11f, colors.warningText, bold = true).apply {
                        background = views.rounded(colors.warningBackground, colors.warningBorder, 6)
                        setPadding(dp(8), dp(2), dp(8), dp(2))
                    },
                )
            }
        }
        val extraSummary =
            listOfNotNull(
                channel.extraString("severity")?.let { "${string(R.string.team_alerts_provider_pagerduty_severity)}: $it" },
                channel.extraString("region")?.let { "${string(R.string.team_alerts_provider_opsgenie_region)}: ${it.uppercase()}" },
                channel.extraString("priority")?.let { "${string(R.string.team_alerts_provider_opsgenie_priority)}: $it" },
                channel.extraString("chat_id")?.let { string(R.string.team_alerts_provider_telegram_chat_summary, it) },
            ).joinToString(" · ")
        if (extraSummary.isNotEmpty()) {
            row.addView(views.secondary(extraSummary).apply { setPadding(0, dp(2), 0, 0) })
        }
        val workspace = list.workspace(channel)
        workspace?.name?.takeIf { it.isNotBlank() }?.let { row.addView(views.secondary(string(R.string.team_channels_in_workspace, it))) }
        val state = TeamChannelRules.state(channel, workspace, now, formats)
        state.lines.firstOrNull()?.let { first ->
            row.addView(
                views.line(notifyViews.mark(state.tone), views.fill(said(first), 14f, notifyViews.toneColor(state.tone))).apply {
                    setPadding(0, dp(4), 0, 0)
                },
            )
        }
        state.lines.drop(1).forEach { row.addView(views.text(said(it), 13f, colors.textPrimary).apply { setPadding(0, dp(2), 0, 0) }) }
        row.addView(views.secondary(said(TeamChannelRules.placesSentence(channel, words))).apply { setPadding(0, dp(4), 0, 0) })
        TeamChannelRules.addedSentence(channel.connectedBy, channel.connectedDate, memberIds, now, formats)?.let {
            row.addView(views.secondary(said(it)).apply { setPadding(0, dp(2), 0, 0) })
        }
        renderActions(row, list, channel)
        renderTest(row, channel, workspace, now)
        val key = TeamChannelsSource.key(channel.channelId)
        val busy = key in source.busy
        val editing = source.editing?.takeIf { it.channelId == channel.channelId }
        val asking = source.asking
        when {
            editing != null -> renderField(row, editing, busy)
            asking == Asking.Remove(channel.channelId) ->
                source.removeQuestion(channel, words)?.let { question ->
                    renderQuestion(row, question, busy, source.error(key)?.message, { source.remove(channel.channelId) }, source::cancelAsk)
                }
            asking == Asking.Roll(channel.channelId) ->
                renderQuestion(row, TeamChannelActions.rollQuestion(channel), busy, source.error(key)?.message, {
                    source.roll(channel.channelId)
                }, source::cancelAsk)
            else -> source.error(key)?.let { renderRefusal(row, it, now) }
        }
    }

    // TeamChannelViews.kt: the row's actions, the same for every teammate (TeamChannelActions.actions). A paused one
    // leads with what mends it; a channel of a Slack NewsBlur was removed from offers Reconnect Slack, never a test.
    private fun renderActions(
        row: LinearLayout,
        list: TeamChannelList,
        channel: TeamChannel,
    ) {
        val actions = source.actions(channel)
        val id = channel.channelId
        val busy = TeamChannelsSource.key(id) in source.busy
        val flow = flow(row)
        val mend = TeamChannelActions.mends(channel, list.workspace(channel))
        val installing = TeamChannelsSource.SLACK in source.busy
        val reconnectSlack = string(R.string.team_channels_action_reconnect_slack)
        when {
            (actions.blocked || (actions.tryAgain && mend == TeamChannelActions.Mend.RECONNECT_SLACK)) ->
                if (source.slackOffered) flow.addView(views.button(reconnectSlack, enabled = !installing) { source.addToSlack() })
            actions.tryAgain -> flow.addView(views.button(string(R.string.team_try_again), enabled = !busy) { source.tryAgain(id) })
            actions.test -> {
                val sending = source.tests[id]?.state == TestState.SENDING
                flow.addView(views.button(string(R.string.team_channels_action_test), enabled = !busy && !sending) { source.sendTest(id) })
            }
        }
        fun action(
            @StringRes label: Int,
            enabled: Boolean,
            onClick: () -> Unit,
        ) = flow.addView(views.action(string(label), null, enabled, onClick))
        if (actions.rename) action(R.string.team_channels_action_rename, !busy) { source.startRename(id) }
        if (actions.reconnect) action(R.string.team_channels_action_reconnect, !busy) { source.startReconnect(id) }
        if (actions.roll) action(R.string.team_channels_action_roll, !busy) { source.askRoll(id) }
        if (actions.chooseFolders) action(R.string.team_channels_action_folders, !busy) { source.openFolders(id) }
        val preview = channel.isSlack && list.slackAvailable && list.canChange
        if (preview) action(R.string.team_channels_action_preview, true) { source.openPreview(id) }
        // TeamChannelViews.kt: Step 19 delivery log button on every channel row (TeamAlertsViews.kt).
        action(R.string.team_channels_action_delivery_log, true) { activity.alertsViews.showDeliveryLogDialog(channel, list.canChange) }
        if (actions.remove) action(R.string.team_remove, !busy) { source.askRemove(id) }
    }

    // TeamChannelViews.kt: a test post on its way, what came of it once it showed, or that it hasn't shown yet.
    private fun renderTest(
        row: LinearLayout,
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
        now: Long,
    ) {
        val test = source.tests[channel.channelId] ?: return
        val text =
            when (test.state) {
                TestState.SENDING -> string(R.string.team_channels_test_sending)
                TestState.LANDED -> joined(TeamChannelActions.testSentences(channel, workspace, now, formats))
                TestState.WAITED -> string(R.string.team_channels_test_waited)
            }
        row.addView(views.text(text, 13f, colors.textPrimary).apply {
            setPadding(0, dp(4), 0, 0)
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        })
    }

    private fun renderRefusal(
        row: LinearLayout,
        refusal: TeamChannelsSource.Refusal,
        now: Long,
    ) {
        val retry = TeamNotifyRules.retrySentence(refusal.retryDate, now, formats)
        row.addView(views.error(listOfNotNull(refusal.message, retry?.let { said(it).toString() }).joinToString(" ")))
    }

    // TeamChannelViews.kt: a rename or a new address in the row, its draft kept across redraws by the source.
    private fun renderField(
        row: LinearLayout,
        editing: Editing,
        busy: Boolean,
    ) {
        val rename = editing is Editing.Rename
        val hint = if (rename) R.string.team_channels_name else R.string.team_channels_new_address
        val field =
            views.input(source.editDraft, hint) { source.editDraft = it }.apply {
                tag = "channel_field:${editing.channelId}"
                inputType = if (rename) TEXT else ADDRESS
                isEnabled = !busy
            }
        row.addView(field)
        if (!rename) row.addView(views.secondary(string(R.string.team_channels_new_address_hint)).apply { setPadding(0, dp(4), 0, 0) })
        views.buttons(
            row,
            views.button(string(if (busy) R.string.team_saving else R.string.team_menu_save), TeamSheetViews.Kind.MAIN, !busy) {
                source.saveEdit()
            },
            views.button(string(R.string.team_cancel), enabled = !busy) { source.cancelEdit() },
        )
        source.error(TeamChannelsSource.key(editing.channelId))?.let { row.addView(views.error(it.message)) }
    }

    // TeamChannelViews.kt: a question asked in place before anything is sent: what is asked, what goes, its button.
    private fun renderQuestion(
        parent: LinearLayout,
        question: TeamChannelActions.Question,
        busy: Boolean,
        error: String?,
        onYes: () -> Unit,
        onNo: () -> Unit,
    ) {
        val box = box()
        box.addView(views.text(said(question.question), 15f, bold = true))
        box.addView(views.text(joined(question.detail), 14f).apply { setPadding(0, dp(4), 0, 0) })
        views.buttons(
            box,
            views.button(said(question.button), TeamSheetViews.Kind.DESTRUCTIVE, !busy, onYes),
            views.button(string(R.string.team_cancel), enabled = !busy, onClick = onNo),
        )
        error?.let { box.addView(views.error(it)) }
        parent.addView(box, wide().apply { topMargin = dp(6) })
    }

    // TeamChannelViews.kt: a Slack channel's glyph, the # Slack names a channel with; read as "Slack" by TalkBack.
    private fun slackGlyph(): View = views.word("#", 17f, colors.textSecondary, bold = true).apply { kind(this, true) }

    private fun kind(
        glyph: View,
        slack: Boolean,
    ) {
        glyph.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
        glyph.contentDescription = string(if (slack) R.string.team_channels_kind_slack else R.string.team_channels_kind_webhook)
    }

    // TeamChannelViews.kt: buttons and actions in words that wrap onto as many lines as they need.
    private fun flow(parent: LinearLayout): ChipGroup {
        val flow =
            ChipGroup(activity).apply {
                chipSpacingHorizontal = dp(12)
                chipSpacingVertical = dp(2)
            }
        parent.addView(flow, wide().apply { topMargin = dp(4) })
        return flow
    }

    private fun box(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }

    // TeamChannelViews.kt: who may change channels, and "Add a channel", while the team's plan lets anything be added.
    private fun renderFoot(
        group: LinearLayout,
        list: TeamChannelList,
    ) {
        if (!list.canChange) return
        val foot = views.row(group, null)
        foot.addView(views.secondary(string(R.string.team_channels_anyone)))
        val open = source.sheet == Sheet.Add || source.sheet == Sheet.Webhook
        views.buttons(foot, views.button(string(R.string.team_channels_add), enabled = !open) { source.openAdd() })
    }

    // =============
    // = The sheet =
    // =============

    private fun renderSheet(
        group: LinearLayout,
        list: TeamChannelList,
        now: Long,
    ) {
        val sheet = source.sheet ?: return
        val box = box()
        box.tag = TAG_SHEET
        group.addView(box, wide().apply { topMargin = dp(10) })
        val channelId = sheet.channelId
        val channel = channelId?.let { list.channel(it) }
        if (channelId != null && channel == null) {
            box.addView(views.secondary(string(R.string.team_channels_gone)))
            done(box)
            return
        }
        when (sheet) {
            Sheet.Add -> renderAdd(box)
            Sheet.Webhook -> renderWebhook(box)
            is Sheet.Secret -> renderSecret(box, sheet.secret)
            is Sheet.Folders -> {
                renderFolders(box, requireNotNull(channel))
                done(box)
            }
            is Sheet.Picker -> renderPicker(box, list, sheet.workspaceId)
            is Sheet.Picked -> {
                renderFolders(box, requireNotNull(channel))
                renderPreview(box, channel)
                done(box)
            }
            is Sheet.Preview -> {
                renderPreview(box, requireNotNull(channel))
                done(box)
            }
        }
    }

    private fun heading(
        box: LinearLayout,
        text: CharSequence,
    ) = box.addView(views.text(text, 15f, bold = true).apply { setPadding(0, dp(4), 0, 0) })

    private fun done(box: LinearLayout) {
        views.buttons(box, views.button(string(R.string.team_notify_test_done), TeamSheetViews.Kind.MAIN) { source.closeSheet() })
    }

    // TeamChannelViews.kt: "Add a channel" while Slack is offered: Slack, with the admin line, or a webhook.
    private fun renderAdd(box: LinearLayout) {
        heading(box, string(R.string.team_channels_kind_slack))
        box.addView(views.secondary(string(R.string.team_channels_slack_blurb)))
        val installing = TeamChannelsSource.SLACK in source.busy
        val addToSlack = string(R.string.team_channels_add_to_slack)
        views.buttons(box, views.button(addToSlack, TeamSheetViews.Kind.MAIN, !installing) { source.addToSlack() })
        box.addView(views.secondary(string(R.string.team_channels_slack_admin)).apply { setPadding(0, dp(2), 0, dp(8)) })
        heading(box, string(R.string.team_channels_kind_webhook))
        box.addView(views.secondary(string(R.string.team_channels_webhook_blurb)))
        views.buttons(
            box,
            views.button(string(R.string.team_channels_add_webhook)) { source.openWebhook() },
            views.button(string(R.string.team_cancel)) { source.closeSheet() },
        )
        renderProviderButtons(box)
    }

    /** TeamChannelViews.kt: Step 19 provider channel shortcuts (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list). */
    private fun renderProviderButtons(box: LinearLayout) {
        heading(box, string(R.string.team_channels_other_providers_title))
        box.addView(views.secondary(string(R.string.team_channels_other_providers_hint)))
        val providerFlow = flow(box)
        for (provider in TeamAlertProviderKind.entries) {
            val meta = TeamAlertRules.providerMetadata(provider)
            providerFlow.addView(
                views.button(string(meta.labelRes)) {
                    activity.alertsViews.showConnectProviderDialog(provider)
                },
            )
        }
    }

    // TeamChannelViews.kt: a webhook's name and https address, each refusal under the field it is about, what was typed
    // kept by the source until it saved.
    private fun renderWebhook(box: LinearLayout) {
        heading(box, string(R.string.team_channels_add_webhook))
        val busy = TeamChannelsSource.WEBHOOK in source.busy
        box.addView(
            views.input(source.nameDraft, R.string.team_channels_name) { source.nameDraft = it }.apply {
                tag = "channels_webhook_name"
                inputType = TEXT
                isEnabled = !busy
            },
        )
        source.error(TeamChannelsSource.NAME_FIELD)?.let { box.addView(views.error(it.message)) }
        box.addView(
            views.input(source.addressDraft, R.string.team_channels_address) { source.addressDraft = it }.apply {
                tag = "channels_webhook_address"
                inputType = ADDRESS
                isEnabled = !busy
            },
        )
        source.error(TeamChannelsSource.ADDRESS_FIELD)?.let { box.addView(views.error(it.message)) }
        box.addView(views.secondary(string(R.string.team_channels_webhook_hint)).apply { setPadding(0, dp(4), 0, 0) })
        val create = string(if (busy) R.string.team_channels_creating else R.string.team_channels_create)
        views.buttons(
            box,
            views.button(create, TeamSheetViews.Kind.MAIN, !busy) { source.createWebhook() },
            views.button(string(R.string.team_cancel), enabled = !busy) { source.closeSheet() },
        )
        source.error(TeamChannelsSource.WEBHOOK)?.let { box.addView(views.error(it.message)) }
        renderProviderButtons(box)
    }

    // TeamChannelViews.kt: a signing secret, shown once, with Copy; a webhook just connected has "Which folders post
    // here?" under it. The secret is drawn from the open sheet alone.
    private fun renderSecret(
        box: LinearLayout,
        secret: TeamChannelsSource.ChannelSecret,
    ) {
        val title = if (secret.rolled) R.string.team_channels_secret_rolled_title else R.string.team_channels_secret_ready
        heading(box, string(title, secret.name))
        val once = if (secret.rolled) R.string.team_channels_secret_rolled_once else R.string.team_channels_secret_once
        box.addView(views.text(string(once), 14f))
        box.addView(
            views.text(secret.secret, 14f).apply {
                typeface = Typeface.MONOSPACE
                setTextIsSelectable(true)
                importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
                contentDescription = string(R.string.team_channels_secret_label)
                background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
                setPadding(dp(10), dp(8), dp(10), dp(8))
            },
            wide().apply { topMargin = dp(6) },
        )
        views.buttons(box, views.button(string(R.string.team_join_link_copy)) { source.copySecret(secret) })
        box.addView(views.secondary(string(R.string.team_channels_secret_how)).apply { setPadding(0, dp(4), 0, 0) })
        val channel = source.list?.channel(secret.channelId)
        if (!secret.rolled && channel != null) renderFolders(box, channel)
        done(box)
    }

    /**
     * "Which folders post here?": a chip for each team folder, saved at once through the rule editor. A chip with a line
     * under it (its folder's rule is Off, or its save was refused) stands on its own, its line at full width below it,
     * so a line that wraps takes every line it needs before the next chip (iOS drew the next chip over such a line).
     */
    private fun renderFolders(
        box: LinearLayout,
        channel: TeamChannel,
    ) {
        heading(box, string(R.string.team_channels_folders_title, channel.title))
        val chips = source.folderChips(channel.channelId, words.topFolder)
        if (chips == null) {
            box.addView(views.secondary(string(R.string.team_loading)))
            return
        }
        val row = TeamChannelsSource.folderRow(channel.channelId)
        var run = mutableListOf<TeamSheetViews.ChipItem>()

        fun flush() {
            if (run.isNotEmpty()) views.chips(box, run, activity.dark)
            run = mutableListOf()
        }
        for (chip in chips) {
            val busy = editor.isBusy(chip.place)
            val item = TeamSheetViews.ChipItem(chip.title, chip.on, !chip.offRule && !busy) { source.toggleFolder(chip, channel.channelId) }
            val refusal = editor.refusal(chip.place, row)
            val line = refusal?.let { it.message ?: string(it.text) } ?: string(R.string.team_channels_folder_off).takeIf { chip.offRule }
            if (line == null) {
                run += item
                continue
            }
            flush()
            views.chips(box, listOf(item), activity.dark)
            box.addView(if (refusal != null) views.error(line) else views.secondary(line).apply { setPadding(0, 0, 0, dp(4)) })
        }
        flush()
        box.addView(views.secondary(string(R.string.team_channels_folders_hint)).apply { setPadding(0, dp(6), 0, 0) })
    }

    // TeamChannelViews.kt: "Pick a channel in Harbor Dispatch Slack": the search, Slack's channels (a lock on a private
    // one, "Added" on one the team has, which can't be picked), the note when Slack had more, the line about private
    // channels and Refresh the list.
    private fun renderPicker(
        box: LinearLayout,
        list: TeamChannelList,
        workspaceId: Long,
    ) {
        val workspace = list.shownWorkspaces.firstOrNull { it.workspaceId == workspaceId }
        if (workspace == null) {
            box.addView(views.secondary(string(R.string.team_channels_workspace_gone)))
            done(box)
            return
        }
        heading(box, string(R.string.team_channels_picker_title, workspace.name.orEmpty()))
        val picker = source.picker
        box.addView(
            views.input(source.pickerQuery, R.string.team_channels_picker_search) {
                source.pickerQuery = it
                activity.render()
            }.apply {
                tag = "channels_picker_search"
                inputType = TEXT
            },
        )
        if (picker?.more == true) {
            box.addView(views.secondary(string(R.string.team_channels_picker_more)).apply { setPadding(0, dp(4), 0, 0) })
        }
        val rows = source.pickerRows
        when {
            picker == null || picker.loading -> box.addView(views.secondary(string(R.string.team_channels_picker_reading)))
            picker.error != null -> box.addView(views.error(picker.error))
            picker.channels.isEmpty() -> box.addView(views.secondary(string(R.string.team_channels_picker_none)))
            rows.isEmpty() -> box.addView(views.secondary(string(R.string.team_channels_picker_no_match)))
        }
        val busy = TeamChannelsSource.SLACK_PICK in source.busy
        if (picker?.loading == false) rows.forEach { renderPickerRow(box, it, busy) }
        source.error(TeamChannelsSource.SLACK_PICK)?.let { box.addView(views.error(it.message)) }
        box.addView(views.secondary(string(R.string.team_channels_picker_private)).apply { setPadding(0, dp(8), 0, 0) })
        views.buttons(
            box,
            views.button(string(R.string.team_channels_picker_refresh), enabled = picker?.loading != true) {
                source.loadPicker(workspaceId, refresh = true)
            },
            views.button(string(R.string.team_cancel)) { source.closeSheet() },
        )
    }

    private fun renderPickerRow(
        box: LinearLayout,
        row: TeamSlackRules.PickerRow,
        busy: Boolean,
    ) {
        val color = if (row.picked) colors.textSecondary else colors.textPrimary
        val pieces = mutableListOf<View>(views.fill(row.name, 15f, color, bold = true))
        if (row.isPrivate) {
            pieces +=
                views.glyph(R.drawable.ic_team_channel_lock, colors.textSecondary, 16).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                    contentDescription = string(R.string.team_channels_private)
                }
        }
        val note =
            when {
                row.picked -> string(R.string.team_channels_picker_added)
                row.members != null ->
                    activity.resources.getQuantityString(
                        R.plurals.team_channels_picker_members,
                        row.members,
                        NumberFormat.getIntegerInstance().format(row.members),
                    )
                else -> null
            }
        note?.let { pieces += views.word(it, 13f, colors.textSecondary) }
        val line =
            views.line(*pieces.toTypedArray()).apply {
                setPadding(0, dp(10), 0, dp(10))
                val canPick = !row.picked && !busy
                isClickable = canPick
                isFocusable = canPick
                alpha = if (row.picked) 0.7f else 1f
                if (canPick) {
                    background = views.rounded(colors.inputBackground, colors.inputBackground, 0)
                    setOnClickListener { source.pick(row) }
                }
            }
        box.addView(line, wide())
    }

    // TeamChannelViews.kt: how a story's post looks in Slack, drawn in the app from example words (contract section 10,
    // "What a Slack channel is posted"): the title, the text, the site and the rule's folder, why Focus for a Focus
    // rule, and the button, which does nothing here.
    private fun renderPreview(
        box: LinearLayout,
        channel: TeamChannel,
    ) {
        heading(box, string(R.string.team_channels_preview_title))
        val post = source.post(channel, words)
        val card =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        card.addView(views.text(string(R.string.team_channels_preview_story), 15f, colors.accent, bold = true))
        val excerpt = TeamSlackRules.excerpt(string(R.string.team_channels_preview_text))
        card.addView(views.text(excerpt, 14f).apply { setPadding(0, dp(2), 0, 0) })
        val context = listOfNotNull(string(R.string.team_channels_preview_site), post.folder).joinToString("  ·  ")
        card.addView(views.secondary(context).apply { setPadding(0, dp(4), 0, 0) })
        if (post.focus) {
            val why = string(R.string.team_channels_preview_focus_why)
            card.addView(views.secondary(string(R.string.team_channels_preview_focus, why)))
        }
        card.addView(
            views.word(string(R.string.team_channels_preview_open), 13f, colors.textPrimary, bold = true).apply {
                background = views.rounded(colors.inputBackground, colors.cardBorder, 4)
                setPadding(dp(10), dp(4), dp(10), dp(4))
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) },
        )
        box.addView(card, wide().apply { topMargin = dp(6) })
        if (post.focus) box.addView(views.secondary(string(R.string.team_channels_preview_focus_note)).apply { setPadding(0, dp(4), 0, 0) })
        box.addView(views.secondary(string(R.string.team_channels_preview_note)).apply { setPadding(0, dp(4), 0, 0) })
    }

    companion object {
        const val TAG_GROUP = "team_channels_group"
        const val TAG_SHEET = "team_channels_sheet"

        // TeamChannelViews.kt: a name is typed as a sentence; an address as a web address, never corrected.
        private const val TEXT = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        private const val ADDRESS =
            InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
    }
}
