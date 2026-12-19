package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.annotations.SerializedName
import com.newsblur.team.TeamRequests.Request

/**
 * TeamNotifyModels.kt: the team's notification rules, limits, checkup and test notifications as the server answers
 * them for the team dialog's Notifications tab (apps/team/views.py notifications, notification_limits,
 * notification_checkup and notification_test: GET /team/notifications, POST /team/notifications/limits, GET
 * /team/notifications/checkup, POST and GET /team/notifications/test). Every field may be missing from an older or
 * newer server, and every word the server names (a state, a reason, a cell, an outcome, a platform) stays a string, so
 * one the app doesn't know is read by TeamNotifyRules.kt as not working rather than failing to load.
 */
data class NotifyPerson(
    @SerializedName("user_id") val userId: Long = 0,
    // TeamNotifyModels.kt: null for an account deleted since.
    @SerializedName("username") val username: String? = null,
)

/** A rule's place: a team folder by its titles below the top level folder, or a team site with the folders holding it. */
data class NotifyPlace(
    @SerializedName("kind") val kind: String? = null,
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_path") val folderPath: List<String>? = null,
    @SerializedName("feed_id") val feedId: Long? = null,
    @SerializedName("feed_title") val feedTitle: String? = null,
    @SerializedName("folder_ids") val folderIds: List<Long>? = null,
) {
    val isSite: Boolean get() = kind == "site"
}

data class NotifyRule(
    @SerializedName("rule_id") val ruleId: Long = 0,
    @SerializedName("place") val place: NotifyPlace? = null,
    // TeamNotifyModels.kt: "off", "every" or "focus".
    @SerializedName("trigger") val trigger: String? = null,
    // TeamNotifyModels.kt: "everyone", "assigned" or "chosen".
    @SerializedName("audience") val audience: String? = null,
    @SerializedName("user_ids") val userIds: List<Long>? = null,
    @SerializedName("phone") val phone: Boolean = false,
    @SerializedName("browser") val browser: Boolean = false,
    @SerializedName("email") val email: Boolean = false,
    @SerializedName("frequency") val frequency: String? = null,
    @SerializedName("required") val required: Boolean = false,
    @SerializedName("required_by") val requiredBy: NotifyPerson? = null,
    @SerializedName("required_date") val requiredDate: String? = null,
    @SerializedName("set_by") val setBy: NotifyPerson? = null,
    @SerializedName("set_date") val setDate: String? = null,
    @SerializedName("changed_by") val changedBy: NotifyPerson? = null,
    @SerializedName("changed_date") val changedDate: String? = null,
    // TeamNotifyModels.kt: the asker's own choice on the rule, null when nothing is off (the listing only).
    @SerializedName("choice") val choice: NotifyChoice? = null,
    // TeamNotifyModels.kt: the team channels the rule also posts to (contract section 8, C4), in the order of GET
    // /team/channels, and the same channels by name, kind and status; null from a server older than team channels.
    @SerializedName("channel_ids") val channelIds: List<Long>? = null,
    @SerializedName("channels") val channels: List<NotifyRuleChannel>? = null,
    // Step 18: minutes to wait before escalating an unread immediate story (5/15/30/60, or null when off).
    @SerializedName("escalate_minutes") val escalateMinutes: Int? = null,
    // Step 19: optional rule active-hours schedule (days bitmask Mon=1..Sun=64, start/end minute, timezone).
    @SerializedName("active_schedule") val activeSchedule: TeamActiveSchedule? = null,
) {
    /** Whether the asker turned the rule or one of its channels off for themselves. */
    val hasOwnChoice: Boolean get() = choice?.let { it.off || it.phoneOff || it.browserOff || it.emailOff } == true

    /** Whether the rule sends to teammates at all: on a phone, a browser or by email. */
    val sendsToTeammates: Boolean get() = phone || browser || email

    /** The rule's team channels by name, kind and status, each with an id. */
    val postsTo: List<NotifyRuleChannel> get() = channels.orEmpty().filter { it.channelId > 0 }

    /** Whether the rule sends on a channel: phone, browser or email. */
    fun sends(channel: String): Boolean =
        when (channel) {
            TeamNotifyRules.PHONE -> phone
            TeamNotifyRules.BROWSER -> browser
            TeamNotifyRules.EMAIL -> email
            else -> false
        }
}

/** A team channel as a rule of the listing names it (contract section 8): never its address. */
data class NotifyRuleChannel(
    @SerializedName("channel_id") val channelId: Long = 0,
    @SerializedName("name") val name: String? = null,
    // TeamNotifyModels.kt: "webhook" or "slack".
    @SerializedName("kind") val kind: String? = null,
    // TeamNotifyModels.kt: "active" or "paused".
    @SerializedName("status") val status: String? = null,
) {
    val paused: Boolean get() = status == "paused"
}

data class NotifyChoice(
    @SerializedName("off") val off: Boolean = false,
    @SerializedName("phone_off") val phoneOff: Boolean = false,
    @SerializedName("browser_off") val browserOff: Boolean = false,
    @SerializedName("email_off") val emailOff: Boolean = false,
)

