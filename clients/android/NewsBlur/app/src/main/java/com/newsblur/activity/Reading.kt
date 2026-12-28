package com.newsblur.activity

import android.content.ComponentCallbacks2
import android.content.Intent
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.Gravity
import android.view.KeyEvent
import android.view.MenuItem
import android.view.MotionEvent
import android.view.VelocityTracker
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup
import android.view.animation.DecelerateInterpolator
import android.widget.FrameLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.activity.BackEventCompat
import androidx.activity.OnBackPressedCallback
import androidx.coordinatorlayout.widget.CoordinatorLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.doOnPreDraw
import androidx.fragment.app.FragmentManager
import androidx.fragment.app.commit
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.viewpager.widget.ViewPager
import androidx.viewpager.widget.ViewPager.OnPageChangeListener
import com.google.android.material.appbar.AppBarLayout
import com.google.android.material.progressindicator.CircularProgressIndicator
import com.google.android.material.snackbar.Snackbar
import com.newsblur.BuildConfig
import com.newsblur.R
import com.newsblur.database.ReadingAdapter
import com.newsblur.databinding.ActivityReadingBinding
import com.newsblur.delegate.ReaderStyleButton
import com.newsblur.design.ListenPalette
import com.newsblur.di.IconLoader
import com.newsblur.domain.Story
import com.newsblur.listen.ListenEvent
import com.newsblur.listen.ListenPhase
import com.newsblur.listen.ListenUiState
import com.newsblur.fragment.ReadingItemFragment
import com.newsblur.fragment.ReadingItemFragment.Companion.VERTICAL_SCROLL_DISTANCE_DP
import com.newsblur.fragment.ReadingPagerFragment
import com.newsblur.keyboard.KeyboardEvent
import com.newsblur.keyboard.KeyboardListener
import com.newsblur.keyboard.KeyboardManager
import com.newsblur.preference.ListenPreferences
import com.newsblur.service.NbSyncManager.UPDATE_REBUILD
import com.newsblur.service.NbSyncManager.UPDATE_STATUS
import com.newsblur.service.NbSyncManager.UPDATE_STORY
import com.newsblur.util.AppConstants
import com.newsblur.util.CursorFilters
import com.newsblur.util.DefaultFeedView
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.FeedSet
import com.newsblur.util.FeedUtils
import com.newsblur.util.ImageLoader
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.PendingTransitionUtils
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReadTimeTracker
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.ReaderAppearanceScope
import com.newsblur.util.ReaderTargetLoader
import com.newsblur.util.StateFilter
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryOrder
import com.newsblur.util.StorySplitView
import com.newsblur.util.UIUtils
import com.newsblur.util.ViewUtils
import com.newsblur.util.VolumeKeyNavigation
import com.newsblur.util.WebViewPrewarm
import com.newsblur.util.executeAsyncTask
import com.newsblur.view.ReaderToastCardView
import com.newsblur.view.ReadingScrollView.ScrollChangeListener
import com.newsblur.view.readerUsesSystemBackGesture
import com.newsblur.viewModel.ReadingViewModel
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.lang.ref.WeakReference
import javax.inject.Inject
import kotlin.math.abs

internal enum class OverlayRightAction {
    NEXT_UNREAD,
    ANIMATE_TO_FEED_LIST,
    RETURN_TO_MAIN,
    FINISH_READING,
}

internal fun resolveOverlayRightAction(
    unreadCount: Int,
    isTaskRoot: Boolean,
    hasReadingLaunchParent: Boolean,
): OverlayRightAction =
    if (unreadCount > 0) {
        OverlayRightAction.NEXT_UNREAD
    } else if (hasReadingLaunchParent) {
        OverlayRightAction.ANIMATE_TO_FEED_LIST
    } else if (isTaskRoot) {
        OverlayRightAction.RETURN_TO_MAIN
    } else {
        OverlayRightAction.FINISH_READING
    }

internal data class ReadingConfigChangeRestore(
    val storyHash: String,
    val scrollPosRel: Float,
    val story: Story? = null,
)

internal data class ReadingPagerTargetRestoreState(
    val storyHash: String?,
    val restoredCurrentStory: Story?,
    val isRestoringState: Boolean,
)

internal enum class ReaderWebViewReleaseScope {
    NONE,
    BACKGROUND_ONLY,
    ALL,
}

internal fun readerWebViewReleaseScopeForTrim(
    level: Int,
    isChangingConfigurations: Boolean,
): ReaderWebViewReleaseScope =
    when {
        isChangingConfigurations -> ReaderWebViewReleaseScope.NONE
        level >= ComponentCallbacks2.TRIM_MEMORY_MODERATE -> ReaderWebViewReleaseScope.ALL
        level >= ComponentCallbacks2.TRIM_MEMORY_UI_HIDDEN -> ReaderWebViewReleaseScope.BACKGROUND_ONLY
        else -> ReaderWebViewReleaseScope.NONE
    }

internal fun createReadingConfigChangeRestore(
    storyHash: String?,
    scrollPosRel: Float?,
    story: Story? = null,
): ReadingConfigChangeRestore? =
    storyHash?.let { hash ->
        ReadingConfigChangeRestore(
            storyHash = hash,
            scrollPosRel = scrollPosRel ?: 0f,
            story = story?.takeIf { currentStory -> currentStory.storyHash == hash }?.copyForBundle(),
        )
    }

internal fun createReadingConfigChangeRestore(
    visibleStory: Story?,
    pagerStory: Story?,
    fallbackStoryHash: String?,
    scrollPosRel: Float?,
    recentlyMarkedStory: Story? = null,
): ReadingConfigChangeRestore? {
    val story = visibleStory?.let { visible ->
        recentlyMarkedStory?.takeIf { it.storyHash == visible.storyHash } ?: visible
    } ?: recentlyMarkedStory ?: pagerStory
    return createReadingConfigChangeRestore(
        storyHash = story?.storyHash ?: fallbackStoryHash,
        scrollPosRel = scrollPosRel,
        story = story,
    )
}

internal fun readingStateAfterPagerTargetFound(restoredCurrentStory: Story?): ReadingPagerTargetRestoreState =
    ReadingPagerTargetRestoreState(
        storyHash = null,
        restoredCurrentStory = restoredCurrentStory,
        isRestoringState = false,
    )

internal fun mergeRestoredStoryIntoStories(
    stories: List<Story>,
    targetStoryHash: String?,
    restoredStory: Story?,
    storyOrder: StoryOrder,
): List<Story> {
    if (targetStoryHash.isNullOrBlank()) return stories
    val restoreStory = restoredStory?.takeIf { it.storyHash == targetStoryHash } ?: return stories
    if (stories.any { it.storyHash == targetStoryHash }) return stories

    val mergedStories = stories.toMutableList()
    val insertIndex =
        mergedStories
            .indexOfFirst { existingStory ->
                shouldInsertRestoredStoryBefore(restoreStory, existingStory, storyOrder)
            }.let {
                if (it >= 0) it else mergedStories.size
            }
    mergedStories.add(insertIndex, restoreStory)
    return mergedStories
}

private fun shouldInsertRestoredStoryBefore(
    restoredStory: Story,
    existingStory: Story,
    storyOrder: StoryOrder,
): Boolean {
    val restoredHash = restoredStory.storyHash.orEmpty()
    val existingHash = existingStory.storyHash.orEmpty()

    return if (storyOrder == StoryOrder.NEWEST) {
        restoredStory.timestamp > existingStory.timestamp ||
            (restoredStory.timestamp == existingStory.timestamp && restoredHash > existingHash)
    } else {
        restoredStory.timestamp < existingStory.timestamp ||
            (restoredStory.timestamp == existingStory.timestamp && restoredHash < existingHash)
    }
}

/**
 * Reading.kt works in story positions. ReadingAdapter.kt mirrors ViewPager's pages in right-to-left
 * layouts (ReadingPageOrder.kt), so the pager's current item is always read and set through it.
 */
private val ViewPager.currentStoryPosition: Int
    get() = (adapter as? ReadingAdapter)?.storyPositionForPage(currentItem) ?: currentItem

private fun ViewPager.showStoryPosition(
    position: Int,
    smoothScroll: Boolean,
) {
    setCurrentItem((adapter as? ReadingAdapter)?.pageForStoryPosition(position) ?: position, smoothScroll)
}

