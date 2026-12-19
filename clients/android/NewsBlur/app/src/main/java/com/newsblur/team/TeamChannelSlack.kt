package com.newsblur.team

import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamRequests.Request
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/**
 * TeamChannelSlack.kt: a team's Slack from the Notifications tab, the rules without drawing, as the web
 * (common/team_channels.js) and iOS (clients/ios/Classes/TeamChannelSlack.swift) have them, with the app's own way of
 * connecting (contract section 10, "Add to Slack from an app (C5)"): a new verifier from the system's secure random for
 * each start, kept only in memory; its SHA-256 (the challenge) sent to POST /team/channels/slack/app/start with the
 * build's platform word; the answer's address opened as it is in a Custom Tab; the return on the app's own scheme
 * (<socialCallbackScheme>://team-slack, TeamSlackReturnActivity.kt) read here; and the finish with the verifier. The
 * picker, the disconnect question and how a post looks are the web's. TeamChannelsSource.kt does the sending.
 */
object TeamSlackRules {
    /** The host every Slack install returns to on the app's callback scheme (UsageBilling.callbackScheme). */
    const val CALLBACK_HOST = "team-slack"
    const val START_PATH = "/team/channels/slack/app/start"
    const val FINISH_PATH = "/team/channels/slack/app/finish"
    const val PICKER_PATH = "/team/channels/slack/channels"

    // TeamChannelSlack.kt: the verifier is this many bytes of the system's secure random, 43 characters in base64url.
    private const val VERIFIER_BYTES = 32

    /** Where the browser tab came back to: a handoff to finish with, or a reason nothing was connected. */
    sealed interface Return {
        data class Handoff(
            val handoff: String,
        ) : Return

        data class Reason(
            val reason: String,
        ) : Return
    }

    /** One row of the picker (team_channels.js picker_rows); picked when the team has it already. */
    data class PickerRow(
        val slackChannelId: String,
        val name: String,
        val isPrivate: Boolean,
        val members: Int?,
        val picked: Boolean,
    )

    /** How a story's post looks in Slack: the rule's folder, if the reader gets it, and whether the rule is Focus. */
    data class Post(
        val folder: String?,
        val focus: Boolean,
    )

    /** The system's secure random, count bytes of it. */
    fun secureRandom(count: Int): ByteArray? = ByteArray(count).also { SecureRandom().nextBytes(it) }

    /** Bytes in base64url without padding. */
    fun base64url(bytes: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)

    /** A new verifier for one start: 32 bytes of the system's secure random in base64url, or null when there are none. */
    fun makeVerifier(random: (Int) -> ByteArray?): String? {
        val bytes = random(VERIFIER_BYTES)?.takeIf { it.size == VERIFIER_BYTES } ?: return null
        return base64url(bytes)
    }

