package com.newsblur.team

import com.google.gson.JsonElement
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.team.TeamRequests.Request

/**
 * TeamChannels.kt: a team's channels (a webhook, or a Slack channel of a Slack workspace the team connected) as the
 * team dialog's Notifications tab shows them, and what a rule's "Also post to" sends: the web's rules
 * (media/js/newsblur/common/team_channels.js) and iOS's (clients/ios/Classes/TeamChannels.swift) without any drawing.
 * The list is GET /team/channels (contract section 10), read with the tab (TeamNotifySource.kt); a server with no
 * channel key answers channels_unavailable, and then, as for a 404, any refusal or no answer, the tab draws no Channels
 * group. Connecting, testing, renaming and removing a channel are TeamChannelActions.kt's, and Slack is
 * TeamChannelSlack.kt's. Nothing here reads a webhook's address or its hint, a signing secret or a Slack token. The
 * group is TeamChannelViews.kt.
 */

/** The last post of any kind to a channel: a story, a test, or the line a Slack channel is posted once it is picked. */
data class TeamChannelPost(
    // TeamChannels.kt: "story", "test" or "connected".
    @SerializedName("event") val event: String? = null,
    @SerializedName("outcome") val outcome: String? = null,
    @SerializedName("date") val date: String? = null,
)

/**
 * A rule posting to a channel: its place, or null for a place the reader doesn't get. goesWithChannel: the rule sends
 * to no teammate and posts to no other channel, so removing this channel deletes it.
 */
data class TeamChannelRuleLink(
    @SerializedName("rule_id") val ruleId: Long? = null,
    @SerializedName("place") val place: NotifyPlace? = null,
    @SerializedName("goes_with_channel") val goesWithChannel: Boolean = false,
)

/** One of the team's channels in GET /team/channels. */
data class TeamChannel(
    @SerializedName("channel_id") val channelId: Long = 0,
    // TeamChannels.kt: "slack", "webhook", "discord", "telegram", "google_chat", "pagerduty", "opsgenie", or "email_list".
    @SerializedName("kind") val kind: String? = null,
    @SerializedName("name") val name: String? = null,
    // TeamChannels.kt: "active" or "paused"; any other word is read as active.
    @SerializedName("status") val status: String? = null,
    @SerializedName("paused_reason") val pausedReason: String? = null,
    @SerializedName("paused_date") val pausedDate: String? = null,
    @SerializedName("failures") val failures: Int = 0,
    @SerializedName("failing_since") val failingSince: String? = null,
    @SerializedName("last_post") val lastPost: TeamChannelPost? = null,
    @SerializedName("last_accepted_date") val lastAcceptedDate: String? = null,
    // TeamChannels.kt: null for an account deleted since.
    @SerializedName("connected_by") val connectedBy: NotifyPerson? = null,
    @SerializedName("connected_date") val connectedDate: String? = null,
    @SerializedName("workspace_id") val workspaceId: Long? = null,
    @SerializedName("is_private") val isPrivate: Boolean? = null,
    // Step 19: critical channels (PagerDuty/Opsgenie) bypass quiet hours; email lists require verification; extra_config holds safe provider metadata.
    @SerializedName("is_critical") val isCritical: Boolean = false,
    @SerializedName("verified") val verified: Boolean = true,
    @SerializedName("extra_config") val extraConfig: Map<String, JsonElement>? = null,
    @SerializedName("rules") val rules: List<TeamChannelRuleLink>? = null,
) {
    val isSlack: Boolean get() = kind == "slack"
    val isWebhook: Boolean get() = kind == null || kind == "webhook"
    val isEmailList: Boolean get() = kind == "email_list"
    val isCriticalChannel: Boolean get() = isCritical || TeamAlertRules.isCriticalChannelKind(kind)
    val awaitingVerification: Boolean get() = isEmailList && !verified
    val providerKind: TeamAlertProviderKind? get() = TeamAlertProviderKind.fromWire(kind)
    val paused: Boolean get() = status == "paused"
    val title: String get() = name.orEmpty()

    fun extraString(key: String): String? =
        extraConfig?.get(key)?.takeIf { it.isJsonPrimitive }?.asString?.takeIf { it.isNotEmpty() }

    fun extraBool(key: String): Boolean =
        extraConfig?.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == true
}

