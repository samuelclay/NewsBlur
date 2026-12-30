package com.newsblur.activity

import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.text.util.Linkify
import android.transition.AutoTransition
import android.transition.TransitionManager
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup
import android.view.accessibility.AccessibilityEvent
import android.widget.LinearLayout
import android.widget.TextView
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.graphics.Color as ComposeColor
import androidx.compose.ui.platform.ComposeView
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import androidx.core.view.AccessibilityDelegateCompat
import androidx.core.view.ViewCompat
import androidx.core.view.doOnLayout
import androidx.core.view.isVisible
import androidx.core.widget.NestedScrollView
import androidx.lifecycle.lifecycleScope
import com.android.billingclient.api.ProductDetails
import com.newsblur.R
import com.newsblur.databinding.ActivitySubscriptionBinding
import com.newsblur.databinding.ViewSubscriptionFeatureRowBinding
import com.newsblur.databinding.ViewSubscriptionTierBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.di.IconLoader
import com.newsblur.network.UserApi
import com.newsblur.subscription.ArchiveCardPlan
import com.newsblur.subscription.ArchiveCardStatus
import com.newsblur.subscription.ArchiveHoursToggle
import com.newsblur.subscription.ArchiveHoursToggleColors
import com.newsblur.subscription.ArchiveListenHours
import com.newsblur.subscription.SubscriptionManager
import com.newsblur.subscription.SubscriptionManagerImpl
import com.newsblur.subscription.SubscriptionsListener
import com.newsblur.subscription.TeamPlansColors
import com.newsblur.subscription.TeamPlansFollow
import com.newsblur.subscription.TeamPlansSection
import com.newsblur.subscription.archiveCardPlan
import com.newsblur.team.TeamCallouts
import com.newsblur.team.TeamDialogRules
import com.newsblur.util.AiCreditsFormat
import com.newsblur.util.AiCreditsPlan
import com.newsblur.util.AiCreditsStatus
import com.newsblur.util.AiCreditsText
import com.newsblur.util.AppConstants
import com.newsblur.util.BetterLinkMovementMethod
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.ImageLoader
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.UIUtils
import com.newsblur.view.AiCreditsMonthView
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch
import java.text.NumberFormat
import java.util.Currency
import java.util.Locale
import javax.inject.Inject
import kotlin.math.roundToInt

private data class SubscriptionFeature(
    val titleRes: Int,
    val iconRes: Int,
    val colorRes: Int,
    val upcoming: Boolean = false,
    /** The Listen line that carries the Premium Archive card's one or ten hours toggle (ArchiveHoursToggle.kt). */
    val listenHoursToggle: Boolean = false,
    // A plurals titleRes filled in with this plan's monthly credits as the server sends them
    // (AiCreditsStatus.planCredits), or [withoutCreditsRes] until the app has heard them.
    val credits: AiCreditsPlan? = null,
    val withoutCreditsRes: Int = 0,
)

private data class SubscriptionTierConfig(
    val headerTitleRes: Int,
    val purchaseTitleRes: Int,
    val headerIconRes: Int,
    val gradientStartRes: Int,
    val gradientEndRes: Int,
    val productId: String,
    val features: List<SubscriptionFeature>,
    val showDogImage: Boolean = false,
)

private data class ActiveSubscriptionState(
    val renewalMessage: String? = null,
    val isPremium: Boolean = false,
    val isArchive: Boolean = false,
    val isArchiveExtra: Boolean = false,
    val isPro: Boolean = false,
) {
    val hasAnySubscription: Boolean
        get() = isPremium || isArchive || isPro
}

private data class SubscriptionPalette(
    val background: Int,
    val cardBackground: Int,
    val secondaryBackground: Int,
    val primaryText: Int,
    val secondaryText: Int,
    val border: Int,
)

private sealed class TierUiState {
    data class Active(
        val messageRes: Int,
        val showManage: Boolean,
        val manageProductId: String? = null,
        // SubscriptionActivity.kt: words of their own in place of messageRes, such as the team plan that includes this one.
        val messageText: String? = null,
    ) : TierUiState()

    data class Purchase(
        val subtitleRes: Int? = null,
    ) : TierUiState()
}

@AndroidEntryPoint
class SubscriptionActivity : NbActivity() {
    @IconLoader
    @Inject
    lateinit var iconLoader: ImageLoader

    @Inject
    lateinit var userApi: UserApi

    private lateinit var binding: ActivitySubscriptionBinding
    private lateinit var bindingPremium: ViewSubscriptionTierBinding
    private lateinit var bindingArchive: ViewSubscriptionTierBinding
    private lateinit var bindingPro: ViewSubscriptionTierBinding
    private lateinit var subscriptionManager: SubscriptionManager

    // SubscriptionActivity.kt: the "For teams" row, which hears what Google Play says of the own plan.
    private var teamPlans: TeamPlansSection? = null
    private lateinit var palette: SubscriptionPalette

    private var billingErrorMessage: String? = null
    private var availableSubscriptions: Map<String, ProductDetails> = emptyMap()
    private var activeSubscriptionState = ActiveSubscriptionState()
    private val creditsText by lazy { AiCreditsText(this) }

    private var archiveListenTitle: TextView? = null
    private var archiveHoursToggle: ComposeView? = null
    private val archiveHoursShown = mutableStateOf(ArchiveListenHours.ONE)
    private val archiveHoursCaptions = mutableStateOf<Map<ArchiveListenHours, String>>(emptyMap())

