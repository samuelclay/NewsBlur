//
//  FeedDetailObjCViewController.m
//  NewsBlur
//
//  Created by Samuel Clay on 6/20/10.
//  Copyright 2010 NewsBlur. All rights reserved.
//

#import <QuartzCore/QuartzCore.h>
#import "FeedDetailObjCViewController.h"
#import "NewsBlurAppDelegate.h"
#import "FeedDetailTableCell.h"
#import "UserProfileViewController.h"
#import "NSString+HTML.h"
#import "MBProgressHUD.h"
#import "SBJson4.h"
#import "NSObject+SBJSON.h"
#import "StringHelper.h"
#import "Utilities.h"
#import "AddSiteViewController.h"
#import "UIBarButtonItem+Image.h"
#import "MarkReadMenuViewController.h"
#import "NBLoadingCell.h"
#import "FMDatabase.h"
#import "NBBarButtonItem.h"
#import "UIImage+Resize.h"
#import "PINCache.h"
#import "StoriesCollection.h"
#import "NSNull+JSON.h"
#import "UISearchBar+Field.h"
#import "MenuViewController.h"
#import "StoryTitleAttributedString.h"
#import "NewsBlur-Swift.h"

#define kTableViewRowHeight 60;
#define kTableViewRiverRowHeight 90;
#define kTableViewShortRowDifference 14;
static const CGFloat NBDailyBriefingSectionHeaderHeight = 36.0f;

typedef NS_ENUM(NSUInteger, MarkReadShowMenu)
{
    MarkReadShowMenuNever = 0,
    MarkReadShowMenuBasedOnPref,
    MarkReadShowMenuAlways
};

typedef NS_ENUM(NSUInteger, FeedSection)
{
    FeedSectionBefore = 0,
    FeedSectionSelected,
    FeedSectionAfter,
    FeedSectionLoading
};

typedef NS_ENUM(NSUInteger, FeedDetailVisibleRowType)
{
    FeedDetailVisibleRowTypeStory = 0,
    FeedDetailVisibleRowTypeCluster,
    // NewStoriesPill.swift: the inline "N new stories" row at the top of the list while stories wait.
    FeedDetailVisibleRowTypeNewStories,
    FeedDetailVisibleRowTypeRelevanceGroup,
    FeedDetailVisibleRowTypeRelevanceIntro
};

static NSString * const FeedDetailVisibleRowTypeKey = @"type";
static NSString * const FeedDetailVisibleRowRelevanceTierKey = @"relevance_tier";
static NSString * const FeedDetailVisibleRowStoryLocationKey = @"story_location";
static NSString * const FeedDetailVisibleRowClusterStoryKey = @"cluster_story";
static const NSInteger NBTryFeedTitleFallbackPageCount = 5;

@interface FeedDetailObjCViewController () <UITableViewDataSourcePrefetching>

@property (nonatomic) NSInteger oldLocation;
@property (nonatomic) NSUInteger scrollingMarkReadRow;
@property (nonatomic, strong) StoryFirstPageLoad *firstPageLoad;
@property (nonatomic, copy) NSDictionary *explicitSelectionSource;
@property (nonatomic) BOOL restoringFirstPageViewport;
@property (nonatomic) BOOL reconcilingFirstPageArticle;
@property (nonatomic, strong) NSURLSessionDataTask *notificationStoryLookupTask;
@property (nonatomic, copy) NSString *notificationStoryLookupHash;
@property (nonatomic, copy) NSArray *notificationStoryProfiles;
@property (nonatomic, copy) NSString *pendingNotificationAnchorHash;
@property (nonatomic) CGFloat pendingNotificationAnchorOffset;
@property (nonatomic, copy) NSString *notificationSelectionAnchorHash;
@property (nonatomic) CGFloat notificationSelectionAnchorOffset;
@property (nonatomic) BOOL notificationFirstPageReceived;
@property (nonatomic, copy) NSString *retainedFirstPageStoryHash;
@property (nonatomic, copy) NSArray<NSString *> *retainedFirstPageNeighbors;
@property (nonatomic) NSInteger retainedFirstPageLocation;
@property (readwrite) BOOL inPullToRefresh_;
@property (nonatomic) BOOL isFadingTable;
@property (nonatomic, strong) NBLoadingCell *storyLoadingCell;
@property (nonatomic, copy) NSString *navigationTheme;
@property (nonatomic, strong) NSString *restoringFolder;
@property (nonatomic, strong) NSString *restoringFeedID;
@property (nonatomic) NSUInteger deferredLoadStoryCount;
@property (nonatomic, strong) NSTimer *markStoryReadTimer;
@property (nonatomic, strong, readwrite) UIPanGestureRecognizer *feedListSwipeGesture;
@property (nonatomic, strong) UIScreenEdgePanGestureRecognizer *feedListEdgeSwipeGesture;
@property (nonatomic, strong, readwrite) UIPanGestureRecognizer *fullScreenPopGesture;
@property (nonatomic, strong) NSMapTable<UIGestureRecognizer *, NSNumber *> *suppressedSplitGestures;
@property (nonatomic, weak) UIGestureRecognizer *suppressedContentPopGesture;
@property (nonatomic) BOOL contentPopWasEnabled;
@property (nonatomic) CGFloat feedListRevealWidth;
@property (nonatomic) BOOL feedListRevealActive;
@property (nonatomic) BOOL feedListRevealBouncing;
@property (nonatomic, strong) UIView *feedListRevealContainer;
@property (nonatomic, strong, readwrite) UIBarButtonItem *sidebarBarButton;
@property (nonatomic, strong) UIBarButtonItem *storiesSidebarBarButton;
@property (nonatomic, strong) UIBarButtonItem *duoFullscreenFeedsButton;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *duoPreviousLeftItems;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *duoPreviousRightItems;
@property (nonatomic) BOOL duoOwnsNavigationItems;
@property (nonatomic) BOOL duoPreviousSupplementBackButton;
@property (nonatomic, strong) NSURLSessionDataTask *currentFetchTask;
@property (nonatomic) CFTimeInterval dailyBriefingReloadStartedAt;
@property (nonatomic) NSTimeInterval dailyBriefingReloadDataMs;
@property (nonatomic) NSTimeInterval dailyBriefingHeightTotalMs;
@property (nonatomic) NSTimeInterval dailyBriefingHeightMaxMs;
@property (nonatomic) NSInteger dailyBriefingHeightMaxRow;
@property (nonatomic) NSUInteger dailyBriefingHeightCallCount;
@property (nonatomic) NSTimeInterval dailyBriefingCellTotalMs;
@property (nonatomic) NSTimeInterval dailyBriefingCellMaxMs;
@property (nonatomic) NSInteger dailyBriefingCellMaxRow;
@property (nonatomic) NSUInteger dailyBriefingCellCallCount;
@property (nonatomic) NSInteger dailyBriefingReloadStoryCount;
@property (nonatomic) BOOL dailyBriefingDidLogInitialRender;
@property (nonatomic, copy) NSArray<NSDictionary *> *visibleStoryRows;
@property (nonatomic, copy) NSArray<NSString *> *renderedStoryLocationIds;
@property (nonatomic, copy) NSDictionary *renderedStoryAppendContext;
@property (nonatomic, strong) NSCache<NSString *, NSString *> *storyPreviewTextCache;
@property (nonatomic, copy) NSDictionary<NSString *, NSString *> *storyLayoutPreviewOverrides;
@property (nonatomic, copy) NSSet<NSIndexPath *> *storyPreviewPrefetchDeferredRows;
@property (nonatomic, strong) NSCache<NSString *, NSNumber *> *storyHeightCache;
@property (nonatomic, strong) StoryTextLayoutCache *storyTextLayoutCache;
@property (nonatomic, copy) NSArray<NSIndexPath *> *storyTextLayoutPrefetchRows;
@property (nonatomic, strong) NSOperationQueue *storyPreviewPrefetchQueue;
@property (nonatomic, strong) NSBlockOperation *storyPreviewPrefetchOperation;
@property (nonatomic, copy) NSSet<NSIndexPath *> *storyPreviewPrefetchActiveRows;
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, NSNumber *> *storyRowHeightCache;
@property (nonatomic) double storyRowMeasuredHeightSum;
@property (nonatomic) NSInteger storyRowMeasuredHeightCount;
@property (nonatomic, copy) NSString *storyLastKnownListKey;
@property (nonatomic) CGFloat storyLastKnownAverageHeight;
@property (nonatomic, copy) NSArray<NSIndexPath *> *storyPendingAppendLayoutRows;
@property (nonatomic) BOOL needsDeferredHeaderPillStateUpdate;
// FeedDetailObjCViewController.m: the part of a story's height cache key that is the same for every row of the
// list (storyHeightListKeyForTableView:). Built once and dropped whenever the row heights are.
@property (nonatomic, copy) NSString *storyHeightListKey;
@property (nonatomic) CGFloat storyRowHeightWidth;
@property (nonatomic) FeedDetailTextSize storyRowHeightTextSize;
@property (nonatomic) BOOL storyRowHeightShortTitles;
@property (nonatomic, strong) NSCache<NSString *, NSArray *> *completedStoryImageSources;
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSDictionary *> *pendingStoryImageRequests;
@property (nonatomic) NSUInteger storyImageRefreshRevision;
@property (nonatomic, strong) StoryThumbnailPrefetcher *storyThumbnailPrefetcher;
@property (nonatomic, strong) NSObject *storyFaviconPreparation;
@property (nonatomic, assign) NSUInteger storyRenderCacheGeneration;
@property (nonatomic, strong) BottomNextFeedControl *bottomNextFeedControl;
@property (nonatomic, strong) UISelectionFeedbackGenerator *bottomNextFeedFeedback;
@property (nonatomic) BOOL bottomNextFeedReady;
@property (nonatomic) BOOL bottomNextFeedButtonPressActive;
@property (nonatomic) BOOL hasBottomNextFeedActiveDragStartOffset;
@property (nonatomic) CGFloat bottomNextFeedActiveDragStartOffsetY;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *verticalStoryToolbarItems;
@property (nonatomic, strong) UIBarButtonItem *verticalDiscoverItem;
@property (nonatomic, strong) UIBarButtonItem *verticalOptionsItem;
@property (nonatomic, strong) UIBarButtonItem *verticalSettingsItem;
// FeedDetailObjCViewController.m: the story list's Style button (ReaderStyleButton.swift), beside the settings gear
// in the navigation bar, and its twin in the vertical toolbar.
@property (nonatomic, strong) UIBarButtonItem *styleBarButton;
@property (nonatomic, strong) UIBarButtonItem *verticalStyleItem;
@property (nonatomic, strong) UIBarButtonItem *verticalSearchItem;
@property (nonatomic, strong) UIBarButtonItem *verticalMarkReadItem;
@property (nonatomic, strong) UIBarButtonItem *verticalMarkReadOptionsItem;
@property (nonatomic, strong) UIMenu *appliedVerticalMarkReadMenu;

- (BOOL)isClusterMarkReadEnabled;
- (BOOL)isClusterStoryRead:(NSDictionary *)clusterStory parentStory:(NSDictionary *)parentStory;
- (NSArray<NSIndexPath *> *)indexPathsForStoryLocationIncludingClusterRows:(NSInteger)location;
- (void)reloadStoryRowsForLocation:(NSInteger)location rowAnimation:(UITableViewRowAnimation)rowAnimation;
- (void)clearTryFeedSearchState;
- (void)clearStoryRenderCaches;
- (void)fetchNextPageForCurrentViewport;
- (void)restorePendingNotificationViewport;
- (void)rememberNotificationSelectionViewport;
- (NSString *)normalizedPreviewTextForStory:(NSDictionary *)story;
- (NSString *)cachedPreviewTextForStory:(NSDictionary *)story location:(NSInteger)location;
- (void)warmStoryPreviewCacheAroundLocation:(NSInteger)location;
- (void)warmMissingPrefetchedStoryPreviews;
- (void)warmMissingStoryPreviewsForRows:(NSArray<NSIndexPath *> *)indexPaths;
- (BOOL)prepareStoryTextLayoutsForRows:(NSArray<NSIndexPath *> *)indexPaths
                    preparedPreviews:(NSDictionary<NSString *, NSString *> *)preparedPreviews;
- (void)updateBottomNextFeedControlForScroll:(UIScrollView *)scroll;
- (void)resetBottomNextFeedControl;
- (void)openBottomNextUnreadList;
- (void)setBottomNextFeedButtonPressed:(BOOL)pressed;
- (void)didTouchDownBottomNextFeedControl:(BottomNextFeedControl *)control;
- (void)didDragEnterBottomNextFeedControl:(BottomNextFeedControl *)control;
- (void)didDragExitBottomNextFeedControl:(BottomNextFeedControl *)control;
- (void)didTouchUpInsideBottomNextFeedControl:(BottomNextFeedControl *)control;
- (void)didCancelBottomNextFeedControl:(BottomNextFeedControl *)control;
- (BOOL)isActivelyDraggingBottomNextFeedForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedProbeOffset;
- (CGFloat)bottomNextFeedEndRowOffsetForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedTriggerOffsetForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedActivationTriggerOffsetForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedStaticRevealDistanceForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedEffectiveTriggerOffsetForScroll:(UIScrollView *)scroll;
- (CGFloat)bottomNextFeedRevealDistanceForScroll:(UIScrollView *)scroll;

@end

static inline CFTimeInterval NBDailyBriefingNow(void) {
    return CACurrentMediaTime();
}

static inline double NBDailyBriefingElapsedMs(CFTimeInterval start) {
    return (NBDailyBriefingNow() - start) * 1000.0;
}

static const CGFloat NBBottomNextFeedThreshold = 96.0f;
static const CGFloat NBBottomNextFeedFadeDistance = 56.0f;
static const CGFloat NBBottomNextFeedHeight = 56.0f;

@implementation FeedDetailObjCViewController

@synthesize storyTitlesTable, feedMarkReadButton;
@synthesize settingsBarButton;
@synthesize titleImageBarButton;
@synthesize pageFetching;
@synthesize pageFinished;
@synthesize finishedAnimatingIn;
@synthesize searchField;
@synthesize isOnline;
@synthesize isShowingFetching;
@synthesize storiesCollection;
@synthesize showImagePreview;
@synthesize invalidateFontCache;


- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
	
    if ((self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil])) {
    }
    return self;
}
 
- (void)viewDidLoad {
    [super viewDidLoad];
    
    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(preferredContentSizeChanged:)
                                                 name:UIContentSizeCategoryDidChangeNotification
                                               object:nil];
    
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(finishedLoadingFeedsNotification:) name:@"FinishedLoadingFeedsNotification" object:nil];
    
    self.dashboardIndex = -1;
    self.dashboardSingleMode = NO;
    self.storyPreviewTextCache = [[NSCache alloc] init];
    self.storyPreviewTextCache.countLimit = 512;
    self.storyHeightCache = [[NSCache alloc] init];
    self.storyHeightCache.countLimit = 1024;
    
    [self applyStoryRowLayoutToTable];
    self.storyTitlesTable.accessibilityIdentifier = @"story-titles-list";
    self.storyTitlesTable.prefetchDataSource = self;
    if (@available(iOS 15.0, *)) {
        self.storyTitlesTable.allowsFocus = NO;
        self.storyTitlesTable.sectionHeaderTopPadding = 0;
    }
    if (!self.isPhone) {
        self.storyTitlesTable.dragDelegate = self;
        self.storyTitlesTable.dragInteractionEnabled = YES;
    }
    self.view.backgroundColor = ThemeManager.shared.storyListBackgroundColor;

#if !TARGET_OS_MACCATALYST
    self.refreshControl = [UIRefreshControl new];
    self.refreshControl.tintColor = UIColorFromLightDarkRGB(0x0, 0xffffff);
    self.refreshControl.backgroundColor = UIColorFromRGB(0xE3E6E0);
    [self.refreshControl addTarget:self action:@selector(refresh:) forControlEvents:UIControlEventValueChanged];
#endif
    
    // Search field (fixed below nav bar, not in table)
    self.searchField = [[UITextField alloc] init];
    self.searchField.delegate = self;
    self.searchField.returnKeyType = UIReturnKeySearch;
    self.searchField.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x444444, 0x333333);
    self.searchField.textColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.font = [UIFont systemFontOfSize:13];
    self.searchField.autocapitalizationType = UITextAutocapitalizationTypeNone;
    self.searchField.autocorrectionType = UITextAutocorrectionTypeNo;
    self.searchField.clearButtonMode = UITextFieldViewModeWhileEditing;
    self.searchField.placeholder = [NBLocalization text:@"Search stories"];
    self.searchField.layer.cornerRadius = 6;
    self.searchField.layer.masksToBounds = YES;
    self.searchField.translatesAutoresizingMaskIntoConstraints = NO;

    UIImageView *searchIcon = [[UIImageView alloc] initWithImage:[UIImage systemImageNamed:@"magnifyingglass"]];
    searchIcon.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0x8F918B, 0x8F918B);
    searchIcon.contentMode = UIViewContentModeScaleAspectFit;
    searchIcon.frame = CGRectMake(0, 0, 24, 16);
    searchIcon.tag = 101;
    UIView *leftPaddingView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 28, 24)];
    searchIcon.center = CGPointMake(16, 12);
    [leftPaddingView addSubview:searchIcon];
    self.searchField.leftView = leftPaddingView;
    self.searchField.leftViewMode = UITextFieldViewModeAlways;
    // FeedDetailObjCViewController.m keeps the magnifying glass on the leading edge (NBLocalization.swift).
    [self.searchField nb_placeLeadingAccessoryForLanguage];

    [self.searchField addTarget:self action:@selector(searchFieldDidChange:) forControlEvents:UIControlEventEditingChanged];

    // Story titles header pill bar (fixed above content views)
    self.storyTitlesHeaderBar = [StoryTitlesHeaderBar new];
    [self.storyTitlesHeaderBar setupIn:self.view];

    // Pin table view top to pill bar bottom instead of view top
    for (NSLayoutConstraint *constraint in self.view.constraints) {
        if (constraint.firstItem == self.storyTitlesTable &&
            constraint.firstAttribute == NSLayoutAttributeTop &&
            constraint.secondItem == self.view &&
            constraint.secondAttribute == NSLayoutAttributeTop) {
            constraint.active = NO;
            break;
        }
    }
    [self.storyTitlesTable.topAnchor constraintEqualToAnchor:self.storyTitlesHeaderBar.contentTopAnchor].active = YES;

    // Add search field to the header bar's search container (below pill bar)
    [self.storyTitlesHeaderBar addSearchField:self.searchField];

    // Wire search cancel button
    [self.storyTitlesHeaderBar.searchCancelButton addTarget:self action:@selector(doDeactivateSearch:) forControlEvents:UIControlEventTouchUpInside];

    // Wire pill actions
    [self.storyTitlesHeaderBar.discoverPill addTarget:self action:@selector(doOpenDiscoverFromPill:) forControlEvents:UIControlEventTouchUpInside];
    [self.storyTitlesHeaderBar.optionsPill addTarget:self action:@selector(doOpenOptionsMenu:) forControlEvents:UIControlEventTouchUpInside];
    [self.storyTitlesHeaderBar.searchPill addTarget:self action:@selector(doActivateSearch:) forControlEvents:UIControlEventTouchUpInside];

    // Mark read pill: tap marks all read, long press / "+" shows day menu
    __weak typeof(self) weakSelf = self;
    self.storyTitlesHeaderBar.markReadTapHandler = ^{
        [weakSelf markReadShowMenu:MarkReadShowMenuBasedOnPref sender:weakSelf.storyTitlesHeaderBar.markReadContainer];
    };
    self.storyTitlesHeaderBar.markReadHandler = ^(NSInteger days) {
        if (days > 0) {
            // FeedDetailObjCViewController.m applies age cutoffs to cached stories and refreshes the list after success.
            NSInteger cutoffTimestamp = (NSInteger)[[NSDate date] timeIntervalSince1970] - days * 24 * 60 * 60;
            [weakSelf markFeedsReadFromTimestamp:cutoffTimestamp andOlder:YES footerDays:days];
            return;
        }
        NSArray *feedIds = weakSelf.storiesCollection.isRiverView ?
            [weakSelf.appDelegate feedIdsForFolderTitle:weakSelf.storiesCollection.activeFolder] :
            @[weakSelf.storiesCollection.activeFeed[@"id"]];
        [weakSelf.appDelegate.feedsViewController markFeedsRead:feedIds cutoffDays:days];
        if (!weakSelf.isPhoneOrCompact) {
            [weakSelf reloadStories];
        }
        [weakSelf.appDelegate.feedsViewController reloadFeedTitlesTable];
    };
    self.storyTitlesHeaderBar.markReadVisibleHandler = ^{
        [weakSelf.appDelegate.feedsViewController markVisibleStoriesRead];
    };
    self.storyTitlesTable.keyboardDismissMode = UIScrollViewKeyboardDismissModeOnDrag;
    self.storyTitlesTable.translatesAutoresizingMaskIntoConstraints = NO;
    self.messageView.translatesAutoresizingMaskIntoConstraints = NO;
//    self.view.translatesAutoresizingMaskIntoConstraints = NO; // No autolayout until UISplitViewController is built
    
    self.feedsBarButton = [[UIBarButtonItem alloc] initWithTitle:[NBLocalization text:@"Sites"] style:UIBarButtonItemStylePlain target:self action:@selector(doShowFeeds:)];
    self.feedsBarButton.accessibilityLabel = [NBLocalization text:@"Show Sites"];
    
    UIImage *settingsImage = [Utilities imageNamed:@"settings" sized:self.isMac ? 24 : 30];
    settingsImage = [settingsImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    settingsBarButton = [UIBarButtonItem barItemWithImage:settingsImage target:self action:@selector(doOpenSettingsMenu:)];
    settingsBarButton.accessibilityLabel = [NBLocalization text:@"Settings"];
    
    // FeedDetailObjCViewController.m: Style sits left of the gear wherever the gear goes
    // (updateSidebarButtonForDisplayMode:).
    self.styleBarButton = [ReaderStyleButton buttonBarButtonItemForArea:ReaderAppearanceAreaTitles side:self.isMac ? 24 : 30
                                                                 target:self action:@selector(doOpenStyle:)];
    
    UIImage *markreadImage = [Utilities imageNamed:@"mark-read" sized:self.isMac ? 24 : 30];
    markreadImage = [markreadImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    feedMarkReadButton = [UIBarButtonItem barItemWithImage:markreadImage target:self action:@selector(doOpenMarkReadMenu:)];
    feedMarkReadButton.accessibilityLabel = [NBLocalization text:@"Mark all as read"];
    
    UIView *view = [feedMarkReadButton valueForKey:@"view"];
    UILongPressGestureRecognizer *markReadLongPress = [[UILongPressGestureRecognizer alloc]
                                               initWithTarget:self action:@selector(handleMarkReadLongPress:)];
    markReadLongPress.minimumPressDuration = 1.0;
    markReadLongPress.delegate = self;
    [view addGestureRecognizer:markReadLongPress];
    
    titleImageBarButton = [UIBarButtonItem alloc];

    [self updateTheme];
    
#if TARGET_OS_MACCATALYST
    if (@available(macCatalyst 16.0, *)) {
        settingsBarButton.hidden = YES;
        self.styleBarButton.hidden = YES;
        feedMarkReadButton.hidden = YES;
    }
#else
    UILongPressGestureRecognizer *tableLongPress = [[UILongPressGestureRecognizer alloc]
                                               initWithTarget:self action:@selector(handleTableLongPress:)];
    tableLongPress.minimumPressDuration = 1.0;
    tableLongPress.delegate = self;
    [self.storyTitlesTable addGestureRecognizer:tableLongPress];
    
    UITapGestureRecognizer *doubleTapGesture = [[UITapGestureRecognizer alloc]
                                                initWithTarget:self action:nil];
    doubleTapGesture.numberOfTapsRequired = 2;
    [self.storyTitlesTable addGestureRecognizer:doubleTapGesture];
    doubleTapGesture.delegate = self;
#endif
    
    [[ThemeManager themeManager] addThemeGestureRecognizerToView:self.storyTitlesTable];
    
    [self addKeyCommandWithInput:@"a" modifierFlags:UIKeyModifierShift action:@selector(doMarkAllRead:) discoverabilityTitle:@"Mark All as Read"];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:0 action:@selector(nextStory:) discoverabilityTitle:@"Next Story" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:0 action:@selector(previousStory:) discoverabilityTitle:@"Previous Story" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierShift action:@selector(nextFolder:) discoverabilityTitle:@"Next Folder" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierShift action:@selector(previousFolder:) discoverabilityTitle:@"Previous Folder" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierAlternate action:@selector(nextSite:) discoverabilityTitle:@"Next Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierAlternate action:@selector(previousSite:) discoverabilityTitle:@"Previous Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputLeftArrow modifierFlags:0 action:@selector(hideStoryTitlesSidebar:) discoverabilityTitle:@"Hide Story Titles" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputRightArrow modifierFlags:0 action:@selector(showStoryTitlesSidebar:) discoverabilityTitle:@"Show Story Titles" wantPriority:YES];

    // FeedDetailObjCViewController.m prepares vertical toolbar items early so UIKit has them before the first push.
    [self configureAdaptiveStoryToolbar];
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldReceiveTouch:(UITouch *)touch {
    //    NSLog(@"Gesture double tap: %ld - %ld", touch.tapCount, gestureRecognizer.state);
    if (gestureRecognizer == self.feedListSwipeGesture ||
        gestureRecognizer == self.feedListEdgeSwipeGesture ||
        gestureRecognizer == self.fullScreenPopGesture) {
        // FeedDetailObjCViewController.m yields touches starting in the bottom Home Indicator zone to system gestures.
        if (self.isViewLoaded) {
            CGPoint location = [touch locationInView:self.view];
            if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:location.y
                                                                   containerHeight:CGRectGetHeight(self.view.bounds)
                                                               bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
                return NO;
            }
        }
    }
    inDoubleTap = (touch.tapCount == 2);
    return YES;
}

- (BOOL)isHostedStoryTitleGesture:(UIGestureRecognizer *)gesture {
    for (UIViewController *child in self.childViewControllers) {
        UIView *contentView = child.viewIfLoaded;
        if (contentView && !contentView.hidden && [gesture.view isDescendantOfView:contentView]) {
            return YES;
        }
    }
    return NO;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRecognizeSimultaneouslyWithGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    //    NSLog(@"Gesture should multiple? %ld (%ld) - %d", gestureRecognizer.state, UIGestureRecognizerStateEnded, inDoubleTap);
    if (self.feedListSwipeGesture &&
        ((gestureRecognizer == self.feedListSwipeGesture && otherGestureRecognizer == self.storyTitlesTable.panGestureRecognizer) ||
         (otherGestureRecognizer == self.feedListSwipeGesture && gestureRecognizer == self.storyTitlesTable.panGestureRecognizer))) {
        return YES;
    }

    if (StoryTitleSwipePreference.usesFullScreenBack &&
        (gestureRecognizer == self.fullScreenPopGesture || gestureRecognizer == self.feedListSwipeGesture) &&
        [otherGestureRecognizer isKindOfClass:[UIPanGestureRecognizer class]] &&
        ![otherGestureRecognizer isKindOfClass:[UIScreenEdgePanGestureRecognizer class]]) {
        // FeedDetailObjCViewController.m lets story row pan gestures observe a right swipe while UIKit drives interactive navigation,
        // without letting child tap recognizers fire simultaneously when a short right-swipe is cancelled.
        UIView *otherView = otherGestureRecognizer.view;
        if (!self.storyTitlesTable.hidden && [otherView isDescendantOfView:self.storyTitlesTable]) {
            return YES;
        }
        return [self isHostedStoryTitleGesture:otherGestureRecognizer];
    }

    if (gestureRecognizer == self.feedListSwipeGesture ||
        gestureRecognizer == self.feedListEdgeSwipeGesture ||
        gestureRecognizer == self.fullScreenPopGesture) {
        return NO;
    }

    if (gestureRecognizer.state == UIGestureRecognizerStateEnded && inDoubleTap) {
        CGPoint p = [gestureRecognizer locationInView:self.storyTitlesTable];
        NSIndexPath *indexPath = [self.storyTitlesTable indexPathForRowAtPoint:p];
        NSInteger storyLocation = [self storyLocationForIndexPath:indexPath];
        NSDictionary *story = storyLocation == NSNotFound ? nil : [self getStoryAtLocation:storyLocation];
        if (!story) return YES;
        NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
        BOOL openOriginal = NO;
        BOOL showText = NO;
        BOOL markUnread = NO;
        BOOL saveStory = NO;
        if (gestureRecognizer.numberOfTouches == 2) {
            NSString *twoFingerTap = [preferences stringForKey:@"two_finger_double_tap"];
            if ([twoFingerTap isEqualToString:@"open_original_story"]) {
                openOriginal = YES;
            } else if ([twoFingerTap isEqualToString:@"show_original_text"]) {
                showText = YES;
            } else if ([twoFingerTap isEqualToString:@"mark_unread"]) {
                markUnread = YES;
            } else if ([twoFingerTap isEqualToString:@"save_story"]) {
                saveStory = YES;
            }
        } else if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone) {
            NSString *doubleTap = [preferences stringForKey:@"double_tap_story"];
            if ([doubleTap isEqualToString:@"open_original_story"]) {
                openOriginal = YES;
            } else if ([doubleTap isEqualToString:@"show_original_text"]) {
                showText = YES;
            } else if ([doubleTap isEqualToString:@"mark_unread"]) {
                markUnread = YES;
            } else if ([doubleTap isEqualToString:@"save_story"]) {
                saveStory = YES;
            }
        }
        if (openOriginal) {
            [appDelegate
             showOriginalStory:[NSURL URLWithString:[story objectForKey:@"story_permalink"]]];
        } else if (showText) {
            [appDelegate.storyDetailViewController fetchTextView];
        } else if (markUnread) {
            [storiesCollection toggleStoryUnread:story];
            if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
                [self reload];
            }
        } else if (saveStory) {
            [storiesCollection toggleStorySaved:story];
            [self reload];
        }
        inDoubleTap = NO;
    }
    return YES;
}

- (BOOL)gestureRecognizerShouldBegin:(UIGestureRecognizer *)gestureRecognizer {
    if (!StoryTitleSwipePreference.usesFullScreenBack &&
        (gestureRecognizer == self.feedListSwipeGesture || gestureRecognizer == self.fullScreenPopGesture)) {
        return NO;
    }
    if (gestureRecognizer == self.feedListSwipeGesture ||
        gestureRecognizer == self.feedListEdgeSwipeGesture ||
        gestureRecognizer == self.fullScreenPopGesture) {
        // FeedDetailObjCViewController.m never begins sidebar or back swipes from the bottom Home Indicator zone.
        CGPoint location = [gestureRecognizer locationInView:self.view];
        if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:location.y
                                                               containerHeight:CGRectGetHeight(self.view.bounds)
                                                           bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
            return NO;
        }
        if (gestureRecognizer == self.feedListSwipeGesture || gestureRecognizer == self.feedListEdgeSwipeGesture) {
            for (UITableViewCell *cell in self.storyTitlesTable.visibleCells) {
                if (cell.isEditing) {
                    return NO;
                }
            }

            if (gestureRecognizer == self.feedListEdgeSwipeGesture) {
                if (gestureRecognizer.view != self.view) {
                    // FeedDetailObjCViewController.m keeps a root-owned recognizer from acting for cached or covered titles.
                    if (!self.view.window || !appDelegate.splitViewController.isFeedsListHidden ||
                        appDelegate.splitViewController.presentedViewController) return NO;
                    UIView *ancestor = self.view;
                    while (ancestor) {
                        if (ancestor.hidden || ancestor.alpha <= 0.01) return NO;
                        ancestor = ancestor.superview;
                    }
                    CGRect titlesFrame = [self.view convertRect:self.view.bounds toView:gestureRecognizer.view];
                    if (!CGRectIntersectsRect(titlesFrame, gestureRecognizer.view.bounds)) return NO;
                }
                BOOL shouldBeginLeadingEdgeReveal = [FeedSidebarRevealGestureDecision shouldBeginLeadingEdgeFeedsRevealWithPresentation:appDelegate.detailViewController.fullscreenSidebarPresentation
                                                                                                                       isPhoneOrCompact:self.isPhoneOrCompact];
                if (!shouldBeginLeadingEdgeReveal) {
                    return NO;
                }
            }

            UIPanGestureRecognizer *pan = (UIPanGestureRecognizer *)gestureRecognizer;
            CGPoint velocity = [pan velocityInView:self.view];
            if (velocity.x <= 0 || fabs(velocity.x) <= fabs(velocity.y)) {
                return NO;
            }
            return YES;
        }

        UIPanGestureRecognizer *pan = (UIPanGestureRecognizer *)gestureRecognizer;
        CGPoint velocity = [pan velocityInView:self.view];
        if (velocity.x <= 0 || fabs(velocity.x) <= fabs(velocity.y)) {
            return NO;
        }

        UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
        return navController.viewControllers.count > 1;
    }

    return YES;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRequireFailureOfGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    if (gestureRecognizer == self.feedListSwipeGesture) {
        NSString *className = NSStringFromClass([otherGestureRecognizer class]);
        if ([otherGestureRecognizer isKindOfClass:[UIScreenEdgePanGestureRecognizer class]] ||
            [className containsString:@"Split"] ||
            [className containsString:@"Sidebar"] ||
            [className containsString:@"Reveal"]) {
            return YES;
        }
    }
    return NO;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldBeRequiredToFailByGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    if (gestureRecognizer == self.feedListEdgeSwipeGesture && gestureRecognizer.view != self.view &&
        [otherGestureRecognizer.view isDescendantOfView:gestureRecognizer.view]) {
        // FeedDetailObjCViewController.m gives the screen edge priority over competing split, UIKit, and SwiftUI gestures.
        return YES;
    }
    if (gestureRecognizer == self.fullScreenPopGesture && StoryTitleSwipePreference.usesFullScreenBack &&
        StoryTitleSwipePreference.leftAction == StoryTitleSwipeActionMenu &&
        ![otherGestureRecognizer isKindOfClass:[UIPanGestureRecognizer class]] &&
        ![otherGestureRecognizer isKindOfClass:[UILongPressGestureRecognizer class]]) {
        // FeedDetailCardView.swift's menu DragGesture claims both directions before checking the translation.
        // Give Back first refusal. Its direction check releases left swipes and vertical scrolls to the row.
        return [self isHostedStoryTitleGesture:otherGestureRecognizer];
    }
    return NO;
}

- (BOOL)textFieldShouldBeginEditing:(UITextField *)textField {
    [self updateTheme];
    return YES;
}

- (void)textFieldDidEndEditing:(UITextField *)textField {
    [self.searchField resignFirstResponder];
}

- (BOOL)textFieldShouldClear:(UITextField *)textField {
    storiesCollection.inSearch = NO;
    storiesCollection.searchQuery = nil;
    storiesCollection.savedSearchQuery = nil;
    if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        [TimelessReadsStore shared].searchQuery = @"";
    }
    [self deactivateSearch];
    [self reloadStories];
    return YES;
}

- (BOOL)textFieldShouldReturn:(UITextField *)textField {
    [self.searchField resignFirstResponder];
    return YES;
}

- (BOOL)disablesAutomaticKeyboardDismissal {
    return NO;
}

- (void)searchFieldDidChange:(UITextField *)textField {
    NSString *searchText = textField.text;
    if ([searchText length]) {
        storiesCollection.inSearch = YES;
        storiesCollection.searchQuery = searchText;

        if (![searchText isEqualToString:storiesCollection.savedSearchQuery]) {
            storiesCollection.savedSearchQuery = nil;
        }
    } else {
        storiesCollection.inSearch = NO;
        storiesCollection.searchQuery = nil;
        storiesCollection.savedSearchQuery = nil;
    }
    if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        [TimelessReadsStore shared].searchQuery = storiesCollection.searchQuery ?: @"";
    }

    [FeedDetailViewController cancelPreviousPerformRequestsWithTarget:self selector:@selector(reloadStories) object:nil];
    [self performSelector:@selector(reloadStories) withObject:nil afterDelay:1.0];
}

- (void)preferredContentSizeChanged:(NSNotification *)aNotification {
    appDelegate.fontDescriptorTitleSize = nil;
    [self clearStoryRenderCaches];

    [self reload];
}

- (void)updateTextSize {
    NSString *textSizePref = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewTextKey];
    
    if ([textSizePref isEqualToString:@"short"]) {
        self.textSize = FeedDetailTextSizeShort;
    } else if ([textSizePref isEqualToString:@"medium"]) {
        self.textSize = FeedDetailTextSizeMedium;
    } else if ([textSizePref isEqualToString:@"long"]) {
        self.textSize = FeedDetailTextSizeLong;
    } else {
        self.textSize = FeedDetailTextSizeTitleOnly;
    }
}

//- (void)changedStoryHeight:(CGFloat)storyHeight {
//    @throw [NSException exceptionWithName:@"Missing changedStoryHeight implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
//}

- (void)loadingFeed {
    @throw [NSException exceptionWithName:@"Missing loadingFeed implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)changedLayout {
    @throw [NSException exceptionWithName:@"Missing changedLayout implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)reload {
    @throw [NSException exceptionWithName:@"Missing reload implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)reloadImmediately {
    @throw [NSException exceptionWithName:@"Missing reloadImmediately implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)reloadIndexPath:(NSIndexPath *)indexPath withRowAnimation:(UITableViewRowAnimation)rowAnimation {
    @throw [NSException exceptionWithName:@"Missing reloadIndexPath implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)doneDashboardChooseSite:(NSString *)riverId {
    @throw [NSException exceptionWithName:@"Missing doneDashboardChooseSite implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)reloadTable {
    if (self.isFadingTable) {
        return;
    }

    NSIndexPath *notificationSelection = self.storyTitlesTable.indexPathForSelectedRow;
    if (storiesCollection.notificationStory && !self.pendingNotificationAnchorHash && notificationSelection &&
        CGRectIntersectsRect([self.storyTitlesTable rectForRowAtIndexPath:notificationSelection], self.storyTitlesTable.bounds)) {
        NSInteger location = [self storyLocationForScrollingAtIndexPath:notificationSelection];
        self.pendingNotificationAnchorHash = [self getStoryAtLocation:location][@"story_hash"];
        self.pendingNotificationAnchorOffset = self.storyTitlesTable.contentOffset.y -
            [self.storyTitlesTable rectForRowAtIndexPath:notificationSelection].origin.y;
    }

    UITableView *table = self.storyTitlesTable;
    NSString *preservedTopStoryHash = nil;
    CGFloat preservedTopStoryDelta = 0;
    if (self.isLegacyTable && !storiesCollection.isDailyBriefing &&
        !self.restoringFirstPageViewport && !self.pendingNotificationAnchorHash &&
        storiesCollection.feedPage > 1 && table.window != nil &&
        table.numberOfSections > 0 && [table numberOfRowsInSection:0] > 0) {
        CGFloat minOffsetY = -table.adjustedContentInset.top;
        if (table.contentOffset.y > minOffsetY + 1.0f) {
            CGFloat visibleTop = table.contentOffset.y + table.adjustedContentInset.top + 1.0f;
            CGPoint topPoint = CGPointMake(CGRectGetMidX(table.bounds), visibleTop);
            NSIndexPath *topPath = [table indexPathForRowAtPoint:topPoint] ?: [[table indexPathsForVisibleRows] firstObject];
            if (topPath) {
                UITableViewCell *visibleCell = [table cellForRowAtIndexPath:topPath];
                if ([visibleCell isKindOfClass:[FeedDetailTableCell class]] &&
                    ((FeedDetailTableCell *)visibleCell).storyHash.length) {
                    preservedTopStoryHash = ((FeedDetailTableCell *)visibleCell).storyHash;
                    preservedTopStoryDelta = table.contentOffset.y - CGRectGetMinY(visibleCell.frame);
                } else {
                    NSInteger topLocation = [self storyLocationForScrollingAtIndexPath:topPath];
                    NSDictionary *topStory = (topLocation != NSNotFound) ? [self getStoryAtLocation:topLocation] : nil;
                    NSString *topHash = [topStory[@"story_hash"] isKindOfClass:[NSString class]] ? topStory[@"story_hash"] : nil;
                    if (topHash.length) {
                        preservedTopStoryHash = topHash;
                        preservedTopStoryDelta = table.contentOffset.y - [table rectForRowAtIndexPath:topPath].origin.y;
                    }
                }
            }
        }
    }
    
    [self updateTextSize];
    self.showImagePreview = ![[ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] isEqualToString:@"none"];
    
    appDelegate.fontDescriptorTitleSize = nil;
    [self clearStoryRenderCaches];
    [self applyStoryRowLayoutToTable];
    self.scrollingMarkReadRow = NSNotFound;
    self.visibleStoryRows = [self buildVisibleStoryRows];
    [self rememberStoryAppendState];
    BOOL shouldLogDailyBriefingRender = storiesCollection.isDailyBriefing;
    if (shouldLogDailyBriefingRender) {
        self.dailyBriefingReloadStartedAt = NBDailyBriefingNow();
        self.dailyBriefingReloadDataMs = 0;
        self.dailyBriefingHeightTotalMs = 0;
        self.dailyBriefingHeightMaxMs = 0;
        self.dailyBriefingHeightMaxRow = NSNotFound;
        self.dailyBriefingHeightCallCount = 0;
        self.dailyBriefingCellTotalMs = 0;
        self.dailyBriefingCellMaxMs = 0;
        self.dailyBriefingCellMaxRow = NSNotFound;
        self.dailyBriefingCellCallCount = 0;
        self.dailyBriefingReloadStoryCount = storiesCollection.storyLocationsCount;
        self.dailyBriefingDidLogInitialRender = NO;
    }
    
    CFTimeInterval reloadStartedAt = shouldLogDailyBriefingRender ? NBDailyBriefingNow() : 0;
    // FeedDetailObjCViewController.m keeps the same pulse alive while a loading-only table reloads.
    if (storiesCollection.storyLocationsCount > 0 || self.pageFinished) {
        [ReaderMotion retireLoadingRows:self.storyTitlesTable];
    }
    [self.storyTitlesTable reloadData];
    if (preservedTopStoryHash.length) {
        // FeedDetailObjCViewController.m anchors the top visible story across a mid-scroll fallback reload so
        // replacing per-row heights with estimates never teleports the reader backward.
        NSInteger anchoredLocation = [storiesCollection locationOfStoryId:preservedTopStoryHash];
        NSIndexPath *anchoredPath = anchoredLocation >= 0 ? [self indexPathForStoryLocation:anchoredLocation] : nil;
        if (anchoredPath && anchoredPath.section < table.numberOfSections &&
            anchoredPath.row < [table numberOfRowsInSection:anchoredPath.section]) {
            CGRect anchoredRect = [table rectForRowAtIndexPath:anchoredPath];
            CGFloat minOffsetY = -table.adjustedContentInset.top;
            CGFloat targetY = MAX(minOffsetY, anchoredRect.origin.y + preservedTopStoryDelta);
            if (fabs(table.contentOffset.y - targetY) > 0.5f) {
                if ([self respondsToSelector:@selector(newStoriesListScrollsItself)]) {
                    [(FeedDetailViewController *)self newStoriesListScrollsItself];
                }
                [table setContentOffset:CGPointMake(table.contentOffset.x, targetY) animated:NO];
            }
        }
    }
    if (shouldLogDailyBriefingRender) {
        self.dailyBriefingReloadDataMs = NBDailyBriefingElapsedMs(reloadStartedAt);
        NSLog(@"DailyBriefing iOS render: reloadData rows=%ld reload=%.1fms text_size=%ld",
              (long)self.dailyBriefingReloadStoryCount,
              self.dailyBriefingReloadDataMs,
              (long)self.textSize);
    }
    [self warmStoryPreviewCacheAroundLocation:storiesCollection.locationOfActiveStory];
    
    NSInteger location = storiesCollection.locationOfActiveStory;
    NSIndexPath *indexPath = [self indexPathForStoryLocation:location];
    
    if (indexPath && location >= 0 && self.view.window != nil) {
        [self tableView:self.storyTitlesTable selectRowAtIndexPath:indexPath animated:NO];
    }

    [self restorePendingNotificationViewport];

    [self updateBottomNextFeedControlForScroll:self.storyTitlesTable];
}

- (void)reloadWithSizing {
    [self updateTextSize];
    self.showImagePreview = ![[ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] isEqualToString:@"none"];
    
    appDelegate.fontDescriptorTitleSize = nil;
    [self clearStoryRenderCaches];
    [self applyStoryRowLayoutToTable];
    self.scrollingMarkReadRow = NSNotFound;
    self.visibleStoryRows = [self buildVisibleStoryRows];

    [self reload];
}

- (BOOL)shouldShowStoryClustering {
    if (storiesCollection.isDailyBriefing || !self.isLegacyTable) {
        return NO;
    }

    return [[NSUserDefaults standardUserDefaults] boolForKey:@"story_clustering"];
}

- (NSArray<NSDictionary *> *)visibleClusterStoriesForStory:(NSDictionary *)story {
    NSArray *clusterStories = [story[@"cluster_stories"] isKindOfClass:[NSArray class]] ? story[@"cluster_stories"] : nil;
    if (!clusterStories.count || ![self shouldShowStoryClustering]) {
        return @[];
    }

    return [StoryClusterDisplayDecision visibleClusterStories:clusterStories
                                            subscribedFeedIds:[appDelegate subscribedFeedIdsForStoryClusters]
                                             isPremiumArchive:appDelegate.isPremiumArchive];
}

- (BOOL)isClusterMarkReadEnabled {
    return appDelegate.isPremiumArchive &&
        [StoryClusterDisplayDecision isClusterMarkReadEnabledWithUserProfile:appDelegate.dictUserProfile];
}

- (BOOL)isClusterStoryRead:(NSDictionary *)clusterStory parentStory:(NSDictionary *)parentStory {
    BOOL isClusterRead = [clusterStory[@"read_status"] boolValue];
    BOOL isParentRead = parentStory ? ![storiesCollection isStoryUnread:parentStory] : NO;

    return [StoryClusterDisplayDecision effectiveClusterReadStatusWithIsClusterRead:isClusterRead
                                                                         parentRead:isParentRead
                                                             clusterMarkReadEnabled:[self isClusterMarkReadEnabled]
                                                                   isPremiumArchive:appDelegate.isPremiumArchive];
}

- (NSArray<NSDictionary *> *)buildVisibleStoryRows {
    return [self buildVisibleStoryRowsFromLocation:0];
}

- (NSArray<NSDictionary *> *)buildVisibleStoryRowsFromLocation:(NSInteger)startLocation {
    NSInteger storyCount = storiesCollection.storyLocationsCount;
    BOOL hasNewStoriesRow = [self isKindOfClass:[FeedDetailViewController class]] &&
        [(FeedDetailViewController *)self newStoriesRowCount] > 0;
    BOOL newStoriesRowAtBottom = hasNewStoriesRow && [(FeedDetailViewController *)self newStoriesRowAtBottom];
    // FeedDetailObjCViewController.m draws a list in relevance order in its groups, each under its header row
    // (RelevanceOrder.swift), and a collapsed group's header with no story shown, so the last group collapsed can be
    // opened again; every other list builds its rows as before.
    if (startLocation == 0 && [RelevanceList.shared groupsCollection:storiesCollection]) {
        NSMutableArray<NSDictionary *> *rows = [NSMutableArray array];
        // FeedDetailObjCViewController.m: while new stories wait, the inline "N new stories" row leads the list, above
        // the first run card, as on the web (new_stories_indicator_view.js place_row), and its tap places them in their
        // groups as the pill's does.
        if (hasNewStoriesRow && !newStoriesRowAtBottom) {
            [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeNewStories) }];
        }
        // FeedDetailObjCViewController.m: the first run card and the out of date line sit above the first group, right
        // after the team's banner in the table's header (RelevanceViews.swift).
        if ([RelevanceList.shared hasIntroForCollection:storiesCollection]) {
            [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeRelevanceIntro) }];
        }
        for (NSDictionary *planned in [RelevanceList.shared rowPlanForCollection:storiesCollection]) {
            if (planned[@"tier"]) {
                [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeRelevanceGroup),
                                   FeedDetailVisibleRowRelevanceTierKey: planned[@"tier"] }];
            } else {
                [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeStory),
                                   FeedDetailVisibleRowStoryLocationKey: planned[@"location"] }];
            }
        }
        if (newStoriesRowAtBottom) {
            [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeNewStories) }];
        }
        return rows;
    }
    if (startLocation < 0 || startLocation >= storyCount) {
        return @[];
    }

    NSMutableArray<NSDictionary *> *rows = [NSMutableArray arrayWithCapacity:(NSUInteger)(storyCount - startLocation)];
    if (startLocation == 0 && hasNewStoriesRow && !newStoriesRowAtBottom) {
        [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeNewStories) }];
    }
    for (NSInteger location = startLocation; location < storyCount; location++) {
        [rows addObject:@{
            FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeStory),
            FeedDetailVisibleRowStoryLocationKey: @(location)
        }];

        if ([self shouldShowStoryClustering]) {
            NSDictionary *story = [self getStoryAtLocation:location];
            for (NSDictionary *clusterStory in [self visibleClusterStoriesForStory:story]) {
                [rows addObject:@{
                    FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeCluster),
                    FeedDetailVisibleRowStoryLocationKey: @(location),
                    FeedDetailVisibleRowClusterStoryKey: clusterStory
                }];
            }
        }
    }
    if (newStoriesRowAtBottom) {
        [rows addObject:@{ FeedDetailVisibleRowTypeKey: @(FeedDetailVisibleRowTypeNewStories) }];
    }

    return rows;
}

- (BOOL)isNewStoriesRowAtIndexPath:(NSIndexPath *)indexPath {
    NSDictionary *rowDescriptor = [self storyRowDescriptorForIndexPath:indexPath];
    return rowDescriptor && [rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeNewStories;
}

// NewStoriesPill.swift keeps the floating pill away while any of the inline "N new stories" row is on screen.
- (BOOL)isNewStoriesRowVisible {
    if (!self.isLegacyTable || !self.isViewLoaded) return NO;
    UITableView *table = self.storyTitlesTable;
    NSUInteger rowIndex = [self.visibleStoryRows indexOfObjectPassingTest:^BOOL(NSDictionary *row, NSUInteger index, BOOL *stop) {
        return [row[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeNewStories;
    }];
    if (rowIndex == NSNotFound || rowIndex >= (NSUInteger)[table numberOfRowsInSection:0]) return NO;
    UIEdgeInsets inset = table.adjustedContentInset;
    CGRect visible = UIEdgeInsetsInsetRect(table.bounds, UIEdgeInsetsMake(inset.top, 0, inset.bottom, 0));
    CGRect row = [table rectForRowAtIndexPath:[NSIndexPath indexPathForRow:rowIndex inSection:0]];
    return CGRectGetHeight(CGRectIntersection(row, visible)) > 0;
}

// NewStoriesPill.swift shows or removes the inline "N new stories" row, or changes its count. Only that row changes,
// and a row added or removed above the reader moves the list by its height, so the stories on screen stay put.
- (void)newStoriesRowDidChange {
    if (!self.isLegacyTable || storiesCollection.isDailyBriefing || !self.isViewLoaded ||
        ![self isKindOfClass:[FeedDetailViewController class]]) return;
    FeedDetailViewController *controller = (FeedDetailViewController *)self;
    UITableView *table = self.storyTitlesTable;
    NSArray<NSDictionary *> *oldRows = self.visibleStoryRows;
    NSArray<NSDictionary *> *newRows = [self buildVisibleStoryRows];
    NSPredicate *isStoryRow = [NSPredicate predicateWithBlock:^BOOL(NSDictionary *row, NSDictionary *bindings) {
        return [row[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeNewStories;
    }];
    BOOL sameStories = oldRows && [[oldRows filteredArrayUsingPredicate:isStoryRow]
                                   isEqualToArray:[newRows filteredArrayUsingPredicate:isStoryRow]];
    NSUInteger (^rowIndex)(NSArray<NSDictionary *> *) = ^NSUInteger(NSArray<NSDictionary *> *rows) {
        return [rows indexOfObjectPassingTest:^BOOL(NSDictionary *row, NSUInteger index, BOOL *stop) {
            return [row[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeNewStories;
        }];
    };
    NSUInteger oldIndex = oldRows ? rowIndex(oldRows) : NSNotFound;
    NSUInteger newIndex = rowIndex(newRows);
    self.visibleStoryRows = newRows;
    self.storyRowHeightCache = nil;
    if (!sameStories || table.hasUncommittedUpdates || !self.messageView.hidden || table.numberOfSections != 1 ||
        [table numberOfRowsInSection:0] != oldRows.count + 1) {
        [controller cancelNewStoriesRowGrowth];
        [table reloadData];
        return;
    }
    if (oldIndex == NSNotFound && newIndex == NSNotFound) {
        return;
    }
    if (oldIndex != NSNotFound && newIndex != NSNotFound && oldIndex == newIndex) {
        NSIndexPath *path = [NSIndexPath indexPathForRow:newIndex inSection:0];
        UITableViewCell *cell = [table cellForRowAtIndexPath:path];
        if ([cell isKindOfClass:[NewStoriesRowCell class]]) {
            [(NewStoriesRowCell *)cell configureWithCount:controller.newStoriesRowCount
                                                 atBottom:controller.newStoriesRowAtBottom];
        } else {
            [UIView performWithoutAnimation:^{
                [table reloadRowsAtIndexPaths:@[path] withRowAnimation:UITableViewRowAnimationNone];
            }];
        }
        return;
    }
    [controller cancelNewStoriesRowGrowth];
    if (oldIndex != NSNotFound && newIndex != NSNotFound) {
        [table reloadData];
        return;
    }
    CGFloat top = -table.adjustedContentInset.top;
    CGFloat oldOffset = table.contentOffset.y;
    BOOL readerIsBelowTop = oldOffset > top + 1;
    if (newIndex != NSNotFound) {
        if (newIndex == 0 && readerIsBelowTop) {
            [UIView performWithoutAnimation:^{
                [controller newStoriesListScrollsItself];
                [table insertRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:newIndex inSection:0]]
                             withRowAnimation:UITableViewRowAnimationNone];
                [table layoutIfNeeded];
                table.contentOffset = CGPointMake(table.contentOffset.x,
                                                  MAX(top, oldOffset + NewStoriesRowCell.height));
                [table layoutIfNeeded];
            }];
        } else {
            UIView *beforeSnapshot = nil;
            if (newIndex == 0 && !ReaderMotion.reduceMotion && table.window != nil) {
                beforeSnapshot = [table snapshotViewAfterScreenUpdates:NO];
            }
            [UIView performWithoutAnimation:^{
                [controller newStoriesListScrollsItself];
                [table insertRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:newIndex inSection:0]]
                             withRowAnimation:UITableViewRowAnimationNone];
                [table layoutIfNeeded];
                if (newIndex == 0 && fabs(table.contentOffset.y - oldOffset) > 0.5) {
                    table.contentOffset = CGPointMake(table.contentOffset.x, oldOffset);
                    [table layoutIfNeeded];
                }
            }];
            [controller animateNewStoriesRowInsertionAtIndex:newIndex beforeSnapshot:beforeSnapshot];
        }
        return;
    }
    if (oldIndex == 0 && readerIsBelowTop) {
        [UIView performWithoutAnimation:^{
            [controller newStoriesListScrollsItself];
            [table deleteRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:oldIndex inSection:0]]
                         withRowAnimation:UITableViewRowAnimationNone];
            [table layoutIfNeeded];
            table.contentOffset = CGPointMake(table.contentOffset.x,
                                              MAX(top, oldOffset - NewStoriesRowCell.height));
            [table layoutIfNeeded];
        }];
    } else {
        UIView *rowSnapshot = nil;
        CGRect rowFrame = CGRectZero;
        if (!controller.suppressNewStoriesRowRemovalAnimation &&
            oldIndex == 0 && !readerIsBelowTop && !ReaderMotion.reduceMotion && table.window != nil) {
            UITableViewCell *rowCell = [table cellForRowAtIndexPath:[NSIndexPath indexPathForRow:oldIndex inSection:0]];
            if (rowCell) {
                rowFrame = rowCell.frame;
                rowSnapshot = [rowCell snapshotViewAfterScreenUpdates:NO];
                if (!rowSnapshot && !CGRectIsEmpty(rowCell.bounds)) {
                    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:rowCell.bounds.size];
                    UIImage *image = [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
                        [rowCell.layer renderInContext:context.CGContext];
                    }];
                    rowSnapshot = [[UIImageView alloc] initWithImage:image];
                }
            }
        }
        [UIView performWithoutAnimation:^{
            [controller newStoriesListScrollsItself];
            [table deleteRowsAtIndexPaths:@[[NSIndexPath indexPathForRow:oldIndex inSection:0]]
                         withRowAnimation:UITableViewRowAnimationNone];
            [table layoutIfNeeded];
            if (oldIndex == 0 && fabs(table.contentOffset.y - oldOffset) > 0.5) {
                table.contentOffset = CGPointMake(table.contentOffset.x, oldOffset);
                [table layoutIfNeeded];
            }
        }];
        if (rowSnapshot) {
            [controller animateNewStoriesRowRemovalWithSnapshot:rowSnapshot frame:rowFrame];
        }
    }
}

- (NSDictionary *)storyAppendContext {
    NSUserDefaults *preferences = NSUserDefaults.standardUserDefaults;
    return @{
        @"width": @(CGRectGetWidth(self.storyTitlesTable.bounds)),
        @"short_titles": @([self isShortTitles]),
        @"text_size": [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewTextKey] ?: @"",
        @"image_size": [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] ?: @"",
        @"spacing": [ReaderAppearance linearChoiceForKey:ReaderAppearance.titleSpacingKey],
        @"font_size": [ReaderAppearance linearChoiceForKey:ReaderAppearance.titleFontSizeKey],
        @"style": [ReaderAppearance storyLayoutSignature],
        @"system_font_size": @([preferences boolForKey:@"use_system_font_size"]),
        @"content_size": self.traitCollection.preferredContentSizeCategory ?: @"",
        @"intelligence": @(appDelegate.selectedIntelligence),
        @"saved_intelligence": @(appDelegate.isSavedStoriesIntelligenceMode),
        @"show_hidden": @(storiesCollection.showHiddenStories),
        @"clustering": @([self shouldShowStoryClustering]),
        @"cluster_mark_read": @([self isClusterMarkReadEnabled]),
        @"archive": @(appDelegate.isPremiumArchive),
        @"subscribed_feeds": [appDelegate subscribedFeedIdsForStoryClusters] ?: [NSSet set],
        @"river": @(storiesCollection.isRiverView),
        @"social": @(storiesCollection.isSocialView),
        @"social_river": @(storiesCollection.isSocialRiverView),
        @"saved": @(storiesCollection.isSavedView),
        @"read": @(storiesCollection.isReadView),
        @"widget": @(storiesCollection.isWidgetView),
        @"feed": storiesCollection.activeFeedIdStr ?: @"",
        @"folder": storiesCollection.activeFolder ?: @"",
        @"order": storiesCollection.activeOrder ?: @"",
        @"read_filter": storiesCollection.activeReadFilter ?: @"",
        @"search": storiesCollection.searchQuery ?: @"",
        @"saved_search": storiesCollection.savedSearchQuery ?: @"",
    };
}

- (void)rememberStoryAppendState {
    if (!self.isLegacyTable || self.isDashboard || storiesCollection.isDailyBriefing) {
        self.renderedStoryLocationIds = nil;
        self.renderedStoryAppendContext = nil;
        return;
    }
    self.renderedStoryLocationIds = storiesCollection.activeFeedStoryLocationIds;
    self.renderedStoryAppendContext = [self storyAppendContext];
}

- (BOOL)appendStoryTableFromLocation:(NSInteger)previousStoryCount {
    // FeedDetailObjCViewController.m: a page of a list in relevance order can add to a group above the end, so the
    // rows are built again (RelevanceOrder.swift).
    if ([RelevanceList.shared groupsCollection:storiesCollection]) return NO;
    if (!self.isLegacyTable || self.isDashboard || storiesCollection.isDailyBriefing || self.isFadingTable ||
        !self.messageView.hidden || self.pageFinished || previousStoryCount == 0 ||
        self.renderedStoryLocationIds.count != previousStoryCount ||
        storiesCollection.storyLocationsCount < previousStoryCount ||
        self.storyTitlesTable.hasUncommittedUpdates || self.storyTitlesTable.numberOfSections != 1 ||
        [self.storyTitlesTable numberOfRowsInSection:0] != self.visibleStoryRows.count + 1 ||
        ![self.renderedStoryAppendContext isEqualToDictionary:[self storyAppendContext]]) {
        return NO;
    }

    // FeedDetailObjCViewController.m appends a page below the rows; an inline new stories row at the end must move.
    if ([self.visibleStoryRows.lastObject[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeNewStories) {
        return NO;
    }
    // FeedDetailObjCViewController.m only preserves geometry when filtering kept the existing visible prefix.
    for (NSInteger location = 0; location < previousStoryCount; location++) {
        if (![self.renderedStoryLocationIds[location] isEqual:storiesCollection.activeFeedStoryLocationIds[location]]) {
            return NO;
        }
    }

    NSArray<NSDictionary *> *newRows = [self buildVisibleStoryRowsFromLocation:previousStoryCount];
    if (!newRows.count) {
        // FeedDetailObjCViewController.m preserves a filtered page only when the existing cluster rows also match.
        return [self.visibleStoryRows isEqualToArray:[self buildVisibleStoryRows]];
    }
    NSInteger firstRow = self.visibleStoryRows.count;
    self.visibleStoryRows = [self.visibleStoryRows arrayByAddingObjectsFromArray:newRows];
    NSMutableArray<NSIndexPath *> *indexPaths = [NSMutableArray arrayWithCapacity:newRows.count];
    for (NSInteger row = firstRow; row < self.visibleStoryRows.count; row++) {
        [indexPaths addObject:[NSIndexPath indexPathForRow:row inSection:0]];
    }
    // FeedDetailObjCViewController.m inserts before the loading row, preserving cells and the scroll-read anchor.
    [ReaderMotion retireLoadingRows:self.storyTitlesTable];
    [UIView performWithoutAnimation:^{
        [self.storyTitlesTable insertRowsAtIndexPaths:indexPaths withRowAnimation:UITableViewRowAnimationNone];
    }];
    [self rememberStoryAppendState];
    NSArray<NSIndexPath *> *appendLayoutRows = [indexPaths subarrayWithRange:NSMakeRange(0, MIN(indexPaths.count, 24))];
    self.storyPendingAppendLayoutRows = appendLayoutRows;
    [self warmStoryPreviewCacheAroundLocation:previousStoryCount];
    // FeedDetailObjCViewController.m queues off-main Core Text measurement for newly appended rows immediately
    // when their previews are already ready (or in title-only mode).
    if (![self prepareStoryTextLayoutsForRows:appendLayoutRows preparedPreviews:nil]) {
        self.storyPendingAppendLayoutRows = nil;
    }
    [self updateBottomNextFeedControlForScroll:self.storyTitlesTable];
    return YES;
}

- (NSArray<NSDictionary *> *)storyRowDescriptors {
    if (!self.isLegacyTable || storiesCollection.isDailyBriefing) {
        return nil;
    }

    if (self.visibleStoryRows == nil) {
        self.visibleStoryRows = [self buildVisibleStoryRows];
    }

    return self.visibleStoryRows;
}

- (NSDictionary *)storyRowDescriptorForIndexPath:(NSIndexPath *)indexPath {
    NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];
    if (rowDescriptors == nil) {
        return nil;
    }

    if (indexPath.row < 0 || indexPath.row >= (NSInteger)rowDescriptors.count) {
        return nil;
    }

    return rowDescriptors[(NSUInteger)indexPath.row];
}

- (NSDictionary *)clusterStoryForIndexPath:(NSIndexPath *)indexPath {
    NSDictionary *rowDescriptor = [self storyRowDescriptorForIndexPath:indexPath];
    if ([rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeCluster) {
        return nil;
    }

    return rowDescriptor[FeedDetailVisibleRowClusterStoryKey];
}

- (NSInteger)storyLocationForScrollingAtIndexPath:(NSIndexPath *)indexPath {
    NSDictionary *rowDescriptor = [self storyRowDescriptorForIndexPath:indexPath];
    // FeedDetailObjCViewController.m: a relevance group's header belongs to the story below it, so scrolling to it marks
    // read only the stories above it, never the groups below (RelevanceOrder.swift).
    // FeedDetailObjCViewController.m: the inline new stories row and the first run card belong to no story. Each comes
    // before the story below it, as the first rows of a list in relevance order, where the card can sit under the new
    // stories row; at the end, after the last.
    if (rowDescriptor && !rowDescriptor[FeedDetailVisibleRowStoryLocationKey]) {
        NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];
        for (NSInteger row = indexPath.row + 1; row < (NSInteger)rowDescriptors.count; row++) {
            NSNumber *location = rowDescriptors[(NSUInteger)row][FeedDetailVisibleRowStoryLocationKey];
            if (location) return location.integerValue;
        }
        return storiesCollection.storyLocationsCount;
    }
    NSNumber *targetLocation = [FeedRowScrollReadDecision targetStoryLocationWithRowStoryLocation:rowDescriptor[FeedDetailVisibleRowStoryLocationKey]
                                                                                 isDailyBriefing:storiesCollection.isDailyBriefing
                                                                                       storyCount:storiesCollection.storyLocationsCount];
    if (targetLocation == nil) {
        return NSNotFound;
    }

    return [targetLocation integerValue];
}

- (void)openClusterStory:(NSDictionary *)clusterStory {
    NSString *feedId = [NSString stringWithFormat:@"%@", clusterStory[@"story_feed_id"] ?: @""];
    NSString *storyHash = [NSString stringWithFormat:@"%@", clusterStory[@"story_hash"] ?: @""];
    NSString *storyTitle = [clusterStory[@"story_title"] isKindOfClass:[NSString class]] ?
        [clusterStory[@"story_title"] stringByDecodingHTMLEntities] : nil;

    if (!feedId.length || !storyHash.length || ![self.appDelegate isSubscribedFeedIdForStoryClusters:feedId]) {
        return;
    }

    [self.appDelegate loadFeed:feedId withStory:storyHash storyTitle:storyTitle animated:NO];
}

- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    
    [self reload];
    
    [coordinator animateAlongsideTransition:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
        UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
        [self setUserAvatarLayout:orientation];
    } completion:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
        [self checkScroll];
        if (!self.isPhoneOrCompact && self.appDelegate.splitViewController) {
            [self updateSidebarButtonForDisplayMode:self.appDelegate.splitViewController.displayMode];
        }
        NSLog(@"Feed detail did re-orient.");
    }];
}

- (void)updateSidebarButtonForDisplayMode:(UISplitViewControllerDisplayMode)displayMode {
    self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];

    UINavigationController *detailNavigation = appDelegate.detailViewController.navigationController;
    UITraitCollection *navTraits = detailNavigation ? detailNavigation.traitCollection : self.traitCollection;
    BOOL isExpandedDuoHorizontal =
        appDelegate.detailViewController.isPhone &&
        !self.isPhoneOrCompact &&
        !self.isMac &&
        ![Utilities usesSystemVerticalBar:navTraits];
    // FeedDetailObjCViewController.m omits the redundant Sidebar icon when DetailNavigationController
    // already renders the leading "< Feeds" heading in Duo's horizontal navigation bar (Open Portrait).
    BOOL usesHorizontalExpandedFeedsHeading =
        isExpandedDuoHorizontal &&
        [detailNavigation isKindOfClass:DetailNavigationController.class] &&
        !appDelegate.detailViewController.isDuoFullscreenReader &&
        !appDelegate.detailViewController.areStoryTitlesCollapsed &&
        !appDelegate.detailViewController.isDiscoverSitesVisible;

    UIBarButtonItem *sidebarButton = nil;
    UIBarButtonItem *storiesSidebarButton = nil;
    // FeedDetailObjCViewController.m keeps a return action while tiled Feeds and story titles replace the reading columns.
    BOOL shouldReturnFromTiledFeeds = (displayMode == UISplitViewControllerDisplayModeOneBesideSecondary &&
                                        appDelegate.detailViewController.isPhone &&
                                        appDelegate.splitViewController.style == UISplitViewControllerStyleDoubleColumn);
    BOOL shouldShowSidebarButton = (displayMode == UISplitViewControllerDisplayModeSecondaryOnly ||
                                    displayMode == UISplitViewControllerDisplayModeOneOverSecondary ||
                                    displayMode == UISplitViewControllerDisplayModeTwoOverSecondary ||
                                    displayMode == UISplitViewControllerDisplayModeTwoDisplaceSecondary ||
                                    shouldReturnFromTiledFeeds);
    BOOL isFullscreenOverlayController = self != appDelegate.feedDetailViewController;
    if (!self.isPhoneOrCompact && !self.isMac && shouldShowSidebarButton) {
        if (!self.sidebarBarButton) {
            UIImage *sidebarImage = [UIImage systemImageNamed:@"sidebar.leading"];
            if (!sidebarImage) {
                sidebarImage = [UIImage systemImageNamed:@"sidebar.left"];
            }
            if (!sidebarImage) {
                sidebarImage = [UIImage imageNamed:@"columns_double.png"];
            }
            sidebarImage = [sidebarImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
            self.sidebarBarButton = [[UIBarButtonItem alloc] initWithImage:sidebarImage
                                                                     style:UIBarButtonItemStylePlain
                                                                    target:self
                                                                    action:@selector(toggleFeeds:)];
            self.sidebarBarButton.accessibilityLabel = [NBLocalization text:@"Sidebar"];
        }
        if (!self.storiesSidebarBarButton) {
            self.storiesSidebarBarButton = [[UIBarButtonItem alloc] initWithImage:self.sidebarBarButton.image
                                                                            style:UIBarButtonItemStylePlain
                                                                           target:self
                                                                           action:@selector(toggleFeeds:)];
            self.storiesSidebarBarButton.accessibilityLabel = [NBLocalization text:@"Sidebar"];
        }

        if (appDelegate.detailViewController.areStoryTitlesCollapsed) {
            self.sidebarBarButton.target = appDelegate.detailViewController;
            self.sidebarBarButton.action = @selector(toggleStoryTitles:);
            self.storiesSidebarBarButton.target = appDelegate.detailViewController;
            self.storiesSidebarBarButton.action = @selector(toggleStoryTitles:);
        } else {
            self.sidebarBarButton.target = self;
            self.sidebarBarButton.action = @selector(toggleFeeds:);
            self.storiesSidebarBarButton.target = self;
            self.storiesSidebarBarButton.action = @selector(toggleFeeds:);
        }
        sidebarButton = self.sidebarBarButton;
        storiesSidebarButton = self.storiesSidebarBarButton;
    }

    if (self.sidebarBarButton) {
        if (!self.sidebarBarButton.title.length) {
            self.sidebarBarButton.title = [NBLocalization text:@"Sidebar"];
        }
        [Utilities configureCompactHorizontalBarItem:self.sidebarBarButton compact:isExpandedDuoHorizontal];
    }
    if (self.storiesSidebarBarButton) {
        if (!self.storiesSidebarBarButton.title.length) {
            self.storiesSidebarBarButton.title = [NBLocalization text:@"Sidebar"];
        }
        [Utilities configureCompactHorizontalBarItem:self.storiesSidebarBarButton compact:isExpandedDuoHorizontal];
    }
    if (self.styleBarButton) {
        if (!self.styleBarButton.title.length) {
            self.styleBarButton.title = [NBLocalization text:@"Style"];
        }
        [Utilities configureCompactHorizontalBarItem:self.styleBarButton compact:isExpandedDuoHorizontal];
    }
    if (settingsBarButton) {
        if (!settingsBarButton.title.length) {
            settingsBarButton.title = [NBLocalization text:@"Settings"];
        }
        [Utilities configureCompactHorizontalBarItem:settingsBarButton compact:isExpandedDuoHorizontal];
    }

    // FeedDetailObjCViewController.m: the bar lays right items out from the right edge and left items from the left,
    // so each order keeps Style on the left of the gear. Skip nil items when called before viewDidLoad builds them.
    NSMutableArray *rightItems = [NSMutableArray arrayWithCapacity:3];
    if (sidebarButton) [rightItems addObject:sidebarButton];
    if (settingsBarButton) [rightItems addObject:settingsBarButton];
    if (self.styleBarButton) [rightItems addObject:self.styleBarButton];

    NSMutableArray *items = [NSMutableArray arrayWithCapacity:3];
    if (sidebarButton && !usesHorizontalExpandedFeedsHeading) [items addObject:sidebarButton];
    if (self.styleBarButton) [items addObject:self.styleBarButton];
    if (settingsBarButton) [items addObject:settingsBarButton];
    NSArray *storiesItems = storiesSidebarButton ? @[storiesSidebarButton] : nil;

    if (appDelegate.detailViewController.isDuoFullscreenReader) {
        // FeedDetailObjCViewController.m keeps source navigation in Duo's primary overlay and reader actions in secondary.
        sidebarButton.target = appDelegate.detailViewController;
        sidebarButton.action = @selector(toggleStoryTitles:);
        appDelegate.detailViewController.navigationItem.leftBarButtonItems = sidebarButton ? @[sidebarButton] : nil;
        if (!self.duoOwnsNavigationItems) {
            self.duoPreviousLeftItems = self.navigationItem.leftBarButtonItems;
            self.duoPreviousRightItems = self.navigationItem.rightBarButtonItems;
            self.duoPreviousSupplementBackButton = self.navigationItem.leftItemsSupplementBackButton;
            self.duoOwnsNavigationItems = YES;
        }
        if (!self.duoFullscreenFeedsButton) {
            self.duoFullscreenFeedsButton = [[UIBarButtonItem alloc] initWithTitle:[NBLocalization text:@"‹ Feeds"] style:UIBarButtonItemStylePlain
                                                                          target:nil action:@selector(showDuoFullscreenFeeds:)];
            self.duoFullscreenFeedsButton.accessibilityIdentifier = @"expanded-feeds-back";
            self.duoFullscreenFeedsButton.accessibilityLabel = [NBLocalization text:@"Feeds"];
            [Utilities keepBarButtonInHorizontalBar:self.duoFullscreenFeedsButton];
        }
        self.duoFullscreenFeedsButton.target = appDelegate.detailViewController;
        self.navigationItem.leftItemsSupplementBackButton = NO;
        NSArray *duoLeftItems = @[self.duoFullscreenFeedsButton];
        if (![self.navigationItem.leftBarButtonItems isEqualToArray:duoLeftItems]) {
            self.navigationItem.leftBarButtonItems = duoLeftItems;
        }
        NSMutableArray *duoRightItems = [NSMutableArray arrayWithCapacity:2];
        if (settingsBarButton) [duoRightItems addObject:settingsBarButton];
        if (self.styleBarButton) [duoRightItems addObject:self.styleBarButton];
        NSArray *resolvedRightItems = duoRightItems.count ? duoRightItems : nil;
        if (resolvedRightItems != self.navigationItem.rightBarButtonItems &&
            ![self.navigationItem.rightBarButtonItems isEqualToArray:resolvedRightItems]) {
            self.navigationItem.rightBarButtonItems = resolvedRightItems;
        }
        return;
    }

    if (self.duoOwnsNavigationItems) {
        // FeedDetailObjCViewController.m relinquishes only the items owned by the expanded fullscreen overlay.
        self.navigationItem.leftBarButtonItems = self.duoPreviousLeftItems;
        self.navigationItem.rightBarButtonItems = self.duoPreviousRightItems;
        self.navigationItem.leftItemsSupplementBackButton = self.duoPreviousSupplementBackButton;
        self.duoPreviousLeftItems = nil;
        self.duoPreviousRightItems = nil;
        self.duoOwnsNavigationItems = NO;
    }
    if (self.isPhoneOrCompact) {
        appDelegate.detailViewController.feedDetailNavigationItem.rightBarButtonItems = rightItems;

    } else if (isFullscreenOverlayController) {
        self.navigationItem.leftItemsSupplementBackButton = YES;
        self.navigationItem.leftBarButtonItems = storiesItems;
    } else if (appDelegate.detailViewController.feedDetailNavigationItem ==
               appDelegate.detailViewController.storiesNavigationItem) {
        appDelegate.detailViewController.feedDetailNavigationItem.leftItemsSupplementBackButton = YES;
        appDelegate.detailViewController.feedDetailNavigationItem.leftBarButtonItems =
            appDelegate.detailViewController.areStoryTitlesCollapsed ? storiesItems : items;
    } else {
        appDelegate.detailViewController.feedDetailNavigationItem.leftItemsSupplementBackButton = YES;
        appDelegate.detailViewController.feedDetailNavigationItem.leftBarButtonItems = items;
        appDelegate.detailViewController.storiesNavigationItem.leftItemsSupplementBackButton = YES;
        appDelegate.detailViewController.storiesNavigationItem.leftBarButtonItems = storiesItems;
    }
    [appDelegate.detailViewController addDiscoverPreviewBackButton];
    // FeedDetailObjCViewController.m reconciles the independently owned Duo heading after updating the shared navigation item.
    if ([detailNavigation isKindOfClass:DetailNavigationController.class]) {
        [(DetailNavigationController *)detailNavigation updateFeedsTitleAfterSidebarUpdate];
    }
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
#if TARGET_OS_MACCATALYST
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    [self.navigationController setToolbarHidden:YES animated:animated];
#endif
    
    self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
    
    if (self.standardInteractivePopGestureDelegate == nil) {
        UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
        self.standardInteractivePopGestureDelegate = navController.interactivePopGestureRecognizer.delegate;
    }
    [self configureInteractivePopGesture];
    
    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    [self setUserAvatarLayout:orientation];
    self.finishedAnimatingIn = NO;
    [MBProgressHUD hideHUDForView:self.view animated:NO];
    self.messageView.hidden = YES;

    // Force header pill bar layout immediately so pending constraints resolve
    // before any animated calls (e.g. setSearchActive:) that would cause
    // the header to fly in from the origin.
    [UIView performWithoutAnimation:^{
        [self.storyTitlesHeaderBar.headerContainer.superview layoutIfNeeded];
    }];

    [ReaderAppearance refreshActiveScope];
    [self updateTextSize];
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    self.showImagePreview = ![[ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] isEqualToString:@"none"];
    [self applyStoryRowLayoutToTable];
    
    if (storiesCollection.activeFeed == nil && storiesCollection.activeFolder == nil) {
        NSString *appOpening = [userPreferences stringForKey:@"app_opening"];
        
        if ([appOpening isEqualToString:@"feeds"] && !self.isPhoneOrCompact) {
            self.messageLabel.text = [NBLocalization text:@"Select a feed or folder"];
            self.messageView.hidden = NO;
            // FeedDetailObjCViewController.m commits the empty prompt before native navigation observes the remounted table.
            [self.storyTitlesTable reloadData];
            [self.storyTitlesTable layoutIfNeeded];
        }
    }

    [self updateTheme];
    
    [self updateSidebarButtonForDisplayMode:self.appDelegate.splitViewController.displayMode];
    
    // set center title
    if (self.isPhoneOrCompact &&
        !self.navigationItem.titleView) {
        self.navigationItem.titleView = [appDelegate makeFeedTitle:storiesCollection.activeFeed];
    }
    
    if ([storiesCollection.activeFeedStories count]) {
        [self reload];
    }
    
    appDelegate.originalStoryCount = (int)[appDelegate unreadCount];
    self.scrollingMarkReadRow = NSNotFound;
    
    if ((storiesCollection.isSocialRiverView ||
         storiesCollection.isSocialView)) {
        settingsBarButton.enabled = NO;
    } else {
        settingsBarButton.enabled = YES;
    }
    
    BOOL markReadEnabled = !(self.isDashboard ||
        storiesCollection.isSocialRiverView ||
        storiesCollection.isSavedView ||
        storiesCollection.isReadView ||
        storiesCollection.isTrending);
    feedMarkReadButton.enabled = markReadEnabled;
    [self.storyTitlesHeaderBar updateMarkReadEnabled:markReadEnabled];

    [self cancelMarkStoryReadTimer];
    [self updateStoryTitlesHeaderPillState];

    if (storiesCollection.inSearch && storiesCollection.searchQuery) {
        [self.searchField setText:storiesCollection.searchQuery];
        [self.storyTitlesTable setContentOffset:CGPointMake(0, -self.storyTitlesTable.adjustedContentInset.top)];
        [self.storyTitlesHeaderBar setSearchActive:YES];
        if (storiesCollection.savedSearchQuery == nil) {
            [self.searchField becomeFirstResponder];
        }
    } else {
        [self.searchField setText:@""];
        [self.storyTitlesHeaderBar setSearchActive:NO];
    }

    // FeedDetailObjCViewController.m synchronizes vertical toolbar items and horizontal pill visibility before push/pop starts.
    [self configureAdaptiveStoryToolbar];
    
#if !TARGET_OS_MACCATALYST
    if (self.canPullToRefresh) {
        self.storyTitlesTable.refreshControl = self.refreshControl;
    } else {
        self.storyTitlesTable.refreshControl = nil;
    }
#endif
    
    if (self.isPhoneOrCompact) {
        // Async to let the view be added to the view hierarchy.
        dispatch_async(dispatch_get_main_queue(), ^{
            [self fadeSelectedCell:NO];
        });
    }
    
    if (storiesCollection.activeFeed != nil) {
        [appDelegate donateFeed];
    } else if (storiesCollection.activeFolder != nil) {
        [appDelegate donateFolder];
    }
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [self configureInteractivePopGesture];
    [self setupStoryTitlesSwipeGestures];
    
    if (appDelegate.inStoryDetail && self.isPhoneOrCompact) {
        appDelegate.inStoryDetail = NO;
        [self checkScroll];
    }
    
    if (invalidateFontCache) {
        invalidateFontCache = NO;
        [self reloadWithSizing];
    }
    
    self.finishedAnimatingIn = YES;
    if ([storiesCollection.activeFeedStories count]) {
        [self reload];
    }
    
    if (self.isPhoneOrCompact) {
        [self fadeSelectedCell:YES];
    }

    [self testForTryFeed];

    if (appDelegate.isTryFeedView && !self.tryFeedBannerView) {
        [self showTryFeedSubscribeBanner];
    } else if (!appDelegate.isTryFeedView && self.tryFeedBannerView) {
        [self hideTryFeedSubscribeBanner];
    }
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    // FeedDetailObjCViewController.m refreshes replaced source titles even when only the visible story list receives a layout pass.
    if ([self.navigationController isKindOfClass:CompactPhoneNavigationController.class]) {
        [(CompactPhoneNavigationController *)self.navigationController updateFullscreenTitleRendering];
    }
    [self configureAdaptiveStoryToolbar];
    [self restorePendingNotificationViewport];
    // FeedDetailObjCViewController.m also leaves room for the Listen mini player when it covers this list
    // (Listen/ListenMiniPlayer.swift).
    CGFloat listenInset = [ListenStoryBridge miniPlayerInsetForView:self.storyTitlesTable];
    // FeedDetailObjCViewController.m leaves room to scroll the final row above the experimental glass bar.
    if (!self.storyTitlesHeaderBar.headerContainer.hidden &&
        (self.storyTitlesHeaderBar.usesSystemVerticalBar ? self.storyTitlesHeaderBar.isSearchActive : self.storyTitlesHeaderBar.usesFloatingBottomBar)) {
        CGRect bar = [self.storyTitlesHeaderBar.headerContainer convertRect:self.storyTitlesHeaderBar.headerContainer.bounds toView:self.storyTitlesTable];
        CGFloat bottom = MAX(0, CGRectGetMaxY(self.storyTitlesTable.bounds) - CGRectGetMinY(bar)) + listenInset;
        UIEdgeInsets inset = self.storyTitlesTable.contentInset;
        inset.bottom = bottom;
        if (!UIEdgeInsetsEqualToEdgeInsets(self.storyTitlesTable.contentInset, inset)) {
            self.storyTitlesTable.contentInset = inset;
            self.storyTitlesTable.verticalScrollIndicatorInsets = inset;
        }
    } else if (self.storyTitlesTable.contentInset.bottom != listenInset) {
        UIEdgeInsets inset = self.storyTitlesTable.contentInset;
        inset.bottom = listenInset;
        self.storyTitlesTable.contentInset = inset;
        self.storyTitlesTable.verticalScrollIndicatorInsets = inset;
    }
}

- (void)willMoveToParentViewController:(UIViewController *)parent {
    [super willMoveToParentViewController:parent];
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if ([parent isKindOfClass:UINavigationController.class] &&
            [Utilities usesSystemVerticalBar:parent.traitCollection] &&
            self.isPhoneOrCompact &&
            !appDelegate.detailViewController.isDuoFullscreenReader) {
            // FeedDetailObjCViewController.m prepares vertical toolbar items synchronously on navigation attachment.
            [self loadViewIfNeeded];
            [self configureAdaptiveStoryToolbar];
        }
    }
#endif
}

- (void)traitCollectionDidChange:(UITraitCollection *)previousTraitCollection {
    [super traitCollectionDidChange:previousTraitCollection];
    if (self.isViewLoaded) {
        [self configureAdaptiveStoryToolbar];
        if (!self.isPhoneOrCompact && self.appDelegate.splitViewController) {
            [self updateSidebarButtonForDisplayMode:self.appDelegate.splitViewController.displayMode];
        }
    }
}

- (BOOL)usesVerticalStoryToolbar {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        // FeedDetailObjCViewController.m keeps embedded story-list actions (expanded Duo/iPad split)
        // and the expanded Duo fullscreen sidebar overlay in their own column rather than the system rail,
        // while compact Duo Story Titles retain vertical toolbar ownership across push, cover, pop, and idle.
        if (!self.isPhoneOrCompact || appDelegate.detailViewController.isDuoFullscreenReader) {
            return NO;
        }
        if (self.parentViewController && ![self.parentViewController isKindOfClass:UINavigationController.class]) {
            return NO;
        }
        UINavigationController *navigation = self.navigationController ?: appDelegate.feedsNavigationController;
        if (!navigation) {
            return NO;
        }
        return navigation.traitCollection.verticalBarEdge != UIVerticalBarEdgeUnspecified;
    }
#endif
    return NO;
}

- (void)configureAdaptiveStoryToolbar {
    if (!self.storyTitlesHeaderBar) return;
    // FeedDetailObjCViewController.m leaves the expanded Duo placeholder free of actions until a source is selected.
    BOOL unselectedSource = self.isPhone && !self.isMac && !self.isPhoneOrCompact &&
        storiesCollection.activeFeed == nil && storiesCollection.activeFolder == nil;
    [self.storyTitlesHeaderBar setSourceControlsHidden:unselectedSource];
    [self.storyTitlesHeaderBar setPrivateFeed:!storiesCollection.isRiverView && !self.isDashboard &&
        [storiesCollection.activeFeed[@"is_authenticated_feed"] boolValue]];
    BOOL vertical = !unselectedSource && [self usesVerticalStoryToolbar];
    [self.storyTitlesHeaderBar setUsesSystemVerticalBar:vertical];
    // FeedDetailObjCViewController.m extends under the native vertical-bar title on closed Duo so view.frame.minY
    // remains 0 before push, during pop, and after pop instead of snapping 0 -> 58 at transition completion,
    // while keeping non-Duo top-toolbar layouts anchored below the navigation bar via UIRectEdgeBottom.
    UIRectEdge targetEdges = vertical ? UIRectEdgeAll : UIRectEdgeBottom;
    if (self.edgesForExtendedLayout != targetEdges) {
        self.edgesForExtendedLayout = targetEdges;
    }
    if (self.extendedLayoutIncludesOpaqueBars != vertical) {
        self.extendedLayoutIncludesOpaqueBars = vertical;
    }
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if (self.settingsBarButton.hidden != vertical) self.settingsBarButton.hidden = vertical;
        if (self.styleBarButton.hidden != vertical) self.styleBarButton.hidden = vertical;
    }
#endif
    if (!vertical) {
        if (self.toolbarItems == self.verticalStoryToolbarItems && self.verticalStoryToolbarItems) {
            self.toolbarItems = nil;
            if (self.navigationController.topViewController == self) {
                [self.navigationController setToolbarHidden:YES animated:NO];
            }
        }
        return;
    }
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if (!self.verticalStoryToolbarItems) {
            UIBarButtonItem *(^makeItem)(NSString *, NSString *, NSString *, SEL) = ^UIBarButtonItem *(NSString *title, NSString *symbol, NSString *identifier, SEL action) {
                UIBarButtonItem *item = [[UIBarButtonItem alloc] initWithImage:[UIImage systemImageNamed:symbol]
                                                                       style:UIBarButtonItemStylePlain target:self action:action];
                item.title = title;
                item.accessibilityLabel = title;
                item.accessibilityIdentifier = identifier;
                item.identifier = identifier;
                // FeedDetailObjCViewController.m lets UIKit position and overflow each story action independently.
                item.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
                item.sharesBackground = NO;
                return item;
            };
            self.verticalDiscoverItem = makeItem([NBLocalization text:@"Related Sites"], @"sparkle.magnifyingglass", @"story-list-discover", @selector(doOpenDiscoverFromPill:));
            self.verticalOptionsItem = makeItem([NBLocalization text:@"Story options"], @"line.3.horizontal.decrease", @"story-list-options", @selector(doOpenOptionsMenu:));
            self.verticalSettingsItem = makeItem([NBLocalization text:@"Site Settings"], @"gearshape", @"story-list-settings", @selector(doOpenSettingsMenu:));
            self.verticalStyleItem = [ReaderStyleButton barButtonItemForArea:ReaderAppearanceAreaTitles
                                                                      target:self action:@selector(doOpenStyle:)];
            self.verticalStyleItem.identifier = self.verticalStyleItem.accessibilityIdentifier ?: @"story-list-style";
            self.verticalStyleItem.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
            self.verticalStyleItem.sharesBackground = NO;
            self.verticalSearchItem = makeItem([NBLocalization text:@"Search stories"], @"magnifyingglass", @"story-list-search", @selector(doActivateSearch:));
            self.verticalMarkReadOptionsItem = makeItem([NBLocalization text:@"Mark Read options"], @"plus", @"story-list-mark-read-options", nil);
            self.verticalMarkReadItem = makeItem([NBLocalization text:@"Mark all read and return"], @"checkmark", @"story-list-mark-read", @selector(doOpenMarkReadMenu:));
            self.verticalStoryToolbarItems = @[
                self.verticalDiscoverItem, self.verticalOptionsItem, self.verticalStyleItem, self.verticalSettingsItem,
                self.verticalSearchItem,
                self.verticalMarkReadOptionsItem, self.verticalMarkReadItem
            ];
            self.appliedVerticalMarkReadMenu = nil;
        }
        if (self.toolbarItems != self.verticalStoryToolbarItems) {
            self.toolbarItems = self.verticalStoryToolbarItems;
        }
        [self updateVerticalStoryToolbarState];
        if (self.navigationController.topViewController == self && self.navigationController.toolbarHidden) {
            [self.navigationController setToolbarHidden:NO animated:NO];
        }
    }
#endif
}

- (void)updateVerticalStoryToolbarState {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if (!self.verticalStoryToolbarItems) return;
        if (self.verticalDiscoverItem.hidden != self.storyTitlesHeaderBar.discoverPill.hidden) {
            self.verticalDiscoverItem.hidden = self.storyTitlesHeaderBar.discoverPill.hidden;
        }
        NSString *discoverTitle = storiesCollection.isDailyBriefing ? [NBLocalization text:@"Daily Briefing Settings"] : [NBLocalization text:@"Related Sites"];
        if (![self.verticalDiscoverItem.title isEqualToString:discoverTitle]) {
            self.verticalDiscoverItem.title = discoverTitle;
            self.verticalDiscoverItem.accessibilityLabel = discoverTitle;
            self.verticalDiscoverItem.image = [UIImage systemImageNamed:storiesCollection.isDailyBriefing ? @"slider.horizontal.3" : @"sparkle.magnifyingglass"];
        }
        NSString *optionsLabel = self.storyTitlesHeaderBar.optionsPill.accessibilityLabel;
        BOOL sameOptionsLabel = (self.verticalOptionsItem.accessibilityLabel == optionsLabel) ||
            [self.verticalOptionsItem.accessibilityLabel isEqualToString:optionsLabel];
        if (!sameOptionsLabel) {
            self.verticalOptionsItem.accessibilityLabel = optionsLabel;
        }
        if (self.verticalSearchItem.selected != self.storyTitlesHeaderBar.isSearchActive) {
            self.verticalSearchItem.selected = self.storyTitlesHeaderBar.isSearchActive;
        }
        if (self.verticalSettingsItem.enabled != self.settingsBarButton.enabled) {
            self.verticalSettingsItem.enabled = self.settingsBarButton.enabled;
        }
        BOOL markReadEnabled = self.storyTitlesHeaderBar.markReadPill.enabled;
        if (self.verticalMarkReadItem.enabled != markReadEnabled) self.verticalMarkReadItem.enabled = markReadEnabled;
        if (self.verticalMarkReadOptionsItem.enabled != markReadEnabled) self.verticalMarkReadOptionsItem.enabled = markReadEnabled;
        // FeedDetailObjCViewController.m tracks the source menu pointer because UIBarButtonItem.menu copies on assign.
        UIMenu *menu = self.storyTitlesHeaderBar.nativeMarkReadMenu;
        if (self.appliedVerticalMarkReadMenu != menu) {
            self.appliedVerticalMarkReadMenu = menu;
            self.verticalMarkReadItem.menu = menu;
            self.verticalMarkReadOptionsItem.menu = menu;
        }
        UIColor *targetTint = self.settingsBarButton.tintColor;
        for (UIBarButtonItem *item in self.verticalStoryToolbarItems) {
            BOOL sameTint = (item.tintColor == targetTint) || [item.tintColor isEqual:targetTint];
            if (!sameTint) {
                item.tintColor = targetTint;
            }
        }
    }
#endif
}

- (void)configureInteractivePopGesture {
    if (!self.isPhoneOrCompact) {
        return;
    }

    UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
    if (!navController || !navController.interactivePopGestureRecognizer) {
        return;
    }

    if (self.standardInteractivePopGestureDelegate == nil) {
        self.standardInteractivePopGestureDelegate = navController.interactivePopGestureRecognizer.delegate;
    }

    navController.interactivePopGestureRecognizer.enabled = YES;
    navController.interactivePopGestureRecognizer.delegate = self.standardInteractivePopGestureDelegate;

    if (@available(iOS 26.0, *)) {
        // FeedDetailObjCViewController.m also suppresses UIKit's content-wide swipe when swipe right performs an action.
        UIGestureRecognizer *contentPop = navController.interactiveContentPopGestureRecognizer;
        if (!StoryTitleSwipePreference.usesFullScreenBack) {
            if (self.suppressedContentPopGesture != contentPop) {
                [self restoreContentPopGesture];
                self.suppressedContentPopGesture = contentPop;
                self.contentPopWasEnabled = contentPop.enabled;
            }
            contentPop.enabled = NO;
        } else {
            [self restoreContentPopGesture];
        }
    }

    if (self.storyTitlesTable.panGestureRecognizer) {
        [self.storyTitlesTable.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
    }
}

- (void)updateDuoFullscreenSidebarGestures {
    // FeedDetailObjCViewController.m updates the retained overlay's gesture policy even while its native primary is offscreen.
    if (self.isViewLoaded) [self setupStoryTitlesSwipeGestures];
}

- (void)suppressNativeSplitGesture:(UIGestureRecognizer *)gesture {
    // FeedDetailObjCViewController.m owns this viewport edge; only UIKit's competing recognizers are suppressed.
    if (gesture == self.feedListEdgeSwipeGesture) return;
    if (!self.suppressedSplitGestures) {
        self.suppressedSplitGestures = [NSMapTable weakToStrongObjectsMapTable];
    }
    if (![self.suppressedSplitGestures objectForKey:gesture]) {
        [self.suppressedSplitGestures setObject:@(gesture.enabled) forKey:gesture];
    }
    gesture.enabled = NO;
}

- (void)setupStoryTitlesSwipeGestures {
    if (self.storyTitlesTable) {
        self.storyTitlesTable.alwaysBounceHorizontal = NO;
    }

    if (appDelegate.detailViewController.isDuoFullscreenReader) {
        // FeedDetailObjCViewController.m gives UIKit the complete interactive reveal, including reversal and cancellation, only for Duo fullscreen.
        for (UIGestureRecognizer *gesture in self.suppressedSplitGestures.keyEnumerator) {
            gesture.enabled = [[self.suppressedSplitGestures objectForKey:gesture] boolValue];
        }
        [self.suppressedSplitGestures removeAllObjects];
        // FeedDetailObjCViewController.m keeps either source overlay available while its reader is empty.
        appDelegate.splitViewController.presentsWithGesture = !appDelegate.detailViewController.requiresDuoFullscreenSidebar;
        self.feedListSwipeGesture.enabled = NO;
        self.feedListEdgeSwipeGesture.enabled = NO;
        return;
    }

    if (self.isPhoneOrCompact) {
        self.feedListEdgeSwipeGesture.enabled = NO;
        [self configureInteractivePopGesture];
        if (!StoryTitleSwipePreference.usesFullScreenBack) {
            self.fullScreenPopGesture.enabled = NO;
        } else {
            [self configureFullScreenPopGesture];
        }
        return;
    }

    BOOL iPadViewportEdge = self.traitCollection.userInterfaceIdiom == UIUserInterfaceIdiomPad &&
        !appDelegate.detailViewController.isPhone;
    UIView *edgeHost = iPadViewportEdge ? (appDelegate.splitViewController.view ?: self.view) : self.view;
    if (self.feedListEdgeSwipeGesture && self.feedListEdgeSwipeGesture.view != edgeHost) {
        [edgeHost addGestureRecognizer:self.feedListEdgeSwipeGesture];
    }
    self.feedListEdgeSwipeGesture.enabled = YES;
    
    if (appDelegate.splitViewController) {
        UIView *splitView = appDelegate.splitViewController.view;
        for (UIGestureRecognizer *gesture in splitView.gestureRecognizers) {
            NSString *className = NSStringFromClass([gesture class]);
            if ([gesture isKindOfClass:[UIScreenEdgePanGestureRecognizer class]] ||
                [className containsString:@"Split"] ||
                [className containsString:@"Sidebar"] ||
                [className containsString:@"Reveal"]) {
                [self suppressNativeSplitGesture:gesture];
            }
        }
        UIView *splitSuperview = splitView.superview;
        if (splitSuperview) {
            for (UIGestureRecognizer *gesture in splitSuperview.gestureRecognizers) {
                NSString *className = NSStringFromClass([gesture class]);
                if ([gesture isKindOfClass:[UIScreenEdgePanGestureRecognizer class]] ||
                    [className containsString:@"Split"] ||
                    [className containsString:@"Sidebar"] ||
                    [className containsString:@"Reveal"]) {
                    [self suppressNativeSplitGesture:gesture];
                }
            }
        }
    }

    // FeedDetailObjCViewController.m records each original recognizer state before UIKit responds to presentsWithGesture changing.
    if (appDelegate.splitViewController &&
        [appDelegate.splitViewController respondsToSelector:@selector(setPresentsWithGesture:)]) {
        appDelegate.splitViewController.presentsWithGesture = NO;
    }

    self.feedListSwipeGesture.enabled = StoryTitleSwipePreference.usesFullScreenBack;
    if (self.feedListSwipeGesture != nil) {
        if (self.feedListEdgeSwipeGesture != nil || self.isMac) {
            return;
        }
    }

    if (self.feedListSwipeGesture == nil) {
        self.feedListSwipeGesture = [[UIPanGestureRecognizer alloc] initWithTarget:self action:@selector(handleFeedListSwipe:)];
        self.feedListSwipeGesture.delegate = self;
        self.feedListSwipeGesture.maximumNumberOfTouches = 1;
#if TARGET_OS_MACCATALYST
        // On Mac, trackpad two-finger swipes generate scroll events, not direct touch events.
        // Allow the pan gesture to respond to trackpad scroll gestures.
        self.feedListSwipeGesture.allowedScrollTypesMask = UIScrollTypeMaskAll;
#endif
        [self.view addGestureRecognizer:self.feedListSwipeGesture];
        self.feedListSwipeGesture.enabled = StoryTitleSwipePreference.usesFullScreenBack;
    }

    if (!self.isMac && self.feedListEdgeSwipeGesture == nil) {
        self.feedListEdgeSwipeGesture = [[UIScreenEdgePanGestureRecognizer alloc] initWithTarget:self
                                                                                           action:@selector(handleFeedListSwipe:)];
        self.feedListEdgeSwipeGesture.edges = UIRectEdgeLeft;
        self.feedListEdgeSwipeGesture.delegate = self;
        self.feedListEdgeSwipeGesture.maximumNumberOfTouches = 1;
        // FeedDetailObjCViewController.m receives the viewport edge even when the titles pane is inset.
        [edgeHost addGestureRecognizer:self.feedListEdgeSwipeGesture];

        if (self.storyTitlesTable.panGestureRecognizer) {
            [self.storyTitlesTable.panGestureRecognizer requireGestureRecognizerToFail:self.feedListEdgeSwipeGesture];
        }
    }
}

- (void)configureFullScreenPopGesture {
    UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
    if (self.fullScreenPopGesture != nil) {
        self.fullScreenPopGesture.enabled = YES;
        navController.interactivePopGestureRecognizer.enabled = NO;
        return;
    }

    if (!navController || !navController.interactivePopGestureRecognizer) {
        return;
    }

    NSArray *targets = [navController.interactivePopGestureRecognizer valueForKey:@"_targets"];
    id internalTarget = [targets firstObject];
    id target = [internalTarget valueForKey:@"target"];
    SEL action = NSSelectorFromString(@"handleNavigationTransition:");
    if (!target || ![target respondsToSelector:action]) {
        return;
    }

    self.fullScreenPopGesture = [[UIPanGestureRecognizer alloc] initWithTarget:target action:action];
    self.fullScreenPopGesture.delegate = self;
    [self.view addGestureRecognizer:self.fullScreenPopGesture];

    navController.interactivePopGestureRecognizer.enabled = NO;

    if (self.storyTitlesTable.panGestureRecognizer) {
        [self.storyTitlesTable.panGestureRecognizer requireGestureRecognizerToFail:self.fullScreenPopGesture];
    }
}

- (void)updateStoryTitleSwipePreference {
    if (!self.isViewLoaded) return;
    [self.storyTitlesTable setEditing:NO animated:NO];
    // FeedDetailObjCViewController.m must not change another screen's navigation from a cached list.
    if (self.view.window) [self setupStoryTitlesSwipeGestures];
    [self reload];
}

- (void)restoreContentPopGesture {
    self.suppressedContentPopGesture.enabled = self.contentPopWasEnabled;
    self.suppressedContentPopGesture = nil;
}

- (UIView *)feedListRevealContainerForSplitView:(SplitViewController *)splitViewController {
    if (!splitViewController || !appDelegate.feedsNavigationController) {
        return nil;
    }

    UIView *feedsView = appDelegate.feedsNavigationController.view;
    if (!feedsView) {
        return nil;
    }

    CGFloat splitWidth = CGRectGetWidth(splitViewController.view.bounds);
    UIView *candidate = feedsView;
    UIView *bestMatch = feedsView;

    while (candidate) {
        CGFloat width = CGRectGetWidth(candidate.bounds);
        if (width > 1.0f && splitWidth > 1.0f && width < splitWidth - 1.0f) {
            bestMatch = candidate;
        }

        if (candidate.superview == nil || candidate.superview == splitViewController.view) {
            break;
        }

        candidate = candidate.superview;
    }

    return bestMatch ?: feedsView;
}

- (void)handleFeedListSwipe:(UIPanGestureRecognizer *)gestureRecognizer {
    SplitViewController *splitViewController = appDelegate.splitViewController;
    if (!splitViewController || !appDelegate.feedsNavigationController) {
        return;
    }

    UIView *feedsView = appDelegate.feedsNavigationController.view;
    UIView *primaryContainer = feedsView.superview ?: feedsView;
    CGFloat revealWidth = self.feedListRevealWidth;
    if (revealWidth <= 0) {
        if (splitViewController.isFeedsListHidden) {
            revealWidth = [[NSUserDefaults standardUserDefaults] floatForKey:@"split_primary_width"];
        } else {
            revealWidth = splitViewController.primaryColumnWidth;
        }
    }
    if (revealWidth <= 0) {
        revealWidth = CGRectGetWidth(primaryContainer.bounds);
    }
    if (revealWidth <= 0) {
        revealWidth = 320.0;
    }

    CGPoint translation = [gestureRecognizer translationInView:self.view];
    BOOL isHorizontal = fabs(translation.x) > fabs(translation.y);

    if (gestureRecognizer.state == UIGestureRecognizerStateBegan) {
        self.feedListRevealActive = NO;
        self.feedListRevealBouncing = NO;
        self.feedListRevealWidth = revealWidth;
    }

    switch (gestureRecognizer.state) {
        case UIGestureRecognizerStateBegan:
        case UIGestureRecognizerStateChanged: {
            if (!self.feedListRevealActive) {
                // FeedDetailObjCViewController.m starts an accepted rightward gesture immediately; UIKit can end a quick flick without a changed event.
                if (gestureRecognizer.state != UIGestureRecognizerStateBegan &&
                    (!isHorizontal || translation.x <= 0)) {
                    break;
                }

                self.feedListRevealActive = YES;
                self.feedListRevealWidth = revealWidth;
                self.storyTitlesTable.scrollEnabled = NO;

                if (splitViewController &&
                    [splitViewController respondsToSelector:@selector(setPresentsWithGesture:)]) {
                    splitViewController.presentsWithGesture = NO;
                }

                if (splitViewController) {
                    UIView *splitView = splitViewController.view;
                    for (UIGestureRecognizer *gesture in splitView.gestureRecognizers) {
                        NSString *className = NSStringFromClass([gesture class]);
                        if ([gesture isKindOfClass:[UIScreenEdgePanGestureRecognizer class]] ||
                            [className containsString:@"Split"] ||
                            [className containsString:@"Sidebar"] ||
                            [className containsString:@"Reveal"]) {
                            [self suppressNativeSplitGesture:gesture];
                        }
                    }
                }

                if (splitViewController.isFeedsListHidden) {
                    [UIView performWithoutAnimation:^{
                        splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneOverSecondary;
                        [splitViewController showColumn:UISplitViewControllerColumnPrimary];
                        [splitViewController.view layoutIfNeeded];
                    }];

                    UIView *container = [self feedListRevealContainerForSplitView:splitViewController];
                    if (!container) {
                        container = primaryContainer;
                    }

                    CGFloat targetWidth = CGRectGetMaxX(container.frame);
                    if (targetWidth <= 0) {
                        targetWidth = CGRectGetWidth(container.bounds);
                    }
                    if (targetWidth <= 0) {
                        targetWidth = revealWidth;
                    }
                    if (targetWidth <= 0) {
                        targetWidth = 320.0;
                    }

                    self.feedListRevealWidth = targetWidth;
                    self.feedListRevealContainer = container;
                    container.transform = CGAffineTransformMakeTranslation(-targetWidth, 0);
                } else {
                    self.feedListRevealBouncing = YES;
                }
            }

            if (self.feedListRevealActive) {
                CGFloat effectiveRevealWidth = self.feedListRevealWidth > 0 ? self.feedListRevealWidth : revealWidth;
                CGFloat clampedTranslation = MAX(0.0, MIN(translation.x, effectiveRevealWidth));
                if (self.feedListRevealBouncing) {
                    CGFloat bounceTranslation = MIN(clampedTranslation, 60.0) * 0.2;
                    self.view.transform = CGAffineTransformMakeTranslation(bounceTranslation, 0);
                } else {
                    UIView *container = self.feedListRevealContainer ?: primaryContainer;
                    container.transform = CGAffineTransformMakeTranslation(-effectiveRevealWidth + clampedTranslation, 0);
                }
            }
            break;
        }
        case UIGestureRecognizerStateEnded:
        case UIGestureRecognizerStateCancelled: {
            if (!self.feedListRevealActive) {
                break;
            }

            if (self.feedListRevealBouncing) {
                [UIView animateWithDuration:0.2
                                      delay:0
                                    options:UIViewAnimationOptionCurveEaseOut
                                 animations:^{
                    self.view.transform = CGAffineTransformIdentity;
                } completion:^(__unused BOOL finished) {
                    self.feedListRevealActive = NO;
                    self.feedListRevealBouncing = NO;
                    self.storyTitlesTable.scrollEnabled = YES;
                }];
                break;
            }

            CGFloat effectiveRevealWidth = self.feedListRevealWidth > 0 ? self.feedListRevealWidth : revealWidth;
            CGFloat clampedTranslation = MAX(0.0, MIN(translation.x, effectiveRevealWidth));
            CGPoint velocity = [gestureRecognizer velocityInView:self.view];
            // FeedDetailObjCViewController.m never commits an interrupted drag, even after it crossed the open threshold.
            BOOL shouldOpen = gestureRecognizer.state == UIGestureRecognizerStateEnded &&
                ((clampedTranslation > effectiveRevealWidth * 0.33f) || (velocity.x > 800.0f));

            UIView *container = self.feedListRevealContainer ?: primaryContainer;

            [UIView animateWithDuration:0.2
                                  delay:0
                                options:UIViewAnimationOptionCurveEaseOut
                             animations:^{
                container.transform = shouldOpen ? CGAffineTransformIdentity : CGAffineTransformMakeTranslation(-effectiveRevealWidth, 0);
            } completion:^(__unused BOOL finished) {
                if (shouldOpen) {
                    [UIView performWithoutAnimation:^{
                        splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneOverSecondary;
                        [splitViewController showColumn:UISplitViewControllerColumnPrimary];
                        [splitViewController.view layoutIfNeeded];
                    }];
                } else {
                    [UIView performWithoutAnimation:^{
                        [splitViewController showColumn:UISplitViewControllerColumnSecondary];
                        [splitViewController.view layoutIfNeeded];
                    }];
                }
                container.transform = CGAffineTransformIdentity;
                self.feedListRevealContainer = nil;
                self.feedListRevealActive = NO;
                self.feedListRevealBouncing = NO;
                self.storyTitlesTable.scrollEnabled = YES;
            }];
            break;
        }
        default:
            break;
    }
}

- (void)viewWillDisappear:(BOOL)animated {
    [super viewWillDisappear:animated];
    [self restoreContentPopGesture];

    if (self.isMovingFromParentViewController || self.isBeingDismissed) {
        id<UIViewControllerTransitionCoordinator> coordinator = self.transitionCoordinator;
        if (coordinator && coordinator.isInteractive) {
            // FeedDetailObjCViewController.m defers cancelling a pending story presentation until an interactive pop commits.
            __weak typeof(self) weakSelf = self;
            [coordinator notifyWhenInteractionChangesUsingBlock:^(id<UIViewControllerTransitionCoordinatorContext> context) {
                if (!context.isCancelled) {
                    [weakSelf.appDelegate.storyPagesViewController cancelPendingStoryPresentation];
                }
            }];
        } else {
            [appDelegate.storyPagesViewController cancelPendingStoryPresentation];
        }
    }

    [appDelegate cancelFaviconPreparation:self.storyFaviconPreparation];
    self.storyFaviconPreparation = nil;

    [self.searchField resignFirstResponder];
    [self hideTryFeedSubscribeBanner];
}

- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];
    
    [self.searchField resignFirstResponder];
    [self.appDelegate hidePopoverAnimated:YES];
    
    if (self.isMovingToParentViewController) {
        [self clearTryFeedSearchState];
        [MBProgressHUD hideHUDForView:self.view animated:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    }
}

- (CGFloat)readerToastBottomOffset {
    // FeedDetailObjCViewController.m floats 6F toasts 10pt above the bottom StoryTitlesHeaderBar when active.
    if (self.storyTitlesHeaderBar &&
        self.storyTitlesHeaderBar.usesFloatingBottomBar &&
        !self.storyTitlesHeaderBar.headerContainer.hidden) {
        UIView *bar = self.storyTitlesHeaderBar.headerContainer;
        if (bar.window && !CGRectIsEmpty(bar.bounds)) {
            CGRect barFrame = [bar convertRect:bar.bounds toView:self.view];
            CGFloat safeBottomY = CGRectGetMaxY(self.view.safeAreaLayoutGuide.layoutFrame);
            CGFloat barTopAboveSafeBottom = safeBottomY - CGRectGetMinY(barFrame);
            if (barTopAboveSafeBottom > 0.0) {
                return barTopAboveSafeBottom + 10.0;
            }
        }
        return 54.0;
    }
    return 14.0;
}

- (UIColor *)readerToastAccentColor {
    if (!storiesCollection.isRiverView && storiesCollection.activeFeed) {
        return [StoryHeaderLayout siteUIColorForFeed:storiesCollection.activeFeed];
    }
    return nil;
}

- (void)fadeSelectedCell {
    [self fadeSelectedCell:YES];
}

- (void)fadeSelectedCell:(BOOL)deselect {
    if (self.isLegacyTable) {
        if (!self.pendingNotificationAnchorHash &&
            [self.notificationSelectionAnchorHash isEqualToString:appDelegate.activeStory[@"story_hash"]]) {
            self.pendingNotificationAnchorHash = self.notificationSelectionAnchorHash;
            self.pendingNotificationAnchorOffset = self.notificationSelectionAnchorOffset;
        }
        [self reloadTable];
        
        NSInteger location = storiesCollection.locationOfActiveStory;
        NSIndexPath *indexPath = [self indexPathForStoryLocation:location];
        
        if (indexPath && location >= 0 && self.view.window != nil) {
            [self tableView:self.storyTitlesTable selectRowAtIndexPath:indexPath animated:NO];
            if (deselect) {
                self.isFadingTable = YES;
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW,  0.1 * NSEC_PER_SEC),
                               dispatch_get_main_queue(), ^(void) {
                    [self tableView:self.storyTitlesTable deselectRowAtIndexPath:indexPath animated:YES];
                    self.isFadingTable = NO;
                });
            }
        }
    } else {
        [self reload];
    }
    
    if (deselect) {
        appDelegate.activeStory = nil;
    }
}

- (void)setUserAvatarLayout:(UIInterfaceOrientation)orientation {
    if (self.isPhoneOrCompact && storiesCollection.isSocialView) {
        if (UIInterfaceOrientationIsPortrait(orientation)) {
            NBBarButtonItem *avatar = (NBBarButtonItem *)titleImageBarButton.customView;
            CGRect buttonFrame = avatar.frame;
            buttonFrame.size = CGSizeMake(32, 32);
            avatar.frame = buttonFrame;
        } else {
            NBBarButtonItem *avatar = (NBBarButtonItem *)titleImageBarButton.customView;
            CGRect buttonFrame = avatar.frame;
            buttonFrame.size = CGSizeMake(28, 28);
            avatar.frame = buttonFrame;
        }
    }
}

- (BOOL)isPhoneOrCompact {
    if (self.appDelegate.detailViewController) {
        return self.appDelegate.detailViewController.isPhoneOrCompact;
    }
    return [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone || self.appDelegate.isCompactWidth;
}

#pragma mark -
#pragma mark State Restoration

- (void)encodeRestorableStateWithCoder:(NSCoder *)coder {
    [super encodeRestorableStateWithCoder:coder];
    
    [coder encodeObject:appDelegate.storiesCollection.activeFolder forKey:@"folder"];
    
    if (appDelegate.storiesCollection.activeFeed != nil) {
        [coder encodeObject:[NSString stringWithFormat:@"%@", appDelegate.storiesCollection.activeFeed[@"id"]] forKey:@"feed_id"];
    }
}

- (void)decodeRestorableStateWithCoder:(NSCoder *)coder {
    [super decodeRestorableStateWithCoder:coder];
    
    NSString *folder = [coder decodeObjectOfClass:[NSString class] forKey:@"folder"];
    NSString *feedID = [coder decodeObjectOfClass:[NSString class] forKey:@"feed_id"];
    
    if (folder != nil || feedID != nil) {
        self.restoringFolder = folder;
        self.restoringFeedID = feedID;
    }
}

- (void)finishedLoadingFeedsNotification:(NSNotification *)notification {
    if (self.restoringFeedID.length > 0) {
        NSDictionary *feed = [appDelegate getFeed:self.restoringFeedID];
        BOOL isSocial = [appDelegate isSocialFeed:self.restoringFeedID];
        
        if (feed != nil) {
            appDelegate.storiesCollection.isSocialView = isSocial;
            appDelegate.storiesCollection.activeFeed = feed;
            [appDelegate loadFeedDetailView:NO];
            [self viewWillAppear:NO];
        }
    } else if (self.restoringFolder.length > 0) {
        NSString *folder = self.restoringFolder;
        NSInteger index = [appDelegate.dictFoldersArray indexOfObject:folder];
        
        if (index != NSNotFound && index > NewsBlurTopSectionAllStories) {
            folder = [NSString stringWithFormat:@"%@", @(index)];
        }
        
        [appDelegate loadRiverFeedDetailView:(FeedDetailViewController *)self withFolder:folder];
        [self viewWillAppear:NO];
    }
    
    self.restoringFolder = nil;
    self.restoringFeedID = 0;
}

#pragma mark -
#pragma mark Siri Shortcuts

- (void)gotoFolder:(NSString *)folder feedID:(NSString *)feedID {
    self.restoringFolder = folder;
    self.restoringFeedID = feedID;
}

#pragma mark -
#pragma mark Initialization

- (void)resetFeedDetail {
    [self.storyLoadingCell endAnimation];
    self.storyLoadingCell = nil;
    [self resetNotificationStoryLookup];
    self.deferredLoadStoryCount = 0;
    self.firstPageLoad = nil;
    self.restoringFirstPageViewport = NO;
    self.reconcilingFirstPageArticle = NO;
    self.retainedFirstPageStoryHash = nil;
    self.retainedFirstPageNeighbors = nil;
    if ([self respondsToSelector:@selector(resetDailyBriefingState)]) {
        [(FeedDetailViewController *)self resetDailyBriefingState];
    }

    [self hideTryFeedSubscribeBanner];
    appDelegate.hasLoadedFeedDetail = NO;
    self.navigationItem.titleView = nil;
    self.pageFetching = NO;
    self.pageFinished = NO;
    self.dashboardAwaitingFinish = YES;
    self.isOnline = YES;
    self.isShowingFetching = NO;
    self.cameFromFeedsList = YES;
    self.scrollingMarkReadRow = NSNotFound;
    [self.currentFetchTask cancel];
    self.currentFetchTask = nil;
    self.fetchRequestId++;
    // FeedDetailObjCViewController.m cancels the old source's pending Next action with its page request.
    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    if (pages.waitingForNextUnreadFromServer) {
        pages.waitingForNextUnreadFromServer = NO;
        [pages.loadingIndicator stopAnimating];
        pages.circularProgressView.hidden = NO;
        pages.buttonNext.enabled = YES;
    }
    appDelegate.activeStory = nil;
    self.visibleStoryRows = nil;
    if ([self respondsToSelector:@selector(resetPendingReloadsForFeedChange)]) {
        [(FeedDetailViewController *)self resetPendingReloadsForFeedChange];
    }
    [self clearStoryRenderCaches];
    [storiesCollection setStories:nil];
    [storiesCollection setFeedUserProfiles:nil];
    storiesCollection.storyCount = 0;
    if (storiesCollection && self.isViewLoaded && self.storyTitlesTable) {
        [self reloadImmediately];
    }
    [appDelegate.storyPagesViewController resetPages];
    [appDelegate.storyPagesViewController hidePages];
    
    if (appDelegate.isDashboard) {
        storiesCollection.inSearch = appDelegate.storiesCollection.inSearch;
        storiesCollection.searchQuery = appDelegate.storiesCollection.searchQuery;
        storiesCollection.savedSearchQuery = appDelegate.storiesCollection.savedSearchQuery;
        [self.searchField setText:storiesCollection.searchQuery ?: @""];
    } else {
        storiesCollection.inSearch = NO;
        storiesCollection.searchQuery = nil;
        storiesCollection.savedSearchQuery = nil;
        [self.searchField setText:@""];
        [TimelessReadsStore shared].searchQuery = @"";
    }
    [self hideFetchingBanner];
    [appDelegate.cacheImagesOperationQueue cancelAllOperations];
    [self resetStoryImageRequests];
//    [self reload];
}

- (void)reloadStories {
    [self resetNotificationStoryLookup];
    self.deferredLoadStoryCount = 0;
    self.firstPageLoad = nil;
    self.restoringFirstPageViewport = NO;
    self.reconcilingFirstPageArticle = NO;
    self.retainedFirstPageStoryHash = nil;
    self.retainedFirstPageNeighbors = nil;
    appDelegate.hasLoadedFeedDetail = NO;
    appDelegate.activeStory = nil;
    [storiesCollection setStories:nil];
    [storiesCollection setFeedUserProfiles:nil];
    storiesCollection.storyCount = 0;
    storiesCollection.activeClassifiers = [NSMutableDictionary dictionary];
    storiesCollection.activePopularAuthors = [NSArray array];
    storiesCollection.activePopularTags = [NSArray array];
    self.pageFetching = NO;
    self.pageFinished = NO;
    self.dashboardAwaitingFinish = YES;
    self.isOnline = YES;
    self.isShowingFetching = NO;
    [self.currentFetchTask cancel];
    self.currentFetchTask = nil;
    self.fetchRequestId++;
    self.visibleStoryRows = nil;
    [self clearStoryRenderCaches];

    if (storiesCollection.isRiverView) {
        [self fetchRiverPage:1 withCallback:nil];
    } else {
        [self fetchFeedDetail:1 withCallback:nil];
    }
    
    [self reload];
    
    if (self.isLegacyTable) {
        [storyTitlesTable scrollRectToVisible:CGRectMake(0, [self storyTitlesHiddenHeaderHeight], 1, 1) animated:YES];
    }
}

- (void)clearStoryRenderCaches {
    [appDelegate cancelFaviconPreparation:self.storyFaviconPreparation];
    self.storyFaviconPreparation = nil;
    [self.storyThumbnailPrefetcher cancelAll];
    [self.storyPreviewPrefetchOperation cancel];
    [_storyTextLayoutCache removeAllLayouts];
    self.storyTextLayoutPrefetchRows = nil;
    self.storyPendingAppendLayoutRows = nil;
    self.storyPreviewPrefetchDeferredRows = nil;
    self.storyRenderCacheGeneration += 1;
    self.storyRowHeightCache = nil;
    self.renderedStoryLocationIds = nil;
    self.renderedStoryAppendContext = nil;
    [self.storyPreviewTextCache removeAllObjects];
    [self.storyHeightCache removeAllObjects];
}

- (NSString *)storyRenderCacheKeyForStory:(NSDictionary *)story location:(NSInteger)location {
    id storyHash = story[@"story_hash"];
    if ([storyHash isKindOfClass:[NSString class]] && [storyHash length]) {
        return storyHash;
    }

    return [NSString stringWithFormat:@"story-location-%ld", (long)location];
}

- (NSString *)cachedPreviewTextForStory:(NSDictionary *)story location:(NSInteger)location {
    NSString *cacheKey = [self storyRenderCacheKeyForStory:story location:location];
    NSString *cachedPreviewText = self.storyLayoutPreviewOverrides[cacheKey] ?: [self.storyPreviewTextCache objectForKey:cacheKey];
    if (cachedPreviewText) {
        return cachedPreviewText;
    }

    NSString *content = [self normalizedPreviewTextForStory:story];
    [self.storyPreviewTextCache setObject:content forKey:cacheKey];

    return content;
}

- (NSString *)normalizedPreviewTextForStory:(NSDictionary *)story {
    NSString *content = nil;
    if (storiesCollection.isDailyBriefing &&
        [story[@"daily_briefing_preview_text"] isKindOfClass:[NSString class]]) {
        content = story[@"daily_briefing_preview_text"];
    } else {
        content = [[[[story objectForKey:@"story_content"] convertHTML] stringByDecodingXMLEntities] stringByDecodingHTMLEntities];
    }

    if (![content isKindOfClass:[NSString class]]) {
        content = @"";
    }
    if ([content length] > 500) {
        content = [content substringToIndex:500];
    }

    return [content stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
}

- (void)warmStoryPreviewCacheAroundLocation:(NSInteger)location {
    if (self.textSize == FeedDetailTextSizeTitleOnly || !storiesCollection.storyLocationsCount) {
        return;
    }

    NSInteger storyCount = storiesCollection.storyLocationsCount;
    NSInteger centerLocation = location;
    if (centerLocation == NSNotFound || centerLocation < 0 || centerLocation >= storyCount) {
        centerLocation = 0;
    }

    NSInteger startLocation = MAX(0, centerLocation - 40);
    NSInteger endLocation = MIN(storyCount - 1, centerLocation + 160);
    NSMutableArray<NSDictionary *> *storiesToWarm = [NSMutableArray array];
    NSMutableArray<NSString *> *cacheKeys = [NSMutableArray array];

    for (NSInteger storyLocation = startLocation; storyLocation <= endLocation; storyLocation++) {
        NSDictionary *story = [self getStoryAtLocation:storyLocation];
        if (!story) {
            continue;
        }

        NSString *cacheKey = [self storyRenderCacheKeyForStory:story location:storyLocation];
        if ([self.storyPreviewTextCache objectForKey:cacheKey]) {
            continue;
        }

        [storiesToWarm addObject:story];
        [cacheKeys addObject:cacheKey];
    }

    if (!storiesToWarm.count) {
        return;
    }

    NSUInteger generation = self.storyRenderCacheGeneration;
    __weak typeof(self) weakSelf = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSMutableArray<NSArray<NSString *> *> *previewEntries = [NSMutableArray arrayWithCapacity:storiesToWarm.count];

        for (NSUInteger index = 0; index < storiesToWarm.count; index++) {
            NSDictionary *story = storiesToWarm[index];
            NSString *content = [weakSelf normalizedPreviewTextForStory:story];
            [previewEntries addObject:@[cacheKeys[index], content ?: @""]];
        }

        dispatch_async(dispatch_get_main_queue(), ^{
            if (!weakSelf || weakSelf.storyRenderCacheGeneration != generation) {
                return;
            }

            for (NSArray<NSString *> *entry in previewEntries) {
                [weakSelf.storyPreviewTextCache setObject:entry[1] forKey:entry[0]];
            }
            if (weakSelf.storyTextLayoutPrefetchRows.count) {
                [weakSelf tableView:weakSelf.storyTitlesTable prefetchRowsAtIndexPaths:weakSelf.storyTextLayoutPrefetchRows];
            }
            if (weakSelf.storyPendingAppendLayoutRows.count) {
                NSArray<NSIndexPath *> *pendingRows = weakSelf.storyPendingAppendLayoutRows;
                weakSelf.storyPendingAppendLayoutRows = nil;
                [weakSelf prepareStoryTextLayoutsForRows:pendingRows preparedPreviews:nil];
            }
        });
    });
}

- (void)warmMissingPrefetchedStoryPreviews {
    [self warmMissingStoryPreviewsForRows:self.storyTextLayoutPrefetchRows];
}

- (void)warmMissingStoryPreviewsForRows:(NSArray<NSIndexPath *> *)indexPaths {
    if (self.textSize == FeedDetailTextSizeTitleOnly) return;
    if (self.storyPreviewPrefetchOperation) {
        NSMutableSet<NSIndexPath *> *deferredRows = [self.storyPreviewPrefetchDeferredRows mutableCopy] ?: [NSMutableSet set];
        [deferredRows addObjectsFromArray:indexPaths ?: @[]];
        [deferredRows intersectSet:[NSSet setWithArray:self.storyTextLayoutPrefetchRows ?: @[]]];
        self.storyPreviewPrefetchDeferredRows = deferredRows;
        return;
    }

    NSMutableArray<NSDictionary *> *snapshots = [NSMutableArray array];
    NSUInteger snapshotCost = 0;
    const NSUInteger costLimit = 4 * 1024 * 1024;
    for (NSIndexPath *path in indexPaths) {
        if (snapshots.count == 24) break;
        NSDictionary *descriptor = [self storyRowDescriptorForIndexPath:path];
        if (!descriptor || [descriptor[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeStory) continue;
        NSInteger location = [self storyLocationForIndexPath:path];
        NSDictionary *story = [self getStoryAtLocation:location];
        if (!story) continue;
        NSString *cacheKey = [self storyRenderCacheKeyForStory:story location:location];
        if (self.storyLayoutPreviewOverrides[cacheKey] || [self.storyPreviewTextCache objectForKey:cacheKey]) continue;
        NSString *source = [story[@"story_content"] isKindOfClass:[NSString class]] ? story[@"story_content"] : @"";
        NSUInteger cost = (source.length + cacheKey.length) * sizeof(unichar) + 256;
        if (cost > costLimit - snapshotCost) continue;
        snapshotCost += cost;
        [snapshots addObject:@{@"path": path, @"location": @(location),
                              @"key": [cacheKey copy], @"source": [source copy]}];
    }
    if (!snapshots.count) return;

    if (!self.storyPreviewPrefetchQueue) {
        self.storyPreviewPrefetchQueue = [[NSOperationQueue alloc] init];
        self.storyPreviewPrefetchQueue.name = @"com.newsblur.story-preview-prefetch";
        self.storyPreviewPrefetchQueue.maxConcurrentOperationCount = 1;
        self.storyPreviewPrefetchQueue.qualityOfService = NSQualityOfServiceUserInitiated;
    }
    // FeedDetailObjCViewController.m reserves one batch until publication; subsequent requests retain only 24 paths.
    NSBlockOperation *operation = [[NSBlockOperation alloc] init];
    self.storyPreviewPrefetchOperation = operation;
    self.storyPreviewPrefetchActiveRows = [NSSet setWithArray:[snapshots valueForKey:@"path"]];
    NSSet<NSIndexPath *> *requestedRowsAtStart = [NSSet setWithArray:self.storyTextLayoutPrefetchRows];
    NSSet<NSIndexPath *> *attemptedRows = self.storyPreviewPrefetchActiveRows;
    NSMutableSet<NSIndexPath *> *remainingRows = [NSMutableSet setWithArray:indexPaths];
    [remainingRows minusSet:attemptedRows];
    NSUInteger generation = self.storyRenderCacheGeneration;
    __weak typeof(self) weakSelf = self;
    __weak NSBlockOperation *weakOperation = operation;
    __block NSArray<NSDictionary *> *pendingSnapshots = snapshots;
    __block NSArray<NSDictionary *> *preparedEntries = nil;
    [operation addExecutionBlock:^{
        NSMutableArray<NSDictionary *> *entries = [NSMutableArray array];
        for (NSDictionary *snapshot in pendingSnapshots) {
            if (weakOperation.cancelled) break;
            @autoreleasepool {
                NSString *preview = [weakSelf normalizedPreviewTextForStory:@{@"story_content": snapshot[@"source"]}];
                NSMutableDictionary *entry = [snapshot mutableCopy];
                entry[@"preview"] = preview ?: @"";
                [entries addObject:entry];
            }
        }
        preparedEntries = entries;
        pendingSnapshots = nil;
    }];
    operation.completionBlock = ^{
        dispatch_async(dispatch_get_main_queue(), ^{
            __strong typeof(weakSelf) owner = weakSelf;
            NSBlockOperation *finishedOperation = weakOperation;
            if (!owner || owner.storyPreviewPrefetchOperation != finishedOperation) return;
            NSMutableArray<NSIndexPath *> *preparedRows = [NSMutableArray array];
            NSMutableDictionary<NSString *, NSString *> *preparedPreviews = [NSMutableDictionary dictionary];
            NSMutableSet<NSIndexPath *> *retryRows = [NSMutableSet setWithArray:owner.storyTextLayoutPrefetchRows ?: @[]];
            if (owner.storyRenderCacheGeneration == generation) [retryRows minusSet:requestedRowsAtStart];
            if (owner.storyPreviewPrefetchDeferredRows) [retryRows unionSet:owner.storyPreviewPrefetchDeferredRows];
            owner.storyPreviewPrefetchDeferredRows = nil;
            if (owner.storyRenderCacheGeneration == generation) {
                [retryRows unionSet:remainingRows];
                if (finishedOperation.cancelled) {
                    [retryRows unionSet:attemptedRows];
                }
                for (NSDictionary *entry in preparedEntries) {
                    NSIndexPath *path = entry[@"path"];
                    if (![owner.storyTextLayoutPrefetchRows containsObject:path]) continue;
                    NSInteger location = [owner storyLocationForIndexPath:path];
                    if (location != [entry[@"location"] integerValue]) {
                        [retryRows addObject:path];
                        continue;
                    }
                    NSDictionary *story = [owner getStoryAtLocation:location];
                    if (!story) continue;
                    NSString *source = [story[@"story_content"] isKindOfClass:[NSString class]] ? story[@"story_content"] : @"";
                    NSString *cacheKey = [owner storyRenderCacheKeyForStory:story location:location];
                    if (![cacheKey isEqualToString:entry[@"key"]] || ![source isEqualToString:entry[@"source"]]) {
                        [retryRows addObject:path];
                        continue;
                    }
                    [owner.storyPreviewTextCache setObject:entry[@"preview"] forKey:cacheKey];
                    preparedPreviews[cacheKey] = entry[@"preview"];
                    [preparedRows addObject:path];
                    [retryRows removeObject:path];
                }
                // FeedDetailObjCViewController.m consumes this result even when NSCache rejects it; the next draw's layout stays prepared.
                [owner prepareStoryTextLayoutsForRows:preparedRows preparedPreviews:preparedPreviews];
            }
            pendingSnapshots = nil;
            preparedEntries = nil;
            owner.storyPreviewPrefetchOperation = nil;
            owner.storyPreviewPrefetchActiveRows = nil;
            // FeedDetailObjCViewController.m retries only newer requests or changed input, never an unchanged rejected cache write.
            NSMutableArray<NSIndexPath *> *currentRetryRows = [NSMutableArray array];
            for (NSIndexPath *path in owner.storyTextLayoutPrefetchRows) {
                if ([retryRows containsObject:path]) [currentRetryRows addObject:path];
            }
            [owner warmMissingStoryPreviewsForRows:currentRetryRows];
        });
    };
    [self.storyPreviewPrefetchQueue addOperation:operation];
}

- (void)beginOfflineTimer {
    if (self.storiesCollection.isInfrequent) {
        return;
    }

    // NewsBlurAppDelegate.m flushes queued reads and saves before page one. Time only the
    // request itself so a slow sync cannot switch the reader offline before its first GET.
    NSUInteger requestId = self.fetchRequestId;
    NSURLSessionDataTask *task = self.currentFetchTask;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        if (requestId != self.fetchRequestId || task != self.currentFetchTask ||
            !self.pageFetching || self.firstPageLoad.pending) return;
        if ([self respondsToSelector:@selector(isAutomaticallyRefreshingTryFeed)] &&
            [(FeedDetailViewController *)self isAutomaticallyRefreshingTryFeed]) return;
        if (!self.storiesCollection.storyLocationsCount && !self.pageFinished &&
            self.storiesCollection.feedPage == 1 && self.isOnline) {
            self.isShowingFetching = YES;
            self.isOnline = NO;
            [self showFetchingBanner:[NBLocalization text:@"Fetching recent stories..."] isOffline:NO];
            [self loadOfflineStories];
        }
    });
}

- (void)cacheImagesForStories:(NSArray *)stories {
    NSBlockOperation *cacheImagesOperation = [NSBlockOperation blockOperationWithBlock:^{
        AFHTTPSessionManager *manager = [AFHTTPSessionManager manager];
        [manager.requestSerializer setTimeoutInterval:5];
        manager.responseSerializer = [AFImageResponseSerializer serializer];

        for (NSDictionary *story in stories) {
            NSString *storyHash = story[@"story_hash"];
            NSArray *imageURLs = story[@"image_urls"];
            [self cacheImageURLs:imageURLs forStoryHash:storyHash withManager:manager];

            NSArray *clusterStories = [story[@"cluster_stories"] isKindOfClass:[NSArray class]] ? story[@"cluster_stories"] : nil;
            for (NSDictionary *clusterStory in clusterStories) {
                NSString *clusterStoryHash = clusterStory[@"story_hash"];
                NSArray *clusterImageURLs = clusterStory[@"image_urls"];
                if (!clusterStoryHash.length || !clusterImageURLs.count) {
                    continue;
                }

                [self cacheImageURLs:clusterImageURLs forStoryHash:clusterStoryHash withManager:manager];
            }
        }
    }];
    [cacheImagesOperation setQualityOfService:NSQualityOfServiceUtility];
    [cacheImagesOperation setQueuePriority:NSOperationQueuePriorityLow];
    [appDelegate.cacheImagesOperationQueue addOperation:cacheImagesOperation];
}

- (void)cacheImageURLs:(NSArray *)imageURLs forStoryHash:(NSString *)storyHash withManager:(AFHTTPSessionManager *)manager {
    if (!storyHash.length) {
        return;
    }

    UIImage *cachedImage = [self.appDelegate cachedImageForStoryHash:storyHash];
    if (!imageURLs.count) {
        @synchronized (self) {
            [self.pendingStoryImageRequests removeObjectForKey:storyHash];
            [self.completedStoryImageSources removeObjectForKey:storyHash];
            if ([imageURLs isKindOfClass:[NSArray class]]) {
                [self.appDelegate removeCachedStoryImageForStoryHash:storyHash];
            }
        }
        [self.appDelegate cacheStoryImagePlaceholder:storyHash];
        if (cachedImage && imageURLs) {
            dispatch_async(dispatch_get_main_queue(), ^{
                [self showImageForStoryHash:storyHash];
            });
        }
        return;
    }

    @synchronized (self) {
        if (!self.completedStoryImageSources) {
            self.completedStoryImageSources = [[NSCache alloc] init];
            self.completedStoryImageSources.countLimit = 1024;
            self.pendingStoryImageRequests = [NSMutableDictionary dictionary];
        }

        if (cachedImage && [[self.completedStoryImageSources objectForKey:storyHash] isEqualToArray:imageURLs] &&
            [self.appDelegate cachedStoryImageForStoryHash:storyHash matchesSourceURLs:imageURLs]) {
            [self.appDelegate storyImageRequestForStoryHash:storyHash sourceURLs:imageURLs minimumRevision:self.storyImageRefreshRevision];
            [self.pendingStoryImageRequests removeObjectForKey:storyHash];
            return;
        }

        NSDictionary *pendingRequest = self.pendingStoryImageRequests[storyHash];
        if ([pendingRequest[@"urls"] isEqualToArray:imageURLs] &&
            [self.appDelegate isCurrentStoryImageRequest:pendingRequest[@"source_request"]]) {
            return;
        }

        NSDictionary *sourceRequest = [self.appDelegate storyImageRequestForStoryHash:storyHash sourceURLs:imageURLs minimumRevision:self.storyImageRefreshRevision];
        self.pendingStoryImageRequests[storyHash] = @{@"story_hash": storyHash, @"urls": [imageURLs copy], @"source_request": sourceRequest};
    }

    // FeedDetailObjCViewController.m: keep the current thumbnail during its first
    // session refresh or a changed source URL, then reuse successful/pending sources.
    [self.appDelegate cacheStoryImagePlaceholder:storyHash];
    [self getFirstImage:imageURLs forStoryHash:storyHash withManager:manager];
}

- (void)getFirstImage:(NSArray *)storyImageUrls forStoryHash:(NSString *)storyHash withManager:(AFHTTPSessionManager *)manager {
    NSDictionary *request;
    @synchronized (self) {
        request = self.pendingStoryImageRequests[storyHash];
    }

    if ([request[@"urls"] isEqualToArray:storyImageUrls]) {
        [self downloadFirstImage:storyImageUrls forRequest:request withManager:manager];
    }
}

- (void)downloadFirstImage:(NSArray *)storyImageUrls forRequest:(NSDictionary *)request withManager:(AFHTTPSessionManager *)manager {
    NSString *storyHash = request[@"story_hash"];
    @synchronized (self) {
        if (self.pendingStoryImageRequests[storyHash] != request) {
            return;
        }
        if (![self.appDelegate isCurrentStoryImageRequest:request[@"source_request"]]) {
            [self.pendingStoryImageRequests removeObjectForKey:storyHash];
            return;
        }
    }
    NSString *storyImageUrl = [[storyImageUrls firstObject] stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLQueryAllowedCharacterSet]];
    
    if (storyImageUrl == nil || [storyImageUrl hasPrefix:@"http://data:image"]) {
        [self finishStoryImageRequest:request withImage:nil];
        return;
    }
    
    [manager GET:storyImageUrl parameters:nil progress:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0ul);
        dispatch_async(queue, ^{
            UIImage *image = (UIImage *)responseObject;

            if (!image || image.size.height < 50 || image.size.width < 50) {
                if (storyImageUrls.count > 1) {
                    NSArray *remainingImageUrls = [storyImageUrls subarrayWithRange:NSMakeRange(1, storyImageUrls.count - 1)];
                    [self downloadFirstImage:remainingImageUrls forRequest:request withManager:manager];
                } else {
                    [self finishStoryImageRequest:request withImage:nil];
                }
                return;
            }
            
            CGSize maxImageSize = CGSizeMake(300, 300);
            image = [image imageByScalingAndCroppingForSize:maxImageSize];
            [self finishStoryImageRequest:request withImage:image];
        });
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"getFirstImage for %@ error: %@", storyHash, error);  // log
        
        if (storyImageUrls.count > 1) {
            NSArray *remainingImageUrls = [storyImageUrls subarrayWithRange:NSMakeRange(1, storyImageUrls.count - 1)];
            [self downloadFirstImage:remainingImageUrls forRequest:request withManager:manager];
        } else {
            [self finishStoryImageRequest:request withImage:nil];
        }
    }];
}

- (void)finishStoryImageRequest:(NSDictionary *)request withImage:(UIImage *)image {
    NSString *storyHash = request[@"story_hash"];
    @synchronized (self) {
        if (self.pendingStoryImageRequests[storyHash] != request) {
            return;
        }

        [self.pendingStoryImageRequests removeObjectForKey:storyHash];
        if (!image) {
            return;
        }

        if (![self.appDelegate cacheStoryImage:image forRequest:request[@"source_request"]]) {
            return;
        }
        [self.completedStoryImageSources setObject:request[@"urls"] forKey:storyHash];
    }

    dispatch_async(dispatch_get_main_queue(), ^{
        [self showImageForStoryHash:storyHash];
    });
}

- (void)resetStoryImageRequests {
    @synchronized (self) {
        [self.pendingStoryImageRequests removeAllObjects];
    }
}

- (void)resetStoryImageSources {
    @synchronized (self) {
        // FeedDetailObjCViewController.m refreshes unchanged URLs explicitly while retaining their visible bitmap.
        self.storyImageRefreshRevision = [self.appDelegate beginStoryImageSourceRefresh];
        [self.pendingStoryImageRequests removeAllObjects];
        [self.completedStoryImageSources removeAllObjects];
    }
}

- (void)showImageForStoryHash:(NSString *)storyHash {
    if (self.view.window == nil) {
        return;
    }

    if (!self.isLegacyTable) {
        [self reload];
        return;
    }
    
    for (FeedDetailTableCell *cell in [self.storyTitlesTable visibleCells]) {
        if (![cell isKindOfClass:[FeedDetailTableCell class]]) continue;
        if ([cell.storyHash isEqualToString:storyHash]) {
            NSIndexPath *indexPath = [self.storyTitlesTable indexPathForCell:cell];
            NSInteger numberOfRows = [self.storyTitlesTable numberOfRowsInSection:0];
            
            if (indexPath.row >= numberOfRows) {
                NSLog(@"⚠️ row %@ is greater than the number of rows: %@", @(indexPath.row), @(numberOfRows));  // log
                continue;
            }
            
            CGFloat currentHeight = CGRectGetHeight(cell.bounds);
            if (self.storyRowHeightCache) {
                for (NSInteger state = 0; state < 8; state++) {
                    [self.storyRowHeightCache removeObjectForKey:[self storyRowHeightKeyForRow:indexPath.row state:state]];
                }
            }
            CGFloat expectedHeight = [self tableView:self.storyTitlesTable heightForRowAtIndexPath:indexPath];
            if (fabs(currentHeight - expectedHeight) < 0.5f) {
                // FeedDetailObjCViewController.m repaints in place when a newly loaded thumbnail preserves row height,
                // avoiding UITableView reloadRows layout jitter and cell rebuilds during scrolling.
                [cell setNeedsDisplay];
            } else {
                [self reloadIndexPath:indexPath withRowAnimation:UITableViewRowAnimationNone];
            }
            break;
        }
    }
}

- (void)flashInfrequentStories {
    NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
    NSInteger infrequent = [prefs integerForKey:@"infrequent_stories_per_month"];
    [MBProgressHUD hideHUDForView:self.storyTitlesTable animated:NO];
    NSString *title = [NSString stringWithFormat:@"< %@", [NBLocalization plural:@"%@ stories/month" count:@(infrequent)]];
    // FeedDetailObjCViewController.m shows the infrequent-stories threshold in the unified 6F Top Band-Strip card.
    [ReaderToastCardView showInView:self.view
                              title:title
                           subtitle:nil
                              style:ReaderToastStyleInfo
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:1.1
                       bottomOffset:[self readerToastBottomOffset]];
}

#pragma mark -
#pragma mark Regular and Social Feeds

- (NSString *)feedRequestURLForPage:(int)page {
    NSString *theFeedDetailURL;
    if (storiesCollection.isSocialView) {
        theFeedDetailURL = [NSString stringWithFormat:@"%@/social/stories/%@/?page=%d",
                            self.appDelegate.url,
                            [storiesCollection.activeFeed objectForKey:@"user_id"],
                            page];
    } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/starred_stories/?page=%d&v=2&highlights=true",
                            self.appDelegate.url,
                            page];
    } else if (storiesCollection.isSavedView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/starred_stories/?page=%d&v=2&tag=%@",
                            self.appDelegate.url,
                            page,
                            [storiesCollection.activeSavedStoryTag urlEncode]];
    } else if (storiesCollection.isReadView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/read_stories/?page=%d&v=2",
                            self.appDelegate.url,
                            page];
    } else {
        theFeedDetailURL = [NSString stringWithFormat:@"%@/reader/feed/%@/?include_hidden=true&page=%d",
                            self.appDelegate.url,
                            [storiesCollection.activeFeed objectForKey:@"id"],
                            page];
    }

    theFeedDetailURL = [NSString stringWithFormat:@"%@&order=%@",
                        theFeedDetailURL,
                        [storiesCollection activeOrder]];
    // FeedDetailObjCViewController.m: a page of a list in relevance order names its snapshot and cursor, and nothing
    // otherwise (RelevanceOrder.swift).
    theFeedDetailURL = [theFeedDetailURL stringByAppendingString:[RelevanceList.shared requestParametersForPage:page collection:storiesCollection]];
    theFeedDetailURL = [NSString stringWithFormat:@"%@&read_filter=%@",
                        theFeedDetailURL,
                        [storiesCollection activeReadFilter]];
    if (storiesCollection.inSearch && storiesCollection.searchQuery) {
        theFeedDetailURL = [NSString stringWithFormat:@"%@&query=%@",
                            theFeedDetailURL,
                            [storiesCollection.searchQuery stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]]];
    }
    if (page == 1 && !storiesCollection.isSocialView && !storiesCollection.isSavedView && !storiesCollection.isReadView) {
        NSString *feedId = [NSString stringWithFormat:@"%@", [storiesCollection.activeFeed objectForKey:@"id"] ?: @""];
        theFeedDetailURL = [theFeedDetailURL stringByAppendingString:[TeamFeedList.shared teamPlaceQueryParamForFeedId:feedId nativeFolder:nil]];
    }

    return theFeedDetailURL;
}

- (NSString *)riverRequestURLForPage:(int)page {
    NSString *theFeedDetailURL;

    if (storiesCollection.isSocialRiverView) {
        if ([storiesCollection.activeFolder isEqualToString:@"river_global"]) {
            theFeedDetailURL = [NSString stringWithFormat:
                                @"%@/social/river_stories/?global_feed=true&page=%d",
                                self.appDelegate.url,
                                page];

        } else {
            theFeedDetailURL = [NSString stringWithFormat:
                                @"%@/social/river_stories/?page=%d",
                                self.appDelegate.url,
                                page];
        }
    } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/starred_stories/?page=%d&v=2&highlights=true",
                            self.appDelegate.url,
                            page];
    } else if (storiesCollection.isSavedView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/starred_stories/?page=%d&v=2",
                            self.appDelegate.url,
                            page];
    } else if (storiesCollection.isReadView) {
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/read_stories/?page=%d&v=2",
                            self.appDelegate.url,
                            page];
    } else if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        return [[TimelessReadsStore shared] requestURLWithBaseURL:self.appDelegate.url
                                                           folder:storiesCollection.activeFolder
                                                             page:page
                                                            order:[storiesCollection activeOrder]
                                                       readFilter:[storiesCollection activeReadFilter]
                                                            query:(storiesCollection.inSearch ? storiesCollection.searchQuery : nil)];
    } else if ([storiesCollection.activeFolder hasPrefix:@"trending:"]) {
        NSString *trendingType = [storiesCollection.activeFolder stringByReplacingOccurrencesOfString:@"trending:" withString:@""];
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/trending_stories/?trending_type=%@&page=%d",
                            self.appDelegate.url,
                            trendingType,
                            page];
    } else {
        NSString *feeds = @"";
        if (storiesCollection.activeFolderFeeds.count) {
            feeds = [[storiesCollection.activeFolderFeeds
                      subarrayWithRange:NSMakeRange(0, MIN(storiesCollection.activeFolderFeeds.count, 800))]
                     componentsJoinedByString:@"&f="];
        }
        NSString *infrequent = @"false";
        if ([storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
            NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
            infrequent = [NSString stringWithFormat:@"%ld", (long)[prefs integerForKey:@"infrequent_stories_per_month"]];
        }
        theFeedDetailURL = [NSString stringWithFormat:
                            @"%@/reader/river_stories/?include_hidden=true&f=%@&page=%d&infrequent=%@",
                            self.appDelegate.url,
                            feeds,
                            page,
                            infrequent];
    }


    theFeedDetailURL = [NSString stringWithFormat:@"%@&order=%@",
                        theFeedDetailURL,
                        [storiesCollection activeOrder]];
    // FeedDetailObjCViewController.m: a page of a list in relevance order names its snapshot and cursor, and nothing
    // otherwise (RelevanceOrder.swift).
    theFeedDetailURL = [theFeedDetailURL stringByAppendingString:[RelevanceList.shared requestParametersForPage:page collection:storiesCollection]];
    theFeedDetailURL = [NSString stringWithFormat:@"%@&read_filter=%@",
                        theFeedDetailURL,
                        [storiesCollection activeReadFilter]];
    if (storiesCollection.inSearch && storiesCollection.searchQuery) {
        theFeedDetailURL = [NSString stringWithFormat:@"%@&query=%@",
                            theFeedDetailURL,
                            [storiesCollection.searchQuery stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]]];
    }
    if (page == 1 && !storiesCollection.isSocialRiverView && !storiesCollection.isSavedView && !storiesCollection.isReadView) {
        theFeedDetailURL = [theFeedDetailURL stringByAppendingString:[TeamFeedList.shared teamPlaceQueryParamForFeedId:nil nativeFolder:storiesCollection.activeFolder]];
    }

    return theFeedDetailURL;
}

// NewStoriesNewestPage.swift drops the page the list's own paging was loading, which its fresh first page replaces.
// A new request id turns that page's late callbacks into no-ops, so a cancelled page can't end the wait for the
// newest stories or land after them.
- (void)abandonPageInFlight {
    [self.currentFetchTask cancel];
    self.currentFetchTask = nil;
    self.fetchRequestId++;
    self.pageFetching = NO;
}

// NewStoriesNewestPage.swift replaced the list, first page included. The first-page load that opened the list no
// longer describes it, and once a folder's feeds widen its URL no longer matches, so later pages checked against it
// would be dropped as stale.
- (void)forgetFirstPageLoad {
    self.firstPageLoad = nil;
}

// NewStoriesNewestPage.swift requests the open list's pages exactly as opening it does.
- (NSString *)newestStoriesRequestURLForPage:(NSInteger)page {
    if (storiesCollection.isRiverView) return [self riverRequestURLForPage:(int)page];
    return [self feedRequestURLForPage:(int)page];
}

- (NSString *)normalFirstPageRequestURL {
    if (!self.isLegacyTable || self.isDashboard || self.dashboardIndex >= 0 ||
        storiesCollection.inSearch || storiesCollection.isSocialView || storiesCollection.isSocialRiverView ||
        storiesCollection.isSavedView || storiesCollection.isReadView || storiesCollection.isWidgetView ||
        storiesCollection.isDailyBriefing || storiesCollection.isTrending || storiesCollection.isInfrequent ||
        appDelegate.isSavedStoriesIntelligenceMode || appDelegate.tryFeedFeedId || appDelegate.inFindingStoryMode) return nil;
    if (storiesCollection.isRiverView) {
        if (!storiesCollection.activeFolder || [@[@"dashboard", @"notifications"] containsObject:storiesCollection.activeFolder]) return nil;
        return [self riverRequestURLForPage:1];
    }
    if (!storiesCollection.activeFeed[@"id"]) return nil;
    return [self feedRequestURLForPage:1];
}

- (NSDictionary *)firstPageSelectionSource {
    if (![self normalFirstPageRequestURL]) return nil;
    NSString *source = storiesCollection.isRiverView ?
        [@"folder:" stringByAppendingString:storiesCollection.activeFolder] :
        [NSString stringWithFormat:@"feed:%@", storiesCollection.activeFeed[@"id"]];
    return @{@"account": appDelegate.activeUsername ?: @"", @"host": appDelegate.url ?: @"", @"source": source};
}

- (void)beginExplicitFeedSelection {
    // FeedDetailObjCViewController.m identifies the source, not its changing unread feed-ID membership.
    self.explicitSelectionSource = [self firstPageSelectionSource];
}

- (StoryFirstPageLoad *)prepareCachedFirstPage {
    NSString *url = [self normalFirstPageRequestURL];
    StoryFirstPageRequest *request = [[StoryFirstPageRequest alloc] initWithAccount:appDelegate.activeUsername host:appDelegate.url url:url];
    NSDictionary *previousSource = self.explicitSelectionSource;
    self.explicitSelectionSource = nil;
    if (!request) { self.firstPageLoad = nil; return nil; }
    StoryFirstPageCache *cache = StoryFirstPageCache.shared;
    StoryFirstPageLoad *load = [[StoryFirstPageLoad alloc] initWithRequest:request revision:cache.newRevision generation:self.fetchRequestId];
    self.firstPageLoad = load;
    storiesCollection.feedPage = 1;
    load.defersSnapshotUntilOffline = [previousSource isEqualToDictionary:[self firstPageSelectionSource]];
    // FeedDetailObjCViewController.m treats tapping the same source as a fresh selection, without replaying its old list.
    if (!load.defersSnapshotUntilOffline) [self loadCachedFirstPage:load fallbackToOffline:NO];
    return load;
}

- (void)loadCachedFirstPage:(StoryFirstPageLoad *)load fallbackToOffline:(BOOL)fallbackToOffline {
    StoryFirstPageCache *cache = StoryFirstPageCache.shared;
    __weak typeof(self) weakSelf = self;
    [self lookupFirstPageRequest:load.request completion:^(StoryFirstPageSnapshot *snapshot) {
        typeof(self) self = weakSelf;
        if (!self || ![self isCurrentFirstPageLoad:load] || load.authoritativeReceived ||
            (!load.pending && !(fallbackToOffline && !self.isOnline))) return;
        if (!snapshot) {
            if (fallbackToOffline) [self loadOfflineStories];
            return;
        }
        NSDictionary *response = [cache responseForSnapshot:snapshot provisional:YES];
        NSArray *cachedStories = response[@"stories"];
        if (!cachedStories.count) {
            if (fallbackToOffline) [self loadOfflineStories];
            return;
        }
        load.displayedSnapshot = YES;
        self.restoringFirstPageViewport = YES;
        // FeedDetailObjCViewController.m installs only list-local presentation state for a provisional first page.
        if (!self.storiesCollection.activeClassifiers) self.storiesCollection.activeClassifiers = [NSMutableDictionary dictionary];
        NSDictionary *classifiers = response[@"classifiers"];
        if ([classifiers isKindOfClass:NSDictionary.class]) {
            NSDictionary *feedClassifiers = self.storiesCollection.isRiverView ? classifiers :
                @{[NSString stringWithFormat:@"%@", self.storiesCollection.activeFeed[@"id"]]: classifiers};
            for (NSString *feedId in feedClassifiers) {
                if (!self.storiesCollection.activeClassifiers[feedId]) self.storiesCollection.activeClassifiers[feedId] = feedClassifiers[feedId];
            }
        }
        self.storiesCollection.activePopularAuthors = response[@"feed_authors"];
        self.storiesCollection.activePopularTags = response[@"feed_tags"];
        [self.storiesCollection setFeedUserProfiles:response[@"user_profiles"]];
        self.storiesCollection.activeFeedStories = cachedStories;
        self.storiesCollection.storyCount = (int)cachedStories.count;
        [self.storiesCollection calculateStoryLocations];
        self.messageView.hidden = YES;
        [(FeedDetailViewController *)self resetPendingReloadsForFeedChange];
        [self reloadImmediately];
        [self.storyTitlesTable layoutIfNeeded];
        self.scrollingMarkReadRow = NSNotFound;
        self.restoringFirstPageViewport = NO;
        [self cacheImagesForStories:cachedStories];
        if (fallbackToOffline) [self testForTryFeed];
    }];
}

- (void)lookupFirstPageRequest:(StoryFirstPageRequest *)request completion:(void (^)(StoryFirstPageSnapshot *))completion {
    [StoryFirstPageCache.shared lookupRequest:request completion:completion];
}

- (BOOL)isCurrentFirstPageLoad:(StoryFirstPageLoad *)load {
    return load && self.firstPageLoad == load &&
        [load matchesWithAccount:appDelegate.activeUsername host:appDelegate.url url:[self normalFirstPageRequestURL] generation:self.fetchRequestId];
}

- (BOOL)hasRetainedFirstPageStory {
    if (self.retainedFirstPageStoryHash && [self.retainedFirstPageStoryHash isEqualToString:appDelegate.activeStory[@"story_hash"]]) return YES;
    self.retainedFirstPageStoryHash = nil;
    self.retainedFirstPageNeighbors = nil;
    return NO;
}

- (NSInteger)consumeRetainedFirstPageStoryInDirection:(NSInteger)direction {
    if (![self hasRetainedFirstPageStory]) return NSNotFound;
    NSInteger target = NSNotFound;
    for (NSInteger index = self.retainedFirstPageLocation + direction; index >= 0 && index < self.retainedFirstPageNeighbors.count; index += direction) {
        NSInteger location = [storiesCollection locationOfStoryId:self.retainedFirstPageNeighbors[index]];
        if (location >= 0) { target = location; break; }
    }
    if (target == NSNotFound && storiesCollection.storyLocationsCount > 0) {
        target = MAX(0, MIN(self.retainedFirstPageLocation + (direction < 0 ? -1 : 0), storiesCollection.storyLocationsCount - 1));
    }
    self.retainedFirstPageStoryHash = nil;
    self.retainedFirstPageNeighbors = nil;
    return target;
}

- (void)resetNotificationStoryLookup {
    [self.notificationStoryLookupTask cancel];
    self.notificationStoryLookupTask = nil;
    self.notificationStoryLookupHash = nil;
    self.notificationStoryProfiles = nil;
    self.notificationFirstPageReceived = NO;
    self.pendingNotificationAnchorHash = nil;
    self.notificationSelectionAnchorHash = nil;
}

- (void)beginNotificationStoryLookupIfNeeded {
    NSString *hash = storiesCollection.notificationStoryHash;
    if (!hash.length || self.notificationStoryLookupHash || !appDelegate.inFindingStoryMode ||
        ![appDelegate.tryFeedStoryId isEqualToString:hash]) return;
    StoriesCollection *collection = storiesCollection;
    NSString *river = collection.isRiverView ? collection.activeFolder : nil;
    NSString *feedId = river ? appDelegate.tryFeedFeedId : collection.activeFeedIdStr;
    if (!feedId.length) return;
    self.notificationStoryLookupHash = hash;
    NSString *account = [appDelegate.activeUsername copy];
    NSString *host = [appDelegate.url copy];
    NSUInteger generation = self.fetchRequestId;
    NSURLComponents *url = [NSURLComponents componentsWithString:[host stringByAppendingString:@"/reader/river_stories"]];
    url.queryItems = @[[NSURLQueryItem queryItemWithName:@"include_hidden" value:@"true"],
                       [NSURLQueryItem queryItemWithName:@"page" value:@"0"],
                       [NSURLQueryItem queryItemWithName:@"h" value:hash]];
    __weak typeof(self) weakSelf = self;
    BOOL (^isCurrent)(FeedDetailObjCViewController *) = ^BOOL(FeedDetailObjCViewController *controller) {
        return controller && controller.fetchRequestId == generation && controller.storiesCollection == collection &&
            [controller.appDelegate.activeUsername isEqualToString:account] &&
            [controller.appDelegate.url isEqualToString:host] &&
            (river ? [collection.activeFolder isEqualToString:river] : [collection.activeFeedIdStr isEqualToString:feedId]) &&
            [collection.notificationStoryHash isEqualToString:hash] &&
            [controller.notificationStoryLookupHash isEqualToString:hash];
    };
    // FeedDetailObjCViewController.m uses the existing exact-hash API without changing the visible feed context.
    self.notificationStoryLookupTask = [appDelegate GETreturningTask:url.URL.absoluteString parameters:nil success:^(NSURLSessionTask *task, id response) {
        FeedDetailObjCViewController *controller = weakSelf;
        if (!isCurrent(controller)) return;
        controller.notificationStoryLookupTask = nil;
        if (!controller.appDelegate.inFindingStoryMode || ![controller.appDelegate.tryFeedStoryId isEqualToString:hash]) return;
        NSDictionary *target = nil;
        NSArray *results = [response[@"stories"] isKindOfClass:NSArray.class] ? response[@"stories"] : @[];
        for (NSDictionary *story in results) {
            if ([story isKindOfClass:NSDictionary.class] && [story[@"story_hash"] isEqualToString:hash] &&
                [[NSString stringWithFormat:@"%@", story[@"story_feed_id"]] isEqualToString:feedId]) {
                target = story;
                break;
            }
        }
        if (!target) {
            // FeedDetailObjCViewController.m gives paginated fallback its own search window after a slow exact lookup.
            controller.appDelegate.findingStoryStartDate = [NSDate date];
            [controller fetchNextPageForCurrentViewport];
            return;
        }
        collection.notificationStory = target;
        NSDictionary *classifiers = [response[@"classifiers"] isKindOfClass:NSDictionary.class] ? response[@"classifiers"][feedId] : nil;
        if ([classifiers isKindOfClass:NSDictionary.class]) collection.activeClassifiers[feedId] = classifiers;
        controller.notificationStoryProfiles = [response[@"user_profiles"] isKindOfClass:NSArray.class] ? response[@"user_profiles"] : @[];
        [controller mergeNotificationStoryProfiles];
        if (controller.notificationFirstPageReceived) {
            [controller updateNotificationStories:^{ [collection addStories:@[]]; }];
        }
    } failure:^(NSURLSessionTask *task, NSError *error) {
        FeedDetailObjCViewController *controller = weakSelf;
        if (!isCurrent(controller)) return;
        controller.notificationStoryLookupTask = nil;
        if (error.code != NSURLErrorCancelled && controller.appDelegate.inFindingStoryMode &&
            [controller.appDelegate.tryFeedStoryId isEqualToString:hash]) {
            controller.appDelegate.findingStoryStartDate = [NSDate date];
            [controller fetchNextPageForCurrentViewport];
        }
    }];
}

- (void)updateNotificationStories:(void (^)(void))update {
    UITableView *table = self.storyTitlesTable;
    NSString *openHash = appDelegate.activeStory[@"story_hash"];
    NSIndexPath *selection = table.indexPathForSelectedRow;
    NSString *selectedHash = selection ? [self getStoryAtLocation:[self storyLocationForScrollingAtIndexPath:selection]][@"story_hash"] : nil;
    NSString *selectedChildHash = selection ? [self clusterStoryForIndexPath:selection][@"story_hash"] : nil;
    NSIndexPath *anchorPath = selection && CGRectIntersectsRect([table rectForRowAtIndexPath:selection], table.bounds) ? selection :
        [[table.indexPathsForVisibleRows sortedArrayUsingSelector:@selector(compare:)] firstObject];
    NSInteger anchorLocation = anchorPath ? [self storyLocationForScrollingAtIndexPath:anchorPath] : NSNotFound;
    NSString *anchorHash = anchorLocation != NSNotFound ? [self getStoryAtLocation:anchorLocation][@"story_hash"] : nil;
    NSIndexPath *parentPath = anchorHash ? [self indexPathForStoryLocation:anchorLocation] : nil;
    CGFloat pixelOffset = parentPath ? table.contentOffset.y - [table rectForRowAtIndexPath:parentPath].origin.y : 0;
    if (!table.window && [self.notificationSelectionAnchorHash isEqualToString:openHash ?: selectedHash]) {
        // FeedDetailObjCViewController.m preserves the measured selection before detachment can clamp the table against estimates.
        anchorHash = self.notificationSelectionAnchorHash;
        pixelOffset = self.notificationSelectionAnchorOffset;
    }
    if (!self.pendingNotificationAnchorHash && (openHash || selectedHash) && anchorHash) {
        // FeedDetailObjCViewController.m retains the measured anchor while a reloaded table uses estimated heights.
        self.pendingNotificationAnchorHash = anchorHash;
        self.pendingNotificationAnchorOffset = pixelOffset;
    }
    if (self.pendingNotificationAnchorHash) {
        anchorHash = self.pendingNotificationAnchorHash;
        pixelOffset = self.pendingNotificationAnchorOffset;
    }
    BOOL wasRestoring = self.restoringFirstPageViewport;
    BOOL wasReconciling = self.reconcilingFirstPageArticle;
    self.restoringFirstPageViewport = YES;
    self.reconcilingFirstPageArticle = openHash != nil;
    update();
    [self mergeNotificationStoryProfiles];
    [(FeedDetailViewController *)self resetPendingReloadsForFeedChange];
    [self reloadImmediately];
    [table layoutIfNeeded];
    if (openHash || selectedHash) {
        // FeedDetailObjCViewController.m preserves the same article and row offset as its first-page reconciliation.
        NSInteger location = openHash ? [storiesCollection locationOfStoryId:openHash] : -1;
        if (location >= 0) [appDelegate.storyPagesViewController preserveCurrentPageAtLocation:location];
        location = anchorHash ? [storiesCollection locationOfStoryId:anchorHash] : -1;
        NSIndexPath *path = location >= 0 ? [self indexPathForStoryLocation:location] : nil;
        if (path) {
            CGFloat y = [table rectForRowAtIndexPath:path].origin.y + pixelOffset;
            CGFloat minimum = -table.adjustedContentInset.top;
            CGFloat maximum = MAX(minimum, table.contentSize.height - table.bounds.size.height + table.adjustedContentInset.bottom);
            [table setContentOffset:CGPointMake(table.contentOffset.x, MIN(maximum, MAX(minimum, y))) animated:NO];
        }
        location = selectedHash ? [storiesCollection locationOfStoryId:selectedHash] : -1;
        if (location >= 0) {
            NSIndexPath *path = [self indexPathForStoryLocation:location];
            if (selectedChildHash) {
                for (NSIndexPath *candidate in [self indexPathsForStoryLocationIncludingClusterRows:location]) {
                    if ([[self clusterStoryForIndexPath:candidate][@"story_hash"] isEqualToString:selectedChildHash]) { path = candidate; break; }
                }
            }
            [table selectRowAtIndexPath:path animated:NO scrollPosition:UITableViewScrollPositionNone];
        }
    }
    self.scrollingMarkReadRow = NSNotFound;
    self.restoringFirstPageViewport = wasRestoring;
    self.reconcilingFirstPageArticle = wasReconciling;
    [self restorePendingNotificationViewport];
    if (appDelegate.inFindingStoryMode) [self testForTryFeed];
    [self checkScroll];
}

- (void)rememberNotificationSelectionViewport {
    UITableView *table = self.storyTitlesTable;
    NSString *hash = storiesCollection.notificationStoryHash;
    NSIndexPath *selection = table.indexPathForSelectedRow;
    NSInteger location = selection ? [self storyLocationForScrollingAtIndexPath:selection] : NSNotFound;
    if (!self.isLegacyTable || !table.window || !hash.length || location == NSNotFound ||
        ![hash isEqualToString:[self getStoryAtLocation:location][@"story_hash"]]) return;
    CGRect row = [table rectForRowAtIndexPath:selection];
    if (!CGRectIntersectsRect(row, table.bounds)) return;
    self.notificationSelectionAnchorHash = hash;
    self.notificationSelectionAnchorOffset = table.contentOffset.y - row.origin.y;
}

- (void)restorePendingNotificationViewport {
    UITableView *table = self.storyTitlesTable;
    if (!self.pendingNotificationAnchorHash || !table.window || self.restoringFirstPageViewport ||
        CGRectGetWidth(table.bounds) <= 0 || CGRectGetHeight(table.bounds) <= 0) return;
    NSInteger location = [storiesCollection locationOfStoryId:self.pendingNotificationAnchorHash];
    NSIndexPath *path = location >= 0 ? [self indexPathForStoryLocation:location] : nil;
    if (!path) {
        self.pendingNotificationAnchorHash = nil;
        return;
    }
    if (path.section >= table.numberOfSections || path.row >= [table numberOfRowsInSection:path.section]) return;

    self.restoringFirstPageViewport = YES;
    // FeedDetailObjCViewController.m measures only the returning viewport, then restores its anchor instead of clamping against hidden estimates.
    [table scrollToRowAtIndexPath:path atScrollPosition:UITableViewScrollPositionMiddle animated:NO];
    [table layoutIfNeeded];
    for (NSInteger attempt = 0; attempt < 3; attempt++) {
        CGRect rowFrame = [table rectForRowAtIndexPath:path];
        CGSize contentSize = table.contentSize;
        CGSize viewportSize = table.bounds.size;
        UIEdgeInsets insets = table.adjustedContentInset;
        CGFloat y = rowFrame.origin.y + self.pendingNotificationAnchorOffset;
        CGFloat minimum = -table.adjustedContentInset.top;
        CGFloat maximum = MAX(minimum, table.contentSize.height - table.bounds.size.height + table.adjustedContentInset.bottom);
        CGFloat target = MIN(maximum, MAX(minimum, y));
        [table setContentOffset:CGPointMake(table.contentOffset.x, target) animated:NO];
        [table layoutIfNeeded];
        CGRect restoredRowFrame = [table rectForRowAtIndexPath:path];
        CGFloat restored = restoredRowFrame.origin.y + self.pendingNotificationAnchorOffset;
        CGFloat restoredMinimum = -table.adjustedContentInset.top;
        CGFloat restoredMaximum = MAX(restoredMinimum, table.contentSize.height - table.bounds.size.height + table.adjustedContentInset.bottom);
        CGFloat restoredTarget = MIN(restoredMaximum, MAX(restoredMinimum, restored));
        BOOL visible = [table cellForRowAtIndexPath:path] != nil && CGRectIntersectsRect(restoredRowFrame, table.bounds);
        BOOL stableGeometry = CGRectEqualToRect(rowFrame, restoredRowFrame) &&
            CGSizeEqualToSize(contentSize, table.contentSize) && CGSizeEqualToSize(viewportSize, table.bounds.size) &&
            UIEdgeInsetsEqualToEdgeInsets(insets, table.adjustedContentInset);
        // FeedDetailObjCViewController.m accepts a real edge clamp only after the target is measured and visible.
        if (visible && stableGeometry && fabs(restoredTarget - table.contentOffset.y) < 0.5) {
            [self rememberNotificationSelectionViewport];
            self.pendingNotificationAnchorHash = nil;
            break;
        }
    }
    self.scrollingMarkReadRow = NSNotFound;
    self.restoringFirstPageViewport = NO;
    if (self.pendingNotificationAnchorHash) [self.view setNeedsLayout];
    [self checkScroll];
}

- (void)mergeNotificationStoryProfiles {
    NSMutableArray *profiles = [storiesCollection.activeFeedUserProfiles mutableCopy] ?: [NSMutableArray array];
    for (NSDictionary *profile in self.notificationStoryProfiles) {
        if ([profile isKindOfClass:NSDictionary.class] && ![profiles containsObject:profile]) [profiles addObject:profile];
    }
    [storiesCollection setFeedUserProfiles:profiles];
}

- (void)finishFirstPageResponse:(NSDictionary *)response feedPage:(NSInteger)page feedId:(NSString *)feedId load:(StoryFirstPageLoad *)load {
    // FeedDetailObjCViewController.m receives live feed and river replies here. Cached pages cannot diagnose connectivity.
    if (page == 1) [appDelegate.feedsViewController retryOfflineFeedList];
    if (storiesCollection.notificationStory) {
        NSDictionary *updated = response;
        if (load && page == 1) {
            if (![self isCurrentFirstPageLoad:load]) return;
            if (!storiesCollection.isRiverView && ![[NSString stringWithFormat:@"%@", response[@"feed_id"]] isEqualToString:feedId]) {
                load.pending = NO;
                self.pageFetching = NO;
                return;
            }
            // FeedDetailObjCViewController.m caches only the real feed page, before adding its temporary notification target.
            [StoryFirstPageCache.shared storeAuthoritativeResponse:response request:load.request revision:load.revision];
            updated = [StoryFirstPageCache.shared overlayResponse:response request:load.request revision:load.revision];
            load.pending = NO;
            load.authoritativeReceived = YES;
        }
        if (page == 1) self.notificationFirstPageReceived = YES;
        NSString *targetHash = storiesCollection.notificationStory[@"story_hash"];
        [self updateNotificationStories:^{ [self finishedLoadingFeed:updated feedPage:page feedId:feedId]; }];
        for (NSDictionary *story in response[@"stories"]) {
            if ([story[@"story_hash"] isEqualToString:targetHash]) { storiesCollection.notificationStory = nil; break; }
        }
        return;
    }
    if (!load || page != 1) {
        if (page == 1) self.notificationFirstPageReceived = YES;
        [self finishedLoadingFeed:response feedPage:page feedId:feedId];
        return;
    }
    if (![self isCurrentFirstPageLoad:load]) return;
    if (!storiesCollection.isRiverView && ![[NSString stringWithFormat:@"%@", response[@"feed_id"]] isEqualToString:feedId]) {
        load.pending = NO;
        self.pageFetching = NO;
        return;
    }
    StoryFirstPageCache *cache = StoryFirstPageCache.shared;
    self.notificationFirstPageReceived = YES;
    [cache storeAuthoritativeResponse:response request:load.request revision:load.revision];
    NSDictionary *updated = [cache overlayResponse:response request:load.request revision:load.revision];
    NSString *anchorHash;
    NSString *selectedHash;
    NSString *selectedChildHash;
    NSString *openArticleHash = load.displayedSnapshot ? appDelegate.activeStory[@"story_hash"] : nil;
    CGFloat pixelOffset = 0;
    if (load.displayedSnapshot) {
        NSIndexPath *visiblePath = [[self.storyTitlesTable.indexPathsForVisibleRows sortedArrayUsingSelector:@selector(compare:)] firstObject];
        NSInteger location = visiblePath ? [self storyLocationForScrollingAtIndexPath:visiblePath] : NSNotFound;
        NSIndexPath *parentPath = location != NSNotFound ? [self indexPathForStoryLocation:location] : nil;
        if (parentPath) {
            anchorHash = [self getStoryAtLocation:location][@"story_hash"];
            pixelOffset = self.storyTitlesTable.contentOffset.y - [self.storyTitlesTable rectForRowAtIndexPath:parentPath].origin.y;
        }
        NSIndexPath *selection = self.storyTitlesTable.indexPathForSelectedRow;
        if (selection) {
            selectedHash = [self getStoryAtLocation:[self storyLocationForScrollingAtIndexPath:selection]][@"story_hash"];
            selectedChildHash = [self clusterStoryForIndexPath:selection][@"story_hash"];
        }
        NSString *activeHash = appDelegate.activeStory[@"story_hash"];
        NSInteger activeLocation = [storiesCollection locationOfStoryId:activeHash];
        BOOL stillPresent = NO;
        for (NSDictionary *story in updated[@"stories"]) {
            if ([story[@"story_hash"] isEqualToString:activeHash]) { stillPresent = YES; break; }
        }
        if (activeHash && activeLocation >= 0 && !stillPresent) {
            self.retainedFirstPageStoryHash = activeHash;
            self.retainedFirstPageNeighbors = storiesCollection.activeFeedStoryLocationIds;
            self.retainedFirstPageLocation = activeLocation;
        }
    }
    self.restoringFirstPageViewport = load.displayedSnapshot;
    self.reconcilingFirstPageArticle = openArticleHash != nil;
    load.pending = NO;
    load.authoritativeReceived = YES;
    [self finishedLoadingFeed:updated feedPage:page feedId:feedId];
    if (self.reconcilingFirstPageArticle && ![self hasRetainedFirstPageStory]) {
        NSInteger location = [storiesCollection locationOfStoryId:openArticleHash];
        if (location >= 0) {
            [appDelegate.storyPagesViewController preserveCurrentPageAtLocation:location];
        }
    }
    self.reconcilingFirstPageArticle = NO;
    if (load.displayedSnapshot) {
        [(FeedDetailViewController *)self resetPendingReloadsForFeedChange];
        [self reloadImmediately];
        [self.storyTitlesTable layoutIfNeeded];
        NSInteger location = anchorHash ? [storiesCollection locationOfStoryId:anchorHash] : -1;
        NSIndexPath *path = location >= 0 ? [self indexPathForStoryLocation:location] : nil;
        if (path) {
            CGFloat y = [self.storyTitlesTable rectForRowAtIndexPath:path].origin.y + pixelOffset;
            CGFloat minimum = -self.storyTitlesTable.adjustedContentInset.top;
            CGFloat maximum = MAX(minimum, self.storyTitlesTable.contentSize.height - self.storyTitlesTable.bounds.size.height + self.storyTitlesTable.adjustedContentInset.bottom);
            [self.storyTitlesTable setContentOffset:CGPointMake(self.storyTitlesTable.contentOffset.x, MIN(maximum, MAX(minimum, y))) animated:NO];
        }
        NSInteger selectedLocation = selectedHash ? [storiesCollection locationOfStoryId:selectedHash] : -1;
        if (selectedLocation >= 0) {
            NSIndexPath *selection = [self indexPathForStoryLocation:selectedLocation];
            if (selectedChildHash) {
                for (NSIndexPath *candidate in [self indexPathsForStoryLocationIncludingClusterRows:selectedLocation]) {
                    if ([[self clusterStoryForIndexPath:candidate][@"story_hash"] isEqualToString:selectedChildHash]) { selection = candidate; break; }
                }
            }
            [self.storyTitlesTable selectRowAtIndexPath:selection animated:NO scrollPosition:UITableViewScrollPositionNone];
        }
        self.scrollingMarkReadRow = NSNotFound;
        self.restoringFirstPageViewport = NO;
    }
}

- (void)fetchNextPage:(void(^)(void))callback {
    if (self.firstPageLoad.pending) return;
    if (self.firstPageLoad && !self.firstPageLoad.authoritativeReceived && self.isOnline) {
        if (storiesCollection.isRiverView) [self fetchRiverPage:1 withCallback:callback];
        else [self fetchFeedDetail:1 withCallback:callback];
        return;
    }
    if (storiesCollection.isRiverView) {
        [self fetchRiverPage:storiesCollection.feedPage+1 withCallback:callback];
    } else {
        [self fetchFeedDetail:storiesCollection.feedPage+1 withCallback:callback];
    }
}

- (void)fetchFeedDetail:(int)page withCallback:(void(^)(void))callback {
    if (!storiesCollection.activeFeed || (!callback && (self.pageFetching || self.pageFinished))) return;
    if (page > 1 && (self.firstPageLoad.pending || (self.firstPageLoad && !self.firstPageLoad.authoritativeReceived && self.isOnline))) return;
    if (page == 1) {
        if (![self isCurrentFirstPageLoad:self.firstPageLoad] || self.firstPageLoad.authoritativeReceived) [self prepareCachedFirstPage];
        else self.firstPageLoad.pending = YES;
    }
    NSString *theFeedDetailURL;
    
    storiesCollection.feedPage = page;
    self.pageFetching = YES;
    NSInteger storyCount = storiesCollection.storyCount;
    if (storyCount == 0) {
        [self reload];
        if (self.isLegacyTable) {
            [storyTitlesTable scrollRectToVisible:CGRectMake(0, 0, 1, 1) animated:NO];
        }
    }
    if (storiesCollection.feedPage == 1) {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                                 (unsigned long)NULL), ^(void) {
            [self.appDelegate.database inDatabase:^(FMDatabase *db) {
                [self.appDelegate prepareActiveCachedImages:db];
            }];
        });
    }
    if (self.isLegacyTable && !storiesCollection.inSearch && storiesCollection.feedPage == 1 && !self.firstPageLoad.displayedSnapshot) {
        [self.storyTitlesTable setContentOffset:CGPointMake(0, [self storyTitlesHiddenHeaderHeight])];
    }
    
    if (!self.isOnline) {
        self.firstPageLoad.pending = NO;
        if (page == 1 && self.firstPageLoad.displayedSnapshot) {
            self.pageFetching = NO;
            [self testForTryFeed];
        }
        else if (page == 1 && self.firstPageLoad.defersSnapshotUntilOffline) {
            self.pageFetching = NO;
            [self loadCachedFirstPage:self.firstPageLoad fallbackToOffline:YES];
        }
        else [self loadOfflineStories];
        if (!self.isShowingFetching) {
            [self showFetchingBanner:[NBLocalization text:@"Offline"] isOffline:YES];
        }
        return;
    } else {
        [self hideFetchingBanner];
    }

    theFeedDetailURL = [self feedRequestURLForPage:page];

    NSString *feedId = [NSString stringWithFormat:@"%@", [[storiesCollection activeFeed] objectForKey:@"id"]];
    NSInteger feedPage = storiesCollection.feedPage;
    NSUInteger requestId = self.fetchRequestId;
    StoryFirstPageLoad *firstPageLoad = self.firstPageLoad;
    NSLog(@" ---> Loading feed url: %@", theFeedDetailURL);
    self.currentFetchTask = [appDelegate GETreturningTask:theFeedDetailURL parameters:nil success:^(NSURLSessionTask *task, id responseObject) {
        if (requestId != self.fetchRequestId) {
            NSLog(@"Discarding stale feed response (request %lu, current %lu)",
                  (unsigned long)requestId, (unsigned long)self.fetchRequestId);
            return;
        }
        if (!self.storiesCollection.activeFeed || (firstPageLoad && ![self isCurrentFirstPageLoad:firstPageLoad])) return;
        [self finishFirstPageResponse:responseObject feedPage:feedPage feedId:feedId load:firstPageLoad];
        if (callback) {
            callback();
        }
    } failure:^(NSURLSessionTask *operation, NSError *error) {
        if (error.code == NSURLErrorCancelled) {
            if (requestId == self.fetchRequestId && (!firstPageLoad || [self isCurrentFirstPageLoad:firstPageLoad])) {
                firstPageLoad.pending = NO;
                self.pageFetching = NO;
            }
            return;
        }
        if (requestId != self.fetchRequestId || (firstPageLoad && ![self isCurrentFirstPageLoad:firstPageLoad])) return;
        firstPageLoad.pending = NO;
        self.pageFetching = NO;
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)operation.response;
        NSLog(@"in failed block %@", operation);
        self.isOnline = NO;
        self.isShowingFetching = NO;
        // FeedDetailObjCViewController.m keeps account-scoped provisional rows available if refresh fails.
        if (feedPage == 1 && firstPageLoad.defersSnapshotUntilOffline) [self loadCachedFirstPage:firstPageLoad fallbackToOffline:YES];
        else if (feedPage > 1 || !firstPageLoad.displayedSnapshot) [self loadOfflineStories];
        else [self testForTryFeed];
        [self showFetchingBanner:[NBLocalization text:@"Offline"] isOffline:YES];
        if (httpResponse.statusCode == 503) {
            [self informError:@"In maintenance mode"];
            self.pageFinished = YES;
        } else if (httpResponse.statusCode >= 500) {
            [self informError:@"The server barfed."];
        }

        [self reload];
    }];
    if (page == 1) {
        [self beginOfflineTimer];
        [self beginNotificationStoryLookupIfNeeded];
    }
}

- (void)loadOfflineStories {
    // FeedDetailObjCViewController.m snapshots the selected query before leaving main;
    // resetting or authenticating must invalidate both SQLite rows and read-state publication.
    NSUInteger requestId = self.fetchRequestId;
    NSInteger page = self.storiesCollection.feedPage;
    NSArray *feedIds = self.storiesCollection.isRiverView ? [self.storiesCollection.activeFolderFeeds copy] :
        (self.storiesCollection.activeFeed ? @[self.storiesCollection.activeFeed[@"id"]] : nil);
    if (!feedIds.count) return;
    NSString *orderSql = [self.storiesCollection.activeOrder isEqualToString:@"oldest"] ? @"ASC" : @"DESC";
    NSString *readFilter = self.storiesCollection.activeReadFilter;
    NSString *readFilterSql = [readFilter isEqualToString:@"unread"] ? @"INNER JOIN unread_hashes uh ON s.story_hash = uh.story_hash" : @"";
    NSMutableDictionary *unreadStoryHashes = [readFilter isEqualToString:@"all"] ? [NSMutableDictionary dictionary] : nil;
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        [self.appDelegate.database inDatabase:^(FMDatabase *db) {
            NSInteger limit = 12;
            NSInteger offset = (page - 1) * limit;
            NSString *sql = [NSString stringWithFormat:@"SELECT * FROM stories s %@ WHERE s.story_feed_id IN (%@) ORDER BY s.story_timestamp %@ LIMIT %ld OFFSET %ld",
                             readFilterSql,
                             [feedIds componentsJoinedByString:@","],
                             orderSql,
                             (long)limit, (long)offset];
            FMResultSet *cursor = [db executeQuery:sql];
            NSMutableArray *offlineStories = [NSMutableArray array];
            
            while ([cursor next]) {
                NSDictionary *story = [cursor resultDictionary];
                [offlineStories addObject:[NSJSONSerialization
                                           JSONObjectWithData:[[story objectForKey:@"story_json"]
                                                               dataUsingEncoding:NSUTF8StringEncoding]
                                           options:0 error:nil]];
            }
            [cursor close];
            
            if ([readFilter isEqualToString:@"all"]) {
                NSString *unreadHashSql = [NSString stringWithFormat:@"SELECT s.story_hash FROM stories s INNER JOIN unread_hashes uh ON s.story_hash = uh.story_hash WHERE s.story_feed_id IN (%@)",
                                           [feedIds componentsJoinedByString:@","]];
                FMResultSet *unreadHashCursor = [db executeQuery:unreadHashSql];
                while ([unreadHashCursor next]) {
                    [unreadStoryHashes setObject:[NSNumber numberWithBool:YES] forKey:[unreadHashCursor objectForColumnName:@"story_hash"]];
                }
                [unreadHashCursor close];
            }
            
            dispatch_async(dispatch_get_main_queue(), ^{
                if (requestId != self.fetchRequestId || self.isOnline) {
                    NSLog(@"Online before offline rendered. Tossing offline stories.");
                    return;
                }
                if ([readFilter isEqualToString:@"all"]) {
                    if (page == 1 || !self.appDelegate.unreadStoryHashes) self.appDelegate.unreadStoryHashes = unreadStoryHashes;
                    else [self.appDelegate.unreadStoryHashes addEntriesFromDictionary:unreadStoryHashes];
                }
                if (![offlineStories count]) {
                    self.pageFinished = YES;
                    [self reload];
                } else {
                    [self renderStories:offlineStories];
                }
                if (!self.isShowingFetching) {
                    [self showFetchingBanner:[NBLocalization text:@"Offline"] isOffline:YES];
                }
            });
        }];
    });
}


#pragma mark -
#pragma mark River of News

- (void)fetchRiver {
    [self fetchRiverPage:storiesCollection.feedPage withCallback:nil];
}

- (void)fetchRiverPage:(int)page withCallback:(void(^)(void))callback {
    if (self.pageFetching || self.pageFinished) return;
    if (page > 1 && (self.firstPageLoad.pending || (self.firstPageLoad && !self.firstPageLoad.authoritativeReceived && self.isOnline))) return;
    if (page == 1) {
        if (![self isCurrentFirstPageLoad:self.firstPageLoad] || self.firstPageLoad.authoritativeReceived) [self prepareCachedFirstPage];
        else self.firstPageLoad.pending = YES;
    }
    //    NSLog(@"Fetching River in storiesCollection (pg. %ld): %@", (long)page, storiesCollection);
    
    // FeedDetailObjCViewController.m keeps an already presented native list intact while requesting its next page.
    BOOL isNativePageAppend = page > 1 && self.isLegacyTable && !self.isDashboard &&
        !storiesCollection.isDailyBriefing && storiesCollection.storyCount > 0;
    if (!isNativePageAppend) {
        [self loadingFeed];
    }
    
    if ([storiesCollection.activeFolder isEqualToString:@"dashboard"]) {
        NSLog(@"⚠️ Called fetchRiverPage with dashboard; this should never occur");  // log
        return;
    }

    if (storiesCollection.isDailyBriefing) {
        [(FeedDetailViewController *)self fetchDailyBriefingPage:page withCallback:callback];
        return;
    }
    
    storiesCollection.feedPage = page;
    self.pageFetching = YES;
    NSInteger storyCount = storiesCollection.storyCount;
    if (storyCount == 0) {
        self.messageView.hidden = YES;
        [self reload];
        if (self.isLegacyTable) {
            [storyTitlesTable scrollRectToVisible:CGRectMake(0, 0, [self storyTitlesHiddenHeaderHeight], 1) animated:YES];
        }
    }
    
    if (self.isLegacyTable && !storiesCollection.inSearch && storiesCollection.feedPage == 1 && !self.firstPageLoad.displayedSnapshot) {
        [self.storyTitlesTable setContentOffset:CGPointMake(0, [self storyTitlesHiddenHeaderHeight])];
    }
    
    if (storiesCollection.feedPage == 1) {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                                 (unsigned long)NULL), ^(void) {
            [self.appDelegate.database inDatabase:^(FMDatabase *db) {
                [self.appDelegate prepareActiveCachedImages:db];
            }];
        });
    }
    
    if (!self.isOnline) {
        self.firstPageLoad.pending = NO;
        [self hideFetchingBanner];
        if (page == 1 && self.firstPageLoad.displayedSnapshot) {
            self.pageFetching = NO;
            [self testForTryFeed];
        }
        else if (page == 1 && self.firstPageLoad.defersSnapshotUntilOffline) {
            self.pageFetching = NO;
            [self loadCachedFirstPage:self.firstPageLoad fallbackToOffline:YES];
        }
        else [self loadOfflineStories];
        return;
    } else {
        [self hideFetchingBanner];
    }

    NSInteger initialScanOffset =
        ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder] && page > 1)
            ? [[TimelessReadsStore shared] currentScanOffset]
            : 0;
    NSString *theFeedDetailURL = [self riverRequestURLForPage:page];
    if (page == 1) [self beginNotificationStoryLookupIfNeeded];

    NSUInteger requestId = self.fetchRequestId;
    NSInteger feedPage = page;
    StoryFirstPageLoad *firstPageLoad = self.firstPageLoad;
    [self executeRiverPageRequest:theFeedDetailURL
                         feedPage:feedPage
                        requestId:requestId
                    firstPageLoad:firstPageLoad
            timelessContinuations:0
               previousScanOffset:initialScanOffset
                         callback:callback];
}

// FeedDetailObjCViewController.m follows bounded empty Timeless unread continuations (has_more=true
// with an advancing next_scan_offset) before finishFirstPageResponse: marks pageFinished=YES.
- (void)executeRiverPageRequest:(NSString *)theFeedDetailURL
                       feedPage:(NSInteger)feedPage
                      requestId:(NSUInteger)requestId
                  firstPageLoad:(StoryFirstPageLoad *)firstPageLoad
          timelessContinuations:(NSInteger)continuations
             previousScanOffset:(NSInteger)previousScanOffset
                       callback:(void(^)(void))callback {
    self.currentFetchTask = [appDelegate GETreturningTask:theFeedDetailURL parameters:nil success:^(NSURLSessionTask *task, id responseObject) {
        if (requestId != self.fetchRequestId) {
            NSLog(@"Discarding stale river response (request %lu, current %lu)",
                  (unsigned long)requestId, (unsigned long)self.fetchRequestId);
            return;
        }
        if (firstPageLoad && ![self isCurrentFirstPageLoad:firstPageLoad]) return;
        if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder] && continuations < 5) {
            NSInteger nextOffset = [[TimelessReadsStore shared] nextUnreadContinuationOffsetFrom:responseObject
                                                                                 previousOffset:previousScanOffset];
            if (nextOffset > 0) {
                [[TimelessReadsStore shared] updateFromResponse:responseObject];
                NSString *nextURL = [[TimelessReadsStore shared] requestURLWithBaseURL:self.appDelegate.url
                                                                                folder:storiesCollection.activeFolder
                                                                                  page:feedPage
                                                                                 order:[storiesCollection activeOrder]
                                                                            readFilter:[storiesCollection activeReadFilter]
                                                                                 query:(storiesCollection.inSearch ? storiesCollection.searchQuery : nil)
                                                                    scanOffsetOverride:nextOffset];
                [self executeRiverPageRequest:nextURL
                                     feedPage:feedPage
                                    requestId:requestId
                                firstPageLoad:firstPageLoad
                        timelessContinuations:continuations + 1
                           previousScanOffset:nextOffset
                                     callback:callback];
                return;
            }
        }
        [self finishFirstPageResponse:responseObject feedPage:feedPage feedId:nil load:firstPageLoad];
        if (callback) {
            callback();
        }
    } failure:^(NSURLSessionTask *operation, NSError *error) {
        if (error.code == NSURLErrorCancelled) {
            if (requestId == self.fetchRequestId && (!firstPageLoad || [self isCurrentFirstPageLoad:firstPageLoad])) {
                firstPageLoad.pending = NO;
                self.pageFetching = NO;
            }
            return;
        }
        if (requestId != self.fetchRequestId || (firstPageLoad && ![self isCurrentFirstPageLoad:firstPageLoad])) return;
        firstPageLoad.pending = NO;
        self.pageFetching = NO;
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)operation.response;
        self.isOnline = NO;
        self.isShowingFetching = NO;
        if (self.appDelegate.inFindingStoryMode) {
            [self informError:@"Can't find the story."];
        }
        [self clearTryFeedSearchState];
        // FeedDetailObjCViewController.m keeps account-scoped provisional rows available if refresh fails.
        if (feedPage == 1 && firstPageLoad.defersSnapshotUntilOffline) [self loadCachedFirstPage:firstPageLoad fallbackToOffline:YES];
        else if (feedPage > 1 || !firstPageLoad.displayedSnapshot) [self loadOfflineStories];
        else [self testForTryFeed];
        [self showFetchingBanner:[NBLocalization text:@"Offline"] isOffline:YES];
        if (httpResponse.statusCode == 503) {
            [self informError:@"In maintenance mode"];
            self.pageFinished = YES;
        } else if (httpResponse.statusCode >= 500) {
            [self informError:@"The server barfed."];
        }
    }];
    if (feedPage == 1) [self beginOfflineTimer];
}

#pragma mark -
#pragma mark Processing Stories

// FeedDetailObjCViewController.m files a page's feeds and classifiers; NewStoriesNewestPage.swift's pages need them too.
- (void)absorbStoryPageFeedsAndClassifiers:(NSDictionary *)results feedId:(NSString *)receivedFeedId {
    NSArray *newFeeds = [results objectForKey:@"feeds"];
    if ([newFeeds isKindOfClass:[NSArray class]] && newFeeds.count) {
        for (int i = 0; i < newFeeds.count; i++){
            NSDictionary *feed = [newFeeds objectAtIndex:i];
            if (![feed isKindOfClass:[NSDictionary class]]) continue;

            NSString *feedKey = [NSString stringWithFormat:@"%@", [feed objectForKey:@"id"]];
            if (feedKey.length) {
                [appDelegate.dictActiveFeeds setObject:feed forKey:feedKey];
            }
        }
        [self loadFaviconsFromActiveFeed];
    }
    
    NSMutableDictionary *newClassifiers = [[results objectForKey:@"classifiers"] mutableCopy];
    if (storiesCollection.isRiverView ||
        storiesCollection.isSavedView ||
        storiesCollection.isReadView ||
        storiesCollection.isWidgetView ||
        storiesCollection.isSocialView ||
        storiesCollection.isSocialRiverView ||
        storiesCollection.isTrending) {
        for (id key in [newClassifiers allKeys]) {
            [storiesCollection.activeClassifiers setObject:[newClassifiers objectForKey:key] forKey:key];
        }
    } else if (newClassifiers) {
        [storiesCollection.activeClassifiers setObject:newClassifiers forKey:receivedFeedId];
    }
    storiesCollection.activePopularAuthors = [results objectForKey:@"feed_authors"];
    storiesCollection.activePopularTags = [results objectForKey:@"feed_tags"];
}

- (void)finishedLoadingFeed:(NSDictionary *)results feedPage:(NSInteger)feedPage feedId:(NSString *)sentFeedId {
    if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        [[TimelessReadsStore shared] updateFromResponse:results];
    }
    if (self.dashboardIndex >= 0 && !self.isDashboard) {
        return;
    }
    
    appDelegate.hasLoadedFeedDetail = YES;
    self.isOnline = YES;
    self.isShowingFetching = NO;
    NSString *receivedFeedId = [NSString stringWithFormat:@"%@", [results objectForKey:@"feed_id"]];
    
    if (!(storiesCollection.isRiverView ||
          storiesCollection.isSavedView ||
          storiesCollection.isReadView ||
          storiesCollection.isWidgetView ||
          storiesCollection.isSocialView ||
          storiesCollection.isSocialRiverView)
        && ![receivedFeedId isEqualToString:sentFeedId]) {
        return;
    }
    [self absorbStoryPageFeedsAndClassifiers:results feedId:receivedFeedId];
    // FeedDetailObjCViewController.m keeps a relevance page's snapshot, cursor and counts, by the page its request
    // was sent for (RelevanceOrder.swift).
    BOOL relevancePage = [RelevanceList.shared takeAnswer:results page:feedPage collection:storiesCollection];

    NSArray *newStories = [results objectForKey:@"stories"];
    NSMutableArray *confirmedNewStories = [[NSMutableArray alloc] init];
    if (storiesCollection.feedPage == 1) {
        confirmedNewStories = [newStories copy];
    } else {
        NSMutableSet *storyIds = [NSMutableSet set];
        for (id story in storiesCollection.activeFeedStories) {
            [storyIds addObject:[story objectForKey:@"story_hash"]];
        }
        for (id story in newStories) {
            if (![storyIds containsObject:[story objectForKey:@"story_hash"]]) {
                [confirmedNewStories addObject:story];
            }
        }
    }
    
    // Adding new user profiles to appDelegate.activeFeedUserProfiles
    
    NSArray *newUserProfiles = [[NSArray alloc] init];
    if ([results objectForKey:@"user_profiles"] != nil) {
        newUserProfiles = [results objectForKey:@"user_profiles"];
    }
    // add self to user profiles
    if (storiesCollection.feedPage == 1 && appDelegate.dictSocialProfile != nil) {
        newUserProfiles = [newUserProfiles arrayByAddingObject:appDelegate.dictSocialProfile];
    }
    
    if ([newUserProfiles count]){
        NSMutableArray *confirmedNewUserProfiles = [NSMutableArray array];
        if ([storiesCollection.activeFeedUserProfiles count]) {
            NSMutableSet *userProfileIds = [NSMutableSet set];
            for (id userProfile in storiesCollection.activeFeedUserProfiles) {
                [userProfileIds addObject:[userProfile objectForKey:@"id"]];
            }
            for (id userProfile in newUserProfiles) {
                if (![userProfileIds containsObject:[userProfile objectForKey:@"id"]]) {
                    [confirmedNewUserProfiles addObject:userProfile];
                }
            }
        } else {
            confirmedNewUserProfiles = [newUserProfiles copy];
        }
        
        
        if (storiesCollection.feedPage == 1) {
            [storiesCollection setFeedUserProfiles:confirmedNewUserProfiles];
        } else if (newUserProfiles.count > 0) {
            [storiesCollection addFeedUserProfiles:confirmedNewUserProfiles];
        }
    }
    
    // NewStoriesNewestPage.swift put the newest stories above the pages that also hold them. A page holding only those
    // isn't the end of the list, so the list asks for the next page instead of finishing.
    if (storiesCollection.feedPage > 1 && !confirmedNewStories.count &&
        [(FeedDetailViewController *)self pageRepeatsNewestStories:newStories]) {
        self.pageFetching = NO;
        [self fetchNextPage:nil];
        return;
    }

    NSLog(@"finishedLoadingFeed: %@", receivedFeedId);

#if TARGET_OS_MACCATALYST
    if (@available(macCatalyst 16.0, *)) {
        settingsBarButton.hidden = NO;
    }
#endif
    
    if (feedPage > 1 && self.storyTitlesTable.window != nil &&
        (self.storyTitlesTable.dragging || self.storyTitlesTable.decelerating)) {
        // FeedDetailObjCViewController.m defers rebuilding header pills and UIMenu SF Symbols while paging mid-scroll.
        self.needsDeferredHeaderPillStateUpdate = YES;
    } else {
        self.needsDeferredHeaderPillStateUpdate = NO;
        [self updateStoryTitlesHeaderPillState];
    }

    // FeedDetailObjCViewController.m: a relevance page can bring no story with more to come, so the next is asked for
    // at once a few times, then when the reader scrolls; the server's cursor alone ends the list (RelevanceOrder.swift).
    if (relevancePage && [RelevanceList.shared followsEmptyPageBringing:confirmedNewStories.count]) {
        self.pageFetching = NO;
        [self fetchNextPage:nil];
        return;
    }
    self.pageFinished = NO;
    [self renderStories:confirmedNewStories];
    if (relevancePage) self.pageFinished = RelevanceList.shared.listEnded;

    if (self.dashboardIndex >= 0) {
        self.pageFinished = YES;
        [self hideFetchingBanner];
        [appDelegate.feedsViewController loadDashboard];
        return;
    }
    
    if (!self.isPhoneOrCompact && !self.reconcilingFirstPageArticle && ![self hasRetainedFirstPageStory] && !appDelegate.storyPagesViewController.retainsDuoSourceArticle) {
        NSInteger pageIndex = appDelegate.storyPagesViewController.currentPage.pageIndex;
        BOOL storyChanged = NO;

        // Check if the story at the current page position has changed after the refresh.
        // This catches all mismatch cases: story moved, story replaced, story gone.
        if (pageIndex >= 0 && pageIndex < storiesCollection.storyLocationsCount && appDelegate.activeStory) {
            NSInteger storyIndex = [storiesCollection indexFromLocation:pageIndex];
            if (storyIndex >= 0) {
                NSDictionary *storyAtPage = [storiesCollection.activeFeedStories objectAtIndex:storyIndex];
                storyChanged = ![[appDelegate.activeStory objectForKey:@"story_hash"]
                                 isEqualToString:[storyAtPage objectForKey:@"story_hash"]];
            }
        } else if (appDelegate.activeStory && storiesCollection.storyLocationsCount > 0) {
            // Page index out of range after refresh (fewer stories or initial state)
            storyChanged = YES;
        }

        if (storyChanged && storiesCollection.storyLocationsCount > 0) {
            NSInteger targetLocation = [StoryRefreshSelectionDecision targetLocationWithActiveStoryLocation:storiesCollection.locationOfActiveStory
                                                                                         storyLocationsCount:storiesCollection.storyLocationsCount];
            NSInteger targetIndex = [storiesCollection indexFromLocation:targetLocation];
            if (targetIndex >= 0) {
                appDelegate.activeStory = [storiesCollection.activeFeedStories objectAtIndex:targetIndex];
            }
            appDelegate.storyPagesViewController.currentPage.pageIndex = -2;
            appDelegate.storyPagesViewController.nextPage.pageIndex = -2;
            appDelegate.storyPagesViewController.previousPage.pageIndex = -2;
            [appDelegate.storyPagesViewController changePage:targetLocation animated:NO];
        } else {
            [appDelegate.storyPagesViewController resizeScrollView];
            if ([StoryRefreshPagingDecision shouldSyncCurrentStoryAfterRefreshWithFeedPage:feedPage]) {
                [appDelegate.storyPagesViewController setStoryFromScroll:YES];
            }
        }
    }
    // FeedDetailObjCViewController.m keeps source browsing passive while allowing an explicit Next request to finish after pagination.
    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    if (!self.reconcilingFirstPageArticle && ![self hasRetainedFirstPageStory] &&
        (!pages.retainsDuoSourceArticle || pages.waitingForNextUnreadFromServer)) {
        [pages advanceToNextUnread];
    }

    if (!storiesCollection.storyCount) {
        if ([results objectForKey:@"message"] && ![[results objectForKey:@"message"] isKindOfClass:[NSNull class]]) {
            BOOL isPremiumNotice = !appDelegate.isPremium &&
                ![TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder] &&
                (storiesCollection.searchQuery != nil ||
                 (storiesCollection.isSavedView && (storiesCollection.isHighlightsView || storiesCollection.activeSavedStoryTag != nil)));
            if (isPremiumNotice) {
                NSString *premiumText;
                if (storiesCollection.searchQuery != nil) {
                    premiumText = [NBLocalization text:@"Search is only available to\npremium subscribers"];
                } else if (storiesCollection.isHighlightsView) {
                    premiumText = [NBLocalization text:@"Reading saved story highlights is only available to\npremium subscribers"];
                } else {
                    premiumText = [NBLocalization text:@"Reading saved stories by tag is only available to\npremium subscribers"];
                }
                NSDictionary *attribs = @{NSForegroundColorAttributeName: UIColorFromRGB(0x808080),
                                          NSFontAttributeName: [UIFont systemFontOfSize:18],
                };
                NSMutableAttributedString *attributedText = [[NSMutableAttributedString alloc]
                                                             initWithString:premiumText attributes:attribs];
                
                NSRange blueRange = [premiumText rangeOfString:[NBLocalization text:@"premium subscribers"]];
                if (blueRange.location != NSNotFound) {
                    [attributedText setAttributes:@{NSForegroundColorAttributeName: UIColorFromRGB(0x2030C0),
                                                    NSFontAttributeName: [UIFont systemFontOfSize:18],
                                                  }
                                            range:blueRange];
                }
                
                self.messageLabel.attributedText = attributedText;
                
                UITapGestureRecognizer *tapGestureRecognizer = [[UITapGestureRecognizer alloc]
                                                                initWithTarget:self action:@selector(openPremiumDialog:)];
                tapGestureRecognizer.numberOfTapsRequired = 1;
                for (UIGestureRecognizer *recognizer in self.messageLabel.gestureRecognizers) {
                    [self.messageLabel removeGestureRecognizer:recognizer];
                }
                [self.messageLabel addGestureRecognizer:tapGestureRecognizer];
                self.messageLabel.userInteractionEnabled = YES;
            } else {
                self.messageLabel.text = [results objectForKey:@"message"];
            }
            self.messageView.hidden = NO;
        } else {
            self.messageView.hidden = YES;
        }
        if (self.isLegacyTable) {
            [storyTitlesTable setContentOffset:CGPointZero animated:YES];
        }
    } else {
        self.messageView.hidden = YES;
    }
    
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        BOOL offlineEnabled = [[NSUserDefaults standardUserDefaults] boolForKey:@"offline_allowed"];
        if (!offlineEnabled) {
            NSLog(@"Not saved stories in db, offline not supported.");
            return;
        }
        [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            if (self.appDelegate.clearingOfflineCache) return;
            for (NSDictionary *story in confirmedNewStories) {
                [db executeUpdate:@"INSERT into stories"
                 "(story_feed_id, story_hash, story_timestamp, story_json) VALUES "
                 "(?, ?, ?, ?)",
                 [story objectForKey:@"story_feed_id"],
                 [story objectForKey:@"story_hash"],
                 [story objectForKey:@"story_timestamp"],
                 [story JSONRepresentation]
                ];
            }
            //    NSLog(@"Inserting %d stories: %@", [confirmedNewStories count], [db lastErrorMessage]);
        }];
    });
    
    [self hideFetchingBanner];

}

- (IBAction)openPremiumDialog:(id)sender {
    [appDelegate showPremiumDialog];
}

#pragma mark -
#pragma mark Stories

- (void)renderStories:(NSArray *)newStories {
    // FeedDetailObjCViewController.m drops stories RealtimeUpdates.swift was holding for the list a first page replaces.
    if (storiesCollection.feedPage == 1 && self == appDelegate.feedDetailViewController) {
        [RealtimeUpdates.shared storyListDidReload];
    }
    NSInteger newStoriesCount = [newStories count];
    NSInteger previousStoryCount = storiesCollection.storyLocationsCount;
    // FeedDetailViewController.swift can request another page when a style change fits more rows.
    // Loading that page must not open story zero over an existing list with no selection.
    BOOL canSelectFirstStory = storiesCollection.feedPage <= 1 || previousStoryCount == 0;
    BOOL premiumRestriction = !appDelegate.isPremium &&
    storiesCollection.isRiverView &&
    !storiesCollection.isDailyBriefing &&
    ![TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder] &&
    !storiesCollection.isReadView &&
    !storiesCollection.isWidgetView &&
    !storiesCollection.isSocialView &&
    !storiesCollection.isSavedView;
    
    if (newStoriesCount > 0) {
        if (storiesCollection.feedPage == 1) {
            if (premiumRestriction) {
                newStories = [newStories subarrayWithRange:NSMakeRange(0, MIN(newStoriesCount, 3))];
            }
            [storiesCollection setStories:newStories];
        } else {
            if (premiumRestriction) {
                self.pageFinished = YES;
            } else {
                [storiesCollection addStories:newStories];
            }
        }
    } else {
        self.pageFinished = YES;
        if (storiesCollection.notificationStory) {
            if (storiesCollection.feedPage == 1) [storiesCollection setStories:@[]];
            else [storiesCollection addStories:@[]];
        }
    }
    
    BOOL isPageAppend = newStoriesCount > 0 && storiesCollection.feedPage > 1 && !premiumRestriction;
    BOOL preservedStoryTable = isPageAppend && [self appendStoryTableFromLocation:previousStoryCount];
    if (!preservedStoryTable) {
        [self reload];
    }
    
    BOOL findingRequestedStory = appDelegate.inFindingStoryMode && appDelegate.tryFeedStoryId != nil;
    if (self.view.window && self.finishedAnimatingIn && (canSelectFirstStory || findingRequestedStory)) {
        [self testForTryFeed];
    }
    
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,  0.1 * NSEC_PER_SEC),
                   dispatch_get_main_queue(), ^(void) {
        [self cacheImagesForStories:newStories];
    });
    
    self.pageFetching = NO;

    if (preservedStoryTable) {
        // FeedDetailObjCViewController.m rechecks the viewport after every native append: a partial
        // filtered page can leave the loading row onscreen without another willDisplay callback.
        StoriesCollection *collection = storiesCollection;
        NSInteger page = collection.feedPage;
        NSUInteger requestId = self.fetchRequestId;
        NSUInteger renderGeneration = self.storyRenderCacheGeneration;
        NSDictionary *context = self.renderedStoryAppendContext;
        NSString *account = [appDelegate.activeUsername copy] ?: @"";
        NSString *host = [appDelegate.url copy] ?: @"";
        __weak FeedDetailObjCViewController *weakSelf = self;
        dispatch_async(dispatch_get_main_queue(), ^{
            FeedDetailObjCViewController *controller = weakSelf;
            if (!controller || controller.storiesCollection != collection || collection.feedPage != page ||
                controller.fetchRequestId != requestId || controller.storyRenderCacheGeneration != renderGeneration ||
                ![(controller.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
                ![(controller.appDelegate.url ?: @"") isEqualToString:host] ||
                ![context isEqualToDictionary:[controller storyAppendContext]]) {
                return;
            }
            UITableView *table = controller.storyTitlesTable;
            if (!controller.appDelegate.inFindingStoryMode) {
                UIWindow *window = table.window;
                if (!window || !CGRectIntersectsRect([table convertRect:table.bounds toView:window], window.bounds)) return;
                for (UIView *ancestor = table; ancestor; ancestor = ancestor.superview) {
                    if (ancestor.hidden || ancestor.alpha == 0) return;
                }
            }
            [table layoutIfNeeded];
            [controller fetchNextPageForCurrentViewport];
        });
    }
}

- (NSString *)normalizedTryFeedStoryTitle:(NSString *)title {
    if (![title isKindOfClass:[NSString class]] || !title.length) {
        return nil;
    }

    NSString *decodedTitle = [[title stringByDecodingHTMLEntities] stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    NSArray<NSString *> *components = [decodedTitle componentsSeparatedByCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    NSMutableArray<NSString *> *filteredComponents = [NSMutableArray array];
    for (NSString *component in components) {
        if (component.length) {
            [filteredComponents addObject:component];
        }
    }

    return [[filteredComponents componentsJoinedByString:@" "] lowercaseString];
}

- (BOOL)selectTryFeedStory:(NSDictionary *)story {
    NSString *storyHash = [story[@"story_hash"] isKindOfClass:[NSString class]] ? story[@"story_hash"] : nil;
    NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];

    if (score < appDelegate.selectedIntelligence) {
        [self changeIntelligence:score];
    }

    NSInteger locationOfStoryId = storyHash.length ? [storiesCollection locationOfStoryId:storyHash] : -1;
    if (locationOfStoryId == -1) {
        NSLog(@"---> Could not find story: %@", storyHash ?: story[@"story_title"]);
        return NO;
    }

    BOOL isNotificationSelection = [storiesCollection.notificationStoryHash isEqualToString:storyHash] &&
        self.isLegacyTable && self.storyTitlesTable.window != nil;
    BOOL wasRestoring = self.restoringFirstPageViewport;
    if (isNotificationSelection) {
        // FeedDetailObjCViewController.m clears the prior empty-reader message before it can suppress sections in this synchronous reload.
        self.messageView.hidden = YES;
        // FeedDetailObjCViewController.m resolves estimated rows and any intelligence-filter change before jumping to a notification.
        self.restoringFirstPageViewport = YES;
        [(FeedDetailViewController *)self resetPendingReloadsForFeedChange];
        [self reloadImmediately];
        [self.storyTitlesTable layoutIfNeeded];
    }
    NSIndexPath *indexPath = [self indexPathForStoryLocation:locationOfStoryId];
    if (!indexPath) {
        self.restoringFirstPageViewport = wasRestoring;
        return NO;
    }

    // FeedDetailObjCViewController.m can receive an exact story while the reader transition still has no table sections.
    if (self.isLegacyTable && self.storyTitlesTable.window != nil &&
        indexPath.section < self.storyTitlesTable.numberOfSections &&
        indexPath.row < [self.storyTitlesTable numberOfRowsInSection:indexPath.section]) {
        if (isNotificationSelection) {
            [self.storyTitlesTable scrollToRowAtIndexPath:indexPath atScrollPosition:UITableViewScrollPositionMiddle animated:NO];
            [self.storyTitlesTable layoutIfNeeded];
        }
        [self tableView:self.storyTitlesTable selectRowAtIndexPath:indexPath
               animated:NO
         scrollPosition:UITableViewScrollPositionMiddle];
        if (isNotificationSelection) [self.storyTitlesTable layoutIfNeeded];
        [[self.storyTitlesTable cellForRowAtIndexPath:indexPath] setNeedsDisplay];
    }
    if (isNotificationSelection) {
        [self rememberNotificationSelectionViewport];
        self.scrollingMarkReadRow = NSNotFound;
    }
    self.restoringFirstPageViewport = wasRestoring;

    self.deferredLoadStoryCount = 1;
    [self deferredLoadStoryWithHash:storyHash];
    if (isNotificationSelection) [self checkScroll];

    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView hideInView:self.view animated:YES];
    [self clearTryFeedSearchState];

    return YES;
}

- (void)testForTryFeed {
    if (!appDelegate.inFindingStoryMode ||
        !appDelegate.tryFeedStoryId) {
        // FeedDetailObjCViewController.m leaves Duo source browsing in the titles column or restored overlay until an explicit story selection.
        if (appDelegate.detailViewController.isBrowsingDuoSources ||
            (appDelegate.detailViewController.isDuoFullscreenReader &&
             !appDelegate.detailViewController.hasVisibleStoryForSidebarLayout)) return;
        if (appDelegate.activeStory == nil && self.cameFromFeedsList) {
            // FeedDetailObjCViewController.m permits manual cached-row selection, but auto-opening waits for fresh ordering.
            if (self.firstPageLoad && !self.firstPageLoad.authoritativeReceived && self.isOnline) return;
            NSInteger storyIndex = [storiesCollection indexFromLocation:0];
            
            if (storyIndex == -1 || self.deferredLoadStoryCount > 0) {
                return;
            }
            
            NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
            NSString *feedOpening = [preferences stringForKey:@"feed_opening"];
            BOOL usesOverlay = appDelegate.splitViewController.splitBehavior == UISplitViewControllerSplitBehaviorOverlay;

            if ([StoryInitialSelectionDecision shouldAutomaticallyOpenFirstStoryWithFeedOpeningPreference:feedOpening
                                                                                                   isPhone:self.isPhone && self.isPhoneOrCompact
                                                                                               isDashboard:self.isDashboard
                                                                                                 usesOverlay:usesOverlay
                                                                                          inRelevanceOrder:[RelevanceList.shared groupsCollection:storiesCollection]]) {
                appDelegate.activeStory = [[storiesCollection activeFeedStories] objectAtIndex:storyIndex];
                [appDelegate loadStoryDetailView];
            }
        }
        return;
    }
    
    if (-appDelegate.findingStoryStartDate.timeIntervalSinceNow > 15 &&
        !self.notificationStoryLookupTask && !storiesCollection.notificationStory) {
        NSLog(@"No longer looking for try feed.");
        if (appDelegate.inFindingStoryMode) {
            [MBProgressHUD hideHUDForView:self.view animated:YES];
            [ReaderToastCardView hideInView:self.view animated:YES];
        }
        [self clearTryFeedSearchState];
        return;
    }
    
    if (appDelegate.findingStoryDictionary != nil) {
        NSLog(@"Got a finding story dictionary, so showing that while we look");
        
        dispatch_async(dispatch_get_main_queue(), ^{
            [self.appDelegate.detailViewController.storyPagesViewController refreshPages];
            
            dispatch_async(dispatch_get_main_queue(), ^{
                self.appDelegate.detailViewController.currentStoryController.activeStory = [self.appDelegate.findingStoryDictionary mutableCopy];
                [self.appDelegate.detailViewController.currentStoryController drawStory];
                
                self.appDelegate.findingStoryDictionary = nil;
            });
        });
    }
    
    if (!self.view.window || [storiesCollection.activeFeedStories count] == 0) {
        NSLog(@"Want to test for try feed, but no stories loaded yet; deferring");  // log
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            [self testForTryFeed];
        });
        return;
    }
    
    NSLog(@"Test for try feed");
    
    NSString *findingTitle = [NBLocalization text:@"Finding story..."];
    ReaderToastCardView *existingToast = [ReaderToastCardView existingToastInView:self.view];
    if (![existingToast.titleText isEqualToString:findingTitle]) {
        [MBProgressHUD hideHUDForView:self.view animated:YES];
        // FeedDetailObjCViewController.m presents try-feed story lookup in the 6F Top Band-Strip card.
        [ReaderToastCardView showInView:self.view
                                  title:findingTitle
                               subtitle:nil
                                  style:ReaderToastStyleLoading
                            accentColor:[self readerToastAccentColor]
                          cancelHandler:nil
                     showsDismissButton:NO
                       autoDismissAfter:0
                           bottomOffset:[self readerToastBottomOffset]];
    }
    
    for (int i = 0; i < [storiesCollection.activeFeedStories count]; i++) {
        NSString *storyIdStr = [[storiesCollection.activeFeedStories
                                 objectAtIndex:i] objectForKey:@"id"];
        NSString *storyHashStr = [[storiesCollection.activeFeedStories
                                   objectAtIndex:i] objectForKey:@"story_hash"];
        if ([storyHashStr isEqualToString:appDelegate.tryFeedStoryId] ||
            [storyIdStr isEqualToString:appDelegate.tryFeedStoryId]) {
            if ([self selectTryFeedStory:[storiesCollection.activeFeedStories objectAtIndex:i]]) {
                return;
            }
        }
    }

    if ((storiesCollection.feedPage >= NBTryFeedTitleFallbackPageCount || self.pageFinished) &&
        appDelegate.tryFeedStoryTitle.length) {
        NSString *targetTitle = [self normalizedTryFeedStoryTitle:appDelegate.tryFeedStoryTitle];
        for (NSDictionary *story in storiesCollection.activeFeedStories) {
            NSString *candidateTitle = [self normalizedTryFeedStoryTitle:story[@"story_title"]];
            if (targetTitle.length && [candidateTitle isEqualToString:targetTitle]) {
                if ([self selectTryFeedStory:story]) {
                    return;
                }
            }
        }
    }
}

- (void)deferredLoadStoryWithHash:(NSString *)storyHash {
    NSUInteger requestId = self.fetchRequestId;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(self.deferredLoadStoryCount * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        if (requestId != self.fetchRequestId) return;
        // FeedDetailObjCViewController.m resolves identity after pagination can move the requested row.
        NSInteger location = [self.storiesCollection locationOfStoryId:storyHash];
        if (location < 0) {
            self.deferredLoadStoryCount = 0;
            return;
        }
        NSIndexPath *indexPath = [self indexPathForStoryLocation:location];
        if (self.deferredLoadStoryCount < 10 && self.isLegacyTable &&
            (!indexPath || indexPath.section >= self.storyTitlesTable.numberOfSections ||
             indexPath.row >= [self.storyTitlesTable numberOfRowsInSection:indexPath.section])) {
            NSLog(@"⚠️ deferredLoadStoryWithHash %@ is not laid out; will retry in %@ seconds", storyHash, @(self.deferredLoadStoryCount));
            self.deferredLoadStoryCount += 1;
            [self deferredLoadStoryWithHash:storyHash];
        } else {
            [self loadStoryAtRow:location];
            self.deferredLoadStoryCount = 0;
        }
    });
}

// MARK: - Try Feed Subscribe Banner

- (void)showTryFeedSubscribeBanner {
    if (self.tryFeedBannerView) return;
    if (!appDelegate.isTryFeedView) return;

    UIView *banner = [[UIView alloc] init];
    banner.translatesAutoresizingMaskIntoConstraints = NO;
    banner.clipsToBounds = YES;
    banner.layer.cornerRadius = 0;

    // Green gradient-like background
    banner.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xE8F0E6, 0xE8DED0, 0x3A4A38, 0x2A3A28);

    // Feed favicon
    UIImageView *faviconView = [[UIImageView alloc] init];
    faviconView.translatesAutoresizingMaskIntoConstraints = NO;
    faviconView.contentMode = UIViewContentModeScaleAspectFit;
    faviconView.layer.cornerRadius = 3;
    faviconView.clipsToBounds = YES;
    faviconView.tag = 1001;
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", storiesCollection.activeFeed[@"id"]];
    UIImage *favicon = [appDelegate getFavicon:feedIdStr];
    if (favicon) {
        faviconView.image = [Utilities roundCorneredImage:favicon radius:4 convertToSize:CGSizeMake(20, 20)];
    }

    // Feed title
    UILabel *titleLabel = [[UILabel alloc] init];
    titleLabel.translatesAutoresizingMaskIntoConstraints = NO;
    titleLabel.text = storiesCollection.activeFeed[@"feed_title"];
    titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightSemibold];
    titleLabel.textColor = UIColorFromLightSepiaMediumDarkRGB(0x3D5C2E, 0x5C4A3D, 0xD0E0C8, 0xC0D8B8);
    titleLabel.lineBreakMode = NSLineBreakByTruncatingTail;

    // Subtitle
    UILabel *subtitleLabel = [[UILabel alloc] init];
    subtitleLabel.translatesAutoresizingMaskIntoConstraints = NO;
    subtitleLabel.text = [NBLocalization text:@"Preview — not yet subscribed"];
    subtitleLabel.font = [UIFont systemFontOfSize:12];
    subtitleLabel.textColor = UIColorFromLightSepiaMediumDarkRGB(0x6A8A5C, 0x8B7B6B, 0xA0B898, 0x90B088);

    // Subscribe button
    UIButton *subscribeButton = [UIButton buttonWithType:UIButtonTypeSystem];
    subscribeButton.translatesAutoresizingMaskIntoConstraints = NO;
    [subscribeButton setTitle:[NBLocalization text:@"Subscribe"] forState:UIControlStateNormal];
    subscribeButton.titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightSemibold];
    [subscribeButton setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
    subscribeButton.backgroundColor = [UIColor colorWithRed:0.416 green:0.659 blue:0.310 alpha:1.0]; // #6AA84F
    subscribeButton.layer.cornerRadius = 6;
    subscribeButton.contentEdgeInsets = UIEdgeInsetsMake(6, 16, 6, 16);
    [subscribeButton addTarget:self action:@selector(subscribeTryFeed) forControlEvents:UIControlEventTouchUpInside];

    // Text stack (title + subtitle)
    UIStackView *textStack = [[UIStackView alloc] initWithArrangedSubviews:@[titleLabel, subtitleLabel]];
    textStack.translatesAutoresizingMaskIntoConstraints = NO;
    textStack.axis = UILayoutConstraintAxisVertical;
    textStack.spacing = 2;

    // Main stack
    UIStackView *mainStack = [[UIStackView alloc] initWithArrangedSubviews:@[faviconView, textStack, subscribeButton]];
    mainStack.translatesAutoresizingMaskIntoConstraints = NO;
    mainStack.axis = UILayoutConstraintAxisHorizontal;
    mainStack.spacing = 10;
    mainStack.alignment = UIStackViewAlignmentCenter;

    [banner addSubview:mainStack];

    // Bottom border
    UIView *bottomBorder = [[UIView alloc] init];
    bottomBorder.translatesAutoresizingMaskIntoConstraints = NO;
    bottomBorder.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xC8D8C0, 0xD4C8B8, 0x4A5A48, 0x3A4A38);
    [banner addSubview:bottomBorder];

    [self.view addSubview:banner];
    self.tryFeedBannerView = banner;

    [NSLayoutConstraint activateConstraints:@[
        [faviconView.widthAnchor constraintEqualToConstant:20],
        [faviconView.heightAnchor constraintEqualToConstant:20],

        [mainStack.topAnchor constraintEqualToAnchor:banner.topAnchor constant:10],
        [mainStack.bottomAnchor constraintEqualToAnchor:banner.bottomAnchor constant:-10],
        [mainStack.leadingAnchor constraintEqualToAnchor:banner.leadingAnchor constant:12],
        [mainStack.trailingAnchor constraintEqualToAnchor:banner.trailingAnchor constant:-12],

        [bottomBorder.leadingAnchor constraintEqualToAnchor:banner.leadingAnchor],
        [bottomBorder.trailingAnchor constraintEqualToAnchor:banner.trailingAnchor],
        [bottomBorder.bottomAnchor constraintEqualToAnchor:banner.bottomAnchor],
        [bottomBorder.heightAnchor constraintEqualToConstant:1],

        [banner.topAnchor constraintEqualToAnchor:self.storyTitlesHeaderBar.usesSystemVerticalBar
            ? self.view.safeAreaLayoutGuide.topAnchor
            : self.storyTitlesHeaderBar.contentTopAnchor],
        [banner.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [banner.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
    ]];

    [self updateTopBannerInsets];

    // Animate in
    banner.alpha = 0;
    [UIView animateWithDuration:0.3 animations:^{
        banner.alpha = 1;
    }];
}

- (void)clearTryFeedSearchState {
    [self.notificationStoryLookupTask cancel];
    self.notificationStoryLookupTask = nil;
    appDelegate.inFindingStoryMode = NO;
    appDelegate.findingStoryStartDate = nil;
    appDelegate.findingStoryDictionary = nil;
    appDelegate.tryFeedStoryId = nil;
    appDelegate.tryFeedStoryTitle = nil;
    if (!appDelegate.isTryFeedView) {
        appDelegate.tryFeedFeedId = nil;
    }
}

- (void)hideTryFeedSubscribeBanner {
    if (!self.tryFeedBannerView) return;

    UIView *banner = self.tryFeedBannerView;
    self.tryFeedBannerView = nil;

    // Reposition fetching banner if it exists (it was anchored below try-feed banner)
    if (self.fetchingBannerView) {
        NSMutableArray *toRemove = [NSMutableArray array];
        for (NSLayoutConstraint *c in self.view.constraints) {
            if ((c.firstItem == self.fetchingBannerView && c.firstAttribute == NSLayoutAttributeTop) ||
                (c.secondItem == self.fetchingBannerView && c.secondAttribute == NSLayoutAttributeTop)) {
                [toRemove addObject:c];
            }
        }
        [NSLayoutConstraint deactivateConstraints:toRemove];
        [NSLayoutConstraint activateConstraints:@[
            [self.fetchingBannerView.topAnchor constraintEqualToAnchor:self.storyTitlesHeaderBar.usesSystemVerticalBar
                ? self.view.safeAreaLayoutGuide.topAnchor
                : self.storyTitlesHeaderBar.contentTopAnchor]
        ]];
    }

    [UIView animateWithDuration:0.25 animations:^{
        banner.alpha = 0;
        [self updateTopBannerInsets];
    } completion:^(BOOL finished) {
        [banner removeFromSuperview];
    }];
}

- (void)subscribeTryFeed {
    NSString *feedAddress = storiesCollection.activeFeed[@"feed_address"];
    if (!feedAddress) return;

    [self hideTryFeedSubscribeBanner];
    [appDelegate openAddSiteWithFeedAddress:feedAddress];
}

// MARK: - Fetching Banner

- (void)showFetchingBanner:(NSString *)title isOffline:(BOOL)isOffline {
    NSInteger styleTag = isOffline ? 1 : 2;
    if (self.fetchingBannerView) {
        if (self.fetchingBannerView.tag == styleTag) {
            // Same style, just update text
            UILabel *label = [self.fetchingBannerView viewWithTag:2001];
            label.text = title;
            return;
        }
        // Style changed (e.g. fetching → offline), tear down and recreate
        [self.fetchingBannerView removeFromSuperview];
        self.fetchingBannerView = nil;
    }

    UIView *banner = [[UIView alloc] init];
    banner.translatesAutoresizingMaskIntoConstraints = NO;
    banner.clipsToBounds = YES;

    if (isOffline) {
        banner.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFE0E0, 0xF0D8C8, 0x3A2020, 0x2A1818);
    } else {
        banner.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xE1EBFF, 0xF0E8D8, 0x2A3340, 0x1E2830);
    }

    UIColor *textColor;
    UIColor *borderColor;
    if (isOffline) {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0xA03030, 0x8B4030, 0xE0A0A0, 0xD08080);
        borderColor = UIColorFromLightSepiaMediumDarkRGB(0xE0B0B0, 0xD8B8A0, 0x4A3030, 0x3A2828);
    } else {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0x4A6A8A, 0x6B5A45, 0xB0C8E0, 0x90B0D0);
        borderColor = UIColorFromLightSepiaMediumDarkRGB(0xC0D0E8, 0xD8C8B0, 0x3A4A58, 0x2A3A48);
    }

    // Accessory view: spinner for loading, icon for offline
    UIView *accessoryView;
    if (isOffline) {
        UIImageView *offlineIcon = [[UIImageView alloc] initWithImage:[UIImage imageNamed:@"g_icn_offline.png"]];
        offlineIcon.translatesAutoresizingMaskIntoConstraints = NO;
        offlineIcon.contentMode = UIViewContentModeScaleAspectFit;
        offlineIcon.tintColor = textColor;
        accessoryView = offlineIcon;
    } else {
        UIActivityIndicatorView *spinner = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleMedium];
        spinner.translatesAutoresizingMaskIntoConstraints = NO;
        spinner.color = textColor;
        [spinner startAnimating];
        accessoryView = spinner;
    }

    CGFloat accessoryDimension = [FetchingBannerAccessoryLayoutDecision fixedAccessoryDimensionForOffline:isOffline];
    BOOL revealAccessoryAfterExpansion = [FetchingBannerAccessoryLayoutDecision revealsAccessoryAfterBannerExpansionForOffline:isOffline];
    accessoryView.alpha = revealAccessoryAfterExpansion ? 0 : 1;

    // Title label
    UILabel *titleLabel = [[UILabel alloc] init];
    titleLabel.translatesAutoresizingMaskIntoConstraints = NO;
    titleLabel.text = title;
    titleLabel.font = [UIFont systemFontOfSize:13 weight:UIFontWeightMedium];
    titleLabel.textColor = textColor;
    titleLabel.tag = 2001;

    // Main stack
    UIStackView *mainStack = [[UIStackView alloc] initWithArrangedSubviews:@[accessoryView, titleLabel]];
    mainStack.translatesAutoresizingMaskIntoConstraints = NO;
    mainStack.axis = UILayoutConstraintAxisHorizontal;
    mainStack.spacing = 8;
    mainStack.alignment = UIStackViewAlignmentCenter;

    [banner addSubview:mainStack];

    // Bottom border
    UIView *bottomBorder = [[UIView alloc] init];
    bottomBorder.translatesAutoresizingMaskIntoConstraints = NO;
    bottomBorder.backgroundColor = borderColor;
    [banner addSubview:bottomBorder];

    [self.view addSubview:banner];
    banner.tag = styleTag;
    self.fetchingBannerView = banner;

    // Position below try-feed banner if it exists, otherwise below the header pill bar (or safe area on vertical-bar Duo)
    NSLayoutAnchor *topAnchor = self.tryFeedBannerView
        ? self.tryFeedBannerView.bottomAnchor
        : (self.storyTitlesHeaderBar.usesSystemVerticalBar
            ? self.view.safeAreaLayoutGuide.topAnchor
            : self.storyTitlesHeaderBar.contentTopAnchor);

    NSMutableArray<NSLayoutConstraint *> *constraints = [NSMutableArray arrayWithArray:@[
        [mainStack.topAnchor constraintEqualToAnchor:banner.topAnchor constant:8],
        [mainStack.bottomAnchor constraintEqualToAnchor:banner.bottomAnchor constant:-8],
        [mainStack.leadingAnchor constraintEqualToAnchor:banner.leadingAnchor constant:12],
        [mainStack.trailingAnchor constraintEqualToAnchor:banner.trailingAnchor constant:-12],

        [bottomBorder.leadingAnchor constraintEqualToAnchor:banner.leadingAnchor],
        [bottomBorder.trailingAnchor constraintEqualToAnchor:banner.trailingAnchor],
        [bottomBorder.bottomAnchor constraintEqualToAnchor:banner.bottomAnchor],
        [bottomBorder.heightAnchor constraintEqualToConstant:1],

        [banner.topAnchor constraintEqualToAnchor:topAnchor],
        [banner.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [banner.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
    ]];
    if (accessoryDimension > 0) {
        [constraints addObject:[accessoryView.widthAnchor constraintEqualToConstant:accessoryDimension]];
        [constraints addObject:[accessoryView.heightAnchor constraintEqualToConstant:accessoryDimension]];
    }
    [NSLayoutConstraint activateConstraints:constraints];

    // Animate in: expand height from 0 so banner slides out from under the header bar,
    // pushing story titles down
    NSLayoutConstraint *collapseHeight = [banner.heightAnchor constraintEqualToConstant:0];
    collapseHeight.priority = UILayoutPriorityRequired;
    collapseHeight.active = YES;
    [self.view layoutIfNeeded];

    [UIView animateWithDuration:0.3 delay:0 options:UIViewAnimationOptionCurveEaseOut animations:^{
        collapseHeight.active = NO;
        [self updateTopBannerInsets];
        [self.view layoutIfNeeded];
    } completion:^(BOOL finished) {
        if (!finished || !revealAccessoryAfterExpansion) return;

        [UIView animateWithDuration:0.12 delay:0 options:UIViewAnimationOptionCurveEaseOut animations:^{
            accessoryView.alpha = 1;
        } completion:nil];
    }];
}

- (void)hideFetchingBanner {
    if (!self.fetchingBannerView) return;

    UIView *banner = self.fetchingBannerView;
    self.fetchingBannerView = nil;

    // Animate out: collapse height so banner slides back up under the header bar,
    // pulling story titles up
    NSLayoutConstraint *collapseHeight = [banner.heightAnchor constraintEqualToConstant:0];
    collapseHeight.priority = UILayoutPriorityRequired;

    [UIView animateWithDuration:0.25 delay:0 options:UIViewAnimationOptionCurveEaseIn animations:^{
        collapseHeight.active = YES;
        [self updateTopBannerInsets];
        [self.view layoutIfNeeded];
    } completion:^(BOOL finished) {
        [banner.layer removeAllAnimations];
        [banner removeFromSuperview];
    }];
}

- (void)updateTopBannerInsets {
    [self.view layoutIfNeeded];

    CGFloat totalHeight = 0;
    if (self.tryFeedBannerView) {
        CGFloat h = self.tryFeedBannerView.frame.size.height;
        if (h == 0) h = 44;
        totalHeight += h;
    }
    if (self.fetchingBannerView) {
        CGFloat h = self.fetchingBannerView.frame.size.height;
        if (h == 0) h = 32;
        totalHeight += h;
    }

    CGFloat previousTop = self.storyTitlesTable.contentInset.top;
    UIEdgeInsets inset = self.storyTitlesTable.contentInset;
    inset.top = totalHeight;
    self.storyTitlesTable.contentInset = inset;
    self.storyTitlesTable.scrollIndicatorInsets = inset;

    // Only force scroll position when a banner first appears (inset going from 0 to non-zero)
    if (totalHeight > 0 && previousTop == 0) {
        [self.storyTitlesTable setContentOffset:CGPointMake(0, -self.storyTitlesTable.adjustedContentInset.top) animated:NO];
    }
}

- (void)connection:(NSURLConnection *)connection didFailWithError:(NSError *)error {
    
    // inform the user
    NSLog(@"Connection failed! Error - %@",
          [error localizedDescription]);
    
    self.pageFetching = NO;
    
	// User clicking on another link before the page loads is OK.
	if ([error code] != NSURLErrorCancelled) {
		[self informError:error];
	}
}

- (UITableViewCell *)makeLoadingCell {
    NSInteger height = 41;
    UITableViewCell *cell = [[UITableViewCell alloc]
                             initWithStyle:UITableViewCellStyleSubtitle
                             reuseIdentifier:@"NoReuse"];
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    
    if (self.pageFinished) {
        BOOL premiumRestriction = !appDelegate.isPremium &&
        storiesCollection.isRiverView &&
        !storiesCollection.isDailyBriefing &&
        ![TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder] &&
        !storiesCollection.isReadView &&
        !storiesCollection.isWidgetView &&
        !storiesCollection.isSocialView &&
        !storiesCollection.isSavedView;
        
        UIImage *img = [UIImage imageNamed:@"fleuron.png"];
        UIImageView *fleuron = [[UIImageView alloc] initWithImage:img];
        
        UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
        if (!self.isPhoneOrCompact
            && !appDelegate.detailViewController.storyTitlesOnLeft
            && UIInterfaceOrientationIsPortrait(orientation)) {
            height = height - kTableViewShortRowDifference;
        }

        fleuron.translatesAutoresizingMaskIntoConstraints = NO;
        fleuron.contentMode = UIViewContentModeCenter;
        fleuron.tag = 99;
        [cell.contentView addSubview:fleuron];
        [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:fleuron
                                                                     attribute:NSLayoutAttributeHeight
                                                                     relatedBy:NSLayoutRelationEqual toItem:nil
                                                                     attribute:NSLayoutAttributeNotAnAttribute
                                                                    multiplier:1.0 constant:height]];
        [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:fleuron
                                                                     attribute:NSLayoutAttributeCenterX
                                                                     relatedBy:NSLayoutRelationEqual
                                                                        toItem:cell.contentView
                                                                     attribute:NSLayoutAttributeCenterX
                                                                    multiplier:1.0 constant:0]];
        [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:fleuron
                                                                     attribute:NSLayoutAttributeTop
                                                                     relatedBy:NSLayoutRelationEqual
                                                                        toItem:cell.contentView
                                                                     attribute:NSLayoutAttributeTop
                                                                    multiplier:1.0 constant:height/2]];
        cell.backgroundColor = [UIColor clearColor];
        
        if (premiumRestriction) {
            UILabel *premiumLabel = [[UILabel alloc] init];
            premiumLabel.translatesAutoresizingMaskIntoConstraints = NO;
            NSString *premiumText = @"Reading by folder is only available to\npremium subscribers";
            NSDictionary *attribs = @{NSForegroundColorAttributeName: UIColorFromRGB(0x0c0c0c),
                                      NSFontAttributeName: [UIFont systemFontOfSize:14],
                                      };
            NSMutableAttributedString *attributedText = [[NSMutableAttributedString alloc]
                                                         initWithString:premiumText attributes:attribs];
            
            NSRange blueRange = [premiumText rangeOfString:@"premium subscribers"];
            [attributedText setAttributes:@{NSForegroundColorAttributeName: UIColorFromRGB(0x2030C0),
                                            NSFontAttributeName: [UIFont systemFontOfSize:14],
                                            }
                                    range:blueRange];
            
            premiumLabel.attributedText = attributedText;
            premiumLabel.numberOfLines = 2;
            premiumLabel.textAlignment = NSTextAlignmentCenter;
            premiumLabel.userInteractionEnabled = YES;

            UITapGestureRecognizer *tapGestureRecognizer = [[UITapGestureRecognizer alloc]
                                                            initWithTarget:self action:@selector(openPremiumDialog:)];
            tapGestureRecognizer.numberOfTapsRequired = 1;
            [premiumLabel addGestureRecognizer:tapGestureRecognizer];

            [cell.contentView addSubview:premiumLabel];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:premiumLabel
                                                                         attribute:NSLayoutAttributeCenterX
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:cell.contentView
                                                                         attribute:NSLayoutAttributeCenterX
                                                                        multiplier:1.0 constant:0]];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:premiumLabel
                                                                         attribute:NSLayoutAttributeLeading
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:cell.contentView
                                                                         attribute:NSLayoutAttributeLeading
                                                                        multiplier:1.0 constant:24]];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:premiumLabel
                                                                         attribute:NSLayoutAttributeTrailing
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:cell.contentView
                                                                         attribute:NSLayoutAttributeTrailing
                                                                        multiplier:1.0 constant:-24]];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:premiumLabel
                                                                         attribute:NSLayoutAttributeTop
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:fleuron
                                                                         attribute:NSLayoutAttributeBottom
                                                                        multiplier:1.0 constant:height/2]];
        } else if (!self.isMarkReadOnScroll) {
            UIButton *markReadButton = [UIButton buttonWithType:UIButtonTypeCustom];
            
            markReadButton.titleLabel.font = [UIFont systemFontOfSize:14];
            [markReadButton setTitle:[NBLocalization text:@"   Mark All Stories as Read   "] forState:UIControlStateNormal];
            
            [markReadButton addTarget:self action:@selector(doMarkAllRead:) forControlEvents:UIControlEventTouchUpInside];
            
            markReadButton.tintColor = UIColor.whiteColor;
            markReadButton.backgroundColor = UIColorFromFixedRGB(0x939EAF);
            markReadButton.layer.cornerRadius = 10;
            
            [markReadButton sizeToFit];
            
            markReadButton.translatesAutoresizingMaskIntoConstraints = NO;
            
            [cell.contentView addSubview:markReadButton];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:markReadButton
                                                                         attribute:NSLayoutAttributeCenterX
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:cell.contentView
                                                                         attribute:NSLayoutAttributeCenterX
                                                                        multiplier:1.0 constant:0]];
            [cell.contentView addConstraint:[NSLayoutConstraint constraintWithItem:markReadButton
                                                                         attribute:NSLayoutAttributeTop
                                                                         relatedBy:NSLayoutRelationEqual
                                                                            toItem:fleuron
                                                                         attribute:NSLayoutAttributeBottom
                                                                        multiplier:1.0 constant:height/2]];
        }
        
        return cell;
    } else {
        if (!self.storyLoadingCell) {
            self.storyLoadingCell = [[NBLoadingCell alloc] initWithFrame:CGRectMake(0, 0, self.view.frame.size.width, height)];
        }
        return self.storyLoadingCell;
    }
    
    return cell;
}

#pragma mark -
#pragma mark Table View - Feed List

- (StoryTextLayoutCache *)storyTextLayoutCache {
    if (!_storyTextLayoutCache) _storyTextLayoutCache = [[StoryTextLayoutCache alloc] init];
    return _storyTextLayoutCache;
}

- (void)prefetchStoryImagesForRows:(NSArray<NSIndexPath *> *)indexPaths {
    if ([[ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] isEqualToString:@"none"]) {
        [self.storyThumbnailPrefetcher cancelAll];
        return;
    }
    NSMutableArray<NSString *> *storyHashes = [NSMutableArray arrayWithCapacity:MIN(indexPaths.count, 24)];
    for (NSIndexPath *indexPath in [indexPaths subarrayWithRange:NSMakeRange(0, MIN(indexPaths.count, 24))]) {
        NSDictionary *descriptor = [self storyRowDescriptorForIndexPath:indexPath];
        if (!descriptor) continue;
        NSDictionary *story = [self clusterStoryForIndexPath:indexPath] ?: [self getStoryAtLocation:[self storyLocationForIndexPath:indexPath]];
        NSString *storyHash = story[@"story_hash"];
        if ([storyHash isKindOfClass:[NSString class]] && storyHash.length) [storyHashes addObject:storyHash];
    }
    if (!self.storyThumbnailPrefetcher && storyHashes.count) {
        self.storyThumbnailPrefetcher = [[StoryThumbnailPrefetcher alloc] initWithAppDelegate:appDelegate];
    }
    [self.traitCollection performAsCurrentTraitCollection:^{
        [self.storyThumbnailPrefetcher prefetchStoryHashes:storyHashes];
    }];
}

- (void)prefetchStoryFaviconsForRows:(NSArray<NSIndexPath *> *)indexPaths {
    NSMutableArray<FeedIconPreparationRequest *> *requests = [NSMutableArray array];
    NSMutableSet<NSString *> *seen = [NSMutableSet set];
    // FeedDetailObjCViewController.m snapshots the exact feed IDs of nearby regular and cluster rows without loading originals.
    for (NSIndexPath *indexPath in [indexPaths subarrayWithRange:NSMakeRange(0, MIN(indexPaths.count, 24))]) {
        if (![self storyRowDescriptorForIndexPath:indexPath]) continue;
        NSDictionary *story = [self clusterStoryForIndexPath:indexPath] ?: [self getStoryAtLocation:[self storyLocationForIndexPath:indexPath]];
        id rawFeedID = story[@"story_feed_id"];
        if (!rawFeedID || rawFeedID == NSNull.null) continue;
        NSString *feedID = [appDelegate feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", rawFeedID]];
        if (!feedID.length || [seen containsObject:feedID]) continue;
        [seen addObject:feedID];
        [requests addObject:[[FeedIconPreparationRequest alloc] initWithKey:feedID size:CGSizeMake(16, 16)]];
    }
    if (requests.count) {
        self.storyFaviconPreparation = [appDelegate prepareFavicons:requests maximumRequestCount:24];
    } else {
        [appDelegate cancelFaviconPreparation:self.storyFaviconPreparation];
        self.storyFaviconPreparation = nil;
    }
}

- (void)tableView:(UITableView *)tableView prefetchRowsAtIndexPaths:(NSArray<NSIndexPath *> *)indexPaths {
    if (tableView != self.storyTitlesTable || !self.isLegacyTable || self.isDashboard ||
        storiesCollection.isDailyBriefing || CGRectGetWidth(tableView.bounds) <= 0) return;

    NSMutableArray<NSIndexPath *> *requestedRows = [self.storyTextLayoutPrefetchRows mutableCopy] ?: [NSMutableArray array];
    for (NSIndexPath *indexPath in indexPaths) {
        [requestedRows removeObject:indexPath];
        [requestedRows addObject:indexPath];
    }
    if (requestedRows.count > 24) [requestedRows removeObjectsInRange:NSMakeRange(0, requestedRows.count - 24)];
    self.storyTextLayoutPrefetchRows = requestedRows;
    [self prefetchStoryImagesForRows:requestedRows];
    [self prefetchStoryFaviconsForRows:requestedRows];
    if (![self.storyPreviewPrefetchActiveRows isSubsetOfSet:[NSSet setWithArray:requestedRows]]) {
        [self.storyPreviewPrefetchOperation cancel];
    }

    if ([self prepareStoryTextLayoutsForRows:indexPaths preparedPreviews:nil]) {
        [self warmMissingPrefetchedStoryPreviews];
    }
}

- (BOOL)prepareStoryTextLayoutsForRows:(NSArray<NSIndexPath *> *)indexPaths
                    preparedPreviews:(NSDictionary<NSString *, NSString *> *)preparedPreviews {
    UITableView *tableView = self.storyTitlesTable;
    if (!indexPaths.count || !self.isLegacyTable || self.isDashboard || storiesCollection.isDailyBriefing ||
        CGRectGetWidth(tableView.bounds) <= 0) return NO;

    // FeedDetailObjCViewController.m: the text is prepared at the width and beside the image the row layout
    // (StoryRowLayout.swift) gives it, as fittedHeightForStory measures it and FeedDetailTableCell.m draws it.
    BOOL hidesPreview = [StoryRowLayout hidesPreview];
    CGFloat comfortMargin = [ReaderAppearance titleComfortMargin];
    BOOL river = storiesCollection.isRiverView || storiesCollection.isSavedView ||
        storiesCollection.isReadView || storiesCollection.isWidgetView || storiesCollection.isSocialView ||
        storiesCollection.isSocialRiverView;
    // FeedDetailObjCViewController.m matches FeedDetailTableCell.m: only a byline above the title pads the top.
    CGFloat riverPadding = [ReaderAppearance storyRowTopPaddingWithRiver:river comfortMargin:comfortMargin];
    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    NSString *rawStyle = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] ?: @"";
    CGFloat boundsWidth = CGRectGetWidth(tableView.bounds);
    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByWordWrapping;
    paragraphStyle.alignment = NSTextAlignmentLeft;
    paragraphStyle.lineHeightMultiple = 0.95f;
    BOOL shortTitles = [self isShortTitles];
    BOOL needsPreviewPreparation = NO;
    NSDictionary<NSString *, NSString *> *previousOverrides = self.storyLayoutPreviewOverrides;
    self.storyLayoutPreviewOverrides = preparedPreviews;
    @try {

        // FeedDetailObjCViewController.m snapshots only nearby regular rows; clusters keep their existing drawing path.
        for (NSIndexPath *indexPath in [indexPaths subarrayWithRange:NSMakeRange(0, MIN(indexPaths.count, 24))]) {
            NSDictionary *descriptor = [self storyRowDescriptorForIndexPath:indexPath];
            if (!descriptor || [descriptor[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeStory) continue;
            NSInteger location = [self storyLocationForIndexPath:indexPath];
            NSDictionary *story = [self getStoryAtLocation:location];
            if (!story) continue;
            NSString *title = [story[@"story_title"] isKindOfClass:[NSString class]] ?
                [story[@"story_title"] stringByDecodingHTMLEntities] : @"";
            NSString *preview = @"";
            if (self.textSize != FeedDetailTextSizeTitleOnly && !hidesPreview) {
                NSString *cacheKey = [self storyRenderCacheKeyForStory:story location:location];
                preview = preparedPreviews[cacheKey] ?: [self.storyPreviewTextCache objectForKey:cacheKey];
                // FeedDetailObjCViewController.m restores evicted previews off main before preparing their exact layouts.
                if (!preview) {
                    needsPreviewPreparation = YES;
                    continue;
                }
            }
            StoryRowLayout *row = [[StoryRowLayout alloc] initWithBoundsWidth:boundsWidth fontSize:fontDescriptor.pointSize
                                                                  imageStyle:rawStyle river:river timestamp:[story[@"story_timestamp"] integerValue]];
            NSString *imageStyle = row.previewStyle;
            NSMutableArray<StoryTextLayoutRequest *> *requests = [NSMutableArray arrayWithCapacity:2];
            // FeedDetailObjCViewController.m prepares both widths so thumbnail arrival cannot delay or change the text.
            NSInteger variants = [imageStyle isEqualToString:@"none"] ? 1 : 2;
            for (NSInteger variant = 0; variant < variants; variant++) {
                BOOL hasImage = variant == 1;
                CGFloat width = [StoryTextLayoutRequest contentWidthForBoundsWidth:row.textWidth
                                                                       imageStyle:imageStyle hasImage:hasImage];
                [requests addObject:[[StoryTextLayoutRequest alloc]
                    initWithTitle:title preview:preview ?: @"" contentWidth:width
                    fontPointSize:fontDescriptor.pointSize textSize:self.textSize shortTitles:shortTitles
                    river:river comfortMargin:comfortMargin riverPadding:riverPadding
                    hasImage:hasImage read:![storiesCollection isStoryUnread:story] paragraphStyle:paragraphStyle]];
            }
            NSString *identifier = [NSString stringWithFormat:@"%ld:%ld", (long)indexPath.section, (long)indexPath.row];
            [self.storyTextLayoutCache prefetch:requests identifier:identifier];
        }
    } @finally {
        // FeedDetailObjCViewController.m lends only normalized strings to synchronous height calculation, never retains raw sources.
        self.storyLayoutPreviewOverrides = previousOverrides;
    }
    return needsPreviewPreparation;
}

- (void)tableView:(UITableView *)tableView cancelPrefetchingForRowsAtIndexPaths:(NSArray<NSIndexPath *> *)indexPaths {
    if (tableView != self.storyTitlesTable) return;
    NSMutableArray<NSIndexPath *> *requestedRows = [self.storyTextLayoutPrefetchRows mutableCopy];
    [requestedRows removeObjectsInArray:indexPaths];
    self.storyTextLayoutPrefetchRows = requestedRows;
    [self prefetchStoryImagesForRows:requestedRows];
    [self prefetchStoryFaviconsForRows:requestedRows];
    if ([self.storyPreviewPrefetchActiveRows intersectsSet:[NSSet setWithArray:indexPaths]]) {
        [self.storyPreviewPrefetchOperation cancel];
    }
    NSMutableArray<NSString *> *identifiers = [NSMutableArray arrayWithCapacity:indexPaths.count];
    for (NSIndexPath *indexPath in indexPaths) {
        [identifiers addObject:[NSString stringWithFormat:@"%ld:%ld", (long)indexPath.section, (long)indexPath.row]];
    }
    [_storyTextLayoutCache cancelPrefetch:identifiers];
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView {
    if (!self.messageView.hidden) {
        return 0;
    }

    if (tableView == self.storyTitlesTable && storiesCollection.isDailyBriefing) {
        return [(FeedDetailViewController *)self dailyBriefingSectionCount];
    }

    return 1;
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section { 
    if (!self.messageView.hidden) {
        return 0;
    }

    if (tableView == self.storyTitlesTable && storiesCollection.isDailyBriefing) {
        return [(FeedDetailViewController *)self dailyBriefingNumberOfRowsInSection:section];
    }

    NSInteger storyCount = self.isLegacyTable ? [self storyRowDescriptors].count : storiesCollection.storyLocationsCount;

    // The +1 is for the finished/loading bar.
    return storyCount + 1;
}

- (UIView *)tableView:(UITableView *)tableView viewForHeaderInSection:(NSInteger)section {
    if (tableView != self.storyTitlesTable || !storiesCollection.isDailyBriefing) {
        return nil;
    }

    DailyBriefingSectionInfo *sectionInfo = [(FeedDetailViewController *)self dailyBriefingSectionInfoForSection:section];
    if (!sectionInfo || sectionInfo.isLoadingSection) {
        return nil;
    }

    CGFloat width = CGRectGetWidth(tableView.bounds);
    UIView *headerView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, width, NBDailyBriefingSectionHeaderHeight)];
    headerView.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xEAECE6, 0xEBDDCC, 0x3A3A3C, 0x2C2C2E);

    UIView *separator = [[UIView alloc] initWithFrame:CGRectMake(0, NBDailyBriefingSectionHeaderHeight - 1, width, 1)];
    separator.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleTopMargin;
    separator.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xD9DDD5, 0xD9CDBE, 0x4A4A4C, 0x242426);
    [headerView addSubview:separator];

    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    UIFont *titleFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:fontDescriptor.pointSize];
    UIFont *dateFont = [UIFont fontWithName:@"WhitneySSm-Book" size:MAX(titleFont.pointSize - 1, 10)];
    UIColor *titleColor = UIColorFromLightSepiaMediumDarkRGB(0x4C4D4A, 0x5C4A3D, 0xE0E0E0, 0xE8E8E8);
    UIColor *dateColor = UIColorFromLightSepiaMediumDarkRGB(0x767974, 0x7D6F61, 0xA5A5AA, 0x98989D);

    CGFloat leftInset = 12.0f;
    CGFloat rightInset = 8.0f;
    CGFloat disclosureSize = 29.0f;
    CGFloat dateWidth = MIN(120.0f, ceil([sectionInfo.dateText sizeWithAttributes:@{NSFontAttributeName: dateFont}].width) + 4.0f);
    CGFloat textHeight = NBDailyBriefingSectionHeaderHeight;
    CGFloat disclosureX = width - rightInset - disclosureSize;
    CGFloat dateX = MAX(leftInset + 80.0f, disclosureX - 8.0f - dateWidth);
    CGFloat titleWidth = MAX(60.0f, dateX - leftInset - 8.0f);

    UILabel *titleLabel = [[UILabel alloc] initWithFrame:CGRectMake(leftInset, 0, titleWidth, textHeight)];
    titleLabel.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    titleLabel.font = titleFont;
    titleLabel.textColor = titleColor;
    titleLabel.backgroundColor = UIColor.clearColor;
    titleLabel.text = sectionInfo.title;
    titleLabel.lineBreakMode = NSLineBreakByTruncatingTail;
    [headerView addSubview:titleLabel];

    UILabel *dateLabel = [[UILabel alloc] initWithFrame:CGRectMake(dateX, 0, MAX(0, dateWidth), textHeight)];
    dateLabel.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
    dateLabel.font = dateFont;
    dateLabel.textColor = dateColor;
    dateLabel.backgroundColor = UIColor.clearColor;
    dateLabel.textAlignment = NSTextAlignmentRight;
    dateLabel.text = sectionInfo.dateText;
    dateLabel.lineBreakMode = NSLineBreakByTruncatingTail;
    [headerView addSubview:dateLabel];

    UIImage *disclosureBorder = [UIImage imageNamed:@"disclosure_border"];
    if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleSepia]) {
        disclosureBorder = [UIImage imageNamed:@"disclosure_border_sepia"];
    } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleMedium]) {
        disclosureBorder = [UIImage imageNamed:@"disclosure_border_medium"];
    } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleDark]) {
        disclosureBorder = [UIImage imageNamed:@"disclosure_border_dark"];
    }

    UIImageView *disclosureBorderView = [[UIImageView alloc] initWithFrame:CGRectMake(disclosureX, CGRectGetMidY(headerView.bounds) - disclosureSize/2.0f, disclosureSize, disclosureSize)];
    disclosureBorderView.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
    disclosureBorderView.image = disclosureBorder;
    [headerView addSubview:disclosureBorderView];

    UIImageView *disclosureView = [[UIImageView alloc] initWithFrame:CGRectMake(disclosureX, CGRectGetMidY(headerView.bounds) - disclosureSize/2.0f, disclosureSize, disclosureSize)];
    disclosureView.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
    disclosureView.contentMode = UIViewContentModeCenter;
    disclosureView.image = [UIImage imageNamed:(sectionInfo.isCollapsed ? @"disclosure.png" : @"disclosure_down.png")];
    [headerView addSubview:disclosureView];

    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    button.frame = headerView.bounds;
    button.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    button.tag = section;
    button.accessibilityLabel = [NSString stringWithFormat:@"%@, %@, %@", sectionInfo.title, sectionInfo.dateText, sectionInfo.isCollapsed ? @"collapsed" : @"expanded"];
    [button addTarget:self action:@selector(didToggleDailyBriefingSection:) forControlEvents:UIControlEventTouchUpInside];
    [headerView addSubview:button];

    // FeedDetailObjCViewController.m mirrors the briefing section header for a right-to-left interface: the title
    // leads from the right and the date and disclosure arrow trail on the left.
    if (NBLocalization.isRightToLeft) {
        for (UIView *view in @[titleLabel, dateLabel, disclosureBorderView, disclosureView]) {
            view.frame = [NBLocalization directionalRect:view.frame within:headerView.bounds rightToLeft:YES];
            if (view.autoresizingMask & UIViewAutoresizingFlexibleLeftMargin) {
                view.autoresizingMask = (view.autoresizingMask & ~UIViewAutoresizingFlexibleLeftMargin) | UIViewAutoresizingFlexibleRightMargin;
            }
        }
        dateLabel.textAlignment = NSTextAlignmentLeft;
        if (sectionInfo.isCollapsed) {
            disclosureView.image = [disclosureView.image imageWithHorizontallyFlippedOrientation];
        }
    }

    return headerView;
}

- (CGFloat)tableView:(UITableView *)tableView heightForHeaderInSection:(NSInteger)section {
    if (tableView != self.storyTitlesTable || !storiesCollection.isDailyBriefing) {
        return 0.0f;
    }

    DailyBriefingSectionInfo *sectionInfo = [(FeedDetailViewController *)self dailyBriefingSectionInfoForSection:section];
    return (!sectionInfo || sectionInfo.isLoadingSection) ? 0.01f : NBDailyBriefingSectionHeaderHeight;
}

- (void)didToggleDailyBriefingSection:(UIButton *)button {
    if (!storiesCollection.isDailyBriefing) {
        return;
    }

    [(FeedDetailViewController *)self toggleDailyBriefingSectionAt:button.tag];

    NSIndexSet *sections = [NSIndexSet indexSetWithIndex:button.tag];
    [self.storyTitlesTable reloadSections:sections withRowAnimation:UITableViewRowAnimationAutomatic];

    NSInteger location = storiesCollection.locationOfActiveStory;
    NSIndexPath *indexPath = [self indexPathForStoryLocation:location];
    if (indexPath && location >= 0 && self.view.window != nil) {
        [self.storyTitlesTable selectRowAtIndexPath:indexPath animated:NO scrollPosition:UITableViewScrollPositionNone];
    }
}

- (UITableViewCell *)tableView:(UITableView *)tableView 
         cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    NSInteger storyCount = storiesCollection.storyLocationsCount;
    NSDictionary *rowDescriptor = self.isLegacyTable ? [self storyRowDescriptorForIndexPath:indexPath] : nil;
    if (rowDescriptor && [rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeRelevanceGroup) {
        RelevanceGroupHeaderCell *headerCell = [tableView dequeueReusableCellWithIdentifier:RelevanceGroupHeaderCell.reuseIdentifier];
        if (!headerCell) headerCell = [[RelevanceGroupHeaderCell alloc] initWithStyle:UITableViewCellStyleDefault
                                                                      reuseIdentifier:RelevanceGroupHeaderCell.reuseIdentifier];
        [headerCell configureWithTier:[rowDescriptor[FeedDetailVisibleRowRelevanceTierKey] integerValue] controller:self];
        return headerCell;
    }
    if (rowDescriptor && [rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeRelevanceIntro) {
        RelevanceIntroCell *introCell = [tableView dequeueReusableCellWithIdentifier:RelevanceIntroCell.reuseIdentifier];
        if (!introCell) introCell = [[RelevanceIntroCell alloc] initWithStyle:UITableViewCellStyleDefault
                                                               reuseIdentifier:RelevanceIntroCell.reuseIdentifier];
        [introCell configureWithController:self];
        return introCell;
    }
    if (rowDescriptor && [rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeNewStories) {
        NewStoriesRowCell *rowCell = [tableView dequeueReusableCellWithIdentifier:NewStoriesRowCell.reuseIdentifier];
        if (!rowCell) rowCell = [[NewStoriesRowCell alloc] initWithStyle:UITableViewCellStyleDefault
                                                         reuseIdentifier:NewStoriesRowCell.reuseIdentifier];
        FeedDetailViewController *controller = (FeedDetailViewController *)self;
        [rowCell configureWithCount:controller.newStoriesRowCount atBottom:controller.newStoriesRowAtBottom];
        return rowCell;
    }
    BOOL isClusterRow = [rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeCluster;
    NSInteger location = [self storyLocationForIndexPath:indexPath];
    NSInteger parentLocation = isClusterRow ? [self storyLocationForScrollingAtIndexPath:indexPath] : location;
    BOOL shouldMeasureRender = tableView == self.storyTitlesTable &&
        storiesCollection.isDailyBriefing &&
        location < storyCount;
    CFTimeInterval renderStartedAt = shouldMeasureRender ? NBDailyBriefingNow() : 0;
    
    NSString *cellIdentifier;
    NSDictionary *feed ;
    
    if ([FeedRowLoadingDecision shouldShowLoadingCellWithIsLegacyTable:self.isLegacyTable
                                                      isDailyBriefing:storiesCollection.isDailyBriefing
                                                      hasRowDescriptor:rowDescriptor != nil
                                                         storyLocation:location
                                                            storyCount:storyCount]) {
        return [self makeLoadingCell];
    }
    
    
    if (storiesCollection.isRiverView ||
        storiesCollection.isSocialView ||
        storiesCollection.isSavedView ||
        storiesCollection.isReadView ||
        storiesCollection.isReadView) {
        cellIdentifier = @"FeedRiverDetailCellIdentifier";
    } else {
        cellIdentifier = @"FeedDetailCellIdentifier";
    }
    
    FeedDetailTableCell *cell = (FeedDetailTableCell *)[tableView
                                                        dequeueReusableCellWithIdentifier:cellIdentifier];
    if (cell == nil) {
        cell = [[FeedDetailTableCell alloc] initWithStyle:UITableViewCellStyleDefault
                                          reuseIdentifier:cellIdentifier];
    }
    
    for (UIView *view in cell.contentView.subviews) {
        if ([view isKindOfClass:[UIImageView class]] && ((UIImageView *)view).tag == 99) {
            [view removeFromSuperview];
            break;
        }
    }
    NSDictionary *story = isClusterRow ? rowDescriptor[FeedDetailVisibleRowClusterStoryKey] : [self getStoryAtLocation:location];
    if (!story) {
        return [self makeLoadingCell];
    }
    
    id feedId = [story objectForKey:@"story_feed_id"];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    feedIdStr = [appDelegate feedIdWithoutSearchQuery:feedIdStr];
    
    BOOL preferActiveFeeds = storiesCollection.isSocialView || storiesCollection.isSocialRiverView;
    feed = [appDelegate feedMetadataForStory:story preferActiveFeeds:preferActiveFeeds];
    
    NSString *siteTitle = [feed objectForKey:@"feed_title"];
    cell.siteTitle = siteTitle; 

    NSString *title = [story objectForKey:@"story_title"];
    cell.storyTitle = [title stringByDecodingHTMLEntities];
    
    cell.storyDate = isClusterRow ? [Utilities formatClusterDateFromTimestamp:[[story objectForKey:@"story_timestamp"] integerValue]]
                                 : [story objectForKey:@"short_parsed_date"];
    cell.storyTimestamp = [[story objectForKey:@"story_timestamp"] integerValue];
    cell.isSaved = !isClusterRow && [[story objectForKey:@"starred"] boolValue];
    cell.isShared = !isClusterRow && [[story objectForKey:@"shared"] boolValue];
    id relevanceVote = story[@"relevance_vote"];
    cell.relevanceVote = !isClusterRow && [relevanceVote isKindOfClass:NSNumber.class] ? [relevanceVote integerValue] : 0;
    cell.storyHash = story[@"story_hash"];
    // FeedDetailObjCViewController.m gives a team story its own site's pill, "Read by devon" or "3 of 5 read"
    // (TeamReading.swift). Stories without team_reads, every story of an account on no team among them, get none.
    cell.teamReadText = isClusterRow ? nil : [TeamStoryList pillTextForStory:story];
    cell.teamReadIsReceipts = cell.teamReadText && [TeamStoryList pillIsReceiptsForStory:story];
    cell.teamReadDetail = cell.teamReadText ? [TeamStoryList pillAccessibilityForStory:story] : nil;
    UIFont *summaryFont = [UIFont fontWithName:@"WhitneySSm-Book" size:11] ?: [UIFont systemFontOfSize:11];
    cell.teamStorySummary = isClusterRow ? nil : [TeamStoryActions storySummaryAttributedTextForStory:story font:summaryFont];
    cell.teamStoryIgnored = !isClusterRow && [TeamStoryActions storyIsIgnored:story];
    cell.clusterTier = isClusterRow ? [StoryClusterDisplayDecision normalizedClusterTierValue:story[@"cluster_tier"]] : nil;
    NSString *storyIdentifier = [story[@"story_hash"] isKindOfClass:[NSString class]] ? story[@"story_hash"] : [NSString stringWithFormat:@"%@", @(location)];
    cell.accessibilityIdentifier = [NSString stringWithFormat:@"story-row-%@", storyIdentifier];
    
    if (!isClusterRow && [[story objectForKey:@"story_authors"] class] != [NSNull class]) {
        cell.storyAuthor = [[story objectForKey:@"story_authors"] stringByReplacingOccurrencesOfString:@"\"" withString:@""];
    } else {
        cell.storyAuthor = @"";
    }
    
    // FeedDetailObjCViewController.m: the row layouts (StoryRowLayout.swift) apply to the rows this controller
    // measures with them (fittedHeightForStory): every story row of the list but the Daily Briefing's.
    BOOL usesRowLayout = self.isLegacyTable && !isClusterRow && !storiesCollection.isDailyBriefing;
    cell.storyContent = nil;
    if (!isClusterRow && self.textSize != FeedDetailTextSizeTitleOnly && !(usesRowLayout && [StoryRowLayout hidesPreview])) {
        NSString *content = [self cachedPreviewTextForStory:story location:location];
        cell.storyContent = [content length] ? content : nil;
    }
    BOOL riverRow = storiesCollection.isRiverView || storiesCollection.isSavedView || storiesCollection.isReadView ||
        storiesCollection.isWidgetView || storiesCollection.isSocialView || storiesCollection.isSocialRiverView;
    cell.storyKicker = usesRowLayout ? [StoryRowLayout kickerForStory:story siteTitle:siteTitle river:riverRow] : nil;
    cell.storyKickerIsSite = usesRowLayout && [StoryRowLayout kickerIsSiteForStory:story];
    cell.siteDomain = usesRowLayout ? [StoryRowLayout domainForFeed:feed] : nil;
    cell.storyIndex = location + 1;
    // The same test fittedHeightForStory makes, so the row is drawn with the image its height allowed for.
    NSString *rowImageStyle = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey];
    cell.expectsImage = usesRowLayout && rowImageStyle.length && ![rowImageStyle isEqualToString:@"none"] &&
        [self storyIsExpectedToShowImage:story];
    
    // feed color bar border
    unsigned int colorBorder = 0;
    NSString *faviconColor = [feed valueForKey:@"favicon_fade"];

    if ([faviconColor class] == [NSNull class] || !faviconColor) {
        faviconColor = @"707070";
    }    
    NSScanner *scannerBorder = [NSScanner scannerWithString:faviconColor];
    [scannerBorder scanHexInt:&colorBorder];

    cell.feedColorBar = UIColorFromFixedRGB(colorBorder);
    
    // feed color bar border
    NSString *faviconFade = [feed valueForKey:@"favicon_color"];
    if ([faviconFade class] == [NSNull class] || !faviconFade) {
        faviconFade = @"505050";
    }    
    scannerBorder = [NSScanner scannerWithString:faviconFade];
    [scannerBorder scanHexInt:&colorBorder];
    cell.feedColorBarTopBorder =  UIColorFromFixedRGB(colorBorder);
    
    // favicon
    UIImage *preparedFavicon = self.isLegacyTable && !self.isDashboard && !storiesCollection.isDailyBriefing ?
        [appDelegate preparedFavicon:feedIdStr size:CGSizeMake(16, 16)] : nil;
    if (preparedFavicon) [cell setPreparedSiteFavicon:preparedFavicon];
    else cell.siteFavicon = [appDelegate getFavicon:feedIdStr];
    cell.hasAlpha = NO;
    
    // undread indicator

    NSDictionary *parentStory = isClusterRow && parentLocation != NSNotFound ? [self getStoryAtLocation:parentLocation] : nil;
    int score = isClusterRow ?
        ([story[@"score"] respondsToSelector:@selector(integerValue)] ? [story[@"score"] integerValue] : 0) :
        [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
    cell.storyScore = score;

    cell.isRead = isClusterRow ? [self isClusterStoryRead:story parentStory:parentStory] : ![storiesCollection isStoryUnread:story];
    cell.isReadAvailable = !isClusterRow && storiesCollection.canMarkStoriesRead;
    cell.textSize = self.textSize;
    cell.isShort = NO;
    cell.isClusterStory = isClusterRow;
    // FeedDetailObjCViewController.m: a story and the related stories under it read as one block, so no rule is
    // drawn between them. Only the last row of the cluster keeps the rule that closes it.
    NSDictionary *nextRow = [self storyRowDescriptorForIndexPath:[NSIndexPath indexPathForRow:indexPath.row + 1
                                                                                    inSection:indexPath.section]];
    BOOL clusterContinues = self.isLegacyTable && !storiesCollection.isDailyBriefing && nextRow &&
        [nextRow[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeCluster;
    cell.separatorInset = clusterContinues ? UIEdgeInsetsMake(0, 0, 0, 10000) : tableView.separatorInset;
    cell.storyTextLayoutCache = self.isLegacyTable && !isClusterRow && !storiesCollection.isDailyBriefing ?
        self.storyTextLayoutCache : nil;
    cell.isDailyBriefingSummary = !isClusterRow && [story[@"is_daily_briefing_summary"] boolValue];
    
    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    if (!self.isPhoneOrCompact &&
        !appDelegate.detailViewController.storyTitlesOnLeft &&
        UIInterfaceOrientationIsPortrait(orientation)) {
        cell.isShort = YES;
    }
    
    cell.isRiverOrSocial = NO;
    if (!isClusterRow && (storiesCollection.isRiverView ||
        storiesCollection.isSavedView ||
        storiesCollection.isReadView ||
        storiesCollection.isWidgetView ||
        storiesCollection.isSocialView ||
        storiesCollection.isSocialRiverView)) {
        cell.isRiverOrSocial = YES;
    }

    if (!self.isPhoneOrCompact) {
        NSInteger rowIndex = [storiesCollection locationOfActiveStory];
        if (!isClusterRow && rowIndex == location) {
            [self tableView:tableView selectRowAtIndexPath:indexPath animated:NO];
        }
    }
    
    [cell setupGestures];
    if (cell.shouldDrag) {
        cell.delegate = self;
        // FeedDetailObjCViewController.m gives edge navigation priority over configured row actions.
        UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
        UIGestureRecognizer *edgeGesture = self.isPhoneOrCompact ? navController.interactivePopGestureRecognizer : self.feedListEdgeSwipeGesture;
        for (UIGestureRecognizer *gesture in cell.gestureRecognizers) {
            if (edgeGesture && [gesture isKindOfClass:UIPanGestureRecognizer.class]) {
                [gesture requireGestureRecognizerToFail:edgeGesture];
            }
        }
    }
    
    [cell setNeedsDisplay];
    if (shouldMeasureRender) {
        double elapsedMs = NBDailyBriefingElapsedMs(renderStartedAt);
        self.dailyBriefingCellCallCount += 1;
        self.dailyBriefingCellTotalMs += elapsedMs;
        if (elapsedMs > self.dailyBriefingCellMaxMs) {
            self.dailyBriefingCellMaxMs = elapsedMs;
            self.dailyBriefingCellMaxRow = location;
        }
    }
    
    return cell;
}

- (void)loadStoryAtRow:(NSInteger)row {
    // Harvest read time for the previous story before switching
    NSDictionary *previousStory = appDelegate.activeStory;
    if (previousStory) {
        NSString *prevHash = previousStory[@"story_hash"];
        if (prevHash) {
            NSInteger readTime = [[ReadTimeTracker shared] getAndResetReadTimeWithStoryHash:prevHash];
            if (readTime > 0) {
                [[ReadTimeTracker shared] queueReadTimeWithStoryHash:prevHash seconds:readTime];
            }
        }
    }
    // FeedDetailObjCViewController.m: Sample outgoing Timeless essay scroll depth before
    // loadStoryDetailView updates currentPage with the newly selected story.
    [appDelegate.storyPagesViewController.currentPage recordTimelessScrollDepth];

    NSInteger storyIndex = [storiesCollection indexFromLocation:row];
    appDelegate.activeStory = [[storiesCollection activeFeedStories] objectAtIndex:storyIndex];
    if ([self.notificationSelectionAnchorHash isEqualToString:appDelegate.activeStory[@"story_hash"]]) {
        [self rememberNotificationSelectionViewport];
    } else {
        self.notificationSelectionAnchorHash = nil;
        self.pendingNotificationAnchorHash = nil;
    }
    [self markStoryReadIfNeeded:appDelegate.activeStory isScrolling:NO];
    [self prepareStorySelectionAtLocation:row];
    [self setTitleForBackButton];
    BOOL shouldAnimateSelection = [StorySelectionAnimationDecision shouldAnimateSelectionWithIsPhoneOrCompact:self.isPhoneOrCompact
                                                                                   usesNativeFullscreenSidebar:appDelegate.detailViewController.isUsingNativeFullscreenSidebar
                                                                                                     presentation:appDelegate.detailViewController.fullscreenSidebarPresentation
                                                                                                             isMac:self.isMac];
    BOOL shouldUseExplicitLocation = [StorySelectionNavigationDecision shouldUseExplicitLocationWithIsPhoneOrCompact:self.isPhoneOrCompact
                                                                                      usesNativeFullscreenSidebar:appDelegate.detailViewController.isUsingNativeFullscreenSidebar
                                                                                                            presentation:appDelegate.detailViewController.fullscreenSidebarPresentation];
    BOOL shouldRefreshStoryTitlesSidebar = [StorySelectionSidebarRefreshDecision shouldRefreshStoryTitlesSidebarWithIsPhoneOrCompact:self.isPhoneOrCompact
                                                                                                         usesNativeFullscreenSidebar:appDelegate.detailViewController.isUsingNativeFullscreenSidebar
                                                                                                                           presentation:appDelegate.detailViewController.fullscreenSidebarPresentation];
    if (shouldUseExplicitLocation) {
        [appDelegate loadStoryDetailViewAtLocation:row animated:shouldAnimateSelection];
    } else {
        [appDelegate loadStoryDetailViewAnimated:shouldAnimateSelection];
    }
    if (shouldRefreshStoryTitlesSidebar) {
        [self redrawUnreadStory];
    }

    NSString *storyHash = [appDelegate.activeStory objectForKey:@"story_hash"];
    if (storyHash) {
        [[ReadTimeTracker shared] startTrackingWithStoryHash:storyHash];
        [[TimelessReadsStore shared] startReadingWithStory:appDelegate.activeStory appDelegate:appDelegate];
    }
}

- (void)reloadTimelessStories {
    // FeedDetailObjCViewController.m: Synchronize active search state between storiesCollection
    // (saved/standard searches) and TimelessReadsStore, then reload without calling resetFeedDetail
    // so changing Timeless sort/reading-time/topic filters refines active search results instead of
    // clearing them, and fetches via fetchRiverPage: for Timeless river folders.
    if (storiesCollection.inSearch && storiesCollection.searchQuery.length > 0 &&
        [TimelessReadsStore shared].searchQuery.length == 0) {
        [TimelessReadsStore shared].searchQuery = storiesCollection.searchQuery;
    } else if ([TimelessReadsStore shared].searchQuery.length > 0) {
        NSString *timelessQuery = [TimelessReadsStore shared].searchQuery;
        storiesCollection.inSearch = YES;
        if (![timelessQuery isEqualToString:storiesCollection.searchQuery]) {
            storiesCollection.searchQuery = timelessQuery;
            if (![timelessQuery isEqualToString:storiesCollection.savedSearchQuery]) {
                storiesCollection.savedSearchQuery = nil;
            }
            [self.searchField setText:timelessQuery];
        }
    }
    storiesCollection.feedPage = 1;
    [self reloadStories];
}

- (void)clearTimelessSearchAndReload {
    [TimelessReadsStore shared].searchQuery = @"";
    storiesCollection.inSearch = NO;
    storiesCollection.searchQuery = nil;
    storiesCollection.savedSearchQuery = nil;
    [self.searchField setText:@""];
    storiesCollection.feedPage = 1;
    [self reloadStories];
}

- (void)setTitleForBackButton {
    if (self.isPhoneOrCompact) {
        NSString *feedTitle;
        if (storiesCollection.isRiverView) {
            if ([storiesCollection.activeFolder isEqualToString:@"river_blurblogs"]) {
                feedTitle = [NBLocalization text:@"All Shared Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"river_global"]) {
                feedTitle = [NBLocalization text:@"Global Shared Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"trending:well_read"]) {
                feedTitle = [NBLocalization text:@"Widely Read Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"trending:long_reads"]) {
                feedTitle = [NBLocalization text:@"Long Reads"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"trending:good_reads"]) {
                feedTitle = [NBLocalization text:@"Good Reads"];
            } else if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
                feedTitle = [TimelessReadsStore folderTitleFor:storiesCollection.activeFolder];
            } else if ([storiesCollection.activeFolder isEqualToString:@"dashboard"]) {
                feedTitle = [NBLocalization text:@"NewsBlur Dashboard"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"everything"]) {
                feedTitle = [NBLocalization text:@"All Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
                feedTitle = [NBLocalization text:@"Infrequent Site Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"daily_briefing"]) {
                feedTitle = [NBLocalization text:@"Daily Briefing"];
            } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
                feedTitle = [NBLocalization text:@"Highlights"];
            } else if (storiesCollection.isSavedView && storiesCollection.activeSavedStoryTag) {
                feedTitle = storiesCollection.activeSavedStoryTag;
            } else if ([storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
                feedTitle = [NBLocalization text:@"Widget Site Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"read_stories"]) {
                feedTitle = [NBLocalization text:@"Read Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"saved_stories"]) {
                feedTitle = [NBLocalization text:@"Saved Stories"];
            } else if ([storiesCollection.activeFolder isEqualToString:@"saved_searches"]) {
                feedTitle = [NBLocalization text:@"Saved Searches"];
            } else {
                feedTitle = storiesCollection.activeFolder;
            }
        } else {
            feedTitle = [storiesCollection.activeFeed objectForKey:@"feed_title"]
                ?: (storiesCollection.isSavedView
                    ? (storiesCollection.isHighlightsView
                        ? [NBLocalization text:@"Highlights"]
                        : storiesCollection.activeSavedStoryTag)
                    : nil);
        }
        
        if ([feedTitle length] >= 12) {
            feedTitle = [NSString stringWithFormat:@"%@...", [feedTitle substringToIndex:MIN(9, [feedTitle length])]];
        }
        UIBarButtonItem *newBackButton = [[UIBarButtonItem alloc] initWithTitle:feedTitle style: UIBarButtonItemStylePlain target: nil action: nil];
        [self.navigationItem setBackBarButtonItem: newBackButton];
    }
}

- (void)redrawUnreadStory {
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView hideInView:self.view animated:YES];

    NSInteger rowIndex = [storiesCollection locationOfActiveStory];
    if (rowIndex < 0 || rowIndex >= storiesCollection.storyLocationsCount) return;

    // FeedDetailObjCViewController.m keeps an active title reveal intact while read/save/share artwork changes,
    // and routes SwiftUI layouts through FeedDetailViewController.swift's in-place StoryCache update.
    [self refreshVisibleReadStateForStoryLocations:[NSIndexSet indexSetWithIndex:(NSUInteger)rowIndex]];
    if (self.isLegacyTable) {
        NSIndexPath *storyIndexPath = [self indexPathForStoryLocation:rowIndex];
        if (storyIndexPath && ![storyIndexPath isEqual:self.storyTitlesTable.indexPathForSelectedRow]) {
            [self.storyTitlesTable selectRowAtIndexPath:storyIndexPath animated:NO scrollPosition:UITableViewScrollPositionNone];
        }
    }
}

- (NSArray<NSIndexPath *> *)indexPathsForStoryLocationIncludingClusterRows:(NSInteger)location {
    if (!self.isLegacyTable || location == NSNotFound) {
        return @[];
    }

    NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];
    NSMutableArray<NSIndexPath *> *indexPaths = [NSMutableArray array];

    for (NSInteger row = 0; row < (NSInteger)rowDescriptors.count; row++) {
        NSDictionary *rowDescriptor = rowDescriptors[(NSUInteger)row];
        if ([rowDescriptor[FeedDetailVisibleRowStoryLocationKey] integerValue] != location) {
            continue;
        }

        [indexPaths addObject:[NSIndexPath indexPathForRow:row inSection:FeedSectionBefore]];
    }

    return indexPaths;
}

- (void)reloadStoryRowsForLocation:(NSInteger)location rowAnimation:(UITableViewRowAnimation)rowAnimation {
    if (location == NSNotFound) {
        return;
    }

    if (self.isLegacyTable) {
        // FeedDetailObjCViewController.m may rebuild cluster positions while reloading an individual story.
        self.storyRowHeightCache = nil;
        self.visibleStoryRows = [self buildVisibleStoryRows];
        NSArray<NSIndexPath *> *indexPaths = [self indexPathsForStoryLocationIncludingClusterRows:location];
        if (indexPaths.count) {
            NSArray<NSNumber *> *targetRows = [indexPaths valueForKey:@"row"];
            NSInteger currentTableRowCount = [self.storyTitlesTable numberOfRowsInSection:FeedSectionBefore];
            if ([StoryClusterDisplayDecision canSafelyReloadClusterRowsWithCurrentTableRowCount:currentTableRowCount
                                                                            visibleStoryRowCount:self.visibleStoryRows.count
                                                                                      targetRows:targetRows]) {
                [self.storyTitlesTable reloadRowsAtIndexPaths:indexPaths withRowAnimation:rowAnimation];
            } else {
                NSLog(@"Skipping clustered row reload due to table/model row mismatch. table=%ld visible=%ld location=%ld rows=%@",
                      (long)currentTableRowCount,
                      (long)self.visibleStoryRows.count,
                      (long)location,
                      targetRows);
                [self.storyTitlesTable reloadData];
            }
            return;
        }
    }

    NSIndexPath *indexPath = [self indexPathForStoryLocation:location];
    if (indexPath) {
        [self reloadIndexPath:indexPath withRowAnimation:rowAnimation];
    }
}

- (void)changeActiveStoryTitleCellLayout {
    NSInteger rowIndex = [storiesCollection locationOfActiveStory];
    NSIndexPath *indexPath = [self indexPathForStoryLocation:rowIndex];
    if (!indexPath) {
        return;
    }
    FeedDetailTableCell *cell = (FeedDetailTableCell*) [self.storyTitlesTable cellForRowAtIndexPath:indexPath];
    [cell setRead:YES animated:YES];
    [cell setNeedsLayout];
}

//- (void)collectionView:(UICollectionView *)collectionView didSelectItemAtIndexPath:(NSIndexPath *)indexPath {
//    // obsolete; will remove
//}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    if (self.isLegacyTable && [self isNewStoriesRowAtIndexPath:indexPath]) {
        [tableView deselectRowAtIndexPath:indexPath animated:NO];
        [(FeedDetailViewController *)self didTapNewStoriesRow];
        return;
    }
    NSDictionary *groupRow = self.isLegacyTable ? [self storyRowDescriptorForIndexPath:indexPath] : nil;
    if (groupRow && [groupRow[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeRelevanceGroup) {
        [tableView deselectRowAtIndexPath:indexPath animated:NO];
        [RelevanceGroupActions toggleWithTier:[groupRow[FeedDetailVisibleRowRelevanceTierKey] integerValue] controller:self];
        return;
    }
    if (groupRow && [groupRow[FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeRelevanceIntro) {
        [tableView deselectRowAtIndexPath:indexPath animated:NO];
        return;
    }
    NSDictionary *clusterStory = [self clusterStoryForIndexPath:indexPath];
    if (clusterStory) {
        [tableView deselectRowAtIndexPath:indexPath animated:YES];

        NSInteger location = storiesCollection.locationOfActiveStory;
        NSIndexPath *activeIndexPath = [self indexPathForStoryLocation:location];
        if (activeIndexPath && location >= 0 && ![activeIndexPath isEqual:indexPath]) {
            [tableView selectRowAtIndexPath:activeIndexPath animated:NO scrollPosition:UITableViewScrollPositionNone];
        }

        [self openClusterStory:clusterStory];
        return;
    }

    NSInteger selectedLocation = [self storyLocationForIndexPath:indexPath];
    if (selectedLocation < storiesCollection.storyLocationsCount) {
        // mark the cell as read
        //        appDelegate.feedsViewController.currentRowAtIndexPath = nil;
        
        NSInteger location = storiesCollection.locationOfActiveStory;
        NSIndexPath *oldIndexPath = [self indexPathForStoryLocation:location];
        
        if (location >= 0 && oldIndexPath && ![oldIndexPath isEqual:indexPath]) {
            [self tableView:tableView deselectRowAtIndexPath:oldIndexPath animated:YES];
        }
        
        [self tableView:tableView redisplayCellAtIndexPath:indexPath];
        
        [self didSelectItemAtIndexPath:indexPath];
    }
}

- (BOOL)tableView:(UITableView *)tableView canEditRowAtIndexPath:(NSIndexPath *)indexPath {
    if (tableView != self.storyTitlesTable) {
        return NO;
    }
    
    NSInteger location = [self storyLocationForIndexPath:indexPath];
    if (location >= storiesCollection.storyLocationsCount) {
        return NO;
    }
    
    NSDictionary *story = [self getStoryAtLocation:location];
    return story != nil;
}

- (UISwipeActionsConfiguration *)tableView:(UITableView *)tableView
trailingSwipeActionsConfigurationForRowAtIndexPath:(NSIndexPath *)indexPath {
    if (StoryTitleSwipePreference.leftAction != StoryTitleSwipeActionMenu) return nil;
    return [self storySwipeMenuForTable:tableView indexPath:indexPath];
}

- (UISwipeActionsConfiguration *)tableView:(UITableView *)tableView
leadingSwipeActionsConfigurationForRowAtIndexPath:(NSIndexPath *)indexPath {
    if (StoryTitleSwipePreference.rightAction != StoryTitleSwipeActionMenu) return nil;
    return [self storySwipeMenuForTable:tableView indexPath:indexPath];
}

- (UISwipeActionsConfiguration *)storySwipeMenuForTable:(UITableView *)tableView indexPath:(NSIndexPath *)indexPath {
    if (tableView != self.storyTitlesTable || !StoryTitleSwipePreference.actionsEnabled) {
        return nil;
    }
    
    NSInteger location = [self storyLocationForIndexPath:indexPath];
    if (location >= storiesCollection.storyLocationsCount) {
        return nil;
    }
    NSDictionary *story = [self getStoryAtLocation:location];
    if (!story) {
        return nil;
    }
    
    BOOL isUnread = [storiesCollection isStoryUnread:story];
    BOOL isSaved = [[story objectForKey:@"starred"] boolValue];
    
    NSString *readTitle = isUnread ? [NBLocalization text:@"Mark Read"] : [NBLocalization text:@"Mark Unread"];
    UIImage *readImage = [Utilities templateImageNamed:(isUnread ? @"indicator-read" : @"indicator-unread") sized:18];
    UIColor *readColor = [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *traitCollection) {
        if (traitCollection.userInterfaceStyle == UIUserInterfaceStyleDark) {
            return isUnread ? [UIColor colorWithRed:0x4C/255.0 green:0xAF/255.0 blue:0x50/255.0 alpha:1.0]
                            : [UIColor colorWithRed:0xD4/255.0 green:0xA0/255.0 blue:0x20/255.0 alpha:1.0];
        }
        return isUnread ? [UIColor colorWithRed:0x4C/255.0 green:0xAF/255.0 blue:0x50/255.0 alpha:1.0]
                        : [UIColor colorWithRed:0xD4/255.0 green:0xA0/255.0 blue:0x20/255.0 alpha:1.0];
    }];

    UIContextualAction *readAction = [UIContextualAction contextualActionWithStyle:UIContextualActionStyleNormal
                                                                             title:readTitle
                                                                           handler:^(__unused UIContextualAction *action, __unused UIView *sourceView, void (^completionHandler)(BOOL)) {
        [storiesCollection toggleStoryUnread:story];
        if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
            [self reloadIndexPath:indexPath withRowAnimation:UITableViewRowAnimationFade];
        }
        completionHandler(YES);
    }];
    readAction.backgroundColor = readColor;
    readAction.image = readImage;

    NSString *saveTitle = isSaved ? [NBLocalization text:@"Unsave"] : [NBLocalization text:@"Save"];
    UIImage *saveImage = [Utilities templateImageNamed:@"saved-stories" sized:18];
    UIColor *saveColor = isSaved
        ? UIColorFromLightSepiaMediumDarkRGB(0x00838F, 0x007A86, 0x00636E, 0x004A52)
        : UIColorFromLightSepiaMediumDarkRGB(0x26C6DA, 0x1FB5C8, 0x0FA3B5, 0x0B8FA0);

    UIContextualAction *saveAction = [UIContextualAction contextualActionWithStyle:UIContextualActionStyleNormal
                                                                             title:saveTitle
                                                                           handler:^(__unused UIContextualAction *action, __unused UIView *sourceView, void (^completionHandler)(BOOL)) {
        [storiesCollection toggleStorySaved:story];
        [self reloadIndexPath:indexPath withRowAnimation:UITableViewRowAnimationFade];
        completionHandler(YES);
    }];
    saveAction.backgroundColor = saveColor;
    saveAction.image = saveImage;

    UIImage *shareImage = [Utilities templateImageNamed:@"email" sized:18];
    UIColor *shareColor = [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *traitCollection) {
        if (traitCollection.userInterfaceStyle == UIUserInterfaceStyleDark) {
            return [UIColor colorWithRed:0x8E/255.0 green:0x8E/255.0 blue:0x93/255.0 alpha:1.0];
        }
        return [UIColor colorWithRed:0x8E/255.0 green:0x8E/255.0 blue:0x93/255.0 alpha:1.0];
    }];

    UIContextualAction *shareAction = [UIContextualAction contextualActionWithStyle:UIContextualActionStyleNormal
                                                                              title:[NBLocalization text:@"Share"]
                                                                            handler:^(__unused UIContextualAction *action, __unused UIView *sourceView, void (^completionHandler)(BOOL)) {
        appDelegate.activeStory = story;
        FeedDetailTableCell *cell = (FeedDetailTableCell *)[tableView cellForRowAtIndexPath:indexPath];
        [appDelegate showSendTo:self sender:cell ?: self.view];
        completionHandler(YES);
    }];
    shareAction.backgroundColor = shareColor;
    shareAction.image = shareImage;

    UISwipeActionsConfiguration *config = [UISwipeActionsConfiguration configurationWithActions:@[readAction, saveAction, shareAction]];
    config.performsFirstActionWithFullSwipe = YES;
    return config;
}

- (void)didSelectItemAtIndexPath:(NSIndexPath *)indexPath {
    NSInteger location = [self storyLocationForIndexPath:indexPath];
    
    if (location < storiesCollection.storyLocationsCount) {
        // mark the cell as read
        //        appDelegate.feedsViewController.currentRowAtIndexPath = nil;
        
        self.oldLocation = storiesCollection.locationOfActiveStory;
//        NSIndexPath *oldIndexPath = self.selectedIndexPath;
        
//        if (![oldIndexPath isEqual:indexPath]) {
//            [self collectionView:collectionView deselectItemAtIndexPath:oldIndexPath animated:YES];
//        }
//
//        [self collectionView:collectionView redisplayCellAtIndexPath:indexPath];
        
//        FeedDetailCollectionCell *cell = (FeedDetailCollectionCell*) [collectionView cellForItemAtIndexPath:indexPath];
        NSInteger storyIndex = [storiesCollection indexFromLocation:location];
        NSDictionary *story = [[storiesCollection activeFeedStories] objectAtIndex:storyIndex];
        BOOL isGridView = appDelegate.detailViewController.storyTitlesInGridView;
        if (!self.isPhoneOrCompact &&
            appDelegate.activeStory &&
            [[story objectForKey:@"story_hash"]
             isEqualToString:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
            if ([self markStoryReadIfNeeded:story isScrolling:NO]) {
                if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
                    if (isGridView) [self reload];
                    else [self reloadStoryRowsForLocation:location rowAnimation:UITableViewRowAnimationFade];
                }
            }
            
            [appDelegate showColumn:UISplitViewControllerColumnSecondary debugInfo:@"tap selected row" animated:YES];
            
            // FeedDetailObjCViewController.m leaves appearance callbacks to UIKit: replaying them resets
            // StoryPagesObjCViewController.m's entrance animation and restyles the already visible article.
            StoryPagesViewController *reader = appDelegate.storyPagesViewController;
            BOOL readerIsVisible = reader.viewIfLoaded.window && ![reader hasHiddenReaderAncestor];
            if (!isGridView || readerIsVisible) {
                [appDelegate.detailViewController dismissFullscreenSidebarOverlayAfterStorySelection];
                [appDelegate.detailViewController restoreStoryKeyboardFocusIfNeeded];
                return;
            }
        }
        
        [self loadStoryAtRow:location];
        if (!self.isPhoneOrCompact && isGridView) {
            [self changeActiveFeedDetailRow];
        }
        BOOL shouldRefreshStoryTitlesSidebar = [StorySelectionSidebarRefreshDecision shouldRefreshStoryTitlesSidebarWithIsPhoneOrCompact:self.isPhoneOrCompact
                                                                                                             usesNativeFullscreenSidebar:appDelegate.detailViewController.isUsingNativeFullscreenSidebar
                                                                                                                               presentation:appDelegate.detailViewController.fullscreenSidebarPresentation];
        if (shouldRefreshStoryTitlesSidebar) {
            if (!self.isLegacyTable || ![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
                [self reload];
            }
        }
        [appDelegate.detailViewController dismissFullscreenSidebarOverlayAfterStorySelection];
        [appDelegate.detailViewController restoreStoryKeyboardFocusIfNeeded];
        //[collectionView selectItemAtIndexPath:self.selectedIndexPath animated:YES scrollPosition:UICollectionViewScrollPositionTop];
    } else if (location == storiesCollection.storyLocationsCount) {
        if (!appDelegate.isPremium &&
            storiesCollection.isRiverView &&
            !storiesCollection.isDailyBriefing &&
            ![TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
            [appDelegate showPremiumDialog];
        }
    }
}

- (void)tableView:(UITableView *)tableView didEndDisplayingCell:(UITableViewCell *)cell forRowAtIndexPath:(NSIndexPath *)indexPath {
    if ([cell class] == [NBLoadingCell class]) {
        [(NBLoadingCell *)cell endAnimation];
    }
}

- (void)tableView:(UITableView *)tableView willDisplayCell:(UITableViewCell *)cell forRowAtIndexPath:(NSIndexPath *)indexPath {
    if ([cell isKindOfClass:[FeedDetailTableCell class]]) {
        FeedDetailTableCell *storyCell = (FeedDetailTableCell *)cell;
        if (storyCell.storyHash) [ReaderMotion row:cell.contentView key:storyCell.storyHash owner:self scrolling:tableView.dragging || tableView.decelerating position:[ReaderMotion positionForIndexPath:indexPath table:tableView]];
    }
    if ([cell class] == [NBLoadingCell class]) {
        [ReaderMotion row:cell key:[NSString stringWithFormat:@"loading-%ld", (long)storiesCollection.storyLocationsCount] owner:self scrolling:NO];
        [(NBLoadingCell *)cell animate];
    } else if (![cell isKindOfClass:[FeedDetailTableCell class]] && ![cell isKindOfClass:[NewStoriesRowCell class]]) {
        [ReaderMotion row:cell key:[NSString stringWithFormat:@"status-%ld-%ld-%ld", (long)indexPath.section, (long)indexPath.row, (long)storiesCollection.storyLocationsCount] owner:self scrolling:tableView.dragging || tableView.decelerating];
    }
    if (tableView == self.storyTitlesTable &&
        storiesCollection.isDailyBriefing &&
        !self.dailyBriefingDidLogInitialRender &&
        [self storyLocationForIndexPath:indexPath] < storiesCollection.storyLocationsCount) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.dailyBriefingDidLogInitialRender || !storiesCollection.isDailyBriefing) {
                return;
            }

            NSArray<NSIndexPath *> *visibleRows = [tableView indexPathsForVisibleRows];
            NSIndexPath *lastVisibleIndexPath = nil;
            for (NSIndexPath *visibleIndexPath in [visibleRows reverseObjectEnumerator]) {
                if ([self storyLocationForIndexPath:visibleIndexPath] < storiesCollection.storyLocationsCount) {
                    lastVisibleIndexPath = visibleIndexPath;
                    break;
                }
            }

            NSInteger currentLocation = [self storyLocationForIndexPath:indexPath];
            NSInteger lastVisibleLocation = lastVisibleIndexPath ? [self storyLocationForIndexPath:lastVisibleIndexPath] : NSNotFound;
            if (!lastVisibleIndexPath || currentLocation < lastVisibleLocation) {
                return;
            }

            self.dailyBriefingDidLogInitialRender = YES;
            double totalMs = NBDailyBriefingElapsedMs(self.dailyBriefingReloadStartedAt);
            double avgHeightMs = self.dailyBriefingHeightCallCount ? self.dailyBriefingHeightTotalMs / self.dailyBriefingHeightCallCount : 0;
            double avgCellMs = self.dailyBriefingCellCallCount ? self.dailyBriefingCellTotalMs / self.dailyBriefingCellCallCount : 0;
            NSLog(@"DailyBriefing iOS render: first_screen rows=%ld visible=%lu total=%.1fms height_calls=%lu height_total=%.1fms height_avg=%.2fms height_max=%.1fms@%ld cell_calls=%lu cell_total=%.1fms cell_avg=%.2fms cell_max=%.1fms@%ld",
                  (long)self.dailyBriefingReloadStoryCount,
                  (unsigned long)visibleRows.count,
                  totalMs,
                  (unsigned long)self.dailyBriefingHeightCallCount,
                  self.dailyBriefingHeightTotalMs,
                  avgHeightMs,
                  self.dailyBriefingHeightMaxMs,
                  (long)self.dailyBriefingHeightMaxRow,
                  (unsigned long)self.dailyBriefingCellCallCount,
                  self.dailyBriefingCellTotalMs,
                  avgCellMs,
                  self.dailyBriefingCellMaxMs,
                  (long)self.dailyBriefingCellMaxRow);
        });
    }
    NSIndexPath *lastVisibleRow = (NSIndexPath *)[[tableView indexPathsForVisibleRows] lastObject];
    if (lastVisibleRow && [indexPath isEqual:lastVisibleRow]) {
        [self performSelector:@selector(checkScroll)
                   withObject:nil
                   afterDelay:0.1];
    }
}

- (BOOL)hasPendingStoryImageRequestForHash:(NSString *)storyHash {
    if (!storyHash.length) return NO;
    @synchronized (self) {
        return self.pendingStoryImageRequests[storyHash] != nil;
    }
}

// FeedDetailObjCViewController.m: the image isn't loaded when a row is measured, so a story that names one is
// measured beside it while its download is pending, unless it was already tried and not found.
- (BOOL)storyIsExpectedToShowImage:(NSDictionary *)story {
    NSArray *imageURLs = [story[@"image_urls"] isKindOfClass:[NSArray class]] ? story[@"image_urls"] : nil;
    NSString *storyHash = [story[@"story_hash"] isKindOfClass:[NSString class]] ? story[@"story_hash"] : nil;
    if (!imageURLs.count) return NO;
    if (!storyHash.length) return YES;
    if ([self hasPendingStoryImageRequestForHash:storyHash]) return YES;
    return ![appDelegate isStoryImageKnownMissingForStoryHash:storyHash];
}

// FeedDetailObjCViewController.m: the height that holds a story's title and preview at the table's width,
// measured as FeedDetailTableCell.m draws them (StoryTextLayoutCache.swift). Zero when it can't be measured yet.
- (CGFloat)fittedHeightForStory:(NSDictionary *)story location:(NSInteger)location tableView:(UITableView *)tableView
                          river:(BOOL)river fontDescriptor:(UIFontDescriptor *)fontDescriptor {
    CGFloat boundsWidth = CGRectGetWidth(tableView.bounds);
    if (boundsWidth <= 0 || storiesCollection.isDailyBriefing) return 0;

    NSString *imageStyle = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] ?: @"";
    BOOL showsImages = imageStyle.length && ![imageStyle isEqualToString:@"none"];
    // FeedDetailObjCViewController.m: whether the story shows an image at all, and whether that image sits beside
    // the text. A row layout (StoryRowLayout.swift) can put it under the text, across the row's top or behind it,
    // where it adds to the row's height without narrowing the text.
    BOOL expectsImage = showsImages && [self storyIsExpectedToShowImage:story];
    StoryRowLayout *row = [[StoryRowLayout alloc] initWithBoundsWidth:boundsWidth fontSize:fontDescriptor.pointSize
                                                          imageStyle:imageStyle river:river timestamp:[story[@"story_timestamp"] integerValue]];
    imageStyle = row.previewStyle;
    BOOL hasImage = expectsImage && ![imageStyle isEqualToString:@"none"];
    CGFloat comfortMargin = [ReaderAppearance titleComfortMargin];
    CGFloat riverPadding = [ReaderAppearance storyRowTopPaddingWithRiver:river comfortMargin:comfortMargin];
    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByWordWrapping;
    paragraphStyle.alignment = NSTextAlignmentLeft;
    paragraphStyle.lineHeightMultiple = 0.95f;
    NSString *title = [story[@"story_title"] isKindOfClass:[NSString class]] ?
        [story[@"story_title"] stringByDecodingHTMLEntities] : @"";
    NSString *preview = (self.textSize == FeedDetailTextSizeTitleOnly || [StoryRowLayout hidesPreview]) ? @"" :
        ([self cachedPreviewTextForStory:story location:location] ?: @"");
    CGFloat width = [StoryTextLayoutRequest contentWidthForBoundsWidth:row.textWidth imageStyle:imageStyle hasImage:hasImage];
    // The same request FeedDetailTableCell.m draws from, so a row prepared off the main thread
    // (prepareStoryTextLayoutsForRows) is neither measured here nor measured twice.
    StoryTextLayoutRequest *request = [[StoryTextLayoutRequest alloc]
        initWithTitle:title preview:preview contentWidth:width
        fontPointSize:fontDescriptor.pointSize textSize:self.textSize shortTitles:[self isShortTitles]
        river:river comfortMargin:comfortMargin riverPadding:riverPadding
        hasImage:hasImage read:![storiesCollection isStoryUnread:story] paragraphStyle:paragraphStyle];
    if (!_storyTextLayoutCache) _storyTextLayoutCache = [[StoryTextLayoutCache alloc] init];
    StoryTextLayout *layout = [_storyTextLayoutCache cachedLayoutForRequest:request];
    if (!layout) {
        layout = [request measure];
        [_storyTextLayoutCache cacheLayout:layout forRequest:request];
    }

    CGFloat height = layout.fittedHeight;
    if (hasImage) {
        // A row with an image is never shorter than the image needs (FeedDetailTableCell.m).
        CGFloat shapedHeight = [ReaderAppearance storyImageHeightForStyle:imageStyle];
        height = MAX(height, shapedHeight > 0 ? shapedHeight + 16 : 84);
    }
    if (row.addsToTextHeight) {
        // What the row layout adds around the text: its margins, a line over the title, an image under the text
        // or across the top. FeedDetailTableCell.m draws the row from the same numbers.
        NSDictionary *feed = [StoryRowLayout kickerIsSiteForStory:story] ?
            [appDelegate feedMetadataForStory:story
                            preferActiveFeeds:(storiesCollection.isSocialView || storiesCollection.isSocialRiverView)] : nil;
        NSString *kicker = [StoryRowLayout kickerForStory:story siteTitle:feed[@"feed_title"] river:river];
        height = [row rowHeightForFittedHeight:height contentWidth:width boundsWidth:boundsWidth
                                      hasImage:expectsImage hasKicker:kicker.length > 0];
    }
    return height;
}

// FeedDetailObjCViewController.m: dropping the per-row heights also drops the list's shared height key, since
// both go stale together: a reload, a sizing reset, or a change of width or preview length.
- (void)setStoryRowHeightCache:(NSMutableDictionary<NSNumber *, NSNumber *> *)storyRowHeightCache {
    if (!storyRowHeightCache) {
        if (self.storyRowMeasuredHeightCount >= 3 && self.storyHeightListKey.length) {
            self.storyLastKnownListKey = self.storyHeightListKey;
            self.storyLastKnownAverageHeight = round(self.storyRowMeasuredHeightSum / self.storyRowMeasuredHeightCount);
        }
        self.storyRowMeasuredHeightSum = 0;
        self.storyRowMeasuredHeightCount = 0;
        self.storyHeightListKey = nil;
    }
    _storyRowHeightCache = storyRowHeightCache;
}

// FeedDetailObjCViewController.m: the three things about a story that change its fitted height besides its text:
// whether it is read (only when the row layout drops read title weight, i.e. Wire), whether its image is still
// expected, and whether it shows a quiet team summary line. All three are part of every height key, so a row that
// changes any of them is measured again.
- (NSInteger)storyHeightStateForStory:(NSDictionary *)story {
    if (!story) return 0;
    BOOL readAffectsFont = [ReaderAppearance readChangesTitleFont];
    return ((readAffectsFont && ![storiesCollection isStoryUnread:story]) ? 1 : 0) |
           ([self storyIsExpectedToShowImage:story] ? 2 : 0) |
           ([TeamStoryActions storyHasSummary:story] ? 4 : 0);
}

- (NSDictionary *)storyForHeightAtIndexPath:(NSIndexPath *)indexPath location:(NSInteger *)location {
    *location = [self storyLocationForIndexPath:indexPath];
    return (*location >= 0 && *location < storiesCollection.storyLocationsCount) ? [self getStoryAtLocation:*location] : nil;
}

// FeedDetailObjCViewController.m: the key of a row's cached height.
- (NSNumber *)storyRowHeightKeyForRow:(NSInteger)row state:(NSInteger)state {
    return @(row * 8 + state);
}

// FeedDetailObjCViewController.m: everything about the list, rather than about one story, that changes a row's
// height. Reading it costs two preference lookups, the Story titles signature and a font descriptor, so it is
// built once for the list (storyHeightListKeyForTableView:) and not once per row.
- (NSString *)buildStoryHeightListKeyForTableView:(UITableView *)tableView {
    NSString *layoutMode = (storiesCollection.isRiverView ||
                            storiesCollection.isSavedView ||
                            storiesCollection.isReadView ||
                            storiesCollection.isWidgetView ||
                            storiesCollection.isSocialView ||
                            storiesCollection.isSocialRiverView) ? @"river" : @"feed";
    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    return [NSString stringWithFormat:@"%@|%.0f|%@|%ld|%@|%@|%.1f|%d",
            layoutMode,
            CGRectGetWidth(tableView.bounds),
            [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey] ?: @"",
            (long)self.textSize,
            [ReaderAppearance linearChoiceForKey:ReaderAppearance.titleSpacingKey] ?: @"default",
            [ReaderAppearance storyLayoutSignature],
            fontDescriptor.pointSize,
            [self isShortTitles]];
}

- (NSString *)storyHeightListKeyForTableView:(UITableView *)tableView {
    // Daily Briefing rows skip dropStoryRowHeightsIfLayoutChangedForTableView:, so nothing would drop a kept
    // key when their table changes width. Their key is built each time, as it was before it was shared.
    if (storiesCollection.isDailyBriefing) return [self buildStoryHeightListKeyForTableView:tableView];
    if (!self.storyHeightListKey) self.storyHeightListKey = [self buildStoryHeightListKeyForTableView:tableView];
    return self.storyHeightListKey;
}

// FeedDetailObjCViewController.m: the key a story's measured row height is kept under in storyHeightCache: the
// story, its read and image state, and the list's shared key. It is kept by story, so it survives the rows
// moving, which storyRowHeightCache does not.
- (NSString *)storyHeightCacheKeyForStory:(NSDictionary *)story location:(NSInteger)location
                                    state:(NSInteger)state tableView:(UITableView *)tableView {
    return [NSString stringWithFormat:@"%@|%ld|%@", [self storyRenderCacheKeyForStory:story location:location],
            (long)state, [self storyHeightListKeyForTableView:tableView]];
}

// FeedDetailObjCViewController.m: the per-row heights are for one width, preview length and title length.
- (void)dropStoryRowHeightsIfLayoutChangedForTableView:(UITableView *)tableView {
    CGFloat width = CGRectGetWidth(tableView.bounds);
    BOOL shortTitles = [self isShortTitles];
    if (width != self.storyRowHeightWidth || self.textSize != self.storyRowHeightTextSize ||
        shortTitles != self.storyRowHeightShortTitles) {
        self.storyRowHeightCache = nil;
        self.storyRowHeightWidth = width;
        self.storyRowHeightTextSize = self.textSize;
        self.storyRowHeightShortTitles = shortTitles;
    }
}

// FeedDetailObjCViewController.m: a story row's height is its measured title and preview
// (fittedHeightForStory), which is too much work to do for every row of a long list before its first frame.
// With an estimate the table asks tableView:heightForRowAtIndexPath: only for the rows on or near the screen.
// A row already measured answers with its real height, so rows a reader has seen never move; the rest answer
// with a guess from the preview length and spacing that costs no text measurement.
- (CGFloat)tableView:(UITableView *)tableView estimatedHeightForRowAtIndexPath:(NSIndexPath *)indexPath {
    BOOL isStoryRow = tableView == self.storyTitlesTable && self.isLegacyTable &&
        !storiesCollection.isDailyBriefing && indexPath.section == 0 &&
        indexPath.row >= 0 && indexPath.row < self.visibleStoryRows.count &&
        ![self isNewStoriesRowAtIndexPath:indexPath] &&
        [[self storyRowDescriptorForIndexPath:indexPath][FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeStory;
    if (!isStoryRow) {
        // Cluster rows, the loading row and the other tables this controller serves are sized without measuring text.
        return [self tableView:tableView heightForRowAtIndexPath:indexPath];
    }
    [self dropStoryRowHeightsIfLayoutChangedForTableView:tableView];
    NSInteger location = 0;
    NSDictionary *story = [self storyForHeightAtIndexPath:indexPath location:&location];
    NSInteger state = [self storyHeightStateForStory:story];
    NSNumber *cachedRowHeight = self.storyRowHeightCache[[self storyRowHeightKeyForRow:indexPath.row state:state]];
    if (cachedRowHeight) return cachedRowHeight.doubleValue;
    // A reload forgets the per-row heights; the story's own measured height, when it has one, keeps the rows
    // above the screen where they were.
    if (story) {
        NSNumber *measuredHeight = [self.storyHeightCache
            objectForKey:[self storyHeightCacheKeyForStory:story location:location state:state tableView:tableView]];
        if (measuredHeight) return measuredHeight.doubleValue;
    }
    if (self.storyRowMeasuredHeightCount >= 3) {
        // FeedDetailObjCViewController.m estimates unmeasured rows from the running average measured under this style.
        return round(self.storyRowMeasuredHeightSum / self.storyRowMeasuredHeightCount);
    }
    if (self.storyLastKnownAverageHeight > 0 &&
        [self.storyLastKnownListKey isEqualToString:[self storyHeightListKeyForTableView:tableView]]) {
        return self.storyLastKnownAverageHeight;
    }
    CGFloat estimate;
    switch (self.textSize) {
        case FeedDetailTextSizeTitleOnly: estimate = 58; break;
        case FeedDetailTextSizeShort: estimate = 92; break;
        case FeedDetailTextSizeLong: estimate = 148; break;
        default: estimate = 114; break;
    }
    if ([self isShortTitles]) estimate = MIN(estimate, 92);
    estimate += [ReaderAppearance titleRowSpacingDelta];
    return estimate;
}

- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    if (tableView == self.storyTitlesTable && self.isLegacyTable && [self isNewStoriesRowAtIndexPath:indexPath]) {
        return NewStoriesRowCell.height;
    }
    if (tableView == self.storyTitlesTable && self.isLegacyTable &&
        [self storyRowDescriptorForIndexPath:indexPath][FeedDetailVisibleRowRelevanceTierKey]) {
        return RelevanceGroupHeaderCell.height;
    }
    if (tableView == self.storyTitlesTable && self.isLegacyTable &&
        [[self storyRowDescriptorForIndexPath:indexPath][FeedDetailVisibleRowTypeKey] integerValue] == FeedDetailVisibleRowTypeRelevanceIntro) {
        return [RelevanceIntroCell heightForWidth:CGRectGetWidth(tableView.bounds) controller:self];
    }
    BOOL cacheRowHeight = tableView == self.storyTitlesTable && self.isLegacyTable &&
        !storiesCollection.isDailyBriefing && indexPath.section == 0 &&
        indexPath.row >= 0 && indexPath.row < self.visibleStoryRows.count;
    NSNumber *rowHeightKey = nil;
    NSInteger heightState = 0;
    if (cacheRowHeight) {
        [self dropStoryRowHeightsIfLayoutChangedForTableView:tableView];
        NSInteger heightLocation = 0;
        heightState = [self storyHeightStateForStory:[self storyForHeightAtIndexPath:indexPath location:&heightLocation]];
        rowHeightKey = [self storyRowHeightKeyForRow:indexPath.row state:heightState];
        // FeedDetailObjCViewController.m keeps only scalar geometry for loaded rows; the loading row is never cached.
        NSNumber *cachedRowHeight = self.storyRowHeightCache[rowHeightKey];
        if (cachedRowHeight) return cachedRowHeight.doubleValue;
    }
    NSInteger storyCount = storiesCollection.storyLocationsCount;
    NSDictionary *clusterStory = [self clusterStoryForIndexPath:indexPath];
    NSInteger location = [self storyLocationForIndexPath:indexPath];
    BOOL shouldMeasureRender = tableView == self.storyTitlesTable &&
        storiesCollection.isDailyBriefing &&
        location < storyCount;
    CFTimeInterval renderStartedAt = shouldMeasureRender ? NBDailyBriefingNow() : 0;
    CGFloat rowHeight;

    if (clusterStory) {
        BOOL isComfortable = ![ReaderAppearance titleSpacingIsCompact];
        rowHeight = isComfortable ? 42.0f : 36.0f;
    } else if (storyCount && location == storyCount) {
        if (!self.pageFinished) {
            rowHeight = 40;
        } else {
            BOOL markReadOnScroll = self.isMarkReadOnScroll;
            if (markReadOnScroll) {
                // FeedDetailObjCViewController.m can be measured before split-navigation restoration lays out its view.
                rowHeight = MAX(40, CGRectGetHeight(self.view.bounds) - 40);
            } else {
                rowHeight = 120;
            }
        }
    } else {
        // FeedDetailObjCViewController.m: every row carries one byline, so a mixed list is no taller than a single
        // site's; the byline's position (ReaderAppearance.swift) adds or removes its line.
        BOOL riverRows = storiesCollection.isRiverView ||
            storiesCollection.isSavedView ||
            storiesCollection.isReadView ||
            storiesCollection.isWidgetView ||
            storiesCollection.isSocialView ||
            storiesCollection.isSocialRiverView;
        NSInteger height = kTableViewRowHeight;
        height += (NSInteger)[ReaderAppearance storyRowHeightAdjustmentWithRiver:riverRows
                                                                    layoutActive:!storiesCollection.isDailyBriefing];
        if ([self isShortTitles]) {
            height = height - kTableViewShortRowDifference;
        }
        height += (NSInteger)[ReaderAppearance titleRowSpacingDelta];
        
        UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
        NSDictionary *story = location < storyCount ? [self getStoryAtLocation:location] : nil;
        NSString *heightCacheKey = nil;
        BOOL hasTeamSummary = story && [TeamStoryActions storyHasSummary:story];
        if (story) {
            heightCacheKey = [self storyHeightCacheKeyForStory:story location:location
                                                         state:(cacheRowHeight ? heightState : [self storyHeightStateForStory:story])
                                                     tableView:tableView];
            NSNumber *cachedHeight = [self.storyHeightCache objectForKey:heightCacheKey];
            if (cachedHeight) {
                rowHeight = [cachedHeight doubleValue];
                goto finish_height_measurement;
            }
        }
        UIFont *font = [ReaderAppearance titleFontWithSize:fontDescriptor.pointSize + 1 read:NO];
        // FeedDetailObjCViewController.m: a row is as tall as its own title and preview, as on the web. The
        // guesses from the text's length below are only for a table that has no width yet.
        CGFloat fittedHeight = story ? [self fittedHeightForStory:story location:location tableView:tableView
                                                            river:riverRows fontDescriptor:fontDescriptor] : 0;
        if (fittedHeight > 0) {
            rowHeight = fittedHeight;
        } else if ([self isShortTitles] && self.textSize != FeedDetailTextSizeTitleOnly) {
            rowHeight = height + font.pointSize * 3.25;
        } else if (self.textSize != FeedDetailTextSizeTitleOnly) {
            if (self.textSize == FeedDetailTextSizeMedium || self.textSize == FeedDetailTextSizeLong) {
                NSUInteger contentLength = 0;
                if (storiesCollection.isDailyBriefing) {
                    if ([story[@"daily_briefing_preview_length"] respondsToSelector:@selector(unsignedIntegerValue)]) {
                        contentLength = [story[@"daily_briefing_preview_length"] unsignedIntegerValue];
                    }
                    if (!contentLength && [story[@"daily_briefing_preview_text"] isKindOfClass:[NSString class]]) {
                        contentLength = [story[@"daily_briefing_preview_text"] length];
                    }
                    if (!contentLength) {
                        contentLength = [[self cachedPreviewTextForStory:story location:location] length];
                    }
                } else if (story) {
                    contentLength = [[self cachedPreviewTextForStory:story location:location] length];
                }
                
                if (contentLength < 10 && [story[@"story_title"] length] < 30) {
                    rowHeight = height;
                } else if (contentLength < 50 && [story[@"story_title"] length] < 30) {
                    rowHeight = height + font.pointSize * 2;
                } else if (contentLength < 50 && [story[@"story_title"] length] < 40) {
                    rowHeight = height + font.pointSize * 3;
                } else if (contentLength < 50 && [story[@"story_title"] length] >= 30) {
                    rowHeight = height + font.pointSize * 5;
                } else if (contentLength < 100) {
                    rowHeight = height + font.pointSize * 5;
                } else if (self.textSize == FeedDetailTextSizeMedium) {
                    rowHeight = height + font.pointSize * 7;
                } else {
                    rowHeight = height + font.pointSize * 9;
                }
            } else {
                NSDictionary *story = [self getStoryAtLocation:[self storyLocationForIndexPath:indexPath]];
                
                if ([story[@"story_title"] length] < 30) {
                    rowHeight = height + font.pointSize * 3;
                } else if ([story[@"story_title"] length] < 50) {
                    rowHeight = height + font.pointSize * 4;
                } else {
                    rowHeight = height + font.pointSize * 5;
                }
            }
        } else {
            // Title only - reduce height since no content preview is shown
            NSString *title = story[@"story_title"];
            NSInteger titleLen = title.length;
            CGFloat titleOnlyHeight;

            if (titleLen < 40) {
                titleOnlyHeight = height;
            } else if (titleLen < 80) {
                titleOnlyHeight = height + font.pointSize;
            } else {
                titleOnlyHeight = height + font.pointSize * 2;
            }

            CGFloat minHeight = font.pointSize * 3;
            rowHeight = MAX(titleOnlyHeight, minHeight);
        }

        if (hasTeamSummary) {
            rowHeight += 16.0f;
        }

        if (heightCacheKey) {
            [self.storyHeightCache setObject:@(rowHeight) forKey:heightCacheKey];
        }
    }

finish_height_measurement:
    if (cacheRowHeight) {
        if (!self.storyRowHeightCache) self.storyRowHeightCache = [NSMutableDictionary dictionary];
        if (!clusterStory && !(storyCount && location == storyCount) && self.storyRowHeightCache[rowHeightKey] == nil) {
            self.storyRowMeasuredHeightSum += rowHeight;
            self.storyRowMeasuredHeightCount += 1;
        }
        self.storyRowHeightCache[rowHeightKey] = @(rowHeight);
    }
    if (shouldMeasureRender) {
        double elapsedMs = NBDailyBriefingElapsedMs(renderStartedAt);
        self.dailyBriefingHeightCallCount += 1;
        self.dailyBriefingHeightTotalMs += elapsedMs;
        if (elapsedMs > self.dailyBriefingHeightMaxMs) {
            self.dailyBriefingHeightMaxMs = elapsedMs;
            self.dailyBriefingHeightMaxRow = location;
        }
    }

    return rowHeight;
}

- (void)scrollViewDidScroll:(UIScrollView *)scroll {
    if (scroll == self.storyTitlesTable && (scroll.dragging || scroll.decelerating)) {
        [[ReaderMotion session:self] stopEntrances];
    }
    BOOL isBottomPulling = scroll == self.storyTitlesTable &&
        [self isActivelyDraggingBottomNextFeedForScroll:scroll] &&
        [self canPullToNextUnreadList] &&
        [self bottomNextFeedRevealDistanceForScroll:scroll] > 0.0f;

    if (!isBottomPulling) {
        [self checkScroll];
    }

    [self updateBottomNextFeedControlForScroll:scroll];
}

- (BOOL)scrollViewShouldScrollToTop:(UIScrollView *)scroll {
    if (scroll == self.storyTitlesTable) {
        [[ReaderMotion session:self] stopEntrances];
        self.pendingNotificationAnchorHash = nil;
        self.notificationSelectionAnchorHash = nil;
    }
    return YES;
}

- (void)scrollViewWillBeginDragging:(UIScrollView *)scroll {
    if (scroll == self.storyTitlesTable) {
        [[ReaderMotion session:self] stopEntrances];
        if ([self isKindOfClass:[FeedDetailViewController class]]) {
            [(FeedDetailViewController *)self cancelNewStoriesRowGrowth];
        }
        self.pendingNotificationAnchorHash = nil;
        self.notificationSelectionAnchorHash = nil;
        self.bottomNextFeedReady = NO;
        self.hasBottomNextFeedActiveDragStartOffset = YES;
        self.bottomNextFeedActiveDragStartOffsetY = scroll.contentOffset.y;
        self.bottomNextFeedFeedback = [[UISelectionFeedbackGenerator alloc] init];
        [self.bottomNextFeedFeedback prepare];
    }
}

- (void)scrollViewDidEndDragging:(UIScrollView *)scroll willDecelerate:(BOOL)decelerate {
    if (scroll != self.storyTitlesTable) {
        [self resetBottomNextFeedControl];
        self.bottomNextFeedFeedback = nil;
        return;
    }

    if (self.bottomNextFeedReady) {
        [self openBottomNextUnreadList];
        return;
    }

    [self resetBottomNextFeedControl];
    self.bottomNextFeedFeedback = nil;
    if (!decelerate) {
        if (self.needsDeferredHeaderPillStateUpdate) {
            self.needsDeferredHeaderPillStateUpdate = NO;
            [self updateStoryTitlesHeaderPillState];
        }
        [appDelegate.feedsViewController flushDeferredFeedListUpdatesIfNeeded];
        [appDelegate.storyPagesViewController flushPendingNextPreviousButtonsIfNeeded];
    }
}

- (void)scrollViewDidEndDecelerating:(UIScrollView *)scroll {
    if (scroll != self.storyTitlesTable) {
        return;
    }

    [self resetBottomNextFeedControl];
    self.bottomNextFeedFeedback = nil;
    if (self.needsDeferredHeaderPillStateUpdate) {
        self.needsDeferredHeaderPillStateUpdate = NO;
        [self updateStoryTitlesHeaderPillState];
    }
    [appDelegate.feedsViewController flushDeferredFeedListUpdatesIfNeeded];
    [appDelegate.storyPagesViewController flushPendingNextPreviousButtonsIfNeeded];
}

- (void)openBottomNextUnreadList {
    if (![self canPullToNextUnreadList]) {
        return;
    }

    if (self.bottomNextFeedFeedback == nil) {
        self.bottomNextFeedFeedback = [[UISelectionFeedbackGenerator alloc] init];
        [self.bottomNextFeedFeedback prepare];
    }

    [self.bottomNextFeedFeedback selectionChanged];
    self.bottomNextFeedFeedback = nil;
    [self resetBottomNextFeedControl];
    
    if (![self.appDelegate.feedsViewController selectNextUnreadFolderOrFeed]) {
        [self.appDelegate showFeedsListAnimated:YES];
    }
}

- (BOOL)canPullToNextUnreadList {
#if TARGET_OS_MACCATALYST
    return NO;
#else
    if (!self.isLegacyTable ||
        self.messageView.hidden == NO ||
        storiesCollection.isDailyBriefing ||
        self.pageFetching ||
        !self.pageFinished ||
        self.inPullToRefresh_ ||
        storiesCollection.activeFeedStories.count == 0) {
        return NO;
    }

    return YES;
#endif
}

- (BOOL)isActivelyDraggingBottomNextFeedForScroll:(UIScrollView *)scroll {
    return scroll == self.storyTitlesTable && scroll.tracking && scroll.dragging;
}

- (void)setBottomNextFeedButtonPressed:(BOOL)pressed {
    if (pressed &&
        (![self canPullToNextUnreadList] ||
         self.bottomNextFeedControl == nil ||
         self.bottomNextFeedControl.hidden ||
         self.bottomNextFeedControl.alpha <= 0.01f)) {
        return;
    }

    if (self.bottomNextFeedButtonPressActive == pressed && self.bottomNextFeedReady == pressed) {
        return;
    }

    self.bottomNextFeedButtonPressActive = pressed;
    self.bottomNextFeedReady = pressed;

    if (pressed) {
        if (self.bottomNextFeedFeedback == nil) {
            self.bottomNextFeedFeedback = [[UISelectionFeedbackGenerator alloc] init];
        }
        [self.bottomNextFeedFeedback prepare];
    }

    NSString *kind = [self.appDelegate.feedsViewController nextUnreadNavigationKind] ?: @"site";
    NSString *title = [self.appDelegate.feedsViewController nextUnreadNavigationTitle];
    UIImage *icon = [self.appDelegate.feedsViewController nextUnreadNavigationIcon];
    [self.bottomNextFeedControl configureWithKind:kind title:title icon:icon progress:pressed ? 1.0f : 0.0f ready:pressed];

    if (pressed) {
        self.bottomNextFeedControl.alpha = 1.0f;
    } else {
        CGFloat staticRevealDistance = [self bottomNextFeedStaticRevealDistanceForScroll:self.storyTitlesTable];
        self.bottomNextFeedControl.alpha = MIN(1.0f, staticRevealDistance / NBBottomNextFeedFadeDistance);
    }
}

- (void)didTouchDownBottomNextFeedControl:(BottomNextFeedControl *)control {
    [self setBottomNextFeedButtonPressed:YES];
}

- (void)didDragEnterBottomNextFeedControl:(BottomNextFeedControl *)control {
    [self setBottomNextFeedButtonPressed:YES];
}

- (void)didDragExitBottomNextFeedControl:(BottomNextFeedControl *)control {
    [self setBottomNextFeedButtonPressed:NO];
}

- (void)didTouchUpInsideBottomNextFeedControl:(BottomNextFeedControl *)control {
    if (!self.bottomNextFeedButtonPressActive) {
        return;
    }

    self.bottomNextFeedButtonPressActive = NO;
    [self openBottomNextUnreadList];
}

- (void)didCancelBottomNextFeedControl:(BottomNextFeedControl *)control {
    [self setBottomNextFeedButtonPressed:NO];
}

- (void)ensureBottomNextFeedControl {
    if (self.bottomNextFeedControl != nil) {
        if (self.bottomNextFeedControl.superview != self.view) {
            [self.bottomNextFeedControl removeFromSuperview];
            [self.view addSubview:self.bottomNextFeedControl];
        }

        return;
    }

    self.bottomNextFeedControl = [[BottomNextFeedControl alloc] initWithFrame:CGRectZero];
    self.bottomNextFeedControl.hidden = YES;
    [self.bottomNextFeedControl addTarget:self action:@selector(didTouchDownBottomNextFeedControl:) forControlEvents:UIControlEventTouchDown];
    [self.bottomNextFeedControl addTarget:self action:@selector(didDragEnterBottomNextFeedControl:) forControlEvents:UIControlEventTouchDragEnter];
    [self.bottomNextFeedControl addTarget:self action:@selector(didDragExitBottomNextFeedControl:) forControlEvents:UIControlEventTouchDragExit];
    [self.bottomNextFeedControl addTarget:self action:@selector(didTouchUpInsideBottomNextFeedControl:) forControlEvents:UIControlEventTouchUpInside];
    [self.bottomNextFeedControl addTarget:self action:@selector(didCancelBottomNextFeedControl:) forControlEvents:UIControlEventTouchUpOutside | UIControlEventTouchCancel];
    [self.view addSubview:self.bottomNextFeedControl];
}

- (CGFloat)bottomNextFeedProbeOffset {
    return self.textSize != FeedDetailTextSizeTitleOnly ? 80.0f : 60.0f;
}

- (CGFloat)bottomNextFeedEndRowOffsetForScroll:(UIScrollView *)scroll {
    UIEdgeInsets adjustedInset = scroll.adjustedContentInset;
    CGFloat minOffsetY = -adjustedInset.top;
    NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];

    if (rowDescriptors.count == 0) {
        return minOffsetY;
    }

    NSIndexPath *endRowIndexPath = [NSIndexPath indexPathForRow:rowDescriptors.count inSection:0];
    CGRect endRowRect = [self.storyTitlesTable rectForRowAtIndexPath:endRowIndexPath];

    return MAX(minOffsetY, CGRectGetMinY(endRowRect));
}

- (CGFloat)bottomNextFeedTriggerOffsetForScroll:(UIScrollView *)scroll {
    CGFloat minOffsetY = -scroll.adjustedContentInset.top;
    CGFloat endRowOffset = [self bottomNextFeedEndRowOffsetForScroll:scroll];

    return MAX(minOffsetY, endRowOffset - [self bottomNextFeedProbeOffset]);
}

- (CGFloat)bottomNextFeedActivationTriggerOffsetForScroll:(UIScrollView *)scroll {
    return [self bottomNextFeedEndRowOffsetForScroll:scroll];
}

- (CGFloat)bottomNextFeedStaticRevealDistanceForScroll:(UIScrollView *)scroll {
    CGFloat triggerOffset = [self bottomNextFeedTriggerOffsetForScroll:scroll];

    return MAX(0.0f, scroll.contentOffset.y - triggerOffset);
}

- (CGFloat)bottomNextFeedEffectiveTriggerOffsetForScroll:(UIScrollView *)scroll {
    CGFloat triggerOffset = [self bottomNextFeedActivationTriggerOffsetForScroll:scroll];

    if ([self isActivelyDraggingBottomNextFeedForScroll:scroll] && self.hasBottomNextFeedActiveDragStartOffset) {
        return MAX(triggerOffset, self.bottomNextFeedActiveDragStartOffsetY);
    }

    return triggerOffset;
}

- (CGFloat)bottomNextFeedRevealDistanceForScroll:(UIScrollView *)scroll {
    CGFloat triggerOffset = [self bottomNextFeedEffectiveTriggerOffsetForScroll:scroll];

    return MAX(0.0f, scroll.contentOffset.y - triggerOffset);
}

- (void)layoutBottomNextFeedControlForScroll:(UIScrollView *)scroll {
    [self ensureBottomNextFeedControl];

    CGRect visibleScrollRect = [self.view convertRect:scroll.bounds fromView:scroll];
    CGFloat bottomGap = self.isPhoneOrCompact ? 96.0f : 24.0f;
    CGFloat y = CGRectGetMaxY(visibleScrollRect) - scroll.adjustedContentInset.bottom - NBBottomNextFeedHeight - bottomGap;
    CGFloat horizontalInset = self.isPhoneOrCompact ? 18.0f : 24.0f;
    CGFloat width = MAX(0.0f, CGRectGetWidth(visibleScrollRect) - horizontalInset * 2.0f);

    self.bottomNextFeedControl.transform = CGAffineTransformIdentity;
    self.bottomNextFeedControl.frame = CGRectMake(CGRectGetMinX(visibleScrollRect) + horizontalInset,
                                                  y,
                                                  width,
                                                  NBBottomNextFeedHeight);
    [self.view bringSubviewToFront:self.bottomNextFeedControl];
}

- (void)updateBottomNextFeedControlForScroll:(UIScrollView *)scroll {
    if (scroll != self.storyTitlesTable) {
        return;
    }

    // FeedDetailObjCViewController.m short-circuits when the pull-up next-unread control cannot appear so
    // scrollViewDidScroll: does not query end-row geometry, localize strings, or reorder subviews every frame.
    if (![self canPullToNextUnreadList]) {
        if (self.bottomNextFeedReady ||
            self.bottomNextFeedButtonPressActive ||
            self.hasBottomNextFeedActiveDragStartOffset ||
            self.bottomNextFeedFeedback != nil ||
            (self.bottomNextFeedControl != nil && !self.bottomNextFeedControl.hidden)) {
            [self resetBottomNextFeedControl];
        }
        return;
    }

    BOOL isActivelyDragging = [self isActivelyDraggingBottomNextFeedForScroll:scroll];
    CGFloat staticRevealDistance = [self bottomNextFeedStaticRevealDistanceForScroll:scroll];
    CGFloat visibilityProgress = MIN(1.0f, staticRevealDistance / NBBottomNextFeedFadeDistance);
    BOOL shouldShowControl = self.bottomNextFeedButtonPressActive || visibilityProgress > 0.01f;

    if (!shouldShowControl) {
        if (self.bottomNextFeedReady || (self.bottomNextFeedControl != nil && !self.bottomNextFeedControl.hidden)) {
            self.bottomNextFeedReady = NO;
            self.bottomNextFeedControl.hidden = YES;
            self.bottomNextFeedControl.alpha = 0.0f;
        }
        return;
    }

    [self ensureBottomNextFeedControl];
    [self layoutBottomNextFeedControlForScroll:scroll];

    CGFloat revealDistance = isActivelyDragging ? [self bottomNextFeedRevealDistanceForScroll:scroll] : 0.0f;
    CGFloat progress = MIN(1.0f, revealDistance / NBBottomNextFeedThreshold);
    BOOL ready = isActivelyDragging && progress >= 1.0f;

    if (self.bottomNextFeedButtonPressActive) {
        progress = 1.0f;
        ready = YES;
        visibilityProgress = 1.0f;
    }

    NSString *kind = [self.appDelegate.feedsViewController nextUnreadNavigationKind] ?: @"site";
    NSString *title = [self.appDelegate.feedsViewController nextUnreadNavigationTitle];
    UIImage *icon = [self.appDelegate.feedsViewController nextUnreadNavigationIcon];

    self.bottomNextFeedControl.hidden = NO;
    [self.bottomNextFeedControl configureWithKind:kind title:title icon:icon progress:progress ready:ready];
    self.bottomNextFeedControl.alpha = visibilityProgress;

    if (ready && !self.bottomNextFeedReady) {
        [self.bottomNextFeedFeedback prepare];
    }

    self.bottomNextFeedReady = ready;
}

- (void)resetBottomNextFeedControl {
    self.bottomNextFeedReady = NO;
    self.bottomNextFeedFeedback = nil;
    self.bottomNextFeedButtonPressActive = NO;
    self.hasBottomNextFeedActiveDragStartOffset = NO;

    if (self.bottomNextFeedControl == nil) {
        return;
    }

    BOOL canPull = [self canPullToNextUnreadList];
    CGFloat staticRevealDistance = canPull ? [self bottomNextFeedStaticRevealDistanceForScroll:self.storyTitlesTable] : 0.0f;
    BOOL shouldShowControl = canPull && staticRevealDistance > 0.0f;
    if (!shouldShowControl) {
        self.bottomNextFeedControl.hidden = YES;
        self.bottomNextFeedControl.alpha = 0.0f;
        return;
    }

    NSString *kind = [self.appDelegate.feedsViewController nextUnreadNavigationKind] ?: @"site";
    CGFloat visibilityProgress = MIN(1.0f, staticRevealDistance / NBBottomNextFeedFadeDistance);
    NSString *title = [self.appDelegate.feedsViewController nextUnreadNavigationTitle];
    UIImage *icon = [self.appDelegate.feedsViewController nextUnreadNavigationIcon];

    self.bottomNextFeedControl.hidden = NO;
    [self.bottomNextFeedControl configureWithKind:kind title:title icon:icon progress:0 ready:NO];
    self.bottomNextFeedControl.alpha = visibilityProgress;
}

- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle {
    // FeedDetailObjCViewController.m: story titles have their own size (ReaderAppearance.swift), apart from the feed list's.
    UIFontDescriptor *fontDescriptor = appDelegate.fontDescriptorTitleSize;
    if (fontDescriptor) return fontDescriptor;
    fontDescriptor = [ReaderAppearance titleFontDescriptorWithTextStyle:textStyle];
    appDelegate.fontDescriptorTitleSize = fontDescriptor;
    return fontDescriptor;
}

// FeedDetailObjCViewController.m scrolls the story table past a header it keeps out of sight. The team's banner
// (TeamReading.swift) is meant to be read, so a list opens with it showing and it scrolls away with the stories.
- (CGFloat)storyTitlesHiddenHeaderHeight {
    UIView *header = self.storyTitlesTable.tableHeaderView;
    if (!header || [header isKindOfClass:[TeamBannerView class]]) return 0;
    return CGRectGetHeight(header.frame);
}

- (BOOL)isLegacyTable {
    return appDelegate.detailViewController.storyTitlesInLegacyTable;
}

// FeedDetailObjCViewController.m: what the story list lies on and the rule between its rows. A row layout
// (StoryRowLayout.swift) can lay a shade under its cards, and can leave the rule out or draw its own
// (FeedDetailTableCell.m), in which case the table draws none. The Daily Briefing keeps the standard list.
- (void)applyStoryRowLayoutToTable {
    BOOL usesRowLayout = !storiesCollection.isDailyBriefing;
    self.storyTitlesTable.backgroundColor = usesRowLayout ? [StoryRowLayout groundColor] : ThemeManager.shared.storyListBackgroundColor;
    self.storyTitlesTable.separatorColor = [ReaderAppearance storyRowRuleColor];
    self.storyTitlesTable.separatorStyle = (usesRowLayout && ![StoryRowLayout usesTableSeparator]) ?
        UITableViewCellSeparatorStyleNone : UITableViewCellSeparatorStyleSingleLine;
}

- (BOOL)isShortTitles {
    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    
    return !self.isPhoneOrCompact &&
        !appDelegate.detailViewController.storyTitlesOnLeft &&
        UIInterfaceOrientationIsPortrait(orientation);
}

- (NSString *)markReadValue {
    // FeedDetailObjCViewController.m: Timeless Reads keeps its own mark-read timing preference
    // (defaulting to selection-only) independent of the global default_mark_read_filter.
    if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        return [[NSUserDefaults standardUserDefaults] stringForKey:@"timeless_mark_read_filter"] ?: @"selection";
    }
    return [[NSUserDefaults standardUserDefaults] stringForKey:@"default_mark_read_filter"];
}

- (void)cancelMarkStoryReadTimer {
    [self.markStoryReadTimer invalidate];
    self.markStoryReadTimer = nil;
}

- (BOOL)markStoryReadIfNeeded:(NSDictionary *)story isScrolling:(BOOL)isScrolling {
    if (!isScrolling) {
        [self cancelMarkStoryReadTimer];
    }
    
    if (![storiesCollection isStoryUnread:story]) {
        return NO;
    }
    
    NSTimeInterval interval = self.markReadAfterInterval;
    
    if (interval > 0) {
        if (isScrolling && self.markStoryReadTimer != nil) {
            return NO;
        }
        
        self.markStoryReadTimer = [NSTimer scheduledTimerWithTimeInterval:interval repeats:NO block:^(NSTimer * _Nonnull timer) {
            [self.storiesCollection markStoryRead:story];
            [self.storiesCollection syncStoryAsRead:story];
            
            if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
                [self reload];
            }
            [self.appDelegate.storyPagesViewController.currentPage setActiveStoryAtIndex:-1];
            [self.appDelegate.storyPagesViewController.currentPage refreshHeader];
        }];
        
        return NO;
    } else if (self.isMarkReadManually) {
        return NO;
    } else {
        [storiesCollection markStoryRead:story];
        [storiesCollection syncStoryAsRead:story];
        
        return YES;
    }
}

- (void)prepareStorySelectionAtLocation:(NSInteger)location {
    if (location < 0 || location >= storiesCollection.storyLocationsCount) return;
    NSDictionary *story = [self getStoryAtLocation:location];
    if (!story) return;

    // FeedDetailObjCViewController.m updates the selected title before article preparation or paging can delay its read artwork.
    NSIndexPath *revealIndexPath = self.isLegacyTable ? [self selectFeedDetailRowAtLocation:location] : nil;
    if (!(self.markReadAfterInterval > 0 || self.isMarkReadManually)) {
        [self markStoryReadIfNeeded:story isScrolling:NO];
        [self refreshVisibleReadStateForStoryLocations:[NSIndexSet indexSetWithIndex:(NSUInteger)location]];
    }
    // FeedDetailObjCViewController.m starts the title reveal only after the read work above. UIScrollView times an
    // animated scroll from the moment it's asked for, so on a slow main thread marking the story read and redrawing
    // its row would otherwise use up the start of the reveal before its first frame.
    [self revealFeedDetailRowAtIndexPath:revealIndexPath];
}

- (BOOL)isMarkReadOnScroll {
    return [[self markReadValue] isEqualToString:@"scroll"];
}

- (BOOL)isMarkReadOnScrollOrSelection {
    return [[self markReadValue] isEqualToString:@"scroll"] || [[self markReadValue] isEqualToString:@"selection"];
}

- (NSTimeInterval)markReadAfterInterval {
    NSString *markRead = [self markReadValue];
    if ([markRead hasPrefix:@"after"]) {
        return [[markRead substringFromIndex:5] integerValue];
    } else {
        return 0;
    }
}

- (BOOL)isMarkReadManually {
    return [[self markReadValue] isEqualToString:@"manually"];
}

- (void)fetchNextPageForCurrentViewport {
    if (!self.isLegacyTable || self.restoringFirstPageViewport || self.pendingNotificationAnchorHash) {
        return;
    }
    
    NSInteger currentOffset = self.storyTitlesTable.contentOffset.y;
    NSInteger maximumOffset = self.storyTitlesTable.contentSize.height - self.storyTitlesTable.frame.size.height;
    
    if (![storiesCollection.activeFeedStories count]) return;

    if (self.notificationStoryLookupTask) return;
    if (storiesCollection.notificationStory) {
        if (self.deferredLoadStoryCount > 0) return;
        NSInteger targetLocation = [storiesCollection locationOfStoryId:storiesCollection.notificationStory[@"story_hash"]];
        NSIndexPath *targetPath = targetLocation >= 0 ? [self indexPathForStoryLocation:targetLocation] : nil;
        // FeedDetailObjCViewController.m does not exhaust an unloaded gap just because its exact target is visible.
        if (targetPath && CGRectIntersectsRect([self.storyTitlesTable rectForRowAtIndexPath:targetPath], self.storyTitlesTable.bounds)) return;
    }
    
    CGFloat remainingOffset = maximumOffset - currentOffset;
    // FeedDetailObjCViewController.m gives the next native page three screens of scrolling to arrive.
    CGFloat prefetchDistance = MAX(500.0, 3 * CGRectGetHeight(self.storyTitlesTable.bounds));
    BOOL shouldFetchNextPage = !self.pageFetching && (remainingOffset <= prefetchDistance ||
        (appDelegate.inFindingStoryMode));
    if (storiesCollection.isDailyBriefing) {
        shouldFetchNextPage = !self.pageFetching && [DailyBriefingPaginationDecision shouldPrefetchNextPageWithRemainingOffset:remainingOffset
                                                                                                                isDragging:self.storyTitlesTable.dragging
                                                                                                            isDecelerating:self.storyTitlesTable.decelerating];
    }

    if (shouldFetchNextPage) {
        if (storiesCollection.isRiverView && storiesCollection.activeFolder) {
            [self fetchRiverPage:storiesCollection.feedPage+1 withCallback:nil];
        } else {
            [self fetchFeedDetail:storiesCollection.feedPage+1 withCallback:nil];
        }
    }
}

- (void)checkScroll {
    if (!self.isLegacyTable || self.restoringFirstPageViewport || self.pendingNotificationAnchorHash || !storiesCollection.activeFeedStories.count) {
        return;
    }
    [self fetchNextPageForCurrentViewport];
    if (!self.isMarkReadOnScroll) return;
    // FeedDetailObjCViewController.m: while a list in relevance order brings a new story placed in its group into view
    // (NewStoriesPill.swift), the stories it passes stay unread; marking resumes from wherever the list stops.
    if (self.holdsScrollMarkRead) {
        self.scrollingMarkReadRow = NSNotFound;
        return;
    }

    UITableView *table = self.storyTitlesTable;
    // FeedDetailObjCViewController.m waits for native sections before computing the mark-read scroll cursor.
    if (table.numberOfSections == 0) return;
    // FeedDetailObjCViewController.m: while the rows are being rebuilt (each page of a list in relevance order rebuilds
    // them all), the row at the top describes no story yet and would read as the list's end, marking every story above
    // it. Marking waits until the table shows the rows built for the stories.
    NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];
    if (rowDescriptors && (!rowDescriptors.count || [table numberOfRowsInSection:0] != (NSInteger)rowDescriptors.count + 1)) return;
    CGFloat visibleTop = table.contentOffset.y + table.adjustedContentInset.top;
    CGPoint topPoint = CGPointMake(CGRectGetMidX(table.bounds), visibleTop);
    NSIndexPath *indexPath = [table indexPathForRowAtPoint:topPoint];
    NSInteger nextLocation = 0;
    if (indexPath) {
        nextLocation = [self storyLocationForScrollingAtIndexPath:indexPath];
        if (nextLocation == NSNotFound) return;
        NSDictionary *row = [self storyRowDescriptorForIndexPath:indexPath];
        if (row && row[FeedDetailVisibleRowStoryLocationKey]) {
            // FeedDetailObjCViewController.m measures the parent cell, including its preview.
            // Every Match/Related row follows that parent, so its midpoint is already behind us.
            BOOL isChild = [row[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeStory;
            if (isChild || visibleTop >= CGRectGetMidY([table rectForRowAtIndexPath:indexPath])) {
                nextLocation += 1;
            }
        }
    } else {
        // Establish the first cursor while the visible top is in a header or top bounce.
        // Waiting for a row hit would skip earlier parents on the first fast scroll.
        if (storiesCollection.isDailyBriefing || [table numberOfRowsInSection:0] == 0) return;
        CGRect firstRow = [table rectForRowAtIndexPath:[NSIndexPath indexPathForRow:0 inSection:0]];
        if (visibleTop >= CGRectGetMinY(firstRow)) return;
    }

    if (appDelegate.inFindingStoryMode || self.scrollingMarkReadRow == NSNotFound) {
        // FeedDetailObjCViewController.m rebases automatic story navigation without marking the skipped rows read.
        self.scrollingMarkReadRow = nextLocation;
    } else if (nextLocation > self.scrollingMarkReadRow) {
        NSMutableIndexSet *readLocations = [NSMutableIndexSet indexSet];
        for (NSInteger location = self.scrollingMarkReadRow; location < nextLocation; location++) {
            NSInteger storyIndex = [storiesCollection indexFromLocation:location];
            NSDictionary *story = storiesCollection.activeFeedStories[storyIndex];
            if ([self markStoryReadIfNeeded:story isScrolling:YES]) {
                [readLocations addIndex:location];
            }
        }
        self.scrollingMarkReadRow = nextLocation;
        [self refreshVisibleReadStateForStoryLocations:readLocations];
    }
}

- (void)refreshVisibleReadStateForStoryLocations:(NSIndexSet *)locations {
    if (!locations.count) {
        return;
    }

    // FeedDetailObjCViewController.m: read state changes no row geometry. Redraw the
    // existing cells once instead of rebuilding every story/cluster row during a scroll.
    for (NSIndexPath *indexPath in self.storyTitlesTable.indexPathsForVisibleRows) {
        NSInteger location = [self storyLocationForScrollingAtIndexPath:indexPath];
        if (location == NSNotFound || ![locations containsIndex:location]) {
            continue;
        }

        FeedDetailTableCell *cell = (FeedDetailTableCell *)[self.storyTitlesTable cellForRowAtIndexPath:indexPath];
        if (![cell isKindOfClass:[FeedDetailTableCell class]]) {
            continue;
        }

        NSDictionary *story = [self getStoryAtLocation:location];
        NSDictionary *clusterStory = [self clusterStoryForIndexPath:indexPath];
        NSString *clusterHash = [clusterStory[@"story_hash"] isKindOfClass:NSString.class] ? clusterStory[@"story_hash"] : nil;
        if (clusterHash.length && [story[@"cluster_stories"] isKindOfClass:NSArray.class]) {
            // FeedDetailObjCViewController.m refreshes replaced child state without rebuilding the visible row descriptors.
            for (id candidate in story[@"cluster_stories"]) {
                if ([candidate isKindOfClass:NSDictionary.class] && [clusterHash isEqual:candidate[@"story_hash"]]) {
                    clusterStory = candidate;
                    break;
                }
            }
        }
        BOOL isRead = clusterStory ? [self isClusterStoryRead:clusterStory parentStory:story] : ![storiesCollection isStoryUnread:story];
        BOOL isSaved = !clusterStory && [story[@"starred"] boolValue];
        BOOL isShared = !clusterStory && [story[@"shared"] boolValue];
        BOOL readChanged = cell.isRead != isRead;
        BOOL badgesChanged = cell.isSaved != isSaved || cell.isShared != isShared;
        cell.isSaved = isSaved;
        cell.isShared = isShared;
        if (readChanged) {
            [cell setRead:isRead animated:YES];
        }
        if (badgesChanged) [cell setNeedsDisplay];
        if ((readChanged || badgesChanged) && cell.delegate == self && self.swipingStoryHash == nil) {
            [cell setupGestures];
        }
    }
}

- (void)changeIntelligence:(NSInteger)newLevel {
    NSInteger previousLevel = [appDelegate selectedIntelligence];
    
    if (newLevel == previousLevel) return;
    
    if (newLevel < previousLevel) {
        [appDelegate setSelectedIntelligence:newLevel];
        NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
        [userPreferences setInteger:(newLevel + 1) forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        [storiesCollection calculateStoryLocations];
    }
    
    [self reload];
}

// FeedDetailObjCViewController.m lets RealtimeUpdates.swift repaint a remote read state change in place
// on the legacy table instead of running a full reloadTable during scrolling.
- (BOOL)refreshVisibleReadStateForStoryHash:(NSString *)storyHash {
    if (!storyHash.length || !self.isLegacyTable || storiesCollection.isDailyBriefing || self.isDashboard) {
        return NO;
    }
    NSInteger location = [storiesCollection locationOfStoryId:storyHash];
    if (location < 0) {
        return NO;
    }
    if ([ReaderAppearance readChangesTitleFont]) {
        NSIndexPath *path = [self indexPathForStoryLocation:location];
        UITableViewCell *cell = path ? [self.storyTitlesTable cellForRowAtIndexPath:path] : nil;
        if (cell) {
            CGFloat expectedHeight = [self tableView:self.storyTitlesTable heightForRowAtIndexPath:path];
            if (fabs(CGRectGetHeight(cell.bounds) - expectedHeight) >= 0.5f) {
                return NO;
            }
        }
    }
    [self refreshVisibleReadStateForStoryLocations:[NSIndexSet indexSetWithIndex:(NSUInteger)location]];
    return YES;
}

- (NSDictionary *)getStoryAtLocation:(NSInteger)storyLocation {
    if (storyLocation < 0) return nil;
    NSArray *stories = storiesCollection.activeFeedStories;
    NSInteger row;
    if (storiesCollection.isDailyBriefing) {
        row = storyLocation;
    } else {
        // FeedDetailObjCViewController.m reads activeFeedStoryLocations directly to avoid bridging the full NSArray to Swift per lookup.
        NSArray<NSNumber *> *visibleLocations = storiesCollection.activeFeedStoryLocations;
        if (storyLocation >= (NSInteger)visibleLocations.count) return nil;
        row = [[visibleLocations objectAtIndex:(NSUInteger)storyLocation] integerValue];
    }
    if (row < 0 || row >= (NSInteger)stories.count) return nil;

    id story = [stories objectAtIndex:(NSUInteger)row];
    return [story isKindOfClass:[NSDictionary class]] ? story : nil;
}

- (NSInteger)storyLocationForIndexPath:(NSIndexPath *)indexPath {
    if (storiesCollection.isDailyBriefing) {
        return [(FeedDetailViewController *)self dailyBriefingStoryLocationForIndexPath:indexPath];
    }

    if (self.isLegacyTable) {
        NSDictionary *rowDescriptor = [self storyRowDescriptorForIndexPath:indexPath];
        if (rowDescriptor == nil) {
            return storiesCollection.storyLocationsCount;
        }

        if ([rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeStory) {
            return NSNotFound;
        }

        return [rowDescriptor[FeedDetailVisibleRowStoryLocationKey] integerValue];
    }

    if (indexPath.section == FeedSectionBefore) {
        return indexPath.row;
    } else if (indexPath.section == FeedSectionSelected) {
        return storiesCollection.indexOfActiveStory;
    } else {
        return storiesCollection.indexOfActiveStory + indexPath.row + 1;
    }
}

- (NSIndexPath *)indexPathForStoryLocation:(NSInteger)location {
    if (storiesCollection.isDailyBriefing) {
        return [(FeedDetailViewController *)self indexPathForDailyBriefingStoryLocation:location];
    }

    if (self.isLegacyTable) {
        NSArray<NSDictionary *> *rowDescriptors = [self storyRowDescriptors];
        for (NSInteger row = 0; row < (NSInteger)rowDescriptors.count; row++) {
            NSDictionary *rowDescriptor = rowDescriptors[(NSUInteger)row];
            if ([rowDescriptor[FeedDetailVisibleRowTypeKey] integerValue] != FeedDetailVisibleRowTypeStory) {
                continue;
            }

            if ([rowDescriptor[FeedDetailVisibleRowStoryLocationKey] integerValue] == location) {
                return [NSIndexPath indexPathForRow:row inSection:FeedSectionBefore];
            }
        }

        return nil;
    }

    NSInteger active = storiesCollection.indexOfActiveStory;
    
    if (self.isLegacyTable || active < 0 || location < active) {
        return [NSIndexPath indexPathForRow:location inSection:FeedSectionBefore];
    } else if (location == active) {
        return [NSIndexPath indexPathForRow:0 inSection:FeedSectionSelected];
    } else {
        return [NSIndexPath indexPathForRow:location - active - 1 inSection:FeedSectionAfter];
    }
}

//- (NSIndexPath *)selectedIndexPath {
//    if (feedCollectionView.indexPathsForSelectedItems.count > 0) {
//        return [NSIndexPath indexPathForRow:0 inSection:FeedSectionSelected];
//    } else {
//        return nil;
//    }
//}


#pragma mark - MCSwipeTableViewCellDelegate

// When the user starts swiping the cell this method is called
- (void)swipeTableViewCellDidStartSwiping:(MCSwipeTableViewCell *)cell {
    //    NSLog(@"Did start swiping the cell!");
    NSIndexPath *indexPath = [self.storyTitlesTable indexPathForCell:cell];
    FeedDetailTableCell *feedCell = (FeedDetailTableCell *)cell;
    
    self.swipingIndexPath = indexPath;
    self.swipingStoryHash = feedCell.storyHash;
}

// When the user is dragging, this method is called and return the dragged percentage from the border
- (void)swipeTableViewCell:(MCSwipeTableViewCell *)cell didSwipWithPercentage:(CGFloat)percentage {
//    NSLog(@"Did swipe with percentage : %f", percentage);
}

- (void)swipeTableViewCell:(MCSwipeTableViewCell *)cell
didEndSwipingSwipingWithState:(MCSwipeTableViewCellState)state
                      mode:(MCSwipeTableViewCellMode)mode {
    NSIndexPath *endedOnIndexPath = [self.storyTitlesTable indexPathForCell:cell];
    NSIndexPath *startedOnIndexPath = self.swipingIndexPath;
    NSString *startedStoryHash = self.swipingStoryHash;
    self.swipingIndexPath = nil;
    self.swipingStoryHash = nil;

    if (![endedOnIndexPath isEqual:startedOnIndexPath] || startedStoryHash.length == 0) return;

    FeedDetailTableCell *feedCell = (FeedDetailTableCell *)cell;
    if (![feedCell.storyHash isEqualToString:startedStoryHash]) return;

    NSInteger storyLocation = [self storyLocationForIndexPath:endedOnIndexPath];
    NSDictionary *story = storyLocation == NSNotFound ? nil : [self getStoryAtLocation:storyLocation];
    if (![story[@"story_hash"] isEqualToString:startedStoryHash]) return;
    
    if (state != MCSwipeTableViewCellState1 && state != MCSwipeTableViewCellState3) return;
    StoryTitleSwipeAction action = state == MCSwipeTableViewCellState1 ?
        StoryTitleSwipePreference.rightAction : StoryTitleSwipePreference.leftAction;
    switch (action) {
        case StoryTitleSwipeActionSave:
            [storiesCollection toggleStorySaved:story];
            [self reloadIndexPath:endedOnIndexPath withRowAnimation:UITableViewRowAnimationFade];
            break;
        case StoryTitleSwipeActionRead:
            [storiesCollection toggleStoryUnread:story];
            if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
                [self reloadIndexPath:endedOnIndexPath withRowAnimation:UITableViewRowAnimationFade];
            }
            break;
        case StoryTitleSwipeActionShare:
            appDelegate.activeStory = story;
            [appDelegate showSendTo:self sender:cell];
            break;
        case StoryTitleSwipeActionBack:
            [appDelegate showFeedsListAnimated:YES];
            break;
        case StoryTitleSwipeActionMenu:
            break;
    }
}

#pragma mark -
#pragma mark Feed Actions

- (void)handleTableLongPress:(UILongPressGestureRecognizer *)gestureRecognizer {
    CGPoint p = [gestureRecognizer locationInView:self.storyTitlesTable];
    NSIndexPath *indexPath = [self.storyTitlesTable indexPathForRowAtPoint:p];
    FeedDetailTableCell *cell = (FeedDetailTableCell *)[self.storyTitlesTable cellForRowAtIndexPath:indexPath];
    
    if (gestureRecognizer.state != UIGestureRecognizerStateBegan) return;
    if (indexPath == nil) return;
    
    NSInteger storyLocation = [self storyLocationForIndexPath:indexPath];
    NSDictionary *story = storyLocation == NSNotFound ? nil : [self getStoryAtLocation:storyLocation];
    
    if (!story) return;

    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSString *longPressStoryTitle = [preferences stringForKey:@"long_press_story_title"];
    
    if ([longPressStoryTitle isEqualToString:@"ask"]) {
        appDelegate.activeStory = story;
        [self showMarkOlderNewerOptionsForStory:story indexPath:indexPath cell:cell];
    } else if ([longPressStoryTitle isEqualToString:@"open_send_to"]) {
        appDelegate.activeStory = story;
        [appDelegate showSendTo:self sender:cell];
    } else if ([longPressStoryTitle isEqualToString:@"mark_unread"]) {
        [storiesCollection toggleStoryUnread:story];
        if (![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
            [self reloadIndexPath:indexPath withRowAnimation:UITableViewRowAnimationFade];
        }
    } else if ([longPressStoryTitle isEqualToString:@"save_story"]) {
        [storiesCollection toggleStorySaved:story];
        [self reloadIndexPath:indexPath withRowAnimation:UITableViewRowAnimationFade];
    } else if ([longPressStoryTitle isEqualToString:@"train_story"]) {
        appDelegate.activeStory = story;
        [appDelegate openTrainStory:cell];
    }
}

- (void)handleMarkReadLongPress:(UILongPressGestureRecognizer *)gestureRecognizer {
    if (gestureRecognizer.state != UIGestureRecognizerStateBegan) return;
    
    [self markReadShowMenu:MarkReadShowMenuAlways sender:nil];
}

- (void)showMarkOlderNewerOptionsForStory:(NSDictionary *)story indexPath:(NSIndexPath *)indexPath cell:(FeedDetailTableCell *)cell {
    CGRect rect = [self.storyTitlesTable rectForRowAtIndexPath:indexPath];
    
    NSMutableArray *items = [NSMutableArray array];
    BOOL isSaved = [[story objectForKey:@"starred"] boolValue];
    
    [items addObject:[self itemWithTitle:isSaved ? [NBLocalization text:@"Unsave This Story"] : [NBLocalization text:@"Save This Story"] iconName:@"saved-stories" iconColor:UIColorFromRGB(0xD58B4F) handler:^{
        [self.storiesCollection toggleStorySaved:story];
    }]];
    
    [items addObject:[self itemWithTitle:[NBLocalization text:@"Send This Story To..."] iconName:@"menu_icn_mail.png" handler:^{
        [self.appDelegate showSendTo:self sender:cell];
    }]];
    
    [items addObject:[self itemWithTitle:[NBLocalization text:@"Train This Story"] iconName:@"menu_icn_train.png" handler:^{
        [self.appDelegate openTrainStory:cell];
    }]];
    
    [self.appDelegate showMarkOlderNewerReadMenuWithStoriesCollection:self.storiesCollection story:story sourceView:self.storyTitlesTable sourceRect:rect extraItems:items completionHandler:^(BOOL marked) {
        if (marked && ![self refreshVisibleReadStateForStoryHash:story[@"story_hash"]]) {
            [self.storyTitlesTable reloadData];
        }
    }];
}

- (NSDictionary *)itemWithTitle:(NSString *)title iconName:(NSString *)iconName handler:(void (^)(void))handler {
    return @{@"title" : title, @"icon" : iconName, @"handler" : handler};
}

- (NSDictionary *)itemWithTitle:(NSString *)title iconName:(NSString *)iconName iconColor:(UIColor *)iconColor handler:(void (^)(void))handler {
    return @{@"title" : title, @"icon" : iconName, @"iconColor" : iconColor, @"handler" : handler};
}

- (NSIndexSet *)markLoadedStoriesReadForFeedIds:(NSArray *)feedIds
                                cutoffTimestamp:(NSInteger)cutoffTimestamp
                                          older:(BOOL)older {
    if (!storiesCollection.activeFeedStories.count) return [NSIndexSet indexSet];
    NSMutableSet<NSString *> *feedIdSet = [NSMutableSet setWithCapacity:feedIds.count];
    for (id feedId in feedIds) {
        [feedIdSet addObject:[NSString stringWithFormat:@"%@", feedId]];
    }
    BOOL clusterMarkRead = appDelegate.isPremiumArchive &&
        [StoryClusterDisplayDecision isClusterMarkReadEnabledWithUserProfile:appDelegate.dictUserProfile];
    NSMutableArray *updatedStories = [storiesCollection.activeFeedStories mutableCopy];
    NSMutableIndexSet *affectedLocations = [NSMutableIndexSet indexSet];
    BOOL changedAny = NO;

    for (NSInteger location = 0; location < storiesCollection.storyLocationsCount; location++) {
        NSInteger storyIndex = [storiesCollection indexFromLocation:location];
        if (storyIndex < 0 || storyIndex >= (NSInteger)updatedStories.count) continue;
        NSDictionary *story = updatedStories[(NSUInteger)storyIndex];
        if (![story isKindOfClass:[NSDictionary class]] || ![storiesCollection isStoryUnread:story]) continue;
        NSString *storyFeedId = [NSString stringWithFormat:@"%@", story[@"story_feed_id"] ?: @""];
        if (feedIdSet.count && ![feedIdSet containsObject:storyFeedId]) continue;
        NSInteger timestamp = [story[@"story_timestamp"] integerValue];
        BOOL matches = older ? (timestamp <= cutoffTimestamp) : (timestamp >= cutoffTimestamp);
        if (!matches) continue;

        NSMutableDictionary *newStory = [story mutableCopy];
        newStory[@"read_status"] = @1;
        if (clusterMarkRead && [story[@"cluster_stories"] isKindOfClass:[NSArray class]]) {
            NSArray *updatedCluster = [StoryClusterDisplayDecision updatedClusterStories:story[@"cluster_stories"]
                                                                              parentRead:YES
                                                                  clusterMarkReadEnabled:YES
                                                                        isPremiumArchive:appDelegate.isPremiumArchive];
            if (updatedCluster) newStory[@"cluster_stories"] = updatedCluster;
        }
        updatedStories[(NSUInteger)storyIndex] = newStory;
        NSString *storyHash = story[@"story_hash"];
        if (storyHash.length) {
            appDelegate.recentlyReadStories[storyHash] = @YES;
            [appDelegate.unreadStoryHashes removeObjectForKey:storyHash];
            if ([appDelegate.activeStory[@"story_hash"] isEqualToString:storyHash]) {
                appDelegate.activeStory = newStory;
            }
        }
        [affectedLocations addIndex:(NSUInteger)location];
        changedAny = YES;
    }

    if (changedAny) {
        storiesCollection.activeFeedStories = updatedStories;
    }
    return affectedLocations;
}

- (void)finishMarkFeedsReadFromTimestamp:(NSInteger)cutoffTimestamp
                                   older:(BOOL)older
                                 feedIds:(NSArray *)feedIds
                              infrequent:(BOOL)infrequent
                              generation:(NSUInteger)generation {
    if (self.fetchRequestId != generation) return;
    NSIndexSet *affectedLocations = !infrequent
        ? [self markLoadedStoriesReadForFeedIds:feedIds cutoffTimestamp:cutoffTimestamp older:older]
        : [NSIndexSet indexSet];
    if (affectedLocations.count) {
        [self refreshVisibleReadStateForStoryLocations:affectedLocations];
    }
    if (self.viewIfLoaded.window != nil && affectedLocations.count > 0 && !UIAccessibilityIsReduceMotionEnabled()) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)((StoryReadFade.duration + 0.02) * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            if (self.fetchRequestId == generation) [self reloadStories];
        });
    } else {
        [self reloadStories];
    }
}

- (void)markFeedsReadFromTimestamp:(NSInteger)cutoffTimestamp andOlder:(BOOL)older {
    [self markFeedsReadFromTimestamp:cutoffTimestamp andOlder:older footerDays:0];
}

// FeedDetailObjCViewController.m: footerDays is the age chosen in the phone footer's mark read menu, or 0 for the story row menu.
- (void)markFeedsReadFromTimestamp:(NSInteger)cutoffTimestamp andOlder:(BOOL)older footerDays:(NSInteger)footerDays {
    // FeedDetailObjCViewController.m asks first when marking these stories reaches teammates (TeamMarkRead.swift).
    NSArray *askedFeedIds = storiesCollection.isRiverView ?
        ([appDelegate feedIdsForFolderTitle:storiesCollection.activeFolder] ?: @[]) :
        (storiesCollection.activeFeed[@"id"] ? @[storiesCollection.activeFeed[@"id"]] : @[]);
    BOOL asked = [TeamMarkRead askBeforeMarkingFeedIds:askedFeedIds wholeSites:NO confirmed:^{
        [self markFeedsReadWithoutAskingFromTimestamp:cutoffTimestamp andOlder:older footerDays:footerDays];
    }];
    if (asked) return;
    [self markFeedsReadWithoutAskingFromTimestamp:cutoffTimestamp andOlder:older footerDays:footerDays];
}

- (void)markFeedsReadWithoutAskingFromTimestamp:(NSInteger)cutoffTimestamp andOlder:(BOOL)older footerDays:(NSInteger)footerDays {
    BOOL queueOffline = footerDays > 0;
    NSString *account = [appDelegate.activeUsername copy] ?: @"";
    NSString *host = [appDelegate.url copy] ?: @"";
    NSUInteger generation = self.fetchRequestId;
    BOOL infrequent = [storiesCollection.activeFolder isEqualToString:@"infrequent"];
    BOOL everything = storiesCollection.isRiverView &&
        ([storiesCollection.activeFolder isEqual:@"dashboard"] || [storiesCollection.activeFolder isEqual:@"everything"] || infrequent);
    // FeedDetailObjCViewController.m sends the footer's age for All Site Stories and Dashboard as days to
    // mark_all_as_read, which marks every subscription and blurblog in one pass. The Infrequent river lists its
    // feeds for mark_feed_as_read instead, because mark_all_as_read would also mark every blurblog read.
    BOOL markAll = everything && !infrequent && footerDays > 0;
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/%@",
                           self.appDelegate.url, markAll ? @"mark_all_as_read" : @"mark_feed_as_read"];
    NSMutableArray *feedIds = [NSMutableArray array];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    
    if (storiesCollection.isRiverView) {
        if (everything) {
            for (NSString *folderName in appDelegate.dictFoldersArray) {
                for (id feedId in [appDelegate.dictFolders objectForKey:folderName]) {
                    BOOL isString = [feedId isKindOfClass:[NSString class]];
                    // FeedDetailObjCViewController.m sends only subscribed feeds for the Infrequent river. Blurblogs
                    // and saved searches are not in it, and the server's infrequent filter only accepts numeric IDs.
                    NSCharacterSet *nonDigits = [[NSCharacterSet decimalDigitCharacterSet] invertedSet];
                    if (isString && infrequent && (![feedId length] || [feedId rangeOfCharacterFromSet:nonDigits].location != NSNotFound)) continue;
                    if (!isString || ![appDelegate isSavedFeed:feedId]) {
                        [feedIds addObject:feedId];
                    }
                }
            }
        } else {
            [feedIds addObjectsFromArray:[appDelegate feedIdsForFolderTitle:storiesCollection.activeFolder] ?: @[]];
        }
    } else {
        id feedId = [storiesCollection.activeFeed objectForKey:@"id"];
        if (feedId) [feedIds addObject:feedId];
    }
    if (!feedIds.count) return;
    
    if (markAll) {
        [params setObject:@(footerDays) forKey:@"days"];
    } else {
        [params setObject:feedIds forKey:@"feed_id"];
        [params setObject:@(cutoffTimestamp) forKey:@"cutoff_timestamp"];
        NSString *direction = older ? @"older" : @"newest";
        [params setObject:direction forKey:@"direction"];
    }
    
    if (infrequent) {
        NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
        NSString *infrequent = [NSString stringWithFormat:@"%ld", (long)[prefs integerForKey:@"infrequent_stories_per_month"]];
        [params setObject:infrequent forKey:@"infrequent"];
    }
    
    NSString *teamTitle = [TeamMarkRead titleForFeedIds:storiesCollection.isRiverView ? @[storiesCollection.activeFolder ?: @""] : feedIds];
    if (storiesCollection.isRiverView && !everything) {
        teamTitle = [storiesCollection.activeFolder componentsSeparatedByString:@" ▸ "].lastObject;
    }
    // FeedDetailObjCViewController.m tracks this request's presentation token so overlapping requests never dismiss a newer toast.
    ReaderToastCardView *progressToast = self.viewIfLoaded
        ? [ReaderToastCardView showInView:self.viewIfLoaded
                                    title:[NBLocalization text:@"Mark as read…"]
                                 subtitle:nil
                                    style:ReaderToastStyleLoading
                              accentColor:[self readerToastAccentColor]
                            cancelHandler:nil
                       showsDismissButton:NO
                         autoDismissAfter:0
                             bottomOffset:[self readerToastBottomOffset]]
        : nil;
    uint64_t progressToken = progressToast ? progressToast.currentGeneration : 0;
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionTask *task, id responseObject) {
        [progressToast dismissIfGenerationMatches:progressToken animated:NO];
        [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:account host:host];
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        // FeedDetailObjCViewController.m offers Undo when marking these stories reached teammates (TeamMarkRead.swift).
        [TeamMarkRead showNoticeAfterMark:responseObject scope:TeamMarkRead.scopeSome title:teamTitle];
        // FeedDetailObjCViewController.m leaves infrequent-feed filtering to the server; the reply does not identify the filtered feeds.
        if (!infrequent) [self.appDelegate markFeedReadInCache:feedIds cutoffTimestamp:cutoffTimestamp older:older];
        if (queueOffline) {
            self.appDelegate.feedsViewController.isOffline = NO;
            [self.appDelegate.storyPagesViewController reloadWidget];
        }
        [self.appDelegate.feedsViewController reloadFeedTitlesTable];
        [self.appDelegate.feedsViewController refreshHeaderCounts];
        // FeedDetailObjCViewController.m reconciles badges with the server because offline stories may cover only part of a feed.
        [self.appDelegate.feedsViewController refreshFeedList:feedIds.count == 1 ? feedIds.firstObject : nil];
        [self finishMarkFeedsReadFromTimestamp:cutoffTimestamp older:older feedIds:feedIds infrequent:infrequent generation:generation];
    } failure:^(NSURLSessionTask *operation, NSError *error) {
        [progressToast dismissIfGenerationMatches:progressToken animated:NO];
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        if (queueOffline && !infrequent) {
            [self.appDelegate markStoriesRead:nil inFeeds:feedIds cutoffTimestamp:cutoffTimestamp];
            self.appDelegate.feedsViewController.isOffline = YES;
            [self.appDelegate.feedsViewController showOfflineNotifier];
            [self.appDelegate.feedsViewController reloadFeedTitlesTable];
            [self.appDelegate.feedsViewController refreshHeaderCounts];
            [self finishMarkFeedsReadFromTimestamp:cutoffTimestamp older:older feedIds:feedIds infrequent:infrequent generation:generation];
        } else {
            // FeedDetailObjCViewController.m reports the failure from the story row menu and from the footer in the
            // Infrequent river, where only the server knows which feeds are in scope, so nothing can be queued for replay.
            [self requestFailed:error];
        }
    }];
}

- (void)markReadShowMenu:(MarkReadShowMenu)showMenu sender:(id)sender {
    [self.appDelegate hidePopoverAnimated:YES];
    
    void (^pop)(void) = ^{
        if (!self.isPhoneOrCompact) {
            [self reloadStories];
        }
        // Don't do this, as it causes a race condition with the marking read call
//        [self.appDelegate.feedsViewController refreshFeedList];
        [self.appDelegate.feedsViewController reloadFeedTitlesTable];
        [self.appDelegate showFeedsListAnimated:YES];
        
        NSString *loadNextPref = [[NSUserDefaults standardUserDefaults] stringForKey:@"after_mark_read"];
        
        if (![loadNextPref isEqualToString:@"stay"]) {
            [self.appDelegate.feedsViewController selectNextFolderOrFeed];
        }
    };
    
    [storiesCollection calculateStoryLocations];
    NSArray *feedIds = storiesCollection.isRiverView ? [self.appDelegate feedIdsForFolderTitle:storiesCollection.activeFolder] : @[storiesCollection.activeFeed[@"id"]];
    NSString *confirmPref = [[NSUserDefaults standardUserDefaults] stringForKey:@"default_confirm_read_filter"];
    
    if (showMenu == MarkReadShowMenuNever ||
        (showMenu == MarkReadShowMenuBasedOnPref && ([confirmPref isEqualToString:@"never"] || ([confirmPref isEqualToString:@"folders"] && !storiesCollection.isRiverView)))) {
        // FeedDetailObjCViewController.m asks first when the mark reaches teammates, and only then moves on
        // (TeamMarkRead.swift). Any other mark is sent and moves on at once, as it always has.
        BOOL asked = [TeamMarkRead askBeforeMarkingFeedIds:feedIds wholeSites:YES confirmed:^{
            [self.appDelegate.feedsViewController markFeedsReadWithoutAsking:feedIds cutoffDays:0];
            pop();
        }];
        if (!asked) {
            [self.appDelegate.feedsViewController markFeedsRead:feedIds cutoffDays:0];
            pop();
        }
        return;
    }
    
    NSString *collectionTitle = storiesCollection.isRiverView ? [storiesCollection.activeFolder isEqualToString:@"everything"] ? @"everything" : @"entire folder" : @"this site";
    NSInteger totalUnreadCount = [self.appDelegate unreadCount];
    NSInteger visibleUnreadCount = storiesCollection.visibleUnreadCount;
    
    if (feedIds.count == 1 && ![feedIds.firstObject isKindOfClass:[NSString class]]) {
        collectionTitle = @"this site";
    }
    
    if (visibleUnreadCount >= totalUnreadCount) {
        visibleUnreadCount = 0;
    }
    
#if TARGET_OS_MACCATALYST
    UIView *markReadView = self.storyTitlesHeaderBar.markReadContainer;
    [self.appDelegate showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:visibleUnreadCount sourceView:markReadView sourceRect:markReadView.bounds completionHandler:^(BOOL marked){
        if (marked) {
            pop();
        }
    }];
#else
    if (sender && [sender isKindOfClass:[UIView class]]) {
        UIView *sourceView = (UIView *)sender;
        [self.appDelegate showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:visibleUnreadCount sourceView:sourceView sourceRect:[self.storyTitlesHeaderBar popoverSourceRectFor:sourceView] completionHandler:^(BOOL marked){
            if (marked) {
                pop();
            }
        }];
    } else {
        UIBarButtonItem *barButton = self.feedMarkReadButton;
        if (sender && [sender isKindOfClass:[UIBarButtonItem class]]) barButton = sender;

        [self.appDelegate showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:visibleUnreadCount barButtonItem:barButton completionHandler:^(BOOL marked){
            if (marked) {
                pop();
            }
        }];
    }
#endif
}

- (IBAction)doOpenMarkReadMenu:(id)sender {
    if (feedMarkReadButton.isEnabled) {
        [self markReadShowMenu:MarkReadShowMenuBasedOnPref sender:sender];
    }
}

- (IBAction)doMarkAllRead:(id)sender {
    [self markReadShowMenu:MarkReadShowMenuNever sender:nil];
}

- (BOOL)isRiver {
    return appDelegate.storiesCollection.isSocialRiverView ||
    appDelegate.storiesCollection.isSocialView ||
    appDelegate.storiesCollection.isSavedView ||
    appDelegate.storiesCollection.isWidgetView ||
    appDelegate.storiesCollection.isReadView;
}

- (IBAction)doShowFeeds:(id)sender {
    [self.appDelegate showColumn:UISplitViewControllerColumnPrimary debugInfo:@"showFeeds" animated:YES];
}

// FeedDetailObjCViewController.m: the Style button opens the Style screen (ReaderAppearanceView.swift) on the story
// list: a sheet on iPhone, a popover pointing at the button on iPad.
- (IBAction)doOpenStyle:(id)sender {
    ReaderAppearanceArea area = ReaderAppearance.activeTitlesArea;
    if (sender == self.verticalStyleItem) {
        [ReaderStyleButton openArea:area fromViewController:self sourceView:nil
                         sourceRect:CGRectNull barButtonItem:self.verticalStyleItem];
        return;
    }
    [ReaderStyleButton openArea:area fromViewController:self
                     sourceView:self.styleBarButton.customView sourceRect:CGRectNull barButtonItem:nil];
}

- (IBAction)doOpenSettingsMenu:(id)sender {
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:YES completion:nil];
        return;
    }

    if (storiesCollection.isDailyBriefing) {
        if ([sender isKindOfClass:[UIBarButtonItem class]]) {
            [(FeedDetailViewController *)self openDailyBriefingSettingsFromBarButton:sender];
        } else {
            UIView *sourceView = self.settingsBarButton.customView ?: self.view;
            [(FeedDetailViewController *)self openDailyBriefingSettingsFrom:sourceView];
        }
        return;
    }
    
    MenuViewController *viewController = [MenuViewController new];
    __weak MenuViewController *weakViewController = viewController;
    
    BOOL dashboard = self.isDashboard;
    BOOL everything = appDelegate.storiesCollection.isEverything;
    BOOL infrequent = appDelegate.storiesCollection.isInfrequent || appDelegate.storiesCollection.isTrending;
    BOOL read = appDelegate.storiesCollection.isReadView;
    BOOL widget = appDelegate.storiesCollection.isWidgetView;
    BOOL social = appDelegate.storiesCollection.isSocialRiverView;
    BOOL saved = appDelegate.storiesCollection.isSavedView;
    
    if (storiesCollection.inSearch) {
        if (storiesCollection.savedSearchQuery == nil) {
            [viewController addTitle:[NBLocalization text:@"Save search"] iconName:@"g_icn_search.png" selectionShouldDismiss:YES handler:^{
                [self saveSearch];
            }];
        } else {
            [viewController addTitle:[NBLocalization text:@"Delete saved search"] iconName:@"g_icn_search.png" selectionShouldDismiss:YES handler:^{
                [self deleteSavedSearch];
            }];
        }
    }
    
    if ((!everything || !appDelegate.storiesCollection.isRiverView) && !infrequent && !saved && !read && !social && !widget && !dashboard) {
        NSString *manageText = appDelegate.storiesCollection.isRiverView ? [NBLocalization text:@"Manage this folder…"] : [NBLocalization text:@"Manage this site…"];
        
        [viewController addTitle:manageText iconName:@"menu_icn_move.png" selectionShouldDismiss:NO handler:^{
            [self manageSite:weakViewController.navigationController manageText:manageText everything:everything];
        }];
    }
    
    if (!appDelegate.storiesCollection.isRiverView && !infrequent && !saved && !read && !social && !widget && !dashboard) {
        if ([(FeedDetailViewController *)self canEditFeedLogin]) {
            [viewController addFeedListTitle:[NBLocalization text:@"Feed login"] systemIconName:@"key.fill" selectionShouldDismiss:YES handler:^{
                [(FeedDetailViewController *)self openFeedLogin];
            }];
        }
        [viewController addTitle:[NBLocalization text:@"Train this site"] iconName:@"menu_icn_train.png" selectionShouldDismiss:YES handler:^{
            [self openTrainSite];
        }];
        
        if ([appDelegate.storiesCollection.activeFeed[@"ng"] integerValue] > 0) {
            NSString *title =  appDelegate.storiesCollection.showHiddenStories ? [NBLocalization text:@"Hide hidden stories"] : [NBLocalization text:@"Show hidden stories"];
            
            [viewController addTitle:title iconName:@"menu_icn_all.png" selectionShouldDismiss:YES handler:^{
                [self toggleHiddenStories];
            }];
        }
        
        // FeedDetailObjCViewController.m: on a team site the team's notifications go first and the person's own item
        // says whose it is (TeamMenuActions.swift). Any other site keeps its one Notifications item.
        NSString *ownNotificationsTitle = [TeamMenuActions addTeamNotificationsTo:viewController
                                                                           feedId:[NSString stringWithFormat:@"%@", [self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"]]
                                                                           folder:self.appDelegate.storiesCollection.activeFolder];
        [viewController addTitle:ownNotificationsTitle iconName:@"dialog-notifications" iconColor:UIColorFromRGB(0xD58B4F) selectionShouldDismiss:YES handler:^{
            [self
             openNotificationsWithFeed:[NSString stringWithFormat:@"%@", [self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"]]];
        }];
        
        [viewController addTitle:[NBLocalization text:@"Statistics"] iconName:@"menu_icn_statistics.png" selectionShouldDismiss:YES handler:^{
            [self
             openStatisticsWithFeed:[NSString stringWithFormat:@"%@", [self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"]]];
        }];
        
        [viewController addTitle:[NBLocalization text:@"Insta-fetch stories"] iconName:@"menu_icn_fetch.png" selectionShouldDismiss:YES handler:^{
            [self instafetchFeed];
        }];

        [viewController addTitle:[NBLocalization text:@"Discover related sites"] iconName:@"discover" iconColor:UIColorFromRGB(0x95968F) selectionShouldDismiss:YES handler:^{
            NSString *feedId = [NSString stringWithFormat:@"%@",
                [self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"]];
            [self.appDelegate openDiscoverFeedsDialogFromSettingsButton:feedId];
        }];
    }

    if (appDelegate.storiesCollection.isRiverView && !everything && !infrequent && !saved && !read && !social && !widget && !dashboard) {
        NSArray *folderFeedIds = appDelegate.storiesCollection.activeFolderFeeds;
        if (folderFeedIds.count > 0) {
            [viewController addTitle:[NBLocalization text:@"Discover related sites"] iconName:@"discover" iconColor:UIColorFromRGB(0x95968F) selectionShouldDismiss:YES handler:^{
                [self.appDelegate openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:folderFeedIds];
            }];
        }
    }

    [viewController startNewSection];

    // Mark story read timing preference (Timeless Reads uses its own independent override)
    if (!dashboard) {
        BOOL isTimeless = [TimelessReadsStore isTimelessFolder:appDelegate.storiesCollection.activeFolder];
        NSArray *titles = @[[NBLocalization text:@"On scroll or selection"], [NBLocalization text:@"Only on selection"], [NBLocalization text:@"After 1 second"], [NBLocalization text:@"After 2 seconds"], [NBLocalization text:@"After 3 seconds"], [NBLocalization text:@"After 5 seconds"], [NBLocalization text:@"After 10 seconds"], [NBLocalization text:@"After 30 seconds"], [NBLocalization text:@"After 60 seconds"], [NBLocalization text:@"Manually"]];
        NSArray *values = @[@"scroll", @"selection", @"after1", @"after2", @"after3", @"after5", @"after10", @"after30", @"after60", @"manually"];
        NSString *prefKey = isTimeless ? @"timeless_mark_read_filter" : @"default_mark_read_filter";
        NSString *defaultVal = isTimeless ? @"selection" : @"scroll";

        [viewController addTitle:[NBLocalization text:@"Mark story read\u2026"] iconName:@"menu_icn_markread.png" iconColor:UIColorFromRGB(0x95968F) submenuTitles:titles values:values overrideSelectedValue:nil defaultValue:defaultVal preferenceKey:prefKey selectionShouldDismiss:NO handler:^(id selectedValue) {
        }];
    }

    if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone) {
        [appDelegate addSplitControlToMenuController:viewController];
    }

    if (dashboard) {
        NSString *preferenceKey = @"dashboard_layout";
        NSArray *titles = @[[NBLocalization text:@"Single"], [NBLocalization text:@"Columns"], [NBLocalization text:@"Rows"]];
        NSArray *values = @[@"single", @"vertical", @"horizontal"];
        
        [viewController addSegmentedControlWithTitles:titles values:values preferenceKey:preferenceKey selectionShouldDismiss:NO handler:^(NSUInteger selectedIndex) {
            [self reload];
        }];
    }
    
    [viewController startNewSection];

    // Layout and display controls moved to Options pill (doOpenOptionsMenu:)

    [viewController addThemeSegmentedControl];

    if (infrequent) {
        NSString *preferenceKey = @"infrequent_stories_per_month";
        NSArray *titles = @[@"5", @"15", @"30", @"60", @"90"];
        NSArray *values = @[@5, @15, @30, @60, @90];

        [viewController addSegmentedControlWithTitles:titles values:values preferenceKey:preferenceKey selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
            [self.appDelegate.feedDetailViewController reloadStories];
            [self.appDelegate.feedDetailViewController flashInfrequentStories];
        }];
    }

    // FeedDetailObjCViewController.m: the gear menu offers the Style screen too (ReaderAppearanceView.swift),
    // so it is found from either of the story list's menus, resolved to List/Magazine/Grid.
    ReaderAppearanceArea activeArea = ReaderAppearance.activeTitlesArea;
    NSString *gearStyleTitle = [NSString stringWithFormat:@"%@ · %@", [NBLocalization text:@"Style"],
                                [ReaderAppearance currentPresetTitleForArea:activeArea]];
    // On iPad the Style popover points at the gear that opened this menu, a bar item in the vertical toolbar.
    UIBarButtonItem *gearItem = [sender isKindOfClass:[UIBarButtonItem class]] ? sender : nil;
    UIView *gearView = [sender isKindOfClass:[UIView class]] ? sender : nil;
    [viewController addFeedListTitle:gearStyleTitle systemIconName:@"slider.horizontal.3" selectionShouldDismiss:YES handler:^{
        ReaderAppearanceArea targetArea = ReaderAppearance.activeTitlesArea;
#if TARGET_OS_MACCATALYST
        // The Mac's gear is a window toolbar item, so the popover points at the same spot this menu did (below).
        if ([sender conformsToProtocol:@protocol(UIPopoverPresentationControllerSourceItem)] &&
            ![sender isKindOfClass:[UIBarButtonItem class]] && ![sender isKindOfClass:[UIView class]]) {
            [ReaderAppearancePresenter presentArea:targetArea fromViewController:self sourceItem:sender];
            return;
        }
        if (gearView.window == nil) {
            UINavigationController *gearNavController = self.navigationController ?: self.appDelegate.storyPagesViewController.navigationController;
            CGRect gearRect = CGRectMake(self.appDelegate.splitViewController.isFeedsListHidden ? 270 : 430, 0, 20, 20);
            [ReaderAppearancePresenter presentArea:targetArea fromViewController:self
                                        sourceView:gearNavController.view sourceRect:gearRect barButtonItem:nil];
            return;
        }
#endif
        BOOL isPhone = self.appDelegate.isPhone;
        UIView *anchorView = gearView.window != nil ? gearView : (gearItem == nil ? self.settingsBarButton.customView : nil);
        [ReaderAppearancePresenter presentArea:targetArea fromViewController:self
                                    sourceView:isPhone ? nil : anchorView barButtonItem:isPhone ? nil : gearItem];
    }];

    UINavigationController *navController = self.navigationController ?: appDelegate.storyPagesViewController.navigationController;

#if TARGET_OS_MACCATALYST
    UIView *sourceView = navController.view;
    CGRect sourceRect = CGRectMake(430, 0, 20, 20);

    if (appDelegate.splitViewController.isFeedsListHidden) {
        sourceRect = CGRectMake(270, 0, 20, 20);
    }

    UINavigationController *menuNavController = [[UINavigationController alloc] initWithRootViewController:viewController];
    menuNavController.navigationBarHidden = YES;
    menuNavController.delegate = viewController;
    if ([sender isKindOfClass:[UIView class]] ||
        ([sender conformsToProtocol:@protocol(UIPopoverPresentationControllerSourceItem)] && ![sender isKindOfClass:[UIBarButtonItem class]])) {
        // FeedDetailObjCViewController.m preserves the actual clicked control instead of estimating its toolbar position.
        [appDelegate showPopoverWithViewController:menuNavController contentSize:CGSizeZero sender:sender];
    } else {
        [appDelegate showPopoverWithViewController:menuNavController contentSize:CGSizeZero sourceView:sourceView sourceRect:sourceRect];
    }
#else
    if ([sender isKindOfClass:[UIView class]] && [(UIView *)sender window]) {
        // FeedDetailObjCViewController.m anchors to the visible button when the compact phone bar hosts it.
        UIView *sourceView = (UIView *)sender;
        [viewController showFromNavigationController:navController barButtonItem:nil sourceView:sourceView sourceRect:sourceView.bounds permittedArrowDirections:UIPopoverArrowDirectionUp];
    } else {
        UIBarButtonItem *item = [sender isKindOfClass:[UIBarButtonItem class]] ? sender :
            ([self usesVerticalStoryToolbar] ? self.verticalSettingsItem : self.settingsBarButton);
        [viewController showFromNavigationController:navController barButtonItem:item];
    }
#endif
}

#pragma mark -
#pragma mark Story Titles Header Pills

- (IBAction)doOpenOptionsMenu:(id)sender {
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:YES completion:nil];
        return;
    }

    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    MenuViewController *viewController = [MenuViewController new];

    BOOL dashboard = self.isDashboard;

    if (!dashboard) {
        if ([RelevanceList offersRelevance:appDelegate.storiesCollection]) {
            // FeedDetailObjCViewController.m offers Relevance beside Newest first and Oldest on a list of the
            // person's own sites; without the plan it explains it and offers Premium Archive (RelevanceViews.swift).
            [viewController addSegmentedControlWithTitles:[RelevanceOrderChoice segmentTitles]
                                              selectIndex:[RelevanceOrderChoice selectedIndex:appDelegate.storiesCollection.activeOrder]
                                   selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
                if ([RelevanceOrderChoice chooseIndex:selectedIndex collection:self.appDelegate.storiesCollection]) {
                    [self reloadStories];
                    [self updateStoryTitlesHeaderPillState];
                }
            }];
            // FeedDetailObjCViewController.m: beside Relevance, while the list shows it, the way to what relevance has
            // learned, as the web's order line links it (RelevanceLearnedView.swift).
            if ([RelevanceLearnedPresenter offeredForCollection:appDelegate.storiesCollection]) {
                [viewController addTitle:[NBLocalization text:@"What relevance has learned"]
                               iconImage:[[UIImage systemImageNamed:@"lightbulb"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate]
                             destructive:NO selectionShouldDismiss:YES handler:^{
                    [RelevanceLearnedPresenter showFromMenu];
                }];
            }
        } else {
        [viewController addSegmentedControlWithTitles:@[@"Newest first", @"Oldest"] selectIndex:[appDelegate.storiesCollection.activeOrder isEqualToString:@"newest"] ? 0 : 1 selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
            if (selectedIndex == 0) {
                [userPreferences setObject:@"newest" forKey:[self.appDelegate.storiesCollection orderKey]];
            } else {
                [userPreferences setObject:@"oldest" forKey:[self.appDelegate.storiesCollection orderKey]];
            }

            [self reloadStories];
            [self updateStoryTitlesHeaderPillState];
        }];
        }

        BOOL infrequent = appDelegate.storiesCollection.isInfrequent || appDelegate.storiesCollection.isTrending;
        BOOL river = [self isRiver];

        if (!dashboard || infrequent || !river) {
            [viewController addSegmentedControlWithTitles:@[@"All stories", @"Unread only"] selectIndex:[appDelegate.storiesCollection.activeReadFilter isEqualToString:@"all"] ? 0 : 1 selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
                self.appDelegate.storiesCollection.readFilterOverride = nil;
                self.appDelegate.storiesCollection.notificationStoryHash = nil;
                self.appDelegate.storiesCollection.notificationStory = nil;
                if (selectedIndex == 0) {
                    [userPreferences setObject:@"all" forKey:self.appDelegate.storiesCollection.readFilterKey];
                } else {
                    [userPreferences setObject:@"unread" forKey:self.appDelegate.storiesCollection.readFilterKey];
                }

                [self reloadStories];
                [self updateStoryTitlesHeaderPillState];
            }];
        }
    }

    [viewController startNewSection];

    // Layout controls (moved from settings menu)
    if (!dashboard) {
        NSString *preferenceKey = self.appDelegate.storiesCollection.storyTitlesPositionKey;
        NSArray *titles;
        NSArray *values;

        if (appDelegate.detailViewController.isPhone && appDelegate.detailViewController.isPhoneOrCompact) {
            titles = @[[NBLocalization text:@"List"], [NBLocalization text:@"Magazine"], [NBLocalization text:@"Grid"]];
            values = @[@"titles_on_left", @"titles_in_magazine", @"titles_in_grid"];
        } else {
            titles = @[@"layout-split.png", @"layout-top2.png", @"layout-full.png", @"layout-list.png", @"layout-magazine.png", @"layout-grid.png"];
            values = @[@"titles_on_left", @"titles_on_top", @"titles_on_bottom", @"titles_in_list", @"titles_in_magazine", @"titles_in_grid"];
        }

        NSString *previousPosition = [userPreferences stringForKey:preferenceKey];
        BOOL compactPhoneLayout = appDelegate.detailViewController.isPhone && appDelegate.detailViewController.isPhoneOrCompact;
        NSString *selectedPosition = appDelegate.detailViewController.isDuoFullscreenReader
            ? @"titles_on_left"
            : self.appDelegate.storiesCollection.activeStoryTitlesPosition;
        [viewController addSegmentedControlWithTitles:titles values:values defaultValue:@"titles_on_left" selectValue:selectedPosition preferenceKey:preferenceKey selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
            if (selectedIndex < values.count) {
                [ReaderAppearance syncLayoutOverrideForActiveFeedPosition:values[selectedIndex]
                                                             compactPhone:compactPhoneLayout
                                                         previousPosition:previousPosition];
                // FeedDetailObjCViewController.m exits Duo Fullscreen when the reader explicitly chooses a non-split layout.
                [self.appDelegate.detailViewController exitDuoFullscreenIfNeededForExplicitPosition:values[selectedIndex]];
            }
            [self.appDelegate.detailViewController updateLayoutWithReload:YES fetchFeeds:NO];
        }];

        if (self.appDelegate.detailViewController.storyTitlesInGrid) {
            NSArray *colValues;
            if (appDelegate.detailViewController.isPhone && appDelegate.detailViewController.isPhoneOrCompact) {
                titles = @[[NBLocalization text:@"Auto"], @"1", @"2"];
                colValues = @[@"auto", @"1", @"2"];
            } else {
                titles = @[[NBLocalization text:@"Auto"], @"1", @"2", @"3", @"4"];
                colValues = @[@"auto", @"1", @"2", @"3", @"4"];
            }

            [viewController addSegmentedControlWithTitles:titles values:colValues defaultValue:@"auto" selectValue:[ReaderAppearance choiceForKey:@"sg_cols"] preferenceKey:@"sg_cols" selectionShouldDismiss:NO handler:^(NSUInteger selectedIndex) {
                if (selectedIndex < colValues.count) {
                    [ReaderAppearance setChoice:colValues[selectedIndex] forKey:@"sg_cols"];
                }
            }];

            NSArray *heightValues = @[@"auto", @"short", @"medium", @"tall"];
            titles = @[[NBLocalization text:@"Auto"], [NBLocalization text:@"Short" context:@"grid height"],
                       [NBLocalization text:@"Medium" context:@"grid height"], [NBLocalization text:@"Tall" context:@"grid height"]];

            [viewController addSegmentedControlWithTitles:titles values:heightValues defaultValue:@"auto" selectValue:[ReaderAppearance choiceForKey:@"sg_height"] preferenceKey:@"sg_height" selectionShouldDismiss:NO handler:^(NSUInteger selectedIndex) {
                if (selectedIndex < heightValues.count) {
                    [ReaderAppearance setChoice:heightValues[selectedIndex] forKey:@"sg_height"];
                }
            }];
        }
    }

    // FeedDetailObjCViewController.m: preview, image, size, spacing and the rest of a row's look are on the Style
    // screen (ReaderAppearanceView.swift). The row names the active view's preset in use.
    ReaderAppearanceArea optionsStyleArea = ReaderAppearance.activeTitlesArea;
    NSString *styleTitle = [NSString stringWithFormat:@"%@ · %@", [NBLocalization text:@"Style"],
                            [ReaderAppearance currentPresetTitleForArea:optionsStyleArea]];
    [viewController addFeedListTitle:styleTitle systemIconName:@"slider.horizontal.3" selectionShouldDismiss:YES handler:^{
        [ReaderAppearancePresenter presentArea:ReaderAppearance.activeTitlesArea fromViewController:self
                                    sourceView:self.appDelegate.isPhone ? nil : self.storyTitlesHeaderBar.optionsPill barButtonItem:nil];
    }];

    [viewController addThemeSegmentedControl];

    UINavigationController *navController = self.navigationController ?: appDelegate.storyPagesViewController.navigationController;

#if TARGET_OS_MACCATALYST
    UIView *pillView = self.storyTitlesHeaderBar.optionsPill;
    UINavigationController *menuNavController = [[UINavigationController alloc] initWithRootViewController:viewController];
    menuNavController.navigationBarHidden = YES;
    menuNavController.delegate = viewController;
    [appDelegate showPopoverWithViewController:menuNavController contentSize:CGSizeZero sourceView:pillView sourceRect:pillView.bounds];
#else
    if ([sender isKindOfClass:[UIBarButtonItem class]]) {
        [viewController showFromNavigationController:navController barButtonItem:sender sourceView:nil sourceRect:CGRectZero permittedArrowDirections:UIPopoverArrowDirectionAny];
        return;
    }
    UIView *pillView = self.storyTitlesHeaderBar.optionsPill;
    [viewController showFromNavigationController:navController barButtonItem:nil sourceView:pillView sourceRect:[self.storyTitlesHeaderBar popoverSourceRectFor:pillView] permittedArrowDirections:self.storyTitlesHeaderBar.usesFloatingBottomBar ? UIPopoverArrowDirectionDown : UIPopoverArrowDirectionUp];
#endif
}

- (IBAction)doOpenDiscoverFromPill:(id)sender {
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:YES completion:nil];
        return;
    }

    UIView *pillView = self.storyTitlesHeaderBar.discoverPill;

    if ([sender isKindOfClass:[UIBarButtonItem class]]) {
        if (storiesCollection.isDailyBriefing) {
            [(FeedDetailViewController *)self openDailyBriefingSettingsFromBarButton:sender];
        } else if (@available(iOS 15.0, *)) {
            DiscoverFeedsViewController *discover = nil;
            if (!storiesCollection.isRiverView && storiesCollection.activeFeed) {
                discover = [[DiscoverFeedsViewController alloc] initWithFeedId:[NSString stringWithFormat:@"%@", storiesCollection.activeFeed[@"id"]]];
            } else if (storiesCollection.activeFolderFeeds.count > 0) {
                NSMutableArray<NSString *> *feedIds = [NSMutableArray array];
                for (id feedId in storiesCollection.activeFolderFeeds) {
                    [feedIds addObject:[NSString stringWithFormat:@"%@", feedId]];
                }
                discover = [[DiscoverFeedsViewController alloc] initWithFeedIds:feedIds];
            }
            if (discover) {
                [appDelegate showPopoverWithViewController:discover contentSize:CGSizeMake(500, 550) barButtonItem:sender];
            }
        }
        return;
    }

    if (storiesCollection.isDailyBriefing) {
        [(FeedDetailViewController *)self openDailyBriefingSettingsFrom:pillView];
        return;
    }

    if (!storiesCollection.isRiverView && storiesCollection.activeFeed) {
        NSString *feedId = [NSString stringWithFormat:@"%@", [storiesCollection.activeFeed objectForKey:@"id"]];
        [appDelegate openDiscoverFeedsDialogFromSettingsButton:feedId sourceView:pillView];
    } else if (storiesCollection.isRiverView) {
        NSArray *folderFeedIds = storiesCollection.activeFolderFeeds;
        if (folderFeedIds.count > 0) {
            [appDelegate openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:folderFeedIds sourceView:pillView];
        }
    }
}

- (IBAction)doActivateSearch:(id)sender {
    if (self.storyTitlesHeaderBar.isSearchActive) {
        [self deactivateSearch];
    } else {
        [self.storyTitlesHeaderBar setSearchActive:YES];
        [self.searchField becomeFirstResponder];
    }
}

- (IBAction)doDeactivateSearch:(id)sender {
    [self deactivateSearch];
}

- (void)deactivateSearch {
    [self.storyTitlesHeaderBar setSearchActive:NO];
    [self.searchField resignFirstResponder];
}

- (void)updateStoryTitlesHeaderPillState {
    [self.storyTitlesHeaderBar setDailyBriefingMode:storiesCollection.isDailyBriefing];

    // Update options pill text
    NSString *order = storiesCollection.activeOrder ?: @"newest";
    NSString *readFilter = storiesCollection.activeReadFilter ?: @"all";
    [self.storyTitlesHeaderBar updateOptionsPillWithOrder:order readFilter:readFilter];

    // Update discover pill visibility
    BOOL isEverything = storiesCollection.isEverything && storiesCollection.isRiverView;
    BOOL isSocial = storiesCollection.isSocialRiverView || storiesCollection.isSocialView;
    BOOL isSaved = storiesCollection.isSavedView;
    BOOL isRead = storiesCollection.isReadView;
    BOOL isWidget = storiesCollection.isWidgetView;
    BOOL isInfrequent = storiesCollection.isInfrequent || storiesCollection.isTrending;
    [self.storyTitlesHeaderBar updateDiscoverVisibilityWithIsRiver:storiesCollection.isRiverView isEverything:isEverything isSocial:isSocial isSaved:isSaved isRead:isRead isWidget:isWidget isInfrequent:isInfrequent];
    if (storiesCollection.isDailyBriefing) {
        self.storyTitlesHeaderBar.discoverPill.hidden = NO;
    }

    // Build mark-read menu with timing submenu
    NSString *collectionTitle;
    if (storiesCollection.isDailyBriefing) {
        collectionTitle = @"daily briefing";
    } else if (storiesCollection.isTrending) {
        collectionTitle = @"this list";
    } else if (storiesCollection.isRiverView) {
        collectionTitle = [storiesCollection.activeFolder isEqualToString:@"everything"] ? @"everything" : @"entire folder";
    } else {
        collectionTitle = @"this site";
    }
    [self updateMarkReadPillMenu:collectionTitle];

    // Update discover pill favicons
    if (storiesCollection.isDailyBriefing) {
        [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:@[]];
    } else if (storiesCollection.activeFeed) {
        NSArray *similarFeeds = storiesCollection.activeFeed[@"similar_feeds"];
        if ([similarFeeds isKindOfClass:[NSArray class]] && similarFeeds.count > 0) {
            NSArray *feedIds = [similarFeeds subarrayWithRange:NSMakeRange(0, MIN(similarFeeds.count, 5))];
            [self loadDiscoverFavicons:feedIds];
        } else {
            [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:@[]];
        }
    } else {
        [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:@[]];
    }
}

- (void)loadDiscoverFavicons:(NSArray *)feedIds {
    // Check which favicons are already cached vs need fetching
    NSMutableArray *cachedFavicons = [NSMutableArray array];
    NSMutableArray *missingFeedIds = [NSMutableArray array];

    for (id feedId in feedIds) {
        NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
        UIImage *cached = [appDelegate.cachedFavicons objectForKey:feedIdStr];
        if (cached) {
            [cachedFavicons addObject:cached];
        } else {
            [missingFeedIds addObject:feedIdStr];
        }
    }

    // If all cached, update immediately
    if (missingFeedIds.count == 0) {
        [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:cachedFavicons];
        return;
    }

    // Show what we have so far (may be empty)
    [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:cachedFavicons];

    // Fetch missing favicons from server
    NSString *feedIdsQuery = [NSString stringWithFormat:@"?feed_ids=%@",
                              [missingFeedIds componentsJoinedByString:@"&feed_ids="]];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/favicons%@",
                           self.appDelegate.url, feedIdsQuery];

    [appDelegate GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0), ^{
            for (NSString *feedIdStr in missingFeedIds) {
                NSString *faviconData = responseObject[feedIdStr];
                if (faviconData && (id)faviconData != [NSNull null] && faviconData.length > 0) {
                    NSData *imageData = [[NSData alloc] initWithBase64EncodedString:faviconData options:NSDataBase64DecodingIgnoreUnknownCharacters];
                    UIImage *faviconImage = [UIImage imageWithData:imageData];
                    if (faviconImage) {
                        [self.appDelegate saveFavicon:faviconImage feedId:feedIdStr];
                    }
                }
            }

            dispatch_async(dispatch_get_main_queue(), ^{
                // Rebuild favicons from cache now that they're saved
                NSMutableArray *updatedFavicons = [NSMutableArray array];
                for (id feedId in feedIds) {
                    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
                    UIImage *favicon = [self.appDelegate.cachedFavicons objectForKey:feedIdStr];
                    if (favicon) {
                        [updatedFavicons addObject:favicon];
                    }
                }
                [self.storyTitlesHeaderBar updateDiscoverPillWithFavicons:updatedFavicons];
            });
        });
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        // Silently fail — keep showing whatever cached favicons we have
    }];
}

- (void)updateMarkReadPillMenu:(NSString *)collectionTitle {
    NSInteger visibleUnreadCount = storiesCollection.visibleUnreadCount;
    NSInteger totalUnreadCount = [self.appDelegate unreadCount];
    BOOL showVisible = visibleUnreadCount > 0 && visibleUnreadCount < totalUnreadCount;

    [self.storyTitlesHeaderBar updateMarkReadMenuFullWithTitle:collectionTitle showVisibleOption:showVisible visibleCount:visibleUnreadCount];
    [self updateVerticalStoryToolbarState];
}

- (NSString *)feedIdForSearch {
    if (storiesCollection.isSavedView) {
        if (storiesCollection.isHighlightsView) {
            return @"starred-highlights";
        } else if (storiesCollection.activeSavedStoryTag.length > 0) {
            return [NSString stringWithFormat:@"starred:%@", storiesCollection.activeSavedStoryTag];
        } else {
            return @"starred";
        }
    } else if (storiesCollection.activeFeed != nil) {
        return [NSString stringWithFormat:@"feed:%@", [storiesCollection.activeFeed objectForKey:@"id"]];
    } else if ([storiesCollection.activeFolder isEqualToString:@"everything"]) {
        return @"river:";
    } else if ([TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        return storiesCollection.activeFolder;
    } else if ([storiesCollection.activeFolder hasPrefix:@"trending:"]) {
        return storiesCollection.activeFolder;
    } else {
        return [NSString stringWithFormat:@"river:%@", storiesCollection.activeFolder];
    }
}

- (void)showLoadingToastWithTitle:(NSString *)title {
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    // FeedDetailObjCViewController.m renders management operations in the unified 6F Top Band-Strip card.
    [ReaderToastCardView showInView:self.view
                              title:title ?: @""
                           subtitle:nil
                              style:ReaderToastStyleLoading
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:0
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)saveSearch {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Saving search..."]];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/save_search",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[self feedIdForSearch] forKey:@"feed_id"];
    [params setObject:storiesCollection.searchQuery forKey:@"query"];
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        self.storiesCollection.savedSearchQuery = self.storiesCollection.searchQuery;
        [self.appDelegate reloadFeedsView:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)deleteSavedSearch {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Deleting saved search..."]];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/delete_search",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[self feedIdForSearch] forKey:@"feed_id"];
    [params setObject:storiesCollection.searchQuery forKey:@"query"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        self.storiesCollection.savedSearchQuery = nil;
        [self.appDelegate reloadFeedsView:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)manageSite:(UINavigationController *)menuNavigationController manageText:(NSString *)manageText everything:(BOOL)everything {
    MenuViewController *viewController = [MenuViewController new];
    __weak MenuViewController *weakViewController = viewController;
    viewController.title = manageText;
    
    // FeedDetailObjCViewController.m gives a team folder or team site the team's own items, the ones its feed list
    // menu has (TeamMenuActions.swift). A folder or site of the person's own keeps the items below.
    NSString *teamFeedId = appDelegate.storiesCollection.isRiverView ? nil :
        [NSString stringWithFormat:@"%@", [storiesCollection.activeFeed objectForKey:@"id"]];
    if ([TeamMenuActions addManageItemsTo:viewController feedId:teamFeedId folder:storiesCollection.activeFolder]) {
        [menuNavigationController showViewController:viewController sender:self];
        return;
    }
    
    if (!everything || !appDelegate.storiesCollection.isRiverView) {
        NSString *deleteText = appDelegate.storiesCollection.isRiverView ?
                               [NBLocalization text:@"Delete this entire folder"] :
                               [NBLocalization text:@"Delete this site"];
        
        [viewController addTitle:deleteText iconName:@"menu_icn_delete.png" selectionShouldDismiss:NO handler:^{
            [self confirmDeleteSite:weakViewController.navigationController];
        }];
        
        [viewController addTitle:[NBLocalization text:@"Move to another folder"] iconName:@"menu_icn_move.png" selectionShouldDismiss:NO handler:^{
            [self openMoveView:weakViewController.navigationController];
        }];
    }
    
    NSString *renameText = appDelegate.storiesCollection.isRiverView ? [NBLocalization text:@"Rename this folder"] : [NBLocalization text:@"Rename this site"];
    
    [viewController addTitle:renameText iconName:@"menu_icn_rename.png" selectionShouldDismiss:YES handler:^{
        [self openRenameSite];
    }];
    
    // FeedDetailObjCViewController.m offers an account on no team the way to the team plans on a folder of its own
    // (TeamCallouts.swift).
    if (appDelegate.storiesCollection.isRiverView &&
        [TeamCallouts showsInManageMenuForFolder:storiesCollection.activeFolder app:appDelegate]) {
        [viewController addTitle:TeamCallouts.folderTitle iconImage:TeamCallouts.menuImage destructive:NO
                selectionShouldDismiss:YES handler:^{
            [TeamCallouts openTeamPlans:self.appDelegate];
        }];
    }

    if (!appDelegate.storiesCollection.isRiverView) {
        BOOL isMuted = ![[storiesCollection.activeFeed objectForKey:@"active"] boolValue];
        if (isMuted) {
            [viewController addTitle:[NBLocalization text:@"Unmute this site"] iconName:@"menu_icn_mute.png" selectionShouldDismiss:YES handler:^{
                [self unmuteSite];
            }];
        } else {
            [viewController addTitle:[NBLocalization text:@"Mute this site"] iconName:@"menu_icn_mute.png" selectionShouldDismiss:NO handler:^{
                [self confirmMuteSite:weakViewController.navigationController];
            }];
        }
    }
    
    [menuNavigationController showViewController:viewController sender:self];
}

- (void)confirmDeleteSite:(UINavigationController *)menuNavigationController {
    MenuViewController *viewController = [MenuViewController new];
    viewController.title = [NBLocalization text:@"Positive?"];
    NSString *title = storiesCollection.isRiverView ? [NBLocalization text:@"Delete Folder"] : [NBLocalization text:@"Delete Site"];
    
    [viewController addTitle:title iconName:@"menu_icn_delete.png" destructive:YES selectionShouldDismiss:YES handler:^{
        if (self.storiesCollection.isRiverView) {
            [self deleteFolder];
        } else {
            [self deleteSite];
        }
    }];
    
    [menuNavigationController showViewController:viewController sender:self];
}

- (void)confirmMuteSite:(UINavigationController *)menuNavigationController {
    MenuViewController *viewController = [MenuViewController new];
    viewController.title = [NBLocalization text:@"Positive?"];
    
    [viewController addTitle:[NBLocalization text:@"Mute Site"] iconName:@"menu_icn_mute.png" selectionShouldDismiss:YES handler:^{
        [self muteSite];
    }];
    
    [menuNavigationController showViewController:viewController sender:self];
}

- (void)renameTo:(NSString *)newTitle {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Renaming..."]];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/rename_feed", self.appDelegate.url];
    if (storiesCollection.isRiverView) {
        urlString = [NSString stringWithFormat:@"%@/reader/rename_folder", self.appDelegate.url];
    }
    
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    if (storiesCollection.isRiverView) {
        [params setObject:[appDelegate extractFolderName:storiesCollection.activeFolder] forKey:@"folder_name"];
        [params setObject:[appDelegate extractFolderName:[appDelegate extractParentFolderName:storiesCollection.activeFolder]] forKey:@"in_folder"];
        [params setObject:newTitle forKey:@"new_folder_name"];
    } else {
        [params setObject:[storiesCollection.activeFeed objectForKey:@"id"] forKey:@"feed_id"];
        [params setObject:newTitle forKey:@"feed_title"];
    }
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        if (self.storiesCollection.isRiverView) {
            [self.appDelegate renameFolder:newTitle];
        } else {
            [self.appDelegate renameFeed:newTitle];
        }
        [self.view setNeedsDisplay];
        [self.appDelegate updateFeedDetailTitleView];
        [self.navigationController.view setNeedsDisplay];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)deleteSite {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Deleting..."]];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/delete_feed",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[storiesCollection.activeFeed objectForKey:@"id"] forKey:@"feed_id"];
    [params setObject:[appDelegate extractFolderName:storiesCollection.activeFolder] forKey:@"in_folder"];
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        [self.appDelegate showColumn:UISplitViewControllerColumnPrimary debugInfo:@"deleteSite" animated:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)deleteFolder {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Deleting..."]];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/delete_folder",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[appDelegate extractFolderName:storiesCollection.activeFolder]
               forKey:@"folder_to_delete"];
    [params setObject:[appDelegate extractFolderName:[appDelegate
                                                      extractParentFolderName:storiesCollection.activeFolder]]
               forKey:@"in_folder"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        [self.appDelegate showColumn:UISplitViewControllerColumnPrimary debugInfo:@"deleteFolder" animated:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (IBAction)muteSite {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Muting..."]];

    NSString *feedId = [NSString stringWithFormat:@"%@", storiesCollection.activeFeed[@"id"]];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/set_feed_mute", self.appDelegate.url];

    [params setObject:feedId forKey:@"feed_id"];
    [params setObject:@"true" forKey:@"mute"];
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        [self.appDelegate showColumn:UISplitViewControllerColumnPrimary debugInfo:@"muteSite" animated:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (IBAction)unmuteSite {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Unmuting..."]];

    NSString *feedId = [NSString stringWithFormat:@"%@", storiesCollection.activeFeed[@"id"]];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/set_feed_mute", self.appDelegate.url];

    [params setObject:feedId forKey:@"feed_id"];
    [params setObject:@"false" forKey:@"mute"];
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)performNewFolder {
    NSString *title = [NBLocalization text:@"Move to New Folder"];
    NSString *subtitle = [NBLocalization text:@"Enter the name of the new folder."];
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:subtitle preferredStyle:UIAlertControllerStyleAlert];
    [alert setModalPresentationStyle:UIModalPresentationPopover];
    UIAlertAction *move = [UIAlertAction actionWithTitle:[NBLocalization text:@"Move"] style:UIAlertActionStyleDefault handler:^(UIAlertAction * _Nonnull action) {
        NSString *name = alert.textFields.firstObject.text;
        [self addNewFolderWithName:name];
    }];
    UIAlertAction *cancel = [UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"] style:UIAlertActionStyleCancel handler:^(UIAlertAction * _Nonnull action) {
        
    }];
    [alert addTextFieldWithConfigurationHandler:^(UITextField * _Nonnull textField) {
        textField.autocapitalizationType = UITextAutocapitalizationTypeWords;
    }];
    [alert addAction:move];
    [alert addAction:cancel];
    
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:NO completion:^{
            [self presentViewController:alert animated:YES completion:nil];
        }];
    } else {
        [self presentViewController:alert animated:YES completion:nil];
    }
}

- (void)addNewFolderWithName:(NSString *)folderName {
    [self showLoadingToastWithTitle:[NBLocalization text:@"Adding folder..."]];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/add_folder", self.appDelegate.url];
    [params setObject:folderName forKey:@"folder"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [ReaderToastCardView hideInView:self.view animated:YES];
        
        int code = [[responseObject valueForKey:@"code"] intValue];
        if (code != -1) {
            [self performMoveToFolder:folderName];
        }
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)performMoveToFolder:(id)toFolder {
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *urlString;
    
    if (self.appDelegate.storiesCollection.isRiverView) {
        [self showLoadingToastWithTitle:[NBLocalization text:@"Moving folder..."]];
        urlString = [NSString stringWithFormat:@"%@/reader/move_folder_to_folder", self.appDelegate.url];
        NSString *activeFolder = self.appDelegate.storiesCollection.activeFolder;
        NSString *parentFolderName = [self.appDelegate extractParentFolderName:activeFolder];
        NSString *fromFolder = [self.appDelegate extractFolderName:parentFolderName];
        NSString *toFolderIdentifier = [self.appDelegate extractFolderName:toFolder];
        NSString *folderName = [self.appDelegate extractFolderName:activeFolder];
        [params setObject:fromFolder forKey:@"in_folder"];
        [params setObject:toFolderIdentifier forKey:@"to_folder"];
        [params setObject:folderName forKey:@"folder_name"];
    } else {
        [self showLoadingToastWithTitle:[NBLocalization text:@"Moving site..."]];
        urlString = [NSString stringWithFormat:@"%@/reader/move_feed_to_folder", self.appDelegate.url];
        NSString *fromFolder = [self.appDelegate extractFolderName:self.appDelegate.storiesCollection.activeFolder];
        NSString *toFolderIdentifier = [self.appDelegate extractFolderName:toFolder];
        NSString *feedIdentifier = [self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"];
        [params setObject:fromFolder forKey:@"in_folder"];
        [params setObject:toFolderIdentifier forKey:@"to_folder"];
        [params setObject:feedIdentifier forKey:@"feed_id"];
    }
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [ReaderToastCardView hideInView:self.view animated:YES];
        
        int code = [[responseObject valueForKey:@"code"] intValue];
        if (code != -1) {
            self.appDelegate.storiesCollection.activeFolder = toFolder;
            [self.appDelegate reloadFeedsView:NO];
        }
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)openMoveView:(UINavigationController *)menuNavigationController {
    MenuViewController *viewController = [MenuViewController new];
    viewController.title = [NBLocalization text:@"Move To"];
    
    __weak __typeof(&*self)weakSelf = self;
    
    [viewController addTitle:[NBLocalization text:@"New Folder"] iconName:@"add_tag.png" selectionShouldDismiss:YES handler:^{
        [weakSelf performNewFolder];
    }];
    
    for (NSString *folder in self.appDelegate.dictFoldersArray) {
        NSString *title = folder;
        NSString *iconName = @"menu_icn_move.png";
        
        if (![title hasPrefix:@"river_"] && ![title hasSuffix:@"_stories"] && ![title hasPrefix:@"saved_"]) {
            // FeedDetailObjCViewController.m: the team's folders are changed through the team's menus, so a folder
            // or site of the person's own moves only between their own folders.
            if ([TeamFeedList.shared isTeamFolder:folder]) {
                continue;
            }
            if ([title isEqualToString:@"everything"]) {
                title = [NBLocalization text:@"Top Level"];
                iconName = @"menu_icn_all.png";
            } else if ([title isEqualToString:@"dashboard"] || [title isEqualToString:@"infrequent"] ||
                       [title isEqualToString:@"discover_sites"] || [title isEqualToString:@"daily_briefing"]) {
                continue;
            } else {
                NSArray *components = [title componentsSeparatedByString:@" ▸ "];
                title = components.lastObject;
                for (NSUInteger idx = 0; idx < components.count; idx++) {
                    title = [@"\t\t" stringByAppendingString:title];
                }
            }
            
            [viewController addTitle:title iconName:iconName selectionShouldDismiss:YES handler:^{
                [weakSelf performMoveToFolder:folder];
            }];
        }
    }
    
    [menuNavigationController showViewController:viewController sender:self];
}

- (IBAction)openTrainSite {
    [appDelegate openTrainSite];
}

- (void)toggleHiddenStories {
    appDelegate.storiesCollection.showHiddenStories = !appDelegate.storiesCollection.showHiddenStories;
    [appDelegate.storiesCollection calculateStoryLocations];
    [self reload];
}

- (IBAction)openNotifications:(id)sender {
    NSString *feedIdStr = storiesCollection.activeFeedIdStr;
    
    [appDelegate openNotificationsWithFeed:feedIdStr];
}

- (void)openNotificationsWithFeed:(NSString *)feedId {
    [appDelegate openNotificationsWithFeed:feedId];
}

- (IBAction)openStatistics:(id)sender {
    NSString *feedIdStr = storiesCollection.activeFeedIdStr;
    
    [appDelegate openStatisticsWithFeed:feedIdStr sender:settingsBarButton];
}

- (void)openStatisticsWithFeed:(NSString *)feedId {
    [appDelegate openStatisticsWithFeed:feedId sender:settingsBarButton];
}

- (IBAction)openRenameSite {
    NSString *title = [NSString stringWithFormat:[NBLocalization text:@"Rename \"%@\""], appDelegate.storiesCollection.isRiverView ?
                       [appDelegate extractFolderName:appDelegate.storiesCollection.activeFolder] : [appDelegate.storiesCollection.activeFeed objectForKey:@"feed_title"]];
    NSString *subtitle = (appDelegate.storiesCollection.isRiverView ?
                          nil : [appDelegate.storiesCollection.activeFeed objectForKey:@"feed_address"]);
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:subtitle preferredStyle:UIAlertControllerStyleAlert];
    [alert setModalPresentationStyle:UIModalPresentationPopover];
    UIAlertAction *rename = [UIAlertAction actionWithTitle:[NBLocalization text:@"Rename"] style:UIAlertActionStyleDefault handler:^(UIAlertAction * _Nonnull action) {
        NSString *newTitle = alert.textFields[0].text;
        [self renameTo:newTitle];
    }];
    UIAlertAction *cancel = [UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"] style:UIAlertActionStyleCancel handler:^(UIAlertAction * _Nonnull action) {
        
    }];
    [alert addTextFieldWithConfigurationHandler:^(UITextField * _Nonnull textField) {
        textField.text = self.appDelegate.storiesCollection.isRiverView ?
        [self.appDelegate extractFolderName:self.appDelegate.storiesCollection.activeFolder] :
        [self.appDelegate.storiesCollection.activeFeed objectForKey:@"feed_title"];
    }];
    [alert addAction:rename];
    [alert addAction:cancel];
    
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:NO completion:^{
            [self presentViewController:alert animated:YES completion:nil];
        }];
    } else {
        [self presentViewController:alert animated:YES completion:nil];
    }
}

- (void)showUserProfile {
    appDelegate.activeUserProfileId = [NSString stringWithFormat:@"%@",
                                       [storiesCollection.activeFeed objectForKey:@"user_id"]];
    appDelegate.activeUserProfileName = [NSString stringWithFormat:@"%@",
                                         [storiesCollection.activeFeed objectForKey:@"username"]];
    [appDelegate showUserProfileModal:titleImageBarButton];
}

- (void)changeActiveFeedDetailRow {
    if (!self.isLegacyTable) {
        [self reload];
        return;
    }
    
    [self changeFeedDetailRowAtLocation:[storiesCollection locationOfActiveStory]];
}

- (void)changeFeedDetailRowAtLocation:(NSInteger)rowIndex {
    [self revealFeedDetailRowAtIndexPath:[self selectFeedDetailRowAtLocation:rowIndex]];
}

// FeedDetailObjCViewController.m selects the title at rowIndex and returns the row to scroll to the top when that
// title isn't completely visible, or nil. prepareStorySelectionAtLocation: starts that scroll after its read work.
- (NSIndexPath *)selectFeedDetailRowAtLocation:(NSInteger)rowIndex {
    NSInteger offset = 1;
    NSIndexPath *indexPath = [self indexPathForStoryLocation:rowIndex];
    if (!indexPath) {
        return nil;
    }

    if ([[self.storyTitlesTable visibleCells] count] <= 4) {
        offset = 0;
    }
    if (offset > indexPath.row) offset = indexPath.row;

    NSIndexPath *offsetIndexPath = [NSIndexPath indexPathForRow:(indexPath.row - offset) inSection:0];
    NSIndexPath *oldIndexPath = storyTitlesTable.indexPathForSelectedRow;
    
    if (indexPath.row >= [self.storyTitlesTable numberOfRowsInSection:0]) {
        NSLog(@"⚠️ Tried to access row %@ when there are only %@ currently", @(indexPath.row), @([self.storyTitlesTable numberOfRowsInSection:0]));  // log
        return nil;
    }
    
    if (![indexPath isEqual:oldIndexPath]) {
        [self tableView:storyTitlesTable deselectRowAtIndexPath:oldIndexPath animated:YES];
        [self tableView:storyTitlesTable selectRowAtIndexPath:indexPath animated:YES];
    }
    
    // check to see if the cell is completely visible
    CGRect cellRect = [storyTitlesTable rectForRowAtIndexPath:indexPath];
    
    cellRect = [storyTitlesTable convertRect:cellRect toView:storyTitlesTable.superview];
    
    BOOL completelyVisible = CGRectContainsRect(storyTitlesTable.frame, cellRect);
    if (!completelyVisible && ![indexPath isEqual:oldIndexPath] && [storyTitlesTable numberOfRowsInSection:0] > 0) {
        return offsetIndexPath;
    }
    return nil;
}

- (void)revealFeedDetailRowAtIndexPath:(NSIndexPath *)indexPath {
    // FeedDetailObjCViewController.m skips a reveal whose row went away while the caller worked.
    if (!indexPath || indexPath.section >= storyTitlesTable.numberOfSections ||
        indexPath.row >= [storyTitlesTable numberOfRowsInSection:indexPath.section]) return;
    [storyTitlesTable scrollToRowAtIndexPath:indexPath
                            atScrollPosition:UITableViewScrollPositionTop
                                    animated:YES];
}

- (void)updateTheme {
    [super updateTheme];

    BOOL navigationThemeChanged = ![self.navigationTheme isEqualToString:ThemeManager.shared.effectiveTheme];
    self.navigationTheme = ThemeManager.shared.effectiveTheme;

    [self applyToolbarButtonTint];
    
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);    UINavigationBarAppearance *appearance = [[UINavigationBarAppearance alloc] initWithIdiom:[[UIDevice currentDevice] userInterfaceIdiom]];
    appearance.backgroundColor = [UINavigationBar appearance].barTintColor;
    appearance.titleTextAttributes = [UINavigationBar appearance].titleTextAttributes;
    if (@available(iOS 13.0, *)) {
        UIBarButtonItemAppearance *buttonAppearance = [[UIBarButtonItemAppearance alloc] init];
        NSDictionary *textAttributes = @{NSForegroundColorAttributeName: toolbarButtonTint};
        [buttonAppearance.normal setTitleTextAttributes:textAttributes];
        [buttonAppearance.highlighted setTitleTextAttributes:textAttributes];
        [buttonAppearance.disabled setTitleTextAttributes:textAttributes];
        appearance.buttonAppearance = buttonAppearance;
        appearance.backButtonAppearance = buttonAppearance;
        appearance.doneButtonAppearance = buttonAppearance;
        if (self.isPhoneOrCompact) {
            // FeedDetailObjCViewController.m sets per-item appearances so UIKit cross-fades cleanly with StoryPages on interactive swipe-back.
            self.navigationItem.standardAppearance = appearance;
            self.navigationItem.scrollEdgeAppearance = appearance;
            self.navigationItem.compactAppearance = appearance;
            if (@available(iOS 15.0, *)) {
                self.navigationItem.compactScrollEdgeAppearance = appearance;
            }
        }
    }
    
    UINavigationBar *bar = self.navigationController.navigationBar;
    UINavigationBarAppearance *current = bar.standardAppearance;
    BOOL sameBackground = current.backgroundColor == appearance.backgroundColor || [current.backgroundColor isEqual:appearance.backgroundColor];
    BOOL sameTitle = current.titleTextAttributes == appearance.titleTextAttributes || [current.titleTextAttributes isEqualToDictionary:appearance.titleTextAttributes];
    BOOL sameButtons = [current.backButtonAppearance.normal.titleTextAttributes isEqualToDictionary:appearance.backButtonAppearance.normal.titleTextAttributes];
    id<UIViewControllerTransitionCoordinator> transition = self.transitionCoordinator ?: self.navigationController.transitionCoordinator;
    UIViewController *fromVC = [transition viewControllerForKey:UITransitionContextFromViewControllerKey];
    BOOL deferSharedBarUpdate = transition != nil && self.isPhoneOrCompact &&
        (fromVC == appDelegate.storyPagesViewController || transition.initiallyInteractive);
    if (navigationThemeChanged || !sameBackground || !sameTitle || !sameButtons) {
        void (^applySharedBar)(UINavigationBar *) = ^(UINavigationBar *targetBar) {
            // FeedDetailObjCViewController.m keeps repeated theme/layout updates from restarting UIKit's back-button fade.
            [UIView performWithoutAnimation:^{
                targetBar.scrollEdgeAppearance = appearance;
                targetBar.standardAppearance = appearance;
                targetBar.compactAppearance = appearance;
                if (@available(iOS 15.0, *)) {
                    targetBar.compactScrollEdgeAppearance = appearance;
                }
                targetBar.tintColor = toolbarButtonTint;
                targetBar.barTintColor = [UINavigationBar appearance].barTintColor;
                targetBar.barStyle = ThemeManager.shared.isDarkTheme ? UIBarStyleBlack : UIBarStyleDefault;
            }];
        };
        if (deferSharedBarUpdate) {
            // FeedDetailObjCViewController.m defers overwriting the shared navigationBar while popping from StoryPages
            // so an opaque slab never snaps over StoryPages's header at frame 1 of interactive swipe-back.
            __weak typeof(self) weakSelf = self;
            [transition animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
                __strong typeof(weakSelf) strongSelf = weakSelf;
                if (!strongSelf || context.isCancelled || strongSelf.navigationController.topViewController != strongSelf) {
                    return;
                }
                applySharedBar(strongSelf.navigationController.navigationBar);
            }];
        } else {
            applySharedBar(bar);
        }
    }
    self.navigationController.toolbar.barTintColor = [UINavigationBar appearance].barTintColor;
    
    if (self.isPhoneOrCompact && (navigationThemeChanged || !self.navigationItem.titleView)) {
        self.navigationItem.titleView = [appDelegate makeFeedTitle:storiesCollection.activeFeed];
    }
    // FeedDetailObjCViewController.m applies the owned fullscreen rendering to a fresh themed title immediately.
    if ([self.navigationController isKindOfClass:CompactPhoneNavigationController.class]) {
        [(CompactPhoneNavigationController *)self.navigationController updateFullscreenTitleRendering];
    }
    
#if !TARGET_OS_MACCATALYST
    self.refreshControl.tintColor = UIColorFromLightDarkRGB(0x0, 0xffffff);
    self.refreshControl.backgroundColor = UIColorFromRGB(0xE3E6E0);
#endif
    
    // Search field theming
    self.searchField.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x444444, 0x333333);
    self.searchField.textColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    UIImageView *searchIcon = [(self.searchField.leftView ?: self.searchField.rightView) viewWithTag:101];
    searchIcon.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0x8F918B, 0x8F918B);

    // Story titles header pill bar (includes search container)
    [self.storyTitlesHeaderBar updateTheme];
    // FeedDetailObjCViewController.m recolors NewStoriesPill.swift's pill, which only the Swift story list shows.
    if ([self isKindOfClass:[FeedDetailViewController class]]) {
        [(FeedDetailViewController *)self updateNewStoriesPillTheme];
    }
    [self.bottomNextFeedControl updateTheme];

    if (navigationThemeChanged || !self.appDelegate.detailViewController.navigationItem.titleView) {
        self.appDelegate.detailViewController.navigationItem.titleView = [appDelegate makeFeedTitle:storiesCollection.activeFeed];
    }

    if ([ThemeManager themeManager].isDarkTheme) {
        self.storyTitlesTable.indicatorStyle = UIScrollViewIndicatorStyleWhite;
        self.searchField.keyboardAppearance = UIKeyboardAppearanceDark;
    } else {
        self.storyTitlesTable.indicatorStyle = UIScrollViewIndicatorStyleBlack;
        self.searchField.keyboardAppearance = UIKeyboardAppearanceDefault;
    }
    
    self.view.backgroundColor = ThemeManager.shared.storyListBackgroundColor;
    [self applyStoryRowLayoutToTable];
    if (@available(iOS 13.0, *)) {
        self.storyTitlesTable.overrideUserInterfaceStyle = ThemeManager.shared.isDarkTheme ? UIUserInterfaceStyleDark : UIUserInterfaceStyleLight;
    }

    [self reload];
}

- (void)applyToolbarButtonTint {
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);
    
    self.feedsBarButton.tintColor = toolbarButtonTint;
    if (self.sidebarBarButton) {
        self.sidebarBarButton.tintColor = toolbarButtonTint;
    }
    if (self.storiesSidebarBarButton) {
        self.storiesSidebarBarButton.tintColor = toolbarButtonTint;
    }
    self.settingsBarButton.tintColor = toolbarButtonTint;
    self.feedMarkReadButton.tintColor = toolbarButtonTint;
    UIButton *settingsButton = (UIButton *)self.settingsBarButton.customView;
    if ([settingsButton isKindOfClass:[UIButton class]]) {
        settingsButton.tintColor = toolbarButtonTint;
    }
    self.styleBarButton.tintColor = toolbarButtonTint;
    self.styleBarButton.customView.tintColor = toolbarButtonTint;
    UIButton *markReadButton = (UIButton *)self.feedMarkReadButton.customView;
    if ([markReadButton isKindOfClass:[UIButton class]]) {
        markReadButton.tintColor = toolbarButtonTint;
    }
    self.navigationController.navigationBar.tintColor = toolbarButtonTint;
    self.navigationController.toolbar.tintColor = toolbarButtonTint;
}

//- (BOOL)canPerformAction:(SEL)action withSender:(id)sender {
//    NSLog(@"canPerformAction: %@ withSender: %@", NSStringFromSelector(action), sender);  // log
//    
//    if (action == @selector(deleteSite:)) {
//        return NO;
//    }
//
//    return YES;
//}

#pragma mark -
#pragma mark Story Actions - save

- (void)finishMarkAsSaved:(NSDictionary *)params {
    
}

- (void)failedMarkAsSaved:(NSDictionary *)params {
    [self informError:@"Failed to save story"];
    
    [self reload];
}

- (void)finishMarkAsUnsaved:(NSDictionary *)params {
    
}

- (void)failedMarkAsUnsaved:(NSDictionary *)params {
    [self informError:@"Failed to unsave story"];
    
    [self reload];
}

- (void)failedMarkAsUnread:(NSDictionary *)params {
    [self informError:@"Failed to unread story"];
    
    [self reload];
}

#pragma mark -
#pragma mark instafetchFeed

// called when the user taps refresh button

- (IBAction)instafetchFeed {
    [self resetStoryImageSources];
    NSString *urlString = [NSString
                           stringWithFormat:@"%@/reader/refresh_feed/%@",
                           self.appDelegate.url,
                           [storiesCollection.activeFeed objectForKey:@"id"]];
    [appDelegate GET:urlString parameters:nil success:^(NSURLSessionTask *task, id responseObject) {
        [self renderStories:[responseObject objectForKey:@"stories"]];
        [self finishRefresh];
    } failure:^(NSURLSessionTask *operation, NSError *error) {
        NSLog(@"Fail: %@", error);
        [self informError:[operation error]];
        [self fetchFeedDetail:1 withCallback:nil];
        [self finishRefresh];
    }];
    
    [storiesCollection setStories:nil];
    storiesCollection.feedPage = 1;
    self.pageFetching = YES;
    [self reload];
    
    if (self.isLegacyTable) {
        [storyTitlesTable scrollRectToVisible:CGRectMake(0, [self storyTitlesHiddenHeaderHeight], 1, 1) animated:YES];
    }
}

- (IBAction)deleteSite:(id)sender {
    //TODO
}

#pragma mark -
#pragma mark PullToRefresh

- (BOOL)canPullToRefresh {
    BOOL river = appDelegate.storiesCollection.isRiverView;
    BOOL infrequent = appDelegate.storiesCollection.isInfrequent || appDelegate.storiesCollection.isTrending;
    BOOL read = appDelegate.storiesCollection.isReadView;
    BOOL widget = appDelegate.storiesCollection.isWidgetView;
    BOOL saved = appDelegate.storiesCollection.isSavedView;
    
    return appDelegate.storiesCollection.activeFeed != nil && !river && !infrequent && !saved && !read && !widget;
}

#if !TARGET_OS_MACCATALYST
- (void)refresh:(UIRefreshControl *)refreshControl {
    if (self.canPullToRefresh) {
        self.inPullToRefresh_ = YES;
        [self instafetchFeed];
    } else {
        [self finishRefresh];
    }
}
#endif

- (void)finishRefresh {
    self.inPullToRefresh_ = NO;
#if !TARGET_OS_MACCATALYST
    [ReaderMotion finishRefresh:self.refreshControl];
#endif
}

#pragma mark -
#pragma mark loadSocial Feeds

- (void)loadFaviconsFromActiveFeed {
    NSArray * keys = [appDelegate.dictActiveFeeds allKeys];
    
    if (![keys count]) {
        // if no new favicons, return
        return;
    }
    
    NSString *feedIdsQuery = [NSString stringWithFormat:@"?feed_ids=%@",
                              [[keys valueForKey:@"description"] componentsJoinedByString:@"&feed_ids="]];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/favicons%@",
                           self.appDelegate.url,
                           feedIdsQuery];
    
    [appDelegate GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self saveAndDrawFavicons:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailed:error];
    }];
}

- (void)saveAndDrawFavicons:(NSDictionary *)results {
    dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0ul);
    dispatch_async(queue, ^{
        for (id feed_id in results) {
            NSMutableDictionary *feed = [[self.appDelegate.dictActiveFeeds objectForKey:feed_id] mutableCopy];
            [feed setValue:[results objectForKey:feed_id] forKey:@"favicon"];
            [self.appDelegate.dictActiveFeeds setValue:feed forKey:feed_id];
            
            NSString *favicon = [feed objectForKey:@"favicon"];
            if ((NSNull *)favicon != [NSNull null] && [favicon length] > 0) {
                NSData *imageData = [[NSData alloc] initWithBase64EncodedString:favicon options:NSDataBase64DecodingIgnoreUnknownCharacters];
                UIImage *faviconImage = [UIImage imageWithData:imageData];
                [self.appDelegate saveFavicon:faviconImage feedId:feed_id];
            }
        }
        
        dispatch_async(dispatch_get_main_queue(), ^{
            [self reload];
        });
    });
    
}

- (void)requestFailed:(NSError *)error {
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView hideInView:self.view animated:YES];
    NSLog(@"Error: %@", error);
    [appDelegate informError:error];
}

#pragma mark - Drag Delegate

- (NSArray<UIDragItem *> *)tableView:(UITableView *)tableView itemsForBeginningDragSession:(id<UIDragSession>)session atIndexPath:(NSIndexPath *)indexPath API_AVAILABLE(ios(11.0)) {
    NSInteger storyLocation = [self storyLocationForIndexPath:indexPath];
    NSDictionary *story = storyLocation == NSNotFound ? nil : [self getStoryAtLocation:storyLocation];
    
    if (!story) return @[];

    NSString *storyTitle = story[@"story_title"];
    NSString *storyPermalink = story[@"story_permalink"];
    UIImage *storyImage = nil;

    FeedDetailTableCell *cell = [tableView cellForRowAtIndexPath:indexPath];
    if (cell.storyHash) {
        id cachedImage = [appDelegate cachedImageForStoryHash:cell.storyHash];
        if (cachedImage && cachedImage != [NSNull null])
            storyImage = cachedImage;
    }

    NSMutableAttributedString *attributedTitle = [[NSMutableAttributedString alloc] initWithString:storyTitle
                                                                                        attributes:@{NSLinkAttributeName: storyPermalink}];
    if (storyImage) {
        NSTextAttachment *imageAttachment = [[NSTextAttachment alloc] init];
        imageAttachment.image = storyImage;
        NSAttributedString *imageString = [NSAttributedString attributedStringWithAttachment:imageAttachment];
        [attributedTitle insertAttributedString:imageString atIndex:0];
    }
    NSString *titleURLString = [NSString stringWithFormat:@"%@ <%@>", storyTitle, storyPermalink];
    NSItemProvider *itemProviderStory = [[NSItemProvider alloc] initWithObject:
                                         [[StoryTitleAttributedString alloc] initWithAttributedString:attributedTitle plainString:titleURLString]];
    [itemProviderStory registerObject:[NSURL URLWithString:storyPermalink] visibility:NSItemProviderRepresentationVisibilityAll];

    return @[[[UIDragItem alloc] initWithItemProvider:itemProviderStory]];
}

- (void)tableView:(UITableView *)tableView dragSessionWillBegin:(id<UIDragSession>)session API_AVAILABLE(ios(11.0)) {
    
}

- (void)tableView:(UITableView *)tableView dragSessionDidEnd:(id<UIDragSession>)session API_AVAILABLE(ios(11.0)) {
    
}

@end
