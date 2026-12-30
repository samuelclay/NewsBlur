package com.newsblur.activity;

import static com.newsblur.service.NbSyncManager.UPDATE_DB_READY;
import static com.newsblur.service.NbSyncManager.UPDATE_METADATA;
import static com.newsblur.service.NbSyncManager.UPDATE_REBUILD;
import static com.newsblur.service.NbSyncManager.UPDATE_STATUS;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Bundle;
import android.os.Trace;
import android.view.KeyEvent;
import android.view.View;
import android.view.animation.AccelerateInterpolator;
import android.view.animation.DecelerateInterpolator;
import android.widget.AbsListView;

import androidx.annotation.NonNull;
import androidx.annotation.StringRes;
import androidx.fragment.app.FragmentManager;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.newsblur.R;
import com.newsblur.databinding.ActivityMainBinding;
import com.newsblur.delegate.MainContextMenuDelegate;
import com.newsblur.delegate.MainContextMenuDelegateImpl;
import com.newsblur.delegate.ReaderStyleButton;
import com.newsblur.fragment.AddFeedFragment;
import com.newsblur.fragment.FeedSelectorFragment;
import com.newsblur.fragment.FeedsShortcutFragment;
import com.newsblur.fragment.FolderListFragment;
import com.newsblur.keyboard.KeyboardEvent;
import com.newsblur.keyboard.KeyboardListener;
import com.newsblur.keyboard.KeyboardManager;
import com.newsblur.service.BootReceiver;
import com.newsblur.util.AppConstants;
import com.newsblur.util.EdgeToEdgeUtil;
import com.newsblur.util.FeedSet;
import com.newsblur.util.FeedUtils;
import com.newsblur.util.LastStoryList;
import com.newsblur.util.ReaderAppearance;
import com.newsblur.util.ReaderAppearanceArea;
import com.newsblur.util.ShortcutUtils;
import com.newsblur.util.StateFilter;
import com.newsblur.util.StorySplitView;
import com.newsblur.util.UIUtils;
import com.newsblur.view.ReaderToastCardView;
import com.newsblur.view.StateToggleButton.StateChangedListener;

import java.lang.ref.WeakReference;
import java.text.NumberFormat;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.inject.Inject;

import dagger.hilt.android.AndroidEntryPoint;

@AndroidEntryPoint
public class Main extends NbActivity implements StateChangedListener, SwipeRefreshLayout.OnRefreshListener, AbsListView.OnScrollListener, KeyboardListener {
    private static final long SYNC_STATUS_ANIMATION_DURATION_MS = 500L;
    private static final long SYNC_STATUS_DONE_DURATION_MS = 5000L;
    private static final long SYNC_STATUS_SETTLE_DURATION_MS = 300L;
    private static final DecelerateInterpolator SYNC_STATUS_SHOW_INTERPOLATOR = new DecelerateInterpolator();
    private static final AccelerateInterpolator SYNC_STATUS_HIDE_INTERPOLATOR = new AccelerateInterpolator();
    // Main.java's bottom toolbar hugs its contents on screens at least this wide (tablets).
    private static final int COMPACT_TOOLBAR_MIN_WIDTH_DP = 600;
    private static WeakReference<Main> visibleMainRef = new WeakReference<>(null);

    private enum SyncStatusAccessory {
        NONE,
        SPINNER,
        DONE,
    }

    @Inject
    FeedUtils feedUtils;

    public static final String EXTRA_FORCE_SHOW_FEED_ID = "force_show_feed_id";

    private FolderListFragment folderFeedList;
    private FeedSelectorFragment feedSelectorFragment;
    private boolean wasSwipeEnabled = false;
    private ActivityMainBinding binding;
    private int listenMiniPlayerInset = 0;
    private MainContextMenuDelegate contextMenuDelegate;
    private KeyboardManager keyboardManager;
    private final NumberFormat unreadCountFormatter = NumberFormat.getIntegerInstance();
    private boolean hasSeenActiveSyncStatus = false;
    private boolean isShowingDoneSyncStatus = false;
    @Inject com.newsblur.onboarding.SetupQueue setupQueue;
    @Inject com.newsblur.organize.ai.ReorganizeApi reorganizeApi;

    private boolean isShowingLoadingSyncPlaceholder = true;
    private Runnable hideSyncStatusRunnable;
    private Runnable completeSyncStatusRunnable;
    private boolean isHidingSyncStatus = false;
    private long syncStatusMotionGeneration = 0;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        Trace.beginSection("MainOnCreate");

