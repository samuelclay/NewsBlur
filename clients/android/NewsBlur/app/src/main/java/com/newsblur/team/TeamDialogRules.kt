package com.newsblur.team

import androidx.annotation.StringRes
import com.newsblur.R
import java.net.URI
import java.net.URISyntaxException
import java.text.ParseException
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone

/**
 * TeamDialogRules.kt: what the team dialog (TeamDialogActivity.kt) and the join screen (TeamJoinActivity.kt) decide from
 * what the server sends, the rules of the web's reader_team.js (team_sections, seat_controls, hand_over_note) and
 * common/team_join.js (preview_state, accept_state, standing_text), kept apart from the drawing so they can be tested.
 * GET /team/ carries no flags per seat, so what a viewer may do to a seat follows the viewer's role as the server checks
 * it (apps/team/views.py change_role, remove_member, TeamMember.can_remove), as the web's does.
 */
object TeamDialogRules {
    const val ROLE_OWNER = "owner"
    const val ROLE_MANAGER = "manager"
    const val ROLE_MEMBER = "member"

    /** Which parts of the dialog the viewer gets (reader_team.js team_sections). */
    data class Sections(
        val rename: Boolean,
        val invite: Boolean,
        val inviteManagers: Boolean,
        val handOver: Boolean,
        val leave: Boolean,
        val fullActivity: Boolean,
        val moreSeats: Boolean,
    )

    fun sections(team: TeamPayload): Sections {
        val owner = team.role == ROLE_OWNER
        val manager = owner || team.role == ROLE_MANAGER
        return Sections(
            rename = owner,
            // TeamDialogRules.kt: an inactive team takes no invites (apps/team/models.py Team.invite_by_email).
            invite = manager && team.isActive,
            inviteManagers = owner,
            handOver = owner,
            leave = !owner,
            fullActivity = manager,
            moreSeats = manager,
        )
    }

    /** What the viewer can do to one seat (reader_team.js seat_controls). */
    data class SeatControls(
        val changeRole: Boolean,
        val remove: Boolean,
        val leave: Boolean,
    )

    fun seatControls(
        viewerRole: String,
        viewerId: Long?,
        member: TeamPayloadMember,
    ): SeatControls {
        val self = member.userId == viewerId
        val removable =
            !self && member.role != ROLE_OWNER && (viewerRole == ROLE_OWNER || (viewerRole == ROLE_MANAGER && member.role == ROLE_MEMBER))
        return SeatControls(
            changeRole = viewerRole == ROLE_OWNER && member.role != ROLE_OWNER,
            remove = removable,
            leave = self && member.role != ROLE_OWNER,
        )
    }

    /** The teammates the owner can hand the team to: everyone but the owner. */
    fun handOverCandidates(team: TeamPayload): List<TeamPayloadMember> = team.members.filter { it.role != ROLE_OWNER }

    @StringRes
    fun planName(plan: String?): Int =
        when (plan) {
            "premium" -> R.string.team_plan_premium
            "archive" -> R.string.team_plan_archive
            "archive_extra" -> R.string.team_plan_archive_extra
            "pro" -> R.string.team_plan_pro
            "team_enterprise" -> R.string.team_plan_team_enterprise
            else -> R.string.team_plan_team
        }

    @StringRes
    fun roleName(role: String?): Int =
        when (role) {
            ROLE_OWNER -> R.string.team_role_owner
            ROLE_MANAGER -> R.string.team_role_manager
            else -> R.string.team_role_member
        }

    /** What handing the team over means for who pays (reader_team.js hand_over_note), by who bills the team now. */
    @StringRes
    fun handOverNote(team: TeamPayload): Int {
        val billing = team.billing
        val provider = if (billing?.comped == true) "comp" else billing?.provider
        return when (provider) {
            "comp" -> R.string.team_hand_over_note_comp
            "stripe", "paypal" -> R.string.team_hand_over_note_web
            "app_store", "play" -> R.string.team_hand_over_note_store
            else -> R.string.team_hand_over_note
        }
    }

