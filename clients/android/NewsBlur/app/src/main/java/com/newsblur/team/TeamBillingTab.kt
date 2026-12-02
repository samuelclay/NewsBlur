package com.newsblur.team

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.LinearLayout
import com.newsblur.R
import com.newsblur.activity.SubscriptionActivity
import com.newsblur.network.APIConstants
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.UIUtils

/**
 * TeamBillingTab.kt: the team dialog's Billing tab (TeamDialogActivity.kt), the web's reader_team.js
 * make_billing_tab, drawn from GET /team/ (TeamBillingRules.tab). The owner sees the plan, how it is paid for and
 * where that is changed: a plan bought on Google Play in Play's subscriptions, with the switch between the two team
 * plans in the premium screen's "For teams" row; one paid for on the web on the web; one bought in the App Store there.
 * An ended team is brought back from the premium screen. Everyone else sees the plan and who pays for it, with nothing
 * to press.
 */
class TeamBillingTab(
    private val context: Context,
    private val views: TeamSheetViews,
    private val prefsRepo: PrefsRepo,
) {
    private fun string(
        id: Int,
        vararg args: Any,
    ): String = context.getString(id, *args)

    private fun planName(plan: String): String = string(TeamDialogRules.planName(plan))

    private fun day(value: String?): String? = TeamDialogRules.parseDate(value)?.let { views.day(it) }

    fun render(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val tab = TeamBillingRules.tab(team)
        val group = views.group(content, string(R.string.team_billing_plan))
        if (!tab.owner) {
            val owner = tab.ownerName ?: string(R.string.team_owner_fallback)
            val line = if (tab.ended) R.string.team_billing_teammate_ended else R.string.team_billing_teammate
            val row = views.row(group, string(R.string.team_billing_plan))
            row.addView(views.text(planName(tab.plan), 15f))
            row.addView(views.secondary(views.bolded(line, owner to true)))
            return
        }

        val row = views.row(group, string(R.string.team_billing_plan))
        row.addView(views.text(planName(tab.plan), 15f))
        if (tab.ended) {
            row.addView(
                views.secondary(
                    day(tab.paidThrough)?.let { string(R.string.team_billing_ended_on, it) } ?: string(R.string.team_billing_ended),
                ),
            )
            val renew = views.row(group, string(R.string.team_billing_bring_back), string(R.string.team_billing_bring_back_hint))
            views.buttons(renew, views.button(string(R.string.team_billing_renew), TeamSheetViews.Kind.MAIN) { openTeamPlans(context) })
            return
        }
        val price =
            when {
                tab.provider == TeamPlans.PROVIDER_COMP -> string(R.string.team_billing_comped)
                tab.price == null ->
                    context.resources.getQuantityString(
                        R.plurals.team_billing_seats_agreed,
                        team.seatLimit,
                        team.seatLimit,
                    )
                // TeamBillingTab.kt: the server's price is the web's, in dollars; a store bills in the reader's own
                // currency, which Google Play's subscriptions show.
                tab.provider in TeamPlans.WEB_PROVIDERS -> string(R.string.team_billing_price, tab.price)
                else -> null
            }
        price?.let { row.addView(views.secondary(it)) }
        if (tab.provider == TeamPlans.PROVIDER_COMP) return

        val (paidBy, paidHint) =
            when (tab.provider) {
                TeamPlans.PROVIDER_STRIPE -> R.string.team_billing_stripe to R.string.team_billing_web_hint
                TeamPlans.PROVIDER_PAYPAL -> R.string.team_billing_paypal to R.string.team_billing_web_hint
                TeamPlans.PROVIDER_APP_STORE -> R.string.team_billing_app_store to R.string.team_billing_app_store_hint
                TeamPlans.PROVIDER_PLAY -> R.string.team_billing_play to R.string.team_billing_play_hint
                else -> R.string.team_billing_not_billed to null
            }
        val payment = views.row(group, string(R.string.team_billing_payment))
        payment.addView(views.text(string(paidBy), 15f))
        paidHint?.let { payment.addView(views.secondary(string(it))) }
        if (TeamBillingRules.Action.OPEN_WEB in tab.actions) {
            views.buttons(payment, views.button(string(R.string.team_billing_open_web)) { openOnWeb(context, prefsRepo) })
        }
        if (TeamBillingRules.Action.MANAGE_PLAY in tab.actions) {
            views.buttons(
                payment,
                views.button(string(R.string.subscription_manage)) { openPlaySubscriptions(context, prefsRepo, tab.plan) },
            )
        }
        day(tab.paidThrough)?.let { date ->
            views.row(group, string(R.string.team_billing_paid_through)).addView(views.text(date, 15f))
        }
        tab.pending?.let { pending ->
            val coming = views.row(group, string(R.string.team_billing_coming_up))
            val date = day(tab.paidThrough)
            if (date != null) coming.addView(views.text(string(R.string.team_billing_moves, planName(pending.plan), date), 15f))
            coming.addView(
                views.secondary(string(if (pending.endsTeam) R.string.team_billing_moves_ends_team else R.string.team_billing_moves_keeps)),
            )
        }
        if (TeamBillingRules.Action.CHANGE_PLAN in tab.actions) {
            val change = views.row(group, string(R.string.team_billing_change_plan), string(R.string.team_billing_change_plan_hint))
            views.buttons(change, views.button(string(R.string.team_billing_change_plan)) { openTeamPlans(context) })
        }
    }

    companion object {
        // TeamBillingTab.kt: the premium screen opens on its "For teams" row (SubscriptionActivity.kt).
        const val EXTRA_TEAM_PLANS = "team_plans"

        /** The premium screen at its "For teams" row; the F-Droid build opens the web's. */
        fun openTeamPlans(context: Context) {
            context.startActivity(Intent(context, SubscriptionActivity::class.java).putExtra(EXTRA_TEAM_PLANS, true))
        }

        /** The web's upgrade dialog on the app's own server, where the "For teams" row leads to the team's billing. */
        fun openOnWeb(
            context: Context,
            prefsRepo: PrefsRepo,
        ) {
            UIUtils.handleUri(context, prefsRepo, Uri.parse(APIConstants.buildUrl("/?next=premium")))
        }

        /** Google Play's subscriptions, at the team plan's own when one is named. */
        fun openPlaySubscriptions(
            context: Context,
            prefsRepo: PrefsRepo,
            plan: String?,
        ) {
            val uri =
                Uri
                    .parse("https://play.google.com/store/account/subscriptions")
                    .buildUpon()
                    .appendQueryParameter("package", context.packageName)
                    .apply { TeamPlans.PLAY_PRODUCTS[plan]?.let { appendQueryParameter("sku", it) } }
                    .build()
            UIUtils.handleUri(context, prefsRepo, uri)
        }
    }
}
