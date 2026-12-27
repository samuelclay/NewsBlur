//
//  StoryPagesObjCViewController.m
//  NewsBlur
//
//  Created by Samuel Clay on 11/2/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import "StoryPagesObjCViewController.h"
#import "NewsBlurAppDelegate.h"
#import "FontSettingsViewController.h"
#import "UserProfileViewController.h"
#import "ShareViewController.h"
#import "Utilities.h"
#import "NSString+HTML.h"
#import "DataUtilities.h"
#import "SBJson4.h"
#import "UIBarButtonItem+Image.h"
#import "THCircularProgressView.h"
#import "FMDatabase.h"
#import "StoriesCollection.h"
#import "NewsBlur-Swift.h"

@import WebKit;

@interface StoryPagesObjCViewController () <StoryToolbarDelegate>

@property (nonatomic) CGFloat statusBarHeight;
@property (nonatomic) BOOL wasNavigationBarHidden;
@property (nonatomic) BOOL isNavigationBarFaded;
@property (nonatomic, readwrite) CGFloat navigationBarFadeAlpha;
@property (nonatomic) BOOL isUpdatingNavigationBarFade;
@property (nonatomic) BOOL doneInitialRefresh;
@property (nonatomic) BOOL doneInitialDisplay;
@property (nonatomic) BOOL isRefreshingPages;
@property (nonatomic, readwrite) BOOL retainsDuoSourceArticle;
@property (nonatomic) BOOL duoPreviousPagerScrollEnabled;
@property (nonatomic, strong) StoryDetailViewController *pendingPresentationPage;
@property (nonatomic, copy) NSString *pendingPresentationHash;
@property (nonatomic, copy) void (^pendingPresentationCompletion)(NSInteger location);
@property (nonatomic, weak) StoriesCollection *pendingPresentationCollection;
@property (nonatomic) NSUInteger pendingPresentationFetch;
@property (nonatomic, weak) UIViewController *pendingPresentationSource;
@property (nonatomic, strong) UIView *storyPreparationHost;
@property (nonatomic) BOOL pendingPresentationAnimated;
@property (nonatomic) BOOL pendingPresentationOpenedEarly;
@property (nonatomic, strong) StoryDetailViewController *pendingIntermediatePage;
@property (nonatomic, strong) UIView *storyIntermediatePreparationHost;
@property (nonatomic, strong) UIView *storySelectionTransitionHost;
@property (nonatomic, strong) UIViewPropertyAnimator *storySelectionAnimator;
@property (nonatomic, strong) NSArray<StoryDetailViewController *> *storySelectionTransitionPages;
@property (nonatomic, strong) NSMapTable<UIScrollView *, NSNumber *> *storySelectionTopEdgeStates;
@property (nonatomic, strong) NSMutableDictionary<NSString *, StoryDetailViewController *> *deferredSelectionRedraws;
@property (nonatomic, strong) UIView *storySelectionRedrawCover;
@property (nonatomic) BOOL refreshAfterStorySelection;
@property (nonatomic) BOOL isRepositioningFirstPage;
@property (nonatomic, strong) NSTimer *autoscrollTimer;
@property (nonatomic, strong) NSTimer *autoscrollViewTimer;
@property (nonatomic, strong) NSString *restoringStoryId;
@property (nonatomic) CGSize lastScrollViewBoundsSize;
@property (nonatomic, strong) UIBarButtonItem *temporaryFullScreenButton;
@property (nonatomic, strong) UIScreenEdgePanGestureRecognizer *storyTitlesEdgeRevealGesture;
@property (nonatomic, strong) NSMapTable<UIGestureRecognizer *, NSHashTable<UIGestureRecognizer *> *> *duoNativeEdgePriorities;
@property (nonatomic, strong) UIView *uiTestStoryStateProbeView;
@property (nonatomic, strong) UIView *uiTestTraverseFadeProbeView;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *verticalReaderToolbarItems;
@property (nonatomic, strong) UIBarButtonItem *verticalTextButton;
@property (nonatomic, strong) UIBarButtonItem *verticalSendButton;
@property (nonatomic, strong) UIBarButtonItem *verticalProgressButton;
@property (nonatomic, strong) UIBarButtonItem *verticalPreviousButton;
@property (nonatomic, strong) UIBarButtonItem *verticalNextButton;
@property (nonatomic, strong) UIBarButtonItem *verticalSettingsButton;
// StoryPagesObjCViewController.m: the open story's Style button (ReaderStyleButton.swift), beside the settings gear:
// in the navigation bar on iPad, in the vertical toolbar, and in StoryToolbar.swift on iPhone.
@property (nonatomic, strong) UIBarButtonItem *styleBarButton;
@property (nonatomic, strong) UIBarButtonItem *verticalStyleButton;
@property (nonatomic, strong) UIBarButtonItem *verticalOriginalButton;
@property (nonatomic, strong) UIBarButtonItem *verticalMarkReadButton;
@property (nonatomic, strong) UIBarButtonItem *verticalAutoscrollButton;
@property (nonatomic, strong) UIBarButtonItem *verticalStoryActionsButton;
@property (nonatomic, strong) UIBarButtonItem *storyActionsBarButton;
@property (nonatomic, strong) StoryActionsToolbarButton *storyActionsToolbarButton;
@property (nonatomic, weak) UIViewController *verticalToolbarOwner;
@property (nonatomic, strong) UINavigationBarAppearance *horizontalReaderNavigationAppearance;
@property (nonatomic) BOOL hasPreparedToolbarPresentation;
@property (nonatomic) BOOL lastUsedVerticalToolbar;
@property (nonatomic) BOOL lastUsedCustomToolbar;
@property (nonatomic) BOOL lastVerticalPagingWasHorizontal;
@property (nonatomic, copy) NSString *appliedDuoFullscreenSymbol;
@property (nonatomic, copy) NSString *appliedVerticalPreviousSymbol;
@property (nonatomic, copy) NSString *appliedVerticalNextSymbol;
@property (nonatomic) BOOL hasAppliedVerticalAutoscrollMenu;
@property (nonatomic) BOOL appliedVerticalAutoscrollMenuActive;
@property (nonatomic, copy) NSString *appliedVerticalAutoscrollMenuLanguage;
@property (nonatomic, weak) UIViewController *nativeHeaderScrollOwner;
@property (nonatomic, weak) UIScrollView *nativeHeaderScrollView;
@property (nonatomic, weak) UIScrollView *previousHeaderScrollView;
@property (nonatomic, strong) NSObject *previousHeaderMinimization;
@property (nonatomic, strong) NSObject *readerHeaderMinimization;
@property (nonatomic, weak) UIScrollView *readerTopEdgeScrollView;
@property (nonatomic) BOOL previousReaderTopEdgeHidden;
@property (nonatomic, weak) StoryDetailViewController *horizontalPeekPage;
@property (nonatomic) NSInteger horizontalPeekPageIndex;
@property (nonatomic) CGFloat horizontalPeekStartOffset;
@property (nonatomic) BOOL horizontalPeekMoved;
@property (nonatomic, strong) DuoPaperTextureOverlayView *scrollPaperTextureOverlay;
@property (nonatomic, copy) NSString *savedDuoPagedStoryHash;
@property (nonatomic, assign) NSInteger savedDuoPagedLocation;
@property (nonatomic, assign) NSInteger savedDuoPagedPageIndex;
@property (nonatomic, assign) CGFloat savedDuoPagedFraction;
@property (nonatomic) BOOL isActivatingDuoPagedReader;
@property (nonatomic) BOOL isOpeningDuoPagedSelection;

- (void)updateDuoPagedReaderModeDeferringInitialOpen:(BOOL)deferInitialOpen;

- (void)resetTraverseFadeForStoryChange;
- (void)completePendingStoryPresentationCallingCompletion:(BOOL)callCompletion;
- (void)finishStorySelectionAnimation;
- (void)animatePreparedStorySelection:(StoryDetailViewController *)page location:(NSInteger)location;
- (void)prepareSelectionReplacement:(StoryDetailViewController *)page redraw:(BOOL)redraw;
- (void)cancelPendingStoryPresentationWithoutRedraw;
- (BOOL)hasPendingPagerViewportChange;

@end

@implementation StoryPagesObjCViewController

@synthesize currentPage, nextPage, previousPage;
@synthesize circularProgressView;
@synthesize buttonPrevious;
@synthesize buttonNext;
@synthesize buttonAction;
@synthesize buttonText;
@synthesize buttonSend;
@synthesize fontSettingsButton;
@synthesize originalStoryButton;
@synthesize subscribeButton;
@synthesize buttonBack;
@synthesize bottomSize;
@synthesize bottomSizeHeightConstraint;
@synthesize loadingIndicator;
@synthesize inTouchMove;
@synthesize isDraggingScrollview;
@synthesize waitingForNextUnreadFromServer;
@synthesize storyHUD;
@synthesize scrollingToPage;
@synthesize traverseView;
@synthesize isAnimatedIntoPlace;
@synthesize progressView, progressViewContainer;
@synthesize traversePinned, traverseFloating;
@synthesize traverseBottomConstraint;
@synthesize scrollBottomConstraint;

- (CGFloat)traverseBottomGap {
    if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone) {
        return 12;
    }
    CGFloat safeAreaBottom = self.view.safeAreaInsets.bottom;
    return (safeAreaBottom > 0) ? 12.0 : 8.0;
}

- (void)ensureTemporaryFullScreenButton {
    if (self.temporaryFullScreenButton) {
        return;
    }

    UIImage *fullScreenImage = [[UIImage systemImageNamed:@"arrow.up.left.and.arrow.down.right"]
                                imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];

    self.temporaryFullScreenButton = [[UIBarButtonItem alloc] initWithImage:fullScreenImage
                                                                      style:UIBarButtonItemStylePlain
                                                                     target:appDelegate.detailViewController
                                                                     action:@selector(toggleTemporaryFullScreen:)];
    self.temporaryFullScreenButton.accessibilityLabel = [NBLocalization text:@"Toggle Full Screen"];
    self.temporaryFullScreenButton.accessibilityIdentifier = @"reader-fullscreen";
}

- (void)updateStoryTitleNavigationButtons {
    self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
    [self ensureTemporaryFullScreenButton];
    [self.storyActionsToolbarButton update];

    DetailViewController *detail = self.appDelegate.detailViewController;
    UINavigationItem *storiesNavigationItem = detail.storiesNavigationItem;

    if (self.usesVerticalReaderToolbar) {
        // StoryPagesObjCViewController.m places reader actions in the system bar instead of custom navigation views.
        if (storiesNavigationItem.rightBarButtonItems != nil) {
            storiesNavigationItem.rightBarButtonItems = nil;
        }
        [self updateDuoFullscreenButton];
        return;
    }

    BOOL isExpandedDuoHorizontal = self.isPhone && !self.isPhoneOrCompact && !self.isMac;
    if (isExpandedDuoHorizontal &&
        (detail.showsStoryTitlesBesideTiledFeeds ||
         [self hasHiddenReaderAncestor] ||
         !detail.hasVisibleStoryForSidebarLayout)) {
        // StoryPagesObjCViewController.m hides Story Detail bar items when Story Detail is not visible on expanded Duo
        // (Tiled Feeds + Titles, unselected source, or Grid/Magazine/List without an open story).
        if (storiesNavigationItem.rightBarButtonItems.count > 0) {
            storiesNavigationItem.rightBarButtonItems = nil;
            UINavigationController *detailNavigation = detail.navigationController;
            if ([detailNavigation isKindOfClass:DetailNavigationController.class]) {
                [(DetailNavigationController *)detailNavigation updateFeedsTitleAfterSidebarUpdate];
            }
        }
        return;
    }

    NSMutableArray *items = [NSMutableArray array];
    self.temporaryFullScreenButton.hidden = NO;
    if (originalStoryButton) [items addObject:originalStoryButton];
    if (fontSettingsButton) [items addObject:fontSettingsButton];
    // StoryPagesObjCViewController.m: right items fill in from the right edge, so Style lands left of the gear.
    if (self.styleBarButton) [items addObject:self.styleBarButton];
    if (!self.isMac && self.storyActionsBarButton) {
        [items addObject:self.storyActionsBarButton];
    }

    // Temporary full-screen toggle button (iPad / expanded Duo, not Mac).
    if (!self.isPhoneOrCompact && !self.isMac) {
        BOOL isTemporaryFullScreen = detail.isTemporaryFullScreen || detail.isDuoFullscreenReader;
        NSString *behavior = [[NSUserDefaults standardUserDefaults] stringForKey:@"split_behavior"] ?: @"auto";
        BOOL isUserOverlayMode = [behavior isEqualToString:@"overlay"];

        BOOL shouldShowTemporaryFullScreenButton =
            [StoryDetailFullscreenButtonDecision showsTemporaryFullscreenButtonWithStoryDetailVisible:detail.hasVisibleStoryForSidebarLayout
                                                                                    isPhoneOrCompact:self.isPhoneOrCompact
                                                                                               isMac:self.isMac
                                                                                   isUserOverlayMode:isUserOverlayMode
                                                                               isTemporaryFullScreen:isTemporaryFullScreen];

        if (shouldShowTemporaryFullScreenButton && self.temporaryFullScreenButton) {
            NSString *iconName = isTemporaryFullScreen
                ? @"arrow.down.right.and.arrow.up.left"
                : @"arrow.up.left.and.arrow.down.right";
            self.temporaryFullScreenButton.image = [[UIImage systemImageNamed:iconName]
                                                    imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
            [items addObject:self.temporaryFullScreenButton];
        }
    }

    // StoryPagesObjCViewController.m omits Mark Read on expanded Duo because StoryTitlesHeaderBar provides it.
    if (!detail.storyTitlesOnLeft && !isExpandedDuoHorizontal && markReadBarButton) {
        [items addObject:markReadBarButton];
    }

    if (originalStoryButton && !originalStoryButton.title.length) {
        originalStoryButton.title = [NBLocalization text:@"Show original story"];
    }
    if (fontSettingsButton && !fontSettingsButton.title.length) {
        fontSettingsButton.title = [NBLocalization text:@"Story settings"];
    }
    if (self.styleBarButton && !self.styleBarButton.title.length) {
        self.styleBarButton.title = [NBLocalization text:@"Style"];
    }
    if (self.temporaryFullScreenButton && !self.temporaryFullScreenButton.title.length) {
        self.temporaryFullScreenButton.title = [NBLocalization text:@"Toggle Full Screen"];
    }
    for (UIBarButtonItem *barItem in items) {
        [Utilities configureCompactHorizontalBarItem:barItem compact:isExpandedDuoHorizontal];
        if (isExpandedDuoHorizontal && barItem == self.temporaryFullScreenButton) {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
            if (@available(iOS 26.0, *)) {
                barItem.sharesBackground = YES;
            }
#endif
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
            if (@available(iOS 27.1, *)) {
                // StoryPagesObjCViewController.m resets vertical axis preference after rotating Open Landscape -> Open Portrait.
                barItem.axisBehavior = UIBarButtonItemAxisBehaviorAutomatic;
            }
#endif
        }
    }

    if (![storiesNavigationItem.rightBarButtonItems isEqualToArray:items]) {
        storiesNavigationItem.rightBarButtonItems = items;
        UINavigationController *detailNavigation = detail.navigationController;
        if ([detailNavigation isKindOfClass:DetailNavigationController.class]) {
            [(DetailNavigationController *)detailNavigation updateFeedsTitleAfterSidebarUpdate];
        }
    }
}

- (void)setupStoryTitlesEdgeRevealGesture {
    if (self.storyTitlesEdgeRevealGesture || self.isPhoneOrCompact || !appDelegate.detailViewController.storyTitlesOnLeft) {
        return;
    }

    self.storyTitlesEdgeRevealGesture = [[UIScreenEdgePanGestureRecognizer alloc] initWithTarget:self
                                                                                          action:@selector(handleStoryTitlesEdgeReveal:)];
    self.storyTitlesEdgeRevealGesture.edges = [StoryPagerDirection leadingScreenEdgeWithRightToLeft:NBLocalization.isRightToLeft];
    self.storyTitlesEdgeRevealGesture.maximumNumberOfTouches = 1;
    self.storyTitlesEdgeRevealGesture.delegate = self;
    [self.view addGestureRecognizer:self.storyTitlesEdgeRevealGesture];

    [self.scrollView.panGestureRecognizer requireGestureRecognizerToFail:self.storyTitlesEdgeRevealGesture];
    NSArray *pageControllers = @[self.currentPage, self.nextPage, self.previousPage];
    for (StoryDetailViewController *pageController in pageControllers) {
        if (pageController.webView.scrollView.panGestureRecognizer) {
            [pageController.webView.scrollView.panGestureRecognizer requireGestureRecognizerToFail:self.storyTitlesEdgeRevealGesture];
        }
    }
}

- (void)handleStoryTitlesEdgeReveal:(UIScreenEdgePanGestureRecognizer *)gestureRecognizer {
    if (gestureRecognizer.state != UIGestureRecognizerStateBegan) {
        return;
    }

    [appDelegate.detailViewController revealStoryTitlesFromLeadingEdgeGesture:gestureRecognizer];
}

- (void)updateDuoFullscreenNativeEdgePriority {
    if (!appDelegate.detailViewController.isDuoFullscreenReader || !self.isViewLoaded) return;
    UIView *splitView = appDelegate.splitViewController.viewIfLoaded;
    if (!splitView || ![self.view isDescendantOfView:splitView]) return;
    UINavigationController *navigation = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    UIGestureRecognizer *contentPop = nil;
    if (@available(iOS 26.0, *)) contentPop = navigation.interactiveContentPopGestureRecognizer;
    if (!self.duoNativeEdgePriorities) self.duoNativeEdgePriorities = [NSMapTable weakToStrongObjectsMapTable];

    NSMutableArray<UIGestureRecognizer *> *readerGestures = [NSMutableArray array];
    if (self.scrollView.panGestureRecognizer) [readerGestures addObject:self.scrollView.panGestureRecognizer];
    for (id candidate in @[(id)currentPage ?: NSNull.null, (id)nextPage ?: NSNull.null, (id)previousPage ?: NSNull.null]) {
        if (![candidate isKindOfClass:StoryDetailViewController.class]) continue;
        StoryDetailViewController *page = candidate;
        if (page.webView.scrollView.panGestureRecognizer) [readerGestures addObject:page.webView.scrollView.panGestureRecognizer];
        // StoryDetailObjCViewController.m owns these taps; a cancelled native edge must not also open the touched article image.
        for (UIGestureRecognizer *tap in page.webView.gestureRecognizers) {
            if ([tap isKindOfClass:UITapGestureRecognizer.class] && tap.delegate == page) [readerGestures addObject:tap];
        }
    }
    // StoryPagesObjCViewController.m lets UIKit's native ancestor edge win before reader pans or article taps begin.
    BOOL rightToLeft = NBLocalization.isRightToLeft;
    for (UIView *ancestor = self.view.superview; ancestor; ancestor = ancestor.superview) {
        for (UIGestureRecognizer *gesture in ancestor.gestureRecognizers) {
            UIRectEdge gestureEdges = [gesture isKindOfClass:UIScreenEdgePanGestureRecognizer.class] ?
                ((UIScreenEdgePanGestureRecognizer *)gesture).edges : UIRectEdgeNone;
            // StoryPagesObjCViewController.m also lets a right-edge native gesture lead a right-to-left interface.
            BOOL leadingEdge = gestureEdges == UIRectEdgeLeft || (rightToLeft && gestureEdges == UIRectEdgeRight);
            if (![gesture isKindOfClass:UIScreenEdgePanGestureRecognizer.class] || !gesture.enabled ||
                !leadingEdge ||
                gesture == navigation.interactivePopGestureRecognizer || gesture == contentPop) continue;
            for (UIGestureRecognizer *readerGesture in readerGestures) {
                NSHashTable *edges = [self.duoNativeEdgePriorities objectForKey:readerGesture];
                if (!edges) {
                    edges = [NSHashTable weakObjectsHashTable];
                    [self.duoNativeEdgePriorities setObject:edges forKey:readerGesture];
                }
                if (![edges containsObject:gesture]) {
                    [readerGesture requireGestureRecognizerToFail:gesture];
                    [edges addObject:gesture];
                }
            }
            if (self.duoPagedReaderViewController) {
                [self.duoPagedReaderViewController requireFailureOf:gesture];
            }
        }
        if (ancestor == splitView) break;
    }
}

- (void)ensureCurrentPageViewIsFrontmost {
    if (!self.currentPage || !self.scrollView) {
        return;
    }

    if (self.scrollView.subviews.lastObject != self.currentPage.view) {
        [self.scrollView bringSubviewToFront:self.currentPage.view];
    }
}

- (void)refreshCurrentPageChrome {
    if (!self.currentPage) {
        return;
    }

    [self ensureCurrentPageViewIsFrontmost];
    [self updateDuoFullscreenNativeEdgePriority];
    [self.currentPage drawFeedGradient];
    [self updateNativeReaderHeaderScrolling];
}

- (void)resetTraverseFadeForStoryChange {
    self.traverseFadeAccumulator = 0.0;
    self.traverseUpwardAccumulator = 0.0;
    self.horizontalPeekPage = nil;

    BOOL hasFeedOrFolder = appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
    if (hasFeedOrFolder) {
        self.traverseView.alpha = 1.0;
    }
    [self updateUITestTraverseFadeProbe];
}

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil];
    if (self) {
        // Custom initialization
    }
    return self;
}

