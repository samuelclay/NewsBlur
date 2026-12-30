package com.newsblur.team

import androidx.annotation.StringRes
import androidx.lifecycle.ViewModel
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamChannelActions.FolderChange
import com.newsblur.team.TeamRequests.Request
import com.newsblur.team.TeamRuleEditor.Place
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * TeamChannelsSource.kt: what the Channels group of the team dialog's Notifications tab sends and keeps, as iOS's
 * TeamChannelsModel (clients/ios/Classes/TeamChannelActions.swift, TeamChannelSlack.swift) and the web's reader_team.js
 * channel handlers do. Every change answers with the whole list, which the tab keeps (TeamNotifySource.channels) and a
 * read sent before a change never overwrites; a refusal shows where the change was asked, with what was typed kept
 * wherever nothing was saved. A signing secret is held only by the open form showing it (Sheet.Secret), never with the
 * list, in saved state, a preference or a log, and goes when the form closes or the tab is left. A Slack install's
 * verifier is held only in memory, until its finish or its end. Both outlive the screen being made again
 * (TeamChannelsMemory, held by the dialog's TeamChannelsKept). Only someone on a team opens the tab, so an
 * account on no team sends none of this. Its jobs run in the dialog's own scope, so nothing runs once the dialog goes.
 */
class TeamChannelsSource(
    private val scope: CoroutineScope,
    private val host: Host,
    private val notify: TeamNotifySource,
    private val editor: TeamRuleEditorSource,
    // TeamChannelsSource.kt: what outlives this source when the screen is made again (TeamChannelsKept).
    private val memory: TeamChannelsMemory = TeamChannelsMemory(),
) {
    /** What the Channels group needs from the dialog. */
    interface Host {
        fun teamId(): Long?

        suspend fun send(request: Request): TeamApi.Answer

        fun refusal(answer: TeamApi.Answer): String

        fun changed()

        /** The pill's words for a change: what it does while out, what it did, or none after a refusal. */
        fun showStatus(
            @StringRes text: Int?,
        )

        fun now(): Long

        /** Whether the Notifications tab is the one showing. */
        fun tabShowing(): Boolean

        /** The team's folders (the Folders tab's), for "Which folders post here?", and asking for them when not read. */
        fun folders(): TeamFolderListing?

        fun readFolders()

        /** Puts a signing secret where the reader pastes from. */
        fun copySecret(secret: String)

        /** Lays the person's notification settings by site on the app's feeds (TeamNotifyYours.layOnFeeds). */
        fun takeFeedNotifications(map: JsonObject)

        /** A rule may have gone with a channel, so what the story list's banners keep of the rules goes. */
        fun rulesChanged()

        /** The build's platform word for Slack's start: android, or android-alpha for the alpha build. */
        fun platform(): String

        /** The system's secure random, count bytes of it (TeamSlackRules.secureRandom); tests stand in for it. */
        fun randomBytes(count: Int): ByteArray?

        /** Opens an address as it is in a Custom Tab; false when nothing could open it. */
        fun openBrowser(url: String): Boolean
    }

    /** A signing secret, shown once by the form holding it: a webhook just connected, or a secret rolled. */
    class ChannelSecret(
        val channelId: Long,
        val name: String,
        val secret: String,
        val rolled: Boolean,
    ) {
        // TeamChannelsSource.kt: a secret never reaches a log, even through this holder's words.
        override fun toString(): String = "ChannelSecret(channelId=$channelId, rolled=$rolled)"
    }

    /** What opens under the list. */
    sealed interface Sheet {
        val channelId: Long? get() = null

        /** "Add a channel" offering Slack and a webhook. */
        data object Add : Sheet

        /** A webhook's name and address. */
        data object Webhook : Sheet

        /** A signing secret shown once; a webhook just connected has "Which folders post here?" under it. */
        class Secret(
            val secret: ChannelSecret,
        ) : Sheet {
            override val channelId: Long get() = secret.channelId
        }

        /** "Which folders post here?" from a row's "Choose folders". */
        data class Folders(
            override val channelId: Long,
        ) : Sheet

        /** "Pick a channel in Harbor Dispatch Slack". */
        data class Picker(
            val workspaceId: Long,
        ) : Sheet

        /** A Slack channel just picked: "Which folders post here?" and how a post looks. */
        data class Picked(
            override val channelId: Long,
        ) : Sheet

        /** "See how a post looks" from a Slack channel's row. */
        data class Preview(
            override val channelId: Long,
        ) : Sheet
    }

    /** A field open in a channel's row. */
    sealed interface Editing {
        val channelId: Long

        data class Rename(
            override val channelId: Long,
        ) : Editing

        data class Reconnect(
            override val channelId: Long,
        ) : Editing
    }

    /** A question asked in place before anything is sent. */
    sealed interface Asking {
        data class Remove(
            val channelId: Long,
        ) : Asking

        data class Roll(
            val channelId: Long,
        ) : Asking

        data class Disconnect(
            val workspaceId: Long,
        ) : Asking
    }

    enum class TestState { SENDING, LANDED, WAITED }

    /** A test post sent from a row, read again until it shows: the channel's last post when it was sent, and the reads. */
    data class TestPost(
        val state: TestState = TestState.SENDING,
        val baseline: TeamChannelPost?,
        val reads: Int = 0,
    )

    /** A refusal: the server's words, and when to try again for a test sent too soon. */
    data class Refusal(
        val message: String,
        val retryDate: String? = null,
    )

    /** What the Channels group says after "Add to Slack" connected nothing: the contract's sentence, or the server's. */
    data class Landing(
        // TeamChannelsSource.kt: a string resource, 0 when the server's message is shown instead.
        val text: Int = 0,
        val message: String? = null,
    )

    /** GET /team/channels/slack/channels: Slack's channels by name, or the refusal, while it is read. */
    data class Picker(
        val workspaceId: Long,
        val channels: List<TeamSlackRules.PickerRow> = emptyList(),
        val more: Boolean = false,
        val loading: Boolean = true,
        val error: String? = null,
    )

    /** The open sheet. A secret it shows is kept with it in memory (TeamChannelsMemory), and goes when it changes. */
    var sheet: Sheet? = null
        private set(value) {
            field = value
            val secret = (value as? Sheet.Secret)?.secret
            memory.secret = secret
            memory.secretTeam = secret?.let { host.teamId() }
        }
    var nameDraft = ""
    var addressDraft = ""
    var editing: Editing? = null
        private set
    var editDraft = ""
    var asking: Asking? = null
        private set
    val busy = mutableSetOf<String>()

    /**
     * A refusal by where it shows: a channel's row (key), the webhook's fields ("webhook:name", "webhook:address") or
     * its buttons ("webhook"), the picker's pick ("slack_pick"), a workspace's line (workspaceKey).
     */
    val errors = mutableMapOf<String, Refusal>()
    val tests = mutableMapOf<Long, TestPost>()

    /** A sheet opened away from where the reader was, to be brought into view once. */
    var sheetScrollPending = false

    // TeamChannelsSource.kt: whether the Notifications tab shows, so an answer that comes after it was left shows no
    // secret; and the generation reading again belongs to, which leaving the tab moves on.
    private val tabOpen: Boolean get() = host.tabShowing()
    private var readGeneration = 0
    private var reading = false
    private var readJob: Job? = null

    // ===== Slack =====

    var slackLanding: Landing? = null
        private set

    /** The server answered 404 to "Add to Slack": it lacks the app's flow, so no Slack button shows for this dialog. */
    var slackFlowMissing = false
        private set
    var picker: Picker? = null
        private set
    var pickerQuery = ""

    // TeamChannelsSource.kt: the install whose browser tab this source opened last, by number, the team it is for, its
    // verifier and whether its tab is out, kept in memory alone (TeamChannelsMemory, through a turn of the device); a
    // return from any other is let go.
    private var installs by memory::installs
    private var slackInstall by memory::slackInstall
    private var slackTeam by memory::slackTeam
    private var slackVerifier by memory::slackVerifier
    private var browserOut by memory::browserOut

    /** Whether a Slack install is under way (tests read this; nothing else reads the verifier). */
    val slackInstalling: Boolean get() = slackInstall != null
    val holdsVerifier: Boolean get() = slackVerifier != null

    init {
        notify.channelsTaken = { checkTests() }
        // TeamChannelsSource.kt: the screen was made again. A start whose tab never opened was lost with the screen
        // before; an install whose tab is out goes on, its return finishing with the kept verifier. A secret an open
        // form showed for this team shows again, in view.
        if (slackInstall != null && !browserOut) endInstall(null)
        if (slackInstall != null) busy += SLACK
        val kept = memory.secret
        val keptTeam = memory.secretTeam
        val teamId = host.teamId()
        if (kept != null && (teamId == null || keptTeam == teamId)) {
            sheet = Sheet.Secret(kept)
            memory.secretTeam = keptTeam
            sheetScrollPending = true
        } else {
            memory.secret = null
            memory.secretTeam = null
        }
    }

    val list: TeamChannelList? get() = notify.channels

    fun actions(channel: TeamChannel): TeamChannelActions.ActionSet {
        val list = list ?: return TeamChannelActions.ActionSet()
        return TeamChannelActions.actions(channel, list)
    }

    fun error(key: String): Refusal? = errors[key]

    // ===== Sheets =====

    /** "Add a channel": the choice of Slack or a webhook while Slack is offered, otherwise the webhook's form. */
    fun openAdd() = openSheet(if (slackOffered) Sheet.Add else Sheet.Webhook)

    fun openWebhook() = openSheet(Sheet.Webhook)

    /** "Choose folders" in a channel's row, which needs the team's folders. */
    fun openFolders(channelId: Long) {
        val channel = list?.channel(channelId) ?: return
        if (!actions(channel).chooseFolders) return
        openSheet(Sheet.Folders(channelId))
        if (host.folders() == null) host.readFolders()
    }

    private fun openSheet(opened: Sheet) {
        sheet = opened
        editing = null
        asking = null
        slackLanding = null
        sheetScrollPending = true
        host.changed()
    }

    /** The sheet closes, and a signing secret it showed goes with it, kept nowhere. */
    fun closeSheet() {
        sheet = null
        picker = null
        pickerQuery = ""
        listOf(WEBHOOK, NAME_FIELD, ADDRESS_FIELD, SLACK_PICK).forEach { errors.remove(it) }
        host.changed()
    }

    /** System back on the tab: a question asked first, then a row's field, then the open sheet. False when none was. */
    fun stepBack(): Boolean {
        when {
            asking != null -> cancelAsk()
            editing != null -> cancelEdit()
            sheet != null -> closeSheet()
            else -> return false
        }
        return true
    }

    /** Whether the open sheet is to be brought into view now: once. */
    fun takeSheetScroll(): Boolean {
        if (!sheetScrollPending || sheet == null) return false
        sheetScrollPending = false
        return true
    }

    // ===== Sending =====

    /**
     * Sends a change (reader_team.js channel_act): busy while out, the pill saying what it does, the list it answers
     * with drawn. A refusal shows under key unless refused handles it.
     */
    private fun act(
        key: String,
        request: Request,
        @StringRes working: Int,
        @StringRes done: Int,
        success: (TeamApi.Answer) -> Unit,
        refused: ((TeamApi.Answer) -> Unit)? = null,
    ) {
        if (key in busy) return
        val teamId = host.teamId() ?: return
        busy += key
        errors.remove(key)
        notify.channelChangeSent()
        host.showStatus(working)
        host.changed()
        scope.launch {
            val answer = host.send(request)
            busy -= key
            val fresh = TeamChannelList.from(answer)
            val sameTeam = teamId == host.teamId()
            notify.channelChangeAnswered(fresh.takeIf { sameTeam })
            if (!sameTeam) return@launch
            if (fresh != null) {
                host.showStatus(done)
                success(answer)
            } else {
                host.showStatus(null)
                if (refused != null) refused(answer) else errors[key] = Refusal(host.refusal(answer))
            }
            host.changed()
        }
    }

    /**
     * Connects a webhook (POST /team/channels/webhook). Its secret is shown once in the form that follows, with "Which
     * folders post here?" under it. A refusal shows under the field it is about, with what was typed kept.
     */
    fun createWebhook() {
        val teamId = host.teamId() ?: return
        if (list?.canChange != true || sheet != Sheet.Webhook) return
        errors.remove(NAME_FIELD)
        errors.remove(ADDRESS_FIELD)
        val name = nameDraft
        val request = TeamChannelActions.changeRequest("webhook", teamId, "name" to name, "address" to addressDraft)
        act(WEBHOOK, request, R.string.team_channels_connecting, R.string.team_channels_connected_pill, success = { answer ->
            nameDraft = ""
            addressDraft = ""
            val channelId = answer.body?.get("channel_id")?.takeIf { it.isJsonPrimitive }?.asLong
            val secret = TeamChannelActions.secret(answer)
            sheet =
                when {
                    !tabOpen || channelId == null -> null
                    secret != null -> {
                        val saved = list?.channel(channelId)?.title ?: name
                        Sheet.Secret(ChannelSecret(channelId, saved, secret, rolled = false))
                    }
                    else -> Sheet.Folders(channelId)
                }
            if (sheet != null && host.folders() == null) host.readFolders()
        }, refused = { answer ->
            val message = Refusal(host.refusal(answer))
            when (TeamChannelActions.refusalField(answer.reason)) {
                TeamChannelActions.Field.NAME -> errors[NAME_FIELD] = message
                TeamChannelActions.Field.ADDRESS -> errors[ADDRESS_FIELD] = message
                null -> errors[WEBHOOK] = message
            }
        })
    }

    fun copySecret(secret: ChannelSecret) {
        host.copySecret(secret.secret)
        host.showStatus(R.string.team_channels_secret_copied)
        host.changed()
    }

    // ===== A row's field =====

    fun startRename(channelId: Long) {
        val channel = list?.channel(channelId) ?: return
        if (!actions(channel).rename) return
        editing = Editing.Rename(channelId)
        editDraft = channel.title
        asking = null
        errors.remove(key(channelId))
        host.changed()
    }

    fun startReconnect(channelId: Long) {
        val channel = list?.channel(channelId) ?: return
        if (!actions(channel).reconnect) return
        editing = Editing.Reconnect(channelId)
        editDraft = ""
        asking = null
        errors.remove(key(channelId))
        host.changed()
    }

    fun cancelEdit() {
        editing?.let { errors.remove(key(it.channelId)) }
        editing = null
        editDraft = ""
        host.changed()
    }

    /**
     * Saves the row's field. A refused rename puts the saved name back in the field with the server's words under it; a
     * refused address keeps what was typed, since no address is ever shown back to fix from.
     */
    fun saveEdit() {
        val open = editing ?: return
        val teamId = host.teamId() ?: return
        val channel = list?.channel(open.channelId) ?: return
        val key = key(channel.channelId)
        val typed = editDraft
        val id = channel.channelId.toString()
        when (open) {
            is Editing.Rename -> {
                if (typed == channel.title) return cancelEdit()
                val request = TeamChannelActions.changeRequest("rename", teamId, "channel_id" to id, "name" to typed)
                act(key, request, R.string.team_saving, R.string.team_saved, success = {
                    if (editing == open) closeEdit()
                }, refused = { answer ->
                    errors[key] = Refusal(host.refusal(answer))
                    if (editing == open) editDraft = list?.channel(channel.channelId)?.title ?: channel.title
                })
            }
            is Editing.Reconnect -> {
                val request = TeamChannelActions.changeRequest("reconnect", teamId, "channel_id" to id, "address" to typed)
                act(key, request, R.string.team_saving, R.string.team_saved, success = {
                    if (editing == open) closeEdit()
                })
            }
        }
    }

    private fun closeEdit() {
        editing = null
        editDraft = ""
    }

    // ===== Questions in a row =====

    fun askRemove(channelId: Long) {
        if (list?.channel(channelId) == null) return
        asking = Asking.Remove(channelId)
        editing = null
        errors.remove(key(channelId))
        host.changed()
    }

    fun askRoll(channelId: Long) {
        val channel = list?.channel(channelId) ?: return
        if (!actions(channel).roll) return
        asking = Asking.Roll(channelId)
        editing = null
        errors.remove(key(channelId))
        host.changed()
    }

    fun cancelAsk() {
        asking = null
        host.changed()
    }

    /** The question before a channel goes, worded from the list and the tab's rules before anything changes. */
    fun removeQuestion(
        channel: TeamChannel,
        words: TeamNotifyRules.PlaceWords,
    ): TeamChannelActions.Question? {
        val list = list ?: return null
        return TeamChannelActions.removeQuestion(channel, list, notify.listing?.rules.orEmpty(), words)
    }

    /**
     * Removes a channel (POST /team/channels/remove) once Remove is pressed in its question. The rules that posted there
     * changed, and one that only posted there went with it, so the tab's rules are read again, the banners ask again,
     * and the feeds' notification settings are read again.
     */
    fun remove(channelId: Long) {
        if (asking != Asking.Remove(channelId)) return
        val teamId = host.teamId() ?: return
        val request = TeamChannelActions.changeRequest("remove", teamId, "channel_id" to channelId.toString())
        act(key(channelId), request, R.string.team_channels_removing, R.string.team_rule_removed, success = {
            if (asking == Asking.Remove(channelId)) asking = null
            if (editing?.channelId == channelId) closeEdit()
            tests.remove(channelId)
            if (sheet?.channelId == channelId) sheet = null
            channelsRemoved(teamId)
        })
    }

    // TeamChannelsSource.kt: the answer to a removal carries no notifications_by_feed, though a rule may have gone, so
    // the person's settings by site are read (common/assetmodel.js refresh_feed_notifications).
    private fun channelsRemoved(teamId: Long) {
        notify.load()
        host.rulesChanged()
        scope.launch {
            val answer = host.send(TeamChannelActions.feedNotificationsRequest())
            val map = TeamChannelActions.feedNotifications(answer) ?: return@launch
            if (teamId == host.teamId()) host.takeFeedNotifications(map)
        }
    }

    /** Makes a new signing secret (POST /team/channels/roll_secret) once its question is answered, shown once. */
    fun roll(channelId: Long) {
        if (asking != Asking.Roll(channelId)) return
        val teamId = host.teamId() ?: return
        val request = TeamChannelActions.changeRequest("roll_secret", teamId, "channel_id" to channelId.toString())
        act(key(channelId), request, R.string.team_saving, R.string.team_channels_secret_made, success = { answer ->
            if (asking == Asking.Roll(channelId)) asking = null
            val secret = TeamChannelActions.secret(answer)
            if (secret != null && tabOpen) {
                val name = list?.channel(channelId)?.title.orEmpty()
                openSheet(Sheet.Secret(ChannelSecret(channelId, name, secret, rolled = true)))
            }
        })
    }

    fun tryAgain(channelId: Long) {
        val teamId = host.teamId() ?: return
        val channel = list?.channel(channelId) ?: return
        val actions = actions(channel)
        if (!actions.tryAgain || actions.blocked) return
        val request = TeamChannelActions.changeRequest("try_again", teamId, "channel_id" to channelId.toString())
        act(key(channelId), request, R.string.team_saving, R.string.team_channels_back_on, success = {})
    }

    // ===== A test post =====

    /**
     * Sends a test post (POST /team/channels/test). It is posted a moment after the answer, so the list is read again
     * until the channel's last post is that test. Too soon says when to try again.
     */
    fun sendTest(channelId: Long) {
        val teamId = host.teamId() ?: return
        val channel = list?.channel(channelId) ?: return
        val actions = actions(channel)
        if (!actions.test || actions.blocked || tests[channelId]?.state == TestState.SENDING) return
        val baseline = channel.lastPost
        val key = key(channelId)
        val request = TeamChannelActions.changeRequest("test", teamId, "channel_id" to channelId.toString())
        act(key, request, R.string.team_channels_sending, R.string.team_channels_test_sent_pill, success = {
            tests[channelId] = TestPost(baseline = baseline)
            checkTests()
            scheduleTests()
        }, refused = { answer ->
            val retry = answer.body?.get("retry_date")?.takeIf { it.isJsonPrimitive }?.asString
            errors[key] = Refusal(host.refusal(answer), retry)
        })
    }

    /** Each test on its way shows once its channel's last post is the test, or stops being read after TEST_READS reads. */
    fun checkTests() {
        val list = list ?: return
        for ((channelId, test) in tests.toMap()) {
            if (test.state != TestState.SENDING) continue
            val channel = list.channel(channelId)
            when {
                channel == null -> tests.remove(channelId)
                TeamChannelActions.testLanded(channel, test.baseline) -> tests[channelId] = test.copy(state = TestState.LANDED)
                !TeamChannelActions.testReadsAgain(test.reads) -> tests[channelId] = test.copy(state = TestState.WAITED)
            }
        }
    }

    // TeamChannelsSource.kt: one read of the list every TEST_POLL_MILLIS serves every test on its way. A read that a
    // change was sent during, or while one is out, isn't drawn.
    private fun scheduleTests() {
        if (reading || tests.values.none { it.state == TestState.SENDING }) return
        val teamId = host.teamId() ?: return
        reading = true
        val generation = readGeneration
        readJob =
            scope.launch {
                delay(TeamChannelActions.TEST_POLL_MILLIS)
                if (generation != readGeneration) return@launch
                val changes = notify.channelChanges
                val answer = host.send(TeamChannelRules.listRequest(teamId))
                if (generation != readGeneration || teamId != host.teamId()) return@launch
                reading = false
                for ((channelId, test) in tests.toMap()) {
                    if (test.state == TestState.SENDING) tests[channelId] = test.copy(reads = test.reads + 1)
                }
                val fresh = TeamChannelList.from(answer)
                val unchanged = changes == notify.channelChanges && notify.channelsOut == 0
                if (fresh != null && unchanged) notify.takeChannels(fresh) else checkTests()
                host.changed()
                scheduleTests()
            }
    }

    /** The Notifications tab shows: a test on its way is read again. */
    fun tabShown() = scheduleTests()

    /** The Notifications tab was left: reading again stops, and the open sheet closes, with any secret it showed. */
    fun tabLeft() {
        readGeneration += 1
        reading = false
        readJob?.cancel()
        readJob = null
        sheet = null
        picker = null
        pickerQuery = ""
        listOf(WEBHOOK, NAME_FIELD, ADDRESS_FIELD, SLACK_PICK).forEach { errors.remove(it) }
        editing = null
        asking = null
    }

    /** The team or the viewer's role changed: everything kept for the team before goes, an install with it. */
    fun teamChanged() {
        tabLeft()
        busy.clear()
        errors.clear()
        tests.clear()
        nameDraft = ""
        addressDraft = ""
        editDraft = ""
        slackInstall = null
        slackVerifier = null
        browserOut = false
        slackLanding = null
    }

    // ===== Which folders post here =====

    /**
     * The folders' chips for a channel, each on as its rule shows it, a change that is out included; null while the
     * team's folders are read.
     */
    fun folderChips(
        channelId: Long,
        top: String,
    ): List<TeamChannelActions.FolderChip>? {
        val listing = host.folders() ?: return null
        return TeamChannelActions.folderChips(listing.folders, channelId, top) { folderId ->
            val place = Place(folderId, title = "")
            val shown = editor.shown(place) ?: return@folderChips null
            shown.channelIds to (editor.savedRule(place)?.trigger ?: shown.trigger)
        }
    }

    /**
     * A folder's chip saves at once through the rule editor (TeamRuleEditorSource.save, remove), so its refusal shows at
     * the chip (row folderRow) and its answer redraws the rules and the feeds' settings as any rule change does.
     */
    fun toggleFolder(
        chip: TeamChannelActions.FolderChip,
        channelId: Long,
    ) {
        if (chip.offRule || editor.isBusy(chip.place)) return
        val row = folderRow(channelId)
        when (val change = TeamChannelActions.folderPostChange(editor.savedRule(chip.place), channelId, !chip.on, list)) {
            FolderChange.None -> return
            is FolderChange.Save -> editor.save(chip.place, change.fields, row)
            FolderChange.Remove -> editor.remove(chip.place, row)
        }
    }

    // ===== Slack =====

    /** Whether "Add to Slack" is offered: while the list says Slack is available, the plan hasn't ended and no 404 came. */
    val slackOffered: Boolean get() = list?.slackAvailable == true && list?.canChange == true && !slackFlowMissing

    /**
     * "Add to Slack", and "Reconnect Slack", which is the same install into a workspace the team has (contract section
     * 10). Step 1 of three: a new verifier, kept here alone, and only its challenge sent, with the build's platform.
     */
    fun addToSlack() {
        val teamId = host.teamId() ?: return
        if (!slackOffered || SLACK in busy) return
        val verifier = TeamSlackRules.makeVerifier(host::randomBytes) ?: return
        installs += 1
        val install = installs
        slackInstall = install
        slackTeam = teamId
        slackVerifier = verifier
        browserOut = false
        slackLanding = null
        busy += SLACK
        host.changed()
        scope.launch {
            val answer = host.send(TeamSlackRules.startRequest(teamId, host.platform(), TeamSlackRules.challenge(verifier)))
            if (slackInstall != install) return@launch
            if (answer.code == null && answer.status == HTTP_NOT_FOUND) {
                slackFlowMissing = true
                if (sheet == Sheet.Add) sheet = Sheet.Webhook
                endInstall(null)
            } else {
                val url = answer.body?.get("url")?.takeIf { answer.code == 1 && it.isJsonPrimitive }?.asString
                when {
                    url == null -> endInstall(Landing(message = host.refusal(answer)))
                    else -> {
                        browserOut = true
                        if (!host.openBrowser(url)) endInstall(Landing(text = R.string.team_channels_slack_closed))
                    }
                }
            }
            host.changed()
        }
    }

    /**
     * Step 2: the browser tab came back on the app's scheme (TeamSlackReturnActivity.kt). Only the tab this source
     * opened last goes on, to the finish at once with a handoff; a reason says why nothing was connected. A return with
     * no install waiting (the app was closed while Slack's page was open, and its verifier with it, or the return was
     * never this app's) connects nothing and says so, and "Add to Slack" is offered again.
     */
    fun slackReturned(result: TeamSlackRules.Return?) {
        val install = slackInstall
        if (install == null) {
            endInstall(Landing(text = R.string.team_channels_slack_closed))
            host.changed()
            return
        }
        if (!browserOut || slackVerifier == null) return
        browserOut = false
        when (result) {
            is TeamSlackRules.Return.Handoff -> finishSlack(install, result.handoff)
            is TeamSlackRules.Return.Reason -> endInstall(Landing(text = TeamSlackRules.reasonSentence(result.reason)))
            null -> endInstall(Landing(text = R.string.team_channels_slack_closed))
        }
        host.changed()
    }

    /**
     * The dialog came to the front again with an install's tab out and no return: the person closed the tab, or the
     * address was no longer good. A return comes before this (onNewIntent before onResume), so it is never mistaken.
     */
    fun resumed() {
        if (slackInstall == null || !browserOut) return
        browserOut = false
        endInstall(Landing(text = R.string.team_channels_slack_closed))
        host.changed()
    }

    // TeamChannelsSource.kt: step 3, the finish with the handoff and the verifier, which is forgotten as it goes, since
    // the install is used up whatever the answer. A refusal's sentence shows as it is; a workspace connected opens the
    // picker on it. It goes for the team the install began on, which a screen made again may not have read yet.
    private fun finishSlack(
        install: Int,
        handoff: String,
    ) {
        val teamId = slackTeam ?: host.teamId()
        val verifier = slackVerifier
        slackVerifier = null
        if (teamId == null || verifier == null) return endInstall(Landing(text = R.string.team_channels_slack_closed))
        notify.channelChangeSent()
        scope.launch {
            val answer = host.send(TeamSlackRules.finishRequest(teamId, handoff, verifier))
            val fresh = TeamChannelList.from(answer)
            notify.channelChangeAnswered(fresh.takeIf { teamId == host.teamId() })
            if (slackInstall != install) return@launch
            val workspaceId = answer.body?.get("workspace_id")?.takeIf { it.isJsonPrimitive && fresh != null }?.asLong
            if (workspaceId == null) {
                endInstall(Landing(message = host.refusal(answer)))
            } else {
                endInstall(null)
                host.showStatus(R.string.team_channels_connected_pill)
                openPicker(workspaceId, teamId)
            }
            host.changed()
        }
    }

    // TeamChannelsSource.kt: the install ended: its verifier is forgotten, and what the group says, if anything.
    private fun endInstall(landing: Landing?) {
        slackVerifier = null
        slackInstall = null
        slackTeam = null
        browserOut = false
        busy -= SLACK
        slackLanding = landing
    }

    // ===== The picker =====

    fun openPicker(
        workspaceId: Long,
        teamId: Long? = host.teamId(),
    ) {
        openSheet(Sheet.Picker(workspaceId))
        pickerQuery = ""
        loadPicker(workspaceId, refresh = false, teamId = teamId)
    }

    /** GET /team/channels/slack/channels, read again from Slack with Refresh the list. */
    fun loadPicker(
        workspaceId: Long,
        refresh: Boolean,
        teamId: Long? = host.teamId(),
    ) {
        teamId ?: return
        picker = (picker?.takeIf { it.workspaceId == workspaceId } ?: Picker(workspaceId)).copy(loading = true, error = null)
        host.changed()
        scope.launch {
            val answer = host.send(TeamSlackRules.pickerRequest(teamId, workspaceId, refresh))
            val open = picker?.takeIf { it.workspaceId == workspaceId && sheet == Sheet.Picker(workspaceId) } ?: return@launch
            val channels = TeamSlackRules.pickerChannels(answer)
            picker =
                if (channels != null) {
                    open.copy(channels = channels, more = TeamSlackRules.pickerMore(answer), loading = false)
                } else {
                    open.copy(loading = false, error = host.refusal(answer))
                }
            host.changed()
        }
    }

    val pickerRows: List<TeamSlackRules.PickerRow> get() = TeamSlackRules.pickerRows(picker?.channels.orEmpty(), pickerQuery)

    /** Picks a Slack channel (POST /team/channels/slack/pick), never one the team has; then "Which folders post here?". */
    fun pick(row: TeamSlackRules.PickerRow) {
        val teamId = host.teamId() ?: return
        val workspaceId = picker?.workspaceId ?: return
        if (row.picked || pickerRows.none { it.slackChannelId == row.slackChannelId && !it.picked }) return
        val request =
            TeamChannelActions.changeRequest(
                "slack/pick",
                teamId,
                "workspace_id" to workspaceId.toString(),
                "slack_channel_id" to row.slackChannelId,
            )
        act(SLACK_PICK, request, R.string.team_saving, R.string.team_channels_connected_pill, success = { answer ->
            val channelId = answer.body?.get("channel_id")?.takeIf { it.isJsonPrimitive }?.asLong ?: return@act
            picker = null
            pickerQuery = ""
            if (tabOpen) openSheet(Sheet.Picked(channelId))
            if (host.folders() == null) host.readFolders()
        })
    }

    // ===== A workspace =====

    fun askDisconnect(workspaceId: Long) {
        if (list?.shownWorkspaces?.none { it.workspaceId == workspaceId } != false) return
        asking = Asking.Disconnect(workspaceId)
        editing = null
        errors.remove(workspaceKey(workspaceId))
        host.changed()
    }

    fun disconnectQuestion(
        workspace: TeamChannelWorkspace,
        words: TeamNotifyRules.PlaceWords,
    ): TeamChannelActions.Question? {
        val list = list ?: return null
        return TeamSlackRules.disconnectQuestion(workspace, list, notify.listing?.rules.orEmpty(), words)
    }

    /**
     * Disconnects a Slack workspace and every channel of it (POST /team/channels/slack/disconnect) once Disconnect is
     * pressed in its question; what follows is a removal's.
     */
    fun disconnect(workspaceId: Long) {
        if (asking != Asking.Disconnect(workspaceId)) return
        val teamId = host.teamId() ?: return
        val gone = list?.shown.orEmpty().filter { it.isSlack && it.workspaceId == workspaceId }.map { it.channelId }.toSet()
        val request = TeamChannelActions.changeRequest("slack/disconnect", teamId, "workspace_id" to workspaceId.toString())
        act(workspaceKey(workspaceId), request, R.string.team_channels_disconnecting, R.string.team_channels_disconnected, success = {
            if (asking == Asking.Disconnect(workspaceId)) asking = null
            gone.forEach { tests.remove(it) }
            val open = sheet
            if (open == Sheet.Picker(workspaceId) || open?.channelId?.let { it in gone } == true) {
                sheet = null
                picker = null
            }
            channelsRemoved(teamId)
        })
    }

    /** "See how a post looks" on a Slack channel's row. */
    fun openPreview(channelId: Long) {
        if (list?.channel(channelId)?.isSlack != true) return
        openSheet(Sheet.Preview(channelId))
    }

    fun post(
        channel: TeamChannel,
        words: TeamNotifyRules.PlaceWords,
    ): TeamSlackRules.Post = TeamSlackRules.post(channel, notify.listing?.rules.orEmpty(), words)

    companion object {
        const val WEBHOOK = "webhook"
        const val NAME_FIELD = "webhook:name"
        const val ADDRESS_FIELD = "webhook:address"
        const val SLACK_PICK = "slack_pick"
        const val SLACK = "slack"

        // TeamChannelsSource.kt: what an older server, without the app's Add to Slack, answers its start with.
        private const val HTTP_NOT_FOUND = 404

        fun key(channelId: Long): String = "channel:$channelId"

        fun workspaceKey(workspaceId: Long): String = "slack:$workspaceId"

        /** The rule editor's row a folder's chip in "Which folders post here?" saves through, so its refusal shows there. */
        fun folderRow(channelId: Long): String = "folders:$channelId"
    }
}

/**
 * TeamChannelsSource.kt: what the Channels group keeps while the screen is made again, as a turn of the device does:
 * the signing secret an open form shows (and the team it was made for), and the Add to Slack under way (its number, its
 * team, its verifier and whether its browser tab is out). Memory alone: TeamChannelsKept holds it, never saved state, a
 * preference or a log. TeamChannelsSource writes it as these change and drops each where it drops it; the dialog
 * finishing for good drops all of it. A process the system ends takes it too: a Slack return then connects nothing.
 */
class TeamChannelsMemory {
    var secret: TeamChannelsSource.ChannelSecret? = null
    var secretTeam: Long? = null
    var installs = 0
    var slackInstall: Int? = null
    var slackTeam: Long? = null
    var slackVerifier: String? = null
    var browserOut = false

    fun clear() {
        secret = null
        secretTeam = null
        slackInstall = null
        slackTeam = null
        slackVerifier = null
        browserOut = false
    }
}

/**
 * TeamChannelsSource.kt: the team dialog's holder of TeamChannelsMemory through a turn of the device, a ViewModel as
 * relevance/RelevanceLearnedHolder.kt is; cleared when the dialog finishes for good.
 */
class TeamChannelsKept : ViewModel() {
    val memory = TeamChannelsMemory()

    override fun onCleared() {
        memory.clear()
    }
}
