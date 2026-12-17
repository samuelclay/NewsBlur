package com.newsblur.team

import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.widget.ImageView
import android.widget.LinearLayout
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.util.UIUtils
import java.util.TimeZone

/**
 * TeamNotifyViews.kt: draws the team dialog's Notifications tab (TeamDialogActivity.kt) from what TeamNotifySource.kt
 * holds, in the words and colours TeamNotifyRules.kt decides: the test sheet when it is open, the callout, the checkup
 * by folder or by channel with what a teammate's line opens, the legend, the rules (read only), the team's channels
 * (TeamChannelViews.kt, with their actions) and the limits. On a
 * phone the checkup by folder is a card for each rule with a line for each teammate, and by channel a card for each
 * teammate with a line for each channel, where the web draws a grid: the same lists Coverage draws on a phone
 * (TeamCoverageViews.kt). Colours are the theme's (design/AiClassifierPalette.kt), so every theme gets its own.
 */
class TeamNotifyViews(
    private val activity: TeamDialogActivity,
    private val source: TeamNotifySource,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun said(sentence: Sentence): CharSequence = views.sentence(sentence)

    private val viewerId get() = activity.viewerId()

    private val words by lazy { TeamNotifyRules.PlaceWords(string(R.string.team_notify_a_site), string(R.string.team_notify_top_folder)) }

    private val formats by lazy { formats(activity) }

    companion object {
        private const val TAG_RULE_CARD = "team_notify_rule_card:"

        /** Days and times in the reader's zone and language, the year only when it isn't this year's. */
        fun formats(context: android.content.Context): TeamNotifyRules.Formats {
            val locale = context.resources.configuration.locales[0]
            val time = if (android.text.format.DateFormat.is24HourFormat(context)) "Hm" else "hm"
            return TeamNotifyRules.Formats(
                TimeZone.getDefault(),
                locale,
                System.currentTimeMillis(),
                android.text.format.DateFormat.getBestDateTimePattern(locale, "MMMMd"),
                android.text.format.DateFormat.getBestDateTimePattern(locale, "yMMMMd"),
                android.text.format.DateFormat.getBestDateTimePattern(locale, time),
            )
        }
    }

    fun render(content: LinearLayout) {
        val listing = source.listing
        val checkup = source.checkup
        if (listing == null || checkup == null) {
            val error = source.error
            if (error != null && !source.loading) {
                content.addView(views.error(error))
                views.buttons(content, views.button(string(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { source.load() })
            } else {
                content.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(12), 0, 0) })
            }
            return
        }
        source.readAt?.let { content.addView(views.secondary(string(R.string.team_notify_as_of, formats.time(it))).apply { setPadding(0, dp(8), 0, 0) }) }
        source.error?.let { content.addView(views.error(it)) }
        val columns = TeamNotifyRules.columns(checkup.rules)
        source.sheet?.let { renderSheet(content, it) }
        renderCallout(content, checkup, columns)
        renderCheckup(content, checkup, columns)
        renderRules(content, listing)
        // TeamNotifyViews.kt: Step 19 keyword & spike alerts (TeamAlertsViews.kt).
        activity.alertsViews.renderKeywordAlertsSection(content)
        // TeamNotifyViews.kt: the team's channels between the rules and the limits, only once the server gave the list.
        source.channels?.let { TeamChannelViews(activity, this).render(content, it) }
        // TeamNotifyViews.kt: Step 19 quiet hours and alert settings (TeamAlertsViews.kt).
        activity.alertsViews.renderQuietHoursSection(content)
        activity.alertsViews.renderAlertSettingsSection(content)
        renderLimits(content, listing)
    }

    // ===== Marks =====

    internal fun toneColor(tone: Tone): Int =
        when (tone) {
            Tone.GOOD -> colors.matchText
            Tone.WAIT -> colors.warningText
            Tone.BAD -> colors.pausedText
            else -> colors.textSecondary
        }

    /** A state's mark: a check, a clock, a cross, a circle crossed out for a teammate's own choice, a dash for nothing. */
    internal fun mark(tone: Tone): View =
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

    private fun face(username: String?): ImageView =
        ImageView(activity).apply {
            setImageDrawable(TeamFaces.drawable(username.orEmpty(), activity.dark, dp(22)))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            layoutParams = LinearLayout.LayoutParams(dp(22), dp(22))
        }

    private fun clickable(
        view: View,
        description: CharSequence?,
        onClick: () -> Unit,
    ): View =
        view.apply {
            isClickable = true
            isFocusable = true
            contentDescription = description
            setOnClickListener { onClick() }
        }

    private fun personName(person: NotifyCheckupPerson): String = person.username ?: string(R.string.team_notify_a_former_teammate)

    // ===== The callout =====

    private fun renderCallout(
        content: LinearLayout,
        checkup: NotifyCheckup,
        columns: List<NotifyRule>,
    ) {
        if (columns.isEmpty()) {
            // TeamNotifyViews.kt: rules are made in a folder's settings, so the line leads to the folders.
            val box = views.notice(content, null, string(R.string.team_notify_no_rules))
            box.addView(views.link(string(R.string.team_rule_choose_folder)) { activity.chooseFolder() })
            return
        }
        val problems = TeamNotifyRules.callout(checkup, columns, formats)
        if (problems.isEmpty()) {
            views.notice(content, null, string(R.string.team_notify_all_clear))
            return
        }
        val box = views.notice(content, said(TeamNotifyRules.calloutTitle(problems.size)), null, warning = true)
        for (problem in problems) {
            box.addView(views.text(said(TeamNotifyRules.calloutLine(problem, viewerId, words))).apply { setPadding(0, dp(8), 0, 0) })
            problem.reasons.forEach { box.addView(views.secondary(said(it))) }
            views.buttons(box, testButton(problem.person))
        }
    }

    private fun testButton(person: NotifyCheckupPerson) =
        views.button(said(TeamNotifyRules.testButton(person, viewerId))) {
            source.openTest(person.userId, viewerId)
            activity.scrollContentTo(0)
        }

    // ===== The checkup =====

    private fun renderCheckup(
        content: LinearLayout,
        checkup: NotifyCheckup,
        columns: List<NotifyRule>,
    ) {
        content.addView(views.text(string(R.string.team_notify_checkup), 13f, colors.textSecondary, bold = true).apply { setPadding(dp(4), dp(16), 0, dp(2)) })
        val layout = source.layout
        val choices = listOf(TeamNotifyRules.Layout.FOLDERS to R.string.team_notify_by_folder, TeamNotifyRules.Layout.CHANNELS to R.string.team_notify_by_channel)
        views.chips(
            content,
            choices.map { (choice, label) ->
                TeamSheetViews.ChipItem(string(label), choice == layout, true) { checked -> if (checked) source.chooseLayout(choice) }
            },
            activity.dark,
            single = true,
        )
        views.buttons(
            content,
            views.button(string(R.string.team_notify_send_a_test)) {
                source.openTest(null, viewerId)
                activity.scrollContentTo(0)
            },
        )
        val people = checkup.people.orEmpty()
        if (layout == TeamNotifyRules.Layout.FOLDERS) {
            columns.forEach { rule -> renderRuleCard(content, rule, people, columns) }
        } else {
            people.forEach { person -> renderPersonCard(content, person, columns) }
        }
        renderLegend(content, layout)
    }

    /** By folder: a card for a rule, with a line for each teammate saying what it does for them. */
    private fun renderRuleCard(
        content: LinearLayout,
        rule: NotifyRule,
        people: List<NotifyCheckupPerson>,
        columns: List<NotifyRule>,
    ) {
        val place = TeamNotifyRules.placeName(rule.place, words)
        val card = views.group(content, place)
        card.tag = "$TAG_RULE_CARD${rule.ruleId}"
        // TeamNotifyViews.kt: the rule "Open the checkup" came from is lit, and brought into view once drawn.
        if (source.litRule == rule.ruleId) {
            val accent = colors.accent
            card.background = views.rounded(colors.cardBackground, accent).apply { setStroke(dp(2), accent) }
            if (source.litScroll == rule.ruleId) {
                source.litScroll = null
                activity.scrollToTag("$TAG_RULE_CARD${rule.ruleId}")
            }
        }
        val trigger = TeamNotifyRules.ruleSentences(rule) { emptyList() }.first()
        card.addView(
            views.line(
                views.fill(said(trigger), 13f, colors.textSecondary),
                views.word(string(if (rule.required) R.string.team_notify_required else R.string.team_notify_optional), 12f, colors.textSecondary, bold = true),
            ).apply { setPadding(0, dp(4), 0, dp(2)) },
        )
        for (person in people) {
            val cell = TeamNotifyRules.cellOf(person, rule)
            val view = TeamNotifyRules.cellView(cell)
            val word = TeamNotifyRules.cellWord(view)
            val state = if (word != 0) string(word) else string(R.string.team_notify_word_not_for_them)
            val name =
                clickable(views.fill(personName(person), 14f, bold = true), personName(person)) {
                    source.open(TeamNotifySource.Detail.Person(person.userId, rule.ruleId))
                }
            val stateViews = listOfNotNull(mark(view.tone), word.takeIf { it != 0 }?.let { views.word(string(it), 13f, toneColor(view.tone)) })
            val cellPart = views.line(*stateViews.toTypedArray())
            clickable(cellPart, string(R.string.team_notify_cell_word, place, state)) {
                source.open(TeamNotifySource.Detail.Cell(person.userId, rule.ruleId))
            }
            card.addView(views.line(face(person.username), name, cellPart).apply { setPadding(0, dp(8), 0, 0) })
            when (source.detail) {
                TeamNotifySource.Detail.Cell(person.userId, rule.ruleId) -> renderCellDetail(card, person, rule, cell)
                TeamNotifySource.Detail.Person(person.userId, rule.ruleId) -> renderPersonDetail(card, person, null, columns)
                else -> Unit
            }
        }
    }

    /** By channel: a card for a teammate, with a line for each channel and the rules that reach them. */
    private fun renderPersonCard(
        content: LinearLayout,
        person: NotifyCheckupPerson,
        columns: List<NotifyRule>,
    ) {
        val card = views.group(content, null).apply { (layoutParams as? ViewGroup.MarginLayoutParams)?.topMargin = dp(8) }
        val name =
            clickable(views.fill(personName(person), 15f, bold = true), personName(person)) {
                source.open(TeamNotifySource.Detail.Person(person.userId))
            }
        card.addView(views.line(face(person.username), name).apply { setPadding(0, dp(6), 0, 0) })
        if (source.detail == TeamNotifySource.Detail.Person(person.userId)) renderPersonDetail(card, person, null, columns)
        for (channel in TeamNotifyRules.CHANNELS) {
            val cell = TeamNotifyRules.channelCell(person, channel, columns)
            val label = string(TeamNotifyRules.channelName(channel))
            val line =
                views.line(
                    views.fill(label, 14f),
                    mark(cell.tone),
                    views.word(string(cell.word), 13f, toneColor(cell.tone)),
                ).apply {
                    setPadding(0, dp(8), 0, 0)
                    if (!cell.used) alpha = 0.6f
                }
            clickable(line, string(R.string.team_notify_cell_word, label, string(cell.word))) {
                source.open(TeamNotifySource.Detail.Channel(person.userId, channel))
            }
            card.addView(line)
            when {
                !cell.used -> card.addView(views.secondary(string(R.string.team_notify_no_rule_sends)))
                cell.dropped.isNotEmpty() ->
                    card.addView(views.secondary(string(R.string.team_notify_off_by_choice, views.names(cell.dropped.map { TeamNotifyRules.placeName(it.place, words) }))))
            }
            if (source.detail == TeamNotifySource.Detail.Channel(person.userId, channel)) renderPersonDetail(card, person, channel, columns)
        }
        val reaching = TeamNotifyRules.reaching(person, columns).map { TeamNotifyRules.placeName(it.place, words) }
        card.addView(views.text(string(R.string.team_notify_rules_reaching), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(10), 0, 0) })
        card.addView(views.secondary(if (reaching.isEmpty()) string(R.string.team_notify_none) else views.names(reaching)))
    }

    private fun detailBox(parent: LinearLayout): LinearLayout {
        val box =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }
        parent.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) },
        )
        return box
    }

    /** One line of a detail: the state's mark, what it is about, and the sentence saying why. */
    private fun detailLine(
        box: LinearLayout,
        tone: Tone,
        label: CharSequence,
        sentence: CharSequence,
    ) {
        val words =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                addView(views.text(label, 14f, bold = true))
                addView(views.secondary(sentence))
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        box.addView(views.line(mark(tone), words).apply { gravity = Gravity.TOP; setPadding(0, dp(6), 0, 0) })
    }

    private fun detailButtons(
        box: LinearLayout,
        person: NotifyCheckupPerson,
    ) {
        views.buttons(
            box,
            testButton(person),
            views.button(string(R.string.team_notify_close)) { source.detail?.let(source::open) },
        )
    }

    /** A cell opened: the sentence for it, then each channel the rule names with its reason, or that they dropped it. */
    private fun renderCellDetail(
        parent: LinearLayout,
        person: NotifyCheckupPerson,
        rule: NotifyRule,
        cell: NotifyCell?,
    ) {
        val box = detailBox(parent)
        val place = TeamNotifyRules.placeName(rule.place, words)
        box.addView(views.text(said(TeamNotifyRules.cellSentence(cell, person.username, place))))
        for (item in TeamNotifyRules.cellChannels(rule, cell)) {
            val label = string(TeamNotifyRules.channelName(item.channel))
            if (item.dropped) {
                detailLine(box, Tone.OFF, label, said(TeamNotifyRules.droppedSentence(item.channel, person.username, listOf(place))))
            } else {
                val tone = item.health?.let { TeamNotifyRules.stateTone(it.state) } ?: Tone.BAD
                detailLine(box, tone, label, said(TeamNotifyRules.reasonSentence(item.channel, item.health, formats)))
            }
        }
        detailButtons(box, person)
    }

    /**
     * A person's details: how notifications reach them on each channel, or on the one channel opened with the rules
     * it carries for them; then their devices, only where the server sent them.
     */
    private fun renderPersonDetail(
        parent: LinearLayout,
        person: NotifyCheckupPerson,
        channel: String?,
        columns: List<NotifyRule>,
    ) {
        val box = detailBox(parent)
        val own = person.userId == viewerId
        val username = personName(person)
        val title =
            when (channel) {
                null -> if (own) string(R.string.team_notify_person_title_you) else string(R.string.team_notify_person_title, username)
                TeamNotifyRules.PHONE -> if (own) string(R.string.team_notify_your_phone) else string(R.string.team_notify_phone_of, username)
                TeamNotifyRules.BROWSER -> if (own) string(R.string.team_notify_your_browser) else string(R.string.team_notify_browser_of, username)
                else -> if (own) string(R.string.team_notify_your_email) else string(R.string.team_notify_email_of, username)
            }
        box.addView(views.line(face(person.username), views.fill(title, 15f, bold = true)))
        for (each in listOfNotNull(channel).ifEmpty { TeamNotifyRules.CHANNELS }) {
            val health = person.channels?.get(each)
            val tone = health?.let { TeamNotifyRules.stateTone(it.state) } ?: Tone.BAD
            detailLine(box, tone, string(TeamNotifyRules.channelName(each)), said(TeamNotifyRules.reasonSentence(each, health, formats)))
        }
        if (channel != null) {
            val cell = TeamNotifyRules.channelCell(person, channel, columns)
            val places = { rules: List<NotifyRule> -> rules.map { TeamNotifyRules.placeName(it.place, words) } }
            if (cell.sending.isNotEmpty()) box.addView(views.secondary(string(R.string.team_notify_come_here, views.names(places(cell.sending)))))
            if (cell.dropped.isNotEmpty()) box.addView(views.secondary(said(TeamNotifyRules.droppedSentence(channel, person.username, places(cell.dropped)))))
        }
        TeamNotifyRules.devicesShown(person, channel)?.let { renderDevices(box, it) }
        detailButtons(box, person)
    }

    private fun renderDevices(
        box: LinearLayout,
        devices: List<NotifyDevice>,
    ) {
        box.addView(views.text(string(R.string.team_notify_devices), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(10), 0, 0) })
        if (devices.isEmpty()) {
            box.addView(views.secondary(string(R.string.team_notify_no_devices)))
            return
        }
        for (device in devices) {
            val view = TeamNotifyRules.deviceView(device, formats)
            val platform = string(view.platform)
            val label = view.name?.let { "$it  ·  $platform" } ?: platform
            val sentences = listOf(said(view.reason)) + view.dates.map(::said)
            detailLine(box, view.tone, label, sentences.joinTo(android.text.SpannableStringBuilder(), " "))
        }
    }

    private fun renderLegend(
        content: LinearLayout,
        layout: TeamNotifyRules.Layout,
    ) {
        val box = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(4), dp(10), 0, 0) }
        val items =
            listOfNotNull(
                Tone.GOOD to R.string.team_notify_legend_good,
                Tone.WAIT to R.string.team_notify_legend_wait,
                Tone.BAD to R.string.team_notify_legend_bad,
                Tone.OFF to R.string.team_notify_legend_off,
                (Tone.BLANK to R.string.team_notify_legend_blank).takeIf { layout == TeamNotifyRules.Layout.FOLDERS },
            )
        for ((tone, text) in items) {
            box.addView(views.line(mark(tone), views.fill(string(text), 13f, colors.textSecondary)).apply { setPadding(0, dp(2), 0, 0) })
        }
        content.addView(box)
    }

    // ===== The rules =====

    private fun memberNames(ids: List<Long>): List<String> {
        val members = activity.team?.members.orEmpty()
        return ids.mapNotNull { id -> members.firstOrNull { it.userId == id }?.username }
    }

    /** The rules: each row opens its place's editor in the Folders tab (TeamRuleEditorViews.kt). */
    private fun renderRules(
        content: LinearLayout,
        listing: NotifyListing,
    ) {
        val rules = TeamNotifyRules.columns(listing.rules)
        if (rules.isEmpty()) return
        val group = views.group(content, string(R.string.team_notify_rules))
        val now = System.currentTimeMillis()
        for (rule in rules) {
            val row = views.row(group, null)
            row.tag = "rule:${rule.ruleId}"
            clickable(row, string(R.string.team_rule_change_label, TeamNotifyRules.placeName(rule.place, words))) { activity.openRule(rule) }
            row.addView(
                views.line(
                    views.fill(TeamNotifyRules.placeName(rule.place, words), 15f, bold = true),
                    views.word(string(if (rule.required) R.string.team_notify_required else R.string.team_notify_optional), 12f, colors.textSecondary, bold = true),
                ),
            )
            TeamNotifyRules.ruleWhere(rule, activity::folderTitle)?.let { row.addView(views.secondary(said(it))) }
            row.addView(views.text(joined(TeamNotifyRules.ruleSentences(rule, ::memberNames))).apply { setPadding(0, dp(4), 0, 0) })
            val provenance = TeamNotifyRules.provenance(rule, now, formats)
            if (provenance.isNotEmpty()) row.addView(views.secondary(joined(provenance)).apply { setPadding(0, dp(2), 0, 0) })
        }
    }

    // TeamNotifyViews.kt: whole sentences said one after another, each its own resource.
    private fun joined(sentences: List<Sentence>): CharSequence = sentences.map(::said).joinTo(android.text.SpannableStringBuilder(), " ")

    // ===== The limits =====

    private fun renderLimits(
        content: LinearLayout,
        listing: NotifyListing,
    ) {
        val rows = TeamNotifyRules.limitRows(listing)
        val group = views.group(content, string(R.string.team_notify_limits))
        val owner = listing.canSetLimits
        for (row in rows) {
            val title = string(TeamNotifyRules.limitTitle(row.name))
            if (owner) {
                val line = views.row(group, title, said(TeamNotifyRules.limitHint(row)))
                val field =
                    views.input(source.drafts[row.name] ?: row.value.toString(), TeamNotifyRules.limitTitle(row.name), numeric = true) { text ->
                        if (text != (source.drafts[row.name] ?: row.value.toString())) source.typeLimit(row.name, text)
                    }.apply {
                        tag = "limit:${row.name}"
                        contentDescription = title
                        imeOptions = EditorInfo.IME_ACTION_DONE
                        isEnabled = row.name !in source.limitsSaving && TeamNotifySource.DEFAULTS !in source.limitsSaving
                        setOnEditorActionListener { view, action, _ ->
                            if (action == EditorInfo.IME_ACTION_DONE) {
                                view.clearFocus()
                                source.commitLimit(row.name)
                            }
                            false
                        }
                        // TeamNotifyViews.kt: leaving the field saves it. A redraw also takes the focus away for a
                        // moment, from a field it has already replaced, which saves nothing.
                        setOnFocusChangeListener { view, focused ->
                            if (!focused) view.post { if (view.isAttachedToWindow) source.commitLimit(row.name) }
                        }
                    }
                line.addView(field)
                source.limitErrors[row.name]?.let { line.addView(views.error(it)) }
            } else {
                val line = views.row(group, title)
                line.addView(views.text(java.text.NumberFormat.getIntegerInstance().format(row.value), 15f, bold = true))
                if (!row.atDefault) line.addView(views.secondary(string(R.string.team_notify_limit_default_is, (row.defaultValue ?: 0).toString())))
            }
        }
        val foot = views.row(group, null)
        if (owner) {
            if (rows.all { it.atDefault }) {
                foot.addView(views.secondary(string(R.string.team_notify_limits_at_defaults)))
            } else {
                views.buttons(
                    foot,
                    views.button(string(R.string.team_notify_limits_back_to_defaults), enabled = TeamNotifySource.DEFAULTS !in source.limitsSaving) {
                        source.backToDefaults()
                    },
                )
            }
            source.limitErrors[TeamNotifySource.DEFAULTS]?.let { foot.addView(views.error(it)) }
            foot.addView(views.secondary(string(R.string.team_notify_limits_only_you)).apply { setPadding(0, dp(4), 0, 0) })
        } else {
            val ownerMember = activity.team?.owner
            val line = TeamNotifyRules.limitsLine(listing, rows, ownerMember?.username, System.currentTimeMillis(), formats)
            foot.addView(views.line(face(ownerMember?.username), views.fill(said(line), 13f, colors.textSecondary)))
        }
        foot.addView(views.secondary(string(R.string.team_notify_limits_email)).apply { setPadding(0, dp(6), 0, 0) })
    }

    // ===== The test sheet =====

    private fun renderSheet(
        content: LinearLayout,
        sheet: TeamNotifySource.TestSheet,
    ) {
        val box = views.group(content, string(R.string.team_notify_test_title))
        val sent = sheet.sent
        if (sent == null) {
            renderCompose(box, sheet)
            return
        }
        val now = source.serverNow()
        val test = sheet.results
        box.addView(views.text(said(TeamNotifyRules.testSummary(test, now, viewerId, formats))).apply { setPadding(0, dp(6), 0, 0) })
        for (recipient in test?.recipients.orEmpty()) {
            val name = recipient.username ?: string(R.string.team_notify_a_former_teammate)
            box.addView(views.text(name, 14f, bold = true).apply { setPadding(0, dp(10), 0, 0) })
            for ((channel, line) in TeamNotifyRules.recipientLines(recipient, test?.createdDate, now, formats)) {
                detailLine(box, line.tone, string(TeamNotifyRules.channelName(channel)), said(line.sentence))
            }
            for (device in recipient.devices.orEmpty()) {
                val line = TeamNotifyRules.testLine(device.channel ?: TeamNotifyRules.PHONE, device, recipient.started, test?.createdDate, now, formats)
                val platform = string(TeamNotifyRules.platformName(device.platform))
                detailLine(box, line.tone, device.name?.let { "$it  ·  $platform" } ?: platform, said(line.sentence))
            }
        }
        if (test == null) {
            // TeamNotifyViews.kt: until the first read answers, the people it went to, from the send's own answer.
            sent.sent.orEmpty().forEach { box.addView(views.secondary(it.username ?: string(R.string.team_notify_a_former_teammate))) }
        }
        for (skipped in sent.skipped.orEmpty()) {
            val retry = TeamNotifyRules.retrySentence(skipped.retryDate, System.currentTimeMillis(), formats)
            box.addView(views.error(listOfNotNull(skipped.message, retry?.let { said(it).toString() }).joinToString(" ")))
        }
        views.buttons(box, views.button(string(R.string.team_notify_test_done), TeamSheetViews.Kind.MAIN) { source.closeTest() })
    }

    private fun renderCompose(
        box: LinearLayout,
        sheet: TeamNotifySource.TestSheet,
    ) {
        box.addView(views.text(string(R.string.team_notify_test_to), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(6), 0, 0) })
        val choices =
            listOf(
                TeamNotifySource.To.ME to R.string.team_notify_test_me,
                TeamNotifySource.To.CHOSEN to R.string.team_notify_test_choose,
                TeamNotifySource.To.EVERYONE to R.string.team_notify_test_everyone,
            )
        val enabled = !sheet.sending
        views.chips(
            box,
            choices.map { (to, label) -> TeamSheetViews.ChipItem(string(label), sheet.to == to, enabled) { checked -> if (checked) source.chooseTo(to) } },
            activity.dark,
            single = true,
        )
        if (sheet.to == TeamNotifySource.To.CHOSEN) {
            val members = activity.team?.members.orEmpty()
            views.chips(
                box,
                members.map { member ->
                    TeamSheetViews.ChipItem(
                        member.username,
                        member.userId in sheet.chosen,
                        enabled,
                        face = member.username,
                        note = if (member.userId == viewerId) string(R.string.team_you) else null,
                    ) { checked -> source.toggleTeammate(member.userId, checked) }
                },
                activity.dark,
            )
        }
        box.addView(
            views.secondary(string(if (sheet.to == TeamNotifySource.To.ME) R.string.team_notify_test_note_me else R.string.team_notify_test_note_them)).apply {
                setPadding(0, dp(6), 0, 0)
            },
        )
        sheet.refusal?.let { refusal ->
            val retry = TeamNotifyRules.retrySentence(sheet.retryDate, System.currentTimeMillis(), formats)
            box.addView(views.error(listOfNotNull(refusal, retry?.let { said(it).toString() }).joinToString(" ")))
        }
        views.buttons(
            box,
            views.button(
                string(if (sheet.sending) R.string.team_notify_test_sending_button else R.string.team_notify_test_send),
                TeamSheetViews.Kind.MAIN,
                enabled = source.canSend(),
            ) { source.sendTest(viewerId) },
            views.button(string(R.string.team_cancel), enabled = !sheet.sending) { source.closeTest() },
        )
        box.addView(views.secondary(string(R.string.team_notify_test_limits)).apply { setPadding(0, dp(8), 0, 0) })
    }
}
