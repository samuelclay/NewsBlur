package com.newsblur.team

import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.realtime.RealtimeMessage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

/**
 * Test_TeamSchedule.kt: unit tests for Step 18 (Coverage and schedules) pure rules, models,
 * realtime handoff parser, notification checkup cells, escalation & on_duty rule params,
 * activity log sentences, and 12-week trend scaling.
 */
class Test_TeamSchedule {
    @Test
    fun test_daysGridProjectsWeeklyOvernightOverlapLanesAndOverrides() {
        val shifts =
            listOf(
                // Mon–Fri 09:00–17:00
                TeamShift(userId = 1L, days = 1 or 2 or 4 or 8 or 16, startMinute = 540, endMinute = 1020),
                // Mon overlap 15:00–21:00
                TeamShift(userId = 2L, days = 1, startMinute = 900, endMinute = 1260),
                // Fri overnight 22:00–06:00 (spills into Saturday 00:00–06:00)
                TeamShift(userId = 3L, days = 16, startMinute = 1320, endMinute = 360),
                // Date override Q2
                TeamShift(userId = 4L, days = 0, date = "2026-12-25", startMinute = 600, endMinute = 960),
            )
        val names = mapOf(1L to "maya", 2L to "devon", 3L to "priya", 4L to "sam")
        val grid = TeamScheduleRules.buildDaysGrid(shifts) { names[it] ?: "u$it" }

        assertEquals(7, grid.rows.size)
        // Monday has 2 overlapping shifts -> 2 lanes
        val mon = grid.rows[0]
        assertEquals(2, mon.laneCount)
        assertEquals(2, mon.segments.size)
        assertEquals(0, mon.segments[0].lane)
        assertEquals(1, mon.segments[1].lane)

        // Friday ends with overnight segment continuing to next day; Saturday starts with continuation from prev
        val fri = grid.rows[4]
        val sat = grid.rows[5]
        assertTrue(fri.segments.any { it.userId == 3L && it.startMinute == 1320 && it.endMinute == 1440 && it.contToNext })
        assertTrue(sat.segments.any { it.userId == 3L && it.startMinute == 0 && it.endMinute == 360 && it.contFromPrev })

        // Sunday is completely uncovered -> 24h gap
        val sun = grid.rows[6]
        assertTrue(sun.segments.isEmpty())
        assertEquals(1, sun.gaps.size)
        assertEquals(0, sun.gaps[0].startMinute)
        assertEquals(1440, sun.gaps[0].endMinute)

        // Q2 override preserved separately
        assertEquals(1, grid.overrides.size)
        assertEquals("2026-12-25", grid.overrides[0].date)
        assertTrue(grid.gapHours > 100.0)
    }

    @Test
    fun test_timezoneDualTimeConversionIncludingHalfHourOffsets() {
        // 2026-07-01 12:00:00 UTC (summer: America/New_York is UTC-4, Asia/Kolkata is UTC+5:30)
        val summerUtc = 1782907200L
        val converted = TeamScheduleRules.convertMinuteBetweenZones(540, "UTC", "Asia/Kolkata", summerUtc)
        // 09:00 UTC + 5h30 = 14:30 IST (870 min), same day
        assertEquals(870, converted.minute)
        assertEquals(0, converted.dayDelta)

        // Same offset returns null dual label
        assertNull(TeamScheduleRules.dualTimeLabel(540, 1020, "UTC", "UTC", summerUtc))

        // Different offset returns converted range
        val dual = TeamScheduleRules.dualTimeLabel(540, 1020, "America/New_York", "UTC", summerUtc)
        assertEquals("13:00–21:00", dual)
    }