/** One limit or "how often" that kept an estimate down: its name, and its number or frequency as the server wrote it. */
data class NotifyEstimateLimit(
    @SerializedName("limit") val limit: String? = null,
    @SerializedName("value") val value: JsonElement? = null,
) {
    val valueText: String? get() = value?.takeIf { it.isJsonPrimitive }?.asString
}

data class NotifyEstimateSite(
    @SerializedName("feed_title") val feedTitle: String? = null,
)

/** GET /team/notifications/estimate: about how many notifications a day a rule would send each teammate. */
data class NotifyEstimate(
    @SerializedName("per_day") val perDay: Double = 0.0,
    @SerializedName("days") val days: Int = 30,
    @SerializedName("approximate") val approximate: Boolean = false,
    @SerializedName("limited_by") val limitedBy: List<NotifyEstimateLimit>? = null,
    @SerializedName("site_count") val siteCount: Int = 0,
    @SerializedName("liked_sites") val likedSites: List<NotifyEstimateSite>? = null,
    @SerializedName("liked_site_count") val likedSiteCount: Int = 0,
    @SerializedName("sites") val sites: List<NotifyEstimateSite>? = null,
    // TeamNotifyModels.kt: "Only Focus stories" answers only. Up to five of the team's liked rules there, and how many
    // there are (TeamTraining.likedSentences). null from an older server and for "Every new story", which then read as before.
    @SerializedName("liked") val liked: List<TeamTraining.LikedRule>? = null,
    @SerializedName("liked_rule_count") val likedRuleCount: Int = 0,
    // Step 18: true when estimated for the "on_duty" audience.
    @SerializedName("on_duty") val onDuty: Boolean = false,
) {
    companion object {
        fun from(body: JsonObject?): NotifyEstimate? =
            body?.takeIf { it.get("per_day")?.isJsonPrimitive == true }?.let { TeamNotifyJson.read(it, NotifyEstimate::class.java) }
    }
}

/** A limit's value in force, NewsBlur's default, and the least and most it can be set to. */
data class NotifyLimit(
    @SerializedName("value") val value: Int? = null,
    @SerializedName("default") val default: Int? = null,
    @SerializedName("least") val least: Int? = null,
    @SerializedName("most") val most: Int? = null,
)

/** GET /team/notifications, and POST /team/notifications/limits, which answers with the same listing. */
data class NotifyListing(
    @SerializedName("rules") val rules: List<NotifyRule>? = null,
    @SerializedName("limits") val limits: Map<String, NotifyLimit>? = null,
    @SerializedName("limits_changed_by") val limitsChangedBy: NotifyPerson? = null,
    @SerializedName("limits_changed_date") val limitsChangedDate: String? = null,
    @SerializedName("can_set_limits") val canSetLimits: Boolean = false,
) {
    companion object {
        /** The listing in an answer, or null for a refusal or an answer without one. */
        fun from(body: JsonObject?): NotifyListing? =
            body?.takeIf { it.get("rules")?.isJsonArray == true }?.let { TeamNotifyJson.read(it, NotifyListing::class.java) }
    }
}

/** How notifications reach someone on one channel, or how one device stands (contract section 5). */
data class NotifyHealth(
    @SerializedName("state") val state: String? = null,
    @SerializedName("reason") val reason: String? = null,
    @SerializedName("as_of") val asOf: String? = null,
)

/** One teammate's cell for one rule. state, channels and dropped come only with a reached cell. */
data class NotifyCell(
    @SerializedName("cell") val cell: String? = null,
    @SerializedName("state") val state: String? = null,
    @SerializedName("channels") val channels: Map<String, NotifyHealth>? = null,
    @SerializedName("dropped") val dropped: List<String>? = null,
    // Step 18: ISO date when a teammate's Time off ends, if set.
    @SerializedName("until") val until: String? = null,
)

/** A device the checkup shows the owner and managers, and each person for their own row. */
data class NotifyDevice(
    @SerializedName("platform") val platform: String? = null,
    @SerializedName("name") val name: String? = null,
    @SerializedName("state") val state: String? = null,
    @SerializedName("reason") val reason: String? = null,
    @SerializedName("reported_date") val reportedDate: String? = null,
    @SerializedName("reached_date") val reachedDate: String? = null,
)

data class NotifyCheckupPerson(
    @SerializedName("user_id") val userId: Long = 0,
    @SerializedName("username") val username: String? = null,
    @SerializedName("role") val role: String? = null,
    @SerializedName("channels") val channels: Map<String, NotifyHealth>? = null,
    @SerializedName("cells") val cells: Map<String, NotifyCell>? = null,
    // TeamNotifyModels.kt: null when the row has no devices key, which is what the server does for a teammate's row
    // read by a member; an empty list is a row whose person has reported no device.
    @SerializedName("devices") val devices: List<NotifyDevice>? = null,
)

