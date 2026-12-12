package com.newsblur.activity

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.text.SpannableString
import android.text.Spanned
import android.text.TextUtils
import android.text.style.BulletSpan
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.widget.AppCompatTextView
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.databinding.ActivityAiCreditsBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.network.ClassifierApi
import com.newsblur.network.UsageBillingApi
import com.newsblur.network.domain.AiCredits
import com.newsblur.network.domain.CreditsEnvelope
import com.newsblur.network.domain.UsageBillingHistoryResponse
import com.newsblur.network.domain.UsageBillingSessionResponse
import com.newsblur.network.domain.UsageInvoice
import com.newsblur.service.NbSyncManager.UPDATE_METADATA
import com.newsblur.team.TeamPlanViewer
import com.newsblur.util.AiCreditsAction
import com.newsblur.util.AiCreditsStage
import com.newsblur.util.AiCreditsStatus
import com.newsblur.util.AiCreditsText
import com.newsblur.util.AiCreditsXUsageRow
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.UIUtils
import com.newsblur.util.UsageBilling
import com.newsblur.util.UsageBillingAction
import com.newsblur.util.UsageBillingFeature
import com.newsblur.util.UsageBillingReturn
import com.newsblur.view.AiCreditsMonthView
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject
import kotlin.math.roundToInt

/**
 * The month's usage credits, like the Usage credits tab of media/js/newsblur/reader/reader_ai_credits.js:
 * this month (the figure, the meter against the reader's budget, any pause, what the credits
 * went to), what credits cost, usage billing, and its charges. Setting up and managing usage
 * billing open Stripe in a Custom Tab, which returns here through
 * <socialCallbackScheme>://usage-billing?status=... (apps/profile/views.py
 * usage_billing_app_return). util/UsageBillingFeature.kt holds every Stripe path for this release.
 *
 * The trainer (fragment/AiClassifierSections.kt) opens this screen with an [AiCreditsAction] to go
 * straight to usage billing or the monthly limit.
 */
@AndroidEntryPoint
class AiCreditsActivity : NbActivity() {
    @Inject
    lateinit var usageBillingApi: UsageBillingApi

    @Inject
    lateinit var classifierApi: ClassifierApi

    private lateinit var binding: ActivityAiCreditsBinding
    private lateinit var colors: AiClassifierPalette.Colors
    private lateinit var text: AiCreditsText
    private var medium: Typeface? = null
    private var credits: AiCredits? = null
    private var history: UsageBillingHistoryResponse? = null
    private var loadFailed = false
    private var loadJob: Job? = null
    private var sessionStarting = false

    // The trainer's action, carried out once the first load has the current credits.
    private var pendingAction: AiCreditsAction? = null

    // AiCreditsActivity.kt waits for usage billing to turn on after Stripe Checkout returns, since
    // the server only enables it once Stripe's webhook arrives.
    private var activation = Activation.NONE

    private enum class Activation {
        NONE,
        ACTIVATING,

