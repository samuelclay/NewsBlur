package com.newsblur.team

import android.content.Context
import com.google.gson.Gson
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import java.text.DateFormatSymbols
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.round

/**
 * TeamSchedule.kt: Step 18 (Coverage and schedules) models, pure rules (mirroring
 * media/js/newsblur/common/team_schedules.js and clients/ios/Classes/TeamSchedule.swift), and
 * request builders for schedules, Time off, handoff notes, escalation, 12-week first-read trends,
 * schedule notice choices, and the weekly coverage report.
 */

data class TeamShift(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("days") val days: Int = 0,
    @SerializedName("date") val date: String? = null,
    @SerializedName("start_minute") val startMinute: Int = 540,
    @SerializedName("end_minute") val endMinute: Int = 1020,
) {
    val isDateOverride: Boolean get() = !date.isNullOrBlank()

    fun toJson(): JsonObject =
        JsonObject().apply {
            addProperty("user_id", userId)
            addProperty("days", if (isDateOverride) 0 else days)
            if (isDateOverride) addProperty("date", date)
            addProperty("start_minute", startMinute)
            addProperty("end_minute", endMinute)
        }

    companion object {
        fun fromJson(obj: JsonObject?): TeamShift? {
            if (obj == null) return null
            val uid = obj.schedLong("user_id") ?: return null
            return TeamShift(
                userId = uid,
                days = obj.schedInt("days") ?: 0,
                date = obj.schedString("date"),
                startMinute = obj.schedInt("start_minute") ?: 0,
                endMinute = obj.schedInt("end_minute") ?: 0,
            )
        }
    }
}

data class TeamSchedule(
    @SerializedName("id") val id: Long? = null,
    @SerializedName("folder_id") val folderId: Long? = null,
    // "timetable" or "rotation"
    @SerializedName("kind") val kind: String = "timetable",
    @SerializedName("timezone") val timezone: String = "UTC",
    @SerializedName("shifts") val shifts: List<TeamShift> = emptyList(),
    @SerializedName("turn_days") val turnDays: Int = 7,
    @SerializedName("turn_minute") val turnMinute: Int = 540,
    @SerializedName("turn_anchor") val turnAnchor: String? = null,
    @SerializedName("turn_order") val turnOrder: List<Long> = emptyList(),
    @SerializedName("per_turn") val perTurn: Int = 1,
    @SerializedName("turn_override_user_id") val turnOverrideUserId: Long? = null,
    @SerializedName("turn_override_until") val turnOverrideUntil: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSchedule? {
            if (obj == null) return null
            val kind = obj.schedString("kind") ?: return null
            val shifts =
                (obj.get("shifts") as? JsonArray)
                    ?.mapNotNull { TeamShift.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamSchedule(
                id = obj.schedLong("id"),
                folderId = obj.schedLong("folder_id"),
                kind = kind,
                timezone = obj.schedString("timezone") ?: "UTC",
                shifts = shifts,
                turnDays = obj.schedInt("turn_days") ?: 7,
                turnMinute = obj.schedInt("turn_minute") ?: 540,
                turnAnchor = obj.schedString("turn_anchor"),
                turnOrder = obj.schedLongs("turn_order"),
                perTurn = obj.schedInt("per_turn") ?: 1,
                turnOverrideUserId = obj.schedLong("turn_override_user_id"),
                turnOverrideUntil = obj.schedLong("turn_override_until"),
            )
        }
    }
}

