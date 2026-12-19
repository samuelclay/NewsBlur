package com.newsblur.team

import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamRequests.Request
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.roundToLong

/**
 * TeamRuleEditor.kt: the team's notification rule editor in a folder's settings and a site's own level
 * (TeamRuleEditorViews.kt, TeamRuleEditorSource.kt), the web's rules (media/js/newsblur/common/team_notifications.js
 * rule_for_place to banner_line, reader/reader_team.js save_place_rule) and iOS's (clients/ios/Classes/TeamRuleEditor.swift)
 * without any drawing: which rule a place has or follows, what picking a Notify card does, what a change sends (POST
 * /team/notifications/rule and /rule/delete), who a rule reaches, the estimate's sentences (GET
 * /team/notifications/estimate), what removing says, the Folders list's words, the line on a team folder's banner, and
 * how an answer's notifications_by_feed is laid on the app's feeds. Every sentence is a resource with its arguments.
 */
object TeamRuleEditor {
    const val SAME = "same"
    const val OFF = "off"
    const val EVERY = "every"
    const val FOCUS = "focus"

    /** TeamRuleEditor.kt: team rule frequencies (Step 19 adds 15-minute batching while keeping personal feeds intact). */
    data class FrequencyOption(
        val value: String,
        val label: Int,
        val note: Int?,
    )

    val FREQUENCIES: List<FrequencyOption> =
        listOf(
            FrequencyOption("immediately", R.string.notification_frequency_immediately, null),
            FrequencyOption("min_15", R.string.notification_frequency_min_15, R.string.notification_frequency_min_15_note),
            FrequencyOption("hour_1", R.string.notification_frequency_hour_1, R.string.notification_frequency_hour_1_note),
            FrequencyOption("hour_6", R.string.notification_frequency_hour_6, R.string.notification_frequency_hour_6_note),
            FrequencyOption("hour_12", R.string.notification_frequency_hour_12, R.string.notification_frequency_hour_12_note),
            FrequencyOption("hour_24", R.string.notification_frequency_hour_24, R.string.notification_frequency_hour_24_note),
        )

    // TeamRuleEditor.kt: Android's plurals take a whole number; a count with a fraction ("About 7.4 notifications")
    // reads with the plural of a number that is no one, as a fraction does in English.
    private const val FRACTION_QUANTITY = 100

    /** A place a rule is made for: a team folder, or one of its sites seen from that folder's settings. */
    data class Place(
        // TeamRuleEditor.kt: the folder whose settings are open; for a site, the folder it was opened from.
        val folderId: Long,
        val feedId: Long? = null,
        // TeamRuleEditor.kt: the folder's title, or the site's.
        val title: String,
    ) {
        val isSite: Boolean get() = feedId != null
        val key: String get() = feedId?.let { "site:$it" } ?: "folder:$folderId"
    }

    /** The fields one change sends, each null when it isn't changed. */
    data class Fields(
        val trigger: String? = null,
        val audience: String? = null,
        val userIds: List<Long>? = null,
        val phone: Boolean? = null,
        val browser: Boolean? = null,
        val email: Boolean? = null,
        val required: Boolean? = null,
        val frequency: String? = null,
        // TeamRuleEditor.kt: the rule's whole team channel list, sent only by "Also post to".
        val channelIds: List<Long>? = null,
        // Step 18: escalation timeout in minutes (5/15/30/60); clearEscalate sends empty string to turn off.
        val escalateMinutes: Int? = null,
        val clearEscalate: Boolean = false,
        // Step 19: optional rule active-hours schedule; clearActiveSchedule sends empty start/end to clear.
        val activeSchedule: TeamActiveSchedule? = null,
        val clearActiveSchedule: Boolean = false,
    )

