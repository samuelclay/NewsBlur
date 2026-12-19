package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonElement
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
    // The team's maximum size, the owner included, which its owner sets on the web; null when the answer has none, so
    // the dialog never shows a size the server didn't send.
    @SerializedName("seat_limit") val seatLimit: Int? = null,
    @SerializedName("seats_used") val seatsUsed: Int = 0,
    // Whether the viewer may change the maximum size: the owner (apps/team/models.py Team.canonical).
    @SerializedName("can_change_seat_limit") val canChangeSeatLimit: Boolean = false,
    // The viewer's role: "owner", "manager" or "member".
    @SerializedName("role") val role: String = "",
    @SerializedName("members") val members: List<TeamPayloadMember> = emptyList(),
    @SerializedName("transfer") val transfer: TeamTransfer? = null,
    // The owner's only (apps/team/client_billing.py owner_billing): managers and members get no billing key.
    @SerializedName("billing") val billing: TeamBilling? = null,
    // The owner's and managers' only.
    @SerializedName("invites") val invites: List<TeamInviteItem>? = null,
    @SerializedName("join_link") val joinLink: TeamJoinLink? = null,
    // Whether members change the team's folders as managers do (apps/team/models.py Team.members_may_edit_folders),
    // null from a server without the setting; and whether the viewer chooses it, the owner and managers.
    @SerializedName("members_edit_folders") val membersEditFolders: Boolean? = null,
    @SerializedName("can_change_members_edit_folders") val canChangeMembersEditFolders: Boolean = false,
    // For the viewer's own seat: the server's sentence when leaving closes an account the team's single sign-on made,
    // else null (always null for the owner). Kept as the element itself, so a value that isn't text never breaks reading
    // the team (TeamDialogRules.leaveClosing).
    @SerializedName("leaving_closes_account") val leavingClosesAccount: JsonElement? = null,
    // The owner's and managers' only: {user_ids, message} naming the teammates whose account a removal closes, since
    // the team's single sign-on made it, else null; and the sentence saying a removal signs the person out everywhere,
    // else null (TeamDialogRules.removeQuestion). Kept as elements, as leaving_closes_account is.
    @SerializedName("removal_closes_account") val removalClosesAccount: JsonElement? = null,
    @SerializedName("removal_signs_out") val removalSignsOut: JsonElement? = null,
    // For the viewer: an object on a team that requires single sign-on now, null on any other (TeamDialogRules.requiresSso).
    // The personal email line reads GET /team/sso/personal_email itself (TeamPersonalEmail.kt), not this.
    @SerializedName("personal_email") val personalEmail: JsonElement? = null,
    // Step 18: team Time off entries and viewer's weekly coverage report setting.
    @SerializedName("time_off") val timeOff: List<TeamTimeOff>? = null,
    @SerializedName("coverage_report") val coverageReport: Boolean? = null,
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

/**
 * The request waiting on the team for a teammate to take it over (Team.transfer_canonical), with what the new owner
 * pays from the day they pay: the team's plan at the rates sold now, in cents, and the server's sentence saying it.
 */
data class TeamTransfer(
    @SerializedName("pending_owner_id") val pendingOwnerId: Long = 0,
    @SerializedName("pending_owner") val pendingOwner: String = "",
    @SerializedName("expire_date") val expireDate: String? = null,
    @SerializedName("is_pending_owner") val isPendingOwner: Boolean = false,
    @SerializedName("plan") val plan: String = "",
    @SerializedName("currency") val currency: String? = null,
    // TeamDialogModels.kt: every amount of money is Long cents, so sums and products over a team of any size the
    // server takes (up to max_seat_limit, 2,147,483,647) never wrap.
    @SerializedName("base_cents") val baseCents: Long? = null,
    @SerializedName("teammate_cents") val teammateCents: Long? = null,
    // The version the take over's checkout on the web agrees to: a number for a paid team, and JSON null for a comp,
    // which has no checkout. Kept as the element itself, so a null the server sent tells apart from a key it left out.
    @SerializedName("rate_version") val rateVersion: JsonElement? = null,
    // The team's maximum size, which taking it over keeps.
    @SerializedName("seat_limit") val seatLimit: Int? = null,
    @SerializedName("message") val message: String? = null,
) {
    /**
     * A comp, as the server says one is (billing-p11 contract, team.transfer): rate_version sent as null, or both
     * prices 0. A price missing from the answer is not a comp: that take over goes to the web, where the server answers.
     */
    val comped: Boolean get() = rateVersion?.isJsonNull == true || (baseCents == 0L && teammateCents == 0L)
}

/** One team plan at a set of rates: its base a month and its amount for each other teammate who reads a story that month. */
data class TeamRate(
    @SerializedName("base_cents") val baseCents: Long? = null,
    @SerializedName("teammate_cents") val teammateCents: Long? = null,
    // The server's sentence saying both: "It's $49 a month, plus $6 for each other teammate who reads a story that month."
    @SerializedName("message") val message: String? = null,
)

