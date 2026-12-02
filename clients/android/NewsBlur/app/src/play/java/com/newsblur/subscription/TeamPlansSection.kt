package com.newsblur.subscription

import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.text.SpannableString
import android.text.Spanned
import android.text.method.LinkMovementMethod
import android.text.style.ClickableSpan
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
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.databinding.ViewSubscriptionFeatureRowBinding
import com.newsblur.databinding.ViewSubscriptionTierBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamBillingTab
import com.newsblur.team.TeamContactForm
import com.newsblur.team.TeamDialogActivity
import com.newsblur.team.TeamDialogRules
import com.newsblur.team.TeamPlanRules
import com.newsblur.team.TeamPlanRules.Kind
import com.newsblur.team.TeamPlanViewer
import com.newsblur.team.TeamPlans
import com.newsblur.team.TeamPurchases
import com.newsblur.team.TeamSheetViews
import com.newsblur.team.TeamStoreOwnLookup
import com.newsblur.team.TeamStoreProducts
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
 * team plans on cards like the screen's own, with the web's lists, the price Google Play asks (never one written in
 * the app), and on each card what this account can do with that plan (TeamPlanRules.card): start a team, renew an
 * ended one, take one over, switch the team's plan in Google Play, or see the team's billing. Buying goes through
 * TeamPurchases.kt, shared with the rest of the app (TeamStorePurchases.kt). When Google Play sells no team plan yet,
 * the cards say so and the row offers the web, where they are sold, never an empty card or a spinner that stays.
 */