/** GET /team/notifications/checkup: the rules as columns and everyone holding a seat as rows. */
data class NotifyCheckup(
    @SerializedName("rules") val rules: List<NotifyRule>? = null,
    @SerializedName("people") val people: List<NotifyCheckupPerson>? = null,
) {
    companion object {
        fun from(body: JsonObject?): NotifyCheckup? =
            body?.takeIf { it.get("people")?.isJsonArray == true }?.let { TeamNotifyJson.read(it, NotifyCheckup::class.java) }
    }
}

/** Someone a test skipped at the limit of 5 an hour, with when they can get one again and the server's sentence. */
data class NotifySkipped(
    @SerializedName("user_id") val userId: Long = 0,
    @SerializedName("username") val username: String? = null,
    @SerializedName("reason") val reason: String? = null,
    @SerializedName("retry_date") val retryDate: String? = null,
    @SerializedName("message") val message: String? = null,
)

/** POST /team/notifications/test's answer. */
data class NotifyTestSent(
    @SerializedName("test_id") val testId: Long = 0,
    @SerializedName("everyone") val everyone: Boolean = false,
    @SerializedName("sent") val sent: List<NotifyPerson>? = null,
    @SerializedName("skipped") val skipped: List<NotifySkipped>? = null,
) {
    companion object {
        fun from(body: JsonObject?): NotifyTestSent? =
            body?.takeIf { it.get("test_id")?.isJsonPrimitive == true }?.let { TeamNotifyJson.read(it, NotifyTestSent::class.java) }
    }
}

/** One line of a test's results: a channel's best delivery, or one device's (which also names its channel). */
data class NotifyDelivery(
    @SerializedName("outcome") val outcome: String? = null,
    @SerializedName("sent_date") val sentDate: String? = null,
    @SerializedName("acked_date") val ackedDate: String? = null,
    @SerializedName("shown") val shown: Boolean? = null,
    @SerializedName("channel") val channel: String? = null,
    @SerializedName("platform") val platform: String? = null,
    @SerializedName("name") val name: String? = null,
)

data class NotifyRecipient(
    @SerializedName("user_id") val userId: Long = 0,
    @SerializedName("username") val username: String? = null,
    @SerializedName("started") val started: Boolean? = null,
    @SerializedName("channels") val channels: Map<String, NotifyDelivery>? = null,
    // TeamNotifyModels.kt: only for the owner and managers; a member who sent the test gets no devices key.
    @SerializedName("devices") val devices: List<NotifyDelivery>? = null,
)

/** GET /team/notifications/test: what came of a test sent to teammates. */
data class NotifyTest(
    @SerializedName("test_id") val testId: Long = 0,
    @SerializedName("sender") val sender: NotifyPerson? = null,
    @SerializedName("everyone") val everyone: Boolean = false,
    @SerializedName("created_date") val createdDate: String? = null,
    @SerializedName("recipients") val recipients: List<NotifyRecipient>? = null,
) {
    companion object {
        fun from(body: JsonObject?): NotifyTest? =
            body?.get("test")?.takeIf { it.isJsonObject }?.let { TeamNotifyJson.read(it.asJsonObject, NotifyTest::class.java) }
    }
}

/** TeamNotifyModels.kt: an answer read into its model, or null when it can't be (TeamChannels.kt reads with it too). */
internal object TeamNotifyJson {
    fun <T> read(
        body: JsonObject,
        type: Class<T>,
    ): T? =
        try {
            Gson().fromJson(body, type)
        } catch (_: JsonParseException) {
            null
        } catch (_: IllegalStateException) {
            null
        } catch (_: NumberFormatException) {
            null
        }
}

/** TeamNotifyModels.kt: what the Notifications tab sends (apps/team/urls.py), each naming the team. */
object TeamNotifyRequests {
    private fun team(teamId: Long) = listOf("team_id" to teamId.toString())

    fun listing(teamId: Long) = Request("/team/notifications", team(teamId), post = false)

    fun checkup(teamId: Long) = Request("/team/notifications/checkup", team(teamId), post = false)

    /** One limit at a number, or back to NewsBlur's default when value is null (sent empty). */
    fun limit(
        teamId: Long,
        name: String,
        value: Int?,
    ) = Request("/team/notifications/limits", team(teamId) + (name to (value?.toString() ?: "")))

    /** Every limit drawn back to NewsBlur's default, in one request. */
    fun defaults(
        teamId: Long,
        names: List<String>,
    ) = Request("/team/notifications/limits", team(teamId) + names.map { it to "" })

    /**
     * A test to everyone holding a seat, or to the teammates named. It goes out once: sent again after a lost answer it
     * would count twice against the team's 20 a day and be refused as too soon.
     */
    fun sendTest(
        teamId: Long,
        everyone: Boolean,
        userIds: List<Long>,
    ) = Request(
        "/team/notifications/test",
        team(teamId) + if (everyone) listOf("everyone" to "1") else userIds.map { "user_ids" to it.toString() },
        retry = false,
    )

    fun testResults(
        teamId: Long,
        testId: Long,
    ) = Request("/team/notifications/test", team(teamId) + ("test_id" to testId.toString()), post = false)
}
