package com.newsblur.team

import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import androidx.annotation.StringRes
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamCoverageRules.Arrangement
import com.newsblur.util.UIUtils

/**
 * TeamCoverageViews.kt: the team dialog's Coverage tab, the web's reader_team.js make_coverage_tab, drawn from the state
 * TeamFoldersPane.kt keeps and by the rules of TeamCoverageRules.kt. Every teammate sees it for the folders they see:
 * who is assigned to each folder, how much is unread and who last read it. A personal folder shows only who is
 * assigned, nothing about anyone's reading. On a phone held upright it lists by folder or by person; on a wide window
 * it also offers the grid of teammates against folders, the teammates' column staying put while the folders scroll
 * sideways. Those who may edit the team's folders assign in place and choose when a folder is called out; anyone opens
 * a folder's settings, with the way back leading here.
 */
class TeamCoverageViews(
    private val activity: TeamDialogActivity,
    private val pane: TeamFoldersPane,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val text = TeamText(activity)

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun plural(
        id: Int,
        count: Int,
    ): String = activity.resources.getQuantityString(id, count, count)

    fun render(content: LinearLayout) {
        val data = pane.coverage
        if (data == null) {
            val error = pane.coverageError
            if (error != null) {
                views.notice(content, null, error, warning = true)
                views.buttons(content, views.button(string(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { pane.loadCoverage() })
            } else {
                content.addView(views.secondary(string(R.string.team_loading)).apply { setPadding(0, dp(16), 0, 0) })
            }
            return
        }
        val columns = TeamCoverageRules.columns(data)
        val wide = activity.wide()
        val arrangement = TeamCoverageRules.arrangement(pane.arrangement, wide)
        renderTop(content, data, columns.isNotEmpty(), wide, arrangement)
        pane.coverageError?.let {
            views.notice(content, null, it, warning = true)
            views.buttons(content, views.button(string(R.string.team_try_again)) { pane.loadCoverage() })
        }
        if (columns.isEmpty()) {
            renderEmpty(content)
        } else {
            renderNeeds(content, data)
            val view = activity.unreadView()
            when (arrangement) {
                Arrangement.GRID -> renderGrid(content, data, columns, view)
                Arrangement.FOLDER -> renderByFolder(content, data, columns, view)
                Arrangement.PERSON -> renderByPerson(content, data, columns, view)
            }
        }
        renderDays(content, data)
    }

    // ===== Top =====

    private fun renderTop(
        content: LinearLayout,
        data: TeamCoverage,
        hasFolders: Boolean,
        wide: Boolean,
        arrangement: Arrangement,
    ) {
        if (hasFolders) {
            val group = ChipGroup(activity).apply { isSingleSelection = true }
            for (each in TeamCoverageRules.arrangements(wide)) {
                group.addView(
                    Chip(activity).apply {
                        text =
                            string(
                                when (each) {
                                    Arrangement.GRID -> R.string.team_coverage_grid
                                    Arrangement.FOLDER -> R.string.team_coverage_by_folder
                                    Arrangement.PERSON -> R.string.team_coverage_by_person
                                },
                            )
                        isCheckable = true
                        isChecked = each == arrangement
                        setOnClickListener {
                            if (each == arrangement) {
                                isChecked = true
                                return@setOnClickListener
                            }
                            pane.closePickers()
                            pane.arrangement = each
                            activity.render()
                        }
                    },
                )
            }
            content.addView(group)
        }
        val editors = data.staleDaysEditors.mapNotNull { TeamCoverageRules.personById(data, it)?.username }
        val lines = mutableListOf<CharSequence>()
        if (!data.canEdit && editors.isNotEmpty()) {
            lines += activity.resources.getQuantityString(R.plurals.team_coverage_only_editors, editors.size, views.names(editors))
        }
        lines += string(R.string.team_coverage_as_of, views.moment(data.asOf * 1000))
        content.addView(views.secondary(TextUtils.join(" ", lines)).apply { setPadding(dp(4), dp(4), 0, 0) })
    }

    // TeamCoverageViews.kt: one calm callout naming each folder that needs someone and why. Those who may assign get a
    // link into the folder's settings, landing on who is assigned; anyone else reads it.
    private fun renderNeeds(
        content: LinearLayout,
        data: TeamCoverage,
    ) {
        val needs = TeamCoverageRules.needs(data)
        if (needs.isEmpty()) {
            content.addView(
                views
                    .line(
                        views.glyph(R.drawable.ic_check, colors.accent, 18),
                        views.fill(views.sentence(TeamCoverageRules.allClear(data)), 14f),
                    ).apply {
                        setPadding(dp(4), dp(12), 0, 0)
                        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
                    },
            )
            return
        }
        val notice = views.notice(content, views.sentence(TeamCoverageRules.calloutTitle(needs.size)), null, warning = true)
        val actions = TeamCoverageRules.controls(data).calloutActions
        for (need in needs) {
            val sentences = TeamCoverageRules.needSentences(data, need).map { views.sentence(it) }
            notice.addView(views.text(TextUtils.join(" ", sentences)).apply { setPadding(0, dp(6), 0, 0) })
            if (actions) {
                notice.addView(
                    views.link(string(if (need.assign) R.string.team_coverage_assign_someone else R.string.team_coverage_change_assigned)) {
                        pane.openFromCoverage(need.folder.id, toAssigned = true)
                    },
                )
            }
        }
    }

    private fun renderEmpty(content: LinearLayout) {
        val group = views.group(content, null)
        group.addView(views.text(string(R.string.team_folders_empty_title), 16f, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        group.addView(views.secondary(string(R.string.team_coverage_empty_text)).apply { setPadding(0, dp(4), 0, 0) })
        views.buttons(
            group,
            views.button(string(R.string.team_coverage_to_folders)) {
                activity.selectTab(TeamDialogActivity.Tab.FOLDERS, read = true)
            },
        )
    }

    // ===== Shared pieces =====

    private fun modeIcon(mode: String): Int =
        when (mode) {
            TeamState.MODE_RECEIPTS -> R.drawable.ic_team_receipts
            TeamState.MODE_PERSONAL -> R.drawable.ic_team_personal
            else -> R.drawable.ic_team_shared
        }

    private fun readerName(reader: TeamCoverageRules.Reader): String =
        when (reader) {
            TeamCoverageRules.Reader.You -> string(R.string.team_reader_you)
            TeamCoverageRules.Reader.Former -> string(R.string.team_reader_former)
            is TeamCoverageRules.Reader.Named -> reader.username
        }

    private fun ago(
        data: TeamCoverage,
        date: Long,
    ): String = text.ago(TeamReadStatus.ago(data.asOf - date))

    // TeamCoverageViews.kt: how long ago, short enough for a grid column: "just now", "14 min", "3 hours", "9 days".
    private fun shortAgo(
        data: TeamCoverage,
        date: Long,
    ): String =
        when (val ago = TeamReadStatus.ago(data.asOf - date)) {
            TeamReadStatus.Ago.JustNow -> string(R.string.team_read_just_now)
            is TeamReadStatus.Ago.Minutes -> plural(R.plurals.team_coverage_ago_minutes, ago.count.toInt())
            is TeamReadStatus.Ago.Hours -> plural(R.plurals.team_coverage_ago_hours, ago.count.toInt())
            is TeamReadStatus.Ago.Days -> plural(R.plurals.team_coverage_ago_days, ago.count.toInt())
        }

    private fun unreadText(count: Int): CharSequence =
        views.sentence(Sentence(plural = R.plurals.team_coverage_unread, quantity = count, args = listOf(Arg.Number(count, bold = true))))

    private fun facesOf(
        data: TeamCoverage,
        userIds: List<Long>,
        sizeDp: Int,
    ): LinearLayout {
        val faces = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val members =
            userIds.mapNotNull { id ->
                TeamCoverageRules.personById(data, id)?.let { TeamMember(it.userId, it.username, it.photoUrl) }
            }
        TeamFaces.bind(faces, members, sizeDp, activity.dark, activity.iconLoader)
        return faces
    }

    private fun refusal(
        parent: LinearLayout,
        folder: CoverageFolder,
    ) {
        pane.assignRefusal(folder.id)?.let { parent.addView(views.error(string(R.string.team_coverage_refusal, folder.title, it))) }
    }

    // TeamCoverageViews.kt: a folder called out is marked by a crisp square amber swatch beside its title, never a thick left accent border.
    private fun flaggedEdge(
        block: LinearLayout,
        flagged: Boolean,
    ): LinearLayout {
        if (!flagged) return block
        val row = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        row.addView(
            View(activity).apply { setBackgroundColor(colors.warningBorder) },
            LinearLayout.LayoutParams(dp(6), dp(6)).apply {
                topMargin = dp(6)
                marginEnd = dp(8)
            },
        )
        row.addView(block, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        return row
    }

    private fun separator(group: LinearLayout) {
        if (group.childCount == 0) return
        group.addView(
            View(activity).apply { setBackgroundColor(colors.cardBorder) },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                topMargin = dp(8)
                bottomMargin = dp(8)
            },
        )
    }

    private fun assignButton(
        label: String,
        onClick: () -> Unit,
    ): View =
        views.button(string(R.string.team_coverage_assign), onClick = onClick).apply {
            contentDescription = label
            letterSpacing = 0f
            setIconResource(R.drawable.ic_add)
            iconSize = dp(16)
            iconTint = ColorStateList.valueOf(colors.textPrimary)
        }

    // TeamCoverageViews.kt: the folder's name, which opens its settings, with its parent when it sits deeper than the
    // top level, and its read mode.
    private fun folderTitle(
        data: TeamCoverage,
        folder: CoverageFolder,
    ): View {
        val parent = folder.parentId?.let { TeamCoverageRules.folderById(data, it) }?.takeIf { it.parentId != null }
        val title = if (parent != null) "${parent.title} / ${folder.title}" else folder.title
        val texts = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        texts.addView(views.text(title, 15f, colors.accent, bold = true))
        val mode = string(TeamFolderRules.readModeName(folder.readMode))
        val caughtUp = TeamCoverageRules.caughtUpLine(folder)
        texts.addView(
            views.secondary(
                if (caughtUp != null) {
                    "$mode  ·  ${activity.resources.getQuantityString(
                        R.plurals.team_coverage_caught_up_count,
                        caughtUp.total,
                        caughtUp.count,
                        caughtUp.total,
                    )}"
                } else {
                    mode
                },
            ),
        )
        return views
            .line(
                views.glyph(modeIcon(folder.readMode), colors.textSecondary, 18),
                texts.apply {
                    layoutParams =
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                },
            ).apply {
                isClickable = true
                isFocusable = true
                contentDescription = "$title. $mode. ${string(R.string.team_coverage_opens_settings)}"
                setOnClickListener { pane.openFromCoverage(folder.id, toAssigned = false) }
            }
    }

    // ===== By folder =====

    // TeamCoverageViews.kt: the list by folder: who is assigned, how much is still to read and who last read it. A read
    // receipts folder has a line for each assignee with their own backlog; a personal folder says in one calm line
    // that its reading is each teammate's own and isn't shown.
    private fun renderByFolder(
        content: LinearLayout,
        data: TeamCoverage,
        columns: List<CoverageFolder>,
        view: TeamCoverageRules.UnreadView,
    ) {
        val canAssign = TeamCoverageRules.controls(data).assign
        val group = views.group(content, string(R.string.team_coverage_by_folder))
        val max = (columns.mapNotNull { TeamCoverageRules.stillToRead(it, view) } + 1).max()
        for (folder in columns) {
            separator(group)
            val block = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
            block.addView(folderTitle(data, folder))
            val assignees = pane.shownAssignees(folder)
            val who: View =
                if (assignees.isEmpty()) {
                    views.word(string(R.string.team_coverage_no_one_assigned), 13f, colors.warningText, bold = true)
                } else {
                    views
                        .line(
                            facesOf(data, assignees, 18),
                            views.fill(views.names(assignees.mapNotNull { TeamCoverageRules.personById(data, it)?.username }), 13f),
                        ).apply { layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f) }
                }
            val whoLine = views.line(who)
            if (assignees.isEmpty()) whoLine.addView(View(activity), LinearLayout.LayoutParams(0, 1, 1f))
            if (canAssign) {
                whoLine.addView(
                    assignButton(string(R.string.team_coverage_assign_folder_label, folder.title)) {
                        val folderKey = pane.key(folder.id)
                        pane.personPicker = null
                        pane.picker = if (pane.picker == folderKey) null else folderKey
                        activity.render()
                    },
                )
            }
            block.addView(whoLine.apply { setPadding(0, dp(6), 0, 0) })
            // Step 18: On-duty status, uncovered gaps, and first-read median + 12-week trend.
            if (folder.schedule != null) {
                val onDutyNames = folder.onDuty.mapNotNull { TeamCoverageRules.personById(data, it)?.username }
                val dutyText =
                    when {
                        onDutyNames.isNotEmpty() -> string(R.string.team_schedule_on_duty_now, views.names(onDutyNames))
                        folder.scheduleFallback -> string(R.string.team_schedule_on_duty_fallback)
                        else -> string(R.string.team_schedule_on_duty_none)
                    }
                val gapSuffix =
                    if (folder.gapsHours > 0.0) {
                        "  ·  " +
                            string(
                                R.string.team_coverage_gaps_badge,
                                TeamScheduleRules.formatGapHours(
                                    folder.gapsHours,
                                    TeamStoryStrings.from(activity),
                                    TeamScheduleRules.localeOf(activity),
                                ),
                            )
                    } else {
                        ""
                    }
                block.addView(
                    views.text(
                        dutyText + gapSuffix,
                        12f,
                        if (onDutyNames.isNotEmpty()) colors.matchText else colors.warningText,
                        bold = true,
                    ).apply { setPadding(0, dp(4), 0, 0) },
                )
            }
            when {
                folder.backlogs != null && assignees.isNotEmpty() -> assignees.forEach { backlogLine(block, data, folder, it, view) }
                folder.readMode == TeamState.MODE_PERSONAL ->
                    block.addView(
                        views
                            .line(
                                views.glyph(R.drawable.ic_team_personal, colors.textSecondary, 16),
                                views.fill(string(R.string.team_coverage_personal_line), 13f, colors.textSecondary),
                            ).apply { setPadding(0, dp(6), 0, 0) },
                    )
                else -> sharedLines(block, data, folder, view, max)
            }
            val fr = folder.firstRead
            if (folder.showsReading && fr != null && fr.count > 0) {
                val parts =
                    mutableListOf(
                        string(
                            R.string.team_coverage_first_read,
                            TeamScheduleRules.formatDuration(fr.medianSeconds, TeamStoryStrings.from(activity)),
                        ),
                    )
                val pct = ((fr.withinHour.toDouble() / fr.count.toDouble()) * 100.0).toInt().coerceIn(0, 100)
                parts += string(R.string.team_coverage_first_read_within_hour, pct)
                if (folder.slow) parts += string(R.string.team_coverage_slow_badge)
                block.addView(
                    views.text(
                        parts.joinToString("  ·  "),
                        12f,
                        if (folder.slow) colors.warningText else colors.textSecondary,
                        bold = folder.slow,
                    ).apply { setPadding(0, dp(4), 0, 0) },
                )
            }
            if (folder.showsReading && folder.id != null) {
                pane.scheduleViews.renderCoverageTrend(block, data.teamId, folder.id)
            }
            if (canAssign && pane.picker == pane.key(folder.id)) {
                folderPicker(block, data, folder, assignees)
            } else {
                refusal(block, folder)
            }
            group.addView(flaggedEdge(block, TeamCoverageRules.flagged(folder)))
        }
        renderLegend(group, columns)
    }

    // TeamCoverageViews.kt: a shared folder's one count for the team, with a bar against the largest, and who read it
    // last, amber when the folder is called out for it.
    private fun sharedLines(
        block: LinearLayout,
        data: TeamCoverage,
        folder: CoverageFolder,
        view: TeamCoverageRules.UnreadView,
        max: Int,
    ) {
        val count = TeamCoverageRules.stillToRead(folder, view)
        if (count == null) {
            block.addView(views.secondary(string(R.string.team_coverage_not_shown)).apply { setPadding(0, dp(6), 0, 0) })
            return
        }
        block.addView(views.text(unreadText(count), 14f).apply { setPadding(0, dp(6), 0, dp(2)) })
        val bar =
            LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                background = views.rounded(colors.meterTrack, colors.meterTrack, 3)
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }
        val share = if (count == 0) 0f else maxOf(0.04f, count.toFloat() / max)
        bar.addView(
            View(activity).apply {
                background = views.rounded(colors.accent, colors.accent, 3)
            },
            LinearLayout.LayoutParams(0, dp(6), share),
        )
        bar.addView(View(activity), LinearLayout.LayoutParams(0, dp(6), 1f - share))
        block.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(6)))
        val reader = TeamCoverageRules.lastReader(folder, activity.viewerId())
        val read = folder.lastRead
        val line: CharSequence =
            if (reader == null || read == null) {
                string(R.string.team_coverage_not_read_yet)
            } else {
                views.bolded(R.string.team_coverage_last_read_by, readerName(reader) to true, ago(data, read.date) to false)
            }
        block.addView(
            views.text(line, 13f, if (folder.stale) colors.warningText else colors.textSecondary).apply { setPadding(0, dp(4), 0, 0) },
        )
    }

    // TeamCoverageViews.kt: one assignee's line of a read receipts folder: what they still have to read on their own
    // read status, or caught up, and when they last read it, amber when the folder calls them out. A count that waits
    // for their next visit says so, in italics. Someone assigned since Coverage was read has no count until it is.
    private fun backlogLine(
        block: LinearLayout,
        data: TeamCoverage,
        folder: CoverageFolder,
        userId: Long,
        view: TeamCoverageRules.UnreadView,
    ) {
        val person = TeamCoverageRules.personById(data, userId) ?: return
        val entry = TeamCoverageRules.backlog(folder, userId)
        val shown = entry?.let { TeamCoverageRules.backlogView(it, view) }
        val line = views.line(facesOf(data, listOf(userId), 16), views.word(person.username, 13f, bold = true))
        val details = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        if (shown != null) {
            if (shown.caughtUp) {
                details.addView(
                    views.line(
                        views.glyph(R.drawable.ic_check, colors.accent, 14),
                        views.word(string(R.string.team_coverage_caught_up), 13f),
                    ),
                )
                if (shown.count > 0) details.addView(views.secondary(plural(R.plurals.team_coverage_hidden_still, shown.count)))
            } else {
                details.addView(
                    views.text(unreadText(shown.count), 13f).apply { if (shown.pending) setTypeface(typeface, Typeface.ITALIC) },
                )
                if (shown.pending) {
                    details.addView(
                        views.secondary(string(R.string.team_coverage_counted_last_visit)).apply {
                            setTypeface(typeface, Typeface.ITALIC)
                        },
                    )
                }
            }
            val read =
                shown.lastRead?.let { string(R.string.team_coverage_their_last_read, ago(data, it)) }
                    ?: string(R.string.team_coverage_not_read_yet)
            details.addView(views.text(read, 13f, if (shown.stale) colors.warningText else colors.textSecondary))
        }
        line.addView(details, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(12) })
        block.addView(line.apply { setPadding(0, dp(6), 0, 0) })
    }

    // TeamCoverageViews.kt: assigning from the list by folder, the teammates who get the folder as chips under it.
    private fun folderPicker(
        block: LinearLayout,
        data: TeamCoverage,
        folder: CoverageFolder,
        assignees: List<Long>,
    ) {
        val panel = pickerPanel(block, views.bolded(R.string.team_coverage_assign_to, folder.title to true))
        val saving = pane.assigning(folder.id)
        val items =
            data.people.filter { TeamCoverageRules.gets(data, folder.id, it.userId) }.map { person ->
                TeamSheetViews.ChipItem(person.username, person.userId in assignees, !saving, face = person.username) { checked ->
                    pane.coverageAssign(folder.id, person.userId, checked)
                }
            }
        views.chips(panel, items, activity.dark)
        panel.addView(views.link(string(R.string.team_coverage_done)) { closePickers() })
        refusal(panel, folder)
    }

    private fun pickerPanel(
        parent: LinearLayout,
        label: CharSequence,
    ): LinearLayout {
        val panel =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        panel.addView(views.text(label, 14f))
        parent.addView(
            panel,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(8)
            },
        )
        return panel
    }

    private fun closePickers() {
        pane.closePickers()
        activity.render()
    }

    // ===== By person =====

    // TeamCoverageViews.kt: the list by person: the folders each teammate is assigned to, an amber chip for one that
    // has gone unread, how much is still to read in them and when they last read a folder the viewer sees.
    private fun renderByPerson(
        content: LinearLayout,
        data: TeamCoverage,
        columns: List<CoverageFolder>,
        view: TeamCoverageRules.UnreadView,
    ) {
        val canAssign = TeamCoverageRules.controls(data).assign
        val viewerId = activity.viewerId()
        val group = views.group(content, string(R.string.team_coverage_by_person))
        for (row in TeamCoverageRules.personRows(data, view)) {
            separator(group)
            val person = row.person
            val name = if (person.userId == viewerId) "${person.username}  ·  ${string(R.string.team_you)}" else person.username
            val who = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
            who.addView(views.text(name, 15f, bold = true))
            who.addView(views.secondary(string(TeamDialogRules.roleName(person.role))))
            val personTimeOff = person.timeOff ?: TeamScheduleRules.timeOffForUser(data.timeOff, person.userId)
            if (personTimeOff != null) {
                who.addView(
                    TeamScheduleViews.timeOffPill(activity, views, personTimeOff),
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(4)
                    },
                )
            }
            group.addView(
                views.line(
                    facesOf(data, listOf(person.userId), 28),
                    who.apply {
                        layoutParams =
                            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    },
                ),
            )
            if (row.folders.isEmpty()) {
                group.addView(views.secondary(string(R.string.team_coverage_not_assigned)).apply { setPadding(0, dp(6), 0, 0) })
            } else {
                val chips = ChipGroup(activity)
                for (folder in row.folders) chips.addView(folderChip(data, row, folder))
                group.addView(chips)
            }
            val still = row.stillToRead?.let { unreadText(it) }
            val last =
                row.lastRead?.let { string(R.string.team_coverage_their_last_read, ago(data, it)) }
                    ?: string(R.string.team_coverage_not_read_yet)
            val summary = if (still != null) TextUtils.concat(still, "  ·  ", last) else last
            group.addView(
                views.text(summary, 13f, colors.textSecondary).apply {
                    setPadding(0, dp(4), 0, 0)
                    if (row.pending) setTypeface(typeface, Typeface.ITALIC)
                },
            )
            if (canAssign) {
                views.buttons(
                    group,
                    assignButton(string(R.string.team_coverage_assign_person_label, person.username)) {
                        pane.picker = null
                        pane.personPicker = if (pane.personPicker == person.userId) null else person.userId
                        activity.render()
                    },
                )
                if (pane.personPicker == person.userId) personPicker(group, data, columns, person)
            }
        }
        renderLegend(group, columns)
    }

    private fun folderChip(
        data: TeamCoverage,
        row: TeamCoverageRules.PersonRow,
        folder: CoverageFolder,
    ): Chip {
        val stale = folder.id in row.stale
        val own = TeamCoverageRules.backlog(folder, row.person.userId)
        val read = own?.lastRead ?: folder.lastRead?.date
        val days = if (stale && read != null) TeamCoverageRules.daysBetween(data.asOf, read) else null
        val label =
            days?.let { activity.resources.getQuantityString(R.plurals.team_coverage_folder_days, it, folder.title, it) } ?: folder.title
        return Chip(activity).apply {
            text = label
            isCheckable = false
            setTextColor(if (stale) colors.warningText else colors.textPrimary)
            chipBackgroundColor = ColorStateList.valueOf(if (stale) colors.warningBackground else colors.inputBackground)
            chipStrokeColor = ColorStateList.valueOf(if (stale) colors.warningBorder else colors.cardBorder)
            chipStrokeWidth = dp(1).toFloat()
            chipIcon = activity.getDrawable(modeIcon(folder.readMode))
            chipIconTint = ColorStateList.valueOf(if (stale) colors.warningText else colors.textSecondary)
            contentDescription = "$label. ${string(R.string.team_coverage_opens_settings)}"
            setOnClickListener { pane.openFromCoverage(folder.id, toAssigned = false) }
        }
    }

    // TeamCoverageViews.kt: assigning one teammate to several folders, one change per folder, each with the folder's
    // whole new list.
    private fun personPicker(
        group: LinearLayout,
        data: TeamCoverage,
        columns: List<CoverageFolder>,
        person: CoveragePerson,
    ) {
        val panel = pickerPanel(group, views.bolded(R.string.team_coverage_assign_person_to, person.username to true))
        val folders = columns.filter { TeamCoverageRules.gets(data, it.id, person.userId) }
        val items =
            folders.map { folder ->
                TeamSheetViews.ChipItem(folder.title, person.userId in pane.shownAssignees(folder), !pane.assigning(folder.id)) { checked ->
                    pane.coverageAssign(folder.id, person.userId, checked)
                }
            }
        views.chips(panel, items, activity.dark)
        panel.addView(views.link(string(R.string.team_coverage_done)) { closePickers() })
        folders.forEach { refusal(panel, it) }
    }

    // ===== The grid =====

    // TeamCoverageViews.kt: teammates down the side and folders across, every folder column one width, so past what
    // fits it scrolls sideways beside a teammate column that stays put. Rows have fixed heights so both sides line up.
    private fun renderGrid(
        content: LinearLayout,
        data: TeamCoverage,
        columns: List<CoverageFolder>,
        view: TeamCoverageRules.UnreadView,
    ) {
        val viewerId = activity.viewerId()
        val group = views.group(content, string(R.string.team_coverage_grid_title))
        group.addView(views.secondary(plural(R.plurals.team_coverage_folder_count, columns.size)).apply { setPadding(0, dp(6), 0, dp(6)) })
        val who = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        who.addView(gridCell(GRID_HEAD, null))
        for (person in data.people) {
            val name = if (person.userId == viewerId) "${person.username}  ·  ${string(R.string.team_you)}" else person.username
            who.addView(
                gridCell(GRID_ROW, null).apply {
                    addView(
                        views.line(
                            facesOf(data, listOf(person.userId), 24),
                            views.fill(name, 14f, bold = true).apply {
                                maxLines =
                                    1
                                ; ellipsize = TextUtils.TruncateAt.END
                            },
                        ),
                    )
                },
            )
        }
        who.addView(
            gridCell(GRID_FOOT, null).apply {
                addView(views.text(string(R.string.team_coverage_still_to_read), 13f, colors.textSecondary, bold = true))
            },
        )
        who.addView(
            gridCell(GRID_FOOT, null).apply {
                addView(views.text(string(R.string.team_coverage_last_read), 13f, colors.textSecondary, bold = true))
            },
        )
        val folders = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        for (folder in columns) folders.addView(gridColumn(data, folder, view, viewerId))
        // TeamCoverageViews.kt: the grid is drawn anew after every change, and stays scrolled where it was, so the
        // folder a cell was pressed in stays under the finger.
        val scroller =
            HorizontalScrollView(activity).apply {
                isHorizontalScrollBarEnabled = true
                addView(folders)
                setOnScrollChangeListener { _, x, _, _, _ -> pane.gridScroll = x }
                post { scrollTo(pane.gridScroll, 0) }
            }
        val grid = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        grid.addView(who, LinearLayout.LayoutParams(dp(GRID_WHO), ViewGroup.LayoutParams.WRAP_CONTENT))
        grid.addView(scroller, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        group.addView(grid)
        columns.forEach { refusal(group, it) }
        renderLegend(group, columns)
    }

    private fun gridCell(
        heightDp: Int,
        tint: Int?,
    ): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            tint?.let { setBackgroundColor(it) }
            setPadding(dp(4), 0, dp(4), 0)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(heightDp))
        }

    private fun gridColumn(
        data: TeamCoverage,
        folder: CoverageFolder,
        view: TeamCoverageRules.UnreadView,
        viewerId: Long?,
    ): LinearLayout {
        val flagged = TeamCoverageRules.flagged(folder)
        val tint = if (flagged) colors.warningBackground else null
        val column = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        val mode = string(TeamFolderRules.readModeName(folder.readMode))
        val head =
            gridCell(GRID_HEAD, tint).apply {
                isClickable = true
                isFocusable = true
                addView(views.glyph(modeIcon(folder.readMode), if (flagged) colors.warningText else colors.textSecondary, 16))
                addView(
                    views.text(folder.title, 13f, colors.accent, bold = true).apply {
                        gravity = Gravity.CENTER
                        maxLines = 2
                        ellipsize = TextUtils.TruncateAt.END
                    },
                )
                contentDescription = "${folder.title}. $mode. ${string(R.string.team_coverage_opens_settings)}"
                setOnClickListener { pane.openFromCoverage(folder.id, toAssigned = false) }
            }
        column.addView(head)
        val assignees = pane.shownAssignees(folder)
        for (person in data.people) column.addView(gridPersonCell(data, folder, person, assignees, view, tint))
        val caughtUp = TeamCoverageRules.caughtUpLine(folder)
        val count = TeamCoverageRules.stillToRead(folder, view)
        val still =
            when {
                caughtUp != null ->
                    activity.resources.getQuantityString(
                        R.plurals.team_coverage_caught_up_count,
                        caughtUp.total,
                        caughtUp.count,
                        caughtUp.total,
                    )
                count == null -> string(R.string.team_coverage_not_shown)
                else -> unreadText(count)
            }
        column.addView(gridCell(GRID_FOOT, tint).apply { addView(views.text(still, 13f).apply { gravity = Gravity.CENTER }) })
        val reader = TeamCoverageRules.lastReader(folder, viewerId)
        val last =
            when {
                caughtUp != null -> string(R.string.team_coverage_by_assignee)
                !folder.showsReading -> string(R.string.team_coverage_not_shown)
                folder.lastRead != null -> shortAgo(data, folder.lastRead.date)
                else -> string(R.string.team_coverage_not_yet)
            }
        column.addView(
            gridCell(GRID_FOOT, tint).apply {
                addView(
                    views.text(last, 13f, if (folder.stale) colors.warningText else colors.textSecondary).apply {
                        gravity =
                            Gravity.CENTER
                    },
                )
                reader?.let { contentDescription = string(R.string.team_coverage_last_read_by, readerName(it), last) }
            },
        )
        column.layoutParams = LinearLayout.LayoutParams(dp(GRID_FOLDER), ViewGroup.LayoutParams.WRAP_CONTENT)
        return column
    }

    // TeamCoverageViews.kt: one cell: a face for an assignment, a faint ring for a teammate who gets the folder, a dash
    // for one who doesn't. Those who may assign press a ring or a face. In a read receipts folder each assignee's own
    // backlog sits under their face: their count or a check, and how long since they read.
    private fun gridPersonCell(
        data: TeamCoverage,
        folder: CoverageFolder,
        person: CoveragePerson,
        assignees: List<Long>,
        view: TeamCoverageRules.UnreadView,
        tint: Int?,
    ): LinearLayout {
        val cell = TeamCoverageRules.cell(data, person, folder, assignees)
        val box = gridCell(GRID_ROW, tint)
        val names = arrayOf<Any>(person.username, folder.title)
        when (cell.state) {
            TeamCoverageRules.CellState.NONE -> {
                box.addView(views.text("–", 15f, colors.textSecondary).apply { gravity = Gravity.CENTER })
                box.contentDescription = string(R.string.team_coverage_cell_none, *names)
                return box
            }
            TeamCoverageRules.CellState.ASSIGNED ->
                box.addView(
                    ImageView(activity).apply {
                        setImageDrawable(TeamFaces.drawable(person.username, activity.dark, dp(24)))
                    },
                    LinearLayout.LayoutParams(dp(24), dp(24)),
                )
            TeamCoverageRules.CellState.OPEN ->
                box.addView(
                    View(activity).apply {
                        background =
                            GradientDrawable().apply {
                                shape = GradientDrawable.OVAL
                                setStroke(dp(2), this@TeamCoverageViews.colors.cardBorder)
                            }
                    },
                    LinearLayout.LayoutParams(dp(20), dp(20)),
                )
        }
        TeamCoverageRules.backlog(folder, person.userId)?.let { entry ->
            val shown = TeamCoverageRules.backlogView(entry, view)
            val mark = if (shown.caughtUp) "✓" else shown.count.toString()
            val since = shown.lastRead?.let { shortAgo(data, it) } ?: string(R.string.team_coverage_not_yet)
            box.addView(
                views.text("$mark  $since", 11f, if (shown.stale) colors.warningText else colors.textSecondary).apply {
                    gravity = Gravity.CENTER
                    maxLines = 1
                    if (shown.pending) setTypeface(typeface, Typeface.ITALIC)
                },
            )
        }
        val assigned = cell.state == TeamCoverageRules.CellState.ASSIGNED
        if (!cell.pressable) {
            box.contentDescription = if (assigned) string(R.string.team_coverage_cell_assigned, *names) else null
            return box
        }
        val saving = pane.assigning(folder.id)
        box.isClickable = !saving
        box.isFocusable = true
        box.alpha = if (saving) 0.5f else 1f
        box.contentDescription = string(if (assigned) R.string.team_coverage_cell_unassign else R.string.team_coverage_cell_assign, *names)
        box.setOnClickListener { pane.coverageAssign(folder.id, person.userId) }
        return box
    }

    // ===== The key, and calling out =====

    // TeamCoverageViews.kt: what a count means in each read mode the shown folders use: one count for the team in
    // shared folders, each assignee's own in read receipts ones, and in a personal folder only who is assigned.
    private fun renderLegend(
        group: LinearLayout,
        columns: List<CoverageFolder>,
    ) {
        val box = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        box.setPadding(0, dp(12), 0, 0)
        for (line in TeamCoverageRules.legend(columns)) {
            val words =
                when {
                    line.shows == TeamCoverageRules.Shows.TEAM -> R.string.team_coverage_legend_team
                    line.shows == TeamCoverageRules.Shows.EACH -> R.string.team_coverage_legend_each
                    line.mode == TeamState.MODE_PERSONAL -> R.string.team_coverage_legend_personal
                    else -> R.string.team_coverage_legend_assigned
                }
            val sentence = views.bolded(words, string(TeamFolderRules.readModeName(line.mode)) to true)
            box.addView(
                views
                    .line(
                        views.glyph(modeIcon(line.mode), colors.textSecondary, 14),
                        views.fill(sentence, 12f, colors.textSecondary),
                    ).apply {
                        setPadding(0, dp(2), 0, 0)
                    },
            )
        }
        if (TeamCoverageRules.hasPending(columns)) {
            box.addView(
                views.text(string(R.string.team_coverage_legend_pending), 12f, colors.textSecondary).apply {
                    setTypeface(typeface, Typeface.ITALIC)
                },
            )
        }
        group.addView(box)
    }

    // TeamCoverageViews.kt: how long a folder with stories waiting can go unread before it is called out. Those who may
    // edit the team's folders choose it; anyone else reads it, with who can change it.
    private fun renderDays(
        content: LinearLayout,
        data: TeamCoverage,
    ) {
        val group = views.group(content, string(R.string.team_coverage_group_calling))
        val row = views.row(group, string(R.string.team_coverage_call_out), string(R.string.team_coverage_call_out_hint))
        if (!TeamCoverageRules.controls(data).days) {
            val (value, detail) = TeamCoverageRules.staleDaysText(data)
            row.addView(views.text(views.sentence(value), 14f, bold = true))
            row.addView(views.secondary(views.sentence(detail)))
            return
        }
        val days = pane.coveragePendingDays ?: data.staleDays
        val saving = pane.coveragePendingDays != null
        val items =
            TeamCoverageRules.staleChoices(days).map { choice ->
                TeamSheetViews.ChipItem(plural(R.plurals.team_coverage_days, choice), choice == days, !saving) { checked ->
                    // TeamCoverageViews.kt: picking another day unchecks the last one, which asks nothing.
                    if (checked) pane.saveStaleDays(choice)
                }
            }
        views.chips(row, items, activity.dark, single = true)
        pane.staleDaysError?.let { row.addView(views.error(it)) }
    }

    private companion object {
        // TeamCoverageViews.kt: the grid's sizes in dp: the teammates' column, each folder's, and the rows' heights.
        const val GRID_WHO = 150
        const val GRID_FOLDER = 112
        const val GRID_HEAD = 64
        const val GRID_ROW = 56
        const val GRID_FOOT = 44
    }
}
