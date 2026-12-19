package com.newsblur.subscription

import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import androidx.core.view.isVisible
import com.google.android.material.button.MaterialButton
import com.newsblur.R
import com.newsblur.databinding.ViewSubscriptionFeatureRowBinding
import com.newsblur.databinding.ViewSubscriptionTierBinding
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamBillingTab
import com.newsblur.team.TeamDialogActivity
import com.newsblur.team.TeamDialogRules
import com.newsblur.team.TeamPlanRules
import com.newsblur.team.TeamPlanRules.Kind
import com.newsblur.team.TeamPlanViewer
import com.newsblur.team.TeamPlans
import java.text.DateFormat
import java.util.Date
import kotlin.math.roundToInt

/** TeamPlansSection.kt: the premium screen's colors (SubscriptionActivity.kt), which the team cards wear too. */
data class TeamPlansColors(
    val cardBackground: Int,
    val secondaryBackground: Int,
    val primaryText: Int,
    val secondaryText: Int,
    val border: Int,
)

/**
 * TeamPlansSection.kt: the premium screen's "For teams" row, the web's reader_premium_upgrade.js make_team_row: both
 * team plans on cards like the screen's own, each with its rates from the server (team_rates: the base a month and the
 * amount for each other teammate who reads a story that month) and the web's lists, and on each card what this
 * account has with that plan (TeamPlanRules.card). Team plans are bought and managed on the web only, so nothing is
 * sold here: whoever has something to do with them there (start a team, bring one back, take over one that is paid
 * for, or change a plan Stripe bills) gets the line that team plans are managed on the web and one button that opens
 * team_plans_url in the browser. The Billing, See your team and Accept buttons open the team dialog. A manager or member
 * whose own NewsBlur plan in Google Play still renews is told they can cancel it, since only they can, with the
 * screen's own link to Google Play's subscriptions (openPlaySubscriptions).
 */
