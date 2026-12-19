package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Feed
import com.newsblur.push.NotificationDevice
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamNotifyRules.Tone

/**
 * TeamNotifyYours.kt: one entry of a team site's team_notifications (contract section 3): a rule reaching the person
 * there, with their choice.
 */
data class NotifyEntry(
    @SerializedName("rule_id") val ruleId: Long = 0,
    @SerializedName("place") val place: NotifyPlace? = null,
    @SerializedName("trigger") val trigger: String? = null,
    @SerializedName("frequency") val frequency: String? = null,
    // TeamNotifyYours.kt: the channels the rule names, phone, browser and email, in the server's words.
    @SerializedName("channels") val channels: List<String>? = null,
    @SerializedName("dropped") val dropped: List<String>? = null,
    @SerializedName("off") val off: Boolean = false,
    @SerializedName("required") val required: Boolean = false,
    @SerializedName("set_by") val setBy: NotifyPerson? = null,
    @SerializedName("changed_by") val changedBy: NotifyPerson? = null,
    @SerializedName("required_by") val requiredBy: NotifyPerson? = null,
    @SerializedName("on_duty") val onDuty: Boolean = false,
    @SerializedName("escalate_minutes") val escalateMinutes: Int? = null,
    @SerializedName("active_schedule") val activeSchedule: TeamActiveSchedule? = null,
)

/**
 * TeamNotifyYours.kt: what a teammate's own Notifications screen (activity/NotificationsActivity.kt,
 * TeamNotifyYoursViews.kt) shows of the team's rules, the rules of the web's common/team_notifications.js (block_view,
 * choice_change, result_sentence, rules_reaching_me) and views/team_notify_checkup_view.js, and of iOS's
 * TeamNotifyYours.swift, without the drawing. A site whose feed carries team_notifications is a team site for the
 * person: there the controls the app always showed are their own setting (notification_own), never what the rules send,
 * and the line under them reads notification_types, which is everything reaching them. Every other site, and every
 * site of an account on no team, reads as before. Every sentence is a string resource, never glued from parts.
 */
object TeamNotifyYours {
    const val CHOICE_PATH = "/team/notifications/choice"
    const val CHECKUP_PATH = "/team/notifications/checkup"
    const val OWN_PATH = "/notifications/feed/"

    // TeamNotifyYours.kt: how long "Saved" stays beside a block after its choice was taken, as iOS and the web.
    const val SAVED_MILLIS = 2000L

    private val gson = Gson()

    // ===== A site =====

    /**
     * The entries of a feed's team_notifications, or null when it carries none (a site that is no team's). One that
     * can't be read is left out.
     */
    fun entries(raw: String?): List<NotifyEntry>? {
        val list = parse(raw) as? JsonArray ?: return null
        return list.mapNotNull { element ->
            val entry =
                try {
                    (element as? JsonObject)?.let { gson.fromJson(it, NotifyEntry::class.java) }
                } catch (_: JsonParseException) {
                    null
                } catch (_: IllegalStateException) {
                    null
                } catch (_: NumberFormatException) {
                    null
                }
            entry?.takeIf { it.place != null && it.ruleId > 0 }
        }
    }

    fun isTeamSite(feed: Feed?): Boolean = feed != null && entries(feed.teamNotifications) != null

    fun entries(feed: Feed?): List<NotifyEntry> = entries(feed?.teamNotifications).orEmpty()

    private fun parse(raw: String?): JsonElement? =
        try {
            raw?.let(JsonParser::parseString)
        } catch (_: JsonParseException) {
            null
        }

    /** The person's own setting on a team site (notification_own), or null when they have none. */
    data class OwnSetting(
        val types: List<String>,
        val filter: String?,
        val frequency: String?,
    )

    fun ownSetting(raw: String?): OwnSetting? {
        val own = parse(raw) as? JsonObject ?: return null
        val types =
            (own.get("notification_types") as? JsonArray)
                ?.mapNotNull { it.takeIf { value -> value.isJsonPrimitive }?.asString }
                .orEmpty()
        if (types.isEmpty()) return null
        fun text(key: String) = own.get(key)?.takeIf { it.isJsonPrimitive }?.asString
        return OwnSetting(types, text("notification_filter"), text("notification_frequency"))
    }