/** A Slack workspace the team connected. */
data class TeamChannelWorkspace(
    @SerializedName("workspace_id") val workspaceId: Long = 0,
    @SerializedName("name") val name: String? = null,
    // TeamChannels.kt: "working" or "revoked"; any other word is read as working.
    @SerializedName("status") val status: String? = null,
    @SerializedName("connected_by") val connectedBy: NotifyPerson? = null,
    @SerializedName("connected_date") val connectedDate: String? = null,
    @SerializedName("revoked_date") val revokedDate: String? = null,
) {
    val revoked: Boolean get() = status == "revoked"
}

/** GET /team/channels: the team's channels, oldest first, and its Slack workspaces. */
data class TeamChannelList(
    @SerializedName("channels") val channels: List<TeamChannel>? = null,
    // TeamChannels.kt: false while the team's plan has ended.
    @SerializedName("can_change") val canChange: Boolean = true,
    @SerializedName("workspaces") val workspaces: List<TeamChannelWorkspace>? = null,
    // TeamChannels.kt: false while the server lacks the NewsBlur Slack app's values, or an older server says nothing.
    @SerializedName("slack_available") val slackAvailable: Boolean = false,
) {
    /** The channels drawn, each with an id. */
    val shown: List<TeamChannel> get() = channels.orEmpty().filter { it.channelId > 0 }

    fun channel(channelId: Long): TeamChannel? = shown.firstOrNull { it.channelId == channelId }

    val shownWorkspaces: List<TeamChannelWorkspace> get() = workspaces.orEmpty().filter { it.workspaceId > 0 }

    fun workspace(channel: TeamChannel): TeamChannelWorkspace? =
        if (channel.isSlack) shownWorkspaces.firstOrNull { it.workspaceId == channel.workspaceId } else null

    companion object {
        /** The list, or null for any answer that isn't one: channels_unavailable, not_found, a 404 or no answer. */
        fun from(answer: TeamApi.Answer): TeamChannelList? {
            if (answer.code != 1) return null
            val body = answer.body?.takeIf { it.get("channels")?.isJsonArray == true } ?: return null
            return TeamNotifyJson.read(body, TeamChannelList::class.java)
        }
    }
}

/** A channel's state in words and colour. */
data class TeamChannelState(
    val tone: Tone,
    val lines: List<Sentence>,
)

/** A chip of a rule's "Also post to". */
data class TeamChannelChip(
    val channelId: Long,
    val name: String,
    val isSlack: Boolean,
    val paused: Boolean,
    val on: Boolean,
)

object TeamChannelRules {
    const val PATH = "/team/channels"

    // TeamChannels.kt: a Slack channel's outcomes that pause it at its first refused story post, each worded as its
    // paused reason (contract section 10, last_post).
    private val PAUSED_OUTCOMES = setOf("not_in_channel", "missing", "archived", "restricted", "missing_scope", "revoked")

    fun listRequest(teamId: Long) = Request(PATH, listOf("team_id" to teamId.toString()), post = false)

    private fun plain(value: String) = Arg.Text(value, bold = false)

    // TeamChannels.kt: a moment as the reader says it: the time alone when it is today, where the reader is, else the day.
    private fun moment(
        millis: Long,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
    ): Arg = plain(if (fmt.sameDay(millis, nowMillis)) fmt.time(millis) else fmt.day(millis))

    // ===============
    // = One channel =
    // ===============

