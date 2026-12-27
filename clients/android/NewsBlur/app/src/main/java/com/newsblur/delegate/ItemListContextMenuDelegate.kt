package com.newsblur.delegate

import android.view.Menu
import android.view.MenuInflater
import android.view.MenuItem
import android.view.View
import android.widget.EditText
import androidx.core.view.isVisible
import com.newsblur.R
import com.newsblur.activity.ItemsList
import com.newsblur.fragment.ItemSetFragment
import com.newsblur.fragment.SaveSearchFragment
import com.newsblur.network.FolderPath
import com.newsblur.team.TeamDialogActivity
import com.newsblur.team.TeamMenus
import com.newsblur.team.TeamState
import com.newsblur.team.TeamStateStore
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedSet
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.FeedUtils
import com.newsblur.util.FeedUtils.Companion.triggerSync
import com.newsblur.util.ListTextSize
import com.newsblur.util.ListTextSize.Companion.fromSize
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReadFilter
import com.newsblur.util.ReadingActionListener
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.StoryListStyle
import com.newsblur.relevance.RelevanceRules
import com.newsblur.relevance.RelevanceViews
import com.newsblur.util.StoryOrder
import com.newsblur.util.ThumbnailStyle

interface ItemListContextMenuDelegate {
    fun onCreateMenuOptions(
        menu: Menu,
        menuInflater: MenuInflater,
        fs: FeedSet,
    ): Boolean

    fun onPrepareMenuOptions(
        menu: Menu,
        fs: FeedSet,
        showSavedSearch: Boolean,
    ): Boolean

    fun onOptionsItemSelected(
        item: MenuItem,
        fragment: ItemSetFragment,
        fs: FeedSet,
        searchInputView: EditText,
        saveSearchFeedId: String?,
    ): Boolean
}