    /**
     * The feed a site's own controls show and save: on a team site a copy holding the person's own setting, with no
     * channel and Unread when they have none (the web's own row), never what the rules send; elsewhere the feed itself.
     * The copy keeps team_notifications, which is how a save knows it is a team site's own setting.
     */
    fun ownFeed(feed: Feed): Feed {
        if (!isTeamSite(feed)) return feed
        val own = ownSetting(feed.notificationOwn)
        return Feed().apply {
            feedId = feed.feedId
            title = feed.title
            faviconUrl = feed.faviconUrl
            active = feed.active
            teamNotifications = feed.teamNotifications
            notificationOwn = feed.notificationOwn
            notificationTypes = own?.types.orEmpty().toMutableList()
            notificationFilter = own?.filter ?: Feed.NOTIFY_FILTER_UNREAD
            notificationFrequency = own?.frequency
        }
    }

    /**
     * Whether the site is listed among the person's own sites in the Notifications screen: a setting of its own. On a
     * team site notification_types is what reaches them from every source, so only notification_own counts there.
     */
    fun listedAmongOwn(feed: Feed): Boolean {
        if (!feed.active) return false
        if (isTeamSite(feed)) return ownSetting(feed.notificationOwn) != null
        return !feed.notificationFilter.isNullOrBlank()
    }

    // ===== Blocks and choices =====

    data class Chip(
        val channel: String,
        val on: Boolean,
        val locked: Boolean,
    )

    data class Block(
        val required: Boolean,
        val off: Boolean,
        val switchOn: Boolean,
        val chips: List<Chip>,
    )

    /** A press on a block: its switch, or one of its chips. */
    sealed interface Control {
        object Switch : Control

        data class ChipOf(
            val channel: String,
        ) : Control
    }

    /** The channels an entry names that this app knows, in the checkup's order. One it doesn't know is left out, never shown as a word. */
    fun channels(entry: NotifyEntry): List<String> = TeamNotifyRules.CHANNELS.filter { it in entry.channels.orEmpty() }

    /**
     * An entry's block: a chip for each channel the rule names and no other, and a switch for the whole rule. On a
     * required rule every chip is on and locked, whatever was chosen before it was required (choices don't count then).
     * The switch is on while the rule sends them something: not turned off, and some channel left.
     */
    fun block(entry: NotifyEntry): Block {
        val required = entry.required
        val off = !required && entry.off
        val chips = channels(entry).map { Chip(it, required || (!off && it !in entry.dropped.orEmpty()), required) }
        val sending = chips.any { it.on }
        return Block(required, off || !sending, required || sending, chips)
    }

    /**
     * What a press sends to POST /team/notifications/choice, only what changed, or null when it changes nothing: every
     * control of a required rule is locked. The last chip on turns the whole rule off instead of dropping its channel,
     * so its chips stay as they were and turning the rule on again brings them back. Turning on a rule whose every
     * channel was dropped takes them all back, so something arrives.
     */
    fun choiceChange(
        entry: NotifyEntry,
        control: Control,
    ): Map<String, Boolean>? {
        val view = block(entry)
        if (view.required) return null
        return when (control) {
            Control.Switch -> {
                if (view.switchOn) return mapOf("off" to true)
                val change = linkedMapOf("off" to false)
                if (view.chips.none { it.channel !in entry.dropped.orEmpty() }) view.chips.forEach { change["${it.channel}_off"] = false }
                change
            }
            is Control.ChipOf -> {
                val chip = view.chips.firstOrNull { it.channel == control.channel } ?: return null
                if (view.off) return null
                when {
                    !chip.on -> mapOf("${chip.channel}_off" to false)
                    view.chips.none { it.on && it.channel != chip.channel } -> mapOf("off" to true)
                    else -> mapOf("${chip.channel}_off" to true)
                }
            }
        }
    }