/** A rates object (apps/team/client_billing.py rates_canonical): team_rates, billing.rates and billing.offered_rates. */
data class TeamRates(
    // The version a checkout on the web agrees to.
    @SerializedName("version") val version: Int? = null,
    @SerializedName("currency") val currency: String? = null,
    @SerializedName("team") val team: TeamRate? = null,
    @SerializedName("team_enterprise") val teamEnterprise: TeamRate? = null,
) {
    operator fun get(plan: String?): TeamRate? =
        when (plan) {
            TeamPlans.TEAM -> team
            TeamPlans.TEAM_ENTERPRISE -> teamEnterprise
            else -> null
        }

    companion object {
        fun from(element: JsonElement?): TeamRates? =
            try {
                element?.takeIf { it.isJsonObject }?.let { Gson().fromJson(it, TeamRates::class.java) }
            } catch (_: JsonParseException) {
                null
            }
    }
}

/** The newest charge of the subscription billing the team, whose invoice is /profile/invoice/<payment_id>/. */
data class TeamLastPayment(
    @SerializedName("payment_id") val paymentId: Long? = null,
    @SerializedName("date") val date: Long? = null,
    @SerializedName("cents") val cents: Long? = null,
)

/**
 * A teammate other than the owner who read a story in the part of this month the owner pays for, with what they cost
 * if they stay on the team until the month ends.
 */
data class TeamBillingReader(
    @SerializedName("user_id") val userId: Long = 0,
    @SerializedName("username") val username: String = "",
    @SerializedName("first_read_date") val firstReadDate: Long? = null,
    @SerializedName("cents") val cents: Long = 0,
)

/** The bill for last month's teammates. status: "open", "billed", "billed_nothing", "failed" or "waived". */
data class TeamLastMonth(
    @SerializedName("month") val month: String? = null,
    @SerializedName("status") val status: String? = null,
    @SerializedName("teammates") val teammates: Int = 0,
    @SerializedName("teammates_cents") val teammatesCents: Long = 0,
    @SerializedName("billed_cents") val billedCents: Long = 0,
    @SerializedName("billed_date") val billedDate: Long? = null,
    @SerializedName("message") val message: String? = null,
)

/** Who agreed to the rates at checkout, when, and to which plan and maximum size. */
data class TeamAgreed(
    @SerializedName("username") val username: String? = null,
    @SerializedName("date") val date: Long? = null,
    @SerializedName("plan") val plan: String? = null,
    @SerializedName("rate_version") val rateVersion: Int? = null,
    @SerializedName("seat_limit") val seatLimit: Int? = null,
)

/** Newer rates the owner was told of, from the month they start in ("2027-08"), with the server's sentence. */
data class TeamNextRates(
    @SerializedName("month") val month: String? = null,
    @SerializedName("from_month") val fromMonth: Long? = null,
    @SerializedName("message") val message: String? = null,
)

/**
 * The team's billing (apps/team/client_billing.py owner_billing), which only the owner's answers carry. Every time is
 * Unix seconds, shown in the reader's own zone, and every month is "YYYY-MM" on the UTC calendar (TeamMonth).
 */
data class TeamBilling(
    @SerializedName("currency") val currency: String? = null,
    // "stripe", or "comp" for a team NewsBlur gives its plan.
    @SerializedName("provider") val provider: String? = null,
    @SerializedName("comped") val comped: Boolean = false,
    // This month on the UTC calendar.
    @SerializedName("month") val month: String? = null,
    @SerializedName("paid_through") val paidThrough: Long? = null,
    @SerializedName("last_payment") val lastPayment: TeamLastPayment? = null,
    // A switch to a plan of the owner's own, waiting for the end of the period paid for.
    @SerializedName("pending_plan") val pendingPlan: String? = null,
    // Both plans' rates in force for this team this month.
    @SerializedName("rates") val rates: TeamRates? = null,
    @SerializedName("most_a_month_message") val mostAMonthMessage: String? = null,
    @SerializedName("active_teammates") val activeTeammates: List<TeamBillingReader> = emptyList(),
    @SerializedName("teammates_so_far_cents") val teammatesSoFarCents: Long = 0,
    // That sum rounded down to whole dollars: what the 1st's bill charges if nobody leaves.
    @SerializedName("teammates_so_far_rounded_cents") val teammatesSoFarRoundedCents: Long = 0,
    @SerializedName("so_far_message") val soFarMessage: String? = null,
    @SerializedName("last_month") val lastMonth: TeamLastMonth? = null,
    @SerializedName("agreed") val agreed: TeamAgreed? = null,
    @SerializedName("next_rates") val nextRates: TeamNextRates? = null,
) {
    /** NewsBlur gives the team its plan: nothing to pay, and no money to show. */
    val isComp: Boolean get() = comped || provider == TeamPlans.PROVIDER_COMP
}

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
    // Who did it, which tells a teammate from NewsBlur staff or someone who has since left the team.
    @SerializedName("actor_id") val actorId: Long? = null,
    // The last moment the team's AI reorganization this entry logs can be undone, an Activity date (naive UTC), while
    // undoable says it can; given to the owner and managers only (apps/team/views.py activity).
    @SerializedName("undo_until") val undoUntil: String? = null,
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