    /** Null until the toggle is touched, so the card follows the account's own plan as it loads. */
    private var chosenArchiveHours: ArchiveListenHours? = null

    private val premiumTier =
        SubscriptionTierConfig(
            headerTitleRes = R.string.premium_subscription_header,
            purchaseTitleRes = R.string.premium_subscription_title,
            headerIconRes = R.drawable.ic_star_active,
            gradientStartRes = R.color.premium_gold,
            gradientEndRes = R.color.premium_gold_light,
            productId = AppConstants.PREMIUM_SUB_ID,
            features =
                listOf(
                    SubscriptionFeature(R.string.premium_enable_sites, R.drawable.ic_sheets, R.color.premium_feature_blue),
                    SubscriptionFeature(R.string.premium_sync, R.drawable.ic_bolt, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.premium_read_by_folder, R.drawable.ic_magazine, R.color.premium_feature_orange),
                    SubscriptionFeature(R.string.premium_search, R.drawable.ic_search, R.color.premium_feature_purple),
                    SubscriptionFeature(R.string.premium_searchable_tags, R.drawable.ic_tag, R.color.premium_feature_pink),
                    SubscriptionFeature(R.string.premium_privacy_options, R.drawable.ic_privacy, R.color.premium_feature_green),
                    SubscriptionFeature(R.string.premium_custom_rss, R.drawable.ic_rss, R.color.premium_feature_orange),
                    SubscriptionFeature(R.string.premium_text_view, R.drawable.ic_file_edit, R.color.premium_feature_cyan),
                    SubscriptionFeature(R.string.premium_discover_related, R.drawable.ic_world, R.color.premium_feature_teal),
                    SubscriptionFeature(
                        R.plurals.premium_ai_credits,
                        R.drawable.ic_ai_text_filter,
                        R.color.premium_feature_purple,
                        credits = AiCreditsPlan.PREMIUM,
                        withoutCreditsRes = R.string.premium_ai_classifiers,
                    ),
                    SubscriptionFeature(R.string.premium_shiloh, R.drawable.ic_dining, R.color.premium_feature_brown),
                ),
            showDogImage = true,
        )

    private val archiveTier =
        SubscriptionTierConfig(
            headerTitleRes = R.string.archive_subscription_header,
            purchaseTitleRes = R.string.archive_subscription_title,
            headerIconRes = R.drawable.ic_cabinet,
            gradientStartRes = R.color.premium_archive_purple,
            gradientEndRes = R.color.premium_archive_purple_light,
            productId = AppConstants.PREMIUM_ARCHIVE_SUB_ID,
            features =
                listOf(
                    SubscriptionFeature(R.string.archive_everything_premium, R.drawable.ic_burst, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.archive_enable_sites, R.drawable.ic_sheets, R.color.premium_feature_blue),
                    SubscriptionFeature(R.string.archive_web_feeds, R.drawable.ic_web_feed, R.color.premium_feature_purple),
                    SubscriptionFeature(R.string.archive_feed_login, R.drawable.ic_feed_login, R.color.premium_feature_teal),
                    SubscriptionFeature(R.string.archive_listen, R.drawable.ic_listen, R.color.premium_feature_cyan, listenHoursToggle = true),
                    SubscriptionFeature(R.string.archive_ask_ai, android.R.drawable.ic_menu_help, R.color.premium_feature_ai),
                    SubscriptionFeature(
                        R.plurals.plan_ai_credits,
                        R.drawable.ic_ai_text_filter,
                        R.color.premium_feature_purple,
                        credits = AiCreditsPlan.ARCHIVE,
                        withoutCreditsRes = R.string.plan_ai_credits_more,
                    ),
                    SubscriptionFeature(R.string.archive_train_folder, R.drawable.ic_folder, R.color.premium_feature_mint),
                    SubscriptionFeature(R.string.relevance_archive_feature, R.drawable.ic_arrow_up, R.color.premium_feature_indigo),
                    SubscriptionFeature(R.string.archive_train_globally, R.drawable.ic_world, R.color.premium_feature_indigo),
                    SubscriptionFeature(R.string.archive_daily_briefing, R.drawable.ic_briefing_cutout, R.color.premium_feature_orange),
                    SubscriptionFeature(R.string.archive_story_searchable_forever, R.drawable.ic_cabinet, R.color.premium_feature_purple),
                    SubscriptionFeature(R.string.archive_cluster_stories, R.drawable.ic_stack, R.color.premium_feature_green),
                    SubscriptionFeature(R.string.archive_train_full_text, R.drawable.ic_feed_train, R.color.premium_feature_cyan),
                    SubscriptionFeature(R.string.archive_classifier_notifications, R.drawable.ic_notifications, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.archive_marked_as_read, R.drawable.ic_read_check, R.color.premium_feature_blue),
                    SubscriptionFeature(R.string.archive_customize_auto_read, android.R.drawable.ic_menu_manage, R.color.premium_feature_green),
                    SubscriptionFeature(R.string.archive_back_filled, R.drawable.ic_quad, R.color.premium_feature_teal),
                    SubscriptionFeature(R.string.archive_discover_related, R.drawable.ic_world, R.color.premium_feature_teal),
                    SubscriptionFeature(R.string.archive_export_trained_stories, R.drawable.ic_cloud_upload, R.color.premium_feature_orange),
                    SubscriptionFeature(R.string.archive_stories_unread_forever, R.drawable.ic_calendar, R.color.premium_feature_red),
                    SubscriptionFeature(R.string.archive_filter_by_date_range, R.drawable.ic_calendar, R.color.premium_feature_pink),
                    SubscriptionFeature(R.string.archive_mcp, R.drawable.ic_mcp_agent, R.color.premium_feature_indigo),
                ),
        )