open class ItemListContextMenuDelegateImpl(
    private val activity: ItemsList,
    private val feedUtils: FeedUtils,
    private val prefsRepo: PrefsRepo,
    private val syncServiceState: SyncServiceState,
) : ItemListContextMenuDelegate,
    ReadingActionListener by activity {
    override fun onCreateMenuOptions(
        menu: Menu,
        menuInflater: MenuInflater,
        fs: FeedSet,
    ): Boolean {
        menuInflater.inflate(R.menu.itemslist, menu)

        if (fs.isGlobalShared ||
            fs.isAllSocial ||
            fs.isFilterSaved ||
            fs.isAllSaved ||
            fs.isAllHighlights ||
            fs.isSingleSavedTag ||
            fs.isInfrequent ||
            fs.isTrending ||
            fs.isAllRead
        ) {
            menu.findItem(R.id.menu_mark_all_as_read).isVisible = false
        }

        if (fs.isGlobalShared ||
            fs.isAllSocial ||
            fs.isAllRead
        ) {
            menu.findItem(R.id.menu_story_order).isVisible = false
        }

        val hideReadFilter =
            fs.isGlobalShared ||
                fs.isFilterSaved ||
                fs.isAllSaved ||
                fs.isAllHighlights ||
                fs.isSingleSavedTag ||
                fs.isAllRead
        if (hideReadFilter) {
            menu.findItem(R.id.menu_read_filter).isVisible = false
        }

        if (hideReadFilter || fs.isInfrequent) {
            menu.findItem(R.id.menu_story_content_preview_style).isVisible = false
            menu.findItem(R.id.menu_story_thumbnail_style).isVisible = false
        }

        if (fs.isGlobalShared ||
            fs.isAllSocial ||
            fs.isInfrequent ||
            fs.isAllRead
        ) {
            menu.findItem(R.id.menu_search_stories).isVisible = false
        }

        menu.findItem(R.id.menu_discover_related_sites).isVisible = activity.shouldShowDiscoverAction();

        if (!fs.isSingleNormal || fs.isFilterSaved) {
            menu.findItem(R.id.menu_choose_folders).isVisible = false
            menu.findItem(R.id.menu_mute_feed).isVisible = false
            menu.findItem(R.id.menu_unmute_feed).isVisible = false
            menu.findItem(R.id.menu_notifications).isVisible = false
            menu.findItem(R.id.menu_delete_feed).isVisible = false
            menu.findItem(R.id.menu_instafetch_feed).isVisible = false
            menu.findItem(R.id.menu_intel).isVisible = false
            menu.findItem(R.id.menu_rename_feed).isVisible = false
            menu.findItem(R.id.menu_statistics).isVisible = false
        }

        // ItemListContextMenuDelegate.kt: a team folder's and a team site's stories offer the team's notifications,
        // and on a team site the person's own item says it is theirs. A site that is no team's keeps its own menu.
        val team = TeamStateStore.peek()
        if (teamNotificationsPlace(team, fs) != null) {
            menu.findItem(R.id.menu_team_notifications).isVisible = true
            if (fs.isSingleNormal) menu.findItem(R.id.menu_notifications).setTitle(R.string.team_menu_your_notifications)
        }

        menu.findItem(R.id.menu_rename_folder).isVisible = fs.isFolder
        menu.findItem(R.id.menu_mute_folder).isVisible = fs.isFolder
        menu.findItem(R.id.menu_unmute_folder).isVisible = fs.isFolder
        menu.findItem(R.id.menu_delete_folder).isVisible = fs.isFolder

        if (!fs.isInfrequent) {
            menu.findItem(R.id.menu_infrequent_cutoff).isVisible = false
        }

        return true
    }

    override fun onPrepareMenuOptions(
        menu: Menu,
        fs: FeedSet,
        showSavedSearch: Boolean,
    ): Boolean {
        val storyOrder = prefsRepo.getStoryOrder(fs)
        if (storyOrder == StoryOrder.NEWEST) {
            menu.findItem(R.id.menu_story_order_newest).isChecked = true
        } else if (storyOrder == StoryOrder.OLDEST) {
            menu.findItem(R.id.menu_story_order_oldest).isChecked = true
        } else if (storyOrder == StoryOrder.RELEVANCE) {
            menu.findItem(R.id.menu_story_order_relevance).isChecked = true
        }
        // ItemListContextMenuDelegate.kt: Relevance is offered on a site, a folder, All Site Stories and Infrequent,
        // with the plan's name beside it for an account without the plan (relevance/RelevanceRules.kt).
        menu.findItem(R.id.menu_story_order_relevance)?.let { item ->
            item.isVisible = RelevanceRules.offers(fs)
            item.title =
                activity.getString(if (RelevanceRules.hasPlan(prefsRepo)) R.string.relevance_order else R.string.relevance_order_archive)
        }

        val readFilter = prefsRepo.getReadFilter(fs)
        if (readFilter == ReadFilter.ALL) {
            menu.findItem(R.id.menu_read_filter_all_stories).isChecked = true
        } else if (readFilter == ReadFilter.UNREAD) {
            menu.findItem(R.id.menu_read_filter_unread_only).isChecked = true
        }

        val listStyle = prefsRepo.getStoryListStyle(fs)
        when {
            listStyle.isMagazine() -> menu.findItem(R.id.menu_list_style_magazine).isChecked = true
            listStyle.isGrid() -> menu.findItem(R.id.menu_list_style_grid).isChecked = true
            else -> menu.findItem(R.id.menu_list_style_list).isChecked = true
        }

        when (prefsRepo.getSelectedTheme()) {
            ThemeValue.LIGHT -> menu.findItem(R.id.menu_theme_light).isChecked = true
            ThemeValue.SEPIA -> menu.findItem(R.id.menu_theme_sepia).isChecked = true
            ThemeValue.DARK -> menu.findItem(R.id.menu_theme_dark).isChecked = true
            ThemeValue.BLACK -> menu.findItem(R.id.menu_theme_black).isChecked = true
            ThemeValue.AUTO -> menu.findItem(R.id.menu_theme_auto).isChecked = true
        }

        if (showSavedSearch) {
            menu.findItem(R.id.menu_save_search).isVisible = true
        }

        // ItemListContextMenuDelegate.kt: the story list reads preview, thumbnail, size, and spacing via ReaderAppearance.kt.
        val appearance = ReaderAppearance(activity)
        when (appearance.titlePreviewStyle) {
            StoryContentPreviewStyle.NONE -> menu.findItem(R.id.menu_story_content_preview_none).isChecked = true
            StoryContentPreviewStyle.SMALL -> menu.findItem(R.id.menu_story_content_preview_small).isChecked = true
            StoryContentPreviewStyle.MEDIUM -> menu.findItem(R.id.menu_story_content_preview_medium).isChecked = true
            StoryContentPreviewStyle.LARGE -> menu.findItem(R.id.menu_story_content_preview_large).isChecked = true
        }

        when (appearance.titleThumbnailStyle) {
            ThumbnailStyle.LEFT_SMALL -> menu.findItem(R.id.menu_story_thumbnail_left_small).isChecked = true
            ThumbnailStyle.LEFT_LARGE -> menu.findItem(R.id.menu_story_thumbnail_left_large).isChecked = true
            ThumbnailStyle.RIGHT_SMALL -> menu.findItem(R.id.menu_story_thumbnail_right_small).isChecked = true
            ThumbnailStyle.RIGHT_LARGE -> menu.findItem(R.id.menu_story_thumbnail_right_large).isChecked = true
            ThumbnailStyle.OFF -> menu.findItem(R.id.menu_story_thumbnail_no_preview).isChecked = true
        }

        val spacingStyle = appearance.titleSpacingStyle
        if (spacingStyle.isCompactOrTighter) {
            menu.findItem(R.id.menu_spacing_compact).isChecked = true
        } else {
            menu.findItem(R.id.menu_spacing_comfortable).isChecked = true
        }

        when (fromSize(appearance.titleTextSize)) {
            ListTextSize.XS -> menu.findItem(R.id.menu_text_size_xs).isChecked = true
            ListTextSize.S -> menu.findItem(R.id.menu_text_size_s).isChecked = true
            ListTextSize.M -> menu.findItem(R.id.menu_text_size_m).isChecked = true
            ListTextSize.L -> menu.findItem(R.id.menu_text_size_l).isChecked = true
            ListTextSize.XL -> menu.findItem(R.id.menu_text_size_xl).isChecked = true
            ListTextSize.XXL -> menu.findItem(R.id.menu_text_size_xxl).isChecked = true
        }

        StoryTitleSettingsMenu.prepareReadModes(menu, prefsRepo.getMarkStoryReadBehavior(fs))

        return true
    }

    // ItemListContextMenuDelegate.kt: where "Notifications for the team" opens the team dialog for these stories: a team
    // folder's rule, or a team site's own in the first team folder holding it (TeamMenus.notificationsPlace).
    private fun teamNotificationsPlace(
        team: TeamState?,
        fs: FeedSet,
    ): Pair<Long, Long?>? =
        when {
            team == null || fs.isFilterSaved || fs.searchQuery != null -> null
            fs.isFolder -> TeamMenus.notificationsPlace(team, team.folderAtPath(FolderPath.parts(fs.folderName)), null)
            fs.isSingleNormal && team.isTeamSite(fs.singleFeed) -> TeamMenus.notificationsPlace(team, null, fs.singleFeed)
            else -> null
        }

    override fun onOptionsItemSelected(
        item: MenuItem,
        fragment: ItemSetFragment,
        fs: FeedSet,
        searchInputView: EditText,
        saveSearchFeedId: String?,
    ): Boolean {
        StoryTitleSettingsMenu.behaviorForItem(item.itemId)?.let { behavior ->
            prefsRepo.setMarkStoryReadBehavior(behavior, fs)
            return true
        }
        if (item.itemId == android.R.id.home) {
            activity.finish()
            return true
        } else if (item.itemId == R.id.menu_team_notifications) {
            teamNotificationsPlace(TeamStateStore.peek(), fs)?.let { (folderId, siteId) ->
                TeamDialogActivity.openNotifications(activity, folderId, siteId)
            }
            return true
        } else if (item.itemId == R.id.menu_mark_all_as_read) {
            feedUtils.markRead(activity, fs, null, null, R.array.mark_all_read_options, this)
            return true
        } else if (item.itemId == R.id.menu_story_order_newest) {
            updateStoryOrder(fragment, fs, StoryOrder.NEWEST)
            activity.refreshStoryHeaderControls()
            return true
        } else if (item.itemId == R.id.menu_story_order_oldest) {
            updateStoryOrder(fragment, fs, StoryOrder.OLDEST)
            activity.refreshStoryHeaderControls()
            return true
        } else if (item.itemId == R.id.menu_story_order_relevance) {
            // ItemListContextMenuDelegate.kt: without the plan, Relevance saves nothing and asks nothing: it says what it is.
            if (RelevanceRules.choose(StoryOrder.RELEVANCE, RelevanceRules.hasPlan(prefsRepo)).offer) {
                RelevanceViews.offerPlan(activity)
            } else {
                updateStoryOrder(fragment, fs, StoryOrder.RELEVANCE)
                activity.refreshStoryHeaderControls()
            }
            return true
        } else if (item.itemId == R.id.menu_read_filter_all_stories) {
            updateReadFilter(fragment, fs, ReadFilter.ALL)
            activity.refreshStoryHeaderControls()
            return true
        } else if (item.itemId == R.id.menu_read_filter_unread_only) {
            updateReadFilter(fragment, fs, ReadFilter.UNREAD)
            activity.refreshStoryHeaderControls()
            return true
        } else if (item.itemId == R.id.menu_text_size_xs) {
            updateTextSizeStyle(fragment, ListTextSize.XS)
            return true
        } else if (item.itemId == R.id.menu_text_size_s) {
            updateTextSizeStyle(fragment, ListTextSize.S)
            return true
        } else if (item.itemId == R.id.menu_text_size_m) {
            updateTextSizeStyle(fragment, ListTextSize.M)
            return true
        } else if (item.itemId == R.id.menu_text_size_l) {
            updateTextSizeStyle(fragment, ListTextSize.L)
            return true
        } else if (item.itemId == R.id.menu_text_size_xl) {
            updateTextSizeStyle(fragment, ListTextSize.XL)
            return true
        } else if (item.itemId == R.id.menu_text_size_xxl) {
            updateTextSizeStyle(fragment, ListTextSize.XXL)
            return true
        } else if (item.itemId == R.id.menu_search_stories) {
            activity.toggleStorySearch()
            activity.refreshStoryHeaderControls()
        } else if (item.itemId == R.id.menu_discover_related_sites) {
            activity.openDiscoverFeeds();
            return true;
        } else if (item.itemId == R.id.menu_theme_auto) {
            prefsRepo.setSelectedTheme(ThemeValue.AUTO)
        } else if (item.itemId == R.id.menu_theme_light) {
            prefsRepo.setSelectedTheme(ThemeValue.LIGHT)
        } else if (item.itemId == R.id.menu_theme_sepia) {
            prefsRepo.setSelectedTheme(ThemeValue.SEPIA)
        } else if (item.itemId == R.id.menu_theme_dark) {
            prefsRepo.setSelectedTheme(ThemeValue.DARK)
        } else if (item.itemId == R.id.menu_theme_black) {
            prefsRepo.setSelectedTheme(ThemeValue.BLACK)
        } else if (item.itemId == R.id.menu_spacing_comfortable) {
            updateSpacingStyle(fragment, SpacingStyle.COMFORTABLE)
        } else if (item.itemId == R.id.menu_spacing_compact) {
            updateSpacingStyle(fragment, SpacingStyle.COMPACT)
        } else if (item.itemId == R.id.menu_list_style_list) {
            activity.applyStoryListStyle(StoryListStyle.LIST)
            return true
        } else if (item.itemId == R.id.menu_list_style_magazine) {
            activity.applyStoryListStyle(StoryListStyle.MAGAZINE)
            return true
        } else if (item.itemId == R.id.menu_list_style_grid) {
            activity.applyStoryListStyle(StoryListStyle.GRID)
            return true
        } else if (item.itemId == R.id.menu_save_search) {
            saveSearchFeedId?.let {
                val query: String = searchInputView.text.toString()
                val frag = SaveSearchFragment.newInstance(it, query)
                frag.show(activity.supportFragmentManager, SaveSearchFragment::class.java.name)
            }
        } else if (item.itemId == R.id.menu_story_content_preview_none) {
            ReaderAppearance(fragment.requireContext()).setTitlePreviewStyle(StoryContentPreviewStyle.NONE)
            fragment.notifyContentPrefsChanged()
        } else if (item.itemId == R.id.menu_story_content_preview_small) {
            ReaderAppearance(fragment.requireContext()).setTitlePreviewStyle(StoryContentPreviewStyle.SMALL)
            fragment.notifyContentPrefsChanged()
        } else if (item.itemId == R.id.menu_story_content_preview_medium) {
            ReaderAppearance(fragment.requireContext()).setTitlePreviewStyle(StoryContentPreviewStyle.MEDIUM)
            fragment.notifyContentPrefsChanged()
        } else if (item.itemId == R.id.menu_story_content_preview_large) {
            ReaderAppearance(fragment.requireContext()).setTitlePreviewStyle(StoryContentPreviewStyle.LARGE)
            fragment.notifyContentPrefsChanged()
        } else if (item.itemId == R.id.menu_story_thumbnail_left_small) {
            ReaderAppearance(fragment.requireContext()).setTitleThumbnailStyle(ThumbnailStyle.LEFT_SMALL)
            fragment.updateThumbnailStyle()
        } else if (item.itemId == R.id.menu_story_thumbnail_left_large) {
            ReaderAppearance(fragment.requireContext()).setTitleThumbnailStyle(ThumbnailStyle.LEFT_LARGE)
            fragment.updateThumbnailStyle()
        } else if (item.itemId == R.id.menu_story_thumbnail_right_small) {
            ReaderAppearance(fragment.requireContext()).setTitleThumbnailStyle(ThumbnailStyle.RIGHT_SMALL)
            fragment.updateThumbnailStyle()
        } else if (item.itemId == R.id.menu_story_thumbnail_right_large) {
            ReaderAppearance(fragment.requireContext()).setTitleThumbnailStyle(ThumbnailStyle.RIGHT_LARGE)
            fragment.updateThumbnailStyle()
        } else if (item.itemId == R.id.menu_story_thumbnail_no_preview) {
            ReaderAppearance(fragment.requireContext()).setTitleThumbnailStyle(ThumbnailStyle.OFF)
            fragment.updateThumbnailStyle()
        }

        return false
    }

    private fun updateTextSizeStyle(
        fragment: ItemSetFragment,
        listTextSize: ListTextSize,
    ) {
        ReaderAppearance(fragment.requireContext()).setTitleTextSize(listTextSize.size)
        fragment.updateTextSize()
    }

    private fun updateSpacingStyle(
        fragment: ItemSetFragment,
        spacingStyle: SpacingStyle,
    ) {
        ReaderAppearance(fragment.requireContext()).setTitleSpacingStyle(spacingStyle)
        fragment.updateSpacingStyle()
    }

    private fun updateStoryOrder(
        fragment: ItemSetFragment,
        fs: FeedSet,
        storyOrder: StoryOrder,
    ) {
        prefsRepo.updateStoryOrder(fs, storyOrder)
        restartReadingSession(fragment, fs)
    }

    private fun updateReadFilter(
        fragment: ItemSetFragment,
        fs: FeedSet,
        readFilter: ReadFilter,
    ) {
        prefsRepo.updateReadFilter(fs, readFilter)
        restartReadingSession(fragment, fs)
    }

    private fun restartReadingSession(
        fragment: ItemSetFragment,
        fs: FeedSet,
    ) {
        (activity as? ItemsList)?.restartReadingSession() ?: run {
            syncServiceState.resetFetchState(fs)
            feedUtils.prepareReadingSession(fs, true)
            triggerSync(activity)
            fragment.resetEmptyState()
            fragment.hasUpdated()
            fragment.scrollToTop()
        }
    }
}