    /** The entry as it reads once a change is sent and before the server answers, so the control shows it at once. */
    fun choiceApplied(
        entry: NotifyEntry,
        change: Map<String, Boolean>,
    ): NotifyEntry {
        var applied = entry
        for ((key, value) in change) {
            if (key == "off") {
                applied = applied.copy(off = value)
                continue
            }
            val channel = key.removeSuffix("_off")
            val dropped = applied.dropped.orEmpty().filter { it != channel }
            applied = applied.copy(dropped = if (value) dropped + channel else dropped)
        }
        return applied
    }

    /** The choice as the server reads it: the rule, and only what changed, each "true" or "false". Sent once, as the web does. */
    fun choiceRequest(
        teamId: Long,
        ruleId: Long,
        change: Map<String, Boolean>,
    ) = TeamRequests.Request(
        CHOICE_PATH,
        listOf("team_id" to teamId.toString(), "rule_id" to ruleId.toString()) + change.map { (key, value) -> key to value.toString() },
        retry = false,
    )

    // ===== Sentences =====

    /** An entry's place in words: a site by its title in the app's feeds, or "A site"; a folder as the team dialog names it. */
    fun placeName(
        place: NotifyPlace?,
        siteTitle: (Long) -> String?,
        words: TeamNotifyRules.PlaceWords,
    ): String {
        if (place?.isSite == true) return place.feedId?.let(siteTitle)?.takeIf { it.isNotBlank() } ?: words.aSite
        return TeamNotifyRules.placeName(place, words)
    }

    /**
     * The rule in one sentence, naming its place: "Every new story in City Hall, every hour." "from" is for a site's
     * own rule and "in" for a folder's, each a whole sentence. A frequency this app doesn't know is left unsaid rather
     * than read as one it does, and a trigger it doesn't know says only where the notifications come from.
     */
    fun entrySentence(
        entry: NotifyEntry,
        place: String,
    ): Sentence {
        val site = entry.place?.isSite == true
        val text =
            when (entry.trigger) {
                "focus" ->
                    frequencyText(
                        entry.frequency,
                        if (site) SITE_FOCUS else FOLDER_FOCUS,
                    )
                "every" ->
                    frequencyText(
                        entry.frequency,
                        if (site) SITE_EVERY else FOLDER_EVERY,
                    )
                else -> if (site) R.string.team_yours_unknown_site else R.string.team_yours_unknown_folder
            }
        return Sentence(text = text, args = listOf(Arg.Text(place, bold = false)))
    }

    // TeamNotifyYours.kt: each trigger's sentences for immediately, min_15, hour_1, hour_6, hour_12 and hour_24, then the one
    // for a frequency this app doesn't know.
    private val SITE_FOCUS =
        listOf(
            R.string.team_yours_focus_site_now,
            R.string.team_yours_focus_site_min_15,
            R.string.team_yours_focus_site_hour_1,
            R.string.team_yours_focus_site_hour_6,
            R.string.team_yours_focus_site_hour_12,
            R.string.team_yours_focus_site_hour_24,
            R.string.team_yours_focus_site,
        )
    private val SITE_EVERY =
        listOf(
            R.string.team_yours_every_site_now,
            R.string.team_yours_every_site_min_15,
            R.string.team_yours_every_site_hour_1,
            R.string.team_yours_every_site_hour_6,
            R.string.team_yours_every_site_hour_12,
            R.string.team_yours_every_site_hour_24,
            R.string.team_yours_every_site,
        )
    private val FOLDER_FOCUS =
        listOf(
            R.string.team_yours_focus_folder_now,
            R.string.team_yours_focus_folder_min_15,
            R.string.team_yours_focus_folder_hour_1,
            R.string.team_yours_focus_folder_hour_6,
            R.string.team_yours_focus_folder_hour_12,
            R.string.team_yours_focus_folder_hour_24,
            R.string.team_yours_focus_folder,
        )
    private val FOLDER_EVERY =
        listOf(
            R.string.team_yours_every_folder_now,
            R.string.team_yours_every_folder_min_15,
            R.string.team_yours_every_folder_hour_1,
            R.string.team_yours_every_folder_hour_6,
            R.string.team_yours_every_folder_hour_12,
            R.string.team_yours_every_folder_hour_24,
            R.string.team_yours_every_folder,
        )
    private val FREQUENCIES = listOf("immediately", "min_15", "hour_1", "hour_6", "hour_12", "hour_24")

