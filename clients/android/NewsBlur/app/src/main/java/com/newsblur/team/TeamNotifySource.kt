package com.newsblur.team

import com.google.gson.JsonObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * TeamNotifySource.kt: the team dialog's Notifications tab as it was last read, and every change it sends: the listing
 * and the checkup, read together when the tab is shown and again on a refresh; the owner's limits, each saved on its
 * own; the checkup's layout, kept on this device; what is open in the checkup; and the test sheet, whose results are
 * read again every 5 seconds for 2 minutes from when the test went out. The app's real time connection has no route to
 * the team dialog (realtime/RealtimeMessage.kt sends team messages to the feed list's readers only), so results are
 * never heard live. Nothing it schedules runs once the sheet closes or the dialog goes: its jobs run in the dialog's
 * own scope.
 */
class TeamNotifySource(
    private val scope: CoroutineScope,
    private val host: Host,
) {
    /** What the source needs from the dialog. */
    interface Host {
        fun teamId(): Long?

        suspend fun send(request: TeamRequests.Request): TeamApi.Answer

        /** The words for a refusal, the server's own when it gave some. */
        fun refusal(answer: TeamApi.Answer): String

        /** Something to draw changed. */
        fun changed()

        /** A test went out, which Activity logs. */
        fun testSent()

        /** The device's clock, in milliseconds. */
        fun now(): Long

        fun savedLayout(): String?

        fun saveLayout(value: String)
    }

    var listing: NotifyListing? = null
        private set
    var checkup: NotifyCheckup? = null
        private set
    var error: String? = null
        private set
    var loading = false
        private set

    /** When the listing and checkup drawn were read, on the device's clock. */
    var readAt: Long? = null
        private set

    /**
     * The team's channels (GET /team/channels, TeamChannels.kt), read with the tab on their own: the tab never waits on
     * them, and an answer that isn't the list (channels_unavailable, a refusal, no answer) leaves none and no error.
     */
    var channels: TeamChannelList? = null
        private set

    // TeamNotifySource.kt: every channel change answers with the whole list (TeamChannelActions.kt), so a list read sent
    // before a change, or while one is out, would draw the list from before it: such a read is dropped.
    var channelChanges = 0
        private set
    var channelsOut = 0
        private set

    /** A list was drawn (a read's or a change's), so a test post on its way may have shown (TeamChannelsSource). */
    var channelsTaken: (() -> Unit)? = null

    private var team: Pair<Long, String>? = null
    private var readJob: Job? = null
    private var channelJob: Job? = null

    // TeamNotifySource.kt: a read of the listing sent before a limit change, or while one is out, would draw the limits
    // from before it; such a read keeps its rules and leaves the limits as they are.
    private var limitChanges = 0
    private var limitsOut = 0

    // TeamNotifySource.kt: the same for the rule editor's changes (TeamRuleEditorSource.kt): a read sent before one, or
    // while one is out, keeps the rules drawn now.
    private var ruleChanges = 0
    private var rulesOut = 0

    /** The rule "Open the checkup" lit, and the one still to bring into view once the checkup draws it. */
    var litRule: Long? = null
        private set
    var litScroll: Long? = null

    // ===== The checkup's layout and what is open =====

    // TeamNotifySource.kt: read from the device the first time the checkup is drawn, then kept here.
    private var chosenLayout: TeamNotifyRules.Layout? = null

    val layout: TeamNotifyRules.Layout
        get() = chosenLayout ?: TeamNotifyRules.layout(host.savedLayout()).also { chosenLayout = it }

    /**
     * "Open the checkup" from a rule's Reach: the checkup by folder with that rule lit, brought into view once drawn.
     * By folder is shown without being kept as the device's choice.
     */
    fun showCheckup(ruleId: Long) {
        chosenLayout = TeamNotifyRules.Layout.FOLDERS
        detail = null
        litRule = ruleId
        litScroll = ruleId
    }

    /** A rule change went out from the rule editor. */
    fun ruleChangeSent() {
        ruleChanges += 1
        rulesOut += 1
    }

    /** A rule change answered: the listing it answered with is drawn, and the tab is read again for who it reaches now. */
    fun ruleChangeAnswered(answered: NotifyListing?) {
        rulesOut = (rulesOut - 1).coerceAtLeast(0)
        if (answered == null) return
        listing = answered
        load()
    }

    fun chooseLayout(chosen: TeamNotifyRules.Layout) {
        if (chosen == layout) return
        chosenLayout = chosen
        detail = null
        host.saveLayout(TeamNotifyRules.layoutValue(chosen))
        host.changed()
    }

    sealed interface Detail {
        val userId: Long

        data class Cell(
            override val userId: Long,
            val ruleId: Long,
        ) : Detail

        /** A person's details, opened from their line under a rule (at, its id) or from their own card (at null). */
        data class Person(
            override val userId: Long,
            val at: Long? = null,
        ) : Detail

        data class Channel(
            override val userId: Long,
            val channel: String,
        ) : Detail
    }

    /** What the checkup has open under a teammate's line: a cell, their details or one of their channels. */
    var detail: Detail? = null
        private set

    /** Opens a cell, a person or a channel, or closes it when it is already open. */
    fun open(chosen: Detail) {
        detail = if (detail == chosen) null else chosen
        host.changed()
    }

    // ===== Reading =====

    /**
     * The team and role GET /team/ answered with. When they changed, everything read for the team or role before goes,
     * any read or test still out is dropped, and the sheet closes. True when that happened.
     */
    fun teamRead(
        teamId: Long,
        role: String,
    ): Boolean {
        val now = teamId to role
        if (team == now) return false
        val first = team == null
        team = now
        if (first) return false
        readJob?.cancel()
        channelJob?.cancel()
        pollJob?.cancel()
        listing = null
        checkup = null
        channels = null
        channelsOut = 0
        error = null
        loading = false
        readAt = null
        detail = null
        litRule = null
        litScroll = null
        sheet = null
        drafts.clear()
        limitErrors.clear()
        limitsSaving.clear()
        return true
    }

    /**
     * Reads the listing and the checkup together, as the web does when the tab is shown and on a refresh, and the
     * team's channels beside them (readChannels).
     */
    fun load() {
        val teamId = host.teamId() ?: return
        readChannels(teamId)
        readJob?.cancel()
        loading = true
        val changesBefore = limitChanges
        val rulesBefore = ruleChanges
        readJob =
            scope.launch {
                val listingAnswer = async { host.send(TeamNotifyRequests.listing(teamId)) }
                val checkupAnswer = async { host.send(TeamNotifyRequests.checkup(teamId)) }
                val listed = listingAnswer.await()
                val checked = checkupAnswer.await()
                loading = false
                val readListing = NotifyListing.from(listed.body)?.takeIf { listed.ok }
                val readCheckup = NotifyCheckup.from(checked.body)?.takeIf { checked.ok }
                if (readListing == null || readCheckup == null) {
                    error = host.refusal(if (readListing == null) listed else checked)
                    host.changed()
                    return@launch
                }
                error = null
                val current = listing
                val limitsStand = current != null && (limitChanges != changesBefore || limitsOut > 0)
                val rulesStand = current != null && (ruleChanges != rulesBefore || rulesOut > 0)
                listing =
                    readListing.copy(
                        rules = if (rulesStand) current?.rules else readListing.rules,
                        limits = if (limitsStand) current?.limits else readListing.limits,
                        limitsChangedBy = if (limitsStand) current?.limitsChangedBy else readListing.limitsChangedBy,
                        limitsChangedDate = if (limitsStand) current?.limitsChangedDate else readListing.limitsChangedDate,
                    )
                checkup = readCheckup
                readAt = host.now()
                host.changed()
            }
    }

    // TeamNotifySource.kt: the channel list in a job of its own, so the listing and checkup are drawn whenever it
    // answers, or if it never does. Each answer stands as the server gave it: anything but the list draws no group.
    private fun readChannels(teamId: Long) {
        channelJob?.cancel()
        val changesBefore = channelChanges
        channelJob =
            scope.launch {
                val answer = host.send(TeamChannelRules.listRequest(teamId))
                if (channelChanges != changesBefore || channelsOut > 0) return@launch
                channels = TeamChannelList.from(answer)
                channels?.let { channelsTaken?.invoke() }
                host.changed()
            }
    }

    /** A channel change went out (TeamChannelActions.kt). */
    fun channelChangeSent() {
        channelChanges += 1
        channelsOut += 1
    }

    /** A channel change answered: the list it answered with is drawn, none when it was refused. */
    fun channelChangeAnswered(answered: TeamChannelList?) {
        channelsOut = (channelsOut - 1).coerceAtLeast(0)
        if (answered != null) takeChannels(answered)
    }

    /** Draws a list read by a test post's reading again, which checked that no change was sent meanwhile. */
    fun takeChannels(list: TeamChannelList) {
        channels = list
        channelsTaken?.invoke()
    }

    // ===== The owner's limits =====

    /** What the owner typed in a limit's field and hasn't saved, by the limit's name. */
    val drafts = mutableMapOf<String, String>()

    /** The server's refusal under a limit's field, by its name, or under the defaults button ("defaults"). */
    val limitErrors = mutableMapOf<String, String>()
    val limitsSaving = mutableSetOf<String>()

    fun typeLimit(
        name: String,
        text: String,
    ) {
        drafts[name] = text
        limitErrors.remove(name)
    }

    /**
     * Saves what the owner typed in a limit's field once they are done with it: a whole number other than the value
     * in force is sent; anything else puts the field back. Only the owner of an active team sends (can_set_limits),
     * and only a limit drawn (TeamNotifyRules.SHOWN_LIMITS). False when nothing is sent.
     */
    fun commitLimit(name: String): Boolean {
        val text = drafts[name] ?: return false
        val row = TeamNotifyRules.limitRows(listing).firstOrNull { it.name == name }
        val value = TeamNotifyRules.limitValue(text)
        if (row == null || listing?.canSetLimits != true || value == null || value == row.value || name in limitsSaving) {
            drafts.remove(name)
            host.changed()
            return false
        }
        val teamId = host.teamId() ?: return false
        saveLimits(name, TeamNotifyRequests.limit(teamId, name, value))
        return true
    }

    /** Every limit drawn back to NewsBlur's default, in one request. False when nothing is sent. */
    fun backToDefaults(): Boolean {
        val rows = TeamNotifyRules.limitRows(listing)
        if (listing?.canSetLimits != true || rows.all { it.atDefault } || DEFAULTS in limitsSaving) return false
        val teamId = host.teamId() ?: return false
        rows.forEach { drafts.remove(it.name) }
        saveLimits(DEFAULTS, TeamNotifyRequests.defaults(teamId, rows.map { it.name }))
        return true
    }

    private fun saveLimits(
        key: String,
        request: TeamRequests.Request,
    ) {
        limitChanges += 1
        limitsOut += 1
        val mine = limitChanges
        limitsSaving += key
        limitErrors.remove(key)
        host.changed()
        scope.launch {
            val answer = host.send(request)
            limitsOut -= 1
            limitsSaving -= key
            // TeamNotifySource.kt: the field goes back to the value in force, the new one when it saved and the old one
            // when it was refused, with the server's words under it.
            drafts.remove(key)
            val saved = NotifyListing.from(answer.body)?.takeIf { answer.ok }
            if (saved == null) {
                limitErrors[key] = host.refusal(answer)
            } else if (mine == limitChanges) {
                listing = listing?.copy(
                    limits = saved.limits,
                    limitsChangedBy = saved.limitsChangedBy,
                    limitsChangedDate = saved.limitsChangedDate,
                    canSetLimits = saved.canSetLimits,
                ) ?: saved
            }
            host.changed()
        }
    }

    // ===== Test notifications =====

    enum class To { ME, CHOSEN, EVERYONE }

    /** The test sheet: who it goes to, and once sent, its refusal or what came of it. */
    data class TestSheet(
        val to: To = To.ME,
        val chosen: Set<Long> = emptySet(),
        val sending: Boolean = false,
        val refusal: String? = null,
        val retryDate: String? = null,
        val sent: NotifyTestSent? = null,
        // TeamNotifySource.kt: when the test's answer came, on the device's clock, which the 2 minutes count from.
        val sentAt: Long? = null,
        val results: NotifyTest? = null,
        // TeamNotifySource.kt: how far the server's clock is ahead of the device's, from the test's created_date
        // against sentAt, so a line turns "Not received" 2 minutes after its sent_date as the server dated it.
        val skew: Long = 0,
    )

    var sheet: TestSheet? = null
        private set
    private var pollJob: Job? = null

    /** The server's now, for the test's results: the device's clock with the skew the test's own dates show. */
    fun serverNow(): Long = host.now() + (sheet?.skew ?: 0)

    /** Opens the test sheet, to a teammate when one is named (yourself when it is the reader), else to the reader. */
    fun openTest(
        userId: Long?,
        viewerId: Long?,
    ) {
        pollJob?.cancel()
        sheet =
            if (userId == null || userId == viewerId) {
                TestSheet(To.ME)
            } else {
                TestSheet(To.CHOSEN, setOf(userId))
            }
        detail = null
        host.changed()
    }

    /** System back on the tab: closes the test sheet first, then whatever the checkup has open. False when nothing was open. */
    fun stepBack(): Boolean {
        when {
            sheet != null -> closeTest()
            detail != null -> {
                detail = null
                host.changed()
            }
            else -> return false
        }
        return true
    }

    fun closeTest() {
        pollJob?.cancel()
        pollJob = null
        sheet = null
        host.changed()
    }

    fun chooseTo(to: To) {
        val open = sheet?.takeIf { it.sent == null && !it.sending } ?: return
        sheet = open.copy(to = to, refusal = null, retryDate = null)
        host.changed()
    }

    fun toggleTeammate(
        userId: Long,
        chosen: Boolean,
    ) {
        val open = sheet?.takeIf { it.sent == null && !it.sending } ?: return
        sheet = open.copy(chosen = if (chosen) open.chosen + userId else open.chosen - userId, refusal = null, retryDate = null)
        host.changed()
    }

    /** Whether the sheet can send: not already out or sent, and to someone. */
    fun canSend(): Boolean {
        val open = sheet ?: return false
        return open.sent == null && !open.sending && (open.to != To.CHOSEN || open.chosen.isNotEmpty())
    }

    /**
     * Sends the test (POST /team/notifications/test), once. A refusal stays on the sheet with when to try again; an
     * answer starts reading its results.
     */
    fun sendTest(viewerId: Long?): Boolean {
        if (!canSend()) return false
        val open = sheet ?: return false
        val teamId = host.teamId() ?: return false
        val ids =
            when (open.to) {
                To.ME -> listOfNotNull(viewerId)
                To.CHOSEN -> open.chosen.sorted()
                To.EVERYONE -> emptyList()
            }
        if (open.to == To.ME && ids.isEmpty()) return false
        sheet = open.copy(sending = true, refusal = null, retryDate = null)
        host.changed()
        scope.launch {
            val answer = host.send(TeamNotifyRequests.sendTest(teamId, open.to == To.EVERYONE, ids))
            val current = sheet?.takeIf { it.sending } ?: return@launch
            val sent = TeamNotifyJsonFields.testSent(answer)
            if (sent == null) {
                sheet = current.copy(sending = false, refusal = host.refusal(answer), retryDate = TeamNotifyJsonFields.retryDate(answer.body))
                host.changed()
                return@launch
            }
            sheet = current.copy(sending = false, sent = sent, sentAt = host.now())
            host.testSent()
            host.changed()
            if (sent.sent.orEmpty().isNotEmpty()) poll(sent.testId)
        }
        return true
    }

    /**
     * Reads a sent test's results every 5 seconds until nothing can change without a device answering, or 2 minutes
     * have passed since it went out; then draws once more when a line turns "Not received" by itself.
     */
    private fun poll(testId: Long) {
        val teamId = host.teamId() ?: return
        pollJob?.cancel()
        pollJob =
            scope.launch {
                while (true) {
                    val answer = host.send(TeamNotifyRequests.testResults(teamId, testId))
                    val open = sheet?.takeIf { it.sent?.testId == testId } ?: return@launch
                    val read = NotifyTest.from(answer.body)?.takeIf { answer.ok }
                    if (read != null) {
                        val created = TeamNotifyRules.parseDate(read.createdDate)
                        val skew = if (open.results == null && created != null && open.sentAt != null) created - open.sentAt else open.skew
                        sheet = open.copy(results = read, skew = skew)
                        host.changed()
                    }
                    val results = sheet?.results
                    if (results != null && TeamNotifyRules.testSettled(results, serverNow(), NO_FORMATS)) break
                    if (host.now() - (open.sentAt ?: host.now()) >= TeamNotifyRules.TEST_WAIT_SECONDS * 1000) break
                    delay(TeamNotifyRules.TEST_POLL_SECONDS * 1000)
                }
                val next = TeamNotifyRules.nextChangeMillis(sheet?.results, serverNow()) ?: return@launch
                delay(next)
                host.changed()
            }
    }

    /** Whether results are still being read again, for a test. */
    val polling: Boolean get() = pollJob?.isActive == true

    companion object {
        const val DEFAULTS = "defaults"

        // TeamNotifySource.kt: whether a line has settled doesn't depend on how a time is written.
        private val NO_FORMATS = TeamNotifyRules.Formats(java.util.TimeZone.getTimeZone("UTC"), java.util.Locale.US, 0, "MMMM d", "MMMM d, yyyy", "h:mm a")
    }
}

/** TeamNotifySource.kt: the parts of a test's answer the sheet reads. */
private object TeamNotifyJsonFields {
    fun testSent(answer: TeamApi.Answer): NotifyTestSent? = NotifyTestSent.from(answer.body)?.takeIf { answer.ok }

    fun retryDate(body: JsonObject?): String? = body?.get("retry_date")?.takeIf { it.isJsonPrimitive }?.asString
}