    /** A rule as the editor shows it: the saved rule with a change that is out laid over it, or a new rule's defaults. */
    data class Shown(
        val trigger: String = OFF,
        val audience: String = "everyone",
        val userIds: List<Long> = emptyList(),
        val phone: Boolean = false,
        val browser: Boolean = false,
        val email: Boolean = false,
        val required: Boolean = false,
        val frequency: String = "immediately",
        val channelIds: List<Long> = emptyList(),
        val escalateMinutes: Int? = null,
        val activeSchedule: TeamActiveSchedule? = null,
    ) {
        val sends: Boolean get() = trigger == EVERY || trigger == FOCUS

        fun sends(channel: String): Boolean =
            when (channel) {
                TeamNotifyRules.PHONE -> phone
                TeamNotifyRules.BROWSER -> browser
                TeamNotifyRules.EMAIL -> email
                else -> false
            }

        /** What an estimate is asked for: the trigger, "how often", and audience shown. */
        val estimateKey: String get() = "$trigger:$frequency:$audience"

        fun applying(fields: Fields): Shown =
            copy(
                trigger = fields.trigger ?: trigger,
                audience = fields.audience ?: audience,
                userIds = fields.userIds ?: userIds,
                phone = fields.phone ?: phone,
                browser = fields.browser ?: browser,
                email = fields.email ?: email,
                required = fields.required ?: required,
                frequency = fields.frequency ?: frequency,
                channelIds = fields.channelIds ?: channelIds,
                escalateMinutes = if (fields.clearEscalate) null else (fields.escalateMinutes ?: escalateMinutes),
                activeSchedule = if (fields.clearActiveSchedule) null else (fields.activeSchedule ?: activeSchedule),
            )

        companion object {
            fun of(rule: NotifyRule?): Shown =
                if (rule == null) {
                    Shown()
                } else {
                    Shown(
                        rule.trigger ?: OFF,
                        rule.audience ?: "everyone",
                        rule.userIds.orEmpty(),
                        rule.phone,
                        rule.browser,
                        rule.email,
                        rule.required,
                        rule.frequency ?: "immediately",
                        rule.channelIds.orEmpty(),
                        rule.escalateMinutes,
                        rule.activeSchedule,
                    )
                }
        }
    }

    /**
     * What a dialog keeps after making a rule optional, for its provenance line: the answer to that change no longer
     * says who had made it required. changedDate is the rule's in that answer, so a later change by anyone ends it.
     */
    data class MadeOptionalNote(
        val requiredBy: NotifyPerson?,
        val requiredDate: String?,
        val changedDate: String? = null,
    )

    /** What picking a Notify card does. */
    sealed interface Pick {
        data object None : Pick

        data class Save(
            val fields: Fields,
        ) : Pick

        data object Remove : Pick

        data object Confirm : Pick
    }

    /** Who a rule sends to, from the checkup. */
    data class Reach(
        val count: Int = 0,
        val reaching: Int = 0,
        val failing: List<Missed> = emptyList(),
        val choices: List<Choice> = emptyList(),
    ) {
        data class Missed(
            val person: NotifyCheckupPerson,
            val reasons: List<Sentence>,
        )

        data class Choice(
            val person: NotifyCheckupPerson,
            val off: Boolean,
            val channels: List<String>,
        )
    }

    /** The notifications line of a team folder's banner over its stories. */
    data class BannerLine(
        // TeamRuleEditor.kt: the rule it says, null with none here or above.
        val ruleId: Long?,
        // TeamRuleEditor.kt: whether the rule sends something, which offers the checkup; otherwise "Set them up".
        val sends: Boolean,
        val sentences: List<Sentence>,
        // TeamRuleEditor.kt: "Reaching N of M teammates.", null without a checkup.
        val reach: Sentence?,
        // TeamRuleEditor.kt: whether someone the rule is for can't get it, which draws the reach as a problem.
        val failing: Boolean,
        // TeamRuleEditor.kt: compact reach counts (e.g. 2/2) for the F4 quiet status bar bell indicator.
        val reachingCount: Int? = null,
        val totalCount: Int? = null,
    ) {
        val compactReach: Pair<Int, Int>?
            get() =
                if (reachingCount != null && totalCount != null && totalCount > 0) {
                    reachingCount to totalCount
                } else {
                    null
                }
    }

    // ==============
    // = Which rule =
    // ==============

    fun ruleFor(
        rules: List<NotifyRule>?,
        folderId: Long,
    ): NotifyRule? = rules.orEmpty().firstOrNull { it.place != null && !it.place.isSite && it.place.folderId == folderId }

    fun siteRule(
        rules: List<NotifyRule>?,
        feedId: Long,
    ): NotifyRule? = rules.orEmpty().firstOrNull { it.place?.isSite == true && it.place.feedId == feedId }

