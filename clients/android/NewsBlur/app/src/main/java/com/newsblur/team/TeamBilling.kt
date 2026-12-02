package com.newsblur.team

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser

/**
 * TeamBilling.kt: the two team plans, what the team dialog's Billing tab shows each viewer (the web's reader_team.js
 * billing_state and make_billing_tab), and what the premium screen's "For teams" row offers each account (the web's
 * common/team_plans.js card). Both read only what the server sends: GET /team/'s billing for the owner, and the
 * profile's team fields (apps/team/models.py team_plan_fields) for the row, so nothing here costs a request.
 */
object TeamPlans {
    const val TEAM = "team"
    const val TEAM_ENTERPRISE = "team_enterprise"

    // TeamBilling.kt: lowest first, as TEAM_PLANS in apps/team/stripe_billing.py.
    val PLANS = listOf(TEAM, TEAM_ENTERPRISE)

    // TeamBilling.kt: the Google Play products that sell each plan (apps/team/play_billing.py PLAY_TEAM_PRODUCTS).
    val PLAY_PRODUCTS = mapOf(TEAM to "nb.premium.team.79", TEAM_ENTERPRISE to "nb.premium.team.enterprise.129")

    fun planOfProduct(productId: String?): String? = PLAY_PRODUCTS.entries.firstOrNull { it.value == productId }?.key

    const val PROVIDER_COMP = "comp"
    const val PROVIDER_STRIPE = "stripe"
    const val PROVIDER_PAYPAL = "paypal"
    const val PROVIDER_APP_STORE = "app_store"
    const val PROVIDER_PLAY = "play"
    val WEB_PROVIDERS = listOf(PROVIDER_STRIPE, PROVIDER_PAYPAL)

    /** A monthly price as the server writes it, a number or a string, or null for one agreed with NewsBlur. */
    fun price(element: JsonElement?): String? = element?.takeIf { it.isJsonPrimitive }?.asString?.takeIf { it.isNotBlank() }

    /** Whether a hand over's price is nothing to pay: a comp, which is accepted without buying anything. */
    fun costsNothing(price: String?): Boolean = price == null || price.toDoubleOrNull() == 0.0
}

/**
 * The team plan an account is on as its profile tells it (apps/team/models.py team_plan_fields, in the feed list's
 * user_profile and in every purchase's answer). Keys that are missing, from a server without team plans, read as no
 * team. ownedInactivePlan is the plan of a team this account owns whose plan has ended.
 */
data class TeamPlanViewer(
    val teamPlan: String? = null,
    val teamRole: String? = null,
    val billingProvider: String? = null,
    val paidThrough: Long? = null,
    val pendingPlan: String? = null,
    val isPendingOwner: Boolean = false,
    val transferMonthlyPrice: String? = null,
    val ownedInactivePlan: String? = null,
) {
    val onTeam: Boolean get() = teamPlan != null

    val owner: Boolean get() = teamRole == TeamDialogRules.ROLE_OWNER

    fun toJson(): String =
        JsonObject()
            .apply {
                addProperty("team_plan", teamPlan)
                addProperty("team_role", teamRole)
                addProperty("team_billing_provider", billingProvider)
                paidThrough?.let { addProperty("team_paid_through", it) }
                addProperty("team_pending_plan", pendingPlan)
                addProperty("team_is_pending_owner", isPendingOwner)
                addProperty("team_transfer_monthly_price", transferMonthlyPrice)
                addProperty("team_owned_inactive_plan", ownedInactivePlan)
            }.toString()

    companion object {
        @JvmStatic
        fun from(profile: JsonObject?): TeamPlanViewer {
            if (profile == null) return TeamPlanViewer()

            fun text(key: String): String? =
                profile
                    .get(key)
                    ?.takeIf { it.isJsonPrimitive }
                    ?.asString
                    ?.takeIf { it.isNotBlank() }

            return TeamPlanViewer(
                teamPlan = text("team_plan"),
                teamRole = text("team_role"),
                billingProvider = text("team_billing_provider"),
                paidThrough = profile.get("team_paid_through")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong,
                pendingPlan = text("team_pending_plan"),
                isPendingOwner = profile.get("team_is_pending_owner")?.takeIf { it.isJsonPrimitive }?.asBoolean == true,
                transferMonthlyPrice = TeamPlans.price(profile.get("team_transfer_monthly_price")),
                ownedInactivePlan = text("team_owned_inactive_plan"),
            )
        }

        /** The viewer kept with the feed list (PrefsRepo.kt), or no team when nothing was kept. */
        fun parse(stored: String?): TeamPlanViewer =
            try {
                from(stored?.let { JsonParser.parseString(it) as? JsonObject })
            } catch (_: com.google.gson.JsonParseException) {
                TeamPlanViewer()
            }
    }
}

object TeamBillingRules {
    enum class Action {
        // TeamBilling.kt: an ended team's owner pays again, in the premium screen's "For teams" row.
        RENEW,

        // TeamBilling.kt: a plan bought on Google Play is changed and cancelled in Play's subscriptions.
        MANAGE_PLAY,

        // TeamBilling.kt: switching between the two team plans, in the premium screen's "For teams" row.
        CHANGE_PLAN,

        // TeamBilling.kt: a plan paid for on the web is changed on the web, where invoices and the card are too.
        OPEN_WEB,
    }

    /** A switch the owner already made, which takes effect when the paid month ends; endsTeam for a plan of their own. */
    data class Pending(
        val plan: String,
        val endsTeam: Boolean,
    )