    private val archiveExtraTier =
        archiveTier.copy(
            headerTitleRes = R.string.archive_extra_subscription_header,
            purchaseTitleRes = R.string.archive_extra_subscription_title,
            productId = AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID,
        )

    private val proTier =
        SubscriptionTierConfig(
            headerTitleRes = R.string.pro_subscription_header,
            purchaseTitleRes = R.string.pro_subscription_title,
            headerIconRes = R.drawable.ic_burst,
            gradientStartRes = R.color.premium_pro_orange,
            gradientEndRes = R.color.premium_pro_orange_light,
            productId = AppConstants.PREMIUM_PRO_SUB_ID,
            features =
                listOf(
                    SubscriptionFeature(R.string.pro_everything_archive, R.drawable.ic_burst, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.pro_enable_sites, R.drawable.ic_sheets, R.color.premium_feature_green),
                    SubscriptionFeature(R.string.pro_all_feeds_fetched, R.drawable.ic_bolt, R.color.premium_feature_orange),
                    SubscriptionFeature(R.string.pro_listen, R.drawable.ic_listen, R.color.premium_feature_cyan),
                    SubscriptionFeature(
                        R.plurals.plan_ai_credits,
                        R.drawable.ic_ai_text_filter,
                        R.color.premium_feature_purple,
                        credits = AiCreditsPlan.PRO,
                        withoutCreditsRes = R.string.plan_ai_credits_more,
                    ),
                    SubscriptionFeature(R.string.pro_regex_train, android.R.drawable.ic_menu_edit, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.pro_oauth_applications, android.R.drawable.ic_lock_lock, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.pro_priority_support, android.R.drawable.ic_menu_call, R.color.premium_feature_yellow),
                    SubscriptionFeature(R.string.pro_natural_language_search, R.drawable.ic_search_2, R.color.premium_feature_gray, upcoming = true),
                ),
        )

    private val subscriptionManagerListener =
        object : SubscriptionsListener {
            override fun onActiveSubscription(
                renewalMessage: String?,
                isPremium: Boolean,
                isArchive: Boolean,
                isArchiveExtra: Boolean,
                isPro: Boolean,
            ) {
                runOnUiThread {
                    activeSubscriptionState =
                        ActiveSubscriptionState(
                            renewalMessage = renewalMessage,
                            isPremium = isPremium,
                            isArchive = isArchive,
                            isArchiveExtra = isArchiveExtra,
                            isPro = isPro,
                        )
                    renderSubscriptionTiers()
                }
            }

            override fun onAvailableSubscriptions(productDetails: List<ProductDetails>) {
                runOnUiThread {
                    billingErrorMessage = null
                    availableSubscriptions = productDetails.associateBy { it.productId }
                    renderSubscriptionTiers()
                }
            }

            override fun onBillingConnectionReady() {
                subscriptionManager.syncSubscriptionState()
                // SubscriptionActivity.kt: a read only, so the team row can tell a teammate their own plan still renews.
                lifecycleScope.launch {
                    val renews = subscriptionManager.activeSubscriptionRenews()
                    teamPlans?.ownPlanRead(renews)
                }
            }

            override fun onBillingConnectionError(message: String?) {
                runOnUiThread {
                    billingErrorMessage = message ?: getString(R.string.subscription_details_error)
                    renderSubscriptionTiers()
                }
            }
        }

    override fun onCreate(savedInstanceState: android.os.Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivitySubscriptionBinding.inflate(layoutInflater)
        bindingPremium = ViewSubscriptionTierBinding.bind(binding.containerPremiumSubscription.root)
        bindingArchive = ViewSubscriptionTierBinding.bind(binding.containerArchiveSubscription.root)
        bindingPro = ViewSubscriptionTierBinding.bind(binding.containerProSubscription.root)
        palette = buildPalette()
        chosenArchiveHours =
            savedInstanceState?.getString(STATE_ARCHIVE_HOURS)?.let { name ->
                ArchiveListenHours.entries.firstOrNull { it.name == name }
            }
        applyView(binding)
        setupUI()
        populateFeatureRows(bindingPremium, premiumTier.features)
        populateFeatureRows(bindingArchive, archiveTier.features)
        populateFeatureRows(bindingPro, proTier.features)
        renderSubscriptionTiers()
        setupBilling()
        setupTeamPlans()
        setupProTeamCallout()
        // SubscriptionActivity.kt: opened from a callout (TeamCallouts.kt), at the "For teams" row.
        followTeamPlans(
            TeamPlansFollow(
                askedForRow = intent.getBooleanExtra(TeamCallouts.EXTRA_SHOW_TEAM_PLANS, false),
                recreated = savedInstanceState != null,
                touchSlop = ViewConfiguration.get(this).scaledTouchSlop.toFloat(),
            ),
        )
    }