    /**
     * The rule that covers a place with none of its own: the nearest folder's holding it, an Off one too, since the
     * nearest rule wins. folderIds are the folders holding it, nearest first.
     */
    fun nearestRule(
        rules: List<NotifyRule>?,
        folderIds: List<Long>,
    ): NotifyRule? = folderIds.firstNotNullOfOrNull { ruleFor(rules, it) }

    /** A folder and the folders holding it, nearest first, as the team's folders list them. */
    fun chain(
        listing: TeamFolderListing?,
        folderId: Long,
    ): List<Long> {
        val ids = mutableListOf<Long>()
        var current = listing?.folders?.firstOrNull { it.id == folderId }
        while (current != null) {
            val id = current.id ?: break
            if (id in ids) break
            ids += id
            val parentId = current.parentId
            current = if (current.root) null else listing?.folders?.firstOrNull { it.id == parentId }
        }
        return ids
    }

    /**
     * Whether any of the team's folders still holds a site. A site's own rule goes when the site leaves the last team
     * folder holding it (decision 40), so the editor shows none for a site this dialog took out of them.
     */
    fun sitePlaced(
        feedId: Long,
        listing: TeamFolderListing?,
    ): Boolean = listing?.folders.orEmpty().any { folder -> folder.sites.any { it.feedId == feedId } }

    /**
     * The Notify cards of a place: a folder nothing above covers has Off, every new story and only Focus stories. A
     * folder inside a covered one, and a site, start with "Same as", then their own Off.
     */
    fun triggerValues(
        site: Boolean,
        above: Boolean,
    ): List<String> = if (site || above) listOf(SAME, OFF, EVERY, FOCUS) else listOf(OFF, EVERY, FOCUS)

    /** The card a place shows: its own rule's, else "Same as" where it has one, else Off. */
    fun shownTrigger(
        shown: Shown?,
        site: Boolean,
        above: Boolean,
    ): String = shown?.trigger ?: if (site || above) SAME else OFF

    /**
     * Whether removing a rule loses something teammates would miss: it is required, it names chosen teammates, or
     * someone made their own choice on it (the asker's, from the listing, or a teammate's, from the checkup).
     */
    fun ruleHasChoices(
        rule: NotifyRule,
        checkup: NotifyCheckup?,
    ): Boolean {
        if (rule.required || rule.hasOwnChoice) return true
        if (rule.audience == "chosen" && rule.userIds.orEmpty().isNotEmpty()) return true
        return checkup?.people.orEmpty().any { person ->
            val cell = TeamNotifyRules.cellOf(person, rule)
            cell?.cell == "turned_off" || (cell?.cell == "reached" && cell.dropped.orEmpty().isNotEmpty())
        }
    }

    /**
     * What picking a Notify card does. "Same as", and Off where nothing above covers a folder, mean the place keeps no
     * rule of its own, so they remove the rule it has: at once, or after asking when it has something to lose. Any
     * other card saves its trigger, which makes the rule when the place has none. The card showing does nothing.
     */
    fun triggerPick(
        rule: NotifyRule?,
        value: String,
        site: Boolean,
        above: Boolean,
        checkup: NotifyCheckup?,
    ): Pick {
        val removes = value == SAME || (value == OFF && !site && !above)
        if (removes) {
            if (rule == null) return Pick.None
            return if (ruleHasChoices(rule, checkup)) Pick.Confirm else Pick.Remove
        }
        if (rule?.trigger == value) return Pick.None
        return Pick.Save(Fields(trigger = value))
    }

    // ===========================
    // = What each change sends =
    // ===========================

    private fun placeParams(
        teamId: Long,
        place: Place,
    ): List<Pair<String, String>> =
        listOf("team_id" to teamId.toString()) +
            (place.feedId?.let { "feed_id" to it.toString() } ?: ("folder_id" to place.folderId.toString()))