    /**
     * What the teammate asked to take the team over can do here: a comped team is accepted with nothing to pay
     * (apps/team/views.py accept_transfer); a paid one is taken over by buying its plan, which comes to the app with
     * billing, so until then it is accepted on the web and only declined here.
     */
    enum class TransferAcceptance { ACCEPT, ON_THE_WEB }

    fun transferAcceptance(transfer: TeamTransfer): TransferAcceptance =
        if (transfer.monthlyPrice == 0) TransferAcceptance.ACCEPT else TransferAcceptance.ON_THE_WEB

    /** The server's dates are UTC without a zone, "2026-12-11 21:25:54.590255" (utils/json_functions.py). */
    fun parseDate(value: String?): Long? {
        val text = value?.trim()?.takeIf { it.length >= 19 } ?: return null
        val format = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }
        return try {
            format.parse(text.substring(0, 19).replace('T', ' '))?.time
        } catch (_: ParseException) {
            null
        }
    }

    // ===== The join screen =====

    /** The refusals invite_preview and accept_invite can give (common/team_join.js REFUSALS), each with its own screen. */
    val REFUSALS =
        listOf(
            "invite_not_found",
            "invite_expired",
            "invite_revoked",
            "invite_used",
            "team_inactive",
            "seat_limit",
            "removed_by_team",
            "already_member",
            "already_on_team",
        )

    sealed interface JoinState {
        data object Loading : JoinState

        /** The viewer can join. otherEmail: an email invite sent to another address, which still works once. */
        data class Ready(
            val invite: TeamInvitePreview,
            val otherEmail: Boolean,
        ) : JoinState

        data class AlreadyMember(
            val teamName: String?,
            val role: String?,
        ) : JoinState

        /** On another team; teamName is null when only accept_invite said so, with its message. */
        data class OnOtherTeam(
            val teamName: String?,
            val owner: Boolean,
            val teamActive: Boolean,
            val message: String?,
        ) : JoinState

        /** The invite can't be used: one of REFUSALS, or "failed" for no usable answer. */
        data class Refused(
            val reason: String,
            val message: String?,
        ) : JoinState

        data class Joined(
            val teamName: String?,
        ) : JoinState
    }

    /** The screen for what invite_preview answered, for a signed in viewer (team_join.js preview_state). */
    fun previewState(answer: TeamApi.Answer): JoinState {
        val invite = TeamInvitePreview.from(answer.body)
        if (answer.code != 1 || invite == null) return refused(answer)
        val relation = invite.relation ?: TeamRelation()
        return when (relation.kind) {
            "this_team" -> JoinState.AlreadyMember(invite.teamName, relation.role)
            "removed" -> JoinState.Refused("removed_by_team", null)
            "owns_team", "other_team" ->
                JoinState.OnOtherTeam(relation.teamName, relation.kind == "owns_team", relation.teamActive != false, null)
            else -> JoinState.Ready(invite, otherEmail = invite.kind == "email" && invite.sentToOtherEmail)
        }
    }

    /** The screen for what accept_invite answered, from the screen it was pressed on (team_join.js accept_state). */
    fun acceptState(
        answer: TeamApi.Answer,
        previous: JoinState,
    ): JoinState {
        val invite = (previous as? JoinState.Ready)?.invite
        if (answer.ok) return JoinState.Joined(TeamPayload.from(answer.body)?.name ?: invite?.teamName)
        val refused = refused(answer)
        return when (refused.reason) {
            "already_member" -> JoinState.AlreadyMember(invite?.teamName, null)
            "already_on_team" -> JoinState.OnOtherTeam(null, owner = false, teamActive = true, message = refused.message)
            else -> refused
        }
    }

    private fun refused(answer: TeamApi.Answer): JoinState.Refused =
        JoinState.Refused(
            reason = answer.reason?.takeIf { it in REFUSALS } ?: "failed",
            message = answer.message?.takeIf { it.isNotBlank() },
        )

    /** A refusal's title (reader_team_join.js refusal_title). */
    @StringRes
    fun refusalTitle(reason: String): Int =
        when (reason) {
            "invite_not_found" -> R.string.team_join_not_found_title
            "invite_expired" -> R.string.team_join_expired_title
            "invite_revoked" -> R.string.team_join_revoked_title
            "invite_used" -> R.string.team_join_used_title
            "team_inactive" -> R.string.team_join_inactive_title
            "seat_limit" -> R.string.team_join_full_title
            "removed_by_team" -> R.string.team_join_removed_title
            else -> R.string.team_join_failed_title
        }

    /** A refusal's text, or null where the server's own message says it (reader_team_join.js refusal_text). */
    @StringRes
    fun refusalText(reason: String): Int? =
        when (reason) {
            "invite_not_found" -> R.string.team_join_not_found_text
            "invite_expired" -> R.string.team_join_expired_text
            "invite_revoked" -> R.string.team_join_revoked_text
            "invite_used" -> R.string.team_join_used_text
            "team_inactive" -> R.string.team_join_inactive_text
            "seat_limit" -> R.string.team_join_full_text
            "removed_by_team" -> R.string.team_join_removed_text
            else -> null
        }

    /** The title and text for where a viewer stands with a team (team_join.js standing_text), each with %1$s, the team. */
    data class Standing(
        @StringRes val title: Int,
        @StringRes val text: Int,
    )

    fun standing(state: JoinState): Standing? =
        when (state) {
            is JoinState.AlreadyMember ->
                Standing(
                    R.string.team_join_already_title,
                    when (state.role) {
                        ROLE_OWNER -> R.string.team_join_already_owner
                        ROLE_MANAGER -> R.string.team_join_already_manager
                        ROLE_MEMBER -> R.string.team_join_already_member
                        else -> R.string.team_join_already_text
                    },
                )
            is JoinState.OnOtherTeam ->
                when {
                    state.teamName == null -> Standing(R.string.team_join_other_unnamed_title, R.string.team_join_other_unnamed_text)
                    state.owner && state.teamActive -> Standing(R.string.team_join_own_title, R.string.team_join_own_text)
                    state.owner -> Standing(R.string.team_join_own_ended_title, R.string.team_join_own_ended_text)
                    state.teamActive -> Standing(R.string.team_join_other_title, R.string.team_join_other_text)
                    else -> Standing(R.string.team_join_other_ended_title, R.string.team_join_other_ended_text)
                }
            else -> null
        }

    /**
     * The invite token in what a person pasted or the system opened: an invite link of any host
     * (https://www.newsblur.com/team/join/<token>, apps/team/models.py TeamInvite.join_url), the app's own
     * newsblur://team/join/<token>, the web's older /?next=team_join&team_invite=<token>, or the token alone.
     */
    fun inviteToken(text: String?): String? {
        val trimmed = text?.trim().orEmpty()
        if (trimmed.isEmpty()) return null
        if (TOKEN.matches(trimmed)) return trimmed
        val uri =
            try {
                URI(trimmed)
            } catch (_: URISyntaxException) {
                return null
            }
        val query =
            uri.rawQuery
                ?.split('&')
                ?.mapNotNull { pair -> pair.split('=', limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] } }
                ?.toMap()
                .orEmpty()
        query["team_invite"]?.takeIf { query["next"] == "team_join" && TOKEN.matches(it) }?.let { return it }
        val segments =
            uri.path
                .orEmpty()
                .split('/')
                .filter { it.isNotEmpty() }
        val parts = if (uri.scheme == "newsblur" && uri.host == "team") listOf("team") + segments else segments
        val join = parts.indexOf("team")
        if (join < 0 || parts.getOrNull(join + 1) != "join") return null
        return parts.getOrNull(join + 2)?.takeIf { TOKEN.matches(it) }
    }

    // TeamDialogRules.kt: a token as TeamInvite makes them (secrets.token_urlsafe), letters, digits, "-" and "_".
    private val TOKEN = Regex("[A-Za-z0-9_-]{8,128}")
}