    @Test
    fun test_shiftEndPromptWindowAndRecentHandoffSuppression() {
        val now = 1_780_000_000L
        val sched = TeamSchedule(kind = "timetable", timezone = "UTC")
        val folder =
            TeamFolder(
                id = 10L,
                path = listOf("Team", "Courts"),
                readMode = TeamState.MODE_SHARED,
                audience = null,
                assignees = listOf(1L, 2L),
                root = false,
                schedule = sched,
                onDuty = listOf(1L),
                nextChange = now + 15 * 60L,
                nextOnDuty = listOf(2L),
            )

        // Within 30 min window & viewer on duty leaving -> shows prompt
        val prompt = TeamScheduleRules.shiftEndPrompt(folder, viewerId = 1L, nowEpochSeconds = now, latestHandoff = null)
        assertNotNull(prompt)
        assertEquals(15, prompt!!.minutesLeft)
        assertEquals(listOf(2L), prompt.nextOnDutyIds)

        // Viewer staying on duty next shift -> no prompt
        val staying = folder.copy(nextOnDuty = listOf(1L, 2L))
        assertNull(TeamScheduleRules.shiftEndPrompt(staying, viewerId = 1L, nowEpochSeconds = now, latestHandoff = null))

        // Viewer already left a handoff 10 min ago -> suppressed
        val recent = TeamHandoffNote(id = 9L, folderId = 10L, authorId = 1L, author = "maya", text = "All clear", createdAt = now - 600L)
        assertNull(TeamScheduleRules.shiftEndPrompt(folder, viewerId = 1L, nowEpochSeconds = now, latestHandoff = recent))

        // More than 30 min away -> no prompt
        val far = folder.copy(nextChange = now + 45 * 60L)
        assertNull(TeamScheduleRules.shiftEndPrompt(far, viewerId = 1L, nowEpochSeconds = now, latestHandoff = null))
    }

    @Test
    fun test_timeOffPermissionsAndActivePreference() {
        // Q9: self can always manage own Time off; canEditFolders can manage anyone's
        assertTrue(TeamScheduleRules.canManageTimeOff(targetUserId = 5L, viewerId = 5L, canEditFolders = false))
        assertFalse(TeamScheduleRules.canManageTimeOff(targetUserId = 6L, viewerId = 5L, canEditFolders = false))
        assertTrue(TeamScheduleRules.canManageTimeOff(targetUserId = 6L, viewerId = 5L, canEditFolders = true))

        // Active entry beats upcoming entry
        val upcoming = TeamTimeOff(id = 1L, userId = 5L, username = "maya", starts = "2026-12-20", active = false)
        val active = TeamTimeOff(id = 2L, userId = 5L, username = "maya", starts = "2026-12-15", ends = "2026-12-18", active = true)
        assertEquals(2L, TeamScheduleRules.timeOffForUser(listOf(upcoming, active), 5L)?.id)
    }

    @Test
    fun test_handoffRealtimeParserHandlesSaveAndDelete() {
        val rawSave =
            """team:handoff:42:{"id":7,"folder_id":42,"author_id":1,"author":"maya","text":"Watch zoning vote","created_at":1780000100,"can_delete":true}"""
        val parsed = TeamScheduleRules.parseHandoffMessage(rawSave)
        assertNotNull(parsed)
        assertEquals(42L, parsed!!.first)
        assertEquals("Watch zoning vote", parsed.second?.text)
        assertTrue(parsed.second?.canDelete == true)

        val rtSave = RealtimeMessage.parse(RealtimeMessage.EVENT_USER_UPDATE, listOf("user", rawSave))
        assertTrue(rtSave is RealtimeMessage.TeamHandoff)
        assertEquals(42L, (rtSave as RealtimeMessage.TeamHandoff).folderId)
        assertNotNull(rtSave.payloadJson)

        val rawDel = "team:handoff:42:deleted"
        val parsedDel = TeamScheduleRules.parseHandoffMessage(rawDel)
        assertNotNull(parsedDel)
        assertEquals(42L, parsedDel!!.first)
        assertNull(parsedDel.second)

        val rtDel = RealtimeMessage.parse(RealtimeMessage.EVENT_USER_UPDATE, listOf("user", rawDel))
        assertTrue(rtDel is RealtimeMessage.TeamHandoff)
        assertNull((rtDel as RealtimeMessage.TeamHandoff).payloadJson)
    }

