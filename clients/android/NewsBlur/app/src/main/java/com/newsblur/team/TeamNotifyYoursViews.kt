package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import androidx.annotation.StringRes
import androidx.appcompat.widget.SwitchCompat
import com.google.android.material.chip.Chip
import com.newsblur.R
import com.newsblur.domain.Feed
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.team.TeamNotifyYours.Control
import com.newsblur.team.TeamNotifyYours.OwnCheckup
import com.newsblur.util.UIUtils

/**
 * TeamNotifyYoursViews.kt: draws a teammate's own team notifications at the top of the Notifications screen
 * (activity/NotificationsActivity.kt), the web's views/team_notify_yours_view.js and team_notify_checkup_view.js: for
 * the team site the screen was opened for, "Set by your team" with a block for each rule reaching the person, "Also
 * notify me" with their own row, and the line saying what reaches them; then "From your team", each rule once; then
 * "Your checkup" with this device's line. What each part says is TeamNotifyYours.kt's; colours are the theme's
 * (design/AiClassifierPalette.kt through TeamSheetViews.kt), so every theme gets its own.
 */
class TeamNotifyYoursViews(
    private val context: Context,
    private val views: TeamSheetViews,
    private val source: TeamNotifyYoursSource,
    private val host: Host,
) {
    /** What the drawing needs from the screen. */
    interface Host {
        /** A site's title in the app's feeds, for a site's own rule. */
        fun siteTitle(feedId: Long): String?

        /** Adds the site's own row (the screen's own controls) to parent. */
        fun addOwnRow(
            parent: LinearLayout,
            feed: Feed,
        )

        /** "Open the rule": the team dialog at the rule's place, or false when the app can't find its folder. */
        fun canOpenRule(entry: NotifyEntry): Boolean

        fun openRule(entry: NotifyEntry)

        fun sendTest()

        /** This device's line, or null until it has been read. */
        fun deviceLine(): TeamNotifyYours.DeviceLine?

        fun deviceAction(action: TeamNotifyYours.DeviceAction)

        /** Draws the screen again, as a press the source refused puts its control back. */
        fun redraw()
    }

    private val colors get() = views.colors

    private val words by lazy { TeamNotifyRules.PlaceWords(string(R.string.team_notify_a_site), string(R.string.team_notify_top_folder)) }

    private val formats by lazy { TeamNotifyViews.formats(context) }

    private fun dp(value: Int) = UIUtils.dp2px(context, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = context.getString(id, *args)

    private fun said(sentence: Sentence): CharSequence = views.sentence(sentence)

    private fun place(entry: NotifyEntry): String = TeamNotifyYours.placeName(entry.place, host::siteTitle, words)

    /**
     * Draws the team's parts into content: the site's when site is a team site with rules reaching the person, then
     * "From your team" and "Your checkup" for someone on a team. True when anything was drawn.
     */
    fun render(
        content: LinearLayout,
        site: Feed?,
        feeds: Collection<Feed>,
        onTeam: Boolean,
    ): Boolean {
        val before = content.childCount
        if (site != null && TeamNotifyYours.entries(site).isNotEmpty()) renderSite(content, site)
        if (onTeam) {
            renderFromTeam(content, feeds)
            renderCheckup(content)
        }
        return content.childCount > before
    }

    // ===== A team site =====

    private fun renderSite(
        content: LinearLayout,
        site: Feed,
    ) {
        val title = site.title?.takeIf { it.isNotBlank() } ?: string(R.string.team_notify_a_site)
        content.addView(views.text(title, 18f, bold = true).apply { setPadding(dp(4), dp(12), 0, 0) })
        val blocks = views.group(content, string(R.string.team_yours_set_by_team))
        TeamNotifyYours.entries(site).forEach { renderBlock(blocks, it) }
        val own = views.group(content, string(R.string.team_yours_also_notify))
        host.addOwnRow(own, site)
        // TeamNotifyYoursViews.kt: what reaches the person from every source, as the server joined them.
        content.addView(
            views.text(said(TeamNotifyYours.resultSentence(site.notificationTypes, title)), 15f).apply {
                setPadding(dp(4), dp(10), dp(4), 0)
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            },
        )
    }

    /**
     * A rule's block: its sentence with the switch beside it, or "Required" on a line of its own; a chip for each
     * channel it names; who set it, or who required it with the way to the rule; and the choice's state.
     */
    private fun renderBlock(
        parent: LinearLayout,
        stored: NotifyEntry,
    ) {
        val entry = source.shown(stored)
        val block = TeamNotifyYours.block(entry)
        val place = place(entry)
        val row = views.row(parent, null)
        val sentence = views.fill(said(TeamNotifyYours.entrySentence(entry, place)), 15f, bold = true)
        if (block.required) {
            sentence.layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            row.addView(sentence)
            // TeamNotifyYoursViews.kt: "Required" on a line of its own under the sentence, so it stays whole at any text size.
            val required = views.text(string(R.string.team_notify_required), 13f, colors.textSecondary, bold = true)
            row.addView(required.apply { setPadding(0, dp(4), 0, 0) })
        } else {
            val toggle =
                SwitchCompat(context).apply {
                    isChecked = block.switchOn
                    contentDescription = string(R.string.team_yours_switch_label, place)
                    val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
                    thumbTintList = ColorStateList(states, intArrayOf(colors.accent, colors.textSecondary))
                    trackTintList = ColorStateList(states, intArrayOf(colors.focusBackground, colors.cardBorder))
                    setOnCheckedChangeListener { _, checked ->
                        if (checked != block.switchOn && !source.press(stored, Control.Switch)) host.redraw()
                    }
                }
            row.addView(views.line(sentence, toggle).apply { gravity = Gravity.CENTER_VERTICAL })
        }
        val chips =
            views.chips(
                row,
                block.chips.map { chip ->
                    val label = string(TeamNotifyRules.channelName(chip.channel))
                    TeamSheetViews.ChipItem(label, chip.on, enabled = !chip.locked && !block.off) {
                        if (!source.press(stored, Control.ChipOf(chip.channel))) host.redraw()
                    }
                },
                dark = false,
            )
        // TeamNotifyYoursViews.kt: a required rule's chips are on and locked, drawn at full strength so they never read
        // as off; a rule turned off keeps its chips as they were, faded, for turning it on again.
        for (index in 0 until chips.childCount) {
            (chips.getChildAt(index) as? Chip)?.alpha = if (block.required || !block.off) 1f else 0.6f
        }
        val tags =
            listOfNotNull(
                string(R.string.team_yours_on_duty_tag).takeIf { entry.onDuty },
                entry.escalateMinutes?.takeIf { it > 0 }?.let { string(R.string.team_yours_escalate_tag, it) },
                TeamAlertRules.activeScheduleSummary(entry.activeSchedule)?.let { string(R.string.team_yours_active_hours_tag, it) },
            )
        if (tags.isNotEmpty()) {
            row.addView(views.text(tags.joinToString("  ·  "), 12f, colors.accent, bold = true).apply { setPadding(0, dp(3), 0, 0) })
        }
        val lines = listOfNotNull(string(R.string.team_yours_turned_off).takeIf { !block.required && block.off }) +
            TeamNotifyYours.entryBy(entry, place).map(::said)
        lines.forEach { row.addView(views.secondary(it).apply { setPadding(0, dp(4), 0, 0) }) }
        if (block.required && host.canOpenRule(entry)) {
            row.addView(views.link(string(R.string.team_yours_open_rule)) { host.openRule(entry) })
        }
        val status =
            when {
                source.saving(entry.ruleId) -> views.secondary(string(R.string.team_saving))
                source.saved == entry.ruleId -> views.text(string(R.string.team_saved), 13f, colors.matchText, bold = true)
                else -> source.errors[entry.ruleId]?.let { views.error(it.message ?: string(R.string.team_yours_not_saved)) }
            }
        status?.let {
            it.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            row.addView(it)
        }
    }

    // ===== From your team =====

    private fun renderFromTeam(
        content: LinearLayout,
        feeds: Collection<Feed>,
    ) {
        val reaching = TeamNotifyYours.reachingMe(feeds)
        source.loadNoticeChoicesIfNeeded()
        source.loadPersonalQuietHoursIfNeeded()
        val group = views.group(content, string(R.string.team_yours_from_team))
        // TeamNotifyYoursViews.kt: Mentions and stories sent to you choices (Step 17 Q7), Schedules and alerts
        // choices (Step 18 Q14), Weekly coverage report toggle (Step 18 Q11/Q12), and Personal quiet hours (Step 19).
        renderNoticeChoicesBlock(group)
        renderScheduleNoticeChoicesBlock(group)
        renderCoverageReportBlock(group)
        renderPersonalQuietHoursBlock(group)
        reaching.forEach { renderBlock(group, it.entry) }
    }

    private fun renderNoticeChoicesBlock(group: LinearLayout) {
        val row = views.row(group, string(R.string.team_notices_choices_title), string(R.string.team_notices_choices_hint))
        val choices = source.noticeChoices
        views.chips(
            row,
            listOf(
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("phone")), choices.phone, enabled = true) {
                    source.toggleNoticeChoice("phone")
                },
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("browser")), choices.browser, enabled = true) {
                    source.toggleNoticeChoice("browser")
                },
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("email")), choices.email, enabled = true) {
                    source.toggleNoticeChoice("email")
                },
            ),
            dark = false,
        )
        val status =
            when {
                source.noticeChoicesSaving -> views.secondary(string(R.string.team_saving))
                source.noticeChoicesSaved -> views.text(string(R.string.team_saved), 13f, colors.matchText, bold = true)
                else -> source.noticeChoicesError?.let { views.error(it) }
            }
        status?.let { row.addView(it) }
    }

    private fun renderScheduleNoticeChoicesBlock(group: LinearLayout) {
        val row = views.row(group, string(R.string.team_schedule_notices_title), string(R.string.team_schedule_notices_hint))
        val choices = source.scheduleNoticeChoices
        views.chips(
            row,
            listOf(
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("phone")), choices.phone, enabled = true) {
                    source.toggleScheduleNoticeChoice("phone")
                },
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("browser")), choices.browser, enabled = true) {
                    source.toggleScheduleNoticeChoice("browser")
                },
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName("email")), choices.email, enabled = true) {
                    source.toggleScheduleNoticeChoice("email")
                },
            ),
            dark = false,
        )
        val status =
            when {
                source.scheduleNoticeChoicesSaving -> views.secondary(string(R.string.team_saving))
                source.scheduleNoticeChoicesSaved -> views.text(string(R.string.team_saved), 13f, colors.matchText, bold = true)
                else -> source.scheduleNoticeChoicesError?.let { views.error(it) }
            }
        status?.let { row.addView(it) }
    }

    private fun renderCoverageReportBlock(group: LinearLayout) {
        val enabled = source.coverageReportEnabled ?: return
        val row = views.row(group, string(R.string.team_coverage_report_title), string(R.string.team_coverage_report_hint))
        val toggle =
            SwitchCompat(context).apply {
                text = string(R.string.team_coverage_report_switch)
                setTextColor(colors.textPrimary)
                isChecked = enabled
                isEnabled = !source.coverageReportSaving
                val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
                thumbTintList = ColorStateList(states, intArrayOf(colors.accent, colors.textSecondary))
                trackTintList = ColorStateList(states, intArrayOf(colors.focusBackground, colors.cardBorder))
                setOnCheckedChangeListener { _, checked ->
                    if (checked != enabled) source.toggleCoverageReport(checked)
                }
            }
        row.addView(toggle)
        val status =
            when {
                source.coverageReportSaving -> views.secondary(string(R.string.team_saving))
                source.coverageReportSaved -> views.text(string(R.string.team_saved), 13f, colors.matchText, bold = true)
                else -> source.coverageReportError?.let { views.error(it) }
            }
        status?.let { row.addView(it) }
    }

    /** TeamNotifyYoursViews.kt: Step 19 Personal quiet hours editor under "From your team". */
    private fun renderPersonalQuietHoursBlock(group: LinearLayout) {
        val row = views.row(group, string(R.string.team_alerts_quiet_hours_personal_title), string(R.string.team_alerts_quiet_hours_personal_hint))
        val payload = source.quietHours
        val personal = payload?.personal
        val summary = TeamAlertRules.quietHoursSummary(personal) ?: string(R.string.team_alerts_quiet_hours_off)
        row.addView(
            views.text(
                summary,
                14f,
                if (personal != null) colors.accent else colors.textSecondary,
                bold = personal != null,
            ).apply { setPadding(0, dp(2), 0, dp(2)) },
        )
        TeamAlertRules.quietHoursSummary(payload?.team)?.let { teamSummary ->
            row.addView(views.secondary(string(R.string.team_alerts_quiet_hours_team_summary, teamSummary)))
        }
        val editLabel = string(if (personal != null) R.string.team_alerts_quiet_hours_edit else R.string.team_alerts_quiet_hours_set)
        val buttons = mutableListOf<View>()
        buttons +=
            views.button(editLabel, enabled = !source.quietHoursSaving) {
                TeamAlertsViews.showQuietHoursDialog(
                    context = context,
                    views = views,
                    title = string(R.string.team_alerts_quiet_hours_personal_title),
                    current = personal,
                    onSave = { startMin, endMin, tz -> source.savePersonalQuietHours(startMin, endMin, tz) },
                    onClear = { source.savePersonalQuietHours(null, null, null) },
                )
            }
        if (personal != null) {
            buttons +=
                views.button(string(R.string.team_alerts_quiet_hours_clear), enabled = !source.quietHoursSaving) {
                    source.savePersonalQuietHours(null, null, null)
                }
        }
        views.buttons(row, *buttons.toTypedArray())
        val status =
            when {
                source.quietHoursSaving -> views.secondary(string(R.string.team_saving))
                source.quietHoursSaved -> views.text(string(R.string.team_saved), 13f, colors.matchText, bold = true)
                else -> source.quietHoursError?.let { views.error(it) }
            }
        status?.let { row.addView(it) }
    }

    // ===== Your checkup =====

    private fun renderCheckup(content: LinearLayout) {
        val checkup = source.checkup
        if (checkup == OwnCheckup.Hidden) return
        val group = views.group(content, string(R.string.team_yours_checkup))
        when (checkup) {
            OwnCheckup.Loading -> {
                group.addView(views.secondary(string(R.string.team_yours_checkup_intro)).apply { setPadding(0, dp(6), 0, 0) })
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(6), 0, 0) })
            }
            is OwnCheckup.Quiet ->
                group.addView(views.text(checkup.message ?: string(R.string.team_undo_no_answer)).apply { setPadding(0, dp(6), 0, 0) })
            is OwnCheckup.Shown -> {
                group.addView(views.secondary(string(R.string.team_yours_checkup_intro)).apply { setPadding(0, dp(6), 0, 0) })
                TeamNotifyRules.CHANNELS.forEach { channel ->
                    renderCell(group, TeamNotifyYours.ownCell(checkup.person, channel, checkup.columns, words, formats))
                }
                renderDeviceLine(group)
                checkup.person.devices?.let { renderDevices(group, it) }
                views.buttons(group, views.button(string(R.string.team_notify_send_yourself_test)) { host.sendTest() })
            }
            OwnCheckup.Hidden -> Unit
        }
    }

    private fun toneColor(tone: Tone): Int =
        when (tone) {
            Tone.GOOD -> colors.matchText
            Tone.WAIT -> colors.warningText
            Tone.BAD -> colors.pausedText
            else -> colors.textSecondary
        }

    /** A state's mark, as the team dialog's checkup draws it: a check, a clock, a cross, a circle crossed out for a choice. */
    private fun mark(tone: Tone): View =
        when (tone) {
            Tone.GOOD -> views.glyph(R.drawable.ic_check, toneColor(tone), 16)
            Tone.WAIT, Tone.SENDING -> views.glyph(R.drawable.ic_history, toneColor(tone), 16)
            Tone.BAD -> views.glyph(R.drawable.ic_clear, toneColor(tone), 16)
            Tone.OFF -> views.glyph(R.drawable.ic_team_notify_off, toneColor(tone), 16)
            Tone.BLANK, Tone.NONE ->
                views.word("–", 15f, colors.textSecondary, bold = true).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                }
        }

    /** One line under a mark: what it is about in bold, then each sentence about it. */
    private fun markedLine(
        parent: LinearLayout,
        tone: Tone,
        label: CharSequence,
        word: CharSequence?,
        sentences: List<CharSequence>,
    ): LinearLayout {
        val words =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(views.text(label, 14f, bold = true))
                word?.let { addView(views.text(it, 13f, toneColor(tone), bold = true)) }
                sentences.forEach { addView(views.secondary(it)) }
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val line =
            views.line(mark(tone), words).apply {
                gravity = Gravity.TOP
                setPadding(0, dp(10), 0, 0)
            }
        parent.addView(line)
        return line
    }

    private fun renderCell(
        group: LinearLayout,
        cell: TeamNotifyYours.OwnCell,
    ) {
        val sentences =
            listOfNotNull(
                cell.reason?.let(::said),
                cell.droppedPlaces.takeIf { it.isNotEmpty() }?.let { string(R.string.team_yours_off_by_your_choice, views.names(it)) },
                string(R.string.team_notify_no_rule_sends).takeIf { !cell.used },
            )
        val line = markedLine(group, cell.tone, string(TeamNotifyRules.channelName(cell.channel)), string(cell.word), sentences)
        if (!cell.used) line.alpha = 0.6f
    }

    /** This device's line, where the web has its browser card: what Android and the app's own switch say, and the way to turn them on. */
    private fun renderDeviceLine(group: LinearLayout) {
        val device = host.deviceLine() ?: return
        markedLine(group, device.tone, string(device.title), null, listOf(string(device.sentence)))
        val label =
            when (device.action) {
                TeamNotifyYours.DeviceAction.ASK -> R.string.team_yours_allow
                TeamNotifyYours.DeviceAction.SYSTEM_SETTINGS, TeamNotifyYours.DeviceAction.APP_SETTINGS -> R.string.team_yours_open_settings
                TeamNotifyYours.DeviceAction.NONE -> return
            }
        views.buttons(group, views.button(string(label), TeamSheetViews.Kind.MAIN) { host.deviceAction(device.action) })
    }

    private fun renderDevices(
        group: LinearLayout,
        devices: List<NotifyDevice>,
    ) {
        val title = views.text(string(R.string.team_notify_devices), 13f, colors.textSecondary, bold = true)
        group.addView(title.apply { setPadding(0, dp(12), 0, 0) })
        if (devices.isEmpty()) {
            group.addView(views.secondary(string(R.string.team_notify_no_devices)))
            return
        }
        for (device in devices) {
            val view = TeamNotifyRules.deviceView(device, formats)
            val platform = string(view.platform)
            val label = view.name?.let { "$it  ·  $platform" } ?: platform
            markedLine(group, view.tone, label, null, listOf(said(view.reason)) + view.dates.map(::said))
        }
    }
}