- (void)viewDidLoad {
    [super viewDidLoad];

    // Enable edge-to-edge layout so content can appear under the nav bar when it fades
    self.edgesForExtendedLayout = UIRectEdgeAll;
    self.extendedLayoutIncludesOpaqueBars = YES;

	currentPage = [[StoryDetailViewController alloc]
                   initWithNibName:@"StoryDetailViewController"
                   bundle:nil];
	nextPage = [[StoryDetailViewController alloc]
                initWithNibName:@"StoryDetailViewController"
                bundle:nil];
    previousPage = [[StoryDetailViewController alloc]
                    initWithNibName:@"StoryDetailViewController"
                    bundle:nil];
    
    currentPage.appDelegate = appDelegate;
    nextPage.appDelegate = appDelegate;
    previousPage.appDelegate = appDelegate;
    CGRect scrollBounds = self.scrollView.bounds;
    currentPage.view.frame = scrollBounds;
    nextPage.view.frame = scrollBounds;
    previousPage.view.frame = scrollBounds;
    
//    NSLog(@"Scroll view content inset: %@", NSStringFromCGRect(self.scrollView.bounds));
//    NSLog(@"Scroll view frame pre: %@", NSStringFromCGRect(self.scrollView.frame));
	[self.scrollView addSubview:currentPage.view];
	[self.scrollView addSubview:nextPage.view];
    [self.scrollView addSubview:previousPage.view];
    [self addChildViewController:currentPage];
    [self addChildViewController:nextPage];
    [self addChildViewController:previousPage];
    [self.scrollView setPagingEnabled:YES];
	[self.scrollView setScrollEnabled:YES];
	[self.scrollView setShowsHorizontalScrollIndicator:NO];
	[self.scrollView setShowsVerticalScrollIndicator:NO];
    [self.scrollView setAlwaysBounceHorizontal:self.isHorizontal];
    [self.scrollView setAlwaysBounceVertical:!self.isHorizontal];
    [self.scrollView setDirectionalLockEnabled:YES];
    
    if (@available(iOS 17.0, *)) {
        self.scrollView.allowsKeyboardScrolling = NO;
    }
    
    // Ensure paging is edge-to-edge on iPhone (avoid safe-area inset offsets).
    self.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
    self.scrollView.contentInset = UIEdgeInsetsZero;
    [self setupStoryTitlesEdgeRevealGesture];
    [self updateReaderDirection];
    
//    NSLog(@"Scroll view frame post: %@", NSStringFromCGRect(self.scrollView.frame));
//    NSLog(@"Scroll view parent: %@", NSStringFromCGRect(currentPage.view.frame));
    [self.scrollView sizeToFit];
//    NSLog(@"Scroll view frame post 2: %@", NSStringFromCGRect(self.scrollView.frame));
    
    self.statusBarHeight = self.view.window.windowScene.statusBarManager.statusBarFrame.size.height;
    
    // Build the new native traverse bar, replacing old XIB-based buttons
    StoryTraverseBar *bar = [[StoryTraverseBar alloc] init];
    [bar setupIn:self.traverseView];
    self.traverseBar = bar;

    // Reassign outlets to the new bar's views
    circularProgressView = bar.circularProgressView;
    self.loadingIndicator = bar.loadingIndicator;
    buttonPrevious = bar.previousButton;
    buttonNext = bar.nextButton;
    buttonText = bar.textButton;
    buttonSend = bar.sendButton;

    // Wire up button actions
    [bar.textButton addTarget:self action:@selector(toggleTextView:) forControlEvents:UIControlEventTouchUpInside];
    [bar.sendButton addTarget:self action:@selector(openSendToDialog:) forControlEvents:UIControlEventTouchUpInside];
    [bar.previousButton addTarget:self action:@selector(doPreviousStory:) forControlEvents:UIControlEventTouchUpInside];
    [bar.nextButton addTarget:self action:@selector(doNextUnreadStory:) forControlEvents:UIControlEventTouchUpInside];

    // Progress tap gesture
    UITapGestureRecognizer *tap = [[UITapGestureRecognizer alloc]
                                   initWithTarget:self
                                   action:@selector(tapProgressBar:)];
    [bar.progressTapArea addGestureRecognizer:tap];

    UIImage *settingsImage = [Utilities imageNamed:@"settings" sized:self.isMac ? 24 : 30];
    settingsImage = [settingsImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    fontSettingsButton = [UIBarButtonItem barItemWithImage:settingsImage
                                                    target:self
                                                    action:@selector(toggleFontSize:)];
    fontSettingsButton.accessibilityLabel = [NBLocalization text:@"Story settings"];
    
    self.styleBarButton = [ReaderStyleButton buttonBarButtonItemForArea:ReaderAppearanceAreaDetail side:self.isMac ? 24 : 30
                                                                 target:self action:@selector(openStoryStyle:)];
    
    UIImage *markreadImage = [Utilities imageNamed:@"original_button.png" sized:self.isMac ? 24 : 30];
    markreadImage = [markreadImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    originalStoryButton = [UIBarButtonItem barItemWithImage:markreadImage
                                                     target:self
                                                     action:@selector(showOriginalSubview:)];
    originalStoryButton.accessibilityLabel = [NBLocalization text:@"Show original story"];

    UIImage *markReadImage = [UIImage imageNamed:@"markread.png"];
    markReadImage = [markReadImage imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    markReadBarButton = [UIBarButtonItem barItemWithImage:markReadImage
                                                                    target:self
                                                                    action:@selector(markAllRead:)];
    markReadBarButton.accessibilityLabel = [NBLocalization text:@"Mark all as read"];

    // StoryPagesObjCViewController.m: Story Actions menu button (StoryActionsMenuViewController.swift) replaces
    // the standalone Listen button in iPhone/iPad/Duo chrome and reflects active Listen playback with a green waveform/pause.
    __weak __typeof(self) weakSelf = self;
    self.storyActionsToolbarButton = [[StoryActionsToolbarButton alloc] initWithStory:^NSDictionary * _Nullable {
        return weakSelf.activeStoryForActions;
    }];
    self.storyActionsBarButton = [self.storyActionsToolbarButton makeBarItemWithTarget:self
                                                                                action:@selector(openStoryActions:)
                                                                            identifier:@"reader-story-actions"];

    UIBarButtonItem *subscribeBtn = [[UIBarButtonItem alloc]
                                     initWithTitle:[NBLocalization text:@"Follow User"]
                                     style:UIBarButtonItemStylePlain
                                     target:self
                                     action:@selector(subscribeToBlurblog)
                                     ];
    
    self.subscribeButton = subscribeBtn;

    [self updateTheme];

    self.traverseBottomConstraint.constant = self.traverseBottomGap;

    [self updateStoryTitleNavigationButtons];

    // Custom toolbar for scroll-to-hide (replaces system nav bar when fullscreen)
    self.toolbarScrollHandler = [[StoryToolbarScrollHandler alloc] init];
    StoryToolbar *toolbar = [[StoryToolbar alloc] init];
    [toolbar setupIn:self.view];
    toolbar.delegate = (id<StoryToolbarDelegate>)self;
    toolbar.hidden = YES;
    self.storyToolbar = toolbar;
    [self.storyActionsToolbarButton attachButton:toolbar.storyActionsButton];

    // Status bar background covers the area above the safe area so the toolbar
    // slides behind an opaque surface when translating upward, and so story
    // content never shows through the status bar.
    if (!self.statusBarBackgroundView) {
        UIView *sbBg = [[UIView alloc] init];
        sbBg.translatesAutoresizingMaskIntoConstraints = NO;
        sbBg.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222);
        [self.view addSubview:sbBg];
        [NSLayoutConstraint activateConstraints:@[
            [sbBg.topAnchor constraintEqualToAnchor:self.view.topAnchor],
            [sbBg.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
            [sbBg.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
            [sbBg.bottomAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor],
        ]];
        self.statusBarBackgroundView = sbBg;
    }

    if (!self.uiTestStoryStateProbeView) {
        UIView *probeView = [[UIView alloc] init];
        probeView.translatesAutoresizingMaskIntoConstraints = NO;
        probeView.userInteractionEnabled = NO;
        probeView.isAccessibilityElement = YES;
        probeView.accessibilityTraits = UIAccessibilityTraitStaticText;
        probeView.accessibilityIdentifier = @"story-current-story";
        probeView.accessibilityLabel = [NBLocalization text:@"No story selected"];
        probeView.alpha = 0.01;
        [self.view addSubview:probeView];
        [NSLayoutConstraint activateConstraints:@[
            [probeView.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
            [probeView.topAnchor constraintEqualToAnchor:self.view.topAnchor],
            [probeView.widthAnchor constraintEqualToConstant:1],
            [probeView.heightAnchor constraintEqualToConstant:1],
        ]];
        self.uiTestStoryStateProbeView = probeView;
    }
    if (!self.uiTestTraverseFadeProbeView) {
        UIView *probeView = [[UIView alloc] init];
        probeView.translatesAutoresizingMaskIntoConstraints = NO;
        probeView.userInteractionEnabled = NO;
        probeView.isAccessibilityElement = YES;
        probeView.accessibilityTraits = UIAccessibilityTraitStaticText;
        probeView.accessibilityIdentifier = @"story-traverse-fade-state";
        probeView.accessibilityLabel = [NBLocalization text:@"Traverse fade state"];
        probeView.alpha = 0.01;
        [self.view addSubview:probeView];
        [NSLayoutConstraint activateConstraints:@[
            [probeView.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
            [probeView.topAnchor constraintEqualToAnchor:self.view.topAnchor constant:1],
            [probeView.widthAnchor constraintEqualToConstant:1],
            [probeView.heightAnchor constraintEqualToConstant:1],
        ]];
        self.uiTestTraverseFadeProbeView = probeView;
        [self updateUITestTraverseFadeProbe];
    }
    
    [self.scrollView addObserver:self forKeyPath:@"contentOffset"
                         options:NSKeyValueObservingOptionNew | NSKeyValueObservingOptionOld
                         context:nil];
    
    _orientation = self.view.window.windowScene.interfaceOrientation;
    
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:0 action:@selector(changeToNextPage:) discoverabilityTitle:@"Next Story" wantPriority:YES];
    [self addKeyCommandWithInput:@"j" modifierFlags:0 action:@selector(changeToNextPage:) discoverabilityTitle:@"Next Story"];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:0 action:@selector(changeToPreviousPage:) discoverabilityTitle:@"Previous Story" wantPriority:YES];
    [self addKeyCommandWithInput:@"k" modifierFlags:0 action:@selector(changeToPreviousPage:) discoverabilityTitle:@"Previous Story"];
    [self addKeyCommandWithInput:@"\r" modifierFlags:UIKeyModifierShift action:@selector(toggleTextView:) discoverabilityTitle:@"Text View"];
    [self addKeyCommandWithInput:@" " modifierFlags:0 action:@selector(scrollPageDown:) discoverabilityTitle:@"Page Down"];
    [self addKeyCommandWithInput:@" " modifierFlags:UIKeyModifierShift action:@selector(scrollPageUp:) discoverabilityTitle:@"Page Up"];
    [self addKeyCommandWithInput:@"n" modifierFlags:0 action:@selector(doNextUnreadStory:) discoverabilityTitle:@"Next Unread Story"];
    [self addKeyCommandWithInput:@"u" modifierFlags:0 action:@selector(toggleStoryUnread:) discoverabilityTitle:@"Toggle Read/Unread"];
    [self addKeyCommandWithInput:@"m" modifierFlags:0 action:@selector(toggleStoryUnread:) discoverabilityTitle:@"Toggle Read/Unread"];
    [self addKeyCommandWithInput:@"s" modifierFlags:0 action:@selector(toggleStorySaved:) discoverabilityTitle:@"Save/Unsave Story" wantPriority:YES];
    [self addKeyCommandWithInput:@"o" modifierFlags:0 action:@selector(showOriginalSubview:) discoverabilityTitle:@"Open in Browser"];
    [self addKeyCommandWithInput:@"v" modifierFlags:0 action:@selector(showOriginalSubview:) discoverabilityTitle:@"Open in Browser"];
    [self addKeyCommandWithInput:@"s" modifierFlags:UIKeyModifierShift action:@selector(openShareDialog) discoverabilityTitle:@"Share This Story"];
    [self addKeyCommandWithInput:@"c" modifierFlags:0 action:@selector(scrolltoComment) discoverabilityTitle:@"Scroll to Comments"];
    [self addKeyCommandWithInput:@"t" modifierFlags:0 action:@selector(openStoryTrainerFromKeyboard:) discoverabilityTitle:@"Open Story Trainer"];
    if (self.isPhone) {
        // StoryPagesObjCViewController.m: iPad and Mac get Y from the Story menu (AppMenuHelper.swift).
        [self addKeyCommandWithInput:@"y" modifierFlags:0 action:@selector(toggleListen:) discoverabilityTitle:@"Listen"];
    }
    [self addKeyCommandWithInput:@"a" modifierFlags:UIKeyModifierShift action:@selector(doMarkAllRead:) discoverabilityTitle:@"Mark All as Read"];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierShift action:@selector(nextFolder:) discoverabilityTitle:@"Next Folder" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierShift action:@selector(previousFolder:) discoverabilityTitle:@"Previous Folder" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierAlternate action:@selector(nextSite:) discoverabilityTitle:@"Next Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierAlternate action:@selector(previousSite:) discoverabilityTitle:@"Previous Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputLeftArrow modifierFlags:0 action:@selector(hideStoryTitlesSidebar:) discoverabilityTitle:@"Hide Story Titles" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputRightArrow modifierFlags:0 action:@selector(showStoryTitlesSidebar:) discoverabilityTitle:@"Show Story Titles" wantPriority:YES];

    self.scrollPaperTextureOverlay = [[DuoPaperTextureOverlayView alloc] initWithFrame:self.view.bounds];
    self.scrollPaperTextureOverlay.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    [self.view addSubview:self.scrollPaperTextureOverlay];
    [self updateDuoPaperTextureOverlay];
    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(duoPagedPreferencesDidChange:)
                                                 name:DuoPagedReaderPreferences.didChangeNotification
                                               object:nil];

    // StoryPagesObjCViewController.m populates vertical toolbar items early so UIKit has them before push starts.
    [self prepareVerticalReaderToolbarForNavigationPush];
}

- (void)willMoveToParentViewController:(UIViewController *)parent {
    [super willMoveToParentViewController:parent];
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if ([parent isKindOfClass:UINavigationController.class] &&
            [Utilities usesSystemVerticalBar:parent.traitCollection]) {
            // StoryPagesObjCViewController.m populates vertical toolbar items synchronously on navigation attachment.
            [self loadViewIfNeeded];
            [self prepareVerticalReaderToolbarForNavigationPush];
        }
    }
#endif
}

- (void)duoPagedPreferencesDidChange:(NSNotification *)notification {
    NSString *key = [notification.object isKindOfClass:NSString.class] ? notification.object : nil;
    if ([key isEqualToString:DuoPagedReaderPreferences.pagedEnabledKey] ||
        [key isEqualToString:DuoPagedReaderPreferences.singlePagePagedEnabledKey] ||
        [key isEqualToString:DuoPagedReaderPreferences.iPadTwoUpPagedEnabledKey]) {
        [self updateDuoPagedReaderMode];
    }
    [self updateDuoPaperTextureOverlay];
}

- (void)updateDuoPaperTextureOverlay {
    if (!self.scrollPaperTextureOverlay) return;
    if (self.isDuoPagedReaderActive) {
        // DuoPagedReaderViewController renders its own full-bleed grain layer so never double-apply.
        self.scrollPaperTextureOverlay.hidden = YES;
        return;
    }
    self.scrollPaperTextureOverlay.frame = self.view.bounds;
    [self.scrollPaperTextureOverlay applyThemeAndIntensityWithDefaults:NSUserDefaults.standardUserDefaults];
    if (!self.scrollPaperTextureOverlay.hidden && self.scrollView && self.scrollPaperTextureOverlay.superview == self.view) {
        [self.view insertSubview:self.scrollPaperTextureOverlay aboveSubview:self.scrollView];
    }
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
#if TARGET_OS_MACCATALYST
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    [self.navigationController setToolbarHidden:YES animated:animated];
#endif

    [self applyToolbarButtonTint];
    [self updateTheme];
    [self updateStoryTitleNavigationButtons];
    [self updateReaderDirection];
    
    [self updateAutoscrollButtons];
    [self updateTraverseBackground];
    [self setNextPreviousButtons];
    [self setTextButton];
    [self updateStatusBarState];
    
    self.currentlyTogglingNavigationBar = NO;
    self.doneInitialDisplay = NO;
    self.navigationBarFadeAlpha = 1.0;
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    BOOL swipeEnabled = [[userPreferences stringForKey:@"story_detail_swipe_left_edge"]
                         isEqualToString:@"pop_to_story_list"];;
    
    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    navController.interactivePopGestureRecognizer.enabled = swipeEnabled;
    navController.interactivePopGestureRecognizer.delegate = nil;
    if (swipeEnabled) {
        if (navController.interactivePopGestureRecognizer) {
            [self.scrollView.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
            [self.currentPage.webView.scrollView.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
        }
    }
    
    if (self.isPhoneOrCompact) {
        if (!appDelegate.storiesCollection.isSocialView) {
            UIImage *titleImage;
            if (appDelegate.storiesCollection.isSocialRiverView &&
                [appDelegate.storiesCollection.activeFolder isEqualToString:@"river_global"]) {
                titleImage = [UIImage imageNamed:@"global-shares"];
            } else if (appDelegate.storiesCollection.isSocialRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"river_blurblogs"]) {
                titleImage = [UIImage imageNamed:@"all-shares"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"everything"]) {
                titleImage = [UIImage imageNamed:@"all-stories"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"dashboard"]) {
                titleImage = [UIImage imageNamed:@"saved-stories"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
                titleImage = [UIImage imageNamed:@"ak-icon-infrequent.png"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:well_read"]) {
                titleImage = [UIImage imageNamed:@"trending-well-read"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:long_reads"]) {
                titleImage = [UIImage imageNamed:@"trending-long-reads"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:good_reads"]) {
                titleImage = [UIImage systemImageNamed:@"star.fill"];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [TimelessReadsStore isTimelessFolder:appDelegate.storiesCollection.activeFolder]) {
                titleImage = [TimelessReadsStore folderIconFor:appDelegate.storiesCollection.activeFolder];
            } else if (appDelegate.storiesCollection.isRiverView &&
                       [appDelegate.storiesCollection.activeFolder isEqualToString:@"daily_briefing"]) {
                titleImage = [UIImage imageNamed:@"briefing"];
            } else if (appDelegate.storiesCollection.isSavedView &&
                       appDelegate.storiesCollection.isHighlightsView) {
                titleImage = [UIImage imageNamed:@"highlights"];
            } else if (appDelegate.storiesCollection.isSavedView &&
                       appDelegate.storiesCollection.activeSavedStoryTag) {
                titleImage = [UIImage imageNamed:@"tag.png"];
            } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
                titleImage = [UIImage imageNamed:@"g_icn_folder_widget.png"];
            } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"read_stories"]) {
                titleImage = [UIImage imageNamed:@"indicator-unread"];
            } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"saved_searches"]) {
                titleImage = [UIImage imageNamed:@"search"];
            } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"saved_stories"]) {
                titleImage = [UIImage imageNamed:@"saved-stories"];
            } else if (appDelegate.storiesCollection.isRiverView) {
                // Check for custom folder icon
                NSString *folderName = appDelegate.storiesCollection.activeFolder;
                NSDictionary *customIcon = appDelegate.dictFolderIcons[folderName];
                if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                    titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(22, 22)];
                }
                if (!titleImage) {
                    titleImage = [UIImage imageNamed:@"folder-open"];
                }
            } else {
                NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                                       [appDelegate.activeStory objectForKey:@"story_feed_id"]];
                // Check for custom feed icon
                NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
                if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                    titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(16, 16)];
                }
                if (!titleImage) {
                    titleImage = [appDelegate getFavicon:feedIdStr];
                }
            }
            
            UIImageView *titleImageView = [[UIImageView alloc] initWithImage:titleImage];
            UIImageView *titleImageViewWrapper = [[UIImageView alloc] init];
            if (appDelegate.storiesCollection.isRiverView) {
                titleImageView.frame = CGRectMake(0.0, 2.0, 22.0, 22.0);
            } else {
                titleImageView.frame = CGRectMake(0.0, 2.0, 16.0, 16.0);
            }
            titleImageView.hidden = YES;
            titleImageView.contentMode = UIViewContentModeScaleAspectFit;
            [titleImageViewWrapper addSubview:titleImageView];
            [titleImageViewWrapper setFrame:titleImageView.frame];
            if (!appDelegate.detailViewController.navigationItem.titleView) {
                appDelegate.detailViewController.navigationItem.titleView = titleImageViewWrapper;
            }
            titleImageView.hidden = NO;
        } else {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                                   [appDelegate.storiesCollection.activeFeed objectForKey:@"id"]];
            UIImage *titleImage = nil;
            // Check for custom feed icon
            NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
            if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(28, 28)];
            }
            if (!titleImage) {
                titleImage = [appDelegate getFavicon:feedIdStr];
            }
            titleImage = [Utilities roundCorneredImage:titleImage radius:6];
            
            UIImageView *titleImageView = [[UIImageView alloc] initWithFrame:CGRectZero];
            UIImageView *titleImageViewWrapper = [[UIImageView alloc] init];
            titleImageView.frame = CGRectMake(0.0, 0.0, 28.0, 28.0);
            titleImageView.contentMode = UIViewContentModeScaleAspectFit;
            [titleImageView setImage:titleImage];
            [titleImageViewWrapper addSubview:titleImageView];
            [titleImageViewWrapper setFrame:titleImageView.frame];
            appDelegate.detailViewController.navigationItem.titleView = titleImageViewWrapper;
        }
    }
    
    // Update custom toolbar title with same image used for nav bar
    [self updateStoryToolbarTitle];

    // On iPhone, always use the custom toolbar instead of the system nav bar.
    // Wrap in performWithoutAnimation to prevent the toolbar from animating in
    // from (0,0) during the navigation controller push transition.
    if (self.useCustomToolbar) {
        [self.navigationController setNavigationBarHidden:YES animated:animated];
        [UIView performWithoutAnimation:^{
            if (self.isDuoPagedReaderActive) {
                [self applyDuoPagedHUDVisible:self.duoPagedReaderViewController.isHUDVisible animated:NO];
            } else {
                self.storyToolbar.hidden = NO;
                self.storyToolbar.alpha = 1.0;
                self.storyToolbar.transform = CGAffineTransformIdentity;
                self.storyToolbar.userInteractionEnabled = YES;
                [self.toolbarScrollHandler reset];
                // Ensure toolbar and status bar bg are above the scroll view
                [self.view bringSubviewToFront:self.storyToolbar];
                [self.view bringSubviewToFront:self.statusBarBackgroundView];
                [self.view layoutIfNeeded];
            }
        }];
        [self updateStatusBarState];
        // Force content insets on all pages so content starts below the toolbar
        [self.currentPage updateContentInsetForNavigationBarAlpha:1.0 maintainVisualPosition:NO force:YES];
        [self.nextPage updateContentInsetForNavigationBarAlpha:1.0 maintainVisualPosition:NO force:YES];
        [self.previousPage updateContentInsetForNavigationBarAlpha:1.0 maintainVisualPosition:NO force:YES];
    } else {
        if (!self.isPagedChromeImmersive && self.navigationController.navigationBarHidden) {
            [self.navigationController setNavigationBarHidden:NO animated:animated];
        }
        self.storyToolbar.hidden = YES;
    }

    self.autoscrollView.alpha = 0;
    previousPage.view.hidden = YES;
    // Only show traverse controls when there's an active feed or folder
    BOOL hasFeedOrFolder = appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
    self.traverseView.alpha = hasFeedOrFolder ? 1 : 0;
    [self updateReaderToolbarPresentation];
    [self updateUITestTraverseFadeProbe];
    self.isAnimatedIntoPlace = NO;
    currentPage.view.hidden = NO;

    self.navigationController.navigationItem.backBarButtonItem = [[UIBarButtonItem alloc]
                                             initWithTitle:@" "
                                             style:UIBarButtonItemStylePlain
                                             target:nil action:nil];

    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    [self layoutForInterfaceOrientation:orientation];
    [self reorientPages];
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    
    // set the subscribeButton flag
    if (appDelegate.isTryFeedView && !self.isPhoneOrCompact &&
        ![[appDelegate.storiesCollection.activeFeed objectForKey:@"username"] isKindOfClass:[NSNull class]] &&
        [appDelegate.storiesCollection.activeFeed objectForKey:@"username"]) {
        self.subscribeButton.title = [NSString stringWithFormat:[NBLocalization text:@"Follow %@"],
                                      [appDelegate.storiesCollection.activeFeed objectForKey:@"username"]];
        appDelegate.detailViewController.navigationItem.leftBarButtonItem = self.subscribeButton;
    }
    appDelegate.isTryFeedView = NO;
    [self reorientPages];
    previousPage.view.hidden = NO;
    if (appDelegate.activeStory) {
        [[TimelessReadsStore shared] startReadingWithStory:appDelegate.activeStory appDelegate:appDelegate];
    }
    [self alignScrollViewToCurrentPageIfNeeded];
    // Correct viewport width on all pages now that the view is at its final size.
    [appDelegate adjustStoryDetailWebView];
    [self updateDuoPagedReaderMode];
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController reassertActiveSpreadLayout];
    }

    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        self.doneInitialDisplay = YES;
    });

    if (self.isPhoneOrCompact) {
        [self configureFullScreenPopGesture];
    }

    [self becomeFirstResponder];
}

- (void)viewSafeAreaInsetsDidChange {
    [super viewSafeAreaInsetsDidChange];
    [self updateReaderToolbarPresentation];
    if ([self hasHiddenReaderAncestor]) return;
    if (self.usesVerticalReaderToolbar) {
        [self.currentPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
        [self.nextPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
        [self.previousPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
    }
    [self alignScrollViewToCurrentPageIfNeeded];
}

- (void)viewDidLayoutSubviews {
    [self updateReaderToolbarPresentation];
    // StoryPagesObjCViewController.m starts individual controls once their persistent bars are visible,
    // leaving UIKit's native vertical sidebar chrome untouched.
    [self.traverseBar updateMotion];
    [self.storyToolbar updateMotion];
    if (!self.usesVerticalReaderToolbar && ![self hasHiddenReaderAncestor] && self.view.window && self.navigationController.topViewController == (self.isPhoneOrCompact ? self : appDelegate.detailViewController)) {
        [ReaderMotion toolbarControls:self.navigationController.navigationBar];
        [ReaderMotion toolbarControls:self.navigationController.toolbar];
    }
    if ([self hasHiddenReaderAncestor]) {
        [super viewDidLayoutSubviews];
        return;
    }
    if (self.storySelectionRedrawCover) {
        self.storySelectionRedrawCover.frame = [self.scrollView.superview convertRect:self.scrollView.bounds fromView:self.scrollView];
        self.storySelectionRedrawCover.subviews.firstObject.frame = self.storySelectionRedrawCover.bounds;
    }
    // StoryPagesObjCViewController.m normalizes Catalyst's fractional Auto Layout frame before checking for a real resize.
    CGRect frame = self.scrollView.frame;
    
    if (frame.size.width != floor(frame.size.width)) {
        self.scrollView.frame = CGRectMake(frame.origin.x, frame.origin.y, floor(frame.size.width), floor(frame.size.height));
    }

    if (self.storySelectionTransitionHost &&
        !CGSizeEqualToSize(self.storySelectionTransitionHost.bounds.size, self.scrollView.bounds.size)) {
        if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] resizeFinishesSelection host=%.17gx%.17g viewport=%.17gx%.17g", self.storySelectionTransitionHost.bounds.size.width, self.storySelectionTransitionHost.bounds.size.height, self.scrollView.bounds.size.width, self.scrollView.bounds.size.height);
        [self finishStorySelectionAnimation];
    }

    if (!CGSizeEqualToSize(self.lastScrollViewBoundsSize, self.scrollView.bounds.size)) {
        self.lastScrollViewBoundsSize = self.scrollView.bounds.size;
        [self reorientPages];
        // Update viewport width on all pages to match the new layout size.
        // Deferred so web view subviews complete their layout pass first.
        dispatch_async(dispatch_get_main_queue(), ^{
            if ([self hasHiddenReaderAncestor]) return;
            [self->appDelegate adjustStoryDetailWebView];
        });
    }
    
    [self ensureCurrentPageViewIsFrontmost];

    [self alignScrollViewToCurrentPageIfNeeded];
    [self updateDuoPagedReaderMode];
    if (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.view.superview == self.view) {
        self.duoPagedReaderViewController.view.frame = self.view.bounds;
    }
    
    [super viewDidLayoutSubviews];
}

- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];
    [self.duoPagedReaderViewController deactivateAndRestoreChrome];
    if (self.viewIfLoaded) {
        self.navigationController.toolbar.alpha = 1.0;
        self.navigationController.toolbar.userInteractionEnabled = YES;
        self.navigationController.navigationBar.alpha = 1.0;
        self.navigationController.navigationBar.userInteractionEnabled = YES;
    }
    [self updateNativeReaderHeaderScrolling];
    if (self.pendingPresentationOpenedEarly && self.view.window == nil) [self cancelPendingStoryPresentationForNavigation];
    
    if (!appDelegate.detailViewController.storyTitlesInGridView) {
        appDelegate.detailViewController.navigationItem.leftBarButtonItem = nil;
    }
}

- (void)viewWillDisappear:(BOOL)animated {
    [super viewWillDisappear:animated];

    if (self.storySelectionTransitionHost || self.storySelectionRedrawCover) [self cancelPendingStoryPresentationForNavigation];

    [[ReadTimeTracker shared] harvestAndFlush];
    [currentPage recordTimelessScrollDepth];
    // StoryPagesObjCViewController.m: Pause telemetry across temporary pushes/modals (e.g.
    // OriginalStoryViewController in-app browser) so returning resumes the same observation;
    // flush only when genuinely leaving the reader.
    BOOL isLeavingReader = self.isMovingFromParentViewController || self.isBeingDismissed;
    NewsBlurAppDelegate *app = appDelegate;
    if (isLeavingReader && !self.transitionCoordinator.isInteractive) {
        [[TimelessReadsStore shared] flushTelemetryWithAppDelegate:app];
    } else {
        [[TimelessReadsStore shared] pauseReading];
        if (isLeavingReader && self.transitionCoordinator.isInteractive) {
            [self.transitionCoordinator animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
                if (context.isCancelled) {
                    if (app.activeStory) {
                        [[TimelessReadsStore shared] startReadingWithStory:app.activeStory appDelegate:app];
                    }
                } else {
                    [[TimelessReadsStore shared] flushTelemetryWithAppDelegate:app];
                }
            }];
        }
    }

    previousPage.view.hidden = YES;
    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    navController.interactivePopGestureRecognizer.enabled = YES;
    navController.interactivePopGestureRecognizer.delegate = appDelegate.feedDetailViewController.standardInteractivePopGestureDelegate;

#if !TARGET_OS_MACCATALYST
    if (navController.navigationBarHidden || self.useCustomToolbar) {
        [navController setNavigationBarHidden:NO animated:YES];
    }
#endif
    if (navController.navigationBar.alpha != 1.0) {
        navController.navigationBar.alpha = 1.0;
    }
    if (!navController.navigationBar.userInteractionEnabled) {
        navController.navigationBar.userInteractionEnabled = YES;
    }

    self.autoscrollActive = NO;

    // During interactive pop, keep custom toolbar visible until transition completes.
    // If cancelled, re-hide the system nav bar and keep our toolbar.
    if (self.useCustomToolbar && self.transitionCoordinator.isInteractive) {
        [self.transitionCoordinator animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
            if (context.isCancelled) {
                // Gesture cancelled — restore custom toolbar state
                [navController setNavigationBarHidden:YES animated:NO];
            } else {
                // Transition completed — clean up custom toolbar
                self.storyToolbar.hidden = YES;
                self.storyToolbar.transform = CGAffineTransformIdentity;
                [self.toolbarScrollHandler reset];
            }
        }];
    } else {
        // Non-interactive (back button, programmatic pop) — hide immediately
        self.storyToolbar.hidden = YES;
        self.storyToolbar.transform = CGAffineTransformIdentity;
        [self.toolbarScrollHandler reset];
    }
}

- (BOOL)becomeFirstResponder {
    // StoryPagesObjCViewController.m restores reader shortcuts only while the reader owns keyboard focus.
    UIWindow *window = self.viewIfLoaded.window;
    if (!window || self.view.hidden || self.view.alpha <= 0.01) return NO;
    for (UIViewController *controller = self; controller; controller = controller.parentViewController) {
        if (controller.presentedViewController) return NO;
    }
    if (window.rootViewController.presentedViewController) return NO;

    UIResponder *firstResponder = [UIResponder currentFirstResponder];
    if ([firstResponder isKindOfClass:UIView.class] &&
        ((UIView *)firstResponder).window == window &&
        [firstResponder conformsToProtocol:@protocol(UITextInput)]) return NO;
    return [currentPage becomeFirstResponder];
}

- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    inRotation = YES;
    
    [coordinator animateAlongsideTransition:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
//        NSLog(@"---> Story page control is re-orienting: %@ / %@", NSStringFromCGSize(self.scrollView.bounds.size), NSStringFromCGSize(size));
        UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
        self->_orientation = orientation;
        [self layoutForInterfaceOrientation:orientation];
        [self reorientPages];
    } completion:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
//        NSLog(@"---> Story page control did re-orient: %@ / %@", NSStringFromCGSize(self.scrollView.bounds.size), NSStringFromCGSize(size));
        self->inRotation = NO;
        
        [self updateStatusBarState];
        [self updateReaderToolbarPresentation];
        [self updateStoryTitleNavigationButtons];

        [self.view setNeedsLayout];
        [self.view layoutIfNeeded];
    }];
}

- (void)traitCollectionDidChange:(UITraitCollection *)previousTraitCollection {
    [super traitCollectionDidChange:previousTraitCollection];
    if (!self.isViewLoaded || !self.view.window) return;
    BOOL verticalBarChanged = [Utilities usesSystemVerticalBar:self.traitCollection] !=
        [Utilities usesSystemVerticalBar:previousTraitCollection];
    if (verticalBarChanged ||
        self.traitCollection.horizontalSizeClass != previousTraitCollection.horizontalSizeClass ||
        self.traitCollection.verticalSizeClass != previousTraitCollection.verticalSizeClass) {
        [self updateReaderToolbarPresentation];
        [self updateStoryTitleNavigationButtons];
    }
}

- (void)layoutForInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation {
    if ([self hasHiddenReaderAncestor]) return;
//    NSLog(@"layout for stories: %@", NSStringFromCGRect(self.view.frame));
    if (interfaceOrientation != _orientation) {
        _orientation = interfaceOrientation;
        if (currentPage.pageIndex == 0) {
            previousPage.view.hidden = YES;
        }
    }
}

- (void)viewWillLayoutSubviews {
    [super viewWillLayoutSubviews];
    // Scroll view is edge-to-edge; content inset handles nav bar spacing
    self.scrollViewTopConstraint.constant = 0;

    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    [self layoutForInterfaceOrientation:orientation];
}

- (BOOL)shouldHideStatusBar {
    // Disabled for now, as not working currently.
    return NO;
    
//    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
//
//    return [preferences boolForKey:@"story_hide_status_bar"];
}

- (BOOL)isNavigationBarHidden {
    if (self.isCustomToolbarActive) {
        return self.toolbarScrollHandler.toolbarOffset >= self.toolbarScrollHandler.toolbarHeight - 1;
    }
    return self.isNavigationBarFaded;
}

- (void)updateStatusBarState {
    if (self.prefersDuoStatusBarHidden ||
        (self.isDuoPagedReaderActive && self.useCustomToolbar && !self.duoPagedReaderViewController.isHUDVisible)) {
        [self.statusBarBackgroundView.layer removeAllAnimations];
        self.statusBarBackgroundView.hidden = YES;
        self.statusBarBackgroundView.alpha = 0.0;
        return;
    }
    // On iPhone the status bar background must always be visible so the toolbar
    // slides behind an opaque surface. Use useCustomToolbar (not isCustomToolbarActive)
    // because the toolbar may still be hidden during early viewWillAppear setup.
    if (self.useCustomToolbar) {
        [self.statusBarBackgroundView.layer removeAllAnimations];
        self.statusBarBackgroundView.hidden = NO;
        self.statusBarBackgroundView.alpha = 1.0;
        return;
    }

    BOOL shouldShow = !self.shouldHideStatusBar && self.isNavigationBarHidden && appDelegate.isPortrait;
    CGFloat targetAlpha = shouldShow ? 1.0 : 0.0;
    if (shouldShow) {
        self.statusBarBackgroundView.hidden = NO;
    }
    [UIView animateWithDuration:0.15 animations:^{
        self.statusBarBackgroundView.alpha = targetAlpha;
    } completion:^(BOOL finished) {
        if (finished && !shouldShow) {
            self.statusBarBackgroundView.hidden = YES;
        }
    }];
}

- (BOOL)prefersStatusBarHidden {
    [self updateStatusBarState];
    if (self.prefersDuoStatusBarHidden) {
        return YES;
    }
    return self.shouldHideStatusBar && self.isNavigationBarHidden;
}

- (UIRectEdge)preferredScreenEdgesDeferringSystemGestures {
    return UIRectEdgeNone;
}

- (BOOL)prefersHomeIndicatorAutoHidden {
    return NO;
}

- (UIStatusBarAnimation)preferredStatusBarUpdateAnimation {
    return UIStatusBarAnimationFade;
}

- (BOOL)allowFullscreen {
    if (!self.isPhoneOrCompact || self.usesVerticalReaderToolbar || [[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone || self.presentedViewController != nil) {
        return NO;
    }

    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    BOOL storyFullScreen = [preferences boolForKey:@"story_full_screen"];
    BOOL result = (storyFullScreen || self.autoscrollAvailable) && !self.forceNavigationBarShown;
    return result;
}

- (BOOL)useCustomToolbar {
    return self.isPhoneOrCompact && !self.usesVerticalReaderToolbar && [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone;
}

- (BOOL)usesVerticalReaderToolbar {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        UITraitCollection *traits = self.viewIfLoaded.window ? self.traitCollection :
            (self.navigationController.traitCollection ?: appDelegate.feedsNavigationController.traitCollection ?: self.traitCollection);
        return traits.verticalBarEdge != UIVerticalBarEdgeUnspecified;
    }
#endif
    return NO;
}

- (UIBarButtonItem *)readerBarButtonWithTitle:(NSString *)title symbol:(NSString *)symbol identifier:(NSString *)identifier action:(SEL)action {
    UIBarButtonItem *item = [[UIBarButtonItem alloc] initWithImage:[UIImage systemImageNamed:symbol]
                                                          style:UIBarButtonItemStylePlain target:self action:action];
    item.title = title;
    item.accessibilityLabel = title;
    item.accessibilityIdentifier = identifier;
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        item.identifier = identifier;
        item.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
        item.sharesBackground = NO;
    }
#endif
    return item;
}

- (void)prepareVerticalReaderToolbarForNavigationPush {
    if (!self.storyToolbar || !self.usesVerticalReaderToolbar) return;
    [self prepareVerticalReaderToolbar];
    if (self.toolbarItems != self.verticalReaderToolbarItems) {
        self.toolbarItems = self.verticalReaderToolbarItems;
    }
}

- (void)prepareVerticalReaderToolbar {
    if (self.verticalReaderToolbarItems) return;
    BOOL horizontal = self.isHorizontal;
    self.verticalTextButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Text view"] symbol:@"doc.text" identifier:@"reader-text" action:@selector(toggleTextView:)];
    self.verticalSendButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Share story"] symbol:@"square.and.arrow.up" identifier:@"reader-share" action:@selector(openSendToDialog:)];
    self.verticalProgressButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Reading progress"] symbol:@"chart.pie" identifier:@"reader-progress" action:@selector(tapProgressBar:)];
    self.verticalPreviousButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Previous story"] symbol:horizontal ? @"chevron.backward" : @"chevron.up" identifier:@"reader-previous" action:@selector(doPreviousStory:)];
    self.verticalNextButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Next unread story"] symbol:horizontal ? @"chevron.forward" : @"chevron.down" identifier:@"reader-next" action:@selector(doNextUnreadStory:)];
    self.verticalOriginalButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Show original story"] symbol:@"safari" identifier:@"reader-original" action:@selector(showOriginalSubview:)];
    self.verticalSettingsButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Story settings"] symbol:@"textformat.size" identifier:@"reader-settings" action:@selector(toggleFontSize:)];
    self.verticalStyleButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Style"] symbol:@"slider.horizontal.3" identifier:@"story-reader-style" action:@selector(openStoryStyle:)];
    [ReaderStyleButton describe:self.verticalStyleButton area:ReaderAppearanceAreaDetail];
    self.verticalMarkReadButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Mark all as read"] symbol:@"checkmark" identifier:@"reader-mark-read" action:@selector(markAllRead:)];
    self.verticalAutoscrollButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Autoscroll"] symbol:@"arrow.down.circle" identifier:@"reader-autoscroll" action:nil];
    self.verticalStoryActionsButton = [self readerBarButtonWithTitle:[NBLocalization text:@"Story actions"] symbol:StoryActionsToolbarButton.idleSymbol identifier:@"reader-story-actions" action:@selector(openStoryActions:)];
    [self.storyActionsToolbarButton attachBarItem:self.verticalStoryActionsButton];
    [self ensureTemporaryFullScreenButton];
    self.temporaryFullScreenButton.accessibilityIdentifier = @"reader-fullscreen";
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        self.temporaryFullScreenButton.identifier = @"reader-fullscreen";
        self.temporaryFullScreenButton.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
        self.temporaryFullScreenButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
        self.temporaryFullScreenButton.sharesBackground = NO;
    }
#endif
    self.verticalReaderToolbarItems = @[self.temporaryFullScreenButton, self.verticalTextButton, self.verticalSendButton, self.verticalProgressButton,
        self.verticalPreviousButton, self.verticalNextButton, self.verticalOriginalButton, self.verticalStyleButton, self.verticalSettingsButton,
        self.verticalStoryActionsButton, self.verticalMarkReadButton, self.verticalAutoscrollButton];
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        self.verticalPreviousButton.sharesBackground = YES;
        self.verticalNextButton.sharesBackground = YES;
        self.verticalNextButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
        self.verticalSettingsButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
    }
#endif
    [self setNextPreviousButtons];
    [self setTextButton];
    [self updateAutoscrollButtons];
    [self applyToolbarButtonTint];
    [self updateDuoFullscreenButton];
}

- (void)updateDuoFullscreenButton {
    if (!self.usesVerticalReaderToolbar) return;
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        // StoryPagesObjCViewController.m restores vertical rail behavior after rotating Open Portrait -> Open Landscape.
        self.temporaryFullScreenButton.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
        self.temporaryFullScreenButton.hidesSharedBackground = NO;
        self.temporaryFullScreenButton.sharesBackground = NO;
        self.temporaryFullScreenButton.paddingRemoved = NO;
        self.temporaryFullScreenButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
    }
#endif
    DetailViewController *detail = self.appDelegate.detailViewController;
    BOOL canToggle = detail.canToggleDuoFullscreenReader;
    if (self.temporaryFullScreenButton.hidden != !canToggle) {
        self.temporaryFullScreenButton.hidden = !canToggle;
    }
    if (self.verticalProgressButton.hidden != canToggle) {
        self.verticalProgressButton.hidden = canToggle;
    }
    if (self.temporaryFullScreenButton.target != detail) {
        self.temporaryFullScreenButton.target = detail;
    }
    NSString *value = detail.isDuoFullscreenReader ? [NBLocalization text:@"On"] : [NBLocalization text:@"Off"];
    BOOL sameValue = (self.temporaryFullScreenButton.accessibilityValue == value) ||
        [self.temporaryFullScreenButton.accessibilityValue isEqualToString:value];
    if (!sameValue) {
        self.temporaryFullScreenButton.accessibilityValue = value;
    }
    NSString *symbol = detail.isDuoFullscreenReader ? @"rectangle.split.2x1" : @"arrow.left.and.right";
    if (![self.appliedDuoFullscreenSymbol isEqualToString:symbol]) {
        self.appliedDuoFullscreenSymbol = symbol;
        self.temporaryFullScreenButton.image = [UIImage systemImageNamed:symbol];
    }
}

