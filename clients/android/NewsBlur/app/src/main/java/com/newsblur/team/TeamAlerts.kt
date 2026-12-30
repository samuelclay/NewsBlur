package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.util.Locale
import java.util.TimeZone
import java.util.regex.PatternSyntaxException

/**
 * TeamAlerts.kt: Step 19 (Alerts and delivery) models, pure logic (TeamAlertRules), and request
 * builders (TeamAlertRequests) matching apps/team/quiet_hours.py, apps/team/broken_feeds.py,
 * apps/team/keyword_alerts.py, apps/team/channel_providers.py, and apps/team/views.py.
 * Rendered by TeamAlertsViews.kt, TeamRuleEditorViews.kt, TeamChannelViews.kt,
 * TeamNotifyYoursViews.kt, and TeamPlacesActivity.kt.
 */

data class TeamQuietHoursWindow(
    @SerializedName("start_minute") val startMinute: Int = 1320,
    @SerializedName("end_minute") val endMinute: Int = 420,
    @SerializedName("timezone") val timezone: String = "UTC",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamQuietHoursWindow? {
            if (obj == null) return null
            val start = obj.alertInt("start_minute") ?: return null
            val end = obj.alertInt("end_minute") ?: return null
            return TeamQuietHoursWindow(
                startMinute = start,
                endMinute = end,
                timezone = obj.alertString("timezone") ?: "UTC",
            )
        }
    }
}

data class TeamQuietHoursPayload(
    @SerializedName("team") val team: TeamQuietHoursWindow? = null,
    @SerializedName("personal") val personal: TeamQuietHoursWindow? = null,
    @SerializedName("can_edit_team") val canEditTeam: Boolean = false,
) {
    companion object {
        fun from(body: JsonObject?): TeamQuietHoursPayload? {
            if (body == null) return null
            if (!body.has("team") && !body.has("personal") && !body.has("can_edit_team")) return null
            return TeamQuietHoursPayload(
                team = TeamQuietHoursWindow.fromJson(body.get("team") as? JsonObject),
                personal = TeamQuietHoursWindow.fromJson(body.get("personal") as? JsonObject),
                canEditTeam = body.alertBool("can_edit_team", false),
            )
        }
    }
}

data class TeamActiveSchedule(
    @SerializedName("days") val days: Int = TeamAlertRules.ALL_DAYS_MASK,
    @SerializedName("start_minute") val startMinute: Int = 540,
    @SerializedName("end_minute") val endMinute: Int = 1020,
    @SerializedName("timezone") val timezone: String = "UTC",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamActiveSchedule? {
            if (obj == null) return null
            val start = obj.alertInt("start_minute") ?: return null
            val end = obj.alertInt("end_minute") ?: return null
            return TeamActiveSchedule(
                days = obj.alertInt("days") ?: TeamAlertRules.ALL_DAYS_MASK,
                startMinute = start,
                endMinute = end,
                timezone = obj.alertString("timezone") ?: "UTC",
            )
        }
    }
}

data class TeamBrokenFeedItem(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_title") val feedTitle: String = "",
    // TeamAlerts.kt: "exception" or "silent" (apps/team/broken_feeds.py).
    @SerializedName("reason") val reason: String = "exception",
    val hoursFailing: Int? = null,
    val silentDays: Int? = null,
    val folders: List<String> = emptyList(),
    @SerializedName("alerted_at") val alertedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBrokenFeedItem? {
            if (obj == null) return null
            val feedId = obj.alertLong("feed_id") ?: return null
            val details = obj.get("details") as? JsonObject
            val title = obj.alertString("feed_title") ?: details?.alertString("feed_title") ?: "Feed #$feedId"
            return TeamBrokenFeedItem(
                id = obj.alertLong("id") ?: 0L,
                feedId = feedId,
                feedTitle = title,
                reason = obj.alertString("reason") ?: "exception",
                hoursFailing = details?.alertInt("hours_failing") ?: obj.alertInt("hours_failing"),
                silentDays = details?.alertInt("silent_days") ?: obj.alertInt("silent_days"),
                folders = details?.alertStrings("folders") ?: obj.alertStrings("folders"),
                alertedAt = obj.alertLong("alerted_at"),
            )
        }
    }
}

