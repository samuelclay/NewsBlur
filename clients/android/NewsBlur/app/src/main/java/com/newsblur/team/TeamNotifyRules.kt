package com.newsblur.team

import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamNotifyRules.kt: what the team dialog's Notifications tab (TeamNotifyViews.kt) shows from the server's answers
 * (TeamNotifyModels.kt), the rules of the web's common/team_notifications.js without the drawing: the order of the
 * checkup's columns, the words and colour of each cell, the sentence for every reason a phone, browser or email isn't
 * working, who the callout names, each rule in sentences with who set it, which limits are drawn, and how a test's
 * results read. A colour is the server's state; a rule or a channel a teammate turned off is grey and never a problem.
 * Every sentence is a string or plural resource with its arguments (TeamActivityText.Sentence), never glued from parts.
 */
object TeamNotifyRules {
    const val PHONE = "phone"
    const val BROWSER = "browser"
    const val EMAIL = "email"

    // TeamNotifyRules.kt: a rule's channels, in the order the checkup draws them.
    val CHANNELS = listOf(PHONE, BROWSER, EMAIL)

    // TeamNotifyRules.kt: the team's limits in the order the server and the web list them (apps/team/notify_rules.py
    // LIMITS): the three for teammates, then the two for the team's channels (contract section 10).
    val SHOWN_LIMITS =
        listOf("notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit", "channel_hourly_limit", "channel_fetch_limit")

    // TeamNotifyRules.kt: a push with no acknowledgement this long after it was sent is "not received", and so is a
    // delivery still waiting to go this long after the test was made (contract section 4). The results are read again
    // every TEST_POLL_SECONDS until then.
    const val TEST_WAIT_SECONDS = 120L
    const val TEST_POLL_SECONDS = 5L

    // TeamNotifyRules.kt: refusals that say the device's token or subscription will never work again (contract section 5).
    private val GONE_REFUSALS = setOf("unregistered", "invalid_token", "expired")

    /** A cell's or a line's colour: green, amber, red, grey, a quiet dash, still going, nothing to send to. */
    enum class Tone { GOOD, WAIT, BAD, OFF, BLANK, SENDING, NONE }

    enum class Layout { FOLDERS, CHANNELS }

    const val LAYOUT_KEY = "team_notify_checkup"

    /** The checkup's layout as the device keeps it: by folder unless by channel was chosen. */
    fun layout(saved: String?): Layout = if (saved == "channels") Layout.CHANNELS else Layout.FOLDERS

    fun layoutValue(layout: Layout): String = if (layout == Layout.CHANNELS) "channels" else "folders"

    /** The words for a place with no title of its own: a site without one, and the team's top level folder. */
    data class PlaceWords(
        val aSite: String,
        val topFolder: String,
    )

    /**
     * Days and times in the reader's own zone and language. The server's dates are UTC; day leaves the year out when it
     * is this year's, as the web's Intl dates do.
     */
    class Formats(
        private val zone: TimeZone,
        private val locale: Locale,
        private val nowMillis: Long,
        private val dayPattern: String,
        private val dayYearPattern: String,
        private val timePattern: String,
    ) {
        private fun format(
            pattern: String,
            millis: Long,
        ): String = SimpleDateFormat(pattern, locale).apply { timeZone = zone }.format(Date(millis))

        private fun calendar(millis: Long): Calendar = Calendar.getInstance(zone, locale).apply { timeInMillis = millis }

        fun day(millis: Long): String =
            format(if (calendar(millis).get(Calendar.YEAR) == calendar(nowMillis).get(Calendar.YEAR)) dayPattern else dayYearPattern, millis)

        fun time(millis: Long): String = format(timePattern, millis)

        /** Whether two moments fall on the same day where the reader is. */
        fun sameDay(
            a: Long,
            b: Long,
        ): Boolean {
            val first = calendar(a)
            val second = calendar(b)
            return first.get(Calendar.YEAR) == second.get(Calendar.YEAR) && first.get(Calendar.DAY_OF_YEAR) == second.get(Calendar.DAY_OF_YEAR)
        }
    }

    fun parseDate(value: String?): Long? = TeamDialogRules.parseDate(value)