        // The backoff ran out before the webhook landed. Pull to refresh checks again.
        DELAYED,
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityAiCreditsBinding.inflate(layoutInflater)
        applyView(binding)
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.ai_credits_title), true)
        colors = AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this))
        text = AiCreditsText(this)
        medium = ResourcesCompat.getFont(this, R.font.whitney_ssm_medium_bas)
        credits = prefsRepo.getAiCredits()
        styleViews()

        binding.refresh.setOnRefreshListener { load() }
        binding.creditsUpgrade.setOnClickListener { UIUtils.startSubscriptionActivity(this) }
        binding.creditsMonth.onUpgrade = { UIUtils.startSubscriptionActivity(this) }
        binding.creditsMonth.onAction = { action -> runAction(action) }
        binding.billingSetup.setOnClickListener { setUpBilling() }
        binding.billingManage.setOnClickListener { startStripeSession(setup = false) }
        binding.billingCancel.setOnClickListener { confirmCancel() }
        binding.limitSave.setOnClickListener { saveLimit() }
        binding.limitInput.setOnEditorActionListener { _, actionId, _ ->
            if (actionId != EditorInfo.IME_ACTION_DONE) return@setOnEditorActionListener false
            saveLimit()
            true
        }
        if (savedInstanceState == null) {
            handleIntent(intent)
        } else {
            activation = Activation.valueOf(savedInstanceState.getString(STATE_ACTIVATION, Activation.NONE.name))
        }
        render()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(STATE_ACTIVATION, activation.name)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        prefsRepo.getAiCredits()?.let { credits = it }
        render()
        load()
    }

    override fun handleUpdate(updateType: Int) {
        // A /reader/feeds refresh brings usage_credits with user_profile.
        if (updateType and UPDATE_METADATA == 0) return
        val updated = prefsRepo.getAiCredits() ?: return
        if (updated == credits) return
        credits = updated
        render()
    }

    private fun handleIntent(intent: Intent?) {
        val result = UsageBilling.parseReturn(intent?.data)
        if (result == null) {
            pendingAction = intent?.getStringExtra(EXTRA_ACTION)?.let { name -> AiCreditsAction.entries.firstOrNull { it.name == name } }
            return
        }
        // UsageBillingFeature.kt: with billing held, a return link only shows the credits.
        if (!UsageBillingFeature.startsStripe()) return
        if (result == UsageBillingReturn.SETUP_COMPLETE && credits?.isUsageBilling != true) activation = Activation.ACTIVATING
        refreshAccountFlags()
        render()
    }

    private fun refreshAccountFlags() {
        syncServiceState.forceFeedsFolders()
        triggerSync()
    }

    private fun load() {
        loadJob?.cancel()
        binding.refresh.isRefreshing = true
        loadJob =
            lifecycleScope.launch {
                if (activation != Activation.NONE) awaitActivation()
                val response = withContext(Dispatchers.IO) { usageBillingApi.getHistory() }
                loadFailed = response == null
                if (response != null) {
                    history = response
                    updateCredits(response.creditsPayload)
                }
                render()
                binding.refresh.isRefreshing = false
                pendingAction?.let {
                    pendingAction = null
                    arrive(it)
                }
            }
    }

    /** Keeps a response's credits, when it has any, here and for the trainer and the next launch. */
    private fun updateCredits(payload: CreditsEnvelope): AiCredits? {
        val updated = payload.resolve() ?: return null
        credits = updated
        prefsRepo.setCreditsPayload(payload)
        return updated
    }

    /**
     * The trainer's action, on arrival. Its compact month leaves out what usage billing costs, so
     * an offer lands on the usage billing section, which says it next to its button.
     */
    private fun arrive(action: AiCreditsAction) {
        when (action) {
            AiCreditsAction.SET_UP_BILLING -> scrollToBilling()
            AiCreditsAction.CHANGE_LIMIT -> if (binding.limitSection.isVisible) focusLimit() else scrollToBilling()
            AiCreditsAction.UPGRADE -> UIUtils.startSubscriptionActivity(this)
        }
    }

    /** The action of this screen's own description, which starts usage billing or goes to the limit. */
    private fun runAction(action: AiCreditsAction) {
        when (action) {
            AiCreditsAction.SET_UP_BILLING ->
                if (credits?.isUsageBilling == true) scrollToBilling() else setUpBilling()
            AiCreditsAction.CHANGE_LIMIT -> if (binding.limitSection.isVisible) focusLimit() else scrollToBilling()
            AiCreditsAction.UPGRADE -> UIUtils.startSubscriptionActivity(this)
        }
    }

    private fun scrollToBilling() {
        if (!binding.billingCard.isVisible) return
        binding.container.post { binding.container.smoothScrollTo(0, binding.billingCard.top) }
    }

    private fun focusLimit() {
        binding.container.post {
            binding.container.smoothScrollTo(0, binding.billingCard.top + binding.limitSection.top)
            binding.limitInput.requestFocus()
            getSystemService(InputMethodManager::class.java)?.showSoftInput(binding.limitInput, InputMethodManager.SHOW_IMPLICIT)
        }
    }

    /**
     * Rechecks the account with backoff until the webhook turns usage billing on. The usage
     * endpoint is much lighter than /reader/feeds, so it does the polling, and one forced feeds
     * sync then brings the rest of user_profile.
     */
    private suspend fun awaitActivation() {
        render()
        val active =
            UsageBilling.awaitActivation {
                val usage = withContext(Dispatchers.IO) { classifierApi.getAiClassifierUsage(null) }
                val updated = if (usage.isSuccess) updateCredits(usage.creditsPayload) else null
                updated?.isUsageBilling == true
            }
        if (!active) {
            activation = Activation.DELAYED
            return
        }
        activation = Activation.NONE
        refreshAccountFlags()
        Toast.makeText(this, R.string.usage_billing_setup_complete, Toast.LENGTH_LONG).show()
    }

    /**
     * Stripe Checkout for usage billing. A monthly limit typed before it is saved first, as the
     * web's setup_usage_billing does, so the very first month is capped.
     */
    private fun setUpBilling() {
        if (UsageBillingFeature.action(credits) != UsageBillingAction.SET_UP) return
        val typed = UsageBilling.normalizeLimit(binding.limitInput.text.toString(), text.locale)
        val saved = UsageBilling.normalizeLimit(formatLimit(credits?.monthlyLimit), text.locale)
        if (typed == null) {
            showInvalidLimit()
            return
        }
        if (typed == saved) {
            startStripeSession(setup = true)
            return
        }
        sendLimit(typed) { startStripeSession(setup = true) }
    }

    private fun startStripeSession(setup: Boolean) {
        if (sessionStarting || !UsageBillingFeature.startsStripe()) return
        sessionStarting = true
        binding.billingSetup.isEnabled = false
        binding.billingManage.isEnabled = false
        lifecycleScope.launch {
            val platform = UsageBilling.platform()
            val response: UsageBillingSessionResponse =
                withContext(Dispatchers.IO) {
                    if (setup) usageBillingApi.startSetup(platform) else usageBillingApi.openPortal(platform)
                }
            sessionStarting = false
            binding.billingSetup.isEnabled = true
            binding.billingManage.isEnabled = true
            val url = response.stripeUrl
            when {
                response.alreadyActive -> {
                    Toast.makeText(this@AiCreditsActivity, R.string.usage_billing_already_active, Toast.LENGTH_LONG).show()
                    refreshAccountFlags()
                    load()
                }
                url != null -> openInCustomTab(Uri.parse(url))
                else -> {
                    val message = response.message ?: getString(R.string.usage_billing_stripe_failed)
                    Toast.makeText(this@AiCreditsActivity, message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun openInCustomTab(uri: Uri) {
        try {
            CustomTabsIntent
                .Builder()
                .setShowTitle(true)
                .build()
                .launchUrl(this, uri)
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, R.string.usage_billing_no_browser, Toast.LENGTH_LONG).show()
        }
    }

    private fun confirmCancel() {
        if (!UsageBillingFeature.cancels(credits)) return
        val minimum = credits?.minimumChargeUsd
        val message =
            if (minimum != null) {
                getString(R.string.usage_billing_cancel_confirm, text.dollars(minimum))
            } else {
                getString(R.string.usage_billing_cancel_confirm_plain)
            }
        MaterialAlertDialogBuilder(this)
            .setMessage(message)
            .setPositiveButton(R.string.usage_billing_cancel) { _, _ -> cancelBilling() }
            .setNegativeButton(R.string.usage_billing_cancel_keep, null)
            .show()
    }

    private fun cancelBilling() {
        binding.billingCancel.isEnabled = false
        lifecycleScope.launch {
            val response = withContext(Dispatchers.IO) { usageBillingApi.cancel() }
            binding.billingCancel.isEnabled = true
            if (!response.isSuccess) {
                val message = response.message ?: getString(R.string.usage_billing_cancel_failed)
                Toast.makeText(this@AiCreditsActivity, message, Toast.LENGTH_LONG).show()
                return@launch
            }
            updateCredits(response.creditsPayload)
            Toast.makeText(this@AiCreditsActivity, R.string.usage_billing_cancelled, Toast.LENGTH_SHORT).show()
            refreshAccountFlags()
            render()
        }
    }

    private fun saveLimit() {
        if (!UsageBillingFeature.editsLimit(credits)) return
        // AiCreditsActivity.kt sends "10.50" whichever decimal separator the locale typed.
        val limit = UsageBilling.normalizeLimit(binding.limitInput.text.toString(), text.locale)
        if (limit == null) {
            showInvalidLimit()
            return
        }
        sendLimit(limit) { saved ->
            val message =
                if (saved == null) {
                    getString(R.string.usage_billing_limit_saved_none)
                } else {
                    getString(R.string.usage_billing_limit_saved_amount, text.dollars(saved))
                }
            Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
        }
    }

    /** Saves the monthly limit, "" for none, then runs [then] with the saved limit. */
    private fun sendLimit(
        limit: String,
        then: (Double?) -> Unit,
    ) {
        binding.limitSave.isEnabled = false
        binding.billingSetup.isEnabled = false
        lifecycleScope.launch {
            val response = withContext(Dispatchers.IO) { usageBillingApi.saveLimit(limit) }
            binding.limitSave.isEnabled = true
            binding.billingSetup.isEnabled = true
            if (!response.isSaved) {
                val message = response.message ?: getString(R.string.usage_billing_limit_failed)
                Toast.makeText(this@AiCreditsActivity, message, Toast.LENGTH_LONG).show()
                return@launch
            }
            updateCredits(response.creditsPayload)
            binding.limitInput.clearFocus()
            render()
            then(response.limit)
        }
    }

    private fun showInvalidLimit() {
        Toast.makeText(this, getString(R.string.usage_billing_limit_invalid, formatLimit(10.5)), Toast.LENGTH_LONG).show()
    }

    // Rendering

    private fun render() {
        val credits = credits
        // AiCreditsActivity.kt: a server that runs without credits has no month to describe, so the card is
        // titled "Usage credits" with no subtitle, like the web tab and iOS.
        val unlimited = credits?.isUnlimited == true
        binding.creditsTitle.setText(if (unlimited) R.string.ai_credits_title else R.string.ai_credits_month_title)
        binding.creditsSubtitle.isVisible = !unlimited
        binding.creditsSubtitle.setText(AiCreditsStatus.monthSubtitle(credits))
        if (credits == null || credits.isUnlimited) {
            binding.creditsMonth.isVisible = false
            binding.creditsPlanLine.isVisible = false
            binding.creditsUpgrade.isVisible = false
            binding.ratesCard.isVisible = false
            binding.billingCard.isVisible = false
            binding.historyCard.isVisible = false
            binding.creditsMessage.isVisible = true
            binding.creditsMessage.setText(
                when {
                    credits != null -> R.string.ai_credits_unlimited
                    loadFailed -> R.string.ai_credits_load_failed
                    else -> R.string.loading
                },
            )
            return
        }
        binding.creditsMessage.isVisible = false
        // AiCreditsActivity.kt: the payload names a teammate but never a team's owner, so the profile's team fields do.
        val viewer = prefsRepo.getTeamPlanViewer()
        renderMonth(credits, viewer)
        renderRates(credits, viewer)
        renderBilling(credits)
        renderHistory(credits)
    }

    private fun renderMonth(
        credits: AiCredits,
        viewer: TeamPlanViewer,
    ) {
        binding.creditsMonth.isVisible = true
        binding.creditsMonth.bind(
            credits,
            colors,
            text,
            AiCreditsMonthView.Options(
                compact = false,
                description = AiCreditsStatus.describe(credits),
                onCreditsScreen = true,
                isPro = prefsRepo.getIsPro(),
                isArchive = prefsRepo.getIsArchive(),
                teamViewer = viewer,
            ),
        )
        renderBreakdown(credits)

        // A free account without usage billing: classifiers wait for Premium, X feeds for usage billing.
        val free = AiCreditsStatus.stage(credits) == AiCreditsStage.FREE
        binding.creditsPlanLine.isVisible = free
        val offersBilling = UsageBillingFeature.action(credits) != UsageBillingAction.NONE
        if (free) binding.creditsPlanLine.text = text.freePlan(credits, mentionsXFeeds = offersBilling)
        binding.creditsUpgrade.isVisible = free
    }

    /**
     * X feeds, each X feed, a team's owner's teammates' shares, then natural language classifiers and Sort by relevance
     * (AiCreditsStatus.breakdown), in credits.
     */
    private fun renderBreakdown(credits: AiCredits) {
        val extra = binding.creditsMonth.binding.monthExtra
        extra.removeAllViews()
        val show = credits.used > 0 || credits.isUsageBilling
        extra.isVisible = show
        if (!show) return
        addDivider(extra, topMarginDp = 14)
        val x = credits.xFeeds
        if (x.used > 0 || credits.isUsageBilling) {
            addRow(extra, getString(R.string.ai_credits_breakdown_x), text.creditsCount(x.used), topMarginDp = 10)
            AiCreditsStatus.xFeedRows(credits).forEach { addXUsageRow(extra, it) }
            // AiCreditsActivity.kt: the team's owner reads each teammate's share under the sites, with a heading of its own.
            val shares = AiCreditsStatus.xTeammateRows(credits)
            if (shares.isNotEmpty()) {
                val heading = textView(getString(R.string.ai_credits_x_teammates), colors.textSecondary, 13f, bold = true)
                heading.layoutParams = rowParams(topMarginDp = 10).apply { marginStart = dp(12) }
                extra.addView(heading)
                shares.forEach { addXUsageRow(extra, it) }
            }
        }
        for (row in AiCreditsStatus.breakdown(credits)) {
            addRow(extra, getString(row.label), text.creditsCount(row.credits), topMarginDp = 8)
        }
    }

    private fun renderRates(
        credits: AiCredits,
        viewer: TeamPlanViewer,
    ) {
        val rates = AiCreditsStatus.rates(credits)
        val equals = text.rateEquals(credits)
        binding.ratesCard.isVisible = equals != null || rates.isNotEmpty()
        binding.ratesEquals.text = equals
        binding.ratesEquals.isVisible = equals != null
        binding.ratesList.removeAllViews()
        rates.forEachIndexed { index, rate ->
            if (index > 0) addDivider(binding.ratesList, topMarginDp = 8)
            addRow(binding.ratesList, text.rateLabel(rate.kind), text.rateValue(rate), topMarginDp = 8)
        }
        val xNote = AiCreditsStatus.ratesXNote(credits, viewer)
        binding.ratesNote.isVisible = xNote.isNotEmpty()
        binding.ratesNote.text = xNote.joinToString(" ") { getString(it) }
        val relevanceHelp = AiCreditsStatus.relevanceHelp(credits, viewer)
        binding.ratesRelevanceNote.isVisible = relevanceHelp != null
        binding.ratesRelevanceNote.text = relevanceHelp?.let(text::relevanceHelp)
    }

    private fun renderBilling(credits: AiCredits) {
        binding.billingCard.isVisible = UsageBillingFeature.showsBillingSection(credits)
        if (!binding.billingCard.isVisible) return
        val teammate = UsageBillingFeature.managedByTeamOwner(credits)
        val on = credits.isUsageBilling
        // AiCreditsActivity.kt: whether usage billing is on, for everyone. A teammate's is the team's, read only beside
        // the owner's line, as iOS shows it.
        binding.billingStatus.isVisible = true
        binding.billingStatus.setText(if (on) R.string.usage_billing_on else R.string.usage_billing_off)
        binding.billingStatus.setTextColor(if (on) colors.accentText else colors.textSecondary)
        binding.billingStatus.background = rounded(if (on) colors.meterOk else colors.meterTrack, radiusDp = 10)
        if (teammate) {
            // AiCreditsActivity.kt: on a team the credits are the owner's, and only the owner manages usage billing,
            // so a teammate reads that in place of its charges, buttons and limit.
            binding.billingLines.removeAllViews()
            addLine(text.teamOwnerManages())
            listOf(
                binding.billingActivation,
                binding.billingSetup,
                binding.billingManage,
                binding.billingCancel,
                binding.billingOffNote,
                binding.limitSection,
                binding.limitReadOnly,
            ).forEach { it.isVisible = false }
            return
        }

        val action = UsageBillingFeature.action(credits)
        val settled = activation == Activation.NONE

        binding.billingActivation.isVisible = !settled
        binding.billingActivation.text =
            when (activation) {
                Activation.ACTIVATING -> getString(R.string.usage_billing_activating)
                Activation.DELAYED -> getString(R.string.usage_billing_activating_slow)
                Activation.NONE -> null
            }

        binding.billingLines.removeAllViews()
        if (on) {
            addLine(text.billingOn(credits))
            AiCreditsStatus.monthCharge(credits, history?.invoices)?.let { charge ->
                addLine(text.monthCharge(charge.amountPaid.takeIf { it > 0 } ?: charge.amount, charge.date))
            }
            (text.waiting(credits) ?: text.cadence(credits))?.let { addLine(it, muted = true) }
            text.pace(credits)?.let { addLine(it, muted = true) }
        } else if (action == UsageBillingAction.SET_UP) {
            addLine(text.offer(credits))
            addBullet(getString(R.string.usage_billing_only_past))
            text.cadence(credits)?.let(::addBullet)
            addBullet(getString(R.string.usage_billing_limit_any_time))
            text.forecastCost(credits)?.let { addLine(it, bold = true) }
        }

        // Set up leads the section; no second checkout while Stripe is still confirming the first.
        binding.billingSetup.isVisible = action == UsageBillingAction.SET_UP && settled
        binding.billingManage.isVisible = action == UsageBillingAction.MANAGE && settled
        binding.billingCancel.isVisible = UsageBillingFeature.cancels(credits) && settled
        val offNote = text.offNote(credits)?.takeIf { binding.billingCancel.isVisible }
        binding.billingOffNote.text = offNote
        binding.billingOffNote.isVisible = offNote != null

        val editsLimit = UsageBillingFeature.editsLimit(credits) && settled
        binding.limitSection.isVisible = editsLimit
        if (editsLimit && !binding.limitInput.hasFocus()) binding.limitInput.setText(formatLimit(credits.monthlyLimit))
        // UsageBillingFeature.kt: with billing held, the limit set elsewhere still shows.
        binding.limitReadOnly.isVisible = on && !UsageBillingFeature.editsLimit(credits)
        if (binding.limitReadOnly.isVisible) binding.limitReadOnly.text = text.limit(credits)
    }

    private fun renderHistory(credits: AiCredits) {
        val history = history
        val invoices = history?.invoices.orEmpty()
        val upcoming = history?.upcomingInvoice
        binding.historyCard.isVisible = UsageBillingFeature.showsInvoices(credits, hasInvoices = invoices.isNotEmpty())
        if (!binding.historyCard.isVisible) return
        binding.historyList.removeAllViews()
        if (history == null) {
            showHistoryMessage(getString(if (loadFailed) R.string.ai_credits_load_failed else R.string.loading))
            return
        }
        if (invoices.isEmpty() && upcoming == null) {
            showHistoryMessage(getString(R.string.usage_billing_no_invoices))
            return
        }
        binding.historyMessage.isVisible = false
        upcoming?.let { addInvoiceRow(it, getString(R.string.usage_billing_upcoming), scheduled = true) }
        for (invoice in invoices) {
            addInvoiceRow(invoice, invoice.status.orEmpty(), scheduled = invoice.status == "draft")
        }
    }

    private fun showHistoryMessage(message: String) {
        binding.historyMessage.text = message
        binding.historyMessage.isVisible = true
    }

    private fun addInvoiceRow(
        invoice: UsageInvoice,
        status: String,
        scheduled: Boolean,
    ) {
        if (binding.historyList.childCount > 0) addDivider(binding.historyList, topMarginDp = 10)
        val header =
            LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = rowParams(topMarginDp = 10)
                alpha = if (scheduled) 0.7f else 1f
            }
        header.addView(textView(text.formatDate(invoice.date, "yMMMd"), colors.textPrimary, 14f), fillParams())
        header.addView(textView(text.dollars(invoice.amount), colors.textPrimary, 14f, bold = true, tabular = true))
        // UsageBillingFeature.kt: Stripe's hosted invoice can take a payment, so it links only while billing is on.
        val url = invoice.hostedInvoiceUrl?.takeIf { it.startsWith("https://") && UsageBillingFeature.linksInvoices() }
        if (url != null) {
            header.addView(
                textView(getString(R.string.usage_billing_invoice), colors.accent, 13f, bold = true).apply {
                    setPadding(dp(8), dp(4), 0, dp(4))
                    setOnClickListener { UIUtils.handleUri(this@AiCreditsActivity, prefsRepo, Uri.parse(url)) }
                },
            )
        } else if (status.isNotEmpty()) {
            header.addView(textView(status, colors.textSecondary, 13f), trailingParams())
        }
        binding.historyList.addView(header)

        // The credits a charge paid for, or, for a charge from before credits were cents, its line items.
        val charged = invoice.usageCredits
        if (charged != null) {
            val line = textView(text.creditsCount(charged), colors.textSecondary, 12f, tabular = true)
            line.layoutParams = rowParams(topMarginDp = 2)
            binding.historyList.addView(line)
            return
        }
        for (item in invoice.lineItems.orEmpty()) {
            val row =
                LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = rowParams(topMarginDp = 2).apply { marginStart = dp(12) }
                }
            row.addView(textView(item.description.orEmpty(), colors.textSecondary, 12f), fillParams())
            row.addView(textView(text.dollars(item.amount), colors.textSecondary, 12f, tabular = true), trailingParams())
            binding.historyList.addView(row)
        }
    }

    // Views

    private fun addLine(
        value: String,
        muted: Boolean = false,
        bold: Boolean = false,
    ) {
        binding.billingLines.addView(
            textView(value, if (muted) colors.textSecondary else colors.textPrimary, 14f, bold = bold, tabular = true).apply {
                layoutParams = rowParams(topMarginDp = 10)
                setLineSpacing(0f, 1.1f)
            },
        )
    }

    private fun addBullet(value: String) {
        val bullet = SpannableString(value)
        bullet.setSpan(BulletSpan(dp(8), colors.textSecondary), 0, bullet.length, Spanned.SPAN_INCLUSIVE_EXCLUSIVE)
        binding.billingLines.addView(
            textView("", colors.textPrimary, 14f).apply {
                text = bullet
                layoutParams = rowParams(topMarginDp = 6).apply { marginStart = dp(4) }
                setLineSpacing(0f, 1.1f)
            },
        )
    }

    private fun addDivider(
        parent: LinearLayout,
        topMarginDp: Int,
    ) {
        parent.addView(
            View(this).apply {
                setBackgroundColor(colors.cardBorder)
                layoutParams =
                    LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(1)).apply {
                        topMargin = dp(topMarginDp)
                    }
            },
        )
    }

    private fun addRow(
        parent: LinearLayout,
        label: String,
        value: String,
        topMarginDp: Int,
        indented: Boolean = false,
    ) {
        val row =
            LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = rowParams(topMarginDp = topMarginDp).apply { if (indented) marginStart = dp(12) }
            }
        val size = if (indented) 13f else 14f
        val color = if (indented) colors.textSecondary else colors.textPrimary
        row.addView(
            textView(label, color, size).apply {
                // AiCreditsActivity.kt: a feed title stays on one line, but a rate or category name wraps rather than
                // losing its end at a large font size or in a longer language.
                if (indented) {
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                }
            },
            fillParams(),
        )
        row.addView(
            textView(value, color, size, bold = !indented, tabular = true).apply {
                // At most half the screen, so a long amount such as "1 credit per 50 stories" wraps before it squeezes its label.
                maxWidth = resources.displayMetrics.widthPixels / 2
                textAlignment = View.TEXT_ALIGNMENT_VIEW_END
            },
            trailingParams(),
        )
        parent.addView(row)
    }

    /** A site or a teammate's share in the X feeds group, both read alike (util/AiCreditsStatus.kt AiCreditsXUsageRow). */
    private fun addXUsageRow(
        parent: LinearLayout,
        row: AiCreditsXUsageRow,
    ) {
        val name = row.name ?: row.unnamed?.let(::getString).orEmpty()
        addRow(parent, name, text.credits(row.credits), topMarginDp = 4, indented = true)
    }

    private fun rowParams(topMarginDp: Int) =
        LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(topMarginDp)
        }

    private fun fillParams() = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)

    private fun trailingParams() =
        LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginStart = dp(8)
        }

    private fun textView(
        value: String,
        color: Int,
        sizeSp: Float,
        bold: Boolean = false,
        tabular: Boolean = false,
    ): TextView {
        // AiCreditsActivity.kt: AppCompatTextView, since only it reads the theme's fontFamily, so rows built here match the layout's text.
        val view = AppCompatTextView(this)
        // A feed title in Latin letters would otherwise align by its own direction, away from its amount in Arabic or Hebrew.
        view.textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        view.text = value
        view.setTextColor(color)
        view.textSize = sizeSp
        if (bold) view.typeface = medium ?: Typeface.DEFAULT_BOLD
        if (tabular) view.fontFeatureSettings = "tnum"
        return view
    }

    private fun styleViews() {
        binding.container.setBackgroundColor(colors.screenBackground)
        binding.refresh.setBackgroundColor(colors.screenBackground)
        listOf(binding.creditsCard, binding.ratesCard, binding.billingCard, binding.historyCard).forEach {
            it.background = rounded(colors.cardBackground, colors.cardBorder, radiusDp = 10)
        }
        listOf(binding.creditsTitle, binding.ratesTitle, binding.billingTitle, binding.historyTitle, binding.ratesEquals).forEach {
            it.setTextColor(colors.textPrimary)
            it.typeface = medium
        }
        listOf(
            binding.creditsMessage,
            binding.creditsPlanLine,
            binding.ratesEquals,
            binding.billingActivation,
            binding.limitLabel,
            binding.limitDollar,
            binding.limitReadOnly,
        ).forEach { it.setTextColor(colors.textPrimary) }
        listOf(
            binding.creditsSubtitle,
            binding.ratesSubtitle,
            binding.ratesNote,
            binding.ratesRelevanceNote,
            binding.limitHelp,
            binding.billingOffNote,
            binding.historyMessage,
        ).forEach { it.setTextColor(colors.textSecondary) }
        binding.limitInput.background = rounded(colors.inputBackground, colors.cardBorder, radiusDp = 6)
        binding.limitInput.setTextColor(colors.textPrimary)
        binding.limitInput.setHintTextColor(colors.textSecondary)
        listOf(binding.billingSetup, binding.creditsUpgrade).forEach {
            it.backgroundTintList = ColorStateList.valueOf(colors.accent)
            it.setTextColor(colors.accentText)
        }
        // Saving a limit and updating the card sit quieter than setting usage billing up, as on the web.
        listOf(binding.limitSave, binding.billingManage).forEach {
            it.backgroundTintList = ColorStateList.valueOf(colors.meterTrack)
            it.setTextColor(colors.textPrimary)
        }
        binding.billingCancel.setTextColor(colors.textSecondary)
    }

    private fun rounded(
        fill: Int,
        stroke: Int? = null,
        radiusDp: Int,
    ) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = dp(radiusDp).toFloat()
        setColor(fill)
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).roundToInt()

    private fun formatLimit(limit: Double?): String = UsageBilling.formatLimit(limit, text.locale)

    companion object {
        private const val STATE_ACTIVATION = "ai_credits_activation"
        private const val EXTRA_ACTION = "ai_credits_action"

        /** Opens the usage credits screen, going straight on to [action] once it has loaded. */
        @JvmStatic
        fun intent(
            context: Context,
            action: AiCreditsAction? = null,
        ): Intent = Intent(context, AiCreditsActivity::class.java).apply { action?.let { putExtra(EXTRA_ACTION, it.name) } }
    }
}