        super.onCreate(savedInstanceState);
        // On tablets the feed list slides over the last story list instead of filling the screen
        // (FeedListDrawer.kt), so Main.java hands off to that story list and steps aside. Only a
        // fresh launch does: a Main recreated under an open story list and reader (a foldable
        // unfolding, a window widening) stays the feed list rather than clearing what's being read,
        // and one already finishing (NbActivity.kt found no login) leaves the login screen alone.
        if (!isFinishing() && savedInstanceState == null && !isFeedDrawer() && StorySplitView.usesTabletNavigation(this)) {
            openStoryListUnderFeedDrawer();
            Trace.endSection();
            return;
        }
        visibleMainRef = new WeakReference<>(this);
        getWindow().setBackgroundDrawableResource(android.R.color.transparent);
        binding = ActivityMainBinding.inflate(getLayoutInflater());
        contextMenuDelegate = new MainContextMenuDelegateImpl(this, prefsRepo);
        keyboardManager = new KeyboardManager();
        EdgeToEdgeUtil.applyView(this, binding);

        // Show a placeholder sync status while the service warms up.
        binding.mainSyncStatusText.setText(R.string.loading);
        binding.mainSyncStatusSpinner.setVisibility(View.VISIBLE);
        binding.mainSyncStatusDoneIcon.setVisibility(View.GONE);
        updateSyncStatusIndicatorBackground(SyncStatusAccessory.SPINNER);
        binding.mainSyncStatusContainer.setAlpha(1f);
        binding.mainSyncStatusContainer.setTranslationX(0f);
        binding.mainSyncStatusContainer.setVisibility(View.VISIBLE);

        binding.content.setColorSchemeResources(R.color.refresh_1, R.color.refresh_2, R.color.refresh_3, R.color.refresh_4);
        binding.content.setProgressBackgroundColorSchemeColor(
                UIUtils.getThemedColor(this, R.attr.actionbarBackground, android.R.attr.background)
        );
        binding.content.setOnRefreshListener(this);

        FragmentManager fragmentManager = getSupportFragmentManager();
        folderFeedList = (FolderListFragment) fragmentManager.findFragmentByTag("folderFeedListFragment");
        feedSelectorFragment = ((FeedSelectorFragment) fragmentManager.findFragmentByTag("feedIntelligenceSelector"));
        feedSelectorFragment.applyTheme(prefsRepo.getResolvedTheme(this));
        feedSelectorFragment.setState(folderFeedList.currentState);

        // make sure the interval sync is scheduled, since we are the root Activity
        BootReceiver.scheduleSyncService(this);
        // PushMessaging.kt keeps the server's push token for this device current.
        com.newsblur.push.PushMessaging.sync(this);

        setUserImageAndName();

        feedUtils.currentFolderName = null;