    private fun name(username: String?): Arg = username?.takeIf { it.isNotBlank() }?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_notify_former_teammate)

    // ==========
    // = Places =
    // ==========

    /** A rule's place in words: a site by its title, a folder by its own title, the team's top level folder by its own words. */
    fun placeName(
        place: NotifyPlace?,
        words: PlaceWords,
    ): String {
        if (place == null) return ""
        if (place.isSite) return place.feedTitle?.takeIf { it.isNotBlank() } ?: words.aSite
        return place.folderPath?.lastOrNull() ?: words.topFolder
    }

    internal fun comparePaths(
        a: List<String>,
        b: List<String>,
    ): Int {
        for (index in 0 until minOf(a.size, b.size)) {
            val order = a[index].compareTo(b[index], ignoreCase = true)
            if (order != 0) return order
        }
        return a.size - b.size
    }

    /**
     * The checkup's columns and the rules list, in the order of the team's folders: the top level folder first, each
     * folder before the folders inside it, and a site's own rule right after the rule of a folder holding it. A site
     * whose folders have no rule comes after every folder.
     */
    fun columns(rules: List<NotifyRule>?): List<NotifyRule> {
        val all = rules.orEmpty().filter { it.place != null }
        val folders =
            all.filter { !it.place!!.isSite }.sortedWith { a, b ->
                comparePaths(a.place!!.folderPath.orEmpty(), b.place!!.folderPath.orEmpty()).takeIf { it != 0 } ?: a.ruleId.compareTo(b.ruleId)
            }
        val sites =
            all.filter { it.place!!.isSite }.sortedWith { a, b ->
                a.place!!.feedTitle.orEmpty().compareTo(b.place!!.feedTitle.orEmpty(), ignoreCase = true).takeIf { it != 0 }
                    ?: a.ruleId.compareTo(b.ruleId)
            }
        val ordered = mutableListOf<NotifyRule>()
        for (folder in folders) {
            ordered += folder
            sites.filter { it !in ordered && folder.place!!.folderId in it.place!!.folderIds.orEmpty() }.forEach { ordered += it }
        }
        sites.filter { it !in ordered }.forEach { ordered += it }
        return ordered
    }

    // =============
    // = The cells =
    // =============

    /** A person's cell for a rule, which the checkup keys by the rule's id written as a string. */
    fun cellOf(
        person: NotifyCheckupPerson?,
        rule: NotifyRule,
    ): NotifyCell? = person?.cells?.get(rule.ruleId.toString())

    /** A state the contract doesn't name reads as not working. */
    fun stateTone(state: String?): Tone =
        when (state) {
            "ok" -> Tone.GOOD
            "warning" -> Tone.WAIT
            else -> Tone.BAD
        }

    /** The few words under a cell's mark for its tone, or 0 for a dash. */
    fun toneWord(tone: Tone): Int =
        when (tone) {
            Tone.GOOD -> R.string.team_notify_word_working
            Tone.WAIT -> R.string.team_notify_word_nothing_lately
            Tone.BAD -> R.string.team_notify_word_wont_arrive
            Tone.OFF -> R.string.team_notify_word_turned_off
            else -> 0
        }

    data class CellView(
        val kind: String?,
        val tone: Tone,
    )

    /**
     * What a cell of the checkup by folder shows: a reached cell its state's colour, and a person who turned the rule
     * off, dropped every channel it names, is on time off, or is not scheduled right now the calm grey Tone.OFF, never
     * red. A rule that isn't for them is a quiet dash.
     */
    fun cellView(cell: NotifyCell?): CellView {
        val kind = cell?.cell
        val tone =
            when (kind) {
                "reached" -> cell?.state?.let(::stateTone) ?: Tone.OFF
                "turned_off", "time_off", "not_scheduled" -> Tone.OFF
                else -> Tone.BLANK
            }
        return CellView(kind, tone)
    }

    /** Short word shown beside a checkup cell mark; distinguishes calm Time off and Off duty from Turned off by them. */
    fun cellWord(view: CellView): Int =
        when (view.kind) {
            "time_off" -> R.string.team_notify_cell_time_off_word
            "not_scheduled" -> R.string.team_notify_cell_off_duty_word
            else -> toneWord(view.tone)
        }

    /** One sentence for a teammate's cell, naming them and the rule's place. */
    fun cellSentence(
        cell: NotifyCell?,
        username: String?,
        place: String,
    ): Sentence {
        val view = cellView(cell)
        if (view.kind == "time_off") {
            val until = cell?.until?.takeIf { it.isNotBlank() }
            return if (until != null) {
                Sentence(
                    text = R.string.team_notify_cell_time_off_until,
                    args = listOf(name(username), Arg.Text(place), Arg.Text(until, bold = false)),
                )
            } else {
                Sentence(text = R.string.team_notify_cell_time_off, args = listOf(name(username), Arg.Text(place)))
            }
        }
        val text =
            when (view.kind) {
                "not_seeing" -> R.string.team_notify_cell_not_seeing
                "not_included" -> R.string.team_notify_cell_not_included
                "not_covered" -> R.string.team_notify_cell_not_covered
                "turned_off" -> R.string.team_notify_cell_turned_off
                "not_scheduled" -> R.string.team_notify_cell_not_scheduled
                "reached" ->
                    when (view.tone) {
                        Tone.GOOD -> R.string.team_notify_cell_good
                        Tone.WAIT -> R.string.team_notify_cell_wait
                        Tone.OFF -> R.string.team_notify_cell_all_dropped
                        else -> R.string.team_notify_cell_bad
                    }
                else -> R.string.team_notify_cell_unknown
            }
        return Sentence(text = text, args = listOf(name(username), Arg.Text(place)))
    }

    /** A channel a rule names, with the person's state for it, or dropped when they turned it off for themselves. */
    data class ChannelItem(
        val channel: String,
        val dropped: Boolean,
        val health: NotifyHealth?,
    )

    /** The channels a rule names, each with the person's state for it or that they dropped it. A rule they turned off is off on every channel. */
    fun cellChannels(
        rule: NotifyRule,
        cell: NotifyCell?,
    ): List<ChannelItem> {
        if (cell?.cell == "time_off" || cell?.cell == "not_scheduled") return emptyList()
        return CHANNELS.filter { rule.sends(it) }.map { channel ->
            val dropped = cell?.cell == "turned_off" || channel in cell?.dropped.orEmpty()
            ChannelItem(channel, dropped, if (dropped) null else cell?.channels?.get(channel))
        }
    }

    /** A channel a teammate dropped from some rules, naming them and the places it is off for. It is their choice. */
    fun droppedSentence(
        channel: String,
        username: String?,
        places: List<String>,
    ): Sentence =
        Sentence(
            text =
                when (channel) {
                    BROWSER -> R.string.team_notify_dropped_browser
                    EMAIL -> R.string.team_notify_dropped_email
                    else -> R.string.team_notify_dropped_phone
                },
            args = listOf(Arg.Names(places, bold = false), name(username)),
        )

    // ===============
    // = The reasons =
    // ===============

    fun channelName(channel: String): Int =
        when (channel) {
            BROWSER -> R.string.team_notify_channel_browser
            EMAIL -> R.string.team_notify_channel_email
            else -> R.string.team_notify_channel_phone
        }

    /**
     * A sentence for each reason a channel or a device has its state (contract sections 5 and 8), worded for the
     * channel where that matters. A reason the contract doesn't name reads as a plain "Not working."
     */
    fun reasonSentence(
        channel: String,
        health: NotifyHealth?,
        fmt: Formats,
    ): Sentence {
        val day = parseDate(health?.asOf)?.let { Arg.Text(fmt.day(it), bold = false) }
        val browser = channel == BROWSER

        fun text(id: Int) = Sentence(text = id)

        fun dated(
            dated: Int,
            undated: Int,
        ) = if (day != null) Sentence(text = dated, args = listOf(day)) else Sentence(text = undated)
        return when (health?.reason) {
            null ->
                when {
                    health?.state != "ok" -> text(R.string.team_notify_reason_not_working)
                    channel == EMAIL -> text(R.string.team_notify_reason_email_ok)
                    else -> dated(R.string.team_notify_reason_ok_on, R.string.team_notify_reason_ok)
                }
            "no_device" -> text(if (browser) R.string.team_notify_reason_no_browser else R.string.team_notify_reason_no_phone)
            "permission_denied" ->
                text(if (browser) R.string.team_notify_reason_browser_blocks else R.string.team_notify_reason_device_settings_off)
            "app_off" -> text(R.string.team_notify_reason_app_off)
            "push_unregistered" ->
                text(if (browser) R.string.team_notify_reason_browser_unsubscribed else R.string.team_notify_reason_device_unregistered)
            "push_unavailable" ->
                text(if (browser) R.string.team_notify_reason_browser_not_on else R.string.team_notify_reason_app_cant)
            "permission_not_asked" ->
                text(if (browser) R.string.team_notify_reason_browser_not_asked else R.string.team_notify_reason_app_not_asked)
            "nothing_delivered_yet" -> text(R.string.team_notify_reason_nothing_lately)
            "not_reported_since" -> dated(R.string.team_notify_reason_not_reported_since, R.string.team_notify_reason_not_reported)
            "not_seen_90_days" -> dated(R.string.team_notify_reason_away_since, R.string.team_notify_reason_away)
            "no_email_address" -> text(R.string.team_notify_reason_no_email_address)
            "email_limit_reached" -> text(R.string.team_notify_reason_email_limit)
            else -> text(R.string.team_notify_reason_not_working)
        }
    }

    /** The same reasons in a few words, for a cell. */
    fun shortReason(
        channel: String,
        health: NotifyHealth?,
    ): Int {
        val browser = channel == BROWSER
        val reason = health?.reason ?: return if (health?.state == "ok") R.string.team_notify_word_working else R.string.team_notify_word_not_working
        return when (reason) {
            "no_device" -> if (browser) R.string.team_notify_word_no_browser else R.string.team_notify_word_no_phone
            "permission_denied" -> if (browser) R.string.team_notify_word_blocked else R.string.team_notify_word_off_in_settings
            "app_off" -> R.string.team_notify_word_off_in_app
            "push_unregistered" -> R.string.team_notify_word_stopped
            "push_unavailable" -> if (browser) R.string.team_notify_word_not_turned_on else R.string.team_notify_word_cant_get
            "permission_not_asked" -> R.string.team_notify_word_not_asked
            "nothing_delivered_yet" -> R.string.team_notify_word_nothing_lately
            "not_reported_since" -> R.string.team_notify_word_not_checked_in
            "not_seen_90_days" -> R.string.team_notify_word_away
            "no_email_address" -> R.string.team_notify_word_no_address
            "email_limit_reached" -> R.string.team_notify_word_emails_used
            else -> R.string.team_notify_word_not_working
        }
    }

    // ==============
    // = By channel =
    // ==============

    data class ChannelCell(
        val channel: String,
        val health: NotifyHealth?,
        val tone: Tone,
        val word: Int,
        val sending: List<NotifyRule>,
        val dropped: List<NotifyRule>,
    ) {
        val used: Boolean get() = sending.isNotEmpty() || dropped.isNotEmpty()
    }

    /**
     * One teammate's cell for one channel in the checkup by channel: their state on it, unless every rule that would
     * send there has it dropped or turned off, which is the grey "Turned off by them", never red. A channel no rule
     * sends them anything on is faded (used false).
     */
    fun channelCell(
        person: NotifyCheckupPerson?,
        channel: String,
        rules: List<NotifyRule>,
    ): ChannelCell {
        val health = person?.channels?.get(channel)
        val sending = mutableListOf<NotifyRule>()
        val dropped = mutableListOf<NotifyRule>()
        for (rule in rules) {
            if (!rule.sends(channel)) continue
            val cell = cellOf(person, rule) ?: continue
            if (cell.cell == "turned_off" || (cell.cell == "reached" && channel in cell.dropped.orEmpty())) {
                dropped += rule
            } else if (cell.cell == "reached" && cell.channels?.get(channel) != null) {
                sending += rule
            }
        }
        val turnedOff = dropped.isNotEmpty() && sending.isEmpty()
        val tone = if (turnedOff) Tone.OFF else health?.let { stateTone(it.state) } ?: Tone.BAD
        return ChannelCell(channel, health, tone, if (turnedOff) toneWord(Tone.OFF) else shortReason(channel, health), sending, dropped)
    }

    /** The rules that reach a teammate, or that they turned off, for the end of their card in the checkup by channel. */
    fun reaching(
        person: NotifyCheckupPerson?,
        rules: List<NotifyRule>,
    ): List<NotifyRule> = rules.filter { cellOf(person, it)?.cell.let { kind -> kind == "reached" || kind == "turned_off" } }

    // ===============
    // = The callout =
    // ===============

    data class Problem(
        val person: NotifyCheckupPerson,
        val rules: List<NotifyRule>,
        val reasons: List<Sentence>,
    )

    /**
     * The teammates a rule can't reach right now: anyone with a reached cell whose every channel won't arrive (the
     * server's state for the cell is its least severe channel's, so one working channel is enough). A channel they
     * dropped, or a rule they turned off, is their choice and never counts. Each comes with those rules and the
     * reasons, once each.
     */
    fun callout(
        checkup: NotifyCheckup?,
        rules: List<NotifyRule>,
        fmt: Formats,
    ): List<Problem> =
        checkup?.people.orEmpty().mapNotNull { person ->
            val places = mutableListOf<NotifyRule>()
            val reasons = mutableListOf<Sentence>()
            for (rule in rules) {
                val cell = cellOf(person, rule)
                if (cell?.cell != "reached" || cell.state != "problem") continue
                places += rule
                for (channel in CHANNELS) {
                    val health = cell.channels?.get(channel) ?: continue
                    if (health.state != "problem") continue
                    val sentence = reasonSentence(channel, health, fmt)
                    if (sentence !in reasons) reasons += sentence
                }
            }
            if (places.isEmpty()) null else Problem(person, places, reasons)
        }

    fun calloutTitle(count: Int): Sentence = Sentence(plural = R.plurals.team_notify_callout_title, quantity = count, args = listOf(Arg.Number(count)))

    /** A callout line: "priya won't get Courts and Port." or, for the reader's own row, "You won't get Courts." */
    fun calloutLine(
        problem: Problem,
        viewerId: Long?,
        words: PlaceWords,
    ): Sentence {
        val places = Arg.Names(problem.rules.map { placeName(it.place, words) })
        return if (problem.person.userId == viewerId) {
            Sentence(text = R.string.team_notify_callout_you, args = listOf(places))
        } else {
            Sentence(text = R.string.team_notify_callout_person, args = listOf(name(problem.person.username), places))
        }
    }

    /** The button that sends a test to one teammate, or to the reader. */
    fun testButton(
        person: NotifyCheckupPerson,
        viewerId: Long?,
    ): Sentence =
        if (person.userId == viewerId) {
            Sentence(text = R.string.team_notify_send_yourself_test)
        } else {
            Sentence(text = R.string.team_notify_send_person_test, args = listOf(name(person.username)))
        }

    // =============
    // = The rules =
    // =============

    /**
     * What a rule sends, as whole sentences: what starts it, where it goes, how often, and who it is for. An off rule
     * sends nothing, so it is said in one sentence. names gives the usernames of chosen teammates' ids that the dialog knows.
     */
    fun ruleSentences(
        rule: NotifyRule,
        names: (List<Long>) -> List<String>,
    ): List<Sentence> {
        val site = rule.place?.isSite == true
        if (rule.trigger == "off") {
            return listOf(Sentence(text = if (site) R.string.team_notify_rule_off_site else R.string.team_notify_rule_off_folder))
        }
        val sentences = mutableListOf<Sentence>()
        sentences += Sentence(text = if (rule.trigger == "focus") R.string.team_notify_rule_focus else R.string.team_notify_rule_every)
        // TeamNotifyRules.kt: a rule that sends to no teammate and posts to a team channel is a rule for channels alone
        // (contract section 8), never one sent nowhere, and who it is for says nothing of it.
        val channelsOnly = !rule.sendsToTeammates && rule.postsTo.isNotEmpty()
        sentences +=
            if (channelsOnly) {
                postedOnlySentence(rule)
            } else {
                Sentence(
                    text =
                        when (Triple(rule.phone, rule.browser, rule.email)) {
                            Triple(true, false, false) -> R.string.team_notify_rule_sent_phone
                            Triple(false, true, false) -> R.string.team_notify_rule_sent_browser
                            Triple(false, false, true) -> R.string.team_notify_rule_sent_email
                            Triple(true, true, false) -> R.string.team_notify_rule_sent_phone_browser
                            Triple(true, false, true) -> R.string.team_notify_rule_sent_phone_email
                            Triple(false, true, true) -> R.string.team_notify_rule_sent_browser_email
                            Triple(true, true, true) -> R.string.team_notify_rule_sent_all
                            else -> R.string.team_notify_rule_sent_nowhere
                        },
                )
            }
        if (rule.sendsToTeammates) alsoPostedSentence(rule)?.let { sentences += it }
        sentences +=
            Sentence(
                text =
                    when (rule.frequency) {
                        "min_15" -> R.string.team_notify_rule_min_15
                        "hour_1" -> R.string.team_notify_rule_hour_1
                        "hour_6" -> R.string.team_notify_rule_hour_6
                        "hour_12" -> R.string.team_notify_rule_hour_12
                        "hour_24" -> R.string.team_notify_rule_hour_24
                        else -> R.string.team_notify_rule_immediately
                    },
            )
        if (channelsOnly) {
            TeamAlertRules.activeScheduleSummary(rule.activeSchedule)?.let { summary ->
                sentences += Sentence(text = R.string.team_notify_rule_active_hours, args = listOf(Arg.Text(summary, bold = false)))
            }
            return sentences
        }
        sentences +=
            when (rule.audience) {
                "chosen" -> {
                    val chosen = names(rule.userIds.orEmpty())
                    if (chosen.isEmpty()) {
                        Sentence(text = R.string.team_notify_rule_for_chosen_none)
                    } else {
                        Sentence(text = R.string.team_notify_rule_for_names, args = listOf(Arg.Names(chosen)))
                    }
                }
                "assigned" -> Sentence(text = if (site) R.string.team_notify_rule_for_assigned_site else R.string.team_notify_rule_for_assigned_folder)
                "on_duty" -> Sentence(text = if (site) R.string.team_notify_rule_for_on_duty_site else R.string.team_notify_rule_for_on_duty_folder)
                else -> Sentence(text = if (site) R.string.team_notify_rule_for_everyone_site else R.string.team_notify_rule_for_everyone_folder)
            }
        rule.escalateMinutes?.takeIf { it > 0 }?.let { mins ->
            sentences += Sentence(text = R.string.team_notify_rule_escalate, args = listOf(Arg.Number(mins)))
        }
        TeamAlertRules.activeScheduleSummary(rule.activeSchedule)?.let { summary ->
            sentences += Sentence(text = R.string.team_notify_rule_active_hours, args = listOf(Arg.Text(summary, bold = false)))
        }
        return sentences
    }

    /**
     * "Posted only to the channel Newsroom wall, and sent to no teammate." for a rule for channels alone, by the names
     * the listing gives its channels (team_notifications.js rule_sentences).
     */
    fun postedOnlySentence(rule: NotifyRule): Sentence = channelsSentence(R.plurals.team_notify_rule_posted_only, rule)

    private fun channelsSentence(
        plural: Int,
        rule: NotifyRule,
    ): Sentence {
        val names = rule.postsTo.map { it.name.orEmpty() }
        return Sentence(plural = plural, quantity = names.size, args = listOf(Arg.Number(names.size), Arg.Names(names)))
    }

    /**
     * "Also posted to the channels Newsroom wall and #courts-alerts." for a rule that sends to teammates too, or null for
     * one that posts to no channel (team_notifications.js channels_sentence).
     */
    fun alsoPostedSentence(rule: NotifyRule): Sentence? =
        if (rule.postsTo.isEmpty()) null else channelsSentence(R.plurals.team_notify_rule_also_posted, rule)

    /** Where a rule's place sits: the folder holding an inner folder, or the team folders holding a site, as far as their titles are known. */
    fun ruleWhere(
        rule: NotifyRule,
        folderTitle: (Long) -> String?,
    ): Sentence? {
        val place = rule.place ?: return null
        if (!place.isSite) {
            val path = place.folderPath.orEmpty()
            return if (path.size < 2) null else Sentence(text = R.string.team_notify_rule_in_folder, args = listOf(Arg.Text(path[path.size - 2], bold = false)))
        }
        val titles = place.folderIds.orEmpty().mapNotNull(folderTitle)
        return if (titles.isEmpty()) {
            Sentence(text = R.string.team_notify_a_site_line)
        } else {
            Sentence(text = R.string.team_notify_rule_site_in, args = listOf(Arg.Names(titles, bold = false)))
        }
    }

    /**
     * Who made the rule, who last changed it and who made it required, each a sentence with the person's name: "Set by
     * devon on November 28." "Changed by priya today at 9:14 AM." An account deleted since is "a former teammate".
     * changed false leaves out who changed it, which the rule editor does while it says who made it optional.
     */
    fun provenance(
        rule: NotifyRule,
        nowMillis: Long,
        fmt: Formats,
        changed: Boolean = true,
    ): List<Sentence> {
        val lines = mutableListOf<Sentence>()

        fun add(
            person: NotifyPerson?,
            value: String?,
            today: Int,
            onDay: Int,
        ) {
            val date = parseDate(value) ?: return
            lines +=
                if (fmt.sameDay(date, nowMillis)) {
                    Sentence(text = today, args = listOf(name(person?.username), Arg.Text(fmt.time(date), bold = false)))
                } else {
                    Sentence(text = onDay, args = listOf(name(person?.username), Arg.Text(fmt.day(date), bold = false)))
                }
        }
        add(rule.setBy, rule.setDate, R.string.team_notify_set_by_today, R.string.team_notify_set_by_on)
        if (changed) add(rule.changedBy, rule.changedDate, R.string.team_notify_changed_by_today, R.string.team_notify_changed_by_on)
        if (rule.required) add(rule.requiredBy, rule.requiredDate, R.string.team_notify_required_by_today, R.string.team_notify_required_by_on)
        return lines
    }

    // ==============
    // = The limits =
    // ==============

    data class LimitRow(
        val name: String,
        val value: Int,
        val defaultValue: Int?,
        val least: Int?,
        val most: Int?,
    ) {
        val atDefault: Boolean get() = value == defaultValue
    }

    /** The limits drawn, each with its value, NewsBlur's default and its range: each of the five the listing carries. */
    fun limitRows(listing: NotifyListing?): List<LimitRow> =
        SHOWN_LIMITS.mapNotNull { name ->
            val limit = listing?.limits?.get(name) ?: return@mapNotNull null
            val value = limit.value ?: return@mapNotNull null
            LimitRow(name, value, limit.default, limit.least, limit.most)
        }

    fun limitTitle(name: String): Int =
        when (name) {
            "notify_fetch_limit" -> R.string.team_notify_limit_fetch
            "source_hourly_limit" -> R.string.team_notify_limit_source
            "channel_hourly_limit" -> R.string.team_notify_limit_channel_hourly
            "channel_fetch_limit" -> R.string.team_notify_limit_channel_fetch
            else -> R.string.team_notify_limit_hourly
        }

    /** A limit's hint for the owner: what it bounds where that needs saying, then its range and NewsBlur's default. */
    fun limitHint(row: LimitRow): Sentence {
        val range =
            Sentence(
                text = R.string.team_notify_limit_range,
                args = listOf(Arg.Number(row.least ?: 0), Arg.Number(row.most ?: 0), Arg.Number(row.defaultValue ?: 0)),
            )
        val about =
            when (row.name) {
                "notify_hourly_limit" -> R.string.team_notify_limit_hourly_hint
                "source_hourly_limit" -> R.string.team_notify_limit_source_hint
                "channel_hourly_limit" -> R.string.team_notify_limit_channel_hourly_hint
                "channel_fetch_limit" -> R.string.team_notify_limit_channel_fetch_hint
                else -> return range
            }
        return Sentence(text = about, following = listOf(range))
    }

    /** What the owner's limits look like to everyone else: NewsBlur's defaults, or who set them and when. */
    fun limitsLine(
        listing: NotifyListing?,
        rows: List<LimitRow>,
        ownerName: String?,
        nowMillis: Long,
        fmt: Formats,
    ): Sentence {
        if (rows.all { it.atDefault }) {
            return if (ownerName != null) {
                Sentence(text = R.string.team_notify_limits_defaults_owner, args = listOf(Arg.Text(ownerName)))
            } else {
                Sentence(text = R.string.team_notify_limits_defaults)
            }
        }
        val date = parseDate(listing?.limitsChangedDate)
        val by = listing?.limitsChangedBy?.username
        if (date == null || by.isNullOrBlank()) return Sentence(text = R.string.team_notify_limits_set_by_owner)
        return if (fmt.sameDay(date, nowMillis)) {
            Sentence(text = R.string.team_notify_set_by_today, args = listOf(Arg.Text(by), Arg.Text(fmt.time(date), bold = false)))
        } else {
            Sentence(text = R.string.team_notify_set_by_on, args = listOf(Arg.Text(by), Arg.Text(fmt.day(date), bold = false)))
        }
    }

    /** What a limit's field holds: a whole number, or null for text that isn't one. */
    fun limitValue(text: String): Int? = text.trim().takeIf { it.isNotEmpty() && it.all(Char::isDigit) }?.toIntOrNull()

    // =======================
    // = Test notifications =
    // =======================

    /** When a refused test, or a teammate it skipped, can be sent one again, in the reader's own time; null without a date. */
    fun retrySentence(
        retryDate: String?,
        nowMillis: Long,
        fmt: Formats,
    ): Sentence? {
        val date = parseDate(retryDate) ?: return null
        return if (fmt.sameDay(date, nowMillis)) {
            Sentence(text = R.string.team_notify_retry_at, args = listOf(Arg.Text(fmt.time(date), bold = false)))
        } else {
            Sentence(text = R.string.team_notify_retry_on, args = listOf(Arg.Text(fmt.day(date), bold = false), Arg.Text(fmt.time(date), bold = false)))
        }
    }

    private fun waiting(
        started: Boolean?,
        outcome: String?,
    ): Boolean = started == false || outcome == "pending" || outcome == "sending"

    private fun secondsSince(
        nowMillis: Long,
        then: Long,
    ): Long = (nowMillis - then) / 1000

    /**
     * Whether a delivery reads "not received": a push with no acknowledgement two minutes after it was sent, or any
     * delivery still waiting to go two minutes after the test was made. An email is never "not received" for having
     * no acknowledgement, since its "I got it" may never be pressed (contract section 4).
     */
    fun notReceived(
        channel: String,
        line: NotifyDelivery?,
        started: Boolean?,
        createdDate: String?,
        nowMillis: Long,
    ): Boolean {
        val created = parseDate(createdDate)
        val outcome = line?.outcome
        if (waiting(started, outcome)) return created != null && secondsSince(nowMillis, created) >= TEST_WAIT_SECONDS
        if (channel == EMAIL || outcome != "accepted" || line?.ackedDate != null) return false
        val sent = parseDate(line?.sentDate) ?: return false
        return secondsSince(nowMillis, sent) >= TEST_WAIT_SECONDS
    }

    data class LineView(
        val tone: Tone,
        val settled: Boolean,
        val sentence: Sentence,
    )

    /** One line of a test's results, for a channel or a device: its colour, whether it can still change on its own, and its words. */
    fun testLine(
        channel: String,
        line: NotifyDelivery?,
        started: Boolean?,
        createdDate: String?,
        nowMillis: Long,
        fmt: Formats,
    ): LineView {
        val outcome = line?.outcome
        val push = channel != EMAIL

        fun view(
            tone: Tone,
            settled: Boolean,
            text: Int,
            vararg args: Arg,
        ) = LineView(tone, settled, Sentence(text = text, args = args.toList()))
        if (notReceived(channel, line, started, createdDate, nowMillis)) return view(Tone.WAIT, true, R.string.team_notify_test_not_received)
        if (waiting(started, outcome)) return view(Tone.SENDING, false, R.string.team_notify_test_sending)
        if (outcome == null) {
            return view(
                Tone.NONE,
                true,
                when (channel) {
                    PHONE -> R.string.team_notify_test_no_phone
                    BROWSER -> R.string.team_notify_test_no_browser
                    else -> R.string.team_notify_test_no_email
                },
            )
        }
        if (outcome == "accepted") {
            val acked = parseDate(line?.ackedDate)
            if (acked != null && line?.shown == false) return view(Tone.BAD, true, R.string.team_notify_test_shown_off)
            if (acked != null) {
                return view(
                    Tone.GOOD,
                    true,
                    if (push) R.string.team_notify_test_shown_at else R.string.team_notify_test_email_confirmed_at,
                    Arg.Text(fmt.time(acked), bold = false),
                )
            }
            if (!push) return view(Tone.GOOD, true, R.string.team_notify_test_email_sent)
            return view(Tone.SENDING, false, if (channel == BROWSER) R.string.team_notify_test_waiting_browser else R.string.team_notify_test_waiting_phone)
        }
        if (outcome.startsWith("refused:")) {
            if (!push) return view(Tone.BAD, true, R.string.team_notify_test_email_failed)
            val gone = outcome.removePrefix("refused:") in GONE_REFUSALS
            return view(Tone.BAD, true, if (gone) R.string.team_notify_test_device_gone else R.string.team_notify_test_push_refused)
        }
        val skipped =
            when (outcome) {
                "skipped:no_push" -> R.string.team_notify_test_skipped_no_push
                "skipped:push_unavailable" -> R.string.team_notify_test_skipped_android_unavailable
                "skipped:web_push_unavailable" -> R.string.team_notify_test_skipped_browser_unavailable
                "skipped:no_address" -> R.string.team_notify_test_skipped_no_address
                "skipped:limit" -> R.string.team_notify_test_skipped_limit
                else -> 0
            }
        if (skipped != 0) return view(Tone.OFF, true, skipped)
        return view(Tone.BAD, true, R.string.team_notify_reason_not_working)
    }

    fun recipientLines(
        recipient: NotifyRecipient,
        createdDate: String?,
        nowMillis: Long,
        fmt: Formats,
    ): List<Pair<String, LineView>> =
        CHANNELS.map { channel ->
            channel to testLine(channel, recipient.channels?.get(channel), recipient.started, createdDate, nowMillis, fmt)
        }

    /** Whether nothing in a test's results can change any more without a device answering: every delivery tried, and every push confirmed or past its two minutes. */
    fun testSettled(
        test: NotifyTest?,
        nowMillis: Long,
        fmt: Formats,
    ): Boolean {
        test ?: return false
        return test.recipients.orEmpty().all { recipient ->
            recipient.devices.orEmpty().all { device ->
                testLine(device.channel ?: PHONE, device, recipient.started, test.createdDate, nowMillis, fmt).settled
            } && recipientLines(recipient, test.createdDate, nowMillis, fmt).all { it.second.settled }
        }
    }

    /** How long until a line of the results turns "not received" by itself, in milliseconds, or null when none will. */
    fun nextChangeMillis(
        test: NotifyTest?,
        nowMillis: Long,
    ): Long? {
        test ?: return null
        val created = parseDate(test.createdDate)
        var soonest: Long? = null

        fun consider(from: Long?) {
            from ?: return
            val left = TEST_WAIT_SECONDS * 1000 - (nowMillis - from)
            if (left > 0 && (soonest == null || left < soonest!!)) soonest = left
        }
        for (recipient in test.recipients.orEmpty()) {
            val lines = CHANNELS.map { it to recipient.channels?.get(it) } + recipient.devices.orEmpty().map { (it.channel ?: PHONE) to it }
            for ((channel, line) in lines) {
                val outcome = line?.outcome
                if (waiting(recipient.started, outcome)) {
                    consider(created)
                } else if (channel != EMAIL && outcome == "accepted" && line?.ackedDate == null) {
                    consider(parseDate(line?.sentDate))
                }
            }
        }
        return soonest
    }

    private fun confirmedOnDevice(recipient: NotifyRecipient): Boolean =
        listOf(PHONE, BROWSER).any { channel ->
            val line = recipient.channels?.get(channel)
            line?.ackedDate != null && line?.shown != false
        }

    /** The sentence over a test's results; null test while the send is out. */
    fun testSummary(
        test: NotifyTest?,
        nowMillis: Long,
        viewerId: Long?,
        fmt: Formats,
    ): Sentence {
        test ?: return Sentence(text = R.string.team_notify_test_summary_sending)
        val recipients = test.recipients.orEmpty()
        val count = recipients.size
        val settled = testSettled(test, nowMillis, fmt)
        val confirmed = recipients.count(::confirmedOnDevice)
        if (count == 1 && recipients[0].userId == viewerId) {
            return Sentence(
                text =
                    when {
                        !settled -> R.string.team_notify_test_summary_sent_you
                        confirmed > 0 -> R.string.team_notify_test_summary_confirmed_you
                        else -> R.string.team_notify_test_summary_not_confirmed_you
                    },
            )
        }
        if (!settled) return Sentence(plural = R.plurals.team_notify_test_summary_sent, quantity = count, args = listOf(Arg.Number(count)))
        return Sentence(
            plural = R.plurals.team_notify_test_summary_confirmed,
            quantity = count,
            args = listOf(Arg.Number(confirmed), Arg.Number(count)),
        )
    }

    // ===========
    // = Devices =
    // ===========

    fun platformName(platform: String?): Int =
        when (platform) {
            "ios" -> R.string.team_notify_platform_ios
            "mac" -> R.string.team_notify_platform_mac
            "android" -> R.string.team_notify_platform_android
            "web" -> R.string.team_notify_platform_web
            else -> R.string.team_notify_platform_device
        }

    /** The channel a device's notifications count toward: phone is the iOS, macOS and Android apps, browser the web. */
    fun deviceChannel(device: NotifyDevice?): String = if (device?.platform == "web") BROWSER else PHONE

    data class DeviceView(
        val channel: String,
        val tone: Tone,
        val name: String?,
        val platform: Int,
        val reason: Sentence,
        val dates: List<Sentence>,
    )

    /**
     * A device in a teammate's details: its state and reason, and when it last checked in and was last reached. Its
     * state rests on its last reach when it works and on its last report otherwise (contract section 5, as_of).
     */
    fun deviceView(
        device: NotifyDevice,
        fmt: Formats,
    ): DeviceView {
        val channel = deviceChannel(device)
        val reported = parseDate(device.reportedDate)
        val reached = parseDate(device.reachedDate)
        val asOf = if (device.state == "ok") device.reachedDate else device.reportedDate
        return DeviceView(
            channel = channel,
            tone = stateTone(device.state),
            name = device.name?.takeIf { it.isNotBlank() },
            platform = platformName(device.platform),
            reason = reasonSentence(channel, NotifyHealth(device.state, device.reason, asOf), fmt),
            dates =
                listOfNotNull(
                    reported?.let { Sentence(text = R.string.team_notify_device_checked_in, args = listOf(Arg.Text(fmt.day(it), bold = false))) },
                    reached?.let { Sentence(text = R.string.team_notify_device_reached, args = listOf(Arg.Text(fmt.day(it), bold = false))) }
                        ?: Sentence(text = R.string.team_notify_device_never_reached),
                ),
        )
    }

    /**
     * The devices a person's details list: only where the server sent them (the owner and managers for every row, a
     * member for their own), and only those of one channel when the details are a channel's; null draws no list. An
     * email has no devices.
     */
    fun devicesShown(
        person: NotifyCheckupPerson,
        channel: String?,
    ): List<NotifyDevice>? {
        val devices = person.devices ?: return null
        if (channel == EMAIL) return null
        return if (channel == null) devices else devices.filter { deviceChannel(it) == channel }
    }
}
