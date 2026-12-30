package com.newsblur.team

import android.content.Context
import android.graphics.Typeface
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.StringRes
import androidx.lifecycle.LifecycleCoroutineScope
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.design.AiClassifierPalette
import com.newsblur.util.UIUtils
import kotlinx.coroutines.launch
import java.util.TimeZone

/**
 * TeamScheduleViews.kt: Step 18 (Coverage and schedules) Android UI views.
 * Covers:
 *  - Folder settings Schedule section (Days grid on wide windows, day-list on phone, Q2 date overrides,
 *    Q1 dual-time note, Rotation cadence/order + one-off "Hand it on").
 *  - Time off pill and dialog with per-folder covering teammate pickers (Q7–Q9).
 *  - Expandable 12-week first-read median trend bar chart in Coverage.
 *  - Handoff notes sheet (pinned note, delete, composer, recent history).
 * All colors route through AiClassifierPalette.Colors (light, sepia/Sapia, dark, black) via TeamSheetViews.
 */
class TeamScheduleViews(
    private val activity: TeamDialogActivity,
    private val pane: TeamFoldersPane,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private val draftStore = TeamScheduleDraftStore()
    private val savingFolders = mutableSetOf<Long>()
    private val scheduleErrors = mutableMapOf<Long, String>()

    // Coverage 12-week trend state by folder_id.
    private val expandedTrends = mutableSetOf<Long>()
    private val loadedTrends = mutableMapOf<Long, TeamCoverageTrend>()
    private val loadingTrends = mutableSetOf<Long>()
    private val trendErrors = mutableMapOf<Long, String>()

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun appLocale() = TeamScheduleRules.localeOf(activity)

    private fun storyStrings() = TeamStoryStrings.from(activity)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    fun clearTeamState() {
        draftStore.clear()
        savingFolders.clear()
        scheduleErrors.clear()
        expandedTrends.clear()
        loadedTrends.clear()
        loadingTrends.clear()
        trendErrors.clear()
    }

    // ===== Folder Settings: Schedule Section =====

    fun renderFolderSchedule(
        content: LinearLayout,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        controls: TeamFolderRules.Controls,
    ) {
        val folderId = folder.id ?: return
        val group = views.group(content, string(R.string.team_schedule_group_title))
        val nameOf: (Long) -> String = { uid -> listing.member(uid)?.username ?: "#$uid" }
        val viewerId = activity.viewerId()
        val editable = controls.assignees

        // Current On-duty summary row (always visible when a schedule exists).
        if (folder.schedule != null) {
            val statusRow = views.row(group, null)
            val dutyLine =
                when {
                    folder.onDuty.isNotEmpty() ->
                        string(R.string.team_schedule_on_duty_now, views.names(folder.onDuty.map(nameOf)))
                    folder.scheduleFallback -> string(R.string.team_schedule_on_duty_fallback)
                    else -> string(R.string.team_schedule_on_duty_none)
                }
            statusRow.addView(
                views.text(
                    dutyLine,
                    14f,
                    if (folder.onDuty.isNotEmpty()) colors.matchText else colors.warningText,
                    bold = true,
                ),
            )
            val nextTs = folder.nextChange
            if (nextTs != null && folder.nextOnDuty.isNotEmpty()) {
                statusRow.addView(
                    views.secondary(
                        string(
                            R.string.team_schedule_next_change,
                            views.names(folder.nextOnDuty.map(nameOf)),
                            TeamScheduleRules.formatEpochTime(nextTs),
                        ),
                    ),
                )
            }
            if (folder.schedule.kind == "rotation" && (editable || (viewerId != null && viewerId in folder.onDuty))) {
                val eligible = listing.members.filter { TeamFolderRules.sees(folder.effectiveAudience, it.userId) }
                if (eligible.isNotEmpty()) {
                    views.buttons(
                        statusRow,
                        views.button(string(R.string.team_schedule_hand_it_on), enabled = folderId !in savingFolders) {
                            showHandItOnDialog(folderId, eligible)
                        },
                    )
                }
            }
        }

        val draft = draftStore.get(folderId, folder.schedule)
        val currentMode = draft?.kind ?: "none"
        val saving = folderId in savingFolders

        if (!editable) {
            if (draft == null) {
                val row = views.row(group, string(R.string.team_schedule_mode_none))
                row.addView(views.secondary(string(R.string.team_schedule_mode_none_tip)))
                return
            }
            renderReadOnlySchedule(group, listing, draft, nameOf)
            return
        }

        // Editable mode selector cards.
        val modeRow = views.row(group, string(R.string.team_schedule_mode_title), string(R.string.team_schedule_mode_hint))
        val defaultTz = draft?.timezone ?: folder.schedule?.timezone ?: TimeZone.getDefault().id
        val eligibleMembers = listing.members.filter { TeamFolderRules.sees(folder.effectiveAudience, it.userId) }

        views.optionCard(
            modeRow,
            string(R.string.team_schedule_mode_none),
            string(R.string.team_schedule_mode_none_tip),
            checked = currentMode == "none",
            enabled = !saving,
        ) {
            draftStore.put(folderId, null)
            if (folder.schedule != null) {
                deleteSchedule(folderId)
            } else {
                activity.render()
            }
        }
        views.optionCard(
            modeRow,
            string(R.string.team_schedule_mode_timetable),
            string(R.string.team_schedule_mode_timetable_tip),
            checked = currentMode == "timetable",
            enabled = !saving,
        ) {
            if (currentMode != "timetable") {
                draftStore.put(
                    folderId,
                    TeamSchedule(
                        id = folder.schedule?.id,
                        folderId = folderId,
                        kind = "timetable",
                        timezone = defaultTz,
                        shifts = folder.schedule?.shifts.orEmpty(),
                    ),
                )
                activity.render()
            }
        }
        views.optionCard(
            modeRow,
            string(R.string.team_schedule_mode_rotation),
            string(R.string.team_schedule_mode_rotation_tip),
            checked = currentMode == "rotation",
            enabled = !saving,
        ) {
            if (currentMode != "rotation") {
                val initialOrder =
                    folder.schedule?.turnOrder?.takeIf { it.isNotEmpty() }
                        ?: folder.assignees.takeIf { it.isNotEmpty() }
                        ?: eligibleMembers.map { it.userId }
                draftStore.put(
                    folderId,
                    TeamSchedule(
                        id = folder.schedule?.id,
                        folderId = folderId,
                        kind = "rotation",
                        timezone = defaultTz,
                        turnDays = folder.schedule?.turnDays ?: 7,
                        turnMinute = folder.schedule?.turnMinute ?: 540,
                        turnAnchor = folder.schedule?.turnAnchor ?: TeamScheduleRules.todayIso(),
                        turnOrder = initialOrder,
                        perTurn = folder.schedule?.perTurn ?: 1,
                    ),
                )
                activity.render()
            }
        }

        if (draft != null) {
            renderTimezoneRow(group, folderId, draft, saving)
            if (draft.kind == "timetable") {
                renderTimetableEditor(group, folderId, draft, eligibleMembers, nameOf, saving)
            } else {
                renderRotationEditor(group, folderId, draft, eligibleMembers, nameOf, saving)
            }

            val actionRow = views.row(group, null)
            val btns = mutableListOf<View>()
            btns +=
                views.button(
                    string(if (saving) R.string.team_saving else R.string.team_schedule_save),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !saving,
                ) {
                    saveSchedule(folderId, draftStore.current(folderId, draft))
                }
            if (folder.schedule != null) {
                btns +=
                    views.button(string(R.string.team_schedule_remove), enabled = !saving) {
                        deleteSchedule(folderId)
                    }
            }
            views.buttons(actionRow, *btns.toTypedArray())
            scheduleErrors[folderId]?.let { actionRow.addView(views.error(it)) }
        } else {
            scheduleErrors[folderId]?.let { group.addView(views.error(it)) }
        }
    }

    private fun renderTimezoneRow(
        group: LinearLayout,
        folderId: Long,
        draft: TeamSchedule,
        saving: Boolean,
    ) {
        val viewerTz = TimeZone.getDefault().id
        val tzRow = views.row(group, string(R.string.team_schedule_timezone_label))
        val tzChoices = (listOf(viewerTz, draft.timezone) + TeamScheduleRules.COMMON_TIMEZONES).distinct()
        views.buttons(
            tzRow,
            views.picker(draft.timezone, enabled = !saving) {
                val labels = tzChoices.toTypedArray()
                MaterialAlertDialogBuilder(activity)
                    .setTitle(R.string.team_schedule_timezone_label)
                    .setSingleChoiceItems(labels, tzChoices.indexOf(draft.timezone)) { dialog, which ->
                        dialog.dismiss()
                        draftStore.update(folderId, draft) { it.copy(timezone = tzChoices[which]) }
                        activity.render()
                    }.setNegativeButton(R.string.team_cancel, null)
                    .show()
            },
        )
        val nowSec = System.currentTimeMillis() / 1000L
        if (TeamScheduleRules.tzOffsetMinutes(draft.timezone, nowSec) != TeamScheduleRules.tzOffsetMinutes(viewerTz, nowSec)) {
            tzRow.addView(views.secondary(string(R.string.team_schedule_timezone_your_zone, draft.timezone, viewerTz)))
        }
    }

    private fun renderReadOnlySchedule(
        group: LinearLayout,
        listing: TeamFolderListing,
        schedule: TeamSchedule,
        nameOf: (Long) -> String,
    ) {
        val viewerTz = TimeZone.getDefault().id
        val nowSec = System.currentTimeMillis() / 1000L
        val modeTitle =
            string(if (schedule.kind == "rotation") R.string.team_schedule_mode_rotation else R.string.team_schedule_mode_timetable)
        val row = views.row(group, modeTitle, schedule.timezone)
        if (TeamScheduleRules.tzOffsetMinutes(schedule.timezone, nowSec) != TeamScheduleRules.tzOffsetMinutes(viewerTz, nowSec)) {
            row.addView(views.secondary(string(R.string.team_schedule_timezone_your_zone, schedule.timezone, viewerTz)))
        }
        if (schedule.kind == "timetable") {
            renderDaysGridOrList(row, schedule, nameOf, viewerTz, nowSec)
        } else {
            val cadence = cadenceLabel(schedule.turnDays)
            val orderText = views.names(schedule.turnOrder.map(nameOf))
            row.addView(views.text("$cadence · ${TeamScheduleRules.formatMinute(schedule.turnMinute)}"))
            if (orderText.isNotEmpty()) row.addView(views.secondary(orderText))
        }
    }

    private fun renderTimetableEditor(
        group: LinearLayout,
        folderId: Long,
        draft: TeamSchedule,
        eligibleMembers: List<TeamListingMember>,
        nameOf: (Long) -> String,
        saving: Boolean,
    ) {
        val viewerTz = TimeZone.getDefault().id
        val nowSec = System.currentTimeMillis() / 1000L
        val gridRow = views.row(group, string(R.string.team_schedule_days_grid_title))
        renderDaysGridOrList(gridRow, draft, nameOf, viewerTz, nowSec)

        val locale = appLocale()
        // Editable list of weekly shifts with delete action.
        val weekly = draft.shifts.withIndex().filter { !it.value.isDateOverride }
        if (weekly.isEmpty()) {
            gridRow.addView(views.secondary(string(R.string.team_schedule_days_grid_empty)).apply { setPadding(0, dp(4), 0, 0) })
        } else {
            for ((idx, shift) in weekly) {
                val daysText =
                    TeamScheduleRules.DAYS_OF_WEEK
                        .filter { (shift.days and it.bit) != 0 }
                        .joinToString(", ") { TeamScheduleRules.shortDayName(it, locale) }
                val range = "${TeamScheduleRules.formatMinute(shift.startMinute)}–${TeamScheduleRules.formatMinute(shift.endMinute)}"
                val dual = TeamScheduleRules.dualTimeLabel(shift.startMinute, shift.endMinute, draft.timezone, viewerTz, nowSec)
                val desc = if (dual != null) "${nameOf(shift.userId)} · $daysText · $range ($dual)" else "${nameOf(shift.userId)} · $daysText · $range"
                val line =
                    views.line(
                        views.fill(desc, 13f),
                        views.button(string(R.string.team_menu_remove), enabled = !saving) {
                            draftStore.update(folderId, draft) { base ->
                                base.copy(shifts = base.shifts.filterIndexed { i, _ -> i != idx })
                            }
                            activity.render()
                        },
                    )
                gridRow.addView(line.apply { setPadding(0, dp(4), 0, 0) })
            }
        }
        views.buttons(
            gridRow,
            views.button(string(R.string.team_schedule_add_shift), enabled = !saving && eligibleMembers.isNotEmpty()) {
                showAddShiftDialog(folderId, draftStore.current(folderId, draft), eligibleMembers, isOverride = false)
            },
        )

        // Q2: Date-specific overrides.
        val overrideRow = views.row(group, string(R.string.team_schedule_overrides_title), string(R.string.team_schedule_overrides_hint))
        val overrides = draft.shifts.withIndex().filter { it.value.isDateOverride }
        for ((idx, shift) in overrides) {
            val range = "${TeamScheduleRules.formatMinute(shift.startMinute)}–${TeamScheduleRules.formatMinute(shift.endMinute)}"
            val dual = TeamScheduleRules.dualTimeLabel(shift.startMinute, shift.endMinute, draft.timezone, viewerTz, nowSec)
            val desc =
                if (dual != null) {
                    "${shift.date} · ${nameOf(shift.userId)} · $range ($dual)"
                } else {
                    "${shift.date} · ${nameOf(shift.userId)} · $range"
                }
            val line =
                views.line(
                    views.fill(desc, 13f),
                    views.button(string(R.string.team_menu_remove), enabled = !saving) {
                        draftStore.update(folderId, draft) { base ->
                            base.copy(shifts = base.shifts.filterIndexed { i, _ -> i != idx })
                        }
                        activity.render()
                    },
                )
            overrideRow.addView(line.apply { setPadding(0, dp(4), 0, 0) })
        }
        views.buttons(
            overrideRow,
            views.button(string(R.string.team_schedule_add_override), enabled = !saving && eligibleMembers.isNotEmpty()) {
                showAddShiftDialog(folderId, draftStore.current(folderId, draft), eligibleMembers, isOverride = true)
            },
        )
    }

    /** Draws the Days grid (wide windows) or stacked day-list (phone) plus gap hours summary. */
    private fun renderDaysGridOrList(
        parent: LinearLayout,
        schedule: TeamSchedule,
        nameOf: (Long) -> String,
        viewerTz: String,
        nowSec: Long,
    ) {
        val locale = appLocale()
        val strings = storyStrings()
        val grid = TeamScheduleRules.buildDaysGrid(schedule.shifts, nameOf)
        val gapText =
            if (grid.gapHours > 0.0) {
                string(R.string.team_schedule_gap_hours, TeamScheduleRules.formatGapHours(grid.gapHours, strings, locale))
            } else {
                string(R.string.team_schedule_all_covered)
            }
        parent.addView(
            views.text(
                gapText,
                13f,
                if (grid.gapHours > 0.0) colors.warningText else colors.matchText,
                bold = true,
            ).apply { setPadding(0, dp(4), 0, dp(6)) },
        )

        val wide = activity.wide()
        for (dayRow in grid.rows) {
            val dayLabel = TeamScheduleRules.shortDayName(dayRow.day, locale)
            if (wide) {
                val container =
                    LinearLayout(activity).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        setPadding(0, dp(3), 0, dp(3))
                    }
                container.addView(
                    views.text(dayLabel, 12f, colors.textSecondary, bold = true),
                    LinearLayout.LayoutParams(dp(38), ViewGroup.LayoutParams.WRAP_CONTENT),
                )
                val track =
                    LinearLayout(activity).apply {
                        orientation = LinearLayout.HORIZONTAL
                        background = views.rounded(colors.meterTrack, colors.cardBorder, 4)
                    }
                if (dayRow.segments.isEmpty()) {
                    track.addView(
                        views.text(string(R.string.team_schedule_no_shifts_day), 11f, colors.textSecondary).apply {
                            gravity = Gravity.CENTER
                            setPadding(dp(4), dp(4), dp(4), dp(4))
                        },
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(24)),
                    )
                } else {
                    var cursor = 0
                    for (seg in dayRow.segments.filter { it.lane == 0 }) {
                        if (seg.startMinute > cursor) {
                            val gapWeight = (seg.startMinute - cursor).toFloat() / 1440f
                            track.addView(View(activity), LinearLayout.LayoutParams(0, dp(24), gapWeight))
                        }
                        val segWeight = (seg.endMinute - seg.startMinute).coerceAtLeast(30).toFloat() / 1440f
                        track.addView(
                            TextView(activity).apply {
                                text = seg.label
                                textSize = 11f
                                maxLines = 1
                                gravity = Gravity.CENTER
                                setTextColor(colors.accentText)
                                background = views.rounded(colors.accent, colors.accent, 3)
                                setPadding(dp(4), 0, dp(4), 0)
                            },
                            LinearLayout.LayoutParams(0, dp(24), segWeight),
                        )
                        cursor = seg.endMinute
                    }
                    if (cursor < 1440) {
                        track.addView(View(activity), LinearLayout.LayoutParams(0, dp(24), (1440 - cursor).toFloat() / 1440f))
                    }
                }
                container.addView(track, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
                parent.addView(container)
            } else {
                // Compact phone layout: clean day-list row.
                val summary =
                    if (dayRow.segments.isEmpty()) {
                        string(R.string.team_schedule_no_shifts_day)
                    } else {
                        dayRow.segments.joinToString(", ") { seg ->
                            val r = "${TeamScheduleRules.formatMinute(seg.startMinute)}–${TeamScheduleRules.formatMinute(seg.endMinute)}"
                            val dual = TeamScheduleRules.dualTimeLabel(seg.startMinute, seg.endMinute, schedule.timezone, viewerTz, nowSec)
                            if (dual != null) "${seg.label} $r ($dual)" else "${seg.label} $r"
                        }
                    }
                parent.addView(
                    views.line(
                        views.word(dayLabel, 12f, colors.textSecondary, bold = true).apply { minWidth = dp(34) },
                        views.fill(summary, 12f, if (dayRow.segments.isEmpty()) colors.textSecondary else colors.textPrimary),
                    ).apply { setPadding(0, dp(2), 0, dp(2)) },
                )
            }
        }
    }

    private fun renderRotationEditor(
        group: LinearLayout,
        folderId: Long,
        draft: TeamSchedule,
        eligibleMembers: List<TeamListingMember>,
        nameOf: (Long) -> String,
        saving: Boolean,
    ) {
        val cadenceRow = views.row(group, string(R.string.team_schedule_rotation_cadence))
        views.chips(
            cadenceRow,
            TeamScheduleRules.ROTATION_CADENCE_DAYS.map { days ->
                TeamSheetViews.ChipItem(cadenceLabel(days), draft.turnDays == days, !saving) { checked ->
                    if (checked) {
                        draftStore.update(folderId, draft) { it.copy(turnDays = days) }
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        val perTurnRow = views.row(group, string(R.string.team_schedule_rotation_per_turn))
        views.chips(
            perTurnRow,
            listOf(1, 2, 3).map { count ->
                TeamSheetViews.ChipItem(count.toString(), draft.perTurn == count, !saving) { checked ->
                    if (checked) {
                        draftStore.update(folderId, draft) { it.copy(perTurn = count) }
                        activity.render()
                    }
                }
            },
            activity.dark,
            single = true,
        )

        val timeRow = views.row(group, string(R.string.team_schedule_rotation_turn_time))
        val timeText = TeamScheduleRules.formatMinute(draft.turnMinute)
        timeRow.addView(
            views.input(timeText, R.string.team_schedule_start_time) { value ->
                draftStore.updateTurnTime(folderId, draft, value)
            }.apply {
                isEnabled = !saving
                tag = "sched_turn_time:$folderId"
            },
        )

        val orderRow = views.row(group, string(R.string.team_schedule_rotation_order), string(R.string.team_schedule_rotation_order_hint))
        val order = draft.turnOrder.toMutableList()
        views.chips(
            orderRow,
            eligibleMembers.map { m ->
                TeamSheetViews.ChipItem(m.username, m.userId in order, !saving, face = m.username) { checked ->
                    draftStore.update(folderId, draft) { base ->
                        val currentOrder = base.turnOrder
                        val updated = if (checked) (currentOrder + m.userId).distinct() else currentOrder.filter { it != m.userId }
                        base.copy(turnOrder = updated)
                    }
                    activity.render()
                }
            },
            activity.dark,
        )
        order.forEachIndexed { idx, uid ->
            val btns = mutableListOf<View>()
            if (idx > 0) {
                btns +=
                    views.button("↑", enabled = !saving) {
                        draftStore.update(folderId, draft) { base ->
                            val copy = base.turnOrder.toMutableList()
                            if (idx in 1 until copy.size) {
                                val tmp = copy[idx - 1]
                                copy[idx - 1] = copy[idx]
                                copy[idx] = tmp
                            }
                            base.copy(turnOrder = copy)
                        }
                        activity.render()
                    }
            }
            if (idx < order.lastIndex) {
                btns +=
                    views.button("↓", enabled = !saving) {
                        draftStore.update(folderId, draft) { base ->
                            val copy = base.turnOrder.toMutableList()
                            if (idx in 0 until copy.lastIndex) {
                                val tmp = copy[idx + 1]
                                copy[idx + 1] = copy[idx]
                                copy[idx] = tmp
                            }
                            base.copy(turnOrder = copy)
                        }
                        activity.render()
                    }
            }
            val line = views.line(views.fill("${idx + 1}. ${nameOf(uid)}", 13f, bold = true))
            btns.forEach { line.addView(it) }
            orderRow.addView(line.apply { setPadding(0, dp(3), 0, 0) })
        }
    }

    private fun cadenceLabel(days: Int): String =
        when (days) {
            1 -> string(R.string.team_schedule_rotation_daily)
            14 -> string(R.string.team_schedule_rotation_biweekly)
            else -> string(R.string.team_schedule_rotation_weekly)
        }

    private fun showAddShiftDialog(
        folderId: Long,
        draft: TeamSchedule,
        eligibleMembers: List<TeamListingMember>,
        isOverride: Boolean,
    ) {
        var selectedUserId = eligibleMembers.first().userId
        var selectedDays = if (isOverride) 0 else (1 or 2 or 4 or 8 or 16)
        var dateValue = TeamScheduleRules.todayIso()
        var startValue = "09:00"
        var endValue = "17:00"

        val body =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(18), dp(10), dp(18), dp(6))
            }
        body.addView(views.text(string(R.string.team_schedule_shift_person), 13f, colors.textSecondary, bold = true))
        views.chips(
            body,
            eligibleMembers.map { m ->
                TeamSheetViews.ChipItem(m.username, m.userId == selectedUserId, true, face = m.username) { checked ->
                    if (checked) selectedUserId = m.userId
                }
            },
            activity.dark,
            single = true,
        )

        if (isOverride) {
            body.addView(views.text(string(R.string.team_schedule_override_date_hint), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            body.addView(views.input(dateValue, R.string.team_schedule_override_date_hint) { dateValue = it })
        } else {
            val locale = appLocale()
            body.addView(views.text(string(R.string.team_schedule_shift_days), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            views.chips(
                body,
                TeamScheduleRules.DAYS_OF_WEEK.map { d ->
                    TeamSheetViews.ChipItem(TeamScheduleRules.shortDayName(d, locale), (selectedDays and d.bit) != 0, true) { checked ->
                        selectedDays = if (checked) (selectedDays or d.bit) else (selectedDays and d.bit.inv())
                    }
                },
                activity.dark,
            )
        }

        body.addView(views.text(string(R.string.team_schedule_start_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        body.addView(views.input(startValue, R.string.team_schedule_start_time) { startValue = it })
        body.addView(views.text(string(R.string.team_schedule_end_time), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        body.addView(views.input(endValue, R.string.team_schedule_end_time) { endValue = it })

        val scroll = ScrollView(activity).apply { addView(body) }
        MaterialAlertDialogBuilder(activity)
            .setTitle(if (isOverride) R.string.team_schedule_add_override else R.string.team_schedule_add_shift)
            .setView(scroll)
            .setPositiveButton(R.string.team_menu_save) { _, _ ->
                val startMin = TeamScheduleRules.parseClock(startValue) ?: 540
                val endMin = TeamScheduleRules.parseClock(endValue) ?: 1020
                val shift =
                    TeamShift(
                        userId = selectedUserId,
                        days = if (isOverride) 0 else selectedDays,
                        date = if (isOverride) dateValue.trim() else null,
                        startMinute = startMin,
                        endMinute = endMin,
                    )
                draftStore.update(folderId, draft) { base -> base.copy(shifts = base.shifts + shift) }
                activity.render()
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun showHandItOnDialog(
        folderId: Long,
        eligibleMembers: List<TeamListingMember>,
    ) {
        val team = activity.team ?: return
        val labels = eligibleMembers.map { it.username }.toTypedArray()
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_schedule_hand_it_on_title)
            .setItems(labels) { _, which ->
                val target = eligibleMembers[which]
                savingFolders += folderId
                scheduleErrors.remove(folderId)
                activity.render()
                activity.lifecycleScope.launch {
                    val answer = activity.send(TeamScheduleRequests.turnRotation(team.id, folderId, target.userId))
                    savingFolders -= folderId
                    if (answer.ok) {
                        activity.showPill(string(R.string.team_saved))
                        pane.loadFolders()
                    } else {
                        scheduleErrors[folderId] = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        activity.render()
                    }
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    private fun saveSchedule(
        folderId: Long,
        draft: TeamSchedule,
    ) {
        val team = activity.team ?: return
        savingFolders += folderId
        scheduleErrors.remove(folderId)
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamScheduleRequests.saveSchedule(team.id, folderId, draft))
            savingFolders -= folderId
            if (answer.ok) {
                draftStore.remove(folderId)
                activity.showPill(string(R.string.team_saved))
                pane.loadFolders()
            } else {
                scheduleErrors[folderId] = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                activity.render()
            }
        }
    }

    private fun deleteSchedule(folderId: Long) {
        val team = activity.team ?: return
        savingFolders += folderId
        scheduleErrors.remove(folderId)
        activity.render()
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamScheduleRequests.deleteSchedule(team.id, folderId))
            savingFolders -= folderId
            if (answer.ok) {
                draftStore.remove(folderId)
                activity.showPill(string(R.string.team_saved))
                pane.loadFolders()
            } else {
                scheduleErrors[folderId] = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                activity.render()
            }
        }
    }

    // ===== Coverage 12-week Trend =====

    fun renderCoverageTrend(
        parent: LinearLayout,
        teamId: Long,
        folderId: Long,
    ) {
        val expanded = folderId in expandedTrends
        parent.addView(
            views.link(string(if (expanded) R.string.team_coverage_trend_hide else R.string.team_coverage_trend_show)) {
                if (expanded) {
                    expandedTrends -= folderId
                    activity.render()
                } else {
                    expandedTrends += folderId
                    if (folderId !in loadedTrends && folderId !in loadingTrends) loadTrend(teamId, folderId)
                    activity.render()
                }
            },
        )
        if (!expanded) return
        val box =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(10), dp(8), dp(10), dp(8))
            }
        when {
            folderId in loadingTrends -> box.addView(views.secondary(string(R.string.team_loading)))
            trendErrors[folderId] != null -> box.addView(views.error(trendErrors[folderId]!!))
            else -> {
                val trend = loadedTrends[folderId]
                val bars = trend?.weeks?.let { TeamScheduleRules.trendBars(it, storyStrings()) }.orEmpty()
                if (bars.isEmpty() || bars.all { it.week.medianSeconds == null }) {
                    box.addView(views.secondary(string(R.string.team_coverage_trend_empty)))
                } else {
                    val chart =
                        LinearLayout(activity).apply {
                            orientation = LinearLayout.HORIZONTAL
                            gravity = Gravity.BOTTOM
                        }
                    val maxHeightPx = dp(64)
                    for (bar in bars) {
                        val col =
                            LinearLayout(activity).apply {
                                orientation = LinearLayout.VERTICAL
                                gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
                            }
                        val barH = (bar.heightRatio * maxHeightPx).toInt().coerceAtLeast(if (bar.week.medianSeconds != null) dp(4) else dp(2))
                        col.addView(
                            View(activity).apply {
                                background =
                                    views.rounded(
                                        if (bar.week.medianSeconds != null) colors.accent else colors.meterTrack,
                                        if (bar.week.medianSeconds != null) colors.accent else colors.meterTrack,
                                        3,
                                    )
                            },
                            LinearLayout.LayoutParams(dp(14), barH),
                        )
                        val weekLabel = bar.week.start.takeLast(5)
                        col.addView(
                            views.text(weekLabel, 9f, colors.textSecondary).apply {
                                gravity = Gravity.CENTER
                                maxLines = 1
                            },
                        )
                        chart.addView(col, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
                    }
                    box.addView(chart, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(88)))
                    val latest = bars.lastOrNull { it.week.medianSeconds != null }
                    if (latest != null) {
                        box.addView(
                            views.secondary("${latest.week.start}: ${latest.label}").apply { setPadding(0, dp(4), 0, 0) },
                        )
                    }
                }
            }
        }
        parent.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) },
        )
    }

    private fun loadTrend(
        teamId: Long,
        folderId: Long,
    ) {
        loadingTrends += folderId
        trendErrors.remove(folderId)
        activity.lifecycleScope.launch {
            val answer = activity.send(TeamScheduleRequests.coverageTrend(teamId, folderId))
            loadingTrends -= folderId
            val trend = TeamCoverageTrend.from(answer.body)?.takeIf { answer.ok }
            if (trend != null) {
                loadedTrends[folderId] = trend
            } else {
                trendErrors[folderId] = answer.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    companion object {
        /** Renders a calm Time off pill usable in Members & Coverage across all four Android themes. */
        fun timeOffPill(
            context: Context,
            views: TeamSheetViews,
            entry: TeamTimeOff,
        ): TextView {
            val dp = { v: Int -> UIUtils.dp2px(context, v) }
            val label =
                when {
                    entry.active && !entry.ends.isNullOrBlank() -> context.getString(R.string.team_time_off_pill_active, entry.ends)
                    entry.active -> context.getString(R.string.team_time_off_pill_active_open)
                    else -> context.getString(R.string.team_time_off_pill_scheduled, entry.starts)
                }
            return TextView(context).apply {
                text = label
                textSize = 12f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(views.colors.textPrimary)
                background = views.rounded(views.colors.billingBackground, views.colors.billingBorder, 12)
                setPadding(dp(8), dp(3), dp(8), dp(3))
            }
        }

        /** Q7–Q9: Time off sheet dialog with start/end dates and per-folder covering teammate pickers. */
        fun showTimeOffDialog(
            activity: TeamDialogActivity,
            team: TeamPayload,
            member: TeamPayloadMember,
            existing: TeamTimeOff?,
            folders: List<TeamListedFolder>,
            onSaved: () -> Unit,
        ) {
            val views = activity.views
            val colors = views.colors
            val dp = { v: Int -> UIUtils.dp2px(activity, v) }

            var starts = existing?.starts?.takeIf { it.isNotBlank() } ?: TeamScheduleRules.todayIso()
            var ends = existing?.ends.orEmpty()
            val selectedCovers = linkedMapOf<Long, Long>()
            existing?.covers?.forEach { (k, v) -> k.toLongOrNull()?.let { selectedCovers[it] = v } }

            val assignedFolders = folders.filter { it.id != null && member.userId in it.assignees }

            val body =
                LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(18), dp(10), dp(18), dp(6))
                }
            body.addView(views.secondary(activity.getString(R.string.team_time_off_pauses_note)))
            body.addView(views.text(activity.getString(R.string.team_time_off_starts), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(10), 0, 0) })
            body.addView(views.input(starts, R.string.team_schedule_override_date_hint) { starts = it })
            body.addView(views.text(activity.getString(R.string.team_time_off_ends), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
            body.addView(views.input(ends, R.string.team_time_off_until_back) { ends = it })

            if (assignedFolders.isNotEmpty()) {
                body.addView(views.text(activity.getString(R.string.team_time_off_covers_title), 14f, bold = true).apply { setPadding(0, dp(12), 0, 0) })
                body.addView(views.secondary(activity.getString(R.string.team_time_off_covers_hint)))
                for (folder in assignedFolders) {
                    val fid = folder.id ?: continue
                    val candidates =
                        team.members.filter { m ->
                            m.userId != member.userId && TeamFolderRules.sees(folder.effectiveAudience, m.userId)
                        }
                    body.addView(views.text(folder.title, 13f, bold = true).apply { setPadding(0, dp(8), 0, dp(2)) })
                    val currentCover = selectedCovers[fid]
                    val chipItems =
                        listOf(
                            TeamSheetViews.ChipItem(activity.getString(R.string.team_time_off_no_cover), currentCover == null, true) { checked ->
                                if (checked) selectedCovers.remove(fid)
                            },
                        ) +
                            candidates.map { cand ->
                                TeamSheetViews.ChipItem(cand.username, currentCover == cand.userId, true, face = cand.username) { checked ->
                                    if (checked) selectedCovers[fid] = cand.userId
                                }
                            }
                    views.chips(body, chipItems, activity.dark, single = true)
                }
            }

            val scroll = ScrollView(activity).apply { addView(body) }
            val builder =
                MaterialAlertDialogBuilder(activity)
                    .setTitle("${activity.getString(R.string.team_time_off_title)} · ${member.username}")
                    .setView(scroll)
                    .setPositiveButton(R.string.team_time_off_save) { _, _ ->
                        activity.lifecycleScope.launch {
                            val req =
                                TeamScheduleRequests.saveTimeOff(
                                    team.id,
                                    member.userId,
                                    starts,
                                    ends.takeIf { it.isNotBlank() },
                                    selectedCovers,
                                    timeOffId = existing?.id,
                                )
                            val ans = activity.send(req)
                            if (ans.ok) {
                                activity.showPill(activity.getString(R.string.team_saved))
                                onSaved()
                            } else {
                                activity.showPill(ans.message?.takeIf { it.isNotBlank() } ?: activity.getString(R.string.team_menu_refused))
                            }
                        }
                    }.setNegativeButton(R.string.team_cancel, null)
            if (existing != null) {
                builder.setNeutralButton(R.string.team_time_off_end_now) { _, _ ->
                    activity.lifecycleScope.launch {
                        val ans = activity.send(TeamScheduleRequests.deleteTimeOff(team.id, existing.id))
                        if (ans.ok) {
                            activity.showPill(activity.getString(R.string.team_saved))
                            onSaved()
                        } else {
                            activity.showPill(ans.message?.takeIf { it.isNotBlank() } ?: activity.getString(R.string.team_menu_refused))
                        }
                    }
                }
            }
            builder.show()
        }

        /** Q10: Handoff notes dialog opened from a team folder's story list banner. */
        fun showHandoffDialog(
            context: Context,
            scope: LifecycleCoroutineScope,
            colors: AiClassifierPalette.Colors,
            send: suspend (TeamRequests.Request) -> TeamApi.Answer,
            teamId: Long,
            folderId: Long,
            folderTitle: String,
            onChanged: () -> Unit,
        ) {
            val views = TeamSheetViews(context, colors)
            val dp = { v: Int -> UIUtils.dp2px(context, v) }
            val container =
                LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(18), dp(10), dp(18), dp(10))
                }
            val listBox = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            val statusView = views.secondary(context.getString(R.string.team_loading))
            listBox.addView(statusView)

            var draftText = ""
            val input =
                views.input("", R.string.team_handoff_placeholder, lines = 3) { draftText = it }.apply {
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                }
            val errorText = views.error("").apply { visibility = View.GONE }

            container.addView(input)
            val postBtn = views.button(context.getString(R.string.team_handoff_post), TeamSheetViews.Kind.MAIN) {}
            views.buttons(container, postBtn)
            container.addView(errorText)
            container.addView(
                views.text(context.getString(R.string.team_handoff_history), 13f, colors.textSecondary, bold = true).apply {
                    setPadding(0, dp(12), 0, dp(4))
                },
            )
            container.addView(listBox)

            val scroll = ScrollView(context).apply { addView(container) }
            val dialog =
                MaterialAlertDialogBuilder(context)
                    .setTitle("${context.getString(R.string.team_handoff_title)} · $folderTitle")
                    .setView(scroll)
                    .setNegativeButton(R.string.team_notify_close, null)
                    .create()

            fun renderNotes(notes: List<TeamHandoffNote>) {
                listBox.removeAllViews()
                if (notes.isEmpty()) {
                    listBox.addView(views.secondary(context.getString(R.string.team_handoff_empty)))
                    return
                }
                for (note in notes) {
                    val card =
                        LinearLayout(context).apply {
                            orientation = LinearLayout.VERTICAL
                            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                            setPadding(dp(10), dp(8), dp(10), dp(8))
                        }
                    card.addView(views.text(note.author, 13f, bold = true))
                    card.addView(views.text(note.text, 14f).apply { setPadding(0, dp(2), 0, 0) })
                    if (note.canDelete) {
                        card.addView(
                            views.link(context.getString(R.string.team_story_delete)) {
                                scope.launch {
                                    val ans = send(TeamScheduleRequests.deleteHandoff(teamId, note.id))
                                    if (ans.ok) {
                                        errorText.visibility = View.GONE
                                        val remaining = notes.filter { it.id != note.id }
                                        TeamStateStore.updateHandoff(folderId, remaining.firstOrNull())
                                        renderNotes(remaining)
                                        onChanged()
                                    } else {
                                        errorText.text = ans.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_menu_refused)
                                        errorText.visibility = View.VISIBLE
                                    }
                                }
                            },
                        )
                    }
                    listBox.addView(
                        card,
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                            topMargin = dp(6)
                        },
                    )
                }
            }

            fun loadNotes() {
                scope.launch {
                    val ans = send(TeamScheduleRequests.handoffs(teamId, folderId))
                    if (!ans.ok) {
                        val msg = ans.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_menu_refused)
                        errorText.text = msg
                        errorText.visibility = View.VISIBLE
                        if (statusView.parent != null) {
                            statusView.visibility = View.GONE
                        }
                        return@launch
                    }
                    errorText.visibility = View.GONE
                    val list =
                        ((ans.body?.get("notes") ?: ans.body?.get("handoffs")) as? JsonArray)
                            ?.mapNotNull { TeamHandoffNote.fromJson(it as? JsonObject) }
                            .orEmpty()
                    TeamStateStore.updateHandoff(folderId, list.firstOrNull())
                    renderNotes(list)
                }
            }

            postBtn.setOnClickListener {
                val trimmed = draftText.trim()
                if (trimmed.isEmpty()) return@setOnClickListener
                postBtn.isEnabled = false
                errorText.visibility = View.GONE
                scope.launch {
                    val ans = send(TeamScheduleRequests.saveHandoff(teamId, folderId, trimmed))
                    postBtn.isEnabled = true
                    if (ans.ok) {
                        val saved = TeamHandoffNote.fromJson((ans.body?.get("note") ?: ans.body?.get("handoff")) as? JsonObject)
                        if (saved != null) TeamStateStore.updateHandoff(folderId, saved)
                        input.setText("")
                        draftText = ""
                        onChanged()
                        loadNotes()
                    } else {
                        errorText.text = ans.message?.takeIf { it.isNotBlank() } ?: context.getString(R.string.team_menu_refused)
                        errorText.visibility = View.VISIBLE
                    }
                }
            }

            dialog.show()
            loadNotes()
        }
    }
}