@AndroidEntryPoint
abstract class Reading :
    NbActivity(),
    ScrollChangeListener,
    KeyboardListener {
    @Inject
    lateinit var feedUtils: FeedUtils

    @Inject
    lateinit var readerTargetLoader: ReaderTargetLoader

    @Inject
    lateinit var listenPreferences: ListenPreferences

    @Inject
    @IconLoader
    lateinit var iconLoader: ImageLoader

    @JvmField
    var fs: FeedSet? = null

    // Activities navigate to a particular story by hash.
    // We can find it once we have the cursor.
    private var storyHash: String? = null
    private var targetStoryLoad: Job? = null

    private var pager: ViewPager? = null
    private var readingAdapter: ReadingAdapter? = null
    private var stopLoading = false

    // A reader opening in a tablet split's reader pane starts under a plain cover in the pane's
    // background color. The system slides this window up into the pane, which nothing here can turn
    // off, and a plain surface shows no motion. The cover fades away once that slide is over and
    // the first story has painted.
    private var fadeInSplitReader = false
    private var splitReaderEntered = false
    private var splitReaderStoryPainted = false
    private var splitReaderCover: View? = null

    // Parked by a feed switch in the story list beside it (park): showing the empty pane's look and
    // leaving the old feed alone until the next story tapped replaces this reader.
    protected var parked = false
    private var placeholderLook: View? = null
    private var unreadSearchActive = false
    private var navigationIntentGeneration = 0L
    private var restoredStoryScrollPosRel = 0f
    private var pendingConfigChangeRestore: ReadingConfigChangeRestore? = null
    private var restoredCurrentStory: Story? = null
    private var recentlyMarkedStory: Story? = null

    // mark story as read behavior
    private var markStoryReadJob: Job? = null
    private var pendingDwellStory: Story? = null
    private lateinit var markStoryReadBehavior: MarkStoryReadBehavior
    private val readTimeTracker = ReadTimeTracker()
    private var readTimeTickJob: Job? = null

    // unread count for the circular progress overlay. set to nonzero to activate the progress indicator overlay
    private var startingUnreadCount = 0
    private var isShowingUnreadToast = false

    // enabling multi window mode from recent apps on the device
    // creates a different activity lifecycle compared to a device rotation
    // resulting in onPause being called when the app is actually on the screen.
    // calling onPause sets stopLoading as true and content wouldn't be loaded.
    // track the multi window mode config change and skip stopLoading in first onPause call.
    // refactor stopLoading mechanism as a cancellation signal tied to the view lifecycle.
    private var isMultiWindowModeHack = false

    private val pageHistory = mutableListOf<Story>()
    private val keyboardManager = KeyboardManager()

    private lateinit var volumeKeyNavigation: VolumeKeyNavigation
    private lateinit var intelState: StateFilter
    private lateinit var binding: ActivityReadingBinding
    private lateinit var readingViewModel: ReadingViewModel
    private lateinit var traverseBar: ReadingTraverseBar
    private var endControls: ReaderEndControls? = null
    private var overlaysSuppressed = false

    private var lastBatchFirstUnreadIndex: Int = -1
    private var storyCounts: Int? = null
    private var interactiveBackSurface: View? = null
    private var suppressNextExitTransition = false
    private var allowImmediateFinish = false
    private var predictiveBackInProgress = false
    private var waitingForPreparedEntrance = false
    private var waitingForInitialArticle = false
    private var preparedEntranceTimeout: Runnable? = null
    private var preparedEntranceLoading: ReaderToastCardView? = null
    private var listenMiniPlayerInsetPx = 0
    private var preparedEntranceStartedAt = 0L
    private var preparedPageNavigation: PreparedReaderNavigation? = null
    private var readerPageSnapshot: ReaderPageSnapshot? = null
    private var preparedPageStartedAt = 0L
    private var readerIsPaused = true
    private var toolbarVisibleFraction = 1f
    private var traversalRevealFraction = 0f
    private var pagerDragStartItem: Int? = null
    private var preparedVisibleStory: Story? = null
    private var preparedVisibleScrollPosition: Float? = null

    // Guard against marking stories read during activity recreation (e.g., rotation).
    // When the activity is recreated, ViewPager state restoration can fire onPageSelected
    // before the pager is properly positioned, which would incorrectly mark stories as read.
    private var isRestoringState = false

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
    }

    override fun onCreate(savedInstanceBundle: Bundle?) {
        super.onCreate(savedInstanceBundle)
        // Reading.kt's prepared entrance slides the reader over its story list, which is
        // already visible beside the reader in a tablet split (StorySplitView.kt).
        waitingForPreparedEntrance = savedInstanceBundle == null && !isTaskRoot && !StorySplitView.isInSplit(this)
        waitingForInitialArticle = waitingForPreparedEntrance
        fadeInSplitReader = savedInstanceBundle == null && StorySplitView.isInSplit(this)
        // A rotation recreates a parked reader (park), which stays parked.
        parked = savedInstanceBundle?.getBoolean(BUNDLE_PARKED, false) == true
        if (parked) stopLoading = true
        if (waitingForPreparedEntrance) {
            PendingTransitionUtils.overrideNoEnterTransition(this)
        } else {
            PendingTransitionUtils.overrideEnterTransition(this)
        }
        window.setBackgroundDrawableResource(android.R.color.transparent)
        readingViewModel = ViewModelProvider(this)[ReadingViewModel::class.java]
        binding = ActivityReadingBinding.inflate(layoutInflater)
        applyView(binding)
        if (waitingForPreparedEntrance) {
            // Reading.kt enters with the native title; ReadingItemFragment.kt fades in the article separately.
            preparedEntranceStartedAt = SystemClock.uptimeMillis()
            prepareReaderSurface(binding.root)
            binding.root.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
            val timeout = Runnable { showPreparedEntranceLoading() }
            preparedEntranceTimeout = timeout
            interactiveBackSurface().postDelayed(timeout, 1000L)
        }

        try {
            fs = intent.getSerializableExtra(EXTRA_FEEDSET) as FeedSet?
        } catch (re: RuntimeException) {
            // in the wild, the notification system likes to pass us an Intent that has missing or very stale
            // Serializable extras.
            com.newsblur.util.Log
                .e(this, "failed to unfreeze required extras", re)
            finish()
            return
        }

        if (fs == null) {
            com.newsblur.util.Log
                .w(this.javaClass.name, "reading view had no FeedSet")
            finish()
            return
        }

        if (!parked) {
            updateActiveAppearanceScope()
        }

        if (savedInstanceBundle != null && savedInstanceBundle.containsKey(BUNDLE_STARTING_UNREAD)) {
            startingUnreadCount = savedInstanceBundle.getInt(BUNDLE_STARTING_UNREAD)
        }
        if (savedInstanceBundle != null && savedInstanceBundle.containsKey(BUNDLE_CURRENT_SCROLL_POS_REL)) {
            restoredStoryScrollPosRel = savedInstanceBundle.getFloat(BUNDLE_CURRENT_SCROLL_POS_REL)
        }
        if (savedInstanceBundle != null) {
            restoredCurrentStory = savedInstanceBundle.getSerializable(BUNDLE_CURRENT_STORY) as? Story
        }

        // Only use the storyHash the first time the activity is loaded. Ignore when
        // recreated due to rotation etc.
        storyHash =
            if (savedInstanceBundle == null) {
                intent.getStringExtra(EXTRA_STORY_HASH)
            } else {
                isRestoringState = true
                savedInstanceBundle.getString(EXTRA_STORY_HASH)
            }

        intelState = prefsRepo.getStateFilter()
        volumeKeyNavigation = prefsRepo.getVolumeKeyNavigation()
        markStoryReadBehavior = prefsRepo.getMarkStoryReadBehavior(fs)
        logReaderRestore(
            "onCreate saved=${savedInstanceBundle != null} storyHash=$storyHash " +
                "restored=${storyDebug(restoredCurrentStory)} mark=$markStoryReadBehavior " +
                "loadNext=${prefsRepo.loadNextOnMarkRead()} fs=${feedSetDebug()}",
        )

        toolbarVisibleFraction = if (savedInstanceBundle?.getBoolean(EXTRA_TOOLBAR_HIDDEN)
            ?: intent.getBooleanExtra(EXTRA_TOOLBAR_HIDDEN, false)) 0f else 1f
        setupViews()
        StorySplitView.trackSplit(this) {
            updateReaderFullscreenButton()
            if (!parked && StorySplitView.isInSplit(this)) {
                ItemsList.peekReadingLaunchParent(taskId)?.followReadingStory(currentReadingStory()?.storyHash)
            }
        }
        setupListeners()
        setupObservers()
        setupOnBackPressed()
        if (parked) fadeToPlaceholder(0L)
        if (fadeInSplitReader) {
            splitReaderCover = addPlaceholderLook(withLogo = false)
            // onEnterAnimationComplete can come late behind a busy main thread, so the slide also
            // counts as over a moment after this window's first frame.
            binding.root.doOnPreDraw { binding.root.postDelayed({ onSplitReaderEntered() }, SPLIT_READER_SLIDE_MS) }
            // A story that never paints (offline, a failed load) still shows its page.
            binding.root.postDelayed({ revealSplitReader() }, SPLIT_READER_FADE_TIMEOUT_MS)
        }
        loadActiveStories(true)
    }

    override fun onSaveInstanceState(savedInstanceState: Bundle) {
        super.onSaveInstanceState(savedInstanceState)
        savedInstanceState.putBoolean(BUNDLE_PARKED, parked)
        savedInstanceState.putBoolean(EXTRA_TOOLBAR_HIDDEN, toolbarVisibleFraction == 0f)
        val activeStory = activeReadingStory()
        val pagerStory = pagerReadingStory()
        logReaderRestore(
            "onSave storyHash=$storyHash active=${storyDebug(activeStory)} pager=${storyDebug(pagerStory)} " +
                "pagerIndex=${pager?.currentStoryPosition ?: -1} count=${readingAdapter?.count ?: -1}",
        )
        val currentStoryForSave = currentReadingStory()
        if (storyHash != null) {
            savedInstanceState.putString(EXTRA_STORY_HASH, storyHash)
        } else if (currentStoryForSave != null) {
            savedInstanceState.putString(EXTRA_STORY_HASH, currentStoryForSave.storyHash)
        }

        if (startingUnreadCount != 0) {
            savedInstanceState.putInt(BUNDLE_STARTING_UNREAD, startingUnreadCount)
        }
        (preparedVisibleScrollPosition ?: readingFragment?.currentScrollPosRel())
            ?.takeIf { it > 0f }
            ?.let { savedInstanceState.putFloat(BUNDLE_CURRENT_SCROLL_POS_REL, it) }
        currentStoryForSave
            ?.copyForBundle()
            ?.let { savedInstanceState.putSerializable(BUNDLE_CURRENT_STORY, it) }
    }

    override fun onResume() {
        super.onResume()
        readerIsPaused = false
        latestReaderRef = WeakReference(this)
        // A parked reader leaves the reading session, which now belongs to another feed, alone.
        if (parked) return
        updateActiveAppearanceScope()
        // Reading.kt reapplies preferences after returning from Settings, preserving video suppression.
        endControls?.update()
        updateToolbarListenButton()
        setOverlayAlpha(toolbarVisibleFraction)
        if (syncServiceState.isHousekeepingRunning()) finish()
        // this view shows stories, it is not safe to perform cleanup
        stopLoading = false
        // this is not strictly necessary, since our first refresh with the fs will swap in
        // the correct session, but that can be delayed by sync backup, so we try here to
        // reduce UI lag, or in case somehow we got redisplayed in a zero-story state
        feedUtils.prepareReadingSession(fs, false)
        keyboardManager.addListener(this)
        resumeCurrentStoryReadTimeTracking()
        updateBackSwipeGestureExclusion()
        preparedPageNavigation?.resume()
        if (waitingForPreparedEntrance || preparedPageNavigation?.isPreparing == true) schedulePreparedLoading()
        if (waitingForPreparedEntrance) {
            pager?.currentStoryPosition?.let { readingAdapter?.getStory(it)?.storyHash }?.let(::onReaderPageNativeReady)
        }
        pager?.currentStoryPosition?.let { position ->
            if (readingAdapter?.getExistingItem(position)?.isArticleVisible() == true) {
                readingAdapter?.getStory(position)?.storyHash?.let(::onReaderArticleVisible)
            }
        }
        resumeStoryDwell()
    }

    override fun onPause() {
        cancelStoryDwell()
        cancelUnreadSearch()
        readerIsPaused = true
        if (isFinishing) {
            preparedPageNavigation?.cancel(releaseSnapshot = false)
            readerPageSnapshot?.freezeForExit()
        } else {
            preparedPageNavigation?.pause()
        }
        clearPreparedLoading()
        if (!isFinishing) {
            resetInteractiveReaderBackSwipe(cancelAnimation = true)
        }
        flushAndStopReadTimeTracking()
        super.onPause()
        keyboardManager.removeListener()
        if (isMultiWindowModeHack) {
            isMultiWindowModeHack = false
        } else {
            stopLoading = true
        }
    }

    override fun onStop() {
        if (!isChangingConfigurations) {
            val activeHash = if (preparedPageNavigation?.isActive == true) {
                pagerReadingStory()?.storyHash
            } else {
                currentReadingStory()?.storyHash
            }
            readingAdapter?.releaseBackgroundWebViews(activeHash)
        }
        super.onStop()
    }

    override fun onDestroy() {
        if (::traverseBar.isInitialized) traverseBar.close()
        endControls?.close()
        endControls = null
        if (latestReaderRef.get() === this) latestReaderRef.clear()
        cancelStoryDwell(clearStory = true)
        preparedPageNavigation?.cancel()
        readerPageSnapshot = null
        clearPreparedLoading()
        super.onDestroy()
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        val releaseScope = readerWebViewReleaseScopeForTrim(level, isChangingConfigurations)
        logReaderRestore(
            "onTrimMemory level=$level scope=$releaseScope changing=$isChangingConfigurations " +
                "active=${storyDebug(activeReadingStory())} pager=${storyDebug(pagerReadingStory())} " +
                "pagerIndex=${pager?.currentStoryPosition ?: -1} count=${readingAdapter?.count ?: -1}",
        )
        when (releaseScope) {
            ReaderWebViewReleaseScope.BACKGROUND_ONLY ->
                readingAdapter?.releaseBackgroundWebViews(currentReadingStory()?.storyHash)

            ReaderWebViewReleaseScope.ALL ->
                readingAdapter?.releaseBackgroundWebViews()

            ReaderWebViewReleaseScope.NONE -> Unit
        }
    }

    override fun onMultiWindowModeChanged(
        isInMultiWindowMode: Boolean,
        newConfig: Configuration,
    ) {
        super.onMultiWindowModeChanged(isInMultiWindowMode, newConfig)
        isMultiWindowModeHack = isInMultiWindowMode
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        // TabletPaneDivider.kt changes only bounds; keep the current WebView and scroll position.
        if (StorySplitView.isResizingPanes(this)) {
            super.onConfigurationChanged(newConfig)
            updateReaderFullscreenButton()
            return
        }
        cancelStoryDwell(clearStory = true)
        pendingConfigChangeRestore = captureReadingConfigChangeRestore()
        logReaderRestore(
            "onConfigurationChanged captured=${restoreDebug(pendingConfigChangeRestore)} " +
                "active=${storyDebug(activeReadingStory())} pager=${storyDebug(pagerReadingStory())} " +
                "priorStoryHash=$storyHash",
        )
        pendingConfigChangeRestore?.let { restore ->
            storyHash = restore.storyHash
            restoredStoryScrollPosRel = restore.scrollPosRel
            restoredCurrentStory = restore.story
            isRestoringState = true
        }

        super.onConfigurationChanged(newConfig)
        // StorySplitView.kt may keep the same expanded pair while the window gets narrower.
        updateReaderFullscreenButton()
        restoreReadingAfterConfigurationChange()
    }

    private fun updateReaderFullscreenButton() {
        val button = binding.includeToolbar.toolbarFullscreenButton
        button.visibility = if (!parked && StorySplitView.canToggleReaderFullscreen(this)) View.VISIBLE else View.GONE
        val fullscreen = StorySplitView.isReaderFullscreen(this)
        button.setImageResource(if (fullscreen) R.drawable.ic_reader_fullscreen_exit else R.drawable.ic_reader_fullscreen)
        button.contentDescription = getString(if (fullscreen) R.string.reader_exit_fullscreen else R.string.reader_enter_fullscreen)
        button.tooltipText = button.contentDescription
    }

    private fun setupViews() {
        // Reading.kt uses native nested scrolling so the page follows the toolbar without WebView relayout.
        val appBar = binding.includeToolbar.root
        // Reading.kt establishes a scroll range before the initial hidden state is laid out.
        // UIUtils.java supplies feed metadata asynchronously and must not own these flags.
        binding.includeToolbar.toolbar.apply {
            layoutParams = (layoutParams as AppBarLayout.LayoutParams).apply {
                scrollFlags = AppBarLayout.LayoutParams.SCROLL_FLAG_SCROLL or
                    AppBarLayout.LayoutParams.SCROLL_FLAG_ENTER_ALWAYS or
                    AppBarLayout.LayoutParams.SCROLL_FLAG_SNAP
            }
        }
        appBar.addOnOffsetChangedListener(
            AppBarLayout.OnOffsetChangedListener { bar, offset ->
                val visibleFraction = 1f - (-offset.toFloat() / bar.totalScrollRange.coerceAtLeast(1))
                toolbarVisibleFraction = visibleFraction.coerceIn(0f, 1f)
                setOverlayAlpha(toolbarVisibleFraction)
            },
        )
        ((appBar.layoutParams as CoordinatorLayout.LayoutParams).behavior as? com.newsblur.view.ReaderToolbarBehavior)
            ?.onReaderScroll = ::onReaderScroll

        if (toolbarVisibleFraction == 0f) appBar.setExpanded(false, false)

        findViewById<View>(R.id.toolbar_settings_button)?.setOnClickListener { openStorySettingsMenu(it) }
        // Reading.kt: the app bar's Style button restyles the open story; the story menu's Style row does the same.
        ReaderStyleButton.bind(binding.includeToolbar.toolbarStyleButton, this, ReaderAppearanceArea.DETAIL)
        binding.includeToolbar.toolbarFullscreenButton.setOnClickListener {
            if (StorySplitView.setReaderFullscreen(this, !prefsRepo.isReaderFullscreenEnabled())) {
                updateReaderFullscreenButton()
            }
        }
        updateReaderFullscreenButton()
        // The toolbar's Listen action does what the story's own Listen button does (ReadingItemFragment.kt).
        binding.includeToolbar.toolbarListenButton.setOnClickListener { readingFragment?.listenToStory() }
        updateToolbarListenButton()

        traverseBar = ReadingTraverseBar(this, binding, prefsRepo.getSelectedTheme())
        traverseBar.setup()
        endControls = ReaderEndControls(
            binding.contentBottomOverlay,
            { if (parked) null else readingFragment?.traversalControlsSlot() },
            { setOverlayAlpha(toolbarVisibleFraction) },
        )
        endControls?.start()

        ViewUtils.setViewElevation(binding.readingOverlayLeftGroup, OVERLAY_ELEVATION_DP)
        ViewUtils.setViewElevation(binding.readingOverlayRightGroup, OVERLAY_ELEVATION_DP)

        // this likes to default to 'on' for some platforms
        enableProgressCircle(binding.readingOverlayProgressLeft, false)
        enableProgressCircle(binding.readingOverlayProgressRight, false)

        supportFragmentManager.findFragmentByTag(ReadingPagerFragment::class.java.name)
            ?: supportFragmentManager.commit {
                add(R.id.content, ReadingPagerFragment.newInstance(), ReadingPagerFragment::class.java.name)
            }

        binding.readingBackSwipeEdge.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            updateBackSwipeGestureExclusion()
        }
        updateBackSwipeGestureExclusion()
    }

    private fun captureReadingConfigChangeRestore(): ReadingConfigChangeRestore? {
        val activeStory = activeReadingStory()
        val pagerStory = pagerReadingStory()
        logReaderRestoreMismatch("capture", activeStory, pagerStory)
        return createReadingConfigChangeRestore(
            visibleStory = activeStory,
            pagerStory = pagerStory,
            fallbackStoryHash = storyHash,
            scrollPosRel = readingFragment?.prepareForConfigurationChange(),
            recentlyMarkedStory = recentlyMarkedStory,
        )
    }

    internal val currentStoryFeedId: String?
        get() = currentReadingStory()?.feedId

    internal fun updateActiveAppearanceScope() {
        val feedSet = fs ?: return
        val initial = ReaderAppearanceScope.fromFeedSet(this, feedSet, dbHelper)
        if (initial != null) {
            ReaderAppearance.setActiveScope(initial)
        }
        val singleFeedId = feedSet.singleFeed
        if (singleFeedId != null && (initial == null || initial.name == singleFeedId || initial.faviconUrl.isNullOrBlank())) {
            lifecycleScope.launch(Dispatchers.IO) {
                val feed = feedUtils.getFeed(singleFeedId)
                val title = feed?.title?.takeIf { it.isNotBlank() } ?: initial?.name ?: return@launch
                val accent =
                    ReaderAppearanceScope.normalizeAccentColorHex(feed?.faviconColor)
                        ?: initial?.accentColorHex
                        ?: ReaderAppearanceScope.DEFAULT_FEED_ACCENT_HEX
                val faviconUrl = feed?.faviconUrl?.takeIf { it.isNotBlank() } ?: initial?.faviconUrl
                withContext(Dispatchers.Main) {
                    if (!isFinishing && !isDestroyed && !parked && fs?.singleFeed == singleFeedId) {
                        ReaderAppearance.setActiveScope(
                            ReaderAppearanceScope(
                                singleFeedId,
                                title,
                                ReaderAppearanceScope.KIND_FEED,
                                accent,
                                faviconUrl,
                            ),
                        )
                    }
                }
            }
        }
    }

    private fun currentReadingStory(): Story? {
        val visibleStory = preparedVisibleStory ?: activeReadingStory()
        // Reading.kt keeps the latest read state only for the article that is actually still visible.
        return visibleStory?.let { visible ->
            recentlyMarkedStory?.takeIf { it.storyHash == visible.storyHash } ?: visible
        } ?: recentlyMarkedStory ?: pagerReadingStory()
    }

    private fun activeReadingStory(): Story? = readingAdapter?.getActiveStory()

    private fun pagerReadingStory(): Story? =
        if (pager == null || readingAdapter == null) {
            null
        } else {
            readingAdapter!!.getStory(pager!!.currentStoryPosition)
        }

    private fun restoreReadingAfterConfigurationChange() {
        val restore = pendingConfigChangeRestore ?: return
        binding.root.post {
            val pager = pager
            val adapter = readingAdapter
            if (pager == null || adapter == null) {
                pendingConfigChangeRestore = null
                isRestoringState = false
                return@post
            }

            val restorePosition = adapter.findHash(restore.storyHash)
            logReaderRestore(
                "restore post restore=${restoreDebug(restore)} position=$restorePosition " +
                    "pagerIndex=${pager.currentStoryPosition} count=${adapter.count}",
            )
            if (restorePosition >= 0) {
                pager.showStoryPosition(restorePosition, false)
                onPageSelected(restorePosition)
                loadActiveStories()
            } else if (restore.story != null) {
                loadActiveStories()
            } else {
                storyHash = null
                restoredCurrentStory = null
                isRestoringState = false
                logReaderRestore("restore abandoned missing target=${restore.storyHash}")
            }

            pendingConfigChangeRestore = null
        }
    }

    private fun setupListeners() {
        binding.readingOverlayText.setOnClickListener { overlayTextClick() }
        binding.readingOverlaySend.setOnClickListener { overlaySendClick() }
        binding.readingOverlayLeft.setOnClickListener { overlayLeftClick() }
        binding.readingOverlayRight.setOnClickListener { overlayRightClick() }
        binding.readingOverlayProgressTapArea.setOnClickListener { overlayProgressCountClick() }
        binding.readingBackSwipeEdge.setOnTouchListener(ReadingBackSwipeTouchListener())
    }

    private fun setupObservers() {
        readingViewModel.activeStories.observe(this) {
            setStoryData(it)
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                listenManager.events.collect(::followListenAdvance)
            }
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                // ListenUiState changes on every 200ms tick; the toolbar's Listen action only changes on these values.
                listenManager.state
                    .map(::toolbarListenLook)
                    .distinctUntilChanged()
                    .collect(::applyToolbarListenLook)
            }
        }
    }

    /** Reading.kt's stories in order, so Listen can continue with the next unread one when a story finishes. */
    fun listenQueue(): List<Story> = readingAdapter?.storiesSnapshot().orEmpty()

    /**
     * Whether Listen should continue down this list as sorted rather than to its next unread story: Saved Stories
     * and Read Stories hold only read stories, so skipping reads would leave nothing to continue to
     * (ListenAutoContinue.kt).
     */
    fun listenFollowsListOrder(): Boolean = fs?.let { it.isAllSaved || it.isAllHighlights || it.isSingleSavedTag || it.isAllRead } == true

    /** The feed or folder this reader shows, for Now Playing's "Then from …" (ListenNowPlayingSheet.kt). */
    fun listenQueueName(): String? =
        findViewById<android.widget.TextView>(R.id.toolbar_text)
            ?.text
            ?.toString()
            ?.takeIf { it.isNotBlank() }

    /** When Listen auto-continues from the story on screen, the reader turns to the next one with it. */
    private fun followListenAdvance(event: ListenEvent) {
        if (event !is ListenEvent.Advanced) return
        if (currentReadingStory()?.storyHash != event.fromStoryHash) return
        val position = readingAdapter?.findHash(event.to.storyHash) ?: -1
        if (position >= 0) navigateToStory(position)
    }

    /**
     * What the toolbar's Listen action shows for the story on screen, like the story's own button
     * (ReadingItemFragment.kt's listenButtonLook): Pause while it plays, Play while it's loaded and paused, and
     * headphones otherwise. Hidden when the Listen story button is turned off in Settings (StoryButtons.kt).
     */
    private data class ToolbarListenLook(
        val visible: Boolean,
        @param:DrawableRes val icon: Int,
        @param:StringRes val description: Int,
        val active: Boolean,
    )

    private fun toolbarListenLook(state: ListenUiState): ToolbarListenLook {
        val hash = currentReadingStory()?.storyHash
        val isThisStory = state.isStory(hash)
        val loaded = isThisStory && (state.phase == ListenPhase.READY || state.isLoading)
        val visible = !parked && listenPreferences.isStoryButtonVisible(StoryButton.LISTEN)
        return when {
            isThisStory && state.showsPause -> ToolbarListenLook(visible, R.drawable.ic_listen_pause, R.string.listen_pause, active = true)
            loaded -> ToolbarListenLook(visible, R.drawable.ic_listen_play, R.string.listen_resume, active = true)
            else -> ToolbarListenLook(visible, R.drawable.ic_listen, R.string.listen_story_button, active = false)
        }
    }

    /** Recomputes the toolbar's Listen action when the story on screen changes, or Settings may have. */
    private fun updateToolbarListenButton() = applyToolbarListenLook(toolbarListenLook(listenManager.state.value))

    private fun applyToolbarListenLook(look: ToolbarListenLook) {
        val button = binding.includeToolbar.toolbarListenButton
        button.visibility = if (look.visible) View.VISIBLE else View.GONE
        button.setImageResource(look.icon)
        button.contentDescription = getString(look.description)
        button.tooltipText = button.contentDescription
        // The icon's own grey matches the toolbar's other actions; the Listen accent marks the story that's loaded.
        button.imageTintList =
            if (look.active) ColorStateList.valueOf(ListenPalette.accentArgb(prefsRepo.getResolvedTheme(this))) else null
    }

    override fun listenMiniPlayerAnchor(): View? = binding.contentBottomOverlay

    override fun showsListenMiniPlayer(): Boolean = true

    override fun onListenMiniPlayerInsetChanged(insetPx: Int) {
        // EdgeToEdgeUtil.kt's reader footer reads this, so a story's last buttons scroll clear of the mini player.
        listenMiniPlayerInsetPx = insetPx
        window.decorView.setTag(R.id.listen_mini_player_inset, insetPx)
        window.decorView.invalidate()
        updateReaderToastBottomMargin()
    }

    /**
     * Overrides on back pressed to use overridden [Reading.finish] method
     */
    private fun setupOnBackPressed() {
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(enabled = true) {
                override fun handleOnBackStarted(backEvent: BackEventCompat) {
                    predictiveBackInProgress =
                        !parked &&
                        supportsPredictiveReaderBack() &&
                        isInteractiveReaderBackEnabled() &&
                        backEvent.swipeEdge == readerBackSwipeEdge()
                    if (predictiveBackInProgress) {
                        beginInteractiveReaderBackSwipe()
                    }
                }

                override fun handleOnBackProgressed(backEvent: BackEventCompat) {
                    if (!predictiveBackInProgress) return
                    updateInteractiveReaderBackSwipe(backEvent.progress * interactiveBackSurface().width)
                }

                override fun handleOnBackCancelled() {
                    if (!predictiveBackInProgress) return
                    predictiveBackInProgress = false
                    cancelInteractiveReaderBackSwipe()
                }

                override fun handleOnBackPressed() {
                    predictiveBackInProgress = false
                    // A parked reader stands in for the empty pane, so Back does what the empty
                    // pane's does (ReadingPlaceholder.kt): slide the feed list over.
                    val storyList = if (parked) ItemsList.peekReadingLaunchParent(taskId)?.takeIf { !it.isFinishing } else null
                    if (storyList != null) storyList.backToFeedList() else finish()
                }
            },
        )
    }

    override fun shouldUseTranslucentTheme(): Boolean = true

    // Reading.kt lets two fingers switch the theme over the story and its original page, as iOS does (ThemeSwipeGesture.kt).
    override fun hostsThemeSwipe(): Boolean = true

    private fun loadActiveStories(finishOnInvalidFs: Boolean = false) {
        fs?.let {
            val cursorFilters = CursorFilters(prefsRepo, it)
            readingViewModel.loadStories(it, cursorFilters, restoringReader = isRestoringState)
        } ?: run {
            if (finishOnInvalidFs) {
                Log.e(this.javaClass.name, "can't create activity, no feedset ready")
                // this is probably happening in a finalisation cycle or during a crash, pop the activity stack
                finish()
            }
        }
    }

    private fun setStoryData(incomingBatch: ReadingViewModel.StoryBatch) {
        if (parked) return
        val sessionReady = dbHelper.isFeedSetReady(fs)
        // Reading.kt may have an exact target before its feed session is ready; never mix in another session's rows.
        val batch = if (sessionReady) incomingBatch else incomingBatch.copy(stories = emptyList(), classifiers = emptyMap(), indexOfLastUnread = -1)
        val requestedHash = storyHash
        if (requestedHash != null && requestedHash != FIND_FIRST_UNREAD &&
            restoredCurrentStory?.storyHash != requestedHash && batch.stories.none { it.storyHash == requestedHash }
        ) {
            loadMissingStoryTarget(requestedHash)
        }
        if (!sessionReady && restoredCurrentStory == null) {
            com.newsblur.util.Log
                .i(this.javaClass.name, "stale load")
            // the system can and will re-use activities, so during the initial mismatch of
            // data, don't show the old stories
            pager?.visibility = View.INVISIBLE
            binding.readingEmptyViewText.visibility = View.VISIBLE
            storyCounts = null
            triggerRefresh(AppConstants.READING_STORY_PRELOAD)
            return
        }

        // Reading.kt can see the current story fall outside the active unread batch after mark-read.
        // Keep that one story recoverable without inflating every fragment.
        val storyToMerge = restoredCurrentStory ?: recentlyMarkedStory
        val targetStoryHash = storyHash ?: storyToMerge?.storyHash
        val stories =
            mergeRestoredStoryIntoStories(
                stories = batch.stories,
                targetStoryHash = targetStoryHash,
                restoredStory = storyToMerge,
                storyOrder = prefsRepo.getStoryOrder(fs!!),
            )
        val classifiers =
            if (stories === batch.stories || storyToMerge == null) {
                batch.classifiers
            } else {
                batch.classifiers.toMutableMap().apply {
                    val restoreStory = storyToMerge
                    if (!containsKey(restoreStory.feedId)) {
                        put(restoreStory.feedId, dbHelper.getClassifierForFeed(restoreStory.feedId))
                    }
                }
            }

        readingAdapter?.submitBatch(stories, classifiers)

        lastBatchFirstUnreadIndex = stories.indexOfFirst { !it.read }
        storyCounts = stories.size

        val activeStory = activeReadingStory()
        val pagerStory = pagerReadingStory()
        logReaderRestoreMismatch("setStoryData", activeStory, pagerStory)
        logReaderRestore(
            "setStoryData load=${batch.loadId} raw=${batch.stories.size} merged=${stories.size} " +
                "target=$storyHash targetInRaw=${storyHash?.let { target -> batch.stories.any { it.storyHash == target } }} " +
                "restored=${storyDebug(restoredCurrentStory)} recent=${storyDebug(recentlyMarkedStory)} " +
                "active=${storyDebug(activeStory)} " +
                "pager=${storyDebug(pagerStory)} pagerIndex=${pager?.currentStoryPosition ?: -1} " +
                "first=[${storiesDebug(stories)}]",
        )
        com.newsblur.util.Log
            .d(this.javaClass.name, "loaded stories count: ${stories.size}")
        if (stories.isEmpty()) {
            triggerRefresh(AppConstants.READING_STORY_PRELOAD)
        }
    }

    /**
     * notify the activity that the dataset for the pager has fully been updated
     */
    fun pagerUpdated() {
        // see if we are just starting and need to jump to a target story
        skipPagerToStoryHash()

        if (unreadSearchActive) {
            // if we left this flag high, we were looking for an unread, but didn't find one;
            // now that we have more stories, look again.
            nextUnread()
        }

        updateOverlayNav()
        updateOverlayText()
    }

    private fun skipPagerToStoryHash() {
        // if we already started and found our target story, this will be unset
        if (storyHash == null) {
            pager!!.visibility = View.VISIBLE
            binding.readingEmptyViewText.visibility = View.INVISIBLE
            return
        }

        val position: Int =
            if (storyHash == FIND_FIRST_UNREAD) {
                if (lastBatchFirstUnreadIndex >= 0) {
                    lastBatchFirstUnreadIndex
                } else {
                    readingAdapter!!.findFirstUnread()
                }
            } else {
                readingAdapter!!.findHash(storyHash!!)
            }

        if (stopLoading) return

        logReaderRestore(
            "skipPagerToStoryHash target=$storyHash position=$position stopLoading=$stopLoading " +
                "firstUnread=$lastBatchFirstUnreadIndex count=${readingAdapter?.count ?: -1}",
        )
        if (position >= 0) {
            pager!!.showStoryPosition(position, false)
            onPageSelected(position)
            val restoreState = readingStateAfterPagerTargetFound(restoredCurrentStory)
            isRestoringState = restoreState.isRestoringState
            restoredCurrentStory = restoreState.restoredCurrentStory
            // now that the pager is getting the right story, make it visible
            pager!!.visibility = View.VISIBLE
            binding.readingEmptyViewText.visibility = View.INVISIBLE
            storyHash = restoreState.storyHash
            readingAdapter?.getStory(position)?.storyHash?.let(::onReaderPageNativeReady)
            if (readingAdapter?.getExistingItem(position)?.isReadyForDisplay() == true) {
                readingAdapter?.getStory(position)?.storyHash?.let(::onReaderPageVisualReady)
            }
            return
        }

        if (storyHash == FIND_FIRST_UNREAD) {
            checkStoryCount(readingAdapter!!.count + 1)
        } else {
            storyHash?.let(::loadMissingStoryTarget)
        }
    }

    private fun loadMissingStoryTarget(hash: String) {
        if (targetStoryLoad != null || isFinishing || isDestroyed) return
        // Reading.kt resolves old cluster children directly instead of paging through their entire feed.
        // NetworkClientImpl.kt can block during retries, so the visible deadline runs independently on the main thread.
        val deadline = lifecycleScope.launch {
            delay(20_000L)
            if (storyHash == hash && targetStoryLoad?.isActive == true) {
                targetStoryLoad?.cancel()
                failStoryTargetLoad()
            }
        }
        targetStoryLoad = lifecycleScope.launch {
            val target = try {
                withContext(Dispatchers.IO) { readerTargetLoader.load(hash) }
            } finally {
                deadline.cancel()
            }
            if (storyHash != hash || isFinishing || isDestroyed) return@launch
            if (target == null) {
                failStoryTargetLoad()
            } else {
                restoredCurrentStory = target
                setStoryData(ReadingViewModel.StoryBatch(emptyList(), -1, 0, emptyMap()))
                loadActiveStories()
            }
        }
    }

    private fun failStoryTargetLoad() {
        if (isFinishing || isDestroyed) return
        clearPreparedLoading()
        android.widget.Toast.makeText(this, R.string.story_navigation_failed, android.widget.Toast.LENGTH_LONG).show()
        finish()
    }

    fun onReaderPageVisualReady(readyStoryHash: String) {
        WebViewPrewarm.release()
        val activeHash = pager?.currentStoryPosition?.let { readingAdapter?.getStory(it)?.storyHash }
        if (fadeInSplitReader && activeHash == readyStoryHash) {
            binding.content.doOnPreDraw {
                splitReaderStoryPainted = true
                if (splitReaderEntered) revealSplitReader()
            }
        }
        if (preparedPageNavigation?.isPreparing == true && activeHash == readyStoryHash) {
            binding.content.doOnPreDraw {
                val position = pager?.currentStoryPosition
                if (!isFinishing && !isDestroyed && position != null &&
                    readingAdapter?.getStory(position)?.storyHash == readyStoryHash &&
                    readingAdapter?.getExistingItem(position)?.isReadyForDisplay() == true
                ) {
                    preparedPageNavigation?.ready(readyStoryHash)
                }
            }
            binding.content.invalidate()
        }
        if (BuildConfig.DEBUG) {
            Log.d(
                "NB.Reader",
                "visual_ready active=${activeHash == readyStoryHash} waiting=$waitingForPreparedEntrance elapsed=${SystemClock.uptimeMillis() - preparedEntranceStartedAt}",
            )
        }
    }

    /**
     * ItemsList.java is switching to another feed with this reader beside it, so the reader fades to
     * the empty reader pane's look (ReadingPlaceholder.kt) alongside the feed list's slide, then
     * stays parked that way (park).
     */
    fun fadeToPlaceholder(durationMs: Long) {
        if (isFinishing || isDestroyed || placeholderLook != null) return
        val placeholder = addPlaceholderLook() ?: return
        placeholder.alpha = 0f
        placeholderLook = placeholder
        placeholder
            .animate()
            .alpha(1f)
            .setDuration(durationMs)
            .start()
    }

    // ReadingPlaceholder.kt's look laid over this reader, catching taps meant for the story beneath.
    // Without its logo it is only the pane's background.
    private fun addPlaceholderLook(withLogo: Boolean = true): View? {
        val content = findViewById<ViewGroup>(android.R.id.content) ?: return null
        val placeholder = ReadingPlaceholder.inflatePane(layoutInflater, content)
        if (!withLogo) (placeholder as? ViewGroup)?.removeAllViews()
        placeholder.isClickable = true
        content.addView(placeholder, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        // This reader draws under the status bar and ReadingPlaceholder.kt doesn't, so the look
        // starts below the status bar too, keeping its logo exactly where the real pane's is. A
        // reader that just opened gets its insets after this, so the margin follows them.
        ViewCompat.setOnApplyWindowInsetsListener(placeholder) { view, insets ->
            val statusBarTop = insets.getInsets(WindowInsetsCompat.Type.statusBars()).top
            val params = view.layoutParams as ViewGroup.MarginLayoutParams
            if (params.topMargin != statusBarTop) {
                params.topMargin = statusBarTop
                view.layoutParams = params
            }
            insets
        }
        ViewCompat.requestApplyInsets(placeholder)
        return placeholder
    }

    /**
     * ItemsList.java parks this reader when the list beside it switches to another feed. The
     * reading session now belongs to that feed, so this reader stops loading, reading, and marking
     * stories, and keeps the empty pane's look until the next story tapped replaces it. Closing it
     * instead would bring back ReadingPlaceholder.kt, whose pane the system slides up from below.
     */
    open fun park() {
        if (parked) return
        parked = true
        updateReaderFullscreenButton()
        stopLoading = true
        cancelStoryDwell(clearStory = true)
        cancelUnreadSearch()
        flushAndStopReadTimeTracking()
        keyboardManager.removeListener()
    }

    override fun onEnterAnimationComplete() {
        super.onEnterAnimationComplete()
        onSplitReaderEntered()
    }

    private fun onSplitReaderEntered() {
        splitReaderEntered = true
        if (splitReaderStoryPainted) revealSplitReader()
    }

    private fun revealSplitReader() {
        if (!fadeInSplitReader) return
        fadeInSplitReader = false
        val cover = splitReaderCover ?: return
        splitReaderCover = null
        cover
            .animate()
            .alpha(0f)
            .setDuration(SPLIT_READER_FADE_MS)
            .withEndAction { (cover.parent as? ViewGroup)?.removeView(cover) }
            .start()
    }

    /**
     * ItemsList.java hands this reader a story tapped in the list beside it in a tablet split,
     * so the reader pages over to it, sideways like a swipe, instead of a new reader replacing
     * this one. Returns false when the story can't be shown in place (another feed set, or a
     * story this reader hasn't loaded), and the list opens a new reader instead.
     */
    fun showStoryFromStoryList(
        feedSet: FeedSet,
        hash: String,
    ): Boolean {
        if (parked || isFinishing || isDestroyed || stopLoading || feedSet != fs) return false
        val adapter = readingAdapter ?: return false
        if (pager == null) return false
        val position = adapter.findHash(hash)
        if (position < 0) return false
        cancelUnreadSearch()
        clearCurrentStoryPins()
        if (position != requestedReadingPosition()) navigateToStory(position)
        return true
    }

    fun onReaderPageNativeReady(readyStoryHash: String) {
        val activeHash = pager?.currentStoryPosition?.let { readingAdapter?.getStory(it)?.storyHash }
        if (!shouldRevealPreparedReader(waitingForPreparedEntrance, storyHash, activeHash, readyStoryHash, readerIsPaused)) return
        // Reading.kt validates identity again after layout because the pager can change targets in this interval.
        interactiveBackSurface().doOnPreDraw {
            val position = pager?.currentStoryPosition
            if (position != null && readingAdapter?.getStory(position)?.storyHash == readyStoryHash) {
                revealPreparedEntrance("native_ready")
            }
        }
    }

    fun onReaderArticleVisible(visibleStoryHash: String) {
        if (readerIsPaused || isFinishing || isDestroyed || storyHash != null) return
        val position = pager?.currentStoryPosition ?: return
        if (readingAdapter?.getStory(position)?.storyHash != visibleStoryHash) return
        if (!waitingForInitialArticle) return
        waitingForInitialArticle = false
        if (!waitingForPreparedEntrance) {
            resumeStoryDwell()
            resumeCurrentStoryReadTimeTracking()
        }
    }

    private fun revealPreparedEntrance(reason: String) {
        if (reason != "native_ready" || !waitingForPreparedEntrance || readerIsPaused || isFinishing || isDestroyed || storyHash != null) return
        val activePosition = pager?.currentStoryPosition ?: return
        val activeHash = readingAdapter?.getStory(activePosition)?.storyHash ?: return
        val fragment = readingAdapter?.getExistingItem(activePosition) ?: return
        if (!fragment.isNativeHeaderReady(activeHash)) return
        if (fragment.isArticleVisible()) waitingForInitialArticle = false
        waitingForPreparedEntrance = false
        resumeStoryDwell()
        resumeCurrentStoryReadTimeTracking()
        val surface = interactiveBackSurface()
        preparedEntranceTimeout?.let(surface::removeCallbacks)
        preparedEntranceTimeout = null
        dismissPreparedEntranceToast()
        if (BuildConfig.DEBUG) {
            Log.d("NB.Reader", "entrance reason=$reason elapsed=${SystemClock.uptimeMillis() - preparedEntranceStartedAt}")
        }
        surface.translationX = surface.width.toFloat() * UIUtils.towardEndSign(this)
        binding.root.alpha = 1f
        binding.root.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_AUTO
        surface
            .animate()
            .translationX(0f)
            .setDuration(READING_BACK_SWIPE_SETTLE_DURATION_MS)
            .setInterpolator(READING_BACK_SWIPE_INTERPOLATOR)
            .start()
    }

    internal fun createPreparedEntranceToast(): ReaderToastCardView = ReaderToastCardView(this)

    private fun showPreparedEntranceLoading() {
        if ((!waitingForPreparedEntrance && preparedPageNavigation?.isPreparing != true) ||
            isFinishing || isDestroyed || preparedEntranceLoading != null
        ) return
        // Reading.kt keeps this affordance outside its hidden root, so the titles remain visible and Cancel works.
        val container = interactiveBackSurface() as? ViewGroup ?: return
        val toast = createPreparedEntranceToast()
        val marginH = UIUtils.dp2px(this, 13)
        val bottomInset =
            ViewCompat.getRootWindowInsets(binding.root)
                ?.getInsets(WindowInsetsCompat.Type.navigationBars())
                ?.bottom ?: 0
        val params =
            FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL,
            ).apply {
                leftMargin = marginH
                rightMargin = marginH
                bottomMargin = bottomInset + UIUtils.dp2px(this@Reading, 18)
            }
        container.addView(toast, params)
        toast.show(
            title = getString(R.string.loading),
            subtitle = null,
            style = ReaderToastCardView.Style.LOADING,
            accentColor = activeFeedBandColor(),
            onCancel = { finish() },
            showsDismissButton = false,
            autoDismissMs = 0L,
            theme = prefsRepo.getResolvedTheme(this),
        )
        preparedEntranceLoading = toast
    }

    private fun dismissPreparedEntranceToast() {
        preparedEntranceLoading?.let { toast ->
            toast.hide(animated = false)
            (toast.parent as? ViewGroup)?.removeView(toast)
        }
        preparedEntranceLoading = null
    }

    private fun clearPreparedLoading() {
        preparedEntranceTimeout?.let(interactiveBackSurface()::removeCallbacks)
        preparedEntranceTimeout = null
        dismissPreparedEntranceToast()
    }

    private fun schedulePreparedLoading() {
        clearPreparedLoading()
        val timeout = Runnable { showPreparedEntranceLoading() }
        preparedEntranceTimeout = timeout
        interactiveBackSurface().postDelayed(timeout, 1000L)
    }

    override fun isThemeTransitionReady(): Boolean {
        val position = pager?.currentStoryPosition ?: return false
        return readingAdapter?.getExistingItem(position)?.isReadyForDisplay() == true
    }

    private fun navigateToStory(position: Int, isHistoryBack: Boolean = false) {
        cancelUnreadSearch()
        val activePager = pager ?: return
        val adapter = readingAdapter ?: return
        val destination = adapter.getStory(position) ?: return
        val sourcePosition = activePager.currentStoryPosition
        val source = adapter.getStory(sourcePosition) ?: return
        val navigation = preparedPageNavigation ?: return
        if (!navigation.isActive) preparedPageStartedAt = SystemClock.uptimeMillis()
        if (BuildConfig.DEBUG) {
            Log.d("NB.Reader", "page_request distance=${position - sourcePosition} active=${navigation.isActive}")
        }
        if (!navigation.isActive && abs(position - sourcePosition) <= 1 &&
            adapter.getExistingItem(position)?.isReadyForDisplay() == true
        ) {
            if (isHistoryBack) trimHistoryToStory(destination.storyHash)
            activePager.showStoryPosition(position, true)
            return
        }
        navigation.request(
            ReaderPageTarget(source.storyHash, sourcePosition),
            ReaderPageTarget(destination.storyHash, position, isHistoryBack),
        )
        if (navigation.isPreparing) {
            traverseBar.updatePreviousEnabled(true)
            updateOverlayText()
        }
    }

    private fun trimHistoryToStory(targetHash: String) {
        synchronized(pageHistory) {
            val targetIndex = pageHistory.indexOfLast { it.storyHash == targetHash }
            if (targetIndex >= 0) {
                pageHistory.subList(targetIndex + 1, pageHistory.size).clear()
            }
        }
    }

    private fun commitPreparedPage(target: ReaderPageTarget) {
        val position = readingAdapter?.findHash(target.storyHash) ?: -1
        if (position < 0) return
        if (target.isHistoryBack) trimHistoryToStory(target.storyHash)
        onPageSelected(position)
    }

    private fun setupPreparedPageNavigation(pager: ViewPager) {
        val snapshot = ReaderPageSnapshot(this, binding, pager)
        readerPageSnapshot = snapshot
        preparedPageNavigation = PreparedReaderNavigation(
            capture = { completion ->
                preparedVisibleStory = pagerReadingStory()
                preparedVisibleScrollPosition = readingFragment?.currentScrollPosRel()
                schedulePreparedLoading()
                snapshot.capture { success ->
                    if (BuildConfig.DEBUG) {
                        Log.d("NB.Reader", "page_capture success=$success elapsed=${SystemClock.uptimeMillis() - preparedPageStartedAt}")
                    }
                    completion(success)
                }
            },
            prepare = { target ->
                if (BuildConfig.DEBUG) {
                    Log.d("NB.Reader", "page_prepare elapsed=${SystemClock.uptimeMillis() - preparedPageStartedAt}")
                }
                val position = readingAdapter?.findHash(target.storyHash) ?: -1
                if (position >= 0) {
                    pager.showStoryPosition(position, false)
                    if (readingAdapter?.getExistingItem(position)?.isReadyForDisplay() == true) {
                        onReaderPageVisualReady(target.storyHash)
                    }
                }
            },
            commit = { target ->
                clearPreparedLoading()
                preparedVisibleStory = null
                preparedVisibleScrollPosition = null
                if (BuildConfig.DEBUG) {
                    Log.d("NB.Reader", "page_reveal elapsed=${SystemClock.uptimeMillis() - preparedPageStartedAt}")
                }
                commitPreparedPage(target)
                updateOverlayText()
            },
            animate = snapshot::animate,
            release = {
                clearPreparedLoading()
                preparedVisibleStory = null
                preparedVisibleScrollPosition = null
                snapshot.release()
                if (!isFinishing && !isDestroyed) {
                    traverseBar.updatePreviousEnabled(getLastReadPosition(false) != -1)
                    updateOverlayText()
                }
            },
            captureFailed = {
                showReaderToast(
                    title = getString(R.string.story_navigation_failed),
                    style = ReaderToastCardView.Style.ERROR,
                    showsDismissButton = true,
                    autoDismissMs = 3200L,
                )
            },
        )
    }

    /*
     * The key component of this activity is the pager, which in order to correctly use
     * child fragments for stories, needs to be within an enclosing fragment.  Because
     * the view heirarchy of that fragment will have a different lifecycle than the
     * activity, we need a way to get access to the pager when it is created and only
     * then can we set it up.
     */
    fun offerPager(
        pager: ViewPager,
        childFragmentManager: FragmentManager,
    ) {
        this.pager = pager
        pager.addOnPageChangeListener(
            object : OnPageChangeListener {
                override fun onPageScrollStateChanged(state: Int) = this@Reading.onPageScrollStateChanged(state)

                override fun onPageScrolled(
                    page: Int,
                    pageOffset: Float,
                    pageOffsetPixels: Int,
                ) = Unit

                override fun onPageSelected(page: Int) {
                    // ReadingAdapter.kt drops a mirrored pager's repeat of the current story after more stories load.
                    val adapter = pager.adapter as? ReadingAdapter
                    val position = if (adapter == null) page else adapter.storySelectionForPage(page) ?: return
                    this@Reading.onPageSelected(position)
                }
            },
        )

        // since it might start on the wrong story, create the pager as invisible
        pager.visibility = View.INVISIBLE
        pager.pageMargin = UIUtils.dp2px(this, 1)

        when (prefsRepo.getResolvedTheme(this)) {
            ThemeValue.LIGHT -> pager.setPageMarginDrawable(R.drawable.divider_light)
            ThemeValue.SEPIA -> pager.setPageMarginDrawable(R.drawable.divider_sepia)
            ThemeValue.DARK, ThemeValue.BLACK -> pager.setPageMarginDrawable(R.drawable.divider_dark)
            ThemeValue.AUTO -> pager.setPageMarginDrawable(R.drawable.divider_light)
        }

        var showFeedMetadata = true
        if (fs!!.isSingleNormal) showFeedMetadata = false
        var sourceUserId: String? = null
        if (fs!!.singleSocialFeed != null) sourceUserId = fs!!.singleSocialFeed.key
        readingAdapter = ReadingAdapter(childFragmentManager, sourceUserId, showFeedMetadata, this)
        setupPreparedPageNavigation(pager)

        pager.adapter = readingAdapter

        // if the first story in the list was "viewed" before the page change listener was set,
        // the calback was probably missed
        if (storyHash == null) {
            onPageSelected(pager.currentStoryPosition)
        }

        updateOverlayNav()
        enableOverlays()
    }

    /**
     * Query the DB for the current unreadcount for this view.
     */
    private val unreadCount: Int
        // saved stories and global shared stories don't have unreads
        get() {
            // saved stories and global shared stories don't have unreads
            if (fs!!.isAllSaved || fs!!.isAllHighlights || fs!!.isGlobalShared) return 0
            val result = dbHelper.getUnreadCount(fs!!, intelState)
            return if (result < 0) 0 else result
        }

    override fun onOptionsItemSelected(item: MenuItem): Boolean =
        if (item.itemId == android.R.id.home) {
            finish()
            true
        } else {
            super.onOptionsItemSelected(item)
        }

    override fun handleUpdate(updateType: Int) {
        if (parked) return
        if (updateType and UPDATE_REBUILD != 0) {
            finish()
        }
        if (updateType and UPDATE_STATUS != 0) {
            enableMainProgress(syncServiceState.isFeedSetSyncing(fs))
            var syncStatus = syncServiceState.getSyncStatusMessage(this, true)
            if (syncStatus != null) {
                if (AppConstants.VERBOSE_LOG) {
                    syncStatus += UIUtils.getMemoryUsageDebug(this)
                }
                binding.readingSyncStatus.text = syncStatus
                binding.readingSyncStatus.visibility = View.VISIBLE
            } else {
                binding.readingSyncStatus.visibility = View.GONE
            }
        }
        if (updateType and UPDATE_STORY != 0) {
            loadActiveStories()
            updateOverlayNav()
        }

        // update the current fragment
        val currentPosition = pager?.currentStoryPosition ?: return
        val currentFragment = readingAdapter?.getExistingItem(currentPosition)
        currentFragment?.handleUpdate(updateType)

        // TODO this might not be needed due to how text is fetched now
        // send the update to the previous and next fragments because the update could
        // be for one of them to load the on demand fetched content
        val prevFragment = readingAdapter?.getExistingItem(currentPosition - 1)
        val nextFragment = readingAdapter?.getExistingItem(currentPosition + 1)
        prevFragment?.let { if (it.shouldReceiveUpdateText(updateType)) it.handleUpdate(updateType) }
        nextFragment?.let { if (it.shouldReceiveUpdateText(updateType)) it.handleUpdate(updateType) }
    }

    // Pager callbacks from offerPager, already translated from ViewPager's pages into story positions.
    fun onPageScrollStateChanged(arg0: Int) {
        if (arg0 == ViewPager.SCROLL_STATE_DRAGGING) {
            pagerDragStartItem = pager?.currentItem
            cancelUnreadSearch()
            clearCurrentStoryPins()
        } else if (arg0 == ViewPager.SCROLL_STATE_IDLE) {
            val startItem = pagerDragStartItem
            pagerDragStartItem = null
            if (startItem != null && startItem == pager?.currentItem) revealTraversalControls()
        }
    }

    protected fun currentStoryAt(position: Int): Story? = readingAdapter?.getStory(position)

    open fun onPageSelected(position: Int) {
        if (parked || preparedPageNavigation?.isPreparing == true) return
        pagerDragStartItem = null
        if (traversalRevealFraction > 0f) {
            traversalRevealFraction = 0f
            setOverlayAlpha(toolbarVisibleFraction)
        }
        cancelStoryDwell(clearStory = true)
        val isRestoringSelection = isRestoringState
        val story = readingAdapter?.getStory(position)
        if (story != null) {
            // Reading.kt updates navigation immediately; already-read pages may never send another read-state update.
            synchronized(pageHistory) {
                if (pageHistory.lastOrNull() != story) {
                    pageHistory.add(story)
                }
            }
            traverseBar.updatePreviousEnabled(getLastReadPosition(false) != -1)
            beginReadTimeTracking(story.storyHash)
            // In a tablet split (StorySplitView.kt) the story list stays visible, so move its
            // highlight to the story being read instead of waiting for the reader to close.
            if (StorySplitView.isInSplit(this)) {
                ItemsList.peekReadingLaunchParent(taskId)?.followReadingStory(story.storyHash)
            }
            // Reading.kt schedules dwell synchronously with selection; old IO callbacks cannot replace its timer.
            if (!isRestoringSelection) triggerMarkStoryReadBehavior(story)
        }
        checkStoryCount(position)
        updateOverlayText()
        updateToolbarListenButton()
        readingFragment?.syncTextViewToastIfActive()
    }

    // interface ScrollChangeListener
    override fun scrollChanged(
        hPos: Int,
        vPos: Int,
        currentWidth: Int,
        currentHeight: Int,
    ) {
        readTimeTracker.recordActivity()
    }

    private fun setOverlayAlpha(a: Float) {
        // check to see if the device even has room for all the overlays, moving some to overflow if not
        val widthPX = binding.root.measuredWidth
        var overflowExtras = false
        if (widthPX != 0) {
            val widthDP = UIUtils.px2dp(this, widthPX)
            if (widthDP < OVERLAY_MIN_WIDTH_DP) {
                overflowExtras = true
            }
        }

        runOnUiThread {
            binding.readingOverlaySend.visibility = if (overflowExtras) View.GONE else View.VISIBLE
            binding.readingOverlayLeftSeparator.visibility = if (overflowExtras) View.GONE else View.VISIBLE

            val alpha = when {
                overlaysSuppressed -> 0f
                prefsRepo.isReaderControlsAlwaysVisible() || endControls?.isAtArticleEnd == true -> 1f
                else -> maxOf(a, traversalRevealFraction)
            }
            binding.readingOverlayLeftGroup.animate().cancel()
            binding.readingOverlayRightGroup.animate().cancel()
            UIUtils.setViewAlpha(binding.readingOverlayLeftGroup, alpha, true)
            UIUtils.setViewAlpha(binding.readingOverlayRightGroup, alpha, true)
        }
    }

    // Reading.kt: a tap on a story read full screen brings the app bar back along with the traversal buttons,
    // as scrolling up a little does. Scrolling on down hides both again.
    fun onStoryBlankTap(fragment: ReadingItemFragment) {
        if (fragment !== readingFragment) return
        revealTraversalControls()
        if (parked || overlaysSuppressed || preparedPageNavigation?.isPreparing == true) return
        if (toolbarVisibleFraction < 1f) binding.includeToolbar.root.setExpanded(true, true)
    }

    private fun revealTraversalControls() {
        if (parked || overlaysSuppressed || preparedPageNavigation?.isPreparing == true) return
        val groups = listOf(binding.readingOverlayLeftGroup, binding.readingOverlayRightGroup)
        val previousAlphas = groups.map { it.alpha }
        traversalRevealFraction = 1f
        setOverlayAlpha(toolbarVisibleFraction)
        groups.forEachIndexed { index, group ->
            group.alpha = previousAlphas[index]
            group.animate().alpha(1f).setDuration(150L).start()
        }
    }

    // Reading.kt receives nested scroll intent even when the toolbar is already fully hidden.
    internal fun onReaderScroll(delta: Int) {
        if (delta <= 0 || traversalRevealFraction == 0f) return
        val fadeDistance = UIUtils.dp2px(this, 80).coerceAtLeast(1)
        traversalRevealFraction = (traversalRevealFraction - delta.toFloat() / fadeDistance).coerceAtLeast(0f)
        setOverlayAlpha(toolbarVisibleFraction)
    }

    /**
     * Restore controls after fullscreen video without changing the reader's scroll state.
     */
    fun enableOverlays() {
        runOnUiThread {
            overlaysSuppressed = false
            setOverlayAlpha(toolbarVisibleFraction)
        }
    }

    fun isToolbarHidden(): Boolean = toolbarVisibleFraction == 0f

    fun disableOverlays() {
        overlaysSuppressed = true
        setOverlayAlpha(0.0f)
    }

    /**
     * Update the next/back overlay UI after the read-state of a story changes or we navigate in any way.
     */
    private fun updateOverlayNav() {
        val currentUnreadCount = unreadCount
        if (currentUnreadCount > startingUnreadCount) {
            startingUnreadCount = currentUnreadCount
        }
        traverseBar.updatePreviousEnabled(preparedPageNavigation?.isPreparing == true || getLastReadPosition(false) != -1)
        traverseBar.updateNextShowDone(currentUnreadCount <= 0)

        if (startingUnreadCount == 0) {
            // sessions with no unreads just show a full progress bar
            binding.readingOverlayProgress.max = 1
            binding.readingOverlayProgress.progress = 1
        } else {
            val unreadProgress = startingUnreadCount - currentUnreadCount
            binding.readingOverlayProgress.max = startingUnreadCount
            binding.readingOverlayProgress.progress = unreadProgress
        }
        binding.readingOverlayProgress.invalidate()

        updateUnreadSnackbarIfVisible()
        invalidateOptionsMenu()
    }

    private fun updateOverlayText() {
        runOnUiThread(
            Runnable {
                val enabled = preparedPageNavigation?.isPreparing != true
                binding.readingOverlayText.isEnabled = enabled
                binding.readingOverlayText.alpha = if (enabled) 1f else 0.4f
                traverseBar.updateSendEnabled(enabled)
                binding.readingOverlayProgressTapArea.isEnabled = enabled
                findViewById<View>(R.id.toolbar_settings_button)?.isEnabled = enabled
                if (!enabled) return@Runnable
                val item = readingFragment ?: return@Runnable
                val inTextView = item.selectedViewMode != DefaultFeedView.STORY
                traverseBar.updateTextInTextView(inTextView, enabled = true)
                traverseBar.updateSendEnabled(true)
            },
        )
    }

