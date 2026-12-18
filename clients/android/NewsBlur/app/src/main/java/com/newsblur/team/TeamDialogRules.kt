package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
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

    /** Width breakpoint (dp) where the Team dialog switches from a slide-over drawer to a permanent left sidebar. */
    const val SIDEBAR_WIDE_DP = 680

    private const val LEGACY_ADMIN_SECURITY_TAB = "ADMIN_SECURITY"

    /** One grouped section of the Team dialog's sidebar/drawer and the tabs currently visible in it. */
    data class TabGroup(
        val section: TeamDialogActivity.Section,
        val tabs: List<TeamDialogActivity.Tab>,
    )

    fun usePermanentSidebar(screenWidthDp: Int): Boolean = screenWidthDp >= SIDEBAR_WIDE_DP

    /**
     * Parses an intent extra or saved tab name into one of the 13 first-class Team dialog tabs.
     * Case-insensitive and backwards-compatible with the legacy combined "admin_security" name,
     * which maps to Groups & Workspaces.
     */
    fun parseTab(raw: String?): TeamDialogActivity.Tab {
        val normalized = raw?.trim()?.uppercase(Locale.US)?.takeIf { it.isNotEmpty() } ?: return TeamDialogActivity.Tab.MEMBERS
        if (normalized == LEGACY_ADMIN_SECURITY_TAB) return TeamDialogActivity.Tab.GROUPS
        return TeamDialogActivity.Tab.entries.firstOrNull { it.name == normalized } ?: TeamDialogActivity.Tab.MEMBERS
    }

    /** The 4 grouped sidebar sections in order, keeping only tabs visible for this team. */
    fun navSections(team: TeamPayload): List<TabGroup> =
        TeamDialogActivity.Section.entries.mapNotNull { section ->
            val shown = TeamDialogActivity.Tab.entries.filter { it.section == section && tabShown(it.name, team) }
            shown.takeIf { it.isNotEmpty() }?.let { TabGroup(section, it) }
        }

    /** Which parts of the dialog the viewer gets (reader_team.js team_sections). */
    data class Sections(
        val rename: Boolean,
        val invite: Boolean,
        val inviteManagers: Boolean,
        val handOver: Boolean,
        val leave: Boolean,
        val fullActivity: Boolean,
    )

    fun sections(team: TeamPayload): Sections {
        val owner = team.role == ROLE_OWNER
        return Sections(
            rename = true,
            // TeamDialogRules.kt: flat-team principle — every active teammate invites, renames, manages folders/security/billing.
            invite = team.isActive,
            inviteManagers = false,
            handOver = owner,
            leave = !owner,
            fullActivity = true,
        )
    }

    /**
     * Whether the dialog draws a tab (TeamDialogActivity.Tab, by its name): Billing when the server sends billing
     * (TeamBillingRules.isShown), Security for every signed-in teammate (TeamSecurityRules.visible), every other tab for all.
     */
    fun tabShown(
        tab: String,
        team: TeamPayload,
    ): Boolean =
        when (tab) {
            "BILLING" -> TeamBillingRules.isShown(team)
            "SECURITY" -> TeamSecurityRules.visible(team.role)
            else -> true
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
        // TeamDialogRules.kt: flat-team principle — any active teammate can remove any other non-owner member; no manager role.
        return SeatControls(
            changeRole = false,
            remove = !self && member.role != ROLE_OWNER,
            leave = self && member.role != ROLE_OWNER,
        )
    }

    /** The teammates the owner can hand the team to: everyone but the owner. */
    fun handOverCandidates(team: TeamPayload): List<TeamPayloadMember> = team.members.filter { it.role != ROLE_OWNER }

    /**
     * The server's sentence when leaving closes the viewer's account, which single sign-on made (leaving_closes_account),
     * or null for anything but text with words in it, so the Leave row and its question read as before.
     */
    fun leaveClosing(team: TeamPayload): String? =
        team.leavingClosesAccount
            ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
            ?.asString
            ?.takeIf { it.isNotBlank() }

    /** The Leave question's button: "Leave and close it" when leaving closes the account, else "Leave". */
    @StringRes
    fun leaveButton(team: TeamPayload): Int =
        if (leaveClosing(team) != null) R.string.team_leave_close_button else R.string.team_leave_button

    /**
     * What the question before removing one teammate says (reader_team.js remove_confirmation): the question, a string
     * resource taking the teammate's name, then the server's sentences that follow it, each on its own line, as sent.
     */
    data class RemoveQuestion(
        @StringRes val question: Int,
        val sentences: List<String>,
    )

    /**
     * Removing a teammate whose account the team's single sign-on made closes it (removal_closes_account, owner and
     * managers only), so the question leaves out their plan and the server's closing sentence follows it. On a team where
     * a removal signs the person out (removal_signs_out), that sentence comes last, for every teammate. A team answer
     * without these keys, with null, or with values of another shape reads as one where a removal does neither.
     */
    fun removeQuestion(
        team: TeamPayload,
        member: TeamPayloadMember,
    ): RemoveQuestion {
        val closing = team.removalClosesAccount?.takeIf { it.isJsonObject }?.asJsonObject
        val message = closing?.get("message")?.let(::sentence)
        val userIds =
            (closing?.get("user_ids") as? JsonArray)
                ?.mapNotNull { id -> id.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }
                .orEmpty()
        val closes = message?.takeIf { member.userId in userIds }
        val signsOut = team.removalSignsOut?.let(::sentence)
        return RemoveQuestion(
            question = if (closes != null) R.string.team_remove_question_closes else R.string.team_remove_question,
            sentences = listOfNotNull(closes, signsOut),
        )
    }

    /** A sentence the server sends, or null for anything but text with words in it. */
    private fun sentence(value: JsonElement): String? =
        value
            .takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
            ?.asString
            ?.takeIf { it.isNotBlank() }

    /**
     * Whether the team requires single sign-on now, as the web tells it (common/team_security.js requires_sso): GET /team/
     * sends the viewer's personal_email as an object on such a team, and null on any other.
     */
    fun requiresSso(team: TeamPayload): Boolean = team.personalEmail?.isJsonObject == true

    /**
     * What a member of a team that requires single sign-on reads under the team's name (reader_team.js sso_member_line),
     * or null: the owner and managers have the Security tab, which says more.
     */
    @StringRes
    fun ssoMemberLine(team: TeamPayload): Int? =
        if (team.role == ROLE_MEMBER && requiresSso(team)) R.string.team_sso_member_line else null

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
        return when {
            billing?.isComp == true -> R.string.team_hand_over_note_comp
            billing?.provider == TeamPlans.PROVIDER_STRIPE -> R.string.team_hand_over_note_stripe
            else -> R.string.team_hand_over_note
        }
    }

    /**
     * What the teammate asked to take the team over can do: a comp is accepted in the app with nothing to pay
     * (apps/team/views.py accept_transfer, which takes only a comp); a team that is paid for is taken over by buying
     * its plan, which is done on the web (TeamPlanRules.Kind.TAKE_OVER). A comp is what the server says is one
     * (TeamTransfer.comped), never a price that is missing.
     */
    enum class TransferAcceptance { ACCEPT, ON_WEB }

    fun transferAcceptance(transfer: TeamTransfer): TransferAcceptance =
        if (transfer.comped) TransferAcceptance.ACCEPT else TransferAcceptance.ON_WEB

    /**
     * The most a paid team costs its new owner in a month at the size taking it over keeps: the base and every other
     * place filled by a teammate who reads (the contract's base_cents + (seat_limit - 1) x teammate_cents, as
     * reader_team.js make_transfer_request shows it). Null for a comp, or when the answer lacks a price or the size.
     */
    fun takeOverMostCents(transfer: TeamTransfer): Long? {
        if (transfer.comped) return null
        val base = transfer.baseCents ?: return null
        val teammate = transfer.teammateCents ?: return null
        val size = transfer.seatLimit ?: return null
        // TeamDialogRules.kt: in Long cents, since a size up to max_seat_limit times a rate is far past Int.
        return base + (size - 1).coerceAtLeast(0).toLong() * teammate
    }

    /**
     * What a new join link's answer means (TeamDialogActivity.kt makeJoinLink): made, with the team and its new link;
     * refused, in the server's words; or unknown, when no answer came, since the server may have replaced the link
     * anyway and the team is read again to show the link it has.
     */
    enum class JoinLinkAnswer { MADE, REFUSED, UNKNOWN }

    fun joinLinkAnswer(answer: TeamApi.Answer): JoinLinkAnswer =
        when {
            answer.code == null -> JoinLinkAnswer.UNKNOWN
            answer.ok && TeamPayload.from(answer.body) != null -> JoinLinkAnswer.MADE
            answer.ok -> JoinLinkAnswer.UNKNOWN
            else -> JoinLinkAnswer.REFUSED
        }

    enum class JoinLinkAction { COPY, SHARE, NEW, OFF, MAKE, READ_AGAIN }

    /**
     * The join link row as far as the dialog knows the team's link. unsure: a new link got no answer and the team read
     * after it shows the link the team has now, which is said under it. unread: the team couldn't be read after it
     * either, so the link on screen may be one the server already replaced. The row then offers only to read the team
     * again, and comes back once any answer carrying the team does.
     */
    data class JoinLinkRow(
        val unsure: Boolean = false,
        val unread: Boolean = false,
    ) {
        /** After a new link's answer; teamRead says whether the team was read again after no answer came. */
        fun afterMake(
            answer: JoinLinkAnswer,
            teamRead: Boolean,
        ): JoinLinkRow =
            when (answer) {
                JoinLinkAnswer.MADE -> JoinLinkRow()
                JoinLinkAnswer.REFUSED -> this
                JoinLinkAnswer.UNKNOWN -> if (teamRead) JoinLinkRow(unsure = true) else JoinLinkRow(unread = true)
            }

        /** After any answer that carries the team, which shows the link it has now. */
        fun afterTeamRead(): JoinLinkRow = if (unread) JoinLinkRow(unsure = true) else this

        fun actions(team: TeamPayload): List<JoinLinkAction> =
            when {
                unread -> listOf(JoinLinkAction.READ_AGAIN)
                team.joinLink != null -> listOf(JoinLinkAction.COPY, JoinLinkAction.SHARE, JoinLinkAction.NEW, JoinLinkAction.OFF)
                else -> listOf(JoinLinkAction.MAKE)
            }
    }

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

        /** ssoMessage: accept_invite's sso_message, as sent, when the team requires single sign-on of this joiner. */
        data class Joined(
            val teamName: String?,
            val ssoMessage: String? = null,
        ) : JoinState

        /** The invite's link was made on another server than the app's, so nothing was sent (opening). */
        data class OtherServer(
            val linkServer: String,
            val appServer: String,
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
        if (answer.ok) {
            // TeamDialogRules.kt: a non empty sso_message string is shown as sent; null, empty or absent change nothing.
            val ssoMessage =
                answer.body
                    ?.get("sso_message")
                    ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }
                    ?.asString
                    ?.takeIf { it.isNotBlank() }
            return JoinState.Joined(TeamPayload.from(answer.body)?.name ?: invite?.teamName, ssoMessage)
        }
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

    /**
     * A refusal's text, or null where the server's own message says it (reader_team_join.js refusal_text): a team at
     * its maximum size is one, since its message names the owner who can raise it.
     */
    @StringRes
    fun refusalText(reason: String): Int? =
        when (reason) {
            "invite_not_found" -> R.string.team_join_not_found_text
            "invite_expired" -> R.string.team_join_expired_text
            "invite_revoked" -> R.string.team_join_revoked_text
            "invite_used" -> R.string.team_join_used_text
            "team_inactive" -> R.string.team_join_inactive_text
            "removed_by_team" -> R.string.team_join_removed_text
            else -> null
        }

    /** What a refusal says when the server sent no words of its own: for a full team, the web's sentence for it. */
    @StringRes
    fun refusalFallback(reason: String): Int =
        when (reason) {
            "seat_limit" -> R.string.team_join_full_text
            else -> R.string.team_join_failed_text
        }

    /** The words of a refusal: the app's own for a reason it words, the server's otherwise, then the fallback. */
    fun refusalWords(
        refused: JoinState.Refused,
        string: (Int) -> String,
    ): String = refusalText(refused.reason)?.let(string) ?: refused.message ?: string(refusalFallback(refused.reason))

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

    /** The server an invite link names: its host, lowercased, and its port, the scheme's own when the link names none. */
    data class InviteOrigin(
        val host: String,
        val port: Int,
    ) {
        /** How the screen names it: the host, with the port when it isn't the scheme's own. */
        val name: String get() = if (port == 443 || port == 80) host else "$host:$port"
    }

    /** An invite as pasted or opened: its token, and the server its link names, or null for one that names none. */
    data class InviteLink(
        val token: String,
        val origin: InviteOrigin?,
    )

    /**
     * The invite in what a person pasted or the system opened: an invite link (https://<host>/team/join/<token>,
     * apps/team/models.py TeamInvite.join_url), the web's older /?next=team_join&team_invite=<token>, text without a
     * scheme read as an https link, the app's own newsblur://team/join/<token>, or the token alone. The last two name no
     * server.
     */
    fun inviteLink(text: String?): InviteLink? {
        val trimmed = text?.trim().orEmpty()
        if (trimmed.isEmpty()) return null
        if (TOKEN.matches(trimmed)) return InviteLink(trimmed, null)
        val uri = parse(trimmed) ?: return null
        return when (uri.scheme?.lowercase()) {
            "newsblur" -> if (uri.host == "team") tokenIn(uri, listOf("team"))?.let { InviteLink(it, null) } else null
            "https", "http" -> webLink(uri)
            null -> parse("https://$trimmed")?.let(::webLink)
            else -> null
        }
    }

    private fun webLink(uri: URI): InviteLink? {
        val origin = origin(uri) ?: return null
        return tokenIn(uri, emptyList())?.let { InviteLink(it, origin) }
    }

    /** The invite token alone, for a link that is known to be for this app's server. */
    fun inviteToken(text: String?): String? = inviteLink(text)?.token

    private fun parse(text: String): URI? =
        try {
            URI(text)
        } catch (_: URISyntaxException) {
            null
        }

    private fun origin(uri: URI): InviteOrigin? {
        val host = uri.host?.lowercase()?.takeIf { it.isNotEmpty() } ?: return null
        val port = if (uri.port > 0) uri.port else if (uri.scheme?.lowercase() == "http") 80 else 443
        return InviteOrigin(host, port)
    }

    private fun tokenIn(
        uri: URI,
        before: List<String>,
    ): String? {
        val query =
            uri.rawQuery
                ?.split('&')
                ?.mapNotNull { pair -> pair.split('=', limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] } }
                ?.toMap()
                .orEmpty()
        query["team_invite"]?.takeIf { query["next"] == "team_join" && TOKEN.matches(it) }?.let { return it }
        val parts =
            before +
                uri.path
                    .orEmpty()
                    .split('/')
                    .filter { it.isNotEmpty() }
        val join = parts.indexOf("team")
        if (join < 0 || parts.getOrNull(join + 1) != "join") return null
        return parts.getOrNull(join + 2)?.takeIf { TOKEN.matches(it) }
    }

    /** The server the app uses, as an origin (APIConstants.buildUrl's base: https://newsblur.com or a custom server). */
    fun serverOrigin(server: String?): InviteOrigin? = server?.trim()?.let { parse(it) }?.let { origin(it) }

    // TeamDialogRules.kt: the one pair of names that are the same server, NewsBlur's own. Any other server's host and
    // port must match exactly: www.<host> is a different site on someone else's server.
    private val NEWSBLUR_HOSTS = setOf("newsblur.com", "www.newsblur.com")
    private val SCHEME_PORTS = setOf(80, 443)

    fun sameServer(
        link: InviteOrigin,
        server: InviteOrigin?,
    ): Boolean {
        server ?: return false
        if (link == server) return true
        return link.host in NEWSBLUR_HOSTS && server.host in NEWSBLUR_HOSTS && link.port in SCHEME_PORTS && server.port in SCHEME_PORTS
    }

    /**
     * What opening an invite does. An invite is for the team on the server that made it, so its token goes only to
     * that server: a link naming another server sends nothing and the screen says where it was made. The app's own
     * newsblur:// link and a token alone name no server, so they go to the app's, which joins nothing before Join.
     */
    sealed interface InviteOpening {
        data class Invite(
            val token: String,
        ) : InviteOpening

        data class OtherServer(
            val linkServer: String,
            val appServer: String,
        ) : InviteOpening

        data object NotInvite : InviteOpening
    }

    fun opening(
        link: InviteLink?,
        server: String?,
    ): InviteOpening {
        link ?: return InviteOpening.NotInvite
        val origin = link.origin ?: return InviteOpening.Invite(link.token)
        val app = serverOrigin(server)
        return if (sameServer(origin, app)) {
            InviteOpening.Invite(link.token)
        } else {
            InviteOpening.OtherServer(origin.name, app?.name ?: server.orEmpty())
        }
    }

    /**
     * What an invite link handed to the app does (TeamInviteLinkActivity.kt): open the join screen for someone signed
     * in, which judges its server (opening); wait for the next sign in for anyone else, with nothing of the app's
     * settings touched; and open the app as usual for a link that isn't an invite.
     */
    enum class Arrival { OPEN, WAIT_FOR_SIGN_IN, IGNORE }

    fun arrival(
        signedIn: Boolean,
        link: InviteLink?,
    ): Arrival =
        when {
            link == null -> Arrival.IGNORE
            signedIn -> Arrival.OPEN
            else -> Arrival.WAIT_FOR_SIGN_IN
        }

    // TeamDialogRules.kt: a token as TeamInvite makes them (secrets.token_urlsafe), letters, digits, "-" and "_".
    private val TOKEN = Regex("[A-Za-z0-9_-]{8,128}")
}
