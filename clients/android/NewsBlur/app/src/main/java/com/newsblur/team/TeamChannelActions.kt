package com.newsblur.team

import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamRequests.Request
import com.newsblur.team.TeamRuleEditor.Fields
import com.newsblur.team.TeamRuleEditor.Place

/**
 * TeamChannelActions.kt: what anyone on a team does to the team's channels from the team dialog's Notifications tab,
 * as the web (media/js/newsblur/common/team_channels.js, reader/reader_team.js) and iOS
 * (clients/ios/Classes/TeamChannelActions.swift) do it: which actions a channel's row offers, connecting a webhook with
 * its signing secret shown once, renaming, a new address, a new secret, a test post read again until it shows, trying a
 * paused channel again, removing one with a question naming what stops and what goes, and "Which folders post here?".
 * The rules below have no drawing; TeamChannelsSource.kt sends the requests (contract section 10) and keeps what the
 * Channels group (TeamChannelViews.kt) draws. Slack's own rules are TeamChannelSlack.kt's.
 */
object TeamChannelActions {
    /** A test post is sent a moment after its answer, so the list is read again this often, at most TEST_READS times. */
    const val TEST_POLL_MILLIS = 2_000L
    const val TEST_READS = 15

    /** The person's notification settings by site (apps/notifications/views.py notifications_by_feed). */
    const val FEED_NOTIFICATIONS_PATH = "/notifications/"

    /** Which of a channel's actions show (team_channels.js channel_actions), the same for every teammate. */
    data class ActionSet(
        val test: Boolean = false,
        val tryAgain: Boolean = false,
        val rename: Boolean = false,
        val reconnect: Boolean = false,
        val roll: Boolean = false,
        val chooseFolders: Boolean = false,
        val remove: Boolean = true,
        // TeamChannelActions.kt: a channel of a Slack workspace NewsBlur was removed from; its test post and Try again
        // would be refused, so only Reconnect Slack mends it.
        val blocked: Boolean = false,
    )

    /** What mends a paused channel: the button its row leads with. */
    enum class Mend { TRY_AGAIN, RECONNECT_SLACK }

    /** A rule that goes when channels go, its place null where the reader doesn't get it. */
    data class RuleGoing(
        val ruleId: Long,
        val place: NotifyPlace?,
    )

    /** Places in words for a question: each place's name, then how many the reader doesn't get, and how many in all. */
    data class Places(
        val args: List<Arg>,
        val count: Int,
    )

    /** A question asked in place before something goes: what is asked, what it means, and the button that does it. */
    data class Question(
        val question: Sentence,
        val detail: List<Sentence>,
        val button: Sentence,
    )

    /** The field of the webhook's form a refusal is about. */
    enum class Field { NAME, ADDRESS }

    /** What choosing or clearing a folder in "Which folders post here?" does. */
    sealed interface FolderChange {
        data object None : FolderChange

        data class Save(
            val fields: Fields,
        ) : FolderChange

        data object Remove : FolderChange
    }

    /** A folder's chip in "Which folders post here?": on when its own rule posts there, offRule when that rule is Off. */
    data class FolderChip(
        val folderId: Long,
        val title: String,
        val on: Boolean,
        val offRule: Boolean,
    ) {
        val place: Place get() = Place(folderId, title = title)
    }

    // ===========
    // = Actions =
    // ===========

    /**
     * team_channels.js channel_actions: a webhook is reconnected and has its secret rolled; a Slack channel is mended
     * through its workspace. Try again shows on a paused channel and Send a test post on any other. While the team's
     * plan has ended only Remove.
     */
    fun actions(
        channel: TeamChannel,
        list: TeamChannelList,
    ): ActionSet {
        val canChange = list.canChange
        val webhook = channel.isWebhook
        return ActionSet(
            test = canChange && !channel.paused,
            tryAgain = canChange && channel.paused,
            rename = canChange,
            reconnect = canChange && webhook,
            roll = canChange && webhook,
            chooseFolders = canChange,
            remove = true,
            blocked = canChange && channel.isSlack && list.workspace(channel)?.revoked == true,
        )
    }

    /**
     * team_channels.js mends_with: Reconnect Slack for a Slack channel whose workspace NewsBlur was removed from or that
     * lacks a permission, Try again otherwise.
     */
    fun mends(
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
    ): Mend {
        val slackMend = channel.pausedReason == "revoked" || channel.pausedReason == "missing_scope" || workspace?.revoked == true
        return if (channel.isSlack && slackMend) Mend.RECONNECT_SLACK else Mend.TRY_AGAIN
    }

    // ============
    // = Removing =
    // ============

    /**
     * Whether a rule sends to no teammate, so posting to channels is all it does. An Off rule never is one: it quiets
     * the folders above it (apps/team/channel_edits.py _sends_to_nobody).
     */
    fun sendsToNobody(rule: NotifyRule): Boolean = rule.trigger != TeamRuleEditor.OFF && !rule.phone && !rule.browser && !rule.email