    private fun frequencyText(
        frequency: String?,
        texts: List<Int>,
    ): Int = FREQUENCIES.indexOf(frequency).let { index -> if (index >= 0) texts[index] else texts.last() }

    /**
     * Who set an optional rule; and on a required one, who made it required and where it can be changed (design 2,
     * 4.2). An account deleted since is never named.
     */
    fun entryBy(
        entry: NotifyEntry,
        place: String,
    ): List<Sentence> {
        val where = Arg.Text(place, bold = false)
        if (entry.required) {
            val by = entry.requiredBy?.username?.takeIf { it.isNotBlank() }
            val required =
                if (by != null) {
                    Sentence(text = R.string.team_yours_required_by, args = listOf(Arg.Text(by, bold = false), where))
                } else {
                    Sentence(text = R.string.team_yours_required_for, args = listOf(where))
                }
            return listOf(required, Sentence(text = R.string.team_yours_change_rule, args = listOf(where)))
        }
        val setBy = entry.setBy?.username?.takeIf { it.isNotBlank() } ?: return emptyList()
        return listOf(Sentence(text = R.string.team_yours_set_by, args = listOf(Arg.Text(setBy, bold = false))))
    }

    /**
     * The line under a team site's blocks and own setting: what reaches the person there from every source, as the
     * server joins them into notification_types (design 2, 1.5). A rule's phone is ios and android both, so either is
     * the phone; a type this app doesn't know is left out.
     */
    fun resultSentence(
        types: List<String>?,
        site: String,
    ): Sentence {
        val all = types.orEmpty()
        val phone = "ios" in all || "android" in all
        val browser = "web" in all
        val email = "email" in all
        val text =
            when {
                phone && browser && email -> R.string.team_yours_result_all
                phone && browser -> R.string.team_yours_result_phone_browser
                phone && email -> R.string.team_yours_result_phone_email
                browser && email -> R.string.team_yours_result_browser_email
                phone -> R.string.team_yours_result_phone
                browser -> R.string.team_yours_result_browser
                email -> R.string.team_yours_result_email
                else -> R.string.team_yours_result_none
            }
        return Sentence(text = text, args = listOf(Arg.Text(site)))
    }

    // ===== From your team =====

    data class Reaching(
        val entry: NotifyEntry,
        val feedIds: List<String>,
    )

    /**
     * Every rule reaching the person, once, from the team_notifications of every site the app has. The same rule on
     * several sites carries the same choice, so the first site's entry stands for it, with the sites it reaches them on.
     * Folders come in the team's order, as the checkup's columns, and a site's own rule after them.
     */
    fun reachingMe(feeds: Collection<Feed>): List<Reaching> {
        val byRule = linkedMapOf<Long, Pair<NotifyEntry, MutableList<String>>>()
        for (feed in feeds.sortedWith(compareBy({ it.feedId?.toLongOrNull() ?: 0L }, { it.feedId.orEmpty() }))) {
            for (entry in entries(feed)) {
                byRule.getOrPut(entry.ruleId) { entry to mutableListOf() }.second += feed.feedId.orEmpty()
            }
        }
        return byRule.values
            .map { (entry, feedIds) -> Reaching(entry, feedIds) }
            .sortedWith { a, b ->
                val aSite = a.entry.place?.isSite == true
                val bSite = b.entry.place?.isSite == true
                when {
                    aSite != bSite -> if (aSite) 1 else -1
                    aSite -> a.entry.ruleId.compareTo(b.entry.ruleId)
                    else ->
                        TeamNotifyRules
                            .comparePaths(a.entry.place?.folderPath.orEmpty(), b.entry.place?.folderPath.orEmpty())
                            .takeIf { it != 0 } ?: a.entry.ruleId.compareTo(b.entry.ruleId)
                }
            }
    }