    /**
     * The Billing tab for one viewer. owner: the owner, who sees how the plan is paid for and the controls that change
     * it; anyone else sees the plan and who pays for it. provider is "comp" for a comped team. price is the server's
     * monthly price, or null for a plan priced for more than 10 seats.
     */
    data class Tab(
        val owner: Boolean,
        val plan: String,
        val ended: Boolean,
        val ownerName: String?,
        val provider: String? = null,
        val paidThrough: String? = null,
        val price: String? = null,
        val pending: Pending? = null,
        val actions: List<Action> = emptyList(),
    )

    fun tab(team: TeamPayload): Tab {
        val ended = !team.isActive
        val ownerName = team.owner?.username
        val billing = team.billing
        if (team.role != TeamDialogRules.ROLE_OWNER || billing == null) return Tab(false, team.plan, ended, ownerName)
        val provider = if (billing.comped) TeamPlans.PROVIDER_COMP else billing.provider
        val actions =
            when {
                ended -> listOf(Action.RENEW)
                provider in TeamPlans.WEB_PROVIDERS -> listOf(Action.OPEN_WEB)
                provider == TeamPlans.PROVIDER_PLAY -> listOf(Action.MANAGE_PLAY, Action.CHANGE_PLAN)
                else -> emptyList()
            }
        val pending =
            billing.pendingPlan?.takeIf { !ended }?.let { Pending(it, endsTeam = it !in TeamPlans.PLANS) }
        return Tab(
            owner = true,
            plan = team.plan,
            ended = ended,
            ownerName = ownerName,
            provider = provider,
            paidThrough = billing.paidThrough.takeIf { !billing.comped },
            price = billing.monthlyPrice,
            pending = pending,
            actions = actions,
        )
    }
}

object TeamPlanRules {
    enum class Kind {
        // TeamBilling.kt: an account on no team starts one, which makes it the team's owner.
        START,

        // TeamBilling.kt: the owner of a team whose plan ended buys it again, on its plan or on the other one.
        RENEW,
        RENEW_ON,

        // TeamBilling.kt: the teammate the owner asked to take over buys the team's plan, which is how they accept.
        TAKE_OVER,

        // TeamBilling.kt: a comp is taken over in the team dialog, with nothing to buy.
        TAKE_OVER_COMPED,

        // TeamBilling.kt: the owner's team plan.
        CURRENT,

        // TeamBilling.kt: the owner of a team Google Play bills moves it to the other plan in Google Play.
        SWITCH_UP,
        SWITCH_DOWN,

        // TeamBilling.kt: that switch down is already coming.
        SWITCH_SCHEDULED,

        // TeamBilling.kt: the plan is changed in the store that bills it: the App Store, or Google Play under another
        // Google account than the one on this device.
        STORE,

        // TeamBilling.kt: the plan is paid for on the web and changed there.
        WEB,

        // TeamBilling.kt: NewsBlur comps the team and changes its plan.
        COMPED,

        // TeamBilling.kt: a manager's or member's team plan, which the owner manages, and the plan they aren't on.
        TEAMMATE,
        TEAMMATE_OTHER,
    }

    /**
     * One team card for this account. date is the team's paid through date, as a Unix time, and pendingPlan a switch
     * already coming. prorated says buying replaces a plan of the account's own that Google Play bills on this device,
     * which Google prorates.
     */
    data class Card(
        val plan: String,
        val kind: Kind,
        val provider: String? = null,
        val date: Long? = null,
        val pendingPlan: String? = null,
        val prorated: Boolean = false,
    ) {
        /** Whether the card's button buys the plan in Google Play. */
        val buys: Boolean get() = kind in BUYING
    }

    private val BUYING = setOf(Kind.START, Kind.RENEW, Kind.RENEW_ON, Kind.TAKE_OVER, Kind.SWITCH_UP, Kind.SWITCH_DOWN)

    /**
     * What one card offers, the web's team_plans.card for this platform. playTeamHere: this device's Google account
     * holds the Play subscription that bills the owner's team, which a switch replaces. ownPlayPlan: it holds a plan of
     * the account's own that buying a team plan replaces.
     */
    fun card(
        plan: String,
        viewer: TeamPlanViewer,
        playTeamHere: Boolean = false,
        ownPlayPlan: Boolean = false,
    ): Card {
        val teamPlan = viewer.teamPlan
        if (teamPlan == null) {
            val kind =
                when (viewer.ownedInactivePlan) {
                    null -> Kind.START
                    plan -> Kind.RENEW
                    else -> Kind.RENEW_ON
                }
            return Card(plan, kind, prorated = ownPlayPlan)
        }
        if (!viewer.owner) {
            if (viewer.isPendingOwner && plan == teamPlan) {
                return Card(plan, if (TeamPlans.costsNothing(viewer.transferMonthlyPrice)) Kind.TAKE_OVER_COMPED else Kind.TAKE_OVER)
            }
            return Card(plan, if (plan == teamPlan) Kind.TEAMMATE else Kind.TEAMMATE_OTHER)
        }
        val provider = viewer.billingProvider
        val kind =
            when {
                plan == teamPlan -> Kind.CURRENT
                viewer.pendingPlan == plan -> Kind.SWITCH_SCHEDULED
                provider == TeamPlans.PROVIDER_PLAY && playTeamHere ->
                    if (TeamPlans.PLANS.indexOf(plan) > TeamPlans.PLANS.indexOf(teamPlan)) Kind.SWITCH_UP else Kind.SWITCH_DOWN
                provider == TeamPlans.PROVIDER_PLAY || provider == TeamPlans.PROVIDER_APP_STORE -> Kind.STORE
                provider in TeamPlans.WEB_PROVIDERS -> Kind.WEB
                else -> Kind.COMPED
            }
        val pendingPlan = viewer.pendingPlan?.takeIf { kind == Kind.CURRENT && it != plan }
        return Card(plan, kind, provider, viewer.paidThrough, pendingPlan)
    }
}