- (void)updateReaderToolbarPresentation {
    [self updateDuoFullscreenNativeEdgePriority];
    [self updateReaderScrollEdgeEffects];
    if (!self.storyToolbar) return;
    BOOL vertical = self.usesVerticalReaderToolbar;
    BOOL custom = self.useCustomToolbar;
    UINavigationController *navigation = self.navigationController;
    UIViewController *owner = self.isPhoneOrCompact ? self : appDelegate.detailViewController;
    BOOL readerHidden = [self hasHiddenReaderAncestor];
    BOOL ownsNavigationChrome = navigation.topViewController == owner && !readerHidden && !appDelegate.detailViewController.isDiscoverSitesVisible;
    if (!ownsNavigationChrome && self.verticalToolbarOwner &&
        self.verticalToolbarOwner.toolbarItems == self.verticalReaderToolbarItems && self.verticalReaderToolbarItems) {
        // StoryPagesObjCViewController.m clears only a shared DetailViewController owner when hidden or
        // showing Discover; compact StoryPages keeps self.toolbarItems intact to avoid nil->12 pop churn.
        if (self.verticalToolbarOwner != self) {
            self.verticalToolbarOwner.toolbarItems = nil;
        }
        if (self.verticalToolbarOwner == navigation.topViewController) [navigation setToolbarHidden:YES animated:NO];
        self.verticalToolbarOwner = nil;
    }
    BOOL changed = !self.hasPreparedToolbarPresentation || vertical != self.lastUsedVerticalToolbar || custom != self.lastUsedCustomToolbar;
    self.hasPreparedToolbarPresentation = YES;
    self.lastUsedVerticalToolbar = vertical;
    self.lastUsedCustomToolbar = custom;

    if (vertical) {
        [self prepareVerticalReaderToolbar];
        // StoryPagesObjCViewController.m refreshes a retained reader after Preferences changes its paging direction.
        if (self.lastVerticalPagingWasHorizontal != self.isHorizontal) [self setNextPreviousButtons];
        [self updateDuoFullscreenButton];
        self.storyToolbar.hidden = YES;
        self.traverseView.hidden = YES;
        self.autoscrollView.hidden = YES;
        if (self.toolbarItems != self.verticalReaderToolbarItems) self.toolbarItems = self.verticalReaderToolbarItems;
        if (self.verticalToolbarOwner != owner && self.verticalToolbarOwner != self &&
            self.verticalToolbarOwner.toolbarItems == self.verticalReaderToolbarItems) {
            self.verticalToolbarOwner.toolbarItems = nil;
        }
        if (ownsNavigationChrome) {
            // StoryPagesObjCViewController.m must leave a newer screen's bars alone during retained-reader layout callbacks.
            self.verticalToolbarOwner = owner;
            if (owner.toolbarItems != self.verticalReaderToolbarItems) owner.toolbarItems = self.verticalReaderToolbarItems;
            if (self.isDuoPagedReaderActive) {
                [self applyDuoPagedHUDVisible:self.duoPagedReaderViewController.isHUDVisible animated:NO];
            } else {
                if (navigation.toolbarHidden) [navigation setToolbarHidden:NO animated:NO];
                if (navigation.navigationBarHidden) [navigation setNavigationBarHidden:NO animated:NO];
                if (self.isPhoneOrCompact && (changed || self.nativeHeaderScrollOwner != owner)) {
                    navigation.navigationBar.alpha = 1;
                    navigation.navigationBar.userInteractionEnabled = YES;
                } else if (navigation.toolbar.alpha < 1 || navigation.navigationBar.alpha < 1) {
                    navigation.toolbar.alpha = 1;
                    navigation.toolbar.userInteractionEnabled = YES;
                    navigation.navigationBar.alpha = 1;
                    navigation.navigationBar.userInteractionEnabled = YES;
                }
            }
        }
        self.isNavigationBarFaded = NO;
        self.navigationBarFadeAlpha = 1;
        BOOL hideMarkRead = appDelegate.detailViewController.storyTitlesOnLeft;
        if (self.verticalMarkReadButton.hidden != hideMarkRead) {
            self.verticalMarkReadButton.hidden = hideMarkRead;
        }
    } else if (changed) {
        if (self.verticalToolbarOwner.toolbarItems == self.verticalReaderToolbarItems) self.verticalToolbarOwner.toolbarItems = nil;
        self.verticalToolbarOwner = nil;
        self.toolbarItems = nil;
        self.traverseView.hidden = self.isDuoPagedReaderActive;
        self.autoscrollView.hidden = self.isDuoPagedReaderActive;
        if (self.isDuoPagedReaderActive) {
            [self applyDuoPagedHUDVisible:self.duoPagedReaderViewController.isHUDVisible animated:NO];
        } else {
            self.storyToolbar.hidden = !custom;
            self.storyToolbar.alpha = 1.0;
            self.storyToolbar.transform = CGAffineTransformIdentity;
            self.storyToolbar.userInteractionEnabled = YES;
            [self.toolbarScrollHandler reset];
            if (ownsNavigationChrome) {
                [self.navigationController setToolbarHidden:YES animated:NO];
                [self.navigationController setNavigationBarHidden:custom animated:NO];
            }
        }
    }

    // StoryPagesObjCViewController.m rechecks after native bar changes: UIKit can synchronously switch to tiled Feeds and hide the reader during those calls.
    // Before StoryPages enters the window (cold compact push), fall back to the presenting navigation controller's
    // safeAreaInsets so scrollView lays out at the exact vertical-bar width from frame 0.
    UIEdgeInsets verticalInsets = self.view.window != nil
        ? self.view.safeAreaInsets
        : (self.navigationController ?: (self.isPhoneOrCompact ? appDelegate.feedsNavigationController : nil)).viewIfLoaded.safeAreaInsets;
    for (NSLayoutConstraint *constraint in self.view.constraints) {
        if ([self hasHiddenReaderAncestor]) break;
        if (constraint.firstItem != self.scrollView || constraint.secondItem != self.view) continue;
        if (constraint.firstAttribute == NSLayoutAttributeLeading) constraint.constant = vertical ? verticalInsets.left : 0;
        if (constraint.firstAttribute == NSLayoutAttributeTrailing) constraint.constant = vertical ? -verticalInsets.right : 0;
    }
    BOOL needsAppearanceUpdate = changed;
    BOOL transparentHeader = vertical || (self.isPhone && !self.isPhoneOrCompact);
    if (ownsNavigationChrome && transparentHeader && !needsAppearanceUpdate) {
        // StoryPagesObjCViewController.m repairs a sibling's shared-bar theme without rebuilding transparent appearances on every layout.
        UINavigationBar *bar = navigation.navigationBar;
        id<UIViewControllerTransitionCoordinator> transition = self.transitionCoordinator ?: navigation.transitionCoordinator;
        BOOL checkItemOnly = transition != nil && self.isPhoneOrCompact && owner == self && owner.navigationItem.standardAppearance != nil;
        needsAppearanceUpdate = !checkItemOnly && bar.backgroundColor && CGColorGetAlpha(bar.backgroundColor.CGColor) > 0;
        UINavigationBarAppearance *std = checkItemOnly ? owner.navigationItem.standardAppearance : bar.standardAppearance;
        UINavigationBarAppearance *scrollEdge = checkItemOnly ? (owner.navigationItem.scrollEdgeAppearance ?: std) : (bar.scrollEdgeAppearance ?: std);
        UINavigationBarAppearance *compact = checkItemOnly ? (owner.navigationItem.compactAppearance ?: std) : (bar.compactAppearance ?: std);
        NSArray<UINavigationBarAppearance *> *appearances = @[std, scrollEdge, compact];
        for (UINavigationBarAppearance *appearance in appearances) {
            if (appearance.backgroundEffect || appearance.backgroundImage || appearance.shadowImage ||
                (appearance.backgroundColor && CGColorGetAlpha(appearance.backgroundColor.CGColor) > 0) ||
                (appearance.shadowColor && CGColorGetAlpha(appearance.shadowColor.CGColor) > 0)) {
                needsAppearanceUpdate = YES;
                break;
            }
        }
    }
    if (ownsNavigationChrome && needsAppearanceUpdate) [self updateReaderNavigationBarAppearance];
    [self updateNativeReaderHeaderScrolling];
    if (changed) {
        [self updateReaderBackgroundColor];
        [self updateStoryTitleNavigationButtons];
        [self updateStatusBarState];
        [self updatePopGestureForScrollOrientation];
        [self.currentPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
        [self.nextPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
        [self.previousPage updateContentInsetForNavigationBarAlpha:1 maintainVisualPosition:YES force:YES];
    }
}

- (void)updateReaderScrollEdgeEffects {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
    if (@available(iOS 26.0, *)) {
        BOOL independentArticleHeader = self.isPhone && !self.isPhoneOrCompact;
        UIScrollView *pager = self.scrollView;
        if (self.readerTopEdgeScrollView &&
            (!independentArticleHeader || self.readerTopEdgeScrollView != pager)) {
            self.readerTopEdgeScrollView.topEdgeEffect.hidden = self.previousReaderTopEdgeHidden;
            self.readerTopEdgeScrollView = nil;
        }
        if (independentArticleHeader && pager) {
            if (!self.readerTopEdgeScrollView) {
                self.readerTopEdgeScrollView = pager;
                self.previousReaderTopEdgeHidden = pager.topEdgeEffect.hidden;
            }
            // StoryPagesObjCViewController.m prevents the story-title navigation bar's edge blur from covering the independent article column.
            pager.topEdgeEffect.hidden = YES;
        }
    }
#endif
}

- (BOOL)hasHiddenReaderAncestor {
    DetailViewController *detail = appDelegate.detailViewController;
    // StoryPagesObjCViewController.m preserves the existing viewport as soon as the resolved layout excludes the reader, before Detail's next layout marks its host hidden.
    if (detail && self.parentViewController == detail && detail.showsStoryTitlesBesideTiledFeeds) return YES;
    for (UIView *view = self.viewIfLoaded; view; view = view.superview) {
        if (view.hidden || view.alpha <= 0.01) return YES;
    }
    return NO;
}

- (void)restoreNativeReaderHeaderScrolling {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
    if (@available(iOS 27.0, *)) {
        UIViewController *owner = self.nativeHeaderScrollOwner;
        if ([owner contentScrollViewForEdge:NSDirectionalRectEdgeTop] == self.nativeHeaderScrollView) {
            [owner setContentScrollView:self.previousHeaderScrollView forEdge:NSDirectionalRectEdgeTop];
        }
        if (owner.navigationItem.navigationBarMinimization == self.readerHeaderMinimization) {
            owner.navigationItem.navigationBarMinimization = (UIBarMinimization *)self.previousHeaderMinimization;
        }
    }
#endif
    self.nativeHeaderScrollOwner = nil;
    self.nativeHeaderScrollView = nil;
    self.previousHeaderScrollView = nil;
    self.previousHeaderMinimization = nil;
    self.readerHeaderMinimization = nil;
}

- (void)updateNativeReaderHeaderScrolling {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
    if (@available(iOS 27.0, *)) {
        UIViewController *owner = self.isPhoneOrCompact ? self : appDelegate.detailViewController;
        UINavigationController *navigation = self.navigationController;
        UIScrollView *article = self.currentPage.webView.scrollView;
        BOOL active = self.isPhoneOrCompact && self.isPhone && !self.useCustomToolbar && self.viewIfLoaded.window &&
            ![self hasHiddenReaderAncestor] && navigation.topViewController == owner &&
            !appDelegate.detailViewController.isDiscoverSitesVisible && article;
        if (!active || self.nativeHeaderScrollOwner != owner) [self restoreNativeReaderHeaderScrolling];
        if (!active) return;

        if (!self.nativeHeaderScrollOwner) {
            self.nativeHeaderScrollOwner = owner;
            self.previousHeaderScrollView = [owner contentScrollViewForEdge:NSDirectionalRectEdgeTop];
            self.previousHeaderMinimization = [owner.navigationItem.navigationBarMinimization copy];
            UIBarMinimization *configuration = [owner.navigationItem.navigationBarMinimization copy];
            configuration.minimizationBehavior = UIBarMinimizationBehaviorOnScrollDown;
            configuration.safeAreaAdjustment = UIBarMinimizationSafeAreaAdjustmentEnabled;
            configuration.restorationBehavior = UIBarMinimizationRestorationBehaviorAutomatic;
            owner.navigationItem.navigationBarMinimization = configuration;
            self.readerHeaderMinimization = owner.navigationItem.navigationBarMinimization;
        }
        // StoryPagesObjCViewController.m routes native header minimization to the selected article without hiding the independent side toolbar.
        if (self.nativeHeaderScrollView != article || [owner contentScrollViewForEdge:NSDirectionalRectEdgeTop] != article) {
            [owner setContentScrollView:article forEdge:NSDirectionalRectEdgeTop];
            self.nativeHeaderScrollView = article;
        }
    }
#endif
}

- (void)setNavigationBarHidden:(BOOL)hide {
    [self setNavigationBarHidden:hide alsoTraverse:NO];
}

- (void)setNavigationBarHidden:(BOOL)hide alsoTraverse:(BOOL)alsoTraverse {
    if (self.usesVerticalReaderToolbar) return;
//    #warning temporarily disabled hiding menubar
//    return;
    
    if (appDelegate.isMac || self.navigationController == nil || self.isNavigationBarFaded == hide || self.currentlyTogglingNavigationBar || !self.doneInitialDisplay) {
        return;
    }
    
    self.currentlyTogglingNavigationBar = YES;
    self.wasNavigationBarHidden = hide;
    self.isNavigationBarFaded = hide;
    self.navBarFadeAccumulator = hide ? 80.0 : 0.0;

    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    BOOL swipeEnabled = [[userPreferences stringForKey:@"story_detail_swipe_left_edge"]
                         isEqualToString:@"pop_to_story_list"];;
    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    navController.interactivePopGestureRecognizer.enabled = swipeEnabled;
    navController.interactivePopGestureRecognizer.delegate = nil;
    
    self.navigationController.navigationBar.userInteractionEnabled = !hide;
    
    if (alsoTraverse) {
        self.traversePinned = YES;
        self.traverseFloating = NO;
        
        if (!hide) {
            self.traverseBottomConstraint.constant = self.traverseBottomGap;
            [self.view layoutIfNeeded];
        }
    }

    [self.appDelegate.detailViewController adjustForAutoscroll];
    [self refreshCurrentPageChrome];
    
    if (alsoTraverse) {
        [self.view layoutIfNeeded];
        // Only show traverse controls when there's an active feed or folder
        BOOL hasFeedOrFolder = appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
        self.traverseView.alpha = (hide || !hasFeedOrFolder) ? 0 : 1;
        [self updateUITestTraverseFadeProbe];

        if (hide) {
            [self hideAutoscrollImmediately];
        }
    }
    
    if (!self.isHorizontal) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 0.5 * NSEC_PER_SEC),
                       dispatch_get_main_queue(), ^{
            [self reorientPages];
        });
    }
    
    if (self.isCustomToolbarActive) {
        CGFloat targetOffset = hide ? self.toolbarScrollHandler.toolbarHeight : 0;
        [UIView animateWithDuration:0.2 animations:^{
            [self setToolbarOffset:targetOffset];
        } completion:^(BOOL finished) {
            self.currentlyTogglingNavigationBar = NO;
            [self updateStatusBarState];
        }];
    } else {
        [UIView animateWithDuration:0.2 animations:^{
            [self setNavigationBarFadeAlpha:(hide ? 0.0 : 1.0)];
        } completion:^(BOOL finished) {
            self.currentlyTogglingNavigationBar = NO;
            [self updateStatusBarState];
        }];
    }
}

- (void)setNavigationBarFadeAlpha:(CGFloat)alpha {
    if (![NSThread isMainThread]) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [self setNavigationBarFadeAlpha:alpha];
        });
        return;
    }

    if (self.isPhone && !self.isPhoneOrCompact) {
        // StoryPagesObjCViewController.m leaves the expanded story-title header entirely under its own scroll view's control.
        _navigationBarFadeAlpha = 1;
        self.isNavigationBarFaded = NO;
        return;
    }

    CGFloat clampedAlpha = self.usesVerticalReaderToolbar ? 1 : MAX(0.0, MIN(1.0, alpha));
    if (self.isUpdatingNavigationBarFade) {
        return;
    }

    self.isUpdatingNavigationBarFade = YES;

    UIView *loadedView = self.viewIfLoaded;
    if (!loadedView || loadedView.window == nil) {
        // StoryPagesObjCViewController.m assigns the ivar directly inside the setter to avoid the reentry guard.
        _navigationBarFadeAlpha = clampedAlpha;
        self.isUpdatingNavigationBarFade = NO;
        [self updateUITestTraverseFadeProbe];
        return;
    }

    UINavigationController *navController = self.navigationController;
    if (!navController) {
        _navigationBarFadeAlpha = clampedAlpha;
        self.isUpdatingNavigationBarFade = NO;
        [self updateUITestTraverseFadeProbe];
        return;
    }

    if (fabs(_navigationBarFadeAlpha - clampedAlpha) < 0.001 &&
        self.isNavigationBarFaded == (clampedAlpha < 0.05)) {
        self.isUpdatingNavigationBarFade = NO;
        return;
    }
    _navigationBarFadeAlpha = clampedAlpha;
    navController.navigationBar.alpha = clampedAlpha;
    navController.navigationBar.userInteractionEnabled = clampedAlpha > 0.05;

    // Update content inset on all pages' web views so swiping between them is seamless
    // Current page: force update when transitioning from hidden to shown so content isn't clipped
    BOOL wasFaded = self.isNavigationBarFaded;
    [self.currentPage updateContentInsetForNavigationBarAlpha:clampedAlpha
                                       maintainVisualPosition:YES
                                                        force:NO];
    // Adjacent pages: always maintain visual position to keep them at correct scroll position
    [self.previousPage updateContentInsetForNavigationBarAlpha:clampedAlpha maintainVisualPosition:YES];
    [self.nextPage updateContentInsetForNavigationBarAlpha:clampedAlpha maintainVisualPosition:YES];

    if (self.isNavigationBarFaded) {
        self.isNavigationBarFaded = clampedAlpha < 0.10;  // must rise above 0.10 to unfade
    } else {
        self.isNavigationBarFaded = clampedAlpha < 0.03;  // must drop below 0.03 to fade
    }

    if (wasFaded != self.isNavigationBarFaded) {
        [self.currentPage updateFeedTitleGradientPosition];
        [self updateStatusBarState];
    }

    self.isUpdatingNavigationBarFade = NO;
    [self updateUITestTraverseFadeProbe];
}

#pragma mark - Custom Toolbar (Scroll-to-hide)

- (BOOL)isCustomToolbarActive {
    return !self.storyToolbar.hidden;
}

- (void)setToolbarOffset:(CGFloat)offset {
    CGFloat clamped = MAX(0, MIN(self.toolbarScrollHandler.toolbarHeight, offset));
    CGAffineTransform transform = CGAffineTransformMakeTranslation(0, -clamped);
    BOOL toolbarChanged = !CGAffineTransformEqualToTransform(self.storyToolbar.transform, transform);
    // StoryPagesObjCViewController.m is called after the scroll handler has already advanced its offset.
    if (self.toolbarScrollHandler.toolbarOffset != clamped) {
        [self.toolbarScrollHandler setOffset:clamped];
    }
    if (toolbarChanged) {
        self.storyToolbar.transform = transform;
        [self updateStatusBarState];
        // StoryDetailObjCViewController.m already updates this gradient for content scrolling.
        [self.currentPage updateFeedTitleGradientPosition];
        [self updateUITestTraverseFadeProbe];
    }

    // Keep adjacent pages in sync so there's no jump when swiping to them.
    // Only adjust pages that are at the top (not user-scrolled).
    StoryDetailViewController *adjacentPages[] = {self.nextPage, self.previousPage};
    for (NSUInteger index = 0; index < 2; index++) {
        StoryDetailViewController *page = adjacentPages[index];
        if (!page || page == self.currentPage) continue;
        UIScrollView *sv = page.webView.scrollView;
        CGFloat topRest = -sv.contentInset.top;
        CGFloat maxAdjustedTop = topRest + self.toolbarScrollHandler.toolbarHeight;
        CGFloat targetOffset = topRest + clamped;
        // Page is "at top" if within the toolbar adjustment range (topRest to topRest+toolbarHeight)
        if (sv.contentOffset.y <= maxAdjustedTop + 1) {
            // StoryPagesObjCViewController.m must still synchronize newly loaded pages when the toolbar is unchanged.
            BOOL pageOffsetChanged = sv.contentOffset.y != targetOffset;
            if (pageOffsetChanged) {
                sv.contentOffset = CGPointMake(sv.contentOffset.x, targetOffset);
            }
            if (pageOffsetChanged || toolbarChanged) {
                [page updateFeedTitleGradientPosition];
            }
        }
    }
}

- (void)updateStoryToolbarTitle {
    UIImage *titleImage = nil;
    NSString *titleText = nil;

    if (!appDelegate.storiesCollection.isSocialView) {
        if (appDelegate.storiesCollection.isSocialRiverView &&
            [appDelegate.storiesCollection.activeFolder isEqualToString:@"river_global"]) {
            titleImage = [UIImage imageNamed:@"global-shares"];
            titleText = [NBLocalization text:@"Global Shared Stories"];
        } else if (appDelegate.storiesCollection.isSocialRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"river_blurblogs"]) {
            titleImage = [UIImage imageNamed:@"all-shares"];
            titleText = [NBLocalization text:@"All Shared Stories"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"everything"]) {
            titleImage = [UIImage imageNamed:@"all-stories"];
            titleText = [NBLocalization text:@"All Site Stories"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"dashboard"]) {
            titleImage = [UIImage imageNamed:@"saved-stories"];
            titleText = [NBLocalization text:@"Dashboard"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
            titleImage = [UIImage imageNamed:@"ak-icon-infrequent.png"];
            titleText = [NBLocalization text:@"Infrequent Stories"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:well_read"]) {
            titleImage = [UIImage imageNamed:@"trending-well-read"];
            titleText = [NBLocalization text:@"Widely Read Stories"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:long_reads"]) {
            titleImage = [UIImage imageNamed:@"trending-long-reads"];
            titleText = [NBLocalization text:@"Long Reads"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"trending:good_reads"]) {
            titleImage = [UIImage systemImageNamed:@"star.fill"];
            titleText = [NBLocalization text:@"Good Reads"];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [TimelessReadsStore isTimelessFolder:appDelegate.storiesCollection.activeFolder]) {
            titleImage = [TimelessReadsStore folderIconFor:appDelegate.storiesCollection.activeFolder];
            titleText = [TimelessReadsStore folderTitleFor:appDelegate.storiesCollection.activeFolder];
        } else if (appDelegate.storiesCollection.isRiverView &&
                   [appDelegate.storiesCollection.activeFolder isEqualToString:@"daily_briefing"]) {
            titleImage = [UIImage imageNamed:@"briefing"];
            titleText = [NBLocalization text:@"Daily Briefing"];
        } else if (appDelegate.storiesCollection.isSavedView &&
                   appDelegate.storiesCollection.isHighlightsView) {
            titleImage = [UIImage imageNamed:@"highlights"];
            titleText = [NBLocalization text:@"Highlights"];
        } else if (appDelegate.storiesCollection.isSavedView &&
                   appDelegate.storiesCollection.activeSavedStoryTag) {
            titleImage = [UIImage imageNamed:@"tag.png"];
            titleText = appDelegate.storiesCollection.activeSavedStoryTag;
        } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
            titleImage = [UIImage imageNamed:@"g_icn_folder_widget.png"];
            titleText = [NBLocalization text:@"Widget Stories"];
        } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"read_stories"]) {
            titleImage = [UIImage imageNamed:@"indicator-unread"];
            titleText = [NBLocalization text:@"Read Stories"];
        } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"saved_searches"]) {
            titleImage = [UIImage imageNamed:@"search"];
            titleText = [NBLocalization text:@"Saved Searches"];
        } else if ([appDelegate.storiesCollection.activeFolder isEqualToString:@"saved_stories"]) {
            titleImage = [UIImage imageNamed:@"saved-stories"];
            titleText = [NBLocalization text:@"Saved Stories"];
        } else if (appDelegate.storiesCollection.isRiverView) {
            NSString *folderName = appDelegate.storiesCollection.activeFolder;
            NSDictionary *customIcon = appDelegate.dictFolderIcons[folderName];
            if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(22, 22)];
            }
            if (!titleImage) {
                titleImage = [UIImage imageNamed:@"folder-open"];
            }
            titleText = folderName;
        } else {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                                   [appDelegate.activeStory objectForKey:@"story_feed_id"]];
            NSDictionary *feed = [appDelegate getFeed:feedIdStr];
            NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
            if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(16, 16)];
            }
            if (!titleImage) {
                titleImage = [appDelegate getFavicon:feedIdStr];
            }
            titleText = [feed objectForKey:@"feed_title"];
        }
    } else {
        NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                               [appDelegate.storiesCollection.activeFeed objectForKey:@"id"]];
        NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
        if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
            titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(22, 22)];
        }
        if (!titleImage) {
            titleImage = [appDelegate getFavicon:feedIdStr];
            titleImage = [Utilities roundCorneredImage:titleImage radius:6];
        }
        titleText = [appDelegate.storiesCollection.activeFeed objectForKey:@"feed_title"];
    }

    [self.storyToolbar updateTitleWithImage:titleImage text:titleText];
}

#pragma mark - StoryToolbarDelegate

- (void)toolbarDidTapBack {
    [self.navigationController popViewControllerAnimated:YES];
}

- (void)toolbarDidTapStoryActions {
    [self openStoryActions:self.storyToolbar.storyActionsButton];
}

- (void)toolbarDidTapStyle {
    [self openStoryStyle:self.storyToolbar.styleButton];
}

- (void)toolbarDidTapSettings {
    [self toggleFontSize:self.storyToolbar.settingsButton];
}

- (void)toolbarDidTapBrowser {
    [self showOriginalSubview:self.storyToolbar.browserButton];
}

- (CGFloat)topInsetForNavigationBarAlpha:(CGFloat)alpha {
    if (self.usesVerticalReaderToolbar) {
        // StoryPagesObjCViewController.m excludes side-navigation spacing while retaining actual window protection.
        UIWindow *window = self.view.window;
        if (window) {
            CGFloat protectedTop = CGRectGetMinY(window.bounds) + window.safeAreaInsets.top;
            CGFloat readerTop = CGRectGetMinY([self.view convertRect:self.view.bounds toView:window]);
            return MAX(0, protectedTop - readerTop);
        }
        UIWindow *presentingWindow = (self.navigationController ?: (self.isPhoneOrCompact ? appDelegate.feedsNavigationController : nil)).viewIfLoaded.window;
        return presentingWindow ? presentingWindow.safeAreaInsets.top : self.view.safeAreaInsets.top;
    }
    if (!self.isPhoneOrCompact) {
        return 0;
    }

    // StoryPagesObjCViewController.m still uses the presenting window after WebKit leaves its host and before the page attaches.
    UIWindow *window = self.view.window ?: self.pendingPresentationPage.webView.window ?:
        appDelegate.feedsNavigationController.viewIfLoaded.window ?: appDelegate.detailViewController.view.window;

    // StoryPagesObjCViewController.m must respect a real window's zero inset in
    // landscape instead of replacing it with stale portrait or status bar geometry.
    CGFloat safeAreaTop;
    if (window) {
        safeAreaTop = window.safeAreaInsets.top;
    } else {
        safeAreaTop = self.view.safeAreaInsets.top;
        if (safeAreaTop <= 0) {
            safeAreaTop = 59;  // Fallback before any presentation window is available.
        }
    }

    // When custom toolbar is used (always on iPhone), content inset is always fixed at
    // safeAreaTop + toolbarHeight. This keeps insets stable during scroll (no jitter).
    // When toolbar is hidden and a new story loads, the initial scroll position is
    // adjusted instead (see setStoryFromScroll:).
    if (self.useCustomToolbar) {
        return safeAreaTop + self.toolbarScrollHandler.toolbarHeight;
    }

    UINavigationController *navController = self.navigationController;
    if (!navController) {
        return 0;
    }

    CGFloat navBarHeight = navController.navigationBar.frame.size.height;

    // When nav bar is fully visible (alpha=1), include full nav bar height
    // When nav bar is faded out (alpha=0), just include safe area top
    CGFloat navOffset = navBarHeight > 0.0 ? navBarHeight * alpha : 0.0;
    return safeAreaTop + navOffset;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldReceiveTouch:(UITouch *)touch {
    if (gestureRecognizer == self.fullScreenPopGesture ||
        gestureRecognizer == self.storyTitlesEdgeRevealGesture) {
        // StoryPagesObjCViewController.m yields touches starting in the bottom Home Indicator zone to system gestures.
        CGPoint location = [touch locationInView:self.view];
        if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:location.y
                                                               containerHeight:CGRectGetHeight(self.view.bounds)
                                                           bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
            return NO;
        }
    }
    return YES;
}

- (BOOL)gestureRecognizerShouldBegin:(UIGestureRecognizer *)gestureRecognizer {
    if (gestureRecognizer == self.fullScreenPopGesture) {
        // StoryPagesObjCViewController.m never begins full-screen back swipes from the bottom Home Indicator zone.
        CGPoint location = [gestureRecognizer locationInView:self.view];
        if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:location.y
                                                               containerHeight:CGRectGetHeight(self.view.bounds)
                                                           bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
            return NO;
        }
        UIPanGestureRecognizer *pan = (UIPanGestureRecognizer *)gestureRecognizer;
        CGPoint velocity = [pan velocityInView:self.view];
        // StoryPagesObjCViewController.m goes back with a swipe away from the leading edge, which is leftward in Arabic and Hebrew.
        CGFloat backVelocity = [StoryPagerDirection velocityAwayFromLeadingEdge:velocity rightToLeft:NBLocalization.isRightToLeft];
        if (backVelocity <= 0 || fabs(velocity.x) <= fabs(velocity.y)) {
            return NO;
        }
        UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
        return navController.viewControllers.count > 1;
    }

    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    if (gestureRecognizer == self.storyTitlesEdgeRevealGesture) {
        // StoryPagesObjCViewController.m lets UIKit track the native Duo primary overlay instead of committing a reveal at the first drag update.
        if (appDelegate.detailViewController.isDuoFullscreenReader) return NO;
        CGPoint location = [gestureRecognizer locationInView:self.view];
        if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:location.y
                                                               containerHeight:CGRectGetHeight(self.view.bounds)
                                                           bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
            return NO;
        }
        UIPanGestureRecognizer *pan = (UIPanGestureRecognizer *)gestureRecognizer;
        CGPoint velocity = [pan velocityInView:self.view];
        BOOL usesOverlay = appDelegate.splitViewController.splitBehavior == UISplitViewControllerSplitBehaviorOverlay;
        CGFloat revealVelocity = [StoryPagerDirection velocityAwayFromLeadingEdge:velocity rightToLeft:NBLocalization.isRightToLeft];
        if (revealVelocity <= 0 || fabs(velocity.x) <= fabs(velocity.y)) {
            return NO;
        }

        return [StorySidebarRevealGestureDecision shouldBeginLeadingEdgeStoryTitlesRevealWithUsesOverlay:usesOverlay
                                                                                             presentation:appDelegate.detailViewController.fullscreenSidebarPresentation
                                                                                         storyTitlesOnLeft:appDelegate.detailViewController.storyTitlesOnLeft
                                                                                         isPhoneOrCompact:self.isPhoneOrCompact];
    }

    if (gestureRecognizer == navController.interactivePopGestureRecognizer) {
        return navController.viewControllers.count > 1;
    }

    return YES;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldBeRequiredToFailByGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    return NO;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRecognizeSimultaneouslyWithGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    if (gestureRecognizer == self.fullScreenPopGesture) {
        return NO;
    }

    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    if (gestureRecognizer == navController.interactivePopGestureRecognizer) {
        return YES;
    }

    return NO;
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRequireFailureOfGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
    UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
    if (gestureRecognizer == navController.interactivePopGestureRecognizer) {
        if (otherGestureRecognizer == self.scrollView.panGestureRecognizer ||
            otherGestureRecognizer == self.currentPage.webView.scrollView.panGestureRecognizer) {
            return YES;
        }
    }
    
    return NO;
}

- (void)highlightButton:(UIButton *)b {
    if (![b isKindOfClass:[UIButton class]]) return;
    [b setHighlighted:YES];
}
- (void)unhighlightButton:(UIButton *)b {
    if (![b isKindOfClass:[UIButton class]]) return;
    [b setHighlighted:NO];
}

- (IBAction)beginTouchDown:(UIButton *)sender {
    [self performSelector:@selector(highlightButton:) withObject:sender afterDelay:0.0];
}

- (IBAction)endTouchDown:(UIButton *)sender {
    if (!sender) return;
    
    [self performSelector:@selector(unhighlightButton:) withObject:sender afterDelay:0.2];
}

