package com.newsblur.fragment

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.print.PrintAttributes
import android.print.PrintManager
import com.google.android.material.button.MaterialButton
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.icu.text.MessageFormat
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.style.StyleSpan
import android.util.Log
import android.view.ContextMenu
import android.view.ContextMenu.ContextMenuInfo
import android.view.LayoutInflater
import android.view.Menu
import android.view.MenuItem
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView.HitTestResult
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.appcompat.widget.PopupMenu
import androidx.core.content.ContextCompat
import androidx.core.view.doOnNextLayout
import androidx.core.view.doOnPreDraw
import androidx.core.view.isVisible
import androidx.fragment.app.DialogFragment
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.webkit.WebViewAssetLoader
import com.google.android.material.chip.Chip
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.snackbar.Snackbar
import com.newsblur.R
import com.newsblur.relevance.RelevanceViews
import com.newsblur.activity.FeedItemsList
import com.newsblur.activity.Reading
import com.newsblur.askai.AskAiBottomSheetFragment
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.databinding.FragmentReadingitemBinding
import com.newsblur.databinding.ReadingItemActionsBinding
import com.newsblur.delegate.ReadingStoryMenuPopup
import com.newsblur.design.ListenPalette
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.di.IconLoader
import com.newsblur.di.StoryImageCache
import com.newsblur.domain.Classifier
import com.newsblur.domain.PromptClassifierMatch
import com.newsblur.domain.CustomIcon
import com.newsblur.domain.Story
import com.newsblur.image.StoryImageViewerHost
import com.newsblur.keyboard.KeyboardManager
import com.newsblur.listen.ListenManager
import com.newsblur.listen.ListenPhase
import com.newsblur.listen.ListenStoryFollower
import com.newsblur.listen.ListenUiState
import com.newsblur.network.APIConstants.NULL_STORY_TEXT
import com.newsblur.network.StoryApi
import com.newsblur.preference.ListenPreferences
import com.newsblur.preference.PrefsRepo
import com.newsblur.repository.StoryRepository
import com.newsblur.service.NbSyncManager.UPDATE_INTEL
import com.newsblur.service.NbSyncManager.UPDATE_SOCIAL
import com.newsblur.service.NbSyncManager.UPDATE_STORY
import com.newsblur.service.NbSyncManager.UPDATE_STORY_CONTENT
import com.newsblur.service.NbSyncManager.UPDATE_TEXT
import com.newsblur.util.AppConstants
import com.newsblur.util.AppConstants.READING_BASE_URL
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.DefaultFeedView
import com.newsblur.util.EdgeToEdgeUtil.applyReaderFooterInsetTo
import com.newsblur.util.FeedSet
import com.newsblur.util.FeedUtils
import com.newsblur.util.FileCache
import com.newsblur.util.Font
import com.newsblur.util.ImageLoader
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReadingTextSize
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryButtonLayout
import com.newsblur.util.StorySharingService
import com.newsblur.util.StoryChangesState
import com.newsblur.util.StoryClusterBadgeViewBinder
import com.newsblur.util.StoryClusterDisplayDecision
import com.newsblur.util.StoryClusterNavigationDecision
import com.newsblur.util.StoryClusterNavigationTarget
import com.newsblur.util.StoryClusterThemeStyle
import com.newsblur.util.StorySplitView
import com.newsblur.util.StoryHeaderFacts
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryHeaderLead
import com.newsblur.util.StoryUtil
import com.newsblur.util.StoryUtils
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.UIUtils
import com.newsblur.util.executeAsyncTask
import com.newsblur.view.ReaderToastCardView
import com.newsblur.view.ReadingScrollView
import com.newsblur.view.StoryThumbnailView
import com.newsblur.view.removeChildrenForReuse
import com.newsblur.viewModel.ReadingItemViewModel
import com.newsblur.web.NewsblurWebview
import com.newsblur.web.WebviewActionType
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean
import java.util.regex.Pattern
import javax.inject.Inject
import kotlin.math.abs
import kotlin.math.roundToInt