    // ===== The person's own setting =====

    /**
     * A team site's own setting as POST /notifications/feed/ takes it, with own=1: the channels and filter as the row
     * shows them, and the frequency only when the person chose one, since a request without it keeps the stored one.
     */
    fun ownRequest(
        feedId: String,
        types: List<String>,
        filter: String?,
        chosenFrequency: String?,
    ) = TeamRequests.Request(
        OWN_PATH,
        listOf("feed_id" to feedId) +
            types.map { "notification_types" to it } +
            listOfNotNull(filter?.let { "notification_filter" to it }, chosenFrequency?.let { "notification_frequency" to it }) +
            ("own" to "1"),
    )

    /**
     * What came of an own save: the person's whole notifications_by_feed to lay, a refusal with the server's words
     * (null when it sent none), or no answer.
     */
    sealed interface OwnSaved {
        data class Laid(
            val map: JsonObject,
        ) : OwnSaved

        data class Refused(
            val message: String?,
        ) : OwnSaved

        object Failed : OwnSaved
    }

    /** The server answers a save with {"notifications_by_feed": {...}}, with no code, and refuses one with code -1. */
    fun ownSaved(answer: TeamApi.Answer): OwnSaved {
        val body = answer.body ?: return OwnSaved.Failed
        val code = answer.code
        val map = body.get("notifications_by_feed") as? JsonObject
        if ((code == null || code >= 0) && map != null) return OwnSaved.Laid(map)
        return OwnSaved.Refused(answer.message?.takeIf { it.isNotBlank() })
    }

    // ===== Laying an answer on the app's feeds =====

    /**
     * Lays an answer's notifications_by_feed (a choice's, a rule change's, an own save's) on the app's feeds: the
     * asker's whole map, so a feed it leaves out has no notifications any more, and on a team site the rules reaching
     * them and their own setting too (TeamRuleEditor.laidNotifications). Only the feeds whose fields change are written.
     * Runs on the IO dispatcher. Returns how many feeds changed.
     */
    fun layOnFeeds(
        dbHelper: BlurDatabaseHelper,
        map: JsonObject,
    ): Int {
        var changed = 0
        for (feedId in dbHelper.getAllFeeds()) {
            val feed = dbHelper.getFeed(feedId) ?: continue
            val current =
                TeamRuleEditor.FeedNotify(
                    feed.notificationTypes,
                    feed.notificationFilter,
                    feed.notificationFrequency,
                    feed.teamNotifications,
                    feed.notificationOwn,
                )
            val laid = TeamRuleEditor.laidNotifications(current, map.get(feedId)?.takeIf { it.isJsonObject }?.asJsonObject) ?: continue
            feed.notificationTypes = laid.types?.toMutableList()
            feed.notificationFilter = laid.filter
            feed.notificationFrequency = laid.frequency
            feed.teamNotifications = laid.team
            feed.notificationOwn = laid.own
            dbHelper.updateFeed(feed)
            changed++
        }
        return changed
    }

    // ===== Your checkup =====

    /** The checkup with own=1, for the person's own row alone (contract section 8). */
    fun ownCheckupRequest(teamId: Long) =
        TeamRequests.Request(CHECKUP_PATH, listOf("team_id" to teamId.toString(), "own" to "1"), post = false)

    sealed interface OwnCheckup {
        /** No section: an account on no team, an older server's 404, or not_found for someone no longer on the team. */
        object Hidden : OwnCheckup

        object Loading : OwnCheckup

        /** The server's sentence alone, or null for the connection line. */
        data class Quiet(
            val message: String?,
        ) : OwnCheckup

        data class Shown(
            val person: NotifyCheckupPerson,
            val columns: List<NotifyRule>,
        ) : OwnCheckup
    }