    /**
     * team_channels.js rules_going: each rule the list marks goes_with_channel, and each rule of the tab's listing that
     * posts to these channels, sends to no teammate and posts only to these channels (a rule posting to two channels of
     * one Slack workspace goes when the workspace is disconnected, though neither channel alone takes it).
     */
    fun rulesGoing(
        list: TeamChannelList,
        channelIds: List<Long>,
        rules: List<NotifyRule>,
    ): List<RuleGoing> {
        val going = mutableListOf<RuleGoing>()
        val linked = mutableSetOf<Long>()

        fun add(
            ruleId: Long,
            place: NotifyPlace?,
        ) {
            if (going.none { it.ruleId == ruleId }) going += RuleGoing(ruleId, place)
        }
        for (channelId in channelIds) {
            for (link in list.channel(channelId)?.rules.orEmpty()) {
                val ruleId = link.ruleId ?: continue
                linked += ruleId
                if (link.goesWithChannel) add(ruleId, link.place)
            }
        }
        for (rule in rules) {
            if (rule.ruleId !in linked || !sendsToNobody(rule)) continue
            val ids = rule.channelIds.orEmpty()
            if (ids.isNotEmpty() && ids.all { it in channelIds }) add(rule.ruleId, rule.place)
        }
        return going
    }

    /** Places in words: each by its name once, and those the reader doesn't get counted as one item at the end. */
    fun placeNames(
        places: List<NotifyPlace?>,
        words: TeamNotifyRules.PlaceWords,
    ): Places {
        val names = mutableListOf<String>()
        var hidden = 0
        for (place in places) {
            if (place == null) {
                hidden += 1
                continue
            }
            val name = TeamNotifyRules.placeName(place, words)
            if (name !in names) names += name
        }
        val notYours = Arg.Plural(R.plurals.team_channels_places_hidden, hidden).takeIf { hidden > 0 }
        return Places(names.map { Arg.Text(it, bold = false) } + listOfNotNull(notYours), names.size + hidden)
    }

    /**
     * team_channels.js remove_question, from what the list says before anything changes: "Remove #courts-alerts?
     * Courts and Transit post their stories there, and stop. Transit's rule only posted to #courts-alerts, so it goes
     * too. Anyone on the team can add the channel again."
     */
    fun removeQuestion(
        channel: TeamChannel,
        list: TeamChannelList,
        rules: List<NotifyRule>,
        words: TeamNotifyRules.PlaceWords,
    ): Question {
        val name = Arg.Text(channel.title, bold = false)
        val places = placeNames(channel.rules.orEmpty().map { it.place }, words)
        val detail = mutableListOf<Sentence>()
        detail +=
            if (places.count == 0) {
                Sentence(text = R.string.team_channels_remove_no_folder)
            } else {
                Sentence(
                    plural = R.plurals.team_channels_remove_places,
                    quantity = places.count,
                    args = listOf(Arg.Number(places.count), Arg.Joined(places.args, bold = false)),
                )
            }
        val going = placeNames(rulesGoing(list, listOf(channel.channelId), rules).map { it.place }, words)
        if (going.count > 0) {
            val args = listOf(Arg.Number(going.count), Arg.Joined(going.args, bold = false), name)
            detail += Sentence(plural = R.plurals.team_channels_remove_going, quantity = going.count, args = args)
        }
        detail += Sentence(text = R.string.team_channels_remove_again)
        return Question(
            question = Sentence(text = R.string.team_channels_remove_question, args = listOf(name)),
            detail = detail,
            button = Sentence(text = R.string.team_channels_remove_button, args = listOf(name)),
        )
    }

    /** The question before a webhook gets a new signing secret. */
    fun rollQuestion(channel: TeamChannel): Question =
        Question(
            question = Sentence(text = R.string.team_channels_roll_question, args = listOf(Arg.Text(channel.title, bold = false))),
            detail = listOf(Sentence(text = R.string.team_channels_roll_detail)),
            button = Sentence(text = R.string.team_channels_roll_button),
        )

    // ===============
    // = A test post =
    // ===============

    /**
     * team_channels.js test_landed: a test post shows once the channel's last post is a test, and not the test the list
     * already had when it was sent (baseline), told apart by the server's own dates, so a clock that is off never hides
     * it.
     */
    fun testLanded(
        channel: TeamChannel?,
        baseline: TeamChannelPost?,
    ): Boolean {
        val last = channel?.lastPost?.takeIf { it.event == "test" } ?: return false
        if (baseline == null || baseline.event != "test") return true
        return last.date != baseline.date
    }

    /** Whether a test post still on its way is read again after reads reads of the list. */
    fun testReadsAgain(reads: Int): Boolean = reads < TEST_READS