- (BOOL)isPortraitOrientation {
    return UIInterfaceOrientationIsPortrait(self.view.window.windowScene.interfaceOrientation);
}

- (BOOL)isHorizontal {
    return [[[NSUserDefaults standardUserDefaults] objectForKey:@"scroll_stories_horizontally"] boolValue];
}

- (BOOL)isInlineGridStoryPager {
    // StoryPagesObjCViewController.m identifies inline iPad List/Magazine/Grid stories hosted inside FeedDetailGridView.
    return !self.isPhoneOrCompact && appDelegate.detailViewController.storyTitlesInGridView;
}

- (void)finishRetainingDuoSourceArticle {
    if (!self.retainsDuoSourceArticle) return;
    self.retainsDuoSourceArticle = NO;
    self.scrollView.scrollEnabled = self.duoPreviousPagerScrollEnabled;
}

- (BOOL)isDuoPagedReaderActive {
    return self.duoPagedReaderViewController != nil &&
           self.duoPagedReaderViewController.parentViewController == self &&
           (!self.duoPagedReaderViewController.view.hidden || self.isActivatingDuoPagedReader);
}

- (NSInteger)candidatePagedLayoutModeRaw {
    return [self candidatePagedLayoutMode];
}

- (NSInteger)activePagedLayoutModeRaw {
    if (!self.isDuoPagedReaderActive) return DuoPagedLayoutModeDisabled;
    return self.duoPagedReaderViewController.layoutMode;
}

- (DuoPagedLayoutMode)candidatePagedLayoutMode {
    DetailViewController *detail = appDelegate.detailViewController;
    BOOL isMac = NO;
#if TARGET_OS_MACCATALYST
    isMac = YES;
#endif
    BOOL isPad = (UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad);
    CGSize containerSize = self.isViewLoaded ? self.view.bounds.size : CGSizeZero;
    if ((containerSize.width <= 0 || containerSize.height <= 0) && self.isPhoneOrCompact) {
        UINavigationController *nav = self.navigationController ?: appDelegate.feedsNavigationController;
        containerSize = (nav.view.bounds.size.width > 0) ? nav.view.bounds.size : UIScreen.mainScreen.bounds.size;
    }
    return [DuoPagedReaderPreferences candidateLayoutModeWithIsMac:isMac
                                                   isDuoFullscreen:detail.isDuoFullscreenReader
                                                             isPad:isPad
                                                  isPhoneOrCompact:self.isPhoneOrCompact
                                                 isDiscoverVisible:detail.isDiscoverSitesVisible
                                                  isInlineGridCard:self.isInlineGridStoryPager
                                  areStoryTitlesVisibleBesideStory:detail.areStoryTitlesVisibleBesideStory
                                                     containerSize:containerSize];
}

- (DuoPagedLayoutMode)resolvedPagedLayoutModeWithHasStory:(BOOL)hasStory {
    DetailViewController *detail = appDelegate.detailViewController;
    BOOL isMac = NO;
#if TARGET_OS_MACCATALYST
    isMac = YES;
#endif
    BOOL isPad = (UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad);
    BOOL isDuoDevice = detail.canToggleDuoFullscreenReader;
    CGSize containerSize = self.isViewLoaded ? self.view.bounds.size : CGSizeZero;
    if ((containerSize.width <= 0 || containerSize.height <= 0) && self.isPhoneOrCompact) {
        UINavigationController *nav = self.navigationController ?: appDelegate.feedsNavigationController;
        containerSize = (nav.view.bounds.size.width > 0) ? nav.view.bounds.size : UIScreen.mainScreen.bounds.size;
    }
    return [DuoPagedReaderPreferences resolvedLayoutModeWithIsMac:isMac
                                                      isDuoDevice:isDuoDevice
                                                  isDuoFullscreen:detail.isDuoFullscreenReader
                                                            isPad:isPad
                                                 isPhoneOrCompact:self.isPhoneOrCompact
                                                isDiscoverVisible:detail.isDiscoverSitesVisible
                                                 isInlineGridCard:self.isInlineGridStoryPager
                                 areStoryTitlesVisibleBesideStory:detail.areStoryTitlesVisibleBesideStory
                                                         hasStory:hasStory
                                                    containerSize:containerSize
                                                         defaults:NSUserDefaults.standardUserDefaults];
}

- (BOOL)isPagedChromeImmersive {
    if (!self.isDuoPagedReaderActive) return NO;
    if (self.isInlineGridStoryPager) return NO;
    if (self.isPhoneOrCompact) return YES;
    return !appDelegate.detailViewController.areStoryTitlesVisibleBesideStory;
}

- (BOOL)prefersDuoStatusBarHidden {
    if (!self.isPagedChromeImmersive) return NO;
    if (!self.isViewLoaded || self.view.window == nil || [self hasHiddenReaderAncestor]) return NO;
    if (self.isPhoneOrCompact) {
        UINavigationController *nav = self.navigationController ?: appDelegate.feedsNavigationController;
        if (nav && nav.topViewController != self) return NO;
    }
    // StoryPagesObjCViewController.m always keeps the status bar (clock, cell, Wi-Fi) hidden in
    // immersive paged reading on Duo/iPad; only compact screens with a horizontal StoryToolbar
    // reveal the status bar while the HUD is shown.
    if (self.duoPagedReaderViewController.isHUDVisible && self.useCustomToolbar) return NO;
    return YES;
}

- (void)updateDuoStatusBarAppearanceAnimated:(BOOL)animated {
    [self updateStatusBarState];
    void (^apply)(void) = ^{
        [self setNeedsStatusBarAppearanceUpdate];
        [self.appDelegate.detailViewController setNeedsStatusBarAppearanceUpdate];
        [self.navigationController setNeedsStatusBarAppearanceUpdate];
        [self.appDelegate.splitViewController setNeedsStatusBarAppearanceUpdate];
        // StoryPagesObjCViewController.m explicitly reasserts non-deferred Home Bar and
        // vertical bar configuration whenever status bar visibility changes on iOS 27 Duo.
        [self setNeedsUpdateOfScreenEdgesDeferringSystemGestures];
        [self setNeedsUpdateOfHomeIndicatorAutoHidden];
        [self.appDelegate.detailViewController setNeedsUpdateOfScreenEdgesDeferringSystemGestures];
        [self.appDelegate.detailViewController setNeedsUpdateOfHomeIndicatorAutoHidden];
        [self.navigationController setNeedsUpdateOfScreenEdgesDeferringSystemGestures];
        [self.navigationController setNeedsUpdateOfHomeIndicatorAutoHidden];
        [self.appDelegate.splitViewController setNeedsUpdateOfScreenEdgesDeferringSystemGestures];
        [self.appDelegate.splitViewController setNeedsUpdateOfHomeIndicatorAutoHidden];
        [Utilities updateVerticalBarConfigurationForViewController:self.appDelegate.splitViewController];
    };
    if (animated && !ReaderMotion.reduceMotion) {
        [UIView animateWithDuration:0.2 animations:apply];
    } else {
        apply();
    }
}

- (void)applyDuoPagedHUDVisible:(BOOL)visible animated:(BOOL)animated {
    if (!self.isViewLoaded) return;

    // Inline Grid/Magazine/List cards never touch the outer navigation bar or status bar;
    // they only suppress the in-card traverseView while paged mode is active.
    if (self.isInlineGridStoryPager) {
        self.traverseView.hidden = self.isDuoPagedReaderActive;
        self.autoscrollView.hidden = self.isDuoPagedReaderActive;
        return;
    }

    // Compact iPhone / closed Duo custom StoryToolbar HUD (Kindle immersive fade-in / fade-out).
    if (self.useCustomToolbar) {
        if (!self.isDuoPagedReaderActive) {
            self.traverseView.hidden = NO;
            self.autoscrollView.hidden = NO;
            self.storyToolbar.hidden = NO;
            self.storyToolbar.alpha = 1.0;
            self.storyToolbar.transform = CGAffineTransformIdentity;
            self.storyToolbar.userInteractionEnabled = YES;
            [self.view bringSubviewToFront:self.storyToolbar];
            [self.view bringSubviewToFront:self.statusBarBackgroundView];
            [self updateStatusBarState];
            return;
        }
        self.traverseView.hidden = YES;
        self.autoscrollView.hidden = YES;
        if (self.storyToolbar) {
            [self.view bringSubviewToFront:self.storyToolbar];
        }
        if (self.statusBarBackgroundView) {
            [self.view bringSubviewToFront:self.statusBarBackgroundView];
        }
        if (visible) {
            [self updateStoryToolbarTitle];
            [self setNextPreviousButtons];
            [self setTextButton];
            [self.storyActionsToolbarButton update];
            self.storyToolbar.hidden = NO;
            self.storyToolbar.transform = CGAffineTransformIdentity;
            self.storyToolbar.userInteractionEnabled = YES;
            self.statusBarBackgroundView.hidden = NO;
        } else {
            self.storyToolbar.userInteractionEnabled = NO;
        }
        void (^applyAlpha)(void) = ^{
            self.storyToolbar.alpha = visible ? 1.0 : 0.0;
            self.statusBarBackgroundView.alpha = visible ? 1.0 : 0.0;
        };
        void (^finish)(BOOL) = ^(BOOL finished) {
            if (!visible && self.isDuoPagedReaderActive && !self.duoPagedReaderViewController.isHUDVisible) {
                self.storyToolbar.hidden = YES;
                self.statusBarBackgroundView.hidden = YES;
            }
        };
        if (animated && !ReaderMotion.reduceMotion) {
            [UIView animateWithDuration:0.22
                                  delay:0
                                options:UIViewAnimationOptionBeginFromCurrentState | UIViewAnimationOptionCurveEaseInOut
                             animations:applyAlpha
                             completion:finish];
        } else {
            applyAlpha();
            finish(YES);
        }
        return;
    }

    UINavigationController *navigation = self.navigationController ?: appDelegate.detailViewController.navigationController;
    UIViewController *owner = self.isPhoneOrCompact ? self : appDelegate.detailViewController;
    if (!navigation || navigation.topViewController != owner || [self hasHiddenReaderAncestor]) return;
    if (!self.isDuoPagedReaderActive) {
        self.traverseView.hidden = self.usesVerticalReaderToolbar;
        self.autoscrollView.hidden = self.usesVerticalReaderToolbar;
        if (self.usesVerticalReaderToolbar && navigation.toolbarHidden) {
            [navigation setToolbarHidden:NO animated:NO];
        }
        if (navigation.navigationBarHidden) {
            [navigation setNavigationBarHidden:NO animated:NO];
        }
        navigation.toolbar.alpha = 1.0;
        navigation.toolbar.userInteractionEnabled = YES;
        navigation.navigationBar.alpha = 1.0;
        navigation.navigationBar.userInteractionEnabled = YES;
        return;
    }

    self.traverseView.hidden = YES;
    self.autoscrollView.hidden = YES;
    BOOL immersive = self.isPagedChromeImmersive;
    BOOL shouldHideBars = !visible;

    if (self.usesVerticalReaderToolbar) {
        // Duo vertical side toolbar belongs exclusively to the story pane, so hide/show it in
        // both 2-up fullscreen and 1-up split; only hide the shared top navBar when immersive.
        if (visible) {
            navigation.toolbar.alpha = 1.0;
            navigation.toolbar.userInteractionEnabled = YES;
            navigation.navigationBar.alpha = 1.0;
            navigation.navigationBar.userInteractionEnabled = YES;
            [self setNextPreviousButtons];
            [self setTextButton];
            [self.storyActionsToolbarButton update];
            [self updateDuoFullscreenButton];
        }
        if (navigation.toolbarHidden != shouldHideBars) {
            [navigation setToolbarHidden:shouldHideBars animated:animated];
        }
        BOOL targetNavHidden = immersive ? shouldHideBars : NO;
        if (navigation.navigationBarHidden != targetNavHidden) {
            [navigation setNavigationBarHidden:targetNavHidden animated:animated];
        }
        navigation.toolbar.userInteractionEnabled = !shouldHideBars;
        navigation.navigationBar.userInteractionEnabled = !targetNavHidden;
        if (!targetNavHidden) {
            navigation.navigationBar.alpha = 1.0;
        }
    } else {
        // Standard iPad chrome: hide/show navigation bar only when full-screen immersive;
        // keep the shared navigation bar visible and interactive whenever Story Titles is split beside the story.
        BOOL targetNavHidden = immersive ? shouldHideBars : NO;
        if (!targetNavHidden) {
            navigation.navigationBar.alpha = 1.0;
            navigation.navigationBar.userInteractionEnabled = YES;
            [self setNextPreviousButtons];
            [self setTextButton];
            [self.storyActionsToolbarButton update];
        }
        if (navigation.navigationBarHidden != targetNavHidden) {
            [navigation setNavigationBarHidden:targetNavHidden animated:animated];
        }
        navigation.navigationBar.userInteractionEnabled = !targetNavHidden;
    }
}

- (void)changedDuoPagedMode {
    [self updateDuoPagedReaderMode];
}

// StoryPagesObjCViewController.m activates 1-up or 2-up paged book mode across iPhone, Duo, and iPad
// and seamlessly hands back to continuous scrolling (preserving reading fraction) when toggling
// Paged <-> Scroll or transitioning between 1-up and 2-up layouts.
- (void)updateDuoPagedReaderMode {
    [self updateDuoPagedReaderModeDeferringInitialOpen:NO];
}

// StoryPagesObjCViewController.m mounts the paged reader and updates chrome/paper backgrounds before
// unhiding pagedVC.view; deferInitialOpen avoids opening a placeholder story when
// preparePageForPresentation: is about to open the tapped story directly.
- (void)updateDuoPagedReaderModeDeferringInitialOpen:(BOOL)deferInitialOpen {
    if (!self.isViewLoaded || [self hasHiddenReaderAncestor]) return;
    DetailViewController *detail = appDelegate.detailViewController;
    BOOL hasStory = deferInitialOpen ||
                    self.isOpeningDuoPagedSelection ||
                    appDelegate.activeStory != nil ||
                    currentPage.hasStory ||
                    (self.duoPagedReaderViewController != nil && self.duoPagedReaderViewController.activeStoryLocation >= 0);
    DuoPagedLayoutMode targetMode = [self resolvedPagedLayoutModeWithHasStory:hasStory];
    BOOL shouldBeActive = (targetMode != DuoPagedLayoutModeDisabled);
    BOOL wasActive = self.isDuoPagedReaderActive;
    if (!shouldBeActive && wasActive &&
        UIApplication.sharedApplication.applicationState == UIApplicationStateBackground) {
        // StoryPagesObjCViewController.m preserves paged mode across transient background
        // multitasking/cover-screen snapshots so app switching never falls back to scrolling.
        return;
    }
    if (shouldBeActive == wasActive) {
        if (shouldBeActive && self.duoPagedReaderViewController.view.superview == self.view) {
            DuoPagedReaderViewController *pagedVC = self.duoPagedReaderViewController;
            if (pagedVC.layoutMode != targetMode) {
                [pagedVC applyLayoutMode:targetMode];
                [self updateReaderBackgroundColor];
                [appDelegate.detailViewController updateDuoFullBleedChrome];
                [appDelegate.splitViewController updateDuoFullBleedChrome];
                [self applyDuoPagedHUDVisible:pagedVC.isHUDVisible animated:NO];
                [self updateDuoStatusBarAppearanceAnimated:NO];
            }
            pagedVC.view.frame = self.view.bounds;
            self.scrollView.hidden = YES;
            if (self.useCustomToolbar) {
                if (self.storyToolbar) [self.view bringSubviewToFront:self.storyToolbar];
                if (self.statusBarBackgroundView) [self.view bringSubviewToFront:self.statusBarBackgroundView];
            }
        }
        return;
    }

    if (shouldBeActive) {
        // StoryPagesObjCViewController.m prefers the live active story over a stale or cleared
        // scrolling currentPage so reopening paged mode never rewinds back to story 0.
        NSInteger activeLocation = [appDelegate.storiesCollection locationOfActiveStory];
        NSString *activeHash = [appDelegate.activeStory[@"story_hash"] isKindOfClass:NSString.class]
            ? appDelegate.activeStory[@"story_hash"]
            : nil;
        BOOL currentPageMatchesActive = currentPage && currentPage.hasStory && currentPage.pageIndex >= 0 &&
            currentPage.activeStory != nil &&
            (activeHash.length == 0 || [currentPage.activeStoryId isEqualToString:activeHash]);
        NSInteger startLocation = (activeLocation >= 0)
            ? activeLocation
            : (currentPageMatchesActive ? currentPage.pageIndex : -1);
        if (startLocation < 0 && self.savedDuoPagedLocation >= 0 &&
            self.savedDuoPagedLocation < appDelegate.storiesCollection.storyLocationsCount) {
            startLocation = self.savedDuoPagedLocation;
        }
        if (startLocation < 0 && appDelegate.storiesCollection.storyLocationsCount > 0) {
            startLocation = 0;
        }
        BOOL matchesSavedPagedStory = (self.savedDuoPagedStoryHash.length > 0 &&
                                       activeHash.length > 0 &&
                                       [self.savedDuoPagedStoryHash isEqualToString:activeHash]);
        CGFloat liveScrollFraction = currentPageMatchesActive ? currentPage.currentScrollFraction : 0.0;
        CGFloat restoreFraction = (matchesSavedPagedStory && liveScrollFraction <= 0.001)
            ? self.savedDuoPagedFraction
            : liveScrollFraction;

        if (!self.duoPagedReaderViewController) {
            self.duoPagedReaderViewController = [[DuoPagedReaderViewController alloc] init];
            self.duoPagedReaderViewController.pagesController = self;
        }
        DuoPagedReaderViewController *pagedVC = self.duoPagedReaderViewController;
        [pagedVC applyLayoutMode:targetMode];
        // StoryPagesObjCViewController.m mounts the paged reader without implicit animation so
        // activating it inside a split-sidebar dismissal never zooms its frame from top-center,
        // and updates chrome/paper backgrounds before revealing pagedVC.view.
        [UIView performWithoutAnimation:^{
            if (pagedVC.parentViewController != self) {
                [self addChildViewController:pagedVC];
                pagedVC.view.hidden = YES;
                pagedVC.view.frame = self.view.bounds;
                pagedVC.view.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
                [self.view addSubview:pagedVC.view];
                [pagedVC didMoveToParentViewController:self];
            } else {
                pagedVC.view.hidden = YES;
                pagedVC.view.frame = self.view.bounds;
                [self.view bringSubviewToFront:pagedVC.view];
            }
            if (self.useCustomToolbar) {
                if (self.storyToolbar) [self.view bringSubviewToFront:self.storyToolbar];
                if (self.statusBarBackgroundView) [self.view bringSubviewToFront:self.statusBarBackgroundView];
            }
            [pagedVC applyTheme];
            self.isActivatingDuoPagedReader = YES;
            @try {
                [self updateReaderBackgroundColor];
                [self updateDuoPaperTextureOverlay];
                [appDelegate.detailViewController updateDuoFullBleedChrome];
                [appDelegate.splitViewController updateDuoFullBleedChrome];
                if (!self.isInlineGridStoryPager && !self.isPhoneOrCompact && appDelegate.detailViewController.isViewLoaded) {
                    [appDelegate.detailViewController.view layoutIfNeeded];
                }
                pagedVC.view.frame = self.view.bounds;
                [pagedVC.view layoutIfNeeded];
                self.scrollView.hidden = YES;
                pagedVC.view.hidden = NO;
            } @finally {
                self.isActivatingDuoPagedReader = NO;
            }
        }];
        [detail syncFoldStateToDuoPagedReader];
        [self updateDuoFullscreenNativeEdgePriority];
        UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
        if (self.isPhoneOrCompact) {
            if (navController.interactivePopGestureRecognizer) {
                [pagedVC requireFailureOf:navController.interactivePopGestureRecognizer];
            }
            if (self.fullScreenPopGesture) {
                [pagedVC requireFailureOf:self.fullScreenPopGesture];
            }
        }
        if (!deferInitialOpen) {
            if (startLocation >= 0) {
                if (matchesSavedPagedStory && liveScrollFraction <= 0.001) {
                    [pagedVC restoreStoryAtLocation:startLocation
                                          pageIndex:self.savedDuoPagedPageIndex
                                   fallbackFraction:restoreFraction
                                            hideHUD:YES];
                } else {
                    [pagedVC openStoryAtLocation:startLocation restoreFraction:restoreFraction hideHUD:YES];
                }
            } else {
                [pagedVC setHUDVisible:NO animated:NO];
            }
        }
        [self setNextPreviousButtons];
        [self setTextButton];
        [self.storyActionsToolbarButton update];
        [self updateDuoStatusBarAppearanceAnimated:!deferInitialOpen];
    } else {
        DuoPagedReaderViewController *pagedVC = self.duoPagedReaderViewController;
        NSInteger exitLocation = pagedVC ? pagedVC.activeStoryLocation : -1;
        CGFloat exitFraction = pagedVC ? pagedVC.activeReadingFraction : 0.0;
        if (pagedVC && exitLocation >= 0) {
            self.savedDuoPagedStoryHash = pagedVC.activeStoryHash ?: appDelegate.activeStory[@"story_hash"];
            self.savedDuoPagedLocation = exitLocation;
            self.savedDuoPagedPageIndex = pagedVC.activePageIndexInStory;
            self.savedDuoPagedFraction = exitFraction;
        }
        [pagedVC deactivateAndRestoreChrome];
        pagedVC.view.hidden = YES;
        self.scrollView.hidden = NO;
        [self applyDuoPagedHUDVisible:YES animated:NO];
        [self updateReaderBackgroundColor];
        [self updateDuoPaperTextureOverlay];
        [appDelegate.detailViewController updateDuoFullBleedChrome];
        [appDelegate.splitViewController updateDuoFullBleedChrome];
        [self updateDuoStatusBarAppearanceAnimated:YES];
        if (exitLocation >= 0 && exitLocation < appDelegate.storiesCollection.storyLocationsCount) {
            // StoryPagesObjCViewController.m realigns directly to exitLocation instead of calling changePage: -> setStoryFromScroll,
            // which can clobber appDelegate.activeStory back to story 0 when scrollView.contentSize is stale during collapse.
            if (currentPage && (!currentPage.hasStory || currentPage.pageIndex != exitLocation)) {
                [self immediatelyRealignPagesForPageIndex:exitLocation];
            }
            if (currentPage) {
                [currentPage restoreScrollFraction:exitFraction];
            }
        }
        [self updateReaderToolbarPresentation];
    }
}

- (void)resetPages {
    if (self.duoPagedReaderViewController && !appDelegate.detailViewController.isBrowsingDuoFullscreenSources) {
        self.savedDuoPagedStoryHash = nil;
        self.savedDuoPagedLocation = -1;
        self.savedDuoPagedPageIndex = 0;
        self.savedDuoPagedFraction = 0.0;
        [self.duoPagedReaderViewController resetAllPages];
    }
    StoryDetailViewController *displayedPage = (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryController.hasStory)
        ? self.duoPagedReaderViewController.activeStoryController
        : currentPage;
    BOOL retainCurrentArticle = appDelegate.detailViewController.isBrowsingDuoFullscreenSources &&
        self.parentViewController == appDelegate.detailViewController && displayedPage.hasStory &&
        ![self hasHiddenReaderAncestor];
    if (retainCurrentArticle && !self.retainsDuoSourceArticle) {
        self.duoPreviousPagerScrollEnabled = self.scrollView.scrollEnabled;
        self.retainsDuoSourceArticle = YES;
        self.scrollView.scrollEnabled = NO;
    } else if (!retainCurrentArticle) {
        [self finishRetainingDuoSourceArticle];
    }
    // StoryPagesObjCViewController.m retires the outgoing feed's gesture before reset layout can deliver more offset callbacks.
    self.isDraggingScrollview = NO;
    self.scrollingToPage = -1;
    [self cancelPendingStoryPresentation];
    if (retainCurrentArticle) {
        appDelegate.activeStory = displayedPage.activeStory;
        // StoryPagesObjCViewController.m retains the mounted document and action context while Duo's overlay loads another source.
        for (StoryDetailViewController *neighbor in @[nextPage, previousPage]) {
            neighbor.activeStory = nil;
            [neighbor clearStory];
            [neighbor hideStory];
            neighbor.pageIndex = -2;
        }
        return;
    }
    appDelegate.detailViewController.navigationItem.titleView = nil;

    BOOL allowsArticleScrolling = appDelegate.detailViewController.isPhoneOrCompact ||
        !appDelegate.detailViewController.storyTitlesInGridView;
    currentPage.webView.scrollView.scrollEnabled = allowsArticleScrolling;
    nextPage.webView.scrollView.scrollEnabled = allowsArticleScrolling;
    previousPage.webView.scrollView.scrollEnabled = allowsArticleScrolling;
    self.scrollView.scrollEnabled = allowsArticleScrolling || self.isHorizontal;

    currentPage.activeStory = nil;
    nextPage.activeStory = nil;
    previousPage.activeStory = nil;

    [currentPage clearStory];
    [nextPage clearStory];
    [previousPage clearStory];
    
    [currentPage hideStory];

    CGRect bounds = self.scrollView.bounds;
    self.scrollView.contentSize = bounds.size;
    
//    NSLog(@"Pages are at: %f / %f / %f (%@)", previousPage.view.frame.origin.x, currentPage.view.frame.origin.x, nextPage.view.frame.origin.x, NSStringFromCGRect(frame));
    CGRect scrollBounds = self.scrollView.bounds;
    currentPage.view.frame = scrollBounds;
    nextPage.view.frame = scrollBounds;
    previousPage.view.frame = scrollBounds;

    currentPage.pageIndex = -2;
    nextPage.pageIndex = -2;
    previousPage.pageIndex = -2;
}

- (void)hidePages {
    [self cancelPendingStoryPresentation];
    if (!self.retainsDuoSourceArticle) [currentPage hideStory];
    [nextPage hideStory];
    [previousPage hideStory];
}

- (void)refreshPages {
    if (self.retainsDuoSourceArticle) { [self reorientPages]; return; }
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController reassertActiveSpreadLayout];
        return;
    }
    if (self.pendingPresentationPage) {
        self.refreshAfterStorySelection = YES;
        return;
    }
    if (![StoryPageRefreshDecision shouldBeginRefreshWithIsRefreshInProgress:self.isRefreshingPages]) {
        return;
    }

    self.isRefreshingPages = YES;
    @try {
        // StoryPagesObjCViewController.m resolves the real active/saved story location when legacy currentPage
        // is empty (such as during a compact collapse from Duo 2-up mode) so refreshPages never jumps to story 0.
        NSInteger pageIndex = (currentPage && currentPage.hasStory && currentPage.pageIndex >= 0)
            ? currentPage.pageIndex
            : [appDelegate.storiesCollection locationOfActiveStory];
        if (pageIndex < 0 && self.savedDuoPagedLocation >= 0 &&
            self.savedDuoPagedLocation < appDelegate.storiesCollection.storyLocationsCount) {
            pageIndex = self.savedDuoPagedLocation;
        }
        [self resizeScrollView];
        [appDelegate adjustStoryDetailWebView];
        if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) {
            [self reorientPages];
            return;
        }
        if (pageIndex >= 0) {
            currentPage.pageIndex = -2;
            nextPage.pageIndex = -2;
            previousPage.pageIndex = -2;
            [self changePage:pageIndex animated:NO];
        }
        [MBProgressHUD hideHUDForView:self.view animated:YES];
        [self hideNotifier];
        //    self.scrollView.contentOffset = CGPointMake(self.scrollView.frame.size.width * currentPage.pageIndex, 0);
    } @finally {
        self.isRefreshingPages = NO;
    }
}

- (void)preserveCurrentPageAtLocation:(NSInteger)location {
    if (self.currentPage.pageIndex == location) return;
    [self relayoutPagesKeepingCurrentPageAtLocation:location];
}

// StoryPagesObjCViewController.m lays the neighbors and scroll size out again for a story list that changed around
// the open article, even when the article's own location didn't move, and keeps the article as it is.
- (void)relayoutPagesKeepingCurrentPageAtLocation:(NSInteger)location {
    if (location < 0 || location >= appDelegate.storiesCollection.storyLocationsCount || !self.currentPage) return;
    self.isRepositioningFirstPage = YES;
    // StoryPagesObjCViewController.m moves the existing rendered page without invoking its story-loading path.
    self.currentPage.pageIndex = location;
    [self resizeScrollView];
    [self applyNewIndex:location pageController:self.currentPage supressRedraw:YES];
    CGRect bounds = self.scrollView.bounds;
    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    CGPoint offset = self.scrollView.contentOffset;
    if (self.isHorizontal) offset.x = [self pageOffsetForIndex:location pageAmount:bounds.size.width axisInset:axisInset];
    else offset.y = [self pageOffsetForIndex:location pageAmount:bounds.size.height axisInset:axisInset];
    [self.scrollView setContentOffset:offset animated:NO];
    if (self.previousPage) [self applyNewIndex:location - 1 pageController:self.previousPage];
    if (self.nextPage) [self applyNewIndex:location + 1 pageController:self.nextPage];
    self.isRepositioningFirstPage = NO;
}

- (void)reorientPages {
    if ([self hasHiddenReaderAncestor]) return;
    BOOL wasRepositioning = self.isRepositioningFirstPage;
    self.isRepositioningFirstPage = YES;
    @try {
        // StoryPagesObjCViewController.m keeps resize/clamping callbacks from treating an old offset at the new width as a story selection.
        NSInteger currentIndex = currentPage.pageIndex;
        [self resizeScrollView];

        [self applyNewIndex:currentIndex-1 pageController:previousPage supressRedraw:YES];
        [self applyNewIndex:currentIndex+1 pageController:nextPage supressRedraw:YES];
        [self applyNewIndex:currentIndex pageController:currentPage supressRedraw:YES];

        CGRect frame = self.scrollView.bounds;
        CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];

        if (self.isHorizontal) {
            frame.origin.x = [self pageOffsetForIndex:currentIndex
                                           pageAmount:frame.size.width
                                            axisInset:axisInset];
            frame.origin.y = 0;
        } else {
            frame.origin.x = 0;
            frame.origin.y = [self pageOffsetForIndex:currentIndex
                                           pageAmount:frame.size.height
                                            axisInset:axisInset];
        }

        [self.scrollView scrollRectToVisible:frame animated:NO];
    } @finally {
        self.isRepositioningFirstPage = wasRepositioning;
    }
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [self hideNotifier];
    
    // StoryPagesObjCViewController.m preserves the live article offset when returning from an image or other overlay.
    // Actual viewport changes restore their captured position in StoryDetailObjCViewController.m.
}

- (void)refreshHeaders {
    if (self.retainsDuoSourceArticle) {
        if ([appDelegate.activeStory[@"story_hash"] isEqualToString:currentPage.activeStoryId]) {
            currentPage.activeStory = [appDelegate.activeStory mutableCopy];
        }
        [currentPage refreshHeader];
        [currentPage refreshSideOptions];
        return;
    }
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController refreshHeaders];
        return;
    }
    [currentPage setActiveStoryAtIndex:[appDelegate.storiesCollection
                                        indexOfStoryId:currentPage.activeStoryId]];
    [nextPage setActiveStoryAtIndex:[appDelegate.storiesCollection
                                     indexOfStoryId:nextPage.activeStoryId]];
    [previousPage setActiveStoryAtIndex:[appDelegate.storiesCollection
                                         indexOfStoryId:previousPage.activeStoryId]];

    [currentPage refreshHeader];
    [nextPage refreshHeader];
    [previousPage refreshHeader];

    [currentPage refreshSideOptions];
    [nextPage refreshSideOptions];
    [previousPage refreshSideOptions];
}

- (void)resizeScrollView {
    if ([self hasHiddenReaderAncestor]) return;
    NSInteger storyCount = appDelegate.storiesCollection.storyLocationsCount;
    if (self.retainsDuoSourceArticle || [appDelegate.feedDetailViewController hasRetainedFirstPageStory]) storyCount = MAX(storyCount, currentPage.pageIndex + 2);
	if (storyCount == 0) {
		storyCount = 1;
	}
    
    if (self.isHorizontal) {
        self.scrollView.contentSize = CGSizeMake(self.scrollView.bounds.size.width
                                                 * storyCount,
                                                 self.scrollView.bounds.size.height);
    } else {
        self.scrollView.contentSize = CGSizeMake(self.scrollView.bounds.size.width,
                                                 self.scrollView.bounds.size.height
                                                 * storyCount);
    }
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController handleStoryListUpdated];
    }
}

- (BOOL)isPhoneOrCompact {
    if (appDelegate.detailViewController) return appDelegate.detailViewController.isPhoneOrCompact;
    return self.isPhone || appDelegate.isCompactWidth;
}

