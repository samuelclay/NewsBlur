package com.newsblur.activity

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.Toast
import androidx.core.view.isVisible
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.recyclerview.widget.ConcatAdapter
import androidx.recyclerview.widget.RecyclerView
import com.newsblur.R
import com.newsblur.databinding.ActivityNotificationsBinding
import com.newsblur.databinding.ViewNotificationsItemBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.di.IconLoader
import com.newsblur.domain.Feed
import com.newsblur.push.NotificationDevice
import com.newsblur.team.NotifyEntry
import com.newsblur.team.TeamDialogActivity
import com.newsblur.team.TeamMenus
import com.newsblur.team.TeamNotifyYours
import com.newsblur.team.TeamNotifyYoursViews
import com.newsblur.team.TeamSheetViews
import com.newsblur.util.DeviceNotifications
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedExt.isNotifyAndroid
import com.newsblur.util.ImageLoader
import com.newsblur.util.UIUtils
import com.newsblur.util.setViewGone
import com.newsblur.util.setViewVisible
import com.newsblur.viewModel.NotificationsViewModel
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import javax.inject.Inject

@AndroidEntryPoint
class NotificationsActivity :
    NbActivity(),
    NotificationsAdapter.Listener {
    @IconLoader
    @Inject
    lateinit var imageLoader: ImageLoader

    @Inject
    lateinit var notificationDevice: NotificationDevice

    private lateinit var binding: ActivityNotificationsBinding
    private lateinit var viewModel: NotificationsViewModel
    private lateinit var adapter: NotificationsAdapter

    // NotificationsActivity.kt: the team's parts above the person's own sites (team/TeamNotifyYoursViews.kt), drawn
    // into one row of the list, which an account on no team never shows.
    private lateinit var views: TeamSheetViews
    private lateinit var teamViews: TeamNotifyYoursViews
    private lateinit var teamContent: LinearLayout
    private val teamRow = TeamRow()
    private var teamRowShown = false

    // NotificationsActivity.kt: the site the screen was opened for, from a team site's "Your notifications".
    private var siteId: String? = null

    // NotificationsActivity.kt: this device's line, read again each time the screen comes back (Android's permission
    // question and the system's settings both return here). Read only for someone on a team.
    private var deviceLine: TeamNotifyYours.DeviceLine? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        viewModel = ViewModelProvider(this)[NotificationsViewModel::class.java]
        binding = ActivityNotificationsBinding.inflate(layoutInflater)
        applyView(binding)
        siteId = intent.getStringExtra(EXTRA_FEED_ID)

        setupUI()
        setupListeners()
    }

    override fun onResume() {
        super.onResume()
        // Android's permission dialog and the app's system settings both return here.
        updateNotificationsOffBanner()
        readDeviceLine()
    }

    private fun setupUI() {
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.notifications_title), true)
        views = TeamSheetViews(this, AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this)))
        teamContent =
            LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                val pad = UIUtils.dp2px(this@NotificationsActivity, 12)
                setPadding(pad, 0, pad, pad)
                layoutParams = RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        teamViews = TeamNotifyYoursViews(this, views, viewModel.yours, TeamHost())
        adapter = NotificationsAdapter(imageLoader, this)
        binding.content.adapter = ConcatAdapter(teamRow, adapter)
    }

    private fun setupListeners() {
        binding.btnEnableNotifications.setOnClickListener {
            DeviceNotifications.turnOn(this, prefsRepo)
            updateNotificationsOffBanner()
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                viewModel.feeds.combine(viewModel.drawn) { feeds, _ -> feeds }.collect { render(it) }
            }
        }
    }

    /**
     * NotificationsActivity.kt: the team's parts, then the person's own sites: every site with a setting of theirs, a
     * team site only for a setting of its own (TeamNotifyYours.listedAmongOwn), each row showing their own setting.
     */
    private fun render(feeds: Map<String, Feed>) {
        if (deviceLine == null) readDeviceLine()
        val rows =feeds.values.filter(TeamNotifyYours::listedAmongOwn).map(viewModel.yours::ownRow)
        teamContent.removeAllViews()
        val drew = teamViews.render(teamContent, siteId?.let(feeds::get), feeds.values, viewModel.team != null)
        if (drew && rows.isNotEmpty()) {
            teamContent.addView(
                views.text(getString(R.string.team_yours_all_notifications), 13f, views.colors.textSecondary, bold = true).apply {
                    setPadding(UIUtils.dp2px(this@NotificationsActivity, 4), UIUtils.dp2px(this@NotificationsActivity, 16), 0, 0)
                },
            )
        }
        teamRow.show(drew)
        // NotificationsActivity.kt: the screen opens at its top, on the site it was opened for, even when the team's
        // parts are drawn after the person's own sites.
        if (drew && !teamRowShown) binding.content.scrollToPosition(0)
        teamRowShown = teamRowShown || drew
        if (drew || rows.isNotEmpty()) {
            binding.content.setViewVisible()
            binding.txtNoNotifications.setViewGone()
        } else {
            binding.content.setViewGone()
            binding.txtNoNotifications.setViewVisible()
        }
        adapter.refreshFeeds(rows)
        updateNotificationsOffBanner()
        // NotificationsActivity.kt: a team site's own save that was refused, or got no answer, has been put back.
        viewModel.yours.takeNotice()?.let { notice ->
            Toast.makeText(this, notice.message ?: getString(R.string.team_undo_no_answer), Toast.LENGTH_LONG).show()
        }
    }

    override fun onFeedUpdated(feed: Feed) {
        if (!viewModel.yours.ownChanged(feed, null, filterOnly = false)) viewModel.updateFeed(this, feed)
        updateNotificationsOffBanner()
    }

    override fun onFilterChosen(feed: Feed) {
        if (!viewModel.yours.ownChanged(feed, null, filterOnly = true)) viewModel.updateFeed(this, feed)
    }

    override fun onFrequencyChosen(
        feed: Feed,
        frequency: String,
    ) {
        if (!viewModel.yours.ownChanged(feed, frequency, filterOnly = false)) viewModel.updateFeed(this, feed, frequency)
    }

    override fun onAndroidNotificationsEnabled() {
        DeviceNotifications.turnOn(this, prefsRepo)
        updateNotificationsOffBanner()
    }

    /** NotificationsActivity.kt: feeds set to notify on Android stay silent while this device has notifications off. */
    private fun updateNotificationsOffBanner() {
        val hasAndroidFeeds = viewModel.feeds.value.values.any { it.isNotifyAndroid() }
        binding.notificationsOffBanner.isVisible = hasAndroidFeeds && !DeviceNotifications.isOn(this, prefsRepo)
    }

    // NotificationsActivity.kt: what Android and the app's own switch say, as the device report reads them
    // (NotificationDevice.Facts), never read a second way here.
    private fun readDeviceLine() {
        if (viewModel.team == null || deviceReading) return
        deviceReading = true
        lifecycleScope.launch {
            val facts = withContext(Dispatchers.IO) { notificationDevice.readFacts() }
            val tablet = resources.configuration.smallestScreenWidthDp >= TABLET_WIDTH_DP
            deviceLine = TeamNotifyYours.deviceLine(facts.permission, facts.appOn, tablet)
            deviceReading = false
            render(viewModel.feeds.value)
        }
    }

    private var deviceReading = false

    /** The one row of the list the team's parts are drawn in, shown only when there is something to draw. */
    private inner class TeamRow : RecyclerView.Adapter<RecyclerView.ViewHolder>() {
        private var shown = false

        fun show(now: Boolean) {
            if (now == shown) return
            shown = now
            if (now) notifyItemInserted(0) else notifyItemRemoved(0)
        }

        override fun getItemCount(): Int = if (shown) 1 else 0

        override fun onCreateViewHolder(
            parent: ViewGroup,
            viewType: Int,
        ): RecyclerView.ViewHolder {
            (teamContent.parent as? ViewGroup)?.removeView(teamContent)
            return object : RecyclerView.ViewHolder(teamContent) {}
        }

        override fun onBindViewHolder(
            holder: RecyclerView.ViewHolder,
            position: Int,
        ) = Unit
    }

    /** What the team's parts ask of the screen. */
    private inner class TeamHost : TeamNotifyYoursViews.Host {
        override fun siteTitle(feedId: Long): String? = viewModel.feeds.value[feedId.toString()]?.title

        override fun addOwnRow(
            parent: LinearLayout,
            feed: Feed,
        ) {
            val row = ViewNotificationsItemBinding.inflate(layoutInflater, parent, false)
            parent.addView(row.root)
            NotificationsAdapter.ViewHolder(row, imageLoader).bind(viewModel.yours.ownRow(feed), this@NotificationsActivity)
        }

        // NotificationsActivity.kt: a folder's rule opens at its folder; a site's own rule at the site, in the first
        // team folder holding it, as the menus' "Notifications for the team" does (TeamMenus.notificationsPlace).
        private fun rulePlace(entry: NotifyEntry): Pair<Long, Long?>? {
            val place = entry.place ?: return null
            if (!place.isSite) return place.folderId?.let { it to null }
            return TeamMenus.notificationsPlace(viewModel.team, null, place.feedId?.toString())
        }

        override fun canOpenRule(entry: NotifyEntry): Boolean = rulePlace(entry) != null

        override fun openRule(entry: NotifyEntry) {
            val (folderId, siteId) = rulePlace(entry) ?: return
            TeamDialogActivity.openNotifications(this@NotificationsActivity, folderId, siteId)
        }

        override fun sendTest() = TeamDialogActivity.openTestToMe(this@NotificationsActivity)

        override fun deviceLine(): TeamNotifyYours.DeviceLine? = deviceLine

        override fun deviceAction(action: TeamNotifyYours.DeviceAction) {
            val context = this@NotificationsActivity
            when (action) {
                // NotificationsActivity.kt: Android asks in this tap; its answer comes back to onResume, which reads the line again.
                TeamNotifyYours.DeviceAction.ASK -> DeviceNotifications.turnOn(context, prefsRepo)
                TeamNotifyYours.DeviceAction.SYSTEM_SETTINGS ->
                    startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
                TeamNotifyYours.DeviceAction.APP_SETTINGS -> startActivity(Intent(context, com.newsblur.activity.Settings::class.java))
                TeamNotifyYours.DeviceAction.NONE -> Unit
            }
        }

        override fun redraw() = render(viewModel.feeds.value)
    }

    companion object {
        private const val EXTRA_FEED_ID = "notifications_feed_id"
        private const val TABLET_WIDTH_DP = 600

        /** Opens the Notifications screen on a team site: its team's rules, the person's own setting, and what reaches them. */
        @JvmStatic
        fun openForSite(
            context: Context,
            feedId: String,
        ) {
            context.startActivity(Intent(context, NotificationsActivity::class.java).putExtra(EXTRA_FEED_ID, feedId))
        }
    }
}