@AndroidEntryPoint
class ReadingItemFragment :
    NbFragment(),
    PopupMenu.OnMenuItemClickListener,
    ReadingScrollView.ScrollChangeListener {
    @Inject
    lateinit var storyApi: StoryApi

    @Inject
    lateinit var teamApi: com.newsblur.team.TeamApi

    @Inject
    lateinit var dbHelper: BlurDatabaseHelper

    @Inject
    lateinit var feedUtils: FeedUtils

    @Inject
    lateinit var storyRepository: StoryRepository

    @Inject
    @IconLoader
    lateinit var iconLoader: ImageLoader

    @Inject
    @StoryImageCache
    lateinit var storyImageCache: FileCache

    @Inject
    @com.newsblur.di.ImageOkHttpClient
    lateinit var imageViewerClient: okhttp3.OkHttpClient

    private var storyImageViewer: com.newsblur.image.StoryImageViewer? = null
    private var clearBottomInsetListener: Runnable? = null

    // When a photo started opening on StoryImageViewerHost.kt, which holds off a second tap until the host shows it.
    private var storyImageHostLaunchedAt = 0L

    // The StoryImageViewerHost.kt hand-off this reader is waiting on, if any.
    private var storyImageHostToken: String? = null

    @Inject
    lateinit var prefsRepo: PrefsRepo

    @Inject
    lateinit var assetLoader: WebViewAssetLoader

    @Inject
    lateinit var listenManager: ListenManager

    @Inject
    lateinit var listenPreferences: ListenPreferences

    // ReadingItemFragment.kt follows Listen through this story: highlights, gentle scrolling, paragraph taps.
    private var listenFollower: ListenStoryFollower? = null
    private var lastStoryButtonRows: List<List<Int>>? = null
    private var listenRowSize = 0
    private var scrollTouching = false
    private var listenShowedText = false

    // The audio file Listen's player has loaded and how it's going, for storyMedia.js's cards in this story.
    private var mediaCardState = MediaCardState(url = null, state = "")
    private var lastScrollTouchAt = 0L

    @JvmField
    var story: Story? = null

    private var fs: FeedSet? = null
    private var feedColor: String? = null
    private var feedTitle: String? = null
    private var feedFade: String? = null
    private var feedBorder: String? = null
    private var feedIconUrl: String? = null
    private var faviconText: String? = null
    private var classifier: Classifier? = null
    private var displayFeedDetails = false
    private var userId: String? = null
    private var enableHighlights = false

    var selectedViewMode: DefaultFeedView = DefaultFeedView.STORY
        private set

    private var textViewUnavailable = false
    private var textFetchGeneration = 0L
    private var hasNotifiedTextViewFailure = false
    private var storyChangesState: StoryChangesState? = StoryChangesState.SHOW_CHANGES

    // The text the reader's Hide Text patterns removed (apps/analyzer/hidden_text.py) is shown
    // again, marked, in the story and in the Text view. See toggleHiddenText.
    private var showingHiddenText = false
    private var showingHiddenOriginalText = false

    // The Text view's article lost text to the reader's Hide Text patterns.
    private var originalTextHasHiddenText = false
    private var isLoadingHiddenText = false

    /** The story HTML, as provided by the 'content' element of the stories API.  */
    private var storyContent: String? = null

    /** The site's own color, or null when it has none (ReadingStoryHeader.kt). */
    private var siteColor: Int? = null

    /** The text-mode story HTML, as retrieved via the secondary original text API.  */
    private var originalText: String? = null
    private var sourceUserId: String? = null
    private val documentRenderer = LatestReaderRender<ReaderHtmlRequest, PreparedReaderDocument>()
    private var lastMetadataSnapshot: ReaderMetadataSnapshot? = null
    private var lastClusterSnapshot: ReaderClusterSnapshot? = null
    private var lastSocialSnapshot: List<Any?>? = null
    private val storyHighlights = mutableSetOf<String>()
    private var hasCompletedInitialStoryRender = false
    private val clusterThumbnailLoader by lazy(
        LazyThreadSafetyMode.NONE,
    ) { ImageLoader.asThumbnailLoader(requireContext(), storyImageCache) }
    private val leadImageLoader by lazy(
        LazyThreadSafetyMode.NONE,
    ) { ImageLoader.asLeadImageLoader(requireContext(), storyImageCache) }
    private var storyImageUrls: List<String> = emptyList()

    // these three flags are progressively set by async callbacks and unioned
    // to set isLoadFinished, when we trigger any final UI tricks.
    private var isContentLoadFinished = false
    private var isSocialLoadFinished = false
    private val isWebLoadFinished = AtomicBoolean(false)
    private var isWebVisualStateReady = false
    private var nativeHeaderStoryHash: String? = null
    private var controlMotion: com.newsblur.view.ReaderControlMotion? = null
    private val articleReveal = ReaderArticleReveal {
        syncStoryLoadingUi()
        story?.storyHash?.let { hash ->
            (activity as? Reading)?.let { reading ->
                reading.onReaderArticleVisible(hash)
                reading.onReaderPageVisualReady(hash)
            }
        }
    }
    private val isLoadFinished = AtomicBoolean(false)
    private var savedScrollPosRel = 0f
    private var savedScrollPosPx = 0
    private var hasSavedScrollPosition = false
    private var preferAbsoluteScrollRestore = false
    private var isWebViewReleasedForBackground = false
    private var isRestoringReleasedWebView = false
    private var readingWebview: NewsblurWebview? = null
    private var hasWebViewContent = false
    private var readingWebviewParent: ViewGroup? = null
    private var readingWebviewLayoutParams: ViewGroup.LayoutParams? = null
    private var readingWebviewIndex = -1
    private var readerAnchorCaptureRunnable: Runnable? = null
    private var readerAnchorCaptureGeneration = 0L
    private var readerAnchorCapturedScrollY: Int? = null
    private var configurationChangeGeneration = 0L
    private var pendingConfigurationChangeRestore: ConfigurationChangeScrollSource? = null

    private lateinit var binding: FragmentReadingitemBinding
    private lateinit var readingItemActionsBinding: ReadingItemActionsBinding

    private lateinit var markStoryReadBehavior: MarkStoryReadBehavior
    private var sampledQueue: SampledQueue? = null

    private lateinit var viewModel: ReadingItemViewModel

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        viewModel = ViewModelProvider(this)[ReadingItemViewModel::class.java]

        val restoredFromBundle = story == null
        if (restoredFromBundle) story = requireArguments().getSerializable("story") as Story?

        displayFeedDetails = requireArguments().getBoolean("displayFeedDetails")
        feedIconUrl = requireArguments().getString("faviconUrl")
        feedTitle = requireArguments().getString("feedTitle")
        feedColor = requireArguments().getString("feedColor")
        // The site's own color for the header layouts, before the site bar swaps a missing one for gray.
        siteColor =
            feedColor?.takeIf { it.isNotEmpty() && it != "null" }?.let {
                try {
                    Color.parseColor("#$it")
                } catch (_: IllegalArgumentException) {
                    null
                }
            }
        feedFade = requireArguments().getString("feedFade")
        feedBorder = requireArguments().getString("feedBorder")
        faviconText = requireArguments().getString("faviconText")
        classifier = requireArguments().getSerializable("classifier") as Classifier?
        sourceUserId = requireArguments().getString("sourceUserId")

        userId = prefsRepo.getUserDetails().id
        enableHighlights = prefsRepo.getIsPremium() || prefsRepo.getIsArchive()
        markStoryReadBehavior = prefsRepo.getMarkStoryReadBehavior((activity as? Reading)?.fs)

        if (markStoryReadBehavior.getDelayMillis() == 0L) {
            sampledQueue = SampledQueue(250, 5)
        }
        if (savedInstanceState != null) {
            savedScrollPosRel = savedInstanceState.getFloat(BUNDLE_SCROLL_POS_REL)
            savedScrollPosPx = savedInstanceState.getInt(BUNDLE_SCROLL_POS_PX)
            preferAbsoluteScrollRestore = savedInstanceState.getBoolean(BUNDLE_SCROLL_POS_PREFER_ABSOLUTE)
            // we can't actually use the saved scroll position until the webview finishes loading
        } else {
            savedScrollPosRel = requireArguments().getFloat(ARG_INITIAL_SCROLL_POS_REL)
        }
        hasSavedScrollPosition = savedScrollPosRel > 0f || savedScrollPosPx > 0

        story?.let { storyHighlights.addAll(it.highlights) }
        story?.let { currentStory ->
            lifecycleScope.launch {
                val urls = withContext(Dispatchers.IO) { dbHelper.getStoryImageUrls(currentStory.storyHash) }
                if (story === currentStory && urls != storyImageUrls) {
                    storyImageUrls = urls
                    if (view != null) {
                        refreshStoryHeader()
                        applyStoryBodyClasses()
                    }
                }
            }
        }
        if (restoredFromBundle) {
            story?.let { bundledStory ->
                lifecycleScope.launch {
                    val clusters = withContext(Dispatchers.IO) { dbHelper.getStoryClusterStories(bundledStory.storyHash) }
                    applyRestoredClusterMetadata(bundledStory, clusters)
                }
            }
        }
    }

    private fun applyRestoredClusterMetadata(bundledStory: Story, clusters: Array<Story.ClusterStory>) {
        // ReadingAdapter.kt may have delivered a newer full Story while the database query was running.
        if (story !== bundledStory) return
        bundledStory.clusterStories = clusters
        if (view != null) setupItemMetadata()
    }

    override fun onSaveInstanceState(savedInstanceState: Bundle) {
        super.onSaveInstanceState(savedInstanceState)
        if (!::binding.isInitialized) return

        val heightm = binding.readingScrollview.getChildAt(0).measuredHeight
        val pos = binding.readingScrollview.scrollY
        savedInstanceState.putFloat(BUNDLE_SCROLL_POS_REL, pos.toFloat() / heightm)
        savedInstanceState.putInt(BUNDLE_SCROLL_POS_PX, pos)
        savedInstanceState.putBoolean(BUNDLE_SCROLL_POS_PREFER_ABSOLUTE, true)
    }

    fun currentScrollPosRel(): Float? {
        if (!::binding.isInitialized || binding.readingScrollview.childCount == 0) {
            return null
        }

        val contentHeight = binding.readingScrollview.getChildAt(0).measuredHeight
        if (contentHeight <= 0) {
            return null
        }

        return binding.readingScrollview.scrollY.toFloat() / contentHeight
    }

    fun currentScrollDepth(): Float? {
        if (!::binding.isInitialized || binding.readingScrollview.childCount == 0) {
            return null
        }
        val contentHeight = binding.readingScrollview.getChildAt(0).measuredHeight
        val viewportHeight = binding.readingScrollview.height
        if (contentHeight <= 0 || viewportHeight <= 0) {
            return null
        }
        val scrollable = (contentHeight - viewportHeight).coerceAtLeast(1)
        return (binding.readingScrollview.scrollY.toFloat() / scrollable.toFloat()).coerceIn(0f, 1f)
    }

    private fun captureCurrentScrollPosition(
        preferAbsoluteRestore: Boolean,
        reason: String,
    ): Boolean {
        val scrollPosRel = currentScrollPosRel() ?: return false
        savedScrollPosRel = scrollPosRel
        savedScrollPosPx = binding.readingScrollview.scrollY
        hasSavedScrollPosition = true
        preferAbsoluteScrollRestore = preferAbsoluteRestore
        logReaderRestore(
            "capture reason=$reason px=$savedScrollPosPx rel=$savedScrollPosRel " +
                "height=${binding.readingScrollview.getChildAt(0).measuredHeight} preferAbs=$preferAbsoluteRestore " +
                "state=${lifecycle.currentState}",
        )
        return true
    }

    fun prepareForConfigurationChange(): Float {
        val scrollView = binding.readingScrollview
        val oldScrollY = scrollView.scrollY
        val oldContentHeight = scrollView.getChildAt(0).measuredHeight
        val oldWebView = readingWebview
        val oldWebViewWidth = oldWebView?.width ?: 0
        val oldWebViewHeight = oldWebView?.height ?: 0
        val previousRestore = pendingConfigurationChangeRestore
        val hasCurrentReaderAnchor =
            shouldUseReaderAnchorForConfigurationChange(
                previousRestoreHasAnchor =
                    previousRestore?.hasReaderAnchor == true &&
                        previousRestore.webView === oldWebView,
                anchorCapturedScrollY = readerAnchorCapturedScrollY,
                currentScrollY = oldScrollY,
            )

        configurationChangeGeneration++
        invalidateReaderAnchorCapture()
        if (captureCurrentScrollPosition(preferAbsoluteRestore = false, reason = "configuration")) {
            val restore =
                ConfigurationChangeScrollSource(
                    generation = configurationChangeGeneration,
                    scrollY = previousRestore?.scrollY ?: oldScrollY,
                    contentHeight = previousRestore?.contentHeight ?: oldContentHeight,
                    webView = oldWebView,
                    webViewWidth = oldWebViewWidth,
                    webViewHeight = oldWebViewHeight,
                    hasReaderAnchor = hasCurrentReaderAnchor,
                )
            pendingConfigurationChangeRestore = restore
            scrollView.doOnNextLayout {
                scheduleConfigurationChangeScrollRestore(restore)
            }
        } else {
            pendingConfigurationChangeRestore = null
        }
        return savedScrollPosRel
    }

    // ReadingItemFragment.kt redraws the story's header, buttons and first paragraph as Style choices change.
    private val readerAppearance by lazy { ReaderAppearance(requireContext().applicationContext) }
    private val storyStyle: ReadingStoryStyle? by lazy { ReadingStoryStyle(requireContext(), readerAppearance) }
    private val appearanceListener =
        ReaderAppearance.Listener { key ->
            if (view == null || story == null) return@Listener
            if (key == ReaderAppearance.READING_FONT) {
                documentRenderer.clear()
                reloadStoryContent()
                return@Listener
            }
            if (key == ReaderAppearance.READING_TEXT_SIZE) {
                ensureReadingWebview().setTextSize(prefsRepo.getReadingTextSize())
                return@Listener
            }
            if (key == ReaderAppearance.STORY_LINE_SPACING) {
                applyStoryBodyClasses()
                return@Listener
            }
            // The story's buttons and sharing services are account preferences the Style screen also changes.
            val isStoryChoice = key != null && (key.startsWith("sd_") || key.startsWith("show_sideoption_") || key.startsWith("story_share_"))
            if (key == null || isStoryChoice) applyStoryStyle()
        }

    private fun applyStoryStyle() {
        setupTagsAndIntel()
        lastStoryButtonRows = null
        updateStoryButtons()
        updateSaveButton()
        updateShareButton()
        applyStoryBodyClasses()
    }

    // ReadingItemFragment.kt: the story header in the layout chosen in Style, built for the views of this page.
    private var storyHeader: ReadingStoryHeader? = null

    /** The site's address without its scheme, for the Terminal header. Read from the database once the page opens. */
    private var siteDomain = ""

    // ReadingItemFragment.kt caches reading minutes per storyContent instance so header refreshes stay off the UI thread.
    private var readingMinutesContent: String? = null
    private var cachedReadingMinutes: Int? = null
    private var inFlightReadingMinutesContent: String? = null
    private var readingMinutesJob: Job? = null
    private var pendingLeadImageRequest = false

    private fun storyHeader(): ReadingStoryHeader =
        storyHeader ?: ReadingStoryHeader(binding, readerAppearance, prefsRepo.getResolvedTheme(requireContext()), leadImageLoader).also {
            // The story's page shows its own copy of a rejected/failed lead image and hides any promoted fallback.
            it.onLeadChanged = ::applyStoryBodyClasses
            it.onLeadTapped = { leadView, url -> openLeadImage(leadView, url, showActions = false) }
            it.onLeadLongPressed = { leadView, url -> openLeadImage(leadView, url, showActions = true) }
            storyHeader = it
        }

    /** Ordered hero image candidates for this story (util/StoryHeaderLayout.kt). */
    private fun leadImages(): List<String> =
        StoryHeaderFacts.leadImages(
            thumbnailUrl = story?.thumbnailUrl,
            imageUrls = storyImageUrls.ifEmpty { story?.imageUrls?.toList() },
        )

    /** The candidate URL the header is currently drawing, or null if none qualifies. */
    private fun activeLeadImage(): String? {
        val candidates = leadImages()
        val header = storyHeader
        if (header != null) return header.activeLeadImage(candidates)
        val effectiveLayout = StoryHeaderLayout.effective(readerAppearance.value("sd_header"), readerAppearance.value("sd_variant"))
        return if (effectiveLayout.lead != StoryHeaderLead.NONE) candidates.firstOrNull() else null
    }

    /**
     * The classes on the story page's body: one for each Style choice, and one more while the header draws the
     * lead image, so reading.css leaves the story's own copy of it out.
     */
    private fun storyBodyClasses(): String {
        val choices = readerAppearance.storyBodyClasses()
        val drawsLead = activeLeadImage() != null
        return if (drawsLead) "$choices ${StoryHeaderLayout.LEAD_DRAWN_CLASS}" else choices
    }

    private fun applyStoryBodyClasses() {
        val classes = org.json.JSONObject.quote(storyBodyClasses())
        val activeLead = activeLeadImage()
        val leadScript =
            if (!activeLead.isNullOrEmpty()) {
                "document.body.setAttribute('data-nb-lead', ${org.json.JSONObject.quote(activeLead)});"
            } else {
                "document.body.removeAttribute('data-nb-lead');"
            }
        readingWebview?.evaluateJavascript(
            "if (document.body) { document.body.className = $classes; $leadScript } if (typeof NB_mark_lead_image === 'function') { NB_mark_lead_image(); }",
            null,
        )
    }

    /** Lays the header out again once something only it shows has arrived: the story's text or its site's address. */
    private fun refreshStoryHeader() {
        if (view == null || story == null || nativeHeaderStoryHash == null) return
        applyStoryHeader()
    }

    private fun readingMinutesForHeader(layout: StoryHeaderLayout): Int? {
        if (!layout.showsReadTime) return null
        val content = storyContent ?: return null
        if (readingMinutesContent === content) return cachedReadingMinutes
        ensureReadingMinutes(content)
        return null
    }

    private fun ensureReadingMinutes(content: String) {
        if (inFlightReadingMinutesContent === content && readingMinutesJob?.isActive == true) return
        readingMinutesJob?.cancel()
        inFlightReadingMinutesContent = content
        readingMinutesJob =
            lifecycleScope.launch {
                val minutes = withContext(Dispatchers.Default) { StoryHeaderFacts.readingMinutes(content) }
                if (inFlightReadingMinutesContent === content) {
                    inFlightReadingMinutesContent = null
                }
                if (storyContent !== content) return@launch
                readingMinutesContent = content
                cachedReadingMinutes = minutes
                if (StoryHeaderLayout.effective(readerAppearance.value("sd_header"), readerAppearance.value("sd_variant")).showsReadTime) {
                    refreshStoryHeader()
                }
            }
    }

    private fun applyStoryHeader() {
        val story = story ?: return
        val header = storyHeader()
        val barColors =
            try {
                intArrayOf(Color.parseColor("#$feedColor"), Color.parseColor("#$feedFade"))
            } catch (_: IllegalArgumentException) {
                intArrayOf(Color.parseColor("#303030"), Color.parseColor("#505050"))
            }
        val barBorderColor =
            try {
                feedBorder?.takeIf { it.isNotBlank() && it != "null" }?.let { Color.parseColor("#$it") }
            } catch (_: IllegalArgumentException) {
                null
            }
        val plainStoryTitle = UIUtils.fromHtml(story.title.orEmpty()).toString().trim()
        header.apply(
            ReadingStoryHeader.Story(
                siteTitle = feedTitle,
                siteColor = siteColor,
                siteDomain = siteDomain,
                loadSiteIcon = ::loadSiteIcon,
                isSiteBarNamed = displayFeedDetails,
                barColors = barColors,
                barText = binding.readingFeedTitle.currentTextColor,
                barBorder = barBorderColor,
                prefersBlackBarText = faviconText == "black",
                storyTitle = plainStoryTitle,
                timestamp = story.timestamp,
                longDate = StoryUtils.formatLongDate(requireContext(), story.timestamp),
                author = story.authors?.takeIf { it.isNotEmpty() },
                isAuthorTrained =
                    classifier?.authors?.get(story.authors) in listOf(Classifier.LIKE, Classifier.DISLIKE, Classifier.SUPER_DISLIKE),
                firstTag = story.tags?.firstOrNull(),
                readingMinutes = readingMinutesForHeader(header.layout),
                leadImages = leadImages(),
            ),
        )
    }

    /** The site's icon, or the one the reader chose for it, in the site bar or wherever a header layout draws it. */
    private fun loadSiteIcon(target: ImageView) {
        val customFeedIcon: CustomIcon? = story?.feedId?.let { BlurDatabaseHelper.getFeedIcon(it) }
        val iconBitmap = customFeedIcon?.let { CustomIconRenderer.renderIcon(requireContext(), it, UIUtils.dp2px(requireContext(), 17)) }
        if (iconBitmap != null) {
            target.setImageBitmap(iconBitmap)
        } else {
            iconLoader.displayImage(feedIconUrl, target)
        }
    }

    /** Shape, size and names for the action buttons, after anything that sets a button's text. */
    private fun styleActionButtons() {
        val style = storyStyle ?: return
        val actions = readingItemActionsBinding
        (
            listOf(
                actions.markReadStoryButton, actions.trainStoryButton, actions.saveStoryButton, actions.shareStoryButton,
                actions.askAiStoryButton, actions.listenStoryButton,
            ) + addedStoryButtons.values
        ).forEach { button ->
            style.styleAction(button)
            style.styleActionLabel(button)
        }
    }

    override fun onDestroyView() {
        ReaderAppearance.removeListener(appearanceListener)
        readingMinutesJob?.cancel()
        readingMinutesJob = null
        inFlightReadingMinutesContent = null
        pendingLeadImageRequest = false
        storyHeader?.cancelLeads()
        storyHeader = null
        controlMotion?.close()
        controlMotion = null
        clearBottomInsetListener?.run()
        clearBottomInsetListener = null
        // A photo host that never started must not keep this fragment, its WebView, or the preview alive.
        storyImageHostToken?.let(StoryImageViewerHost::cancelPending)
        storyImageHostToken = null
        storyImageHostLaunchedAt = 0L
        cancelPendingConfigurationChangeRestore()
        invalidateReaderAnchorCapture()
        destroyReadingWebviewForBackground()
        sampledQueue?.close()
        super.onDestroyView()
    }

    // WebViews don't automatically pause content like audio and video when they lose focus.  Chain our own
    // state into the webview so it behaves.
    override fun onPause() {
        articleReveal.pause()
        if (::binding.isInitialized) {
            enableProgress(false)
            captureCurrentScrollPosition(preferAbsoluteRestore = true, reason = "pause")
        }
        readingWebview?.onPause()
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        val shouldReloadStoryContent =
            shouldReloadStoryContentOnResume(
                isWebViewReleasedForBackground = isWebViewReleasedForBackground,
                hasCompletedInitialStoryRender = hasCompletedInitialStoryRender,
                hasWebViewContent = hasWebViewContent,
            )
        logReaderRestore(
            "onResume released=$isWebViewReleasedForBackground completed=$hasCompletedInitialStoryRender " +
                "hasContent=$hasWebViewContent reload=$shouldReloadStoryContent savedPx=$savedScrollPosPx " +
                "savedRel=$savedScrollPosRel hasSaved=$hasSavedScrollPosition preferAbs=$preferAbsoluteScrollRestore",
        )
        isRestoringReleasedWebView = isWebViewReleasedForBackground
        if (shouldReloadStoryContent) {
            documentRenderer.clear()
            resetStoryRenderState()
            reloadStoryContent()
        }
        syncStoryLoadingUi()
        updateStoryButtons()
        ensureReadingWebview().resumeTimers()
        ensureReadingWebview().onResume()
        articleReveal.resume()
        animateHeaderEntrance()
        story?.storyHash?.let { (activity as? Reading)?.onReaderPageNativeReady(it) }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        binding = FragmentReadingitemBinding.inflate(inflater, container, false)
        readingItemActionsBinding = ReadingItemActionsBinding.bind(binding.root)
        lastStoryButtonRows = null
        addedStoryButtons.clear()
        addedStoryButtonLabels.clear()
        addedStoryButtonRows.clear()
        lastMetadataSnapshot = null
        nativeHeaderStoryHash = null
        lastClusterSnapshot = null
        lastSocialSnapshot = null
        storyHeader = null

        val readingActivity = requireActivity() as Reading
        fs = readingActivity.fs
        readingWebview = binding.readingWebview
        hasWebViewContent = false
        readingWebviewParent = binding.readingWebview.parent as? ViewGroup
        readingWebviewLayoutParams = binding.readingWebview.layoutParams
        readingWebviewIndex = readingWebviewParent?.indexOfChild(binding.readingWebview) ?: -1

        selectedViewMode = prefsRepo.getDefaultViewModeForFeed(story!!.feedId)

        configureReadingWebview(binding.readingWebview, readingActivity)

        setupItemMetadata()
        updateShareButton()
        updateSaveButton()
        updateStoryButtons()
        updateMarkStoryReadState()
        setupItemCommentsAndShares()
        syncStoryLoadingUi()

        binding.readingScrollview.registerScrollChangeListener(readingActivity)
        binding.readingScrollview.registerScrollChangeListener(this)
        binding.readingScrollview.setOnTouchListener { _, event ->
            if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                cancelPendingConfigurationChangeRestore()
            }
            // Listen's follow-along doesn't scroll the story while the reader is moving it.
            scrollTouching = event.actionMasked != MotionEvent.ACTION_UP && event.actionMasked != MotionEvent.ACTION_CANCEL
            lastScrollTouchAt = SystemClock.uptimeMillis()
            false
        }
        listenFollower =
            ListenStoryFollower(
                storyHash = { story?.storyHash },
                webView = { readingWebview },
                scrollView = binding.readingScrollview,
                titleView = binding.readingItemTitle,
                theme = prefsRepo.getResolvedTheme(requireContext()),
                isUserScrolling = { scrollTouching || SystemClock.uptimeMillis() - lastScrollTouchAt < LISTEN_SCROLL_QUIET_MS },
                onParagraphTapped = { hash, paragraph -> listenManager.seekToParagraph(hash, paragraph) },
            )
        styleListenPreviewPill()

        return binding.root
    }

    override fun onViewCreated(
        view: View,
        savedInstanceState: Bundle?,
    ) {
        super.onViewCreated(view, savedInstanceState)
        // Read once here so the story's page, built off the main thread, never creates it there.
        readerAppearance.storyBodyClasses()
        ReaderAppearance.addListener(appearanceListener)
        // ReadingItemFragment.kt: the Terminal header names the site by its address, which only the feed's row has.
        story?.feedId?.let { feedId ->
            viewLifecycleOwner.lifecycleScope.launch {
                val feed = withContext(Dispatchers.IO) { feedUtils.getFeed(feedId) }
                siteDomain = StoryHeaderFacts.siteDomain(feed?.feedLink?.takeIf { it.isNotEmpty() } ?: feed?.address)
                if (siteDomain.isNotEmpty() && readerAppearance.value("sd_header") == StoryHeaderLayout.TERMINAL.value) refreshStoryHeader()
            }
        }
        clearBottomInsetListener = view.applyReaderFooterInsetTo(readingItemActionsBinding.readerTraversalFooter)
        view.doOnPreDraw {
            story?.storyHash?.let { (activity as? Reading)?.onReaderPageNativeReady(it) }
        }

        readingItemActionsBinding.trainStoryButton.setOnClickListener { com.newsblur.view.ReaderMotion.pop(it); openStoryTrainer() }
        readingItemActionsBinding.saveStoryButton.setOnClickListener {
            com.newsblur.view.ReaderMotion.pop(it)
            switchStorySavedState(notifyUser = true)
        }
        readingItemActionsBinding.shareStoryButton.setOnClickListener { com.newsblur.view.ReaderMotion.pop(it); openShareDialog() }
        readingItemActionsBinding.askAiStoryButton.setOnClickListener { com.newsblur.view.ReaderMotion.pop(it); openAskAiDialog() }
        readingItemActionsBinding.listenStoryButton.setOnClickListener { listenToStory() }
        readingItemActionsBinding.listenQueueButton.setOnClickListener { toggleUpNext() }

        viewLifecycleOwner.lifecycleScope.launch {
            // STARTED, not RESUMED, so the pages beside the current one keep their Listen buttons current too.
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                launch {
                    // ListenUiState changes on every 200ms tick; the button only changes on these three values.
                    listenManager.state
                        .map(::listenButtonLook)
                        .distinctUntilChanged()
                        .collect(::applyListenButtonLook)
                }
                launch {
                    // Only the loaded file and whether it plays change the audio cards, not every 200ms tick.
                    listenManager.state
                        .map(::mediaCardStateOf)
                        .distinctUntilChanged()
                        .collect(::applyMediaCardState)
                }
                combine(listenManager.state, listenPreferences.settings) { state, settings -> state to settings.highlight }
                    .collect { (state, highlight) ->
                        showListenTextIfNeeded(state)
                        listenFollower?.onStateChanged(state, highlight)
                    }
            }
        }

        viewLifecycleOwner.lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                launch {
                    viewModel.readingPayload.collect {
                        handleReadingItemState(it)
                    }
                }
                launch {
                    viewModel.storyHighlightsUpdate.collect {
                        handleStoryHighlightsUpdate(it)
                    }
                }
            }
        }
    }

    override fun scrollChanged(
        hPos: Int,
        vPos: Int,
        currentWidth: Int,
        currentHeight: Int,
    ) {
        storyHeader?.updateFeedBarScroll(vPos)
        if (pendingConfigurationChangeRestore == null) {
            scheduleReaderAnchorCapture()
        }
    }

    override fun onCreateContextMenu(
        menu: ContextMenu,
        v: View,
        menuInfo: ContextMenuInfo?,
    ) {
        val result = ensureReadingWebview().hitTestResult
        if (result.type == HitTestResult.IMAGE_TYPE || result.type == HitTestResult.SRC_IMAGE_ANCHOR_TYPE) {
            // A long-pressed story photo opens StoryImageViewer.kt with its title text and Copy,
            // Save, and Share actions from storyDetailView.js's contextmenu handler, so the native
            // long-press adds nothing on top of it.
            return
        }
        if (result.type == HitTestResult.SRC_ANCHOR_TYPE) {
            val url = result.extra
            val intent = Intent(Intent.ACTION_SEND)
            intent.type = "text/plain"
            intent.putExtra(Intent.EXTRA_SUBJECT, UIUtils.fromHtml(story!!.title).toString())
            intent.putExtra(Intent.EXTRA_TEXT, url)
            startActivity(Intent.createChooser(intent, "Share using"))
        } else {
            super.onCreateContextMenu(menu, v, menuInfo)
        }
    }

    private fun handleReadingItemState(readingPayload: ReadingItemViewModel.ReadingPayload) {
        when (readingPayload) {
            ReadingItemViewModel.Idle -> return
            ReadingItemViewModel.NoStoryContent -> {
                com.newsblur.util.Log
                    .w(this, "Couldn't find story content for existing story.")
                activity?.finish()
            }

            is ReadingItemViewModel.StoryContent -> {
                storyContent = readingPayload.content
                showingHiddenText = false
                // The header's reading time is counted from the story's text.
                refreshStoryHeader()
            }

            is ReadingItemViewModel.StoryOriginalText -> {
                if (readingPayload.text == NULL_STORY_TEXT) {
                    textViewUnavailable = true
                } else {
                    originalText = readingPayload.text
                    originalTextHasHiddenText = readingPayload.hasHiddenText
                    showingHiddenOriginalText = false
                }
            }
        }
        reloadStoryContent()
    }

    private fun handleStoryHighlightsUpdate(highlights: List<String>) {
        story?.let {
            // ReadingItemViewModel can mutate the shared storyHighlights set before delivering this
            // event, so always push highlights to the WebView bridge even when contents already match.
            if (storyHighlights.toList() != highlights) {
                storyHighlights.clear()
                storyHighlights.addAll(highlights)
            }

            applyStoryHighlights()
            if (isAdded) {
                (parentFragmentManager.findFragmentByTag(ShareDialogFragment.TAG) as? ShareDialogFragment)
                    ?.takeIf { dialog -> dialog.isForStory(it.storyHash) }
                    ?.updateHighlights(highlights)
            }
        }
    }

    fun showStoryContextMenu(anchor: View) {
        ReadingStoryMenuPopup(
            context = requireContext(),
            prefsRepo = prefsRepo,
            controller =
                object : ReadingStoryMenuPopup.Controller {
                    override fun buildMenuModel(): Menu = buildStoryContextMenu()

                    override fun onMenuItemSelected(itemId: Int): Boolean = onMenuItemClick(buildStoryContextMenu().findItem(itemId))
                },
        ).show(anchor, fs!!, story!!.read)
    }

    private fun buildStoryContextMenu(): Menu {
        val popupMenu = PopupMenu(requireActivity(), binding.storyContextMenuButton)
        val menu = popupMenu.menu
        popupMenu.menuInflater.inflate(R.menu.story_context, menu)
        (activity as? com.newsblur.activity.NbActivity)?.let { RelevanceViews.addPresses(it, menu, fs, story!!) }

        menu.findItem(R.id.menu_reading_save).setTitle(if (story!!.starred) R.string.menu_unsave_story else R.string.menu_save_story)
        val listenState = listenManager.state.value
        menu.findItem(R.id.menu_reading_listen).setTitle(
            if (listenState.isStory(story!!.storyHash) && listenState.showsPause) R.string.listen_pause else R.string.menu_listen,
        )
        menu.findItem(R.id.menu_reading_up_next).apply {
            // The story playing can't also wait in Up Next.
            isVisible = !listenState.isStory(story!!.storyHash)
            setTitle(if (listenState.isQueued(story!!.storyHash)) R.string.listen_remove_from_up_next else R.string.listen_add_to_up_next)
        }
        if (KeyboardManager.hasHardwareKeyboard(requireContext())) {
            menu.findItem(R.id.menu_shortcuts).isVisible = true
        }

        when (prefsRepo.getSelectedTheme()) {
            ThemeValue.LIGHT -> menu.findItem(R.id.menu_theme_light).isChecked = true
            ThemeValue.SEPIA -> menu.findItem(R.id.menu_theme_sepia).isChecked = true
            ThemeValue.DARK -> menu.findItem(R.id.menu_theme_dark).isChecked = true
            ThemeValue.BLACK -> menu.findItem(R.id.menu_theme_black).isChecked = true
            ThemeValue.AUTO -> menu.findItem(R.id.menu_theme_auto).isChecked = true
        }

        when (ReadingTextSize.fromSize(prefsRepo.getReadingTextSize())) {
            ReadingTextSize.XS -> menu.findItem(R.id.menu_text_size_xs).isChecked = true
            ReadingTextSize.S -> menu.findItem(R.id.menu_text_size_s).isChecked = true
            ReadingTextSize.M -> menu.findItem(R.id.menu_text_size_m).isChecked = true
            ReadingTextSize.L -> menu.findItem(R.id.menu_text_size_l).isChecked = true
            ReadingTextSize.XL -> menu.findItem(R.id.menu_text_size_xl).isChecked = true
            ReadingTextSize.XXL -> menu.findItem(R.id.menu_text_size_xxl).isChecked = true
        }

        when (Font.getFont(prefsRepo.getFontString())) {
            Font.ANONYMOUS_PRO -> menu.findItem(R.id.menu_font_anonymous).isChecked = true
            Font.CHRONICLE -> menu.findItem(R.id.menu_font_chronicle).isChecked = true
            Font.DEFAULT -> menu.findItem(R.id.menu_font_default).isChecked = true
            Font.GOTHAM_NARROW -> menu.findItem(R.id.menu_font_gotham).isChecked = true
            Font.NOTO_SANS -> menu.findItem(R.id.menu_font_noto_sand).isChecked = true
            Font.NOTO_SERIF -> menu.findItem(R.id.menu_font_noto_serif).isChecked = true
            Font.OPEN_SANS_CONDENSED -> menu.findItem(R.id.menu_font_open_sans).isChecked = true
            Font.ROBOTO -> menu.findItem(R.id.menu_font_roboto).isChecked = true
        }

        return menu
    }

    override fun onMenuItemClick(item: MenuItem): Boolean =
        when (item.itemId) {
            R.id.menu_relevance_more, R.id.menu_relevance_less, R.id.menu_relevance_why ->
                (activity as? com.newsblur.activity.NbActivity)?.let { RelevanceViews.pressed(it, item.itemId, fs, story) } ?: false

            R.id.menu_reading_original -> {
                openBrowser()
                true
            }

            R.id.menu_reading_listen -> {
                listenToStory()
                true
            }

            R.id.menu_reading_up_next -> {
                toggleUpNext()
                true
            }

            R.id.menu_reading_sharenewsblur -> {
                var shareSourceUserId: String? = sourceUserId
                if (fs!!.singleSocialFeed != null) shareSourceUserId = fs!!.singleSocialFeed.key
                openShareDialog(overrideSourceUserId = shareSourceUserId)
                true
            }

            R.id.menu_send_story -> {
                feedUtils.sendStoryUrl(story, requireContext())
                true
            }

            R.id.menu_send_story_full -> {
                feedUtils.sendStoryFull(story, requireContext())
                true
            }

            R.id.menu_shortcuts -> {
                showStoryShortcuts()
                true
            }

            R.id.menu_text_size_xs -> {
                setTextSizeStyle(ReadingTextSize.XS)
                true
            }

            R.id.menu_text_size_s -> {
                setTextSizeStyle(ReadingTextSize.S)
                true
            }

            R.id.menu_text_size_m -> {
                setTextSizeStyle(ReadingTextSize.M)
                true
            }

            R.id.menu_text_size_l -> {
                setTextSizeStyle(ReadingTextSize.L)
                true
            }

            R.id.menu_text_size_xl -> {
                setTextSizeStyle(ReadingTextSize.XL)
                true
            }

            R.id.menu_text_size_xxl -> {
                setTextSizeStyle(ReadingTextSize.XXL)
                true
            }

            R.id.menu_font_anonymous -> {
                setReadingFont(getString(R.string.anonymous_pro_font_prefvalue))
                true
            }

            R.id.menu_font_chronicle -> {
                setReadingFont(getString(R.string.chronicle_font_prefvalue))
                true
            }

            R.id.menu_font_default -> {
                setReadingFont(getString(R.string.default_font_prefvalue))
                true
            }

            R.id.menu_font_gotham -> {
                setReadingFont(getString(R.string.gotham_narrow_font_prefvalue))
                true
            }

            R.id.menu_font_noto_sand -> {
                setReadingFont(getString(R.string.noto_sans_font_prefvalue))
                true
            }

            R.id.menu_font_noto_serif -> {
                setReadingFont(getString(R.string.noto_serif_font_prefvalue))
                true
            }

            R.id.menu_font_open_sans -> {
                setReadingFont(getString(R.string.open_sans_condensed_font_prefvalue))
                true
            }

            R.id.menu_font_roboto -> {
                setReadingFont(getString(R.string.roboto_font_prefvalue))
                true
            }

            R.id.menu_reading_save -> {
                switchStorySavedState(notifyUser = true)
                true
            }

            R.id.menu_mark_story_as_read, R.id.menu_reading_markunread -> {
                // Reading.kt's dwell timer can mark the article read while this menu is open.
                val markRead = item.itemId == R.id.menu_mark_story_as_read
                if (story!!.read != markRead) switchMarkStoryReadState()
                true
            }

            R.id.menu_theme_auto -> {
                prefsRepo.setSelectedTheme(ThemeValue.AUTO)
                true
            }

            R.id.menu_theme_light -> {
                prefsRepo.setSelectedTheme(ThemeValue.LIGHT)
                true
            }

            R.id.menu_theme_sepia -> {
                prefsRepo.setSelectedTheme(ThemeValue.SEPIA)
                true
            }

            R.id.menu_theme_dark -> {
                prefsRepo.setSelectedTheme(ThemeValue.DARK)
                true
            }

            R.id.menu_theme_black -> {
                prefsRepo.setSelectedTheme(ThemeValue.BLACK)
                true
            }

            R.id.menu_intel -> {
                // check against training on feedless stories
                if (story!!.feedId != "0") {
                    openStoryTrainer()
                }
                true
            }

            R.id.menu_go_to_feed -> {
                val feed = dbHelper.getFeed(story!!.feedId)
                feed?.let {
                    val targetFeedSet = FeedSet.singleFeed(it.feedId)
                    val folderName = targetFeedFolderName()
                    feedUtils.currentFolderName =
                        if (folderName == AppConstants.ROOT_FOLDER) {
                            null
                        } else {
                            folderName
                        }
                    FeedItemsList.startActivity(requireContext(), targetFeedSet, it, folderName, null, null)
                }
                true
            }

            else -> {
                super.onOptionsItemSelected(item)
            }
        }

    fun switchMarkStoryReadState(notifyUser: Boolean = false) {
        story?.let {
            val markedUnread = it.read
            val msg =
                if (markedUnread) {
                    markStoryUnread(it)
                    getString(R.string.story_unread)
                } else {
                    (activity as? Reading)?.markStoryAsRead(it) ?: feedUtils.markStoryAsRead(it, requireContext())
                    getString(R.string.story_read)
                }
            if (notifyUser) {
                (activity as? Reading)?.showReaderToast(
                    title = msg,
                    style = ReaderToastCardView.Style.INFO,
                    accentColor = feedBandAccentColor(),
                    autoDismissMs = 1400L,
                ) ?: UIUtils.showSnackBar(binding.root, msg)
            }
        } ?: Log.e(this.javaClass.name, "Error switching null story read state.")
    }

    private fun markStoryUnread(story: Story) {
        (activity as? Reading)?.markStoryUnread(story) ?: feedUtils.markStoryUnread(story, requireContext())
    }

    private fun targetFeedFolderName(): String =
        when {
            fs?.isFolder == true -> fs?.folderName ?: AppConstants.ROOT_FOLDER
            !feedUtils.currentFolderName.isNullOrEmpty() -> feedUtils.currentFolderName!!
            else -> AppConstants.ROOT_FOLDER
        }

    private fun updateMarkStoryReadState() {
        sampledQueue?.add { updateStoryReadTitleState.invoke() }
            ?: updateStoryReadTitleState.invoke()
    }

    fun openStoryTrainer() {
        val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
        intelFrag.show(requireActivity().supportFragmentManager, StoryIntelTrainerFragment::class.java.name)
    }

    fun canHideSelectedText(): Boolean = isArchiveUser() && (story?.feedId?.toLongOrNull() ?: 0L) > 0

    // ReadingItemFragment.kt: Email and the sharing services have no view in reading_item_actions.xml. Each is
    // made the first time it is turned on and kept by its preference name, with its own label to put back.
    private val addedStoryButtons = linkedMapOf<String, MaterialButton>()
    private val addedStoryButtonLabels = mutableMapOf<String, String>()
    private val addedStoryButtonRows = mutableListOf<LinearLayout>()

    /** How wide a button is while names are off, or 0 while the buttons share their row's width. */
    private var compactStoryButtonWidth = 0

    private fun addedStoryButton(
        prefKey: String,
        label: String,
        @DrawableRes icon: Int,
        keepsIconColors: Boolean,
        onClick: () -> Unit,
    ): MaterialButton =
        addedStoryButtons.getOrPut(prefKey) {
            (layoutInflater.inflate(R.layout.story_action_button, readingItemActionsBinding.storyActionButtonsRow, false) as MaterialButton).apply {
                id = View.generateViewId()
                setIconResource(icon)
                // A service's icon is its own mark in its own colors, a little larger than the one-color glyphs.
                if (keepsIconColors) {
                    iconTint = null
                    iconSize = UIUtils.dp2px(requireContext(), 15)
                }
                setOnClickListener {
                    com.newsblur.view.ReaderMotion.pop(it)
                    onClick()
                }
                addedStoryButtonLabels[prefKey] = label
            }
        }

    /**
     * StoryButtons.kt places the manual read action before the actions enabled in Settings or on the Style
     * screen, in the web's order: Email, the sharing services, Train, Save, Share, Ask AI, Listen.
     * Training needs a feed, so feedless stories never show Train. With names off the buttons are small
     * squares that sit together, as many to a row as fit.
     */
    private fun updateStoryButtons() {
        val currentStory = story ?: return
        val actions = readingItemActionsBinding
        val buttons = mutableListOf<View>()
        if (listenPreferences.isStoryButtonVisible(StoryButton.EMAIL)) {
            buttons += addedStoryButton(StoryButton.EMAIL.prefKey, getString(R.string.story_button_email), R.drawable.ic_story_email, false) { emailStory() }
        }
        StorySharingService.entries.filter(listenPreferences::isSharingServiceOn).forEach { service ->
            val label = service.label ?: getString(service.title)
            buttons += addedStoryButton(service.prefKey, label, service.icon, true) { sendStoryTo(service) }
        }
        buttons +=
            listOf(
                StoryButton.TRAIN to actions.trainStoryButton,
                StoryButton.SAVE to actions.saveStoryButton,
                StoryButton.SHARE to actions.shareStoryButton,
                StoryButton.ASK_AI to actions.askAiStoryButton,
                StoryButton.LISTEN to actions.listenStoryButtonContainer,
            ).filter { (button, _) ->
                listenPreferences.isStoryButtonVisible(button) && button.availableFor(currentStory.feedId)
            }.map { it.second }

        val gap = UIUtils.dp2px(requireContext(), 6)
        val height = storyStyle?.actionHeight ?: UIUtils.dp2px(requireContext(), 38)
        val isCompact = storyStyle?.showsActionLabels == false
        val compactWidth = height + UIUtils.dp2px(requireContext(), 4)
        val rowWidth =
            (actions.actionsContainer.width.takeIf { it > 0 } ?: resources.displayMetrics.widthPixels) -
                actions.actionsContainer.paddingStart - actions.actionsContainer.paddingEnd
        // Listen's cell also holds the Up Next button, so a compact row keeps room for one more.
        val perRow = if (isCompact) ((rowWidth + gap) / (compactWidth + gap) - 1).coerceAtLeast(2) else null
        val rows = StoryButtonLayout.rows(buttons, actions.markReadStoryButton, markStoryReadBehavior, fs!!, perRow)
        if (rows.firstOrNull()?.firstOrNull() === actions.markReadStoryButton) updateReadButton(currentStory.read)
        listenRowSize = rows.firstOrNull { actions.listenStoryButtonContainer in it }?.size ?: 0
        val signature = listOf(listOf(if (isCompact) compactWidth else 0, height)) + rows.map { row -> row.map { it.id } }
        if (signature == lastStoryButtonRows) return
        controlMotion?.invalidate()
        lastStoryButtonRows = signature
        compactStoryButtonWidth = if (isCompact) compactWidth else 0

        // reading_item_actions.xml has two rows; a story with more buttons than they hold gets rows of its own.
        while (addedStoryButtonRows.size < rows.size - 2) {
            val row =
                LinearLayout(requireContext()).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = android.view.Gravity.CENTER
                    clipChildren = false
                }
            val after = actions.actionsContainer.indexOfChild(addedStoryButtonRows.lastOrNull() ?: actions.storyActionButtonsRow2)
            actions.actionsContainer.addView(row, after + 1, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT))
            addedStoryButtonRows += row
        }
        val containers = listOf(actions.storyActionButtonsRow, actions.storyActionButtonsRow2) + addedStoryButtonRows
        containers.forEach { it.removeChildrenForReuse() }
        containers.forEachIndexed { rowIndex, row ->
            val views = rows.getOrNull(rowIndex).orEmpty()
            views.forEachIndexed { index, view ->
                val params =
                    (if (isCompact) LinearLayout.LayoutParams(compactWidth, height) else LinearLayout.LayoutParams(0, height, 1f)).apply {
                        marginStart = if (index == 0) 0 else if (isCompact) gap / 2 else gap
                        marginEnd = if (index == views.lastIndex) 0 else if (isCompact) gap / 2 else gap
                    }
                row.addView(view, params)
            }
            row.visibility = if (views.isEmpty()) View.GONE else View.VISIBLE
            if (rowIndex > 0) {
                (row.layoutParams as LinearLayout.LayoutParams).topMargin = UIUtils.dp2px(requireContext(), if (isCompact) 6 else 12)
            }
        }
        updateStoryActionsVisibility()
        // The Listen cell's width changed, so its label may now fit beside the Up Next button or not.
        applyListenButtonLook(listenButtonLook(listenManager.state.value))
        // Names turned back on: restore the labels the fragment sets from the story's state.
        actions.trainStoryButton.setText(R.string.train_this)
        actions.askAiStoryButton.setText(R.string.ask_ai)
        actions.trainStoryButton.iconPadding = UIUtils.dp2px(requireContext(), 6)
        actions.askAiStoryButton.iconPadding = UIUtils.dp2px(requireContext(), 6)
        addedStoryButtons.forEach { (prefKey, button) ->
            button.text = addedStoryButtonLabels[prefKey]
            button.iconPadding = UIUtils.dp2px(requireContext(), 6)
        }
        styleActionButtons()
        compactStoryButtons()
    }

    /** ReadingItemFragment.kt: a button without its name is its icon alone, centered, with no room held for text. */
    private fun compactStoryButtons() {
        val actions = readingItemActionsBinding
        val isCompact = compactStoryButtonWidth > 0
        (
            listOf(
                actions.markReadStoryButton, actions.trainStoryButton, actions.saveStoryButton, actions.shareStoryButton,
                actions.askAiStoryButton, actions.listenStoryButton,
            ) + addedStoryButtons.values
        ).forEach { button ->
            // The button's own side padding and icon placement, to put back when names return.
            val original =
                button.getTag(R.id.story_button_padding) as? Triple<*, *, *>
                    ?: Triple(button.paddingStart, button.paddingEnd, button.iconGravity).also { button.setTag(R.id.story_button_padding, it) }
            val start = if (isCompact) 0 else original.first as Int
            val end = if (isCompact) 0 else original.second as Int
            button.setPaddingRelative(start, button.paddingTop, end, button.paddingBottom)
            button.iconGravity = if (isCompact) MaterialButton.ICON_GRAVITY_TEXT_START else original.third as Int
        }
    }

    /** Opens a mail app with the story's title and link filled in. */
    private fun emailStory() {
        val currentStory = story ?: return
        val intent =
            Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")).apply {
                putExtra(Intent.EXTRA_SUBJECT, currentStory.title)
                putExtra(Intent.EXTRA_TEXT, currentStory.permalink)
            }
        try {
            startActivity(intent)
        } catch (_: android.content.ActivityNotFoundException) {
            // No mail app: the story goes to whatever else can send its title and link.
            feedUtils.sendStoryUrl(currentStory, requireContext())
        }
    }

    /**
     * Sends the story to a sharing service the reader turned on. Copying and printing happen here; every other
     * service opens its own page for the story (StoryButtons.kt shareUrl) in the reader's browser.
     */
    private fun sendStoryTo(service: StorySharingService) {
        val currentStory = story ?: return
        val context = requireContext()
        val title = currentStory.title.orEmpty()
        val permalink = currentStory.permalink.orEmpty()
        when (service) {
            StorySharingService.COPY_URL -> copyStoryText(permalink, R.string.story_share_copied_url)
            StorySharingService.COPY_TEXT -> {
                val text = UIUtils.fromHtml(storyContent.orEmpty()).toString().trim()
                copyStoryText("$title\n\n$permalink\n\n$text", R.string.story_share_copied_text)
            }
            StorySharingService.PRINT -> {
                val webview = readingWebview ?: return
                val printManager = requireActivity().getSystemService(Context.PRINT_SERVICE) as? PrintManager ?: return
                val jobName = title.ifBlank { getString(R.string.story_share_print) }
                printManager.print(jobName, webview.createPrintDocumentAdapter(jobName), PrintAttributes.Builder().build())
            }
            else -> {
                val url = service.shareUrl(title, permalink, currentStory.tags?.toList().orEmpty()) ?: return
                UIUtils.handleUri(context, prefsRepo, Uri.parse(url))
            }
        }
    }

    private fun copyStoryText(
        text: String,
        @StringRes confirmation: Int,
    ) {
        val clipboard = requireContext().getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return
        clipboard.setPrimaryClip(ClipData.newPlainText(story?.title, text))
        showUpNextMessage(getString(confirmation))
    }

    private fun updateReadButton(isRead: Boolean) {
        readingItemActionsBinding.markReadStoryButton.apply {
            setText(if (isRead) R.string.gesture_markunread else R.string.gesture_markread)
            iconPadding = UIUtils.dp2px(requireContext(), 6)
            storyStyle?.styleActionLabel(this)
            setIconResource(if (isRead) R.drawable.ic_indicator_unread else R.drawable.ic_read_check)
            setOnClickListener {
                if (story?.read == isRead) {
                    com.newsblur.view.ReaderMotion.pop(it)
                    switchMarkStoryReadState()
                }
            }
        }
    }

    private fun styleListenPreviewPill() {
        val theme = prefsRepo.getResolvedTheme(requireContext())
        readingItemActionsBinding.listenStoryPreviewPill.background =
            GradientDrawable().apply {
                cornerRadius = UIUtils.dp2px(requireContext(), 999).toFloat()
                setColor(ListenPalette.previewBackgroundArgb(theme))
            }
        readingItemActionsBinding.listenStoryPreviewPill.setTextColor(ListenPalette.previewTextArgb(theme))
    }

    /** Up Next's small button beside Listen: hidden unless another story is playing. */
    private enum class UpNextButton { HIDDEN, ADD, QUEUED }

    /**
     * What this page's Listen button shows, so it's only touched when that changes: Pause or Resume for the story
     * playing, the preview pill without Archive, and the Up Next button.
     */
    private data class ListenButtonLook(
        @param:StringRes val text: Int,
        @param:DrawableRes val icon: Int,
        val showsPreviewPill: Boolean,
        val previewSeconds: Int,
        val upNext: UpNextButton,
    )

    private fun listenButtonLook(state: ListenUiState): ListenButtonLook {
        val hash = story?.storyHash
        val isThisStory = state.isStory(hash)
        val loaded = isThisStory && (state.phase == ListenPhase.READY || state.isLoading)
        // The synced profile goes first: Listen's last usage report can predate a change of plan.
        val archiveTier = isArchiveUser()
        val upNext =
            when {
                !state.isActive || isThisStory -> UpNextButton.HIDDEN
                state.isQueued(hash) -> UpNextButton.QUEUED
                else -> UpNextButton.ADD
            }
        return when {
            isThisStory && state.showsPause ->
                ListenButtonLook(R.string.listen_pause, R.drawable.ic_listen_pause, !archiveTier, state.previewSeconds, upNext)
            loaded -> ListenButtonLook(R.string.listen_resume, R.drawable.ic_listen, !archiveTier, state.previewSeconds, upNext)
            else -> ListenButtonLook(R.string.listen_story_button, R.drawable.ic_listen, !archiveTier, state.previewSeconds, upNext)
        }
    }

    private fun applyListenButtonLook(look: ListenButtonLook) {
        controlMotion?.invalidate()
        val actions = readingItemActionsBinding
        val showsUpNext = look.upNext != UpNextButton.HIDDEN
        // A Listen cell sharing a four-button row is too narrow for its label beside the Up Next button.
        val iconOnly = showsUpNext && listenRowSize >= COMPACT_LISTEN_ROW_SIZE
        actions.listenStoryButton.text = if (iconOnly) "" else getString(look.text)
        actions.listenStoryButton.contentDescription = getString(look.text)
        actions.listenStoryButton.iconPadding = if (iconOnly) 0 else UIUtils.dp2px(requireContext(), 6)
        actions.listenStoryButton.setIconResource(look.icon)
        storyStyle?.styleActionLabel(actions.listenStoryButton)
        actions.listenStoryPreviewPill.visibility = if (look.showsPreviewPill && !iconOnly) View.VISIBLE else View.GONE
        actions.listenStoryPreviewPill.text =
            resources.getQuantityString(R.plurals.listen_preview_pill_seconds, look.previewSeconds, look.previewSeconds)
        actions.listenQueueButton.visibility = if (showsUpNext) View.VISIBLE else View.GONE
        // With names off Listen is a small square like the rest, and widens only to hold the Up Next button.
        if (compactStoryButtonWidth > 0) {
            (actions.listenStoryButtonContainer.layoutParams as? LinearLayout.LayoutParams)?.let { params ->
                val width = if (showsUpNext) compactStoryButtonWidth * 2 + UIUtils.dp2px(requireContext(), 6) else compactStoryButtonWidth
                if (params.width != width) {
                    params.width = width
                    actions.listenStoryButtonContainer.layoutParams = params
                }
            }
        }
        if (showsUpNext) {
            val queued = look.upNext == UpNextButton.QUEUED
            actions.listenQueueButton.setIconResource(if (queued) R.drawable.ic_checkmark else R.drawable.ic_add)
            actions.listenQueueButton.iconSize = UIUtils.dp2px(requireContext(), if (queued) 16 else 12)
            actions.listenQueueButton.contentDescription =
                getString(if (queued) R.string.listen_queued_remove else R.string.listen_add_to_up_next)
        }
    }

    /** The + beside Listen, and the story menu's Up Next item: adds this story to Up Next, or takes it back out. */
    private fun toggleUpNext() {
        val currentStory = story ?: return
        if (listenManager.state.value.isQueued(currentStory.storyHash)) {
            listenManager.removeFromUpNext(currentStory.storyHash)
            showUpNextMessage(getString(R.string.listen_removed_from_up_next))
        } else {
            val position = listenManager.addToUpNext(currentStory)
            // ICU's ordinal keeps "2nd" right in every language.
            val message =
                MessageFormat(getString(R.string.listen_added_to_up_next), Locale.getDefault())
                    .format(arrayOf<Any>(position))
            showUpNextMessage(message)
        }
    }

    /** The confirmation sits above Listen's mini player, which would otherwise cover it. */
    private fun showUpNextMessage(message: String) {
        val reading = activity as? Reading
        if (reading != null) {
            // ReadingItemFragment.kt routes Up Next confirmations into the unified 6F Top Band-Strip card.
            reading.showReaderToast(
                title = message,
                style = ReaderToastCardView.Style.SUCCESS,
                accentColor = null,
                autoDismissMs = 1600L,
            )
            return
        }
        val activity = activity ?: return
        val root = activity.findViewById<View>(android.R.id.content) ?: return
        val snackbar = Snackbar.make(root, message, Snackbar.LENGTH_SHORT)
        activity.findViewById<View>(R.id.listen_mini_player)?.takeIf { it.isShown && it.height > 0 }?.let {
            snackbar.anchorView = it
        }
        snackbar.show()
    }

    /**
     * When Listen reads the extracted article because the feed only carries a summary, the story on screen switches
     * to Text view once, at playback start, so follow-along can highlight what's being read. The feed's default view
     * stays as it was.
     */
    private fun showListenTextIfNeeded(state: ListenUiState) {
        if (!state.isStory(story?.storyHash) || state.phase == ListenPhase.IDLE) {
            listenShowedText = false
            return
        }
        if (listenShowedText || state.textSource != LISTEN_TEXT_SOURCE_ORIGINAL) return
        listenShowedText = true
        if (selectedViewMode != DefaultFeedView.STORY) return
        selectedViewMode = DefaultFeedView.TEXT
        reloadStoryContent()
        (activity as? Reading)?.refreshViewModeControls()
    }

    fun listenToStory() {
        val currentStory = story ?: return
        val reading = activity as? Reading
        listenManager.listen(
            currentStory,
            reading?.listenQueue().orEmpty(),
            reading?.listenQueueName(),
            followsListOrder = reading?.listenFollowsListOrder() == true,
        )
    }

    /**
     * A tap on an audio card from storyMedia.js, through NewsblurWebview.java: play the file in Listen's player, or
     * queue it first or last in Up Next like the web's Play Next and Play Last.
     */
    fun onMediaMessage(
        webview: NewsblurWebview,
        json: String,
    ) {
        if (webview !== readingWebview) return
        val currentStory = story ?: return
        val (action, url) =
            try {
                val message = JSONObject(json)
                if (message.optString("type") != "media") return
                message.getString("action") to message.getString("url")
            } catch (_: JSONException) {
                return
            }
        // Only web addresses ever reach the player, whatever a story's own scripts might post.
        val scheme = Uri.parse(url).scheme?.lowercase(Locale.ROOT)
        if (scheme != "http" && scheme != "https") return
        when (action) {
            MEDIA_ACTION_PLAY -> listenManager.playMedia(currentStory, url)
            MEDIA_ACTION_NEXT, MEDIA_ACTION_LAST -> {
                val position = listenManager.queueMedia(currentStory, url, playNext = action == MEDIA_ACTION_NEXT) ?: return
                // ICU's ordinal keeps "2nd" right in every language.
                val message =
                    MessageFormat(getString(R.string.listen_added_to_up_next), Locale.getDefault())
                        .format(arrayOf<Any>(position))
                showUpNextMessage(message)
            }
        }
    }

    /** The audio cards' labels, which storyMedia.js can't read from strings.xml itself. */
    private fun mediaCardLabels(): Map<String, String> =
        mapOf(
            "play" to getString(R.string.listen_media_play),
            "pause" to getString(R.string.listen_pause),
            "resume" to getString(R.string.listen_resume),
            "play_next" to getString(R.string.listen_media_play_next),
            "play_last" to getString(R.string.listen_media_play_last),
        )

    /** Which file Listen's player has loaded and whether it's playing, paused or loading, for storyMedia.js. */
    private data class MediaCardState(
        val url: String?,
        val state: String,
    )

    private fun mediaCardStateOf(state: ListenUiState): MediaCardState {
        val url = state.story?.media?.url ?: return MediaCardState(url = null, state = "")
        val look =
            when {
                state.isLoading && state.playWhenReady -> "loading"
                state.showsPause -> "playing"
                else -> "paused"
            }
        return MediaCardState(url, look)
    }

    private fun applyMediaCardState(cards: MediaCardState) {
        mediaCardState = cards
        if (isWebViewReleasedForBackground || !isWebLoadFinished.get()) return
        val url = JSONObject.quote(cards.url.orEmpty())
        readingWebview?.evaluateJavascript("window.NB_media_set_state && NB_media_set_state($url, '${cards.state}');", null)
    }

    /** A paragraph tap from listenFollowAlong.js, through NewsblurWebview.java. */
    fun onListenMessage(
        webview: NewsblurWebview,
        json: String,
    ) {
        if (webview !== readingWebview) return
        listenFollower?.onMessage(json)
    }

    fun switchStorySavedState(notifyUser: Boolean = false) {
        story?.let {
            val saving = !it.starred
            val msg =
                if (saving) {
                    feedUtils.setStorySaved(it, true, requireContext(), emptyList(), emptyList())
                    getString(R.string.story_saved)
                } else {
                    feedUtils.setStorySaved(it, false, requireContext(), emptyList(), emptyList())
                    getString(R.string.story_unsaved)
                }
            if (notifyUser) {
                // ReadingItemFragment.kt renders saved confirmations with Sunrise Gold top strip + star.
                (activity as? Reading)?.showReaderToast(
                    title = msg,
                    style = if (saving) ReaderToastCardView.Style.SAVED else ReaderToastCardView.Style.INFO,
                    accentColor = feedBandAccentColor(),
                    autoDismissMs = 1400L,
                ) ?: UIUtils.showSnackBar(binding.root, msg)
            }
        } ?: Log.e(this.javaClass.name, "Error switching null story saved state.")
    }

    private fun updateSaveButton() {
        controlMotion?.invalidate()
        readingItemActionsBinding.saveStoryButton.setText(if (story!!.starred) R.string.unsave_this else R.string.save_this)
        readingItemActionsBinding.saveStoryButton.iconPadding = UIUtils.dp2px(requireContext(), 6)
        storyStyle?.styleActionLabel(readingItemActionsBinding.saveStoryButton)
    }

    @JvmOverloads
    fun openShareDialog(
        initialQuote: String? = null,
        overrideSourceUserId: String? = sourceUserId,
    ) {
        val currentStory = story ?: return
        if (parentFragmentManager.isStateSaved) return
        val highlightsList = ArrayList(storyHighlights)
        val existing = parentFragmentManager.findFragmentByTag(ShareDialogFragment.TAG) as? ShareDialogFragment
        if (existing != null && existing.isForStory(currentStory.storyHash)) {
            existing.updateHighlights(highlightsList)
            if (!initialQuote.isNullOrBlank()) {
                existing.setQuote(initialQuote)
            }
            return
        }
        existing?.dismissAllowingStateLoss()
        val newFragment = ShareDialogFragment.newInstance(currentStory, overrideSourceUserId, initialQuote, highlightsList)
        newFragment.show(parentFragmentManager, ShareDialogFragment.TAG)
    }

    private fun updateShareButton() {
        controlMotion?.invalidate()
        for (userId in story!!.sharedUserIds) {
            if (userId == this@ReadingItemFragment.userId!!) {
                readingItemActionsBinding.shareStoryButton.setText(R.string.already_shared)
                storyStyle?.styleActionLabel(readingItemActionsBinding.shareStoryButton)
                return
            }
        }
        readingItemActionsBinding.shareStoryButton.setText(R.string.share_this)
        readingItemActionsBinding.shareStoryButton.iconPadding = UIUtils.dp2px(requireContext(), 6)
        storyStyle?.styleActionLabel(readingItemActionsBinding.shareStoryButton)
    }

    private fun openAskAiDialog() {
        val currentStory = story ?: return
        if (parentFragmentManager.findFragmentByTag(AskAiBottomSheetFragment.TAG) != null) return

        AskAiBottomSheetFragment
            .newInstance(
                storyHash = currentStory.storyHash,
                storyTitle = UIUtils.fromHtml(currentStory.title).toString(),
            ).show(parentFragmentManager, AskAiBottomSheetFragment.TAG)
    }

    private fun setupItemCommentsAndShares(force: Boolean = false) {
        val socialSnapshot =
            story?.let { current ->
                listOf(
                    current.id,
                    current.sharedUserIds?.toList(),
                    current.friendUserIds?.toList(),
                    current.publicComments?.toList(),
                    current.friendsComments?.toList(),
                    current.friendsShares?.toList(),
                )
            }
        if (!force && socialSnapshot == lastSocialSnapshot) return
        lastSocialSnapshot = socialSnapshot
        SetupCommentSectionTask(this, binding.root, layoutInflater, story, iconLoader).execute()
    }

    private fun setupItemMetadata() {
        setupClusterStories()
        val snapshot = story?.let(::ReaderMetadataSnapshot)
        if (snapshot == lastMetadataSnapshot) return
        lastMetadataSnapshot = snapshot
        if (feedColor == null || feedFade == null || feedColor == "null" || feedFade == "null") {
            feedColor = "303030"
            feedFade = "505050"
            feedBorder = "202020"
        }
        val colors = intArrayOf(Color.parseColor("#$feedColor"), Color.parseColor("#$feedFade"))
        val gradient = GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP, colors)
        UIUtils.setViewBackground(binding.rowItemFeedHeader, gradient)

        val barInk = StoryHeaderPalette.legibleBarInk(colors[0], faviconText == "black")
        binding.readingFeedTitle.setTextColor(barInk)
        if (barInk != Color.WHITE) {
            binding.readingFeedTitle.setShadowLayer(1f, 0f, 1f, ContextCompat.getColor(requireContext(), R.color.half_white))
        } else {
            binding.readingFeedTitle.setShadowLayer(1f, 0f, 1f, ContextCompat.getColor(requireContext(), R.color.half_black))
        }
        if (!displayFeedDetails) {
            binding.readingFeedTitle.visibility = View.GONE
            binding.readingFeedIcon.visibility = View.GONE
        } else {
            loadSiteIcon(binding.readingFeedIcon)
            binding.readingFeedTitle.text = feedTitle
        }

        binding.readingItemDate.text = StoryUtils.formatLongDate(requireContext(), story!!.timestamp)

        // ReadingItemFragment.kt shares the tag row with the AI filter chips from setupTagsAndIntel.
        binding.readingItemTags.visibility =
            if (story!!.tags.isEmpty() && story!!.promptClassifiers.isNullOrEmpty()) View.GONE else View.VISIBLE

        if (selectedViewMode == DefaultFeedView.STORY && story!!.hasModifications) {
            binding.readingStoryChanges.visibility = View.VISIBLE
            binding.readingStoryChanges.setOnClickListener { loadStoryChanges() }
        }
        updateHiddenTextLink()

        if (story!!.starred && story!!.starredTimestamp != 0L) {
            val savedTimestampText =
                String.format(
                    resources.getString(R.string.story_saved_timestamp),
                    StoryUtils.formatLongDate(activity, story!!.starredTimestamp),
                )
            binding.readingItemSavedTimestamp.text = savedTimestampText
            binding.readingItemSavedTimestamp.visibility = View.VISIBLE
        } else {
            binding.readingItemSavedTimestamp.visibility = View.GONE
        }

        bindTeamReadBy()
        bindTeamStoryArea()

        binding.readingItemAuthors.setOnClickListener(
            View.OnClickListener {
                if (story!!.feedId == "0") return@OnClickListener // cannot train on feedless stories
                val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
                intelFrag.show(parentFragmentManager, StoryIntelTrainerFragment::class.java.name)
            },
        )
        val openFeedTrainerListener =
            View.OnClickListener {
                if (story!!.feedId == "0") return@OnClickListener // cannot train on feedless stories
                val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
                intelFrag.show(parentFragmentManager, StoryIntelTrainerFragment::class.java.name)
            }
        binding.readingFeedTitle.setOnClickListener(openFeedTrainerListener)
        binding.rowItemFeedHeader.setOnClickListener(openFeedTrainerListener)
        binding.readingItemTitle.setOnClickListener { openBrowser() }

        setupTagsAndIntel()
        nativeHeaderStoryHash = story?.storyHash
        animateHeaderEntrance()
    }

    // ReadingItemFragment.kt: in the S10 Quiet Stream layout, TeamStoryViews.kt renders the quiet Read by / N of M read
    // indicator inline inside the horizontal action row, so the standalone header row stays hidden whenever a team is active.
    private fun bindTeamReadBy() {
        val view = binding.readingItemTeamReadBy
        view.visibility = View.GONE
        view.text = null
    }

    // ReadingItemFragment.kt: S10 Quiet Stream team action line, must-read line, shared note, and inline/collapsed
    // comment thread right above the story body (team/TeamStoryViews.kt).
    private fun bindTeamStoryArea() {
        val currentStory = story
        val theme = prefsRepo.getResolvedTheme(requireContext())
        val dark = theme == ThemeValue.DARK || theme == ThemeValue.BLACK
        val colors = com.newsblur.design.AiClassifierPalette.colors(theme)
        com.newsblur.team.TeamStoryViews.bind(
            binding.readingItemTeamArea,
            currentStory,
            object : com.newsblur.team.TeamStoryViews.Host {
                override val scope = viewLifecycleOwner.lifecycleScope
                override val teamApi = this@ReadingItemFragment.teamApi
                override val dbHelper = this@ReadingItemFragment.dbHelper
                override val viewerId = prefsRepo.getUserId()?.toLongOrNull()
                override val viewerUsername = prefsRepo.getUserName()
                override val colors = colors
                override val dark = dark
                override val iconLoader = this@ReadingItemFragment.iconLoader

                override fun onStoryStateUpdated(
                    teamStoryJson: String?,
                    notes: String?,
                    notesBy: String?,
                    starred: Boolean?,
                ) {
                    val s = story ?: return
                    s.teamStoryJson = teamStoryJson
                    if (notes != null) s.userNotes = notes
                    if (notesBy != null) s.teamNotesBy = notesBy
                    if (starred != null) s.starred = starred
                    bindTeamStoryArea()
                    com.newsblur.service.NbSyncManager.submitUpdate(com.newsblur.service.NbSyncManager.UPDATE_STORY)
                }
            },
        )
    }

    private fun setupTagsAndIntel() {
        binding.readingItemTags.removeAllViews()
        // ReadingItemFragment.kt: the Tags switch on the Style screen hides a story's own tags, never the AI filter chips.
        val shownTags = if (storyStyle?.showsTags == false) emptyList() else story!!.tags.toList()
        binding.readingItemTags.visibility =
            if (shownTags.isEmpty() && story!!.promptClassifiers.isNullOrEmpty()) View.GONE else View.VISIBLE
        val tagGround = storyHeader().textGround(siteColor)
        for (tag in shownTags) {
            val isTrainedTag = classifier?.tags?.containsKey(tag) == true
            // ReadingItemFragment.kt: a header layout on an image, a dark ground or the site's color tints its tags.
            val tagTint = if (isTrainedTag) null else storyHeader().tagTint(siteColor)
            val tagLayout = if (tagTint != null) R.layout.chip_view_bare else storyStyle?.tagLayout ?: R.layout.chip_view
            val v = layoutInflater.inflate(if (isTrainedTag) R.layout.chip_view else tagLayout, null)

            val chip: Chip = v.findViewById(R.id.chip)
            chip.text = tag

            if (classifier != null && classifier!!.tags.containsKey(tag)) {
                when (classifier!!.tags[tag]) {
                    Classifier.LIKE -> {
                        chip.setChipBackgroundColorResource(R.color.tag_green)
                        chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.tag_green_text))
                        chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_up_green)
                    }

                    Classifier.DISLIKE -> {
                        chip.setChipBackgroundColorResource(R.color.tag_red)
                        chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.tag_red_text))
                        chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_down_red)
                    }

                    Classifier.SUPER_DISLIKE -> {
                        chip.setChipBackgroundColorResource(R.color.tag_dark_red)
                        chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.tag_red_text))
                        chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_down_double_crimson)
                    }
                }
            }

            storyStyle?.styleTag(chip, tag, isTrainedTag, binding.readingItemTitle, tagGround, tagTint)

            // tapping tags in saved stories doesn't bring up training
            if (!(fs!!.isAllSaved || fs!!.isAllHighlights || fs!!.singleSavedTag != null)) {
                v.setOnClickListener {
                    if (story!!.feedId == "0") return@setOnClickListener // cannot train on feedless stories
                    val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
                    intelFrag.show(parentFragmentManager, StoryIntelTrainerFragment::class.java.name)
                }
            }

            binding.readingItemTags.addView(v)
        }

        // Matched AI prompts explain why a story is focused or hidden, even past a disliked author.
        for (match in story!!.promptClassifiers.orEmpty()) {
            binding.readingItemTags.addView(createAiFilterChip(match))
        }

        setupUserTags()

        if (!TextUtils.isEmpty(story!!.authors)) {
            // ReadingItemFragment.kt: ReadingStoryHeader.kt writes the author's name; the trainer's mark is set here.
            binding.readingItemAuthors.compoundDrawablePadding = UIUtils.dp2px(requireContext(), 4)
            val authorScore = if (classifier != null) classifier!!.authors[story!!.authors] else null
            when (authorScore) {
                Classifier.LIKE -> {
                    binding.readingItemAuthors.setTextColor(ContextCompat.getColor(requireContext(), R.color.positive))
                    val icon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_up_green)
                    icon?.setBounds(0, 0, UIUtils.dp2px(requireContext(), 12), UIUtils.dp2px(requireContext(), 12))
                    binding.readingItemAuthors.setCompoundDrawablesRelative(null, null, icon, null)
                }
                Classifier.DISLIKE -> {
                    binding.readingItemAuthors.setTextColor(ContextCompat.getColor(requireContext(), R.color.negative))
                    val icon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_down_red)
                    icon?.setBounds(0, 0, UIUtils.dp2px(requireContext(), 12), UIUtils.dp2px(requireContext(), 12))
                    binding.readingItemAuthors.setCompoundDrawablesRelative(null, null, icon, null)
                }
                Classifier.SUPER_DISLIKE -> {
                    binding.readingItemAuthors.setTextColor(ContextCompat.getColor(requireContext(), R.color.super_negative))
                    val icon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_down_double_crimson)
                    icon?.setBounds(0, 0, UIUtils.dp2px(requireContext(), 14), UIUtils.dp2px(requireContext(), 14))
                    binding.readingItemAuthors.setCompoundDrawablesRelative(null, null, icon, null)
                }
                else -> {
                    binding.readingItemAuthors.setTextColor(
                        UIUtils.getThemedColor(requireContext(), R.attr.readingItemMetadata, android.R.attr.textColor),
                    )
                    binding.readingItemAuthors.setCompoundDrawablesRelative(null, null, null, null)
                }
            }
        }

        var title = story!!.title
        title = UIUtils.colourTitleFromClassifier(title, classifier)
        binding.readingItemTitle.text = UIUtils.fromHtml(title)

        storyStyle?.styleTitle(binding.readingItemTitle, story!!.read)
        // ReadingItemFragment.kt: the header's layout, and its byline, after the title and tags it arranges.
        applyStoryHeader()
    }

    private fun setupUserTags() {
        binding.readingItemUserTags.removeAllViews()

        if (story?.userTags?.isNotEmpty() == true) {
            for (tag in story!!.userTags) {
                val chipView = createTagChip(tag, story!!, fs!!)
                binding.readingItemUserTags.addView(chipView)
            }
            val addTagView = createTagChip(getString(R.string.add_tag), story!!, fs!!)
            binding.readingItemUserTags.addView(addTagView)
        } else if (story?.starred == true) {
            val addTagView = createTagChip(getString(R.string.add_tag), story!!, fs!!)
            binding.readingItemUserTags.addView(addTagView)
        }

        binding.readingItemUserTags.visibility = View.VISIBLE
    }

    private fun clusterStoriesForDetail(currentStory: Story, isArchive: Boolean): List<Story.ClusterStory> =
        currentStory.clusterStories.orEmpty()
            // story_detail_view.js includes both matched and related sources, including unsubscribed feeds.
            .filter { !it.feedId.isNullOrBlank() && !it.storyHash.isNullOrBlank() }
            .sortedByDescending { it.timestamp }
            .let { if (isArchive) it else it.take(1) }

    private fun setupClusterStories() {
        val currentStory = story
        if (currentStory == null) {
            lastClusterSnapshot = null
            hideClusterStories()
            return
        }
        val snapshot = ReaderClusterSnapshot(
            currentStory,
            isArchiveUser(),
            prefsRepo.getResolvedTheme(requireContext()),
        )
        if (snapshot == lastClusterSnapshot) return
        controlMotion?.invalidate()
        lastClusterSnapshot = snapshot
        binding.readingStoryClusterList.removeAllViews()

        val allClusterStories = clusterStoriesForDetail(currentStory, isArchive = true)
        if (allClusterStories.isEmpty()) {
            hideClusterStories()
            return
        }
        val visibleClusterStories = clusterStoriesForDetail(currentStory, isArchive = isArchiveUser())

        val palette = StoryClusterThemeStyle.palette(prefsRepo.getResolvedTheme(requireContext()))

        binding.readingStoryClusterDivider.setBackgroundColor(palette.detailSectionBorderColor)
        binding.readingStoryClusterContainer.setBackgroundColor(palette.detailSectionColor)
        binding.readingStoryClusterTitle.setTextColor(palette.metaColor)

        binding.readingStoryClusterTitle.text =
            resources.getQuantityString(R.plurals.story_cluster_header, allClusterStories.size, allClusterStories.size)

        visibleClusterStories.forEachIndexed { index, clusterStory ->
            val clusterView =
                layoutInflater.inflate(R.layout.view_story_cluster_item, binding.readingStoryClusterList, false)
            clusterView.tag = clusterStory.storyHash

            bindClusterItemView(
                clusterView = clusterView,
                clusterStory = clusterStory,
                showDivider = index > 0,
                onClick = {
                    when (
                        val target =
                            StoryClusterNavigationDecision.resolve(
                                currentFeedSet = fs,
                                currentFolderName = feedUtils.currentFolderName,
                                targetFeedId = clusterStory.feedId,
                                storyHash = clusterStory.storyHash,
                            )
                    ) {
                        is StoryClusterNavigationTarget.DirectReading -> {
                            UIUtils.startReadingActivity(requireContext(), target.feedSet, target.storyHash)
                        }

                        is StoryClusterNavigationTarget.FeedListReading -> {
                            val feed = feedUtils.getFeed(clusterStory.feedId)
                            if (feed == null) {
                                UIUtils.startReadingActivity(requireContext(), target.feedSet, target.storyHash)
                                return@bindClusterItemView
                            }
                            feedUtils.currentFolderName =
                                if (target.folderName == AppConstants.ROOT_FOLDER) {
                                    null
                                } else {
                                    target.folderName
                                }
                            FeedItemsList.startStoryActivity(requireContext(), target.feedSet, feed, target.folderName, target.storyHash)
                        }

                        null -> Unit
                    }
                },
            )

            binding.readingStoryClusterList.addView(clusterView)
        }

        val hiddenCount = allClusterStories.size - visibleClusterStories.size
        if (!isArchiveUser() && hiddenCount > 0) {
            binding.readingStoryClusterMore.text =
                resources.getQuantityString(R.plurals.story_cluster_more_sites, hiddenCount, hiddenCount) +
                "  •  " +
                getString(R.string.story_cluster_upgrade_archive)
            binding.readingStoryClusterMore.visibility = View.VISIBLE
            binding.readingStoryClusterMore.setBackground(
                StoryClusterThemeStyle.roundedBackground(
                    palette.upgradePillColor,
                    UIUtils.dp2px(requireContext(), 999).toFloat(),
                ),
            )
            binding.readingStoryClusterMore.setTextColor(palette.upgradeTextColor)
            val horizontalPadding = UIUtils.dp2px(requireContext(), 10)
            val verticalPadding = UIUtils.dp2px(requireContext(), 6)
            binding.readingStoryClusterMore.setPadding(horizontalPadding, verticalPadding, horizontalPadding, verticalPadding)
            binding.readingStoryClusterMore.setOnClickListener {
                UIUtils.startSubscriptionActivity(requireContext())
            }
        } else {
            binding.readingStoryClusterMore.visibility = View.GONE
            binding.readingStoryClusterMore.setOnClickListener(null)
        }

        binding.readingStoryClusterDivider.visibility = View.VISIBLE
        binding.readingStoryClusterContainer.visibility = View.VISIBLE
        syncStoryLoadingUi()
    }

    private fun hideClusterStories() {
        binding.readingStoryClusterDivider.visibility = View.GONE
        binding.readingStoryClusterContainer.visibility = View.GONE
        binding.readingStoryClusterMore.visibility = View.GONE
        binding.readingStoryClusterMore.setOnClickListener(null)
    }

    internal fun bindClusterItemView(
        clusterView: View,
        clusterStory: Story.ClusterStory,
        showDivider: Boolean,
        onClick: () -> Unit,
    ) {
        val palette = StoryClusterThemeStyle.palette(prefsRepo.getResolvedTheme(requireContext()))
        val isRead = clusterStory.read
        val rowView: View = clusterView.findViewById(R.id.story_cluster_detail_row)
        val dividerView: View = clusterView.findViewById(R.id.story_cluster_detail_divider)
        val outerBar: View = clusterView.findViewById(R.id.story_cluster_bar_outer)
        val innerBar: View = clusterView.findViewById(R.id.story_cluster_bar_inner)
        val sentimentView: ImageView = clusterView.findViewById(R.id.story_cluster_sentiment)
        val feedIconView: ImageView = clusterView.findViewById(R.id.story_cluster_feed_icon)
        val previewView: StoryThumbnailView = clusterView.findViewById(R.id.story_cluster_preview)
        val dateView: TextView = clusterView.findViewById(R.id.story_cluster_date)
        val badgeView: TextView = clusterView.findViewById(R.id.story_cluster_badge)
        val titleView: TextView = clusterView.findViewById(R.id.story_cluster_title)

        sentimentView.setImageResource(StoryClusterDisplayDecision.indicatorDrawableRes(clusterStory.score))

        val feed = feedUtils.getFeed(clusterStory.feedId)
        rowView.setBackgroundColor(palette.detailSectionColor)
        dividerView.visibility = if (showDivider) View.VISIBLE else View.GONE
        dividerView.setBackgroundColor(palette.detailRowBorderColor)
        outerBar.setBackgroundColor(UIUtils.decodeColourValue(feed?.faviconColor, Color.GRAY))
        innerBar.setBackgroundColor(UIUtils.decodeColourValue(feed?.faviconFade, Color.LTGRAY))

        val sentimentSize = if (clusterStory.score == 0) 10 else 12
        sentimentView.layoutParams =
            sentimentView.layoutParams.apply {
                width = UIUtils.dp2px(requireContext(), sentimentSize)
                height = UIUtils.dp2px(requireContext(), sentimentSize)
            }

        dateView.text = StoryUtils.formatRelativeShortDate(requireContext(), clusterStory.timestamp)
        dateView.setTextColor(if (isRead) palette.readMetaColor else palette.metaColor)

        titleView.text = UIUtils.fromHtml(clusterStory.title ?: "")
        titleView.setTextColor(if (isRead) palette.readTitleColor else palette.titleColor)
        StoryClusterBadgeViewBinder.bind(
            badgeView,
            requireContext(),
            clusterStory.clusterTier,
            palette,
            isRead,
        )

        bindClusterFeedIcon(feed, feedIconView)
        bindClusterPreview(
            previewView = previewView,
            badgeView = badgeView,
            titleView = titleView,
            dateView = dateView,
            thumbnailUrl = clusterStory.thumbnailUrl ?: feedUtils.getStoryThumbnailUrl(clusterStory.storyHash),
            isRead = isRead,
        )

        outerBar.alpha = if (isRead) 0.15f else 1.0f
        innerBar.alpha = if (isRead) 0.15f else 1.0f
        sentimentView.imageAlpha = if (isRead) 38 else 255
        feedIconView.imageAlpha = if (isRead) 102 else 255
        dateView.alpha = 1.0f
        titleView.alpha = 1.0f

        clusterView.setOnClickListener { onClick() }
    }

    private fun bindClusterPreview(
        previewView: StoryThumbnailView,
        badgeView: TextView,
        titleView: TextView,
        dateView: TextView,
        thumbnailUrl: String?,
        isRead: Boolean,
    ) {
        if (thumbnailUrl.isNullOrBlank()) {
            updateClusterEndAnchors(titleView, badgeView, hasPreview = false, previewId = previewView.id, dateId = dateView.id)
            previewView.visibility = View.GONE
            previewView.setImageDrawable(null)
            return
        }

        updateClusterEndAnchors(titleView, badgeView, hasPreview = true, previewId = previewView.id, dateId = dateView.id)
        previewView.visibility = View.VISIBLE
        previewView.imageAlpha = if (isRead) 115 else 255
        previewView.setImageDrawable(null)
        clusterThumbnailLoader.displayImage(
            thumbnailUrl,
            previewView,
            UIUtils.dp2px(requireContext(), 48),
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

    private fun bindClusterFeedIcon(
        feed: com.newsblur.domain.Feed?,
        target: ImageView,
    ) {
        if (feed == null) {
            target.visibility = View.GONE
            return
        }

        val customFeedIcon: CustomIcon? = BlurDatabaseHelper.getFeedIcon(feed.feedId)
        if (customFeedIcon != null) {
            val iconSize = UIUtils.dp2px(requireContext(), 16)
            val iconBitmap = CustomIconRenderer.renderIcon(requireContext(), customFeedIcon, iconSize)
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

    private fun isArchiveUser(): Boolean = prefsRepo.getIsArchive() || prefsRepo.getIsPro()

    private fun createAiFilterChip(match: PromptClassifierMatch): View {
        val v = layoutInflater.inflate(R.layout.chip_view, null)
        val chip: Chip = v.findViewById(R.id.chip)
        chip.text = aiFilterChipText(requireContext(), match)
        chip.ellipsize = TextUtils.TruncateAt.END
        if (match.isFocus) {
            chip.setChipBackgroundColorResource(R.color.tag_green)
            chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.tag_green_text))
            chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_up_green)
        } else {
            chip.setChipBackgroundColorResource(R.color.tag_red)
            chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.tag_red_text))
            chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_thumb_down_red)
        }
        // Like the tag chips above, tapping opens the trainer, whose AI filter card holds this prompt.
        if (!(fs!!.isAllSaved || fs!!.isAllHighlights || fs!!.singleSavedTag != null)) {
            v.setOnClickListener {
                if (story!!.feedId == "0") return@setOnClickListener // cannot train on feedless stories
                val intelFrag = StoryIntelTrainerFragment.newInstance(story, fs)
                intelFrag.show(parentFragmentManager, StoryIntelTrainerFragment::class.java.name)
            }
        }
        return v
    }

    private fun createTagChip(
        tag: String,
        story: Story,
        feedSet: FeedSet,
    ): View {
        val v = layoutInflater.inflate(R.layout.chip_view, null)
        val chip: Chip = v.findViewById(R.id.chip)
        chip.text = tag
        chip.chipIcon = ContextCompat.getDrawable(requireContext(), R.drawable.ic_tag)
        v.setOnClickListener {
            showUserTagsFragment(story, feedSet)
        }
        return v
    }

    private fun showUserTagsFragment(
        story: Story,
        feedSet: FeedSet,
    ) {
        val userTagsFragment = StoryUserTagsFragment.newInstance(story, feedSet)
        userTagsFragment.show(childFragmentManager, StoryUserTagsFragment::class.java.name)
    }

    fun switchSelectedViewMode() {
        // if we were already in text mode, switch back to story mode
        if (selectedViewMode == DefaultFeedView.TEXT) {
            setViewMode(DefaultFeedView.STORY)
        } else {
            setViewMode(DefaultFeedView.TEXT)
        }

        (requireActivity() as Reading).viewModeChanged()
        // telling the activity to change modes will chain a call to viewModeChanged()
    }

    private fun setViewMode(newMode: DefaultFeedView) {
        selectedViewMode = newMode
        prefsRepo.setDefaultViewModeForFeed(story!!.feedId, newMode)
    }

    fun viewModeChanged() {
        synchronized(selectedViewMode) {
            selectedViewMode = prefsRepo.getDefaultViewModeForFeed(story!!.feedId)
        }
        // these can come from async tasks
        activity?.runOnUiThread { reloadStoryContent() }
    }

    private fun feedBandAccentColor(): Int? {
        val feedColor = story?.feedId?.let { dbHelper.getFeed(it)?.faviconColor }
        return ReaderToastCardView.bandColorFromHex(feedColor)
    }

    fun cancelActiveTextFetch() {
        // ReadingItemFragment.kt cancels an in-flight Text View fetch and reverts to Story View cleanly.
        textFetchGeneration += 1
        hasNotifiedTextViewFailure = false
        setViewMode(DefaultFeedView.STORY)
        (activity as? Reading)?.let { reading ->
            reading.hideReaderToast(animated = true)
            reading.viewModeChanged()
        }
    }

    fun syncTextViewToastIfActive() {
        val reading = activity as? Reading ?: return
        if (!reading.isActiveReadingFragment(this)) return
        if (selectedViewMode == DefaultFeedView.STORY) {
            reading.hideReaderToast(animated = true, onlyIfLoading = true)
            return
        }
        when {
            textViewUnavailable -> {
                if (!hasNotifiedTextViewFailure) {
                    hasNotifiedTextViewFailure = true
                    reading.showReaderToast(
                        title = getString(R.string.orig_text_failed),
                        subtitle = ReaderToastCardView.hostSubtitle(story?.permalink, null),
                        style = ReaderToastCardView.Style.ERROR,
                        accentColor = null,
                        onCancel = null,
                        showsDismissButton = true,
                        autoDismissMs = 3200L,
                    )
                }
            }
            originalText == null -> {
                val activeGen = textFetchGeneration
                reading.showReaderToast(
                    title = getString(R.string.orig_text_loading),
                    subtitle = ReaderToastCardView.hostSubtitle(story?.permalink, getString(R.string.overlay_text)),
                    style = ReaderToastCardView.Style.LOADING,
                    accentColor = feedBandAccentColor(),
                    onCancel = {
                        if (textFetchGeneration == activeGen) {
                            cancelActiveTextFetch()
                        }
                    },
                    showsDismissButton = false,
                    autoDismissMs = 0L,
                )
            }
            else -> {
                reading.hideReaderToast(animated = true, onlyIfLoading = true)
            }
        }
    }

    private fun reloadStoryContent() {
        if (isWebViewReleasedForBackground && !isRestoringReleasedWebView) return

        // ReadingItemFragment.kt replaces the legacy inline italic text banners with the bottom 6F toast card.
        binding.readingTextloading.visibility = View.GONE
        binding.readingTextmodefailed.visibility = View.GONE
        syncStoryLoadingUi()

        var needStoryContent = false
        var enableStoryChanges = false

        if (selectedViewMode == DefaultFeedView.STORY) {
            hasNotifiedTextViewFailure = false
            needStoryContent = true
            enableStoryChanges = story != null && story!!.hasModifications
        } else {
            when {
                textViewUnavailable -> {
                    needStoryContent = true
                }

                originalText == null -> {
                    textFetchGeneration += 1
                    hasNotifiedTextViewFailure = false
                    enableProgress(true)
                    story?.let { viewModel.loadOriginalText(it.storyHash) } ?: activity?.finish()
                    // still show the story mode version, as the text mode one may take some time
                    needStoryContent = true
                }

                else -> {
                    setupWebview(originalText!!) // TODO extract images
                    onContentLoadFinished()
                }
            }
        }

        syncTextViewToastIfActive()

        if (needStoryContent) {
            if (storyContent == null) {
                story?.let { viewModel.loadStoryContent(it.storyHash) } ?: activity?.finish()
            } else {
                setupWebview(storyContent!!) // TODO extract images
                onContentLoadFinished()
            }
        }

        binding.readingStoryChanges.visibility = if (enableStoryChanges) View.VISIBLE else View.GONE
        updateHiddenTextLink()
    }

    // The Text view shows the article text, unless it couldn't be extracted and the story stands in.
    private fun showsOriginalText(): Boolean = selectedViewMode == DefaultFeedView.TEXT && !textViewUnavailable

    /**
     * media/js/newsblur/views/story_detail_view.js's "Show hidden text" link beside the date, on a
     * story or Text view article the reader's Hide Text patterns removed text from.
     */
    private fun updateHiddenTextLink() {
        val story = story ?: return
        val inTextView = showsOriginalText()
        val hasHiddenText = if (inTextView) originalText != null && originalTextHasHiddenText else story.hasHiddenText
        val showing = if (inTextView) showingHiddenOriginalText else showingHiddenText
        binding.readingHiddenText.isVisible = hasHiddenText
        binding.readingHiddenText.setText(if (showing) R.string.story_hide_hidden_text else R.string.story_show_hidden_text)
        binding.readingHiddenText.setOnClickListener { toggleHiddenText() }
    }

    /**
     * Fetches the story again with the text the reader's Hide Text patterns removed marked as
     * <del class="NB-hidden-text"> (pink, never struck through, see assets/reading.css), or without
     * it again, like story_detail_view.js toggle_hidden_text. The story keeps showing its changes if
     * they're shown, and the Text view fetches its article text instead.
     */
    private fun toggleHiddenText() {
        val story = story ?: return
        if (isLoadingHiddenText) return
        val inTextView = showsOriginalText()
        val show = !(if (inTextView) showingHiddenOriginalText else showingHiddenText)
        val showChanges = storyChangesState == StoryChangesState.HIDE_CHANGES
        isLoadingHiddenText = true
        viewLifecycleOwner.lifecycleScope.launch {
            val content =
                withContext(Dispatchers.IO) {
                    if (inTextView) {
                        storyApi.getStoryText(FeedUtils.inferFeedId(story.storyHash), story.storyHash, show)?.originalText
                    } else {
                        storyApi.getStoryChanges(story.storyHash, showChanges, show)?.takeIf { !it.isError }?.story?.content
                    }
                }
            isLoadingHiddenText = false
            // A failed fetch leaves the link as it was, to try again.
            if (content == null) return@launch
            if (inTextView) {
                originalText = content
                showingHiddenOriginalText = show
            } else {
                storyContent = content
                showingHiddenText = show
            }
            reloadStoryContent()
        }
    }

    private fun enableProgress(loading: Boolean) {
        (activity as Reading?)?.enableLeftProgressCircle(loading)
    }

    private fun resetStoryRenderState() {
        cancelPendingConfigurationChangeRestore()
        invalidateReaderAnchorCapture()
        readerAnchorCapturedScrollY = null
        hasCompletedInitialStoryRender = false
        isContentLoadFinished = false
        isWebLoadFinished.set(false)
        isWebVisualStateReady = false
        isLoadFinished.set(false)
    }

    private fun updateStoryActionsVisibility() {
        val actions = readingItemActionsBinding
        actions.actionsContainer.isVisible =
            hasCompletedInitialStoryRender &&
            articleReveal.isVisible &&
            actions.storyActionButtonsRow.childCount > 0
    }

    private fun syncStoryLoadingUi() {
        updateStoryActionsVisibility()
        // ReadingItemFragment.kt keeps below-article sections laid out without flashing them under the title.
        val footerVisibility = if (articleReveal.isVisible) View.VISIBLE else View.INVISIBLE
        for (section in listOf(binding.readingStoryClusterDivider, binding.readingStoryClusterContainer)) {
            if (section.visibility != View.GONE) section.visibility = footerVisibility
        }
        readingItemActionsBinding.commentsContainer.visibility = footerVisibility
        readingItemActionsBinding.readerTraversalFooter.visibility = footerVisibility
        enableProgress(shouldShowLoadingProgress())
    }

    private fun shouldShowLoadingProgress(): Boolean =
        !hasCompletedInitialStoryRender ||
            (
                selectedViewMode == DefaultFeedView.TEXT &&
                    originalText == null &&
                    !textViewUnavailable
            )

    private fun maybeFinishInitialStoryRender() {
        if (hasCompletedInitialStoryRender) return
        if (!isContentLoadFinished || !isWebLoadFinished.get() || !isWebVisualStateReady) return

        hasCompletedInitialStoryRender = true
        syncStoryLoadingUi()
    }

    /**
     * Lets the pager offer us an updated version of our story when a new cursor is
     * cycled in. This class takes the responsibility of ensureing that the cursor
     * index has not shifted, though, by checking story IDs.
     */
    fun offerStoryUpdate(story: Story?) {
        if (story == null) return
        if (story.storyHash != this.story!!.storyHash) {
            com.newsblur.util.Log
                .d(this, "prevented story list index offset shift")
            return
        }
        val readChanged = this.story!!.read != story.read
        this.story = story
        if (readChanged && view != null && readingItemActionsBinding.markReadStoryButton.parent != null) updateReadButton(story.read)
        // if (AppConstants.VERBOSE_LOG) com.newsblur.util.Log.d(this, "got fresh story");
    }

    fun handleUpdate(updateType: Int) {
        if (updateType and UPDATE_STORY_CONTENT != 0) {
            // The stored story changed under this reader, as after a Hide Text change
            // (util/ReadingAction.kt), so its body and Text view are read again.
            storyContent = null
            originalText = null
            textViewUnavailable = false
            originalTextHasHiddenText = false
            showingHiddenText = false
            showingHiddenOriginalText = false
            storyChangesState = StoryChangesState.SHOW_CHANGES
            binding.readingStoryChanges.setText(R.string.story_show_changes)
            reloadStoryContent()
        }
        if (updateType and UPDATE_STORY != 0) {
            updateSaveButton()
            updateShareButton()
            updateMarkStoryReadState()
            setupItemCommentsAndShares()
            setupItemMetadata()
        }
        if (updateType and UPDATE_TEXT != 0) {
            reloadStoryContent()
        }
        if (updateType and UPDATE_SOCIAL != 0) {
            updateShareButton()
            setupItemCommentsAndShares(force = true)
        }
        if (updateType and UPDATE_INTEL != 0) {
            classifier = dbHelper.getClassifierForFeed(story!!.feedId)
            setupTagsAndIntel()
        }
    }

    private fun loadStoryChanges() {
        val showChanges = storyChangesState == null || storyChangesState === StoryChangesState.SHOW_CHANGES
        story?.let { story ->
            lifecycleScope.executeAsyncTask(
                onPreExecute = {
                    binding.readingStoryChanges.setText(R.string.story_changes_loading)
                },
                doInBackground = {
                    // Hidden text the reader brought back stays shown with or without the changes.
                    storyApi.getStoryChanges(story.storyHash, showChanges, showingHiddenText)
                },
                onPostExecute = { response ->
                    if (response != null && !response.isError && response.story != null) {
                        storyContent = response.story.content
                        refreshStoryHeader()
                        reloadStoryContent()
                        binding.readingStoryChanges.setText(
                            if (showChanges) R.string.story_hide_changes else R.string.story_show_changes,
                        )
                        storyChangesState = if (showChanges) StoryChangesState.HIDE_CHANGES else StoryChangesState.SHOW_CHANGES
                    } else {
                        binding.readingStoryChanges.setText(
                            if (showChanges) R.string.story_show_changes else R.string.story_hide_changes,
                        )
                    }
                },
            )
        }
    }

    private fun setupWebview(content: String) {
        // sometimes we get called before the activity is ready. abort, since we will get a refresh when
        // the cursor loads
        activity?.let {
            it.runOnUiThread { setupWebviewInternal(content) }
        }
    }

    private fun setupWebviewInternal(content: String) {
        if (activity == null || view == null) return
        if (isWebViewReleasedForBackground && !isRestoringReleasedWebView) return
        val size = prefsRepo.getReadingTextSize()
        val mediaLabels = mediaCardLabels()
        val request =
            ReaderHtmlRequest(
                content = content,
                fontCss = prefsRepo.getFont().forWebView(size),
                theme = prefsRepo.getResolvedTheme(requireContext()),
                nightMask = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK,
                enableHighlights = enableHighlights,
                textClassifiers = classifier?.texts?.toMap().orEmpty(),
                textRegexClassifiers = classifier?.textRegex?.toMap().orEmpty(),
                interfaceRtl = resources.configuration.layoutDirection == View.LAYOUT_DIRECTION_RTL,
            )
        // ReadingItemFragment.kt reads the header's state here, on the main thread, for the page built off it.
        val bodyClasses = storyBodyClasses()
        val leadImage = activeLeadImage()
        documentRenderer.submit(
            scope = viewLifecycleOwner.lifecycleScope,
            request = request,
            prepare = {
                // ReadingItemFragment.kt keeps image file checks and HTML preparation off the animation thread.
                withContext(Dispatchers.IO) {
                    val offlineHtml = swapInOfflineImages(request.content)
                    val bodyClassifier =
                        Classifier().apply {
                            texts.putAll(request.textClassifiers)
                            textRegex.putAll(request.textRegexClassifiers)
                        }
                    PreparedReaderDocument(
                        html =
                            StoryUtil.buildMinimalHtml(
                                storyHtml = offlineHtml,
                                fontCss = request.fontCss,
                                themeValue = request.theme,
                                nightMask = request.nightMask,
                                enableHighlights = request.enableHighlights,
                                classifier = bodyClassifier,
                                interfaceRtl = request.interfaceRtl,
                                mediaLabels = mediaLabels,
                                bodyClasses = bodyClasses,
                                leadImage = leadImage,
                            ),
                    )
                }
            },
            display = { document ->
                isWebViewReleasedForBackground = false
                isRestoringReleasedWebView = false
                isWebLoadFinished.set(false)
                isWebVisualStateReady = false
                val webview = ensureReadingWebview()
                articleReveal.prepare(webview)
                syncStoryLoadingUi()
                webview.loadDataWithBaseURL(READING_BASE_URL, document.html, "text/html", "UTF-8", null)
                hasWebViewContent = true
                onContentLoadFinished()
            },
        )
    }

    private fun applyStoryHighlights() {
        if (!enableHighlights || isWebViewReleasedForBackground) return
        val json = JSONArray(storyHighlights).toString()
        ensureReadingWebview().evaluateJavascript("NB_applyHighlights($json);", null)
    }

    private fun swapInOfflineImages(htmlString: String): String {
        val html = StringBuilder(htmlString.length)
        var copiedUntil = 0
        val imageTagMatcher = imgSniff.matcher(htmlString)
        while (imageTagMatcher.find()) {
            val url = imageTagMatcher.group(2) ?: continue
            val localPath = storyImageCache.getWebViewImageCache(url) ?: continue
            // ReadingItemFragment.kt replaces only original source spans, never attributes added for an earlier copy of the same image.
            html.append(htmlString, copiedUntil, imageTagMatcher.start(1))
            html.append("src=\"$localPath\" data-nb-original-src=\"$url\"")
            copiedUntil = imageTagMatcher.end(2) + 1
        }
        return html.append(htmlString, copiedUntil, htmlString.length).toString()
    }

    /** We have pushed our desired content into the WebView.  */
    private fun onContentLoadFinished() {
        isContentLoadFinished = true
        maybeFinishInitialStoryRender()
        checkLoadStatus()
    }

    /** The webview has finished loading our desired content.  */
    fun onWebLoadFinished() {
        if (isWebViewReleasedForBackground) return
        if (!isWebLoadFinished.getAndSet(true)) {
            ensureReadingWebview().evaluateJavascript("loadImages();", null)
            listenFollower?.onDocumentLoaded()
            applyMediaCardState(mediaCardState)
        }
        maybeFinishInitialStoryRender()
        checkLoadStatus()
    }

    fun onWebVisualStateReady() {
        if (isWebViewReleasedForBackground) return
        isWebVisualStateReady = true
        articleReveal.ready()
        maybeFinishInitialStoryRender()
        story?.storyHash?.let { (activity as? Reading)?.onReaderPageVisualReady(it) }
    }

    private fun animateHeaderEntrance() {
        controlMotion?.invalidate()
        if (nativeHeaderStoryHash == null || !isResumed || !::binding.isInitialized || controlMotion != null) return
        controlMotion = com.newsblur.view.ReaderControlMotion(binding.root, ::readerMotionControls, { isResumed })
    }

    private fun readerMotionControls(): List<com.newsblur.view.ReaderControlMotion.Control> {
        val actions = readingItemActionsBinding
        val controls = mutableListOf<com.newsblur.view.ReaderControlMotion.Control>()
        fun add(view: View, identity: Any = view.id, state: Any? = (view as? TextView)?.text?.toString()) {
            controls.add(com.newsblur.view.ReaderControlMotion.Control(view, identity,
                listOf(state, view.isEnabled, view.contentDescription?.toString())))
        }
        listOf(binding.readingFeedTitle, binding.readingItemTitle, binding.readingItemDate, binding.readingItemAuthors,
            actions.markReadStoryButton, actions.trainStoryButton, actions.saveStoryButton, actions.shareStoryButton, actions.askAiStoryButton,
            binding.readingStoryClusterTitle, binding.readingStoryClusterMore,
        ).forEach { add(it) }
        add(actions.readingFriendCommentHeader, state = actions.readingFriendCommentTotal.text.toString())
        add(actions.readingFriendEmptyshareHeader, state = actions.readingFriendEmptyshareTotal.text.toString())
        add(actions.readingPublicCommentHeader, state = actions.readingPublicCommentTotal.text.toString())
        add(actions.listenStoryButtonContainer, state = actions.listenStoryButton.contentDescription?.toString())
        add(actions.listenQueueButton)
        for (id in listOf(R.id.shared_by, R.id.comment_by)) binding.root.findViewById<View>(id)?.let { add(it) }
        // ReadingItemFragment.kt keys rebuilt social/cluster rows by content, so unchanged controls do not replay.
        for (id in listOf(R.id.reading_social_shareimages, R.id.reading_social_commentimages,
            R.id.reading_story_cluster_list, R.id.reading_friend_comment_container,
            R.id.reading_friend_emptyshare_container, R.id.reading_public_comment_container)) {
            val group = binding.root.findViewById<ViewGroup>(id) ?: continue
            for (index in 0 until group.childCount) {
                val child = group.getChildAt(index)
                val identity = id to (child.tag ?: index)
                val text = (child.findViewById<TextView>(R.id.comment_text)
                    ?: child.findViewById<TextView>(R.id.story_cluster_title))?.text?.toString()
                val quote = child.findViewById<TextView>(R.id.comment_quote_text)?.text?.toString()
                add(child, identity, if (quote.isNullOrEmpty()) text else listOf(quote, text))
            }
        }
        return controls
    }

    fun isNativeHeaderReady(storyHash: String): Boolean =
        ::binding.isInitialized && nativeHeaderStoryHash == storyHash &&
            binding.readingItemTitle.let { it.width > 0 && it.height > 0 && !it.isLayoutRequested }

    fun isArticleVisible(): Boolean = articleReveal.isVisible

    fun isReadyForDisplay(): Boolean =
        hasWebViewContent && isWebVisualStateReady && articleReveal.isVisible &&
            readingWebview?.let { it.width > 0 && it.height > 0 && !it.isLayoutRequested } == true

    fun releaseWebViewForBackground() {
        if (!::binding.isInitialized || isWebViewReleasedForBackground || readingWebview == null) return

        isWebViewReleasedForBackground = true
        isRestoringReleasedWebView = false
        val shouldCapture =
            shouldCaptureScrollPositionBeforeWebViewRelease(
                isViewStarted = lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED),
                hasSavedScrollPosition = hasSavedScrollPosition,
            )
        logReaderRestore(
            "releaseWebView shouldCapture=$shouldCapture state=${lifecycle.currentState} " +
                "savedPx=$savedScrollPosPx savedRel=$savedScrollPosRel preferAbs=$preferAbsoluteScrollRestore",
        )
        if (shouldCapture) {
            captureCurrentScrollPosition(preferAbsoluteRestore = true, reason = "release")
        }
        documentRenderer.clear()
        destroyReadingWebviewForBackground()
    }

    /** The social UI has finished loading from the DB.  */
    fun onSocialLoadFinished() {
        controlMotion?.invalidate()
        isSocialLoadFinished = true
        checkLoadStatus()
    }

    private fun checkLoadStatus() {
        synchronized(isLoadFinished) {
            if (isContentLoadFinished && isWebLoadFinished.get() && isSocialLoadFinished) {
                // iff this is the first time all content has finished loading, trigger any UI
                // behaviour that is position-dependent
                if (!isLoadFinished.getAndSet(true)) {
                    onLoadFinished()
                }

                applyStoryHighlights()
            }
        }
    }

    /**
     * A hook for performing actions that need to happen after all of the view has loaded, including
     * the story's HTML content, all metadata views, and all associated social views.
     */
    private fun onLoadFinished() {
        // if there was a scroll position saved, restore it
        if (hasSavedScrollPosition) {
            scheduleSavedScrollRestore()
        }
        scheduleReaderAnchorCapture()
    }

    private fun scheduleSavedScrollRestore(
        attempt: Int = 0,
        previousAppliedScrollY: Int? = null,
    ) {
        val delayMs = STORY_SCROLL_RESTORE_DELAYS_MS.getOrNull(attempt) ?: return
        binding.readingScrollview.postDelayed({
            if (!::binding.isInitialized || !hasSavedScrollPosition) return@postDelayed
            if (!shouldApplyScrollRestore(binding.readingScrollview.scrollY, previousAppliedScrollY)) {
                logReaderRestore(
                    "restore skipped attempt=$attempt current=${binding.readingScrollview.scrollY} " +
                        "previousApplied=$previousAppliedScrollY",
                )
                return@postDelayed
            }

            val contentHeight = binding.readingScrollview.getChildAt(0).measuredHeight
            val desiredScrollY =
                resolveRestoredScrollY(
                    contentHeight = contentHeight,
                    savedScrollPosRel = savedScrollPosRel,
                    savedScrollPosPx = savedScrollPosPx,
                    preferAbsoluteScrollRestore = preferAbsoluteScrollRestore,
                )
            val maxScrollY = maxRestoredScrollY(contentHeight, binding.readingScrollview.height)
            val restoreY = desiredScrollY.coerceIn(0, maxScrollY)
            binding.readingScrollview.scrollTo(0, restoreY)

            val appliedScrollY = binding.readingScrollview.scrollY
            val shouldRetry =
                shouldRetryScrollRestore(
                    desiredScrollY = desiredScrollY,
                    maxScrollY = maxScrollY,
                    appliedScrollY = appliedScrollY,
                    attempt = attempt,
                    maxAttempts = STORY_SCROLL_RESTORE_DELAYS_MS.size,
                )
            logReaderRestore(
                "restore attempt=$attempt desired=$desiredScrollY max=$maxScrollY applied=$appliedScrollY " +
                    "contentHeight=$contentHeight viewport=${binding.readingScrollview.height} retry=$shouldRetry",
            )
            if (shouldRetry) {
                scheduleSavedScrollRestore(attempt + 1, appliedScrollY)
            }
        }, delayMs)
    }

    private fun scheduleReaderAnchorCapture() {
        if (!hasCompletedInitialStoryRender || pendingConfigurationChangeRestore != null) return

        val scrollView = binding.readingScrollview
        readerAnchorCaptureRunnable?.let(scrollView::removeCallbacks)
        val captureGeneration = ++readerAnchorCaptureGeneration
        readerAnchorCaptureRunnable =
            Runnable {
                captureReaderAnchor(
                    scrollY = scrollView.scrollY,
                    captureGeneration = captureGeneration,
                )
            }.also {
                scrollView.postDelayed(it, READER_ANCHOR_CAPTURE_DELAY_MS)
            }
    }

    private fun captureReaderAnchor(
        scrollY: Int,
        captureGeneration: Long,
    ) {
        val webView = readingWebview ?: return
        if (webView.height <= 0) return

        val visibleWebViewY = scrollY - webView.top
        if (visibleWebViewY !in 0 until webView.height) {
            readerAnchorCapturedScrollY = null
            return
        }

        val documentYFraction = visibleWebViewY.toDouble() / webView.height
        webView.evaluateJavascript("NB_capture_reader_anchor($documentYFraction);") { result ->
            if (
                captureGeneration != readerAnchorCaptureGeneration ||
                pendingConfigurationChangeRestore != null ||
                readingWebview !== webView
            ) {
                return@evaluateJavascript
            }
            readerAnchorCapturedScrollY =
                if (result == "true") {
                    scrollY
                } else {
                    null
                }
            logReaderRestore(
                "anchor capture result=$result scroll=$scrollY webTop=${webView.top} " +
                    "webHeight=${webView.height} fraction=$documentYFraction",
            )
        }
    }

    private fun scheduleConfigurationChangeScrollRestore(
        source: ConfigurationChangeScrollSource,
        attempt: Int = 0,
    ) {
        val delayMs = STORY_SCROLL_RESTORE_DELAYS_MS.getOrNull(attempt) ?: return
        val scrollView = binding.readingScrollview
        scrollView.postDelayed({
            if (!isCurrentConfigurationChangeRestore(source, scrollView)) return@postDelayed

            if (source.hasReaderAnchor) {
                resolveReaderAnchorAfterConfigurationChange(source, scrollView, attempt)
            } else {
                restoreConfigurationChangeFallback(source, scrollView, attempt)
            }
        }, delayMs)
    }

    private fun resolveReaderAnchorAfterConfigurationChange(
        source: ConfigurationChangeScrollSource,
        scrollView: ReadingScrollView,
        attempt: Int,
    ) {
        val webView = readingWebview
        if (webView == null || webView !== source.webView || webView.height <= 0) {
            retryOrFallbackConfigurationChangeRestore(source, scrollView, attempt)
            return
        }

        webView.evaluateJavascript("NB_resolve_reader_anchor();") { result ->
            if (!isCurrentConfigurationChangeRestore(source, scrollView) || readingWebview !== webView) {
                return@evaluateJavascript
            }

            val resolution = parseReaderAnchorResolution(result)
            if (resolution == null) {
                retryOrFallbackConfigurationChangeRestore(source, scrollView, attempt)
                return@evaluateJavascript
            }
            if (
                !resolution.layoutChanged &&
                attempt < STORY_SCROLL_RESTORE_DELAYS_MS.lastIndex
            ) {
                scheduleConfigurationChangeScrollRestore(source, attempt + 1)
                return@evaluateJavascript
            }

            val desiredScrollY =
                resolveReaderAnchorScrollY(
                    webViewTop = webView.top,
                    webViewHeight = webView.height,
                    documentYFraction = resolution.documentYFraction,
                )
            applyConfigurationChangeScrollRestore(source, scrollView, desiredScrollY, "anchor")
        }
    }

    private fun retryOrFallbackConfigurationChangeRestore(
        source: ConfigurationChangeScrollSource,
        scrollView: ReadingScrollView,
        attempt: Int,
    ) {
        if (attempt < STORY_SCROLL_RESTORE_DELAYS_MS.lastIndex) {
            scheduleConfigurationChangeScrollRestore(source, attempt + 1)
        } else {
            restoreConfigurationChangeFallback(source, scrollView, attempt)
        }
    }

    private fun restoreConfigurationChangeFallback(
        source: ConfigurationChangeScrollSource,
        scrollView: ReadingScrollView,
        attempt: Int,
    ) {
        if (!isCurrentConfigurationChangeRestore(source, scrollView)) return

        val contentHeight = scrollView.getChildAt(0).measuredHeight
        if (contentHeight <= 0) {
            if (attempt >= STORY_SCROLL_RESTORE_DELAYS_MS.lastIndex) {
                pendingConfigurationChangeRestore = null
            } else {
                scheduleConfigurationChangeScrollRestore(source, attempt + 1)
            }
            return
        }
        val layoutChanged =
            contentHeight != source.contentHeight ||
                readingWebview?.width != source.webViewWidth ||
                readingWebview?.height != source.webViewHeight
        if (!layoutChanged && attempt < STORY_SCROLL_RESTORE_DELAYS_MS.lastIndex) {
            scheduleConfigurationChangeScrollRestore(source, attempt + 1)
            return
        }

        val desiredScrollY =
            resolveConfigurationChangeScrollY(
                oldScrollY = source.scrollY,
                oldContentHeight = source.contentHeight,
                reflowedContentHeight = contentHeight,
            )
        applyConfigurationChangeScrollRestore(source, scrollView, desiredScrollY, "relative-fallback")
    }

    private fun applyConfigurationChangeScrollRestore(
        source: ConfigurationChangeScrollSource,
        scrollView: ReadingScrollView,
        desiredScrollY: Int,
        method: String,
    ) {
        if (!isCurrentConfigurationChangeRestore(source, scrollView)) return

        val contentHeight = scrollView.getChildAt(0).measuredHeight
        if (contentHeight <= 0) return
        val restoreY = desiredScrollY.coerceIn(0, maxRestoredScrollY(contentHeight, scrollView.height))
        scrollView.scrollTo(0, restoreY)
        pendingConfigurationChangeRestore = null
        logReaderRestore(
            "configuration restore method=$method generation=${source.generation} desired=$desiredScrollY " +
                "applied=${scrollView.scrollY} contentHeight=$contentHeight",
        )
        scheduleReaderAnchorCapture()
    }

    private fun isCurrentConfigurationChangeRestore(
        source: ConfigurationChangeScrollSource,
        scrollView: ReadingScrollView,
    ): Boolean =
        shouldApplyConfigurationChangeRestore(
            sourceGeneration = source.generation,
            currentGeneration = configurationChangeGeneration,
            hasCurrentView = ::binding.isInitialized && binding.readingScrollview === scrollView,
        ) &&
            pendingConfigurationChangeRestore === source

    private fun cancelPendingConfigurationChangeRestore() {
        if (pendingConfigurationChangeRestore == null) return
        configurationChangeGeneration++
        pendingConfigurationChangeRestore = null
        scheduleReaderAnchorCapture()
    }

    private fun invalidateReaderAnchorCapture() {
        if (::binding.isInitialized) {
            readerAnchorCaptureRunnable?.let(binding.readingScrollview::removeCallbacks)
        }
        readerAnchorCaptureRunnable = null
        readerAnchorCaptureGeneration++
    }

    private fun logReaderRestore(message: String) {
        com.newsblur.util.Log
            .d(this.javaClass.name, "reader_restore story=${story?.storyHash} $message")
    }

    fun showStoryShortcuts() {
        val newFragment = StoryShortcutsFragment()
        newFragment.show(requireActivity().supportFragmentManager, StoryShortcutsFragment::class.java.name)
    }

    fun traversalControlsSlot(): FrameLayout? =
        if (view != null && hasCompletedInitialStoryRender && articleReveal.isVisible) {
            readingItemActionsBinding.readerTraversalSlot
        } else {
            null
        }

    private val updateStoryReadTitleState = {
        story?.let {
            // ReadingItemFragment.kt: an unread title is bold unless the reader chose a weight for it (ReadingStoryStyle.kt).
            val title = binding.readingItemTitle
            title.typeface =
                storyStyle?.titleTypeface(title, it.read) ?: Typeface.create(title.typeface, if (it.read) Typeface.NORMAL else Typeface.BOLD)
            binding.readingItemUnreadIcon.visibility = if (it.read) View.GONE else View.VISIBLE
        }
    }

    private fun setTextSizeStyle(readingTextSize: ReadingTextSize) {
        val textSize = readingTextSize.size
        prefsRepo.setReadingTextSize(textSize)
        ensureReadingWebview().setTextSize(textSize)
        ReaderAppearance.notifyStoryChoiceChanged(ReaderAppearance.READING_TEXT_SIZE)
    }

    private fun setReadingFont(font: String) {
        prefsRepo.setFontString(font)
        documentRenderer.clear() // Force reload since content hasn't changed
        reloadStoryContent()
    }

    fun openBrowser() {
        story?.let {
            val uri = Uri.parse(it.permalink)
            UIUtils.handleUri(requireContext(), prefsRepo, uri)
        } ?: Log.e(this.javaClass.name, "Error opening null story by permalink URL.")
    }

    fun scrollToComments() {
        val targetView =
            if (readingItemActionsBinding.readingFriendCommentHeader.isVisible) {
                readingItemActionsBinding.readingFriendCommentContainer
            } else if (readingItemActionsBinding.readingPublicCommentHeader.isVisible) {
                readingItemActionsBinding.readingPublicCommentContainer
            } else {
                null
            }
        targetView?.let {
            it.parent.requestChildFocus(targetView, it)
        }
    }

    fun scrollVerticallyBy(dy: Int) {
        binding.readingScrollview.smoothScrollBy(0, dy)
    }

    /**
     * Determines whether the fragment should receive an update for story original text content.
     * This ensures that only fragments that actually need the update will process it,
     * preventing unnecessary reprocessing.
     */
    fun shouldReceiveUpdateText(updateType: Int) =
        updateType and UPDATE_STORY_CONTENT != 0 || (updateType and UPDATE_TEXT != 0 && originalText == null)

    private fun handleWebviewAction(
        actionType: WebviewActionType,
        selectedText: String,
    ) {
        when (actionType) {
            WebviewActionType.WEB_SEARCH -> {
                if (selectedText.isNotEmpty()) {
                    UIUtils.openWebSearch(requireContext(), selectedText)
                }
            }

            WebviewActionType.HIGHLIGHT -> {
                story?.let {
                    viewModel.updateHighlights(selectedText, it.storyHash, storyHighlights.toMutableSet())
                }
            }

            WebviewActionType.QUOTE -> {
                if (selectedText.isNotBlank()) {
                    openShareDialog(initialQuote = selectedText)
                }
            }

            WebviewActionType.SEND_TO -> {
                if (selectedText.isNotBlank()) {
                    feedUtils.sendStoryQuote(story, selectedText, requireContext())
                }
            }

            WebviewActionType.HIDE_TEXT -> {
                if (!isResumed || !canHideSelectedText() || parentFragmentManager.isStateSaved) return
                val draft = selectedText.trim().replace(Regex("\\s+"), " ").take(TrainerHiddenText.MAX_PATTERN_LENGTH)
                StoryIntelTrainerFragment.newInstance(story, fs, draft)
                    .show(parentFragmentManager, StoryIntelTrainerFragment::class.java.name)
            }
        }
    }

    /** A tap on an existing yellow highlight from storyHighlights.js, through NewsblurWebview.java. */
    fun onHighlightMessage(
        webview: NewsblurWebview,
        json: String,
    ) {
        if (webview !== readingWebview || view == null || !isResumed) return
        val currentStory = story ?: return
        val highlightText =
            try {
                val message = JSONObject(json)
                if (message.optString("type") != "highlight_tap") return
                val generation = message.optString("generation")
                if (generation.isNotEmpty() && generation != webview.documentGeneration.toString()) return
                message.optString("text").trim()
            } catch (_: JSONException) {
                return
            }
        if (highlightText.isEmpty()) return
        showHighlightActionsDialog(currentStory, highlightText)
    }

    private fun showHighlightActionsDialog(
        currentStory: Story,
        highlightText: String,
    ) {
        val preview =
            highlightText.replace(Regex("\\s+"), " ").let { normalized ->
                if (normalized.length > 80) normalized.take(79).trimEnd() + "\u2026" else normalized
            }
        val items =
            arrayOf(
                getString(R.string.highlight_action_quote_in_share),
                getString(R.string.menu_send_to),
                getString(R.string.highlight_action_remove),
            )
        MaterialAlertDialogBuilder(requireContext())
            .setTitle("\u201C$preview\u201D")
            .setItems(items) { _, which ->
                when (which) {
                    0 -> openShareDialog(initialQuote = highlightText)
                    1 -> feedUtils.sendStoryQuote(currentStory, highlightText, requireContext())
                    2 -> {
                        val storedKey =
                            storyHighlights.firstOrNull { it == highlightText }
                                ?: storyHighlights.firstOrNull { it.trim() == highlightText }
                                ?: highlightText
                        viewModel.updateHighlights(storedKey, currentStory.storyHash, storyHighlights.toMutableSet())
                    }
                }
            }.show()
    }

    private fun configureReadingWebview(
        webview: NewsblurWebview,
        readingActivity: Reading,
    ) {
        registerForContextMenu(webview)
        webview.setAssetLoader(assetLoader)
        webview.setPrefsRepo(prefsRepo)
        webview.setCustomViewLayout(binding.customViewContainer)
        webview.setWebviewWrapperLayout(binding.readingContainer)
        webview.setBackgroundColor(Color.TRANSPARENT)
        articleReveal.prepare(webview)
        syncStoryLoadingUi()
        lateinit var gestures: com.newsblur.view.ReaderTapGestures
        gestures = com.newsblur.view.ReaderTapGestures(webview, prepareSingleTap = { x, y ->
            val generation = webview.documentGeneration
            val touchSequence = gestures.touchSequence
            var confirmed = false
            var blank = false
            fun revealIfConfirmed() {
                if (confirmed && blank && gestures.touchSequence == touchSequence) onBlankStoryTap(webview, generation)
            }
            // ReadingItemFragment.kt captures the hit before a link or script can move the page during confirmation.
            webview.evaluateJavascript("NB_is_blank_story_tap_at($x, $y, ${webview.width});") { result ->
                blank = result == "true"
                revealIfConfirmed()
            }
            Runnable {
                confirmed = true
                revealIfConfirmed()
            }
        }) { twoFingers ->
            val action =
                if (twoFingers) {
                    prefsRepo.getReaderGesture("reader_two_finger_double_tap", "text")
                } else {
                    prefsRepo.getReaderGesture("reader_double_tap", "original")
                }
            if (webview.hitTestResult?.type != HitTestResult.UNKNOWN_TYPE) {
                false
            } else {
                when (action) {
                    "original" -> openBrowser()
                    "text" -> switchSelectedViewMode()
                    "unread" -> story?.let(::markStoryUnread)
                    "save" -> story?.let { feedUtils.setStorySaved(it, true, requireContext(), emptyList(), emptyList()) }
                    "listen" -> listenToStory()
                }
                action != "none"
            }
        }
        webview.setOnTouchListener(gestures)

        webview.fragment = this
        webview.activity = readingActivity
        webview.setWebviewActionDelegate { action, selectedText ->
            handleWebviewAction(action, selectedText)
        }
    }

    private fun onBlankStoryTap(webview: NewsblurWebview, generation: Long) {
        if (readingWebview !== webview || view == null || !isResumed || storyImageViewer != null ||
            generation != webview.documentGeneration) return
        (activity as? Reading)?.onStoryBlankTap(this)
    }

    fun openStoryImage(webview: NewsblurWebview, json: String) {
        val host = activity ?: return
        if (view == null || readingWebview !== webview || !isResumed || storyImageViewer != null || host.isFinishing) return
        if (android.os.SystemClock.uptimeMillis() - storyImageHostLaunchedAt < STORY_IMAGE_HOST_LAUNCH_GUARD_MS) return
        val visible = android.graphics.Rect()
        if (!webview.getGlobalVisibleRect(visible)) return
        val source = com.newsblur.image.StoryImageSource.parse(json) ?: return
        if (source.generation != webview.documentGeneration) return
        val scale = webview.width / source.viewportWidth
        val location = IntArray(2)
        webview.getLocationOnScreen(location)
        val origin = android.graphics.RectF(location[0] + source.x * scale, location[1] + source.y * scale,
            location[0] + (source.x + source.width) * scale, location[1] + (source.y + source.height) * scale)
        if (!android.graphics.RectF.intersects(origin, android.graphics.RectF(visible))) return
        // ReadingItemFragment.kt takes a bounded preview so opening does not wait for another network request.
        val previewScale = minOf(1f, 1024f / maxOf(source.width * scale, source.height * scale))
        val preview = runCatching {
            android.graphics.Bitmap.createBitmap(maxOf(1, (source.width * scale * previewScale).toInt()),
                maxOf(1, (source.height * scale * previewScale).toInt()), android.graphics.Bitmap.Config.ARGB_8888).also { bitmap ->
                val canvas = android.graphics.Canvas(bitmap)
                canvas.scale(previewScale, previewScale)
                canvas.translate(-source.x * scale, -source.y * scale)
                webview.draw(canvas)
            }
        }.getOrNull()

        presentStoryImage(host, source, preview, origin) { finish ->
            if (readingWebview !== webview || view == null || source.generation != webview.documentGeneration) {
                finish(null)
            } else {
                webview.evaluateJavascript("NB_story_image_rect('${source.token}', ${source.generation});") { result ->
                    finish(storyImageReturnRect(webview, source, visible, result))
                }
            }
        }
    }

    /**
     * ReadingItemFragment.kt: a tap or long-press on the lead image a header layout draws (ReadingStoryHeader.kt)
     * preserves the hidden inline image's actions: opening an enclosing webpage link on tap, opening the photo
     * viewer on tap or long-press, and showing title text and Copy/Save/Share/Open Link actions on long-press.
     */
    private fun openLeadImage(
        leadView: View,
        url: String,
        showActions: Boolean,
    ) {
        val host = activity ?: return
        val webview = readingWebview ?: return
        if (pendingLeadImageRequest || view == null || !isResumed || storyImageViewer != null || host.isFinishing) return
        if (android.os.SystemClock.uptimeMillis() - storyImageHostLaunchedAt < STORY_IMAGE_HOST_LAUNCH_GUARD_MS) return
        if (leadView.width <= 0 || leadView.height <= 0) return
        fun screenRect(): android.graphics.RectF? {
            val visible = android.graphics.Rect()
            if (!leadView.isShown || !leadView.getGlobalVisibleRect(visible)) return null
            val location = IntArray(2)
            leadView.getLocationOnScreen(location)
            return android.graphics.RectF(location[0].toFloat(), location[1].toFloat(),
                (location[0] + leadView.width).toFloat(), (location[1] + leadView.height).toFloat())
        }
        if (screenRect() == null) return
        val generation = webview.documentGeneration
        pendingLeadImageRequest = true
        webview.evaluateJavascript("typeof NB_lead_image_metadata === 'function' ? NB_lead_image_metadata() : null;") { result ->
            pendingLeadImageRequest = false
            val currentHost = activity ?: return@evaluateJavascript
            if (view == null || readingWebview !== webview || !isResumed || storyImageViewer != null || currentHost.isFinishing) {
                return@evaluateJavascript
            }
            if (generation != webview.documentGeneration) return@evaluateJavascript
            if (android.os.SystemClock.uptimeMillis() - storyImageHostLaunchedAt < STORY_IMAGE_HOST_LAUNCH_GUARD_MS) {
                return@evaluateJavascript
            }
            val action =
                resolveLeadImageAction(
                    fallbackUrl = url,
                    metadataJson = result,
                    showActions = showActions,
                    fallbackWidth = leadView.width.toFloat(),
                    fallbackHeight = leadView.height.toFloat(),
                )
            when (action) {
                is LeadImageAction.OpenLink -> UIUtils.handleUri(currentHost, prefsRepo, Uri.parse(action.url))
                is LeadImageAction.OpenViewer -> {
                    val origin = screenRect() ?: return@evaluateJavascript
                    val source =
                        com.newsblur.image.StoryImageSource(
                            generation = generation,
                            token = "lead",
                            url = action.url,
                            title = action.title,
                            naturalWidth = action.naturalWidth,
                            naturalHeight = action.naturalHeight,
                            x = 0f,
                            y = 0f,
                            width = leadView.width.toFloat(),
                            height = leadView.height.toFloat(),
                            viewportWidth = leadView.width.toFloat(),
                            hoverText = action.hoverText,
                            showActions = action.showActions,
                            linkUrl = action.linkUrl,
                            originalUrl = action.originalUrl,
                            thumbnailUrl = action.thumbnailUrl,
                        )
                    val previewScale = minOf(1f, 1024f / maxOf(leadView.width, leadView.height))
                    val preview =
                        runCatching {
                            android.graphics.Bitmap.createBitmap(
                                maxOf(1, (leadView.width * previewScale).toInt()),
                                maxOf(1, (leadView.height * previewScale).toInt()),
                                android.graphics.Bitmap.Config.ARGB_8888,
                            ).also { bitmap ->
                                val canvas = android.graphics.Canvas(bitmap)
                                canvas.scale(previewScale, previewScale)
                                leadView.draw(canvas)
                            }
                        }.getOrNull()
                    presentStoryImage(currentHost, source, preview, origin) { finish ->
                        finish(if (view == null) null else screenRect())
                    }
                }
            }
        }
    }

    // ReadingItemFragment.kt shows the photo viewer for a story's image or its header's lead image.
    private fun presentStoryImage(
        host: android.app.Activity,
        source: com.newsblur.image.StoryImageSource,
        preview: android.graphics.Bitmap?,
        origin: android.graphics.RectF,
        returnRect: ((android.graphics.RectF?) -> Unit) -> Unit,
    ) {
        // ReadingItemFragment.kt builds the viewer against whichever activity hosts its window.
        fun createViewer(
            viewerActivity: android.app.Activity,
            onClosed: () -> Unit,
        ) = com.newsblur.image.StoryImageViewer(
            viewerActivity,
            source,
            preview,
            origin,
            storyImageCache,
            imageViewerClient,
            prefsRepo = prefsRepo,
            returnRect = returnRect,
            onClosed = onClosed,
            // A linked photo's Open Link goes where tapping the photo's link in the story would.
            onOpenLink = { link -> context?.let { UIUtils.handleUri(it, prefsRepo, Uri.parse(link)) } },
        )
        // In a tablet split a Dialog is clipped to the reader pane, so the photo opens on
        // StoryImageViewerHost.kt, which always fills the window (StorySplitView.kt).
        if (StorySplitView.isInSplit(host)) {
            // A host that never arrived still holds the last photo's bitmap, so drop it first.
            storyImageHostToken?.let(StoryImageViewerHost::cancelPending)
            storyImageHostLaunchedAt = android.os.SystemClock.uptimeMillis()
            storyImageHostToken =
                StoryImageViewerHost.show(host) { viewerHost ->
                    storyImageHostLaunchedAt = 0L
                    storyImageHostToken = null
                    createViewer(viewerHost) {
                        storyImageViewer = null
                        viewerHost.onViewerClosed()
                    }.also { viewer ->
                        storyImageViewer = viewer
                        viewer.show()
                    }
                }
        } else {
            storyImageViewer = createViewer(host) { storyImageViewer = null }.also { it.show() }
        }
    }

    // ReadingItemFragment.kt turns the page's reported image rect back into screen coordinates for the viewer's close animation.
    private fun storyImageReturnRect(
        webview: NewsblurWebview,
        source: com.newsblur.image.StoryImageSource,
        visible: android.graphics.Rect,
        result: String?,
    ): android.graphics.RectF? =
        runCatching {
            if (readingWebview !== webview || source.generation != webview.documentGeneration) return@runCatching null
            val data =
                com.google.gson.JsonParser
                    .parseString(result)
                    .asJsonObject
            val ratio = webview.width / data["viewportWidth"].asFloat
            val position = IntArray(2)
            webview.getLocationOnScreen(position)
            val rect =
                android.graphics.RectF(
                    position[0] + data["x"].asFloat * ratio,
                    position[1] + data["y"].asFloat * ratio,
                    position[0] + (data["x"].asFloat + data["width"].asFloat) * ratio,
                    position[1] + (data["y"].asFloat + data["height"].asFloat) * ratio,
                )
            val isFinite = rect.left.isFinite() && rect.top.isFinite() && rect.right.isFinite() && rect.bottom.isFinite()
            rect.takeIf {
                isFinite &&
                    webview.getGlobalVisibleRect(visible) &&
                    android.graphics.RectF.intersects(it, android.graphics.RectF(visible))
            }
        }.getOrNull()

    private fun ensureReadingWebview(): NewsblurWebview {
        readingWebview?.let { return it }

        val parent = readingWebviewParent ?: error("readingWebviewParent missing")
        val readingActivity = requireActivity() as Reading
        val layoutParams =
            readingWebviewLayoutParams ?: ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            )
        val recreatedWebview =
            NewsblurWebview(requireContext(), null).apply {
                id = R.id.reading_webview
                this.layoutParams = layoutParams
            }
        val insertIndex = readingWebviewIndex.coerceIn(0, parent.childCount)
        parent.addView(recreatedWebview, insertIndex, layoutParams)
        configureReadingWebview(recreatedWebview, readingActivity)
        readingWebview = recreatedWebview
        hasWebViewContent = false
        return recreatedWebview
    }

    private fun destroyReadingWebviewForBackground() {
        storyImageViewer?.dismiss()
        storyImageViewer = null
        articleReveal.release()
        documentRenderer.clear()
        cancelPendingConfigurationChangeRestore()
        invalidateReaderAnchorCapture()
        readerAnchorCapturedScrollY = null
        listenFollower?.onDocumentReleased()
        val webview = readingWebview ?: return
        webview.stopLoading()
        // ReadingItemFragment.kt must not pauseTimers(): it freezes layout and JavaScript in every pager WebView.
        webview.onPause()
        webview.clearHistory()
        unregisterForContextMenu(webview)

        val parent = readingWebviewParent ?: (webview.parent as? ViewGroup)
        if (parent != null) {
            readingWebviewParent = parent
            if (readingWebviewIndex < 0) {
                readingWebviewIndex = parent.indexOfChild(webview)
            }
            if (webview.parent === parent) {
                parent.removeView(webview)
            }
        }

        if (readingWebviewLayoutParams == null) {
            readingWebviewLayoutParams = webview.layoutParams
        }
        webview.removeAllViews()
        webview.destroy()
        readingWebview = null
        hasWebViewContent = false
    }

    companion object {
        // How long ReadingItemFragment.kt ignores photo taps while StoryImageViewerHost.kt starts.
        private const val STORY_IMAGE_HOST_LAUNCH_GUARD_MS = 2_000L

        private const val LISTEN_TEXT_SOURCE_ORIGINAL = "original"

        // storyMedia.js's card actions: the web's Play in Mini Media Player, Play Next and Play Last.
        private const val MEDIA_ACTION_PLAY = "play"
        private const val MEDIA_ACTION_NEXT = "next"
        private const val MEDIA_ACTION_LAST = "last"
        private const val COMPACT_LISTEN_ROW_SIZE = 4

        // How long after the reader last touched the story Listen waits before scrolling it.
        private const val LISTEN_SCROLL_QUIET_MS = 2_500L

        private const val BUNDLE_SCROLL_POS_REL = "scrollStateRel"
        private const val BUNDLE_SCROLL_POS_PX = "scrollStatePx"
        private const val BUNDLE_SCROLL_POS_PREFER_ABSOLUTE = "scrollStatePreferAbsolute"
        private const val ARG_INITIAL_SCROLL_POS_REL = "initialScrollPosRel"
        const val VERTICAL_SCROLL_DISTANCE_DP = 240
        private val STORY_SCROLL_RESTORE_DELAYS_MS = longArrayOf(75L, 250L, 750L, 1500L)

        @JvmStatic
        fun newInstance(
            story: Story?,
            feedTitle: String?,
            feedFaviconColor: String?,
            feedFaviconFade: String?,
            feedFaviconBorder: String?,
            faviconText: String?,
            faviconUrl: String?,
            classifier: Classifier?,
            displayFeedDetails: Boolean,
            sourceUserId: String?,
            initialScrollPosRel: Float = 0f,
        ): ReadingItemFragment {
            val readingFragment = ReadingItemFragment()
            // ReadingItemFragment.kt keeps full metadata in memory; only saved state uses the bounded copy.
            readingFragment.story = story

            val args = Bundle()
            // Store a lightweight copy of the Story so the activity's saved-state Bundle stays
            // under the 1 MB Binder transaction limit when many reading fragments are alive.
            // See Story.copyForBundle and Play crash 313659223e4fd44c9953ab2cd7b29706.
            args.putSerializable("story", story?.copyForBundle())
            args.putString("feedTitle", feedTitle)
            args.putString("feedColor", feedFaviconColor)
            args.putString("feedFade", feedFaviconFade)
            args.putString("feedBorder", feedFaviconBorder)
            args.putString("faviconText", faviconText)
            args.putString("faviconUrl", faviconUrl)
            args.putBoolean("displayFeedDetails", displayFeedDetails)
            args.putSerializable("classifier", classifier)
            args.putString("sourceUserId", sourceUserId)
            args.putFloat(ARG_INITIAL_SCROLL_POS_REL, initialScrollPosRel)
            readingFragment.arguments = args

            return readingFragment
        }

        private val imgSniff = Pattern.compile("<img[^>]*(src\\s*=\\s*)\"([^\"]*)\"[^>]*>", Pattern.CASE_INSENSITIVE)
    }
}

