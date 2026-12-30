@file:OptIn(ExperimentalCoroutinesApi::class)

package com.newsblur.database

import android.animation.ValueAnimator
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Parcelable
import android.os.SystemClock
import android.text.TextUtils
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.SpannedString
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.view.ContextMenu
import android.view.ContextMenu.ContextMenuInfo
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MenuInflater
import android.view.MenuItem
import android.view.MotionEvent
import android.view.View
import android.view.View.OnCreateContextMenuListener
import android.view.View.OnTouchListener
import android.view.ViewGroup
import android.view.ViewConfiguration
import android.view.ViewTreeObserver
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupWindow
import android.widget.RelativeLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.core.view.doOnLayout
import androidx.core.view.updatePaddingRelative
import androidx.core.content.res.ResourcesCompat
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.LinearSmoothScroller
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.BuildConfig
import com.newsblur.R
import com.newsblur.activity.FeedItemsList
import com.newsblur.activity.ItemsList
import com.newsblur.activity.NbActivity
import androidx.lifecycle.lifecycleScope
import com.newsblur.design.AiClassifierPalette
import com.newsblur.design.StoryCardPalette
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.delegate.StoryMenuPopover
import com.newsblur.domain.CustomIcon
import com.newsblur.domain.Story
import com.newsblur.service.NbSyncManager
import com.newsblur.util.AppConstants
import com.newsblur.util.BidiText
import com.newsblur.util.CustomIconRenderer
import com.newsblur.fragment.ReturnedStoryScrollDecider
import com.newsblur.fragment.StoryIntelTrainerFragment
import com.newsblur.network.FolderPath
import com.newsblur.preference.PrefsRepo
import com.newsblur.relevance.RelevanceIntroPreference
import com.newsblur.relevance.RelevanceLearnedActivity
import com.newsblur.relevance.RelevanceList
import com.newsblur.relevance.RelevanceLists
import com.newsblur.relevance.RelevanceRules
import com.newsblur.relevance.RelevanceViews
import com.newsblur.team.TeamBanners
import com.newsblur.team.TeamDialogActivity
import com.newsblur.team.TeamFaces
import com.newsblur.team.TeamNotifyRules
import com.newsblur.team.TeamNotifySummary
import com.newsblur.team.TeamNotifyViews
import com.newsblur.team.TeamReadStatus
import com.newsblur.team.TeamRuleEditor
import com.newsblur.team.TeamSheetViews
import com.newsblur.team.TeamReads
import com.newsblur.team.TeamState
import com.newsblur.team.TeamStateStore
import com.newsblur.team.TeamText
import com.newsblur.util.FeedSet
import com.newsblur.util.FeedUtils
import com.newsblur.util.GestureAction
import com.newsblur.util.ImageLoader
import com.newsblur.util.ImageLoader.PhotoToLoad
import com.newsblur.util.Log
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryClusterBadgeViewBinder
import com.newsblur.util.StoryHeaderFacts
import com.newsblur.util.StoryRowImage
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StoryRowThumbnailVerticalMode
import com.newsblur.util.StoryRowTypography
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.StoryClusterDisplayDecision
import com.newsblur.util.StoryClusterNavigationDecision
import com.newsblur.util.StoryClusterNavigationTarget
import com.newsblur.util.StoryClusterThemeStyle
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryOrder
import com.newsblur.util.StoryRowFacts
import com.newsblur.util.StoryUtil.getNewestStoryTimestamp
import com.newsblur.util.StoryUtil.getOldestStoryTimestamp
import com.newsblur.util.StoryUtil.getStoryHashes
import com.newsblur.util.StoryUtils
import com.newsblur.util.ThumbnailStyle
import com.newsblur.util.UIUtils
import com.newsblur.util.ViewUtils
import com.newsblur.util.storyRowLayout
import com.newsblur.view.StoryThumbnailView
import com.newsblur.viewModel.LatestStoryLoadRunner
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * Story list adapter, RecyclerView style.
 */