data class TeamAlertSettings(
    @SerializedName("dedup_alerts") val dedupAlerts: Boolean = true,
    @SerializedName("broken_feed_alerts") val brokenFeedAlerts: Boolean = true,
    @SerializedName("broken_feed_channel_ids") val brokenFeedChannelIds: List<Long> = emptyList(),
    @SerializedName("can_edit") val canEdit: Boolean = false,
    @SerializedName("broken_feeds") val brokenFeeds: List<TeamBrokenFeedItem> = emptyList(),
) {
    companion object {
        fun from(body: JsonObject?): TeamAlertSettings? {
            if (body == null) return null
            if (!body.has("dedup_alerts") && !body.has("broken_feed_alerts") && !body.has("broken_feeds")) return null
            val broken =
                (body.get("broken_feeds") as? JsonArray)
                    ?.mapNotNull { TeamBrokenFeedItem.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamAlertSettings(
                dedupAlerts = body.alertBool("dedup_alerts", true),
                brokenFeedAlerts = body.alertBool("broken_feed_alerts", true),
                brokenFeedChannelIds = body.alertLongs("broken_feed_channel_ids"),
                canEdit = body.alertBool("can_edit", false),
                brokenFeeds = broken,
            )
        }
    }
}

data class TeamKeywordAlert(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("query") val query: String = "",
    @SerializedName("is_regex") val isRegex: Boolean = false,
    @SerializedName("match_fields") val matchFields: List<String> = TeamAlertRules.DEFAULT_MATCH_FIELDS,
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("spike_count") val spikeCount: Int? = null,
    @SerializedName("spike_window_minutes") val spikeWindowMinutes: Int? = null,
    @SerializedName("spike_cooldown_minutes") val spikeCooldownMinutes: Int = 60,
    @SerializedName("audience") val audience: String = "everyone",
    @SerializedName("user_ids") val userIds: List<Long> = emptyList(),
    @SerializedName("phone") val phone: Boolean = true,
    @SerializedName("browser") val browser: Boolean = true,
    @SerializedName("email") val email: Boolean = false,
    @SerializedName("channel_ids") val channelIds: List<Long> = emptyList(),
    @SerializedName("active_schedule") val activeSchedule: TeamActiveSchedule? = null,
    @SerializedName("last_triggered_at") val lastTriggeredAt: Long? = null,
) {
    val isSpike: Boolean get() = spikeCount != null && spikeCount >= 2

    fun toDraft(): TeamKeywordAlertDraft =
        TeamKeywordAlertDraft(
            alertId = id.takeIf { it > 0L },
            name = name,
            query = query,
            isRegex = isRegex,
            matchFields = matchFields.ifEmpty { TeamAlertRules.DEFAULT_MATCH_FIELDS },
            folderId = folderId,
            enabled = enabled,
            spikeCount = spikeCount,
            spikeWindowMinutes = spikeWindowMinutes,
            spikeCooldownMinutes = spikeCooldownMinutes,
            audience = audience,
            userIds = userIds,
            phone = phone,
            browser = browser,
            email = email,
            channelIds = channelIds,
            activeSchedule = activeSchedule,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamKeywordAlert? {
            if (obj == null) return null
            val id = obj.alertLong("id") ?: return null
            val fields = obj.alertStrings("match_fields").ifEmpty { TeamAlertRules.DEFAULT_MATCH_FIELDS }
            return TeamKeywordAlert(
                id = id,
                name = obj.alertString("name").orEmpty(),
                query = obj.alertString("query").orEmpty(),
                isRegex = obj.alertBool("is_regex", false),
                matchFields = fields,
                folderId = obj.alertLong("folder_id"),
                folderTitle = obj.alertString("folder_title"),
                enabled = obj.alertBool("enabled", true),
                spikeCount = obj.alertInt("spike_count"),
                spikeWindowMinutes = obj.alertInt("spike_window_minutes"),
                spikeCooldownMinutes = obj.alertInt("spike_cooldown_minutes") ?: 60,
                audience = obj.alertString("audience") ?: "everyone",
                userIds = obj.alertLongs("user_ids"),
                phone = obj.alertBool("phone", true),
                browser = obj.alertBool("browser", true),
                email = obj.alertBool("email", false),
                channelIds = obj.alertLongs("channel_ids"),
                activeSchedule = TeamActiveSchedule.fromJson(obj.get("active_schedule") as? JsonObject),
                lastTriggeredAt = obj.alertLong("last_triggered_at"),
            )
        }

        fun listFrom(body: JsonObject?): List<TeamKeywordAlert> =
            (body?.get("alerts") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamKeywordAlertDraft(
    val alertId: Long? = null,
    val name: String = "",
    val query: String = "",
    val isRegex: Boolean = false,
    val matchFields: List<String> = TeamAlertRules.DEFAULT_MATCH_FIELDS,
    val folderId: Long? = null,
    val enabled: Boolean = true,
    val spikeCount: Int? = null,
    val spikeWindowMinutes: Int? = null,
    val spikeCooldownMinutes: Int = 60,
    val audience: String = "everyone",
    val userIds: List<Long> = emptyList(),
    val phone: Boolean = true,
    val browser: Boolean = true,
    val email: Boolean = false,
    val channelIds: List<Long> = emptyList(),
    val activeSchedule: TeamActiveSchedule? = null,
) {
    val isSpike: Boolean get() = spikeCount != null
}

data class TeamChannelDelivery(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("delivery_id") val deliveryId: String = "",
    @SerializedName("event") val event: String = "",
    @SerializedName("outcome") val outcome: String = "",
    @SerializedName("http_status") val httpStatus: Int? = null,
    @SerializedName("attempt") val attempt: Int = 1,
    @SerializedName("duration_ms") val durationMs: Int? = null,
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("rule_id") val ruleId: Long? = null,
    @SerializedName("summary") val summary: String = "",
    @SerializedName("can_replay") val canReplay: Boolean = false,
    @SerializedName("at") val at: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamChannelDelivery? {
            if (obj == null) return null
            val id = obj.alertLong("id") ?: return null
            return TeamChannelDelivery(
                id = id,
                deliveryId = obj.alertString("delivery_id").orEmpty(),
                event = obj.alertString("event").orEmpty(),
                outcome = obj.alertString("outcome").orEmpty(),
                httpStatus = obj.alertInt("http_status"),
                attempt = obj.alertInt("attempt") ?: 1,
                durationMs = obj.alertInt("duration_ms"),
                storyHash = obj.alertString("story_hash").orEmpty(),
                ruleId = obj.alertLong("rule_id"),
                summary = obj.alertString("summary").orEmpty(),
                canReplay = obj.alertBool("can_replay", false),
                at = obj.alertLong("at"),
            )
        }

        fun listFrom(body: JsonObject?): List<TeamChannelDelivery> =
            (body?.get("deliveries") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

enum class TeamAlertProviderKind(
    val wireValue: String,
) {
    DISCORD("discord"),
    TELEGRAM("telegram"),
    GOOGLE_CHAT("google_chat"),
    PAGERDUTY("pagerduty"),
    OPSGENIE("opsgenie"),
    EMAIL_LIST("email_list"),
    ;

    companion object {
        fun fromWire(value: String?): TeamAlertProviderKind? =
            entries.firstOrNull { it.wireValue == value?.trim()?.lowercase(Locale.US) }
    }
}

data class TeamAlertProviderMetadata(
    val kind: TeamAlertProviderKind,
    val label: String,
    @param:StringRes val labelRes: Int,
    val description: String,
    @param:StringRes val descriptionRes: Int,
    val isCritical: Boolean,
    val bypassesQuietHours: Boolean,
    val requiresVerification: Boolean,
    val verificationNote: String? = null,
    @param:StringRes val verificationNoteRes: Int? = null,
)

sealed interface TeamProviderCredentials {
    val kind: TeamAlertProviderKind

    fun params(): List<Pair<String, String>>

    data class Discord(
        val address: String,
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.DISCORD

        override fun params(): List<Pair<String, String>> = listOf("address" to address.trim())
    }

    data class GoogleChat(
        val address: String,
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.GOOGLE_CHAT

        override fun params(): List<Pair<String, String>> = listOf("address" to address.trim())
    }

    data class Telegram(
        val botToken: String,
        val chatId: String,
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.TELEGRAM

        override fun params(): List<Pair<String, String>> =
            listOf(
                "bot_token" to botToken.trim(),
                "chat_id" to chatId.trim(),
            )
    }

    data class PagerDuty(
        val routingKey: String,
        val severity: String = "error",
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.PAGERDUTY

        override fun params(): List<Pair<String, String>> =
            listOf(
                "routing_key" to routingKey.trim(),
                "severity" to severity.trim().lowercase(Locale.US),
            )
    }

    data class Opsgenie(
        val apiKey: String,
        val region: String = "us",
        val priority: String = "P2",
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.OPSGENIE

        override fun params(): List<Pair<String, String>> =
            listOf(
                "api_key" to apiKey.trim(),
                "region" to region.trim().lowercase(Locale.US),
                "priority" to priority.trim().uppercase(Locale.US),
            )
    }

    data class EmailList(
        val email: String,
    ) : TeamProviderCredentials {
        override val kind: TeamAlertProviderKind get() = TeamAlertProviderKind.EMAIL_LIST

        override fun params(): List<Pair<String, String>> = listOf("email" to email.trim().lowercase(Locale.US))
    }
}

object TeamAlertRules {
    const val ALL_DAYS_MASK = 127
    const val WEEKDAYS_MASK = 31
    const val WEEKENDS_MASK = 96
    const val MAX_NAME_LENGTH = 120
    const val MAX_QUERY_LENGTH = 300
    const val MIN_SPIKE_COUNT = 2
    const val MAX_SPIKE_COUNT = 500
    const val MIN_SPIKE_MINUTES = 5
    const val MAX_SPIKE_MINUTES = 1440

    val MATCH_FIELDS = listOf("title", "text", "tags", "author")
    val DEFAULT_MATCH_FIELDS = listOf("title", "text")
    val AUDIENCES = listOf("everyone", "assigned", "on_duty", "chosen", "none")
    val PAGERDUTY_SEVERITIES = listOf("critical", "error", "warning", "info")
    val OPSGENIE_REGIONS = listOf("us", "eu")
    val OPSGENIE_PRIORITIES = listOf("P1", "P2", "P3", "P4", "P5")
    val CRITICAL_CHANNEL_KINDS = setOf("pagerduty", "opsgenie")
    val ALERT_NOTICE_KINDS = setOf("keyword_alert", "spike_alert", "broken_feed")

    private val DISCORD_HOSTS = setOf("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com")
    private val GOOGLE_CHAT_HOSTS = setOf("chat.googleapis.com")
    private val TELEGRAM_CHAT_ID_PATTERN = Regex("^-?\\d+$|^@[A-Za-z0-9_]{3,64}$")
    private val SIMPLE_EMAIL_PATTERN = Regex("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$")
    private val KNOWN_TIMEZONES: Set<String> by lazy { TimeZone.getAvailableIDs().toSet() }

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        INVALID_TIME(R.string.team_alerts_error_invalid_time),
        INVALID_TIMEZONE(R.string.team_alerts_error_invalid_timezone),
        INVALID_DAYS(R.string.team_alerts_error_invalid_days),
        NAME_REQUIRED(R.string.team_alerts_error_name_required),
        NAME_TOO_LONG(R.string.team_alerts_error_name_too_long),
        QUERY_REQUIRED(R.string.team_alerts_error_query_required),
        QUERY_TOO_LONG(R.string.team_alerts_error_query_too_long),
        INVALID_REGEX(R.string.team_alerts_error_invalid_regex),
        FIELDS_REQUIRED(R.string.team_alerts_error_fields_required),
        INVALID_SPIKE(R.string.team_alerts_error_invalid_spike),
        CHANNEL_NAME_REQUIRED(R.string.team_alerts_error_channel_name_required),
        INVALID_PROVIDER(R.string.team_alerts_error_invalid_provider),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    data class DeliveryStatusView(
        val tone: Tone,
        val label: String,
        @param:StringRes val labelRes: Int,
        val httpText: String?,
        val durationText: String?,
    )

    data class AlertNoticeCopy(
        val title: String,
        val body: String,
    )

    /** Formats minute-of-day (0..1439) as HH:MM in 24-hour clock. */
    fun formatMinute(minute: Int): String {
        val m = ((minute % 1440) + 1440) % 1440
        return String.format(Locale.US, "%02d:%02d", m / 60, m % 60)
    }

    /** Parses HH:MM (or H:MM) in 00:00..23:59 into minute-of-day 0..1439, or null when invalid. */
    fun parseTime(text: String): Int? {
        val trimmed = text.trim()
        val match = Regex("^(\\d{1,2}):(\\d{2})$").matchEntire(trimmed) ?: return null
        val hh = match.groupValues[1].toIntOrNull() ?: return null
        val mm = match.groupValues[2].toIntOrNull() ?: return null
        if (hh !in 0..23 || mm !in 0..59) return null
        return hh * 60 + mm
    }

    /** Human summary of a Mon=1..Sun=64 day bitmask (31 -> Weekdays, 127 -> Every day, 96 -> Weekends). */
    fun daysSummary(
        mask: Int,
        locale: java.util.Locale = java.util.Locale.getDefault(),
    ): String {
        val clean = mask and ALL_DAYS_MASK
        return when (clean) {
            0 -> ""
            ALL_DAYS_MASK -> "Every day"
            WEEKDAYS_MASK -> "Weekdays"
            WEEKENDS_MASK -> "Weekends"
            else ->
                TeamScheduleRules.DAYS_OF_WEEK
                    .filter { (clean and it.bit) != 0 }
                    .joinToString(", ") { TeamScheduleRules.shortDayName(it, locale) }
        }
    }

    fun quietHoursSummary(window: TeamQuietHoursWindow?): String? {
        window ?: return null
        return "${formatMinute(window.startMinute)}–${formatMinute(window.endMinute)} (${window.timezone})"
    }

    fun activeScheduleSummary(schedule: TeamActiveSchedule?): String? {
        schedule ?: return null
        val days = daysSummary(schedule.days).ifEmpty { "Every day" }
        return "$days, ${formatMinute(schedule.startMinute)}–${formatMinute(schedule.endMinute)} (${schedule.timezone})"
    }

    fun isValidTimezone(timezone: String?): Boolean {
        val clean = timezone?.trim().orEmpty()
        if (clean.isEmpty()) return false
        return clean == "UTC" || clean == "GMT" || clean in KNOWN_TIMEZONES
    }

    fun validateWindow(
        startMinute: Int?,
        endMinute: Int?,
        timezone: String?,
    ): ValidationResult {
        if (startMinute == null || endMinute == null) return ValidationResult.fail(ValidationError.INVALID_TIME)
        if (startMinute !in 0..1439 || endMinute !in 0..1439 || startMinute == endMinute) {
            return ValidationResult.fail(ValidationError.INVALID_TIME)
        }
        if (!isValidTimezone(timezone)) {
            return ValidationResult.fail(ValidationError.INVALID_TIMEZONE)
        }
        return ValidationResult.VALID
    }

    fun validateActiveSchedule(schedule: TeamActiveSchedule): ValidationResult {
        if (schedule.days !in 1..ALL_DAYS_MASK) return ValidationResult.fail(ValidationError.INVALID_DAYS)
        return validateWindow(schedule.startMinute, schedule.endMinute, schedule.timezone)
    }

    fun validateKeywordAlert(draft: TeamKeywordAlertDraft): ValidationResult {
        val name = draft.name.trim()
        if (name.isEmpty()) return ValidationResult.fail(ValidationError.NAME_REQUIRED)
        if (name.length > MAX_NAME_LENGTH) return ValidationResult.fail(ValidationError.NAME_TOO_LONG)

        val query = draft.query.trim()
        if (query.isEmpty()) return ValidationResult.fail(ValidationError.QUERY_REQUIRED)
        if (query.length > MAX_QUERY_LENGTH) return ValidationResult.fail(ValidationError.QUERY_TOO_LONG)
        if (draft.isRegex) {
            try {
                Regex(query, RegexOption.IGNORE_CASE)
            } catch (_: PatternSyntaxException) {
                return ValidationResult.fail(ValidationError.INVALID_REGEX)
            }
        }

        val validFields = draft.matchFields.filter { it in MATCH_FIELDS }
        if (validFields.isEmpty()) return ValidationResult.fail(ValidationError.FIELDS_REQUIRED)

        if (draft.spikeCount != null) {
            val window = draft.spikeWindowMinutes ?: 60
            val cooldown = draft.spikeCooldownMinutes
            if (draft.spikeCount !in MIN_SPIKE_COUNT..MAX_SPIKE_COUNT ||
                window !in MIN_SPIKE_MINUTES..MAX_SPIKE_MINUTES ||
                cooldown !in MIN_SPIKE_MINUTES..MAX_SPIKE_MINUTES
            ) {
                return ValidationResult.fail(ValidationError.INVALID_SPIKE)
            }
        }

        draft.activeSchedule?.let { sched ->
            val res = validateActiveSchedule(sched)
            if (!res.ok) return res
        }

        return ValidationResult.VALID
    }

    fun validateProviderCredentials(
        name: String,
        credentials: TeamProviderCredentials,
    ): ValidationResult {
        if (name.trim().isEmpty()) return ValidationResult.fail(ValidationError.CHANNEL_NAME_REQUIRED)
        val ok =
            when (credentials) {
                is TeamProviderCredentials.Discord -> {
                    val uri = parseHttpsUri(credentials.address)
                    val host = uri?.host?.lowercase(Locale.US)
                    val path = uri?.path.orEmpty()
                    host != null && host in DISCORD_HOSTS && path.startsWith("/api/webhooks/")
                }
                is TeamProviderCredentials.GoogleChat -> {
                    val uri = parseHttpsUri(credentials.address)
                    val host = uri?.host?.lowercase(Locale.US)
                    val path = uri?.path.orEmpty()
                    host != null && host in GOOGLE_CHAT_HOSTS && "/spaces/" in path
                }
                is TeamProviderCredentials.Telegram -> {
                    val token = credentials.botToken.trim()
                    val chat = credentials.chatId.trim()
                    token.isNotEmpty() && ":" in token && token.length <= 200 &&
                        chat.isNotEmpty() && chat.length <= 64 && TELEGRAM_CHAT_ID_PATTERN.matches(chat)
                }
                is TeamProviderCredentials.PagerDuty -> {
                    val key = credentials.routingKey.trim()
                    key.length in 16..128 && credentials.severity.trim().lowercase(Locale.US) in PAGERDUTY_SEVERITIES
                }
                is TeamProviderCredentials.Opsgenie -> {
                    val key = credentials.apiKey.trim()
                    key.length in 16..128 &&
                        credentials.region.trim().lowercase(Locale.US) in OPSGENIE_REGIONS &&
                        credentials.priority.trim().uppercase(Locale.US) in OPSGENIE_PRIORITIES
                }
                is TeamProviderCredentials.EmailList -> SIMPLE_EMAIL_PATTERN.matches(credentials.email.trim())
            }
        return if (ok) ValidationResult.VALID else ValidationResult.fail(ValidationError.INVALID_PROVIDER)
    }

    private fun parseHttpsUri(raw: String): URI? =
        try {
            val uri = URI(raw.trim())
            if (uri.scheme?.lowercase(Locale.US) == "https" && !uri.host.isNullOrBlank()) uri else null
        } catch (_: Exception) {
            null
        }

    fun keywordAlertSummary(alert: TeamKeywordAlert): String {
        val parts = mutableListOf<String>()
        val pattern = if (alert.isRegex) "/${alert.query}/" else "\"${alert.query}\""
        parts += pattern
        val fields = alert.matchFields.filter { it in MATCH_FIELDS }.ifEmpty { DEFAULT_MATCH_FIELDS }
        parts += fields.joinToString(", ")
        parts += alert.folderTitle?.takeIf { it.isNotBlank() }?.let { "in $it" } ?: "all team folders"
        if (alert.isSpike) {
            parts += "spike: ${alert.spikeCount} in ${alert.spikeWindowMinutes ?: 60}m"
        }
        activeScheduleSummary(alert.activeSchedule)?.let { parts += it }
        if (!alert.enabled) parts += "paused"
        return parts.joinToString(" · ")
    }

    fun brokenFeedSummary(item: TeamBrokenFeedItem): String {
        val main =
            if (item.reason == "silent") {
                if (item.silentDays != null) {
                    "No new stories for ${item.silentDays} days"
                } else {
                    "Has gone unusually quiet"
                }
            } else {
                if (item.hoursFailing != null) {
                    "Failing to fetch for ${item.hoursFailing}h"
                } else {
                    "Failing to fetch"
                }
            }
        return if (item.folders.isNotEmpty()) "$main · ${item.folders.joinToString(", ")}" else main
    }

    fun providerMetadata(kind: TeamAlertProviderKind): TeamAlertProviderMetadata =
        when (kind) {
            TeamAlertProviderKind.DISCORD ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "Discord",
                    labelRes = R.string.team_channels_kind_discord,
                    description = "Post alerts to a Discord channel using an incoming webhook URL.",
                    descriptionRes = R.string.team_alerts_provider_discord_desc,
                    isCritical = false,
                    bypassesQuietHours = false,
                    requiresVerification = false,
                )
            TeamAlertProviderKind.TELEGRAM ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "Telegram",
                    labelRes = R.string.team_channels_kind_telegram,
                    description = "Send alerts to a Telegram group or channel via your bot token and chat ID.",
                    descriptionRes = R.string.team_alerts_provider_telegram_desc,
                    isCritical = false,
                    bypassesQuietHours = false,
                    requiresVerification = false,
                )
            TeamAlertProviderKind.GOOGLE_CHAT ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "Google Chat",
                    labelRes = R.string.team_channels_kind_google_chat,
                    description = "Post alerts to a Google Chat space using an incoming webhook URL.",
                    descriptionRes = R.string.team_alerts_provider_google_chat_desc,
                    isCritical = false,
                    bypassesQuietHours = false,
                    requiresVerification = false,
                )
            TeamAlertProviderKind.PAGERDUTY ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "PagerDuty",
                    labelRes = R.string.team_channels_kind_pagerduty,
                    description = "Trigger PagerDuty incidents via Events API v2. Bypasses quiet hours.",
                    descriptionRes = R.string.team_alerts_provider_pagerduty_desc,
                    isCritical = true,
                    bypassesQuietHours = true,
                    requiresVerification = false,
                )
            TeamAlertProviderKind.OPSGENIE ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "Opsgenie",
                    labelRes = R.string.team_channels_kind_opsgenie,
                    description = "Create Opsgenie alerts with an API key. Bypasses quiet hours.",
                    descriptionRes = R.string.team_alerts_provider_opsgenie_desc,
                    isCritical = true,
                    bypassesQuietHours = true,
                    requiresVerification = false,
                )
            TeamAlertProviderKind.EMAIL_LIST ->
                TeamAlertProviderMetadata(
                    kind = kind,
                    label = "Email list",
                    labelRes = R.string.team_channels_kind_email_list,
                    description = "Send alerts to a shared distribution list or team alias.",
                    descriptionRes = R.string.team_alerts_provider_email_list_desc,
                    isCritical = false,
                    bypassesQuietHours = false,
                    requiresVerification = true,
                    verificationNote = "We'll send a confirmation link to this address before alerts start delivering.",
                    verificationNoteRes = R.string.team_alerts_provider_email_verify_note,
                )
        }

    @StringRes
    fun channelKindLabelRes(kind: String?): Int =
        when (kind) {
            "slack" -> R.string.team_channels_kind_slack
            "discord" -> R.string.team_channels_kind_discord
            "telegram" -> R.string.team_channels_kind_telegram
            "google_chat" -> R.string.team_channels_kind_google_chat
            "pagerduty" -> R.string.team_channels_kind_pagerduty
            "opsgenie" -> R.string.team_channels_kind_opsgenie
            "email_list" -> R.string.team_channels_kind_email_list
            else -> R.string.team_channels_kind_webhook
        }

    fun isCriticalChannelKind(kind: String?): Boolean = kind != null && kind in CRITICAL_CHANNEL_KINDS

    fun deliveryStatus(row: TeamChannelDelivery): DeliveryStatusView {
        val (tone, label, labelRes) =
            when {
                row.outcome == "accepted" -> Triple(Tone.GOOD, "Delivered", R.string.team_alerts_delivery_accepted)
                row.outcome == "unverified" -> Triple(Tone.WAIT, "Awaiting verification", R.string.team_alerts_delivery_unverified)
                row.outcome == "rate_limited" -> Triple(Tone.WAIT, "Rate limited", R.string.team_alerts_delivery_rate_limited)
                row.outcome == "unreachable" -> Triple(Tone.BAD, "Unreachable", R.string.team_alerts_delivery_unreachable)
                row.outcome == "gone" -> Triple(Tone.BAD, "Gone (410)", R.string.team_alerts_delivery_gone)
                row.outcome == "redirect" -> Triple(Tone.BAD, "Redirected", R.string.team_alerts_delivery_redirect)
                row.outcome.startsWith("http_") ->
                    Triple(Tone.BAD, "HTTP ${row.outcome.removePrefix("http_")}", R.string.team_alerts_delivery_failed)
                else -> Triple(Tone.BAD, "Failed", R.string.team_alerts_delivery_failed)
            }
        return DeliveryStatusView(
            tone = tone,
            label = label,
            labelRes = labelRes,
            httpText = row.httpStatus?.let { "HTTP $it" },
            durationText = row.durationMs?.let { "${it}ms" },
        )
    }

    fun isAlertNoticeKind(kind: String?): Boolean = kind != null && kind in ALERT_NOTICE_KINDS

    /** Builds plain notice copy matching apps/team/notices.py _schedule_notice_copy for Step 19 notices. */
    fun alertNoticeCopy(
        kind: String,
        alertName: String? = null,
        query: String? = null,
        count: Int? = null,
        windowMinutes: Int? = null,
        feedTitle: String? = null,
        reason: String? = null,
        storyTitle: String? = null,
        text: String? = null,
    ): AlertNoticeCopy =
        when (kind) {
            "keyword_alert" -> {
                val name = alertName?.takeIf { it.isNotBlank() } ?: query?.takeIf { it.isNotBlank() } ?: "Keyword alert"
                AlertNoticeCopy(
                    title = "Keyword alert: $name",
                    body = storyTitle?.takeIf { it.isNotBlank() } ?: text?.takeIf { it.isNotBlank() } ?: "A story matched your team keyword alert.",
                )
            }
            "spike_alert" -> {
                val name = alertName?.takeIf { it.isNotBlank() } ?: query?.takeIf { it.isNotBlank() } ?: "Keyword spike"
                val headline =
                    if (count != null && count > 0) {
                        "Spike on $name ($count stories in ${windowMinutes ?: 60} min)"
                    } else {
                        "Spike alert: $name"
                    }
                AlertNoticeCopy(
                    title = headline,
                    body = storyTitle?.takeIf { it.isNotBlank() } ?: text?.takeIf { it.isNotBlank() } ?: "Unusual burst of matching stories.",
                )
            }
            "broken_feed" -> {
                val feed = feedTitle?.takeIf { it.isNotBlank() } ?: "A team feed"
                val headline =
                    if (reason == "silent") {
                        "$feed has gone quiet"
                    } else {
                        "$feed is failing to fetch"
                    }
                AlertNoticeCopy(
                    title = headline,
                    body = text?.takeIf { it.isNotBlank() } ?: "Check this feed in your team folders.",
                )
            }
            else ->
                AlertNoticeCopy(
                    title = storyTitle?.takeIf { it.isNotBlank() } ?: "Team alert",
                    body = text.orEmpty(),
                )
        }
}

object TeamAlertRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    fun getAlertSettings(teamId: Long) = Request("/team/alerts/settings", base(teamId), post = false)

    fun saveAlertSettings(
        teamId: Long,
        dedupAlerts: Boolean? = null,
        brokenFeedAlerts: Boolean? = null,
        brokenFeedChannelIds: List<Long>? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        dedupAlerts?.let { params += "dedup_alerts" to if (it) "1" else "0" }
        brokenFeedAlerts?.let { params += "broken_feed_alerts" to if (it) "1" else "0" }
        brokenFeedChannelIds?.let { ids ->
            if (ids.isEmpty()) {
                params += "broken_feed_channel_ids" to ""
            } else {
                ids.forEach { params += "broken_feed_channel_ids" to it.toString() }
            }
        }
        return Request("/team/alerts/settings", params, post = true)
    }

    fun getQuietHours(teamId: Long) = Request("/team/quiet_hours", base(teamId), post = false)

    fun saveTeamQuietHours(
        teamId: Long,
        startMinute: Int?,
        endMinute: Int?,
        timezone: String? = "UTC",
    ) = Request(
        "/team/quiet_hours/team",
        base(teamId) +
            listOf(
                "start_minute" to (startMinute?.toString() ?: ""),
                "end_minute" to (endMinute?.toString() ?: ""),
                "timezone" to (timezone?.trim().takeIf { !it.isNullOrEmpty() } ?: "UTC"),
            ),
        post = true,
    )

    fun savePersonalQuietHours(
        teamId: Long,
        startMinute: Int?,
        endMinute: Int?,
        timezone: String? = "UTC",
    ) = Request(
        "/team/quiet_hours/personal",
        base(teamId) +
            listOf(
                "start_minute" to (startMinute?.toString() ?: ""),
                "end_minute" to (endMinute?.toString() ?: ""),
                "timezone" to (timezone?.trim().takeIf { !it.isNullOrEmpty() } ?: "UTC"),
            ),
        post = true,
    )

    fun listKeywordAlerts(teamId: Long) = Request("/team/keyword_alerts", base(teamId), post = false)

    fun saveKeywordAlert(
        teamId: Long,
        draft: TeamKeywordAlertDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.alertId?.let { params += "alert_id" to it.toString() }
        params += "name" to draft.name.trim()
        params += "query" to draft.query.trim()
        params += "is_regex" to if (draft.isRegex) "1" else "0"
        val fields = draft.matchFields.filter { it in TeamAlertRules.MATCH_FIELDS }.ifEmpty { TeamAlertRules.DEFAULT_MATCH_FIELDS }
        fields.forEach { params += "match_fields" to it }
        params += "folder_id" to (draft.folderId?.toString() ?: "")
        params += "enabled" to if (draft.enabled) "1" else "0"
        if (draft.spikeCount != null) {
            params += "spike_count" to draft.spikeCount.toString()
            params += "spike_window_minutes" to (draft.spikeWindowMinutes ?: 60).toString()
            params += "spike_cooldown_minutes" to draft.spikeCooldownMinutes.toString()
        } else {
            params += "spike_count" to ""
            params += "spike_window_minutes" to ""
            params += "spike_cooldown_minutes" to "60"
        }
        params += "audience" to draft.audience
        if (draft.audience == "chosen") {
            draft.userIds.forEach { params += "user_ids" to it.toString() }
        }
        params += "phone" to if (draft.phone) "1" else "0"
        params += "browser" to if (draft.browser) "1" else "0"
        params += "email" to if (draft.email) "1" else "0"
        draft.channelIds.forEach { params += "channel_ids" to it.toString() }
        val sched = draft.activeSchedule
        if (sched != null) {
            params += "active_days" to sched.days.toString()
            params += "active_start_minute" to sched.startMinute.toString()
            params += "active_end_minute" to sched.endMinute.toString()
            params += "active_timezone" to sched.timezone
        } else {
            params += "active_days" to ""
            params += "active_start_minute" to ""
            params += "active_end_minute" to ""
            params += "active_timezone" to ""
        }
        return Request("/team/keyword_alerts/save", params, post = true, retry = draft.alertId != null)
    }

    fun deleteKeywordAlert(
        teamId: Long,
        alertId: Long,
    ) = Request("/team/keyword_alerts/delete", base(teamId) + ("alert_id" to alertId.toString()), post = true)

    fun connectProvider(
        teamId: Long,
        name: String,
        credentials: TeamProviderCredentials,
    ) = Request(
        "/team/channels/provider",
        base(teamId) +
            listOf(
                "kind" to credentials.kind.wireValue,
                "name" to name.trim(),
            ) +
            credentials.params(),
        post = true,
        retry = false,
    )

    fun listDeliveries(
        teamId: Long,
        channelId: Long,
    ) = Request("/team/channels/deliveries", base(teamId) + ("channel_id" to channelId.toString()), post = false)

    fun replayDelivery(
        teamId: Long,
        channelId: Long,
        deliveryId: Long,
    ) = Request(
        "/team/channels/deliveries/replay",
        base(teamId) +
            listOf(
                "channel_id" to channelId.toString(),
                "delivery_id" to deliveryId.toString(),
            ),
        post = true,
        retry = false,
    )
}

internal fun JsonObject.alertString(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }?.asString?.takeIf { it.isNotEmpty() }

internal fun JsonObject.alertLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

internal fun JsonObject.alertInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

internal fun JsonObject.alertBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

internal fun JsonObject.alertLongs(key: String): List<Long> =
    (get(key) as? JsonArray)?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }.orEmpty()

internal fun JsonObject.alertStrings(key: String): List<String> =
    (get(key) as? JsonArray)?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString }.orEmpty()