    /**
     * Who added a channel, or connected a workspace, and when: "Added by priya on November 28.", with "who has left the
     * team" for someone no longer on it and "a former teammate" for an account deleted since. A Slack workspace says
     * "Connected by". null without a date.
     */
    fun addedSentence(
        person: NotifyPerson?,
        date: String?,
        memberIds: Collection<Long>,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
        connected: Boolean = false,
    ): Sentence? {
        val millis = TeamNotifyRules.parseDate(date) ?: return null
        val today = fmt.sameDay(millis, nowMillis)
        val moment = moment(millis, nowMillis, fmt)
        val username = person?.username?.takeIf { it.isNotBlank() }
        if (username == null) {
            val id =
                when {
                    connected && today -> R.string.team_channels_connected_former_today
                    connected -> R.string.team_channels_connected_former_on
                    today -> R.string.team_channels_added_former_today
                    else -> R.string.team_channels_added_former_on
                }
            return Sentence(text = id, args = listOf(moment))
        }
        val here = person.userId in memberIds
        val id =
            when {
                connected && !here -> if (today) R.string.team_channels_connected_left_today else R.string.team_channels_connected_left_on
                connected -> if (today) R.string.team_channels_connected_today else R.string.team_channels_connected_on
                !here -> if (today) R.string.team_channels_added_left_today else R.string.team_channels_added_left_on
                else -> if (today) R.string.team_channels_added_today else R.string.team_channels_added_on
            }
        return Sentence(text = id, args = listOf(Arg.Text(username), moment))
    }

    /**
     * A Slack workspace's line under its name: who connected it and when, or that Slack removed NewsBlur from it and
     * what mends that (contract section 10, workspaces).
     */
    fun workspaceSentences(
        workspace: TeamChannelWorkspace,
        memberIds: Collection<Long>,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
    ): List<Sentence> {
        if (workspace.revoked) {
            val millis = TeamNotifyRules.parseDate(workspace.revokedDate)
            val removed =
                when {
                    millis == null -> Sentence(text = R.string.team_channels_removed)
                    fmt.sameDay(millis, nowMillis) ->
                        Sentence(text = R.string.team_channels_removed_today, args = listOf(plain(fmt.time(millis))))
                    else -> Sentence(text = R.string.team_channels_removed_on, args = listOf(plain(fmt.day(millis))))
                }
            return listOf(removed, Sentence(text = R.string.team_channels_reconnect_slack))
        }
        return listOfNotNull(addedSentence(workspace.connectedBy, workspace.connectedDate, memberIds, nowMillis, fmt, connected = true))
    }

    /**
     * "Posts from Courts and Transit." under a channel, with how many places posting there the reader doesn't get
     * (contract section 10, rules: a place is null where the asker doesn't get it).
     */
    fun placesSentence(
        channel: TeamChannel,
        words: TeamNotifyRules.PlaceWords,
    ): Sentence {
        val names = mutableListOf<String>()
        var hidden = 0
        for (rule in channel.rules.orEmpty()) {
            val place = rule.place
            if (place == null) {
                hidden += 1
                continue
            }
            val name = TeamNotifyRules.placeName(place, words)
            if (name !in names) names += name
        }
        val notYours = Arg.Plural(R.plurals.team_channels_places_hidden, hidden).takeIf { hidden > 0 }
        val items: List<Arg> = names.map(::plain) + listOfNotNull(notYours)
        if (items.isEmpty()) return Sentence(text = R.string.team_channels_no_folder)
        return Sentence(text = R.string.team_channels_posts_from, args = listOf(Arg.Joined(items, bold = false)))
    }

