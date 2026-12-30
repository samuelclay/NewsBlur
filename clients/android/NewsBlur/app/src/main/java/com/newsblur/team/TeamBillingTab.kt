package com.newsblur.team

import android.content.Context
import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.UIUtils

/**
 * TeamBillingTab.kt: the team dialog's Billing tab (TeamDialogActivity.kt), the web's reader_team.js make_billing_tab,
 * which only the team's owner gets. Every row is read only, drawn from the bill TeamBillingRules.bill worded once for
 * the payload on screen: the plan and its rates this month, the last payment and its invoice, the period paid for, a
 * switch waiting, newer rates told of, who agreed to the rates, this month's teammates who read with what they come
 * to so far, last month's bill, and the team's maximum size with the most a month can cost. Team plans are bought and
 * managed on the web only, so the tab ends in the button that opens them there. A comp shows that it is free and
 * none of the money; a team whose plan ended shows when, and how to bring it back.
 */
class TeamBillingTab(
    private val context: Context,
    private val views: TeamSheetViews,
    private val prefsRepo: PrefsRepo,
) {
    private fun string(id: Int): String = context.getString(id)

    private fun dp(value: Int) = UIUtils.dp2px(context, value)

    fun render(
        content: LinearLayout,
        bill: TeamBill,
    ) {
        val plan = views.group(content, string(R.string.team_billing_plan))
        val planRow = views.row(plan, string(R.string.team_billing_plan))
        planRow.addView(views.text(bill.planLine.title, 15f))
        bill.planLine.detail?.let { planRow.addView(views.secondary(it)) }
        if (bill.ended) {
            val back = views.row(plan, string(R.string.team_billing_bring_back), string(R.string.team_billing_bring_back_hint))
            webButton(context, views, prefsRepo, back, TeamSheetViews.Kind.MAIN)
        }
        bill.lastPayment?.let { payment ->
            val row = views.row(plan, string(R.string.team_billing_last_payment))
            row.addView(views.text(payment.title, 15f))
            bill.invoicePath?.let { path ->
                views.buttons(row, views.button(string(R.string.team_billing_invoice)) { openOnServer(context, prefsRepo, path) })
            }
        }
        bill.paidThrough?.let { views.row(plan, string(R.string.team_billing_paid_through)).addView(views.text(it, 15f)) }
        bill.comingUp?.let { line(views.row(plan, string(R.string.team_billing_coming_up)), it) }
        bill.newRates?.let { line(views.row(plan, string(R.string.team_billing_new_rates)), it) }
        bill.agreed?.let { line(views.row(plan, string(R.string.team_billing_rates_agreed)), it) }

        val month = bill.month
        val lastMonth = bill.lastMonth
        if (month != null || lastMonth != null) {
            val readers = views.group(content, string(R.string.team_billing_readers))
            month?.let { renderMonth(views.row(readers, it.title, string(R.string.team_billing_this_month)), it) }
            lastMonth?.let { line(views.row(readers, bill.lastMonthTitle, string(R.string.team_billing_last_month)), it) }
        }

        bill.maximumSize?.let { size ->
            val group = views.group(content, string(R.string.team_size_title))
            val row = views.row(group, string(R.string.team_size_maximum), string(R.string.team_size_maximum_hint))
            line(row, size)
            bill.mostAMonth?.let { row.addView(views.secondary(it).apply { setPadding(0, dp(4), 0, 0) }) }
        }

        // TeamBillingTab.kt: an ended team's way back is the Bring it back row's button, so it isn't offered twice. The
        // last card has no title, so it keeps the gap a title would leave.
        if (!bill.ended) {
            content.addView(View(context), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(16)))
            webButton(context, views, prefsRepo, views.row(views.group(content, null), null))
        }
    }

    private fun line(
        row: LinearLayout,
        line: TeamBillLine,
    ) {
        row.addView(views.text(line.title, 15f))
        line.detail?.let { row.addView(views.secondary(it)) }
    }

    // TeamBillingTab.kt: the month's sentence in the server's words, then each teammate who read with their first read
    // and what they cost, and the total the 1st's bill charges if nobody leaves.
    private fun renderMonth(
        row: LinearLayout,
        month: TeamBillMonth,
    ) {
        month.sentence?.let { row.addView(views.text(it, 14f).apply { setPadding(0, dp(2), 0, dp(4)) }) }
        month.readers.forEach { row.addView(amountLine(it.name, it.detail, it.amount, bold = false)) }
        month.total?.let { row.addView(amountLine(string(R.string.team_billing_so_far), it.detail, it.title, bold = true)) }
    }

    private fun amountLine(
        name: String,
        detail: String?,
        amount: String?,
        bold: Boolean,
    ): LinearLayout {
        val line =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(0, dp(6), 0, 0)
            }
        val names = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        names.addView(views.text(name, 14f, bold = bold))
        detail?.let { names.addView(views.secondary(it)) }
        line.addView(names, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        amount?.let {
            line.addView(
                views.text(it, 14f, bold = bold).apply { textAlignment = View.TEXT_ALIGNMENT_VIEW_END },
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT),
            )
        }
        return line
    }

    companion object {
        /**
         * Under a row: the line that team plans are managed on the web, and the one button that opens the account's
         * page for them there (team_plans_url): the team dialog's Billing tab for the owner of an active team, the
         * upgrade dialog's "For teams" row for everyone else.
         */
        fun webButton(
            context: Context,
            views: TeamSheetViews,
            prefsRepo: PrefsRepo,
            parent: LinearLayout,
            kind: TeamSheetViews.Kind = TeamSheetViews.Kind.PLAIN,
        ) {
            parent.addView(webLine(context, views))
            views.buttons(parent, openButton(context, views, prefsRepo, kind))
        }

        /** The line that team plans are managed on the web. */
        fun webLine(
            context: Context,
            views: TeamSheetViews,
        ) = views.secondary(context.getString(R.string.team_plans_managed_on_web))

        /** The button that opens the account's page for team plans on the web, for a row of buttons of its own. */
        fun openButton(
            context: Context,
            views: TeamSheetViews,
            prefsRepo: PrefsRepo,
            kind: TeamSheetViews.Kind = TeamSheetViews.Kind.PLAIN,
        ) = views.button(context.getString(R.string.team_plans_open_web), kind) { openTeamPlans(context, prefsRepo) }

        /**
         * The account's page for team plans on the web, from the profile's team_plans_url; a server that sends none
         * gets its own upgrade dialog, where team plans are sold.
         */
        fun openTeamPlans(
            context: Context,
            prefsRepo: PrefsRepo,
        ) {
            val url = prefsRepo.getTeamPlanViewer().plansUrl ?: APIConstants.buildUrl("/?next=premium")
            UIUtils.handleUri(context, prefsRepo, Uri.parse(url))
        }

        /** A page of the app's own server, such as a payment's invoice. */
        fun openOnServer(
            context: Context,
            prefsRepo: PrefsRepo,
            path: String,
        ) {
            UIUtils.handleUri(context, prefsRepo, Uri.parse(APIConstants.buildUrl(path)))
        }
    }
}