- (void)updateAutoscrollButtons {
    self.autoscrollBackgroundImageView.image = [[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"traverse_background.png"]];
    
    [self.autoscrollDisableButton setBackgroundImage:[[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"autoscroll_off.png"]]  forState:UIControlStateNormal];
    
    if (self.autoscrollActive) {
        [self.autoscrollPauseResumeButton setBackgroundImage:[[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"autoscroll_pause.png"]]  forState:UIControlStateNormal];
    } else {
        [self.autoscrollPauseResumeButton setBackgroundImage:[[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"autoscroll_resume.png"]]  forState:UIControlStateNormal];
    }
    
    [self.autoscrollSlowerButton setBackgroundImage:[[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"autoscroll_slower.png"]]  forState:UIControlStateNormal];
    [self.autoscrollFasterButton setBackgroundImage:[[ThemeManager themeManager] themedImage:[UIImage imageNamed:@"autoscroll_faster.png"]]  forState:UIControlStateNormal];
    if (self.verticalAutoscrollButton) {
        BOOL hideAutoscroll = !self.autoscrollAvailable;
        if (self.verticalAutoscrollButton.hidden != hideAutoscroll) {
            self.verticalAutoscrollButton.hidden = hideAutoscroll;
        }
        BOOL menuActive = self.autoscrollActive;
        NSString *menuLanguage = [NBLocalization resolvedLanguage];
        if (!self.hasAppliedVerticalAutoscrollMenu ||
            self.appliedVerticalAutoscrollMenuActive != menuActive ||
            ![self.appliedVerticalAutoscrollMenuLanguage isEqualToString:menuLanguage]) {
            self.hasAppliedVerticalAutoscrollMenu = YES;
            self.appliedVerticalAutoscrollMenuActive = menuActive;
            self.appliedVerticalAutoscrollMenuLanguage = menuLanguage;
            __weak typeof(self) weakSelf = self;
            UIAction *pause = [UIAction actionWithTitle:menuActive ? [NBLocalization text:@"Pause"] : [NBLocalization text:@"Resume"]
                                                 image:[UIImage systemImageNamed:menuActive ? @"pause" : @"play"]
                                            identifier:nil handler:^(__kindof UIAction *action) { [weakSelf autoscrollPauseResume:nil]; }];
            UIAction *slower = [UIAction actionWithTitle:[NBLocalization text:@"Slower"] image:[UIImage systemImageNamed:@"tortoise"]
                                             identifier:nil handler:^(__kindof UIAction *action) { [weakSelf autoscrollSlower:nil]; }];
            UIAction *faster = [UIAction actionWithTitle:[NBLocalization text:@"Faster"] image:[UIImage systemImageNamed:@"hare"]
                                             identifier:nil handler:^(__kindof UIAction *action) { [weakSelf autoscrollFaster:nil]; }];
            UIAction *stop = [UIAction actionWithTitle:[NBLocalization text:@"Stop autoscroll"] image:[UIImage systemImageNamed:@"stop"]
                                           identifier:nil handler:^(__kindof UIAction *action) { [weakSelf autoscrollDisable:nil]; }];
            self.verticalAutoscrollButton.menu = [UIMenu menuWithTitle:[NBLocalization text:@"Autoscroll"] children:@[pause, slower, faster, stop]];
        }
    }
}

- (void)updateTraverseBackground {
    [self.traverseBar updateTheme];
    self.bottomSize.backgroundColor = UIColorFromRGB(NEWSBLUR_WHITE_COLOR);
}

- (void)updateReaderNavigationBarAppearance {
    UINavigationController *navigation = self.navigationController;
    UIViewController *owner = self.isPhoneOrCompact ? self : appDelegate.detailViewController;
    if (!navigation || navigation.topViewController != owner || [self hasHiddenReaderAncestor] || appDelegate.detailViewController.isDiscoverSitesVisible) return;
    BOOL vertical = self.usesVerticalReaderToolbar;
    BOOL transparentHeader = vertical || (self.isPhone && !self.isPhoneOrCompact);
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);
    navigation.navigationBar.tintColor = toolbarButtonTint;
    navigation.navigationBar.barTintColor = [UINavigationBar appearance].barTintColor;
    navigation.navigationBar.backgroundColor = transparentHeader ? UIColor.clearColor : [UINavigationBar appearance].backgroundColor;
    navigation.navigationBar.barStyle = ThemeManager.shared.isDarkTheme ? UIBarStyleBlack : UIBarStyleDefault;
    if (@available(iOS 13.0, *)) {
        UINavigationBarAppearance *horizontalAppearance = self.horizontalReaderNavigationAppearance ?: navigation.navigationBar.standardAppearance;
        UINavigationBarAppearance *appearance = [horizontalAppearance copy];
        if (!appearance) {
            appearance = [[UINavigationBarAppearance alloc] init];
        }
        if (transparentHeader) {
            // StoryPagesObjCViewController.m leaves the article column unobscured while the independent title column draws its own background.
            if (!self.horizontalReaderNavigationAppearance) self.horizontalReaderNavigationAppearance = [appearance copy];
            [appearance configureWithTransparentBackground];
        } else {
            appearance.backgroundColor = navigation.navigationBar.barTintColor;
        }

        UIBarButtonItemAppearance *buttonAppearance = [[UIBarButtonItemAppearance alloc] init];
        NSDictionary *textAttributes = @{NSForegroundColorAttributeName: toolbarButtonTint};
        [buttonAppearance.normal setTitleTextAttributes:textAttributes];
        [buttonAppearance.highlighted setTitleTextAttributes:textAttributes];
        [buttonAppearance.disabled setTitleTextAttributes:textAttributes];
        appearance.buttonAppearance = buttonAppearance;
        appearance.backButtonAppearance = buttonAppearance;
        appearance.doneButtonAppearance = buttonAppearance;
        appearance.titleTextAttributes = [UINavigationBar appearance].titleTextAttributes;
        
        if (!transparentHeader) self.horizontalReaderNavigationAppearance = [appearance copy];
        if (self.isPhoneOrCompact && owner == self) {
            // StoryPagesObjCViewController.m assigns its own navigationItem appearance so UIKit cross-fades cleanly
            // with FeedDetail during interactive swipe-back instead of flashing an opaque bar over the header.
            owner.navigationItem.standardAppearance = appearance;
            owner.navigationItem.scrollEdgeAppearance = appearance;
            owner.navigationItem.compactAppearance = appearance;
            if (@available(iOS 15.0, *)) owner.navigationItem.compactScrollEdgeAppearance = appearance;
        }
        id<UIViewControllerTransitionCoordinator> transition = self.transitionCoordinator ?: navigation.transitionCoordinator;
        BOOL deferSharedBarUpdate = transition != nil && self.isPhoneOrCompact && owner == self;
        void (^applySharedBar)(UINavigationBar *) = ^(UINavigationBar *targetBar) {
            targetBar.standardAppearance = appearance;
            targetBar.scrollEdgeAppearance = appearance;
            targetBar.compactAppearance = appearance;
            if (@available(iOS 15.0, *)) targetBar.compactScrollEdgeAppearance = appearance;
        };
        if (deferSharedBarUpdate) {
            __weak typeof(self) weakSelf = self;
            [transition animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
                __strong typeof(weakSelf) strongSelf = weakSelf;
                if (!strongSelf || context.isCancelled || strongSelf.navigationController.topViewController != strongSelf) {
                    return;
                }
                applySharedBar(strongSelf.navigationController.navigationBar);
            }];
        } else {
            applySharedBar(navigation.navigationBar);
        }
    }
}

- (void)updateReaderBackgroundColor {
    if (self.isDuoPagedReaderActive) {
        self.view.backgroundColor = [DuoPagedReaderPreferences paperColor];
        return;
    }
    // StoryPagesObjCViewController.m extends the app header theme under native side controls without painting a horizontal bar.
    self.view.backgroundColor = self.usesVerticalReaderToolbar ?
        UIColorFromLightSepiaMediumDarkRGB(0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222) :
        UIColorFromLightDarkRGB(0xe0e0e0, 0x111111);
}

- (void)updateTheme {
    [super updateTheme];

    [self applyToolbarButtonTint];
    [self updateReaderNavigationBarAppearance];
    [self updateReaderBackgroundColor];
    [self updateDuoPaperTextureOverlay];
    [appDelegate.detailViewController updateDuoFullBleedChrome];
    [appDelegate.splitViewController updateDuoFullBleedChrome];
    
    [self updateAutoscrollButtons];
    [self updateTraverseBackground];
    [self setNextPreviousButtons];
    [self setTextButton];
    [self updateStoriesTheme];
    [self updateStatusBarTheme];
    [self.storyToolbar updateTheme];
    self.statusBarBackgroundView.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222);
}

- (void)applyToolbarButtonTint {
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);

    fontSettingsButton.tintColor = toolbarButtonTint;
    self.styleBarButton.tintColor = toolbarButtonTint;
    self.styleBarButton.customView.tintColor = toolbarButtonTint;
    originalStoryButton.tintColor = toolbarButtonTint;
    markReadBarButton.tintColor = toolbarButtonTint;
    BOOL sameFullScreenTint = (self.temporaryFullScreenButton.tintColor == toolbarButtonTint) ||
        [self.temporaryFullScreenButton.tintColor isEqual:toolbarButtonTint];
    if (!sameFullScreenTint) {
        self.temporaryFullScreenButton.tintColor = toolbarButtonTint;
    }
    self.subscribeButton.tintColor = toolbarButtonTint;
    for (UIBarButtonItem *item in self.verticalReaderToolbarItems) {
        BOOL sameTint = (item.tintColor == toolbarButtonTint) || [item.tintColor isEqual:toolbarButtonTint];
        if (!sameTint) {
            item.tintColor = toolbarButtonTint;
        }
    }
    UIButton *settingsButton = (UIButton *)fontSettingsButton.customView;
    if ([settingsButton isKindOfClass:[UIButton class]]) {
        settingsButton.tintColor = toolbarButtonTint;
    }
    UIButton *originalButton = (UIButton *)originalStoryButton.customView;
    if ([originalButton isKindOfClass:[UIButton class]]) {
        originalButton.tintColor = toolbarButtonTint;
    }
    UIButton *markReadButton = (UIButton *)markReadBarButton.customView;
    if ([markReadButton isKindOfClass:[UIButton class]]) {
        markReadButton.tintColor = toolbarButtonTint;
    }
    self.navigationController.navigationBar.tintColor = toolbarButtonTint;
    self.navigationController.toolbar.tintColor = toolbarButtonTint;
    // StoryPagesObjCViewController.m: keep the Story Actions icon/tint in sync with active Listen playback.
    [self.storyActionsToolbarButton update];
}

// allow keyboard commands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

#pragma mark -
#pragma mark State Restoration

- (void)encodeRestorableStateWithCoder:(NSCoder *)coder {
    [super encodeRestorableStateWithCoder:coder];
    
    [coder encodeObject:currentPage.activeStoryId forKey:@"current_story_id"];
    
    if (!appDelegate.feedDetailViewController.isMarkReadManually) {
        [appDelegate.storiesCollection toggleStoryUnread];
        self.temporarilyMarkedUnread = YES;
    }
}

- (void)decodeRestorableStateWithCoder:(NSCoder *)coder {
    [super decodeRestorableStateWithCoder:coder];
    
    self.restoringStoryId = [coder decodeObjectOfClass:[NSString class] forKey:@"current_story_id"];
}

- (void)restorePage {
    if (self.restoringStoryId.length > 0) {
        NSInteger pageIndex = [appDelegate.storiesCollection indexOfStoryId:self.restoringStoryId];
        
        if (pageIndex >= 0) {
            [self changePage:pageIndex animated:NO];
        } else if (!self.isPhoneOrCompact) {
            // If the story can't be found, don't show anything; uncomment this to instead show the first unread story:
//            [self doNextUnreadStory:nil];
        } else {
            [appDelegate hideStoryDetailView];
        }
        
        self.restoringStoryId = nil;
    }
}

#pragma mark -
#pragma mark Side scroll view

- (void)applyNewIndex:(NSInteger)newIndex
       pageController:(StoryDetailViewController *)pageController {
    [self applyNewIndex:newIndex pageController:pageController supressRedraw:NO];
}

- (void)applyNewIndex:(NSInteger)newIndex
       pageController:(StoryDetailViewController *)pageController
        supressRedraw:(BOOL)suppressRedraw {
    // StoryPagesObjCViewController.m keeps normal neighbor/layout callbacks from replacing the staged selection.
    if ((pageController == self.pendingPresentationPage && self.storyPreparationHost) ||
        (pageController == self.pendingIntermediatePage && self.storyIntermediatePreparationHost) ||
        [self.storySelectionTransitionPages containsObject:pageController]) return;
    if (pageController == self.pendingPresentationPage && self.pendingPresentationOpenedEarly) {
        // StoryPagesObjCViewController.m allows native entrance/rotation layout without restarting the hidden document.
        newIndex = pageController.pageIndex;
        suppressRedraw = YES;
    }
    BOOL retainedCurrentPage = pageController && pageController == currentPage &&
        (self.retainsDuoSourceArticle || [appDelegate.feedDetailViewController hasRetainedFirstPageStory]);
    if (self.retainsDuoSourceArticle && pageController != currentPage) return;
    if (retainedCurrentPage) {
        // StoryPagesObjCViewController.m updates a retained article's frame without hiding or reloading its current web content.
        newIndex = currentPage.pageIndex;
        suppressRedraw = YES;
    }
	NSInteger pageCount = [[appDelegate.storiesCollection activeFeedStoryLocations] count];
	BOOL outOfBounds = !retainedCurrentPage && (newIndex >= pageCount || newIndex < 0);
    
	if (!outOfBounds) {
        CGRect pageFrame = pageController.view.bounds;
        if (self.isHorizontal) {
            pageFrame.origin.y = 0;
            pageFrame.origin.x = CGRectGetWidth(self.scrollView.bounds) * newIndex;
        } else {
            pageFrame.origin.y = CGRectGetHeight(self.scrollView.bounds) * newIndex;
            pageFrame.origin.x = 0;
        }
        pageFrame.size.height = CGRectGetHeight(self.scrollView.bounds);
        pageFrame.size.width = CGRectGetWidth(self.scrollView.bounds);
        
        if (self.currentlyTogglingNavigationBar && !self.isNavigationBarHidden) {
            pageFrame.size.height -= 20.0;
        }
        
        pageController.view.hidden = NO;
		pageController.view.frame = pageFrame;
	} else {
//        NSLog(@"Out of bounds: was %@, now %@", @(pageController.pageIndex), @(newIndex));
		CGRect pageFrame = pageController.view.bounds;
        if (self.isHorizontal) {
            pageFrame.origin.x = CGRectGetWidth(self.scrollView.bounds) * newIndex;
            pageFrame.origin.y = CGRectGetHeight(self.scrollView.bounds);
        } else {
            pageFrame.origin.x = 0;
            pageFrame.origin.y = CGRectGetHeight(self.scrollView.bounds) * newIndex;
        }
        pageFrame.size.height = CGRectGetHeight(self.scrollView.bounds);
        pageFrame.size.width = CGRectGetWidth(self.scrollView.bounds);
        pageController.view.hidden = YES;
		pageController.view.frame = pageFrame;
	}
//    NSLog(@"---> Story page control orient page: %@ (%@-%@)", NSStringFromCGRect(self.scrollView.bounds), @(pageController.pageIndex), suppressRedraw ? @"supress" : @"redraw");

    if (suppressRedraw) return;

    NSString *previousStoryId = pageController.activeStoryId;
    BOOL hadRenderedStory = pageController.hasStory;
    pageController.pageIndex = newIndex;
//    NSLog(@"Applied Index to %@: Was %ld, now %ld (%ld/%ld/%ld) [%lu stories - %d] %@", pageController, (long)wasIndex, (long)newIndex, (long)previousPage.pageIndex, (long)currentPage.pageIndex, (long)nextPage.pageIndex, (unsigned long)[appDelegate.storiesCollection.activeFeedStoryLocations count], outOfBounds, NSStringFromCGRect(self.scrollView.frame));
    
    if (newIndex > 0 && newIndex >= [appDelegate.storiesCollection.activeFeedStoryLocations count]) {
        pageController.pageIndex = -2;
        NSString *notificationHash = appDelegate.storiesCollection.notificationStory[@"story_hash"];
        // StoryPagesObjCViewController.m leaves an exact notification's unloaded gap for explicit navigation.
        BOOL isAutomaticNotificationNeighbor = notificationHash &&
            [notificationHash isEqualToString:currentPage.activeStoryId] &&
            pageController != currentPage && !self.isDraggingScrollview && self.scrollingToPage != newIndex;
        if (!isAutomaticNotificationNeighbor && appDelegate.storiesCollection.feedPage < 100 &&
            !appDelegate.feedDetailViewController.pageFinished &&
            !appDelegate.feedDetailViewController.pageFetching) {
            StoriesCollection *notificationCollection = [notificationHash isEqualToString:currentPage.activeStoryId] ? appDelegate.storiesCollection : nil;
            NSInteger notificationLocation = notificationCollection ? [notificationCollection locationOfStoryId:notificationHash] : -1;
            NSInteger neighborOffset = newIndex - notificationLocation;
            NSUInteger requestId = appDelegate.feedDetailViewController.fetchRequestId;
            NSString *account = [appDelegate.activeUsername copy];
            NSString *host = [appDelegate.url copy];
            [appDelegate.feedDetailViewController fetchNextPage:^() {
                NSInteger requestedIndex = newIndex;
                if (notificationCollection && notificationLocation >= 0) {
                    if (notificationCollection != self.appDelegate.storiesCollection ||
                        requestId != self.appDelegate.feedDetailViewController.fetchRequestId ||
                        ![account isEqualToString:self.appDelegate.activeUsername] || ![host isEqualToString:self.appDelegate.url] ||
                        ![notificationHash isEqualToString:self.currentPage.activeStoryId] || pageController != self.nextPage) return;
                    NSInteger location = [notificationCollection locationOfStoryId:notificationHash];
                    if (location < 0) return;
                    // StoryPagesObjCViewController.m keeps explicit navigation relative to the same story as intervening pages arrive.
                    requestedIndex = location + neighborOffset;
                    self.scrollingToPage = requestedIndex;
                }
                [self applyNewIndex:requestedIndex pageController:pageController];
            }];
        } else if (!isAutomaticNotificationNeighbor && !appDelegate.feedDetailViewController.pageFinished &&
                   !appDelegate.feedDetailViewController.pageFetching) {
            [appDelegate.feedsNavigationController
             popToViewController:[appDelegate.feedsNavigationController.viewControllers
                                  objectAtIndex:0]
             animated:YES];
            [appDelegate hideStoryDetailView];
        }
    } else if (!outOfBounds) {
        NSInteger location = [appDelegate.storiesCollection indexFromLocation:pageController.pageIndex];
        // Look up the target story hash before setActiveStoryAtIndex changes activeStory
        NSString *targetStoryHash = nil;
        if (location >= 0 && location < (NSInteger)[appDelegate.storiesCollection.activeFeedStories count]) {
            targetStoryHash = [appDelegate.storiesCollection.activeFeedStories[location] objectForKey:@"story_hash"];
        }
        [pageController setActiveStoryAtIndex:location];
        UINavigationController *navController = self.navigationController ?: appDelegate.detailViewController.parentNavigationController;
        if (navController.interactivePopGestureRecognizer) {
            [pageController.webView.scrollView.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
            [self.scrollView.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
        }
        // Skip redraw if page already shows the target story (e.g. after pagination fetch)
        if (hadRenderedStory && previousStoryId && targetStoryHash && [previousStoryId isEqualToString:targetStoryHash]) {
            [pageController drawFeedGradient];
            [pageController refreshHeader];
            [pageController refreshSideOptions];
        } else {
        [pageController clearStory];
        if (self.isDraggingScrollview ||
            self.scrollingToPage < 0 ||
            ABS(newIndex - self.scrollingToPage) <= 1) {
            [pageController drawFeedGradient];
            NSString *originalStoryId = pageController.activeStoryId;
            __block StoryDetailViewController *blockPageController = pageController;
            dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_HIGH, 0ul), ^{
                if (blockPageController.activeStoryId && ![blockPageController.activeStoryId isEqualToString:originalStoryId]) {
//                    NSLog(@"Stale story, already drawn. Was: %@, Now: %@", originalStoryId, blockPageController.activeStoryId);
                    return;
                }
                dispatch_async(dispatch_get_main_queue(), ^{
                    if ((blockPageController == self.pendingPresentationPage && (self.storyPreparationHost || self.pendingPresentationOpenedEarly)) ||
                        (blockPageController == self.pendingIntermediatePage && self.storyIntermediatePreparationHost) ||
                        [self.storySelectionTransitionPages containsObject:blockPageController]) return;
                    [blockPageController initStory];
                    [blockPageController drawStory];
                    [blockPageController showTextOrStoryView];
                });
            });
        } else {
//            NSLog(@"Skipping drawing %d (waiting for %d)", newIndex, self.scrollingToPage);
        }
        } // end else (needs redraw)
    } else if (outOfBounds && pageController == self.currentPage) {
        [pageController clearStory];
        
        [self.appDelegate showColumn:UISplitViewControllerColumnSecondary debugInfo:@"applyNewIndex" animated:YES];
    }
    
    if (!suppressRedraw) {
        [self resizeScrollView];
    }
    [self setTextButton];
    [self.loadingIndicator stopAnimating];
    self.circularProgressView.hidden = NO;
    
//    if (self.currentPage != nil && pageController == self.currentPage) {
//        [self.appDelegate.feedDetailViewController changedStoryHeight:currentPage.webView.scrollView.contentSize.height];
//    }
}

- (BOOL)hasPendingPagerViewportChange {
    UIView *pageView = self.currentPage.viewIfLoaded;
    if (!self.currentPage.hasStory || self.currentPage.pageIndex < 0 ||
        !pageView || pageView.superview != self.scrollView) return NO;

    // StoryPagesObjCViewController.m receives offset callbacks from UIKit's bounds setter before reorientPages can resize the mounted article.
    CGFloat pageAmount = self.isHorizontal ? CGRectGetWidth(pageView.bounds) : CGRectGetHeight(pageView.bounds);
    CGFloat viewportAmount = self.isHorizontal ? CGRectGetWidth(self.scrollView.bounds) : CGRectGetHeight(self.scrollView.bounds);
    if (!self.isHorizontal && self.currentlyTogglingNavigationBar && !self.isNavigationBarHidden) {
        viewportAmount -= 20.0; // StoryPagesObjCViewController.m applies this legacy page-height adjustment in applyNewIndex.
    }
    return fabs(pageAmount - viewportAmount) > 0.5;
}

- (void)scrollViewDidScroll:(UIScrollView *)sender {
    if (sender == self.scrollView && self.isHorizontal && self.horizontalPeekPage &&
        fabs(sender.contentOffset.x - self.horizontalPeekStartOffset) > 2.0) {
        self.horizontalPeekMoved = YES;
    }
    if (self.retainsDuoSourceArticle) return;
    if (inRotation || self.isRepositioningFirstPage || self.storySelectionTransitionHost || [self hasPendingPagerViewportChange]) return;
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) { [self setStoryFromScroll]; return; }
    NSInteger currentPageIndex = currentPage.pageIndex;
    CGSize size = self.scrollView.bounds.size;
    CGPoint offset = self.scrollView.contentOffset;
    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    if (self.isHorizontal) {
        CGFloat lockedY = -self.scrollView.adjustedContentInset.top;
        if (fabs(offset.y - lockedY) > 0.5) {
            offset.y = lockedY;
            self.scrollView.contentOffset = CGPointMake(offset.x, offset.y);
        }
    } else {
        CGFloat lockedX = -self.scrollView.adjustedContentInset.left;
        if (fabs(offset.x - lockedX) > 0.5) {
            offset.x = lockedX;
            self.scrollView.contentOffset = CGPointMake(offset.x, offset.y);
        }
    }
    CGFloat pageAmount = self.isHorizontal ? size.width : size.height;
    float fractionalPage = ((self.isHorizontal ? offset.x : offset.y) + axisInset) / pageAmount;
	
	NSInteger lowerNumber = floor(fractionalPage);
	NSInteger upperNumber = lowerNumber + 1;
	NSInteger previousNumber = lowerNumber - 1;
	
    NSInteger storyCount = [appDelegate.storiesCollection.activeFeedStoryLocations count];
    if (storyCount == 0 || lowerNumber > storyCount) return;

    BOOL isInlineGrid = self.isInlineGridStoryPager;
    BOOL holdInlineCommit = isInlineGrid &&
        (self.isDraggingScrollview || self.scrollView.dragging || self.scrollView.decelerating || self.scrollingToPage >= 0);

//    NSLog(@"Did Scroll: %@ = %@ (%@/%@/%@)", @(fractionalPage), @(lowerNumber), @(previousPage.pageIndex), @(currentPage.pageIndex), @(nextPage.pageIndex));
	if (lowerNumber == currentPage.pageIndex) {
		if (upperNumber != nextPage.pageIndex) {
//            NSLog(@"Next was %d, now %d (A)", nextPage.pageIndex, upperNumber);
			[self applyNewIndex:upperNumber pageController:nextPage];
		}
		if (previousNumber != previousPage.pageIndex) {
//            NSLog(@"Prev was %d, now %d (A)", previousPage.pageIndex, previousNumber);
			[self applyNewIndex:previousNumber pageController:previousPage];
		}
	} else if (upperNumber == currentPage.pageIndex) {
        // Going backwards
		if (lowerNumber != previousPage.pageIndex) {
//            NSLog(@"Prev was %d, now %d (B)", previousPage.pageIndex, previousNumber);
			[self applyNewIndex:lowerNumber pageController:previousPage];
		}
	} else if (!holdInlineCommit) {
        // Going forwards
		if (lowerNumber == nextPage.pageIndex) {
//            NSLog(@"Prev was %d, now %d (C1)", previousPage.pageIndex, previousNumber);
//			[self applyNewIndex:upperNumber pageController:nextPage];
//			[self applyNewIndex:lowerNumber pageController:currentPage];
			[self applyNewIndex:previousNumber pageController:previousPage];
		} else if (upperNumber == nextPage.pageIndex) {
//            NSLog(@"Prev was %d, now %d (C2)", previousPage.pageIndex, previousNumber);
			[self applyNewIndex:lowerNumber pageController:currentPage];
			[self applyNewIndex:previousNumber pageController:previousPage];
		} else {
//            NSLog(@"Next was %d, now %d (C3)", nextPage.pageIndex, upperNumber);
//            NSLog(@"Current was %d, now %d (C3)", currentPage.pageIndex, lowerNumber);
//            NSLog(@"Prev was %d, now %d (C3)", previousPage.pageIndex, previousNumber);
			[self applyNewIndex:lowerNumber pageController:currentPage];
			[self applyNewIndex:upperNumber pageController:nextPage];
			[self applyNewIndex:previousNumber pageController:previousPage];
		}
	}

    if (isInlineGrid) {
        // StoryPagesObjCViewController.m holds inline List/Magazine/Grid commits until scroll settles so
        // StoryCache, StoryHeaderView, and StoryView height never snap at the 50% midpoint.
        return;
    }

//    if (self.isDraggingScrollview) {
        [self setStoryFromScroll];
//    }
    
    if (currentPage.pageIndex == currentPageIndex) {
        return;
    }
    
    [self showAutoscrollBriefly:YES];
    
    // Stick to bottom
    traversePinned = YES;

    self.traverseBottomConstraint.constant = self.traverseBottomGap;
    
    if (self.traverseView.alpha == 0) {
        [UIView animateWithDuration:.24 delay:0
                            options:UIViewAnimationOptionCurveEaseInOut
                         animations:^{
                             [self.traverseView setNeedsLayout];
                             self.traverseView.alpha = 1;
                             self.traversePinned = YES;
                             [self.view layoutIfNeeded];
                         } completion:^(BOOL finished) {

                         }];
    }
}

- (void)scrollViewWillBeginDragging:(UIScrollView *)scrollView {
    self.horizontalPeekPage = scrollView == self.scrollView && self.isHorizontal ? currentPage : nil;
    self.horizontalPeekPageIndex = currentPage.pageIndex;
    self.horizontalPeekStartOffset = scrollView.contentOffset.x;
    self.horizontalPeekMoved = NO;
    if (self.pendingPresentationOpenedEarly && self.pendingPresentationPage == currentPage) {
        // StoryPagesObjCViewController.m keeps the visible article's document alive when a short swipe interrupts its entrance fade.
        [currentPage cancelStoryPresentationFadePreservingStory];
    }
    [self cancelPendingStoryPresentationForNavigation];
    self.isDraggingScrollview = YES;
    // Prevent diagonal scrolling: disable web view scroll and cancel in-progress gestures
    if (self.isHorizontal) {
        [self setWebViewsScrollEnabled:NO];
    }
}

- (void)scrollViewDidEndDragging:(UIScrollView *)scrollView willDecelerate:(BOOL)decelerate {
    if (scrollView != self.scrollView || decelerate) {
        return;
    }

    [self lockScrollViewToNearestPage];
    [self scrollViewDidEndScrollingAnimation:scrollView];
}

- (void)scrollViewWillEndDragging:(UIScrollView *)scrollView
                     withVelocity:(CGPoint)velocity
              targetContentOffset:(inout CGPoint *)targetContentOffset {
    if (scrollView != self.scrollView || inRotation) {
        return;
    }

    CGFloat pageAmount = self.isHorizontal ? scrollView.bounds.size.width : scrollView.bounds.size.height;
    if (pageAmount <= 0) {
        return;
    }

    CGFloat axisInset = [self axisInsetForScrollView:scrollView];
    CGFloat rawOffset = self.isHorizontal ? targetContentOffset->x : targetContentOffset->y;
    // StoryPagesObjCViewController.m keeps a retained article's projected swipe around its existing frame until the gesture chooses its new neighbor.
    NSInteger nearestNumber;
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) {
        NSInteger projectedPage = lround((rawOffset + axisInset) / pageAmount);
        nearestNumber = MAX(0, MAX(currentPage.pageIndex - 1, MIN(currentPage.pageIndex + 1, projectedPage)));
    } else {
        nearestNumber = [self clampedPageIndexForOffset:rawOffset pageAmount:pageAmount];
    }
    CGFloat targetOffset = [self pageOffsetForIndex:nearestNumber pageAmount:pageAmount axisInset:axisInset];

    if (self.isHorizontal) {
        self.horizontalPeekMoved |= fabs(scrollView.contentOffset.x - self.horizontalPeekStartOffset) > 2.0;
        targetContentOffset->x = targetOffset;
        targetContentOffset->y = -scrollView.adjustedContentInset.top;
    } else {
        targetContentOffset->y = targetOffset;
        targetContentOffset->x = -scrollView.adjustedContentInset.left;
    }
}

- (void)scrollViewDidEndDecelerating:(UIScrollView *)newScrollView
{
	[self scrollViewDidEndScrollingAnimation:newScrollView];
}

- (void)scrollViewDidEndScrollingAnimation:(UIScrollView *)newScrollView
{
    StoryDetailViewController *peekPage = self.horizontalPeekPage;
    NSInteger peekIndex = self.horizontalPeekPageIndex;
    BOOL peekMoved = self.horizontalPeekMoved;
    self.horizontalPeekPage = nil;
    self.isDraggingScrollview = NO;
    [self setWebViewsScrollEnabled:YES];
    if (self.storySelectionTransitionHost) return;
    [self lockScrollViewToNearestPage];
    CGSize size = self.scrollView.bounds.size;
    CGPoint offset = self.scrollView.contentOffset;
    CGFloat pageAmount = self.isHorizontal ? size.width : size.height;
    NSInteger nearestNumber = [self clampedPageIndexForOffset:(self.isHorizontal ? offset.x : offset.y)
                                                  pageAmount:pageAmount];
    BOOL isInlineGrid = self.isInlineGridStoryPager;
    BOOL inlinePageChanged = isInlineGrid && nearestNumber != currentPage.pageIndex;
    if (appDelegate.feedDetailViewController.suppressMarkAsRead && !inlinePageChanged) {
        return;
    }
    if (isInlineGrid && nearestNumber == currentPage.pageIndex) {
        // StoryPagesObjCViewController.m cancels an inline peek that bounced back without committing.
        self.scrollingToPage = -1;
        [self revealTraversalControls];
        return;
    }
    if (self.isHorizontal && peekMoved && peekPage == currentPage &&
        peekIndex == currentPage.pageIndex && nearestNumber == peekIndex) {
        self.scrollingToPage = -1;
        [self revealTraversalControls];
        return;
    }
    if (inlinePageChanged) {
        if (nearestNumber > currentPage.pageIndex && nextPage.pageIndex != nearestNumber) {
            [self applyNewIndex:nearestNumber pageController:nextPage];
        } else if (nearestNumber < currentPage.pageIndex && previousPage.pageIndex != nearestNumber) {
            [self applyNewIndex:nearestNumber pageController:previousPage];
        }
    }
    self.scrollingToPage = nearestNumber;
    [self setStoryFromScroll];
}

