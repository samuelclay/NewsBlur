package com.newsblur.team

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import android.text.SpannableStringBuilder
import android.text.format.DateFormat
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.view.GravityCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.isVisible
import androidx.drawerlayout.widget.DrawerLayout
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.activity.NbActivity
import com.newsblur.databinding.ActivityTeamDialogSidebarBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.di.IconLoader
import com.newsblur.fragment.FeedIntelTrainerFragment
import com.newsblur.service.NbSyncManager.UPDATE_METADATA
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedSet
import com.newsblur.util.FeedUtils
import com.newsblur.util.ImageLoader
import com.newsblur.util.PrefConstants
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.UIUtils
import com.newsblur.util.UsageBilling
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

/**
 * TeamDialogActivity.kt: the team dialog, the web's reader_team.js on Android, organized into 4 grouped sections
 * (Team, Content, Monitoring, Settings) and 13 first-class screens in a permanent left sidebar on wide screens
 * (>= 680dp) or a slide-over grouped drawer with a section header bar on phones (TeamDialogSidebarViews.kt,
 * activity_team_dialog_sidebar.xml). Members and Activity are built here; Folders and Coverage are TeamFoldersPane.kt's;
 * Groups & Workspaces and Usage are TeamAdminSecurityViews.kt's; Notifications is TeamNotifySource.kt's,
 * TeamNotifyViews.kt's and TeamAlertsViews.kt's; Sources, Search & AI, Digests & reports, Integrations, Security
 * (Sign-in & 2FA, Enterprise SSO/SCIM, and Compliance), and Billing are drawn by their respective view modules.
 * Everything is drawn from what the server sends and what every change answers with, read again whenever the feed
 * list loads (realtime reload:feeds), and each control shows only where the server would allow it. System back and
 * the toolbar arrow close the drawer first if open, then step out one level at a time.
 */
@AndroidEntryPoint
class TeamDialogActivity : NbActivity() {
    enum class Section(
        @param:StringRes val label: Int,
    ) {
        TEAM(R.string.team_section_team),
        CONTENT(R.string.team_section_content),
        MONITORING(R.string.team_section_monitoring),
        SETTINGS(R.string.team_section_settings),
    }

    enum class Tab(
        val section: Section,
        @param:StringRes val label: Int,
        @param:DrawableRes val icon: Int,
        val accent: AiClassifierPalette.NavAccent,
    ) {
        MEMBERS(Section.TEAM, R.string.team_tab_members, R.drawable.ic_team_people, AiClassifierPalette.NavAccent.BLUE),
        GROUPS(Section.TEAM, R.string.team_tab_groups, R.drawable.ic_sso_building, AiClassifierPalette.NavAccent.INDIGO),
        ACTIVITY(Section.TEAM, R.string.team_tab_activity, R.drawable.ic_team_nav_activity, AiClassifierPalette.NavAccent.TEAL),
        FOLDERS(Section.CONTENT, R.string.team_tab_folders, R.drawable.ic_folder, AiClassifierPalette.NavAccent.GOLD),
        SOURCES(Section.CONTENT, R.string.team_tab_sources, R.drawable.ic_web_feed, AiClassifierPalette.NavAccent.PURPLE),
        SEARCH_AI(Section.CONTENT, R.string.team_tab_search_ai, R.drawable.ic_ask_ai, AiClassifierPalette.NavAccent.CORAL),
        DIGESTS(Section.CONTENT, R.string.team_tab_digests, R.drawable.ic_briefing_cutout, AiClassifierPalette.NavAccent.GREEN),
        COVERAGE(Section.MONITORING, R.string.team_tab_coverage, R.drawable.ic_calendar, AiClassifierPalette.NavAccent.BLUE),
        NOTIFICATIONS(
            Section.MONITORING,
            R.string.team_tab_notifications,
            R.drawable.ic_notifications,
            AiClassifierPalette.NavAccent.ORANGE,
        ),
        USAGE(Section.MONITORING, R.string.team_tab_usage, R.drawable.ic_statistics, AiClassifierPalette.NavAccent.TEAL),
        INTEGRATIONS(
            Section.SETTINGS,
            R.string.team_tab_integrations,
            R.drawable.ic_team_channel_webhook,
            AiClassifierPalette.NavAccent.CYAN,
        ),
        SECURITY(Section.SETTINGS, R.string.team_tab_security, R.drawable.ic_team_channel_lock, AiClassifierPalette.NavAccent.PINK),
        BILLING(Section.SETTINGS, R.string.team_tab_billing, R.drawable.ic_team_nav_billing, AiClassifierPalette.NavAccent.GREEN),
    }

    @Inject
    @IconLoader
    lateinit var iconLoader: ImageLoader

    private lateinit var binding: ActivityTeamDialogSidebarBinding
    internal lateinit var views: TeamSheetViews
    private lateinit var sidebarViews: TeamDialogSidebarViews
    internal var team: TeamPayload? = null
    private var loadFailed = false
    private var loadJob: Job? = null
    private var tab = Tab.MEMBERS
    private val pane = TeamFoldersPane(this)

    internal val dark: Boolean
        get() = prefsRepo.getResolvedTheme(this).let { it == ThemeValue.DARK || it == ThemeValue.BLACK }

    // TeamDialogActivity.kt: what a control shows while its change is out, its refusal, the question asked in place.
    private val busy = mutableSetOf<String>()
    private val errors = mutableMapOf<String, String>()
    private var confirming: String? = null
    private var pill: String? = null
    private val drafts = mutableMapOf<String, String>()
    private var inviteRole = TeamDialogRules.ROLE_MEMBER
    private val inviteFolderIds = mutableSetOf<Long>()
    private val inviteGroupIds = mutableSetOf<Long>()
    private var handOverTo: Long? = null
    private val undoResults = mutableMapOf<Long, String>()

    private var activity = TeamActivityLog()

    // TeamDialogActivity.kt: the signed in account's personal email (TeamPersonalEmailSource.kt), the one holder Settings
    // draws too; read once for each dialog, when Members is first drawn for its team.
    private val personalEmail by lazy { TeamPersonalEmailSource.signedIn(this, prefsRepo, teamApi) }
    private var personalEmailShown = false
    private var personalEmailRestored = false
    private var stopWatchingPersonalEmail: (() -> Unit)? = null

    // TeamDialogActivity.kt: what the join link row knows of the team's link after a new one was asked for.
    private var joinLink = TeamDialogRules.JoinLinkRow()