    /**
     * What a post's outcome means, as a sentence (contract section 10, last_post). An outcome the server adds later
     * reads as the plain sentence at the end rather than its word.
     */
    fun outcomeSentence(
        outcome: String?,
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
    ): Sentence {
        val slack = channel.isSlack
        if (outcome != null && outcome.startsWith("http_") && outcome.length == 8 && outcome.drop(5).all { it in '0'..'9' }) {
            return Sentence(text = R.string.team_channels_outcome_status, args = listOf(plain(outcome.drop(5))))
        }
        val id =
            when (outcome) {
                "accepted" -> if (slack) R.string.team_channels_outcome_accepted_slack else R.string.team_channels_outcome_accepted
                "gone" -> R.string.team_channels_outcome_gone
                "unreachable" -> if (slack) R.string.team_channels_outcome_unreachable_slack else R.string.team_channels_outcome_unreachable
                "redirect" -> R.string.team_channels_outcome_redirect
                "error" -> R.string.team_channels_outcome_error
                "too_large" -> R.string.team_channels_outcome_too_large
                "unreadable" -> if (slack) R.string.team_channels_outcome_unreadable_slack else R.string.team_channels_outcome_unreadable
                "rejected" -> R.string.team_channels_outcome_rejected
                "rate_limited" -> R.string.team_channels_outcome_rate_limited
                "slack_error" -> R.string.team_channels_outcome_slack_error
                "unverified" -> R.string.team_channels_outcome_unverified
                in PAUSED_OUTCOMES -> return pausedSentence(outcome, channel, workspace)
                else -> R.string.team_channels_outcome_unknown
            }
        return Sentence(text = id)
    }

    /**
     * Why a channel is paused and what mends it (contract section 10, paused_reason), with the channel's and the
     * workspace's names. A reason the server adds later reads as the plain sentence at the end.
     */
    fun pausedSentence(
        reason: String?,
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
    ): Sentence {
        val name = plain(channel.title)
        val workspaceName = workspace?.name?.takeIf { it.isNotBlank() }
        return when (reason) {
            "gone" -> Sentence(text = R.string.team_channels_paused_gone)
            "failing" -> Sentence(text = R.string.team_channels_paused_failing)
            "not_in_channel" -> Sentence(text = R.string.team_channels_paused_not_in_channel, args = listOf(name))
            "missing" -> Sentence(text = R.string.team_channels_paused_missing, args = listOf(name))
            "archived" -> Sentence(text = R.string.team_channels_paused_archived, args = listOf(name))
            "restricted" ->
                if (workspaceName != null) {
                    Sentence(text = R.string.team_channels_paused_restricted_workspace, args = listOf(plain(workspaceName), name))
                } else {
                    Sentence(text = R.string.team_channels_paused_restricted, args = listOf(name))
                }
            "missing_scope" -> Sentence(text = R.string.team_channels_paused_missing_scope)
            "revoked" ->
                if (workspaceName != null) {
                    Sentence(text = R.string.team_channels_paused_revoked_workspace, args = listOf(plain(workspaceName)))
                } else {
                    Sentence(text = R.string.team_channels_paused_revoked)
                }
            "unsubscribed" -> Sentence(text = R.string.team_channels_paused_unsubscribed)
            else -> Sentence(text = R.string.team_channels_paused_unknown)
        }
    }

    /**
     * A channel's state in words and colour (team_channels.js channel_state): paused with when and why, red; failing
     * while NewsBlur keeps trying, amber; working with when it last posted, green; nothing posted yet, grey. A last post
     * that didn't go through says what it was and why under the state.
     */
    fun state(
        channel: TeamChannel,
        workspace: TeamChannelWorkspace?,
        nowMillis: Long,
        fmt: TeamNotifyRules.Formats,
    ): TeamChannelState {
        // TeamChannels.kt: a sentence with a moment in it, the time alone when it is today; none without a date.
        fun dated(
            value: String?,
            today: Int,
            day: Int,
            none: Int,
        ): Sentence {
            val millis = TeamNotifyRules.parseDate(value) ?: return Sentence(text = none)
            return if (fmt.sameDay(millis, nowMillis)) {
                Sentence(text = today, args = listOf(plain(fmt.time(millis))))
            } else {
                Sentence(text = day, args = listOf(plain(fmt.day(millis))))
            }
        }
        if (channel.paused) {
            val paused =
                dated(
                    channel.pausedDate,
                    R.string.team_channels_paused_today,
                    R.string.team_channels_paused_on,
                    R.string.team_channels_paused,
                )
            return TeamChannelState(Tone.BAD, listOf(paused, pausedSentence(channel.pausedReason, channel, workspace)))
        }
        val last = channel.lastPost
        val lines = mutableListOf<Sentence>()
        val tone =
            when {
                channel.failures > 0 -> {
                    val since = R.string.team_channels_failing_since
                    lines += dated(channel.failingSince, since, since, R.string.team_channels_failing)
                    Tone.WAIT
                }
                last == null -> return TeamChannelState(Tone.NONE, listOf(Sentence(text = R.string.team_channels_nothing_yet)))
                else -> {
                    lines +=
                        dated(
                            channel.lastAcceptedDate,
                            R.string.team_channels_working_today,
                            R.string.team_channels_working_on,
                            R.string.team_channels_working,
                        )
                    Tone.GOOD
                }
            }
        if (last != null && last.outcome != "accepted") {
            lines += lastPostSentence(last)
            lines += outcomeSentence(last.outcome, channel, workspace)
        }
        return TeamChannelState(tone, lines)
    }