class StoryViewAdapter(
    private val context: NbActivity,
    fs: FeedSet,
    listStyle: StoryListStyle,
    iconLoader: ImageLoader,
    thumbnailLoader: ImageLoader,
    feedUtils: FeedUtils,
    prefsRepo: PrefsRepo,
    listener: OnStoryClickListener,
) : RecyclerView.Adapter<RecyclerView.ViewHolder>() {
    private val footerViews = mutableListOf<View>()
    private val motionSeen = mutableSetOf<String>()
    private val motionRect = android.graphics.Rect()
    private var motionAwaitingFeedCommit = false
    private var motionHasScrolled = false
    private var motionScrollListener: RecyclerView.OnScrollListener? = null
    private var lastStoryOpenElapsedRealtime = 0L

    private val stories = mutableListOf<Story>()
    private val displayItems = mutableListOf<DisplayItem>()
    private val storyDisplayPositions = mutableListOf<Int>()

    private var oldScrollState: Parcelable? = null
    private var pendingScrollStoryHash: String? = null
    private var smoothPendingStoryScroll = false
    var isFollowingReadingStory = false
        private set
    private var pendingHighlightStoryHash: String? = null
    private var returnPresentationReady = true
    private var returnHighlight: ReturnedStoryHighlight? = null
    private var returnObserver: ViewTreeObserver? = null
    private var returnPreDrawListener: ViewTreeObserver.OnPreDrawListener? = null
    private var returnFocusListener: ViewTreeObserver.OnWindowFocusChangeListener? = null
    private val userId: String?

    private val iconLoader: ImageLoader
    private val thumbnailLoader: ImageLoader
    private val feedUtils: FeedUtils
    private val listener: OnStoryClickListener
    private var fs: FeedSet?
    @Volatile
    private var listStyle: StoryListStyle
    private var ignoreReadStatus = false
    private var ignoreIntel = false
    @Volatile
    private var singleFeed = false
    private var textSize: Float
    private val storyMediumTypeface by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) }
    private val appearance = ReaderAppearance(context)
    private val rowStyle = StoryRowStyle(context, appearance)
    private val rowLayouts = rowStyle.layouts
    private val cardTypefaces by lazy { StoryCardTypefaces(context) }
    private val gridCardBinder by lazy { StoryGridCardBinder(context, appearance, cardTypefaces) }
    private val magazineCardBinder by lazy { StoryMagazineCardBinder(context, appearance, cardTypefaces) }
    private val failedCardThumbnailUrls = java.util.Collections.synchronizedSet(HashSet<String>())

    // StoryViewAdapter.kt: what the row layouts draw of a story (StoryRowLayoutStyle.kt). One is filled for every
    // row, and each site's address is looked up once, so binding a row neither makes one nor asks the database.
    private val rowPieces = StoryRowPieces()
    private val siteDomains = java.util.concurrent.ConcurrentHashMap<String, String>()
    private var attachedList: RecyclerView? = null
    private val storyBookTypeface by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) }
    private var thumbnailStyle: ThumbnailStyle
    private var previewStyle: StoryContentPreviewStyle
    private var spacingStyle: SpacingStyle
    private var storyOrder: StoryOrder = StoryOrder.NEWEST
    private val prefsRepo: PrefsRepo
    private var activeFeedIds: Set<String>? = null
    private val clusterThumbnailUrls = mutableMapOf<String, String?>()
    private val titleCache = StoryTitleCache { SpannedString(UIUtils.fromHtml(it)) }
    private val useHardwareRowLayers: Boolean

    private var lastLoadId: Long = -1L
    private var committedLoadId: Long = -1L
    private var diffGeneration = 0L
    private var diffFeedSet: FeedSet? = FeedSet.fromCompactSerial(fs.toCompactSerial())
    private val adapterScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val diffDispatcher: CoroutineDispatcher = Dispatchers.Default.limitedParallelism(1)
    private var diffRunner: LatestStoryLoadRunner<StorySubmission, StoryDifference>? = null
    private var latestSubmission: StorySubmission? = null

    val isUpdatingStories: Boolean
        get() = lastLoadId != committedLoadId

    init {
        this.fs = fs
        this.listStyle = listStyle
        this.iconLoader = iconLoader
        this.thumbnailLoader = thumbnailLoader
        this.feedUtils = feedUtils
        this.listener = listener
        this.prefsRepo = prefsRepo
        useHardwareRowLayers = !BuildConfig.DEBUG || prefsRepo.getBoolean("debug_story_row_hardware_layers", true)

        applyFeedSetFlags(fs)

        // StoryViewAdapter.kt: story titles read size, spacing, thumbnail, and preview from ReaderAppearance.kt.
        textSize = appearance.titleTextSize
        userId = prefsRepo.getUserDetails().id
        thumbnailStyle = appearance.titleThumbnailStyle
        previewStyle = appearance.titlePreviewStyle
        spacingStyle = appearance.titleSpacingStyle

        setHasStableIds(true)
    }

    // StoryViewAdapter.kt: how rows show read state, intelligence and feed names depends on the
    // feed set, so a list that switches feed sets in place (ItemsList.switchStoryList) redoes it.
    private fun applyFeedSetFlags(fs: FeedSet) {
        ignoreReadStatus = false
        ignoreIntel = false
        singleFeed = false
        if (fs.isGlobalShared) {
            ignoreReadStatus = false
            ignoreIntel = true
            singleFeed = false
        }
        if (fs.isAllSocial) {
            ignoreReadStatus = false
            ignoreIntel = false
            singleFeed = false
        }
        if (fs.isAllNormal) {
            ignoreReadStatus = false
            ignoreIntel = false
            singleFeed = false
        }
        if (fs.isInfrequent) {
            ignoreReadStatus = false
            ignoreIntel = false
            singleFeed = false
        }
        if (fs.isTrending) {
            ignoreReadStatus = false
            ignoreIntel = false
            singleFeed = false
        }
        if (fs.isSingleSocial) {
            ignoreReadStatus = false
            ignoreIntel = false
            singleFeed = false
        }
        if (fs.isFolder) {
            ignoreReadStatus = fs.isFilterSaved
            ignoreIntel = fs.isFilterSaved
            singleFeed = false
        }
        if (fs.isSingleNormal) {
            ignoreReadStatus = fs.isFilterSaved
            ignoreIntel = fs.isFilterSaved
            singleFeed = true
        }
        if (fs.isAllRead) {
            ignoreReadStatus = false
            ignoreIntel = true
            singleFeed = false
        }
        if (fs.isAllSaved || fs.isAllHighlights) {
            ignoreReadStatus = true
            ignoreIntel = true
            singleFeed = false
        }
        if (fs.isSingleSavedTag) {
            ignoreReadStatus = true
            ignoreIntel = true
            singleFeed = false
        }
        storyOrder = prefsRepo.getStoryOrder(fs)
    }

    fun updateFeedSet(fs: FeedSet?) {
        if (fs != diffFeedSet) {
            motionSeen.clear()
            motionHasScrolled = false
            // StoryViewAdapter.kt must not count the previous feed's rows while the new diff is pending.
            motionAwaitingFeedCommit = true
            invalidateStoryDiffs()
            oldScrollState = null
            pendingScrollStoryHash = null
            smoothPendingStoryScroll = false
            isFollowingReadingStory = false
            pendingHighlightStoryHash = null
            returnHighlight?.cancel()
            returnHighlight = null
            diffFeedSet = fs?.let { FeedSet.fromCompactSerial(it.toCompactSerial()) }
            fs?.let(::applyFeedSetFlags)
        }
        this.fs = fs
        // StoryViewAdapter.kt: the list's order can change in place (Relevance chosen from its options), and each batch
        // is drawn in the order it was read in.
        fs?.let(::refreshStoryOrder)
    }

    private fun refreshStoryOrder(fs: FeedSet) {
        storyOrder = prefsRepo.getStoryOrder(fs)
    }

    private fun invalidateStoryDiffs() {
        diffGeneration++
        diffRunner?.invalidate()
        latestSubmission = null
        lastLoadId = -1L
        committedLoadId = -1L
    }

    @Synchronized
    fun clearStoriesNow() {
        invalidateStoryDiffs()
        oldScrollState = null
        pendingScrollStoryHash = null
        smoothPendingStoryScroll = false
        isFollowingReadingStory = false
        pendingHighlightStoryHash = null
        returnHighlight?.cancel()
        returnHighlight = null
        activeFeedIds = null
        clusterThumbnailUrls.clear()
        failedCardThumbnailUrls.clear()
        titleCache.clear()
        stories.clear()
        displayItems.clear()
        storyDisplayPositions.clear()
        newStoriesRow = null
        teamBanner = null
        notifyDataSetChanged()
    }

    fun setStyle(listStyle: StoryListStyle) {
        this.listStyle = listStyle
    }

    fun setThumbnailStyle(thumbnailStyle: ThumbnailStyle) {
        this.thumbnailStyle = thumbnailStyle
    }

    fun setSpacingStyle(spacingStyle: SpacingStyle) {
        this.spacingStyle = spacingStyle
    }

    /** Refreshes cached ReaderAppearance fields after returning from SettingsActivity; returns true if anything changed. */
    fun syncAppearance(): Boolean {
        val nextTextSize = appearance.titleTextSize
        val nextSpacing = appearance.titleSpacingStyle
        val nextThumb = appearance.titleThumbnailStyle
        val nextPreview = appearance.titlePreviewStyle
        val changed =
            textSize != nextTextSize ||
                spacingStyle != nextSpacing ||
                thumbnailStyle != nextThumb ||
                previewStyle != nextPreview
        textSize = nextTextSize
        spacingStyle = nextSpacing
        thumbnailStyle = nextThumb
        previewStyle = nextPreview
        return changed
    }

    fun addFooterView(v: View) {
        footerViews.add(v)
    }

    override fun getItemCount(): Int = storyCount + footerViews.size

    val storyCount: Int
        get() = visibleDisplayItemCount()

    val rawStoryCount: Int
        get() = stories.size

    override fun getItemViewType(position: Int): Int {
        if (position >= storyCount) return VIEW_TYPE_FOOTER
        return when (displayItems.getOrNull(position)) {
            is DisplayItem.ClusterRow -> VIEW_TYPE_CLUSTER_ROW
            is DisplayItem.NewStoriesRow -> VIEW_TYPE_NEW_STORIES_ROW
            is DisplayItem.TeamBanner -> VIEW_TYPE_TEAM_BANNER
            is DisplayItem.RelevanceHeader -> VIEW_TYPE_RELEVANCE_HEADER
            is DisplayItem.RelevanceEnd -> VIEW_TYPE_RELEVANCE_END
            is DisplayItem.RelevanceIntro -> VIEW_TYPE_RELEVANCE_INTRO
            else ->
                when {
                    listStyle == StoryListStyle.LIST -> VIEW_TYPE_STORY_ROW
                    listStyle.isMagazine() -> VIEW_TYPE_STORY_MAGAZINE
                    else -> VIEW_TYPE_STORY_TILE
                }
        }
    }

    override fun getItemId(position: Int): Long {
        if (position >= storyCount) {
            return (footerViews[position - storyCount].hashCode().toLong())
        }

        return displayItems.getOrNull(position)?.stableId ?: 0L
    }

    @JvmOverloads
    fun submitStories(
        stories: List<Story>,
        loadId: Long,
        rv: RecyclerView,
        oldScrollState: Parcelable?,
        skipBackFillingStories: Boolean,
        onCommitted: Runnable? = null,
        pinnedStoryHashes: Set<String> = emptySet(),
    ) {
        lastLoadId = loadId
        // StoryViewAdapter.kt keeps explicit restoration even when its batch is superseded in the queue.
        oldScrollState?.let { this.oldScrollState = it }
        val runner = diffRunner ?: newDiffRunner().also { diffRunner = it }
        val submission =
            StorySubmission(
                stories,
                loadId,
                rv,
                skipBackFillingStories,
                diffGeneration,
                onCommitted,
                pinnedStoryHashes,
            )
        latestSubmission = submission
        runner.submit(submission)
    }

    private fun newDiffRunner() =
        LatestStoryLoadRunner(
            scope = adapterScope,
            queryDispatcher = diffDispatcher,
            load = ::calculateStoryDiff,
            cancel = {},
            publish = ::commitStoryDiff,
            sameQuery = { first, second -> first.generation == second.generation && first.grid === second.grid },
            onError = { error -> Log.e(this, "error diffing: ${error.message}", error) },
        )

    private fun calculateStoryDiff(submission: StorySubmission): StoryDifference {
        val startedAt = if (BuildConfig.DEBUG) SystemClock.elapsedRealtime() else 0L
        if (BuildConfig.DEBUG) android.util.Log.d("NB.StoryDiff", "start id=${submission.loadId} rows=${submission.stories.size}")
        activeFeedIds = null
        val filtered = applySkipBackfill(submission.stories, submission.skipBackfill, submission.pinnedStoryHashes)
        prefetchSiteDomains(filtered)
        val relevance = RelevanceLists.peek(fs).takeIf { storyOrder == StoryOrder.RELEVANCE }
        val grouped = withRelevanceHeaders(buildDisplayItems(filtered), relevance, relevanceIntroDismissed(relevance))
        val newItems =
            withTeamBanner(
                withNewStoriesRow(grouped, newStoriesRow),
                teamBanner,
                unackedMustReads = countUnackedMustReads(filtered, userId?.toLongOrNull()),
                rankedForTeam = storyOrder == StoryOrder.RELEVANCE,
            )
        val oldItems = synchronized(this) { displayItems.toList() }
        val diff = DiffUtil.calculateDiff(DisplayItemDiffer(oldItems, newItems), false)
        if (BuildConfig.DEBUG) android.util.Log.d("NB.StoryDiff", "end id=${submission.loadId} rows=${newItems.size} elapsedMs=${SystemClock.elapsedRealtime() - startedAt}")
        return StoryDifference(submission, filtered, newItems, diff)
    }

    private fun commitStoryDiff(result: StoryDifference) {
        val submission = result.submission
        val rv = submission.grid
        if (submission.generation != diffGeneration || rv.adapter !== this) return
        synchronized(this) {
            // StoryViewAdapter.kt: a list in relevance order with every group collapsed has headers and no story.
            val relevanceRowsOnly = result.items.any { it is DisplayItem.RelevanceHeader || it is DisplayItem.RelevanceEnd || it is DisplayItem.RelevanceIntro }
            val replacingEmptyList = stories.isEmpty() && (result.stories.isNotEmpty() || relevanceRowsOnly)
            val startAtFirstStory = replacingEmptyList && oldScrollState == null && pendingScrollStoryHash == null
            clusterThumbnailUrls.clear()
            stories.clear()
            stories.addAll(result.stories)
            displayItems.clear()
            displayItems.addAll(result.items)
            rebuildStoryDisplayPositions()
            committedLoadId = submission.loadId
            motionAwaitingFeedCommit = false
            result.diff.dispatchUpdatesTo(this)
            renumberRows()
            val lm = rv.layoutManager
            if (startAtFirstStory) {
                // StoryViewAdapter.kt initially contains only the footer. Preserving that anchor would
                // scroll past every inserted story, leaving the viewport on a blank full-height footer.
                if (lm is LinearLayoutManager) lm.scrollToPositionWithOffset(0, 0) else lm?.scrollToPosition(0)
            }
            if (lm != null && !isUpdatingStories && stories.isNotEmpty()) {
                // StoryViewAdapter.kt restores only requested navigation/configuration state.
                // Wait for the newest snapshot so a partial one cannot consume its saved position.
                // DiffUtil preserves the visible anchor during ordinary read/sync updates.
                oldScrollState?.let {
                    lm.onRestoreInstanceState(it)
                    oldScrollState = null
                }
            }
            applyPendingStoryReturn(rv, replacingEmptyList)
            // StoryViewAdapter.kt needs a presentation frame even when an unchanged diff and held
            // highlight produce no view updates after the return's first frame waited for this load.
            if (pendingHighlightStoryHash != null) rv.invalidate()
        }
        if (BuildConfig.DEBUG) android.util.Log.d("NB.StoryDiff", "commit id=${submission.loadId} rows=${result.items.size} pending=$isUpdatingStories")
        if (latestSubmission === submission) latestSubmission = null
        submission.onCommitted?.run()
    }

    internal data class StorySubmission(
        val stories: List<Story>,
        val loadId: Long,
        val grid: RecyclerView,
        val skipBackfill: Boolean,
        val generation: Long,
        val onCommitted: Runnable?,
        val pinnedStoryHashes: Set<String> = emptySet(),
    )

    internal data class StoryDifference(
        val submission: StorySubmission,
        val stories: List<Story>,
        val items: List<DisplayItem>,
        val diff: DiffUtil.DiffResult,
    )

    private fun buildDisplayItems(stories: List<Story>): List<DisplayItem> {
        val showClusterRows = listStyle == StoryListStyle.LIST && StoryClusterDisplayDecision.isStoryClusteringEnabled(prefsRepo)
        val subscribedFeedIds = if (showClusterRows) subscribedFeedIds() else emptySet()
        val isArchiveUser = isArchiveUser()
        val clusterMode = StoryClusterDisplayDecision.clusterMode(prefsRepo)
        // StoryViewAdapter.kt must diff the same preview rows that RecyclerView can display.
        // Capping only itemCount sends inserts for hidden stories and corrupts RecyclerView's positions.
        val visibleStories =
            if (fs?.let { UIUtils.needsSubscriptionAccess(it, prefsRepo) } == true) stories.take(3) else stories

        // StoryViewAdapter.kt: a story's More like this or Less like this shows on its row, so a press redraws the row.
        val presses = RelevanceRules.hasPlan(prefsRepo) && RelevanceRules.offers(fs)
        return buildList {
            visibleStories.forEachIndexed { storyIndex, story ->
                val vote = if (presses) story.storyHash?.let { RelevanceLists.shownVote(it) } ?: 0 else 0
                add(DisplayItem.StoryRow(story, storyIndex, teamPillFor(story), vote))

                if (!showClusterRows || story.isBriefingSummary) return@forEachIndexed

                StoryClusterDisplayDecision.visibleClusterStories(
                    clusterStories = story.clusterStories,
                    subscribedFeedIds = subscribedFeedIds,
                    isPremiumArchive = isArchiveUser,
                    clusterMode = clusterMode,
                ).forEach { clusterStory ->
                    // StoryViewAdapter.kt displays the child's reconciled state, including explicit unread actions.
                    add(DisplayItem.ClusterRow(clusterStory, storyIndex, story.storyHash))
                }
            }
        }
    }

    // StoryViewAdapter.kt: a group's header collapses or opens it, kept per list, and the list loads again asking only
    // for the open groups (relevance/RelevanceList.kt pageParams).
    private fun toggleRelevanceGroup(tier: Int) {
        val list = RelevanceLists.peek(fs) ?: return
        list.toggle(tier)
        RelevanceLists.keepCollapsed(list, prefsRepo)
        (context as? ItemsList)?.restartReadingSession()
    }

    // StoryViewAdapter.kt: whether the first run card was put away (relevance/RelevanceIntroPreference.kt), asked only of
    // a list in relevance order, the only list that has one.
    private fun relevanceIntroDismissed(relevance: RelevanceList?): Boolean = relevance != null && RelevanceIntroPreference.dismissed(prefsRepo)

    // StoryViewAdapter.kt: Got it and Dismiss put the first run card away for good, on the account as the web keeps it;
    // the list redraws without it, with the quiet line when there is still nothing to go on.
    private fun dismissRelevanceIntro() {
        val userApi = RelevanceIntroPreference.userApi(context)
        // StoryViewAdapter.kt: UserApi.kt posts on the thread that calls it, so the post goes off the main thread.
        RelevanceIntroPreference.dismiss(prefsRepo, RelevanceLists.appScope) { key, value ->
            withContext(Dispatchers.IO) { userApi.setPreference(key, value) }
        }
        NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
    }

    // StoryViewAdapter.kt: an end line's Show opens every collapsed group, kept per list, and the list loads again.
    private fun showRelevanceGroups() {
        val list = RelevanceLists.peek(fs) ?: return
        list.collapsed.forEach { list.toggle(it) }
        RelevanceLists.keepCollapsed(list, prefsRepo)
        (context as? ItemsList)?.restartReadingSession()
    }

    // StoryViewAdapter.kt: a group's Mark as read marks its unread stories loaded in the list. One on a team site reaches
    // the teammates who read it with the team, so it asks first.
    private fun markRelevanceGroupRead(group: RelevanceList.Group) {
        val list = RelevanceLists.peek(fs) ?: return
        val shown = synchronized(this) { stories.toList() }
        val hashes = list.groupMarks(group.tier, shown.map { RelevanceList.Shown(it.storyHash, it.read) }).toSet()
        val marking = shown.filter { it.storyHash in hashes }
        if (marking.isEmpty()) return
        val name = context.getString(RelevanceRules.tierLabel(group.tier))
        val team = TeamStateStore.peek()
        if (marking.none { team?.isTeamSite(it.feedId) == true }) {
            marking.forEach { feedUtils.markStoryAsRead(it, context) }
            return
        }
        MaterialAlertDialogBuilder(context)
            .setMessage(context.resources.getQuantityString(R.plurals.relevance_group_mark_team, marking.size, marking.size, name))
            .setPositiveButton(R.string.menu_mark_story_as_read) { _, _ -> marking.forEach { feedUtils.markStoryAsRead(it, context) } }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    private fun applySkipBackfill(
        incoming: List<Story>,
        skip: Boolean,
        pinnedStoryHashes: Set<String>,
    ): List<Story> {
        // ItemSetFragment.java enables backfill suppression on pause. Saved Stories is ordered by save time,
        // so a publication-date cutoff can hide a new save indefinitely after returning from the reader.
        // StoryViewAdapter.kt: a list in relevance order isn't by date, so a date cutoff would hide whole pages of it.
        if (!skip || fs?.isUnfilteredSavedList == true || storyOrder == StoryOrder.RELEVANCE) return incoming

        val currentHashes = getStoryHashes(stories)
        // StoryViewAdapter.kt measures the list's date range without the stories NewStoriesPill.kt pinned to
        // its edge: one published days ago would otherwise hold back every page dated after it.
        val dated = stories.filter { it.storyHash !in pinnedStoryHashes }.ifEmpty { stories }.toMutableList()
        val threshold: Long =
            when (storyOrder) {
                StoryOrder.OLDEST -> getNewestStoryTimestamp(dated)
                else -> getOldestStoryTimestamp(dated)
            }

        return incoming.filter { s ->
            if (s.storyHash in currentHashes) return@filter true
            when (storyOrder) {
                StoryOrder.OLDEST -> s.timestamp > threshold
                else -> s.timestamp < threshold
            }
        }
    }

    internal class DisplayItemDiffer(
        private val oldDisplayItems: List<DisplayItem>,
        private val newDisplayItems: List<DisplayItem>,
    ) : DiffUtil.Callback() {
        override fun areContentsTheSame(
            oldItemPosition: Int,
            newItemPosition: Int,
        ): Boolean = newDisplayItems[newItemPosition].contentMatches(oldDisplayItems[oldItemPosition])

        override fun areItemsTheSame(
            oldItemPosition: Int,
            newItemPosition: Int,
        ): Boolean =
            newDisplayItems[newItemPosition].stableId == oldDisplayItems[oldItemPosition].stableId &&
                newDisplayItems[newItemPosition]::class == oldDisplayItems[oldItemPosition]::class

        override fun getNewListSize(): Int = newDisplayItems.size

        override fun getOldListSize(): Int = oldDisplayItems.size

        override fun getChangePayload(oldItemPosition: Int, newItemPosition: Int): Any? {
            val before = oldDisplayItems[oldItemPosition]
            val after = newDisplayItems[newItemPosition]
            return if (before.read != after.read && after.presentationMatches(before)) ReadStatePayload else null
        }
    }

    /**
     * Whether the list shows a relevance group's header or its end lines, which a list with every group collapsed, or
     * one whose first page was refused, shows alone.
     */
    @Synchronized
    fun showsRelevanceHeaders(): Boolean = displayItems.any { it is DisplayItem.RelevanceHeader || it is DisplayItem.RelevanceEnd }

    /** StoryViewAdapter.kt's stories in list order, for Listen's Up Next (ListenManager.kt). */
    @Synchronized
    fun storiesSnapshot(): List<Story> = stories.toList()

    @Synchronized
    fun getStory(position: Int): Story? =
        if (position >= storyCount || position < 0) {
            null
        } else {
            when (val item = displayItems[position]) {
                is DisplayItem.StoryRow -> item.story
                is DisplayItem.ClusterRow -> stories.getOrNull(item.parentStoryIndex)
                is DisplayItem.NewStoriesRow, is DisplayItem.TeamBanner, is DisplayItem.RelevanceHeader, is DisplayItem.RelevanceEnd, is DisplayItem.RelevanceIntro -> null
            }
        }

    fun getDisplayPositionForStoryIndex(storyIndex: Int): Int =
        storyDisplayPositions.getOrNull(storyIndex) ?: storyIndex

    /** Returns the 0-based non-cluster story index for [position], or -1 for non-story display rows. */
    @Synchronized
    fun storyIndexAtDisplayPosition(position: Int): Int =
        (displayItems.getOrNull(position) as? DisplayItem.StoryRow)?.storyIndex ?: -1

    /** The story a row shows, or the story a cluster row sits under, for NewStoriesEntrance.kt. */
    @Synchronized
    fun storyHashAtDisplayPosition(position: Int): String? =
        if (position >= storyCount || position < 0) {
            null
        } else {
            when (val item = displayItems[position]) {
                is DisplayItem.StoryRow -> item.story.storyHash
                is DisplayItem.ClusterRow -> item.parentStoryHash
                is DisplayItem.NewStoriesRow, is DisplayItem.TeamBanner, is DisplayItem.RelevanceHeader, is DisplayItem.RelevanceEnd, is DisplayItem.RelevanceIntro -> null
            }
        }

    /** The rows, cluster rows included, of the stories NewStoriesPill.kt added, top to bottom. */
    @Synchronized
    fun displayPositionsOfStories(storyHashes: Set<String>): List<Int> =
        (0 until storyCount).filter { storyHashAtDisplayPosition(it) in storyHashes }

    /**
     * NewStoriesEntrance.kt animates the rows of stories NewStoriesPill.kt added, so the opening cascade must not
     * also run on them.
     */
    @Synchronized
    fun markStoriesPresented(storyHashes: Collection<String>) {
        val added = storyHashes.toSet()
        displayItems.forEach { item ->
            when (item) {
                is DisplayItem.StoryRow -> if (item.story.storyHash in added) motionSeen.add(item.story.storyHash)
                is DisplayItem.ClusterRow -> if (item.parentStoryHash in added) motionSeen.add(item.clusterStory.storyHash)
                is DisplayItem.NewStoriesRow, is DisplayItem.TeamBanner, is DisplayItem.RelevanceHeader, is DisplayItem.RelevanceEnd, is DisplayItem.RelevanceIntro -> Unit
            }
        }
    }

    @Synchronized
    fun getDisplayPositionForStoryHash(storyHash: String?): Int {
        if (storyHash.isNullOrBlank()) return -1

        displayItems.forEachIndexed { index, item ->
            when (item) {
                is DisplayItem.StoryRow -> if (item.story.storyHash == storyHash) return index
                is DisplayItem.ClusterRow -> if (item.clusterStory.storyHash == storyHash) return index
                is DisplayItem.NewStoriesRow, is DisplayItem.TeamBanner, is DisplayItem.RelevanceHeader, is DisplayItem.RelevanceEnd, is DisplayItem.RelevanceIntro -> Unit
            }
        }

        return -1
    }

    fun setPendingScrollStoryHash(storyHash: String?) {
        pendingScrollStoryHash = storyHash
        smoothPendingStoryScroll = false
    }

    fun setPendingHighlightStoryHash(storyHash: String?) {
        pendingHighlightStoryHash = storyHash
    }

    private fun highlightColorForTheme(): Int =
        when (prefsRepo.getResolvedTheme(context)) {
            ThemeValue.SEPIA -> 0xFFEEE0CE.toInt()
            ThemeValue.DARK -> 0xFF606060.toInt()
            ThemeValue.BLACK -> 0xFF606060.toInt()
            else -> 0xFFFFFDEF.toInt()
        }

    private fun defaultColorForTheme(): Int =
        when (prefsRepo.getResolvedTheme(context)) {
            ThemeValue.SEPIA -> 0xFFF3E2CB.toInt()
            ThemeValue.DARK -> 0xFF4F4F4F.toInt()
            ThemeValue.BLACK -> 0xFF000000.toInt()
            else -> 0xFFF4F4F4.toInt()
        }

    @JvmOverloads
    fun requestStoryReturn(storyHash: String?, rv: RecyclerView, presentationReady: Boolean = true) {
        queueStoryReturn(storyHash, rv, presentationReady, false)
    }

    fun followReadingStory(storyHash: String?, rv: RecyclerView) {
        if (storyHash.isNullOrBlank()) return
        // StoryViewAdapter.kt cancels the previous swipe's target even when the new row is already visible.
        rv.stopScroll()
        queueStoryReturn(storyHash, rv, false, true)
    }

    fun onStoryListScrollStateChanged(newState: Int) {
        if (newState != RecyclerView.SCROLL_STATE_SETTLING) isFollowingReadingStory = false
    }

    private fun queueStoryReturn(storyHash: String?, rv: RecyclerView, presentationReady: Boolean, smoothScroll: Boolean) {
        if (storyHash.isNullOrBlank()) return
        isFollowingReadingStory = false
        if (pendingHighlightStoryHash != storyHash && returnHighlight?.storyHash != storyHash) {
            returnHighlight?.cancel()
            returnHighlight = null
        }
        pendingScrollStoryHash = storyHash
        smoothPendingStoryScroll = smoothScroll
        pendingHighlightStoryHash = storyHash
        returnPresentationReady = presentationReady
        applyPendingStoryReturn(rv)
        rv.invalidate()
    }

    @JvmOverloads
    fun applyPendingStoryReturn(rv: RecyclerView, replacingEmptyList: Boolean = false, presentationFrame: Boolean = false) {
        if (isUpdatingStories || stories.isEmpty() || rv.adapter !== this) return
        val lm = rv.layoutManager ?: return
        pendingScrollStoryHash?.let { hash ->
            val position = getDisplayPositionForStoryHash(hash)
            if (position >= 0) {
                val llm = lm as? LinearLayoutManager
                val first = llm?.findFirstVisibleItemPosition() ?: -1
                val last = llm?.findLastVisibleItemPosition() ?: -1
                val hasVisibleAnchor = first >= 0 && last >= first
                val row = if (smoothPendingStoryScroll) lm.findViewByPosition(position) else null
                val shouldScroll = if (smoothPendingStoryScroll && hasVisibleAnchor) {
                    row == null || lm.getDecoratedTop(row) < rv.paddingTop ||
                        lm.getDecoratedBottom(row) > rv.height - rv.paddingBottom
                } else ReturnedStoryScrollDecider.shouldScrollToReturnedStory(position, first, last)
                if (replacingEmptyList || shouldScroll) {
                    // StoryViewAdapter.kt animates live reading only after a list has a visible anchor.
                    if (smoothPendingStoryScroll && !replacingEmptyList && hasVisibleAnchor) {
                        // StoryViewAdapter.kt keeps the fling-stop exemption until the animation ends, not just until it starts.
                        isFollowingReadingStory = true
                        // StoryViewAdapter.kt counts visual rows, including variable-span tiles, before keeping a preceding row.
                        val grid = lm as? GridLayoutManager
                        fun rowIndex(item: Int) = grid?.spanSizeLookup?.getSpanGroupIndex(item, grid.spanCount) ?: item
                        var target = position
                        if (rowIndex(last) - rowIndex(first) + 1 > 4) {
                            val precedingRow = (rowIndex(position) - 1).coerceAtLeast(0)
                            while (target > 0 && rowIndex(target - 1) >= precedingRow) target--
                        }
                        lm.startSmoothScroll(object : LinearSmoothScroller(rv.context) {
                            override fun getVerticalSnapPreference() = SNAP_TO_START
                        }.apply { targetPosition = target })
                    } else if (llm != null) llm.scrollToPositionWithOffset(position, (rv.height * 0.15f).toInt())
                    else lm.scrollToPosition(position)
                }
                // StoryViewAdapter.kt retains the identity until its page exists in a committed batch.
                pendingScrollStoryHash = null
                smoothPendingStoryScroll = false
            }
        }
        val hash = pendingHighlightStoryHash ?: return
        if (pendingScrollStoryHash != null || rv.isComputingLayout || rv.isLayoutRequested) return
        val position = getDisplayPositionForStoryHash(hash)
        if (position < 0) return
        val holder = rv.findViewHolderForAdapterPosition(position) ?: return
        if (boundStoryHash(holder) != hash || !holder.itemView.isLaidOut) return
        holdReturnHighlight(holder, hash)
        // StoryViewAdapter.kt starts time only after Reader's exit completed and this window can be seen.
        if (!presentationFrame || !returnPresentationReady || !rv.hasWindowFocus() || !rv.isShown) return
        pendingHighlightStoryHash = null
        animateReturnHighlight(rv, position)
    }

    private fun boundStoryHash(holder: RecyclerView.ViewHolder): String? = when (holder) {
        is StoryViewHolder -> holder.story?.storyHash
        is ClusterRowViewHolder -> holder.clusterStory?.storyHash
        else -> null
    }

    private fun holdReturnHighlight(holder: RecyclerView.ViewHolder, hash: String) {
        if (returnHighlight?.view === holder.itemView && returnHighlight?.storyHash == hash && returnHighlight?.isFinished == false) return
        returnHighlight?.cancel()
        returnHighlight = ReturnedStoryHighlight(
            holder.itemView, hash, { boundStoryHash(holder) }, highlightColorForTheme(), defaultColorForTheme(),
        ).also { it.hold() }
    }

    private fun openHighlightedStory(holder: RecyclerView.ViewHolder, feedSet: FeedSet?, hash: String) {
        // StoryViewAdapter.kt is also used by Daily Briefing, which has no story-list return lifecycle.
        if (fs?.isDailyBriefing == true) {
            listener.onStoryClicked(feedSet, hash)
            return
        }
        // StoryViewAdapter.kt holds the tap through launch; only the existing reader-return path starts its fade.
        pendingScrollStoryHash = null
        smoothPendingStoryScroll = false
        pendingHighlightStoryHash = null
        returnPresentationReady = false
        returnHighlight?.cancel()
        returnHighlight = null
        holdReturnHighlight(holder, hash)
        try {
            listener.onStoryClicked(feedSet, hash)
        } catch (exception: RuntimeException) {
            cancelReturnHighlight(holder)
            throw exception
        }
    }

    private fun animateReturnHighlight(rv: RecyclerView, position: Int) {
        val holder = rv.findViewHolderForAdapterPosition(position) ?: return
        val hash = boundStoryHash(holder) ?: return
        if (returnHighlight?.view === holder.itemView && returnHighlight?.storyHash == hash) returnHighlight?.fade()
    }

    private fun cancelReturnHighlight(holder: RecyclerView.ViewHolder) {
        if (returnHighlight?.view !== holder.itemView) return
        returnHighlight?.cancel()
        returnHighlight = null
    }

    /**
     * StoryViewAdapter.kt makes the opening cascade solid as soon as the reader starts scrolling, and when
     * ItemSetFragment.java moves the list to stories NewStoriesPill.kt added: rows that come into view after either
     * just appear.
     */
    fun finishOpeningEntrances(recyclerView: RecyclerView) {
        if (motionHasScrolled) return
        motionHasScrolled = true
        for (index in 0 until recyclerView.childCount) {
            val row = recyclerView.getChildAt(index)
            val holder = recyclerView.getChildViewHolder(row)
            if (holder is StoryViewHolder || holder is ClusterRowViewHolder) row.clearAnimation()
        }
    }

    override fun onAttachedToRecyclerView(recyclerView: RecyclerView) {
        super.onAttachedToRecyclerView(recyclerView)
        TeamNotifySummary.listen(::teamNotifyChanged)
        attachedList = recyclerView
        applyListGround()
        fun finishOpeningEntrances() = finishOpeningEntrances(recyclerView)
        motionScrollListener = object : RecyclerView.OnScrollListener() {
            override fun onScrollStateChanged(view: RecyclerView, newState: Int) {
                if (newState != RecyclerView.SCROLL_STATE_IDLE) finishOpeningEntrances()
            }

            override fun onScrolled(view: RecyclerView, dx: Int, dy: Int) {
                if (dx != 0 || dy != 0) finishOpeningEntrances()
            }
        }.also(recyclerView::addOnScrollListener)
        returnObserver = recyclerView.viewTreeObserver
        returnPreDrawListener = ViewTreeObserver.OnPreDrawListener {
            if (pendingScrollStoryHash != null || pendingHighlightStoryHash != null) applyPendingStoryReturn(recyclerView, presentationFrame = true)
            if (recyclerView.scrollState != RecyclerView.SCROLL_STATE_IDLE) finishOpeningEntrances()
            // StoryViewAdapter.kt checks actual visibility, so prefetched rows keep their first entrance.
            val entrances = mutableListOf<StoryEntrance>()
            for (index in 0 until recyclerView.childCount) {
                if (motionAwaitingFeedCommit) break
                val row = recyclerView.getChildAt(index)
                val holder = recyclerView.getChildViewHolder(row)
                val key = when (holder) {
                    is StoryViewHolder -> holder.story?.storyHash
                    is ClusterRowViewHolder -> holder.clusterStory?.storyHash
                    else -> null
                } ?: continue
                if (key !in motionSeen && recyclerView.getChildAdapterPosition(row) != RecyclerView.NO_POSITION &&
                    com.newsblur.view.ReaderMotion.canEnter(row) && row.getGlobalVisibleRect(motionRect)) {
                    if (motionHasScrolled) motionSeen.add(key)
                    else entrances.add(StoryEntrance(row, key, motionRect.top, motionRect.left))
                }
            }
            val visible = entrances.distinctBy { it.key }.sortedWith(compareBy({ it.top }, { it.left }))
            val step = if (visible.size > 1) minOf(35.0, 175.0 / (visible.size - 1)) else 0.0
            visible.forEachIndexed { index, entrance ->
                if (com.newsblur.view.ReaderMotion.enter(entrance.row, (index * step).toLong(), 16f)) {
                    motionSeen.add(entrance.key)
                }
            }
            true
        }.also { returnObserver?.addOnPreDrawListener(it) }
        returnFocusListener = ViewTreeObserver.OnWindowFocusChangeListener { focused ->
            if (focused) recyclerView.invalidate()
        }.also { returnObserver?.addOnWindowFocusChangeListener(it) }
    }

    private data class StoryEntrance(val row: View, val key: String, val top: Int, val left: Int)

    fun setTextSize(textSize: Float) {
        this.textSize = textSize
    }

    override fun onCreateViewHolder(
        viewGroup: ViewGroup,
        viewType: Int,
    ): RecyclerView.ViewHolder {
        // StoryViewAdapter.kt retains the existing layer choice for list rows; Grid and Magazine use native card views.
        if (viewType == VIEW_TYPE_STORY_TILE) {
            return StoryTileViewHolder(StoryGridCardView(viewGroup.context))
        } else if (viewType == VIEW_TYPE_STORY_MAGAZINE) {
            return StoryMagazineViewHolder(StoryMagazineCardView(viewGroup.context))
        } else if (viewType == VIEW_TYPE_CLUSTER_ROW) {
            val v = LayoutInflater.from(viewGroup.context).inflate(R.layout.view_story_cluster_row, viewGroup, false)
            return ClusterRowViewHolder(v)
        } else if (viewType == VIEW_TYPE_NEW_STORIES_ROW) {
            return NewStoriesRowViewHolder(LayoutInflater.from(viewGroup.context).inflate(R.layout.row_new_stories, viewGroup, false))
        } else if (viewType == VIEW_TYPE_RELEVANCE_HEADER) {
            return RelevanceViews.header(viewGroup)
        } else if (viewType == VIEW_TYPE_RELEVANCE_END) {
            return RelevanceViews.end(viewGroup)
        } else if (viewType == VIEW_TYPE_RELEVANCE_INTRO) {
            return RelevanceViews.intro(viewGroup)
        } else if (viewType == VIEW_TYPE_TEAM_BANNER) {
            return TeamBannerViewHolder(LayoutInflater.from(viewGroup.context).inflate(R.layout.row_team_banner, viewGroup, false))
        } else if (viewType == VIEW_TYPE_STORY_ROW) {
            val v = LayoutInflater.from(viewGroup.context).inflate(R.layout.view_story_row, viewGroup, false)
            if (useHardwareRowLayers) v.setLayerType(View.LAYER_TYPE_HARDWARE, null)
            return StoryRowViewHolder(v)
        } else {
            val v = LayoutInflater.from(viewGroup.context).inflate(R.layout.view_footer_tile, viewGroup, false)
            return FooterViewHolder(v)
        }
    }

    override fun onDetachedFromRecyclerView(recyclerView: RecyclerView) {
        super.onDetachedFromRecyclerView(recyclerView)
        TeamNotifySummary.unlisten(::teamNotifyChanged)
        attachedList = null
        motionScrollListener?.let(recyclerView::removeOnScrollListener)
        motionScrollListener = null
        isFollowingReadingStory = false
        recyclerView.viewTreeObserver.takeIf { it.isAlive }?.let { observer ->
            returnPreDrawListener?.let(observer::removeOnPreDrawListener)
            returnFocusListener?.let(observer::removeOnWindowFocusChangeListener)
        }
        returnObserver = null
        returnPreDrawListener = null
        returnFocusListener = null
        returnHighlight?.cancel()
        returnHighlight = null
        invalidateStoryDiffs()
        diffRunner?.close()
        diffRunner = null
    }

    open inner class StoryViewHolder(
        view: View,
    ) : RecyclerView.ViewHolder(view),
        View.OnClickListener,
        OnCreateContextMenuListener,
        MenuItem.OnMenuItemClickListener,
        OnTouchListener {
        val leftBarOne: View? = view.findViewById(R.id.story_item_favicon_borderbar_1)
        val leftBarTwo: View? = view.findViewById(R.id.story_item_favicon_borderbar_2)
        val intelDot: ImageView? = view.findViewById(R.id.story_item_inteldot)
        val thumbViewRight: StoryThumbnailView? = view.findViewById(R.id.story_item_thumbnail_right)
        val thumbViewLeft: StoryThumbnailView? = view.findViewById(R.id.story_item_thumbnail_left)
        val thumbTileView: ImageView? = view.findViewById(R.id.story_item_thumbnail)
        val feedIconView: ImageView? = view.findViewById(R.id.story_item_feedicon)
        val feedTitleView: TextView? = view.findViewById(R.id.story_item_feedtitle)
        val storyTitleView: TextView? = view.findViewById(R.id.story_item_title)
        val storyDate: TextView? = view.findViewById(R.id.story_item_date)
        val savedView: View? = view.findViewById(R.id.story_item_saved_icon)
        val sharedView: View? = view.findViewById(R.id.story_item_shared_icon)
        val teamRead: TextView? = view.findViewById(R.id.story_item_team_read)
        val teamSummary: TextView? = view.findViewById(R.id.story_item_team_summary)

        var story: Story? = null
        internal var boundStoryHash: String? = null
        internal var boundReadState: Boolean? = null
        private var storyMenu: PopupWindow? = null

        fun dismissStoryMenu() {
            storyMenu?.dismiss()
            storyMenu = null
        }

        var thumbLoader: PhotoToLoad? = null
        var lastThumbUrl: String? = null
        var lastThumbView: ImageView? = null
        internal val readStateAnimator = createReadStateAnimator()
        var gestureR2L: Boolean = false
        var gestureL2R: Boolean = false
        var gestureDebounce: Boolean = false

        private val rowSwipe =
            com.newsblur.view.RowSwipeGesture(
                itemView,
                action = { right ->
                    if (!prefsRepo.isStorySwipesEnabled() ||
                        (
                            right &&
                                context is ItemsList &&
                                prefsRepo.getLeftToRightGestureAction() == GestureAction.GEST_ACTION_BACK
                        )
                    ) {
                        null
                    } else {
                        story?.let { target ->
                            com.newsblur.util.GestureSwipeAction.resolve(
                                swipeAction(right),
                                isRead = target.read,
                                isSaved = target.starred,
                            )
                        }
                    }
                },
                perform = { performGesture(it.action) },
                claim = { gestureDebounce = true },
                colors = {
                    com.newsblur.util.GestureThemeStyle
                        .palette(prefsRepo.getResolvedTheme(context))
                },
            )
        private var gestureStoryHash: String? = null
        private var edgeGesture = false

        fun cancelRowSwipe() = rowSwipe.cancel()

        private fun swipeAction(right: Boolean) =
            if (right) prefsRepo.getLeftToRightGestureAction() else prefsRepo.getRightToLeftGestureAction()

        init {
            view.setOnClickListener(this)
            view.setOnCreateContextMenuListener(this)
            view.setOnLongClickListener {
                rowSwipe.cancel()
                gestureDebounce = false
                performGesture(prefsRepo.getStoryLongPressAction())
                true
            }

            view.setOnTouchListener(this)
        }

        override fun onClick(view: View) {
            // clicks like to get accidentally triggered by the system right after we detect
            // a gesture. ignore if a gesture appears to be in progress.
            if (gestureDebounce) {
                gestureDebounce = false
                return
            }
            if (gestureL2R || gestureR2L) return
            val hash = story?.storyHash?.takeIf { it.isNotBlank() } ?: return
            val now = SystemClock.elapsedRealtime()
            if (now - lastStoryOpenElapsedRealtime < ViewConfiguration.getDoubleTapTimeout().toLong()) return
            lastStoryOpenElapsedRealtime = now
            openHighlightedStory(this, fs, hash)
        }

        override fun onCreateContextMenu(
            menu: ContextMenu,
            v: View,
            menuInfo: ContextMenuInfo?,
        ) {
            // clicks like to get accidentally triggered by the system right after we detect
            // a gesture. ignore if a gesture appears to be in progress.
            if (gestureDebounce) {
                gestureDebounce = false
                return
            }
            if (gestureL2R || gestureR2L) return
            val inflater = MenuInflater(context)
            val storyOrder = fs?.let { prefsRepo.getStoryOrder(it) } ?: StoryOrder.NEWEST
            UIUtils.inflateStoryContextMenu(menu, inflater, fs, story, storyOrder)
            story?.let { RelevanceViews.addPresses(context, menu, fs, it) }
            for (i in 0 until menu.size()) {
                menu.getItem(i).setOnMenuItemClickListener(this)
            }
        }

        override fun onMenuItemClick(item: MenuItem): Boolean {
            if (RelevanceViews.pressed(context, item.itemId, fs, story)) return true
            if (item.itemId == R.id.menu_mark_story_as_read) {
                feedUtils.markStoryAsRead(story!!, context)
                return true
            } else if (item.itemId == R.id.menu_mark_story_as_unread) {
                feedUtils.markStoryUnread(story!!, context)
                return true
            } else if (item.itemId == R.id.menu_mark_older_stories_as_read) {
                feedUtils.markRead(context, fs!!, story!!.timestamp, null, R.array.mark_older_read_options)
                return true
            } else if (item.itemId == R.id.menu_mark_newer_stories_as_read) {
                feedUtils.markRead(context, fs!!, null, story!!.timestamp, R.array.mark_newer_read_options)
                return true
            } else if (item.itemId == R.id.menu_send_story) {
                feedUtils.sendStoryUrl(story, context)
                return true
            } else if (item.itemId == R.id.menu_send_story_full) {
                feedUtils.sendStoryFull(story, context)
                return true
            } else if (item.itemId == R.id.menu_save_story) {
                // TODO get folder name
                feedUtils.setStorySaved(story!!, true, context, emptyList(), emptyList())
                return true
            } else if (item.itemId == R.id.menu_unsave_story) {
                feedUtils.setStorySaved(story!!, false, context, emptyList(), emptyList())
                return true
            } else if (item.itemId == R.id.menu_intel) {
                if (story!!.feedId == "0") return true // cannot train on feedless stories

                val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
                intelFrag.show(context.supportFragmentManager, StoryIntelTrainerFragment::class.java.name)
                return true
            } else if (item.itemId == R.id.menu_go_to_feed) {
                val targetFeedSet = FeedSet.singleFeed(story!!.feedId)
                val folderName = targetFeedFolderName()
                feedUtils.currentFolderName =
                    if (folderName == AppConstants.ROOT_FOLDER) {
                        null
                    } else {
                        folderName
                    }
                FeedItemsList.startActivity(
                    context,
                    targetFeedSet,
                    feedUtils.getFeed(story!!.feedId),
                    folderName,
                    null,
                    null,
                )
                return true
            } else {
                return false
            }
        }

        private fun targetFeedFolderName(): String =
            when {
                fs?.isFolder == true -> fs?.folderName ?: AppConstants.ROOT_FOLDER
                !feedUtils.currentFolderName.isNullOrEmpty() -> feedUtils.currentFolderName!!
                else -> AppConstants.ROOT_FOLDER
            }

        override fun onTouch(
            v: View,
            event: MotionEvent,
        ): Boolean {
            if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                gestureDebounce = false
                gestureStoryHash = story?.storyHash
                val pane = itemView.parent as? View
                val paneOrigin = IntArray(2)
                pane?.getLocationOnScreen(paneOrigin)
                // The back swipe owns the start edge, which is the right edge in right-to-left layouts.
                val fromStartEdge =
                    if (UIUtils.towardEndSign(context) < 0f) {
                        paneOrigin[0] + (pane?.width ?: 0) - event.rawX
                    } else {
                        event.rawX - paneOrigin[0]
                    }
                edgeGesture = context is ItemsList && fromStartEdge < UIUtils.dp2px(context, 24)
            }
            if (edgeGesture || gestureStoryHash != story?.storyHash) {
                rowSwipe.cancel()
                return false
            }
            return rowSwipe.onTouch(event)
        }

        private fun performGesture(action: GestureAction) {
            val target = story ?: return
            when (action) {
                GestureAction.GEST_ACTION_BACK -> (context as? ItemsList)?.completeInteractiveStoryListSwipe()
                GestureAction.GEST_ACTION_TOGGLE_READ -> toggleStoryReadState()
                GestureAction.GEST_ACTION_MARKREAD -> feedUtils.markStoryAsRead(target, context)
                GestureAction.GEST_ACTION_MARKUNREAD -> feedUtils.markStoryUnread(target, context)
                GestureAction.GEST_ACTION_SAVE -> feedUtils.setStorySaved(target, true, context, emptyList(), emptyList())
                GestureAction.GEST_ACTION_UNSAVE -> feedUtils.setStorySaved(target, false, context, emptyList(), emptyList())
                GestureAction.GEST_ACTION_TOGGLE_SAVE -> feedUtils.setStorySaved(target, !target.starred, context, emptyList(), emptyList())
                GestureAction.GEST_ACTION_STATISTICS -> feedUtils.openStatistics(context, prefsRepo, target.feedId)
                GestureAction.GEST_ACTION_SHARE -> feedUtils.sendStoryUrl(target, context)
                GestureAction.GEST_ACTION_MENU -> {
                    gestureDebounce = false
                    dismissStoryMenu()
                    storyMenu = StoryMenuPopover.show(
                        context,
                        itemView.findViewById<View>(R.id.story_item_title) ?: itemView,
                        itemView,
                        fs ?: return,
                        target,
                        fs?.let { prefsRepo.getStoryOrder(it) } ?: StoryOrder.NEWEST,
                        prefsRepo.getResolvedTheme(context),
                    ) { item ->
                        if (story?.storyHash == target.storyHash) onMenuItemClick(item) else false
                    }
                }
                GestureAction.GEST_ACTION_TRAIN ->
                    if (target.feedId != "0") {
                        StoryIntelTrainerFragment
                            .newInstance(
                                target,
                                fs,
                            ).show(context.supportFragmentManager, StoryIntelTrainerFragment::class.java.name)
                    }
                GestureAction.GEST_ACTION_LISTEN ->
                    // StoryViewAdapter.kt queues the list as shown, so Listen continues with the next unread story.
                    com.newsblur.listen.ListenManager
                        .from(context)
                        .listen(target, storiesSnapshot())
                GestureAction.GEST_ACTION_ASK_AI -> {
                    val tag = com.newsblur.askai.AskAiBottomSheetFragment.TAG
                    if (context.supportFragmentManager.findFragmentByTag(tag) == null) {
                        com.newsblur.askai.AskAiBottomSheetFragment
                            .newInstance(target.storyHash, UIUtils.fromHtml(target.title).toString())
                            .show(context.supportFragmentManager, tag)
                    }
                }
                else -> Unit
            }
        }

        private fun toggleStoryReadState() {
            val targetStory = story ?: return
            if (targetStory.read) {
                feedUtils.markStoryUnread(targetStory, context)
            } else {
                feedUtils.markStoryAsRead(targetStory, context)
            }
        }
    }

    inner class StoryTileViewHolder(
        val cardView: StoryGridCardView,
    ) : StoryViewHolder(cardView)

    inner class StoryMagazineViewHolder(
        val cardView: StoryMagazineCardView,
    ) : StoryViewHolder(cardView)

    inner class StoryRowViewHolder(
        view: View,
    ) : StoryViewHolder(view) {
        var storyAuthor: TextView = view.findViewById(R.id.story_item_author)
        var storySnippet: TextView = view.findViewById(R.id.story_item_content)
        val storyMetadata: View = view.findViewById(R.id.story_item_metadata)
        val rowViews =
            StoryRowViews(
                row = itemView,
                canvas = view.findViewById(R.id.story_item_canvas),
                borderTop = view.findViewById(R.id.story_item_border_top),
                borderBottom = view.findViewById(R.id.story_item_border_bottom),
                thumbLeft = thumbViewLeft,
                thumbRight = thumbViewRight,
                barOne = leftBarOne!!,
                barTwo = leftBarTwo!!,
                dot = intelDot!!,
                bylineIcon = feedIconView!!,
                byline = view.findViewById(R.id.story_item_feedtitle),
                bylineTime = view.findViewById(R.id.story_item_byline_time),
                title = storyTitleView!!,
                preview = storySnippet,
                oldMetadata = storyMetadata,
                saved = savedView!!,
                shared = sharedView!!,
                teamRead = teamRead,
                teamSummary = teamSummary,
            )

        init {
            // ImageLoader.java can hide the thumbnail after the text has already been laid out.
            thumbViewRight?.onCollapsed = { updateTextPadding(ThumbnailStyle.OFF) }
        }

        fun updateTextPadding(image: ThumbnailStyle) {
            val end = spacingStyle.getStoryContentRightPadding(context, image)
            val vertical = spacingStyle.getStoryTitleVerticalPadding(context)
            rowViews.title.updatePaddingRelative(top = vertical, end = end, bottom = vertical)
            storySnippet.updatePaddingRelative(end = end, bottom = spacingStyle.getStoryContentVerticalPadding(context))
            storyMetadata.setPaddingRelative(0, 0, end, 0)
        }
    }

    inner class ClusterRowViewHolder(
        view: View,
    ) : RecyclerView.ViewHolder(view),
        View.OnClickListener {
        val root: View = view.findViewById(R.id.story_cluster_row_root)
        val card: View = view.findViewById(R.id.story_cluster_row_card)
        val outerBar: View = view.findViewById(R.id.story_cluster_row_bar_outer)
        val innerBar: View = view.findViewById(R.id.story_cluster_row_bar_inner)
        val sentiment: ImageView = view.findViewById(R.id.story_cluster_row_sentiment)
        val feedIcon: ImageView = view.findViewById(R.id.story_cluster_row_feed_icon)
        val preview: StoryThumbnailView = view.findViewById(R.id.story_cluster_row_preview)
        val badge: TextView = view.findViewById(R.id.story_cluster_row_badge)
        val title: TextView = view.findViewById(R.id.story_cluster_row_title)
        val date: TextView = view.findViewById(R.id.story_cluster_row_date)

        var clusterStory: Story.ClusterStory? = null
        internal var boundStoryHash: String? = null
        internal var boundReadState: Boolean? = null
        var previewLoader: PhotoToLoad? = null
        internal val readStateAnimator = createReadStateAnimator()

        /** Whole-row read opacity in [0f, 1f]; fades the cluster card surface while keeping itemView highlight crisp. */
        internal var readAlpha: Float = 1f
            set(value) {
                val clamped = value.coerceIn(0f, 1f)
                field = clamped
                if (card.alpha != clamped) card.alpha = clamped
            }

        init {
            view.setOnClickListener(this)
        }

        override fun onClick(v: View) {
            val story = clusterStory ?: return
            val now = SystemClock.elapsedRealtime()
            if (now - lastStoryOpenElapsedRealtime < ViewConfiguration.getDoubleTapTimeout().toLong()) return
            val feedId = story.feedId ?: return
            val storyHash = story.storyHash ?: return
            lastStoryOpenElapsedRealtime = now

            when (
                val target =
                    StoryClusterNavigationDecision.resolve(
                        currentFeedSet = fs,
                        currentFolderName = feedUtils.currentFolderName,
                        targetFeedId = feedId,
                        storyHash = storyHash,
                    )
            ) {
                is StoryClusterNavigationTarget.DirectReading -> {
                    openHighlightedStory(this, target.feedSet, target.storyHash)
                }

                is StoryClusterNavigationTarget.FeedListReading -> {
                    val feed = feedUtils.getFeed(feedId)
                    if (feed == null) {
                        openHighlightedStory(this, target.feedSet, target.storyHash)
                        return
                    }
                    feedUtils.currentFolderName =
                        if (target.folderName == AppConstants.ROOT_FOLDER) {
                            null
                        } else {
                            target.folderName
                        }
                    FeedItemsList.startStoryActivity(context, target.feedSet, feed, target.folderName, target.storyHash)
                }

                null -> Unit
            }
        }
    }

    override fun onBindViewHolder(
        viewHolder: RecyclerView.ViewHolder,
        position: Int,
        payloads: MutableList<Any>,
    ) {
        if (payloads.isNotEmpty() && payloads.all { it === ReadStatePayload || it === RowNumberPayload }) {
            when (val item = displayItems.getOrNull(position)) {
                is DisplayItem.StoryRow -> if (viewHolder is StoryViewHolder && viewHolder.boundStoryHash == item.story.storyHash) {
                    viewHolder.story = item.story
                    // StoryViewAdapter.kt: Index rows, Folio grid tiles, and Editorial Index magazine rows follow story order.
                    when (viewHolder) {
                        is StoryRowViewHolder -> rowLayouts.renumber(viewHolder.rowViews, item.storyIndex + 1)
                        is StoryTileViewHolder -> gridCardBinder.renumber(viewHolder.cardView, StoryRowFacts.number(item.storyIndex + 1))
                        is StoryMagazineViewHolder -> magazineCardBinder.renumber(viewHolder.cardView, StoryRowFacts.number(item.storyIndex + 1))
                    }
                    if (payloads.any { it === ReadStatePayload }) bindReadState(viewHolder, item.story, animated = true)
                    return
                }
                is DisplayItem.ClusterRow -> if (viewHolder is ClusterRowViewHolder && viewHolder.boundStoryHash == item.clusterStory.storyHash) {
                    viewHolder.clusterStory = item.clusterStory
                    if (payloads.any { it === ReadStatePayload }) bindClusterReadState(viewHolder, item.clusterStory, animated = true)
                    return
                }
                is DisplayItem.NewStoriesRow, is DisplayItem.TeamBanner, is DisplayItem.RelevanceHeader, is DisplayItem.RelevanceEnd, is DisplayItem.RelevanceIntro, null,
                -> Unit
            }
        }
        onBindViewHolder(viewHolder, position)
    }

    override fun onBindViewHolder(
        viewHolder: RecyclerView.ViewHolder,
        position: Int,
    ) {
        val incomingHash = when (val item = displayItems.getOrNull(position)) {
            is DisplayItem.StoryRow -> item.story.storyHash
            is DisplayItem.ClusterRow -> item.clusterStory.storyHash
            else -> null
        }
        val retainedHighlight = returnHighlight?.takeIf {
            it.view === viewHolder.itemView && it.storyHash == incomingHash && !it.isFinished
        }
        if (retainedHighlight != null) retainedHighlight.beforeRebind() else cancelReturnHighlight(viewHolder)
        if (position >= storyCount || position < 0) {
            val vh = viewHolder as FooterViewHolder
            vh.innerView.removeAllViews()
            val targetFooter = footerViews[position - storyCount]

            // footers often move aboslute position, but views can only have one parent. since the RV doesn't
            // necessarily remove from the old pos before adding to the new, we have to add a check here.
            // however, modifying other views out of order causes requestLayout to be called from within a
            // layout pass, which causes warnings.
            val oldFooterHolder = targetFooter.parent
            if (oldFooterHolder is ViewGroup) oldFooterHolder.removeAllViews()

            vh.innerView.addView(targetFooter)
            return
        }

        when (val item = displayItems[position]) {
            is DisplayItem.StoryRow -> {
                val story = item.story
                val storyHolder = viewHolder as StoryViewHolder
                val isRead = !ignoreReadStatus && story.read
                if (storyHolder.boundStoryHash != story.storyHash) {
                    storyHolder.itemView.clearAnimation()
                    storyHolder.dismissStoryMenu()
                    storyHolder.cancelRowSwipe()
                }
                storyHolder.story = story
                when (storyHolder) {
                    is StoryRowViewHolder -> {
                        val targetAlpha = rowStyle.readOpacity(isRead)
                        val plan =
                            planFullBindReadTransition(
                                previousStoryHash = storyHolder.boundStoryHash,
                                previousReadState = storyHolder.boundReadState,
                                incomingStoryHash = story.storyHash,
                                incomingReadState = isRead,
                                currentAlpha = storyHolder.rowViews.canvas.readAlpha,
                                targetAlpha = targetAlpha,
                                animator = storyHolder.readStateAnimator,
                            )
                        storyHolder.readStateAnimator.cancel()
                        bindCommon(storyHolder, story)
                        bindRow(storyHolder, story, item.storyIndex)
                        bindReadState(
                            vh = storyHolder,
                            story = story,
                            animated = plan.animated,
                            fromAlpha = plan.fromAlpha,
                            durationMs = plan.durationMs,
                        )
                    }
                    is StoryTileViewHolder -> {
                        val targetAlpha = StoryGridCardBinder.readCardAlpha(appearance.value("sg_read"), isRead)
                        val plan =
                            planFullBindReadTransition(
                                previousStoryHash = storyHolder.boundStoryHash,
                                previousReadState = storyHolder.boundReadState,
                                incomingStoryHash = story.storyHash,
                                incomingReadState = isRead,
                                currentAlpha = storyHolder.cardView.readAlpha,
                                targetAlpha = targetAlpha,
                                animator = storyHolder.readStateAnimator,
                            )
                        storyHolder.readStateAnimator.cancel()
                        bindGridCard(storyHolder, story, item.storyIndex, plan)
                        storyHolder.boundStoryHash = story.storyHash
                        storyHolder.boundReadState = isRead
                    }
                    is StoryMagazineViewHolder -> {
                        val targetAlpha = StoryMagazineCardBinder.readCardAlpha(appearance.value("sm_read"), isRead)
                        val plan =
                            planFullBindReadTransition(
                                previousStoryHash = storyHolder.boundStoryHash,
                                previousReadState = storyHolder.boundReadState,
                                incomingStoryHash = story.storyHash,
                                incomingReadState = isRead,
                                currentAlpha = storyHolder.cardView.readAlpha,
                                targetAlpha = targetAlpha,
                                animator = storyHolder.readStateAnimator,
                            )
                        storyHolder.readStateAnimator.cancel()
                        bindMagazineCard(storyHolder, story, item.storyIndex, plan)
                        storyHolder.boundStoryHash = story.storyHash
                        storyHolder.boundReadState = isRead
                    }
                }
            }
            is DisplayItem.ClusterRow -> {
                bindClusterRow(viewHolder as ClusterRowViewHolder, item)
            }
            is DisplayItem.NewStoriesRow -> {
                val label = (viewHolder as NewStoriesRowViewHolder).label
                label.text = label.resources.getQuantityString(R.plurals.new_stories_pill, item.count, item.count)
                label.contentDescription = label.text
                com.newsblur.view.NewStoriesPill.style(label)
                label.setOnClickListener { onNewStoriesRowClick?.run() }
            }
            is DisplayItem.TeamBanner ->
                bindTeamBanner(viewHolder as TeamBannerViewHolder, item.content, item.unackedMustReads, item.rankedForTeam)
            is DisplayItem.RelevanceHeader ->
                RelevanceViews.bindHeader(
                    viewHolder as RelevanceViews.HeaderHolder,
                    item.group,
                    onToggle = { toggleRelevanceGroup(item.group.tier) },
                    onMarkRead = { markRelevanceGroupRead(item.group) },
                )
            is DisplayItem.RelevanceIntro ->
                RelevanceViews.bindIntro(
                    viewHolder as RelevanceViews.IntroHolder,
                    item.intro,
                    onLearned = { RelevanceLearnedActivity.start(context) },
                    onDismiss = ::dismissRelevanceIntro,
                    onSort = { (context as? ItemsList)?.restartReadingSession() },
                )
            is DisplayItem.RelevanceEnd ->
                RelevanceViews.bindEnd(
                    viewHolder as RelevanceViews.EndHolder,
                    item.lines,
                    onRefresh = { (context as? ItemsList)?.restartReadingSession() },
                    onShow = ::showRelevanceGroups,
                )
        }
        retainedHighlight?.afterRebind()
    }

    /**
     * Bind view elements that are common to tiles and rows.
     */
    private fun bindCommon(
        vh: StoryViewHolder,
        story: Story,
    ) {
        // StoryViewAdapter.kt: a row layout that draws the row as a block gives it a ground of its own (StoryRowLayoutStyle.kt).
        val rowLayout = if (vh is StoryRowViewHolder) rowLayoutFor(story) else StoryRowLayout.STANDARD
        if (!rowLayout.isBlock) vh.itemView.setBackgroundResource(backgroundResourceFor(story))
        vh.leftBarOne?.setBackgroundColor(UIUtils.decodeColourValue(story.extern_feedColor, Color.GRAY))
        vh.leftBarTwo?.setBackgroundColor(UIUtils.decodeColourValue(story.extern_feedFade, Color.LTGRAY))

        if (!ignoreIntel) {
            vh.intelDot?.setImageResource(StoryCardChrome.indicatorDrawableRes(story.extern_intelTotalScore))
        } else {
            vh.intelDot?.setImageResource(android.R.color.transparent)
        }

        vh.storyTitleView?.text = storyTitleText(story)
        vh.storyDate?.text = StoryUtils.formatShortDate(context, story.timestamp)
        bindTeamPill(vh, story)
        bindTeamSummary(vh, story)

        // lists with mixed feeds get site names, while site icons follow st_siteicon in both single-feed and river views
        val rowVariant = appearance.value("st_variant")
        if (appearance.isOn("st_siteicon") && rowLayout.effectiveShowsSiteIcon(rowVariant)) {
            vh.feedIconView?.let { bindSiteIcon(story, it) }
        } else {
            vh.feedIconView?.let {
                iconLoader.cancel(it)
                it.setImageDrawable(null)
                it.visibility = View.GONE
            }
        }
        if (!singleFeed) {
            vh.feedTitleView?.text = story.extern_feedTitle
            vh.feedTitleView?.visibility = View.VISIBLE
        } else {
            vh.feedTitleView?.visibility = View.GONE
        }

        if (story.starred) {
            vh.savedView?.visibility = View.VISIBLE
        } else {
            vh.savedView?.visibility = View.GONE
        }

        var shared = false
        val sharedIds = story.sharedUserIds
        if (sharedIds != null) {
            findShareLoop@ for (userId in sharedIds) {
                if (userId == this.userId) {
                    shared = true
                    break@findShareLoop
                }
            }
        }
        if (shared) {
            vh.sharedView?.visibility = View.VISIBLE
        } else {
            vh.sharedView?.visibility = View.GONE
        }

        // dynamic text sizing
        val typography = StoryRowTypography.forScale(textSize)
        vh.feedTitleView?.textSize = typography.feedSp
        vh.storyTitleView?.textSize = typography.titleSp
        vh.storyDate?.textSize = typography.metadataSp
        vh.storyTitleView?.typeface = storyMediumTypeface
        vh.storyDate?.typeface = storyMediumTypeface

        // dynamic spacing
        val verticalTitlePadding = spacingStyle.getStoryTitleVerticalPadding(context)
        val endTitlePadding = spacingStyle.getStoryContentRightPadding(context, thumbnailStyle)
        vh.storyTitleView?.let { titleView ->
            titleView.setPaddingRelative(
                titleView.paddingStart,
                verticalTitlePadding,
                endTitlePadding,
                verticalTitlePadding,
            )
        }
    }

    private fun storyTitleText(story: Story): CharSequence {
        val base = titleCache.get(story.title)
        return if (RelevanceRules.hasPlan(prefsRepo) && RelevanceRules.offers(fs)) {
            RelevanceViews.markTitle(context, base, RelevanceLists.shownVote(story.storyHash)) ?: base
        } else {
            base
        }
    }

    // StoryViewAdapter.kt: the site's icon, or the one the reader chose for it.
    private fun bindSiteIcon(
        story: Story,
        target: ImageView,
    ) {
        val customFeedIcon: CustomIcon? = BlurDatabaseHelper.getFeedIcon(story.feedId)
        val iconBitmap = customFeedIcon?.let { CustomIconRenderer.renderIcon(context, it, UIUtils.dp2px(context, 16)) }
        if (iconBitmap != null) {
            target.setImageBitmap(iconBitmap)
        } else {
            iconLoader.displayImage(story.extern_faviconUrl, target)
        }
    }

    /** The row layout a story's row is drawn in. The daily briefing's summary keeps its own row. */
    private fun rowLayoutFor(story: Story): StoryRowLayout = if (story.isBriefingSummary) StoryRowLayout.STANDARD else rowLayouts.current()

    /** The site's address for Terminal's rows, looked up once for each site. */
    private fun siteDomain(feedId: String?): String? {
        feedId ?: return null
        return siteDomains.getOrPut(feedId) {
            val feed = feedUtils.getFeed(feedId)
            StoryHeaderFacts.siteDomain(feed?.feedLink?.takeIf { it.isNotEmpty() } ?: feed?.address)
        }
    }

    // StoryViewAdapter.kt: Terminal's mixed-feed rows and Terminal Grid cards show each site's address;
    // batch-fetch uncached feed IDs off the main thread.
    private fun prefetchSiteDomains(stories: List<Story>) {
        val uncached =
            if (listStyle.isGrid() && !singleFeed && appearance.value("sg_card") == "terminal") {
                stories.mapNotNullTo(LinkedHashSet()) { story ->
                    story.feedId?.takeIf { it.isNotEmpty() && !siteDomains.containsKey(it) }
                }
            } else {
                uncachedTerminalFeedIds(
                    listStyle = listStyle,
                    singleFeed = singleFeed,
                    layout = StoryRowLayout.of(appearance.value("st_row")),
                    stories = stories,
                    cachedFeedIds = siteDomains.keys,
                )
            }
        if (uncached.isEmpty()) return
        val links = feedUtils.getFeedLinks(uncached)
        for (feedId in uncached) {
            siteDomains[feedId] = StoryHeaderFacts.siteDomain(links[feedId])
        }
    }

    // StoryViewAdapter.kt: a story that comes or goes moves every numeral after it, on rows the diff leaves alone.
    private fun renumberRows() {
        val needsNumbers =
            (listStyle == StoryListStyle.LIST && rowLayouts.current() == StoryRowLayout.INDEX) ||
                (listStyle.isGrid() && gridCardBinder.currentLayout() == StoryGridCardLayout.FOLIO) ||
                (listStyle.isMagazine() && magazineCardBinder.currentLayout() == StoryMagazineLayout.INDEX)
        if (needsNumbers && displayItems.isNotEmpty()) {
            notifyItemRangeChanged(0, displayItems.size, RowNumberPayload)
        }
    }

    // StoryViewAdapter.kt paints the RecyclerView ground to match the active List / Grid / Magazine preset.
    private fun applyListGround() {
        val list = attachedList ?: return
        val theme = prefsRepo.getResolvedTheme(context)
        val ground =
            when {
                listStyle == StoryListStyle.LIST -> rowLayouts.listGround(rowLayouts.current(), theme)
                listStyle.isGrid() -> StoryCardPalette.colors(theme).groundColor(gridCardBinder.currentLayout().ground)
                listStyle.isMagazine() -> StoryCardPalette.colors(theme).groundColor(magazineCardBinder.currentLayout().ground)
                else -> null
            }
        if (ground != null) {
            list.setBackgroundColor(ground)
        } else if (list.background != null) {
            list.background = null
        }
    }

    private fun createReadStateAnimator(): StoryReadStateAnimator =
        StoryReadStateAnimator(
            animationsEnabled = {
                ValueAnimator.areAnimatorsEnabled() && !ViewUtils.isPowerSaveMode(context)
            },
        )

    private fun bindReadState(
        vh: StoryViewHolder,
        story: Story,
        animated: Boolean,
        fromAlpha: Float? = null,
        durationMs: Long = StoryReadStateAnimator.DURATION_MS,
    ) {
        val isRead = !ignoreReadStatus && story.read
        vh.boundStoryHash = story.storyHash
        vh.boundReadState = isRead
        if (vh is StoryTileViewHolder) {
            val prev = vh.cardView.lastBindData
            if (prev != null && prev.story.storyHash == story.storyHash) {
                val updated = prev.copy(story = story, isRead = isRead)
                vh.cardView.lastBindData = updated
                gridCardBinder.applyReadState(
                    cardView = vh.cardView,
                    data = updated,
                    animator = vh.readStateAnimator,
                    animated = animated,
                    fromReadAlpha = fromAlpha ?: vh.cardView.readAlpha,
                    durationMs = durationMs,
                )
            }
            return
        }
        if (vh is StoryMagazineViewHolder) {
            val prev = vh.cardView.lastBindData
            if (prev != null && prev.story.storyHash == story.storyHash) {
                val updated = prev.copy(story = story, isRead = isRead)
                vh.cardView.lastBindData = updated
                magazineCardBinder.applyReadState(
                    cardView = vh.cardView,
                    data = updated,
                    animator = vh.readStateAnimator,
                    animated = animated,
                    fromReadAlpha = fromAlpha ?: vh.cardView.readAlpha,
                    durationMs = durationMs,
                )
            }
            return
        }
        val theme = prefsRepo.getResolvedTheme(context)
        if (vh is StoryRowViewHolder) {
            val rowLayout = vh.rowViews.layout
            val isCover = rowLayout == StoryRowLayout.COVER
            val tint = if (rowLayout == StoryRowLayout.TINTED) vh.rowViews.siteColor else null
            // StoryViewAdapter.kt renders every element inside a story row at full unread contrast/opacity;
            // StoryRowCanvas.kt applies the single unified readAlpha over the theme background.
            val byline = rowStyle.textColor("st_mcolor", theme, isCover = isCover, tint = tint)
            val title = rowStyle.textColor("st_color", theme, isCover = isCover, tint = tint)
            val preview = rowStyle.textColor("st_pcolor", theme, tint = tint)
            vh.storyTitleView?.typeface = rowStyle.titleTypeface(isRead, rowLayout)
            vh.feedTitleView?.apply {
                setTextColor(byline)
                alpha = 1f
            }
            vh.rowViews.bylineTime.apply {
                setTextColor(byline)
                alpha = 1f
            }
            vh.storyTitleView?.apply {
                setTextColor(title)
                alpha = 1f
            }
            vh.storySnippet.apply {
                setTextColor(preview)
                alpha = 1f
            }
            // StoryViewAdapter.kt: a read story's "Read by" pill steps back as the web's does.
            vh.teamRead?.alpha = if (isRead) TEAM_PILL_READ_ALPHA else 1f
            if (!ignoreIntel && story.extern_intelTotalScore == 0) {
                vh.intelDot?.setImageResource(StoryCardChrome.indicatorDrawableRes(0))
            }
            listOfNotNull(
                vh.intelDot,
                vh.feedIconView,
                vh.thumbViewLeft,
                vh.thumbViewRight,
                vh.thumbTileView,
                vh.rowViews.image,
            ).forEach { image ->
                image.imageAlpha = 255
                image.alpha = 1f
            }
            vh.leftBarOne?.background?.alpha = 255
            vh.leftBarTwo?.background?.alpha = 255
            rowLayouts.applyReadState(vh.rowViews, theme, isRead, title, byline, rowStyle.siteTypeface())
            val targetAlpha = rowStyle.readOpacity(isRead)
            vh.readStateAnimator.animateFloat(
                from = fromAlpha ?: vh.rowViews.canvas.readAlpha,
                to = targetAlpha,
                animated = animated,
                durationMs = durationMs,
            ) { alpha ->
                rowLayouts.applyReadAlpha(vh.rowViews, alpha)
            }
        }
    }

    private fun containerWidthDp(): Int {
        val widthPx = attachedList?.width?.takeIf { it > 0 } ?: context.resources.displayMetrics.widthPixels
        return UIUtils.px2dp(context, widthPx).roundToInt()
    }

    private fun buildCardBindData(
        story: Story,
        storyIndex: Int,
        includeDomain: Boolean,
    ): StoryCardBindData {
        val theme = prefsRepo.getResolvedTheme(context)
        val palette = StoryCardPalette.colors(theme)
        val (siteColor, siteColor2) = StoryCardPalette.decodeSiteColors(story.extern_feedColor, story.extern_feedFade)
        val isShared = story.sharedUserIds?.any { it == this.userId } == true
        val relTime = StoryUtils.formatRelativeShortDate(context, story.timestamp).takeIf { it.isNotBlank() }
            ?: StoryUtils.formatShortDate(context, story.timestamp)
        return StoryCardBindData(
            story = story,
            storyIndex = storyIndex,
            indexLabel = StoryRowFacts.number(storyIndex + 1),
            title = storyTitleText(story),
            preview = story.shortContent?.trim().orEmpty(),
            siteTitle = story.extern_feedTitle?.trim().orEmpty(),
            siteDomain = if (includeDomain && !singleFeed) siteDomain(story.feedId).orEmpty() else "",
            author = story.authors?.trim().orEmpty(),
            shortTime = relTime,
            clockTime = rowLayouts.facts.stamp(story.timestamp, System.currentTimeMillis()),
            tag = story.tags?.firstOrNull { !it.isNullOrBlank() }?.trim().orEmpty(),
            siteColor = siteColor,
            siteColor2 = siteColor2,
            thumbnailUrl = story.thumbnailUrl?.takeIf { it.isNotBlank() },
            isRead = !ignoreReadStatus && story.read,
            intelScore = story.extern_intelTotalScore,
            ignoreIntel = ignoreIntel,
            isSaved = story.starred,
            isShared = isShared,
            singleFeed = singleFeed,
            theme = theme,
            palette = palette,
            textScale = textSize,
        )
    }

    private fun bindGridCard(
        vh: StoryTileViewHolder,
        story: Story,
        storyIndex: Int,
        plan: ReadTransitionPlan,
    ) {
        vh.cardView.background = null
        val isPhone = containerWidthDp() < StoryGridCardLayout.WIDE_SCREEN_MIN_DP
        val needsDomain = gridCardBinder.currentLayout() == StoryGridCardLayout.TERMINAL
        val data = buildCardBindData(story, storyIndex, includeDomain = needsDomain)
        val url = data.thumbnailUrl
        val failed = url != null && url in failedCardThumbnailUrls
        gridCardBinder.bind(
            cardView = vh.cardView,
            data = data,
            isPhone = isPhone,
            imageFailed = failed,
            bindThumbnail = { target, thumbUrl ->
                val sizeGuess = target.measuredWidth.takeIf { it > 0 } ?: target.measuredHeight
                bindThumbnail(vh, target, thumbUrl, sizeGuess)
            },
            clearThumbnail = { target ->
                vh.thumbLoader?.cancel = true
                target?.let {
                    thumbnailLoader.cancel(it)
                    it.setImageDrawable(null)
                }
                vh.lastThumbView = null
                vh.lastThumbUrl = null
            },
            bindFavicon = { target -> bindSiteIcon(story, target) },
            clearFavicon = { target ->
                iconLoader.cancel(target)
                target.setImageDrawable(null)
            },
            onThumbnailFailed = { failedUrl ->
                if (failedCardThumbnailUrls.add(failedUrl)) {
                    scheduleCardRebind(vh)
                }
            },
            animator = vh.readStateAnimator,
            animated = plan.animated,
            fromReadAlpha = plan.fromAlpha,
            durationMs = plan.durationMs,
        )
    }

    private fun bindMagazineCard(
        vh: StoryMagazineViewHolder,
        story: Story,
        storyIndex: Int,
        plan: ReadTransitionPlan,
    ) {
        vh.cardView.background = null
        val isWide = containerWidthDp() >= StoryMagazineLayout.WIDE_SPREAD_MIN_DP
        val data = buildCardBindData(story, storyIndex, includeDomain = false)
        val url = data.thumbnailUrl
        val failed = url != null && url in failedCardThumbnailUrls
        magazineCardBinder.bind(
            cardView = vh.cardView,
            data = data,
            isWide = isWide,
            imageFailed = failed,
            bindThumbnail = { target, thumbUrl ->
                val sizeGuess = target.measuredWidth.takeIf { it > 0 } ?: target.measuredHeight
                bindThumbnail(vh, target, thumbUrl, sizeGuess)
            },
            clearThumbnail = { target ->
                vh.thumbLoader?.cancel = true
                target?.let {
                    thumbnailLoader.cancel(it)
                    it.setImageDrawable(null)
                }
                vh.lastThumbView = null
                vh.lastThumbUrl = null
            },
            bindFavicon = { target -> bindSiteIcon(story, target) },
            clearFavicon = { target ->
                iconLoader.cancel(target)
                target.setImageDrawable(null)
            },
            onThumbnailFailed = { failedUrl ->
                if (failedCardThumbnailUrls.add(failedUrl)) {
                    scheduleCardRebind(vh)
                }
            },
            animator = vh.readStateAnimator,
            animated = plan.animated,
            fromReadAlpha = plan.fromAlpha,
            durationMs = plan.durationMs,
        )
    }

    private fun scheduleCardRebind(vh: RecyclerView.ViewHolder) {
        val list = attachedList ?: return
        list.post {
            val pos = vh.bindingAdapterPosition
            if (pos != RecyclerView.NO_POSITION && pos < itemCount && list.adapter === this) {
                notifyItemChanged(pos)
            }
        }
    }

    private fun bindThumbnail(vh: StoryViewHolder, target: ImageView, url: String?, size: Int): Boolean {
        if (vh.lastThumbView === target && vh.lastThumbUrl == url && vh.thumbLoader?.cancel == false) return false
        vh.thumbLoader?.cancel = true
        target.setImageBitmap(null)
        vh.thumbLoader = thumbnailLoader.displayImage(url, target, size, true)
        vh.lastThumbView = target
        vh.lastThumbUrl = url
        return true
    }

    private fun bindRow(
        vh: StoryRowViewHolder,
        story: Story,
        storyIndex: Int,
    ) {
        val storyContentPreviewStyle = appearance.titlePreviewStyle
        previewStyle = storyContentPreviewStyle
        // StoryViewAdapter.kt: a row layout may draw the image wide instead of at the side, where no side image
        // is shown, and Dateline and Block keep their leading edge for themselves, so their image stands at the end.
        val rowLayout = rowLayoutFor(story)
        val rowVariant = appearance.value("st_variant")
        val effectiveImage = rowLayout.effectiveImage(rowVariant)
        val thumbnailStyle =
            when {
                effectiveImage != StoryRowImage.SIDE || story.thumbnailUrl.isNullOrEmpty() || rowLayout == StoryRowLayout.WIRE -> ThumbnailStyle.OFF
                rowLayout == StoryRowLayout.DUPLEX ->
                    if (this.thumbnailStyle.isOff()) {
                        ThumbnailStyle.OFF
                    } else if (rowVariant == "img-right") {
                        ThumbnailStyle.RIGHT_LARGE
                    } else {
                        ThumbnailStyle.LEFT_LARGE
                    }
                rowLayout != StoryRowLayout.DATELINE && rowLayout != StoryRowLayout.BLOCK -> this.thumbnailStyle
                this.thumbnailStyle == ThumbnailStyle.LEFT_SMALL -> ThumbnailStyle.RIGHT_SMALL
                this.thumbnailStyle == ThumbnailStyle.LEFT_LARGE -> ThumbnailStyle.RIGHT_LARGE
                else -> this.thumbnailStyle
            }

        if (rowLayout == StoryRowLayout.WIRE) {
            vh.rowViews.title.maxLines = 1
            val showWireSnippet = storyContentPreviewStyle != StoryContentPreviewStyle.NONE && rowVariant != "titles-only" && !TextUtils.isEmpty(story.shortContent)
            if (showWireSnippet) {
                vh.storySnippet.maxLines = 1
                vh.storySnippet.visibility = View.VISIBLE
                vh.storySnippet.text = story.shortContent
            } else {
                vh.storySnippet.visibility = View.GONE
            }
        } else if (storyContentPreviewStyle != StoryContentPreviewStyle.NONE) {
            vh.rowViews.title.maxLines = 3
            if (storyContentPreviewStyle == StoryContentPreviewStyle.LARGE) {
                vh.storySnippet.maxLines = 6
            } else if (storyContentPreviewStyle == StoryContentPreviewStyle.MEDIUM) {
                vh.storySnippet.maxLines = 4
            } else if (storyContentPreviewStyle == StoryContentPreviewStyle.SMALL) {
                // StoryViewAdapter.kt: a short preview in a compact or tight list is a single line.
                vh.storySnippet.maxLines = if (spacingStyle.isCompactOrTighter) 1 else 2
            }
            if (!TextUtils.isEmpty(story.shortContent)) {
                vh.storySnippet.visibility = View.VISIBLE
                vh.storySnippet.text = story.shortContent
            } else {
                vh.storySnippet.visibility = View.GONE
            }
        } else {
            vh.rowViews.title.maxLines = 6
            vh.storySnippet.visibility = View.GONE
        }

        if (TextUtils.isEmpty(story.authors)) {
            vh.storyAuthor.text = ""
        } else {
            // StoryViewAdapter.kt isolates the author so the bullet stays between the date and the author in either direction.
            vh.storyAuthor.text = vh.storyAuthor.context.getString(R.string.story_author, BidiText.isolate(story.authors))
        }

        val typography = StoryRowTypography.forScale(textSize)
        vh.storyAuthor.textSize = typography.metadataSp
        vh.storySnippet.textSize = typography.previewSp
        vh.storyAuthor.typeface = storyMediumTypeface
        vh.storySnippet.typeface = storyBookTypeface

        val verticalContainerMargin = spacingStyle.getStoryContainerMargin(context)
        val feedIconLp = vh.rowViews.bylineIcon.layoutParams as RelativeLayout.LayoutParams
        feedIconLp.topMargin = verticalContainerMargin
        val feedTitleLp = vh.rowViews.byline.layoutParams as RelativeLayout.LayoutParams
        feedTitleLp.topMargin = verticalContainerMargin
        val metadataLp = vh.storyMetadata.layoutParams as RelativeLayout.LayoutParams
        metadataLp.bottomMargin = verticalContainerMargin

        if (!thumbnailStyle.isOff() && vh.thumbViewRight != null && vh.thumbViewLeft != null) {
            val target = if (thumbnailStyle.isLeft()) vh.thumbViewLeft else vh.thumbViewRight
            val other = if (thumbnailStyle.isLeft()) vh.thumbViewRight else vh.thumbViewLeft
            other.visibility = View.GONE
            // ImageLoader.java collapses a failed thumbnail. Only a new load should reveal it again.
            if (bindThumbnail(vh, target, story.thumbnailUrl, target.measuredHeight)) {
                target.visibility = View.VISIBLE
            }
        } else if (vh.thumbViewRight != null && vh.thumbViewLeft != null) {
            // StoryViewAdapter.kt: a layout that draws the image wide keeps its load running, below.
            if (effectiveImage == StoryRowImage.SIDE) {
                vh.thumbLoader?.cancel = true
                vh.rowViews.image?.let(thumbnailLoader::cancel)
                vh.lastThumbView = null
                vh.lastThumbUrl = null
            }
            // if in row mode and thumbnail is disabled or missing, don't just hide but collapse
            vh.thumbViewRight.visibility = View.GONE
            vh.thumbViewLeft.visibility = View.GONE
        }
        vh.updateTextPadding(if (vh.thumbViewRight?.visibility == View.VISIBLE) thumbnailStyle else ThumbnailStyle.OFF)

        val largeWidthPx = context.resources.getDimensionPixelSize(R.dimen.thumbnails_size)
        val smallWidthPx = context.resources.getDimensionPixelSize(R.dimen.thumbnails_small_width)
        val smallMinHeightPx = context.resources.getDimensionPixelSize(R.dimen.thumbnails_small_min_height)

        var params: RelativeLayout.LayoutParams? = null
        var thumbView: StoryThumbnailView? = null
        if (thumbnailStyle.isLeft() && vh.thumbViewLeft != null) {
            vh.thumbViewLeft.setThumbnailStyle(thumbnailStyle)
            thumbView = vh.thumbViewLeft
            params = vh.thumbViewLeft.layoutParams as RelativeLayout.LayoutParams
        } else if (thumbnailStyle.isRight() && vh.thumbViewRight != null) {
            vh.thumbViewRight.setThumbnailStyle(thumbnailStyle)
            thumbView = vh.thumbViewRight
            params = vh.thumbViewRight.layoutParams as RelativeLayout.LayoutParams
        }
        if (params != null) {
            val verticalMargin = if (singleFeed) verticalContainerMargin + UIUtils.dp2px(context, 2) else verticalContainerMargin
            val sideMargin = UIUtils.dp2px(context, 8)
            val layout = thumbnailStyle.storyRowLayout(largeWidthPx, smallWidthPx, verticalMargin, sideMargin)

            params.removeRule(RelativeLayout.ALIGN_BOTTOM)
            params.removeRule(RelativeLayout.CENTER_VERTICAL)
            params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
            params.removeRule(RelativeLayout.ALIGN_PARENT_BOTTOM)

            val isDuplexFlush = rowLayout == StoryRowLayout.DUPLEX
            val hasSetShape =
                !isDuplexFlush && thumbView != null && rowStyle.applyImageShape(thumbView, params, thumbnailStyle.isSmall(), layout.widthPx)
            if (isDuplexFlush) {
                // Duplex: flush-cropped full-height photo panel clipped cleanly by outer rounded card outline.
                params.addRule(RelativeLayout.ALIGN_PARENT_TOP)
                params.addRule(RelativeLayout.ALIGN_PARENT_BOTTOM)
                val duplexWidth = UIUtils.dp2px(context, 128)
                thumbView?.setExpandedLayout(duplexWidth, 0, 0, 0, 0, 0)
            } else if (!hasSetShape) when (layout.verticalMode) {
                StoryRowThumbnailVerticalMode.CENTERED -> {
                    params.addRule(RelativeLayout.CENTER_VERTICAL)
                    val targetThumbView = thumbView
                    if (targetThumbView != null) {
                        val boundStoryHash = story.storyHash
                        val boundThumbnailStyle = this.thumbnailStyle
                        val verticalInsetPx = UIUtils.dp2px(context, 8)

                        // For recycled views that already have a measured height, compute the
                        // target thumbnail height immediately so the view never appears as a
                        // 1px sliver.  Fresh views use the minimum thumbnail height as a
                        // reasonable default; the doOnLayout callback corrects it later.
                        val existingHeight = vh.itemView.height
                        val initialHeight = if (existingHeight > 0) {
                            val maxAllowed = (existingHeight - verticalInsetPx).coerceAtLeast(1)
                            val scaled = (existingHeight * layout.rowHeightFraction).roundToInt()
                            if (maxAllowed >= smallMinHeightPx) {
                                scaled.coerceAtLeast(smallMinHeightPx).coerceAtMost(maxAllowed)
                            } else {
                                maxAllowed
                            }
                        } else {
                            smallMinHeightPx
                        }

                        targetThumbView.setExpandedLayout(
                            layout.widthPx,
                            initialHeight,
                            layout.startMarginPx,
                            layout.topMarginPx,
                            layout.endMarginPx,
                            layout.bottomMarginPx,
                        )
                        vh.itemView.doOnLayout { itemView ->
                            if (vh.story?.storyHash != boundStoryHash) return@doOnLayout
                            if (this.thumbnailStyle != boundThumbnailStyle) return@doOnLayout
                            val maxAllowedHeight = (itemView.height - verticalInsetPx).coerceAtLeast(1)
                            val scaledHeight = (itemView.height * layout.rowHeightFraction).roundToInt()
                            val targetHeight =
                                if (maxAllowedHeight >= smallMinHeightPx) {
                                    scaledHeight.coerceAtLeast(smallMinHeightPx).coerceAtMost(maxAllowedHeight)
                                } else {
                                    maxAllowedHeight
                                }
                            targetThumbView.setExpandedLayout(
                                layout.widthPx,
                                targetHeight,
                                layout.startMarginPx,
                                layout.topMarginPx,
                                layout.endMarginPx,
                                layout.bottomMarginPx,
                            )
                            // RecyclerView suppresses requestLayout() during its layout pass,
                            // so setExpandedLayout's resize may be silently dropped for views
                            // first entering the viewport.  Post a deferred requestLayout as
                            // a fallback once the suppression window has closed.
                            if (targetThumbView.height != targetHeight) {
                                targetThumbView.post {
                                    if (vh.story?.storyHash == boundStoryHash) {
                                        targetThumbView.requestLayout()
                                    }
                                }
                            }
                        }
                    }
                }
                StoryRowThumbnailVerticalMode.MATCH_ROW_HEIGHT -> {
                    params.addRule(RelativeLayout.ALIGN_PARENT_TOP)
                    params.addRule(RelativeLayout.ALIGN_PARENT_BOTTOM)
                    // With both ALIGN_PARENT_TOP and ALIGN_PARENT_BOTTOM, the
                    // RelativeLayout sizes the thumbnail to match the row height
                    // automatically — no doOnLayout callback or explicit pixel
                    // height needed.  This avoids the race where RecyclerView
                    // suppresses requestLayout() during its layout pass, which
                    // previously left fresh (non-recycled) views stuck at 1px.
                    thumbView?.setExpandedLayout(
                        layout.widthPx,
                        0,
                        layout.startMarginPx,
                        layout.topMarginPx,
                        layout.endMarginPx,
                        layout.bottomMarginPx,
                    )
                }
            }
        }

        // StoryViewAdapter.kt: the image drawn wide, for the layouts that draw it under the text, across the top
        // of the row or behind it. It follows the Image choice: with None there is no picture at all.
        val wideImage = rowLayouts.wideImage(vh.rowViews, rowLayout, typography)
        if (wideImage != null) {
            if (!this.thumbnailStyle.isOff() && !TextUtils.isEmpty(story.thumbnailUrl)) {
                // StoryViewAdapter.kt only reveals wideImage when starting a new load so rebinding a story
                // whose previous image load failed preserves its collapsed missingVisibility state.
                if (bindThumbnail(vh, wideImage, story.thumbnailUrl, wideImage.measuredWidth)) {
                    wideImage.visibility = View.VISIBLE
                } else if (wideImage.visibility != View.VISIBLE) {
                    wideImage.visibility = wideImage.missingVisibility
                }
            } else {
                vh.thumbLoader?.cancel = true
                thumbnailLoader.cancel(wideImage)
                vh.lastThumbView = null
                vh.lastThumbUrl = null
                wideImage.setImageDrawable(null)
                wideImage.visibility = wideImage.missingVisibility
            }
        }
        // StoryViewAdapter.kt: the site's icon on its own, which a row shows even in a single site's list.
        val emblem = rowLayouts.emblem(vh.rowViews, rowLayout, typography, verticalContainerMargin)
        if (emblem != null) {
            bindSiteIcon(story, emblem)
        } else {
            vh.rowViews.emblem?.let {
                iconLoader.cancel(it)
                it.setImageDrawable(null)
            }
        }

        // StoryViewAdapter.kt: the Story titles style choices arrange the byline, title and preview last (StoryRowStyle.kt).
        val siteTitle = if (singleFeed) null else story.extern_feedTitle
        rowPieces.siteColor = UIUtils.decodeColourValue(story.extern_feedColor, StoryRowLayoutPalette.SITE_FALLBACK)
        rowPieces.siteTitle = siteTitle
        rowPieces.singleFeed = singleFeed
        rowPieces.siteDomain = if (rowLayout == StoryRowLayout.TERMINAL && !singleFeed) siteDomain(story.feedId) else null
        rowPieces.tags = story.tags
        rowPieces.timestamp = story.timestamp
        rowPieces.number = storyIndex + 1
        val rowWidth = vh.itemView.width.takeIf { it > 0 } ?: attachedList?.width?.takeIf { it > 0 } ?: context.resources.displayMetrics.widthPixels
        val sideImageWidth = if (thumbView?.visibility == View.VISIBLE) (if (thumbnailStyle.isSmall()) smallWidthPx else largeWidthPx) else 0
        rowPieces.textWidth = rowWidth - sideImageWidth - UIUtils.dp2px(context, 48)
        rowStyle.apply(
            vh.rowViews,
            StoryRowByline(
                site = siteTitle,
                author = story.authors,
                time =
                    when (rowLayout) {
                        // StoryViewAdapter.kt: Terminal writes the time to sort, and Dateline has it in a column of its own.
                        StoryRowLayout.TERMINAL -> rowLayouts.facts.stamp(story.timestamp, System.currentTimeMillis())
                        StoryRowLayout.DATELINE -> null
                        else -> StoryUtils.formatShortDate(context, story.timestamp)
                    },
            ),
            typography,
            spacingStyle,
            isRead = !ignoreReadStatus && story.read,
            feedColor = UIUtils.decodeColourValue(story.extern_feedColor, Color.GRAY),
            layout = rowLayout,
            pieces = rowPieces,
            theme = prefsRepo.getResolvedTheme(context),
        )
    }

    // StoryViewAdapter.kt: the person's team (TeamState.kt) as the list's last batch read it, for the rows' "Read by"
    // pills and the banner, or null on no team, when the list draws nothing of a team.
    @Volatile
    private var team: TeamState? = null

    // StoryViewAdapter.kt reads this while diffing off the main thread.
    @Volatile
    private var teamBanner: TeamBanners.Content? = null

    /**
     * The team the list's stories were read with (StoriesViewModel.kt), which decides the rows' pills and the banner
     * over a team folder's or team site's stories. Like the "N new stories" row, the banner is no story: next and
     * previous, mark-read-on-scroll, selection and the story positions all pass over it.
     */
    @Synchronized
    fun setTeam(team: TeamState?) {
        val sameTeam = team === this.team
        this.team = team
        val banner = teamBannerFor(team, fs)
        // StoryViewAdapter.kt: a team read again (TeamStateStore.kt replaces it on each feed list sync) can change
        // the rows' pills even when the banner stays, so the rows are diffed again; only rows whose pill changed redraw.
        if (sameTeam && banner == teamBanner) return
        teamBanner = banner
        val pending = latestSubmission
        invalidateStoryDiffs()
        val before = displayItems.toList()
        rebuildDisplayItemsFromCurrentStories()
        DiffUtil.calculateDiff(DisplayItemDiffer(before, displayItems.toList()), false).dispatchUpdatesTo(this)
        pending?.let {
            submitStories(it.stories, it.loadId, it.grid, null, it.skipBackfill, it.onCommitted, it.pinnedStoryHashes)
        }
    }

    private fun teamBannerFor(
        team: TeamState?,
        fs: FeedSet?,
    ): TeamBanners.Content? {
        if (team == null || fs == null || fs.isFilterSaved || fs.searchQuery != null) return null
        val viewerId = userId?.toLongOrNull()
        val banner =
            when {
                fs.isFolder -> TeamBanners.forFolder(team, FolderPath.parts(fs.folderName), viewerId)
                fs.isSingleNormal -> TeamBanners.forSite(team, fs.singleFeed, viewerId)
                else -> null
            } ?: return null
        return TeamBanners.content(context, team, banner, FolderPath.parts(fs.folderName).takeIf { fs.isFolder }, viewerId)
    }

    // StoryViewAdapter.kt: a story's "Read by" pill under the team the list holds now, or null when it shows none.
    private fun teamPillFor(story: Story): TeamReadStatus.Pill? {
        val team = team
        if (team == null || story.teamReads == null) return null
        return TeamReadStatus.pill(
            TeamReads.toList(story.teamReads),
            team.members,
            userId?.toLongOrNull(),
            team.siteMode(story.feedId),
            team.siteReceivers[story.feedId],
            TeamStateStore.formerReaders(),
        )
    }

    private fun bindTeamPill(
        vh: StoryViewHolder,
        story: Story,
    ) {
        val view = vh.teamRead ?: return
        val pill = teamPillFor(story)
        if (pill == null) {
            view.visibility = View.GONE
            view.text = null
            view.contentDescription = null
            return
        }
        val text = TeamText(context)
        view.text = text.pill(pill)
        view.contentDescription = text.pillDescription(pill)
        view.setCompoundDrawablesRelativeWithIntrinsicBounds(
            if (pill is TeamReadStatus.Pill.Receipts) R.drawable.ic_team_receipts_small else R.drawable.ic_team_shared_small,
            0,
            0,
            0,
        )
        view.visibility = View.VISIBLE
    }

    private fun bindTeamSummary(
        vh: StoryViewHolder,
        story: Story,
    ) {
        val view = vh.teamSummary ?: return
        val team = team
        val state = if (team != null) com.newsblur.team.TeamStoryState.fromJsonString(story.teamStoryJson) else null
        if (team == null || state == null) {
            view.visibility = View.GONE
            view.text = null
            return
        }
        val colors = AiClassifierPalette.colors(prefsRepo.getResolvedTheme(context))
        val formatted = com.newsblur.team.TeamStoryViews.formatRowSummary(context, state, team, userId?.toLongOrNull(), colors)
        if (formatted.isNullOrEmpty()) {
            view.visibility = View.GONE
            view.text = null
            return
        }
        view.text = formatted
        view.alpha = if (story.read || state.status == "ignored") 0.72f else 1f
        view.visibility = View.VISIBLE
    }

    // StoryViewAdapter.kt: F4 ("Quiet Status Bar + Conditional Alert Line") folder header above team story lists.
    private fun bindTeamBanner(
        vh: TeamBannerViewHolder,
        content: TeamBanners.Content,
        unackedMustReads: Int,
        rankedForTeam: Boolean,
    ) {
        val theme = prefsRepo.getResolvedTheme(context)
        val dark = theme == ThemeValue.DARK || theme == ThemeValue.BLACK
        val colors = AiClassifierPalette.colors(theme)
        val dp = { v: Int -> UIUtils.dp2px(context, v) }

        vh.statusBar.setBackgroundColor(colors.statusBarBackground)
        vh.dividerTop.setBackgroundColor(colors.hairline)
        vh.dividerBottom.setBackgroundColor(colors.hairline)

        // Left: overlapping small assignee faces (keep container VISIBLE at 0dp when empty so ConstraintLayout's packed chain stays flush left).
        TeamFaces.bind(vh.faces, content.assignees, 16, dark, iconLoader)
        vh.faces.visibility = View.VISIBLE
        (vh.faces.layoutParams as? ViewGroup.MarginLayoutParams)?.let { lp ->
            val targetMargin = if (content.assignees.isEmpty()) 0 else dp(6)
            if (lp.marginEnd != targetMargin) {
                lp.marginEnd = targetMargin
                vh.faces.layoutParams = lp
            }
        }

        // Bold team name · compact read-mode label
        val teamLabel = content.teamName.ifBlank { content.title }
        val statusText = SpannableStringBuilder(teamLabel)
        statusText.setSpan(StyleSpan(Typeface.BOLD), 0, statusText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        statusText.setSpan(ForegroundColorSpan(colors.textPrimary), 0, statusText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        if (content.compactMode.isNotBlank()) {
            val modeStart = statusText.length
            statusText.append(" · ").append(content.compactMode)
            statusText.setSpan(ForegroundColorSpan(colors.textSecondary), modeStart, statusText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        vh.statusText.text = statusText

        // Compact ? info button right beside the read-mode label
        vh.infoGlyph.setTextColor(colors.textSecondary)
        vh.infoGlyph.background =
            GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.TRANSPARENT)
                setStroke(dp(1), colors.cardBorder)
            }

        // Right: compact gear icon button for Folder settings
        val folder = content.settingsFolder
        vh.settingsBtn.visibility = if (folder == null) View.GONE else View.VISIBLE
        vh.settingsBtn.imageTintList = ColorStateList.valueOf(colors.textSecondary)
        vh.settingsBtn.setOnClickListener {
            folder?.let { TeamDialogActivity.openFolder(context, it.id) }
        }

        val openHandoff: (() -> Unit)? =
            if (content.teamId != null && content.folderId != null && content.folderTitle != null) {
                {
                    com.newsblur.team.TeamScheduleViews.showHandoffDialog(
                        context = context,
                        scope = context.lifecycleScope,
                        colors = colors,
                        send = { req -> context.teamApi.send(req) },
                        teamId = content.teamId,
                        folderId = content.folderId,
                        folderTitle = content.folderTitle,
                    ) {
                        teamBanner = teamBannerFor(team, fs)
                        val pos = displayItems.indexOfFirst { it is DisplayItem.TeamBanner }
                        rebuildDisplayItemsFromCurrentStories()
                        if (pos >= 0) notifyItemChanged(pos) else notifyDataSetChanged()
                    }
                }
            } else {
                null
            }

        // Right: compact clickable notification checkup indicator (bell + reach count like 2/2)
        val notifyLine = bindTeamNotifyIndicator(vh, content.notify, colors)

        vh.infoBtn.setOnClickListener {
            showTeamBannerExplainerDialog(content, notifyLine, colors, dark, openHandoff)
        }

        // Tier 2: Conditional Alert Line (flat full-width hairline-bounded strip, shown ONLY when needed).
        val alerts = TeamBanners.evaluateAlerts(content, unackedMustReads, rankedForTeam)
        vh.alertStrip.removeAllViews()
        if (!alerts.visible) {
            vh.alertStrip.visibility = View.GONE
            vh.dividerBottom.visibility = View.GONE
        } else {
            vh.alertStrip.setBackgroundColor(colors.alertStripBackground)
            val rows = mutableListOf<View>()

            fun makeAlertAction(
                label: String,
                onClick: () -> Unit,
            ): TextView =
                TextView(context).apply {
                    text = label
                    textSize = 12f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(colors.scopeActive)
                    setPadding(dp(8), dp(2), dp(2), dp(2))
                    isClickable = true
                    isFocusable = true
                    val outVal = android.util.TypedValue()
                    context.theme.resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, outVal, true)
                    if (outVal.resourceId != 0) setBackgroundResource(outVal.resourceId)
                    setOnClickListener { onClick() }
                }

            fun makeAlertRow(
                label: CharSequence,
                labelColor: Int,
                bold: Boolean = false,
                maxLinesCount: Int = 2,
                onRowClick: (() -> Unit)? = null,
                actions: List<View> = emptyList(),
            ): LinearLayout =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(12), dp(6), dp(12), dp(6))
                    if (onRowClick != null) setOnClickListener { onRowClick() }
                    addView(
                        TextView(context).apply {
                            text = label
                            textSize = 12f
                            if (bold) setTypeface(typeface, Typeface.BOLD)
                            setTextColor(labelColor)
                            maxLines = maxLinesCount
                            ellipsize = TextUtils.TruncateAt.END
                            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                            textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                        },
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f),
                    )
                    actions.forEach { action ->
                        addView(
                            action,
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                marginStart = dp(6)
                            },
                        )
                    }
                }

            // 1. Unacknowledged must-read waiting
            if (alerts.unackedMustReads > 0) {
                val mrText =
                    if (alerts.unackedMustReads == 1) {
                        "⚑ ${context.getString(R.string.team_must_read_waiting_one)}"
                    } else {
                        "⚑ ${context.getString(R.string.team_must_read_waiting_many, alerts.unackedMustReads)}"
                    }
                val showText =
                    context.getString(
                        if (alerts.unackedMustReads == 1) R.string.team_must_read_show_one else R.string.team_must_read_show_many,
                    )
                val openMustRead = {
                    com.newsblur.team.TeamPlacesActivity.open(context, com.newsblur.team.TeamPlacesActivity.Place.MUST_READ)
                }
                rows +=
                    makeAlertRow(
                        label = mrText,
                        labelColor = colors.mustReadAccent,
                        bold = true,
                        onRowClick = openMustRead,
                        actions = listOf(makeAlertAction(showText, openMustRead)),
                    )
            }

            // 2. Schedule gap / shift-end prompt / rotation on-duty handoff
            if (alerts.hasScheduleGap || alerts.hasShiftEndPrompt || alerts.hasRotationHandOn) {
                val primaryText =
                    when {
                        !content.shiftEndPromptText.isNullOrBlank() -> content.shiftEndPromptText
                        content.scheduleGapNow && !content.dutyText.isNullOrBlank() -> content.dutyText
                        content.scheduleGapHours > 0.0 ->
                            context.getString(
                                R.string.team_schedule_gap_hours,
                                com.newsblur.team.TeamScheduleRules.formatGapHours(
                                    content.scheduleGapHours,
                                    com.newsblur.team.TeamStoryStrings.from(context),
                                    com.newsblur.team.TeamScheduleRules.localeOf(context),
                                ),
                            )
                        !content.dutyText.isNullOrBlank() -> content.dutyText
                        else -> null
                    }
                val isWarning = alerts.hasScheduleGap || alerts.hasShiftEndPrompt
                val scheduleActions = mutableListOf<View>()
                if (content.canHandItOn && content.teamId != null && content.folderId != null && content.eligibleForHandOn.isNotEmpty()) {
                    scheduleActions +=
                        makeAlertAction(context.getString(R.string.team_schedule_hand_it_on)) {
                            showHandItOnDialog(content.teamId, content.folderId, content.eligibleForHandOn)
                        }
                }
                if (openHandoff != null) {
                    scheduleActions +=
                        makeAlertAction(context.getString(R.string.team_handoff_leave)) {
                            openHandoff()
                        }
                }
                if (!primaryText.isNullOrBlank()) {
                    rows +=
                        makeAlertRow(
                            label = primaryText,
                            labelColor = if (isWarning) colors.warningText else colors.textSecondary,
                            bold = isWarning,
                            onRowClick = openHandoff,
                            actions = scheduleActions,
                        )
                }
            }

            // 3. Pinned handoff note
            val handoff = content.handoffNote
            if (handoff != null) {
                val header = context.getString(R.string.team_handoff_pinned_by, handoff.author)
                val body = SpannableStringBuilder(header)
                body.setSpan(StyleSpan(Typeface.BOLD), 0, body.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                body.setSpan(ForegroundColorSpan(colors.textPrimary), 0, body.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                val noteStart = body.length
                body.append(": ").append(handoff.text)
                body.setSpan(ForegroundColorSpan(colors.textSecondary), noteStart, body.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                val actions =
                    if (openHandoff != null) {
                        listOf(makeAlertAction(context.getString(R.string.team_handoff_title), openHandoff))
                    } else {
                        emptyList()
                    }
                rows +=
                    makeAlertRow(
                        label = body,
                        labelColor = colors.textPrimary,
                        onRowClick = openHandoff,
                        actions = actions,
                    )
            }

            // 4. Live presence
            if (!content.presenceText.isNullOrBlank()) {
                rows +=
                    makeAlertRow(
                        label = "● ${content.presenceText}",
                        labelColor = colors.matchText,
                        bold = true,
                    )
            }

            // 5. Ranked for the team (Relevance sort active)
            if (alerts.rankedForTeam) {
                val openLearned = { RelevanceLearnedActivity.start(context) }
                rows +=
                    makeAlertRow(
                        label = context.getString(R.string.team_banner_ranked_for_team),
                        labelColor = colors.textSecondary,
                        bold = true,
                        onRowClick = openLearned,
                        actions = listOf(makeAlertAction(context.getString(R.string.relevance_intro_learned_link), openLearned)),
                    )
            }

            rows.forEachIndexed { idx, rowView ->
                if (idx > 0) {
                    vh.alertStrip.addView(
                        View(context).apply { setBackgroundColor(colors.hairline) },
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)),
                    )
                }
                vh.alertStrip.addView(rowView)
            }
            vh.alertStrip.visibility = if (rows.isEmpty()) View.GONE else View.VISIBLE
            vh.dividerBottom.visibility = if (rows.isEmpty()) View.GONE else View.VISIBLE
        }

        vh.itemView.contentDescription = listOfNotNull(content.title, content.sentence, content.assigned).joinToString(" ")
    }

    // StoryViewAdapter.kt: opens the F4 `?` explainer dialog with the full team folder explanation and actions.
    private fun showTeamBannerExplainerDialog(
        content: TeamBanners.Content,
        notifyLine: TeamRuleEditor.BannerLine?,
        colors: AiClassifierPalette.Colors,
        dark: Boolean,
        openHandoff: (() -> Unit)?,
    ) {
        val sheet = TeamSheetViews(context, colors)
        val dp = { v: Int -> UIUtils.dp2px(context, v) }
        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setBackgroundColor(colors.cardBackground)
                setPadding(dp(20), dp(12), dp(20), dp(8))
            }

        body.addView(sheet.text(content.sentence, 14f, colors.textPrimary))

        if (content.assigned != null) {
            val assignedRow =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(0, dp(10), 0, 0)
                }
            if (content.assignees.isNotEmpty()) {
                val faces =
                    LinearLayout(context).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                    }
                TeamFaces.bind(faces, content.assignees, 18, dark, iconLoader)
                assignedRow.addView(
                    faces,
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginEnd = dp(8)
                    },
                )
            }
            assignedRow.addView(sheet.fill(content.assigned, 13f, colors.textSecondary))
            body.addView(assignedRow)
        }

        if (notifyLine != null) {
            val notifyText = SpannableStringBuilder()
            notifyLine.sentences.forEach {
                if (notifyText.isNotEmpty()) notifyText.append(' ').append(sheet.sentence(it)) else notifyText.append(sheet.sentence(it))
            }
            notifyLine.reach?.let { reach ->
                val start = notifyText.length + 1
                notifyText.append(' ').append(sheet.sentence(reach))
                if (notifyLine.failing) {
                    notifyText.setSpan(ForegroundColorSpan(colors.pausedText), start, notifyText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                }
            }
            if (notifyText.isNotEmpty()) {
                body.addView(
                    View(context).apply { setBackgroundColor(colors.hairline) },
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                        topMargin = dp(10)
                        bottomMargin = dp(8)
                    },
                )
                body.addView(sheet.text(notifyText, 13f, colors.textSecondary))
                val notify = content.notify
                if (notify != null) {
                    val actionLabel = context.getString(if (notifyLine.sends) R.string.team_notify_checkup else R.string.team_banner_set_up)
                    body.addView(
                        sheet.link(actionLabel) {
                            val ruleId = notifyLine.ruleId
                            if (notifyLine.sends && ruleId != null) {
                                TeamDialogActivity.openCheckup(context, ruleId)
                            } else {
                                TeamDialogActivity.openNotifications(context, notify.folderId, null)
                            }
                        },
                    )
                }
            }
        }

        if (!content.dutyText.isNullOrBlank()) {
            body.addView(
                View(context).apply { setBackgroundColor(colors.hairline) },
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply {
                    topMargin = dp(10)
                    bottomMargin = dp(8)
                },
            )
            body.addView(
                sheet.text(
                    content.dutyText,
                    13f,
                    if (content.dutyFallback || content.scheduleGapNow) colors.warningText else colors.textSecondary,
                    bold = true,
                ),
            )
            if (openHandoff != null) {
                body.addView(
                    sheet.link(context.getString(R.string.team_handoff_leave)) {
                        openHandoff()
                    },
                )
            }
        }

        val scroll =
            ScrollView(context).apply {
                setBackgroundColor(colors.cardBackground)
                addView(body)
            }
        val builder =
            MaterialAlertDialogBuilder(context)
                .setTitle(content.title)
                .setView(scroll)
                .setPositiveButton(android.R.string.ok, null)
        content.settingsFolder?.let { folder ->
            builder.setNeutralButton(R.string.team_banner_settings) { _, _ ->
                TeamDialogActivity.openFolder(context, folder.id)
            }
        }
        builder.show()
    }

    // StoryViewAdapter.kt: one-off rotation handoff picker invoked from the F4 conditional alert strip's "Hand it on".
    private fun showHandItOnDialog(
        teamId: Long,
        folderId: Long,
        eligibleMembers: List<com.newsblur.team.TeamMember>,
    ) {
        val labels = eligibleMembers.map { it.username }.toTypedArray()
        MaterialAlertDialogBuilder(context)
            .setTitle(R.string.team_schedule_hand_it_on_title)
            .setItems(labels) { _, which ->
                val target = eligibleMembers[which]
                context.lifecycleScope.launch {
                    val answer = context.teamApi.send(com.newsblur.team.TeamScheduleRequests.turnRotation(teamId, folderId, target.userId))
                    if (answer.ok) {
                        FeedUtils.triggerSync(context)
                    }
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // StoryViewAdapter.kt: compact bell + reach count (e.g. 2/2) on the right side of the F4 quiet status bar.
    // Returns the resolved BannerLine (when cached/loaded) so the `?` explainer can display its full text.
    private fun bindTeamNotifyIndicator(
        vh: TeamBannerViewHolder,
        notify: TeamBanners.Notify?,
        colors: AiClassifierPalette.Colors,
    ): TeamRuleEditor.BannerLine? {
        if (notify == null) {
            vh.notifyBtn.visibility = View.GONE
            return null
        }
        val kept = TeamNotifySummary.summary(notify.teamId, userId, context.lifecycleScope) { request -> context.teamApi.send(request) }
        val listing = kept?.listing
        if (listing == null) {
            vh.notifyBtn.visibility = View.VISIBLE
            vh.notifyIcon.setImageResource(R.drawable.ic_notifications)
            vh.notifyIcon.imageTintList = ColorStateList.valueOf(colors.textSecondary)
            vh.notifyCount.visibility = View.GONE
            vh.notifyBtn.contentDescription = context.getString(R.string.team_banner_notify_description)
            vh.notifyBtn.setOnClickListener {
                TeamDialogActivity.openNotifications(context, notify.folderId, null)
            }
            return null
        }
        val team = team
        val words = TeamNotifyRules.PlaceWords(context.getString(R.string.team_notify_a_site), context.getString(R.string.team_notify_top_folder))
        val names: (List<Long>) -> List<String> = { ids -> ids.mapNotNull { id -> team?.member(id)?.username } }
        val line = TeamRuleEditor.bannerLine(listing, kept.checkup, notify.folderIds, notify.title, words, names, TeamNotifyViews.formats(context))

        vh.notifyBtn.visibility = View.VISIBLE
        vh.notifyIcon.setImageResource(if (line.sends) R.drawable.ic_notifications else R.drawable.ic_team_notify_off)
        val tintColor =
            when {
                line.failing -> colors.pausedText
                line.sends -> colors.scopeActive
                else -> colors.textSecondary
            }
        vh.notifyIcon.imageTintList = ColorStateList.valueOf(tintColor)

        val compact = line.compactReach
        if (compact != null) {
            vh.notifyCount.text = context.getString(R.string.team_banner_notify_reach_compact, compact.first, compact.second)
            vh.notifyCount.setTextColor(if (line.failing) colors.pausedText else colors.textSecondary)
            vh.notifyCount.visibility = View.VISIBLE
        } else if (line.sends) {
            vh.notifyCount.text = context.getString(R.string.team_notify_checkup)
            vh.notifyCount.setTextColor(colors.textSecondary)
            vh.notifyCount.visibility = View.VISIBLE
        } else {
            vh.notifyCount.visibility = View.GONE
        }

        val descAction = context.getString(if (line.sends) R.string.team_notify_checkup else R.string.team_banner_set_up)
        vh.notifyBtn.contentDescription =
            if (compact != null) "$descAction ${compact.first}/${compact.second}" else descAction
        vh.notifyBtn.setOnClickListener {
            val ruleId = line.ruleId
            if (line.sends && ruleId != null) {
                TeamDialogActivity.openCheckup(context, ruleId)
            } else {
                TeamDialogActivity.openNotifications(context, notify.folderId, null)
            }
        }
        return line
    }

    // StoryViewAdapter.kt: the team's rules came in, or the team dialog changed one: a team folder's banner on screen
    // draws its line again. Any other list does nothing with it.
    private fun teamNotifyChanged() {
        if (teamBanner?.notify == null) return
        val position = displayItems.indexOfFirst { it is DisplayItem.TeamBanner }
        if (position >= 0) notifyItemChanged(position)
    }

    /** The F4 quiet status bar + conditional alert strip over a team folder's or team site's stories. */
    class TeamBannerViewHolder(
        view: View,
    ) : RecyclerView.ViewHolder(view) {
        val statusBar: View = view.findViewById(R.id.team_banner_status_bar)
        val faces: LinearLayout = view.findViewById(R.id.team_banner_faces)
        val statusText: TextView = view.findViewById(R.id.team_banner_status_text)
        val infoBtn: View = view.findViewById(R.id.team_banner_info_btn)
        val infoGlyph: TextView = view.findViewById(R.id.team_banner_info_glyph)
        val notifyBtn: View = view.findViewById(R.id.team_banner_notify_btn)
        val notifyIcon: ImageView = view.findViewById(R.id.team_banner_notify_icon)
        val notifyCount: TextView = view.findViewById(R.id.team_banner_notify_count)
        val settingsBtn: ImageView = view.findViewById(R.id.team_banner_settings_btn)
        val dividerTop: View = view.findViewById(R.id.team_banner_divider_top)
        val alertStrip: LinearLayout = view.findViewById(R.id.team_banner_alert_strip)
        val dividerBottom: View = view.findViewById(R.id.team_banner_divider_bottom)
    }

    /** The "N new stories" row standing in for NewStoriesPill.kt once it steps aside (ItemSetFragment.java). */
    class NewStoriesRowViewHolder(
        view: View,
    ) : RecyclerView.ViewHolder(view) {
        val label: android.widget.TextView = view.findViewById(R.id.new_stories_row_label)
    }

    /** The "N new stories" row's count, and whether it sits at the top (newest first) or the end of the list. */
    data class NewStoriesRowState(
        val count: Int,
        val atTop: Boolean,
    )

    // StoryViewAdapter.kt reads this while diffing off the main thread.
    @Volatile
    private var newStoriesRow: NewStoriesRowState? = null

    /** What tapping the "N new stories" row does: NewStoriesPill.kt's tap. */
    var onNewStoriesRowClick: Runnable? = null

    /**
     * Shows, updates or removes the "N new stories" row. It isn't a story: it has no story index, so next and
     * previous, mark-read-on-scroll, selection and the story positions all pass over it.
     */
    @Synchronized
    fun setNewStoriesRow(row: NewStoriesRowState?) {
        if (newStoriesRow == row) return
        newStoriesRow = row
        // StoryViewAdapter.kt must not apply a diff calculated without this row; keep the latest batch to resubmit.
        val pending = latestSubmission
        invalidateStoryDiffs()
        val before = displayItems.toList()
        rebuildDisplayItemsFromCurrentStories()
        DiffUtil.calculateDiff(DisplayItemDiffer(before, displayItems.toList()), false).dispatchUpdatesTo(this)
        pending?.let {
            submitStories(it.stories, it.loadId, it.grid, null, it.skipBackfill, it.onCommitted, it.pinnedStoryHashes)
        }
    }

    /**
     * ItemSetFragment.java replaced the list with its newest stories, as if it had just opened: they come in with the
     * opening cascade.
     */
    @Synchronized
    fun restartOpeningCascade() {
        motionSeen.clear()
        motionHasScrolled = false
        motionAwaitingFeedCommit = true
    }

    /** Where the "N new stories" row sits, or -1 without one. */
    @get:Synchronized
    val newStoriesRowPosition: Int
        get() = displayItems.indexOfFirst { it is DisplayItem.NewStoriesRow }

    class FooterViewHolder(
        view: View,
    ) : RecyclerView.ViewHolder(view) {
        val innerView: FrameLayout = view.findViewById(R.id.footer_view_inner)
    }

    override fun onViewRecycled(viewHolder: RecyclerView.ViewHolder) {
        viewHolder.itemView.clearAnimation()
        cancelReturnHighlight(viewHolder)
        if (viewHolder is StoryViewHolder) {
            viewHolder.dismissStoryMenu()
            if (viewHolder.thumbLoader != null) viewHolder.thumbLoader?.cancel = true
            viewHolder.lastThumbView = null
            viewHolder.lastThumbUrl = null
            viewHolder.boundStoryHash = null
            viewHolder.boundReadState = null
            if (viewHolder is StoryTileViewHolder) {
                viewHolder.cardView.imageView?.onImageFailed = null
                viewHolder.cardView.lastImageFailedHash = null
                viewHolder.cardView.readAlpha = 1f
            } else if (viewHolder is StoryMagazineViewHolder) {
                viewHolder.cardView.imageView?.onImageFailed = null
                viewHolder.cardView.lastImageFailedHash = null
                viewHolder.cardView.readAlpha = 1f
            } else if (viewHolder is StoryRowViewHolder) {
                viewHolder.rowViews.canvas.readAlpha = 1f
            }
            viewHolder.readStateAnimator.cancel()
            viewHolder.cancelRowSwipe()
        }
        if (viewHolder is ClusterRowViewHolder) {
            viewHolder.previewLoader?.cancel = true
            viewHolder.readStateAnimator.cancel()
            viewHolder.boundStoryHash = null
            viewHolder.boundReadState = null
            viewHolder.readAlpha = 1f
        }
        if (viewHolder is FooterViewHolder) {
            viewHolder.innerView.removeAllViews()
        }
    }

    private fun bindClusterRow(
        vh: ClusterRowViewHolder,
        item: DisplayItem.ClusterRow,
    ) {
        val clusterStory = item.clusterStory
        val isRead = !ignoreReadStatus && clusterStory.read
        val targetAlpha = rowStyle.readOpacity(isRead)
        val plan =
            planFullBindReadTransition(
                previousStoryHash = vh.boundStoryHash,
                previousReadState = vh.boundReadState,
                incomingStoryHash = clusterStory.storyHash,
                incomingReadState = isRead,
                currentAlpha = vh.readAlpha,
                targetAlpha = targetAlpha,
                animator = vh.readStateAnimator,
            )
        if (vh.boundStoryHash != clusterStory.storyHash) vh.itemView.clearAnimation()
        vh.clusterStory = clusterStory
        vh.readStateAnimator.cancel()

        val theme = prefsRepo.getResolvedTheme(context)
        val palette = StoryClusterThemeStyle.palette(theme)
        val isComfortable = !spacingStyle.isCompactOrTighter
        val feed = feedUtils.getFeed(clusterStory.feedId)
        val rowHeight = UIUtils.dp2px(context, if (isComfortable) 42 else 36)
        val verticalInset = 0

        vh.root.setBackgroundColor(palette.listBackgroundColor)
        vh.root.layoutParams =
            vh.root.layoutParams.apply {
                height = rowHeight
            }
        vh.card.background =
            StoryClusterThemeStyle.roundedBackground(
                palette.listCardColor,
                UIUtils.dp2px(context, if (isComfortable) 8 else 6).toFloat(),
            )
        (vh.card.layoutParams as? ViewGroup.MarginLayoutParams)?.let { params ->
            params.topMargin = verticalInset
            params.bottomMargin = verticalInset
            vh.card.layoutParams = params
        }
        vh.outerBar.setBackgroundColor(UIUtils.decodeColourValue(feed?.faviconColor, Color.GRAY))
        vh.innerBar.setBackgroundColor(UIUtils.decodeColourValue(feed?.faviconFade, Color.LTGRAY))

        vh.sentiment.setImageResource(StoryClusterDisplayDecision.indicatorDrawableRes(clusterStory.score))
        val sentimentSize = if (clusterStory.score == 0) 10 else 12
        vh.sentiment.layoutParams =
            vh.sentiment.layoutParams.apply {
                width = UIUtils.dp2px(context, sentimentSize)
                height = UIUtils.dp2px(context, sentimentSize)
            }

        vh.title.text = titleCache.get(clusterStory.title)
        vh.date.text = StoryUtils.formatRelativeShortDate(context, clusterStory.timestamp)
        vh.title.textSize = textSize * DEFAULT_TEXT_SIZE_STORY_SNIP
        vh.date.textSize = textSize * 10f
        StoryClusterBadgeViewBinder.bind(vh.badge, context, clusterStory.clusterTier, palette, false)

        bindFeedIcon(feed, vh.feedIcon, 16)
        bindClusterPreview(vh, clusterStory.thumbnailUrl ?: clusterThumbnailUrl(clusterStory.storyHash))

        bindClusterReadState(
            vh = vh,
            story = clusterStory,
            animated = plan.animated,
            fromAlpha = plan.fromAlpha,
            durationMs = plan.durationMs,
        )
    }

    private fun bindClusterReadState(
        vh: ClusterRowViewHolder,
        story: Story.ClusterStory,
        animated: Boolean,
        fromAlpha: Float = vh.readAlpha,
        durationMs: Long = StoryReadStateAnimator.DURATION_MS,
    ) {
        val palette = StoryClusterThemeStyle.palette(prefsRepo.getResolvedTheme(context))
        val isRead = !ignoreReadStatus && story.read
        vh.boundStoryHash = story.storyHash
        vh.boundReadState = isRead
        // StoryViewAdapter.kt renders cluster row elements at full unread contrast/opacity and
        // fades the whole cluster card via vh.readAlpha using the unified five-step readOpacity scale.
        vh.title.setTextColor(palette.titleColor)
        vh.date.setTextColor(palette.metaColor)
        vh.title.alpha = 1f
        vh.date.alpha = 1f
        vh.sentiment.imageAlpha = 255
        vh.feedIcon.imageAlpha = 255
        vh.preview.imageAlpha = 255
        vh.outerBar.alpha = 1f
        vh.innerBar.alpha = 1f
        vh.badge.alpha = 1f
        val targetAlpha = rowStyle.readOpacity(isRead)
        vh.readStateAnimator.animateFloat(
            from = fromAlpha,
            to = targetAlpha,
            animated = animated,
            durationMs = durationMs,
        ) { alpha ->
            vh.readAlpha = alpha
        }
    }

    private fun bindClusterPreview(
        vh: ClusterRowViewHolder,
        thumbnailUrl: String?,
    ) {
        vh.previewLoader?.cancel = true
        if (thumbnailUrl.isNullOrBlank()) {
            updateClusterEndAnchors(vh.title, vh.badge, hasPreview = false, previewId = vh.preview.id, dateId = vh.date.id)
            vh.preview.visibility = View.GONE
            vh.preview.setImageDrawable(null)
            vh.previewLoader = null
            return
        }

        updateClusterEndAnchors(vh.title, vh.badge, hasPreview = true, previewId = vh.preview.id, dateId = vh.date.id)
        vh.preview.visibility = View.VISIBLE
        vh.preview.imageAlpha = 255
        vh.preview.setImageDrawable(null)
        vh.previewLoader =
            thumbnailLoader.displayImage(
                thumbnailUrl,
                vh.preview,
                UIUtils.dp2px(context, 48),
                true,
            )
    }

    private fun updateClusterEndAnchors(
        titleView: TextView,
        badgeView: TextView,
        hasPreview: Boolean,
        previewId: Int,
        dateId: Int,
    ) {
        val badgeAnchorId = StoryClusterBadgeViewBinder.endAnchorId(hasPreview, previewId, dateId)
        val badgeParams = badgeView.layoutParams as RelativeLayout.LayoutParams
        badgeParams.addRule(RelativeLayout.START_OF, badgeAnchorId)
        badgeView.layoutParams = badgeParams

        val titleParams = titleView.layoutParams as RelativeLayout.LayoutParams
        titleParams.addRule(RelativeLayout.START_OF, badgeView.id)
        titleView.layoutParams = titleParams
    }

    private fun clusterThumbnailUrl(storyHash: String?): String? {
        if (storyHash.isNullOrBlank()) return null
        if (clusterThumbnailUrls.containsKey(storyHash)) {
            return clusterThumbnailUrls[storyHash]
        }

        return feedUtils.getStoryThumbnailUrl(storyHash).also { clusterThumbnailUrls[storyHash] = it }
    }

    private fun bindFeedIcon(
        feed: com.newsblur.domain.Feed?,
        target: ImageView,
        sizeDp: Int,
    ) {
        if (feed == null) {
            target.visibility = View.GONE
            return
        }

        val customFeedIcon: CustomIcon? = BlurDatabaseHelper.getFeedIcon(feed.feedId)
        if (customFeedIcon != null) {
            val iconSize = UIUtils.dp2px(context, sizeDp)
            val iconBitmap = CustomIconRenderer.renderIcon(context, customFeedIcon, iconSize)
            if (iconBitmap != null) {
                target.setImageBitmap(iconBitmap)
            } else {
                iconLoader.displayImage(feed.faviconUrl, target)
            }
        } else {
            iconLoader.displayImage(feed.faviconUrl, target)
        }
        target.visibility = View.VISIBLE
    }

    private fun subscribedFeedIds(): Set<String> {
        val cached = activeFeedIds
        if (cached != null) {
            return cached
        }

        return feedUtils.getActiveFeedIds().also { activeFeedIds = it }
    }

    private fun isArchiveUser(): Boolean = prefsRepo.getIsArchive() || prefsRepo.getIsPro()

    private fun visibleDisplayItemCount(): Int = displayItems.size

    private fun rebuildStoryDisplayPositions() {
        storyDisplayPositions.clear()
        displayItems.forEachIndexed { displayIndex, item ->
            if (item is DisplayItem.StoryRow) {
                storyDisplayPositions.add(displayIndex)
            }
        }
    }

    private fun rebuildDisplayItemsFromCurrentStories() {
        activeFeedIds = null
        displayItems.clear()
        val relevance = RelevanceLists.peek(fs).takeIf { storyOrder == StoryOrder.RELEVANCE }
        val grouped = withRelevanceHeaders(buildDisplayItems(stories), relevance, relevanceIntroDismissed(relevance))
        displayItems.addAll(
            withTeamBanner(
                withNewStoriesRow(grouped, newStoriesRow),
                teamBanner,
                unackedMustReads = countUnackedMustReads(stories, userId?.toLongOrNull()),
                rankedForTeam = storyOrder == StoryOrder.RELEVANCE,
            ),
        )
        rebuildStoryDisplayPositions()
    }

    fun notifyAllItemsChanged() {
        // StoryViewAdapter.kt must not apply a diff calculated against the row shape this replaces.
        // Keep the latest pending data so an initial layout/preference change cannot drop its first batch.
        val pending = latestSubmission
        invalidateStoryDiffs()
        rebuildDisplayItemsFromCurrentStories()
        applyListGround()
        notifyDataSetChanged()
        pending?.let {
            submitStories(it.stories, it.loadId, it.grid, null, it.skipBackfill, it.onCommitted, it.pinnedStoryHashes)
        }
    }

    private fun backgroundResourceFor(story: Story): Int {
        if (!story.isBriefingSummary) {
            return defaultBackgroundResource()
        }

        return when (prefsRepo.getResolvedTheme(context)) {
            ThemeValue.SEPIA -> R.drawable.sepia_daily_briefing_selector_story_background
            ThemeValue.DARK -> R.drawable.dark_daily_briefing_selector_story_background
            ThemeValue.BLACK -> R.drawable.black_daily_briefing_selector_story_background
            else -> R.drawable.daily_briefing_selector_story_background
        }
    }

    private fun defaultBackgroundResource(): Int =
        when (prefsRepo.getResolvedTheme(context)) {
            ThemeValue.SEPIA -> R.drawable.sepia_selector_story_background
            ThemeValue.DARK -> R.drawable.dark_selector_story_background
            ThemeValue.BLACK -> R.drawable.black_selector_story_background
            else -> R.drawable.selector_story_background
        }

    interface OnStoryClickListener {
        fun onStoryClicked(
            feedSet: FeedSet?,
            storyHash: String?,
        )
    }

    internal sealed interface DisplayItem {
        val stableId: Long
        val read: Boolean

        fun contentMatches(other: DisplayItem): Boolean = read == other.read && presentationMatches(other)
        fun presentationMatches(other: DisplayItem): Boolean

        data class StoryRow(
            val story: Story,
            val storyIndex: Int,
            // StoryViewAdapter.kt: the row's "Read by" pill, which reads the team as well as the story, so a change to
            // the team (a folder's read mode, who gets a site, who is on the team) redraws the rows it changes.
            val teamPill: TeamReadStatus.Pill? = null,
            // StoryViewAdapter.kt: the story's More like this (1) or Less like this (-1) as shown (relevance/RelevanceLists.kt).
            val relevanceVote: Int = 0,
        ) : DisplayItem {
            override val stableId: Long = story.storyHash.hashCode().toLong()
            override val read = story.read
            private val content = StoryRowContent(story)

            override fun presentationMatches(other: DisplayItem): Boolean =
                other is StoryRow && content == other.content && teamPill == other.teamPill && relevanceVote == other.relevanceVote
        }

        /** The lines under a list in relevance order once it has paged to its end (relevance/RelevanceViews.kt). */
        data class RelevanceEnd(
            val lines: List<RelevanceList.EndLine>,
        ) : DisplayItem {
            override val stableId: Long = "relevance-end".hashCode().toLong()
            override val read = false

            override fun presentationMatches(other: DisplayItem): Boolean = other is RelevanceEnd && other.lines == lines
        }

        /** What sits above a list in relevance order: the first run card and the ranking line (relevance/RelevanceViews.kt). */
        data class RelevanceIntro(
            val intro: RelevanceList.Intro,
        ) : DisplayItem {
            override val stableId: Long = "relevance-intro".hashCode().toLong()
            override val read = false

            override fun presentationMatches(other: DisplayItem): Boolean = other is RelevanceIntro && other.intro == intro
        }

        /** A group's header in a list in relevance order (relevance/RelevanceViews.kt). */
        data class RelevanceHeader(
            val group: RelevanceList.Group,
        ) : DisplayItem {
            override val stableId: Long = "relevance-group:${group.tier}".hashCode().toLong()
            override val read = false

            override fun presentationMatches(other: DisplayItem): Boolean = other is RelevanceHeader && other.group == group
        }

        data class ClusterRow(
            val clusterStory: Story.ClusterStory,
            val parentStoryIndex: Int,
            val parentStoryHash: String,
        ) : DisplayItem {
            override val stableId: Long = "$parentStoryHash:${clusterStory.storyHash}".hashCode().toLong()
            override val read = clusterStory.read
            private val content = ClusterRowContent(clusterStory)

            override fun presentationMatches(other: DisplayItem): Boolean =
                other is ClusterRow && content == other.content
        }

        /** "N new stories": NewStoriesPill.kt's stand-in at the list's edge once the pill steps aside. */
        data class NewStoriesRow(
            val count: Int,
        ) : DisplayItem {
            override val stableId: Long = "new-stories-row".hashCode().toLong()
            override val read = false

            override fun presentationMatches(other: DisplayItem): Boolean = other is NewStoriesRow && other.count == count
        }

        /** The banner over a team folder's or team site's stories (TeamBanners.kt), the list's first row. */
        data class TeamBanner(
            val content: TeamBanners.Content,
            val unackedMustReads: Int = 0,
            val rankedForTeam: Boolean = false,
        ) : DisplayItem {
            override val stableId: Long = "team-banner".hashCode().toLong()
            override val read = false

            override fun presentationMatches(other: DisplayItem): Boolean =
                other is TeamBanner &&
                    other.content == content &&
                    other.unackedMustReads == unackedMustReads &&
                    other.rankedForTeam == rankedForTeam
        }
    }

    internal object ReadStatePayload

    /** Rebinds only an Index row's numeral, when the stories before it have changed. */
    internal object RowNumberPayload

    companion object {
        const val VIEW_TYPE_STORY_TILE: Int = 1
        const val VIEW_TYPE_STORY_ROW: Int = 2
        const val VIEW_TYPE_FOOTER: Int = 3
        const val VIEW_TYPE_CLUSTER_ROW: Int = 4
        const val VIEW_TYPE_NEW_STORIES_ROW: Int = 6
        const val VIEW_TYPE_STORY_MAGAZINE: Int = 7
        const val VIEW_TYPE_TEAM_BANNER: Int = 8
        const val VIEW_TYPE_RELEVANCE_HEADER: Int = 9
        const val VIEW_TYPE_RELEVANCE_END: Int = 10
        const val VIEW_TYPE_RELEVANCE_INTRO: Int = 11
        private const val TEAM_PILL_READ_ALPHA = 0.75f

        /**
         * In relevance order, a header before each group's first story (RelevanceList.groups), and one for a collapsed
         * group with unread stories once paging has passed it. Rows keep the server's order, so each group's stories
         * follow its header; a row whose group isn't known yet (a story loaded before the list was in relevance order)
         * goes after them. Once the list has paged to its end, its end lines follow. list is null for a list in another
         * order.
         */
        private fun withRelevanceHeaders(
            items: List<DisplayItem>,
            list: RelevanceList?,
            introDismissed: Boolean,
        ): List<DisplayItem> {
            if (list == null) return items
            val rows = items.filterIsInstance<DisplayItem.StoryRow>()
            val shown = rows.map { RelevanceList.Shown(it.story.storyHash, it.story.read) }
            val groups = list.groups(shown)
            val end = list.endLines(shown)
            val intro = list.intro(shown, introDismissed)
            val byTier = linkedMapOf<Int?, MutableList<DisplayItem>>()
            var tier: Int? = null
            for (item in items) {
                if (item is DisplayItem.StoryRow) tier = list.tierOf(item.story.storyHash)
                byTier.getOrPut(tier) { mutableListOf() }.add(item)
            }
            return buildList {
                // StoryViewAdapter.kt: the first run card and the ranking line sit above the groups, once a page is in.
                if (!intro.empty && (groups.isNotEmpty() || rows.isNotEmpty())) add(DisplayItem.RelevanceIntro(intro))
                for (group in groups) {
                    add(DisplayItem.RelevanceHeader(group))
                    byTier.remove(group.tier)?.let { addAll(it) }
                }
                byTier.values.forEach { addAll(it) }
                if (end.isNotEmpty()) add(DisplayItem.RelevanceEnd(end))
            }
        }

        private fun countUnackedMustReads(
            list: List<Story>,
            viewerId: Long?,
        ): Int {
            if (viewerId == null) return 0
            return list.count { st ->
                val mr = com.newsblur.team.TeamStoryState.fromJsonString(st.teamStoryJson)?.mustRead
                mr != null && mr.acks.none { it.userId == viewerId }
            }
        }

        // StoryViewAdapter.kt puts a team folder's or team site's banner above everything else in its list.
        private fun withTeamBanner(
            items: List<DisplayItem>,
            banner: TeamBanners.Content?,
            unackedMustReads: Int = 0,
            rankedForTeam: Boolean = false,
        ): List<DisplayItem> {
            if (banner == null || items.isEmpty()) return items
            return listOf<DisplayItem>(DisplayItem.TeamBanner(banner, unackedMustReads, rankedForTeam)) + items
        }

        // StoryViewAdapter.kt puts the "N new stories" row first in a newest-first list and last in an oldest-first one.
        private fun withNewStoriesRow(
            items: List<DisplayItem>,
            row: NewStoriesRowState?,
        ): List<DisplayItem> {
            if (row == null || row.count <= 0 || items.isEmpty()) return items
            return items.toMutableList().apply {
                if (row.atTop) add(0, DisplayItem.NewStoriesRow(row.count)) else add(DisplayItem.NewStoriesRow(row.count))
            }
        }

        private const val DEFAULT_TEXT_SIZE_STORY_SNIP = 13f
    }
}

// StoryViewAdapter.kt collects distinct uncached feed IDs only for mixed-feed Terminal row lists.
internal fun uncachedTerminalFeedIds(
    listStyle: StoryListStyle,
    singleFeed: Boolean,
    layout: StoryRowLayout,
    stories: List<Story>,
    cachedFeedIds: Set<String>,
): Set<String> {
    if (listStyle != StoryListStyle.LIST || singleFeed || layout != StoryRowLayout.TERMINAL) return emptySet()
    val missing = LinkedHashSet<String>()
    for (story in stories) {
        if (story.isBriefingSummary) continue
        val feedId = story.feedId
        if (!feedId.isNullOrEmpty() && feedId !in cachedFeedIds) {
            missing.add(feedId)
        }
    }
    return missing
}