data class TeamTimeOff(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("starts") val starts: String = "",
    @SerializedName("ends") val ends: String? = null,
    @SerializedName("covers") val covers: Map<String, Long> = emptyMap(),
    @SerializedName("active") val active: Boolean = false,
    @SerializedName("created_by_id") val createdById: Long? = null,
) {
    fun coverFor(folderId: Long): Long? = covers[folderId.toString()]

    companion object {
        fun fromJson(obj: JsonObject?): TeamTimeOff? {
            if (obj == null) return null
            val uid = obj.schedLong("user_id") ?: return null
            val coversObj = obj.get("covers") as? JsonObject
            val coversMap = linkedMapOf<String, Long>()
            coversObj?.entrySet()?.forEach { (k, v) ->
                val cid = v.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
                if (cid != null) coversMap[k] = cid
            }
            return TeamTimeOff(
                id = obj.schedLong("id") ?: 0L,
                userId = uid,
                username = obj.schedString("username").orEmpty(),
                starts = obj.schedString("starts").orEmpty(),
                ends = obj.schedString("ends"),
                covers = coversMap,
                active = obj.schedBool("active"),
                createdById = obj.schedLong("created_by_id"),
            )
        }

        fun listFromJson(arr: JsonArray?): List<TeamTimeOff> =
            arr?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamHandoffUser(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
)

data class TeamHandoffNote(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("author_id") val authorId: Long = 0L,
    @SerializedName("author") val author: String = "",
    @SerializedName("author_photo_url") val authorPhotoUrl: String? = null,
    @SerializedName("text") val text: String = "",
    @SerializedName("for_user_ids") val forUserIds: List<Long> = emptyList(),
    @SerializedName("for_users") val forUsers: List<TeamHandoffUser> = emptyList(),
    @SerializedName("for_until") val forUntil: Long? = null,
    @SerializedName("created_at") val createdAt: Long = 0L,
    @SerializedName("can_delete") val canDelete: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamHandoffNote? {
            if (obj == null) return null
            val text = obj.schedString("text") ?: return null
            val users =
                (obj.get("for_users") as? JsonArray)
                    ?.mapNotNull { el ->
                        val item = el as? JsonObject ?: return@mapNotNull null
                        val uid = item.schedLong("user_id") ?: return@mapNotNull null
                        TeamHandoffUser(uid, item.schedString("username").orEmpty())
                    }.orEmpty()
            return TeamHandoffNote(
                id = obj.schedLong("id") ?: 0L,
                folderId = obj.schedLong("folder_id") ?: 0L,
                authorId = obj.schedLong("author_id") ?: 0L,
                author = obj.schedString("author").orEmpty(),
                authorPhotoUrl = obj.schedString("author_photo_url"),
                text = text,
                forUserIds = obj.schedLongs("for_user_ids"),
                forUsers = users,
                forUntil = obj.schedLong("for_until"),
                createdAt = obj.schedLong("created_at") ?: 0L,
                canDelete = obj.schedBool("can_delete"),
            )
        }
    }
}

data class TeamFirstReadSummary(
    @SerializedName("median_seconds") val medianSeconds: Double? = null,
    @SerializedName("mean_seconds") val meanSeconds: Double? = null,
    @SerializedName("count") val count: Int = 0,
    @SerializedName("within_hour") val withinHour: Int = 0,
    @SerializedName("days") val days: Int = 7,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamFirstReadSummary? {
            if (obj == null) return null
            return TeamFirstReadSummary(
                medianSeconds = obj.schedDouble("median_seconds"),
                meanSeconds = obj.schedDouble("mean_seconds"),
                count = obj.schedInt("count") ?: 0,
                withinHour = obj.schedInt("within_hour") ?: 0,
                days = obj.schedInt("days") ?: 7,
            )
        }
    }
}

data class TeamTrendWeek(
    @SerializedName("start") val start: String = "",
    @SerializedName("end") val end: String = "",
    @SerializedName("median_seconds") val medianSeconds: Double? = null,
    @SerializedName("mean_seconds") val meanSeconds: Double? = null,
    @SerializedName("in") val countIn: Int = 0,
    @SerializedName("read") val read: Int = 0,
    @SerializedName("within_hour") val withinHour: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTrendWeek? {
            if (obj == null) return null
            return TeamTrendWeek(
                start = obj.schedString("start").orEmpty(),
                end = obj.schedString("end").orEmpty(),
                medianSeconds = obj.schedDouble("median_seconds"),
                meanSeconds = obj.schedDouble("mean_seconds"),
                countIn = obj.schedInt("in") ?: 0,
                read = obj.schedInt("read") ?: 0,
                withinHour = obj.schedInt("within_hour") ?: 0,
            )
        }
    }
}