    @Test
    fun test_checkupTimeOffAndNotScheduledAreCalmOffAndRuleEscalationClears() {
        val timeOffCell = NotifyCell(cell = "time_off", until = "2026-12-20")
        val timeOffView = TeamNotifyRules.cellView(timeOffCell)
        assertEquals(TeamNotifyRules.Tone.OFF, timeOffView.tone)
        assertEquals(R.string.team_notify_cell_time_off_word, TeamNotifyRules.cellWord(timeOffView))
        assertEquals(R.string.team_notify_cell_time_off_until, TeamNotifyRules.cellSentence(timeOffCell, "maya", "Courts").text)

        val offDutyCell = NotifyCell(cell = "not_scheduled")
        val offDutyView = TeamNotifyRules.cellView(offDutyCell)
        assertEquals(TeamNotifyRules.Tone.OFF, offDutyView.tone)
        assertEquals(R.string.team_notify_cell_off_duty_word, TeamNotifyRules.cellWord(offDutyView))
        assertEquals(R.string.team_notify_cell_not_scheduled, TeamNotifyRules.cellSentence(offDutyCell, "maya", "Courts").text)

        // Quiet cells never render failing channel rows
        val rule = NotifyRule(ruleId = 1L, trigger = "every", audience = "on_duty", phone = true, email = true, escalateMinutes = 15)
        assertTrue(TeamNotifyRules.cellChannels(rule, timeOffCell).isEmpty())
        assertTrue(TeamNotifyRules.cellChannels(rule, offDutyCell).isEmpty())

        // Rule sentences include on_duty + escalation
        val sentences = TeamNotifyRules.ruleSentences(rule) { emptyList() }
        assertTrue(sentences.any { it.text == R.string.team_notify_rule_for_on_duty_folder })
        assertTrue(sentences.any { it.text == R.string.team_notify_rule_escalate })

        // Escalation set & clear params
        val place = TeamRuleEditor.Place(folderId = 10L, title = "Courts")
        val setReq = TeamRuleEditor.ruleRequest(1L, place, rule, TeamRuleEditor.Fields(escalateMinutes = 30))
        assertNotNull(setReq)
        assertTrue(("escalate_minutes" to "30") in setReq!!.params)

        val clearReq = TeamRuleEditor.ruleRequest(1L, place, rule, TeamRuleEditor.Fields(clearEscalate = true))
        assertNotNull(clearReq)
        assertTrue(("escalate_minutes" to "") in clearReq!!.params)

        val shownCleared = TeamRuleEditor.Shown.of(rule).applying(TeamRuleEditor.Fields(clearEscalate = true))
        assertNull(shownCleared.escalateMinutes)

        // Estimate request sends audience=on_duty only for on_duty
        val estOnDuty = TeamRuleEditor.estimateRequest(1L, place, "every", "immediately", "on_duty")
        assertTrue(("audience" to "on_duty") in estOnDuty.params)
        val estEveryone = TeamRuleEditor.estimateRequest(1L, place, "every", "immediately", "everyone")
        assertFalse(estEveryone.params.any { it.first == "audience" })
    }

