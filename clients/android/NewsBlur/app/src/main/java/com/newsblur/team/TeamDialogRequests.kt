package com.newsblur.team

import com.newsblur.team.TeamRequests.Request

/**
 * TeamDialogRequests.kt: what each control of the team dialog and the join screen sends (apps/team/urls.py), as the
 * web's reader_team.js and reader_team_join.js send it. Every change to a team names it, and each answers with the
 * team as it is after (apps/team/views.py _team_response), which the dialog draws from.
 */
object TeamDialogRequests {
    private fun team(team: TeamPayload) = listOf("team_id" to team.id.toString())

    fun load() = Request("/team/", emptyList(), post = false)

    fun rename(
        team: TeamPayload,
        name: String,
    ) = Request("/team/rename", team(team) + ("name" to name.trim()))

    /**
     * Invites by email. The addresses go as typed, commas, spaces or new lines between them, which the server splits
     * (apps/team/views.py _emails_from). Only the owner invites managers; anyone else's invite is a member's.
     * Optional [folderIds] and [groupIds] preselect team folders and groups automatically granted on join (Step 23).
     */
    fun invite(
        team: TeamPayload,
        emails: String,
        role: String,
        folderIds: List<Long> = emptyList(),
        groupIds: List<Long> = emptyList(),
    ): Request {
        val asRole =
            if (TeamDialogRules.sections(team).inviteManagers &&
                role == TeamDialogRules.ROLE_MANAGER
            ) {
                role
            } else {
                TeamDialogRules.ROLE_MEMBER
            }
        val params = mutableListOf<Pair<String, String>>()
        params += team(team)
        params += "emails" to emails.trim()
        params += "role" to asRole
        folderIds.filter { it > 0L }.distinct().sorted().forEach { fid -> params += "folder_ids[]" to fid.toString() }
        groupIds.filter { it > 0L }.distinct().sorted().forEach { gid -> params += "group_ids[]" to gid.toString() }
        return Request("/team/invite", params)
    }

    /** The addresses typed, split as the server splits them, to tell an empty form before it is sent. */
    fun emails(text: String): List<String> = text.split(Regex("[\\s,;]+")).map { it.trim() }.filter { it.isNotEmpty() }

    fun revokeInvite(
        team: TeamPayload,
        invite: TeamInviteItem,
    ) = Request("/team/revoke_invite", team(team) + ("invite_id" to invite.id.toString()))

    /**
     * Makes a join link, which turns any earlier one off on every call (apps/team/models.py Team.create_join_link), so
     * it is sent once and never retried after a lost answer.
     */
    fun makeJoinLink(team: TeamPayload) = Request("/team/join_link", team(team), retry = false)

    fun turnJoinLinkOff(team: TeamPayload) = Request("/team/revoke_join_link", team(team))

    fun changeRole(
        team: TeamPayload,
        member: TeamPayloadMember,
        role: String,
    ) = Request("/team/change_role", team(team) + ("user_id" to member.userId.toString()) + ("role" to role))

    fun remove(
        team: TeamPayload,
        member: TeamPayloadMember,
    ) = Request("/team/remove_member", team(team) + ("user_id" to member.userId.toString()))

    fun leave(team: TeamPayload) = Request("/team/leave", team(team))

    fun handOver(
        team: TeamPayload,
        member: TeamPayloadMember,
    ) = Request("/team/transfer_ownership", team(team) + ("user_id" to member.userId.toString()))

    fun cancelHandOver(team: TeamPayload) = Request("/team/cancel_transfer", team(team))

    fun declineHandOver(team: TeamPayload) = Request("/team/decline_transfer", team(team))

    /** Takes over a comped team (TeamDialogRules.transferAcceptance). */
    fun acceptHandOver(team: TeamPayload) = Request("/team/accept_transfer", team(team))

    /** A page of 50 of the Activity log, from 1 (apps/team/views.py activity). */
    fun activity(
        team: TeamPayload,
        page: Int,
    ) = Request("/team/activity", team(team) + ("page" to page.toString()), post = false)

    /**
     * Undoes the team's AI reorganization an Activity entry logs (POST /team/undo_reorganize), named by the entry's
     * details.reorganization_id, never the entry's own id; null for an entry that names none. Sent once and never
     * retried after a lost answer, as the web sends it: a second send would be refused as already undone.
     */
    fun undoReorganize(
        team: TeamPayload,
        entry: TeamActivityEntry,
    ): Request? =
        TeamActivityText.reorganizationId(entry)?.let { id ->
            Request("/team/undo_reorganize", team(team) + ("reorganization_id" to id.toString()), retry = false)
        }

    fun invitePreview(token: String) = Request("/team/invite_preview", listOf("token" to token), post = false)

    fun acceptInvite(token: String) = Request("/team/accept_invite", listOf("token" to token))
}