internal fun shouldReloadStoryContentOnResume(
    isWebViewReleasedForBackground: Boolean,
    hasCompletedInitialStoryRender: Boolean,
    hasWebViewContent: Boolean,
): Boolean = isWebViewReleasedForBackground || !hasCompletedInitialStoryRender || !hasWebViewContent

internal fun shouldCaptureScrollPositionBeforeWebViewRelease(
    isViewStarted: Boolean,
    hasSavedScrollPosition: Boolean,
): Boolean = isViewStarted || !hasSavedScrollPosition

internal fun resolveRestoredScrollY(
    contentHeight: Int,
    savedScrollPosRel: Float,
    savedScrollPosPx: Int,
    preferAbsoluteScrollRestore: Boolean,
): Int =
    if (preferAbsoluteScrollRestore && savedScrollPosPx > 0) {
        savedScrollPosPx
    } else {
        (contentHeight * savedScrollPosRel).roundToInt()
    }

internal fun resolveConfigurationChangeScrollY(
    oldScrollY: Int,
    oldContentHeight: Int,
    reflowedContentHeight: Int,
): Int {
    if (oldContentHeight <= 0 || reflowedContentHeight <= 0) return 0

    val relativeScrollPosition = (oldScrollY.toFloat() / oldContentHeight).coerceIn(0f, 1f)
    return (reflowedContentHeight * relativeScrollPosition).roundToInt()
}

