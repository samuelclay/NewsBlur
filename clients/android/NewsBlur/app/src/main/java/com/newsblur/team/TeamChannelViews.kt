package com.newsblur.team

import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.util.UIUtils

/**
 * TeamChannelViews.kt: the Channels group of the team dialog's Notifications tab (TeamNotifyViews.kt), drawn for
 * everyone holding a seat from the list TeamNotifySource.kt read, in the words and colours TeamChannels.kt decides: the
 * paused notice, a line for each Slack workspace, a row for each channel with its state, the places posting there and
 * who added it, and a way to the web, where channels are connected and managed. Read only: no address, hint, secret or
 * token is ever shown or asked for. Each row is a vertical stack, so actions can be added under it later.
 */
class TeamChannelViews(
    private val activity: TeamDialogActivity,
    private val notifyViews: TeamNotifyViews,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun said(sentence: Sentence): CharSequence = views.sentence(sentence)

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
        if (!list.canChange) group.addView(views.secondary(string(R.string.team_channels_plan_ended)).apply { setPadding(0, dp(6), 0, 0) })
        for (workspace in list.shownWorkspaces) renderWorkspace(group, workspace, now)
        val channels = list.shown
        if (channels.isEmpty()) {
            views.row(group, null).addView(views.secondary(string(TeamChannelRules.emptyLine(list))))
        }
        for (channel in channels) renderChannel(group, list, channel, now)
        renderFoot(group)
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
        group.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) },
        )
    }

    // TeamChannelViews.kt: "Harbor Dispatch Slack", who connected it and when, or, revoked, a red mark and what mends it.
    private fun renderWorkspace(
        group: LinearLayout,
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
    }

    private fun renderChannel(
        group: LinearLayout,
        list: TeamChannelList,
        channel: TeamChannel,
        now: Long,
    ) {
        val row = views.row(group, null)
        row.tag = "channel:${channel.channelId}"
        val glyph =
            if (channel.isSlack) {
                slackGlyph()
            } else {
                views.glyph(R.drawable.ic_team_channel_webhook, colors.textSecondary, 18).apply { kind(this, false) }
            }
        val pieces = mutableListOf(glyph, views.fill(channel.title, 15f, bold = true))
        if (channel.isSlack && channel.isPrivate == true) {
            pieces +=
                views.glyph(R.drawable.ic_team_channel_lock, colors.textSecondary, 16).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                    contentDescription = string(R.string.team_channels_private)
                }
        }
        row.addView(views.line(*pieces.toTypedArray()))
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

    // TeamChannelViews.kt: channels are connected and managed on the web: the team's Notifications tab on the site the
    // app is signed in to, opened in the device's browser.
    private fun renderFoot(group: LinearLayout) {
        val foot = views.row(group, null)
        foot.addView(views.secondary(string(R.string.team_channels_on_web)))
        val address = TeamChannelRules.webAddress(APIConstants.buildUrl("")) ?: return
        views.buttons(
            foot,
            views.button(string(R.string.team_channels_manage_on_web)) { UIUtils.openSystemDefaultBrowser(activity, Uri.parse(address)) },
        )
    }

    companion object {
        const val TAG_GROUP = "team_channels_group"
    }
}