    /**
     * Under the Premium Pro card, for an account on no team (TeamCallouts.kt), the line whose last words bring the "For
     * teams" row into view, as the web's reader_premium_upgrade.js make_pro_team_link. It shows only while that row
     * does (setupTeamPlans), so it never leads to nothing. The whole line is the button, the size of a touch target.
     */
    private fun setupProTeamCallout() {
        val line = binding.textProTeamCallout
        line.isVisible =
            binding.containerTeamPlans.isVisible &&
            TeamCallouts.shown(prefsRepo.getTeamPlanViewer(), prefsRepo.hasStoredTeamState())
        if (!line.isVisible) return
        val button = getString(R.string.team_callout_see_team)
        val text = getString(R.string.team_callout_pro_line, button)
        line.text =
            SpannableString(text).apply {
                val start = text.indexOf(button)
                if (start >= 0) {
                    setSpan(ForegroundColorSpan(palette.primaryText), start, start + button.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    setSpan(StyleSpan(Typeface.BOLD), start, start + button.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                }
            }
        line.setTextColor(palette.secondaryText)
        line.setOnClickListener { binding.container.smoothScrollTo(0, binding.containerTeamPlans.top) }
    }

    // SubscriptionActivity.kt: whether the screen keeps the "For teams" row at its top while the cards above change
    // height, which TeamPlansFollow.kt decides from what the reader does; null when nothing asked for the row.
    private var teamPlansFollow: TeamPlansFollow? = null

    private fun followTeamPlans(follow: TeamPlansFollow) {
        if (!follow.following) return
        teamPlansFollow = follow
        binding.container.setOnScrollChangeListener(NestedScrollView.OnScrollChangeListener { _, _, _, _, _ -> follow.scrolled() })
        // SubscriptionActivity.kt: a screen reader's scroll, which comes with no touch, wheel or key; the scroll view
        // still takes and describes every action itself (AccessibilityActionScrollView.kt).
        binding.container.onAccessibilityAction = { action, accepted -> follow.accessibilityAction(action, accepted) }
        watchAccessibilityFocus(follow)
        // SubscriptionActivity.kt: each scroll waits for the layout that moved the row to end.
        binding.containerTeamPlans.addOnLayoutChangeListener { _, _, top, _, _, _, oldTop, _, _ ->
            if (top != oldTop) binding.container.post { scrollToTeamPlans(follow) }
        }
        binding.containerTeamPlans.doOnLayout { binding.container.post { scrollToTeamPlans(follow) } }
    }

    /**
     * Tells TeamPlansFollow.kt where accessibility focus moves on the screen: the focused view's event passes up
     * through the screen's column, whose child it came through says whether it is in the "For teams" row. The column
     * is a plain LinearLayout with no accessibility delegate of its own; should it ever have one, this leaves it alone.
     * Every event goes on up as before.
     */
    private fun watchAccessibilityFocus(follow: TeamPlansFollow) {
        val column = binding.container.getChildAt(0) ?: return
        if (ViewCompat.hasAccessibilityDelegate(column)) return
        ViewCompat.setAccessibilityDelegate(
            column,
            object : AccessibilityDelegateCompat() {
                override fun onRequestSendAccessibilityEvent(
                    host: ViewGroup,
                    child: View,
                    event: AccessibilityEvent,
                ): Boolean {
                    if (event.eventType == AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED) {
                        follow.accessibilityFocused(inRow = child === binding.containerTeamPlans)
                    }
                    return super.onRequestSendAccessibilityEvent(host, child, event)
                }
            },
        )
    }

    private fun scrollToTeamPlans(follow: TeamPlansFollow) {
        val target = follow.correction(binding.containerTeamPlans.top) ?: return
        binding.container.scrollTo(0, target)
    }

    // SubscriptionActivity.kt: what the reader does, which TeamPlansFollow.kt tells from the scroll view's own moves:
    // every touch, a mouse wheel's scroll and the keys that scroll the screen. Each is passed on unchanged.
    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        teamPlansFollow?.touch(event.actionMasked, event.rawY)
        return super.dispatchTouchEvent(event)
    }

    override fun dispatchGenericMotionEvent(event: MotionEvent): Boolean {
        teamPlansFollow?.genericMotion(event.actionMasked)
        return super.dispatchGenericMotionEvent(event)
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        teamPlansFollow?.key(event.action, event.keyCode)
        return super.dispatchKeyEvent(event)
    }

    // SubscriptionActivity.kt: the "For teams" row (TeamPlansSection.kt): the team plans' rates and what this account
    // has with them. Team plans are bought on the web only, so the row sells nothing.
    private fun setupTeamPlans() {
        binding.containerTeamPlans.isVisible = true
        val section =
            TeamPlansSection(
                activity = this,
                container = binding.containerTeamPlans,
                colors =
                    TeamPlansColors(
                        cardBackground = palette.cardBackground,
                        secondaryBackground = palette.secondaryBackground,
                        primaryText = palette.primaryText,
                        secondaryText = palette.secondaryText,
                        border = palette.border,
                    ),
                prefsRepo = prefsRepo,
                openPlaySubscriptions = { openSubscriptionManagement(null) },
            )
        teamPlans = section
        section.render()
    }

    override fun onSaveInstanceState(outState: android.os.Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(STATE_ARCHIVE_HOURS, chosenArchiveHours?.name)
    }

    private fun setupUI() {
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.subscription_toolbar_title), true)

        binding.container.setBackgroundColor(palette.background)
        binding.textNoSubscriptions.setTextColor(palette.secondaryText)
        binding.textPolicies.setTextColor(palette.secondaryText)