internal fun resolveReaderAnchorScrollY(
    webViewTop: Int,
    webViewHeight: Int,
    documentYFraction: Double,
): Int {
    if (webViewHeight <= 0 || !documentYFraction.isFinite()) return webViewTop.coerceAtLeast(0)
    return webViewTop + (webViewHeight * documentYFraction.coerceIn(0.0, 1.0)).roundToInt()
}

internal fun shouldApplyConfigurationChangeRestore(
    sourceGeneration: Long,
    currentGeneration: Long,
    hasCurrentView: Boolean,
): Boolean = hasCurrentView && sourceGeneration == currentGeneration

internal fun shouldUseReaderAnchorForConfigurationChange(
    previousRestoreHasAnchor: Boolean,
    anchorCapturedScrollY: Int?,
    currentScrollY: Int,
): Boolean =
    previousRestoreHasAnchor ||
        anchorCapturedScrollY?.let {
            abs(it - currentScrollY) <= READER_ANCHOR_CAPTURE_TOLERANCE_PX
        } == true

private fun parseReaderAnchorResolution(result: String): ReaderAnchorResolution? =
    runCatching {
        val values = JSONArray(result)
        ReaderAnchorResolution(
            documentYFraction = values.getDouble(0),
            layoutChanged = values.getBoolean(1),
        )
    }.getOrNull()