- (void)setWebViewsScrollEnabled:(BOOL)enabled {
    BOOL allowsArticleScrolling = appDelegate.detailViewController.isPhoneOrCompact ||
        !appDelegate.detailViewController.storyTitlesInGridView;
    StoryDetailViewController *pages[] = {currentPage, nextPage, previousPage};
    for (NSInteger index = 0; index < 3; index++) {
        StoryDetailViewController *page = pages[index];
        if (!page) continue;
        UIScrollView *sv = page.webView.scrollView;
        // StoryPagesObjCViewController.m lets UIScrollView cancel its pan and keeps it disabled for the whole page gesture.
        sv.scrollEnabled = enabled && allowsArticleScrolling;
    }
}

- (void)lockScrollViewToNearestPage {
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) return;
    CGFloat pageAmount = self.isHorizontal ? self.scrollView.bounds.size.width : self.scrollView.bounds.size.height;
    if (pageAmount <= 0) {
        return;
    }

    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    CGPoint offset = self.scrollView.contentOffset;
    CGFloat rawOffset = self.isHorizontal ? offset.x : offset.y;
    NSInteger nearestNumber = [self clampedPageIndexForOffset:rawOffset pageAmount:pageAmount];
    CGFloat targetOffset = [self pageOffsetForIndex:nearestNumber pageAmount:pageAmount axisInset:axisInset];

    if (self.isHorizontal) {
        offset.x = targetOffset;
        offset.y = -self.scrollView.adjustedContentInset.top;
    } else {
        offset.y = targetOffset;
        offset.x = -self.scrollView.adjustedContentInset.left;
    }

    if (fabs(self.scrollView.contentOffset.x - offset.x) > 0.5 ||
        fabs(self.scrollView.contentOffset.y - offset.y) > 0.5) {
        [self.scrollView setContentOffset:offset animated:NO];
    }
}

- (void)alignScrollViewToCurrentPageIfNeeded {
    if (self.isDraggingScrollview || inRotation || self.storySelectionTransitionHost) {
        return;
    }

    NSInteger targetIndex = currentPage.pageIndex >= 0 ? currentPage.pageIndex : self.scrollingToPage;
    if (targetIndex < 0) {
        return;
    }

    CGFloat pageAmount = self.isHorizontal ? self.scrollView.bounds.size.width : self.scrollView.bounds.size.height;
    if (pageAmount <= 0) {
        return;
    }

    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    CGFloat targetOffset = [self pageOffsetForIndex:targetIndex pageAmount:pageAmount axisInset:axisInset];
    CGPoint offset = self.scrollView.contentOffset;

    if (self.isHorizontal) {
        offset.x = targetOffset;
        offset.y = -self.scrollView.adjustedContentInset.top;
    } else {
        offset.y = targetOffset;
        offset.x = -self.scrollView.adjustedContentInset.left;
    }

    if (fabs(self.scrollView.contentOffset.x - offset.x) > 0.5 ||
        fabs(self.scrollView.contentOffset.y - offset.y) > 0.5) {
        [self.scrollView setContentOffset:offset animated:NO];
    }
}

- (void)scrollViewDidChangeAdjustedContentInset:(UIScrollView *)scrollView {
    if (scrollView != self.scrollView) {
        return;
    }

    [self alignScrollViewToCurrentPageIfNeeded];
}

- (CGFloat)axisInsetForScrollView:(UIScrollView *)scrollView {
    return self.isHorizontal ? scrollView.adjustedContentInset.left : scrollView.adjustedContentInset.top;
}

- (CGFloat)pageOffsetForIndex:(NSInteger)pageIndex pageAmount:(CGFloat)pageAmount axisInset:(CGFloat)axisInset {
    return (pageAmount * pageIndex) - axisInset;
}

- (NSInteger)clampedPageIndexForOffset:(CGFloat)rawOffset pageAmount:(CGFloat)pageAmount {
    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    NSInteger storyCount = appDelegate.storiesCollection.storyLocationsCount;
    if (storyCount <= 0) {
        storyCount = 1;
    }

    NSInteger nearestNumber = lround((rawOffset + axisInset) / pageAmount);
    return MAX(0, MIN(storyCount - 1, nearestNumber));
}

- (void)observeValueForKeyPath:(NSString *)keyPath
                      ofObject:(id)object
                        change:(NSDictionary *)change
                       context:(void *)context {
    // StoryPagesObjCViewController.m skips midpoint KVO row updates for inline List/Magazine/Grid stories
    // so selection commits once when the swipe settles in scrollViewDidEndScrollingAnimation:.
    if (self.isInlineGridStoryPager || self.retainsDuoSourceArticle || self.isRepositioningFirstPage || self.storySelectionTransitionHost || [self hasPendingPagerViewportChange]) return;
    if (!self.isPhoneOrCompact &&
        [keyPath isEqual:@"contentOffset"] &&
        self.isDraggingScrollview) {
        CGSize size = self.scrollView.bounds.size;
        CGPoint offset = self.scrollView.contentOffset;
        CGFloat pageAmount = self.isHorizontal ? size.width : size.height;
        NSInteger nearestNumber = [self clampedPageIndexForOffset:(self.isHorizontal ? offset.x : offset.y)
                                                      pageAmount:pageAmount];
        
        if (![appDelegate.storiesCollection.activeFeedStories count]) return;
        
        NSInteger storyIndex = [appDelegate.storiesCollection indexFromLocation:nearestNumber];
        if (storyIndex != [appDelegate.storiesCollection indexOfActiveStory] && storyIndex != NSNotFound) {
            appDelegate.activeStory = [appDelegate.storiesCollection.activeFeedStories
                                       objectAtIndex:storyIndex];
            [appDelegate changeActiveFeedDetailRow];
        }
    }
}

- (void)animateIntoPlace:(BOOL)animated {
    if (self.isDuoPagedReaderActive) {
        // StoryPagesObjCViewController.m leaves Duo 2-up spread transitions to DuoPagedReaderViewController.swift.
        self.isAnimatedIntoPlace = YES;
        return;
    }
    if (!self.isPhoneOrCompact && appDelegate.detailViewController.storyTitlesInGridView) {
        self.isAnimatedIntoPlace = YES;
        return;
    }
    // Move view into position if no story is selected yet
    if (!self.isPhoneOrCompact &&
        !self.isAnimatedIntoPlace) {
        CGRect frame = self.scrollView.frame;
        
        if (self.isHorizontal) {
            // StoryPagesObjCViewController.m slides the reader in from the trailing edge, the left in Arabic and Hebrew.
            BOOL mirrored = [StoryPagerDirection mirrorsPagesWithHorizontal:YES rightToLeft:NBLocalization.isRightToLeft];
            frame.origin.x = mirrored ? -frame.size.width : frame.size.width;
        } else {
            frame.origin.y = frame.size.height;
        }
        
        self.scrollView.frame = frame;
        
        [UIView animateWithDuration:(animated ? .22 : 0) delay:0
                            options:UIViewAnimationOptionCurveEaseInOut
                         animations:^
        {
            CGRect frame = self.scrollView.frame;
            if (self.isHorizontal) {
                frame.origin.x = 0;
            } else {
                frame.origin.y = 0;
            }
            self.scrollView.frame = frame;
        } completion:^(BOOL finished) {
            self.isAnimatedIntoPlace = YES;
        }];
    }
}

- (UIView *)preparationHostForPage:(StoryDetailViewController *)page viewport:(CGSize)viewport window:(UIWindow *)window {
    UIView *host = [[UIView alloc] initWithFrame:CGRectMake(0, 0, viewport.width, viewport.height)];
    host.userInteractionEnabled = NO;
    host.accessibilityElementsHidden = YES;
#if TARGET_OS_MACCATALYST
    // StoryPagesObjCViewController.m keeps live preparation below an opaque reader surface, away from the translucent window chrome.
    UIView *cover = self.view;
    if (cover.window != window || !cover.superview) cover = appDelegate.feedDetailViewController.viewIfLoaded;
    if (cover.window != window || !cover.superview) cover = appDelegate.detailViewController.viewIfLoaded;
    if (cover.window == window && cover.superview) {
        host.clipsToBounds = YES;
        host.translatesAutoresizingMaskIntoConstraints = NO;
        [cover.superview insertSubview:host belowSubview:cover];
        [NSLayoutConstraint activateConstraints:@[
            [host.leadingAnchor constraintEqualToAnchor:cover.leadingAnchor],
            [host.trailingAnchor constraintEqualToAnchor:cover.trailingAnchor],
            [host.topAnchor constraintEqualToAnchor:cover.topAnchor],
            [host.bottomAnchor constraintEqualToAnchor:cover.bottomAnchor]
        ]];
        [cover.superview layoutIfNeeded];
    }
#else
    [window insertSubview:host atIndex:0];
#endif
    CGRect pageFrame = page.view.frame;
    pageFrame.size = viewport;
    page.view.frame = pageFrame;
    // StoryPagesObjCViewController.m keeps controller containment while WebKit paints behind the visible app.
    [host addSubview:page.webView];
    page.webView.frame = CGRectMake(0, 0, viewport.width, viewport.height);
    [page.webView layoutIfNeeded];
    return host;
}

- (void)restorePreparedPage:(StoryDetailViewController *)page fromHost:(UIView *)host {
    if (!host) return;
    [page.view addSubview:page.webView];
    page.webView.frame = page.view.bounds;
    [host removeFromSuperview];
    [self applyNewIndex:page.pageIndex pageController:page supressRedraw:YES];
}

- (void)restoreStorySelectionViews {
    UIViewPropertyAnimator *animator = self.storySelectionAnimator;
    self.storySelectionAnimator = nil;
    if (animator.state == UIViewAnimatingStateActive) [animator stopAnimation:YES];
    UIView *host = self.storySelectionTransitionHost;
    NSArray<StoryDetailViewController *> *pages = self.storySelectionTransitionPages;
    self.storySelectionTransitionHost = nil;
    self.storySelectionTransitionPages = nil;
    for (StoryDetailViewController *page in pages) {
        [self.scrollView addSubview:page.view];
        [self applyNewIndex:page.pageIndex pageController:page supressRedraw:YES];
    }
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
    if (@available(iOS 26.0, *)) {
        for (UIScrollView *scrollView in self.storySelectionTopEdgeStates.keyEnumerator) {
            scrollView.topEdgeEffect.hidden = [[self.storySelectionTopEdgeStates objectForKey:scrollView] boolValue];
        }
    }
#endif
    self.storySelectionTopEdgeStates = nil;
    [host removeFromSuperview];
}

- (BOOL)deferStoryRedrawDuringSelection:(StoryDetailViewController *)page {
    if (![self.storySelectionTransitionPages containsObject:page]) return NO;
    NSString *hash = page.activeStory[@"story_hash"];
    if (!hash.length) return NO;
    if (!self.deferredSelectionRedraws) self.deferredSelectionRedraws = [NSMutableDictionary dictionary];
    for (NSString *previousHash in self.deferredSelectionRedraws.allKeys) {
        if (self.deferredSelectionRedraws[previousHash] == page) [self.deferredSelectionRedraws removeObjectForKey:previousHash];
    }
    // StoryPagesObjCViewController.m keeps the painted document intact until its live-view movement is finished.
    self.deferredSelectionRedraws[hash] = page;
    return YES;
}

- (void)prepareSelectionReplacement:(StoryDetailViewController *)page redraw:(BOOL)redraw {
    UIView *snapshot = [page.view snapshotViewAfterScreenUpdates:NO];
    if (!snapshot) {
        UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:page.view.bounds.size];
        UIImage *image = [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
            [page.view drawViewHierarchyInRect:page.view.bounds afterScreenUpdates:NO];
        }];
        snapshot = [[UIImageView alloc] initWithImage:image];
    }
    UIView *parent = self.scrollView.superview;
    UIView *cover = [[UIView alloc] initWithFrame:[parent convertRect:self.scrollView.bounds fromView:self.scrollView]];
    cover.clipsToBounds = YES;
    cover.userInteractionEnabled = NO;
    cover.accessibilityElementsHidden = YES;
    snapshot.frame = cover.bounds;
    snapshot.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    [cover addSubview:snapshot];
    [parent insertSubview:cover aboveSubview:self.storySelectionTransitionHost ?: self.scrollView];
    [self.storySelectionRedrawCover removeFromSuperview];
    self.storySelectionRedrawCover = cover;
    [self restoreStorySelectionViews];
    self.pendingPresentationAnimated = NO;
    self.storyPreparationHost = [self preparationHostForPage:page viewport:self.scrollView.bounds.size window:self.view.window];
    [self.deferredSelectionRedraws removeObjectForKey:page.activeStory[@"story_hash"]];
    // StoryPagesObjCViewController.m covers only a late replacement while its fresh document passes the normal paint gate.
    if (redraw) [page drawStory];
    [page prepareCurrentStoryForPresentation];
}

- (void)replayDeferredSelectionRedraws:(NSDictionary<NSString *, StoryDetailViewController *> *)redraws excludingPage:(StoryDetailViewController *)excludedPage {
    [redraws enumerateKeysAndObjectsUsingBlock:^(NSString *storyHash, StoryDetailViewController *page, BOOL *stop) {
        if (page != excludedPage && [storyHash isEqualToString:page.activeStoryId] &&
            [storyHash isEqualToString:page.activeStory[@"story_hash"]]) [page drawStory];
    }];
}

- (void)cancelPendingStoryPresentation {
    NSDictionary *redraws = self.deferredSelectionRedraws;
    [self cancelPendingStoryPresentationWithoutRedraw];
    // StoryPagesObjCViewController.m applies late text to restored pages without reviving the cancelled presentation.
    [self replayDeferredSelectionRedraws:redraws excludingPage:nil];
}

- (void)cancelPendingStoryPresentationWithoutRedraw {
    [self clearPendingStoryPresentationCancellingFade:YES];
}

- (void)clearPendingStoryPresentationCancellingFade:(BOOL)cancelFade {
    if (ReaderPerformance.recordsUITestPresentation && self.pendingPresentationPage) NSLog(@"[ReaderPresentation] %@ page=%p hash=%@ fetch=%lu currentFetch=%lu", cancelFade ? @"cancel" : @"clear", self.pendingPresentationPage, self.pendingPresentationHash, (unsigned long)self.pendingPresentationFetch, (unsigned long)appDelegate.feedDetailViewController.fetchRequestId);
    [self restoreStorySelectionViews];
    StoryDetailViewController *page = self.pendingPresentationPage;
    NSString *pendingHash = self.pendingPresentationHash;
    BOOL openedEarly = self.pendingPresentationOpenedEarly;
    StoryDetailViewController *intermediate = self.pendingIntermediatePage;
    UIView *host = self.storyPreparationHost;
    UIView *intermediateHost = self.storyIntermediatePreparationHost;
    self.pendingPresentationCompletion = nil;
    self.pendingPresentationHash = nil;
    self.pendingPresentationPage = nil;
    self.pendingPresentationCollection = nil;
    self.pendingPresentationSource = nil;
    self.pendingPresentationAnimated = NO;
    self.pendingIntermediatePage = nil;
    self.storyPreparationHost = nil;
    self.storyIntermediatePreparationHost = nil;
    self.refreshAfterStorySelection = NO;
    self.deferredSelectionRedraws = nil;
    [self.storySelectionRedrawCover removeFromSuperview];
    self.storySelectionRedrawCover = nil;
    if (cancelFade) {
        BOOL preserveVisibleEarlyPage = openedEarly &&
            page == currentPage &&
            self.viewIfLoaded.window != nil &&
            pendingHash.length > 0 &&
            [page.activeStoryId isEqualToString:pendingHash];
        if (preserveVisibleEarlyPage) {
            // StoryPagesObjCViewController.m keeps an already-pushed visible early article readable instead of hiding its webView.
            [page cancelStoryPresentationFadePreservingStory];
        } else {
            [page cancelStoryPresentationFade];
        }
    }
    [page finishStoryPresentation];
    [intermediate finishStoryPresentation];
    self.pendingPresentationOpenedEarly = NO;
    [self restorePreparedPage:page fromHost:host];
    [self restorePreparedPage:intermediate fromHost:intermediateHost];
}

- (BOOL)shouldOpenReaderImmediately {
    // StoryPagesObjCViewController.m opens inline iPad List/Magazine/Grid stories in place instead of staging a split-pane slide.
    if (!self.isPhoneOrCompact && appDelegate.detailViewController.storyTitlesInGridView) {
        return YES;
    }
    UIViewController *visible = appDelegate.feedsNavigationController.visibleViewController;
    return self.isPhoneOrCompact ?
        (visible != nil && visible != appDelegate.detailViewController && visible != self) :
        !currentPage.hasStory;
}

- (void)preparePageForPresentation:(NSInteger)pageIndex completion:(void (^)(NSInteger))completion {
    [self preparePageForPresentation:pageIndex animated:NO completion:completion];
}

- (void)preparePageForPresentation:(NSInteger)pageIndex animated:(BOOL)animated completion:(void (^)(NSInteger))completion {
    [self preparePageForPresentation:pageIndex animated:animated openReaderImmediately:NO completion:completion];
}

- (void)preparePageForPresentation:(NSInteger)pageIndex animated:(BOOL)animated openReaderImmediately:(BOOL)openImmediately completion:(void (^)(NSInteger))completion {
    UINavigationController *compactNav = appDelegate.feedsNavigationController;
    if (self.isPhoneOrCompact && self.isViewLoaded && self.view.window == nil && compactNav.view.bounds.size.width > 0) {
        self.view.frame = compactNav.view.bounds;
        [self updateReaderToolbarPresentation];
        [self.view setNeedsLayout];
        [self.view layoutIfNeeded];
    }
    BOOL willUseDuoPaged = self.isDuoPagedReaderActive ||
        ([self resolvedPagedLayoutModeWithHasStory:YES] != DuoPagedLayoutModeDisabled);
    if (willUseDuoPaged && pageIndex >= 0 && pageIndex < appDelegate.storiesCollection.storyLocationsCount) {
        [self finishRetainingDuoSourceArticle];
        [self cancelPendingStoryPresentationWithoutRedraw];
        self.isOpeningDuoPagedSelection = YES;
        @try {
            if (!self.isDuoPagedReaderActive) {
                [self updateDuoPagedReaderModeDeferringInitialOpen:YES];
            }
            if (self.isDuoPagedReaderActive) {
                [self.duoPagedReaderViewController openStoryFromSelectionAtLocation:pageIndex animated:animated];
                if (completion) completion(pageIndex);
                return;
            }
        } @finally {
            self.isOpeningDuoPagedSelection = NO;
        }
    }
    BOOL continuingSelection = self.pendingPresentationCollection == appDelegate.storiesCollection &&
        self.pendingPresentationFetch == appDelegate.feedDetailViewController.fetchRequestId;
    if (self.storySelectionTransitionHost) {
        // StoryPagesObjCViewController.m settles the already-painted destination before a rapid tap, without firing its old completion.
        [self completePendingStoryPresentationCallingCompletion:NO];
    }
    NSMutableDictionary *deferredRedraws = continuingSelection ? self.deferredSelectionRedraws : nil;
    UIView *redrawCover = continuingSelection ? self.storySelectionRedrawCover : nil;
    BOOL refreshAfterSelection = continuingSelection && self.refreshAfterStorySelection;
    if (redrawCover) self.storySelectionRedrawCover = nil;
    [self cancelPendingStoryPresentationWithoutRedraw];
    self.deferredSelectionRedraws = deferredRedraws;
    self.storySelectionRedrawCover = redrawCover;
    self.refreshAfterStorySelection = refreshAfterSelection;
    NSInteger index = [appDelegate.storiesCollection indexFromLocation:pageIndex];
    if (index < 0 || index >= appDelegate.storiesCollection.activeFeedStories.count) {
        if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] invalidLocation location=%ld index=%ld count=%lu", (long)pageIndex, (long)index, (unsigned long)appDelegate.storiesCollection.activeFeedStories.count);
        [self cancelPendingStoryPresentation];
        return;
    }
    NSDictionary *story = appDelegate.storiesCollection.activeFeedStories[index];
    NSString *hash = story[@"story_hash"];
    if (hash.length == 0) {
        [self cancelPendingStoryPresentation];
        return;
    }

    [self.view layoutIfNeeded];
    UINavigationController *navigation = appDelegate.feedsNavigationController;
    if (self.isPhoneOrCompact && self.view.window == nil && navigation.view.bounds.size.width > 0) {
        self.view.frame = navigation.view.bounds;
        [self updateReaderToolbarPresentation];
        [self.view setNeedsLayout];
        [self.view layoutIfNeeded];
    }
    [self resizeScrollView];
    CGSize viewport = self.scrollView.bounds.size;
    if (viewport.width <= 0 || viewport.height <= 0) {
        if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] invalidViewport location=%ld viewport=%@", (long)pageIndex, NSStringFromCGSize(viewport));
        [self cancelPendingStoryPresentation];
        return;
    }
    BOOL isInlineGridReader = !self.isPhoneOrCompact && appDelegate.detailViewController.storyTitlesInGridView;
    BOOL animateSelection = !isInlineGridReader && !self.retainsDuoSourceArticle && !openImmediately && animated && !redrawCover && !self.isPhoneOrCompact && !ReaderMotion.reduceMotion &&
        self.view.window && currentPage.hasStory && !currentPage.webView.hidden &&
        !self.isDraggingScrollview && !self.scrollView.dragging && !self.scrollView.decelerating &&
        currentPage.pageIndex >= 0 && ![currentPage.activeStoryId isEqualToString:hash];
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] selectionAnimation eligible=%d requested=%d openImmediately=%d retained=%d redraw=%d compact=%d reduceMotion=%d window=%d hasStory=%d hidden=%d dragging=%d/%d/%d from=%ld to=%ld", animateSelection, animated, openImmediately, self.retainsDuoSourceArticle, redrawCover != nil, self.isPhoneOrCompact, ReaderMotion.reduceMotion, self.view.window != nil, currentPage.hasStory, currentPage.webView.hidden, self.isDraggingScrollview, self.scrollView.dragging, self.scrollView.decelerating, (long)currentPage.pageIndex, (long)pageIndex);
    BOOL distantSelection = animateSelection && labs(pageIndex - currentPage.pageIndex) > 1;

    BOOL forward = pageIndex > currentPage.pageIndex;

    StoryDetailViewController *page = nil;
    for (StoryDetailViewController *candidate in @[currentPage, nextPage, previousPage]) {
        if (candidate.hasStory && [candidate.activeStoryId isEqualToString:hash]) {
            page = candidate;
            break;
        }
    }
    if (!page) page = distantSelection ? (forward ? previousPage : nextPage) : nextPage;
    BOOL needsDocument = !page.hasStory || ![page.activeStoryId isEqualToString:hash];
    if (openImmediately && !needsDocument && [page isPaintedForPresentationAtViewportSize:viewport]) {
        // StoryPagesObjCViewController.m pushes an already-painted article directly at full opacity without blanking
        // or re-fading it, so re-opening the current story or a preloaded neighbor slides in with zero blank frames.
        page.pageIndex = pageIndex;
        [page setActiveStoryAtIndex:index];
        [page drawFeedGradient];
        [page refreshHeader];
        [page refreshSideOptions];
        [self promotePreparedPage:page location:pageIndex];
        [page updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];
        [page updateFeedTitleGradientPosition];
        if (completion) completion(pageIndex);
        return;
    }
    self.pendingPresentationPage = page;
    self.pendingPresentationHash = hash;
    self.pendingPresentationCollection = appDelegate.storiesCollection;
    self.pendingPresentationFetch = appDelegate.feedDetailViewController.fetchRequestId;
    self.pendingPresentationSource = navigation.visibleViewController;
    self.pendingPresentationCompletion = completion;
    self.pendingPresentationAnimated = animateSelection;

    // StoryPagesObjCViewController.m prepares the same native toolbar geometry that viewWillAppear will use.
    if (self.useCustomToolbar && self.view.window == nil) {
        self.navigationBarFadeAlpha = 1;
        self.storyToolbar.hidden = NO;
        self.storyToolbar.transform = CGAffineTransformIdentity;
        [self.toolbarScrollHandler reset];
    }

    UIWindow *window = self.view.window ?: navigation.view.window ?: appDelegate.detailViewController.view.window;
    if (page != currentPage || self.view.window == nil) {
        self.storyPreparationHost = [self preparationHostForPage:page viewport:viewport window:window];
    }
    StoryDetailViewController *intermediate = forward ? nextPage : previousPage;
    NSInteger intermediateLocation = intermediate.activeStoryId.length ?
        [appDelegate.storiesCollection locationOfStoryId:intermediate.activeStoryId] : -1;
    if (distantSelection && intermediate != page && intermediate.hasStory && !intermediate.webView.hidden &&
        intermediateLocation == currentPage.pageIndex + (forward ? 1 : -1)) {
        self.pendingIntermediatePage = intermediate;
        intermediate.pageIndex = intermediateLocation;
        self.storyIntermediatePreparationHost = [self preparationHostForPage:intermediate viewport:viewport window:window];
        [intermediate updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];
        [intermediate prepareCurrentStoryForPresentation];
    }
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] prepare hash=%@ page=%p has=%d needs=%d viewport=%@ fetch=%lu source=%@", hash, page, page.hasStory, needsDocument, NSStringFromCGSize(viewport), (unsigned long)self.pendingPresentationFetch, self.pendingPresentationSource);
    page.pageIndex = pageIndex;
    if (needsDocument) {
        [page setActiveStoryAtIndex:index];
        [page clearStory];
        [page initStory];
        [page drawFeedGradient];
        [page drawStory];
        [page showTextOrStoryView];
    }
    if (openImmediately) {
        [[ReadTimeTracker shared] stopTracking];
        [page beginStoryPresentationFade];
        UIView *host = self.storyPreparationHost;
        self.storyPreparationHost = nil;
        [self restorePreparedPage:page fromHost:host];
        [self promotePreparedPage:page location:pageIndex];
        self.pendingPresentationOpenedEarly = YES;
        self.pendingPresentationCompletion = nil;
        // StoryPagesObjCViewController.m starts navigation before WebKit finishes, then guards readiness against the new reader source.
        if (completion) completion(pageIndex);
        self.pendingPresentationSource = navigation.visibleViewController;
        if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] earlyReaderOpened hash=%@ page=%p ready=%d", hash, page, page.readyForPresentation);
    }
    [page updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];
    [page prepareCurrentStoryForPresentation];
}

- (void)cancelPendingStoryPresentationForNavigation {
    if (!self.pendingPresentationPage) return;
    [self cancelPendingStoryPresentation];
    if (currentPage.activeStory) appDelegate.activeStory = currentPage.activeStory;
    // StoryPagesObjCViewController.m restores the normal neighbor indices before a gesture can swap page controllers.
    NSInteger location = currentPage.pageIndex;
    if (location >= 0) {
        [self applyNewIndex:location - 1 pageController:previousPage];
        [self applyNewIndex:location + 1 pageController:nextPage];
    }
}

- (void)storyDetailCouldNotPrepareForPresentation:(StoryDetailViewController *)page {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] couldNotPrepare page=%p pending=%p", page, self.pendingPresentationPage);
    if (page == self.pendingPresentationPage) [self cancelPendingStoryPresentation];
    else if (page == self.pendingIntermediatePage) {
        UIView *host = self.storyIntermediatePreparationHost;
        self.pendingIntermediatePage = nil;
        self.storyIntermediatePreparationHost = nil;
        [page finishStoryPresentation];
        [self restorePreparedPage:page fromHost:host];
    }
}

- (void)storyDetailReadyForPresentation:(StoryDetailViewController *)page {
    if (self.storySelectionTransitionHost) return;
    if (page != self.pendingPresentationPage || !page.readyForPresentation || (!self.pendingPresentationCompletion && !self.pendingPresentationOpenedEarly)) return;
    NSString *hash = self.pendingPresentationHash;
    UINavigationController *navigation = appDelegate.feedsNavigationController;
    UIViewController *topController = navigation.topViewController;
    // StoryPagesObjCViewController.m preserves an early-opened compact reader when it is visibly on top, even if pendingPresentationSource saw a transient transition controller.
    BOOL readerIsActiveTop = self.pendingPresentationOpenedEarly &&
        self.viewIfLoaded.window != nil &&
        topController != nil &&
        (topController == appDelegate.detailViewController || topController == self);
    BOOL sourceMismatch = self.isPhoneOrCompact &&
        self.pendingPresentationSource != navigation.visibleViewController &&
        !readerIsActiveTop;
    BOOL obsolete = self.pendingPresentationCollection != appDelegate.storiesCollection ||
        self.pendingPresentationFetch != appDelegate.feedDetailViewController.fetchRequestId ||
        ![hash isEqualToString:appDelegate.activeStory[@"story_hash"]] ||
        ![hash isEqualToString:page.activeStoryId] ||
        sourceMismatch;
    NSInteger location = [appDelegate.storiesCollection locationOfStoryId:hash];
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] ready hash=%@ location=%ld obsolete=%d fetch=%lu/%lu active=%@ source=%@/%@", hash, (long)location, obsolete, (unsigned long)self.pendingPresentationFetch, (unsigned long)appDelegate.feedDetailViewController.fetchRequestId, appDelegate.activeStory[@"story_hash"], self.pendingPresentationSource, navigation.visibleViewController);
    if (obsolete || location < 0) {
        [self cancelPendingStoryPresentation];
        return;
    }
    CGSize viewport = self.scrollView.bounds.size;
    if (!CGSizeEqualToSize(page.webView.bounds.size, viewport)) {
#if !TARGET_OS_MACCATALYST
        self.storyPreparationHost.frame = CGRectMake(0, 0, viewport.width, viewport.height);
#endif
        CGRect frame = page.view.frame;
        frame.size = viewport;
        page.view.frame = frame;
        page.webView.frame = page.view.bounds;
        [page prepareCurrentStoryForPresentation];
        return;
    }

    if (self.pendingPresentationAnimated && !ReaderMotion.reduceMotion &&
        page != currentPage && currentPage.hasStory && !currentPage.webView.hidden && self.view.window) {
        [self animatePreparedStorySelection:page location:location];
    } else {
        [self completePendingStoryPresentationCallingCompletion:YES];
    }
}

- (void)animatePreparedStorySelection:(StoryDetailViewController *)page location:(NSInteger)location {
    CGSize viewport = self.scrollView.bounds.size;
    NSInteger sourceLocation = [appDelegate.storiesCollection locationOfStoryId:currentPage.activeStoryId];
    if (sourceLocation < 0 || sourceLocation == location) {
        [self completePendingStoryPresentationCallingCompletion:YES];
        return;
    }
    currentPage.pageIndex = sourceLocation;
    page.pageIndex = location;
    BOOL forward = location > sourceLocation;
    StoryDetailViewController *intermediate = self.pendingIntermediatePage;
    NSInteger intermediateLocation = intermediate.activeStoryId.length ?
        [appDelegate.storiesCollection locationOfStoryId:intermediate.activeStoryId] : -1;
    BOOL includeIntermediate = intermediate.readyForPresentation && intermediate.hasStory && !intermediate.webView.hidden &&
        CGSizeEqualToSize(intermediate.webView.bounds.size, viewport) &&
        (forward ? intermediateLocation > sourceLocation && intermediateLocation < location :
                   intermediateLocation < sourceLocation && intermediateLocation > location);
    if (includeIntermediate) intermediate.pageIndex = intermediateLocation;

    UIView *preparationHost = self.storyPreparationHost;
    UIView *intermediateHost = self.storyIntermediatePreparationHost;
    self.storyPreparationHost = nil;
    self.storyIntermediatePreparationHost = nil;
    [self restorePreparedPage:page fromHost:preparationHost];
    [self restorePreparedPage:intermediate fromHost:intermediateHost];
    [page finishStoryPresentation];
    [intermediate finishStoryPresentation];

    NSArray<StoryDetailViewController *> *sequence = includeIntermediate ? @[currentPage, intermediate, page] : @[currentPage, page];
    NSArray<StoryDetailViewController *> *ordered = forward ? sequence : sequence.reverseObjectEnumerator.allObjects;
    UIView *parent = self.scrollView.superview;
    UIView *host = [[UIView alloc] initWithFrame:[parent convertRect:self.scrollView.bounds fromView:self.scrollView]];
    host.clipsToBounds = YES;
    host.userInteractionEnabled = NO;
    host.accessibilityElementsHidden = YES;
    host.backgroundColor = self.scrollView.backgroundColor;
    // StoryPagesObjCViewController.m mirrors the transition like the pager, so a later story arrives from the left in
    // Arabic and Hebrew; the pages keep their own flip and read normally (StoryPagesViewController.swift).
    host.transform = self.scrollView.transform;
    [parent insertSubview:host aboveSubview:self.scrollView];
    self.storySelectionTransitionHost = host;
    self.storySelectionTransitionPages = ordered;

    CGFloat amount = self.isHorizontal ? viewport.width : viewport.height;
    CGFloat travel = (ordered.count - 1) * amount;
    UIView *track = [[UIView alloc] initWithFrame:CGRectMake(0, 0,
        self.isHorizontal ? viewport.width * ordered.count : viewport.width,
        self.isHorizontal ? viewport.height : viewport.height * ordered.count)];
    [host addSubview:track];
    [ordered enumerateObjectsUsingBlock:^(StoryDetailViewController *visiblePage, NSUInteger index, BOOL *stop) {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
        if (@available(iOS 26.0, *)) {
            if (self.isPhone && !self.isPhoneOrCompact) {
                // StoryPagesObjCViewController.m lifts these live articles outside the pager's suppressed edge effect for the animation.
                UIScrollView *articleScroll = visiblePage.webView.scrollView;
                if (articleScroll) {
                    if (!self.storySelectionTopEdgeStates) self.storySelectionTopEdgeStates = [NSMapTable weakToStrongObjectsMapTable];
                    if (![self.storySelectionTopEdgeStates objectForKey:articleScroll]) {
                        [self.storySelectionTopEdgeStates setObject:@(articleScroll.topEdgeEffect.hidden) forKey:articleScroll];
                    }
                    articleScroll.topEdgeEffect.hidden = YES;
                }
            }
        }
#endif
        [track addSubview:visiblePage.view];
        visiblePage.view.hidden = NO;
        visiblePage.view.frame = CGRectMake(self.isHorizontal ? index * amount : 0,
                                           self.isHorizontal ? 0 : index * amount,
                                           viewport.width, viewport.height);
    }];
    CGFloat start = forward ? 0 : -travel;
    CGFloat end = forward ? -travel : 0;
    track.transform = CGAffineTransformMakeTranslation(self.isHorizontal ? start : 0, self.isHorizontal ? 0 : start);
    NSTimeInterval duration = includeIntermediate ? .42 : (labs(location - sourceLocation) > 1 ? .34 : .28);
    // StoryPagesObjCViewController.m animates only painted views, never the logical offsets of intervening stories.
    UIViewPropertyAnimator *animator = [[UIViewPropertyAnimator alloc] initWithDuration:duration curve:UIViewAnimationCurveEaseInOut animations:^{
        track.transform = CGAffineTransformMakeTranslation(self.isHorizontal ? end : 0, self.isHorizontal ? 0 : end);
    }];
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] animationStarted from=%ld to=%ld duration=%.2f viewport=%.17gx%.17g host=%.17gx%.17g", (long)sourceLocation, (long)location, duration, viewport.width, viewport.height, host.bounds.size.width, host.bounds.size.height);
    self.storySelectionAnimator = animator;
    __weak typeof(self) weakSelf = self;
    __weak UIViewPropertyAnimator *weakAnimator = animator;
    [animator addCompletion:^(UIViewAnimatingPosition finalPosition) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf || strongSelf.storySelectionAnimator != weakAnimator) return;
        strongSelf.storySelectionAnimator = nil;
        [strongSelf completePendingStoryPresentationCallingCompletion:YES];
    }];
    [animator startAnimation];
}