//    override fun onWindowFocusChanged(hasFocus: Boolean) {
//        // this callback is a good API-level-independent way to tell when the root view size/layout changes
//        super.onWindowFocusChanged(hasFocus)
//        contentView = findViewById(android.R.id.content)
//    }

    /**
     * While navigating the story list and at the specified position, see if it is possible
     * and desirable to start loading more stories in the background.  Note that if a load
     * is triggered, this method will be called again by the callback to ensure another
     * load is not needed and all latches are tripped.
     */
    private fun checkStoryCount(position: Int) {
        if (fs?.isDailyBriefing == true) {
            return
        }
        storyCounts?.let { count ->
            if (AppConstants.VERBOSE_LOG) {
                Log.d(this.javaClass.name, String.format("story %d of %d selected, stopLoad: %b", position, count, stopLoading))
            }
            // if the pager is at or near the number of stories loaded, check for more unless we know we are at the end of the list
            if (position + AppConstants.READING_STORY_PRELOAD >= count) {
                triggerRefresh(position + AppConstants.READING_STORY_PRELOAD)
            }
        } ?: triggerRefresh(position + AppConstants.READING_STORY_PRELOAD)
    }

    private fun enableMainProgress(enabled: Boolean) {
        enableProgressCircle(binding.readingOverlayProgressRight, enabled)
    }

    fun enableLeftProgressCircle(enabled: Boolean) {
        enableProgressCircle(binding.readingOverlayProgressLeft, enabled)
    }

    private fun enableProgressCircle(
        view: CircularProgressIndicator,
        enabled: Boolean,
    ) {
        runOnUiThread {
            if (enabled) {
                view.progress = 0
                view.visibility = View.VISIBLE
            } else {
                view.progress = 100
                view.visibility = View.GONE
            }
        }
    }

    private fun triggerRefresh(desiredStoryCount: Int) {
        if (fs?.isDailyBriefing == true) {
            return
        }
        if (!stopLoading) {
            val gotSome =
                fs?.let { syncServiceState.requestMoreForFeed(it, desiredStoryCount, storyCounts) }
                    ?: false
            if (gotSome) triggerSync()
        }
    }

    /**
     * Click handler for the righthand overlay nav button.
     */
    private fun overlayRightClick() {
        val readingLaunchParent = ItemsList.peekReadingLaunchParent(taskId)
        when (
            resolveOverlayRightAction(
                unreadCount = unreadCount,
                isTaskRoot = isTaskRoot,
                hasReadingLaunchParent = readingLaunchParent != null,
            )
        ) {
            OverlayRightAction.ANIMATE_TO_FEED_LIST -> {
                readingLaunchParent?.animateBackToFeedListFromReading()
                finish()
            }

            OverlayRightAction.RETURN_TO_MAIN -> {
                // Direct launches need a real list activity underneath before we exit.
                val i = Intent(this, Main::class.java)
                i.flags = Intent.FLAG_ACTIVITY_CLEAR_TOP
                startActivity(i)
                finish()
            }

            OverlayRightAction.FINISH_READING -> finish()

            OverlayRightAction.NEXT_UNREAD -> nextUnread()
        }
    }

    /**
     * Search our set of stories for the next unread one.
     */
    private fun nextUnread() {
        // Reading.kt records taps on main before dispatching work, so a slow Next cannot undo a newer Previous.
        cancelUnreadSearch()
        val intentGeneration = navigationIntentGeneration
        clearCurrentStoryPins()
        unreadSearchActive = true

        // if we somehow got tapped before construction or are running during destruction, stop and
        // let either finish. search will happen when the cursor is pushed.
        val adapter = readingAdapter ?: return
        if (pager == null || stopLoading || isFinishing || isDestroyed) return
        val currentIndex = requestedReadingPosition()
        // Reading.kt only retries on a new batch after this search actually needs more stories.
        unreadSearchActive = false
        lifecycleScope.executeAsyncTask(
            doInBackground = { findNextUnreadHash(adapter, currentIndex) },
            onPostExecute = { targetHash ->
                if (intentGeneration != navigationIntentGeneration || stopLoading || isFinishing || isDestroyed) {
                    if (BuildConfig.DEBUG) Log.d("NB.Reader", "page_search_discarded")
                    return@executeAsyncTask
                }
                // Reading.kt resolves by hash again: a sync batch may have reordered the adapter during the search.
                val position = targetHash?.let { readingAdapter?.findHash(it) } ?: -1
                if (position >= 0) {
                    navigateToStory(position)
                } else if (unreadCount > 0) {
                    unreadSearchActive = true
                    checkStoryCount((readingAdapter?.count ?: 0) + 1)
                }
            },
        )
    }

    private fun findNextUnreadHash(adapter: ReadingAdapter, currentIndex: Int): String? {
        for (candidate in currentIndex + 1 until adapter.count) {
            val story = adapter.getStory(candidate) ?: return null
            if (!story.read) return story.storyHash
        }
        for (candidate in currentIndex - 1 downTo 0) {
            val story = adapter.getStory(candidate) ?: return null
            if (!story.read) return story.storyHash
        }
        return null
    }

    private fun cancelUnreadSearch() {
        navigationIntentGeneration++
        unreadSearchActive = false
    }

    /**
     * Click handler for the lefthand overlay nav button.
     */
    private fun overlayLeftClick() {
        cancelUnreadSearch()
        if (preparedPageNavigation?.isPreparing == true) {
            val target = preparedPageNavigation?.requestedTarget ?: return
            val backHash = if (target.isHistoryBack) {
                synchronized(pageHistory) {
                    val index = pageHistory.indexOfLast { it.storyHash == target.storyHash }
                    pageHistory.getOrNull(index - 1)?.storyHash
                }
            } else {
                preparedPageNavigation?.outgoingTarget?.storyHash
            }
            val position = backHash?.let { readingAdapter?.findHash(it) } ?: -1
            if (position >= 0) navigateToStory(position, isHistoryBack = target.isHistoryBack)
            return
        }
        val targetPosition = getLastReadPosition(false)
        if (targetPosition != -1) {
            clearCurrentStoryPins()
            navigateToStory(targetPosition, isHistoryBack = true)
        } else {
            Log.e(this.javaClass.name, "reading history contained item not found in cursor.")
        }
    }

    /**
     * Get the pager position of the last story read during this activity or -1 if there is nothing
     * in the history.
     *
     * @param trimHistory optionally trim the history of the currently displayed page iff the
     * back button has been pressed.
     */
    private fun getLastReadPosition(trimHistory: Boolean): Int {
        synchronized(pageHistory) {
            // the last item is always the currently shown page, do not count it
            if (pageHistory.size < 2) {
                return -1
            }

            val targetStory = pageHistory[pageHistory.size - 2]
            val targetPosition = readingAdapter!!.getPosition(targetStory)
            if (trimHistory && targetPosition != -1) {
                pageHistory.removeAt(pageHistory.size - 1)
            }
            return targetPosition
        }
    }

    /**
     * Click handler for the progress indicator on the righthand overlay nav button.
     */
    private fun overlayProgressCountClick() {
        if (preparedPageNavigation?.isPreparing == true) return
        showUnreadSnackbar()
    }

    fun isActiveReadingFragment(fragment: ReadingItemFragment): Boolean = readingFragment === fragment

    fun activeFeedBandColor(feedId: String? = currentReadingStory()?.feedId): Int? {
        if (feedId.isNullOrEmpty()) return null
        val feed = dbHelper.getFeed(feedId) ?: return null
        return ReaderToastCardView.bandColorFromHex(feed.faviconColor)
    }

    private fun updateReaderToastBottomMargin() {
        val params = binding.readingToastCard.layoutParams as? CoordinatorLayout.LayoutParams ?: return
        val navBarBottom =
            ViewCompat.getRootWindowInsets(binding.root)
                ?.getInsets(WindowInsetsCompat.Type.navigationBars())
                ?.bottom ?: 0
        val overlayVisible = binding.contentBottomOverlay.visibility == View.VISIBLE && binding.contentBottomOverlay.alpha > 0.1f
        val extraClearance = UIUtils.dp2px(this, 10)
        val baseBottom =
            if (overlayVisible) {
                val rootHeight = binding.root.height
                val overlayTop = binding.contentBottomOverlay.top
                if (rootHeight > 0 && overlayTop > 0 && overlayTop < rootHeight) {
                    (rootHeight - overlayTop) + extraClearance
                } else {
                    val measured = binding.contentBottomOverlay.height
                    navBarBottom + (if (measured > 0) measured else UIUtils.dp2px(this, 44)) + UIUtils.dp2px(this, 12) + extraClearance
                }
            } else {
                navBarBottom + UIUtils.dp2px(this, 14)
            }
        params.bottomMargin = maxOf(baseBottom, listenMiniPlayerInsetPx + extraClearance)
        binding.readingToastCard.layoutParams = params
    }

    fun showReaderToast(
        title: String,
        subtitle: String? = null,
        style: ReaderToastCardView.Style = ReaderToastCardView.Style.INFO,
        accentColor: Int? = activeFeedBandColor(),
        onCancel: (() -> Unit)? = null,
        showsDismissButton: Boolean = (style == ReaderToastCardView.Style.ERROR),
        autoDismissMs: Long = 0L,
    ) {
        if (isFinishing || isDestroyed) return
        isShowingUnreadToast = false
        updateReaderToastBottomMargin()
        binding.readingToastCard.bringToFront()
        binding.readingToastCard.show(
            title = title,
            subtitle = subtitle,
            style = style,
            accentColor = accentColor,
            onCancel = onCancel,
            showsDismissButton = showsDismissButton,
            autoDismissMs = autoDismissMs,
            theme = prefsRepo.getResolvedTheme(this),
        )
    }

    fun hideReaderToast(animated: Boolean = true, onlyIfLoading: Boolean = false) {
        if (onlyIfLoading && binding.readingToastCard.style != ReaderToastCardView.Style.LOADING) {
            return
        }
        isShowingUnreadToast = false
        binding.readingToastCard.hide(animated = animated)
    }

    private fun showUnreadSnackbar() {
        val count = unreadCount
        val unreadText = getString(if (count == 1) R.string.overlay_count_toast_1 else R.string.overlay_count_toast_N)
        val message = String.format(unreadText, count)
        // Reading.kt presents unread progress tap feedback in the unified 6F Top Band-Strip card.
        showReaderToast(
            title = message,
            subtitle = null,
            style = ReaderToastCardView.Style.INFO,
            accentColor = activeFeedBandColor(),
            onCancel = null,
            showsDismissButton = false,
            autoDismissMs = 1500L,
        )
        isShowingUnreadToast = true
    }

    private fun updateUnreadSnackbarIfVisible() {
        if (!isShowingUnreadToast || binding.readingToastCard.visibility != View.VISIBLE) return
        val count = unreadCount
        val unreadText = getString(if (count == 1) R.string.overlay_count_toast_1 else R.string.overlay_count_toast_N)
        showReaderToast(
            title = String.format(unreadText, count),
            subtitle = null,
            style = ReaderToastCardView.Style.INFO,
            accentColor = activeFeedBandColor(),
            onCancel = null,
            showsDismissButton = false,
            autoDismissMs = 1500L,
        )
        isShowingUnreadToast = true
    }

    private fun overlaySendClick() {
        if (preparedPageNavigation?.isPreparing == true) return
        if (readingAdapter == null || pager == null) return
        feedUtils.sendStoryUrl(currentReadingStory(), this)
    }

    private fun overlayTextClick() {
        if (preparedPageNavigation?.isPreparing == true) return
        val item = readingFragment ?: return
        item.switchSelectedViewMode()
    }

    private fun openStorySettingsMenu(anchor: View) {
        if (preparedPageNavigation?.isPreparing == true) return
        readingFragment?.showStoryContextMenu(anchor)
    }

    protected val readingFragment: ReadingItemFragment?
        get() =
            if (readingAdapter == null || pager == null) {
                null
            } else {
                readingAdapter!!.getActiveItem() ?: readingAdapter!!.getExistingItem(pager!!.currentStoryPosition)
            }

    /** A story switched its own view (Listen showing the full article), so the Text button follows it. */
    fun refreshViewModeControls() = updateOverlayText()

    fun viewModeChanged() {
        var frag = readingAdapter!!.getExistingItem(pager!!.currentStoryPosition)
        frag?.viewModeChanged()
        // fragments to the left or the right may have already preloaded content and need to also switch
        frag = readingAdapter!!.getExistingItem(pager!!.currentStoryPosition - 1)
        frag?.viewModeChanged()
        frag = readingAdapter!!.getExistingItem(pager!!.currentStoryPosition + 1)
        frag?.viewModeChanged()
        updateOverlayText()
    }

    fun initialStoryScrollPosRel(storyHash: String): Float =
        if (this.storyHash == storyHash) {
            restoredStoryScrollPosRel
        } else {
            0f
        }

    override fun onKeyDown(
        keyCode: Int,
        event: KeyEvent,
    ): Boolean =
        if (isVolumeKeyNavigationEvent(keyCode)) {
            processVolumeKeyNavigationEvent(keyCode)
            true
        } else if (KeyboardManager.hasHardwareKeyboard(this)) {
            val isKnownKeyCode = keyboardManager.isKnownKeyCode(keyCode)
            if (isKnownKeyCode) {
                true
            } else {
                super.onKeyDown(keyCode, event)
            }
        } else {
            super.onKeyDown(keyCode, event)
        }

    private fun isVolumeKeyNavigationEvent(keyCode: Int): Boolean =
        volumeKeyNavigation != VolumeKeyNavigation.OFF &&
            (keyCode == KeyEvent.KEYCODE_VOLUME_DOWN || keyCode == KeyEvent.KEYCODE_VOLUME_UP)

    private fun processVolumeKeyNavigationEvent(keyCode: Int) {
        if (keyCode == KeyEvent.KEYCODE_VOLUME_DOWN &&
            volumeKeyNavigation == VolumeKeyNavigation.DOWN_NEXT ||
            keyCode == KeyEvent.KEYCODE_VOLUME_UP &&
            volumeKeyNavigation == VolumeKeyNavigation.UP_NEXT
        ) {
            nextStory()
        } else {
            previousStory()
        }
    }

    private fun nextStory() {
        cancelUnreadSearch()
        if (pager == null) return
        clearCurrentStoryPins()
        val nextPosition = requestedReadingPosition() + 1
        if (nextPosition < readingAdapter!!.count) {
            try {
                navigateToStory(nextPosition)
            } catch (_: Exception) {
                // Just in case cursor changes.
            }
        }
    }

    private fun previousStory() {
        cancelUnreadSearch()
        if (pager == null) return
        clearCurrentStoryPins()
        val nextPosition = requestedReadingPosition() - 1
        if (nextPosition >= 0) {
            try {
                navigateToStory(nextPosition)
            } catch (e: Exception) {
                // Just in case cursor changes.
            }
        }
    }

    private fun requestedReadingPosition(): Int =
        preparedPageNavigation?.requestedTarget?.let { readingAdapter?.findHash(it.storyHash) }
            ?.takeIf { it >= 0 } ?: pager?.currentStoryPosition ?: 0

    override fun onKeyUp(
        keyCode: Int,
        event: KeyEvent,
    ): Boolean {
        // Required to prevent the default sound playing when the volume key is pressed
        return if (isVolumeKeyNavigationEvent(keyCode)) {
            true
        } else if (KeyboardManager.hasHardwareKeyboard(this)) {
            val handledKeyCode = keyboardManager.onKeyUp(keyCode, event)
            if (handledKeyCode) {
                true
            } else {
                super.onKeyUp(keyCode, event)
            }
        } else {
            super.onKeyUp(keyCode, event)
        }
    }

    private fun triggerMarkStoryReadBehavior(story: Story) {
        cancelStoryDwell()
        pendingDwellStory = story
        if (story.read) {
            logReaderRestore("markBehavior skipped alreadyRead ${storyDebug(story)}")
            return
        }
        if (readerIsPaused || waitingForPreparedEntrance || waitingForInitialArticle || isRestoringState || isFinishing || isDestroyed) return

        val delayMillis = markStoryReadBehavior.getDelayMillis()
        logReaderRestore("markBehavior story=${storyDebug(story)} delayMs=$delayMillis")
        if (delayMillis >= 0) {
            markStoryReadJob = createMarkStoryReadJob(story, delayMillis)
            markStoryReadJob?.start()
        }
    }

    private fun cancelStoryDwell(clearStory: Boolean = false) {
        markStoryReadJob?.cancel()
        markStoryReadJob = null
        if (clearStory) pendingDwellStory = null
    }

    private fun resumeStoryDwell() {
        val story = pendingDwellStory ?: return
        if (currentReadingStory()?.storyHash == story.storyHash) triggerMarkStoryReadBehavior(story)
    }

    private fun createMarkStoryReadJob(
        story: Story,
        delayMillis: Long,
    ): Job =
        lifecycleScope.launch(start = CoroutineStart.LAZY) {
            delay(delayMillis)
            if (isActive && !readerIsPaused && !waitingForPreparedEntrance && !waitingForInitialArticle && !isRestoringState &&
                !isFinishing && !isDestroyed && pendingDwellStory?.storyHash == story.storyHash
            ) markStoryAsRead(story)
        }

    fun markStoryAsRead(story: Story) {
        logReaderRestore("markStoryAsRead story=${storyDebug(story)} loadNext=${prefsRepo.loadNextOnMarkRead()}")
        rememberStoryReadState(story, true)
        val readTimesJson = readTimeTracker.drainReadTimesForMarkedStory(story.storyHash)
        feedUtils.syncStoryAsRead(story, this, readTimesJson)
    }

    fun markStoryUnread(story: Story) {
        rememberStoryReadState(story, false)
        feedUtils.markStoryUnread(story, this)
    }

    private fun rememberStoryReadState(story: Story, isRead: Boolean) {
        if (pendingDwellStory?.storyHash != story.storyHash && currentReadingStory()?.storyHash != story.storyHash) return
        recentlyMarkedStory = story.copyForBundle().apply { read = isRead }
        if (restoredCurrentStory?.storyHash == story.storyHash) restoredCurrentStory = recentlyMarkedStory
        cancelStoryDwell(clearStory = true)
    }

    private fun clearCurrentStoryPins() {
        restoredCurrentStory = null
        recentlyMarkedStory = null
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if (
            event.actionMasked == MotionEvent.ACTION_DOWN ||
            event.actionMasked == MotionEvent.ACTION_MOVE ||
            event.actionMasked == MotionEvent.ACTION_UP
        ) {
            readTimeTracker.recordActivity()
        }

        return super.dispatchTouchEvent(event)
    }

    override fun onKeyboardEvent(event: KeyboardEvent) {
        if (preparedPageNavigation?.isPreparing == true &&
            event != KeyboardEvent.NextStory && event != KeyboardEvent.PreviousStory && event != KeyboardEvent.NextUnreadStory
        ) return
        when (event) {
            KeyboardEvent.NextStory -> nextStory()
            KeyboardEvent.PreviousStory -> previousStory()
            KeyboardEvent.NextUnreadStory -> nextUnread()
            KeyboardEvent.OpenInBrowser -> readingFragment?.openBrowser()
            KeyboardEvent.OpenStoryTrainer -> readingFragment?.openStoryTrainer()
            KeyboardEvent.SaveUnsaveStory -> readingFragment?.switchStorySavedState(true)
            KeyboardEvent.ScrollToComments -> readingFragment?.scrollToComments()
            KeyboardEvent.ShareStory -> readingFragment?.openShareDialog()
            KeyboardEvent.ToggleReadUnread -> readingFragment?.switchMarkStoryReadState(true)
            KeyboardEvent.ToggleTextView -> readingFragment?.switchSelectedViewMode()
            KeyboardEvent.Tutorial -> readingFragment?.showStoryShortcuts()
            KeyboardEvent.PageDown ->
                readingFragment?.scrollVerticallyBy(UIUtils.dp2px(this, VERTICAL_SCROLL_DISTANCE_DP))

            KeyboardEvent.PageUp ->
                readingFragment?.scrollVerticallyBy(UIUtils.dp2px(this, -VERTICAL_SCROLL_DISTANCE_DP))

            else -> {}
        }
    }

    /**
     * Overrides the [Reading] finish method and
     * passes back the last read item position from the pager
     */
    override fun finish() {
        cancelStoryDwell(clearStory = true)
        cancelUnreadSearch()
        if (!allowImmediateFinish && shouldAnimateReaderBackFinish()) {
            completeInteractiveReaderBackSwipe()
            return
        }
        // In a tablet split the story list already follows this reader (onPageSelected), and
        // another story replacing this one finishes it too, so skip the return bookkeeping that
        // would scroll the list back to this story.
        val isInSplit = StorySplitView.isInSplit(this)
        if (!isInSplit) prepareStoryListForReturn()
        flushAndStopReadTimeTracking()
        setResult(
            RESULT_OK,
            Intent().apply {
                putExtra(EXTRA_TOOLBAR_HIDDEN, toolbarVisibleFraction == 0f)
                pager?.currentStoryPosition?.let { pagerPosition ->
                    val visibleStory = currentReadingStory()
                    val position = visibleStory?.storyHash?.let { readingAdapter?.findHash(it) }
                        ?.takeIf { it >= 0 } ?: pagerPosition
                    com.newsblur.util.Log
                        .d(this@Reading.javaClass.name, "Finish reading at position $position")
                    putExtra(LAST_READING_POS, position)
                    (visibleStory ?: readingAdapter?.getStory(position))?.storyHash?.let { storyHash ->
                        if (!isInSplit) putExtra(LAST_READING_STORY_HASH, storyHash)
                    }
                }
            },
        )
        super.finish()
        if (suppressNextExitTransition) {
            PendingTransitionUtils.overrideNoExitTransition(this)
        }
        suppressNextExitTransition = false
        allowImmediateFinish = false
    }

    private fun beginReadTimeTracking(storyHash: String?) {
        if (storyHash.isNullOrBlank() || waitingForPreparedEntrance || waitingForInitialArticle) return

        val previousStoryHash = readTimeTracker.currentStoryHash
        if (previousStoryHash != null && previousStoryHash != storyHash) {
            readTimeTracker.harvestCurrentStory()
        }

        readTimeTracker.startTracking(storyHash)
        ensureReadTimeTickJob()
    }

    private fun resumeCurrentStoryReadTimeTracking() {
        val currentStory = currentReadingStory()
        beginReadTimeTracking(currentStory?.storyHash)
    }

    private fun ensureReadTimeTickJob() {
        if (readTimeTickJob?.isActive == true) return

        readTimeTickJob =
            lifecycleScope.launch(Dispatchers.Default) {
                while (isActive) {
                    delay(1_000L)
                    readTimeTracker.tick()
                }
            }
    }

    private fun flushStoryReadTimes() {
        readTimeTracker.harvestCurrentStory()
        val readTimesJson = readTimeTracker.drainQueuedReadTimesJson()
        feedUtils.flushStoryReadTimes(this, readTimesJson, sendImmediately = true)
    }

    private fun flushAndStopReadTimeTracking() {
        readTimeTickJob?.cancel()
        readTimeTickJob = null
        flushStoryReadTimes()
        readTimeTracker.stopTracking()
    }

    private fun shouldAnimateReaderBackFinish(): Boolean = isInteractiveReaderBackEnabled() && !isFinishing

    // StorySplitView.kt keeps paired readers opaque even when expanded, so they cannot reveal
    // the story list underneath with Reading.kt's phone swipe animation.
    private fun isInteractiveReaderBackEnabled(): Boolean =
        this::binding.isInitialized && !isTaskRoot && !StorySplitView.isInSplit(this) &&
            !StorySplitView.isPairedReader(this)

    private fun supportsPredictiveReaderBack(): Boolean {
        val gestureInsets = ViewCompat.getRootWindowInsets(binding.root)?.getInsets(WindowInsetsCompat.Type.systemGestures())
        val hasSystemBackGesture = gestureInsets != null && (gestureInsets.left > 0 || gestureInsets.right > 0)
        return readerUsesSystemBackGesture(Build.VERSION.SDK_INT, hasSystemBackGesture)
    }

    private fun beginInteractiveReaderBackSwipe() {
        prepareStoryListForReturn()
        interactiveBackSurface().animate().cancel()
    }

    private fun prepareStoryListForReturn() {
        currentReadingStory()?.storyHash?.let { storyHash ->
            ItemsList.peekReadingLaunchParent(taskId)?.prepareReturnToStory(storyHash)
        }
    }

    private fun updateInteractiveReaderBackSwipe(offsetPx: Float) {
        val surface = interactiveBackSurface()
        var clampedOffset = offsetPx.coerceAtLeast(0f)
        val width = surface.width
        if (width > 0) {
            clampedOffset = clampedOffset.coerceAtMost(width.toFloat())
        }
        // The offset counts toward the end edge, so the reader slides left in right-to-left layouts.
        surface.translationX = clampedOffset * UIUtils.towardEndSign(this)
    }

    // Reading.kt follows the system back swipe from the start edge, the right edge in Arabic and Hebrew.
    private fun readerBackSwipeEdge(): Int = if (UIUtils.towardEndSign(this) < 0f) BackEventCompat.EDGE_RIGHT else BackEventCompat.EDGE_LEFT

    private fun cancelInteractiveReaderBackSwipe() {
        animateInteractiveReaderBackSwipe(0f, finishWhenComplete = false)
    }

    private fun completeInteractiveReaderBackSwipe() {
        prepareStoryListForReturn()
        cancelStoryDwell(clearStory = true)
        cancelUnreadSearch()
        val surface = interactiveBackSurface()
        preparedPageNavigation?.cancel(releaseSnapshot = false)
        readerPageSnapshot?.freezeForExit()
        // Reading.kt must disarm pending entrances before the committed Back animation starts.
        waitingForPreparedEntrance = false
        waitingForInitialArticle = false
        preparedEntranceTimeout?.let(surface::removeCallbacks)
        preparedEntranceTimeout = null
        dismissPreparedEntranceToast()
        val slideDistance =
            if (surface.width > 0) {
                surface.width.toFloat()
            } else {
                resources.displayMetrics.widthPixels.toFloat()
            }
        val targetTranslation = slideDistance * UIUtils.towardEndSign(this)
        animateInteractiveReaderBackSwipe(targetTranslation, finishWhenComplete = true)
    }

    private fun animateInteractiveReaderBackSwipe(
        targetTranslationX: Float,
        finishWhenComplete: Boolean,
    ) {
        interactiveBackSurface()
            .animate()
            .translationX(targetTranslationX)
            .setDuration(READING_BACK_SWIPE_SETTLE_DURATION_MS)
            .setInterpolator(READING_BACK_SWIPE_INTERPOLATOR)
            .withEndAction {
                if (finishWhenComplete) {
                    suppressNextExitTransition = true
                    allowImmediateFinish = true
                    finish()
                } else {
                    resetInteractiveReaderBackSwipe(cancelAnimation = false)
                }
            }.start()
    }

    private fun resetInteractiveReaderBackSwipe(cancelAnimation: Boolean) {
        val surface = interactiveBackSurface()
        if (cancelAnimation) {
            surface.animate().cancel()
        }
        surface.translationX = 0f
    }

    private fun interactiveBackSurface(): View {
        if (interactiveBackSurface == null) {
            interactiveBackSurface = findViewById(android.R.id.content)
        }
        return interactiveBackSurface!!
    }

    private fun updateBackSwipeGestureExclusion() {
        if (!this::binding.isInitialized) return
        val edgeView = binding.readingBackSwipeEdge
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return
        edgeView.systemGestureExclusionRects =
            if (!supportsPredictiveReaderBack() &&
                isInteractiveReaderBackEnabled() &&
                edgeView.width > 0 &&
                edgeView.height > 0
            ) {
                listOf(Rect(0, 0, edgeView.width, edgeView.height))
            } else {
                emptyList()
            }
    }

    private fun logReaderRestore(message: String) {
        com.newsblur.util.Log
            .d(this.javaClass.name, "reader_restore $message")
    }

    private fun logReaderRestoreMismatch(
        phase: String,
        activeStory: Story?,
        pagerStory: Story?,
    ) {
        val activeHash = activeStory?.storyHash
        val pagerHash = pagerStory?.storyHash
        if (activeHash.isNullOrBlank() || pagerHash.isNullOrBlank() || activeHash == pagerHash) return

        logReaderRestore(
            "mismatch phase=$phase active=${storyDebug(activeStory)} pager=${storyDebug(pagerStory)} " +
                "storyHash=$storyHash restored=${storyDebug(restoredCurrentStory)} " +
                "pagerIndex=${pager?.currentStoryPosition ?: -1} count=${readingAdapter?.count ?: -1} " +
                "mark=$markStoryReadBehavior loadNext=${prefsRepo.loadNextOnMarkRead()} fs=${feedSetDebug()}",
        )
    }

    private fun restoreDebug(restore: ReadingConfigChangeRestore?): String =
        restore?.let { "${it.storyHash}@${it.scrollPosRel}:${storyDebug(it.story)}" } ?: "null"

    private fun storyDebug(story: Story?): String = story?.let { "${it.storyHash}:${if (it.read) "read" else "unread"}" } ?: "null"

    private fun storiesDebug(stories: List<Story>): String =
        stories
            .take(3)
            .joinToString(",") { storyDebug(it) }

    private fun feedSetDebug(): String =
        fs?.let { feedSet ->
            when {
                feedSet.isAllNormal -> "all"
                feedSet.isFolder -> "folder:${feedSet.folderName}:${feedSet.multipleFeeds?.size ?: 0}"
                feedSet.isSingleNormal -> "feed:${feedSet.singleFeed}"
                feedSet.isAllSaved -> "saved"
                feedSet.isAllHighlights -> "highlights"
                feedSet.isAllRead -> "read"
                feedSet.isGlobalShared -> "global-shared"
                feedSet.isInfrequent -> "infrequent"
                feedSet.isTrending -> "trending:${feedSet.trendingType}"
                feedSet.isDailyBriefing -> "daily-briefing"
                else -> feedSet.toCompactSerial().take(80)
            }
        } ?: "null"

    private inner class ReadingBackSwipeTouchListener : View.OnTouchListener {
        private val touchSlopPx = ViewConfiguration.get(this@Reading).scaledTouchSlop
        private val minimumFlingVelocityPx = ViewConfiguration.get(this@Reading).scaledMinimumFlingVelocity
        private var velocityTracker: VelocityTracker? = null
        private var downRawX = 0f
        private var downRawY = 0f
        private var isDragging = false

        override fun onTouch(
            view: View,
            event: MotionEvent,
        ): Boolean {
            if (supportsPredictiveReaderBack()) return false
            if (!isInteractiveReaderBackEnabled()) return false

            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    isDragging = false
                    downRawX = event.rawX
                    downRawY = event.rawY
                    resetVelocityTracker()
                    velocityTracker = VelocityTracker.obtain()
                    trackMovement(event)
                    return true
                }

                MotionEvent.ACTION_MOVE -> {
                    trackMovement(event)
                    // deltaX counts toward the end edge, so the swipe mirrors in right-to-left layouts.
                    val deltaX = (event.rawX - downRawX) * UIUtils.towardEndSign(this@Reading)
                    val deltaY = event.rawY - downRawY
                    if (!isDragging &&
                        deltaX > touchSlopPx &&
                        deltaX > kotlin.math.abs(deltaY) * READING_BACK_SWIPE_DIRECTION_RATIO
                    ) {
                        isDragging = true
                        beginInteractiveReaderBackSwipe()
                    }
                    if (isDragging) {
                        updateInteractiveReaderBackSwipe(deltaX)
                    }
                    return true
                }

                MotionEvent.ACTION_UP -> {
                    if (isDragging) {
                        val totalDeltaX = ((event.rawX - downRawX) * UIUtils.towardEndSign(this@Reading)).coerceAtLeast(0f)
                        val shouldComplete =
                            totalDeltaX >= view.rootView.width * READING_BACK_SWIPE_TRIGGER_RATIO ||
                                getXVelocity() > minimumFlingVelocityPx * 4f
                        if (shouldComplete) {
                            if (prefsRepo.getReaderGesture("reader_left_edge", "back") == "previous") {
                                resetInteractiveReaderBackSwipe(cancelAnimation = true)
                                previousStory()
                            } else {
                                completeInteractiveReaderBackSwipe()
                            }
                        } else {
                            cancelInteractiveReaderBackSwipe()
                        }
                    } else {
                        view.performClick()
                    }
                    resetGestureState()
                    return true
                }

                MotionEvent.ACTION_CANCEL -> {
                    if (isDragging) {
                        cancelInteractiveReaderBackSwipe()
                    }
                    resetGestureState()
                    return true
                }
            }

            return false
        }

        private fun getXVelocity(): Float {
            val tracker = velocityTracker ?: return 0f
            tracker.computeCurrentVelocity(1000)
            return tracker.xVelocity * UIUtils.towardEndSign(this@Reading)
        }

        private fun trackMovement(event: MotionEvent) {
            val tracker = velocityTracker ?: return
            val screenEvent = MotionEvent.obtain(event)
            screenEvent.offsetLocation(event.rawX - event.x, event.rawY - event.y)
            tracker.addMovement(screenEvent)
            screenEvent.recycle()
        }

        private fun resetGestureState() {
            isDragging = false
            resetVelocityTracker()
        }

        private fun resetVelocityTracker() {
            velocityTracker?.recycle()
            velocityTracker = null
        }
    }

    companion object {
        const val EXTRA_FEEDSET = "feed_set"
        const val EXTRA_STORY_HASH = "story_hash"
        const val EXTRA_STORY = "story"
        const val EXTRA_TOOLBAR_HIDDEN = "reader_toolbar_hidden"
        private const val BUNDLE_STARTING_UNREAD = "starting_unread"
        private const val BUNDLE_CURRENT_SCROLL_POS_REL = "current_scroll_pos_rel"
        private const val BUNDLE_CURRENT_STORY = "current_story"
        private const val BUNDLE_PARKED = "parked"

        /** special value for starting story hash that jumps to the first unread.  */
        const val FIND_FIRST_UNREAD = "FIND_FIRST_UNREAD"
        private const val OVERLAY_ELEVATION_DP = 1.5f

        // Reading.kt's fade for a reader opening in a tablet split, as the iPad fades its first story.
        private const val SPLIT_READER_FADE_MS = 140L
        private const val SPLIT_READER_FADE_TIMEOUT_MS = 1_500L

        // How long the system's slide of a new reader pane into place takes, give or take.
        private const val SPLIT_READER_SLIDE_MS = 350L

        /** The minimum screen width (in DP) needed to show all the overlay controls.  */
        private const val OVERLAY_MIN_WIDTH_DP = 355

        const val LAST_READING_POS = "last_reading_pos"
        const val LAST_READING_STORY_HASH = "last_reading_story_hash"
        private const val READING_BACK_SWIPE_TRIGGER_RATIO = 0.33f
        private const val READING_BACK_SWIPE_DIRECTION_RATIO = 1.2f
        private const val READING_BACK_SWIPE_SETTLE_DURATION_MS = 180L
        private val READING_BACK_SWIPE_INTERPOLATOR = DecelerateInterpolator()

        // The most recently resumed reader. It outlives the story list beside it in a tablet split
        // across rotation, so ItemsList.java asks here rather than keeping its own reference.
        private var latestReaderRef = WeakReference<Reading>(null)

        /** ItemsList.java waits for this task's reader to close before restoring feeds beside titles. */
        @JvmStatic
        fun peekReader(taskId: Int): Reading? =
            latestReaderRef.get()?.takeIf { !it.isFinishing && !it.isDestroyed && it.taskId == taskId }

        /**
         * The reader showing in the reader pane of a tablet split in [taskId] (StorySplitView.kt),
         * if any, never one in another NewsBlur window. Split state is checked on each call
         * because a reader can enter or leave a split without being resumed again, such as when a
         * foldable opens with a story on screen.
         */
        @JvmStatic
        fun peekSplitReader(taskId: Int): Reading? =
            latestReaderRef.get()?.takeIf { reader ->
                !reader.isFinishing && !reader.isDestroyed && reader.taskId == taskId && StorySplitView.isInSplit(reader)
            }
    }
}