class TeamPlansSection(
    private val activity: AppCompatActivity,
    private val container: LinearLayout,
    private val colors: TeamPlansColors,
    private val prefsRepo: PrefsRepo,
    private val openPlaySubscriptions: () -> Unit,
) {
    private val cards = mutableMapOf<String, ViewSubscriptionTierBinding>()

    // TeamPlansSection.kt: whether this Google account's own NewsBlur plan in Google Play renews, once the premium
    // screen has read it (SubscriptionManager.kt activeSubscriptionRenews); null until then, or when Play doesn't say.
    private var ownPlanRenews: Boolean? = null

    /** What Google Play said of the own plan, which can add the note under the row. */
    fun ownPlanRead(renews: Boolean?) {
        if (renews == ownPlanRenews) return
        ownPlanRenews = renews
        if (!activity.isFinishing) render()
    }

    private fun string(
        id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun dp(value: Int): Int = (value * activity.resources.displayMetrics.density).roundToInt()

    private val locale get() = activity.resources.configuration.locales[0]

    /** Draws the row from the account's team plan and the rates as the last feed list gave them. */
    fun render() {
        val viewer = prefsRepo.getTeamPlanViewer()
        container.removeAllViews()
        container.addView(text(string(R.string.team_plans_title), 20f, colors.primaryText, bold = true))
        container.addView(text(string(R.string.team_plans_subtitle), 14f, colors.secondaryText).apply { setPadding(0, dp(4), 0, dp(12)) })
        TeamPlans.PLANS.forEachIndexed { index, plan ->
            val card =
                cards.getOrPut(
                    plan,
                ) { ViewSubscriptionTierBinding.inflate(LayoutInflater.from(activity), container, false).also(::placeDetail) }
            (card.root.parent as? ViewGroup)?.removeView(card.root)
            container.addView(
                card.root,
                LinearLayout
                    .LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    .apply { if (index > 0) topMargin = dp(16) },
            )
            renderCard(card, plan, viewer)
        }
        if (TeamPlanRules.offersWeb(viewer)) renderWeb()
        if (TeamPlanRules.tellsToCancelOwnPlan(viewer, ownPlanRenews)) renderCancelOwnPlan()
    }

    // TeamPlansSection.kt: on a team card the line under "Your team's plan" says how it is paid for, so it sits under
    // that message, before the button, where the screen's own cards put a renewal date after it.
    private fun placeDetail(card: ViewSubscriptionTierBinding) {
        val detail = card.textActiveRenewal
        val parent = detail.parent as ViewGroup
        parent.removeView(detail)
        parent.addView(detail, parent.indexOfChild(card.buttonManageSubscription))
        detail.gravity = Gravity.START
        detail.setPaddingRelative(dp(38), 0, 0, 0)
        (detail.layoutParams as ViewGroup.MarginLayoutParams).topMargin = dp(4)
    }

    private fun renderCard(
        card: ViewSubscriptionTierBinding,
        plan: String,
        viewer: TeamPlanViewer,
    ) {
        val enterprise = plan == TeamPlans.TEAM_ENTERPRISE
        val start = ContextCompat.getColor(activity, if (enterprise) R.color.premium_feature_indigo else R.color.premium_feature_teal)
        val end = ContextCompat.getColor(activity, R.color.premium_feature_blue)
        card.root.setCardBackgroundColor(colors.cardBackground)
        card.root.strokeColor = colors.border
        card.containerHeader.background = gradient(start, end, 0)
        card.imgHeaderIcon.setImageResource(R.drawable.ic_team_people)
        card.imgHeaderIcon.imageTintList = ColorStateList.valueOf(ContextCompat.getColor(activity, R.color.white))
        card.textHeader.text = string(TeamDialogRules.planName(plan))
        card.containerDogImage.isVisible = false
        card.containerStatus.setBackgroundColor(colors.secondaryBackground)
        renderFeatures(card, plan, viewer, start)

        val state = TeamPlanRules.card(plan, viewer)
        card.containerStatus.findViewWithTag<View>(TAG_EXTRA)?.let { card.containerStatus.removeView(it) }
        card.textLoading.isVisible = false
        card.containerPurchase.isVisible = false
        val note = note(state, viewer)
        val status = status(state)
        card.containerActivated.isVisible = status != null
        status?.let { renderStatus(card, it) }
        if (note != null) {
            card.containerStatus.addView(
                text(note, 13f, colors.secondaryText).apply {
                    tag = TAG_EXTRA
                    setPadding(dp(16), dp(12), dp(16), dp(12))
                },
            )
        }
        // TeamPlansSection.kt: a card with nothing to say for this account shows its plan alone.
        card.containerStatus.isVisible = status != null || note != null
    }

    // TeamPlansSection.kt: the plan's rates from the server, then the web's list of what it includes.
    private fun renderFeatures(
        card: ViewSubscriptionTierBinding,
        plan: String,
        viewer: TeamPlanViewer,
        color: Int,
    ) {
        card.containerFeatures.removeAllViews()
        TeamPlanRules.rates(plan, viewer, locale)?.let { (base, teammate) ->
            card.containerFeatures.addView(
                text(string(R.string.subscription_price_monthly, base), 18f, colors.primaryText, bold = true).apply {
                    setPadding(dp(16), dp(14), dp(16), 0)
                },
            )
            card.containerFeatures.addView(
                text(string(R.string.team_plans_teammate_rate, teammate), 13f, colors.secondaryText).apply {
                    setPadding(dp(16), 0, dp(16), dp(2))
                },
            )
        }
        val (includes, features) = FEATURES.getValue(plan)
        card.containerFeatures.addView(
            text(string(includes), 13f, colors.secondaryText).apply { setPadding(dp(16), dp(10), dp(16), dp(4)) },
        )
        features.forEach { feature ->
            val row = ViewSubscriptionFeatureRowBinding.inflate(LayoutInflater.from(activity), card.containerFeatures, false)
            row.textTitle.setText(feature)
            row.textTitle.setTextColor(colors.primaryText)
            row.imgIcon.setImageResource(R.drawable.ic_check)
            row.imgIcon.imageTintList = ColorStateList.valueOf(color)
            row.containerIcon.background =
                GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(ColorUtils.setAlphaComponent(color, 38))
                }
            row.root.setPadding(dp(16), dp(6), dp(16), dp(6))
            card.containerFeatures.addView(row.root)
        }
    }

    // TeamPlansSection.kt: what paying for the plan on the web does, under a card that would have bought it.
    private fun note(
        state: TeamPlanRules.Card,
        viewer: TeamPlanViewer,
    ): String? =
        when (state.kind) {
            Kind.RENEW -> string(R.string.team_plans_renew_note)
            Kind.RENEW_ON -> string(R.string.team_plans_renew_on_note, string(TeamDialogRules.planName(state.plan)))
            Kind.TAKE_OVER ->
                TeamPlanRules.takeOverPrices(viewer, locale)?.let { (base, teammate) ->
                    string(R.string.team_plans_take_over_note, base, teammate)
                }
            else -> null
        }

    private data class Status(
        val message: String,
        val detail: String?,
        val button: String?,
        val tab: TeamDialogActivity.Tab?,
    )

    // TeamPlansSection.kt: what a card that is no purchase says, and where its button goes in the team dialog: Billing
    // is the owner's, and a teammate sees the team, or accepts a comp, in Members.
    private fun status(state: TeamPlanRules.Card): Status? {
        val billing = string(R.string.team_plans_billing)
        return when (state.kind) {
            Kind.CURRENT -> Status(string(R.string.team_plans_yours), currentDetail(state), billing, TeamDialogActivity.Tab.BILLING)
            Kind.OTHER_ON_WEB -> Status(string(R.string.team_plans_web), null, null, null)
            Kind.COMPED -> Status(string(R.string.team_plans_comped), null, billing, TeamDialogActivity.Tab.BILLING)
            Kind.TEAMMATE ->
                Status(
                    string(R.string.team_plans_yours),
                    string(R.string.team_plans_teammate_detail),
                    string(R.string.team_plans_see_team),
                    TeamDialogActivity.Tab.MEMBERS,
                )
            Kind.TEAMMATE_OTHER -> Status(string(R.string.team_plans_teammate_other), null, null, null)
            Kind.TAKE_OVER_COMPED ->
                Status(
                    string(R.string.team_plans_take_over_comped),
                    null,
                    string(R.string.team_plans_accept_in_dialog),
                    TeamDialogActivity.Tab.MEMBERS,
                )
            Kind.START, Kind.RENEW, Kind.RENEW_ON, Kind.TAKE_OVER -> null
        }
    }

    private fun currentDetail(state: TeamPlanRules.Card): String? {
        val date = state.date?.let { DateFormat.getDateInstance(DateFormat.LONG).format(Date(it * 1000)) }
        val pending = state.pendingPlan
        return when {
            pending != null ->
                if (date != null) {
                    string(R.string.team_billing_moves, string(TeamDialogRules.planName(pending)), date)
                } else {
                    string(R.string.team_plans_moves_month_end, string(TeamDialogRules.planName(pending)))
                }
            state.provider !in TeamPlans.WEB_PROVIDERS -> string(R.string.team_plans_comped_yours)
            date != null -> string(R.string.team_plans_paid_through, date)
            else -> null
        }
    }

    private fun renderStatus(
        card: ViewSubscriptionTierBinding,
        status: Status,
    ) {
        card.imgActiveIcon.imageTintList = ColorStateList.valueOf(ContextCompat.getColor(activity, R.color.premium_feature_teal))
        card.textActiveMessage.setTextColor(colors.primaryText)
        card.textActiveRenewal.setTextColor(colors.secondaryText)
        card.textActiveMessage.text = status.message
        card.textActiveRenewal.text = status.detail
        card.textActiveRenewal.isVisible = status.detail != null
        card.buttonManageSubscription.isVisible = status.button != null
        card.buttonManageSubscription.text = status.button
        card.buttonManageSubscription.setTextColor(ContextCompat.getColor(activity, R.color.white))
        card.buttonManageSubscription.backgroundTintList = ColorStateList.valueOf(colors.secondaryText)
        card.buttonManageSubscription.setOnClickListener { status.tab?.let { TeamDialogActivity.open(activity, it) } }
    }

    // TeamPlansSection.kt: under the cards, the line that team plans are managed on the web and the one button that
    // opens this account's page for them there.
    private fun renderWeb() {
        container.addView(text(string(R.string.team_plans_managed_on_web), 14f, colors.primaryText).apply { setPadding(0, dp(16), 0, 0) })
        container.addView(
            button(string(R.string.team_plans_open_web)) { TeamBillingTab.openTeamPlans(activity, prefsRepo) },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) },
        )
    }

    // TeamPlansSection.kt: under the row, for a teammate whose own Google Play plan renews: that they can cancel it, and
    // the screen's own link to Google Play's subscriptions, where it is cancelled.
    private fun renderCancelOwnPlan() {
        container.addView(text(string(R.string.team_plans_cancel_own_play), 14f, colors.primaryText).apply { setPadding(0, dp(16), 0, 0) })
        container.addView(
            button(string(R.string.team_plans_open_play_subscriptions)) { openPlaySubscriptions() },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) },
        )
    }

    private fun text(
        value: CharSequence,
        size: Float,
        color: Int,
        bold: Boolean = false,
    ): TextView =
        TextView(activity).apply {
            text = value
            textSize = size
            setTextColor(color)
            if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

    private fun button(
        label: String,
        onClick: () -> Unit,
    ): MaterialButton =
        MaterialButton(activity, null, com.google.android.material.R.attr.materialButtonOutlinedStyle).apply {
            text = label
            isAllCaps = false
            setTextColor(colors.primaryText)
            strokeColor = ColorStateList.valueOf(colors.border)
            setOnClickListener { onClick() }
        }

    private fun gradient(
        start: Int,
        end: Int,
        cornerDp: Int,
    ) = GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(start, end)).apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = dp(cornerDp).toFloat()
    }

    private companion object {
        const val TAG_EXTRA = "team_plan_extra"

        // TeamPlansSection.kt: each plan's lists, as PREMIUM_TEAM.md "The upgrade dialog" words them.
        val FEATURES =
            mapOf(
                TeamPlans.TEAM to
                    (
                        R.string.team_plans_team_includes to
                            listOf(
                                R.string.team_plans_team_folders,
                                R.string.team_plans_team_add_once,
                                R.string.team_plans_team_read_status,
                                R.string.team_plans_team_who_read,
                                R.string.team_plans_team_assign,
                                R.string.team_plans_team_notifications,
                                R.string.team_plans_team_check_notifications,
                                R.string.team_plans_team_send,
                                R.string.team_plans_team_train,
                                R.string.team_plans_team_sort,
                                R.string.team_plans_team_bill,
                            )
                    ),
                TeamPlans.TEAM_ENTERPRISE to
                    (
                        R.string.team_plans_enterprise_includes to
                            listOf(
                                R.string.team_plans_enterprise_sso,
                                R.string.team_plans_enterprise_providers,
                                R.string.team_plans_enterprise_scim,
                                R.string.team_plans_enterprise_domain,
                                R.string.team_plans_enterprise_require_sso,
                                R.string.team_plans_enterprise_apps,
                                R.string.team_plans_enterprise_sign_out,
                                R.string.team_plans_enterprise_white_label,
                                R.string.team_plans_enterprise_audit,
                                R.string.team_plans_enterprise_retention,
                            )
                    ),
            )
    }
}