    /** A test post's outcome once it showed, in words (team_channels.js test_sentences). */
    fun testSentences(
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
    ): List<Sentence> {
        val last = channel.lastPost ?: return emptyList()
        val millis = TeamNotifyRules.parseDate(last.date)
        val sent =
            when {
                millis == null -> Sentence(text = R.string.team_channels_test_sent)
                fmt.sameDay(millis, nowMillis) ->
                    Sentence(text = R.string.team_channels_test_sent_today, args = listOf(Arg.Text(fmt.time(millis), bold = false)))
                else -> Sentence(text = R.string.team_channels_test_sent_on, args = listOf(Arg.Text(fmt.day(millis), bold = false)))
            }
        val outcome =
            when {
                last.outcome != "accepted" -> TeamChannelRules.outcomeSentence(last.outcome, channel, workspace)
                channel.isSlack -> Sentence(text = R.string.team_channels_test_slack_took)
                else -> Sentence(text = R.string.team_channels_outcome_accepted)
            }
        return listOf(sent, outcome)
    }

    // ===================
    // = A webhook's form =
    // ===================

    /**
     * Where a refusal of connecting a webhook shows (team_channels.js refusal_field): under its name, under its address,
     * or, for anything else, under the form's buttons (null).
     */
    fun refusalField(reason: String?): Field? =
        when (reason) {
            "invalid_channel_name" -> Field.NAME
            "invalid_address", "address_newsblur", "address_not_public" -> Field.ADDRESS
            else -> null
        }

    /** The signing secret of a change's answer (a webhook connected, a secret rolled), the only place it ever is. */
    fun secret(answer: TeamApi.Answer): String? {
        if (answer.code != 1) return null
        val value = answer.body?.get("secret")?.takeIf { it.isJsonPrimitive } ?: return null
        return value.asString.takeIf { it.isNotEmpty() }
    }

    // ============================
    // = Which folders post here? =
    // ============================

    /**
     * team_channels.js folder_post_change: a folder whose rule already says so changes nothing; a folder with a rule
     * gains or loses the channel, sending the rule's whole list; a folder with no rule gets an "Every new story" rule
     * that sends to no teammate and only posts there; a rule left sending to no teammate and posting nowhere is removed,
     * as removing the channel would remove it. An Off rule posts nothing, so it is left alone.
     */
    fun folderPostChange(
        rule: NotifyRule?,
        channelId: Long,
        on: Boolean,
        list: TeamChannelList?,
    ): FolderChange {
        if (rule == null) {
            if (!on) return FolderChange.None
            val made = Fields(trigger = TeamRuleEditor.EVERY, phone = false, browser = false, email = false, channelIds = listOf(channelId))
            return FolderChange.Save(made)
        }
        val ids = rule.channelIds.orEmpty()
        if (rule.trigger == TeamRuleEditor.OFF || (channelId in ids) == on) return FolderChange.None
        val after = TeamChannelRules.toggledChannelIds(ids, rule.postsTo, list, channelId)
        if (!on && after.isEmpty() && sendsToNobody(rule)) return FolderChange.Remove
        return FolderChange.Save(Fields(channelIds = after))
    }

    /**
     * team_channels.js folder_chips: each of the team's folders with an id, on when its own rule posts to the channel.
     * ruleOf gives a folder's own rule as the editor shows it (its channels and trigger), a change that is out included.
     */
    fun folderChips(
        folders: List<TeamListedFolder>,
        channelId: Long,
        top: String,
        ruleOf: (Long) -> Pair<List<Long>, String?>?,
    ): List<FolderChip> =
        folders.mapNotNull { folder ->
            val folderId = folder.id ?: return@mapNotNull null
            val rule = ruleOf(folderId)
            val title = if (folder.root || folder.title.isBlank()) top else folder.title
            FolderChip(folderId, title, on = rule?.first?.contains(channelId) == true, offRule = rule?.second == TeamRuleEditor.OFF)
        }

    // ============
    // = Requests =
    // ============

    /**
     * A change to the team's channels (POST /team/channels/<action>). Each is sent once: sent again after a lost
     * answer, a connect would make a second webhook and a test would be refused as too soon.
     */
    fun changeRequest(
        action: String,
        teamId: Long,
        vararg params: Pair<String, String>,
    ) = Request("${TeamChannelRules.PATH}/$action", listOf("team_id" to teamId.toString()) + params, retry = false)

    fun feedNotificationsRequest() = Request(FEED_NOTIFICATIONS_PATH, emptyList(), post = false)

    /** GET /notifications/ answers the settings by site alone, with no code; a refusal carries one. */
    fun feedNotifications(answer: TeamApi.Answer): JsonObject? = answer.body?.takeIf { answer.code == null && !it.has("code") }
}