    /**
     * What the checkup's answer leaves "Your checkup" to show. A 404 from an older server and not_found for someone no
     * longer on the team show nothing. Any other refusal, such as notifications_paused, is the server's sentence alone,
     * and no answer is the connection line. Only the person's own row is ever drawn, whatever else the answer holds.
     */
    fun ownCheckup(
        answer: TeamApi.Answer,
        viewerId: Long?,
    ): OwnCheckup {
        if (answer.status == HTTP_NOT_FOUND || answer.reason == "not_found") return OwnCheckup.Hidden
        if (answer.body == null) return OwnCheckup.Quiet(null)
        val checkup = NotifyCheckup.from(answer.body)?.takeIf { answer.ok && answer.body.get("people") is JsonArray }
        if (checkup == null) return OwnCheckup.Quiet(answer.message?.takeIf { it.isNotBlank() })
        val row = checkup.people.orEmpty().firstOrNull { viewerId != null && it.userId == viewerId } ?: return OwnCheckup.Hidden
        return OwnCheckup.Shown(row, TeamNotifyRules.columns(checkup.rules))
    }

    data class OwnCell(
        val channel: String,
        val tone: Tone,
        val word: Int,
        // TeamNotifyYours.kt: null for a channel the person turned off wherever it is used, which is their choice.
        val reason: Sentence?,
        val droppedPlaces: List<String>,
        val used: Boolean,
    )

    /**
     * One of the person's channels as the checkup by channel has it, its reason written out, since there is no detail to
     * open here. A channel they turned off for every rule that uses it is their grey choice, never red.
     */
    fun ownCell(
        person: NotifyCheckupPerson,
        channel: String,
        columns: List<NotifyRule>,
        words: TeamNotifyRules.PlaceWords,
        fmt: TeamNotifyRules.Formats,
    ): OwnCell {
        val cell = TeamNotifyRules.channelCell(person, channel, columns)
        val turnedOff = cell.dropped.isNotEmpty() && cell.sending.isEmpty()
        return OwnCell(
            channel,
            cell.tone,
            if (turnedOff) R.string.team_yours_turned_off_by_you else cell.word,
            if (turnedOff) null else TeamNotifyRules.reasonSentence(channel, cell.health, fmt),
            cell.dropped.map { TeamNotifyRules.placeName(it.place, words) },
            cell.used,
        )
    }

    // ===== This device =====

    enum class DeviceAction { NONE, ASK, SYSTEM_SETTINGS, APP_SETTINGS }

    data class DeviceLine(
        val title: Int,
        val tone: Tone,
        val sentence: Int,
        val action: DeviceAction,
    )

    /**
     * This device's line, where the web has its browser card: "This phone" (or tablet) and what Android and the app's
     * own switch say (NotificationDevice.permissionWord, DeviceNotifications.kt). Asking is offered only while Android
     * was never asked, since once refused it may no longer show its question; refused, the way is the system's page for
     * the app; allowed with the app's own switch off, the app's settings. A word Android adds later reads as unknown,
     * with nothing to press.
     */
    fun deviceLine(
        permission: String?,
        appOn: Boolean,
        tablet: Boolean,
    ): DeviceLine {
        val title = if (tablet) R.string.team_yours_this_tablet else R.string.team_yours_this_phone
        return when (permission) {
            NotificationDevice.PERMISSION_ALLOWED ->
                if (appOn) {
                    DeviceLine(title, Tone.GOOD, R.string.team_yours_device_allowed, DeviceAction.NONE)
                } else {
                    DeviceLine(title, Tone.BAD, R.string.team_yours_device_app_off, DeviceAction.APP_SETTINGS)
                }
            NotificationDevice.PERMISSION_NOT_ASKED -> DeviceLine(title, Tone.WAIT, R.string.team_yours_device_not_asked, DeviceAction.ASK)
            NotificationDevice.PERMISSION_DENIED ->
                DeviceLine(title, Tone.BAD, R.string.team_yours_device_system_off, DeviceAction.SYSTEM_SETTINGS)
            else -> DeviceLine(title, Tone.BLANK, R.string.team_yours_device_unknown, DeviceAction.NONE)
        }
    }

    private const val HTTP_NOT_FOUND = 404
}