internal fun maxRestoredScrollY(
    contentHeight: Int,
    viewportHeight: Int,
): Int = (contentHeight - viewportHeight).coerceAtLeast(0)

internal fun shouldRetryScrollRestore(
    desiredScrollY: Int,
    maxScrollY: Int,
    appliedScrollY: Int,
    attempt: Int,
    maxAttempts: Int,
): Boolean {
    if (attempt >= maxAttempts - 1) return false

    val reachableScrollY = desiredScrollY.coerceIn(0, maxScrollY)
    val contentCannotReachSavedOffset =
        maxScrollY + STORY_SCROLL_RESTORE_TOLERANCE_PX < desiredScrollY
    val scrollDidNotApply =
        appliedScrollY + STORY_SCROLL_RESTORE_TOLERANCE_PX < reachableScrollY
    return contentCannotReachSavedOffset || scrollDidNotApply
}

internal fun shouldApplyScrollRestore(
    currentScrollY: Int,
    previousAppliedScrollY: Int?,
): Boolean =
    previousAppliedScrollY == null ||
        abs(currentScrollY - previousAppliedScrollY) <= STORY_SCROLL_RESTORE_TOLERANCE_PX

private const val STORY_SCROLL_RESTORE_TOLERANCE_PX = 24
private const val READER_ANCHOR_CAPTURE_DELAY_MS = 125L
private const val READER_ANCHOR_CAPTURE_TOLERANCE_PX = 48

