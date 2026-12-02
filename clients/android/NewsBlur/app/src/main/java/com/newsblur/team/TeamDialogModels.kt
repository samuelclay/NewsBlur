package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.annotations.SerializedName

/**
 * TeamDialogModels.kt: the team as GET /team/ and every team dialog request answer it (apps/team/models.py
 * Team.canonical), the Activity log (apps/team/views.py activity) and an invite as invite_preview tells it. The team
 * dialog (TeamDialogActivity.kt) and the join screen (TeamJoinActivity.kt) draw only from these.
 */
data class TeamPayload(
    @SerializedName("id") val id: Long = 0,
    @SerializedName("name") val name: String = "",
    // The team's name is still its owner's, from the purchase (apps/team/billing.py), until the owner confirms one.
    @SerializedName("name_needs_confirming") val nameNeedsConfirming: Boolean = false,
    @SerializedName("plan") val plan: String = "",
    // "active", or an ended team's status.
    @SerializedName("status") val status: String = "",
    @SerializedName("seat_limit") val seatLimit: Int = 0,
    @SerializedName("seats_used") val seatsUsed: Int = 0,
    // The viewer's role: "owner", "manager" or "member".
    @SerializedName("role") val role: String = "",
    @SerializedName("members") val members: List<TeamPayloadMember> = emptyList(),
    @SerializedName("transfer") val transfer: TeamTransfer? = null,
    // The owner's only: who bills the team.
    @SerializedName("billing") val billing: TeamBilling? = null,
    // The owner's and managers' only.
    @SerializedName("invites") val invites: List<TeamInviteItem>? = null,
    @SerializedName("join_link") val joinLink: TeamJoinLink? = null,
    // Whether members change the team's folders as managers do (apps/team/models.py Team.members_may_edit_folders),
    // null from a server without the setting; and whether the viewer chooses it, the owner and managers.
    @SerializedName("members_edit_folders") val membersEditFolders: Boolean? = null,
    @SerializedName("can_change_members_edit_folders") val canChangeMembersEditFolders: Boolean = false,
) {
    val isActive: Boolean get() = status == "active"

    val owner: TeamPayloadMember? get() = members.firstOrNull { it.role == TeamDialogRules.ROLE_OWNER }

    companion object {
        /** The team in a team request's answer, or null when it has none (a refusal, no team, a broken answer). */
        fun from(body: JsonObject?): TeamPayload? {
            val team = body?.get("team")?.takeIf { it.isJsonObject } ?: return null
            return try {
                Gson().fromJson(team, TeamPayload::class.java)
            } catch (_: JsonParseException) {
                null
            }
        }
    }
}

data class TeamPayloadMember(
    @SerializedName("user_id") val userId: Long = 0,
    @SerializedName("username") val username: String = "",
    @SerializedName("role") val role: String = "",
    @SerializedName("joined_date") val joinedDate: String? = null,
    @SerializedName("photo_url") val photoUrl: String? = null,
)

/** The request waiting on the team for a teammate to take it over (Team.transfer_canonical). */
data class TeamTransfer(
    @SerializedName("pending_owner_id") val pendingOwnerId: Long = 0,
    @SerializedName("pending_owner") val pendingOwner: String = "",
    @SerializedName("expire_date") val expireDate: String? = null,
    @SerializedName("is_pending_owner") val isPendingOwner: Boolean = false,
    @SerializedName("plan") val plan: String = "",
    // 0 for a comped team, which is taken over without paying. A number for a plan billed on the web, a string such as
    // "79.99" for one a store bills, so it is read as text (TeamPlans.costsNothing).
    @SerializedName("monthly_price") val monthlyPrice: String? = null,
)

/** How the owner's team is paid for (apps/team/billing.py billing_canonical), the owner's only. */
data class TeamBilling(
    @SerializedName("provider") val provider: String? = null,
    @SerializedName("comped") val comped: Boolean = false,
    @SerializedName("paid_through") val paidThrough: String? = null,
    // The plan a switch down moves the team to when the paid month ends, a team plan or one of the owner's own.
    @SerializedName("pending_plan") val pendingPlan: String? = null,
    // As TeamTransfer's, and null for a team on more than 10 seats, at a price agreed with NewsBlur.
    @SerializedName("monthly_price") val monthlyPrice: String? = null,
)

data class TeamInviteItem(
    @SerializedName("id") val id: Long = 0,
    @SerializedName("email") val email: String = "",
    @SerializedName("role") val role: String = "",
    @SerializedName("invited_by") val invitedBy: String? = null,
    @SerializedName("expire_date") val expireDate: String? = null,
)

data class TeamJoinLink(
    @SerializedName("url") val url: String = "",
)

/** One entry of the team's Activity log (TeamActivity.canonical), undoable when its undo record lasts. */
data class TeamActivityEntry(
    @SerializedName("id") val id: Long = 0,
    @SerializedName("action") val action: String = "",
    @SerializedName("actor") val actor: String? = null,
    @SerializedName("details") val details: JsonObject? = null,
    @SerializedName("date") val date: String? = null,
    @SerializedName("undoable") val undoable: Boolean? = null,
)

data class TeamActivityPage(
    @SerializedName("activities") val activities: List<TeamActivityEntry> = emptyList(),
    @SerializedName("has_more") val hasMore: Boolean = false,
) {
    companion object {
        fun from(body: JsonObject?): TeamActivityPage? =
            try {
                body?.takeIf { it.get("activities")?.isJsonArray == true }?.let { Gson().fromJson(it, TeamActivityPage::class.java) }
            } catch (_: JsonParseException) {
                null
            }
    }
}

/** What invite_preview says of an invite, and for a signed in viewer where they stand with its team. */
data class TeamInvitePreview(
    @SerializedName("team_name") val teamName: String = "",
    @SerializedName("member_count") val memberCount: Int = 0,
    @SerializedName("inviter") val inviter: String? = null,
    @SerializedName("role") val role: String = "",
    // "email" or "link".
    @SerializedName("kind") val kind: String = "",
    @SerializedName("own_plan") val ownPlan: TeamOwnPlan? = null,
    @SerializedName("sent_to_other_email") val sentToOtherEmail: Boolean = false,
    @SerializedName("relation") val relation: TeamRelation? = null,
) {
    companion object {
        fun from(body: JsonObject?): TeamInvitePreview? {
            val invite = body?.get("invite")?.takeIf { it.isJsonObject } ?: return null
            return try {
                Gson().fromJson(invite, TeamInvitePreview::class.java)
            } catch (_: JsonParseException) {
                null
            }
        }
    }
}

/** What joining does to the plan the person pays for themselves (apps/team/grants.py own_plan_on_join). */
data class TeamOwnPlan(
    @SerializedName("message") val message: String? = null,
    @SerializedName("manage_url") val manageUrl: String? = null,
    @SerializedName("subscription") val subscription: String? = null,
)

/** Where a signed in viewer stands with the invite's team (TeamInvite.relation_of). */
data class TeamRelation(
    // "this_team", "removed", "owns_team", "other_team" or "none".
    @SerializedName("kind") val kind: String = "none",
    @SerializedName("role") val role: String? = null,
    @SerializedName("team_name") val teamName: String? = null,
    @SerializedName("team_active") val teamActive: Boolean? = null,
)