    /** What the last post was, ahead of why it didn't go through. */
    fun lastPostSentence(last: TeamChannelPost): Sentence =
        Sentence(
            text =
                when (last.event) {
                    "test" -> R.string.team_channels_last_test_failed
                    "connected" -> R.string.team_channels_last_connected_failed
                    else -> R.string.team_channels_last_story_failed
                },
        )

    /** The notice over the channels while any is paused, naming them, or null while none is. */
    fun pausedNotice(list: TeamChannelList): Sentence? {
        val names = list.shown.filter { it.paused }.map { it.title }
        if (names.isEmpty()) return null
        val count = names.size
        val args = listOf(Arg.Number(count), Arg.Names(names))
        return Sentence(plural = R.plurals.team_channels_paused_notice, quantity = count, args = args)
    }

    /** The line where the list has no channel: the web's own, or for a team whose plan has ended, a plain one. */
    fun emptyLine(list: TeamChannelList): Int = if (list.canChange) R.string.team_channels_empty else R.string.team_channels_empty_ended

    // =========================
    // = A rule's Also post to =
    // =========================

    /**
     * The chips of a rule's "Also post to" (team_channels.js post_chips): every channel the team has, in the list's
     * order, on when the rule posts there, and after them any channel the rule names that the list doesn't (read from
     * the rule's own channels), so it can still be taken off. With no list, the rule's own channels alone.
     */
    fun postChips(
        channelIds: List<Long>,
        ruleChannels: List<NotifyRuleChannel>,
        list: TeamChannelList?,
    ): List<TeamChannelChip> {
        val chips =
            list?.shown.orEmpty().map { channel ->
                TeamChannelChip(channel.channelId, channel.title, channel.isSlack, channel.paused, channel.channelId in channelIds)
            }.toMutableList()
        for (channel in ruleChannels) {
            if (channel.channelId <= 0 || chips.any { it.channelId == channel.channelId }) continue
            val on = channel.channelId in channelIds
            chips += TeamChannelChip(channel.channelId, channel.name.orEmpty(), channel.kind == "slack", channel.paused, on)
        }
        return chips
    }

    /**
     * What "Also post to" draws: null for no row, while the server has no channels to give and the rule names none;
     * else its chips, none for the line saying no channel is connected yet.
     */
    fun postRow(
        channelIds: List<Long>,
        ruleChannels: List<NotifyRuleChannel>,
        list: TeamChannelList?,
    ): List<TeamChannelChip>? {
        if (list == null && ruleChannels.none { it.channelId > 0 }) return null
        return postChips(channelIds, ruleChannels, list)
    }

    /**
     * The rule's whole channel list after one chip changes (contract section 8: channel_ids is sent as a whole list),
     * in the order the chips show them.
     */
    fun toggledChannelIds(
        channelIds: List<Long>,
        ruleChannels: List<NotifyRuleChannel>,
        list: TeamChannelList?,
        channelId: Long,
    ): List<Long> {
        val ids = if (channelId in channelIds) channelIds - channelId else channelIds + channelId
        val order = postChips(ids, ruleChannels, list).map { it.channelId }
        return order.filter { it in ids } + ids.filter { it !in order }
    }
}