private data class ConfigurationChangeScrollSource(
    val generation: Long,
    val scrollY: Int,
    val contentHeight: Int,
    val webView: NewsblurWebview?,
    val webViewWidth: Int,
    val webViewHeight: Int,
    val hasReaderAnchor: Boolean,
)

private data class ReaderAnchorResolution(
    val documentYFraction: Double,
    val layoutChanged: Boolean,
)

private data class ReaderHtmlRequest(
    val content: String,
    val fontCss: String,
    val theme: ThemeValue,
    val nightMask: Int,
    val enableHighlights: Boolean,
    val textClassifiers: Map<String, Int>,
    val textRegexClassifiers: Map<String, Int>,
    val interfaceRtl: Boolean,
)

private data class PreparedReaderDocument(
    val html: String,
)

// ReadingItemFragment.kt resolves a header lead tap or long-press from storyDetailView.js NB_lead_image_metadata().
internal sealed interface LeadImageAction {
    data class OpenLink(
        val url: String,
    ) : LeadImageAction

    data class OpenViewer(
        val url: String,
        val title: String,
        val hoverText: String?,
        val showActions: Boolean,
        val linkUrl: String?,
        val originalUrl: String?,
        val thumbnailUrl: String?,
        val naturalWidth: Float,
        val naturalHeight: Float,
    ) : LeadImageAction
}

