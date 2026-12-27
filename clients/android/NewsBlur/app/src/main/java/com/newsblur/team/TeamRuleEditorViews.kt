package com.newsblur.team

import android.content.res.ColorStateList
import android.text.InputType
import android.text.SpannableStringBuilder
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import androidx.annotation.StringRes
import androidx.appcompat.widget.SwitchCompat
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamRuleEditor.Place
import com.newsblur.util.UIUtils
import java.util.TimeZone

/**
 * TeamRuleEditorViews.kt: the Notifications group of a team folder's settings and of a site's own level in the Folders
 * tab (TeamFoldersPane.kt), the web's reader_team.js make_rule_* rows, drawn with TeamSheetViews.kt in the theme's
 * colours: who set the rule, Notify with the estimate under it, Who gets them, How, Also post to (the team's channels,
 * TeamChannels.kt), Can teammates turn them off?, How often, Reach, and the way to remove it, asked in place. Everyone
 * who gets the folder sees every control live, a member whose other groups are read only too. What each control does
 * is TeamRuleEditorSource.kt's.
 */
class TeamRuleEditorViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val editor get() = activity.ruleEditor
    private val notify get() = activity.notify

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun said(sentence: Sentence): CharSequence = views.sentence(sentence)

    private fun joined(sentences: List<Sentence>): CharSequence = sentences.map(::said).joinTo(SpannableStringBuilder(), " ")

    private val formats by lazy { TeamNotifyViews.formats(activity) }

    val words by lazy { TeamNotifyRules.PlaceWords(string(R.string.team_notify_a_site), string(R.string.team_notify_top_folder)) }

    private fun memberNames(ids: List<Long>): List<String> {
        val members = activity.team?.members.orEmpty()
        return ids.mapNotNull { id -> members.firstOrNull { it.userId == id }?.username }
    }

    private fun refusal(
        row: LinearLayout,
        place: Place,
        name: String,
    ) {
        editor.refusal(place, name)?.let { row.addView(views.error(it.message ?: string(it.text))) }
    }

    private fun quiet(
        row: LinearLayout,
        text: CharSequence,
    ) {
        row.addView(views.secondary(text).apply { setPadding(0, dp(6), 0, 0) })
    }

    /**
     * The group for a place: folder is the folder whose settings are open (for a site, the one it was opened from), and
     * listing the team's folders, which say who gets the place and the folders holding a site.
     */
    fun render(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        place: Place,
    ) {
        val group = views.group(content, string(if (place.isSite) R.string.team_rule_group_site else R.string.team_tab_notifications))
        group.tag = TAG_GROUP
        if (notify.listing == null) {
            val error = notify.error
            if (error != null && !notify.loading) {
                group.addView(views.error(error))
                views.buttons(group, views.button(string(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { notify.load() })
            } else {
                group.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(8), 0, dp(4)) })
            }
            return
        }
        val saved = editor.savedRule(place)
        val shown = editor.shown(place)
        val above = editor.ruleAbove(place)
        if (saved != null) renderProvenance(group, saved)
        renderNotify(group, listing, folder, place, saved, shown, above)
        if (shown != null && shown.sends) {
            val folders = placeFolders(listing, folder, place)
            renderAudience(group, listing, folders, place, shown)
            renderHow(group, place, shown)
            renderPost(group, place)
            renderRequired(group, place, shown)
            renderFrequency(group, place, shown)
            renderEscalate(group, folder, place, shown)
            renderActiveSchedule(group, place, shown)
            if (saved != null) TeamRuleEditor.ruleReach(notify.checkup, saved, formats)?.let { renderReach(group, saved, it) }
        }
        if (saved != null) renderFoot(group, place, saved, above)
    }

    // TeamRuleEditorViews.kt: the people who get the place: for a site, everyone who gets any team folder holding it.
    private fun placeFolders(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        place: Place,
    ): List<TeamListedFolder> {
        val site = place.feedId?.let { id -> folder.sites.firstOrNull { it.feedId == id } } ?: return listOf(folder)
        return listOf(folder) + site.alsoIn.mapNotNull { TeamFolderRules.listedFolder(listing, it) }
    }

    private fun renderProvenance(
        group: LinearLayout,
        rule: NotifyRule,
    ) {
        val row = views.row(group, null)
        val lines = TeamRuleEditor.provenance(rule, editor.notes[rule.ruleId], System.currentTimeMillis(), formats) +
            Sentence(text = R.string.team_rule_anyone_can_change)
        val face =
            ImageView(activity).apply {
                setImageDrawable(TeamFaces.drawable(rule.setBy?.username.orEmpty(), activity.dark, dp(24)))
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                layoutParams = LinearLayout.LayoutParams(dp(24), dp(24))
            }
        row.addView(views.line(face, views.fill(joined(lines), 14f)))
        row.addView(views.link(string(R.string.team_rule_see_activity)) { activity.selectTab(TeamDialogActivity.Tab.ACTIVITY, read = true) })
    }

    private fun renderNotify(
        group: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        place: Place,
        saved: NotifyRule?,
        shown: TeamRuleEditor.Shown?,
        above: NotifyRule?,
    ) {
        val site = place.isSite
        val aboveName = above?.let { TeamNotifyRules.placeName(it.place, words) }.orEmpty()
        val hint = string(if (site) R.string.team_rule_notify_site_hint else R.string.team_rule_notify_folder_hint, place.title)
        val row = views.row(group, string(R.string.team_rule_notify), hint)
        val busy = editor.isBusy(place)
        val aboveSentences = above?.let { joined(TeamNotifyRules.ruleSentences(it, ::memberNames)) }
        val chosen = TeamRuleEditor.shownTrigger(shown, site, above != null)
        for (value in TeamRuleEditor.triggerValues(site, above != null)) {
            val (title, tip) =
                when (value) {
                    TeamRuleEditor.SAME -> {
                        val word = above?.let { string(TeamRuleEditor.triggerWord(it.trigger)) } ?: string(R.string.team_rule_no_notifications)
                        // TeamRuleEditorViews.kt: the covering rule's sentences show on the card only while the place has
                        // its own rule; otherwise the note under the cards says them.
                        val tip = if (shown != null && aboveSentences != null) "$word\n$aboveSentences" else word
                        (if (site) string(R.string.team_rule_same_folder) else string(R.string.team_rule_same_as, aboveName)) to tip
                    }
                    TeamRuleEditor.OFF -> {
                        val title =
                            when {
                                site -> string(R.string.team_rule_off_site)
                                above != null -> string(R.string.team_rule_off_inner)
                                else -> string(R.string.team_rule_off)
                            }
                        val tip =
                            when {
                                above == null -> string(if (site) R.string.team_rule_off_site_tip_none else R.string.team_rule_off_folder_tip_none)
                                site -> string(R.string.team_rule_off_site_tip, aboveName)
                                else -> string(R.string.team_rule_off_folder_tip, aboveName)
                            }
                        title to tip
                    }
                    TeamRuleEditor.EVERY -> string(R.string.team_rule_every) to string(R.string.team_rule_every_tip)
                    else -> string(R.string.team_rule_focus) to string(R.string.team_rule_focus_tip)
                }
            views.optionCard(row, title, tip, checked = value == chosen, enabled = !busy) { editor.pickTrigger(place, value) }
        }
        if (shown != null && shown.sends) renderEstimate(row, place)
        val note: CharSequence? =
            when {
                shown?.trigger == TeamRuleEditor.OFF ->
                    string(if (site) R.string.team_notify_rule_off_site else R.string.team_notify_rule_off_folder)
                shown == null && above != null -> {
                    val covers = Sentence(text = if (site) R.string.team_rule_covers_site else R.string.team_rule_covers_folder, args = listOf(TeamActivityText.Arg.Text(aboveName)))
                    joined(listOf(covers) + TeamNotifyRules.ruleSentences(above, ::memberNames))
                }
                else -> null
            }
        note?.let { quiet(row, it) }
        if (shown == null && above == null && !site) {
            quiet(row, said(Sentence(text = R.string.team_rule_empty, args = listOf(TeamActivityText.Arg.Text(place.title)))))
        }
        if (site) siteFoldersNote(listing, folder, place)?.let { quiet(row, said(it)) }
        if (saved != null && editor.confirming == TeamRuleEditorSource.Confirming(place.key, fromFoot = false)) confirm(row, place, saved, above)
        refusal(row, place, "trigger")
    }

    private fun siteFoldersNote(
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        place: Place,
    ): Sentence? {
        val site = folder.sites.firstOrNull { it.feedId == place.feedId } ?: return null
        val titles = listOf(folder.title) + site.alsoIn.mapNotNull { TeamFolderRules.listedFolder(listing, it)?.title }
        return TeamRuleEditor.siteFoldersNote(site.title, titles)
    }

    // TeamRuleEditorViews.kt: the estimate under the cards. It keeps its height while it counts again: the last answer,
    // dimmed, and it is asked for here, once for what shows (TeamRuleEditorSource.wantEstimate).
    private fun renderEstimate(
        row: LinearLayout,
        place: Place,
    ) {
        editor.wantEstimate(place)
        val line = editor.estimateLine(place, activity.resources.configuration.locales[0]) ?: return
        val text =
            views.line(
                views.glyph(R.drawable.ic_history, colors.accent, 14),
                views.fill(joined(line.sentences), 14f),
            ).apply {
                setPadding(0, dp(8), 0, 0)
                alpha = if (line.current) 1f else 0.55f
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        row.addView(text)
        // TeamRuleEditorViews.kt: under a site's "Only Focus stories", a link to that site's trainer (TeamTraining.kt).
        TeamTraining.trainingLink(place, editor.shown(place)?.trigger, editor.estimates[place.key])?.let { feedId ->
            row.addView(views.link(string(R.string.team_training_change)) { activity.openSiteTrainer(feedId) })
        }
    }

    private fun renderAudience(
        group: LinearLayout,
        listing: TeamFolderListing,
        folders: List<TeamListedFolder>,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val site = place.isSite
        val row = views.row(group, string(R.string.team_rule_who), string(R.string.team_rule_who_hint, place.title))
        val busy = editor.isBusy(place)
        val people = listing.members.filter { member -> folders.any { TeamFolderRules.sees(it.effectiveAudience, member.userId) } }
        val assignees = folders.flatMap { it.assignees }.distinct()
        val assigned = TeamFolderRules.names(listing, assignees)
        val count = activity.resources.getQuantityString(R.plurals.team_member_count, people.size, people.size)
        views.optionCard(
            row,
            string(if (site) R.string.team_rule_everyone_site else R.string.team_rule_everyone_folder),
            string(if (site) R.string.team_rule_everyone_site_tip else R.string.team_rule_everyone_folder_tip) + "\n" + count,
            checked = shown.audience == "everyone",
            enabled = !busy,
        ) { editor.pickAudience(place, "everyone") }
        views.optionCard(
            row,
            string(R.string.team_rule_assigned),
            string(R.string.team_rule_assigned_tip) + "\n" + (if (assigned.isEmpty()) string(R.string.team_rule_assigned_nobody) else views.names(assigned)),
            checked = shown.audience == "assigned",
            enabled = !busy,
        ) { editor.pickAudience(place, "assigned") }
        val onDutyIds = folders.flatMap { it.onDuty }.distinct()
        val onDutyNames = TeamFolderRules.names(listing, onDutyIds)
        val onDutySub =
            when {
                onDutyNames.isNotEmpty() -> string(R.string.team_schedule_on_duty_now, views.names(onDutyNames))
                folders.any { it.scheduleFallback } -> string(R.string.team_schedule_on_duty_fallback)
                else -> string(R.string.team_rule_on_duty_tip)
            }
        views.optionCard(
            row,
            string(R.string.team_rule_on_duty),
            onDutySub,
            checked = shown.audience == "on_duty",
            enabled = !busy,
        ) { editor.pickAudience(place, "on_duty") }
        views.optionCard(
            row,
            string(R.string.team_folder_gets_chosen),
            string(R.string.team_folder_gets_chosen_tip),
            checked = shown.audience == "chosen",
            enabled = !busy,
        ) { editor.pickAudience(place, "chosen") }
        if (shown.audience == "chosen") {
            val items =
                people.map { member ->
                    TeamSheetViews.ChipItem(member.username, member.userId in shown.userIds, !busy, face = member.username) {
                        editor.togglePerson(place, member.userId)
                    }
                }
            views.chips(row, items, activity.dark)
            if (shown.userIds.isEmpty()) quiet(row, string(R.string.team_rule_chosen_draft))
        }
        refusal(row, place, "audience")
    }

    private fun renderHow(
        group: LinearLayout,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val row = views.row(group, string(R.string.team_rule_how), string(R.string.team_rule_how_hint))
        val busy = editor.isBusy(place)
        val items =
            TeamNotifyRules.CHANNELS.map { channel ->
                TeamSheetViews.ChipItem(string(TeamNotifyRules.channelName(channel)), shown.sends(channel), !busy) {
                    editor.toggleChannel(place, channel)
                }
            }
        views.chips(row, items, activity.dark)
        if (!shown.phone && !shown.browser && !shown.email) {
            // TeamRuleEditorViews.kt: a rule with every way off that posts to a team channel is a rule for channels alone.
            quiet(row, string(if (shown.channelIds.isNotEmpty()) R.string.team_rule_channels_only else R.string.team_rule_no_channel))
        }
        if (shown.email) quiet(row, string(R.string.team_rule_email_count))
        refusal(row, place, "channels")
    }

    /**
     * "Also post to": a chip for each of the team's channels, on where the rule posts, "Paused" on a paused one; one
     * line when the team has none; "Add a channel", which opens the Channels group's, while the list says channels can be
     * added; no row while the server gives no channel list and the rule names none (TeamChannelRules.postRow).
     */
    private fun renderPost(
        group: LinearLayout,
        place: Place,
    ) {
        val chips = editor.postChips(place) ?: return
        val row = views.row(group, string(R.string.team_rule_post), string(R.string.team_rule_post_hint))
        row.tag = TAG_POST
        if (chips.isEmpty()) {
            quiet(row, string(R.string.team_rule_post_none))
        } else {
            val busy = editor.isBusy(place)
            val paused = string(R.string.team_rule_post_paused)
            val items =
                chips.map { chip ->
                    TeamSheetViews.ChipItem(chip.name, chip.on, !busy, note = paused.takeIf { chip.paused }) {
                        editor.toggleChannelPost(place, chip.channelId)
                    }
                }
            views.chips(row, items, activity.dark)
        }
        if (notify.channels?.canChange == true) {
            row.addView(views.action(string(R.string.team_channels_add), null, true) { activity.openAddChannel() })
        }
        refusal(row, place, "post")
    }

    private fun renderRequired(
        group: LinearLayout,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val row = views.row(group, string(R.string.team_rule_required_title))
        val busy = editor.isBusy(place)
        views.optionCard(row, string(R.string.team_rule_optional_card), string(R.string.team_rule_optional_tip), !shown.required, !busy) {
            editor.pickRequired(place, false)
        }
        views.optionCard(row, string(R.string.team_rule_required_card), string(R.string.team_rule_required_tip), shown.required, !busy) {
            editor.pickRequired(place, true)
        }
        if (shown.required) {
            quiet(row, joined(listOf(Sentence(text = R.string.team_rule_required_note), Sentence(text = R.string.team_rule_required_block))))
        }
        refusal(row, place, "required")
    }

    private fun renderFrequency(
        group: LinearLayout,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val row = views.row(group, string(R.string.notification_frequency_label), string(R.string.team_rule_often_hint))
        val busy = editor.isBusy(place)
        val chosen = TeamRuleEditor.FREQUENCIES.firstOrNull { it.value == shown.frequency } ?: TeamRuleEditor.FREQUENCIES.first()
        val items =
            TeamRuleEditor.FREQUENCIES.map { option ->
                TeamSheetViews.ChipItem(string(option.label), option == chosen, !busy) { checked ->
                    if (checked) editor.pickFrequency(place, option.value)
                }
            }
        views.chips(row, items, activity.dark, single = true)
        chosen.note?.let { quiet(row, string(it)) }
        refusal(row, place, "frequency")
    }

    /** Step 18 (Q4–Q6): Escalate an unread immediate story to owner & managers who see the folder. */
    private fun renderEscalate(
        group: LinearLayout,
        folder: TeamListedFolder,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val row = views.row(group, string(R.string.team_rule_escalate_title), string(R.string.team_rule_escalate_hint))
        val isPersonal = folder.readMode == TeamState.MODE_PERSONAL
        val isImmediate = shown.frequency == "immediately"
        val enabled = !editor.isBusy(place) && !isPersonal && isImmediate
        val current = shown.escalateMinutes
        val options: List<Pair<Int?, String>> =
            listOf(null to string(R.string.team_rule_escalate_off)) +
                TeamScheduleRules.ESCALATE_MINUTES.map { m -> m to string(R.string.team_rule_escalate_minutes, m) }
        views.chips(
            row,
            options.map { (mins, label) ->
                TeamSheetViews.ChipItem(label, current == mins, enabled) { checked ->
                    if (checked) editor.pickEscalate(place, mins)
                }
            },
            activity.dark,
            single = true,
        )
        if (isPersonal) {
            quiet(row, string(R.string.team_rule_escalate_personal_note))
        } else if (!isImmediate) {
            quiet(row, string(R.string.team_rule_escalate_digest_note))
        }
        refusal(row, place, "escalate")
    }

    /** TeamRuleEditorViews.kt: Step 19 rule active-hours schedule editor (days bitmask, HH:MM window, timezone). */
    private fun renderActiveSchedule(
        group: LinearLayout,
        place: Place,
        shown: TeamRuleEditor.Shown,
    ) {
        val row = views.row(group, string(R.string.team_rule_active_hours_title), string(R.string.team_rule_active_hours_hint))
        val busy = editor.isBusy(place)
        val defaultTz = TimeZone.getDefault().id
        val draft = editor.activeScheduleDraft(place, shown, defaultTz)
        TeamAlertRules.activeScheduleSummary(shown.activeSchedule)?.let { summary ->
            row.addView(views.text(summary, 13f, colors.accent, bold = true).apply { setPadding(0, dp(2), 0, dp(4)) })
        }
        val toggle =
            SwitchCompat(activity).apply {
                text = string(R.string.team_rule_active_hours_switch)
                setTextColor(colors.textPrimary)
                isChecked = draft.enabled
                isEnabled = !busy
                val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
                thumbTintList = ColorStateList(states, intArrayOf(colors.accent, colors.textSecondary))
                trackTintList = ColorStateList(states, intArrayOf(colors.focusBackground, colors.cardBorder))
                setOnCheckedChangeListener { _, checked ->
                    if (checked == draft.enabled) return@setOnCheckedChangeListener
                    if (!checked) {
                        editor.saveActiveSchedule(place, null)
                    } else {
                        editor.updateActiveDraft(place, draft.copy(enabled = true))
                    }
                }
            }
        row.addView(toggle)
        if (draft.enabled) {
            row.addView(views.text(string(R.string.team_rule_active_hours_days), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
            val locale = TeamScheduleRules.localeOf(activity)
            views.chips(
                row,
                TeamScheduleRules.DAYS_OF_WEEK.map { day ->
                    TeamSheetViews.ChipItem(TeamScheduleRules.shortDayName(day, locale), (draft.days and day.bit) != 0, !busy) { checked ->
                        val nextDays = if (checked) (draft.days or day.bit) else (draft.days and day.bit.inv())
                        editor.updateActiveDraft(place, draft.copy(days = nextDays))
                    }
                },
                activity.dark,
            )
            row.addView(views.text(string(R.string.team_schedule_start_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
            row.addView(
                views.input(draft.startText, R.string.team_schedule_start_time) { text ->
                    editor.updateActiveDraft(place, editor.activeScheduleDraft(place, shown, defaultTz).copy(startText = text), redraw = false)
                }.apply {
                    tag = "rule_active_start:${place.key}"
                    inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                    isEnabled = !busy
                },
            )
            row.addView(views.text(string(R.string.team_schedule_end_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
            row.addView(
                views.input(draft.endText, R.string.team_schedule_end_time) { text ->
                    editor.updateActiveDraft(place, editor.activeScheduleDraft(place, shown, defaultTz).copy(endText = text), redraw = false)
                }.apply {
                    tag = "rule_active_end:${place.key}"
                    inputType = InputType.TYPE_CLASS_DATETIME or InputType.TYPE_DATETIME_VARIATION_TIME
                    isEnabled = !busy
                },
            )
            row.addView(views.text(string(R.string.team_rule_active_hours_timezone), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
            val tzChoices = (listOf(defaultTz, draft.timezone) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
            views.buttons(
                row,
                views.picker(draft.timezone, enabled = !busy) {
                    val labels = tzChoices.toTypedArray()
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_rule_active_hours_timezone)
                        .setSingleChoiceItems(labels, tzChoices.indexOf(draft.timezone)) { dialog, which ->
                            dialog.dismiss()
                            editor.updateActiveDraft(place, editor.activeScheduleDraft(place, shown, defaultTz).copy(timezone = tzChoices[which]))
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
            )
            val actionButtons = mutableListOf<View>()
            actionButtons +=
                views.button(string(if (busy) R.string.team_saving else R.string.team_rule_active_hours_save), TeamSheetViews.Kind.MAIN, enabled = !busy) {
                    val latest = editor.activeScheduleDraft(place, shown, defaultTz)
                    val startMin = TeamAlertRules.parseTime(latest.startText)
                    val endMin = TeamAlertRules.parseTime(latest.endText)
                    if (startMin == null || endMin == null) {
                        editor.saveActiveSchedule(place, TeamActiveSchedule(latest.days, -1, -1, latest.timezone))
                    } else {
                        editor.saveActiveSchedule(place, TeamActiveSchedule(latest.days, startMin, endMin, latest.timezone))
                    }
                }
            if (shown.activeSchedule != null) {
                actionButtons +=
                    views.button(string(R.string.team_rule_active_hours_clear), enabled = !busy) {
                        editor.saveActiveSchedule(place, null)
                    }
            }
            views.buttons(row, *actionButtons.toTypedArray())
        }
        refusal(row, place, "active_hours")
    }

    private fun renderReach(
        group: LinearLayout,
        rule: NotifyRule,
        reach: TeamRuleEditor.Reach,
    ) {
        val row = views.row(group, string(R.string.team_rule_reach))
        val short = reach.failing.isNotEmpty()
        val mark =
            if (short) views.glyph(R.drawable.ic_clear, colors.pausedText, 16) else views.glyph(R.drawable.ic_check, colors.matchText, 16)
        row.addView(views.line(mark, views.fill(said(TeamRuleEditor.reachSentence(reach)), 14f, bold = true)).apply { setPadding(0, dp(4), 0, 0) })
        row.addView(views.link(string(R.string.team_rule_open_checkup)) { activity.openCheckup(rule.ruleId) })
        val viewerId = activity.viewerId()
        for (missed in reach.failing) {
            val face =
                ImageView(activity).apply {
                    setImageDrawable(TeamFaces.drawable(missed.person.username.orEmpty(), activity.dark, dp(22)))
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                    layoutParams = LinearLayout.LayoutParams(dp(22), dp(22))
                }
            // TeamRuleEditorViews.kt: the reasons follow the sentence in the same text, so they read at its size.
            val text = joined(listOf(TeamRuleEditor.missedSentence(missed, viewerId)) + missed.reasons)
            row.addView(views.line(face, views.fill(text, 14f)).apply { setPadding(0, dp(8), 0, 0) })
        }
        if (reach.choices.isNotEmpty()) {
            val choices = reach.choices.map { choice -> TeamRuleEditor.choiceSentence(choice) { string(TeamNotifyRules.channelName(it)) } }
            quiet(row, joined(choices))
        }
    }

    private fun renderFoot(
        group: LinearLayout,
        place: Place,
        rule: NotifyRule,
        above: NotifyRule?,
    ) {
        val row = views.row(group, null)
        if (editor.confirming == TeamRuleEditorSource.Confirming(place.key, fromFoot = true)) {
            confirm(row, place, rule, above)
            return
        }
        row.addView(
            views.action(string(R.string.team_rule_remove), null, !editor.isBusy(place)) { editor.askRemove(place) }.apply {
                setTextColor(colors.textSecondary)
            },
        )
        refusal(row, place, "remove")
    }

    /** The question before removing, in place: what happens, then Remove or Cancel. */
    private fun confirm(
        row: LinearLayout,
        place: Place,
        rule: NotifyRule,
        above: NotifyRule?,
    ) {
        val question = said(Sentence(text = R.string.team_rule_remove_question, args = listOf(TeamActivityText.Arg.Text(place.title))))
        val reach = TeamRuleEditor.ruleReach(notify.checkup, rule, formats)
        val what = joined(TeamRuleEditor.removeSentences(rule, reach, above?.let { TeamNotifyRules.placeName(it.place, words) }))
        val busy = editor.isBusy(place)
        views.confirm(
            row,
            android.text.TextUtils.concat(question, "\n", what),
            string(if (busy) R.string.team_working else R.string.team_menu_remove),
            busy = busy,
            error = null,
            onAction = { editor.confirmRemove(place) },
            onCancel = { editor.cancelRemove() },
        )
    }

    companion object {
        const val TAG_GROUP = "team_rule_group"
        const val TAG_POST = "team_rule_post"
    }
}