    @Test
    fun test_activityLogAndTrendScaling() {
        val details = JsonParser.parseString("""{"folder_path":["Courts"],"to_username":"priya","username":"maya"}""").asJsonObject
        val actions =
            listOf(
                "schedule_changed" to R.string.team_activity_schedule_changed,
                "schedule_removed" to R.string.team_activity_schedule_removed,
                "rotation_turned" to R.string.team_activity_rotation_turned,
                "time_off_started" to R.string.team_activity_time_off_started,
                "time_off_ended" to R.string.team_activity_time_off_ended,
                "folder_unread_alerted" to R.string.team_activity_folder_unread_alerted,
            )
        for ((action, expectedRes) in actions) {
            val entry = TeamActivityEntry(id = 1L, action = action, actor = "devon", details = details)
            val sentence = TeamActivityText.sentence(entry, emptyList(), TeamDialogRules.ROLE_MANAGER)
            assertEquals("action=$action", expectedRes, sentence.text)
        }

        assertEquals("<1 min", TeamScheduleRules.formatDuration(30.0))
        assertEquals("14 min", TeamScheduleRules.formatDuration(840.0))
        assertEquals("1h 20m", TeamScheduleRules.formatDuration(4800.0))
        assertEquals("2d 4h", TeamScheduleRules.formatDuration(187200.0))

        val bars =
            TeamScheduleRules.trendBars(
                listOf(
                    TeamTrendWeek(start = "2026-10-05", medianSeconds = 600.0),
                    TeamTrendWeek(start = "2026-10-12", medianSeconds = 1200.0),
                    TeamTrendWeek(start = "2026-10-19", medianSeconds = null),
                ),
            )
        assertEquals(3, bars.size)
        assertEquals(0.5, bars[0].heightRatio, 0.001)
        assertEquals(1.0, bars[1].heightRatio, 0.001)
        assertEquals(0.0, bars[2].heightRatio, 0.001)
        assertEquals("—", bars[2].label)
    }

    @Test
    fun test_scheduleRequestsMatchServerEndpointsAndParams() {
        val turn = TeamScheduleRequests.turnRotation(1L, 10L, 42L)
        assertEquals("/team/schedules/turn", turn.path)
        assertTrue(("to_user_id" to "42") in turn.params)

        val endOff = TeamScheduleRequests.deleteTimeOff(1L, 77L)
        assertEquals("/team/time_off/end", endOff.path)
        assertTrue(("time_off_id" to "77") in endOff.params)

        val addHandoff = TeamScheduleRequests.saveHandoff(1L, 10L, "Watch city council")
        assertEquals("/team/handoffs/add", addHandoff.path)
        assertTrue(("text" to "Watch city council") in addHandoff.params)

        val delHandoff = TeamScheduleRequests.deleteHandoff(1L, 88L)
        assertEquals("/team/handoffs/delete", delHandoff.path)
        assertTrue(("note_id" to "88") in delHandoff.params)

        val report = TeamScheduleRequests.coverageReport(1L, true)
        assertEquals("/team/coverage/report", report.path)
        assertTrue(("on" to "1") in report.params)

        // Test_TeamSchedule.kt: editing an existing Time off sends time_off_id; creating a new one omits it.
        val createOff = TeamScheduleRequests.saveTimeOff(1L, 5L, "2026-12-20", "2026-12-24", mapOf(10L to 6L))
        assertEquals("/team/time_off/save", createOff.path)
        assertFalse(createOff.params.any { it.first == "time_off_id" })

        val editOff = TeamScheduleRequests.saveTimeOff(1L, 5L, "2026-12-20", "2026-12-26", mapOf(10L to 6L), timeOffId = 77L)
        assertEquals("/team/time_off/save", editOff.path)
        assertTrue(("time_off_id" to "77") in editOff.params)
    }