        binding.mainMenuButton.setOnClickListener(v -> onClickMenuButton());
        // Main.java: the top bar's Style button restyles the feed list; the menu's Style row does the same.
        ReaderStyleButton.bind(binding.mainStyleButton, this, ReaderAppearanceArea.FEEDS);
        binding.mainAddButton.setOnClickListener(v -> onClickAddButton());
        binding.mainUserImage.setOnClickListener(v -> onClickUserButton());
        binding.bottomToolbar.setBackground(com.newsblur.view.FloatingToolbarSurface.background(this, prefsRepo.getResolvedTheme(this)));
        fitBottomToolbarToContentOnTablets();
        binding.bottomToolbar.bringToFront();
        binding.bottomToolbar.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> applyFeedListBottomInset());

        // Check whether it's a shortcut intent
        String shortcutExtra = getIntent().getStringExtra(ShortcutUtils.SHORTCUT_EXTRA);
        if (shortcutExtra != null && shortcutExtra.startsWith(ShortcutUtils.SHORTCUT_ALL_STORIES)) {
            boolean isAllStoriesSearch = shortcutExtra.equals(ShortcutUtils.SHORTCUT_ALL_STORIES_SEARCH);
            openAllStories(isAllStoriesSearch);
        }

        Trace.endSection();
        reportFullyDrawn();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
    }

    @Override
    protected void onResume() {
        try {
            // due to weird backstack operations coming from notified reading activities,
            // sometimes we fail to reload. do everything in our power to log
            super.onResume();
        } catch (Exception e) {
            com.newsblur.util.Log.e(getClass().getName(), "error resuming Main", e);
            finish();
        }
        visibleMainRef = new WeakReference<>(this);
        // Main.java: an invite to a team opened while signed out opens now that an account's feed list shows
        // (team/TeamJoinActivity.kt).
        com.newsblur.team.TeamJoinActivity.openWaiting(this, prefsRepo);

        String forceShowFeedId = getIntent().getStringExtra(EXTRA_FORCE_SHOW_FEED_ID);
        if (forceShowFeedId != null) {
            folderFeedList.forceShowFeed(forceShowFeedId);
        }

        // triggerSync() might not actually do enough to push a UI update if background sync has been
        // behaving itself. because the system will re-use the activity, at least one update on resume
        // will be required, however inefficient
        folderFeedList.hasUpdated();

        // As the tablet slide-over (FeedListDrawer.kt), the story list beneath still owns the reading session.
        if (!isFeedDrawer()) {
            syncServiceState.resetReadingSession(dbHelper); // TODO suspend
            ReaderAppearance.setActiveScope(null);
        }
        syncServiceState.flushRecounts();

        updateStatusIndicators();
        folderFeedList.pushUnreadCounts();
        folderFeedList.checkOpenFolderPreferences();
        keyboardManager.addListener(this);
        triggerSync();
    }

    @Override
    protected void onPause() {
        keyboardManager.removeListener();
        // Main.java can stay visible behind a tablet pane while paused; its sync phase still owns the banner.
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        cancelPendingSyncStatusHide();
        cancelPendingSyncStatusCompletion();
        syncStatusMotionGeneration++;
        if (binding != null) binding.mainSyncStatusContainer.animate().withEndAction(null).cancel();
        if (visibleMainRef.get() == this) {
            visibleMainRef.clear();
        }
        super.onDestroy();
    }

    // Main.java's floating toolbar spans a phone's width, but on a tablet that stretches the add
    // button, filter, and settings button across the screen, so there it hugs its contents, centered.
    // Main.java keeps the last feeds scrollable above the floating toolbar and Listen's mini player.
    private void applyFeedListBottomInset() {
        View list = findViewById(R.id.folderfeed_list);
        if (list == null || binding == null) return;
        int inset = binding.getRoot().getHeight() - binding.bottomToolbar.getTop() + UIUtils.dp2px(this, 8) + listenMiniPlayerInset;
        if (list.getPaddingBottom() != inset) list.setPaddingRelative(list.getPaddingStart(), list.getPaddingTop(), list.getPaddingEnd(), inset);
        if (list instanceof android.view.ViewGroup) ((android.view.ViewGroup) list).setClipToPadding(false);
    }

    @Override
    protected boolean showsListenMiniPlayer() {
        return true;
    }

    @Override
    protected View listenMiniPlayerAnchor() {
        return binding != null ? binding.bottomToolbar : null;
    }

    @Override
    protected boolean showsListenMiniPlayerInThisPane() {
        // Main.java leaves the mini player to the story titles or reader beside it in a tablet split.
        return !StorySplitView.isInSplit(this);
    }

    @Override
    protected void onListenMiniPlayerInsetChanged(int insetPx) {
        listenMiniPlayerInset = insetPx;
        applyFeedListBottomInset();
    }

    private void fitBottomToolbarToContentOnTablets() {
        if (getResources().getConfiguration().smallestScreenWidthDp < COMPACT_TOOLBAR_MIN_WIDTH_DP) return;
        android.view.ViewGroup.LayoutParams toolbarParams = binding.bottomToolbar.getLayoutParams();
        toolbarParams.width = android.view.ViewGroup.LayoutParams.WRAP_CONTENT;
        binding.bottomToolbar.setLayoutParams(toolbarParams);
        View selector = feedSelectorFragment.getView();
        if (selector != null && selector.getLayoutParams() instanceof android.widget.LinearLayout.LayoutParams) {
            android.widget.LinearLayout.LayoutParams selectorParams = (android.widget.LinearLayout.LayoutParams) selector.getLayoutParams();
            selectorParams.width = android.view.ViewGroup.LayoutParams.WRAP_CONTENT;
            selectorParams.weight = 0f;
            selectorParams.setMarginStart(UIUtils.dp2px(this, 12));
            selectorParams.setMarginEnd(UIUtils.dp2px(this, 12));
            selector.setLayoutParams(selectorParams);
        }
    }

    // FeedListDrawer.kt runs Main.java as a slide-over panel on top of a tablet's story list and reader.
    protected boolean isFeedDrawer() {
        return false;
    }

    // Opens the last story list as the root of a fresh task, with the feed list slid over it, or
    // All Site Stories directly from the launcher shortcut.
    private void openStoryListUnderFeedDrawer() {
        BootReceiver.scheduleSyncService(this);
        Intent storyList;
        String shortcutExtra = getIntent().getStringExtra(ShortcutUtils.SHORTCUT_EXTRA);
        if (shortcutExtra != null && shortcutExtra.startsWith(ShortcutUtils.SHORTCUT_ALL_STORIES)) {
            storyList = new Intent(this, AllStoriesItemsList.class);
            storyList.putExtra(ItemsList.EXTRA_FEED_SET, FeedSet.allFeeds());
            storyList.putExtra(ItemsList.EXTRA_VISIBLE_SEARCH, shortcutExtra.equals(ShortcutUtils.SHORTCUT_ALL_STORIES_SEARCH));
        } else {
            storyList = LastStoryList.intent(this, dbHelper);
            storyList.putExtra(ItemsList.EXTRA_OPEN_FEED_DRAWER, true);
            // Hidden under the slide-over, the last story list loads nothing until the feed list
            // closes without a pick; a pick switches it to that feed instead (FeedListDrawer.kt).
            storyList.putExtra(ItemsList.EXTRA_DEFER_STORIES, true);
            // A feed just added (AddFeedFragment.kt) stays visible in the slide-over's feed list.
            storyList.putExtra(EXTRA_FORCE_SHOW_FEED_ID, getIntent().getStringExtra(EXTRA_FORCE_SHOW_FEED_ID));
        }
        storyList.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(storyList);
        finish();
    }

    public static Bitmap createVisibleFeedListSnapshot() {
        Main main = visibleMainRef.get();
        if (main == null || main.isDestroyed()) {
            return null;
        }

        View decorView = main.getWindow().getDecorView();
        int width = decorView.getWidth();
        int height = decorView.getHeight();
        if (width <= 0 || height <= 0) {
            return null;
        }

        try {
            Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
            Canvas canvas = new Canvas(bitmap);
            decorView.draw(canvas);
            return bitmap;
        } catch (RuntimeException e) {
            com.newsblur.util.Log.e(Main.class.getName(), "Unable to snapshot feed list", e);
            return null;
        }
    }

    @Override
    public void changedState(StateFilter state) {
        StateFilter previousState = folderFeedList.currentState;
        if (!((state == StateFilter.ALL) ||
                (state == StateFilter.SOME) ||
                (state == StateFilter.BEST))) {
            folderFeedList.setSearchQuery(null);
        }

        folderFeedList.changeState(state);
        if (state != null && previousState != null && previousState != state && feedSelectorFragment != null) {
            presentFilterSwitchCallout(state, previousState);
        }
    }

    private void presentFilterSwitchCallout(StateFilter state, StateFilter previousState) {
        // Main.java announces filter switches with FilterSwitchCalloutView.kt (Liquid Ink Stamp + live count chip).
        String title;
        String countText = null;
        if (state == StateFilter.ALL) {
            title = getString(R.string.all_stories_title);
            int sites = folderFeedList.getTotalActiveFeedCount();
            if (sites >= 0) {
                countText = getResources().getQuantityString(
                        R.plurals.filter_site_count, sites, unreadCountFormatter.format(sites));
            }
        } else if (state == StateFilter.BEST) {
            title = getString(R.string.focus_stories_title);
            int focus = folderFeedList.getTotalFocusCount();
            if (focus >= 0) countText = unreadCountFormatter.format(focus);
        } else if (state == StateFilter.SAVED) {
            title = getString(R.string.saved_stories_title);
            int saved = folderFeedList.getSavedStoriesTotalCount();
            if (saved >= 0) countText = unreadCountFormatter.format(saved);
        } else {
            title = getString(R.string.unread_stories_title);
            int unread = folderFeedList.getTotalUnreadCount();
            if (unread >= 0) countText = unreadCountFormatter.format(unread);
        }
        com.newsblur.view.FilterSwitchCalloutView.present(
                this,
                state,
                previousState,
                title,
                countText,
                prefsRepo.getResolvedTheme(this),
                feedSelectorFragment.getAnchorView(state)
        );
    }

    @Override
    protected boolean shouldObserveSyncStatusWhileStarted() {
        return true;
    }

    @Override
    protected void handleVisibleSyncStatus() {
        // Main.java keeps the tablet's visible sidebar banner current without reloading its reading session.
        if (binding != null) updateStatusIndicators();
    }

    @Override
    public void handleUpdate(int updateType) {
        if ((updateType & UPDATE_REBUILD) != 0) {
            folderFeedList.reset();
        }
        if ((updateType & UPDATE_DB_READY) != 0) {
            folderFeedList.loadData();
        }
        if ((updateType & UPDATE_STATUS) != 0) {
            updateStatusIndicators();
        }
        if ((updateType & UPDATE_METADATA) != 0) {
            setupQueue.metadataRefreshed();
            folderFeedList.hasUpdated();
        }
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (KeyboardManager.hasHardwareKeyboard(this)) {
            boolean isKnownKeyCode = keyboardManager.isKnownKeyCode(keyCode);
            if (isKnownKeyCode) return true;
            else return super.onKeyDown(keyCode, event);
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    public boolean onKeyUp(int keyCode, KeyEvent event) {
        if (KeyboardManager.hasHardwareKeyboard(this)) {
            boolean handledKeyCode = keyboardManager.onKeyUp(keyCode, event);
            if (handledKeyCode) return true;
            else return super.onKeyUp(keyCode, event);
        }
        return super.onKeyUp(keyCode, event);
    }

    private void setUserImageAndName() {
        ExecutorService executor = Executors.newSingleThreadExecutor();
        executor.execute(() -> {
            Bitmap rawImage = prefsRepo.getUserImage(this);
            final Bitmap roundedImage = (rawImage != null)
                    ? UIUtils.clipAndRound(rawImage, true, false)
                    : null;

            String username = prefsRepo.getUserName();

            runOnUiThread(() -> {
                if (roundedImage != null) {
                    binding.mainUserImage.setImageBitmap(roundedImage);
                }
                binding.mainUserName.setText(username);
            });
        });
    }

    public void updateUnreadCounts(int neutCount, int posiCount) {
        binding.mainUnreadCountNeutText.setText(unreadCountFormatter.format(neutCount));
        binding.mainUnreadCountPosiText.setText(unreadCountFormatter.format(posiCount));
    }

    /**
     * A callback for the feed list fragment so it can tell us how many feeds (not folders)
     * are being displayed based on mode, etc.  This lets us adjust our wrapper UI without
     * having to expensively recalculate those totals from the DB.
     */
    public void updateFeedCount(int feedCount) {
        setupQueue.feedListRendered();
        // LanguageChooserDialog.kt asks once which language to use, after a feed list has loaded.
        if (folderFeedList.firstCursorSeenYet) com.newsblur.compose.LanguageChooserGate.feedListLoaded(this);
        // DeviceNotifications.kt asks once to turn notifications on when feeds were set to notify Android elsewhere.
        if (folderFeedList.firstCursorSeenYet) com.newsblur.util.DeviceNotifications.feedListLoaded(this);
        // OrganizePrompt.kt invites a reader to have their sites organized, when the server says it is due.
        if (folderFeedList.firstCursorSeenYet) com.newsblur.organize.OrganizePromptGate.feedListLoaded(this, reorganizeApi, setupQueue.isPending());
        if (folderFeedList.firstCursorSeenYet && isShowingLoadingSyncPlaceholder && !syncServiceState.isSyncRunning()) {
            updateStatusIndicators();
        }

        if (feedCount < 1) {
            if (setupQueue.isPending() || syncServiceState.isFeedCountSyncRunning() || (!folderFeedList.firstCursorSeenYet)) {
                binding.emptyViewImage.setVisibility(View.INVISIBLE);
                binding.emptyViewText.setVisibility(View.INVISIBLE);
            } else {
                binding.emptyViewImage.setVisibility(View.VISIBLE);
                if (folderFeedList.currentState == StateFilter.BEST) {
                    binding.emptyViewText.setText(R.string.empty_list_view_no_focus_stories);
                } else if (folderFeedList.currentState == StateFilter.SAVED) {
                    binding.emptyViewText.setText(R.string.empty_list_view_no_saved_stories);
                } else {
                    binding.emptyViewText.setText(R.string.empty_list_view_no_unread_stories);
                }
                binding.emptyViewText.setVisibility(View.VISIBLE);
            }
        } else {
            binding.emptyViewImage.setVisibility(View.INVISIBLE);
            binding.emptyViewText.setVisibility(View.INVISIBLE);
        }
    }

    @Override protected boolean isThemeTransitionReady() {
        return folderFeedList != null && folderFeedList.firstCursorSeenYet;
    }

    // Main.java lets two fingers switch the theme over the feed list, as iOS does (ThemeSwipeGesture.kt).
    @Override protected boolean hostsThemeSwipe() {
        return true;
    }

    private boolean motionRefreshRequested = false;
    private boolean motionRefreshStarted = false;

    private void updateStatusIndicators() {
        String rawSyncStatus = syncServiceState.getSyncStatusMessage(this, false);
        // Main.java leaves story fetching to ItemsList.java. Page/prefetch jobs neither replace
        // an active feed-list message nor restart its completed pill's existing hold timer.
        if (!isOfflineSyncStatus(rawSyncStatus) && syncServiceState.isStoryContentSyncRunning() && !setupQueue.isPending()) {
            cancelPendingSyncStatusCompletion();
            binding.content.setRefreshing(false);
            return;
        }
        // Main.java bridges status-message gaps while the feed/count worker is still active.
        if (rawSyncStatus == null && syncServiceState.isSyncRunning()) rawSyncStatus = getString(R.string.loading);
        if (setupQueue.isPending() && !isOfflineSyncStatus(rawSyncStatus)) rawSyncStatus = getString(R.string.loading);
        boolean isOfflineSyncStatus = isOfflineSyncStatus(rawSyncStatus);
        boolean isShowingActiveSyncPill = rawSyncStatus != null && !isOfflineSyncStatus;
        boolean syncRunning = syncServiceState.isFeedFolderSyncRunning();
        if (motionRefreshRequested && syncRunning) motionRefreshStarted = true;
        if (motionRefreshStarted && !syncRunning) {
            motionRefreshRequested = false;
            motionRefreshStarted = false;
            if (!isOfflineSyncStatus) com.newsblur.view.ReaderMotion.refreshFinished(binding.content);
        }
        binding.content.setRefreshing(syncRunning && !isShowingActiveSyncPill);

        String displayedSyncStatus = rawSyncStatus;
        if (displayedSyncStatus != null) {
            cancelPendingSyncStatusCompletion();
            if (AppConstants.VERBOSE_LOG) {
                displayedSyncStatus = displayedSyncStatus + UIUtils.getMemoryUsageDebug(this);
            }
            isShowingLoadingSyncPlaceholder = false;
            isShowingDoneSyncStatus = false;
            if (isOfflineSyncStatus) {
                hasSeenActiveSyncStatus = false;
                showSyncStatusIndicator(displayedSyncStatus, SyncStatusAccessory.NONE);
            } else {
                hasSeenActiveSyncStatus = true;
                showSyncStatusIndicator(displayedSyncStatus, SyncStatusAccessory.SPINNER);
            }
            return;
        }

        // FolderListFragment.java may still be reading cached feeds before the service reports any status.
        if (!folderFeedList.firstCursorSeenYet) {
            cancelPendingSyncStatusCompletion();
            isShowingLoadingSyncPlaceholder = true;
            showSyncStatusIndicator(getString(R.string.loading), SyncStatusAccessory.SPINNER);
            return;
        }

        if (hasSeenActiveSyncStatus) {
            scheduleSyncStatusCompletion();
        } else if (isShowingLoadingSyncPlaceholder) {
            isShowingLoadingSyncPlaceholder = false;
            hideSyncStatusIndicator(false);
        } else if (!isShowingDoneSyncStatus) {
            hideSyncStatusIndicator(false);
        }
    }

    private boolean isOfflineSyncStatus(String syncStatus) {
        return getString(R.string.sync_status_offline).equals(syncStatus);
    }

    private void showSyncStatusIndicator(String syncStatus, SyncStatusAccessory accessory) {
        cancelPendingSyncStatusHide();
        isShowingDoneSyncStatus = accessory == SyncStatusAccessory.DONE;

        binding.mainSyncStatusText.setText(syncStatus);
        binding.mainSyncStatusSpinner.setVisibility(accessory == SyncStatusAccessory.SPINNER ? View.VISIBLE : View.GONE);
        binding.mainSyncStatusDoneIcon.setVisibility(accessory == SyncStatusAccessory.DONE ? View.VISIBLE : View.GONE);
        updateSyncStatusIndicatorBackground(accessory);

        View container = binding.mainSyncStatusContainer;
        // Main.java updates an active banner in place, including while its first entrance is running.
        if (container.getVisibility() == View.VISIBLE && !isHidingSyncStatus) return;
        boolean wasHidden = container.getVisibility() != View.VISIBLE;
        isHidingSyncStatus = false;
        long generation = ++syncStatusMotionGeneration;
        container.animate().withEndAction(null).cancel();
        if (wasHidden) {
            container.setTranslationX(getShownSyncStatusStartTranslation());
            container.setAlpha(0f);
            container.setVisibility(View.VISIBLE);
        }
        container.post(() -> {
            if (generation != syncStatusMotionGeneration) return;
            container.animate()
                .translationX(0f)
                .alpha(1f)
                .setInterpolator(SYNC_STATUS_SHOW_INTERPOLATOR)
                .setDuration(SYNC_STATUS_ANIMATION_DURATION_MS)
                .start();
        });
    }

    private void updateSyncStatusIndicatorBackground(SyncStatusAccessory accessory) {
        // Main.java styles the feed-list sync badge as a compact 6F Top Band-Strip card across all 4 themes.
        com.newsblur.util.PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(this);
        boolean isNight = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) ==
                Configuration.UI_MODE_NIGHT_YES;
        ReaderToastCardView.Palette palette = ReaderToastCardView.paletteFor(theme, isNight);
        int bandColor;
        if (accessory == SyncStatusAccessory.DONE) {
            bandColor = ReaderToastCardView.COLOR_SUCCESS_GREEN;
        } else if (accessory == SyncStatusAccessory.NONE) {
            bandColor = ReaderToastCardView.COLOR_ERROR_CRIMSON;
        } else {
            bandColor = ReaderToastCardView.COLOR_SUNRISE_GOLD;
        }
        int fgAccent = ReaderToastCardView.foregroundAccent(bandColor, palette.isDark());
        binding.mainSyncStatusContainer.setBackground(
                ReaderToastCardView.buildCompactBandBackground(this, theme, bandColor, 9f, 2.5f)
        );
        binding.mainSyncStatusText.setTextColor(palette.getTitleColor());
        binding.mainSyncStatusSpinner.setIndicatorColor(fgAccent);
        binding.mainSyncStatusDoneIcon.setImageTintList(ColorStateList.valueOf(fgAccent));
    }

    private void hideSyncStatusIndicator(boolean animated) {
        cancelPendingSyncStatusHide();

        View container = binding.mainSyncStatusContainer;
        if (container.getVisibility() != View.VISIBLE || isHidingSyncStatus) {
            return;
        }
        long generation = ++syncStatusMotionGeneration;
        container.animate().withEndAction(null).cancel();

        if (!animated) {
            container.setVisibility(View.GONE);
            container.setTranslationX(0f);
            container.setAlpha(1f);
            return;
        }

        isHidingSyncStatus = true;
        container.post(() -> {
            if (generation != syncStatusMotionGeneration) return;
            container.animate()
                .translationX(getHiddenSyncStatusTranslation())
                .alpha(0f)
                .setInterpolator(SYNC_STATUS_HIDE_INTERPOLATOR)
                .setDuration(SYNC_STATUS_ANIMATION_DURATION_MS)
                .withEndAction(() -> {
                    if (generation != syncStatusMotionGeneration) return;
                    isHidingSyncStatus = false;
                    container.setVisibility(View.GONE);
                    container.setTranslationX(0f);
                    container.setAlpha(1f);
                })
                .start();
        });
    }

    // Main.java slides the sync pill past the end edge, which is the left edge in right-to-left layouts.
    // The Style and fullscreen buttons sit between the pill and that edge, so the pill travels past them too.
    private float getHiddenSyncStatusTranslation() {
        int buttons = binding.mainStyleButton.getWidth();
        if (binding.mainFullscreenButton.getVisibility() == View.VISIBLE) buttons += binding.mainFullscreenButton.getWidth();
        return (binding.mainSyncStatusContainer.getWidth() + buttons + UIUtils.dp2px(this, 12)) * UIUtils.towardEndSign(this);
    }

    private float getShownSyncStatusStartTranslation() {
        return getHiddenSyncStatusTranslation();
    }

    private void scheduleDoneSyncStatusHide() {
        cancelPendingSyncStatusHide();
        hideSyncStatusRunnable = new Runnable() {
            @Override public void run() {
                if (hideSyncStatusRunnable != this || !isShowingDoneSyncStatus) return;
                hideSyncStatusRunnable = null;
                isShowingDoneSyncStatus = false;
                hideSyncStatusIndicator(true);
            }
        };
        binding.mainSyncStatusContainer.postDelayed(hideSyncStatusRunnable, SYNC_STATUS_DONE_DURATION_MS);
    }

    private void scheduleSyncStatusCompletion() {
        if (completeSyncStatusRunnable != null) return;
        // Main.java waits through brief service-phase gaps before announcing completion.
        completeSyncStatusRunnable = new Runnable() {
            @Override public void run() {
                if (completeSyncStatusRunnable != this) return;
                completeSyncStatusRunnable = null;
                if (syncServiceState.getSyncStatusMessage(Main.this, false) != null ||
                        syncServiceState.isSyncRunning() || setupQueue.isPending()) {
                    updateStatusIndicators();
                    return;
                }
                hasSeenActiveSyncStatus = false;
                isShowingLoadingSyncPlaceholder = false;
                showSyncStatusIndicator(getString(R.string.sync_status_done), SyncStatusAccessory.DONE);
                scheduleDoneSyncStatusHide();
            }
        };
        binding.mainSyncStatusContainer.postDelayed(completeSyncStatusRunnable, SYNC_STATUS_SETTLE_DURATION_MS);
    }

    private void cancelPendingSyncStatusCompletion() {
        if (binding != null && completeSyncStatusRunnable != null) {
            binding.mainSyncStatusContainer.removeCallbacks(completeSyncStatusRunnable);
        }
        completeSyncStatusRunnable = null;
    }

    private void cancelPendingSyncStatusHide() {
        if (binding != null && hideSyncStatusRunnable != null) {
            binding.mainSyncStatusContainer.removeCallbacks(hideSyncStatusRunnable);
        }
        hideSyncStatusRunnable = null;
    }

    @Override
    public void onRefresh() {
        motionRefreshRequested = true;
        syncServiceState.forceFeedsFolders();
        triggerSync();
        folderFeedList.clearRecents();
    }

    private void onClickMenuButton() {
        contextMenuDelegate.onMenuClick(binding.mainMenuButton, folderFeedList);
    }

    private void onClickAddButton() {
        if (getSupportFragmentManager().findFragmentByTag("add_site") == null) {
            AddFeedFragment.newInstance().show(getSupportFragmentManager(), "add_site");
        }
    }

    private void onClickUserButton() {
        Intent i = new Intent(this, Profile.class);
        startActivity(i);
    }

    @Override
    public void onScrollStateChanged(AbsListView absListView, int i) {
        // not required
    }

    @Override
    public void onScroll(AbsListView view, int firstVisibleItem, int visibleItemCount, int totalItemCount) {
        if (binding != null) {
            boolean enable = (firstVisibleItem == 0);
            if (wasSwipeEnabled != enable) {
                binding.content.setEnabled(enable);
                wasSwipeEnabled = enable;
            }
        }
    }

    private void openAllStories(boolean isAllStoriesSearch) {
        Intent intent = new Intent(this, AllStoriesItemsList.class);
        intent.putExtra(ItemsList.EXTRA_FEED_SET, FeedSet.allFeeds());
        intent.putExtra(ItemsList.EXTRA_VISIBLE_SEARCH, isAllStoriesSearch);
        startActivity(intent);
    }

    private void switchViewStateLeft() {
        StateFilter currentState = folderFeedList.currentState;
        if (currentState.equals(StateFilter.SAVED)) {
            setAndNotifySelectorState(StateFilter.BEST, R.string.focused_stories);
        } else if (currentState.equals(StateFilter.BEST)) {
            setAndNotifySelectorState(StateFilter.SOME, R.string.unread_stories);
        } else if (currentState.equals(StateFilter.SOME)) {
            setAndNotifySelectorState(StateFilter.ALL, R.string.all_stories);
        }
    }

    private void switchViewStateRight() {
        StateFilter currentState = folderFeedList.currentState;
        if (currentState.equals(StateFilter.ALL)) {
            setAndNotifySelectorState(StateFilter.SOME, R.string.unread_stories);
        } else if (currentState.equals(StateFilter.SOME)) {
            setAndNotifySelectorState(StateFilter.BEST, R.string.focused_stories);
        } else if (currentState.equals(StateFilter.BEST)) {
            setAndNotifySelectorState(StateFilter.SAVED, R.string.saved_stories);
        }
    }

    private void setAndNotifySelectorState(StateFilter state, @StringRes int notifyMsgRes) {
        // Main.java lets changedState show FilterSwitchCalloutView instead of a redundant Snackbar.
        feedSelectorFragment.setState(state);
    }

    private void showFeedShortcuts() {
        FeedsShortcutFragment newFragment = new FeedsShortcutFragment();
        newFragment.show(getSupportFragmentManager(), FeedsShortcutFragment.class.getName());
    }

    @Override
    public void onKeyboardEvent(@NonNull KeyboardEvent event) {
        if (event instanceof KeyboardEvent.AddFeed) {
            onClickAddButton();
        } else if (event instanceof KeyboardEvent.OpenAllStories) {
            openAllStories(false);
        } else if (event instanceof KeyboardEvent.SwitchViewLeft) {
            switchViewStateLeft();
        } else if (event instanceof KeyboardEvent.SwitchViewRight) {
            switchViewStateRight();
        } else if (event instanceof KeyboardEvent.Tutorial) {
            showFeedShortcuts();
        }
    }
}