        BetterLinkMovementMethod
            .linkify(Linkify.WEB_URLS, binding.textPolicies)
            .setOnLinkClickListener { _, url ->
                UIUtils.handleUri(this@SubscriptionActivity, prefsRepo, Uri.parse(url))
                true
            }
        binding.textPolicies.text = UIUtils.fromHtml(getString(R.string.premium_policies))
        binding.buttonAiCredits.setOnClickListener { startActivity(Intent(this, AiCreditsActivity::class.java)) }
    }

    override fun onResume() {
        super.onResume()
        renderAiCreditsCard()
    }

    // SubscriptionActivity.kt: a plan's monthly usage credits come with the Play subscriptions
    // above, so the card shows the month here and opens AiCreditsActivity.kt for the rest.
    private fun renderAiCreditsCard() {
        val credits = prefsRepo.getAiCredits()
        binding.containerAiCredits.isVisible = AiCreditsStatus.showsMonth(credits)
        if (credits == null || !binding.containerAiCredits.isVisible) return
        val colors = AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this))
        binding.containerAiCredits.setCardBackgroundColor(palette.cardBackground)
        binding.containerAiCredits.strokeColor = palette.border
        binding.textAiCreditsTitle.setTextColor(palette.primaryText)
        // The pause or pace alone: the Premium screen offers nothing outside Google Play, and is
        // itself where an upgrade happens.
        binding.monthAiCredits.bind(
            credits,
            colors,
            creditsText,
            AiCreditsMonthView.Options(
                compact = true,
                description = AiCreditsStatus.describe(credits, offersBilling = false),
                showsUpgrade = false,
                isPro = prefsRepo.getIsPro(),
                isArchive = prefsRepo.getIsArchive(),
                teamViewer = prefsRepo.getTeamPlanViewer(),
            ),
        )
        binding.buttonAiCredits.backgroundTintList = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.positive))
        binding.buttonAiCredits.setTextColor(ContextCompat.getColor(this, R.color.white))
    }

    private fun setupBilling() {
        subscriptionManager =
            SubscriptionManagerImpl(
                context = this,
                userApi = userApi,
                prefRepository = prefsRepo,
                syncServiceState = syncServiceState,
                scope = lifecycleScope,
            )
        subscriptionManager.startBillingConnection(subscriptionManagerListener)
    }

    private fun renderSubscriptionTiers() {
        val archivePlan =
            archiveCardPlan(
                isPremium = activeSubscriptionState.isPremium,
                isArchive = activeSubscriptionState.isArchive,
                isArchiveExtra = activeSubscriptionState.isArchiveExtra,
                isPro = activeSubscriptionState.isPro,
                extraOffered = isPurchasable(AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID),
                chosenHours = chosenArchiveHours,
            )
        renderTier(bindingPremium, premiumTier, premiumUiState())
        renderArchiveListenLine(archivePlan)
        renderTier(
            bindingArchive,
            if (archivePlan.hours == ArchiveListenHours.TEN) archiveExtraTier else archiveTier,
            archiveUiState(archivePlan),
        )
        renderTier(bindingPro, proTier, proUiState())

        binding.textNoSubscriptions.isVisible =
            billingErrorMessage != null && availableSubscriptions.isEmpty() && !activeSubscriptionState.hasAnySubscription
    }

    private fun renderTier(
        tierBinding: ViewSubscriptionTierBinding,
        config: SubscriptionTierConfig,
        uiState: TierUiState,
    ) {
        styleTierCard(tierBinding, config)

        if (config.showDogImage) {
            iconLoader.displayImage(AppConstants.LYRIC_PHOTO_URL, tierBinding.imgDog)
        }

        when (uiState) {
            is TierUiState.Active -> showActiveState(tierBinding, config, uiState)
            is TierUiState.Purchase -> showPurchaseState(tierBinding, config, uiState)
        }
    }

    private fun styleTierCard(
        tierBinding: ViewSubscriptionTierBinding,
        config: SubscriptionTierConfig,
    ) {
        tierBinding.root.setCardBackgroundColor(palette.cardBackground)
        tierBinding.root.strokeColor = palette.border
        tierBinding.containerHeader.background =
            createGradientDrawable(
                ContextCompat.getColor(this, config.gradientStartRes),
                ContextCompat.getColor(this, config.gradientEndRes),
                cornerRadiusDp = 0,
            )
        tierBinding.imgHeaderIcon.setImageResource(config.headerIconRes)
        tierBinding.imgHeaderIcon.imageTintList = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.white))
        tierBinding.textHeader.setText(config.headerTitleRes)
        tierBinding.containerDogImage.isVisible = config.showDogImage
        tierBinding.containerDogImage.setBackgroundColor(palette.secondaryBackground)
        tierBinding.containerStatus.setBackgroundColor(palette.secondaryBackground)
        tierBinding.imgDog.strokeColor = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.premium_gold))
        tierBinding.textLoading.setTextColor(palette.secondaryText)
        tierBinding.textActiveMessage.setTextColor(palette.primaryText)
        tierBinding.textActiveRenewal.setTextColor(palette.secondaryText)
        tierBinding.buttonManageSubscription.setTextColor(ContextCompat.getColor(this, R.color.white))
        tierBinding.buttonManageSubscription.backgroundTintList = ColorStateList.valueOf(palette.secondaryText)
    }

    private fun populateFeatureRows(
        tierBinding: ViewSubscriptionTierBinding,
        features: List<SubscriptionFeature>,
    ) {
        val inflater = LayoutInflater.from(this)
        tierBinding.containerFeatures.removeAllViews()

        features.forEachIndexed { index, feature ->
            val featureBinding = ViewSubscriptionFeatureRowBinding.inflate(inflater, tierBinding.containerFeatures, false)
            val iconColor = ContextCompat.getColor(this, feature.colorRes)

            val credits = feature.credits?.let { AiCreditsStatus.planCredits(prefsRepo.getAiCredits(), it) }
            when {
                credits != null ->
                    featureBinding.textTitle.text =
                        resources.getQuantityString(feature.titleRes, AiCreditsFormat.pluralCount(credits), creditsText.credits(credits))
                feature.credits != null -> featureBinding.textTitle.setText(feature.withoutCreditsRes)
                else -> featureBinding.textTitle.setText(feature.titleRes)
            }
            featureBinding.textTitle.setTextColor(if (feature.upcoming) palette.secondaryText else palette.primaryText)
            featureBinding.textUpcoming.setTextColor(palette.secondaryText)
            featureBinding.textUpcoming.isVisible = feature.upcoming
            featureBinding.imgIcon.setImageResource(feature.iconRes)
            featureBinding.imgIcon.imageTintList = ColorStateList.valueOf(iconColor)
            featureBinding.containerIcon.background =
                createCircleDrawable(
                    iconColor = iconColor,
                    alphaFraction = if (feature.upcoming) 0.08f else 0.15f,
                )
            featureBinding.root.alpha = if (feature.upcoming) 0.6f else 1f
            if (feature.listenHoursToggle) attachArchiveHoursToggle(featureBinding)

            tierBinding.containerFeatures.addView(featureBinding.root)

            if (index < features.lastIndex) {
                tierBinding.containerFeatures.addView(createDivider())
            }
        }
    }

    private fun attachArchiveHoursToggle(row: ViewSubscriptionFeatureRowBinding) {
        val toggleColors = archiveHoursToggleColors()
        archiveListenTitle = row.textTitle
        archiveHoursToggle =
            ComposeView(this).apply {
                isVisible = false
                layoutParams =
                    LinearLayout
                        .LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
                        .apply { topMargin = dp(10) }
                setContent {
                    ArchiveHoursToggle(
                        selected = archiveHoursShown.value,
                        captions = archiveHoursCaptions.value,
                        colors = toggleColors,
                        onSelect = ::chooseArchiveHours,
                    )
                }
            }
        row.containerText.addView(archiveHoursToggle)
    }

    private fun chooseArchiveHours(hours: ArchiveListenHours) {
        if (hours == archiveHoursShown.value) return
        chosenArchiveHours = hours
        TransitionManager.beginDelayedTransition(binding.container, AutoTransition().setDuration(220))
        renderSubscriptionTiers()
    }

    private fun renderArchiveListenLine(plan: ArchiveCardPlan) {
        archiveListenTitle?.setText(if (plan.hours == ArchiveListenHours.TEN) R.string.archive_extra_listen else R.string.archive_listen)
        archiveHoursToggle?.isVisible = plan.showsHoursToggle
        archiveHoursShown.value = plan.hours
        archiveHoursCaptions.value =
            ArchiveListenHours.entries
                .mapNotNull { hours ->
                    val caption =
                        if (hours == plan.ownedHours) {
                            getString(R.string.subscription_current_plan)
                        } else {
                            firstPricingPhase(hours.productId)?.let(::formatShortPricing)
                        }
                    caption?.let { hours to it }
                }.toMap()
    }

    private fun createDivider(): View =
        View(this).apply {
            setBackgroundColor(palette.border)
            layoutParams =
                android.widget.LinearLayout.LayoutParams(
                    android.widget.LinearLayout.LayoutParams.MATCH_PARENT,
                    dp(1),
                ).apply {
                    marginStart = dp(52)
                    marginEnd = dp(16)
                }
        }

    private fun showActiveState(
        tierBinding: ViewSubscriptionTierBinding,
        config: SubscriptionTierConfig,
        uiState: TierUiState.Active,
    ) {
        tierBinding.textLoading.isVisible = false
        tierBinding.containerPurchase.isVisible = false
        tierBinding.containerActivated.isVisible = true
        tierBinding.imgActiveIcon.imageTintList = ColorStateList.valueOf(ContextCompat.getColor(this, config.gradientStartRes))
        tierBinding.textActiveMessage.text = uiState.messageText ?: getString(uiState.messageRes)
        // SubscriptionActivity.kt: a plan a team includes has no renewal of its own to show.
        val renewal = activeSubscriptionState.renewalMessage.takeIf { uiState.messageText == null }
        tierBinding.textActiveRenewal.text = renewal
        tierBinding.textActiveRenewal.isVisible = !renewal.isNullOrBlank()
        tierBinding.buttonManageSubscription.isVisible = uiState.showManage
        tierBinding.buttonManageSubscription.setOnClickListener(
            if (uiState.showManage) {
                View.OnClickListener { openSubscriptionManagement(uiState.manageProductId) }
            } else {
                null
            },
        )
        tierBinding.buttonPurchase.setOnClickListener(null)
    }

    private fun showPurchaseState(
        tierBinding: ViewSubscriptionTierBinding,
        config: SubscriptionTierConfig,
        uiState: TierUiState.Purchase,
    ) {
        val productDetails = availableSubscriptions[config.productId]
        val productOffer = productDetails?.subscriptionOfferDetails?.firstOrNull()
        val pricingPhase = productOffer?.pricingPhases?.pricingPhaseList?.firstOrNull()

        if (productDetails == null || productOffer == null || pricingPhase == null) {
            tierBinding.containerActivated.isVisible = false
            tierBinding.containerPurchase.isVisible = false
            tierBinding.textLoading.isVisible = true
            tierBinding.textLoading.text =
                when {
                    billingErrorMessage != null -> billingErrorMessage
                    availableSubscriptions.isNotEmpty() -> getString(R.string.subscription_unavailable)
                    else -> getString(R.string.loading)
                }
            return
        }

        tierBinding.containerActivated.isVisible = false
        tierBinding.textLoading.isVisible = false
        tierBinding.containerPurchase.isVisible = true
        tierBinding.textPurchaseTitle.text =
            productDetails.name.takeUnless { it.isBlank() } ?: getString(config.purchaseTitleRes)
        tierBinding.textPurchasePrice.text = formatProductPricing(pricingPhase)
        tierBinding.textPurchaseSubtitle.isVisible = uiState.subtitleRes != null
        uiState.subtitleRes?.let(tierBinding.textPurchaseSubtitle::setText)

        tierBinding.buttonPurchase.background =
            createGradientDrawable(
                startColor = ContextCompat.getColor(this, config.gradientStartRes),
                endColor = ContextCompat.getColor(this, config.gradientEndRes),
                cornerRadiusDp = 14,
            )
        tierBinding.buttonPurchase.elevation = dpF(8)
        tierBinding.buttonPurchase.setOnClickListener {
            subscriptionManager.purchaseSubscription(this, productDetails, productOffer)
        }
        tierBinding.buttonManageSubscription.setOnClickListener(null)
    }

    /**
     * The plans of one's own for someone on a team, which carries Premium Pro: each says the team's plan includes it,
     * with nothing to manage here (the web's team_plans.personal_card). Null for an account on no team.
     */
    private fun teamIncludes(pro: Boolean): TierUiState? {
        val teamPlan = prefsRepo.getTeamPlanViewer().teamPlan ?: return null
        val name = getString(TeamDialogRules.planName(teamPlan))
        return TierUiState.Active(
            messageRes = R.string.premium_pro_includes_above,
            showManage = false,
            messageText = getString(if (pro) R.string.team_plans_pro_included else R.string.team_plans_includes_above, name),
        )
    }

    private fun premiumUiState(): TierUiState =
        teamIncludes(pro = false) ?: when {
            activeSubscriptionState.isPro ->
                TierUiState.Active(
                    messageRes = R.string.premium_pro_includes_above,
                    showManage = false,
                )

            activeSubscriptionState.isArchiveExtra ->
                TierUiState.Active(
                    messageRes = R.string.premium_archive_extra_includes_above,
                    showManage = false,
                )

            activeSubscriptionState.isArchive ->
                TierUiState.Active(
                    messageRes = R.string.premium_archive_includes_above,
                    showManage = false,
                )

            activeSubscriptionState.isPremium ->
                TierUiState.Active(
                    messageRes = R.string.premium_subscription_active,
                    showManage = true,
                    manageProductId = AppConstants.PREMIUM_SUB_ID,
                )

            else -> TierUiState.Purchase()
        }

    private fun archiveUiState(plan: ArchiveCardPlan): TierUiState =
        teamIncludes(pro = false) ?: when (plan.status) {
            ArchiveCardStatus.OWNED ->
                TierUiState.Active(
                    messageRes =
                        if (plan.hours == ArchiveListenHours.TEN) {
                            R.string.archive_extra_subscription_active
                        } else {
                            R.string.archive_subscription_active
                        },
                    showManage = true,
                    manageProductId = plan.hours.productId,
                )

            ArchiveCardStatus.INCLUDED_IN_PRO ->
                TierUiState.Active(
                    messageRes = R.string.premium_pro_includes_above,
                    showManage = false,
                )

            ArchiveCardStatus.INCLUDED_IN_ARCHIVE_EXTRA ->
                TierUiState.Active(
                    messageRes = R.string.premium_archive_extra_includes_above,
                    showManage = false,
                )

            ArchiveCardStatus.UPGRADE_FROM_ARCHIVE ->
                TierUiState.Purchase(
                    subtitleRes = R.string.subscription_upgrade_from_archive,
                )

            ArchiveCardStatus.UPGRADE_FROM_PREMIUM ->
                TierUiState.Purchase(
                    subtitleRes = R.string.subscription_upgrade_from_premium,
                )

            ArchiveCardStatus.PURCHASE -> TierUiState.Purchase()
        }

    private fun proUiState(): TierUiState =
        teamIncludes(pro = true) ?: when {
            activeSubscriptionState.isPro ->
                TierUiState.Active(
                    messageRes = R.string.pro_subscription_active,
                    showManage = true,
                    manageProductId = AppConstants.PREMIUM_PRO_SUB_ID,
                )

            activeSubscriptionState.isArchive ->
                TierUiState.Purchase(
                    subtitleRes = R.string.subscription_upgrade_from_archive,
                )

            activeSubscriptionState.isPremium ->
                TierUiState.Purchase(
                    subtitleRes = R.string.subscription_upgrade_from_premium,
                )

            else -> TierUiState.Purchase()
        }

    private fun openSubscriptionManagement(productId: String?) {
        val uri =
            Uri
                .parse("https://play.google.com/store/account/subscriptions")
                .buildUpon()
                .appendQueryParameter("package", packageName)
                .apply {
                    if (!productId.isNullOrBlank()) {
                        appendQueryParameter("sku", productId)
                    }
                }.build()
        UIUtils.handleUri(this, prefsRepo, uri)
    }

    private fun firstPricingPhase(productId: String): ProductDetails.PricingPhase? =
        availableSubscriptions[productId]
            ?.subscriptionOfferDetails
            ?.firstOrNull()
            ?.pricingPhases
            ?.pricingPhaseList
            ?.firstOrNull()

    private fun isPurchasable(productId: String): Boolean = firstPricingPhase(productId) != null

    /** "$159.00/year", short enough for a toggle segment's caption. */
    private fun formatShortPricing(pricing: ProductDetails.PricingPhase): String =
        when (pricing.billingPeriod) {
            "P1Y" -> getString(R.string.subscription_price_per_year, pricing.formattedPrice)
            "P1M" -> getString(R.string.subscription_price_monthly, pricing.formattedPrice)
            else -> getString(R.string.subscription_price_generic, pricing.formattedPrice, readableBillingPeriod(pricing.billingPeriod))
        }

    private fun formatProductPricing(pricing: ProductDetails.PricingPhase): String {
        val formattedPrice = pricing.formattedPrice
        return when (pricing.billingPeriod) {
            "P1Y" -> {
                val monthlyPrice = formatCurrency(pricing.priceAmountMicros / 12.0, pricing.priceCurrencyCode)
                getString(R.string.subscription_price_yearly, formattedPrice, monthlyPrice)
            }

            "P1M" -> getString(R.string.subscription_price_monthly, formattedPrice)
            else -> getString(R.string.subscription_price_generic, formattedPrice, readableBillingPeriod(pricing.billingPeriod))
        }
    }

    private fun formatCurrency(
        amountMicros: Double,
        currencyCode: String,
    ): String {
        val formatter = NumberFormat.getCurrencyInstance(Locale.getDefault())
        formatter.currency = Currency.getInstance(currencyCode)
        return formatter.format(amountMicros / 1_000_000.0)
    }

    private fun readableBillingPeriod(billingPeriod: String): String =
        when {
            billingPeriod.contains("Y") -> "year"
            billingPeriod.contains("M") -> "month"
            billingPeriod.contains("W") -> "week"
            else -> billingPeriod.removePrefix("P").lowercase(Locale.getDefault())
        }

    private fun createGradientDrawable(
        startColor: Int,
        endColor: Int,
        cornerRadiusDp: Int,
    ): GradientDrawable =
        GradientDrawable(
            GradientDrawable.Orientation.LEFT_RIGHT,
            intArrayOf(startColor, endColor),
        ).apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dpF(cornerRadiusDp)
        }

    private fun createCircleDrawable(
        iconColor: Int,
        alphaFraction: Float,
    ): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(ColorUtils.setAlphaComponent(iconColor, (255 * alphaFraction).roundToInt()))
        }

    private fun buildPalette(): SubscriptionPalette {
        return when (prefsRepo.getResolvedTheme(this)) {
            ThemeValue.SEPIA ->
                SubscriptionPalette(
                    background = ContextCompat.getColor(this, R.color.primary_sepia),
                    cardBackground = ContextCompat.getColor(this, R.color.item_background_sepia),
                    secondaryBackground = ContextCompat.getColor(this, R.color.share_bar_background_sepia),
                    primaryText = ContextCompat.getColor(this, R.color.text_sepia),
                    secondaryText = ContextCompat.getColor(this, R.color.button_text_sepia),
                    border = ContextCompat.getColor(this, R.color.row_border_sepia),
                )

            ThemeValue.DARK, ThemeValue.BLACK ->
                SubscriptionPalette(
                    background = Color.parseColor("#1C1C1E"),
                    cardBackground = Color.parseColor("#2C2C2E"),
                    secondaryBackground = Color.parseColor("#38383A"),
                    primaryText = ContextCompat.getColor(this, R.color.gray95),
                    secondaryText = Color.parseColor("#98989D"),
                    border = Color.parseColor("#48484A"),
                )

            else ->
                SubscriptionPalette(
                    background = ContextCompat.getColor(this, R.color.feed_list_row_background),
                    cardBackground = ContextCompat.getColor(this, R.color.white),
                    secondaryBackground = Color.parseColor("#F7F7F5"),
                    primaryText = Color.parseColor("#1C1C1E"),
                    secondaryText = Color.parseColor("#6E6E73"),
                    border = ContextCompat.getColor(this, R.color.gray85),
                )
        }
    }

    /** The toggle sits on the card's secondary surface, and its selected pill wears the Archive gradient. */
    private fun archiveHoursToggleColors(): ArchiveHoursToggleColors =
        ArchiveHoursToggleColors(
            track = ComposeColor(palette.secondaryBackground),
            border = ComposeColor(palette.border),
            text = ComposeColor(palette.secondaryText),
            selectedText = ComposeColor(ContextCompat.getColor(this, R.color.white)),
            thumbStart = ComposeColor(ContextCompat.getColor(this, archiveTier.gradientStartRes)),
            thumbEnd = ComposeColor(ContextCompat.getColor(this, archiveTier.gradientEndRes)),
        )

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).roundToInt()

    private fun dpF(value: Int): Float = value * resources.displayMetrics.density

    private companion object {
        const val STATE_ARCHIVE_HOURS = "archive_hours"
    }
}
