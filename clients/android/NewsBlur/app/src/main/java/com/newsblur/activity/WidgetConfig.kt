package com.newsblur.activity

import android.appwidget.AppWidgetManager
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.TextView
import com.newsblur.R
import com.newsblur.databinding.ActivityWidgetConfigBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.di.IconLoader
import com.newsblur.domain.Feed
import com.newsblur.team.TeamStateStore
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedUtils
import com.newsblur.util.ImageLoader
import com.newsblur.util.UIUtils
import com.newsblur.viewModel.FeedFolderData
import com.newsblur.widget.TeamWidgetFolderOption
import com.newsblur.widget.TeamWidgetHelper
import com.newsblur.widget.TeamWidgetSelection
import com.newsblur.widget.WidgetUtils.updateWidget
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

@AndroidEntryPoint
class WidgetConfig : FeedChooser() {
    @Inject
    lateinit var feedUtils: FeedUtils

    @Inject
    @IconLoader
    lateinit var iconLoader: ImageLoader

    private lateinit var binding: ActivityWidgetConfigBinding
    private var teamFolderOptions: List<TeamWidgetFolderOption> = emptyList()
    private var activeTeamSelection: TeamWidgetSelection? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // WidgetConfig.kt saves feed toggles live without a separate Save button, so report RESULT_OK
        // with the widget ID whenever the launcher opens this activity via APPWIDGET_CONFIGURE.
        val appWidgetId =
            intent?.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID)
                ?: AppWidgetManager.INVALID_APPWIDGET_ID
        if (appWidgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
            setResult(RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId))
        }
    }

    override fun onPause() {
        super.onPause()
        // notify widget to update next time it's viewed
        updateWidget(this)
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        val inflater = menuInflater
        inflater.inflate(R.menu.menu_feed_chooser, menu)
        return true
    }

    override fun onPrepareOptionsMenu(menu: Menu): Boolean {
        super.onPrepareOptionsMenu(menu)
        menu.findItem(R.id.menu_mute_all).setVisible(false)
        menu.findItem(R.id.menu_mute_none).setVisible(false)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        if (item.itemId == R.id.menu_select_all) {
            selectAllFeeds()
            return true
        } else if (item.itemId == R.id.menu_select_none) {
            clearTeamFolderAndSelectFeeds(emptySet())
            return true
        } else {
            return super.onOptionsItemSelected(item)
        }
    }

    override fun bindLayout() {
        binding = ActivityWidgetConfigBinding.inflate(layoutInflater)
        this.applyView(binding)
        UIUtils.setupToolbar(this, R.drawable.logo, getString(R.string.widget), true)
        binding.teamWidgetClear.setOnClickListener { clearTeamFolderSelection() }
        applyTeamWidgetTheme()
    }

    override fun setupList() {
        adapter = WidgetConfigAdapter(feedUtils, iconLoader, prefsRepo) { onManualFeedSelectionChanged() }
        binding.listView.setAdapter(adapter)
    }

    public override fun setAdapterData() {
        val feedIds = prefsRepo.getWidgetFeedIds() ?: feeds.map { it.feedId }.toSet()
        adapter.setFeedIds(feedIds)

        super.setAdapterData()
        binding.listView.visibility = if (feeds.isEmpty()) View.GONE else View.VISIBLE
        binding.textNoSubscriptions.visibility = if (feeds.isEmpty()) View.VISIBLE else View.GONE
    }

    override fun processData(data: FeedFolderData) {
        folders.clear()
        folders.addAll(data.folders)

        feeds.clear()
        feeds.addAll(data.feeds.filter { it.active })

        folderNames.clear()
        folderChildren.clear()
        val feedMap = feeds.associateBy { it.feedId }

        for (folder in folders) {
            val activeFeeds = ArrayList<Feed>()
            for (feedId in folder.feedIds) {
                val feed = feedMap[feedId]
                if (feed != null && feed.active && !activeFeeds.contains(feed)) {
                    activeFeeds.add(feed)
                }
            }
            folderNames.add(folder.flatName())
            folderChildren.add(activeFeeds)
        }

        // WidgetConfig.kt: resolve visible team folders and clear stale team widget selections cleanly.
        val team = TeamStateStore.current(dbHelper, prefsRepo)
        teamFolderOptions = TeamWidgetHelper.buildTeamFolderOptions(team, data)
        val storedSelection = prefsRepo.getWidgetTeamSelection()
        val resolvedOption = TeamWidgetHelper.resolveTeamSelection(storedSelection, teamFolderOptions)
        if (storedSelection != null && resolvedOption == null) {
            prefsRepo.clearWidgetTeamSelection()
            activeTeamSelection = null
        } else if (resolvedOption != null) {
            val refreshed = resolvedOption.toSelection()
            if (refreshed != storedSelection) {
                prefsRepo.setWidgetTeamSelection(refreshed)
            }
            activeTeamSelection = refreshed
        } else {
            activeTeamSelection = null
        }

        renderTeamWidgetSection()
        setAdapterData()
    }

    private fun selectAllFeeds() {
        clearTeamFolderAndSelectFeeds(feeds.map { it.feedId }.toSet())
    }

    private fun clearTeamFolderAndSelectFeeds(feedIds: Set<String>) {
        prefsRepo.clearWidgetTeamSelection()
        activeTeamSelection = null
        replaceWidgetFeedIds(feedIds)
        renderTeamWidgetSection()
    }

    private fun selectTeamFolder(option: TeamWidgetFolderOption) {
        val selection = option.toSelection()
        prefsRepo.setWidgetTeamSelection(selection)
        activeTeamSelection = selection
        replaceWidgetFeedIds(option.feedIds)
        renderTeamWidgetSection()
        updateWidget(this)
    }

    private fun clearTeamFolderSelection() {
        prefsRepo.clearWidgetTeamSelection()
        activeTeamSelection = null
        renderTeamWidgetSection()
        updateWidget(this)
    }

    private fun onManualFeedSelectionChanged() {
        if (activeTeamSelection != null) {
            activeTeamSelection = null
            renderTeamWidgetSection()
        }
    }

    private fun applyTeamWidgetTheme() {
        val colors = AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this))
        binding.teamWidgetSection.setBackgroundColor(colors.cardBackground)
        binding.teamWidgetDivider.setBackgroundColor(colors.cardBorder)
        binding.teamWidgetIcon.imageTintList = ColorStateList.valueOf(colors.scopeActive)
        binding.teamWidgetTitle.setTextColor(colors.textPrimary)
        binding.teamWidgetSubtitle.setTextColor(colors.textSecondary)
        binding.teamWidgetClear.setTextColor(colors.scopeActive)
    }

    private fun renderTeamWidgetSection() {
        if (teamFolderOptions.isEmpty()) {
            binding.teamWidgetSection.visibility = View.GONE
            binding.teamWidgetDivider.visibility = View.GONE
            return
        }

        val colors = AiClassifierPalette.colors(prefsRepo.getResolvedTheme(this))
        applyTeamWidgetTheme()
        binding.teamWidgetSection.visibility = View.VISIBLE
        binding.teamWidgetDivider.visibility = View.VISIBLE

        val selection = activeTeamSelection
        binding.teamWidgetClear.visibility = if (selection != null) View.VISIBLE else View.GONE
        binding.teamWidgetSubtitle.text =
            if (selection != null) {
                TeamWidgetHelper.headerSubtitle(this, selection)
            } else {
                getString(R.string.team_widget_section_subtitle)
            }

        binding.teamWidgetChips.removeAllViews()
        teamFolderOptions.forEachIndexed { index, option ->
            val selected = selection?.folderPath == option.flatPath
            val chip = buildTeamFolderChip(option, selected, colors)
            val params =
                LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                ).apply {
                    if (index > 0) marginStart = UIUtils.dp2px(this@WidgetConfig, 8)
                }
            binding.teamWidgetChips.addView(chip, params)
        }
    }

    private fun buildTeamFolderChip(
        option: TeamWidgetFolderOption,
        selected: Boolean,
        colors: AiClassifierPalette.Colors,
    ): LinearLayout {
        val horizontalPad = UIUtils.dp2px(this, 12)
        val verticalPad = UIUtils.dp2px(this, 7)
        val chip =
            LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                isClickable = true
                isFocusable = true
                setPaddingRelative(horizontalPad, verticalPad, horizontalPad, verticalPad)
                background =
                    GradientDrawable().apply {
                        setColor(if (selected) colors.focusBackground else colors.inputBackground)
                        setStroke(
                            UIUtils.dp2px(this@WidgetConfig, 1),
                            if (selected) colors.accent else colors.cardBorder,
                        )
                        cornerRadius = UIUtils.dp2px(this@WidgetConfig, 16).toFloat()
                    }
                setOnClickListener { selectTeamFolder(option) }
            }

        if (selected) {
            val checkSize = UIUtils.dp2px(this, 14)
            chip.addView(
                ImageView(this).apply {
                    setImageResource(R.drawable.ic_check)
                    imageTintList = ColorStateList.valueOf(colors.accent)
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                },
                LinearLayout.LayoutParams(checkSize, checkSize).apply {
                    marginEnd = UIUtils.dp2px(this@WidgetConfig, 6)
                },
            )
        }

        chip.addView(
            TextView(this).apply {
                text = option.displayTitle
                textSize = 13f
                setTextColor(if (selected) colors.focusText else colors.textPrimary)
                if (selected) setTypeface(typeface, Typeface.BOLD)
            },
        )

        val description =
            "${option.displayTitle}, ${TeamWidgetHelper.headerSubtitle(this, option.toSelection())}"
        chip.accessibilityDelegate =
            object : View.AccessibilityDelegate() {
                override fun onInitializeAccessibilityNodeInfo(
                    host: View,
                    info: AccessibilityNodeInfo,
                ) {
                    super.onInitializeAccessibilityNodeInfo(host, info)
                    info.className = RadioButton::class.java.name
                    info.isCheckable = true
                    info.isChecked = selected
                    info.contentDescription = description
                }
            }
        return chip
    }

    private fun replaceWidgetFeedIds(feedIds: Set<String>) {
        prefsRepo.setWidgetFeedIds(feedIds)
        adapter.replaceFeedIds(feedIds)
    }
}