    /**
     * What a save sends (POST /team/notifications/rule): the place, and only the fields the person changed, so a
     * teammate's change to another field made meanwhile stays. A place with no rule yet is made, which needs its
     * trigger, so a change of anything else there sends nothing (null). Chosen teammates go only with the chosen
     * audience, and never empty, which the server refuses. The team channels go as the rule's whole list, and none as
     * one empty channel_ids, since leaving the key out keeps the rule's channels (contract section 8).
     */
    fun ruleRequest(
        teamId: Long,
        place: Place,
        rule: NotifyRule?,
        fields: Fields,
    ): Request? {
        if (rule == null && fields.trigger == null) return null
        val audience = fields.audience ?: rule?.audience ?: "everyone"
        val sent = mutableListOf<Pair<String, String>>()
        fields.trigger?.let { sent += "trigger" to it }
        fields.audience?.let { sent += "audience" to it }
        fields.phone?.let { sent += "phone" to it.toString() }
        fields.browser?.let { sent += "browser" to it.toString() }
        fields.email?.let { sent += "email" to it.toString() }
        fields.required?.let { sent += "required" to it.toString() }
        fields.frequency?.let { sent += "frequency" to it }
        val userIds = fields.userIds?.takeIf { audience == "chosen" }.orEmpty()
        userIds.forEach { sent += "user_ids" to it.toString() }
        fields.channelIds?.let { ids ->
            if (ids.isEmpty()) sent += "channel_ids" to "" else ids.forEach { sent += "channel_ids" to it.toString() }
        }
        if (fields.clearEscalate) {
            sent += "escalate_minutes" to ""
        } else {
            fields.escalateMinutes?.let { sent += "escalate_minutes" to it.toString() }
        }
        if (fields.clearActiveSchedule) {
            sent += "active_days" to ""
            sent += "active_start_minute" to ""
            sent += "active_end_minute" to ""
            sent += "active_timezone" to ""
        } else {
            fields.activeSchedule?.let { sched ->
                sent += "active_days" to sched.days.toString()
                sent += "active_start_minute" to sched.startMinute.toString()
                sent += "active_end_minute" to sched.endMinute.toString()
                sent += "active_timezone" to sched.timezone
            }
        }
        if (audience == "chosen" && (fields.audience == "chosen" || fields.userIds != null) && userIds.isEmpty()) return null
        if (sent.isEmpty()) return null
        return Request("/team/notifications/rule", placeParams(teamId, place) + sent)
    }

    fun deleteRequest(
        teamId: Long,
        ruleId: Long,
    ) = Request("/team/notifications/rule/delete", listOf("team_id" to teamId.toString(), "rule_id" to ruleId.toString()))

    /** The estimate of the trigger, "how often", and audience shown, saved or not. */
    fun estimateRequest(
        teamId: Long,
        place: Place,
        trigger: String,
        frequency: String,
        audience: String? = null,
    ): Request {
        val params = mutableListOf("trigger" to trigger, "frequency" to frequency)
        if (audience == "on_duty") params += "audience" to "on_duty"
        return Request("/team/notifications/estimate", placeParams(teamId, place) + params, post = false)
    }

    // =====================
    // = Who it reaches =
    // =====================

    /**
     * Who a rule sends to, from the checkup, as the callout judges a cell. count is the teammates it is for who have not
     * turned it off, and reaching those of them it reaches: only a reached cell whose every channel won't arrive is one
     * it fails. A teammate who turned the whole rule off is in neither number, and neither is one who dropped every
     * channel it names (the checkup gives that cell no state); one who dropped a channel counts by the channels left.
     * choices are each teammate's own choice, grey and never a problem. null while the checkup doesn't have the rule.
     */
    fun ruleReach(
        checkup: NotifyCheckup?,
        rule: NotifyRule,
        fmt: TeamNotifyRules.Formats,
    ): Reach? {
        val people = checkup?.people.orEmpty()
        if (people.none { TeamNotifyRules.cellOf(it, rule) != null }) return null
        var count = 0
        var reaching = 0
        val failing = mutableListOf<Reach.Missed>()
        val choices = mutableListOf<Reach.Choice>()
        for (person in people) {
            val cell = TeamNotifyRules.cellOf(person, rule) ?: continue
            if (cell.cell == "turned_off") {
                choices += Reach.Choice(person, off = true, channels = emptyList())
                continue
            }
            if (cell.cell != "reached") continue
            val dropped = cell.dropped.orEmpty()
            if (dropped.isNotEmpty()) choices += Reach.Choice(person, off = false, channels = dropped)
            val state = cell.state ?: continue
            count += 1
            if (state != "problem") {
                reaching += 1
                continue
            }
            val reasons = mutableListOf<Sentence>()
            for (channel in TeamNotifyRules.CHANNELS) {
                val health = cell.channels?.get(channel) ?: continue
                if (health.state != "problem") continue
                val sentence = TeamNotifyRules.reasonSentence(channel, health, fmt)
                if (sentence !in reasons) reasons += sentence
            }
            failing += Reach.Missed(person, reasons)
        }
        return Reach(count, reaching, failing, choices)
    }