    // TeamDialogActivity.kt: the system's photo picker, for a team folder's icon (TeamFolderIconChooser.kt). Its answer
    // goes to the chooser that asked, if it is still open. A dialog destroyed and made again while the picker was in
    // front gets the answer with no chooser yet: the pane holds it for the chooser it brings back
    // (TeamFoldersPane.photoReturned).
    private var photoFor: TeamFolderIconChooser? = null
    private val photoPicker =
        registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
            val chooser = photoFor
            photoFor = null
            if (chooser != null) chooser.photoPicked(uri) else pane.photoReturned(uri)
        }

    // TeamDialogActivity.kt: the Notifications tab's listing, checkup, limits and test sheet (TeamNotifySource.kt), made
    // on first use, once the dialog has its context; it sends nothing until the tab is shown for a team.
    internal val notify by lazy {
        TeamNotifySource(
            lifecycleScope,
            object : TeamNotifySource.Host {
                override fun teamId(): Long? = team?.id

                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = this@TeamDialogActivity.send(request)

                override fun refusal(answer: TeamApi.Answer): String =
                    answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)

                override fun changed() = render()

                override fun testSent() = markActivityStale()

                override fun now(): Long = System.currentTimeMillis()

                override fun savedLayout(): String? =
                    getSharedPreferences(PrefConstants.PREFERENCES, MODE_PRIVATE).getString(TeamNotifyRules.LAYOUT_KEY, null)

                override fun saveLayout(value: String) {
                    getSharedPreferences(PrefConstants.PREFERENCES, MODE_PRIVATE).edit().putString(TeamNotifyRules.LAYOUT_KEY, value).apply()
                }
            },
        )
    }

    // TeamDialogActivity.kt: the rule editor in a folder's and a site's settings (TeamRuleEditorSource.kt), drawn by
    // TeamRuleEditorViews.kt, made on first use; it reads through the Notifications tab's listing and checkup.
    internal val ruleEditor by lazy {
        TeamRuleEditorSource(
            lifecycleScope,
            object : TeamRuleEditorSource.Host {
                override fun teamId(): Long? = team?.id

                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = this@TeamDialogActivity.send(request)

                override fun refusal(answer: TeamApi.Answer): String =
                    answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)

                override fun changed() = render()

                override fun listing(): NotifyListing? = notify.listing

                override fun checkup(): NotifyCheckup? = notify.checkup

                override fun folders(): TeamFolderListing? = pane.listing

                override fun channels(): TeamChannelList? = notify.channels

                override fun ruleChangeSent() = notify.ruleChangeSent()

                override fun ruleChangeAnswered(listing: NotifyListing?) {
                    notify.ruleChangeAnswered(listing)
                    if (listing != null) markActivityStale()
                }

                override fun readRules() = notify.load()

                override fun showStatus(text: Int?) = showPill(text?.let(::getString))

                override fun takeFeedNotifications(map: JsonObject) = layFeedNotifications(map)

                override fun rulesChanged() = TeamNotifySummary.forget()
            },
        )
    }

    internal val ruleViews by lazy { TeamRuleEditorViews(this) }

    // TeamDialogActivity.kt: Step 19 Alerts and delivery (keyword/spike alerts, quiet hours, alert settings, providers, delivery log).
    internal val alertsViews by lazy { TeamAlertsViews(this) }

    // TeamDialogActivity.kt: Step 20 Digests and reports (branding/white label, email digests, daily AI briefing, weekly reports, folder publishing).
    internal val digestsViews by lazy { TeamDigestsViews(this) }

    // TeamDialogActivity.kt: Step 21 Sources (team library & suggestions, newsletter addresses, page watchers & web feeds, starter folders, Google Alerts & OPML, media sources & transcripts).
    internal val sourcesViews by lazy { TeamSourcesViews(this) }

    // TeamDialogActivity.kt: Step 22 Search and AI (archive search & saved searches, folder Ask AI, entity trackers, shared AI prompt filters, team story translation, pooled usage, BYOK).
    internal val searchAIViews by lazy { TeamSearchAIViews(this) }

    // TeamDialogActivity.kt: Step 23 Admin and security (groups, workspaces, usage dashboard, Google/Microsoft OIDC, built-in TOTP 2FA, Enterprise compliance).
    internal val adminSecurityViews by lazy { TeamAdminSecurityViews(this) }

    // TeamDialogActivity.kt: Step 24 More billing (pay by invoice / purchase orders, Tax IDs, printable receipts).
    internal val billingInvoicesViews by lazy { TeamBillingInvoicesViews(this) }

    // TeamDialogActivity.kt: Step 25 Integrations (Team API keys, MCP/CLI, 8-provider story connectors, Zapier/IFTTT/n8n hooks, MS Teams, .ics calendar feed).
    internal val integrationsViews by lazy { TeamIntegrationsViews(this) }

    // TeamDialogActivity.kt: the Channels group's changes, sheets and Slack installs (TeamChannelsSource.kt), made the
    // first time the group is drawn, so a dialog that never shows channels makes none and sends nothing for them.
    private var channelsMade: TeamChannelsSource? = null

    internal val channels: TeamChannelsSource
        get() = channelsMade ?: makeChannels().also { channelsMade = it }

    // TeamDialogActivity.kt: the open form's signing secret and the Add to Slack under way, kept in memory through a
    // turn of the device (TeamChannelsSource.kt TeamChannelsKept), never in this dialog's saved state.
    private val kept by lazy { ViewModelProvider(this)[TeamChannelsKept::class.java].memory }

    private fun makeChannels() =
        TeamChannelsSource(
            lifecycleScope,
            object : TeamChannelsSource.Host {
                override fun teamId(): Long? = team?.id

                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = this@TeamDialogActivity.send(request)

                override fun refusal(answer: TeamApi.Answer): String =
                    answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)

                override fun changed() = render()

                override fun showStatus(text: Int?) = showPill(text?.let(::getString))

                override fun now(): Long = System.currentTimeMillis()

                override fun tabShowing(): Boolean = tab == Tab.NOTIFICATIONS

                override fun folders(): TeamFolderListing? = pane.listing

                override fun readFolders() = pane.loadFolders()

                override fun copySecret(secret: String) = copySigningSecret(secret)

                override fun takeFeedNotifications(map: JsonObject) = layFeedNotifications(map)

                override fun rulesChanged() = TeamNotifySummary.forget()

                override fun platform(): String = UsageBilling.platform()

                override fun randomBytes(count: Int): ByteArray? = TeamSlackRules.secureRandom(count)

                override fun openBrowser(url: String): Boolean = openSlackTab(url)
            },
            notify,
            ruleEditor,
            kept,
        )

    // TeamDialogActivity.kt: the Security tab (TeamSecuritySource.kt), made the first time it is shown or its typed
    // fields come back from saved state, so a dialog that never shows it makes none and sends nothing for it. The client
    // secret's field is made with it and lives as long as this screen; a chosen metadata file is kept in memory through
    // a turn of the device (TeamSecurityKept), never in saved state.
    private var securityMade: TeamSecuritySource? = null
    private val secretView by lazy { TeamSecretView(this, views) }

    // TeamDialogActivity.kt: the SCIM token's one view (TeamSecurityPolicyViews.kt), made with the tab and gone with this
    // screen, so a dialog made again has an empty one and no sheet.
    private val tokenView by lazy { TeamScimTokenView(this, views) }
    private val securityKept by lazy { ViewModelProvider(this)[TeamSecurityKept::class.java].memory }

    internal val security: TeamSecuritySource
        get() = securityMade ?: makeSecurity().also { securityMade = it }

    private fun makeSecurity() =
        TeamSecuritySource(
            lifecycleScope,
            object : TeamSecuritySource.Host {
                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer = this@TeamDialogActivity.send(request)

                override fun refusal(answer: TeamApi.Answer): String =
                    answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)

                override fun changed() = render()

                override fun showStatus(text: Int?) = showPill(text?.let(::getString))

                override fun now(): Long = System.currentTimeMillis()

                override fun copy(value: String) {
                    val clip = ClipData.newPlainText(getString(R.string.team_tab_security), value)
                    (getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager)?.setPrimaryClip(clip)
                }

                override fun copySecret(value: String) = copySensitive(getString(R.string.team_security_your_token), value)

                // TeamDialogActivity.kt: while the SCIM token shows, this window (the whole team dialog) is kept out of
                // screenshots, screen recordings and the recents screen; nothing else in the app sets the flag.
                override fun secure(on: Boolean) {
                    if (on) {
                        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
                    } else {
                        window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
                    }
                }

                override fun openBrowser(url: String): Boolean = openSecurityTest(url)

                override fun pickFile() = metadataPicker.launch(arrayOf("text/xml", "application/xml", "*/*"))

                override fun openBilling() = openBillingTab()
            },
            TeamSecretInput().apply { field = secretView },
            securityKept,
            tokenView,
        )

    // TeamDialogActivity.kt: the system's file picker for a SAML metadata file. It needs no permission: the file is read
    // through the content resolver, and never past 1 MB and one byte (TeamSecurityRules.readMetadataFile), off the main
    // thread.
    private val metadataPicker =
        registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri == null) return@registerForActivityResult
            lifecycleScope.launch {
                val result = withContext(Dispatchers.IO) { readMetadata(uri) }
                security.fileChosen(result)
            }
        }

    private fun readMetadata(uri: Uri): TeamSecurityRules.FileRead {
        var name = uri.lastPathSegment.orEmpty()
        var size: Long? = null
        try {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameColumn = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (nameColumn >= 0 && !cursor.isNull(nameColumn)) name = cursor.getString(nameColumn)
                    val sizeColumn = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (sizeColumn >= 0 && !cursor.isNull(sizeColumn)) size = cursor.getLong(sizeColumn)
                }
            }
        } catch (_: SecurityException) {
            return TeamSecurityRules.FileRead.Unreadable
        }
        return TeamSecurityRules.readMetadataFile(name, size) { contentResolver.openInputStream(uri) }
    }

    // TeamDialogActivity.kt: the test sign in opens in a Custom Tab, as Slack's screen does, which shares the browser's
    // cookies. The test ends on a page, not a return to the app, so nothing comes back: closing the tab resumes this
    // dialog, which reads the tab again (onResume). With the Security fixture on, in a debug build, no tab opens and the
    // fixture lands a test a few seconds later (TeamSecurityFixtures.kt).
    private fun openSecurityTest(url: String): Boolean {
        if (TeamSecurityFixtures.state(this) != null) return TeamSecurityFixtures.tryTest()
        return openSlackTab(url)
    }

    /** Whether the owner's Billing tab is drawn, where the Premium Team card's switch goes. */
    internal fun billingShown(): Boolean = team?.let { TeamBillingRules.isShown(it) } == true

    internal fun openBillingTab() {
        if (!billingShown()) return
        selectTab(Tab.BILLING, read = true)
        scrollContentTo(0)
    }

    private fun copySigningSecret(secret: String) = copySensitive(getString(R.string.team_channels_secret_label), secret)

    // TeamDialogActivity.kt: a secret (a channel's signing secret, the SCIM token) goes to the clipboard exactly as given,
    // marked sensitive, so the system's clipboard preview doesn't show it (TeamClipboard.kt). It is a plain copy with no
    // timer.
    private fun copySensitive(
        label: String,
        secret: String,
    ) {
        (getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager)?.setPrimaryClip(TeamClipboard.sensitive(label, secret))
    }

    internal fun copySensitiveText(
        label: String,
        secret: String,
    ) = copySensitive(label, secret)

    internal fun teamChannels(): List<TeamChannel> = notify.channels?.shown.orEmpty()

    // TeamDialogActivity.kt: Slack's screen opens in a Custom Tab, as the AI credits checkout does
    // (activity/AiCreditsActivity.kt); its return comes back through TeamSlackReturnActivity.kt.
    private fun openSlackTab(url: String): Boolean =
        try {
            CustomTabsIntent.Builder().setShowTitle(true).build().launchUrl(this, Uri.parse(url))
            true
        } catch (_: ActivityNotFoundException) {
            false
        }

    // TeamDialogActivity.kt: what the browser tab came back with on <socialCallbackScheme>://team-slack.
    private fun slackReturn(data: Uri): TeamSlackRules.Return? {
        val params = data.queryParameterNames.flatMap { name -> data.getQueryParameters(name).map { name to it } }
        return TeamSlackRules.slackReturn(data.scheme, data.host, params, UsageBilling.callbackScheme())
    }

    /** Slack's browser tab came back (TeamSlackReturnActivity.kt): the Notifications tab, and the install goes on. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val data = intent.data?.takeIf { it.host == TeamSlackRules.CALLBACK_HOST } ?: return
        if (tab != Tab.NOTIFICATIONS) selectTab(Tab.NOTIFICATIONS, read = false)
        channels.slackReturned(slackReturn(data))
        render()
    }

    // TeamDialogActivity.kt: the owner's bill, worded only when the Billing tab is drawn, once for each payload.
    private val bill = TeamBillingRules.OncePerPayload { team -> TeamBillingRules.bill(team, billingWords()) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityTeamDialogSidebarBinding.inflate(layoutInflater)
        applyView(binding)
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.team_dialog_title), true)
        views = TeamSheetViews(this, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this)))
        sidebarViews = TeamDialogSidebarViews(this, views)
        binding.teamDialogRoot.setBackgroundColor(views.colors.screenBackground)
        binding.drawerLayout.setBackgroundColor(views.colors.screenBackground)
        binding.sidebarRail.setBackgroundColor(views.colors.sidebarBackground)
        binding.drawerPanel.setBackgroundColor(views.colors.sidebarBackground)
        binding.sidebarDivider.setBackgroundColor(views.colors.cardBorder)
        binding.sectionHeaderBar.setBackgroundColor(views.colors.cardBackground)
        binding.sectionHeaderDivider.setBackgroundColor(views.colors.cardBorder)
        binding.container.setBackgroundColor(views.colors.screenBackground)
        binding.refresh.setBackgroundColor(views.colors.screenBackground)
        binding.drawerLayout.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            val navBottom =
                ViewCompat
                    .getRootWindowInsets(binding.root)
                    ?.getInsets(WindowInsetsCompat.Type.navigationBars())
                    ?.bottom ?: 0
            val railBottomPad = navBottom + UIUtils.dp2px(this, 16)
            if (binding.drawerPanel.paddingBottom != railBottomPad) {
                binding.drawerPanel.setPadding(0, 0, 0, railBottomPad)
            }
            if (binding.sidebarRail.paddingBottom != railBottomPad) {
                binding.sidebarRail.setPadding(0, 0, 0, railBottomPad)
            }
            if (binding.container.paddingBottom != navBottom) {
                binding.container.setPadding(0, 0, 0, navBottom)
            }
        }
        binding.refresh.setOnRefreshListener { load(showTab = true) }
        tab = TeamDialogRules.parseTab(intent.getStringExtra(EXTRA_TAB))
        // TeamDialogActivity.kt: a Slack return that found no dialog open opens one on the Notifications tab, where
        // no install of this dialog's waits for it, so nothing is finished and the group says Slack wasn't connected.
        val slackData = intent.data?.takeIf { savedInstanceState == null && it.host == TeamSlackRules.CALLBACK_HOST }
        if (slackData != null) tab = Tab.NOTIFICATIONS
        savedInstanceState?.getString(STATE_TAB)?.let { name -> tab = TeamDialogRules.parseTab(name) }
        // TeamDialogActivity.kt: what was typed in the Security tab's fields, never its client secret (TeamSecuritySource.saved).
        savedInstanceState?.getBundle(STATE_SECURITY)?.let { saved ->
            security.restore(saved.keySet().associateWith { saved.getString(it).orEmpty() })
        }
        pane.restoreIconChooser(savedInstanceState)
        // TeamDialogActivity.kt: a dialog made again keeps the personal email it showed and what was typed in its field
        // (TeamPersonalEmailSource.shownIn), and redraws when the line changes, whichever place changed it.
        personalEmailRestored = savedInstanceState?.getBoolean(STATE_PERSONAL_EMAIL) == true
        savedInstanceState?.getString(STATE_PERSONAL_EMAIL_DRAFT)?.let { personalEmail.restoreDraft(it) }
        stopWatchingPersonalEmail = personalEmail.watch { if (tab == Tab.MEMBERS) render() }
        // TeamDialogActivity.kt: a folder's settings asked for from the feed list's menus or a banner open in place,
        // and back from them goes straight back to the feed list.
        if (savedInstanceState == null && intent.getBooleanExtra(EXTRA_FOLDER, false)) {
            tab = Tab.FOLDERS
            pane.openFromReader(
                intent.getLongExtra(EXTRA_FOLDER_ID, NO_FOLDER).takeIf { it != NO_FOLDER },
                intent.getLongExtra(EXTRA_SITE_ID, NO_FOLDER).takeIf { it != NO_FOLDER },
                intent.getBooleanExtra(EXTRA_NOTIFY, false),
            )
        }
        // TeamDialogActivity.kt: a banner's Checkup opens the checkup by folder with that rule lit.
        if (savedInstanceState == null && intent.hasExtra(EXTRA_RULE_ID)) notify.showCheckup(intent.getLongExtra(EXTRA_RULE_ID, 0L))
        // TeamDialogActivity.kt: "Send yourself a test" from the person's own Notifications screen opens the test sheet
        // addressed to them alone, which the tab draws first, at its top, once it has read the team.
        if (savedInstanceState == null && intent.getBooleanExtra(EXTRA_TEST_ME, false)) notify.openTest(null, viewerId())
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    stepBack()
                }
            },
        )
        listOf(R.id.toolbar_arrow, R.id.toolbar_text, R.id.toolbar_icon).forEach { id ->
            findViewById<View>(id)?.setOnClickListener { onBackPressedDispatcher.onBackPressed() }
        }
        slackData?.let { channels.slackReturned(slackReturn(it)) }
        render()
    }

    // TeamDialogActivity.kt: back closes the navigation drawer first if open, then a question asked in place,
    // then whatever the active tab has open, then the dialog.
    private fun stepBack() {
        if (isDrawerOpen()) {
            closeDrawer()
            return
        }
        if (confirming != null || activity.reorganizeAsking != null) {
            closeQuestions()
            render()
            return
        }
        if (tab == Tab.NOTIFICATIONS && channelsMade?.stepBack() == true) return
        if (tab == Tab.NOTIFICATIONS && notify.stepBack()) return
        if (tab == Tab.SECURITY && securityMade?.stepBack() == true) return
        if (!pane.stepBack(tab)) finish()
    }

    private fun permanentSidebar(): Boolean = TeamDialogRules.usePermanentSidebar(resources.configuration.screenWidthDp)

    private fun isDrawerOpen(): Boolean = binding.drawerLayout.isDrawerOpen(GravityCompat.START)

    private fun openDrawer() {
        if (!permanentSidebar()) binding.drawerLayout.openDrawer(GravityCompat.START)
    }

    private fun closeDrawer() {
        if (isDrawerOpen()) binding.drawerLayout.closeDrawer(GravityCompat.START)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(STATE_TAB, tab.name)
        outState.putBoolean(STATE_PERSONAL_EMAIL, personalEmailShown)
        if (personalEmailShown) personalEmail.draft.takeIf { it.isNotEmpty() }?.let { outState.putString(STATE_PERSONAL_EMAIL_DRAFT, it) }
        securityMade?.saved()?.takeIf { it.isNotEmpty() }?.let { saved ->
            outState.putBundle(STATE_SECURITY, Bundle().apply { saved.forEach { (key, value) -> putString(key, value) } })
        }
        pane.saveIconChooser(outState, photoOut = photoFor != null)
    }

    // TeamDialogActivity.kt: Android drops the dialog's saved state once it resumes, so a photo copy kept only for that
    // state goes (TeamFoldersPane.dialogResumed).
    override fun onResume() {
        super.onResume()
        pane.dialogResumed()
        // TeamDialogActivity.kt: back from Slack's browser tab with no return (TeamChannelsSource.resumed), the install
        // kept through the screen being made again.
        if (channelsMade != null || kept.slackInstall != null) channels.resumed()
        load(showTab = true)
    }

    // TeamDialogActivity.kt: a dialog destroyed to be made again keeps the copy of its icon chooser's photo that its
    // saved state names; one finishing lets it go (TeamIconChooserPhotos, TeamIconChooserReturns). Either way it
    // holds no copy any more, so one whose state is never used is swept once a day has passed (dialogDestroyed).
    override fun onDestroy() {
        // TeamDialogActivity.kt: the SCIM token goes with this screen, whether it finishes or is made again.
        securityMade?.dialogGone()
        stopWatchingPersonalEmail?.invoke()
        pane.closeIconChooser(forGood = isFinishing)
        if (isFinishing) pane.dialogFinishing()
        pane.dialogDestroyed()
        super.onDestroy()
    }

    // TeamDialogActivity.kt: a feed list load, which realtime reload:feeds starts for a change made elsewhere, reads the
    // team again, and the team's folders and Coverage when they are showing.
    override fun handleUpdate(updateType: Int) {
        if (updateType and UPDATE_METADATA == 0) return
        if (busy.isEmpty()) load(showTab = false)
        if (team != null) pane.feedListReloaded(tab)
    }

    private fun load(showTab: Boolean) {
        loadJob?.cancel()
        binding.refresh.isRefreshing = team == null
        loadJob =
            lifecycleScope.launch {
                val answer = send(TeamDialogRequests.load())
                binding.refresh.isRefreshing = false
                if (!answer.ok) {
                    loadFailed = team == null
                    render()
                    return@launch
                }
                val loaded = TeamPayload.from(answer.body)
                if (loaded == null) {
                    // TeamDialogActivity.kt: the account is on no team now (it left, was removed, or the team ended).
                    Toast.makeText(this@TeamDialogActivity, R.string.team_not_on_team, Toast.LENGTH_LONG).show()
                    finish()
                    return@launch
                }
                val first = team == null
                loadFailed = false
                val reader = adopt(loaded)
                if ((first || showTab) && !reader) tabShown(tab)
                render()
            }
    }

    /**
     * Takes the team from any answer that carries it. The Activity log and the Folders and Coverage tabs hold only what
     * the viewer's role may see, so when the team or the role changed, what they read goes, along with any answer
     * still on its way, and the tab showing is read again for the role the viewer has now (TeamActivityLog.kt,
     * TeamFoldersPane.kt teamLoaded). True when that happened.
     */
    internal fun adopt(loaded: TeamPayload): Boolean {
        team = loaded
        // TeamDialogActivity.kt: the log is read again after every answer with the team, a showing one at once.
        activity = activity.afterTeam(loaded)
        if (tab == Tab.ACTIVITY && activity.stale) loadActivity(1)
        joinLink = joinLink.afterTeamRead()
        // TeamDialogActivity.kt: the Notifications tab drops what it read for the team or role before, and closes its
        // test sheet, as the Folders and Coverage tabs do.
        val notifyReset = notify.teamRead(loaded.id, loaded.role)
        if (notifyReset) {
            ruleEditor.teamChanged()
            channelsMade?.teamChanged()
            alertsViews.clearTeamState()
            digestsViews.clearTeamState()
            sourcesViews.clearTeamState()
            searchAIViews.clearTeamState()
            adminSecurityViews.clearTeamState()
            billingInvoicesViews.clearTeamState()
            integrationsViews.clearTeamState()
            inviteFolderIds.clear()
            inviteGroupIds.clear()
        }
        val reader = pane.teamLoaded(loaded) || notifyReset
        if (reader) {
            confirming = null
            tabShown(tab)
        }
        return reader
    }

    /** A tab shown: loads the data needed by the active section screen. */
    private fun tabShown(shown: Tab) {
        pane.tabShown(shown)
        if (shown == Tab.ACTIVITY && activity.stale) {
            loadActivity(1)
        }
        if (shown == Tab.NOTIFICATIONS) {
            notify.load()
            channelsMade?.tabShown()
            alertsViews.load()
        }
        if (shown == Tab.DIGESTS) {
            loadFoldersIfNeeded()
            digestsViews.load()
        }
        if (shown == Tab.SOURCES) {
            loadFoldersIfNeeded()
            sourcesViews.load()
        }
        if (shown == Tab.MEMBERS && team?.isActive == true) {
            loadFoldersIfNeeded()
            adminSecurityViews.loadGroupsIfNeeded()
        }
        if (shown == Tab.GROUPS) {
            loadFoldersIfNeeded()
            if (notify.channels == null) notify.load()
            adminSecurityViews.loadGroupsAndWorkspaces()
        }
        if (shown == Tab.USAGE) {
            adminSecurityViews.loadUsage()
        }
        if (shown == Tab.SEARCH_AI) {
            loadFoldersIfNeeded()
            searchAIViews.load()
        }
        if (shown == Tab.BILLING) {
            billingInvoicesViews.load()
        }
        if (shown == Tab.INTEGRATIONS) {
            loadFoldersIfNeeded()
            integrationsViews.load()
        }
        // TeamDialogActivity.kt: the Security tab loads Sign-in & 2FA, Enterprise SSO/SCIM, and Compliance together.
        val team = team
        if (shown == Tab.SECURITY && team != null && TeamSecurityRules.visible(team.role)) {
            security.show(team.id, team.role)
            adminSecurityViews.loadSecurity()
        }
    }

    /** Leaving a tab cleans up any transient secrets, sheets, or polling owned by that tab. */
    private fun leaving(chosen: Tab) {
        if (tab == Tab.NOTIFICATIONS && chosen != Tab.NOTIFICATIONS) channelsMade?.tabLeft()
        if (tab == Tab.SECURITY && chosen != Tab.SECURITY) securityMade?.tabLeft()
        if (tab == Tab.INTEGRATIONS && chosen != Tab.INTEGRATIONS) integrationsViews.tabLeft()
    }

    /**
     * A team folder's title by its id, from the Folders tab's listing when the dialog has read it, or from a notification
     * rule on that folder (reader_team.js notify_folder_title).
     */
    internal fun folderTitle(folderId: Long): String? =
        pane.listing?.folders?.firstOrNull { it.id == folderId }?.title
            ?: notify.listing?.rules?.firstOrNull { it.place?.isSite == false && it.place.folderId == folderId }?.place?.folderPath?.lastOrNull()

    /** TeamDialogActivity.kt: exposes loaded team folders to TeamAlertsViews.kt for keyword alert folder scoping. */
    internal fun folderListing(): TeamFolderListing? = pane.listing

    internal fun loadFoldersIfNeeded() {
        if (pane.listing == null) pane.loadFolders()
    }

    internal fun reloadFolders() {
        pane.loadFolders()
    }

    // ===== What TeamFoldersPane.kt asks of the dialog =====

    internal fun viewerId(): Long? = prefsRepo.getUserId()?.toLongOrNull()

    /** Opens the system's photo picker for a team folder's icon; the image picked goes to the chooser. */
    internal fun pickIconPhoto(chooser: TeamFolderIconChooser) {
        photoFor = chooser
        photoPicker.launch(PickVisualMediaRequest.Builder().setMediaType(ActivityResultContracts.PickVisualMedia.ImageOnly).build())
    }

    /** A chooser opened again while the photo picker it asked for is still out (TeamFoldersPane.reopenIconChooser). */
    internal fun awaitIconPhoto(chooser: TeamFolderIconChooser) {
        photoFor = chooser
    }

    /**
     * Every team request the dialog and its Folders and Coverage tabs send. With a billing or folders fixture on, in a
     * debug build only (TeamBillingFixtures.kt), the team and its folders are read with the fixture's state put in and
     * no change is sent. With the Security fixture on, in a debug build only (TeamSecurityFixtures.kt), the team reads as
     * Premium Team Enterprise, the Security tab's reads and changes are answered by the app itself, and no other change
     * is sent.
     */
    internal suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
        val securityFixture = TeamSecurityFixtures.state(this)
        if (securityFixture != null) {
            if (securityFixture == "activity" && request.path == TeamDialogRequests.activity(team ?: TeamPayload(), 1).path) {
                return TeamSecurityFixtures.activity()
            }
            if (TeamSecurityFixtures.answers(request)) return TeamSecurityFixtures.answer(request, securityFixture, team?.role)
            if (request.post) return TeamApi.Answer(null, null, null, null)
            val answer = teamApi.send(request)
            return if (request == TeamDialogRequests.load()) TeamSecurityFixtures.enterprise(answer, securityFixture) else answer
        }
        val fixture = TeamBillingFixtures.state(this)
        val folders = TeamBillingFixtures.foldersState(this)
        if (fixture == null && folders == null) return teamApi.send(request)
        if (request.post) return TeamApi.Answer(null, null, null, null)
        val answer = teamApi.send(request)
        if (folders != null && request.path == TeamRequests.folders(0).path) return TeamBillingFixtures.foldersAnswer(answer, folders)
        if (fixture == null || request != TeamDialogRequests.load()) return answer
        return TeamBillingFixtures.answer(answer, fixture, prefsRepo.getTeamPlanViewer().rates, viewerId())
    }

    internal fun unreadView(): TeamCoverageRules.UnreadView = TeamCoverageRules.unreadView(prefsRepo.getStateFilter())

    /**
     * Whether there is room for Coverage's grid (TeamCoverageRules.arrangements): a window 600dp wide on a device
     * whose shorter side is 600dp too, a tablet or an opened foldable. A phone held sideways is wide but too short to
     * show the teammates under the grid's heading, so it keeps the lists.
     */
    internal fun wide(): Boolean = resources.configuration.let { it.screenWidthDp >= 600 && it.smallestScreenWidthDp >= 600 }

    internal fun currentTab(): Tab = tab

    /** Shows a tab; read asks its data to be read, and draws it. */
    internal fun selectTab(
        chosen: Tab,
        read: Boolean,
    ) {
        closeDrawer()
        leaving(chosen)
        tab = chosen
        closeQuestions()
        if (read) {
            if (chosen == Tab.ACTIVITY) activity = activity.shown()
            tabShown(chosen)
            render()
        }
    }

    private fun chooseTab(chosen: Tab) {
        closeDrawer()
        if (tab == chosen) return
        selectTab(chosen, read = true)
        binding.container.scrollTo(0, 0)
    }

    internal fun showPill(text: String?) {
        pill = text
    }

    internal fun markActivityStale() {
        activity = activity.copy(stale = true)
    }

    /** "Open the checkup" from a rule's Reach: the Notifications tab, by folder, with the rule lit and in view. */
    internal fun openCheckup(ruleId: Long) {
        notify.showCheckup(ruleId)
        selectTab(Tab.NOTIFICATIONS, read = true)
        scrollContentTo(0)
    }

    /**
     * "Change the team's training" under a site's "Only Focus stories" (TeamRuleEditorViews.kt): that site's trainer,
     * over this dialog, as Train opens it from the feed list.
     */
    internal fun openSiteTrainer(feedId: Long) {
        val id = feedId.toString()
        lifecycleScope.launch {
            val feed = withContext(Dispatchers.IO) { dbHelper.getFeed(id) } ?: return@launch
            FeedIntelTrainerFragment
                .newInstance(feed, FeedSet.singleFeed(id))
                .show(supportFragmentManager, FeedIntelTrainerFragment::class.java.name)
        }
    }

    /** A rule's row in the Notifications tab opens its place's editor in the Folders tab. */
    internal fun openRule(rule: NotifyRule) = pane.openRule(rule)

    /** "Add a channel" from a rule's "Also post to": the Notifications tab with the Channels group's "Add a channel" open. */
    internal fun openAddChannel() {
        selectTab(Tab.NOTIFICATIONS, read = true)
        channels.openAdd()
    }

    /** The Folders tab's list, from the Notifications tab's line for a team with no rules. */
    internal fun chooseFolder() = selectTab(Tab.FOLDERS, read = true)

    /**
     * Lays a rule change's notifications_by_feed on the app's feeds (TeamNotifyYours.layOnFeeds): the asker's whole
     * map, so a feed it leaves out has no notifications any more, the rules reaching them and their own setting included.
     */
    private fun layFeedNotifications(map: JsonObject) {
        lifecycleScope.launch(Dispatchers.IO) { TeamNotifyYours.layOnFeeds(dbHelper, map) }
    }

    /** Brings a view of the tab drawn now into view near the top, by its tag. */
    internal fun scrollToTag(tag: String) {
        val content = binding.content
        content.post {
            val target = content.findViewWithTag<View>(tag) ?: return@post
            var top = 0
            var at: View? = target
            while (at != null && at !== content) {
                top += at.top
                at = at.parent as? View
            }
            binding.container.scrollTo(0, (top - UIUtils.dp2px(this, 48)).coerceAtLeast(0))
        }
    }

    internal fun contentScroll(): Int = binding.container.scrollY

    internal fun scrollContentTo(y: Int) {
        binding.container.post { binding.container.scrollTo(0, y) }
    }

    // ===== Drawing =====

    internal fun render() {
        val content = binding.content
        // TeamDialogActivity.kt: every render draws the tab anew; a field being typed in keeps its focus and cursor.
        val focused = currentFocus as? EditText
        val focusTag = focused?.tag as? String
        val cursor = focused?.selectionStart ?: 0
        val scrolled = binding.container.scrollY
        content.removeAllViews()
        drawTab(content)
        focusTag?.let { tag ->
            content.findViewWithTag<EditText>(tag)?.let {
                it.requestFocus()
                it.setSelection(cursor.coerceIn(0, it.text.length))
                // TeamDialogActivity.kt: taking focus scrolls to the field; the screen stays where the reader left it.
                binding.container.post { binding.container.scrollTo(0, scrolled) }
            }
        }
    }

    private fun drawTab(content: LinearLayout) {
        val team = team
        if (team == null) {
            binding.sidebarRail.isVisible = false
            binding.sidebarDivider.isVisible = false
            binding.sectionHeaderBar.isVisible = false
            binding.sectionHeaderDivider.isVisible = false
            binding.drawerLayout.setDrawerLockMode(DrawerLayout.LOCK_MODE_LOCKED_CLOSED)
            if (loadFailed) {
                views.notice(content, getString(R.string.team_load_failed), null, warning = true)
                views.buttons(content, views.button(getString(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { load(showTab = true) })
            } else {
                content.addView(views.secondary(getString(R.string.team_loading)))
            }
            return
        }
        // TeamDialogActivity.kt: Billing is shown only when the server sends billing; Security requires a signed-in role.
        if (tab == Tab.BILLING && !TeamBillingRules.isShown(team)) tab = Tab.MEMBERS
        if (tab == Tab.SECURITY && !TeamSecurityRules.visible(team.role)) {
            securityMade?.tabLeft()
            tab = Tab.MEMBERS
        }

        val wideSidebar = permanentSidebar()
        binding.sidebarRail.isVisible = wideSidebar
        binding.sidebarDivider.isVisible = wideSidebar
        binding.sectionHeaderBar.isVisible = true
        binding.sectionHeaderDivider.isVisible = true
        binding.drawerLayout.setDrawerLockMode(
            if (wideSidebar) DrawerLayout.LOCK_MODE_LOCKED_CLOSED else DrawerLayout.LOCK_MODE_UNLOCKED,
        )
        if (wideSidebar) {
            closeDrawer()
            sidebarViews.renderSidebar(binding.sidebarRailContent, team, tab, ::chooseTab)
        } else {
            sidebarViews.renderSidebar(binding.drawerContent, team, tab, ::chooseTab)
        }
        sidebarViews.renderSectionHeader(binding.sectionHeaderBar, tab, wideSidebar, pill, ::openDrawer)
        if (!wideSidebar) {
            sidebarViews.renderStatusPill(content, pill)
        }

        when (tab) {
            Tab.MEMBERS -> renderMembers(content, team)
            Tab.GROUPS -> adminSecurityViews.renderGroupsAndWorkspaces(content)
            Tab.ACTIVITY -> renderActivity(content, team)
            Tab.FOLDERS -> pane.renderFolders(content, team)
            Tab.SOURCES -> sourcesViews.render(content)
            Tab.SEARCH_AI -> searchAIViews.render(content)
            Tab.DIGESTS -> digestsViews.render(content)
            Tab.COVERAGE -> pane.renderCoverage(content)
            Tab.NOTIFICATIONS -> TeamNotifyViews(this, notify).render(content)
            Tab.USAGE -> adminSecurityViews.renderUsage(content)
            Tab.INTEGRATIONS -> integrationsViews.render(content)
            Tab.SECURITY -> {
                adminSecurityViews.renderAuthAndTwoFactor(content)
                TeamSecurityViews(this, security, secretView, tokenView).render(content)
                adminSecurityViews.renderEnterpriseCompliance(content)
            }
            Tab.BILLING -> {
                bill.get(team)?.let { TeamBillingTab(this, views, prefsRepo).render(content, it) }
                billingInvoicesViews.render(content)
            }
        }
    }

    // TeamDialogActivity.kt: the Billing tab's words: the app's resources, the reader's language and zone.
    private fun billingWords(): TeamBillingWords {
        val locale = resources.configuration.locales[0]
        return TeamBillingWords(
            strings = { id, args -> getString(id, *args) },
            plurals = { id, quantity, args -> resources.getQuantityString(id, quantity, *args) },
            locale = locale,
            monthPattern = DateFormat.getBestDateTimePattern(locale, "yMMMM"),
        )
    }

    private fun money(
        cents: Long,
        currency: String?,
    ): String = TeamMoney.text(cents, currency, resources.configuration.locales[0])

    // ===== Members =====

    private fun renderMembers(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val sections = TeamDialogRules.sections(team)
        renderEnded(content, team)
        renderTransferRequest(content, team)
        // TeamDialogActivity.kt: the viewer's personal email, where the web's card is: read the first time Members is
        // drawn in this dialog (kept, not read again, by a dialog made again), and drawn only once the read says it is
        // asked for or held.
        if (!personalEmailShown) {
            personalEmailShown = true
            personalEmail.shownIn(onTeam = true, opening = !personalEmailRestored)
        }
        personalEmail.view(onTeam = true)?.let { TeamPersonalEmailViews(this, views, personalEmail).render(content, it) }
        if (sections.rename && team.nameNeedsConfirming) renderNamePrompt(content, team)
        renderTeamGroup(content, team, sections)
        renderReadingTogether(content)
        renderTeammates(content, team)
        if (sections.invite) renderInvites(content, team, sections)
        if (sections.handOver) renderHandOver(content, team)
        if (sections.leave) renderLeave(content, team)
    }

    // TeamDialogActivity.kt: Reading together (Step 17) team places shortcuts, presence opt-out (Q12) and
    // "While you were out" threshold chips (Q13) in the Members tab.
    private fun renderReadingTogether(content: LinearLayout) {
        val group = views.group(content, getString(R.string.team_reading_together))
        val placesRow = views.row(group, getString(R.string.team_places))
        val unread = TeamStateStore.noticesUnread()
        val forYouLabel =
            if (unread > 0) getString(R.string.team_place_for_you_count, unread) else getString(R.string.team_place_for_you)
        placesRow.addView(views.link(forYouLabel) { TeamPlacesActivity.open(this, TeamPlacesActivity.Place.FOR_YOU) })
        placesRow.addView(views.link(getString(R.string.team_place_board)) { TeamPlacesActivity.open(this, TeamPlacesActivity.Place.BOARD) })
        placesRow.addView(views.link(getString(R.string.team_place_shares)) { TeamPlacesActivity.open(this, TeamPlacesActivity.Place.SHARES) })
        placesRow.addView(views.link(getString(R.string.team_place_while_away)) { TeamPlacesActivity.open(this, TeamPlacesActivity.Place.WHILE_AWAY) })

        val presenceRow = views.row(group, getString(R.string.team_presence_title), getString(R.string.team_presence_hint))
        val showPresence = !TeamStateStore.isPresenceHidden()
        val toggle =
            androidx.appcompat.widget.SwitchCompat(this).apply {
                text = getString(R.string.team_presence_switch)
                setTextColor(views.colors.textPrimary)
                isChecked = showPresence
                setOnCheckedChangeListener { _, checked ->
                    TeamStateStore.setPresenceHidden(!checked)
                    lifecycleScope.launch {
                        teamApi.send(TeamRequests.Request("/team/presence", listOf("hidden" to if (checked) "0" else "1"), post = true))
                    }
                }
            }
        presenceRow.addView(toggle)

        val awayRow = views.row(group, getString(R.string.team_while_away_threshold_title), getString(R.string.team_while_away_threshold_hint))
        val currentHours = TeamStateStore.awayHours()
        val options = listOf(4, 8, 12, 24, 48)
        views.chips(
            awayRow,
            options.map { hrs ->
                TeamSheetViews.ChipItem("${hrs}h", currentHours == hrs, enabled = true) {
                    TeamStateStore.setAwayHours(hrs)
                    lifecycleScope.launch {
                        teamApi.send(TeamRequests.Request("/team/while_away/settings", listOf("away_hours" to hrs.toString()), post = true))
                    }
                    render()
                }
            },
            dark = dark,
        )
    }

    private fun renderEnded(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        if (team.isActive) return
        val owner = team.role == TeamDialogRules.ROLE_OWNER
        val text =
            if (owner) {
                team.billing?.paidThrough?.let { getString(R.string.team_ended_owner_date, views.day(it * 1000)) }
                    ?: getString(R.string.team_ended_owner)
            } else {
                getString(R.string.team_ended_teammate, team.owner?.username ?: getString(R.string.team_owner_fallback))
            }
        val notice = views.notice(content, null, text, warning = true)
        // TeamDialogActivity.kt: renewing is paying for the plan again, on the web, at the rates it is sold at now.
        if (owner) {
            val rates = prefsRepo.getTeamPlanViewer().rates
            rates?.get(team.plan)?.message?.let { notice.addView(views.secondary(it)) }
            TeamBillingTab.webButton(this, views, prefsRepo, notice, TeamSheetViews.Kind.MAIN)
        }
    }

    private fun renderTransferRequest(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val transfer = team.transfer?.takeIf { it.isPendingOwner } ?: return
        val owner = team.owner?.username ?: getString(R.string.team_owner_fallback)
        val date = views.day(TeamDialogRules.parseDate(transfer.expireDate))
        val accepts = TeamDialogRules.transferAcceptance(transfer) == TeamDialogRules.TransferAcceptance.ACCEPT
        // TeamDialogActivity.kt: what the new owner pays, or that the plan is free, in the server's words, then for a
        // paid team the most it costs at the size it keeps (reader_team.js make_transfer_request).
        val notice = views.notice(content, views.bolded(R.string.team_transfer_title, owner to true, team.name to true), transfer.message)
        TeamDialogRules.takeOverMostCents(transfer)?.let { most ->
            val size = transfer.seatLimit ?: 0
            val text = resources.getQuantityString(R.plurals.team_transfer_most, size, size, money(most, transfer.currency))
            notice.addView(views.text(text))
        }
        val stays = views.bolded(if (accepts) R.string.team_transfer_comped else R.string.team_transfer_paid, owner to true, date to false)
        notice.addView(views.text(stays).apply { setPadding(0, UIUtils.dp2px(context, 4), 0, 0) })
        val key = "transfer"
        // TeamDialogActivity.kt: a comp is accepted here; a team that is paid for is taken over by buying its plan,
        // which is done on the web.
        val buttons = mutableListOf<View>()
        if (accepts) {
            buttons +=
                views.button(getString(R.string.team_transfer_accept), TeamSheetViews.Kind.MAIN, enabled = key !in busy) {
                    act(key, TeamDialogRequests.acceptHandOver(team), reloadFeeds = true)
                }
        } else {
            notice.addView(TeamBillingTab.webLine(this, views))
            buttons += TeamBillingTab.openButton(this, views, prefsRepo, TeamSheetViews.Kind.MAIN)
        }
        buttons +=
            views.button(
                getString(R.string.team_transfer_decline),
                enabled = key !in busy,
            ) { act(key, TeamDialogRequests.declineHandOver(team)) }
        views.buttons(notice, *buttons.toTypedArray())
        errors[key]?.let { notice.addView(views.error(it)) }
    }

    private fun renderNamePrompt(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val group = views.group(content, getString(R.string.team_name_prompt_title))
        val row = views.row(group, getString(R.string.team_contact_team_name), getString(R.string.team_name_prompt_text))
        renderNameField(row, team)
    }

    private fun renderNameField(
        row: LinearLayout,
        team: TeamPayload,
    ) {
        val key = "name"
        row.addView(views.input(drafts["team_name"] ?: team.name, R.string.team_contact_team_name) { drafts["team_name"] = it })
        views.buttons(
            row,
            views.button(
                getString(
                    if (key in
                        busy
                    ) {
                        R.string.team_saving
                    } else {
                        R.string.team_name_save
                    },
                ),
                TeamSheetViews.Kind.MAIN,
                enabled = key !in busy,
            ) {
                act(
                    key,
                    TeamDialogRequests.rename(team, drafts["team_name"] ?: team.name),
                    reloadFeeds = true,
                ) { drafts.remove("team_name") }
            },
        )
        errors[key]?.let { row.addView(views.error(it)) }
    }

    private fun renderTeamGroup(
        content: LinearLayout,
        team: TeamPayload,
        sections: TeamDialogRules.Sections,
    ) {
        val group = views.group(content, getString(R.string.team_group_team))
        if (!(sections.rename && team.nameNeedsConfirming)) {
            val row = views.row(group, getString(R.string.team_name_label))
            if (sections.rename) renderNameField(row, team) else row.addView(views.text(team.name))
            // TeamDialogActivity.kt: a member of a team that requires single sign-on reads so under its name
            // (reader_team.js sso_member_line); the owner and managers have the Security tab.
            TeamDialogRules.ssoMemberLine(team)?.let { row.addView(views.secondary(getString(it))) }
        }
        // TeamDialogActivity.kt: flat-team principle — every active teammate has the Billing tab when billing is sent.
        if (team.billing == null && team.role != TeamDialogRules.ROLE_OWNER) {
            val owner = team.owner?.username ?: getString(R.string.team_owner_fallback)
            val plan = views.row(group, getString(R.string.team_billing_plan))
            plan.addView(views.text(getString(TeamDialogRules.planName(team.plan)), 15f))
            val line = if (team.isActive) R.string.team_billing_teammate else R.string.team_billing_teammate_ended
            plan.addView(views.secondary(views.bolded(line, owner to true)))
        }
        // TeamDialogActivity.kt: the team's maximum size, which its owner sets on the web, and the places it leaves.
        val limit = team.seatLimit ?: return
        val open = (limit - team.seatsUsed).coerceAtLeast(0)
        val size =
            views.row(
                group,
                getString(R.string.team_size_title),
                if (open > 0) resources.getQuantityString(R.plurals.team_size_open, open, open) else getString(R.string.team_size_full),
            )
        size.addView(views.text(resources.getQuantityString(R.plurals.team_size_used, limit, limit, team.seatsUsed)))
    }

    private fun renderTeammates(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val group = views.group(content, getString(R.string.team_group_teammates))
        val viewerId = prefsRepo.getUserId()?.toLongOrNull()
        val canEditFolders = pane.listing?.canEdit ?: team.isActive
        val teamTimeOff = team.timeOff.orEmpty()
        for (member in team.members) {
            val controls = TeamDialogRules.seatControls(team.role, viewerId, member)
            val name = if (member.userId == viewerId) "${member.username}  ·  ${getString(R.string.team_you)}" else member.username
            val joined = TeamDialogRules.parseDate(member.joinedDate)?.let { getString(R.string.team_joined, views.day(it)) }
            val row = views.row(group, name, joined)
            val memberTimeOff = TeamScheduleRules.timeOffForUser(teamTimeOff, member.userId)
            if (memberTimeOff != null) {
                row.addView(
                    TeamScheduleViews.timeOffPill(this, views, memberTimeOff),
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = UIUtils.dp2px(this@TeamDialogActivity, 4)
                    },
                )
            }
            val removeKey = "remove:${member.userId}"
            val roleKey = "role:${member.userId}"
            if (confirming == removeKey) {
                // TeamDialogActivity.kt: the server's sentences when the removal closes the teammate's account or signs
                // them out everywhere follow the question, each on its own line, as sent (reader_team.js remove_confirmation).
                val asked = TeamDialogRules.removeQuestion(team, member)
                val question = SpannableStringBuilder(views.bolded(asked.question, member.username to true))
                asked.sentences.forEach { question.append("\n\n").append(it) }
                views.confirm(
                    row,
                    question,
                    getString(if (removeKey in busy) R.string.team_working else R.string.team_remove),
                    busy = removeKey in busy,
                    error = errors[removeKey],
                    onAction = { act(removeKey, TeamDialogRequests.remove(team, member), reloadFeeds = true) { confirming = null } },
                    onCancel = {
                        confirming = null
                        errors.remove(removeKey)
                        render()
                    },
                )
                continue
            }
            if (controls.changeRole) {
                row.addView(
                    roleCards(
                        member.role,
                        enabled = roleKey !in busy,
                    ) { role -> act(roleKey, TeamDialogRequests.changeRole(team, member, role)) },
                )
            } else {
                row.addView(views.text(getString(TeamDialogRules.roleName(member.role)), 14f, views.colors.textSecondary, bold = true))
            }
            val actionButtons = mutableListOf<View>()
            if (TeamScheduleRules.canManageTimeOff(member.userId, viewerId, canEditFolders)) {
                actionButtons +=
                    views.button(getString(R.string.team_time_off_button)) {
                        TeamScheduleViews.showTimeOffDialog(
                            activity = this,
                            team = team,
                            member = member,
                            existing = memberTimeOff,
                            folders = pane.listing?.folders.orEmpty(),
                        ) {
                            load(showTab = false)
                            pane.loadFolders()
                            pane.loadCoverage()
                        }
                    }
            }
            if (controls.remove) {
                actionButtons +=
                    views.button(getString(R.string.team_remove), enabled = removeKey !in busy) {
                        confirming = removeKey
                        errors.remove(removeKey)
                        render()
                    }
            }
            if (actionButtons.isNotEmpty()) {
                views.buttons(row, *actionButtons.toTypedArray())
            }
            errors[roleKey]?.let { row.addView(views.error(it)) }
        }
    }

    // TeamDialogActivity.kt: the owner sets a teammate's role, or an invite's, with two choices that say what each
    // role does, as the web's role cards do. Choosing sends it at once.
    private fun roleCards(
        role: String,
        enabled: Boolean,
        onChoose: (String) -> Unit,
    ): View {
        val group = RadioGroup(this)
        listOf(
            TeamDialogRules.ROLE_MEMBER to R.string.team_role_member_card,
            TeamDialogRules.ROLE_MANAGER to R.string.team_role_manager_card,
        ).forEach { (value, card) ->
            group.addView(
                RadioButton(this).apply {
                    id = View.generateViewId()
                    text =
                        views.bolded(
                            R.string.team_role_choice,
                            getString(TeamDialogRules.roleName(value)) to true,
                            getString(card) to false,
                        )
                    setTextColor(views.colors.textPrimary)
                    isChecked = value == role
                    isEnabled = enabled
                    tag = value
                },
            )
        }
        group.setOnCheckedChangeListener { radios, checked ->
            val value = radios.findViewById<RadioButton>(checked)?.tag as? String ?: return@setOnCheckedChangeListener
            if (value != role) onChoose(value)
        }
        return group
    }

    private fun renderInvites(
        content: LinearLayout,
        team: TeamPayload,
        sections: TeamDialogRules.Sections,
    ) {
        val group = views.group(content, getString(R.string.team_group_invite))
        val key = "invite"
        val row =
            views.row(
                group,
                getString(R.string.team_invite_label),
                getString(if (sections.inviteManagers) R.string.team_invite_hint_owner else R.string.team_invite_hint),
            )
        row.addView(
            views.input(drafts["invite_emails"].orEmpty(), R.string.team_invite_placeholder, lines = 3) {
                drafts["invite_emails"] =
                    it
            },
        )
        if (sections.inviteManagers) {
            row.addView(views.secondary(getString(R.string.team_invite_join_as)).apply { setPadding(0, UIUtils.dp2px(context, 6), 0, 0) })
            row.addView(roleCards(inviteRole, enabled = true) { inviteRole = it })
        }
        val preselectFolders = pane.listing?.folders.orEmpty().filter { !it.root && it.id != null }
        val preselectGroups = adminSecurityViews.groups.orEmpty()
        if (preselectFolders.isNotEmpty() || preselectGroups.isNotEmpty()) {
            row.addView(
                views.secondary(getString(R.string.team_invite_preselect_hint)).apply {
                    setPadding(0, UIUtils.dp2px(context, 8), 0, 0)
                },
            )
        }
        if (preselectFolders.isNotEmpty()) {
            row.addView(
                views.text(getString(R.string.team_invite_preselect_folders), 13f, views.colors.textSecondary, bold = true).apply {
                    setPadding(0, UIUtils.dp2px(context, 6), 0, 0)
                },
            )
            views.chips(
                row,
                preselectFolders.mapNotNull { folder ->
                    val fid = folder.id ?: return@mapNotNull null
                    val label = folder.path.takeIf { it.isNotEmpty() }?.joinToString(" / ") ?: folder.title
                    TeamSheetViews.ChipItem(label, fid in inviteFolderIds, key !in busy) { checked ->
                        if (checked) inviteFolderIds += fid else inviteFolderIds -= fid
                    }
                },
                dark = dark,
                single = false,
            )
        }
        if (preselectGroups.isNotEmpty()) {
            row.addView(
                views.text(getString(R.string.team_invite_preselect_groups), 13f, views.colors.textSecondary, bold = true).apply {
                    setPadding(0, UIUtils.dp2px(context, 6), 0, 0)
                },
            )
            views.chips(
                row,
                preselectGroups.map { grp ->
                    TeamSheetViews.ChipItem(grp.name, grp.id in inviteGroupIds, key !in busy) { checked ->
                        if (checked) inviteGroupIds += grp.id else inviteGroupIds -= grp.id
                    }
                },
                dark = dark,
                single = false,
            )
        }
        if (team.seatLimit?.let { team.seatsUsed >= it } == true) {
            row.addView(
                views.secondary(
                    getString(if (team.canChangeSeatLimit) R.string.team_invite_full_owner else R.string.team_invite_full_manager),
                ),
            )
        }
        views.buttons(
            row,
            views.button(
                getString(
                    if (key in
                        busy
                    ) {
                        R.string.team_sending
                    } else {
                        R.string.team_invite_send
                    },
                ),
                TeamSheetViews.Kind.MAIN,
                enabled = key !in busy,
            ) {
                sendInvites(team)
            },
        )
        errors[key]?.let { row.addView(views.error(it)) }

        val invites = team.invites.orEmpty()
        if (invites.isNotEmpty()) {
            val pending =
                views.row(
                    group,
                    getString(R.string.team_pending_label),
                    resources.getQuantityString(R.plurals.team_pending_count, invites.size, invites.size),
                )
            for (invite in invites) {
                val inviteKey = "revoke:${invite.id}"
                pending.addView(views.text(invite.email, 14f, bold = true).apply { setPadding(0, UIUtils.dp2px(context, 6), 0, 0) })
                val meta =
                    if (invite.role ==
                        TeamDialogRules.ROLE_MANAGER
                    ) {
                        R.string.team_invite_meta_manager
                    } else {
                        R.string.team_invite_meta_member
                    }
                pending.addView(
                    views.secondary(
                        getString(
                            meta,
                            invite.invitedBy ?: getString(R.string.team_invite_someone),
                            views.day(TeamDialogRules.parseDate(invite.expireDate)),
                        ),
                    ),
                )
                pending.addView(
                    views.link(getString(if (inviteKey in busy) R.string.team_cancelling else R.string.team_invite_cancel)) {
                        if (inviteKey !in busy) act(inviteKey, TeamDialogRequests.revokeInvite(team, invite))
                    },
                )
                errors[inviteKey]?.let { pending.addView(views.error(it)) }
            }
        }
        renderJoinLink(group, team)
    }

    private fun renderJoinLink(
        group: LinearLayout,
        team: TeamPayload,
    ) {
        val key = "join_link"
        val row = views.row(group, getString(R.string.team_join_link_label), getString(R.string.team_join_link_hint))
        val link = team.joinLink
        if (confirming == "join_link_new" || confirming == "join_link_off") {
            val making = confirming == "join_link_new"
            views.confirm(
                row,
                getString(if (making) R.string.team_join_link_new_question else R.string.team_join_link_off_question),
                getString(
                    if (key in
                        busy
                    ) {
                        R.string.team_working
                    } else if (making) {
                        R.string.team_join_link_new
                    } else {
                        R.string.team_join_link_off
                    },
                ),
                busy = key in busy,
                error = errors[key],
                onAction = {
                    if (making) {
                        makeJoinLink(team)
                    } else {
                        act(key, TeamDialogRequests.turnJoinLinkOff(team)) { confirming = null }
                    }
                },
                onCancel = {
                    confirming = null
                    errors.remove(key)
                    render()
                },
            )
            return
        }
        val actions = joinLink.actions(team)
        if (link != null && TeamDialogRules.JoinLinkAction.COPY in actions) {
            row.addView(
                views.text(link.url, 13f).apply {
                    setTextIsSelectable(true)
                    textDirection = View.TEXT_DIRECTION_LTR
                },
            )
            views.buttons(
                row,
                views.button(getString(R.string.team_join_link_copy)) { copyLink(link.url) },
                views.button(getString(R.string.team_join_link_share)) { shareLink(link.url) },
            )
            row.addView(
                views.link(getString(R.string.team_join_link_new), getString(R.string.team_join_link_new_note)) {
                    askAbout("join_link_new", key)
                },
            )
            row.addView(
                views.link(getString(R.string.team_join_link_off), getString(R.string.team_join_link_off_note)) {
                    askAbout("join_link_off", key)
                },
            )
        }
        if (TeamDialogRules.JoinLinkAction.MAKE in actions) {
            row.addView(views.secondary(getString(R.string.team_join_link_none)))
            views.buttons(
                row,
                views.button(getString(R.string.team_join_link_make), enabled = key !in busy) {
                    makeJoinLink(team)
                },
            )
        }
        if (TeamDialogRules.JoinLinkAction.READ_AGAIN in actions) {
            row.addView(views.error(getString(R.string.team_join_link_unread)))
            views.buttons(
                row,
                views.button(getString(if (key in busy) R.string.team_loading else R.string.team_try_again), enabled = key !in busy) {
                    readJoinLinkAgain()
                },
            )
        }
        if (joinLink.unsure) {
            row.addView(
                views.secondary(getString(R.string.team_join_link_unsure)).apply { setPadding(0, UIUtils.dp2px(context, 6), 0, 0) },
            )
        }
        errors[key]?.let { row.addView(views.error(it)) }
    }

    /**
     * Makes a new join link, which replaces the team's link on every call (apps/team/models.py
     * Team.create_join_link). So it is sent once, never retried (TeamDialogRequests.makeJoinLink), and when no answer
     * comes the team is read again and its link as it is now is shown, before the control can be pressed again: a
     * second press can't replace a link someone already copied without the person seeing it first. When the team
     * can't be read either, the row offers nothing but reading it again (TeamDialogRules.JoinLinkRow).
     */
    private fun makeJoinLink(team: TeamPayload) {
        val key = "join_link"
        if (key in busy) return
        busy += key
        errors.remove(key)
        joinLink = TeamDialogRules.JoinLinkRow()
        render()
        lifecycleScope.launch {
            val answer = send(TeamDialogRequests.makeJoinLink(team))
            val made = TeamDialogRules.joinLinkAnswer(answer)
            when (made) {
                TeamDialogRules.JoinLinkAnswer.MADE -> {
                    TeamPayload.from(answer.body)?.let { adopt(it) }
                    pill = getString(R.string.team_saved)
                    confirming = null
                    joinLink = joinLink.afterMake(made, teamRead = true)
                }
                TeamDialogRules.JoinLinkAnswer.REFUSED ->
                    errors[key] = answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)
                TeamDialogRules.JoinLinkAnswer.UNKNOWN -> {
                    val reread = send(TeamDialogRequests.load())
                    val current = TeamPayload.from(reread.body)?.takeIf { reread.ok }
                    confirming = null
                    current?.let { adopt(it) }
                    joinLink = joinLink.afterMake(made, teamRead = current != null)
                }
            }
            busy -= key
            render()
        }
    }

    // TeamDialogActivity.kt: the join link row's Try again after neither a new link's answer nor the team came back.
    private fun readJoinLinkAgain() {
        val key = "join_link"
        if (key in busy) return
        busy += key
        render()
        lifecycleScope.launch {
            val reread = send(TeamDialogRequests.load())
            TeamPayload.from(reread.body)?.takeIf { reread.ok }?.let { adopt(it) }
            busy -= key
            render()
        }
    }

    private fun askAbout(
        question: String,
        key: String,
    ) {
        activity = activity.reorganizeAskClosed()
        confirming = question
        errors.remove(key)
        render()
    }

    // TeamDialogActivity.kt: one question asked in place at a time: the dialog's own (confirming), or the Undo question
    // of the team's reorganization, which the Activity log holds with that Undo's last answer (TeamActivityLog.kt).
    private fun closeQuestions() {
        confirming = null
        activity = activity.reorganizeAskClosed()
    }

    private fun renderHandOver(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val group = views.group(content, getString(R.string.team_group_hand_over))
        val key = "hand_over"
        val transfer = team.transfer
        if (transfer != null && !transfer.isPendingOwner) {
            val row =
                views.row(
                    group,
                    views.bolded(R.string.team_hand_over_waiting, transfer.pendingOwner to true),
                    getString(R.string.team_hand_over_until, views.day(TeamDialogRules.parseDate(transfer.expireDate))),
                )
            views.buttons(
                row,
                views.button(
                    getString(
                        if (key in
                            busy
                        ) {
                            R.string.team_cancelling
                        } else {
                            R.string.team_hand_over_cancel
                        },
                    ),
                    enabled = key !in busy,
                ) {
                    act(key, TeamDialogRequests.cancelHandOver(team))
                },
            )
            errors[key]?.let { row.addView(views.error(it)) }
            return
        }
        val candidates = TeamDialogRules.handOverCandidates(team)
        val row = views.row(group, getString(R.string.team_new_owner), getString(TeamDialogRules.handOverNote(team)))
        if (candidates.isEmpty()) {
            row.addView(views.secondary(getString(R.string.team_hand_over_invite_first)))
            return
        }
        val chosen = candidates.firstOrNull { it.userId == handOverTo } ?: candidates.first()
        handOverTo = chosen.userId
        if (confirming == key) {
            views.confirm(
                row,
                views.bolded(R.string.team_hand_over_question, chosen.username to true, team.name to true),
                getString(if (key in busy) R.string.team_asking else R.string.team_hand_over_ask),
                busy = key in busy,
                error = errors[key],
                destructive = false,
                onAction = { act(key, TeamDialogRequests.handOver(team, chosen)) { confirming = null } },
                onCancel = {
                    confirming = null
                    errors.remove(key)
                    render()
                },
            )
            return
        }
        val picker = RadioGroup(this)
        candidates.forEach { member ->
            picker.addView(
                RadioButton(this).apply {
                    id = View.generateViewId()
                    text = member.username
                    setTextColor(views.colors.textPrimary)
                    isChecked = member.userId == chosen.userId
                    tag = member.userId
                },
            )
        }
        picker.setOnCheckedChangeListener { radios, checked -> handOverTo = radios.findViewById<RadioButton>(checked)?.tag as? Long }
        row.addView(picker)
        views.buttons(row, views.button(getString(R.string.team_hand_over_ask)) { askAbout(key, key) })
        errors[key]?.let { row.addView(views.error(it)) }
    }

    private fun renderLeave(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val group = views.group(content, getString(R.string.team_group_leave))
        val key = "leave"
        // TeamDialogActivity.kt: when leaving closes an account the team's single sign-on made, the server's sentence is
        // the row's hint and sits under the question, and the button says so (reader_team.js leave_confirmation).
        val closing = TeamDialogRules.leaveClosing(team)
        val row = views.row(group, getString(R.string.team_leave), closing ?: getString(R.string.team_leave_hint))
        if (confirming == key) {
            val question = views.bolded(R.string.team_leave_question, team.name to true)
            views.confirm(
                row,
                closing?.let { SpannableStringBuilder(question).append("\n\n").append(it) } ?: question,
                getString(if (key in busy) R.string.team_working else TeamDialogRules.leaveButton(team)),
                busy = key in busy,
                error = errors[key],
                onAction = { leave(team) },
                onCancel = {
                    confirming = null
                    errors.remove(key)
                    render()
                },
            )
            return
        }
        views.buttons(row, views.button(getString(R.string.team_leave)) { askAbout(key, key) })
        errors[key]?.let { row.addView(views.error(it)) }
    }

    // ===== Activity =====

    private fun renderActivity(
        content: LinearLayout,
        team: TeamPayload,
    ) {
        val full = TeamDialogRules.sections(team).fullActivity
        val group = views.group(content, getString(R.string.team_tab_activity))
        if (!full) {
            group.addView(
                views.secondary(getString(R.string.team_activity_member_intro)).apply {
                    setPadding(0, UIUtils.dp2px(context, 6), 0, UIUtils.dp2px(context, 4))
                },
            )
        }
        val log = activity
        log.reorganizeOutcome?.let { renderReorganizeOutcome(group, it) }
        if (log.entries.isEmpty()) {
            when {
                log.error != null -> {
                    group.addView(views.error(log.error))
                    views.buttons(group, views.button(getString(R.string.team_try_again)) { loadActivity(log.failedPage ?: 1) })
                }
                log.loading || log.stale -> group.addView(views.secondary(getString(R.string.team_loading)))
                else ->
                    group.addView(
                        views.secondary(getString(if (full) R.string.team_activity_empty_full else R.string.team_activity_empty_member)),
                    )
            }
            return
        }
        for (entry in log.entries) renderEntry(group, team, entry)
        log.error?.let { group.addView(views.error(it)) }
        // TeamDialogActivity.kt: a read that failed is offered again for its own page (TeamActivityLog.nextRead).
        val next = log.nextRead() ?: return
        val label =
            when {
                log.loading -> R.string.team_loading
                next.retry -> R.string.team_try_again
                else -> R.string.team_activity_show_more
            }
        views.buttons(group, views.button(getString(label), enabled = !log.loading) { loadActivity(next.page) })
    }

    private fun renderEntry(
        group: LinearLayout,
        team: TeamPayload,
        entry: TeamActivityEntry,
    ) {
        val row = views.row(group, null)
        row.addView(views.text(views.sentence(TeamActivityText.sentence(entry, team.members, team.role))))
        row.addView(views.secondary(views.moment(TeamDialogRules.parseDate(entry.date))))
        if (TeamActivityText.reorganizationId(entry) != null) {
            renderReorganizeUndo(row, team, entry)
            return
        }
        val undoId = TeamActivityText.undoId(entry) ?: return
        undoResults[undoId]?.let { row.addView(views.secondary(it)) }
        if (!TeamActivityText.offersUndo(entry)) return
        val key = "undo:$undoId"
        if (confirming == key) {
            views.confirm(
                row,
                getString(TeamActivityText.undoQuestion(entry)),
                getString(if (key in busy) R.string.team_working else R.string.team_undo),
                busy = key in busy,
                error = errors[key],
                destructive = false,
                onAction = { undo(team, undoId, key) },
                onCancel = {
                    confirming = null
                    errors.remove(key)
                    render()
                },
            )
        } else {
            views.buttons(row, views.button(getString(R.string.team_undo), enabled = key !in busy) { askAbout(key, key) })
            errors[key]?.let { row.addView(views.error(it)) }
        }
    }

    // TeamDialogActivity.kt: Undo of the team's AI reorganization, on the one entry the server says can be undone and
    // only for the owner and managers (TeamActivityText.offersReorganizeUndo), with its last day under it, asked first in
    // the web's words. A refusal or a lost answer shows under the entry whether or not it still offers Undo once the log
    // is read again (TeamActivityLog.reorganizeNote).
    private fun renderReorganizeUndo(
        row: LinearLayout,
        team: TeamPayload,
        entry: TeamActivityEntry,
    ) {
        val reorganizationId = TeamActivityText.reorganizationId(entry) ?: return
        val key = "reorganize:$reorganizationId"
        val note = activity.reorganizeNote(reorganizationId)?.let(::reorganizeNoteText)
        if (!TeamActivityText.offersReorganizeUndo(entry, team)) {
            note?.let { row.addView(views.error(it)) }
            return
        }
        // TeamDialogActivity.kt: the question opens and closes in the log (TeamActivityLog.reorganizeAsked), which keeps
        // what the last answer said, so a lost answer's note shows in the question too and a later read still settles it.
        if (activity.reorganizeAsking == reorganizationId) {
            views.confirm(
                row,
                views.sentence(TeamActivityText.reorganizeUndoQuestion(team)),
                getString(if (key in busy) R.string.team_working else R.string.team_undo),
                busy = key in busy,
                error = note,
                destructive = false,
                onAction = { undoReorganize(team, entry, key) },
                onCancel = {
                    activity = activity.reorganizeAskClosed()
                    render()
                },
            )
            return
        }
        views.buttons(
            row,
            views.button(getString(R.string.team_undo), enabled = key !in busy) {
                confirming = null
                activity = activity.reorganizeAsked(reorganizationId)
                render()
            },
        )
        TeamActivityText.reorganizeUndoUntil(entry)?.let { until ->
            row.addView(views.secondary(getString(R.string.team_activity_reorganize_undo_until, views.moment(until))))
        }
        note?.let { row.addView(views.error(it)) }
    }

    // TeamDialogActivity.kt: a note under the entry: the server's refusal as it is, or the app's own words when it sent
    // none, or that no answer came.
    private fun reorganizeNoteText(note: TeamReorganizeNote): String =
        when {
            note.lost -> getString(R.string.team_undo_no_answer)
            else -> note.message ?: getString(R.string.team_undo_refused)
        }

    // TeamDialogActivity.kt: what the last Undo of the team's reorganization answered, over the entries
    // (reader_team.js make_reorganize_outcome), said aloud by TalkBack as it appears.
    private fun renderReorganizeOutcome(
        group: LinearLayout,
        outcome: TeamReorganizeOutcome,
    ) {
        val row = views.row(group, getString(R.string.team_activity_reorganize_undone))
        row.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        for (line in TeamActivityText.reorganizeUndoLines(outcome)) {
            row.addView(views.text(views.sentence(line)).apply { setPadding(0, UIUtils.dp2px(context, 4), 0, 0) })
        }
    }

    // TeamDialogActivity.kt: Undo of the team's reorganization (POST /team/undo_reorganize). An earlier answer goes as
    // another is sent. The answer belongs to the team and role it was asked by: once GET /team/ has answered with
    // another, it shows nothing (TeamActivityLog.reorganizeAnswered), though the feed list is still read again when it
    // was undone, since the team's folders changed. Otherwise, once it is undone its answer shows over the log, its
    // entry offers Undo no more, the pill says so and the feed list is read again, as after any change of the team's
    // folders; a refusal shows the server's words under the entry, and no answer says it didn't go through and leaves
    // Undo to be pressed again until a read shows it went through (loadActivity). The log is read again either way, so
    // Undo moves to the entry that can be undone now, if any.
    private fun undoReorganize(
        team: TeamPayload,
        entry: TeamActivityEntry,
        key: String,
    ) {
        val request = TeamDialogRequests.undoReorganize(team, entry) ?: return
        val reorganizationId = TeamActivityText.reorganizationId(entry) ?: return
        if (key in busy) return
        val askedFor = team.id to team.role
        busy += key
        activity = activity.reorganizeSent(reorganizationId)
        render()
        lifecycleScope.launch {
            val undo = TeamReorganizeUndo.from(send(request))
            busy -= key
            val answered = activity.reorganizeAnswered(askedFor, reorganizationId, undo)
            // TeamDialogActivity.kt: the log gives itself back for an answer it doesn't take.
            val taken = answered !== activity
            activity = answered
            if (undo is TeamReorganizeUndo.Undone) {
                if (taken) pill = getString(R.string.team_undone_short)
                reloadFeeds()
            }
            loadActivity(1)
        }
    }

    private fun loadActivity(page: Int) {
        val team = team ?: return
        val started = activity.begin(page) ?: return
        activity = started
        val read = started.read
        render()
        lifecycleScope.launch {
            val answer = send(TeamDialogRequests.activity(team, page))
            val loaded = TeamActivityPage.from(answer.body)?.takeIf { answer.ok }
            activity = activity.answered(read, page, loaded, answer.message ?: getString(R.string.team_menu_refused))
            // TeamDialogActivity.kt: the read showed that an Undo whose answer was lost went through.
            if (activity.feedsToRead) {
                activity = activity.feedsRead()
                reloadFeeds()
            }
            render()
        }
    }

    // TeamDialogActivity.kt: Undo from Activity (apps/team/views.py undo_mark_read). The log is read again either way,
    // so the entry stops offering Undo and the entry saying it was undone appears; the counts and an open list follow
    // on the sync it starts.
    private fun undo(
        team: TeamPayload,
        undoId: Long,
        key: String,
    ) {
        if (key in busy) return
        busy += key
        render()
        lifecycleScope.launch {
            val result =
                if (TeamBillingFixtures.state(this@TeamDialogActivity) != null) {
                    TeamReadStatus.UndoResult.NoAnswer
                } else {
                    teamApi.undoMarkRead(team.id, undoId)
                }
            busy -= key
            confirming = null
            undoResults[undoId] = TeamText(this@TeamDialogActivity).undoResult(result)
            if (result is TeamReadStatus.UndoResult.Undone || result is TeamReadStatus.UndoResult.UndoneExcept) {
                pill = getString(R.string.team_undone_short)
                // TeamDialogActivity.kt: the Undo notice of the same mark has nothing left to offer.
                TeamMarkNotices.notices.value
                    ?.takeIf { it.notice.undoId == undoId }
                    ?.let { TeamMarkNotices.dismiss(it) }
                reloadFeeds()
            }
            loadActivity(1)
        }
    }

    // ===== Changes =====

    /**
     * Sends one change and draws the team it answers with. A refusal shows the server's own words where the control
     * is; one for something gone reads the team again.
     */
    private fun act(
        key: String,
        request: TeamRequests.Request,
        reloadFeeds: Boolean = false,
        saved: Int = R.string.team_saved,
        after: () -> Unit = {},
    ) {
        if (key in busy) return
        busy += key
        errors.remove(key)
        render()
        lifecycleScope.launch {
            val answer = send(request)
            busy -= key
            if (answer.ok) {
                TeamPayload.from(answer.body)?.let { adopt(it) }
                pill = getString(saved)
                after()
                if (reloadFeeds) reloadFeeds()
            } else {
                errors[key] = answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)
                if (answer.reason == "not_found") load(showTab = false)
            }
            render()
        }
    }

    private fun sendInvites(team: TeamPayload) {
        val key = "invite"
        val typed = drafts["invite_emails"].orEmpty()
        if (TeamDialogRequests.emails(typed).isEmpty()) {
            errors[key] = getString(R.string.team_invite_empty)
            render()
            return
        }
        if (key in busy) return
        busy += key
        errors.remove(key)
        render()
        lifecycleScope.launch {
            val answer =
                send(
                    TeamDialogRequests.invite(
                        team,
                        typed,
                        inviteRole,
                        folderIds = inviteFolderIds.toList(),
                        groupIds = inviteGroupIds.toList(),
                    ),
                )
            busy -= key
            if (answer.ok) {
                TeamPayload.from(answer.body)?.let { adopt(it) }
                drafts.remove("invite_emails")
                inviteFolderIds.clear()
                inviteGroupIds.clear()
                pill = getString(R.string.team_invites_sent)
            } else {
                val invalid =
                    answer.body
                        ?.getAsJsonArray("invalid_emails")
                        ?.mapNotNull { it.takeIf { e -> e.isJsonPrimitive }?.asString }
                        .orEmpty()
                errors[key] =
                    listOfNotNull(
                        answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused),
                        invalid.takeIf { it.isNotEmpty() }?.let { getString(R.string.team_invite_invalid, it.joinToString(", ")) },
                    ).joinToString(" ")
            }
            render()
        }
    }

    private fun leave(team: TeamPayload) {
        val key = "leave"
        if (key in busy) return
        busy += key
        errors.remove(key)
        render()
        lifecycleScope.launch {
            val answer = send(TeamDialogRequests.leave(team))
            busy -= key
            if (!answer.ok) {
                errors[key] = answer.message?.takeIf { it.isNotBlank() } ?: getString(R.string.team_menu_refused)
                render()
                return@launch
            }
            Toast.makeText(this@TeamDialogActivity, getString(R.string.team_left, team.name), Toast.LENGTH_LONG).show()
            reloadFeeds()
            finish()
        }
    }

    private fun copyLink(url: String) {
        getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText(getString(R.string.team_join_link_label), url))
        pill = getString(R.string.team_join_link_copied)
        render()
    }

    private fun shareLink(url: String) {
        val send =
            Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, url)
            }
        startActivity(Intent.createChooser(send, getString(R.string.team_join_link_share)))
    }

    internal fun reloadFeeds() {
        syncServiceState.forceFeedsFolders()
        FeedUtils.triggerSync(applicationContext)
    }

    companion object {
        private const val EXTRA_TAB = "team_tab"
        private const val EXTRA_FOLDER = "team_folder"
        private const val EXTRA_FOLDER_ID = "team_folder_id"
        private const val EXTRA_SITE_ID = "team_site_id"
        private const val EXTRA_NOTIFY = "team_notify"
        private const val EXTRA_RULE_ID = "team_rule_id"
        private const val EXTRA_TEST_ME = "team_test_me"
        private const val NO_FOLDER = -1L
        private const val STATE_TAB = "team_tab"
        private const val STATE_SECURITY = "team_security_drafts"
        private const val STATE_PERSONAL_EMAIL = "team_personal_email_shown"
        private const val STATE_PERSONAL_EMAIL_DRAFT = "team_personal_email_draft"

        /**
         * Hands Slack's return on <socialCallbackScheme>://team-slack (TeamSlackReturnActivity.kt) to the team dialog
         * open in this task, closing the browser tab above it; with none open, a new one on the Notifications tab.
         */
        fun slackReturned(
            context: Context,
            data: Uri?,
        ) {
            val intent =
                Intent(context, TeamDialogActivity::class.java)
                    .setData(data)
                    .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            context.startActivity(intent)
        }

        /** Opens the team dialog on a tab. */
        @JvmStatic
        @JvmOverloads
        fun open(
            context: Context,
            tab: Tab = Tab.MEMBERS,
        ) {
            context.startActivity(Intent(context, TeamDialogActivity::class.java).putExtra(EXTRA_TAB, tab.name))
        }

        /**
         * Opens a team folder's settings in the Folders tab: folderId is its id, or null for the team's top level
         * folder while it has none. Back from them returns to where they were asked for.
         */
        @JvmStatic
        fun openFolder(
            context: Context,
            folderId: Long?,
        ) {
            context.startActivity(
                Intent(context, TeamDialogActivity::class.java)
                    .putExtra(EXTRA_TAB, Tab.FOLDERS.name)
                    .putExtra(EXTRA_FOLDER, true)
                    .putExtra(EXTRA_FOLDER_ID, folderId ?: NO_FOLDER),
            )
        }

        /**
         * "Notifications for the team" from a team folder's or a team site's menu, or a banner's "Set them up": the
         * folder's settings at their Notifications group, or, with siteId, that site's own notifications in the folder.
         */
        @JvmStatic
        fun openNotifications(
            context: Context,
            folderId: Long,
            siteId: Long?,
        ) {
            context.startActivity(
                Intent(context, TeamDialogActivity::class.java)
                    .putExtra(EXTRA_TAB, Tab.FOLDERS.name)
                    .putExtra(EXTRA_FOLDER, true)
                    .putExtra(EXTRA_FOLDER_ID, folderId)
                    .putExtra(EXTRA_SITE_ID, siteId ?: NO_FOLDER)
                    .putExtra(EXTRA_NOTIFY, true),
            )
        }

        /** "Send yourself a test" from "Your checkup": the Notifications tab with the test sheet addressed to the reader alone. */
        @JvmStatic
        fun openTestToMe(context: Context) {
            context.startActivity(
                Intent(context, TeamDialogActivity::class.java)
                    .putExtra(EXTRA_TAB, Tab.NOTIFICATIONS.name)
                    .putExtra(EXTRA_TEST_ME, true),
            )
        }

        /** A banner's Checkup: the Notifications tab, by folder, with the rule lit. */
        @JvmStatic
        fun openCheckup(
            context: Context,
            ruleId: Long,
        ) {
            context.startActivity(
                Intent(context, TeamDialogActivity::class.java)
                    .putExtra(EXTRA_TAB, Tab.NOTIFICATIONS.name)
                    .putExtra(EXTRA_RULE_ID, ruleId),
            )
        }
    }
}