internal fun resolveLeadImageAction(
    fallbackUrl: String,
    metadataJson: String?,
    showActions: Boolean,
    fallbackWidth: Float,
    fallbackHeight: Float,
): LeadImageAction {
    val body =
        metadataJson
            ?.takeIf { it.isNotBlank() && it != "null" }
            ?.let { raw ->
                runCatching {
                    com.google.gson.JsonParser
                        .parseString(raw)
                        .takeIf { it.isJsonObject }
                        ?.asJsonObject
                }.getOrNull()
            }
    if (body == null) {
        return LeadImageAction.OpenViewer(
            url = fallbackUrl,
            title = "",
            hoverText = null,
            showActions = showActions,
            linkUrl = null,
            originalUrl = fallbackUrl.takeIf(com.newsblur.image.StoryImageSource::isWebLink),
            thumbnailUrl = null,
            naturalWidth = fallbackWidth,
            naturalHeight = fallbackHeight,
        )
    }

    fun stringField(name: String): String? =
        body[name]?.takeUnless { it.isJsonNull }?.runCatching { asString }?.getOrNull()

    fun floatField(name: String): Float =
        body[name]?.takeUnless { it.isJsonNull }?.runCatching { asFloat }?.getOrNull() ?: 0f

    val isPublicWebLink: (String) -> Boolean = { candidate ->
        com.newsblur.image.StoryImageSource.isWebLink(candidate) &&
            runCatching { !java.net.URI(candidate).host.equals("appassets.androidplatform.net", ignoreCase = true) }
                .getOrDefault(false)
    }

    val link = stringField("link")?.takeIf(isPublicWebLink)
    val linksToPhoto = body["linksToPhoto"]?.takeUnless { it.isJsonNull }?.runCatching { asBoolean }?.getOrNull() == true
    if (link != null && !linksToPhoto && !showActions) {
        return LeadImageAction.OpenLink(link)
    }

    val resolvedSrc = stringField("src")?.takeIf(com.newsblur.image.StoryImageSource::isAllowedUrl) ?: fallbackUrl
    val resolvedBrowserSrc = stringField("browserSrc")?.takeIf(isPublicWebLink) ?: resolvedSrc.takeIf(isPublicWebLink)
    val viewerUrl: String
    val thumbnailUrl: String?
    val originalUrl: String?
    if (link != null && linksToPhoto) {
        if (link != resolvedBrowserSrc) {
            viewerUrl = link
            thumbnailUrl = resolvedSrc.takeIf(com.newsblur.image.StoryImageSource::isAllowedUrl)
        } else {
            viewerUrl = resolvedSrc
            thumbnailUrl = null
        }
        originalUrl = link
    } else {
        viewerUrl = resolvedSrc
        thumbnailUrl = null
        originalUrl = resolvedBrowserSrc
    }

    val alt = stringField("alt").orEmpty()
    val titleAttr = stringField("title").orEmpty()
    val naturalWidth = floatField("naturalWidth").takeIf { it.isFinite() && it > 1f } ?: fallbackWidth
    val naturalHeight = floatField("naturalHeight").takeIf { it.isFinite() && it > 1f } ?: fallbackHeight
    return LeadImageAction.OpenViewer(
        url = viewerUrl,
        title = alt.ifBlank { titleAttr }.take(500),
        hoverText = titleAttr.trim().take(2_000).ifBlank { null },
        showActions = showActions,
        linkUrl = if (showActions) link else null,
        originalUrl = originalUrl,
        thumbnailUrl = thumbnailUrl,
        naturalWidth = naturalWidth,
        naturalHeight = naturalHeight,
    )
}