    fun reachSentence(reach: Reach): Sentence =
        if (reach.count == 0) {
            Sentence(text = R.string.team_rule_reach_none)
        } else {
            Sentence(
                plural = R.plurals.team_rule_reaching,
                quantity = reach.count,
                args = listOf(Arg.Number(reach.reaching), Arg.Number(reach.count)),
            )
        }

    private fun name(username: String?): Arg =
        username?.takeIf { it.isNotBlank() }?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_notify_former_teammate)

    fun missedSentence(
        missed: Reach.Missed,
        viewerId: Long?,
    ): Sentence =
        if (missed.person.userId == viewerId) {
            Sentence(text = R.string.team_rule_missed_you)
        } else {
            Sentence(text = R.string.team_rule_missed, args = listOf(name(missed.person.username)))
        }

    /** A teammate's own choice on a rule: "noor turned it off." or "priya turned off Phone." channelWord names a channel. */
    fun choiceSentence(
        choice: Reach.Choice,
        channelWord: (String) -> String,
    ): Sentence =
        if (choice.off) {
            Sentence(text = R.string.team_rule_choice_off, args = listOf(name(choice.person.username)))
        } else {
            Sentence(
                text = R.string.team_rule_choice_channels,
                args = listOf(name(choice.person.username), Arg.Names(choice.channels.map(channelWord), bold = false)),
            )
        }

    // ================
    // = The estimate =
    // ================

    /** A count of notifications as shown: one decimal under 10, whole from 10, in the reader's own digits. */
    fun shownPerDay(
        perDay: Double,
        locale: Locale,
    ): Pair<String, Int> {
        val decimals = if (perDay < 10) 1 else 0
        val scale = if (decimals == 1) 10.0 else 1.0
        val shown = (perDay * scale).roundToLong() / scale
        val text =
            NumberFormat.getNumberInstance(locale).apply {
                maximumFractionDigits = decimals
                minimumFractionDigits = 0
            }.format(shown)
        val quantity = if (shown % 1.0 == 0.0) shown.toInt() else FRACTION_QUANTITY
        return text to quantity
    }

    /**
     * The estimate's sentences: about how many a day for each teammate, where most come from, the sites liked as a whole
     * that put every story of theirs in Focus, the team's liked rules there (TeamTraining.likedSentences), and each limit
     * or "how often" that keeps the number down, in the order they act. Past an hour limit the rest of that hour come in
     * a summary for each site, so the limit's sentence says so rather than naming a ceiling.
     */
    fun estimateSentences(
        answer: NotifyEstimate,
        trigger: String,
        locale: Locale,
    ): List<Sentence> {
        if (answer.siteCount <= 0) return listOf(Sentence(text = R.string.team_rule_estimate_no_sites))
        val days = Arg.Number(answer.days)
        val lines = mutableListOf<Sentence>()
        if (answer.perDay <= 0) {
            lines += Sentence(plural = R.plurals.team_rule_estimate_none, quantity = answer.days, args = listOf(days))
        } else {
            val (shown, quantity) = shownPerDay(answer.perDay, locale)
            lines +=
                Sentence(
                    plural = if (answer.approximate) R.plurals.team_rule_estimate_about else R.plurals.team_rule_estimate_exact,
                    quantity = quantity,
                    args = listOf(Arg.Text(shown, bold = false), days),
                )
            val sites = answer.sites.orEmpty().mapNotNull { it.feedTitle?.takeIf(String::isNotBlank) }
            if (sites.isNotEmpty()) lines += Sentence(text = R.string.team_rule_estimate_most, args = listOf(Arg.Names(sites, bold = false)))
        }
        val liked = answer.likedSites.orEmpty().mapNotNull { it.feedTitle?.takeIf(String::isNotBlank) }.take(3)
        if (trigger == FOCUS && liked.isNotEmpty()) {
            val more = maxOf(answer.likedSiteCount, liked.size) - liked.size
            lines +=
                when {
                    more > 0 ->
                        Sentence(
                            plural = R.plurals.team_rule_estimate_liked_more,
                            quantity = more,
                            args = listOf(Arg.Names(liked, bold = false), Arg.Number(more)),
                        )
                    liked.size == 1 -> Sentence(text = R.string.team_rule_estimate_liked_one, args = listOf(Arg.Text(liked[0], bold = false)))
                    else -> Sentence(text = R.string.team_rule_estimate_liked_many, args = listOf(Arg.Names(liked, bold = false)))
                }
        }
        // TeamRuleEditor.kt: what the team's training likes here (TeamTraining.kt), after the liked sites, before the limits.
        lines += TeamTraining.likedSentences(answer, trigger)
        if (answer.onDuty) lines += Sentence(text = R.string.team_rule_estimate_on_duty)
        lines += answer.limitedBy.orEmpty().mapNotNull(::limitSentence)
        return lines
    }

    fun limitSentence(limit: NotifyEstimateLimit): Sentence? {
        val number = limit.valueText?.toIntOrNull()

        fun counted(plural: Int) = number?.let { Sentence(plural = plural, quantity = it, args = listOf(Arg.Number(it))) }
        return when (limit.limit) {
            "notify_fetch_limit" -> counted(R.plurals.team_rule_limit_fetch)
            "frequency" ->
                when (limit.valueText) {
                    "min_15" -> Sentence(text = R.string.team_rule_limit_min_15)
                    "hour_1" -> Sentence(text = R.string.team_rule_limit_hour_1)
                    "hour_6" -> Sentence(text = R.string.team_rule_limit_hour_6)
                    "hour_12" -> Sentence(text = R.string.team_rule_limit_hour_12)
                    "hour_24" -> Sentence(text = R.string.team_rule_limit_hour_24)
                    else -> null
                }
            "source_hourly_limit" -> counted(R.plurals.team_rule_limit_source)
            "notify_hourly_limit" -> counted(R.plurals.team_rule_limit_hourly)
            else -> null
        }
    }

    // ============
    // = Removing =
    // ============

    /**
     * What removing a rule does, under the question: who stops getting it, or that nothing changes, and that the rule
     * above covers the place again. reach is null without a checkup; aboveName names the folder whose rule covers it.
     */
    fun removeSentences(
        rule: NotifyRule,
        reach: Reach?,
        aboveName: String?,
    ): List<Sentence> {
        val coversAgain = aboveName?.let { Sentence(text = R.string.team_rule_covers_again, args = listOf(Arg.Text(it))) }
        if (rule.trigger == OFF) return listOf(coversAgain ?: Sentence(text = R.string.team_rule_remove_off))
        val sentences = mutableListOf<Sentence>()
        when {
            reach == null -> sentences += Sentence(text = R.string.team_rule_remove_everyone)
            reach.count > 0 ->
                sentences += Sentence(plural = R.plurals.team_rule_remove_count, quantity = reach.count, args = listOf(Arg.Number(reach.count)))
            aboveName == null -> sentences += Sentence(text = R.string.team_rule_remove_nobody)
        }
        coversAgain?.let { sentences += it }
        return sentences
    }

    // ===================
    // = Words elsewhere =
    // ===================

    fun triggerWord(trigger: String?): Int =
        when (trigger) {
            EVERY -> R.string.team_rule_every
            FOCUS -> R.string.team_rule_focus
            else -> R.string.team_rule_off
        }

    /**
     * What the Folders list says of a folder's notifications: its rule's trigger, "Same as" the folder above whose rule
     * covers it, or nothing.
     */
    fun folderListLine(
        rules: List<NotifyRule>?,
        listing: TeamFolderListing,
        folder: TeamListedFolder,
        words: TeamNotifyRules.PlaceWords,
    ): Sentence? {
        val folderId = folder.id ?: return null
        ruleFor(rules, folderId)?.let { return Sentence(text = triggerWord(it.trigger)) }
        val above = nearestRule(rules, chain(listing, folderId).drop(1)) ?: return null
        return Sentence(text = R.string.team_rule_same_as, args = listOf(Arg.Text(TeamNotifyRules.placeName(above.place, words), bold = false)))
    }

    /** The few words a site row's bell carries when the site has a rule of its own. */
    fun siteMark(rule: NotifyRule?): Int? =
        when (rule?.trigger) {
            EVERY -> R.string.team_rule_mark_every
            FOCUS -> R.string.team_rule_mark_focus
            OFF -> R.string.team_rule_off
            else -> null
        }

    /** The note at a site's level when more than one team folder holds it. */
    fun siteFoldersNote(
        site: String,
        folders: List<String>,
    ): Sentence? =
        when {
            folders.size < 2 -> null
            folders.size == 2 -> Sentence(text = R.string.team_rule_site_two_folders, args = listOf(Arg.Text(site), Arg.Text(folders[0]), Arg.Text(folders[1])))
            else -> Sentence(text = R.string.team_rule_site_many_folders, args = listOf(Arg.Text(site), Arg.Names(folders)))
        }

    // ==============
    // = Provenance =
    // ==============

    /** The note a dialog keeps after making a rule optional, while it holds: until the rule is required again or changed since. */
    fun madeOptionalNote(
        rule: NotifyRule,
        note: MadeOptionalNote?,
    ): MadeOptionalNote? {
        if (note == null || rule.required) return null
        val changed = TeamNotifyRules.parseDate(rule.changedDate)
        val noted = TeamNotifyRules.parseDate(note.changedDate)
        if (changed != null && (noted == null || changed > noted)) return null
        return note
    }

    /**
     * Who made the rule, who changed it last and who made it required (TeamNotifyRules.provenance), and, on the dialog
     * that made it optional, who had made it required, in place of who changed it.
     */
    fun provenance(
        rule: NotifyRule,
        note: MadeOptionalNote?,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
    ): List<Sentence> {
        val held = madeOptionalNote(rule, note)
        val lines = TeamNotifyRules.provenance(rule, nowMillis, fmt, changed = held == null).toMutableList()
        if (held == null) return lines
        lines += Sentence(text = R.string.team_rule_made_optional_by_you)
        val date = TeamNotifyRules.parseDate(held.requiredDate) ?: return lines
        val today = fmt.sameDay(date, nowMillis)
        val moment = Arg.Text(if (today) fmt.time(date) else fmt.day(date), bold = false)
        val by = held.requiredBy?.username?.takeIf { it.isNotBlank() }
        lines +=
            if (by != null) {
                Sentence(text = if (today) R.string.team_rule_had_required_today else R.string.team_rule_had_required_on, args = listOf(Arg.Text(by), moment))
            } else {
                Sentence(text = if (today) R.string.team_rule_had_been_required_today else R.string.team_rule_had_been_required_on, args = listOf(moment))
            }
        return lines
    }

    // ==============
    // = The banner =
    // ==============

    /**
     * The notifications line of a team folder's banner, from the listing and the checkup. folderIds are the folder and
     * the folders holding it, nearest first, so the rule is its own or the nearest above it, an Off one too. title is
     * the folder's title. Who it is for follows the server (apps/team/notify_rules.py reached): an Everyone rule reaches
     * whoever gets the folder a site is in, so it names the folder being read, while Assigned teammates are those of the
     * rule's own folder.
     */
    fun bannerLine(
        listing: NotifyListing,
        checkup: NotifyCheckup?,
        folderIds: List<Long>,
        title: String,
        words: TeamNotifyRules.PlaceWords,
        names: (List<Long>) -> List<String>,
        fmt: TeamNotifyRules.Formats,
    ): BannerLine {
        val rule =
            nearestRule(listing.rules, folderIds)
                ?: return BannerLine(null, false, listOf(Sentence(text = R.string.team_banner_notify_none)), null, false)
        val fromAbove = rule.place?.folderId != folderIds.firstOrNull()
        val place = if (fromAbove) TeamNotifyRules.placeName(rule.place, words) else title
        if (rule.trigger == OFF) {
            val sentence =
                Sentence(text = if (fromAbove) R.string.team_banner_notify_off_above else R.string.team_banner_notify_off, args = listOf(Arg.Text(place)))
            return BannerLine(rule.ruleId, false, listOf(sentence), null, false)
        }
        val sentences = mutableListOf(Sentence(text = bannerWhat(rule.trigger, rule.frequency)))
        // TeamRuleEditor.kt: a rule for channels alone says where it posts in place of who it is for.
        sentences +=
            when {
                !rule.sendsToTeammates && rule.postsTo.isNotEmpty() -> TeamNotifyRules.postedOnlySentence(rule)
                rule.audience == "chosen" -> {
                    val chosen = names(rule.userIds.orEmpty())
                    if (chosen.isEmpty()) {
                        Sentence(text = R.string.team_notify_rule_for_chosen_none)
                    } else {
                        Sentence(text = R.string.team_notify_rule_for_names, args = listOf(Arg.Names(chosen)))
                    }
                }
                rule.audience == "assigned" -> Sentence(text = R.string.team_banner_for_assigned, args = listOf(Arg.Text(place)))
                rule.audience == "on_duty" -> Sentence(text = R.string.team_banner_for_on_duty, args = listOf(Arg.Text(place)))
                else -> Sentence(text = R.string.team_banner_for_everyone, args = listOf(Arg.Text(title)))
            }
        rule.escalateMinutes?.takeIf { it > 0 }?.let { mins ->
            sentences += Sentence(text = R.string.team_notify_rule_escalate, args = listOf(Arg.Number(mins)))
        }
        TeamAlertRules.activeScheduleSummary(rule.activeSchedule)?.let { summary ->
            sentences += Sentence(text = R.string.team_notify_rule_active_hours, args = listOf(Arg.Text(summary, bold = false)))
        }
        if (rule.sendsToTeammates) TeamNotifyRules.alsoPostedSentence(rule)?.let { sentences += it }
        if (fromAbove) sentences += Sentence(text = R.string.team_banner_rule_of, args = listOf(Arg.Text(place)))
        val reach = ruleReach(checkup, rule, fmt)
        return BannerLine(
            ruleId = rule.ruleId,
            sends = true,
            sentences = sentences,
            reach = reach?.let(::reachSentence),
            failing = reach?.failing?.isNotEmpty() == true,
            reachingCount = reach?.reaching,
            totalCount = reach?.count,
        )
    }

    private fun bannerWhat(
        trigger: String?,
        frequency: String?,
    ): Int {
        val focus = trigger == FOCUS
        return when (frequency) {
            "min_15" -> if (focus) R.string.team_banner_notify_focus_min_15 else R.string.team_banner_notify_every_min_15
            "hour_1" -> if (focus) R.string.team_banner_notify_focus_hour_1 else R.string.team_banner_notify_every_hour_1
            "hour_6" -> if (focus) R.string.team_banner_notify_focus_hour_6 else R.string.team_banner_notify_every_hour_6
            "hour_12" -> if (focus) R.string.team_banner_notify_focus_hour_12 else R.string.team_banner_notify_every_hour_12
            "hour_24" -> if (focus) R.string.team_banner_notify_focus_hour_24 else R.string.team_banner_notify_every_hour_24
            else -> if (focus) R.string.team_banner_notify_focus_now else R.string.team_banner_notify_every_now
        }
    }

    // =================
    // = The feed list =
    // =================

    /**
     * A site's notification fields as the app keeps them on its feed (domain/Feed.java): on a team site also the rules
     * reaching the person (team) and their own setting (own), each as its JSON text (team/TeamNotifyYours.kt).
     */
    data class FeedNotify(
        val types: List<String>?,
        val filter: String?,
        val frequency: String?,
        val team: String? = null,
        val own: String? = null,
    )

    /**
     * A site's fields with its entry of an answer's notifications_by_feed laid on them, or null when nothing changes:
     * each field the entry holds is set and each it leaves out is taken away, so a site the map leaves out loses them
     * all (common/assetmodel.js take_feed_notifications). No channel and none at all read the same.
     */
    fun laidNotifications(
        current: FeedNotify,
        entry: JsonObject?,
    ): FeedNotify? {
        fun text(key: String): String? = entry?.get(key)?.takeIf { it.isJsonPrimitive }?.asString

        fun json(key: String): String? = entry?.get(key)?.takeIf { !it.isJsonNull }?.toString()

        val types = entry?.get("notification_types")?.takeIf { it.isJsonArray }?.asJsonArray?.mapNotNull { it.takeIf { v -> v.isJsonPrimitive }?.asString }
        val laid =
            FeedNotify(
                types?.takeIf { it.isNotEmpty() },
                text("notification_filter"),
                text("notification_frequency"),
                json("team_notifications"),
                json("notification_own"),
            )
        val now = current.copy(types = current.types?.takeIf { it.isNotEmpty() })
        return if (laid == now) null else laid
    }
}