    @Test
    fun test_editingRotationTurnTimeSurvivesChipTapsReorderAndSave() {
        val folderId = 10L
        val renderedDraft =
            TeamSchedule(
                folderId = folderId,
                kind = "rotation",
                timezone = "UTC",
                turnDays = 7,
                turnMinute = 540,
                turnOrder = listOf(1L, 2L, 3L),
                perTurn = 1,
            )
        val draftStore = TeamScheduleDraftStore()

        // User types a new turn time (14:30 = 870) without re-rendering.
        assertNotNull(draftStore.updateTurnTime(folderId, renderedDraft, "14:30"))

        // Subsequent cadence chip tap starts from latest draft (not captured renderedDraft) and keeps 870.
        draftStore.update(folderId, renderedDraft) { it.copy(turnDays = 14) }
        // Per-turn chip tap also keeps 870 and 14.
        draftStore.update(folderId, renderedDraft) { it.copy(perTurn = 2) }
        // Reorder swaps index 0 and 1 while preserving 870.
        draftStore.update(folderId, renderedDraft) { base ->
            val copy = base.turnOrder.toMutableList()
            val tmp = copy[0]
            copy[0] = copy[1]
            copy[1] = tmp
            base.copy(turnOrder = copy)
        }

        // Tapping Save reads draftStore.current(folderId, renderedDraft), sending updated turn_minute.
        val req = TeamScheduleRequests.saveSchedule(1L, folderId, draftStore.current(folderId, renderedDraft))
        assertEquals("/team/schedules/save", req.path)
        assertTrue(("turn_minute" to "870") in req.params)
        assertTrue(("turn_days" to "14") in req.params)
        assertTrue(("per_turn" to "2") in req.params)
        assertTrue(("turn_order" to "[2,1,3]") in req.params)
    }

    @Test
    fun test_localizedShortDayNamesAndDurationUnits() {
        // Day names localize via DateFormatSymbols for the given locale while bit/index stay stable.
        val mon = TeamScheduleRules.DAYS_OF_WEEK[0]
        assertEquals("Mon", TeamScheduleRules.shortDayName(mon, Locale.US))
        val frMon = TeamScheduleRules.shortDayName(mon, Locale.FRANCE)
        assertFalse("French Monday should not remain English 'Mon'", frMon == "Mon")

        val xmlStrings =
            object : TeamStoryStrings {
                override fun string(
                    id: Int,
                    vararg args: Any,
                ): String = TeamStringsXml.string(id, *args)

                override fun plural(
                    id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String = TeamStringsXml.plural(id, quantity, *args)
            }
        assertEquals("<1 min", TeamScheduleRules.formatDuration(30.0, xmlStrings))
        assertEquals("14 min", TeamScheduleRules.formatDuration(840.0, xmlStrings))
        assertEquals("2h", TeamScheduleRules.formatDuration(7200.0, xmlStrings))
        assertEquals("1h 20m", TeamScheduleRules.formatDuration(4800.0, xmlStrings))
        assertEquals("2d", TeamScheduleRules.formatDuration(172800.0, xmlStrings))
        assertEquals("2d 4h", TeamScheduleRules.formatDuration(187200.0, xmlStrings))
        assertEquals("12h", TeamScheduleRules.formatGapHours(12.0, xmlStrings, Locale.US))
        assertEquals("12.5h", TeamScheduleRules.formatGapHours(12.5, xmlStrings, Locale.US))

        // Verify custom non-English string lookup overrides duration units.
        val customStrings =
            object : TeamStoryStrings {
                override fun string(
                    id: Int,
                    vararg args: Any,
                ): String =
                    when (id) {
                        R.string.team_duration_less_than_minute -> "<1 Min."
                        R.string.team_duration_hours_minutes -> "%1\$d Std. %2\$d Min.".format(args[0], args[1])
                        else -> xmlStrings.string(id, *args)
                    }

                override fun plural(
                    id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String =
                    when (id) {
                        R.plurals.team_duration_minutes -> "%1\$d Min.".format(args[0])
                        else -> xmlStrings.plural(id, quantity, *args)
                    }
            }
        assertEquals("<1 Min.", TeamScheduleRules.formatDuration(20.0, customStrings))
        assertEquals("14 Min.", TeamScheduleRules.formatDuration(840.0, customStrings))
        assertEquals("1 Std. 20 Min.", TeamScheduleRules.formatDuration(4800.0, customStrings))
    }
}