data class TeamCoverageTrend(
    val folderId: Long,
    val reading: Boolean,
    val whole: Boolean,
    val through: String?,
    val weeks: List<TeamTrendWeek>,
) {
    companion object {
        fun from(body: JsonObject?): TeamCoverageTrend? {
            if (body == null) return null
            val weeks =
                (body.get("weeks") as? JsonArray)
                    ?.mapNotNull { TeamTrendWeek.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamCoverageTrend(
                folderId = body.schedLong("folder_id") ?: 0L,
                reading = body.schedBool("reading"),
                whole = body.schedBool("whole"),
                through = body.schedString("through"),
                weeks = weeks,
            )
        }
    }
}

data class TeamScheduleNoticeChoices(
    val phone: Boolean = true,
    val browser: Boolean = true,
    val email: Boolean = true,
) {
    companion object {
        val DEFAULTS = TeamScheduleNoticeChoices(phone = true, browser = true, email = true)

        fun fromJson(obj: JsonObject?): TeamScheduleNoticeChoices {
            if (obj == null) return DEFAULTS
            return TeamScheduleNoticeChoices(
                phone = obj.schedBoolOrDefault("phone", true),
                browser = obj.schedBoolOrDefault("browser", true),
                email = obj.schedBoolOrDefault("email", true),
            )
        }
    }
}

object TeamScheduleRules {
    data class DaySpec(
        val bit: Int,
        val shortName: String,
        val fullName: String,
        val index: Int,
        val calendarDay: Int,
    )

    val DAYS_OF_WEEK =
        listOf(
            DaySpec(1, "Mon", "Monday", 0, Calendar.MONDAY),
            DaySpec(2, "Tue", "Tuesday", 1, Calendar.TUESDAY),
            DaySpec(4, "Wed", "Wednesday", 2, Calendar.WEDNESDAY),
            DaySpec(8, "Thu", "Thursday", 3, Calendar.THURSDAY),
            DaySpec(16, "Fri", "Friday", 4, Calendar.FRIDAY),
            DaySpec(32, "Sat", "Saturday", 5, Calendar.SATURDAY),
            DaySpec(64, "Sun", "Sunday", 6, Calendar.SUNDAY),
        )

    fun localeOf(context: Context): Locale = context.resources.configuration.locales[0] ?: Locale.getDefault()

    fun shortDayName(
        day: DaySpec,
        locale: Locale = Locale.getDefault(),
    ): String {
        val symbols = DateFormatSymbols.getInstance(locale).shortWeekdays
        return symbols.getOrNull(day.calendarDay)?.takeIf { it.isNotBlank() } ?: day.shortName
    }

    val ESCALATE_MINUTES = listOf(5, 15, 30, 60)
    const val DEFAULT_ESCALATE_MINUTES = 15
    val ROTATION_CADENCE_DAYS = listOf(1, 7, 14)
    const val SHIFT_END_PROMPT_SECONDS = 30 * 60L
    const val HANDOFF_VISIBLE_SECONDS = 24 * 60 * 60L
    const val RECENT_HANDOFF_SUPPRESS_SECONDS = 2 * 60 * 60L

    val SCHEDULE_NOTICE_KINDS =
        setOf(
            "covering",
            "rotation_turn",
            "handoff",
            "escalation",
            "unread_folder",
            "time_off",
            "keyword_alert",
            "spike_alert",
            "broken_feed",
        )

    val COMMON_TIMEZONES =
        listOf(
            "UTC",
            "America/New_York",
            "America/Chicago",
            "America/Denver",
            "America/Los_Angeles",
            "America/Toronto",
            "America/Sao_Paulo",
            "Europe/London",
            "Europe/Paris",
            "Europe/Berlin",
            "Europe/Amsterdam",
            "Europe/Stockholm",
            "Asia/Dubai",
            "Asia/Kolkata",
            "Asia/Singapore",
            "Asia/Tokyo",
            "Asia/Seoul",
            "Australia/Sydney",
            "Pacific/Auckland",
        )

    data class ConvertedClock(
        val minute: Int,
        val dayDelta: Int,
    )

    data class GridSegment(
        val shiftIndex: Int,
        val userId: Long,
        val label: String,
        val startMinute: Int,
        val endMinute: Int,
        val lane: Int,
        val contFromPrev: Boolean,
        val contToNext: Boolean,
    )

    data class GridGap(
        val startMinute: Int,
        val endMinute: Int,
    )

    data class DaysGridRow(
        val day: DaySpec,
        val segments: List<GridSegment>,
        val laneCount: Int,
        val gaps: List<GridGap>,
    )

    data class DaysGrid(
        val rows: List<DaysGridRow>,
        val overrides: List<TeamShift>,
        val gapHours: Double,
    )

    data class DutyStatus(
        val hasSchedule: Boolean,
        val onDutyIds: List<Long>,
        val onDutyNames: List<String>,
        val fallback: Boolean,
        val nextChange: Long?,
        val nextOnDutyNames: List<String>,
    )

    data class ShiftEndPrompt(
        val minutesLeft: Int,
        val nextOnDutyIds: List<Long>,
    )

    data class TrendBar(
        val week: TeamTrendWeek,
        val heightRatio: Double,
        val label: String,
    )

    fun formatMinute(minute: Int): String {
        val m = ((minute % 1440) + 1440) % 1440
        val hh = m / 60
        val mm = m % 60
        return String.format(Locale.US, "%02d:%02d", hh, mm)
    }

    fun formatMinute12(minute: Int): String {
        val m = ((minute % 1440) + 1440) % 1440
        val h24 = m / 60
        val mm = m % 60
        val suffix = if (h24 < 12) "am" else "pm"
        val h12 =
            when {
                h24 == 0 -> 12
                h24 > 12 -> h24 - 12
                else -> h24
            }
        return if (mm == 0) "$h12$suffix" else String.format(Locale.US, "%d:%02d%s", h12, mm, suffix)
    }

    fun parseClock(text: String): Int? {
        val trimmed = text.trim()
        val match = Regex("^(\\d{1,2}):(\\d{2})$").matchEntire(trimmed) ?: return null
        val hh = match.groupValues[1].toIntOrNull() ?: return null
        val mm = match.groupValues[2].toIntOrNull() ?: return null
        if (hh !in 0..24 || mm !in 0..59) return null
        if (hh == 24 && mm != 0) return null
        return hh * 60 + mm
    }

    fun formatDuration(
        seconds: Double?,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String {
        if (seconds == null || seconds.isNaN() || seconds < 0) return "—"
        val total = round(seconds).toLong()
        if (total < 60L) return strings.string(R.string.team_duration_less_than_minute)
        val mins = total / 60L
        if (mins < 60L) return strings.plural(R.plurals.team_duration_minutes, mins.toInt(), mins.toInt())
        val hours = mins / 60L
        val remMins = mins % 60L
        if (hours < 24L) {
            return if (remMins > 0) {
                strings.string(R.string.team_duration_hours_minutes, hours.toInt(), remMins.toInt())
            } else {
                strings.plural(R.plurals.team_duration_hours, hours.toInt(), hours.toInt())
            }
        }
        val days = hours / 24L
        val remHours = hours % 24L
        return if (remHours > 0) {
            strings.string(R.string.team_duration_days_hours, days.toInt(), remHours.toInt())
        } else {
            strings.plural(R.plurals.team_duration_days, days.toInt(), days.toInt())
        }
    }

    fun formatGapHours(
        hours: Double,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
        locale: Locale = Locale.US,
    ): String {
        val rounded = round(hours * 10.0) / 10.0
        return if (rounded % 1.0 == 0.0) {
            val whole = rounded.toInt()
            strings.plural(R.plurals.team_duration_hours, whole, whole)
        } else {
            val formatted =
                NumberFormat.getNumberInstance(locale).apply {
                    minimumFractionDigits = 1
                    maximumFractionDigits = 1
                    isGroupingUsed = false
                }.format(rounded)
            strings.string(R.string.team_duration_hours_decimal, formatted)
        }
    }

    fun tzOffsetMinutes(
        tzName: String,
        atEpochSeconds: Long,
    ): Int = TimeZone.getTimeZone(tzName).getOffset(atEpochSeconds * 1000L) / 60000

    fun convertMinuteBetweenZones(
        minute: Int,
        fromTz: String,
        toTz: String,
        atEpochSeconds: Long,
    ): ConvertedClock {
        val fromOff = tzOffsetMinutes(fromTz, atEpochSeconds)
        val toOff = tzOffsetMinutes(toTz, atEpochSeconds)
        val raw = minute + (toOff - fromOff)
        val dayDelta = Math.floorDiv(raw, 1440)
        val wrapped = ((raw % 1440) + 1440) % 1440
        return ConvertedClock(wrapped, dayDelta)
    }

    /** Q1: Shows viewer's local shift time beside the schedule's timezone when they differ. */
    fun dualTimeLabel(
        startMinute: Int,
        endMinute: Int,
        scheduleTz: String,
        viewerTz: String,
        atEpochSeconds: Long,
    ): String? {
        val fromOff = tzOffsetMinutes(scheduleTz, atEpochSeconds)
        val toOff = tzOffsetMinutes(viewerTz, atEpochSeconds)
        if (fromOff == toOff) return null
        val s = convertMinuteBetweenZones(startMinute, scheduleTz, viewerTz, atEpochSeconds)
        val e = convertMinuteBetweenZones(endMinute, scheduleTz, viewerTz, atEpochSeconds)
        val dayTag =
            when {
                s.dayDelta > 0 -> " (+${s.dayDelta}d)"
                s.dayDelta < 0 -> " (${s.dayDelta}d)"
                else -> ""
            }
        return "${formatMinute(s.minute)}–${formatMinute(e.minute)}$dayTag"
    }

    fun buildDaysGrid(
        shifts: List<TeamShift>,
        memberName: (Long) -> String,
    ): DaysGrid {
        val overrides =
            shifts
                .filter { it.isDateOverride }
                .sortedWith(compareBy<TeamShift> { it.date.orEmpty() }.thenBy { it.startMinute })
        val weekly = shifts.withIndex().filter { !it.value.isDateOverride }
        val rawByDay = Array(7) { mutableListOf<RawSeg>() }

        for ((idx, shift) in weekly) {
            val s = shift.startMinute.coerceIn(0, 1440)
            val e = shift.endMinute.coerceIn(0, 1440)
            if (s == e) continue
            val label = memberName(shift.userId)
            for (day in DAYS_OF_WEEK) {
                if ((shift.days and day.bit) == 0) continue
                if (e > s) {
                    rawByDay[day.index] += RawSeg(idx, shift.userId, label, s, e, contFromPrev = false, contToNext = false)
                } else {
                    rawByDay[day.index] += RawSeg(idx, shift.userId, label, s, 1440, contFromPrev = false, contToNext = true)
                    if (e > 0) {
                        val nextDay = (day.index + 1) % 7
                        rawByDay[nextDay] += RawSeg(idx, shift.userId, label, 0, e, contFromPrev = true, contToNext = false)
                    }
                }
            }
        }

        var totalGapMinutes = 0
        val rows =
            DAYS_OF_WEEK.map { day ->
                val segs = rawByDay[day.index].sortedWith(compareBy<RawSeg> { it.startMinute }.thenBy { it.endMinute })
                val laneEnds = mutableListOf<Int>()
                val placed =
                    segs.map { seg ->
                        var lane = laneEnds.indexOfFirst { it <= seg.startMinute }
                        if (lane < 0) {
                            lane = laneEnds.size
                            laneEnds += seg.endMinute
                        } else {
                            laneEnds[lane] = seg.endMinute
                        }
                        GridSegment(
                            shiftIndex = seg.shiftIndex,
                            userId = seg.userId,
                            label = seg.label,
                            startMinute = seg.startMinute,
                            endMinute = seg.endMinute,
                            lane = lane,
                            contFromPrev = seg.contFromPrev,
                            contToNext = seg.contToNext,
                        )
                    }

                // Compute merged covered intervals to find exact uncovered gaps.
                val gaps = mutableListOf<GridGap>()
                var cursor = 0
                for (seg in segs) {
                    if (seg.startMinute > cursor) {
                        gaps += GridGap(cursor, seg.startMinute)
                        totalGapMinutes += seg.startMinute - cursor
                    }
                    cursor = max(cursor, seg.endMinute)
                }
                if (cursor < 1440) {
                    gaps += GridGap(cursor, 1440)
                    totalGapMinutes += 1440 - cursor
                }

                DaysGridRow(
                    day = day,
                    segments = placed,
                    laneCount = max(1, laneEnds.size),
                    gaps = gaps,
                )
            }

        val gapHours = round((totalGapMinutes / 60.0) * 10.0) / 10.0
        return DaysGrid(rows = rows, overrides = overrides, gapHours = gapHours)
    }

    private data class RawSeg(
        val shiftIndex: Int,
        val userId: Long,
        val label: String,
        val startMinute: Int,
        val endMinute: Int,
        val contFromPrev: Boolean,
        val contToNext: Boolean,
    )

    fun dutyStatus(
        schedule: TeamSchedule?,
        onDutyIds: List<Long>,
        fallback: Boolean,
        nextChange: Long?,
        nextOnDutyIds: List<Long>,
        memberName: (Long) -> String,
    ): DutyStatus =
        DutyStatus(
            hasSchedule = schedule != null,
            onDutyIds = onDutyIds,
            onDutyNames = onDutyIds.map(memberName),
            fallback = fallback,
            nextChange = nextChange,
            nextOnDutyNames = nextOnDutyIds.map(memberName),
        )

    /** Q10: Prompt within 30 minutes of viewer's shift ending unless they already left a handoff within 2 hours. */
    fun shiftEndPrompt(
        folder: TeamFolder,
        viewerId: Long?,
        nowEpochSeconds: Long,
        latestHandoff: TeamHandoffNote?,
    ): ShiftEndPrompt? {
        if (viewerId == null || folder.schedule == null) return null
        if (viewerId !in folder.onDuty) return null
        val nextChange = folder.nextChange ?: return null
        if (viewerId in folder.nextOnDuty) return null
        val remaining = nextChange - nowEpochSeconds
        if (remaining <= 0L || remaining > SHIFT_END_PROMPT_SECONDS) return null
        if (latestHandoff != null &&
            latestHandoff.authorId == viewerId &&
            (nowEpochSeconds - latestHandoff.createdAt) < RECENT_HANDOFF_SUPPRESS_SECONDS
        ) {
            return null
        }
        val mins = max(1, ((remaining + 59L) / 60L).toInt())
        return ShiftEndPrompt(minutesLeft = mins, nextOnDutyIds = folder.nextOnDuty)
    }

    /** Q9: Anyone can manage their own Time off; anyone with can_edit_folders can manage any teammate's Time off. */
    fun canManageTimeOff(
        targetUserId: Long,
        viewerId: Long?,
        canEditFolders: Boolean,
    ): Boolean = canEditFolders || (viewerId != null && targetUserId == viewerId)

    /** Returns active Time off for userId first, otherwise the earliest upcoming one. */
    fun timeOffForUser(
        list: List<TeamTimeOff>,
        userId: Long,
    ): TeamTimeOff? {
        val mine = list.filter { it.userId == userId }
        if (mine.isEmpty()) return null
        return mine.firstOrNull { it.active } ?: mine.minByOrNull { it.starts }
    }

    /** Parses team:handoff:<folder_id>:<json|deleted> realtime messages. */
    fun parseHandoffMessage(raw: String): Pair<Long, TeamHandoffNote?>? {
        if (!raw.startsWith("team:handoff:")) return null
        val rest = raw.removePrefix("team:handoff:")
        val colon = rest.indexOf(':')
        if (colon <= 0) return null
        val folderId = rest.substring(0, colon).toLongOrNull() ?: return null
        val payload = rest.substring(colon + 1)
        if (payload == "deleted" || payload == "null" || payload.isBlank()) {
            return folderId to null
        }
        return try {
            val obj = JsonParser.parseString(payload) as? JsonObject ?: return null
            val note = TeamHandoffNote.fromJson(obj) ?: return null
            folderId to note
        } catch (_: Exception) {
            null
        }
    }

    fun isScheduleNoticeKind(kind: String?): Boolean = kind != null && kind in SCHEDULE_NOTICE_KINDS

    fun scheduleNoticeTitleRes(kind: String): Int =
        when (kind) {
            "covering" -> R.string.team_notice_schedule_covering_title
            "rotation_turn" -> R.string.team_notice_schedule_rotation_title
            "handoff" -> R.string.team_notice_schedule_handoff_title
            "escalation" -> R.string.team_notice_schedule_escalation_title
            "unread_folder" -> R.string.team_notice_schedule_unread_folder_title
            "keyword_alert" -> R.string.team_notice_keyword_alert_title
            "spike_alert" -> R.string.team_notice_spike_alert_simple
            "broken_feed" -> R.string.team_notice_broken_feed_failing
            else -> R.string.team_notice_schedule_time_off_title
        }

    fun trendBars(
        weeks: List<TeamTrendWeek>,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): List<TrendBar> {
        val maxVal = weeks.mapNotNull { it.medianSeconds }.maxOrNull()?.takeIf { it > 0.0 } ?: 1.0
        return weeks.map { w ->
            val ratio =
                if (w.medianSeconds != null && w.medianSeconds > 0.0) {
                    min(1.0, max(0.06, w.medianSeconds / maxVal))
                } else {
                    0.0
                }
            TrendBar(
                week = w,
                heightRatio = ratio,
                label = formatDuration(w.medianSeconds, strings),
            )
        }
    }

    fun todayIso(tz: TimeZone = TimeZone.getDefault()): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.US).apply { timeZone = tz }.format(Date())

    fun formatEpochTime(
        epochSeconds: Long,
        tz: TimeZone = TimeZone.getDefault(),
    ): String = SimpleDateFormat("HH:mm", Locale.US).apply { timeZone = tz }.format(Date(epochSeconds * 1000L))
}

/**
 * Holds unsaved schedule edits by folder id so in-place edits (such as typing a rotation turn time
 * without re-rendering) are preserved across subsequent chip taps, reorders, and Save.
 */
class TeamScheduleDraftStore {
    private val drafts = mutableMapOf<Long, TeamSchedule?>()

    fun get(
        folderId: Long,
        fallback: TeamSchedule?,
    ): TeamSchedule? = if (drafts.containsKey(folderId)) drafts[folderId] else fallback

    fun current(
        folderId: Long,
        fallback: TeamSchedule,
    ): TeamSchedule = drafts[folderId] ?: fallback

    fun put(
        folderId: Long,
        schedule: TeamSchedule?,
    ) {
        drafts[folderId] = schedule
    }

    fun update(
        folderId: Long,
        fallback: TeamSchedule,
        transform: (TeamSchedule) -> TeamSchedule,
    ): TeamSchedule {
        val next = transform(current(folderId, fallback))
        drafts[folderId] = next
        return next
    }

    fun updateTurnTime(
        folderId: Long,
        fallback: TeamSchedule,
        clockText: String,
    ): TeamSchedule? {
        val mins = TeamScheduleRules.parseClock(clockText) ?: return null
        return update(folderId, fallback) { it.copy(turnMinute = mins) }
    }

    fun remove(folderId: Long) {
        drafts.remove(folderId)
    }

    fun clear() {
        drafts.clear()
    }
}

object TeamScheduleRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    fun saveSchedule(
        teamId: Long,
        folderId: Long,
        schedule: TeamSchedule,
    ): TeamRequests.Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "folder_id" to folderId.toString()
        params += "kind" to schedule.kind
        params += "timezone" to schedule.timezone
        if (schedule.kind == "timetable") {
            val shiftsJson = JsonArray().apply { schedule.shifts.forEach { add(it.toJson()) } }
            params += "shifts" to Gson().toJson(shiftsJson)
        } else {
            params += "turn_days" to schedule.turnDays.toString()
            params += "turn_minute" to schedule.turnMinute.toString()
            params += "per_turn" to schedule.perTurn.toString()
            schedule.turnAnchor?.takeIf { it.isNotBlank() }?.let { params += "turn_anchor" to it }
            params += "turn_order" to Gson().toJson(schedule.turnOrder)
        }
        return TeamRequests.Request("/team/schedules/save", params, post = true)
    }

    fun deleteSchedule(
        teamId: Long,
        folderId: Long,
    ) = TeamRequests.Request("/team/schedules/delete", base(teamId) + ("folder_id" to folderId.toString()), post = true)

    fun turnRotation(
        teamId: Long,
        folderId: Long,
        toUserId: Long,
    ) = TeamRequests.Request(
        "/team/schedules/turn",
        base(teamId) + ("folder_id" to folderId.toString()) + ("to_user_id" to toUserId.toString()),
        post = true,
    )

    fun saveTimeOff(
        teamId: Long,
        userId: Long,
        starts: String,
        ends: String?,
        covers: Map<Long, Long>,
        timeOffId: Long? = null,
    ): TeamRequests.Request {
        val coversObj = JsonObject()
        covers.forEach { (folderId, coverUid) -> coversObj.addProperty(folderId.toString(), coverUid) }
        val params =
            mutableListOf(
                "team_id" to teamId.toString(),
                "user_id" to userId.toString(),
                "starts" to starts.trim(),
                "covers" to Gson().toJson(coversObj),
            )
        if (!ends.isNullOrBlank()) params += "ends" to ends.trim()
        if (timeOffId != null) params += "time_off_id" to timeOffId.toString()
        return TeamRequests.Request("/team/time_off/save", params, post = true)
    }

    fun deleteTimeOff(
        teamId: Long,
        timeOffId: Long,
    ) = TeamRequests.Request("/team/time_off/end", base(teamId) + ("time_off_id" to timeOffId.toString()), post = true)

    fun handoffs(
        teamId: Long,
        folderId: Long,
    ) = TeamRequests.Request("/team/handoffs", base(teamId) + ("folder_id" to folderId.toString()), post = false)

    fun saveHandoff(
        teamId: Long,
        folderId: Long,
        text: String,
    ) = TeamRequests.Request(
        "/team/handoffs/add",
        base(teamId) + ("folder_id" to folderId.toString()) + ("text" to text.trim()),
        post = true,
        retry = false,
    )

    fun deleteHandoff(
        teamId: Long,
        noteId: Long,
    ) = TeamRequests.Request("/team/handoffs/delete", base(teamId) + ("note_id" to noteId.toString()), post = true)

    fun coverageTrend(
        teamId: Long,
        folderId: Long,
    ) = TeamRequests.Request("/team/coverage/trend", base(teamId) + ("folder_id" to folderId.toString()), post = false)

    fun coverageReport(
        teamId: Long,
        enabled: Boolean,
    ) = TeamRequests.Request("/team/coverage/report", base(teamId) + ("on" to if (enabled) "1" else "0"), post = true)

    fun saveScheduleNoticeChoices(choices: TeamScheduleNoticeChoices) =
        TeamRequests.Request(
            "/team/notices/schedule_choices",
            listOf(
                "phone" to if (choices.phone) "1" else "0",
                "browser" to if (choices.browser) "1" else "0",
                "email" to if (choices.email) "1" else "0",
            ),
            post = true,
        )
}

internal fun JsonObject.schedString(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }?.asString?.takeIf { it.isNotEmpty() }

internal fun JsonObject.schedLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

internal fun JsonObject.schedInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

internal fun JsonObject.schedDouble(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble

internal fun JsonObject.schedBool(key: String): Boolean =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: false

internal fun JsonObject.schedBoolOrDefault(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

internal fun JsonObject.schedLongs(key: String): List<Long> =
    (get(key) as? JsonArray)?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }.orEmpty()