class TeamPlansSection(
    private val activity: AppCompatActivity,
    private val container: LinearLayout,
    private val colors: TeamPlansColors,
    private val prefsRepo: PrefsRepo,
    private val teamApi: TeamApi,
) : TeamPurchases.Listener {
    private lateinit var purchases: TeamPurchases
    private var viewer = prefsRepo.getTeamPlanViewer()
    private var viewerAtPress: TeamPlanViewer? = null
    private val cards = mutableMapOf<String, ViewSubscriptionTierBinding>()
    private val sheetViews by lazy { TeamSheetViews(activity, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(activity))) }

    private fun string(
        id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun dp(value: Int): Int = (value * activity.resources.displayMetrics.density).roundToInt()

    /** Shown: reads what Google Play sells and holds, and sends any purchase the server hasn't confirmed. */
    fun start() {
        viewer = prefsRepo.getTeamPlanViewer()
        purchases = TeamStorePurchases.attach(activity, this)
        purchases.load()
        purchases.restore(viewer)
        render()
    }

    fun stop() {
        TeamStorePurchases.detach(this)
    }

    override fun changed() {
        if (!activity.isFinishing) render()
    }

    override fun applied(profile: JsonObject) {
        viewer = TeamPlanViewer.from(profile)
        render()
    }

    // TeamPlansSection.kt: a press whose purchase made this account the owner of a team it didn't own when it pressed
    // (started, renewed or taken over) opens the team dialog, which asks a new team for its name; a switch stays here.
    override fun pressApplied(profile: JsonObject) {
        val before = viewerAtPress ?: viewer
        val now = TeamPlanViewer.from(profile)
        viewer = now
        viewerAtPress = null
        if (now.owner && !(before.owner && before.ownedInactivePlan == null)) {
            TeamDialogActivity.open(activity, TeamDialogActivity.Tab.MEMBERS)
            activity.finish()
            return
        }
        render()
    }

    /** Draws the row again from the account's team plan, what Google Play sells, and any purchase under way. */
    fun render() {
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
            renderCard(card, plan)
        }
        renderRowNotes()
        container.addView(contactLine())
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
        renderFeatures(card, plan, start)

        val state =
            TeamPlanRules.card(
                plan,
                viewer,
                playTeamHere = teamPurchaseHere() != null,
                ownPlayPlan =
                    purchases.ownPlanToReplace() != null,
            )
        card.containerStatus.findViewWithTag<View>(TAG_EXTRA)?.let { card.containerStatus.removeView(it) }
        val extra =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                tag = TAG_EXTRA
            }
        card.containerStatus.addView(extra)
        if (state.buys) renderBuy(card, extra, state, start, end) else renderStatus(card, extra, state)
        purchases.note?.takeIf { it.plan == plan }?.let { note -> noteText(note)?.let { extra.addView(secondary(it)) } }
    }

    private fun renderFeatures(
        card: ViewSubscriptionTierBinding,
        plan: String,
        color: Int,
    ) {
        card.containerFeatures.removeAllViews()
        val (includes, features) = FEATURES.getValue(plan)
        card.containerFeatures.addView(
            text(
                string(R.string.team_plans_seats),
                14f,
                colors.primaryText,
                bold = true,
            ).apply { setPadding(dp(16), dp(14), dp(16), dp(2)) },
        )
        card.containerFeatures.addView(text(string(includes), 13f, colors.secondaryText).apply { setPadding(dp(16), 0, dp(16), dp(4)) })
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

    private fun renderBuy(
        card: ViewSubscriptionTierBinding,
        extra: LinearLayout,
        state: TeamPlanRules.Card,
        start: Int,
        end: Int,
    ) {
        card.containerActivated.isVisible = false
        val price = (purchases.products as? TeamStoreProducts.Found)?.prices?.get(state.plan)
        val products = purchases.products
        if (price == null) {
            card.containerPurchase.isVisible = false
            card.textLoading.isVisible = true
            card.textLoading.setTextColor(colors.secondaryText)
            card.textLoading.text =
                when (products) {
                    null -> string(R.string.loading)
                    TeamStoreProducts.Unreachable -> string(R.string.team_plans_unreachable)
                    else -> string(R.string.team_plans_not_for_sale)
                }
            return
        }
        card.textLoading.isVisible = false
        card.containerPurchase.isVisible = true
        val planName = string(TeamDialogRules.planName(state.plan))
        val pressed = purchases.buying == state.plan
        card.textPurchaseTitle.text =
            when {
                pressed && purchases.step == TeamPurchases.Step.CONFIRMING -> string(R.string.team_plans_confirming)
                pressed -> string(R.string.team_plans_opening_store)
                else ->
                    when (state.kind) {
                        Kind.TAKE_OVER -> string(R.string.team_plans_take_over)
                        Kind.RENEW -> string(R.string.team_plans_renew)
                        Kind.RENEW_ON -> string(R.string.team_plans_renew_on, planName)
                        Kind.SWITCH_UP, Kind.SWITCH_DOWN -> string(R.string.team_plans_switch, planName)
                        else -> string(R.string.team_plans_start)
                    }
            }
        card.textPurchasePrice.text = string(R.string.subscription_price_monthly, price)
        card.textPurchaseSubtitle.isVisible = state.prorated && state.kind != Kind.SWITCH_DOWN
        card.textPurchaseSubtitle.text = string(R.string.team_plans_prorated)
        card.buttonPurchase.background = gradient(start, end, 14)
        card.buttonPurchase.elevation = dp(8).toFloat()
        card.buttonPurchase.alpha = if (purchases.canBuy) 1f else 0.5f
        card.buttonPurchase.isEnabled = purchases.canBuy
        card.buttonPurchase.setOnClickListener { buy(state) }
        val teamPlanName = viewer.teamPlan?.let { string(TeamDialogRules.planName(it)) }.orEmpty()
        val date = state.date?.let { DateFormat.getDateInstance(DateFormat.LONG).format(Date(it * 1000)) }
        val note =
            when (state.kind) {
                Kind.TAKE_OVER -> string(R.string.team_plans_take_over_note, price)
                Kind.RENEW -> string(R.string.team_plans_renew_note)
                Kind.RENEW_ON -> string(R.string.team_plans_renew_on_note, planName)
                Kind.SWITCH_UP -> string(R.string.team_plans_switch_up_note)
                Kind.SWITCH_DOWN ->
                    if (date != null) {
                        string(R.string.team_plans_switch_down_note, teamPlanName, date, planName)
                    } else {
                        string(R.string.team_plans_switch_down_note_month, teamPlanName, planName)
                    }
                else -> null
            }
        note?.let { extra.addView(secondary(it)) }
    }

    // TeamPlansSection.kt: which subscription a purchase replaces is settled by TeamPurchases.kt at the press, from
    // what Google Play holds for this account then.
    private fun buy(state: TeamPlanRules.Card) {
        if (!purchases.canBuy) return
        val switch =
            viewer.teamPlan?.takeIf { state.kind == Kind.SWITCH_UP || state.kind == Kind.SWITCH_DOWN }?.let {
                TeamPurchases.Switch(from = it, atOnce = state.kind == Kind.SWITCH_UP)
            }
        viewerAtPress = viewer
        purchases.buy(state.plan, switch)
    }

    private fun renderStatus(
        card: ViewSubscriptionTierBinding,
        extra: LinearLayout,
        state: TeamPlanRules.Card,
    ) {
        card.textLoading.isVisible = false
        card.containerPurchase.isVisible = false
        card.containerActivated.isVisible = true
        card.imgActiveIcon.imageTintList = ColorStateList.valueOf(ContextCompat.getColor(activity, R.color.premium_feature_teal))
        card.textActiveMessage.setTextColor(colors.primaryText)
        card.textActiveRenewal.setTextColor(colors.secondaryText)
        val planName = string(TeamDialogRules.planName(state.plan))
        val date = state.date?.let { DateFormat.getDateInstance(DateFormat.LONG).format(Date(it * 1000)) }
        val (message, detail) =
            when (state.kind) {
                Kind.TAKE_OVER_COMPED -> string(R.string.team_plans_take_over_comped) to null
                Kind.CURRENT -> string(R.string.team_plans_yours) to currentDetail(state, date)
                Kind.SWITCH_SCHEDULED ->
                    (
                        if (date !=
                            null
                        ) {
                            string(R.string.team_plans_scheduled, planName, date)
                        } else {
                            string(R.string.team_plans_scheduled_month, planName)
                        }
                    ) to
                        null
                Kind.STORE ->
                    string(
                        if (state.provider ==
                            TeamPlans.PROVIDER_APP_STORE
                        ) {
                            R.string.team_plans_store_app_store
                        } else {
                            R.string.team_plans_store_play
                        },
                    ) to null
                Kind.WEB -> string(R.string.team_plans_web) to null
                Kind.COMPED -> string(R.string.team_plans_comped) to null
                Kind.TEAMMATE -> string(R.string.team_plans_yours) to string(R.string.team_plans_teammate_detail)
                else -> string(R.string.team_plans_teammate_other) to null
            }
        card.textActiveMessage.text = message
        card.textActiveRenewal.text = detail
        card.textActiveRenewal.isVisible = detail != null
        val (label, tab) =
            when (state.kind) {
                Kind.TAKE_OVER_COMPED -> string(R.string.team_plans_accept_in_dialog) to TeamDialogActivity.Tab.MEMBERS
                Kind.TEAMMATE -> string(R.string.team_plans_see_team) to TeamDialogActivity.Tab.BILLING
                Kind.TEAMMATE_OTHER -> null to null
                else -> string(R.string.team_plans_billing) to TeamDialogActivity.Tab.BILLING
            }
        card.buttonManageSubscription.isVisible = label != null
        card.buttonManageSubscription.text = label
        card.buttonManageSubscription.setTextColor(ContextCompat.getColor(activity, R.color.white))
        card.buttonManageSubscription.backgroundTintList = ColorStateList.valueOf(colors.secondaryText)
        card.buttonManageSubscription.setOnClickListener { tab?.let { TeamDialogActivity.open(activity, it) } }
        extra.isVisible = false
    }

    private fun currentDetail(
        state: TeamPlanRules.Card,
        date: String?,
    ): String? {
        val pending = state.pendingPlan
        return when {
            pending != null ->
                if (date != null) {
                    string(R.string.team_billing_moves, string(TeamDialogRules.planName(pending)), date)
                } else {
                    string(R.string.team_plans_moves_month_end, string(TeamDialogRules.planName(pending)))
                }
            state.provider == TeamPlans.PROVIDER_APP_STORE -> string(R.string.team_plans_billed_app_store)
            state.provider == TeamPlans.PROVIDER_PLAY -> string(R.string.team_plans_billed_play)
            state.provider !in TeamPlans.WEB_PROVIDERS -> string(R.string.team_plans_comped_yours)
            date != null -> string(R.string.team_plans_paid_through, date)
            else -> null
        }
    }

    // TeamPlansSection.kt: under the cards, what is said of the whole row: Google Play selling no team plan (the web
    // sells them) or not answering, a purchase waiting for the server, and for a teammate whose own Google Play
    // subscription still renews, the server's words for joining a team.
    private fun renderRowNotes() {
        val products = purchases.products
        val buyable = TeamPlans.PLANS.any { TeamPlanRules.card(it, viewer).buys }
        val buttons = mutableListOf<View>()
        if (buyable && (products == TeamStoreProducts.NotForSale || products == TeamStoreProducts.Unreachable)) {
            if (products == TeamStoreProducts.Unreachable) buttons += button(string(R.string.team_try_again)) { purchases.load() }
            buttons += button(string(R.string.team_plans_open_web)) { TeamBillingTab.openOnWeb(activity, prefsRepo) }
        }
        val note = purchases.note
        if (purchases.acknowledgementOwed) {
            container.addView(secondary(string(R.string.team_plans_acknowledgement_owed)).apply { setPadding(0, dp(12), 0, 0) })
        }
        if (purchases.waiting != null) {
            container.addView(secondary(string(R.string.team_plans_waiting)).apply { setPadding(0, dp(12), 0, 0) })
            buttons += button(string(R.string.team_try_again)) { purchases.tryAgain() }
        } else if (note != null && note.plan == null) {
            // TeamPlansSection.kt: what a purchase sent again was answered, which no card asked.
            noteText(note)?.let { container.addView(secondary(it).apply { setPadding(0, dp(12), 0, 0) }) }
        }
        val ownPlan = (purchases.ownPlan as? TeamStoreOwnLookup.Found)?.plan
        if (viewer.onTeam && !viewer.owner && ownPlan?.renews == true) {
            container.addView(secondary(string(R.string.team_plans_cancel_own_play)).apply { setPadding(0, dp(12), 0, 0) })
            buttons +=
                button(string(R.string.team_plans_open_play_subscriptions)) {
                    TeamBillingTab.openPlaySubscriptions(activity, prefsRepo, null)
                }
        }
        if (buttons.isEmpty()) return
        val bar = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        buttons.forEachIndexed { index, view ->
            bar.addView(
                view,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    if (index > 0) marginStart = dp(8)
                },
            )
        }
        container.addView(
            bar,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(8)
            },
        )
    }

    private fun noteText(note: TeamPurchases.Note): String? =
        when (note) {
            is TeamPurchases.Note.Refused -> {
                val words = note.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                if (note.refunds) "$words ${string(R.string.team_plans_refunds)}" else words
            }
            is TeamPurchases.Note.Refunding -> string(R.string.team_plans_refunding)
            is TeamPurchases.Note.AlreadyOwned -> string(R.string.team_plans_already_owned)
            is TeamPurchases.Note.Pending -> string(R.string.team_plans_pending)
            is TeamPurchases.Note.Failed -> string(R.string.team_plans_failed)
            is TeamPurchases.Note.StoreUnknown -> string(R.string.team_plans_store_unknown)
            is TeamPurchases.Note.SwitchElsewhere -> string(R.string.team_plans_switch_elsewhere)
            is TeamPurchases.Note.OwnPlanKept -> string(R.string.team_plans_own_plan_kept)
            TeamPurchases.Note.Waiting -> null
        }

    // TeamPlansSection.kt: "More than 10 teammates? Get in touch.", one sentence with its link, for any account.
    private fun contactLine(): TextView {
        val link = string(R.string.team_plans_get_in_touch)
        val sentence = string(R.string.team_plans_more_seats, link)
        val spanned = SpannableString(sentence)
        val at = sentence.indexOf(link)
        if (at >= 0) {
            spanned.setSpan(
                object : ClickableSpan() {
                    override fun onClick(widget: View) {
                        TeamContactForm.show(activity, sheetViews, teamApi, "", R.string.team_more_seats_title)
                    }
                },
                at,
                at + link.length,
                Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,
            )
        }
        return text(spanned, 14f, colors.secondaryText).apply {
            movementMethod = LinkMovementMethod.getInstance()
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, dp(16), 0, 0)
        }
    }

    // TeamPlansSection.kt: the team's subscription, held by this Google account for this NewsBlur account on this
    // server (TeamPurchases.teamPurchase); a switch is offered only with it.
    private fun teamPurchaseHere() =
        viewer.teamPlan
            ?.takeIf { viewer.owner && viewer.billingProvider == TeamPlans.PROVIDER_PLAY }
            ?.let { purchases.teamPurchase(it) }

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

    private fun secondary(value: String): TextView = text(value, 13f, colors.secondaryText).apply { setPadding(0, dp(8), 0, 0) }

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