    /** The challenge the start sends: the SHA-256 of the verifier's UTF-8 bytes in base64url without padding. */
    fun challenge(verifier: String): String = base64url(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.UTF_8)))

    /** Step 1, the start: the team, the build's platform word and the challenge alone; never the verifier. */
    fun startRequest(
        teamId: Long,
        platform: String,
        challenge: String,
    ) = Request(START_PATH, listOf("team_id" to teamId.toString(), "platform" to platform, "challenge" to challenge), retry = false)

    /** Step 3, the finish, sent once: a second one would find the install used up. */
    fun finishRequest(
        teamId: Long,
        handoff: String,
        verifier: String,
    ) = Request(FINISH_PATH, listOf("team_id" to teamId.toString(), "handoff" to handoff, "verifier" to verifier), retry = false)

    fun pickerRequest(
        teamId: Long,
        workspaceId: Long,
        refresh: Boolean,
    ): Request {
        val params = listOf("team_id" to teamId.toString(), "workspace_id" to workspaceId.toString())
        return Request(PICKER_PATH, if (refresh) params + ("refresh" to "true") else params, post = false)
    }

    /**
     * What the browser tab came back with: exactly one of handoff and reason on <scheme>://team-slack, or null for any
     * other address. scheme is the build's own callback scheme (UsageBilling.callbackScheme).
     */
    fun slackReturn(
        scheme: String?,
        host: String?,
        params: List<Pair<String, String>>,
        ownScheme: String,
    ): Return? {
        if (scheme != ownScheme || host != CALLBACK_HOST) return null
        val handoffs = params.filter { it.first == "handoff" }.map { it.second }
        val reasons = params.filter { it.first == "reason" }.map { it.second }
        return when {
            handoffs.size == 1 && reasons.isEmpty() && handoffs[0].isNotEmpty() -> Return.Handoff(handoffs[0])
            reasons.size == 1 && handoffs.isEmpty() -> Return.Reason(reasons[0])
            else -> null
        }
    }

    /** What the Channels group says when the tab came back with a reason (contract section 10, C5). */
    fun reasonSentence(reason: String): Int =
        when (reason) {
            "cancelled" -> R.string.team_channels_slack_cancelled
            "slack_error" -> R.string.team_channels_slack_error
            "slack_unavailable" -> R.string.team_channels_slack_unavailable
            else -> R.string.team_channels_slack_unknown
        }

    /** The picker's channels exactly as Slack listed them, or null for an answer that isn't the list. */
    fun pickerChannels(answer: TeamApi.Answer): List<PickerRow>? {
        if (answer.code != 1) return null
        val channels = answer.body?.get("channels")?.takeIf { it.isJsonArray }?.asJsonArray ?: return null
        return channels.mapNotNull { element ->
            val channel = element.takeIf { it.isJsonObject }?.asJsonObject ?: return@mapNotNull null
            val slackChannelId = channel.text("slack_channel_id")?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
            PickerRow(
                slackChannelId = slackChannelId,
                name = channel.text("name").orEmpty(),
                isPrivate = channel.get("is_private")?.takeIf { it.isJsonPrimitive }?.asBoolean == true,
                members = channel.number("members")?.toInt(),
                picked = channel.number("channel_id") != null,
            )
        }
    }

    /** Whether Slack had more channels than were read (more), so the picker suggests its search. */
    fun pickerMore(answer: TeamApi.Answer): Boolean = answer.body?.get("more")?.takeIf { it.isJsonPrimitive }?.asBoolean == true

    /**
     * The picker's rows (team_channels.js picker_rows): its channels filtered by what the search holds, a part of the
     * name with or without its #, in any case.
     */
    fun pickerRows(
        channels: List<PickerRow>,
        query: String,
    ): List<PickerRow> {
        val wanted = query.trim().lowercase().removePrefix("#")
        if (wanted.isEmpty()) return channels
        return channels.filter { it.name.lowercase().removePrefix("#").contains(wanted) }
    }

    /**
     * The question before a Slack workspace is disconnected (team_channels.js disconnect_question): "Disconnect the
     * Harbor Dispatch Slack? Its 2 channels stop getting posts: #courts-alerts (Courts, Transit) and #transit-desk
     * (Transit). Transit's rule only posted to Slack, so it goes too. Anyone on the team can add it again."
     */
    fun disconnectQuestion(
        workspace: TeamChannelWorkspace,
        list: TeamChannelList,
        rules: List<NotifyRule>,
        words: TeamNotifyRules.PlaceWords,
    ): TeamChannelActions.Question {
        val channels = list.shown.filter { it.isSlack && it.workspaceId == workspace.workspaceId }
        val detail = mutableListOf<Sentence>()
        if (channels.isEmpty()) {
            detail += Sentence(text = R.string.team_channels_disconnect_none)
        } else {
            val each =
                channels.map { channel ->
                    val places = TeamChannelActions.placeNames(channel.rules.orEmpty().map { it.place }, words)
                    val name = Arg.Text(channel.title, bold = false)
                    if (places.count == 0) {
                        name
                    } else {
                        val args = listOf(name, Arg.Joined(places.args, bold = false))
                        Arg.Said(Sentence(text = R.string.team_channels_channel_places, args = args))
                    }
                }
            detail +=
                Sentence(
                    plural = R.plurals.team_channels_disconnect_channels,
                    quantity = channels.size,
                    args = listOf(Arg.Number(channels.size), Arg.Joined(each, bold = false)),
                )
            val gone = TeamChannelActions.rulesGoing(list, channels.map { it.channelId }, rules).map { it.place }
            val going = TeamChannelActions.placeNames(gone, words)
            if (going.count > 0) {
                val args = listOf(Arg.Number(going.count), Arg.Joined(going.args, bold = false))
                detail += Sentence(plural = R.plurals.team_channels_disconnect_going, quantity = going.count, args = args)
            }
        }
        detail += Sentence(text = R.string.team_channels_disconnect_again)
        val name = Arg.Text(workspace.name.orEmpty(), bold = false)
        return TeamChannelActions.Question(
            question = Sentence(text = R.string.team_channels_disconnect_question, args = listOf(name)),
            detail = detail,
            button = Sentence(text = R.string.team_channels_disconnect),
        )
    }

    /**
     * How a story's post looks in Slack (contract section 10, "What a Slack channel is posted"), drawn from example words:
     * the rule's folder of the first place posting there that the reader gets, and why the story is in Focus for a Focus
     * rule.
     */
    fun post(
        channel: TeamChannel,
        rules: List<NotifyRule>,
        words: TeamNotifyRules.PlaceWords,
    ): Post {
        val link = channel.rules.orEmpty().firstOrNull { it.place != null }
        val rule = link?.let { found -> rules.firstOrNull { it.ruleId == found.ruleId } }
        return Post(folder = link?.place?.let { TeamNotifyRules.placeName(it, words) }, focus = rule?.trigger == TeamRuleEditor.FOCUS)
    }

    /** The example text of a post, cut at a word to the first 200 characters, as Slack's post cuts a story's text. */
    fun excerpt(text: String): String {
        if (text.length <= 200) return text
        return text.take(200).replace(Regex("\\s+\\S*$"), "") + "…"
    }

    private fun JsonObject.text(key: String): String? = get(key)?.takeIf { it.isJsonPrimitive }?.asString

    private fun JsonObject.number(key: String): Long? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
}