- (void)finishStorySelectionAnimation {
    UIViewPropertyAnimator *animator = self.storySelectionAnimator;
    if (animator.state != UIViewAnimatingStateActive) return;
    [animator stopAnimation:NO];
    [animator finishAnimationAtPosition:UIViewAnimatingPositionEnd];
}

- (void)completePendingStoryPresentationCallingCompletion:(BOOL)callCompletion {
    StoryDetailViewController *page = self.pendingPresentationPage;
    NSString *hash = self.pendingPresentationHash;
    NSInteger location = hash.length ? [appDelegate.storiesCollection locationOfStoryId:hash] : -1;
    UINavigationController *navigation = appDelegate.feedsNavigationController;
    UIViewController *topController = navigation.topViewController;
    // StoryPagesObjCViewController.m matches storyDetailReadyForPresentation: so an early-opened compact reader
    // completes its fade instead of cancelling into an abrupt alpha 0 -> 1 snap.
    BOOL readerIsActiveTop = self.pendingPresentationOpenedEarly &&
        self.viewIfLoaded.window != nil &&
        topController != nil &&
        (topController == appDelegate.detailViewController || topController == self);
    BOOL sourceMismatch = self.isPhoneOrCompact &&
        self.pendingPresentationSource != navigation.visibleViewController &&
        !readerIsActiveTop;
    BOOL obsolete = !page || self.pendingPresentationCollection != appDelegate.storiesCollection ||
        self.pendingPresentationFetch != appDelegate.feedDetailViewController.fetchRequestId ||
        ![hash isEqualToString:page.activeStoryId] ||
        (callCompletion && ![hash isEqualToString:appDelegate.activeStory[@"story_hash"]]) ||
        sourceMismatch;
    if (obsolete || location < 0) {
        [self cancelPendingStoryPresentation];
        return;
    }
    BOOL redraw = self.deferredSelectionRedraws[hash] == page;
    if (callCompletion && (redraw || !page.readyForPresentation)) {
        [self prepareSelectionReplacement:page redraw:redraw];
        return;
    }
    void (^completion)(NSInteger) = callCompletion ? self.pendingPresentationCompletion : nil;
    BOOL refresh = self.refreshAfterStorySelection;
    NSMutableDictionary<NSString *, StoryDetailViewController *> *deferredRedraws = self.deferredSelectionRedraws;
    BOOL openedEarly = self.pendingPresentationOpenedEarly;
    [page finishStoryPresentation];
    // StoryPagesObjCViewController.m clears pending presentation bookkeeping without removing the entrance fade just started above.
    [self clearPendingStoryPresentationCancellingFade:NO];
    [self promotePreparedPage:page location:location];
    // StoryPagesObjCViewController.m excludes the invisible preparation interval from article reading time.
    if (openedEarly && callCompletion) [[ReadTimeTracker shared] startTrackingWithStoryHash:hash];
    if (!callCompletion) {
        self.deferredSelectionRedraws = deferredRedraws;
        self.refreshAfterStorySelection = refresh;
    }
    if (completion) completion(location);
    if (refresh && callCompletion) [self refreshPages];
    if (callCompletion) [self replayDeferredSelectionRedraws:deferredRedraws excludingPage:currentPage];
}

- (void)promotePreparedPage:(StoryDetailViewController *)page location:(NSInteger)location {
    [self finishRetainingDuoSourceArticle];
    // StoryPagesObjCViewController.m uses the same selected-page geometry for an early shell and a fully painted transition.
    if (page != currentPage) {
        if (page == nextPage) nextPage = currentPage;
        else previousPage = currentPage;
        currentPage = page;
    }
    page.pageIndex = location;
    CGSize viewport = self.scrollView.bounds.size;
    BOOL repositioning = self.isRepositioningFirstPage;
    self.isRepositioningFirstPage = YES;
    [self applyNewIndex:location pageController:page supressRedraw:YES];
    CGFloat amount = self.isHorizontal ? viewport.width : viewport.height;
    CGFloat offset = [self pageOffsetForIndex:location pageAmount:amount axisInset:[self axisInsetForScrollView:self.scrollView]];
    CGPoint position = self.scrollView.contentOffset;
    if (self.isHorizontal) position.x = offset; else position.y = offset;
    [self.scrollView setContentOffset:position animated:NO];
    self.isRepositioningFirstPage = repositioning;
    [self ensureCurrentPageViewIsFrontmost];
    [self updateDuoFullscreenNativeEdgePriority];
    [self.duoPagedReaderViewController deactivateAndRestoreChrome];
    if (self.viewIfLoaded) {
        self.navigationController.toolbar.alpha = 1.0;
        self.navigationController.toolbar.userInteractionEnabled = YES;
        self.navigationController.navigationBar.alpha = 1.0;
        self.navigationController.navigationBar.userInteractionEnabled = YES;
    }
    [self updateNativeReaderHeaderScrolling];
}

- (void)changePage:(NSInteger)pageIndex {
    [self changePage:pageIndex animated:YES];
}

- (void)immediatelyRealignPagesForPageIndex:(NSInteger)pageIndex {
    NSInteger storyIndex = [appDelegate.storiesCollection indexFromLocation:pageIndex];
    if (storyIndex < 0 || storyIndex >= [appDelegate.storiesCollection.activeFeedStories count]) {
        return;
    }

    appDelegate.activeStory = [appDelegate.storiesCollection.activeFeedStories objectAtIndex:storyIndex];
    [self updatePageWithActiveStory:pageIndex updateFeedDetail:YES];
    [self resetTraverseFadeForStoryChange];
}

- (void)changePage:(NSInteger)pageIndex animated:(BOOL)animated {
    [self finishRetainingDuoSourceArticle];
    // StoryPagesObjCViewController.m commits the explicit destination's title state before the native scroll animation begins.
    [appDelegate.feedDetailViewController prepareStorySelectionAtLocation:pageIndex];
    if (self.isDuoPagedReaderActive && pageIndex >= 0 && pageIndex < appDelegate.storiesCollection.storyLocationsCount) {
        // StoryPagesObjCViewController.m avoids interrupting an in-place selection crossfade already
        // opened for this exact story in preparePageForPresentation:.
        if (![self.duoPagedReaderViewController isAlreadyShowingStoryAtLocation:pageIndex]) {
            [self.duoPagedReaderViewController navigateToStoryAtLocation:pageIndex animated:animated hideHUD:YES];
        }
        [self becomeFirstResponder];
        return;
    }
//    NSLog(@"changePage to %@ (%@animated)", @(pageIndex), animated ? @"" : @"not ");
    
	// update the scroll view to the appropriate page
    [self resizeScrollView];
    CGRect frame = self.scrollView.bounds;
    CGPoint offset = self.scrollView.contentOffset;
    CGFloat axisInset = [self axisInsetForScrollView:self.scrollView];
    
    if (self.isHorizontal) {
        frame.origin.x = [self pageOffsetForIndex:pageIndex
                                       pageAmount:frame.size.width
                                        axisInset:axisInset];
        frame.origin.y = 0;
    } else {
        frame.origin.x = 0;
        frame.origin.y = [self pageOffsetForIndex:pageIndex
                                       pageAmount:frame.size.height
                                        axisInset:axisInset];
    }
    
    BOOL isInlineGrid = self.isInlineGridStoryPager;
    BOOL isAdjacent = currentPage.pageIndex >= 0 && labs(pageIndex - currentPage.pageIndex) == 1;
    BOOL shouldAnimateScroll = animated && self.currentPage.pageIndex > -2 && (!isInlineGrid || isAdjacent);

    self.scrollingToPage = pageIndex;
    BOOL shouldImmediatelyRealignPages = [StoryPageChangeDecision shouldImmediatelyRealignPagesWithCurrentPageIndex:currentPage.pageIndex
                                                                                                      targetPageIndex:pageIndex
                                                                                                             animated:(isInlineGrid ? shouldAnimateScroll : animated)];
    if (isInlineGrid && shouldAnimateScroll) {
        shouldImmediatelyRealignPages = NO;
    }
    
    if (pageIndex >= 0) {
        [self.currentPage hideNoStoryMessage];
        [self.nextPage hideNoStoryMessage];
        [self.previousPage hideNoStoryMessage];
    }
    
    // Check if already on the selected page
    if (self.isHorizontal ? offset.x == frame.origin.x : offset.y == frame.origin.y) {
        [self applyNewIndex:pageIndex pageController:currentPage];
        if (shouldImmediatelyRealignPages) {
            [self immediatelyRealignPagesForPageIndex:pageIndex];
            if (isInlineGrid) {
                self.scrollingToPage = -1;
            }
        } else {
            [self setStoryFromScroll];
        }
    } else {
        if (isInlineGrid && shouldAnimateScroll) {
            // StoryPagesObjCViewController.m ensures the adjacent inline page is loaded and notifies
            // FeedDetailGridView to glide StoryView to the top in parallel with the horizontal slide.
            if (pageIndex == currentPage.pageIndex + 1 && nextPage.pageIndex != pageIndex) {
                [self applyNewIndex:pageIndex pageController:nextPage];
            } else if (pageIndex == currentPage.pageIndex - 1 && previousPage.pageIndex != pageIndex) {
                [self applyNewIndex:pageIndex pageController:previousPage];
            }
            [[NSNotificationCenter defaultCenter] postNotificationName:@"StoryDetailInlineWillAdvance"
                                                                object:self];
        }
        [self.scrollView scrollRectToVisible:frame animated:shouldAnimateScroll];
        if (shouldImmediatelyRealignPages) {
            [self immediatelyRealignPagesForPageIndex:pageIndex];
            if (isInlineGrid) {
                self.scrollingToPage = -1;
            }
        } else if (!shouldAnimateScroll) {
            [self setStoryFromScroll];
        }
    }
    
    if (self.isPhoneOrCompact || animated) {
        appDelegate.storyPagesViewController.currentPage.view.hidden = NO;
        appDelegate.storyPagesViewController.currentPage.noStoryMessage.hidden = YES;
        
        // StoryPagesObjCViewController.m may finish automatic first-article loading after the user has returned to Feeds.
        if (!appDelegate.detailViewController.preservesExpandedFeedsReveal) {
            [appDelegate showColumn:UISplitViewControllerColumnSecondary debugInfo:@"changePage" animated:animated];
        }
    }
    
    // Ensure traverse bar is visible when a valid story page is loaded.
    // On iPad/Catalyst the split view keeps this VC visible so viewWillAppear
    // may have set alpha to 0 before any feed was active.
    if (pageIndex >= 0 && self.traverseView.alpha == 0) {
        BOOL hasFeedOrFolder = appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
        if (hasFeedOrFolder) {
            self.traversePinned = YES;
            self.traverseBottomConstraint.constant = self.traverseBottomGap;
            [UIView animateWithDuration:.24 delay:0
                                options:UIViewAnimationOptionCurveEaseInOut
                             animations:^{
                                 self.traverseView.alpha = 1;
                                 [self.view layoutIfNeeded];
                             } completion:nil];
        }
    }

    [self becomeFirstResponder];

    if (!self.isPhoneOrCompact && !self.doneInitialRefresh) {
        self.doneInitialRefresh = YES;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 0.1 * NSEC_PER_SEC),
                       dispatch_get_main_queue(), ^{
            [self refreshPages];
        });
    }

}

- (void)changeToNextPage:(id)sender {
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController jumpToNextStory];
        return;
    }
    [self cancelPendingStoryPresentationForNavigation];
    if (self.retainsDuoSourceArticle) {
        if (appDelegate.storiesCollection.storyLocationsCount > 0) [self changePage:0 animated:YES];
        return;
    }
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) {
        NSInteger target = [appDelegate.feedDetailViewController consumeRetainedFirstPageStoryInDirection:1];
        if (target != NSNotFound) [self changePage:target animated:YES];
        return;
    }
    if (self.isInlineGridStoryPager && self.scrollingToPage >= 0) {
        // StoryPagesObjCViewController.m advances relative to an in-flight inline slide so rapid double-taps chain N -> N+1 -> N+2.
        [self changePage:self.scrollingToPage + 1 animated:YES];
        return;
    }
    if (nextPage.pageIndex < 0 && currentPage.pageIndex < 0) {
        // just displaying a placeholder - display the first story instead
        [self changePage:0 animated:YES];
        return;
    }
    
    [self changePage:currentPage.pageIndex + 1 animated:YES];
}

- (void)changeToPreviousPage:(id)sender {
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController jumpToPreviousStory];
        return;
    }
    [self cancelPendingStoryPresentationForNavigation];
    if (self.retainsDuoSourceArticle) {
        NSInteger count = appDelegate.storiesCollection.storyLocationsCount;
        if (count > 0) [self changePage:count - 1 animated:YES];
        return;
    }
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) {
        NSInteger target = [appDelegate.feedDetailViewController consumeRetainedFirstPageStoryInDirection:-1];
        if (target != NSNotFound) [self changePage:target animated:YES];
        return;
    }
    if (self.isInlineGridStoryPager && self.scrollingToPage >= 0) {
        // StoryPagesObjCViewController.m steps back relative to an in-flight inline slide for rapid double-taps.
        [self changePage:MAX(0, self.scrollingToPage - 1) animated:YES];
        return;
    }
    if (previousPage.pageIndex < 0) {
        if (currentPage.pageIndex < 0) {
            [self changeToNextPage:sender];
        }
        return;
    }
    
    [self changePage:currentPage.pageIndex - 1 animated:YES];
}

- (void)setStoryFromScroll {
    [self setStoryFromScroll:NO];
}

- (void)setStoryFromScroll:(BOOL)force {
    if (self.retainsDuoSourceArticle) return;
    if (self.isRepositioningFirstPage || self.storySelectionTransitionHost || [self hasPendingPagerViewportChange]) return;
    BOOL retainedFirstPageStory = [appDelegate.feedDetailViewController hasRetainedFirstPageStory];
    if (retainedFirstPageStory && !self.scrollView.dragging && !self.scrollView.decelerating) return;
    // StoryPagesObjCViewController.m must not treat an uninitialized page's -1 index as the idle -1 scroll target during layout.
    if (!currentPage || (!retainedFirstPageStory && currentPage.pageIndex < 0)) return;
    CGSize size = self.scrollView.bounds.size;
    CGPoint offset = self.scrollView.contentOffset;
    CGFloat pageAmount = self.isHorizontal ? size.width : size.height;
	NSInteger nearestNumber = [self clampedPageIndexForOffset:(self.isHorizontal ? offset.x : offset.y)
                                                  pageAmount:pageAmount];
    if (retainedFirstPageStory) {
        if (pageAmount <= 0) return;
        CGFloat rawOffset = self.isHorizontal ? offset.x : offset.y;
        NSInteger intendedPage = lround((rawOffset + [self axisInsetForScrollView:self.scrollView]) / pageAmount);
        if (intendedPage == currentPage.pageIndex) return;
        NSInteger target = [appDelegate.feedDetailViewController consumeRetainedFirstPageStoryInDirection:intendedPage > currentPage.pageIndex ? 1 : -1];
        if (target != NSNotFound) [self changePage:target animated:NO];
        return;
    }
    StoryDetailViewController *previousCurrentPage = currentPage;
    
    
    if (!force && currentPage.pageIndex >= 0 &&
        currentPage.pageIndex == nearestNumber &&
        currentPage.pageIndex != self.scrollingToPage) {
//        NSLog(@"Skipping setStoryFromScroll: currentPage is %@ (%@, %@)", @(currentPage.pageIndex), @(nearestNumber), @(self.scrollingToPage));
        return;
    }
    
	if (currentPage.pageIndex < nearestNumber) {
//        NSLog(@"Swap next into current, current into previous: %@ / %@", @(currentPage.pageIndex), @(nearestNumber));
		StoryDetailViewController *swapCurrentController = currentPage;
		StoryDetailViewController *swapPreviousController = previousPage;
		currentPage = nextPage;
		previousPage = swapCurrentController;
        nextPage = swapPreviousController;
	} else if (currentPage.pageIndex > nearestNumber) {
//        NSLog(@"Swap previous into current: %@ / %@", @(currentPage.pageIndex), @(nearestNumber));
		StoryDetailViewController *swapCurrentController = currentPage;
		StoryDetailViewController *swapNextController = nextPage;
		currentPage = previousPage;
		nextPage = swapCurrentController;
        previousPage = swapNextController;
    }

    if (previousCurrentPage != currentPage) {
        // StoryPagesObjCViewController.m clears an indefinite loading toast ("Fetching text...") when swiping away.
        if (self.viewIfLoaded) {
            [ReaderToastCardView hideLoadingInView:self.viewIfLoaded animated:YES];
        }
        [self refreshCurrentPageChrome];
    }
    
    
    self.autoscrollActive = NO;
//    [self showAutoscrollBriefly:YES];
    
    nextPage.webView.scrollView.scrollsToTop = NO;
    previousPage.webView.scrollView.scrollsToTop = NO;
    currentPage.webView.scrollView.scrollsToTop = YES;
    currentPage.isRecentlyUnread = NO;
    if (!self.isPhoneOrCompact) {
        appDelegate.feedDetailViewController.storyTitlesTable.scrollsToTop = NO;
    }
    self.scrollView.scrollsToTop = NO;
    
    if (self.isDraggingScrollview || self.scrollingToPage == currentPage.pageIndex) {
        if (currentPage.pageIndex < 0) return;
        NSInteger storyIndex = [appDelegate.storiesCollection indexFromLocation:currentPage.pageIndex];
        NSArray *stories = appDelegate.storiesCollection.activeFeedStories;
        
        if (storyIndex < 0 || (NSUInteger)storyIndex >= stories.count) {
            NSLog(@"invalid story index: %@ for page index: %@", @(storyIndex), @(currentPage.pageIndex));  // log
            return;
        }
        self.scrollingToPage = -1;
        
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
        // StoryPagesObjCViewController.m: Sample outgoing Timeless essay scroll depth before
        // updatePageWithActiveStory: reuses any page controller.
        [previousCurrentPage recordTimelessScrollDepth];

        appDelegate.activeStory = [stories objectAtIndex:storyIndex];
        [self updatePageWithActiveStory:currentPage.pageIndex updateFeedDetail:YES];
        [self resetTraverseFadeForStoryChange];
        [appDelegate.feedDetailViewController markStoryReadIfNeeded:appDelegate.activeStory isScrolling:NO];
        [appDelegate.feedDetailViewController redrawUnreadStory];
        [appDelegate.storyPagesViewController.currentPage refreshHeader];

        // Start tracking read time for the new story
        NSString *newHash = [appDelegate.activeStory objectForKey:@"story_hash"];
        if (newHash && !self.pendingPresentationOpenedEarly) {
            [[ReadTimeTracker shared] startTrackingWithStoryHash:newHash];
        }
        // StoryPagesObjCViewController.m: Keep Timeless telemetry in sync across horizontal swipes
        // and Next Unread transitions, flushing the previous essay even when paging into a non-Timeless story.
        [[TimelessReadsStore shared] startReadingWithStory:appDelegate.activeStory appDelegate:appDelegate];

        // Reset scroll direction tracking so toolbar can respond to first scroll-up
        currentPage.lastDragDirectionDown = NO;

        // Sync all pages' content insets and scroll positions with current toolbar state
        [currentPage updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];
        [nextPage updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];
        [previousPage updateContentInsetForNavigationBarAlpha:self.navigationBarFadeAlpha maintainVisualPosition:NO force:YES];

        if (self.isCustomToolbarActive) {
            CGFloat toolbarOffset = self.toolbarScrollHandler.toolbarOffset;
            CGFloat toolbarHeight = self.toolbarScrollHandler.toolbarHeight;
            // Adjust all pages' scroll positions for toolbar state
            for (StoryDetailViewController *page in @[currentPage, nextPage, previousPage]) {
                if (!page) continue;
                UIScrollView *sv = page.webView.scrollView;
                CGFloat topRest = -sv.contentInset.top;
                CGFloat maxAdjustedTop = topRest + toolbarHeight;
                CGFloat targetOffset = topRest + toolbarOffset;
                if (sv.contentOffset.y <= maxAdjustedTop + 1) {
                    sv.contentOffset = CGPointMake(sv.contentOffset.x, targetOffset);
                }
            }
        }

        [self refreshCurrentPageChrome];
    }
    
    if (!appDelegate.storiesCollection.inSearch) {
        [self becomeFirstResponder];
    }
}

- (void)advanceToNextUnread {
    if (self.restoringStoryId.length > 0) {
        [self restorePage];
        return;
    }
    
    if (!self.waitingForNextUnreadFromServer) {
        return;
    }
    
    self.waitingForNextUnreadFromServer = NO;
    [self doNextUnreadStory:nil];
}

- (void)updatePageWithActiveStory:(NSInteger)location updateFeedDetail:(BOOL)updateFeedDetail {
    if (appDelegate.activeStory == nil) {
        return;
    }
    
    [appDelegate.storiesCollection pushReadStory:[appDelegate.activeStory objectForKey:@"story_hash"]];
    
#if TARGET_OS_MACCATALYST
    self.appDelegate.detailViewController.navigationItem.leftBarButtonItems = @[[[UIBarButtonItem alloc] initWithCustomView:[UIView new]]];
#endif
    
    [self updateStoryTitleNavigationButtons];
    
    [self setNextPreviousButtons];
    [self updateUITestStoryStateProbe];
    
    if (updateFeedDetail) {
        [appDelegate changeActiveFeedDetailRow];
    }
    
    if (self.currentPage.pageIndex != location) {
//        NSLog(@"Updating Current: from %d to %d", currentPage.pageIndex, location);
        [self applyNewIndex:location pageController:self.currentPage];
    }
    if (self.nextPage.pageIndex != location+1) {
//        NSLog(@"Updating Next: from %d to %d", nextPage.pageIndex, location+1);
        [self applyNewIndex:location+1 pageController:self.nextPage];
    }
    if (self.previousPage.pageIndex != location-1) {
//        NSLog(@"Updating Previous: from %d to %d", previousPage.pageIndex, location-1);
        [self applyNewIndex:location-1 pageController:self.previousPage];
    }
    [self updateDuoPagedReaderMode];
}

- (void)requestFailed:(id)request {
    [self informError:@"The server barfed!"];
}

#pragma mark -
#pragma mark Actions

- (IBAction)markAllRead:(id)sender {
    [appDelegate.feedDetailViewController doOpenMarkReadMenu:self.usesVerticalReaderToolbar ? self.verticalMarkReadButton : markReadBarButton];
}

- (void)flushPendingNextPreviousButtonsIfNeeded {
    if (!self.needsNextPreviousButtonsUpdate) {
        return;
    }
    [self setNextPreviousButtons];
}

- (void)setNextPreviousButtons {
    self.needsNextPreviousButtonsUpdate = NO;
    BOOL horizontal = self.isHorizontal;
    self.lastVerticalPagingWasHorizontal = horizontal;
    // Previous button enabled state
    NSInteger readStoryCount = [appDelegate.readStories count];
    BOOL prevEnabled = !(readStoryCount == 0 ||
        (readStoryCount == 1 &&
         [[appDelegate.readStories lastObject] isEqual:[appDelegate.activeStory objectForKey:@"story_hash"]]));
    [self.traverseBar updatePreviousEnabled:prevEnabled];
    if (self.verticalPreviousButton.enabled != prevEnabled) {
        self.verticalPreviousButton.enabled = prevEnabled;
    }
    NSString *previousSymbol = horizontal ? @"chevron.backward" : @"chevron.up";
    if (self.verticalPreviousButton && ![self.appliedVerticalPreviousSymbol isEqualToString:previousSymbol]) {
        self.appliedVerticalPreviousSymbol = previousSymbol;
        self.verticalPreviousButton.image = [UIImage systemImageNamed:previousSymbol];
    }

    // Next/Done button state
    buttonNext.enabled = YES;
    NSInteger nextIndex = [appDelegate.storiesCollection indexOfNextUnreadStory];
    NSInteger unreadCount = [appDelegate unreadCount];
    BOOL pageFinished = appDelegate.feedDetailViewController.pageFinished;
    BOOL hasMoreUnread = unreadCount > 0 && (nextIndex != -1 || !pageFinished);
    [self.traverseBar updateNextShowDone:!hasMoreUnread];
    if (!hasMoreUnread) {
        self.waitingForNextUnreadFromServer = NO;
        [self.loadingIndicator stopAnimating];
        self.circularProgressView.hidden = NO;
    }
    if (self.verticalNextButton) {
        NSString *nextTitle = hasMoreUnread ? [NBLocalization text:@"Next unread story"] : [NBLocalization text:@"Done"];
        if (![self.verticalNextButton.title isEqualToString:nextTitle]) {
            self.verticalNextButton.title = nextTitle;
        }
        if (![self.verticalNextButton.accessibilityLabel isEqualToString:nextTitle]) {
            self.verticalNextButton.accessibilityLabel = nextTitle;
        }
        NSString *nextSymbol = hasMoreUnread ? (horizontal ? @"chevron.forward" : @"chevron.down") : @"checkmark";
        if (![self.appliedVerticalNextSymbol isEqualToString:nextSymbol]) {
            self.appliedVerticalNextSymbol = nextSymbol;
            self.verticalNextButton.image = [UIImage systemImageNamed:nextSymbol];
        }
    }

    // Progress indicator (reuses unreadCount above instead of scanning every feed a second time).
    float unreads = (float)unreadCount;
    float total = [appDelegate originalStoryCount];
    float progress = (total - unreads) / total;
    [self.traverseBar updateProgress:progress];
    if (self.verticalProgressButton) {
        NSString *progressTitle = [NBLocalization plural:@"%@ unread stories" count:@(unreadCount)];
        if (![self.verticalProgressButton.title isEqualToString:progressTitle]) {
            self.verticalProgressButton.title = progressTitle;
        }
        if (![self.verticalProgressButton.accessibilityLabel isEqualToString:progressTitle]) {
            self.verticalProgressButton.accessibilityLabel = progressTitle;
        }
    }
}

- (void)updateUITestStoryStateProbe {
    if (!self.uiTestStoryStateProbeView) {
        return;
    }

    NSDictionary *activeStory = appDelegate.activeStory;
    NSString *storyTitle = [activeStory[@"story_title"] isKindOfClass:[NSString class]] ? activeStory[@"story_title"] : nil;
    NSString *storyHash = [activeStory[@"story_hash"] isKindOfClass:[NSString class]] ? activeStory[@"story_hash"] : nil;

    self.uiTestStoryStateProbeView.accessibilityLabel = storyTitle.length ? storyTitle : @"No story selected";
    self.uiTestStoryStateProbeView.accessibilityValue = storyHash;
}

- (void)updateUITestTraverseFadeProbe {
    if (!self.uiTestTraverseFadeProbeView) {
        return;
    }

    // StoryPagesObjCViewController.m exposes both traversal fade and top-bar state as key=value tokens for UI tests.
    self.uiTestTraverseFadeProbeView.accessibilityValue = [NSString stringWithFormat:@"alpha=%.3f accumulator=%.3f offset=%.1f toolbar=%.1f nav=%.3f",
                                                           self.traverseView.alpha,
                                                           self.traverseFadeAccumulator,
                                                           self.currentPage.webView.scrollView.contentOffset.y,
                                                           self.toolbarScrollHandler ? self.toolbarScrollHandler.toolbarOffset : 0.0,
                                                           self.navigationBarFadeAlpha];
}

- (void)setTextButton {
    StoryDetailViewController *active = self.isDuoPagedReaderActive
        ? (self.duoPagedReaderViewController.activeStoryController ?: currentPage)
        : currentPage;
    [self setTextButton:active];
}

- (void)setTextButton:(StoryDetailViewController *)storyViewController {
    StoryDetailViewController *expected = self.isDuoPagedReaderActive
        ? (self.duoPagedReaderViewController.activeStoryController ?: currentPage)
        : currentPage;
    if (storyViewController != expected) return;

    BOOL enabled = storyViewController.pageIndex >= 0 ||
        (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryLocation >= 0);
    [self.traverseBar updateTextInTextView:storyViewController.inTextView enabled:enabled];
    [self.traverseBar updateSendEnabled:enabled];

    fontSettingsButton.enabled = enabled;
    self.styleBarButton.enabled = enabled;
    self.storyToolbar.styleButton.enabled = enabled;
    if (self.verticalStyleButton.enabled != enabled) self.verticalStyleButton.enabled = enabled;
    self.storyActionsBarButton.enabled = enabled;
    self.storyToolbar.storyActionsButton.enabled = enabled;
    if (self.verticalStoryActionsButton.enabled != enabled) self.verticalStoryActionsButton.enabled = enabled;
    originalStoryButton.enabled = enabled;
    if (self.verticalTextButton.enabled != enabled) self.verticalTextButton.enabled = enabled;
    if (self.verticalTextButton.selected != storyViewController.inTextView) {
        self.verticalTextButton.selected = storyViewController.inTextView;
    }
    if (self.verticalTextButton) {
        NSString *textTitle = storyViewController.inTextView ? [NBLocalization text:@"Story view"] : [NBLocalization text:@"Text view"];
        if (![self.verticalTextButton.title isEqualToString:textTitle]) {
            self.verticalTextButton.title = textTitle;
        }
        if (![self.verticalTextButton.accessibilityLabel isEqualToString:textTitle]) {
            self.verticalTextButton.accessibilityLabel = textTitle;
        }
    }
    if (self.verticalSendButton.enabled != enabled) self.verticalSendButton.enabled = enabled;
    if (self.verticalSettingsButton.enabled != enabled) self.verticalSettingsButton.enabled = enabled;
    if (self.verticalOriginalButton.enabled != enabled) self.verticalOriginalButton.enabled = enabled;

#if TARGET_OS_MACCATALYST
    if (@available(macCatalyst 16.0, *)) {
        fontSettingsButton.hidden = !enabled;
        self.styleBarButton.hidden = !enabled;
        originalStoryButton.hidden = !enabled;
    }
#endif
}

- (IBAction)openSendToDialog:(id)sender {
    [self endTouchDown:sender];
    [appDelegate showSendTo:self sender:sender];
}

- (UIBarButtonItem *)settingsPresentationBarButton {
    // StoryPagesObjCViewController.m keeps follow-up menus attached to the active native settings control.
    return self.usesVerticalReaderToolbar ? self.verticalSettingsButton : self.fontSettingsButton;
}

