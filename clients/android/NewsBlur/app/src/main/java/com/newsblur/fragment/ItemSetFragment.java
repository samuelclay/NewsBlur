package com.newsblur.fragment;

import android.animation.ValueAnimator;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Parcelable;
import android.os.SystemClock;
import android.view.HapticFeedbackConstants;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.ViewTreeObserver.OnGlobalLayoutListener;
import android.view.VelocityTracker;
import android.view.ViewConfiguration;
import android.widget.FrameLayout;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.ViewModelProvider;
import androidx.recyclerview.widget.GridLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.newsblur.R;
import com.newsblur.activity.ItemsList;
import com.newsblur.activity.NbActivity;
import com.newsblur.database.BlurDatabaseHelper;
import com.newsblur.database.StoryViewAdapter;
import com.newsblur.databinding.FragmentItemgridBinding;
import com.newsblur.databinding.RowFleuronBinding;
import com.newsblur.di.IconLoader;
import com.newsblur.di.ThumbnailLoader;
import com.newsblur.domain.CustomIcon;
import com.newsblur.domain.Feed;
import com.newsblur.domain.Story;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.realtime.RealtimeUpdates;
import com.newsblur.service.SyncServiceState;
import com.newsblur.util.AppConstants;
import com.newsblur.util.CustomIconRenderer;
import com.newsblur.util.CursorFilters;
import com.newsblur.util.FeedSet;
import com.newsblur.util.FeedUtils;
import com.newsblur.util.GestureAction;
import com.newsblur.util.ImageLoader;
import com.newsblur.util.PrefConstants;
import com.newsblur.util.ReadFilter;
import com.newsblur.util.ReaderAppearance;
import com.newsblur.util.Session;
import com.newsblur.util.SpacingStyle;
import com.newsblur.util.StoryGridCardLayout;
import com.newsblur.util.StoryListStyle;
import com.newsblur.util.StoryMagazineLayout;
import com.newsblur.util.ThumbnailStyle;
import com.newsblur.design.StoryCardPalette;
import com.newsblur.util.NetworkUtils;
import com.newsblur.util.UIUtils;
import com.newsblur.util.ViewUtils;
import com.newsblur.view.NewStoriesEntrance;
import com.newsblur.view.NewStoriesPill;
import com.newsblur.view.StoryGridLayoutManager;
import com.newsblur.viewModel.StoriesViewModel;

import org.jetbrains.annotations.NotNull;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import javax.inject.Inject;

import dagger.hilt.android.AndroidEntryPoint;

@AndroidEntryPoint
public class ItemSetFragment extends NbFragment {
    private static final float STORY_LIST_BACK_GESTURE_TRIGGER_RATIO = 0.33f;
    private static final float STORY_LIST_BACK_GESTURE_DIRECTION_RATIO = 1.2f;
    private static final float BOTTOM_NEXT_FEED_REVEAL_DP = 72f;
    private static final float BOTTOM_NEXT_FEED_ACTIVATION_OFFSET_DP = 82f;
    private static final float BOTTOM_NEXT_FEED_ACTIVATION_DISTANCE_DP = 68f;
    private static final long INLINE_ROW_REDUCED_MOTION_FADE_MS = 150L;
    private static final long INLINE_ROW_FADE_LAYOUT_WAIT_MS = 500L;

    @Inject
    FeedUtils feedUtils;

    @Inject
    BlurDatabaseHelper dbHelper;

    @Inject
    @IconLoader
    ImageLoader iconLoader;

    @Inject
    @ThumbnailLoader
    ImageLoader thumbnailLoader;

    @Inject
    PrefsRepo prefsRepo;

    @Inject
    SyncServiceState syncServiceState;

    @Inject
    RealtimeUpdates realtimeUpdates;

    private static final String BUNDLE_GRIDSTATE = "gridstate";

    private boolean dataSeenYet = false;
    private boolean initialPageMeasured = false;

    /**
     * Flag used to ensure that when the adapter resumes,
     * it omits any new stories that would disrupt the current order and cause the list to
     * unexpectedly jump, thereby preserving the scroll position. This flag specifically helps
     * manage the insertion of new stories that have been backfilled according to their timestamps.
     */
    private boolean skipBackFillingStories = false;

    private int itemGridWidthPx = 0;
    private int columnCount;

    private int horizontalGapPx = 0;
    private int verticalGapPx = 0;
    private int outerPadPx = 0;
    private boolean isFolioGrid = false;
    private final android.graphics.Paint folioRulePaint = new android.graphics.Paint();
    private StoryListStyle activeListStyle = StoryListStyle.LIST;
    private StoryMagazineLayout activeMagazineLayout = StoryMagazineLayout.STANDARD;
    private String activeMagazineVariant = "default";

    private StoryGridLayoutManager layoutManager;
    private StoryViewAdapter adapter;
    // an optional pending scroll state to restore.
    private Parcelable gridState;

    // loading indicator for when stories are absent or stale (at top of list)
    // R.id.top_loading_throb

    // the fleuron has padding that can't be calculated until after layout, but only changes
    // rarely thereafter
    private boolean fleuronResized = false;

    private boolean scrollingToAddedStory;

    public int indexOfLastUnread = -1;
    public boolean fullFlingComplete = false;

    private FragmentItemgridBinding binding;
    @Nullable
    private NewStoriesPill newStoriesPill;
    // ItemSetFragment.java scrolls to stories NewStoriesPill.kt added once the adapter commits them.
    @Nullable
    private List<String> pendingNewStoryHashes;
    // The stories already listed when the pill was tapped; anything else in the next commit arrived with it.
    @NonNull
    private Set<String> storyHashesBeforeNewStories = Collections.emptySet();
    // Where they went: the list's top or end, or null for a list in relevance order, where each joined its group.
    @Nullable
    private RealtimeUpdates.NewStories.Placement pendingNewStoryPlacement;
    @Nullable
    private NewStoriesEntrance.CollapsingInlineRow pendingCollapsingInlineRow;
    @Nullable
    private NewStoriesEntrance newStoriesEntrance;
    @Nullable
    private Runnable cancelInlineRowFade;
    @Nullable
    private FeedSet realtimeOpenList;
    private RowFleuronBinding fleuronBinding;
    private StoriesViewModel storiesViewModel;
    private int bottomNextFeedRevealPx;
    private int bottomNextFeedActivationOffsetPx;
    private int bottomNextFeedActivationDistancePx;
    private int bottomNextFeedBaseBottomMarginPx;
    @Nullable
    private View floatingStoryHeader;
    // ItemSetFragment.java keeps the last stories scrollable above Listen's mini player (ListenMiniPlayerHost.kt).
    private int listenMiniPlayerInsetPx = 0;
    private int gridBaseBottomPaddingPx = -1;
    private final View.OnLayoutChangeListener floatingStoryHeaderLayoutListener =
            (view, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom) -> updateBottomNextFeedBottomInset();
    private int storyListScrollState = RecyclerView.SCROLL_STATE_IDLE;
    private final RecyclerView.OnScrollListener storyScrollListener = new RecyclerView.OnScrollListener() {
        @Override
        public void onScrollStateChanged(@NonNull RecyclerView recyclerView, int newState) {
            ItemSetFragment.this.onScrollStateChanged(recyclerView, newState);
        }

        @Override
        public void onScrolled(@NonNull RecyclerView recyclerView, int dx, int dy) {
            ItemSetFragment.this.onScrolled(dy);
            updateBottomNextFeedControl();
        }
    };
    private int bottomNextFeedActiveDragStartOffsetY;
    private int bottomNextFeedActivationAnchorOffsetY;
    private boolean hasBottomNextFeedActiveDragStartOffset;
    private boolean hasBottomNextFeedActivationAnchorOffset;
    private boolean bottomNextFeedReady;
    private boolean bottomNextFeedButtonPressActive;
    private boolean bottomNextFeedHapticFired;
    private boolean interactiveStoryListSwipeRendering;
    @Nullable
    private String bottomNextFeedLastTargetKey;

    public static ItemSetFragment newInstance() {
        ItemSetFragment fragment = new ItemSetFragment();
        Bundle arguments = new Bundle();
        fragment.setArguments(arguments);
        return fragment;
    }

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        storiesViewModel = new ViewModelProvider(this).get(StoriesViewModel.class);
    }

    @Override
    public void onPause() {
        // a pause/resume cycle will depopulate and repopulate the list and trigger bad scroll
        // readings and cause zero-index refreshes, wasting massive cycles. hold the refresh logic
        // until the loaders reset
        dataSeenYet = false;
        skipBackFillingStories = true;
        super.onPause();
    }

    // ItemSetFragment.java redraws story rows, Grid cards, and Magazine spreads immediately behind ReaderStyleSheet.kt.
    private final ReaderAppearance.Listener appearanceListener = key -> {
        if (adapter == null || !isAdded()) return;
        ReaderAppearance appearance = new ReaderAppearance(requireContext());
        adapter.setTextSize(appearance.getTitleTextSize());
        adapter.setSpacingStyle(appearance.getTitleSpacingStyle());
        adapter.setThumbnailStyle(appearance.getTitleThumbnailStyle());
        adapter.syncAppearance();
        StoryListStyle listStyle = prefsRepo.getStoryListStyle(getFeedSet());
        if (listStyle.isGrid() || listStyle.isMagazine() || (key != null && (key.startsWith("sg_") || key.startsWith("sm_")))) {
            updateListStyle();
        } else {
            adapter.notifyAllItemsChanged();
        }
    };

    @Override
    public void onResume() {
        super.onResume();
        ReaderAppearance.Companion.addListener(appearanceListener);
        if (adapter != null && adapter.syncAppearance()) {
            adapter.notifyAllItemsChanged();
        }
        fleuronResized = false;
        updateLoadingIndicators();
    }

    @Override
    public void onViewStateRestored(Bundle savedInstanceState) {
        super.onViewStateRestored(savedInstanceState);
        if (savedInstanceState == null) return;
        gridState = savedInstanceState.getParcelable(BUNDLE_GRIDSTATE);
        // dont actually re-use the state yet, the adapter probably doesn't have any data
        // and won't know how to scroll. swapCursor() will pass this to the adapter when
        // data are ready.
    }

    @Override
    public View onCreateView(LayoutInflater inflater, ViewGroup container, Bundle savedInstanceState) {
        View v = inflater.inflate(R.layout.fragment_itemgrid, container, false);
        binding = FragmentItemgridBinding.bind(v);
        initialPageMeasured = false;
        View fleuronView = inflater.inflate(R.layout.row_fleuron, null);
        fleuronBinding = RowFleuronBinding.bind(fleuronView);

        // disable the throbbers if animations are going to have a zero time scale
        boolean isDisableAnimations = ViewUtils.isPowerSaveMode(requireContext());

        binding.topLoadingIndicator.setEnabled(!isDisableAnimations);
        binding.topLoadingIndicator.setTheme(prefsRepo.getResolvedTheme(requireContext()));
        fleuronBinding.bottomLoadingIndicator.setEnabled(!isDisableAnimations);
        fleuronBinding.bottomLoadingIndicator.setTheme(prefsRepo.getResolvedTheme(requireContext()));

        fleuronBinding.getRoot().setVisibility(View.INVISIBLE);
        fleuronBinding.containerSubscribe.setOnClickListener(view -> UIUtils.startSubscriptionActivity(requireContext()));
        fleuronBinding.buttonUpgrade.setOnClickListener(view -> UIUtils.startSubscriptionActivity(requireContext()));
        styleUpgradeBanner();
        setupBottomNextFeedControl();

        binding.itemgridfragmentGrid.addOnLayoutChangeListener((view, left, top, right, bottom, oldLeft, oldTop, oldRight, oldBottom) -> {
            int measuredWidth = right - left;
            if (measuredWidth > 0 && measuredWidth != itemGridWidthPx) {
                itemGridWidthPx = measuredWidth;
                binding.itemgridfragmentGrid.post(() -> {
                    if (isAdded() && binding != null && adapter != null) {
                        updateListStyle();
                    }
                });
            }
        });

        StoryListStyle listStyle = prefsRepo.getStoryListStyle(getFeedSet());
        activeListStyle = listStyle;

        calcColumnCount(listStyle);
        layoutManager = new StoryGridLayoutManager(requireContext(), columnCount, this::firstMarkablePosition);
        binding.itemgridfragmentGrid.setLayoutManager(layoutManager);
        binding.itemgridfragmentGrid.setItemAnimator(new com.newsblur.view.StoryEntranceItemAnimator());
        setupAnimSpeeds();

        calcGridSpacing(listStyle);
        applyGridPadding(listStyle);
        binding.itemgridfragmentGrid.addItemDecoration(new RecyclerView.ItemDecoration() {
            @Override
            public void getItemOffsets(@NonNull Rect outRect, @NonNull View view, @NonNull RecyclerView parent, @NonNull RecyclerView.State state) {
                int pos = parent.getChildAdapterPosition(view);
                if (pos == RecyclerView.NO_POSITION || adapter == null || activeListStyle == StoryListStyle.LIST) {
                    outRect.set(0, 0, 0, 0);
                    return;
                }
                int viewType = adapter.getItemViewType(pos);
                if (viewType == StoryViewAdapter.VIEW_TYPE_FOOTER ||
                        viewType == StoryViewAdapter.VIEW_TYPE_NEW_STORIES_ROW ||
                        viewType == StoryViewAdapter.VIEW_TYPE_CLUSTER_ROW ||
                        viewType == StoryViewAdapter.VIEW_TYPE_TEAM_BANNER ||
                        viewType == StoryViewAdapter.VIEW_TYPE_RELEVANCE_HEADER ||
                        viewType == StoryViewAdapter.VIEW_TYPE_RELEVANCE_END ||
                        viewType == StoryViewAdapter.VIEW_TYPE_RELEVANCE_INTRO) {
                    outRect.set(0, 0, 0, 0);
                    return;
                }
                if (isFolioGrid) {
                    outRect.set(0, 0, 0, 0);
                    return;
                }
                ViewGroup.LayoutParams rawLp = view.getLayoutParams();
                if (!(rawLp instanceof GridLayoutManager.LayoutParams)) {
                    outRect.set(0, 0, 0, verticalGapPx);
                    return;
                }
                GridLayoutManager.LayoutParams glp = (GridLayoutManager.LayoutParams) rawLp;
                int spanSize = Math.max(1, glp.getSpanSize());
                int spanIndex = Math.max(0, glp.getSpanIndex());
                if (columnCount <= 1 || spanSize >= columnCount || horizontalGapPx <= 0) {
                    outRect.set(0, 0, 0, verticalGapPx);
                    return;
                }
                int colsInRow = Math.max(1, columnCount / spanSize);
                int colIndex = Math.min(colsInRow - 1, spanIndex / spanSize);
                int left = colIndex * horizontalGapPx / colsInRow;
                int right = horizontalGapPx - (colIndex + 1) * horizontalGapPx / colsInRow;
                outRect.set(left, 0, right, verticalGapPx);
            }

            @Override
            public void onDrawOver(@NonNull android.graphics.Canvas canvas, @NonNull RecyclerView parent, @NonNull RecyclerView.State state) {
                if (!isFolioGrid || adapter == null || columnCount <= 0) return;
                int stroke = Math.max(1, Math.round(parent.getResources().getDisplayMetrics().density * 0.8f));
                for (int i = 0; i < parent.getChildCount(); i++) {
                    View child = parent.getChildAt(i);
                    int pos = parent.getChildAdapterPosition(child);
                    if (pos == RecyclerView.NO_POSITION || adapter.getItemViewType(pos) != StoryViewAdapter.VIEW_TYPE_STORY_TILE) {
                        continue;
                    }
                    ViewGroup.LayoutParams rawLp = child.getLayoutParams();
                    if (!(rawLp instanceof GridLayoutManager.LayoutParams)) continue;
                    GridLayoutManager.LayoutParams glp = (GridLayoutManager.LayoutParams) rawLp;
                    int storyIndex = adapter.storyIndexAtDisplayPosition(pos);
                    if (storyIndex >= 0 && storyIndex < columnCount) {
                        canvas.drawRect(child.getLeft(), child.getTop(), child.getRight(), child.getTop() + stroke, folioRulePaint);
                    }
                    if (glp.getSpanIndex() == 0) {
                        canvas.drawRect(child.getLeft(), child.getTop(), child.getLeft() + stroke, child.getBottom(), folioRulePaint);
                    }
                }
            }
        });

        adapter = new StoryViewAdapter(((NbActivity) getActivity()), getFeedSet(), listStyle, iconLoader, thumbnailLoader, feedUtils, prefsRepo, getOnStoryClickListener());
        adapter.addFooterView(fleuronBinding.getRoot());
        binding.itemgridfragmentGrid.setAdapter(adapter);
        binding.emptyViewText.setOnClickListener(view -> {
            com.newsblur.service.TryFeedRefreshStatus status = syncServiceState.getTryFeedRefreshStatus(getFeedSet());
            if (!hasStories() && (status == com.newsblur.service.TryFeedRefreshStatus.EMPTY || status == com.newsblur.service.TryFeedRefreshStatus.FAILED)) {
                ItemsList activity = (ItemsList) getActivity();
                if (activity != null) activity.restartReadingSession();
            }
        });
        binding.emptyViewText.setClickable(false);
        binding.emptyViewText.setFocusable(false);

        // ItemSetFragment.java: footers, clusters, and new-stories banners span full width; Magazine spreads use 6-span slots.
        layoutManager.setSpanSizeLookup(new GridLayoutManager.SpanSizeLookup() {
            @Override
            public int getSpanSize(int position) {
                switch (adapter.getItemViewType(position)) {
                    case StoryViewAdapter.VIEW_TYPE_FOOTER:
                    case StoryViewAdapter.VIEW_TYPE_NEW_STORIES_ROW:
                    case StoryViewAdapter.VIEW_TYPE_CLUSTER_ROW:
                    case StoryViewAdapter.VIEW_TYPE_TEAM_BANNER:
                    case StoryViewAdapter.VIEW_TYPE_RELEVANCE_HEADER:
                    case StoryViewAdapter.VIEW_TYPE_RELEVANCE_END:
                    case StoryViewAdapter.VIEW_TYPE_RELEVANCE_INTRO:
                        return columnCount;
                    case StoryViewAdapter.VIEW_TYPE_STORY_MAGAZINE: {
                        int storyIndex = adapter.storyIndexAtDisplayPosition(position);
                        if (storyIndex < 0) return columnCount;
                        boolean isWide = currentGridWidthDp() >= StoryMagazineLayout.WIDE_SPREAD_MIN_DP;
                        return StoryMagazineLayout.spanSize(activeMagazineLayout, storyIndex, isWide, activeMagazineVariant);
                    }
                    default:
                        return 1;
                }
            }
        });

        binding.itemgridfragmentGrid.addOnScrollListener(storyScrollListener);
        binding.itemgridfragmentGrid.addOnItemTouchListener(new StoryListBackTouchListener());

        return v;
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        if (prefsRepo.isStoryToolbarAtBottom()) {
            floatingStoryHeader = requireActivity().findViewById(R.id.itemlist_story_header);
            if (floatingStoryHeader != null) floatingStoryHeader.addOnLayoutChangeListener(floatingStoryHeaderLayoutListener);
            binding.getRoot().addOnLayoutChangeListener(floatingStoryHeaderLayoutListener);
            binding.itemgridfragmentGrid.setClipToPadding(false);
        }
        storiesViewModel.getActiveStories().observe(getViewLifecycleOwner(), this::setStories);
        newStoriesPill = new NewStoriesPill(this, binding.newStoriesPill, binding.bottomNextFeedControl,
                realtimeUpdates, dbHelper, this::getFeedSet, (hashes, placement) -> {
                    showAddedNewStories(hashes, placement);
                    return kotlin.Unit.INSTANCE;
                }, hashes -> {
                    showReplacedWithNewest();
                    return kotlin.Unit.INSTANCE;
                }, hashes -> {
                    showAddedNewStories(hashes, null);
                    return kotlin.Unit.INSTANCE;
                }, (count, placement) -> {
                    // NewStoriesPill.kt stepped aside: the stories it still offers wait in a row at the list's edge.
                    // If the row is removed before scrollToAddedNewStory() consumes the snapshot (e.g. via the
                    // deferral timeout), discard the stale snapshot so it never replays after the row is gone.
                    if (count == 0) {
                        pendingCollapsingInlineRow = null;
                    }
                    if (adapter != null) {
                        boolean wasAbsent = adapter.getNewStoriesRowPosition() < 0;
                        boolean atTop = placement == RealtimeUpdates.NewStories.Placement.TOP;
                        boolean canScrollUp = binding != null && binding.itemgridfragmentGrid.canScrollVertically(-1);
                        int firstVisible = layoutManager != null ? layoutManager.findFirstVisibleItemPosition() : RecyclerView.NO_POSITION;
                        boolean growAtTop = NewStoriesEntrance.shouldGrowInlineRowAtTop(wasAbsent, count, atTop, canScrollUp, firstVisible);
                        // StoryViewAdapter.kt inserts it without moving what the reader sees (the list keeps its anchor).
                        adapter.setNewStoriesRow(count > 0 ? new StoryViewAdapter.NewStoriesRowState(count, atTop) : null);
                        if (growAtTop && binding != null) {
                            finishNewStoriesEntrance();
                            scrollToTop();
                            RecyclerView grid = binding.itemgridfragmentGrid;
                            if (NewStoriesEntrance.isEnabled(grid.getContext())) {
                                newStoriesEntrance = NewStoriesEntrance.startForInlineRow(grid, adapter);
                            } else {
                                fadeInlineRowAtTop(grid);
                            }
                            if (newStoriesPill != null) newStoriesPill.setInlineRowOnScreen(true);
                        }
                        if (binding != null) binding.itemgridfragmentGrid.post(this::updateNewStoriesRowOnScreen);
                    }
                    return kotlin.Unit.INSTANCE;
                }, () -> {
                    prepareInlineRowTapHandoff();
                    return kotlin.Unit.INSTANCE;
                });
        adapter.setOnNewStoriesRowClick(() -> {
            if (newStoriesPill != null) {
                newStoriesPill.setInlineRowOnScreen(true);
                newStoriesPill.tap();
            }
        });
        newStoriesPill.start();

        FeedSet fs = getFeedSet();
        if (fs == null) {
            com.newsblur.util.Log.e(this.getClass().getName(), "can't create fragment, no feedset ready");
            // this is probably happening in a finalisation cycle or during a crash, pop the activity stack
            try {
                getActivity().finish();
            } catch (Exception ignored) {
            }
        }
    }

    @Override
    public void onDestroyView() {
        if (realtimeOpenList != null) {
            realtimeUpdates.clearOpenStoryList(realtimeOpenList);
            realtimeOpenList = null;
        }
        ReaderAppearance.Companion.removeListener(appearanceListener);
        if (newStoriesPill != null) newStoriesPill.stop();
        newStoriesPill = null;
        pendingCollapsingInlineRow = null;
        finishNewStoriesEntrance();
        if (floatingStoryHeader != null) {
            floatingStoryHeader.removeOnLayoutChangeListener(floatingStoryHeaderLayoutListener);
            floatingStoryHeader = null;
        }
        binding.getRoot().removeOnLayoutChangeListener(floatingStoryHeaderLayoutListener);
        super.onDestroyView();
    }

    private void setStories(StoriesViewModel.@NotNull StoryBatch storyBatch) {
        FeedSet currentFeedSet = getFeedSet();
        if (currentFeedSet == null || !storyBatch.getFeedSet().equals(currentFeedSet)) {
            com.newsblur.util.Log.i(this.getClass().getName(), "stale story list load");
            return;
        }

        if (!dbHelper.isFeedSetReady(getFeedSet())) {
            com.newsblur.util.Log.i(this.getClass().getName(), "stale load");
            updateAdapter(Collections.emptyList(), storyBatch.getLoadId(), -1, Collections.emptySet());
            triggerRefresh(1, null);
        } else {
            dataSeenYet = true;
            // RealtimeUpdates.kt keeps this list's counts and offers its new stories in the pill.
            if (!currentFeedSet.equals(realtimeOpenList)) {
                realtimeOpenList = currentFeedSet;
                realtimeUpdates.setOpenStoryList(currentFeedSet);
            }
            // ItemSetFragment.java: the team the stories were read with draws their pills and the list's banner.
            adapter.setTeam(storyBatch.getTeam());
            updateAdapter(storyBatch.getStories(), storyBatch.getLoadId(), storyBatch.getIndexOfLastUnread(),
                    storyBatch.getPinnedStoryHashes());
            if (storyBatch.getStories().isEmpty()) {
                triggerRefresh(1, 0);
            }
        }
        updateLoadingIndicators();
    }

    protected void triggerRefresh(int desiredStoryCount, Integer totalSeen) {
        // ask the sync service for as many stories as we want
        FeedSet fs = getFeedSet();
        if (fs != null) {
            boolean gotSome = syncServiceState.requestMoreForFeed(fs, desiredStoryCount, totalSeen);
            // if the service thinks it can get more, or if we haven't even seen a cursor yet, start the service
            if (gotSome || (totalSeen == null)) triggerSync();
        }
    }

    /**
     * Indicate that the DB was cleared.
     */
    public void resetEmptyState() {
        if (binding != null) {
            binding.itemgridfragmentGrid.stopScroll();
            binding.itemgridfragmentGrid.setVisibility(View.INVISIBLE);
            binding.emptyView.setVisibility(View.VISIBLE);
        }
        if (adapter != null) {
            adapter.updateFeedSet(getFeedSet());
            adapter.clearStoriesNow();
        }
        gridState = null;
        dataSeenYet = false;
        initialPageMeasured = false;
        skipBackFillingStories = false;
        pendingNewStoryHashes = null;
        pendingCollapsingInlineRow = null;
        if (newStoriesPill != null) newStoriesPill.finishDeferredInlineRowRemoval();
        finishNewStoriesEntrance();
        // Restarting with new filters can change which buffered stories would show.
        FeedSet fs = getFeedSet();
        if (fs != null) realtimeUpdates.resetNewStories(fs);
        updateLoadingIndicators();
        hideBottomNextFeedControl();
    }

    /**
     * Captures the laid-out top inline "N new stories" row before NewStoriesPill.kt clears it so
     * NewStoriesEntrance.kt can collapse it into the top edge on the same pass the arriving stories expand.
     */
    private void prepareInlineRowTapHandoff() {
        pendingCollapsingInlineRow = null;
        if (!isAdded() || binding == null || adapter == null || layoutManager == null) return;
        RecyclerView grid = binding.itemgridfragmentGrid;
        if (adapter.getNewStoriesRowPosition() != 0 ||
                grid.canScrollVertically(-1) ||
                !NewStoriesEntrance.isEnabled(grid.getContext())) {
            return;
        }
        View rowView = layoutManager.findViewByPosition(0);
        if (rowView == null) return;
        int width = rowView.getWidth();
        int height = rowView.getHeight();
        int decoratedTop = layoutManager.getDecoratedTop(rowView);
        int decoratedHeight = layoutManager.getDecoratedBottom(rowView) - decoratedTop;
        if (width <= 0 || height <= 0 || decoratedHeight <= 0 || (long) width * height > 1_000_000L) {
            return;
        }
        Bitmap snapshot = null;
        try {
            snapshot = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
            android.graphics.Canvas canvas = new android.graphics.Canvas(snapshot);
            rowView.draw(canvas);
        } catch (OutOfMemoryError ignored) {
            if (snapshot != null) snapshot.recycle();
            return;
        }
        pendingCollapsingInlineRow = new NewStoriesEntrance.CollapsingInlineRow(
                snapshot,
                rowView.getLeft(),
                rowView.getTop(),
                width,
                height,
                decoratedHeight,
                Color.TRANSPARENT
        );
    }

    /**
     * NewStoriesPill.kt added these stories to the reading session, at the list's edge (placement), or for a list in
     * relevance order (null) each at its place in its group. The adapter normally holds back stories newer than the
     * ones on screen after a resume (skipBackFillingStories), so let them in, then bring them into view.
     */
    private void showAddedNewStories(@NonNull List<String> hashes, @Nullable RealtimeUpdates.NewStories.Placement placement) {
        if (!isAdded() || binding == null || hashes.isEmpty() || getFeedSet() == null) {
            pendingCollapsingInlineRow = null;
            if (newStoriesPill != null) newStoriesPill.finishDeferredInlineRowRemoval();
            return;
        }
        finishNewStoriesEntrance();
        skipBackFillingStories = false;
        storyHashesBeforeNewStories = new HashSet<>();
        if (adapter != null) {
            for (Story story : adapter.storiesSnapshot()) storyHashesBeforeNewStories.add(story.storyHash);
        }
        pendingNewStoryHashes = new ArrayList<>(hashes);
        pendingNewStoryPlacement = placement;
        hasUpdated();
    }

    private void scrollToAddedNewStory() {
        List<String> hashes = pendingNewStoryHashes;
        if (hashes == null || adapter == null || layoutManager == null) return;
        // ItemSetFragment.java waits for the commit that holds the added stories; an earlier batch may land first.
        Set<String> added = new HashSet<>(hashes);
        List<Story> stories = adapter.storiesSnapshot();
        int firstIndex = -1;
        for (int i = 0; i < stories.size(); i++) {
            if (added.contains(stories.get(i).storyHash)) {
                firstIndex = i;
                break;
            }
        }
        if (firstIndex < 0) return;
        pendingNewStoryHashes = null;
        NewStoriesEntrance.CollapsingInlineRow collapsingRow = pendingCollapsingInlineRow;
        pendingCollapsingInlineRow = null;
        boolean hadInlineRowAtTop = adapter.getNewStoriesRowPosition() == 0;
        boolean wasDeferring = newStoriesPill != null && newStoriesPill.finishDeferredInlineRowRemoval();
        if (!hadInlineRowAtTop || !wasDeferring || adapter.getNewStoriesRowPosition() >= 0) {
            // Either the deferral timeout already removed the row before the commit landed, or fresh stories
            // arrived mid-tap and put a live inline row back at position 0.
            collapsingRow = null;
        }
        boolean atTop = pendingNewStoryPlacement == RealtimeUpdates.NewStories.Placement.TOP;
        if (atTop) {
            // A newest-first list also lets in the stories it held back above the ones on screen
            // (skipBackFillingStories), and they arrive at the top alongside the pill's.
            for (Story story : stories) {
                if (!storyHashesBeforeNewStories.contains(story.storyHash)) added.add(story.storyHash);
            }
        }
        storyHashesBeforeNewStories = Collections.emptySet();
        adapter.markStoriesPresented(added);
        // Moving the list here counts as scrolling it: the rows it uncovers don't run the opening cascade.
        adapter.finishOpeningEntrances(binding.itemgridfragmentGrid);
        if (atTop) {
            // A newest-first list lists the pill's stories at its top whatever their dates
            // (BlurDatabaseHelper.java pins them), with any it held back since the last resume just below.
            scrollToTop();
        } else {
            scrollingToAddedStory = true;
            binding.itemgridfragmentGrid.smoothScrollToPosition(adapter.getDisplayPositionForStoryIndex(firstIndex));
        }
        finishNewStoriesEntrance();
        // NewStoriesEntrance.kt slides them in during the frame that first lays them out.
        newStoriesEntrance = NewStoriesEntrance.start(
                binding.itemgridfragmentGrid,
                adapter,
                added,
                atTop,
                atTop ? collapsingRow : null
        );
    }

    /**
     * NewStoriesPill.kt held more stories than it shows: RealtimeUpdates.kt restarted the reading session with just
     * the newest of them and reset paging. The list starts over from the top as if it had just opened, and scrolling
     * down pages the rest of it again, skipping the stories already shown.
     */
    private void showReplacedWithNewest() {
        if (!isAdded() || binding == null || adapter == null) return;
        resetEmptyState();
        adapter.restartOpeningCascade();
        hasUpdated();
    }

    /** Tells NewStoriesPill.kt whether any part of the "N new stories" row is on screen, so the two never double up. */
    private void updateNewStoriesRowOnScreen() {
        if (newStoriesPill == null || adapter == null || layoutManager == null) return;
        int row = adapter.getNewStoriesRowPosition();
        if (row >= 0 && binding != null && binding.itemgridfragmentGrid.isAttachedToWindow() &&
                binding.itemgridfragmentGrid.getVisibility() != View.GONE &&
                (binding.itemgridfragmentGrid.isLayoutRequested() || binding.itemgridfragmentGrid.hasPendingAdapterUpdates())) {
            binding.itemgridfragmentGrid.postOnAnimation(this::updateNewStoriesRowOnScreen);
            return;
        }
        boolean onScreen = row >= 0 && row >= layoutManager.findFirstVisibleItemPosition() &&
                row <= layoutManager.findLastVisibleItemPosition();
        newStoriesPill.setInlineRowOnScreen(onScreen);
    }

    /** Under Reduce Motion, ItemSetFragment.java fades the newly inserted top inline row in place without sliding. */
    private void fadeInlineRowAtTop(@NonNull RecyclerView grid) {
        if (!grid.isAttachedToWindow()) return;
        ViewTreeObserver observer = grid.getViewTreeObserver();
        boolean[] cancelled = { false };
        long[] waitingSince = { 0L };
        View[] fadingView = { null };
        ViewTreeObserver.OnPreDrawListener[] listenerRef = new ViewTreeObserver.OnPreDrawListener[1];
        Runnable cleanup = new Runnable() {
            @Override
            public void run() {
                if (cancelled[0]) return;
                cancelled[0] = true;
                if (listenerRef[0] != null) {
                    if (observer.isAlive()) observer.removeOnPreDrawListener(listenerRef[0]);
                    grid.getViewTreeObserver().removeOnPreDrawListener(listenerRef[0]);
                }
                if (fadingView[0] != null) {
                    fadingView[0].animate().cancel();
                    fadingView[0].setAlpha(1f);
                    fadingView[0] = null;
                }
                if (cancelInlineRowFade == this) cancelInlineRowFade = null;
            }
        };
        ViewTreeObserver.OnPreDrawListener preDrawListener = new ViewTreeObserver.OnPreDrawListener() {
            @Override
            public boolean onPreDraw() {
                if (cancelled[0] || binding == null || binding.itemgridfragmentGrid != grid ||
                        adapter == null || layoutManager == null || !grid.isAttachedToWindow()) {
                    cleanup.run();
                    return true;
                }
                int rowPos = adapter.getNewStoriesRowPosition();
                if (rowPos < 0) {
                    cleanup.run();
                    return true;
                }
                long now = SystemClock.uptimeMillis();
                if (waitingSince[0] == 0L) waitingSince[0] = now;
                if (grid.isLayoutRequested() || grid.hasPendingAdapterUpdates()) {
                    if (now - waitingSince[0] > INLINE_ROW_FADE_LAYOUT_WAIT_MS) {
                        cleanup.run();
                    } else {
                        grid.postInvalidateOnAnimation();
                    }
                    return true;
                }
                View rowView = layoutManager.findViewByPosition(rowPos);
                if (rowView == null) {
                    if (now - waitingSince[0] > INLINE_ROW_FADE_LAYOUT_WAIT_MS) {
                        cleanup.run();
                    } else {
                        grid.postInvalidateOnAnimation();
                    }
                    return true;
                }
                if (observer.isAlive()) observer.removeOnPreDrawListener(this);
                grid.getViewTreeObserver().removeOnPreDrawListener(this);
                RecyclerView.ItemAnimator itemAnimator = grid.getItemAnimator();
                if (itemAnimator != null) itemAnimator.endAnimations();
                if (ValueAnimator.areAnimatorsEnabled() && !ViewUtils.isPowerSaveMode(grid.getContext())) {
                    fadingView[0] = rowView;
                    rowView.animate().cancel();
                    rowView.setAlpha(0f);
                    rowView.animate()
                            .alpha(1f)
                            .setDuration(INLINE_ROW_REDUCED_MOTION_FADE_MS)
                            .withEndAction(() -> {
                                rowView.setAlpha(1f);
                                if (fadingView[0] == rowView) fadingView[0] = null;
                                if (cancelInlineRowFade == cleanup) cancelInlineRowFade = null;
                            })
                            .start();
                } else {
                    cleanup.run();
                }
                return true;
            }
        };
        listenerRef[0] = preDrawListener;
        cancelInlineRowFade = cleanup;
        observer.addOnPreDrawListener(preDrawListener);
        grid.postInvalidateOnAnimation();
    }

    private void finishNewStoriesEntrance() {
        if (newStoriesEntrance != null) {
            newStoriesEntrance.finish();
            newStoriesEntrance = null;
        }
        if (cancelInlineRowFade != null) {
            cancelInlineRowFade.run();
            cancelInlineRowFade = null;
        }
    }

    /**
     * A calback for our adapter that async thaws the story list so the fragment can have
     * some info about the story list when it is ready.
     */
    public void storyThawCompleted(int indexOfLastUnread) {
        this.indexOfLastUnread = (indexOfLastUnread >= 0) ? adapter.getDisplayPositionForStoryIndex(indexOfLastUnread) : -1;
        this.fullFlingComplete = false;
        // we don't actually calculate list speed until it has some stories
        setupAnimSpeeds();
    }

    public void scrollToTop() {
        layoutManager.scrollToPositionWithOffset(0, 0);
    }

    public void setInteractiveStoryListSwipeRendering(boolean active) {
        if (binding == null || interactiveStoryListSwipeRendering == active) {
            return;
        }

        interactiveStoryListSwipeRendering = active;
        RecyclerView recyclerView = binding.itemgridfragmentGrid;
        for (int i = 0; i < recyclerView.getChildCount(); i++) {
            View child = recyclerView.getChildAt(i);
            if (active) {
                child.setTag(R.id.story_list_back_swipe_original_layer_type, child.getLayerType());
                if (child.getLayerType() == View.LAYER_TYPE_HARDWARE) {
                    child.setLayerType(View.LAYER_TYPE_NONE, null);
                }
            } else {
                Object originalLayerType = child.getTag(R.id.story_list_back_swipe_original_layer_type);
                if (originalLayerType instanceof Integer) {
                    child.setLayerType((Integer) originalLayerType, null);
                    child.setTag(R.id.story_list_back_swipe_original_layer_type, null);
                }
            }
        }
        recyclerView.invalidate();
    }

    public void scrollToPosition(int position) {
        int layoutPosition = adapter.getDisplayPositionForStoryIndex(position);
        int layoutTotalPositions = layoutManager.getItemCount() - 1;
        if (layoutPosition > 0 && layoutPosition <= layoutTotalPositions) {
            layoutManager.scrollToPosition(layoutPosition);
        }
    }

    public void scrollToStoryHashIfOffScreen(@Nullable String storyHash) {
        requestStoryReturn(storyHash, true);
    }

    public void prepareReturnToStory(@Nullable String storyHash) {
        requestStoryReturn(storyHash, false);
    }

    public void followReadingStory(@Nullable String storyHash) {
        if (binding == null || adapter == null) return;
        adapter.followReadingStory(storyHash, binding.itemgridfragmentGrid);
    }

    private void requestStoryReturn(@Nullable String storyHash, boolean presentationReady) {
        if (binding == null || adapter == null) return;
        // ItemSetFragment.java handles an already committed list as well as later database batches.
        adapter.requestStoryReturn(storyHash, binding.itemgridfragmentGrid, presentationReady);
    }

    protected FeedSet getFeedSet() {
        return ((ItemsList) requireActivity()).getFeedSet();
    }

    public void hasUpdated() {
        // A tablet's launch story list loads nothing until a feed is picked (ItemsList.EXTRA_DEFER_STORIES).
        if (isAdded() && ((ItemsList) requireActivity()).areStoriesDeferred()) return;
        FeedSet fs = getFeedSet();
        if (isAdded() && fs != null) {
            storiesViewModel.loadActiveStories(fs, new CursorFilters(prefsRepo, fs));
        }
    }

    public void refreshLoadingIndicators() {
        if (!isAdded() || binding == null) return;
        updateLoadingIndicators();
    }

    public boolean hasStories() {
        return (adapter != null) && (adapter.getRawStoryCount() > 0);
    }

    private boolean themeContentCommitted = false;

    public boolean isThemeContentReady() {
        return themeContentCommitted && binding != null &&
                (!hasStories() || binding.itemgridfragmentGrid.getChildCount() > 0);
    }

    private void updateAdapter(@NonNull List<Story> stories, Long loadId, int lastUnreadIndex,
                               @NonNull Set<String> pinnedStoryHashes) {
        FeedSet submittedFeed = FeedSet.fromCompactSerial(getFeedSet().toCompactSerial());
        RecyclerView submittedGrid = binding.itemgridfragmentGrid;
        adapter.updateFeedSet(submittedFeed);
        adapter.submitStories(stories, loadId, submittedGrid, gridState, skipBackFillingStories, () -> {
            if (!isAdded() || binding == null || binding.itemgridfragmentGrid != submittedGrid ||
                    submittedGrid.getAdapter() != adapter || !submittedFeed.equals(getFeedSet())) return;

            // ItemSetFragment.java must use committed rows: a pre-diff zero count makes
            // SyncServiceState.kt restart pagination, producing another batch that cancels the initial diff.
            // ItemSetFragment.java: a list in relevance order with every group collapsed still shows their headers.
            boolean empty = adapter.getRawStoryCount() == 0 && !adapter.showsRelevanceHeaders();
            themeContentCommitted = true;
            submittedGrid.setVisibility(empty ? View.INVISIBLE : View.VISIBLE);
            com.newsblur.view.ReaderMotion.visibility(binding.emptyView, empty ? View.VISIBLE : View.INVISIBLE);
            scrollToAddedNewStory();
            storyThawCompleted(lastUnreadIndex);
            submittedGrid.post(this::updateNewStoriesRowOnScreen);
            ensureSufficientStories();
            updateLoadingIndicators();
            updateBottomNextFeedControl();
            ItemsList activity = (ItemsList) getActivity();
            if (activity != null) activity.refreshStoryStatusIndicators();
        }, pinnedStoryHashes);
        gridState = null;
    }

    private void updateLoadingIndicators() {
        calcFleuronPadding();
        boolean hasStories = hasStories();
        boolean isOffline = !NetworkUtils.isOnline(requireContext());
        boolean waitingForApiResult = !hasStories && !syncServiceState.isFeedSetExhausted(getFeedSet());
        com.newsblur.util.StoryLoadingState loading = com.newsblur.util.StoryLoadingState.resolve(
                hasStories, dataSeenYet, syncServiceState.isFeedSetSyncing(getFeedSet()),
                syncServiceState.isFeedSetExhausted(getFeedSet()), !isOffline);
        boolean loadingNextPage = loading == com.newsblur.util.StoryLoadingState.NEXT_PAGE;
        com.newsblur.view.ReaderMotion.visibility(fleuronBinding.bottomLoadingIndicator, loadingNextPage ? View.VISIBLE : View.GONE);
        com.newsblur.view.ReaderMotion.visibility(fleuronBinding.fleuron, loadingNextPage ? View.GONE : View.VISIBLE);
        com.newsblur.service.TryFeedRefreshStatus tryFeedStatus = syncServiceState.getTryFeedRefreshStatus(getFeedSet());
        boolean canRetryTryFeed = !hasStories && (tryFeedStatus == com.newsblur.service.TryFeedRefreshStatus.EMPTY || tryFeedStatus == com.newsblur.service.TryFeedRefreshStatus.FAILED);
        binding.emptyViewText.setClickable(canRetryTryFeed);
        binding.emptyViewText.setFocusable(canRetryTryFeed);
        if (canRetryTryFeed) {
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewText, View.VISIBLE);
            binding.emptyViewText.setText(tryFeedStatus == com.newsblur.service.TryFeedRefreshStatus.FAILED ? R.string.try_feed_fetch_failed : R.string.try_feed_empty);
            binding.emptyViewText.setTypeface(binding.emptyViewText.getTypeface(), Typeface.NORMAL);
            binding.emptyViewText.setAlpha(1.0f);
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewImage, View.VISIBLE);
            com.newsblur.view.ReaderMotion.visibility(binding.topLoadingIndicator, View.INVISIBLE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.containerSubscribe, View.GONE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.getRoot(), View.INVISIBLE);
            updateBottomNextFeedControl();
            return;
        }

        if (dataSeenYet && adapter.getRawStoryCount() > 0 && UIUtils.needsSubscriptionAccess(getFeedSet(), prefsRepo)) {
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.getRoot(), View.VISIBLE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.containerSubscribe, View.VISIBLE);
            updateUpgradeBannerText();
            com.newsblur.view.ReaderMotion.visibility(binding.topLoadingIndicator, View.INVISIBLE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.bottomLoadingIndicator, View.GONE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.fleuron, View.VISIBLE);
            fleuronResized = false;
            hideBottomNextFeedControl();
            return;
        }

        if ((!dataSeenYet) || syncServiceState.isFeedSetSyncing(getFeedSet()) || waitingForApiResult) {
            binding.emptyViewText.setText(isOffline ? R.string.sync_status_offline : R.string.empty_list_view_no_stories);
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewText, isOffline ? View.VISIBLE : View.GONE);
            binding.emptyViewText.setTypeface(binding.emptyViewText.getTypeface(), Typeface.NORMAL);
            binding.emptyViewText.setAlpha(1.0f);
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewImage, View.INVISIBLE);

            com.newsblur.view.ReaderMotion.visibility(binding.topLoadingIndicator, loading == com.newsblur.util.StoryLoadingState.INITIAL ? View.VISIBLE : View.INVISIBLE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.containerSubscribe, View.GONE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.getRoot(), loadingNextPage ? View.VISIBLE : View.INVISIBLE);
        } else {
            ReadFilter readFilter = prefsRepo.getReadFilter(getFeedSet());
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewText, View.VISIBLE);
            if (readFilter == ReadFilter.UNREAD) {
                binding.emptyViewText.setText(R.string.empty_list_view_no_stories_unread);
            } else {
                binding.emptyViewText.setText(R.string.empty_list_view_no_stories);
            }
            binding.emptyViewText.setTypeface(binding.emptyViewText.getTypeface(), Typeface.NORMAL);
            binding.emptyViewText.setAlpha(1.0f);
            com.newsblur.view.ReaderMotion.visibility(binding.emptyViewImage, View.VISIBLE);

            com.newsblur.view.ReaderMotion.visibility(binding.topLoadingIndicator, View.INVISIBLE);
            com.newsblur.view.ReaderMotion.visibility(fleuronBinding.getRoot(), View.INVISIBLE);
            if (dataSeenYet && syncServiceState.isFeedSetExhausted(getFeedSet()) && (adapter.getRawStoryCount() > 0)) {
                com.newsblur.view.ReaderMotion.visibility(fleuronBinding.containerSubscribe, View.GONE);
                com.newsblur.view.ReaderMotion.visibility(fleuronBinding.getRoot(), View.VISIBLE);
            }
        }
        updateBottomNextFeedControl();
    }

    private void setupBottomNextFeedControl() {
        bottomNextFeedRevealPx = Math.round(UIUtils.dp2px(requireContext(), BOTTOM_NEXT_FEED_REVEAL_DP));
        bottomNextFeedActivationOffsetPx = Math.round(UIUtils.dp2px(requireContext(), BOTTOM_NEXT_FEED_ACTIVATION_OFFSET_DP));
        bottomNextFeedActivationDistancePx = Math.round(UIUtils.dp2px(requireContext(), BOTTOM_NEXT_FEED_ACTIVATION_DISTANCE_DP));
        ViewGroup.LayoutParams params = binding.bottomNextFeedControl.getLayoutParams();
        if (params instanceof ViewGroup.MarginLayoutParams) {
            bottomNextFeedBaseBottomMarginPx = ((ViewGroup.MarginLayoutParams) params).bottomMargin;
        }
        binding.getRoot().post(this::updateBottomNextFeedBottomInset);
        binding.bottomNextFeedControl.applyTheme(prefsRepo.getResolvedTheme(requireContext()));
        binding.bottomNextFeedControl.setOnClickListener(view -> openBottomNextStoryListSession());
        binding.bottomNextFeedControl.setOnTouchListener(new BottomNextFeedButtonTouchListener());
    }

    private void updateBottomNextFeedBottomInset() {
        if (binding == null) return;
        WindowInsetsCompat rootInsets = ViewCompat.getRootWindowInsets(binding.getRoot());
        if (rootInsets == null) return;
        Insets navBarInsets = rootInsets.getInsets(WindowInsetsCompat.Type.navigationBars());
        ViewGroup.LayoutParams params = binding.bottomNextFeedControl.getLayoutParams();
        if (!(params instanceof ViewGroup.MarginLayoutParams)) return;
        ViewGroup.MarginLayoutParams marginParams = (ViewGroup.MarginLayoutParams) params;
        int targetBottomMargin = bottomNextFeedBaseBottomMarginPx + navBarInsets.bottom + listenMiniPlayerInsetPx;
        RecyclerView grid = binding.itemgridfragmentGrid;
        if (gridBaseBottomPaddingPx < 0) gridBaseBottomPaddingPx = grid.getPaddingBottom();
        if (floatingStoryHeader != null && floatingStoryHeader.isLaidOut()) {
            // ItemSetFragment.java draws stories beneath the footer while allowing the final row to scroll above it.
            int[] listLocation = new int[2];
            int[] headerLocation = new int[2];
            grid.getLocationOnScreen(listLocation);
            floatingStoryHeader.getLocationOnScreen(headerLocation);
            int overlap = Math.max(0, listLocation[1] + grid.getHeight() - headerLocation[1]);
            int bottomPadding = overlap + UIUtils.dp2px(requireContext(), 8) + listenMiniPlayerInsetPx;
            if (grid.getPaddingBottom() != bottomPadding) {
                grid.setPaddingRelative(grid.getPaddingStart(), grid.getPaddingTop(), grid.getPaddingEnd(), bottomPadding);
            }
            // ItemSetFragment.java keeps the next-feed control above both search and the floating action capsules.
            targetBottomMargin = bottomNextFeedBaseBottomMarginPx + overlap + listenMiniPlayerInsetPx;
        } else {
            // With the story toolbar at the top, only the mini player covers the list's last rows.
            int bottomPadding = gridBaseBottomPaddingPx + listenMiniPlayerInsetPx;
            if (grid.getPaddingBottom() != bottomPadding) {
                grid.setClipToPadding(false);
                grid.setPaddingRelative(grid.getPaddingStart(), grid.getPaddingTop(), grid.getPaddingEnd(), bottomPadding);
            }
        }
        if (marginParams.bottomMargin != targetBottomMargin) {
            marginParams.bottomMargin = targetBottomMargin;
            binding.bottomNextFeedControl.setLayoutParams(marginParams);
        }
        if (newStoriesPill != null) newStoriesPill.refreshPosition();
    }

    /** ItemsList.java reports how much of the list Listen's mini player covers, or 0 while it is hidden. */
    public void setListenMiniPlayerInset(int insetPx) {
        if (listenMiniPlayerInsetPx == insetPx) return;
        listenMiniPlayerInsetPx = insetPx;
        updateBottomNextFeedBottomInset();
    }

    private void onScrollStateChanged(@NonNull RecyclerView recyclerView, int newState) {
        if (adapter != null) adapter.onStoryListScrollStateChanged(newState);
        int oldState = storyListScrollState;
        storyListScrollState = newState;
        if (newState != RecyclerView.SCROLL_STATE_SETTLING || !layoutManager.isSmoothScrolling()) {
            scrollingToAddedStory = false;
        }

        if (newState == RecyclerView.SCROLL_STATE_DRAGGING) {
            hasBottomNextFeedActiveDragStartOffset = true;
            bottomNextFeedActiveDragStartOffsetY = recyclerView.computeVerticalScrollOffset();
            bottomNextFeedHapticFired = false;
        } else if (oldState == RecyclerView.SCROLL_STATE_DRAGGING) {
            if (bottomNextFeedReady && !bottomNextFeedButtonPressActive) {
                openBottomNextStoryListSession();
                return;
            }
            resetBottomNextFeedDragState();
        } else if (newState == RecyclerView.SCROLL_STATE_IDLE) {
            resetBottomNextFeedDragState();
        }

        updateBottomNextFeedControl();
    }

    private void updateBottomNextFeedControl() {
        if (!isAdded() || binding == null || adapter == null || layoutManager == null) return;
        updateBottomNextFeedBottomInset();

        Session target = getBottomNextFeedTarget();
        if (!canShowBottomNextFeedControl(target)) {
            hideBottomNextFeedControl();
            return;
        }

        float visibilityProgress = bottomNextFeedButtonPressActive ? 1f : getBottomNextFeedVisibilityProgress();
        if (visibilityProgress <= 0.01f) {
            binding.bottomNextFeedControl.setAlpha(0f);
            binding.bottomNextFeedControl.setVisibility(View.GONE);
            bottomNextFeedReady = false;
            binding.bottomNextFeedControl.configure("site", null, false);
            return;
        }

        boolean ready = bottomNextFeedButtonPressActive || isBottomNextFeedScrollReady(visibilityProgress);
        if (ready && !bottomNextFeedReady && !bottomNextFeedButtonPressActive && !bottomNextFeedHapticFired) {
            binding.bottomNextFeedControl.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            bottomNextFeedHapticFired = true;
        } else if (!ready) {
            bottomNextFeedHapticFired = false;
        }
        bottomNextFeedReady = ready;

        configureBottomNextFeedTarget(target, ready);
        binding.bottomNextFeedControl.setVisibility(View.VISIBLE);
        binding.bottomNextFeedControl.setAlpha(visibilityProgress);
        if (newStoriesPill != null) newStoriesPill.refreshPosition();
    }

    private void hideBottomNextFeedControl() {
        bottomNextFeedReady = false;
        bottomNextFeedButtonPressActive = false;
        resetBottomNextFeedDragState();
        bottomNextFeedLastTargetKey = null;
        if (binding == null) return;
        binding.bottomNextFeedControl.animate().cancel();
        binding.bottomNextFeedControl.configure("site", null, false);
        binding.bottomNextFeedControl.setAlpha(0f);
        binding.bottomNextFeedControl.setVisibility(View.GONE);
        if (newStoriesPill != null) newStoriesPill.refreshPosition();
    }

    private void resetBottomNextFeedDragState() {
        hasBottomNextFeedActiveDragStartOffset = false;
        bottomNextFeedActiveDragStartOffsetY = 0;
        hasBottomNextFeedActivationAnchorOffset = false;
        bottomNextFeedActivationAnchorOffsetY = 0;
        bottomNextFeedHapticFired = false;
    }

    @Nullable
    private Session getBottomNextFeedTarget() {
        ItemsList activity = (ItemsList) getActivity();
        if (activity == null) return null;
        return activity.peekNextStoryListSession();
    }

    private boolean canShowBottomNextFeedControl(@Nullable Session target) {
        if (target == null || binding == null || adapter == null) return false;
        FeedSet fs = getFeedSet();
        return dataSeenYet &&
                fs != null &&
                !UIUtils.needsSubscriptionAccess(fs, prefsRepo) &&
                syncServiceState.isFeedSetExhausted(fs);
    }

    private float getBottomNextFeedVisibilityProgress() {
        int storyCount = adapter.getStoryCount();
        if (storyCount > 0) {
            View lastStoryView = layoutManager.findViewByPosition(storyCount - 1);
            if (lastStoryView != null) {
                int midpoint = lastStoryView.getTop() + lastStoryView.getHeight() / 2;
                if (bottomNextFeedRevealPx <= 0) return midpoint <= 0 ? 1f : 0f;
                return Math.max(0f, Math.min(1f, (bottomNextFeedRevealPx - midpoint) / (float) bottomNextFeedRevealPx));
            }

            if (layoutManager.findFirstVisibleItemPosition() > storyCount - 1) {
                return 1f;
            }

            return 0f;
        }

        int revealDistance = getBottomNextFeedRevealDistance();
        if (bottomNextFeedRevealPx <= 0) return revealDistance > 0 ? 1f : 0f;
        return Math.max(0f, Math.min(1f, revealDistance / (float) bottomNextFeedRevealPx));
    }

    private int getBottomNextFeedRevealDistance() {
        if (binding == null || adapter == null || layoutManager == null) return 0;
        View footerView = layoutManager.findViewByPosition(adapter.getStoryCount());
        if (footerView != null) {
            return Math.max(0, binding.itemgridfragmentGrid.getHeight() - footerView.getTop());
        }
        if (!binding.itemgridfragmentGrid.canScrollVertically(1)) {
            return bottomNextFeedRevealPx;
        }
        return 0;
    }

    private boolean isBottomNextFeedScrollReady(float visibilityProgress) {
        if (storyListScrollState != RecyclerView.SCROLL_STATE_DRAGGING ||
                !hasBottomNextFeedActiveDragStartOffset ||
                binding == null) {
            return false;
        }

        int scrollOffset = binding.itemgridfragmentGrid.computeVerticalScrollOffset();
        int footerStartOffset = scrollOffset - getBottomNextFeedRevealDistance();
        int activationStartOffset = footerStartOffset + bottomNextFeedActivationOffsetPx;
        int dynamicStartOffset = Math.max(activationStartOffset, bottomNextFeedActiveDragStartOffsetY);
        if (visibilityProgress < 0.98f) {
            hasBottomNextFeedActivationAnchorOffset = false;
            return false;
        }

        if (!hasBottomNextFeedActivationAnchorOffset) {
            bottomNextFeedActivationAnchorOffsetY = Math.max(scrollOffset, dynamicStartOffset);
            hasBottomNextFeedActivationAnchorOffset = true;
            return false;
        }

        int effectiveActivationStartOffset = Math.max(dynamicStartOffset, bottomNextFeedActivationAnchorOffsetY);
        return scrollOffset - effectiveActivationStartOffset >= bottomNextFeedActivationDistancePx;
    }

    private void configureBottomNextFeedTarget(@NonNull Session target, boolean ready) {
        Feed feed = target.getFeed();
        boolean isFolder = feed == null;
        String title = isFolder ? getBottomNextFolderTitle(target.getFolderName()) : feed.title;
        String targetKey = isFolder ? "folder:" + target.getFolderName() : "feed:" + feed.feedId;

        if (!targetKey.equals(bottomNextFeedLastTargetKey)) {
            bottomNextFeedLastTargetKey = targetKey;
            updateBottomNextFeedTargetIcon(target);
        }

        binding.bottomNextFeedControl.configure(isFolder ? "folder" : "site", title, ready);
    }

    private String getBottomNextFolderTitle(@Nullable String folderName) {
        if (AppConstants.ALL_STORIES_GROUP_KEY.equals(folderName)) {
            return getString(R.string.all_stories_title);
        } else if (AppConstants.ROOT_FOLDER.equals(folderName)) {
            return getString(R.string.top_level);
        } else if (folderName == null || folderName.trim().isEmpty()) {
            return getString(R.string.feed_list);
        }
        return com.newsblur.network.FolderPath.leaf(folderName);
    }

    private void updateBottomNextFeedTargetIcon(@NonNull Session target) {
        Feed feed = target.getFeed();
        if (feed != null) {
            CustomIcon customIcon = BlurDatabaseHelper.getFeedIcon(feed.feedId);
            Bitmap iconBitmap = renderBottomNextFeedIcon(customIcon);
            if (iconBitmap != null) {
                binding.bottomNextFeedControl.setTargetIconBitmap(iconBitmap);
            } else {
                binding.bottomNextFeedControl.loadTargetIcon(iconLoader, feed.faviconUrl, R.drawable.ic_world);
            }
            return;
        }

        String folderName = target.getFolderName();
        if (AppConstants.ALL_STORIES_GROUP_KEY.equals(folderName)) {
            binding.bottomNextFeedControl.setTargetIconResource(R.drawable.ic_all_stories);
            return;
        }

        CustomIcon customIcon = folderName == null ? null : BlurDatabaseHelper.getFolderIcon(folderName);
        Bitmap iconBitmap = renderBottomNextFeedIcon(customIcon);
        if (iconBitmap != null) {
            binding.bottomNextFeedControl.setTargetIconBitmap(iconBitmap);
        } else {
            binding.bottomNextFeedControl.setTargetIconResource(R.drawable.ic_folder_closed);
        }
    }

    @Nullable
    private Bitmap renderBottomNextFeedIcon(@Nullable CustomIcon customIcon) {
        if (customIcon == null) return null;
        int iconSize = UIUtils.dp2px(requireContext(), 22);
        return CustomIconRenderer.renderIcon(requireContext(), customIcon, iconSize);
    }

    private boolean openBottomNextStoryListSession() {
        ItemsList activity = (ItemsList) getActivity();
        if (activity == null) return false;
        boolean opened = activity.openNextStoryListSession();
        if (opened) {
            bottomNextFeedButtonPressActive = false;
            bottomNextFeedReady = false;
            resetBottomNextFeedDragState();
            hideBottomNextFeedControl();
        } else {
            updateBottomNextFeedControl();
        }
        return opened;
    }

    private boolean isTouchInside(@NonNull View view, @NonNull MotionEvent event) {
        return event.getX() >= 0f &&
                event.getX() <= view.getWidth() &&
                event.getY() >= 0f &&
                event.getY() <= view.getHeight();
    }

    private void styleUpgradeBanner() {
        int cardBg, strokeColor, textColor, buttonBg;
        int goldColor = ContextCompat.getColor(requireContext(), R.color.premium_gold);

        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(requireContext());
        boolean isDark = theme == PrefConstants.ThemeValue.DARK || theme == PrefConstants.ThemeValue.BLACK;

        if (theme == PrefConstants.ThemeValue.SEPIA) {
            cardBg = ContextCompat.getColor(requireContext(), R.color.item_background_sepia);
            strokeColor = ContextCompat.getColor(requireContext(), R.color.row_border_sepia);
            textColor = ContextCompat.getColor(requireContext(), R.color.text_sepia);
            buttonBg = goldColor;
        } else if (isDark) {
            cardBg = Color.parseColor("#2C2C2E");
            strokeColor = Color.parseColor("#48484A");
            textColor = ContextCompat.getColor(requireContext(), R.color.gray85);
            buttonBg = goldColor;
        } else {
            cardBg = ContextCompat.getColor(requireContext(), R.color.white);
            strokeColor = ContextCompat.getColor(requireContext(), R.color.gray85);
            textColor = Color.parseColor("#1C1C1E");
            buttonBg = goldColor;
        }

        fleuronBinding.containerSubscribe.setCardBackgroundColor(cardBg);
        fleuronBinding.containerSubscribe.setStrokeColor(strokeColor);
        fleuronBinding.textSubscription.setTextColor(textColor);
        fleuronBinding.imgPremiumIcon.setImageTintList(ColorStateList.valueOf(goldColor));
        fleuronBinding.buttonUpgrade.setBackgroundTintList(ColorStateList.valueOf(buttonBg));
    }

    private void updateUpgradeBannerText() {
        FeedSet fs = getFeedSet();
        int textRes;
        if (fs.isAllNormal()) {
            textRes = R.string.premium_subscribers_allstories;
        } else if (fs.isAllHighlights()) {
            textRes = R.string.premium_subscribers_highlights;
        } else if (fs.isSingleSavedTag()) {
            textRes = R.string.premium_subscribers_saved_tag;
        } else {
            textRes = R.string.premium_subscribers_folder;
        }
        fleuronBinding.textSubscription.setText(textRes);
    }

    public void notifyContentPrefsChanged() {
        adapter.notifyAllItemsChanged();
    }

    public void updateThumbnailStyle() {
        ThumbnailStyle thumbnailStyle = new ReaderAppearance(requireContext()).getTitleThumbnailStyle();
        adapter.setThumbnailStyle(thumbnailStyle);
        adapter.notifyAllItemsChanged();
    }

    public void updateListStyle() {
        if (!isAdded() || binding == null || adapter == null || layoutManager == null) return;
        StoryListStyle listStyle = prefsRepo.getStoryListStyle(getFeedSet());
        activeListStyle = listStyle;
        calcColumnCount(listStyle);
        calcGridSpacing(listStyle);
        applyGridPadding(listStyle);
        layoutManager.setSpanCount(columnCount);
        layoutManager.getSpanSizeLookup().invalidateSpanIndexCache();
        layoutManager.getSpanSizeLookup().invalidateSpanGroupIndexCache();
        adapter.setStyle(listStyle);
        binding.itemgridfragmentGrid.invalidateItemDecorations();
        adapter.notifyAllItemsChanged();
    }

    public void updateSpacingStyle() {
        SpacingStyle spacingStyle = new ReaderAppearance(requireContext()).getTitleSpacingStyle();
        adapter.setSpacingStyle(spacingStyle);
        adapter.notifyAllItemsChanged();
    }

    public void updateTextSize() {
        float textSize = new ReaderAppearance(requireContext()).getTitleTextSize();
        adapter.setTextSize(textSize);
        adapter.notifyAllItemsChanged();
    }

    private int currentGridWidthDp() {
        if (itemGridWidthPx > 0) {
            return Math.round(UIUtils.px2dp(requireContext(), itemGridWidthPx));
        }
        return getResources().getConfiguration().screenWidthDp;
    }

    private void calcColumnCount(StoryListStyle listStyle) {
        int widthDp = currentGridWidthDp();
        if (listStyle.isGrid()) {
            ReaderAppearance appearance = new ReaderAppearance(requireContext());
            StoryGridCardLayout card = StoryGridCardLayout.of(appearance.value("sg_card"));
            columnCount = StoryGridCardLayout.resolveColumns(appearance.value("sg_cols"), widthDp, card, appearance.value("sg_variant"));
        } else if (listStyle.isMagazine()) {
            columnCount = StoryMagazineLayout.SPAN_COUNT;
        } else {
            columnCount = 1;
        }
    }

    private void calcGridSpacing(StoryListStyle listStyle) {
        int widthDp = currentGridWidthDp();
        if (listStyle.isGrid()) {
            ReaderAppearance appearance = new ReaderAppearance(requireContext());
            StoryGridCardLayout card = StoryGridCardLayout.of(appearance.value("sg_card"));
            boolean isPhone = widthDp < StoryGridCardLayout.WIDE_SCREEN_MIN_DP;
            kotlin.Triple<Integer, Integer, Integer> gaps = StoryGridCardLayout.gutterDp(card, appearance.value("sg_spacing"), isPhone);
            horizontalGapPx = UIUtils.dp2px(requireContext(), gaps.getFirst());
            verticalGapPx = UIUtils.dp2px(requireContext(), gaps.getSecond());
            outerPadPx = UIUtils.dp2px(requireContext(), gaps.getThird());
            isFolioGrid = card == StoryGridCardLayout.FOLIO;
            folioRulePaint.setColor(StoryCardPalette.colors(prefsRepo.getResolvedTheme(requireContext())).getRuleStrong());
        } else if (listStyle.isMagazine()) {
            ReaderAppearance appearance = new ReaderAppearance(requireContext());
            StoryMagazineLayout magLayout = StoryMagazineLayout.of(appearance.value("sm_layout"));
            String magVariant = appearance.value("sm_variant");
            activeMagazineLayout = magLayout;
            activeMagazineVariant = magVariant;
            boolean isWide = widthDp >= StoryMagazineLayout.WIDE_SPREAD_MIN_DP;
            kotlin.Triple<Integer, Integer, Integer> gaps = StoryMagazineLayout.gutterDp(magLayout, appearance.value("sm_spacing"), isWide, magVariant);
            horizontalGapPx = UIUtils.dp2px(requireContext(), gaps.getFirst());
            verticalGapPx = UIUtils.dp2px(requireContext(), gaps.getSecond());
            outerPadPx = UIUtils.dp2px(requireContext(), gaps.getThird());
            isFolioGrid = false;
        } else {
            horizontalGapPx = 0;
            verticalGapPx = 0;
            outerPadPx = 0;
            isFolioGrid = false;
        }
    }

    /** Centers Magazine columns on tablets (`sm_width`) and applies clean edge margins for Grid & Magazine. */
    private void applyGridPadding(StoryListStyle listStyle) {
        RecyclerView grid = binding.itemgridfragmentGrid;
        int bottomPad = grid.getPaddingBottom();
        if (listStyle == StoryListStyle.LIST) {
            if (grid.getPaddingStart() != 0 || grid.getPaddingTop() != 0 || grid.getPaddingEnd() != 0) {
                grid.setPaddingRelative(0, 0, 0, bottomPad);
            }
            return;
        }
        grid.setClipToPadding(false);
        grid.setClipChildren(false);
        int sidePad = outerPadPx;
        int topPad = outerPadPx;
        if (listStyle.isMagazine()) {
            ReaderAppearance appearance = new ReaderAppearance(requireContext());
            int maxWidthPx = UIUtils.dp2px(requireContext(), StoryMagazineLayout.maxColumnWidthDp(appearance.value("sm_width")));
            int measuredWidth = itemGridWidthPx > 0 ? itemGridWidthPx : getResources().getDisplayMetrics().widthPixels;
            int centeredPad = Math.max(0, (measuredWidth - maxWidthPx) / 2);
            sidePad = Math.max(outerPadPx, centeredPad);
            topPad = UIUtils.dp2px(requireContext(), currentGridWidthDp() >= StoryMagazineLayout.WIDE_SPREAD_MIN_DP ? 14 : 10);
        }
        if (grid.getPaddingStart() != sidePad || grid.getPaddingTop() != topPad || grid.getPaddingEnd() != sidePad) {
            grid.setPaddingRelative(sidePad, topPad, sidePad, bottomPad);
        }
    }

    private void setupAnimSpeeds() {
        // ItemSetFragment.java keeps rearrangements consistent; ReaderMotion owns new-row entrances.
        // moves are especially jarring, and very rare
        long targetMovDuration = 500L;
        // if there are no stories in the list at all, let the first insert happen very quickly
        if ((adapter == null) || (adapter.getRawStoryCount() < 1)) {
            targetMovDuration = 0L;
        }

        RecyclerView.ItemAnimator anim = binding.itemgridfragmentGrid.getItemAnimator();
        anim.setMoveDuration((anim.getMoveDuration() + targetMovDuration) / 2L);
    }

    private void onScrolled(int dy) {
        // NewStoriesPill.kt makes way for the "N new stories" row, and steps aside once the reader scrolls away.
        updateNewStoriesRowOnScreen();
        if (newStoriesPill != null) newStoriesPill.onListScrolled(dy);
        // the framework likes to trigger this on init before we even known counts, so disregard those
        if (!dataSeenYet) return;

        if (dy < 0) return;

        // StoryViewAdapter.kt commits before RecyclerView lays out the first page. Recheck
        // a short page once its rows are visible, without treating layout as a reader scroll.
        if (dy == 0) {
            if (initialPageMeasured || adapter.isUpdatingStories() || adapter.getRawStoryCount() == 0) return;
            int lastVisible = layoutManager.findLastVisibleItemPosition();
            if (lastVisible == RecyclerView.NO_POSITION) return;
            initialPageMeasured = true;
            if (lastVisible >= adapter.getStoryCount() - 1 && !UIUtils.needsSubscriptionAccess(getFeedSet(), prefsRepo)) {
                ensureSufficientStories();
            }
            return;
        }

        // skip fetching more stories if premium access is required
        if (UIUtils.needsSubscriptionAccess(getFeedSet(), prefsRepo) && adapter.getItemCount() >= 3)
            return;

        ensureSufficientStories();

        // the list can be scrolled past the last item thanks to the offset footer, but don't fling
        // past the last item, which can be confusing to users who don't know about or need the offset
        if (!adapter.isFollowingReadingStory() && (!fullFlingComplete) &&
                (layoutManager.findLastCompletelyVisibleItemPosition() >= adapter.getStoryCount())) {
            binding.itemgridfragmentGrid.stopScroll();
            // but after halting at the end once, do allow scrolling past the bottom
            fullFlingComplete = true;
        }

        // if flinging downwards, pause at the last unread as a convenience
        if (!adapter.isFollowingReadingStory() && (indexOfLastUnread >= 0) &&
                (layoutManager.findLastCompletelyVisibleItemPosition() >= indexOfLastUnread)) {
            // but don't interrupt if already past the last unread
            if (indexOfLastUnread >= layoutManager.findFirstCompletelyVisibleItemPosition()) {
                binding.itemgridfragmentGrid.stopScroll();
            }
            indexOfLastUnread = -1;
        }

        int markStart = layoutManager.getFirstMarkableBeforeScroll();
        if (markStart != RecyclerView.NO_POSITION) {
            int markLimit = firstPositionBelowFold();
            for (int i = markStart; i < markLimit; i++) {
                Story story = adapter.getStory(i);
                if (story != null && !story.read) feedUtils.markStoryAsRead(story, requireContext());
            }
        }
    }

    int firstMarkablePosition() {
        if (!dataSeenYet || adapter == null || !prefsRepo.isMarkReadOnFeedScroll(getFeedSet()) || adapter.isFollowingReadingStory()) {
            return RecyclerView.NO_POSITION;
        }
        // Keep the new-stories jump excluded through its final deceleration after the target comes into view.
        if (scrollingToAddedStory && (layoutManager.isSmoothScrolling() || storyListScrollState == RecyclerView.SCROLL_STATE_SETTLING)) {
            return RecyclerView.NO_POSITION;
        }
        return firstPositionBelowFold();
    }

    private int firstPositionBelowFold() {
        int firstVisible = layoutManager.findFirstVisibleItemPosition();
        if (firstVisible == RecyclerView.NO_POSITION) return RecyclerView.NO_POSITION;
        int storyCount = adapter.getStoryCount();
        boolean halfway = isTopRowHalfwayPastFold(firstVisible, storyCount);
        return AutoMarkReadRangeDecider.findMarkEnd(firstVisible, halfway, storyCount) + 1;
    }

    /**
     * Returns true if the topmost partially-visible story row has its vertical midpoint
     * at or above the top edge of the RecyclerView (the bottom of the feed bar). Used by
     * mark-read-on-scroll so a story flips to read once half of it is obscured by the
     * feed bar, while the other half is still visible for the user to see.
     */
    private boolean isTopRowHalfwayPastFold(int firstVisible, int storyCount) {
        if (firstVisible < 0 || firstVisible >= storyCount) return false;
        View row = layoutManager.findViewByPosition(firstVisible);
        if (row == null) return false;
        int rowHeight = row.getHeight();
        if (rowHeight <= 0) return false;
        int rowMidInList = row.getTop() + rowHeight / 2;
        return rowMidInList <= 0;
    }

    private void ensureSufficientStories() {
        // StoryViewAdapter.kt may have committed an intermediate snapshot while a fresher one is queued.
        if (adapter.isUpdatingStories()) return;
        // don't ask the list for how many rows it actually has - it may still be thawing from the cursor
        int totalCount = adapter.getRawStoryCount();
        int visibleCount = layoutManager.getChildCount();
        int lastVisible = layoutManager.findLastVisibleItemPosition();

        // load an extra page worth of stories past the viewport plus at least two rows to prime the height calc
        int desiredStoryCount = lastVisible + (visibleCount * 2) + (columnCount * 2);
        triggerRefresh(desiredStoryCount, totalCount);
        //com.newsblur.util.Log.d(this, String.format(" total:%d  bound:%d  last%d  desire:%d", totalCount, visibleCount, lastVisible, desiredStoryCount));
    }

    /**
     * if the story list bottom has been reached, add an amount of padding to the footer so that it can still
     * be scrolled until the bottom most story reaches to top, for those who mark-by-scrolling.
     */
    private void calcFleuronPadding() {
        // sanity check that we even have views yet
        if (fleuronResized || fleuronBinding.getRoot().getLayoutParams() == null) return;
        int listHeight = binding.itemgridfragmentGrid.getMeasuredHeight();
        ViewGroup.LayoutParams oldLayout = fleuronBinding.getRoot().getLayoutParams();
        FrameLayout.LayoutParams newLayout = new FrameLayout.LayoutParams(oldLayout);
        int marginPx_4dp = UIUtils.dp2px(requireContext(), 4);
        int fleuronFooterHeightPx = fleuronBinding.getRoot().getMeasuredHeight();
        if (listHeight > 1) {
            newLayout.setMargins(0, marginPx_4dp, 0, listHeight - fleuronFooterHeightPx);
            fleuronResized = true;
        } else {
            int defaultPx_100dp = UIUtils.dp2px(requireContext(), 100);
            newLayout.setMargins(0, marginPx_4dp, 0, defaultPx_100dp);
        }
        fleuronBinding.getRoot().setLayoutParams(newLayout);
    }

    private StoryViewAdapter.OnStoryClickListener getOnStoryClickListener() {
        return (feedSet, storyHash) -> {
            ItemsList activity = ((ItemsList) getActivity());
            if (activity != null) activity.startReadingActivity(feedSet, storyHash);
        };
    }

    private boolean isInteractiveStoryListSwipeEnabled() {
        ItemsList activity = (ItemsList) getActivity();
        // A tablet's root story list swipes the feed list over it instead (FeedListDrawer.kt).
        return activity != null &&
                (!activity.isTaskRoot() || activity.slidesOverFeedDrawer()) &&
                prefsRepo.getLeftToRightGestureAction() == GestureAction.GEST_ACTION_BACK;
    }

    private final class BottomNextFeedButtonTouchListener implements View.OnTouchListener {
        @Override
        public boolean onTouch(View view, MotionEvent event) {
            if (!canShowBottomNextFeedControl(getBottomNextFeedTarget())) return false;

            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    bottomNextFeedButtonPressActive = true;
                    view.setPressed(true);
                    updateBottomNextFeedControl();
                    return true;
                case MotionEvent.ACTION_MOVE:
                    bottomNextFeedButtonPressActive = isTouchInside(view, event);
                    view.setPressed(bottomNextFeedButtonPressActive);
                    updateBottomNextFeedControl();
                    return true;
                case MotionEvent.ACTION_UP:
                    boolean shouldOpen = bottomNextFeedButtonPressActive && isTouchInside(view, event);
                    bottomNextFeedButtonPressActive = false;
                    view.setPressed(false);
                    if (shouldOpen) {
                        view.performClick();
                    } else {
                        updateBottomNextFeedControl();
                    }
                    return true;
                case MotionEvent.ACTION_CANCEL:
                    bottomNextFeedButtonPressActive = false;
                    view.setPressed(false);
                    updateBottomNextFeedControl();
                    return true;
                default:
                    return true;
            }
        }
    }

    private final class StoryListBackTouchListener implements RecyclerView.OnItemTouchListener {
        private final int touchSlopPx = ViewConfiguration.get(requireContext()).getScaledTouchSlop();
        private final int minimumFlingVelocityPx = ViewConfiguration.get(requireContext()).getScaledMinimumFlingVelocity();
        @Nullable
        private VelocityTracker velocityTracker;
        private float downRawX;
        private float downRawY;
        private boolean isDragging;
        private boolean gestureEligible;

        @Override
        public boolean onInterceptTouchEvent(@NonNull RecyclerView recyclerView, @NonNull MotionEvent event) {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    ItemsList storyList = (ItemsList) getActivity();
                    gestureEligible = (storyList != null && (!storyList.isTaskRoot() || storyList.slidesOverFeedDrawer())) &&
                            (isNearStartEdge(recyclerView, event) ||
                             (prefsRepo.isStorySwipesEnabled() && isInteractiveStoryListSwipeEnabled()));

                    isDragging = false;
                    downRawX = event.getRawX();
                    downRawY = event.getRawY();
                    resetVelocityTracker();
                    velocityTracker = VelocityTracker.obtain();
                    trackMovement(event);
                    break;
                case MotionEvent.ACTION_MOVE:
                    if (!gestureEligible) return false;
                    trackMovement(event);
                    // deltaX counts toward the end edge, so the swipe mirrors in right-to-left layouts.
                    float deltaX = towardEnd(event.getRawX() - downRawX);
                    float deltaY = event.getRawY() - downRawY;
                    if (!isDragging && Math.abs(deltaY) > touchSlopPx && Math.abs(deltaY) >= Math.abs(deltaX)) {
                        gestureEligible = false;
                        return false;
                    }
                    if (!isDragging &&
                            deltaX > touchSlopPx &&
                            deltaX > Math.abs(deltaY) * STORY_LIST_BACK_GESTURE_DIRECTION_RATIO) {
                        isDragging = true;
                        ItemsList activity = (ItemsList) getActivity();
                        if (activity != null) {
                            activity.beginInteractiveStoryListSwipe();
                            activity.updateInteractiveStoryListSwipe(deltaX);
                        }
                        recyclerView.requestDisallowInterceptTouchEvent(true);
                        return true;
                    }
                    break;
                case MotionEvent.ACTION_POINTER_DOWN:
                case MotionEvent.ACTION_CANCEL:
                case MotionEvent.ACTION_UP:
                    resetGestureState();
                    break;
                default:
                    break;
            }
            return false;
        }

        @Override
        public void onTouchEvent(@NonNull RecyclerView recyclerView, @NonNull MotionEvent event) {
            if (!isDragging) return;
            trackMovement(event);

            ItemsList activity = (ItemsList) getActivity();
            if (activity == null) {
                resetGestureState();
                return;
            }

            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_MOVE:
                    activity.updateInteractiveStoryListSwipe(towardEnd(event.getRawX() - downRawX));
                    break;
                case MotionEvent.ACTION_UP:
                    float totalDeltaX = Math.max(0f, towardEnd(event.getRawX() - downRawX));
                    float xVelocity = getXVelocity();
                    boolean shouldComplete = totalDeltaX >= recyclerView.getWidth() * STORY_LIST_BACK_GESTURE_TRIGGER_RATIO;
                    if (!shouldComplete && xVelocity > minimumFlingVelocityPx * 4f) {
                        shouldComplete = true;
                    }
                    if (shouldComplete) {
                        activity.completeInteractiveStoryListSwipe();
                    } else {
                        activity.cancelInteractiveStoryListSwipe();
                    }
                    resetGestureState();
                    break;
                case MotionEvent.ACTION_CANCEL:
                    activity.cancelInteractiveStoryListSwipe();
                    resetGestureState();
                    break;
                default:
                    break;
            }
        }

        @Override
        public void onRequestDisallowInterceptTouchEvent(boolean disallowIntercept) {
        }

        private float towardEnd(float physicalDeltaX) {
            return physicalDeltaX * UIUtils.towardEndSign(requireContext());
        }

        // ItemSetFragment.java starts the back swipe from the start edge, the right edge in Arabic and Hebrew.
        private boolean isNearStartEdge(@NonNull RecyclerView recyclerView, @NonNull MotionEvent event) {
            int edge = UIUtils.dp2px(requireContext(), 24);
            return UIUtils.towardEndSign(requireContext()) < 0f ? event.getX() > recyclerView.getWidth() - edge : event.getX() < edge;
        }

        private float getXVelocity() {
            if (velocityTracker == null) return 0f;
            velocityTracker.computeCurrentVelocity(1000);
            return towardEnd(velocityTracker.getXVelocity());
        }

        private void trackMovement(@NonNull MotionEvent event) {
            if (velocityTracker == null) return;
            MotionEvent screenEvent = MotionEvent.obtain(event);
            screenEvent.offsetLocation(event.getRawX() - event.getX(), event.getRawY() - event.getY());
            velocityTracker.addMovement(screenEvent);
            screenEvent.recycle();
        }

        private void resetGestureState() {
            isDragging = false;
            gestureEligible = false;
            resetVelocityTracker();
        }

        private void resetVelocityTracker() {
            if (velocityTracker != null) {
                velocityTracker.recycle();
                velocityTracker = null;
            }
        }
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle savedInstanceState) {
        super.onSaveInstanceState(savedInstanceState);
        savedInstanceState.putParcelable(BUNDLE_GRIDSTATE, binding.itemgridfragmentGrid.getLayoutManager().onSaveInstanceState());
    }

}