- (void)openStoryTrainerFromKeyboard:(id)sender {
    // don't have a tap target for the popover, but the settings button at least doesn't move
    [appDelegate openTrainStory:self.settingsPresentationBarButton];
}

- (void)finishMarkAsSaved:(NSDictionary *)params {
    [appDelegate.feedDetailViewController redrawUnreadStory];
    [self refreshHeaders];
    [self.currentPage flashCheckmarkHud:@"saved"];
}

- (BOOL)failedMarkAsSaved:(NSDictionary *)params {
    if (![[params objectForKey:@"story_id"]
          isEqualToString:[currentPage.activeStory objectForKey:@"story_hash"]]) {
        return NO;
    }

    [self informError:@"Failed to save story"];
    [appDelegate hidePopover];
    return YES;
}

- (void)finishMarkAsUnsaved:(NSDictionary *)params {
    [appDelegate.storiesCollection markStory:[params objectForKey:@"story"] asSaved:NO];
    [appDelegate.feedDetailViewController redrawUnreadStory];
    [self refreshHeaders];
    [self.currentPage flashCheckmarkHud:@"unsaved"];
}


- (BOOL)failedMarkAsUnsaved:(NSDictionary *)params {
    if (![[params objectForKey:@"story_id"]
          isEqualToString:[currentPage.activeStory objectForKey:@"story_hash"]]) {
        return NO;
    }
    
    [self informError:@"Failed to unsave story"];
    return YES;
}

- (BOOL)failedMarkAsUnread:(NSDictionary *)params {
    if (![[params objectForKey:@"story_id"]
          isEqualToString:[currentPage.activeStory objectForKey:@"story_hash"]]) {
        return NO;
    }
    
    [self informError:@"Failed to unread story"];
    return YES;
}

- (IBAction)showOriginalSubview:(id)sender {
    [appDelegate hidePopover];
    
    NSString *permalink = [appDelegate.activeStory objectForKey:@"story_permalink"];
    NSURL *url = [NSURL URLWithString:permalink];
    
    if (url == nil) {
        url = [NSURL URLWithDataRepresentation:[permalink dataUsingEncoding:NSUTF8StringEncoding] relativeToURL:nil];
    }
    
    [appDelegate showOriginalStory:url sender:self.usesVerticalReaderToolbar ? self.verticalOriginalButton : originalStoryButton];
}

- (IBAction)tapProgressBar:(id)sender {
    // StoryPagesObjCViewController.m presents the unread count in the unified 6F Top Band-Strip card (ReaderToastCardView.swift).
    [MBProgressHUD hideHUDForView:currentPage.webView animated:NO];
    NSInteger unreadCount = appDelegate.unreadCount;
    NSString *title = (unreadCount == 0)
        ? [NBLocalization text:@"No unread stories"]
        : [NBLocalization plural:@"%@ stories left" count:@(unreadCount)];
    [ReaderToastCardView showInView:[self readerToastHostView]
                              title:title
                           subtitle:nil
                              style:ReaderToastStyleInfo
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:1.2
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)subscribeToBlurblog {
    [self.currentPage subscribeToBlurblog];
}

- (IBAction)toggleTextView:(id)sender {
    [self endTouchDown:sender];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                           [appDelegate.activeStory objectForKey:@"story_feed_id"]];
    [appDelegate toggleFeedTextView:feedIdStr];
    
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController toggleTextViewForActiveStory];
    } else {
        [self.currentPage showTextOrStoryView];
        [self.nextPage showTextOrStoryView];
        [self.previousPage showTextOrStoryView];
    }
    
    [self.appDelegate.feedDetailViewController reload];
//    [self.appDelegate.feedDetailViewController changedStoryHeight:currentPage.webView.scrollView.contentSize.height];
}

- (IBAction)toggleStorySaved:(id)sender {
    [appDelegate.storiesCollection toggleStorySaved];
}

- (IBAction)toggleStoryUnread:(id)sender {
    [appDelegate.storiesCollection toggleStoryUnread];
    NSString *storyHash = appDelegate.activeStory[@"story_hash"];
    if (![appDelegate.feedDetailViewController refreshVisibleReadStateForStoryHash:storyHash]) {
        [appDelegate.feedDetailViewController reload]; // XXX only if successful?
    }
}

- (void)scrollPageDown:(id)sender {
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController turnToNextSpreadWithAnimated:YES];
        return;
    }
    [self.currentPage scrollPageDown:sender];
}

- (void)scrollPageUp:(id)sender {
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController turnToPreviousSpreadWithAnimated:YES];
        return;
    }
    [self.currentPage scrollPageUp:sender];
}

- (void)scrolltoComment {
    if (self.isDuoPagedReaderActive) {
        [self.duoPagedReaderViewController.activeStoryController scrolltoComment];
        return;
    }
    [self.currentPage scrolltoComment];
}

- (void)openShareDialog {
    if (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryController) {
        [self.duoPagedReaderViewController.activeStoryController openShareDialog];
        return;
    }
    [self.currentPage openShareDialog];
}

- (BOOL)canPerformAction:(SEL)action withSender:(id)sender {
    BOOL hasActiveStory = currentPage.pageIndex >= 0 ||
        (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryLocation >= 0);
    if (action == @selector(toggleStorySaved:)) {
        return hasActiveStory && [self readerKeyboardContextAvailable];
    }
    if (action == @selector(toggleTextView:) ||
        action == @selector(scrollPageDown:) ||
        action == @selector(scrollPageUp:) ||
        action == @selector(toggleStoryUnread:) ||
        action == @selector(toggleStorySaved:) ||
        action == @selector(showOriginalSubview:) ||
        action == @selector(openShareDialog) ||
        action == @selector(scrolltoComment) ||
        action == @selector(openStoryTrainerFromKeyboard:)) {
        return hasActiveStory;
    }
    return [super canPerformAction:action withSender:sender];
}

#pragma mark -
#pragma mark Styles

//- (BOOL)validateToolbarItem:(NSToolbarItem *)item {
//    if item.itemIdentifier ==
//    return !self.currentPage.view.isHidden;
//}

- (NSDictionary *)activeStoryForActions {
    if (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryController.activeStory) {
        return self.duoPagedReaderViewController.activeStoryController.activeStory;
    }
    return self.currentPage.activeStory ?: appDelegate.activeStory;
}

- (void)openStoryStyleFromActionsMenu {
    // StoryPagesObjCViewController.m scrolls the Style sheet directly to the Actions section when opened from Customize actions.
    if (self.usesVerticalReaderToolbar && self.verticalStyleButton) {
        [ReaderStyleButton openArea:ReaderAppearanceAreaDetail
                  scrollToAnchorKey:ReaderAppearance.bottomActionsKey
                 fromViewController:self
                         sourceView:nil
                         sourceRect:CGRectNull
                      barButtonItem:self.verticalStyleButton];
        return;
    }
    UIView *button = self.isCustomToolbarActive ? self.storyToolbar.styleButton : self.styleBarButton.customView;
    [ReaderStyleButton openArea:ReaderAppearanceAreaDetail
              scrollToAnchorKey:ReaderAppearance.bottomActionsKey
             fromViewController:self
                     sourceView:button
                     sourceRect:CGRectNull
                  barButtonItem:nil];
}

// StoryPagesObjCViewController.m: opens the custom themed Story Actions popover anchored directly to the
// square.grid.2x2 button in the iPhone StoryToolbar, iPad navigation bar, or Duo vertical side rail.
- (IBAction)openStoryActions:(id)sender {
    UIBarButtonItem *anchorItem = nil;
    UIView *anchorView = nil;
    UIPopoverArrowDirection arrowDirections = UIPopoverArrowDirectionAny;

    if (self.isCustomToolbarActive && self.storyToolbar.storyActionsButton) {
        anchorView = self.storyToolbar.storyActionsButton;
        arrowDirections = UIPopoverArrowDirectionUp;
    } else if (self.usesVerticalReaderToolbar && self.verticalStoryActionsButton) {
        anchorItem = self.verticalStoryActionsButton;
    } else if ([sender isKindOfClass:[UIBarButtonItem class]]) {
        anchorItem = (UIBarButtonItem *)sender;
    } else if ([sender isKindOfClass:[UIView class]]) {
        anchorView = (UIView *)sender;
        arrowDirections = UIPopoverArrowDirectionUp;
    } else {
        anchorItem = self.storyActionsBarButton ?: self.settingsPresentationBarButton;
    }

    StoryActionsMenuViewController *menuVC = [[StoryActionsMenuViewController alloc]
                                              initWithStoryPagesViewController:self
                                              barButtonItem:anchorItem
                                              sourceView:anchorView];
    CGSize availableSize = self.view.window ? self.view.window.bounds.size : self.view.bounds.size;
    CGSize contentSize = [menuVC computePreferredPopoverSizeWithAvailableSize:availableSize];

    if (anchorItem) {
        [appDelegate showPopoverWithViewController:menuVC
                                       contentSize:contentSize
                                     barButtonItem:anchorItem];
    } else if (anchorView) {
        [appDelegate showPopoverWithViewController:menuVC
                                       contentSize:contentSize
                                        sourceView:anchorView
                                        sourceRect:anchorView.bounds
                          permittedArrowDirections:arrowDirections];
    } else {
        [appDelegate showPopoverWithViewController:menuVC
                                       contentSize:contentSize
                                     barButtonItem:self.settingsPresentationBarButton];
    }
    menuVC.popoverPresentationController.backgroundColor = menuVC.popoverBackgroundColor;
}

// StoryPagesObjCViewController.m: the Style button opens the Style screen (ReaderAppearanceView.swift) on the open
// story: a sheet on iPhone, a popover pointing at the button on iPad.
- (IBAction)openStoryStyle:(id)sender {
    if (sender == self.verticalStyleButton) {
        [ReaderStyleButton openArea:ReaderAppearanceAreaDetail fromViewController:self sourceView:nil
                         sourceRect:CGRectNull barButtonItem:self.verticalStyleButton];
        return;
    }
    UIView *button = self.isCustomToolbarActive ? self.storyToolbar.styleButton : self.styleBarButton.customView;
    [ReaderStyleButton openArea:ReaderAppearanceAreaDetail fromViewController:self
                     sourceView:button sourceRect:CGRectNull barButtonItem:nil];
}

- (IBAction)toggleFontSize:(id)sender {
    UINavigationController *fontSettingsNavigationController = appDelegate.fontSettingsNavigationController;

    [fontSettingsNavigationController popToRootViewControllerAnimated:NO];
//    [appDelegate showPopoverWithViewController:fontSettingsNavigationController contentSize:CGSizeZero sourceNavigationController:self.navigationController barButtonItem:self.fontSettingsButton sourceView:nil sourceRect:CGRectZero permittedArrowDirections:UIPopoverArrowDirectionAny];
    
#if TARGET_OS_MACCATALYST
    UINavigationController *storiesNavController = appDelegate.storyPagesViewController.navigationController;
    UIView *sourceView = storiesNavController.view;
    CGRect sourceRect = CGRectMake(storiesNavController.view.frame.size.width - 59, 0, 20, 20);

    [appDelegate showPopoverWithViewController:fontSettingsNavigationController contentSize:CGSizeZero sourceView:sourceView sourceRect:sourceRect];
#else
    if (self.isCustomToolbarActive) {
        UIView *btn = self.storyToolbar.settingsButton;
        [appDelegate showPopoverWithViewController:fontSettingsNavigationController contentSize:CGSizeZero sourceView:btn sourceRect:btn.bounds permittedArrowDirections:UIPopoverArrowDirectionUp];
    } else {
        [appDelegate showPopoverWithViewController:fontSettingsNavigationController contentSize:CGSizeZero barButtonItem:self.settingsPresentationBarButton];
    }
#endif
}

- (void)setFontStyle:(NSString *)fontStyle {
    [self.currentPage setFontStyle:fontStyle];
    [self.nextPage setFontStyle:fontStyle];
    [self.previousPage setFontStyle:fontStyle];
    [self.duoPagedReaderViewController setFontStyle:fontStyle];
}

- (void)changeFontSize:(NSString *)fontSize {
    [self.currentPage changeFontSize:fontSize];
    [self.nextPage changeFontSize:fontSize];
    [self.previousPage changeFontSize:fontSize];
    [self.duoPagedReaderViewController changeFontSize:fontSize];
}

- (void)changeLineSpacing:(NSString *)lineSpacing {
    [self.currentPage changeLineSpacing:lineSpacing];
    [self.nextPage changeLineSpacing:lineSpacing];
    [self.previousPage changeLineSpacing:lineSpacing];
    [self.duoPagedReaderViewController changeLineSpacing:lineSpacing];
}

// StoryPagesObjCViewController.m swaps the style classes (ReaderAppearance.swift) on the stories that are
// already loaded, so a choice on the Style screen shows without reloading them, and syncs lead images/controls
// in storyDetailView.js when switching into or out of a lead-image header layout.
- (void)applyReaderAppearance {
    NSString *script = [NSString stringWithFormat:@"%@ if (typeof newsblurMarkLeadImage === 'function') { newsblurMarkLeadImage(); }",
                        [ReaderAppearance storyBodyClassScript]];
    for (StoryDetailViewController *page in @[self.currentPage ?: (id)NSNull.null, self.nextPage ?: (id)NSNull.null, self.previousPage ?: (id)NSNull.null]) {
        if (![page isKindOfClass:[StoryDetailObjCViewController class]]) continue;
        __weak StoryDetailObjCViewController *weakPage = page;
        [page.webView evaluateJavaScript:script completionHandler:^(id result, NSError *error) {
            [weakPage measureStoryHeaderHeight];
        }];
    }
    [self.duoPagedReaderViewController applyReaderAppearance];
}

- (void)changedFullscreen {
    if (self.useCustomToolbar) {
        // Custom toolbar is always active on iPhone; fullscreen setting only controls scroll-to-hide.
        // When fullscreen is off, ensure toolbar is fully visible.
        if (!self.allowFullscreen) {
            [self.toolbarScrollHandler reset];
            [self setToolbarOffset:0];
        }
    } else {
        BOOL wantHidden = self.allowFullscreen;
        if (wantHidden) {
            [self.navigationController setNavigationBarHidden:YES animated:YES];
        } else {
            [self.navigationController setNavigationBarHidden:NO animated:YES];
        }
        [self setNavigationBarHidden:wantHidden alsoTraverse:YES];
    }
}

- (void)changedAutoscroll {
    self.autoscrollActive = self.autoscrollAvailable;
}

- (BOOL)alwaysShowsStoryNavigation {
    return [[NSUserDefaults standardUserDefaults] boolForKey:@"story_always_show_navigation"];
}

- (void)changedAlwaysShowStoryNavigation {
    BOOL hasFeedOrFolder = appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
    if (!self.alwaysShowsStoryNavigation || !hasFeedOrFolder) return;

    if (self.traverseFloating) {
        // StoryPagesObjCViewController.m returns navigation that was resting with the article end to the screen edge.
        self.traversePinned = YES;
        self.traverseFloating = NO;
        self.traverseBottomConstraint.constant = self.traverseBottomGap;
        [self.view layoutIfNeeded];
    }
    // StoryPagesObjCViewController.m brings back navigation that had already faded on the open story.
    [self revealTraversalControls];
}

- (void)changedScrollOrientation {
    [self setNextPreviousButtons];
    // StoryPagesObjCViewController.m restores article interaction when changing the paging axis interrupts deceleration.
    self.isDraggingScrollview = NO;
    [self setWebViewsScrollEnabled:YES];
    [self.scrollView setAlwaysBounceHorizontal:self.isHorizontal];
    [self.scrollView setAlwaysBounceVertical:!self.isHorizontal];
    [self updateReaderDirection];
    [self reorientPages];
    [self updatePopGestureForScrollOrientation];
    [self.duoPagedReaderViewController changedScrollOrientation];
}

- (void)configureFullScreenPopGesture {
    if (self.fullScreenPopGesture != nil) {
        [self updatePopGestureForScrollOrientation];
        return;
    }

    UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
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

    [self.scrollView.panGestureRecognizer requireGestureRecognizerToFail:self.fullScreenPopGesture];
    if (self.duoPagedReaderViewController) {
        [self.duoPagedReaderViewController requireFailureOf:self.fullScreenPopGesture];
    }

    [self updatePopGestureForScrollOrientation];
}

- (void)updatePopGestureForScrollOrientation {
    UINavigationController *navController = self.navigationController ?: appDelegate.feedsNavigationController;
    BOOL swipeEnabled = [[[NSUserDefaults standardUserDefaults] stringForKey:@"story_detail_swipe_left_edge"]
                         isEqualToString:@"pop_to_story_list"];
    self.fullScreenPopGesture.enabled = self.isPhoneOrCompact && swipeEnabled && !self.isHorizontal;
    UIViewController *owner = self.isPhoneOrCompact ? self : appDelegate.detailViewController;
    // StoryPagesObjCViewController.m must not apply a retained reader's preference to another screen's Back gesture.
    if (navController.topViewController != owner || appDelegate.detailViewController.isDiscoverSitesVisible) return;
    navController.interactivePopGestureRecognizer.enabled = self.isPhoneOrCompact && swipeEnabled && self.isHorizontal;
}

- (void)updateStoriesTheme {
    [self.currentPage updateStoryTheme];
    [self.nextPage updateStoryTheme];
    [self.previousPage updateStoryTheme];
    [self.duoPagedReaderViewController applyTheme];
}

- (void)updateStoriesDirection {
    [self.currentPage updateStoryDirection];
    [self.nextPage updateStoryDirection];
    [self.previousPage updateStoryDirection];
    [self updateReaderDirection];
    [self.duoPagedReaderViewController updateStoriesDirection];
}

// StoryPagesObjCViewController.m mirrors horizontal paging and the story titles edge swipe for Arabic and Hebrew
// (StoryPagesViewController.swift). Page locations and content offsets stay measured from the left, so next/previous
// buttons, keyboard shortcuts, programmatic jumps and mark-read on page change are unaffected.
- (void)updateReaderDirection {
    if (!self.isViewLoaded) return;
    BOOL rightToLeft = NBLocalization.isRightToLeft;
    CGAffineTransform transform = [StoryPagerDirection pagerTransformWithHorizontal:self.isHorizontal rightToLeft:rightToLeft];
    [StoryPagerDirection apply:transform to:self.scrollView];
    StoryDetailViewController *pages[] = {currentPage, nextPage, previousPage};
    for (NSInteger index = 0; index < 3; index++) {
        [StoryPagerDirection apply:transform to:pages[index].viewIfLoaded];
    }
    self.storyTitlesEdgeRevealGesture.edges = [StoryPagerDirection leadingScreenEdgeWithRightToLeft:rightToLeft];
}

- (void)updateStatusBarTheme {
    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
        [self updateStatusBarState];
    }
}

#pragma mark -
#pragma mark HUDs

- (StoryDetailViewController *)activeToastStoryController {
    if (self.isDuoPagedReaderActive && self.duoPagedReaderViewController.activeStoryController) {
        return self.duoPagedReaderViewController.activeStoryController;
    }
    return self.currentPage;
}

- (UIView *)readerToastHostView {
    return self.view;
}

- (CGFloat)readerToastBottomOffset {
    // StoryPagesObjCViewController.m floats 6F toasts above the Kindle footer in Duo 2-up mode,
    // or 10pt above the live bottom traverse pills in continuous mode.
    if (self.isDuoPagedReaderActive) {
        return [DuoPagedReaderPreferences isFooterEnabledWithDefaults:NSUserDefaults.standardUserDefaults] ? 40.0 : 18.0;
    }
    if (self.usesVerticalReaderToolbar) {
        return 16.0;
    }
    if (!self.traverseView || self.traverseView.hidden || self.traverseView.alpha < 0.1) {
        return 14.0;
    }
    UIView *anchorBar = (self.traverseBar.leftGroupView && self.traverseBar.leftGroupView.window)
        ? self.traverseBar.leftGroupView
        : self.traverseView;
    if (anchorBar.window && !CGRectIsEmpty(anchorBar.bounds)) {
        CGRect barFrame = [anchorBar convertRect:anchorBar.bounds toView:self.view];
        CGFloat safeBottomY = CGRectGetMaxY(self.view.safeAreaLayoutGuide.layoutFrame);
        CGFloat barTopAboveSafeBottom = safeBottomY - CGRectGetMinY(barFrame);
        if (barTopAboveSafeBottom > 0.0) {
            return barTopAboveSafeBottom + 10.0;
        }
    }
    return 54.0;
}

- (UIColor *)readerToastAccentColor {
    NSDictionary *story = [self activeToastStoryController].activeStory ?: appDelegate.activeStory;
    id feedId = story[@"story_feed_id"];
    if (!feedId) return nil;
    NSDictionary *feed = [appDelegate getFeed:[NSString stringWithFormat:@"%@", feedId]];
    return [StoryHeaderLayout siteUIColorForFeed:feed];
}

- (void)showShareHUD:(NSString *)msg {
    [MBProgressHUD hideHUDForView:self.view animated:NO];
    self.currentPage.noStoryMessage.hidden = YES;
    // StoryPagesObjCViewController.m renders progress HUDs as a 6F Top Band-Strip loading card (ReaderToastCardView.swift).
    [ReaderToastCardView showInView:[self readerToastHostView]
                              title:msg ?: @""
                           subtitle:nil
                              style:ReaderToastStyleLoading
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:0
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)flashCheckmarkHud:(NSString *)messageType {
    [[self activeToastStoryController] flashCheckmarkHud:messageType];
}

- (void)showFetchingTextNotifier {
    StoryDetailViewController *targetPage = [self activeToastStoryController];
    NSDictionary *story = targetPage.activeStory ?: appDelegate.activeStory;
    NSString *subtitle = [ReaderToastCardView hostSubtitleForStory:story
                                                            suffix:[NBLocalization text:@"Text View"]];
    __weak StoryDetailViewController *weakPage = targetPage;
    [self showFetchingTextNotifierWithTitle:[NBLocalization text:@"Fetching text..."]
                                   subtitle:subtitle
                                accentColor:[self readerToastAccentColor]
                              cancelHandler:^{
        [weakPage cancelActiveTextFetch];
    }];
}

- (void)showFetchingTextNotifierWithTitle:(NSString *)title
                                 subtitle:(NSString *)subtitle
                              accentColor:(UIColor *)accentColor
                            cancelHandler:(void (^)(void))cancelHandler {
    // StoryPagesObjCViewController.m presents the 6F Top Band-Strip card for Text View and story change fetches.
    [ReaderToastCardView showInView:[self readerToastHostView]
                              title:title ?: [NBLocalization text:@"Fetching text..."]
                           subtitle:subtitle
                              style:ReaderToastStyleLoading
                        accentColor:accentColor ?: [self readerToastAccentColor]
                      cancelHandler:cancelHandler
                 showsDismissButton:NO
                   autoDismissAfter:0
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)hideNotifier {
    [ReaderToastCardView hideInView:self.view animated:YES];
}

#pragma mark -
#pragma mark Story Autoscroll

- (BOOL)autoscrollAvailable {
    return [[NSUserDefaults standardUserDefaults] boolForKey:@"story_autoscroll"];
}

- (void)setAutoscrollAvailable:(BOOL)available {
    [[NSUserDefaults standardUserDefaults] setBool:available forKey:@"story_autoscroll"];
}

- (NSTimeInterval)autoscrollSpeed {
    CGFloat speed = [[NSUserDefaults standardUserDefaults] doubleForKey:@"story_autoscroll_speed"];
    
    if (speed <= 0) {
        speed = 0.03;
    }
    
    return speed;
}

- (void)setAutoscrollSpeed:(NSTimeInterval)speed {
    [[NSUserDefaults standardUserDefaults] setDouble:speed forKey:@"story_autoscroll_speed"];
    
    // This will update the timer with the new speed.
    self.autoscrollActive = self.autoscrollActive;
    
    NSLog(@"set autoscroll speed to: %@", @(speed));  // log
}

- (BOOL)autoscrollActive {
    return self.autoscrollTimer != nil;
}

- (void)setAutoscrollActive:(BOOL)active {
    [self.autoscrollTimer invalidate];
    self.autoscrollTimer = nil;
    
    if (active && self.autoscrollAvailable) {
        self.autoscrollTimer = [NSTimer scheduledTimerWithTimeInterval:self.autoscrollSpeed target:self selector:@selector(autoscroll:) userInfo:nil repeats:YES];
    }
    
    [self updateAutoscrollButtons];
}

- (void)autoscroll:(NSTimer *)timer {
    WKWebView *webView = self.currentPage.webView;
    CGFloat position = webView.scrollView.contentOffset.y + 0.5;
    CGFloat maximum = (webView.scrollView.contentSize.height - webView.frame.size.height) + self.view.safeAreaInsets.bottom;
    
    if (position < maximum) {
        [webView.scrollView setContentOffset:CGPointMake(0, position) animated:NO];
    } else {
        self.autoscrollActive = NO;
    }
}

- (void)tappedStory {
    [self revealTraversalControls];
    [self revealStoryBars];
    if (self.autoscrollAvailable) {
        [self showAutoscrollBriefly:YES];
//    } else if (self.allowFullscreen) {
//        [self setNavigationBarHidden: !self.isNavigationBarHidden];
    }
}

// StoryPagesObjCViewController.m: a tap on a story read full screen brings the story's bars back along with
// the traversal buttons, exactly as scrolling up a little does (StoryDetailObjCViewController.m
// scrollViewDidScroll). Scrolling on down hides both again, since the scroll handler starts over from here.
- (void)revealStoryBars {
    if (self.usesVerticalReaderToolbar || self.appDelegate.isMac || !self.doneInitialDisplay) return;
    if (self.isCustomToolbarActive) {
        if (self.toolbarScrollHandler.toolbarOffset <= 0) return;
        [self.toolbarScrollHandler reset];
        [UIView animateWithDuration:0.2 delay:0 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
            [self setToolbarOffset:0];
        } completion:^(BOOL finished) {
            [self updateStatusBarState];
        }];
    } else {
        self.navBarFadeAccumulator = 0.0;
        [UIView animateWithDuration:0.2 delay:0 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
            [self setNavigationBarFadeAlpha:1.0];
        } completion:^(BOOL finished) {
            [self updateStatusBarState];
        }];
    }
}

- (void)revealTraversalControls {
    if (self.usesVerticalReaderToolbar) return;
    self.traverseFadeAccumulator = 0.0;
    self.traverseUpwardAccumulator = 0.0;
    [UIView animateWithDuration:0.2 delay:0 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
        self.traverseView.alpha = 1.0;
    } completion:nil];
    [self updateUITestTraverseFadeProbe];
}

- (void)showAutoscrollBriefly:(BOOL)briefly {
    if (self.usesVerticalReaderToolbar) {
        [self updateAutoscrollButtons];
        return;
    }
    if (!self.autoscrollAvailable || self.currentPage.webView.scrollView.contentSize.height - 200 <= self.currentPage.view.frame.size.height) {
        [self hideAutoscrollWithAnimation];
        return;
    }
    
    if (self.autoscrollView.alpha == 0) {
        if (self.isPhoneOrCompact) {
            self.autoscrollBottomConstraint.constant = 70;
        } else {
            self.autoscrollBottomConstraint.constant = 0;
        }
        
        [self.view layoutIfNeeded];
        
        [UIView animateWithDuration:0.2 animations:^{
            [self.view layoutIfNeeded];
            self.autoscrollView.alpha = 1;
        }];
    }
    
    if (briefly) {
        [self hideAutoscrollAfterDelay];
    }
}

- (void)hideAutoscrollAfterDelay {
    [self.autoscrollViewTimer invalidate];
    self.autoscrollViewTimer = [NSTimer scheduledTimerWithTimeInterval:2 target:self selector:@selector(hideAutoscrollWithAnimation) userInfo:nil repeats:NO];
}

- (void)hideAutoscrollWithAnimation {
    [self.autoscrollViewTimer invalidate];
    self.autoscrollViewTimer = nil;
    
    [self.view layoutIfNeeded];
    
    [UIView animateWithDuration:1 animations:^{
        [self.view layoutIfNeeded];
        self.autoscrollView.alpha = 0;
    }];
}

- (void)hideAutoscrollImmediately {
    [self.autoscrollViewTimer invalidate];
    self.autoscrollViewTimer = nil;
    self.autoscrollView.alpha = 0;
}

- (void)resetAutoscrollViewTimerIfNeeded {
    if (self.autoscrollViewTimer != nil) {
        [self hideAutoscrollAfterDelay];
    }
}

- (IBAction)autoscrollDisable:(UIButton *)sender {
    self.autoscrollAvailable = NO;
    self.autoscrollActive = NO;
    
    [self hideAutoscrollWithAnimation];
}

- (IBAction)autoscrollPauseResume:(UIButton *)sender {
    self.autoscrollActive = !self.autoscrollActive;
    
    [self resetAutoscrollViewTimerIfNeeded];
}

- (IBAction)autoscrollSlower:(UIButton *)sender {
    if (self.autoscrollSpeed < 1) {
        self.autoscrollSpeed = self.autoscrollSpeed * 2; // + 0.05;
    } else {
        NSLog(@"Minimum autoscroll speed reached");  // log
    }
    
    [self resetAutoscrollViewTimerIfNeeded];
}

- (IBAction)autoscrollFaster:(UIButton *)sender {
    if (self.autoscrollSpeed > 0.001) {
        self.autoscrollSpeed = self.autoscrollSpeed / 2; // - 0.05;
    } else {
        NSLog(@"Maximum autoscroll speed reached");  // log
    }
    
    [self resetAutoscrollViewTimerIfNeeded];
}

#pragma mark -
#pragma mark Story Traversal

- (IBAction)doNextUnreadStory:(id)sender {
    [self cancelPendingStoryPresentationForNavigation];
    NSInteger unreadCount = [appDelegate unreadCount];
    // StoryPagesObjCViewController.m honors the displayed Done action even if refreshed counts arrive before its chrome updates.
    if (self.traverseBar.showsDone || unreadCount <= 0) {
        self.waitingForNextUnreadFromServer = NO;
        [self.loadingIndicator stopAnimating];
        self.circularProgressView.hidden = NO;
        [self endTouchDown:sender];
        [appDelegate hideStoryDetailView];
        return;
    }
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) { [self changeToNextPage:sender]; return; }
    FeedDetailViewController *fdvc = appDelegate.feedDetailViewController;
    NSInteger nextLocation = [appDelegate.storiesCollection locationOfNextUnreadStory];
    BOOL pageFinished = appDelegate.feedDetailViewController.pageFinished;

    [self.loadingIndicator stopAnimating];
    
    [self endTouchDown:sender];
//    NSLog(@"doNextUnreadStory: %d (out of %d)", nextLocation, unreadCount);
    
    if (nextLocation == -1 && unreadCount > 0 && !pageFinished &&
        appDelegate.storiesCollection.feedPage < 100) {
        [self.loadingIndicator startAnimating];
        self.circularProgressView.hidden = YES;
        self.buttonNext.enabled = NO;
        // Fetch next page and see if it has the unreads.
        self.waitingForNextUnreadFromServer = YES;
        [fdvc fetchNextPage:nil];
    } else if (nextLocation == -1) {
        [appDelegate hideStoryDetailView];
    } else if (self.isDuoPagedReaderActive) {
        BOOL keepSidebarVisible = (sender == self.verticalNextButton);
        [self finishRetainingDuoSourceArticle];
        [appDelegate.feedDetailViewController prepareStorySelectionAtLocation:nextLocation];
        [self.duoPagedReaderViewController navigateToStoryAtLocation:nextLocation animated:YES hideHUD:!keepSidebarVisible];
        [self becomeFirstResponder];
    } else {
        [self changePage:nextLocation];
    }
}

- (IBAction)doPreviousStory:(id)sender {
    [self cancelPendingStoryPresentationForNavigation];
    if ([appDelegate.feedDetailViewController hasRetainedFirstPageStory]) { [self changeToPreviousPage:sender]; return; }
    [self endTouchDown:sender];
    [self.loadingIndicator stopAnimating];
    self.circularProgressView.hidden = NO;
    id previousStoryId = [appDelegate.storiesCollection popReadStory];
    if (!previousStoryId || [previousStoryId isEqual:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
        [self.appDelegate showColumn:UISplitViewControllerColumnSecondary debugInfo:@"doPreviousStory" animated:YES];
        [appDelegate hideStoryDetailView];
    } else {
        NSInteger previousLocation = [appDelegate.storiesCollection locationOfStoryId:previousStoryId];
        if (previousLocation == -1) {
            return [self doPreviousStory:sender];
        }
        if (self.isDuoPagedReaderActive) {
            BOOL keepSidebarVisible = (sender == self.verticalPreviousButton);
            [self finishRetainingDuoSourceArticle];
            [appDelegate.feedDetailViewController prepareStorySelectionAtLocation:previousLocation];
            [self.duoPagedReaderViewController navigateToStoryAtLocation:previousLocation animated:YES hideHUD:!keepSidebarVisible];
            [self becomeFirstResponder];
        } else {
            [self changePage:previousLocation];
        }
    }
}

@end
