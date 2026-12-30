//
//  StoryDetailObjCViewController.m
//  NewsBlur
//
//  Created by Samuel Clay on 6/24/10.
//  Copyright 2010 __MyCompanyName__. All rights reserved.
//

#import <AVFoundation/AVFoundation.h>
#import <Photos/Photos.h>
#import "StoryDetailObjCViewController.h"
#import "NewsBlurAppDelegate.h"
#import "FontSettingsViewController.h"
#import "UserProfileViewController.h"
#import "ShareViewController.h"
#import "Utilities.h"
#import "NSString+HTML.h"
#import "DataUtilities.h"
#import "FMDatabase.h"
#import "SBJson4.h"
#import "StringHelper.h"
#import "StoriesCollection.h"
#import "UIView+ViewController.h"
#import "JNWThrottledBlock.h"
#import "NewsBlur-Swift.h"

#define iPadPro12 (!self.isPhone && ([UIScreen mainScreen].bounds.size.height == 1366 || [UIScreen mainScreen].bounds.size.width == 1366))
#define iPadPro10 (!self.isPhone && ([UIScreen mainScreen].bounds.size.height == 1112 || [UIScreen mainScreen].bounds.size.width == 1112))

@interface StoryDetailObjCViewController ()

@property (nonatomic, strong) NSString *fullStoryHTML;
@property (nonatomic, strong) NSString *fallbackStoryHeaderHTML;
@property (nonatomic) NSUInteger storyLoadGeneration;
@property (nonatomic) NSUInteger readyStoryLoadGeneration;
@property (nonatomic) NSUInteger storyScrollActivityGeneration;
@property (nonatomic) NSUInteger scrollToTopGeneration;
@property (nonatomic, copy) NSString *storyLoadHash;
@property (nonatomic) BOOL storyAllowsReadChanges;
@property (nonatomic, strong) WKNavigation *storyNavigation;
@property (nonatomic) BOOL restoredStoryScrollPosition;
@property (nonatomic) BOOL awaitingStoryScrollRestoration;
@property (nonatomic) BOOL preparedWebViewFonts;
@property (nonatomic, readwrite) BOOL readyForPresentation;
@property (nonatomic) BOOL preparingStoryPresentation;
@property (nonatomic) BOOL fadesPreparedStory;
@property (nonatomic) NSUInteger presentationLayoutGeneration;
@property (nonatomic) BOOL checkingPresentationLayout;
@property (nonatomic) BOOL failedWebViewFontPreparation;
@property (nonatomic, strong) WKNavigation *fontWarmupNavigation;
@property (nonatomic, strong) WKNavigation *measuredFontWarmupNavigation;
@property (nonatomic) CFTimeInterval fontWarmupStarted;
@property (nonatomic) NSUInteger fontPreparationWaitGeneration;
@property (nonatomic, strong) NSString *lastWidthClassKey;
@property (nonatomic) CGSize lastLayoutSize;
@property (nonatomic) UIInterfaceOrientation lastLayoutOrientation;
@property (nonatomic) BOOL appliesDuoFullscreenFeedTitleInset;
@property (nonatomic) BOOL isUpdatingContentInset;
@property (nonatomic) BOOL isUserScrolling;
@property (nonatomic) BOOL hasScrolledAwayFromTop;
@property (nonatomic) BOOL hasLiveScrollFraction;
@property (nonatomic, weak) UIScrollView *observedContentOffsetScrollView;
@property (nonatomic, weak) UIScrollView *readerIndicatorScrollView;
@property (nonatomic) BOOL readerIndicatorWasAutomatic;
@property (nonatomic) UIEdgeInsets readerIndicatorPreviousInsets;
@property (nonatomic) UIEdgeInsets readerIndicatorAppliedInsets;
@property (nonatomic) UIEdgeInsets readerIndicatorPreviousHorizontalInsets;
@property (nonatomic) UIEdgeInsets readerIndicatorAppliedHorizontalInsets;
@property (nonatomic) BOOL suppressStoryImageTap;
@property (nonatomic, strong, readwrite) UITapGestureRecognizer *storyTapGesture;
@property (nonatomic, strong, readwrite) UITapGestureRecognizer *storyDoubleTapGesture;
@property (nonatomic) BOOL hasAppliedDuoPagedColumnOffset;
@property (nonatomic) CGFloat lastAppliedDuoPagedColumnOffsetX;

- (NSString *)embedResourcesInCSS:(NSString *)css bundle:(NSBundle *)bundle;
- (NSInteger)storyContentWidth;
- (BOOL)openDailyBriefingStoryForURL:(NSURL *)url;
- (NSString *)clusterStoriesHTML;
- (NSString *)dataURLForImage:(UIImage *)image mimeType:(NSString *)mimeType;
- (BOOL)isClusterMarkReadEnabled;
- (BOOL)isClusterStoryRead:(NSDictionary *)clusterStory;
- (NSString *)clusterSentimentHTMLForScore:(NSInteger)score;
- (NSString *)clusterTierBadgeHTMLForStory:(NSDictionary *)clusterStory;
- (void)refreshClusterStories;
- (void)invalidateStoryLoad;
- (BOOL)isCurrentStoryLoad:(NSUInteger)generation;
- (NSTimeInterval)fontPreparationTimeout;
- (void)updateReaderScrollIndicatorInsets:(BOOL)independentHeader;
- (StoryHiddenTextState *)currentHiddenText;
- (BOOL)displaysOriginalText;
- (NSString *)hiddenTextToggleHTML;
- (void)toggleHiddenText;
- (void)fetchStoryShowingChanges:(BOOL)showChanges hiddenText:(BOOL)showHiddenText;
- (void)fetchTextViewShowingHiddenText:(BOOL)showHiddenText checkCache:(BOOL)checkCache;
- (void)applyPaperBackgroundColor;

/// The page's "Show hidden text" state (HiddenTextTraining.swift), kept apart from activeStory, which
/// refreshHeaders replaces whenever the story list changes.
@property (nonatomic, strong) StoryHiddenTextState *hiddenText;
@property (nonatomic, readwrite) CGFloat measuredHeaderHeight;

@end

@implementation StoryDetailObjCViewController

@synthesize activeStoryId;
@synthesize activeStory;
@synthesize innerView;
@synthesize webView;
@synthesize feedTitleGradient;
@synthesize noStoryMessage;
@synthesize pullingScrollview;
@synthesize pageIndex;
@synthesize storyHUD;
@synthesize inTextView;
@synthesize isRecentlyUnread;

#pragma mark -
#pragma mark View boilerplate

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
	
    if ((self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil])) {
    }
    return self;
}

- (void)setWebView:(WKWebView *)newWebView {
    if (webView != newWebView && _observedContentOffsetScrollView) {
        // StoryDetailObjCViewController.m detaches contentOffset KVO before swapping web views so the old
        // scroll view never keeps a dangling observer and dealloc never unregisters an unobserved scroll view.
        UIScrollView *observedScrollView = _observedContentOffsetScrollView;
        [observedScrollView removeObserver:self forKeyPath:@"contentOffset"];
        _observedContentOffsetScrollView = nil;
    }
    webView = newWebView;
}

- (void)dealloc {
    // StoryDetailObjCViewController.m removes contentOffset KVO only from the scroll view it observed.
    UIScrollView *observedScrollView = _observedContentOffsetScrollView;
    if (observedScrollView) {
        [observedScrollView removeObserver:self forKeyPath:@"contentOffset"];
        _observedContentOffsetScrollView = nil;
    }
    [[NSNotificationCenter defaultCenter] removeObserver:self];
}

- (NSString *)description {
    NSString *page = appDelegate.storyPagesViewController.currentPage == self ? @"currentPage" : appDelegate.storyPagesViewController.previousPage == self ? @"previousPage" : appDelegate.storyPagesViewController.nextPage == self ? @"nextPage" : @"unattached page";
    return [NSString stringWithFormat:@"%@", page];
}

- (void)applyPaperBackgroundColor {
    // StoryDetailObjCViewController.m keeps the root view, WKWebView, scroll view, and pre-paint
    // under-page backing synced to the active theme paper color so WebKit never flashes white.
    UIColor *paper = self.duoPagedMode
        ? [DuoPagedReaderPreferences paperColor]
        : UIColorFromLightSepiaMediumDarkRGB(NEWSBLUR_WHITE_COLOR, 0xF3E2CB, 0x222222, 0x000000);
    self.view.backgroundColor = paper;
    self.webView.opaque = NO;
    self.webView.backgroundColor = paper;
    self.webView.scrollView.backgroundColor = paper;
    if (@available(iOS 15.0, *)) {
        self.webView.underPageBackgroundColor = paper;
    }
}

- (void)viewDidLoad {
    [super viewDidLoad];
    [self applyPaperBackgroundColor];
    
    self.view.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;

    // StoryDetailObjCViewController.m: a Header layout chosen on the Style screen (ReaderAppearance.swift) decides
    // whether the site's bar lies over the story, on the pages that are already loaded too.
    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(readerAppearanceDidChange:)
                                                 name:ReaderAppearance.didChangeNotification
                                               object:nil];
    
    AVAudioSession *audioSession = [AVAudioSession sharedInstance];
    // Embedded videos need playback in silent mode. Preserve ListenPlayer.swift's mixing settings if it owns playback.
    if (![audioSession.category isEqualToString:AVAudioSessionCategoryPlayback]) {
        [audioSession setCategory:AVAudioSessionCategoryPlayback error:nil];
    }
    
    WKWebViewConfiguration *configuration = [WKWebViewConfiguration new];
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSString *videoPlayback = [preferences stringForKey:@"video_playback"];

    configuration.allowsInlineMediaPlayback = ![videoPlayback isEqualToString:@"fullscreen"];

    self.webView = [[StoryTextWebView alloc] initWithFrame:self.view.bounds configuration:configuration];
    self.webView.clipsToBounds = YES;
    self.preparedWebViewFonts = NO;
    self.failedWebViewFontPreparation = NO;
    [self applyPaperBackgroundColor];

    [self.view addSubview:self.webView];

    self.webView.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.webView.navigationDelegate = self;
    self.webView.allowsLinkPreview = YES;
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(updateReaderMotionPreference)
                                                name:ReaderMotion.preferenceDidChangeNotification object:nil];
    
    [self.webView.scrollView setDirectionalLockEnabled:YES];
    [self.webView.scrollView setAlwaysBounceVertical:appDelegate.storyPagesViewController.isHorizontal];
    [self.webView.scrollView setDelaysContentTouches:NO];
    [self.webView.scrollView setDecelerationRate:UIScrollViewDecelerationRateNormal];
    [self.webView.scrollView setAutoresizingMask:(UIViewAutoresizingFlexibleWidth |
                                                     UIViewAutoresizingFlexibleHeight)];
    
    self.webView.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
    // Content inset is set dynamically in updateContentInsetForNavigationBarAlpha:
    self.webView.scrollView.delegate = self;

    [self.webView.scrollView addObserver:self forKeyPath:@"contentOffset"
                                 options:NSKeyValueObservingOptionNew | NSKeyValueObservingOptionOld
                                 context:nil];
    self.observedContentOffsetScrollView = self.webView.scrollView;
    
    [self.appDelegate prepareWebView:self.webView completionHandler:nil];
    
    [self clearWebView];

    UITapGestureRecognizer *doubleTapGesture = [[UITapGestureRecognizer alloc]
                                                initWithTarget:self action:@selector(doubleTap:)];
    doubleTapGesture.numberOfTapsRequired = 2;
    doubleTapGesture.delegate = self;
    self.storyDoubleTapGesture = doubleTapGesture;
    [self.webView addGestureRecognizer:doubleTapGesture];
    
    UITapGestureRecognizer *tapGesture = [[UITapGestureRecognizer alloc]
                                          initWithTarget:self action:@selector(tap:)];
    tapGesture.numberOfTapsRequired = 1;
    tapGesture.delegate = self;
    [tapGesture requireGestureRecognizerToFail:doubleTapGesture];
    self.storyTapGesture = tapGesture;
    // StoryDetailObjCViewController.m suppresses taps in scrollViewWillBeginDragging: so the article pan can reset independently.
    [self.webView addGestureRecognizer:tapGesture];
    [self configureDuoPagedTapGesture];
    
    UITapGestureRecognizer *doubleDoubleTapGesture = [[UITapGestureRecognizer alloc]
                                                      initWithTarget:self
                                                      action:@selector(doubleTap:)];
    doubleDoubleTapGesture.numberOfTouchesRequired = 2;
    doubleDoubleTapGesture.numberOfTapsRequired = 2;
    doubleDoubleTapGesture.delegate = self;
    [self.webView addGestureRecognizer:doubleDoubleTapGesture];
    
    UIPinchGestureRecognizer *pinchGesture = [[UIPinchGestureRecognizer alloc]
                                              initWithTarget:self action:@selector(pinchGesture:)];
    [self.webView addGestureRecognizer:pinchGesture];
    
    [[ThemeManager themeManager] addThemeGestureRecognizerToView:self.webView];
    
    self.pageIndex = -2;
    self.inTextView = NO;
    
    _orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
}

- (BOOL)isCurrentVisibleStoryPage {
    if (self.duoPagedMode) {
        return self.duoPagedOwner != nil && [self.duoPagedOwner isVisiblePageController:self];
    }
    return self.appDelegate.storyPagesViewController.currentPage == self;
}

- (BOOL)isActiveVisibleStoryPage {
    if (self.duoPagedMode) {
        return self.duoPagedOwner != nil && self.duoPagedOwner.activeStoryController == self;
    }
    return self.appDelegate.storyPagesViewController.currentPage == self;
}

- (CGFloat)currentScrollFraction {
    UIScrollView *scrollView = self.webView.scrollView;
    if (!scrollView || scrollView.contentSize.height <= 0) return 0;
    return MAX(0.0, MIN(1.0, scrollView.contentOffset.y / scrollView.contentSize.height));
}

- (void)recordTimelessScrollDepth {
    NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];
    if (storyHash.length == 0 || [self.activeStory objectForKey:@"timeless"] == nil) return;
    UIScrollView *scrollView = self.webView.scrollView;
    if (!scrollView) return;
    UIEdgeInsets insets = scrollView.adjustedContentInset;
    CGFloat contentHeight = scrollView.contentSize.height;
    CGFloat viewportHeight = CGRectGetHeight(scrollView.bounds);
    if (!isfinite(contentHeight) || contentHeight <= 0 || !isfinite(viewportHeight) || viewportHeight <= 0) return;
    CGFloat minOffset = -insets.top;
    CGFloat maxOffset = MAX(minOffset, contentHeight + insets.bottom - viewportHeight);
    CGFloat scrollable = MAX(1.0, maxOffset - minOffset);
    CGFloat depth = (scrollView.contentOffset.y - minOffset) / scrollable;
    [[TimelessReadsStore shared] recordScrollDepth:depth forStoryHash:storyHash];
}

- (void)restoreScrollFraction:(CGFloat)fraction {
    CGFloat clamped = MAX(0.0, MIN(1.0, fraction));
    scrollPct = clamped;
    self.hasLiveScrollFraction = YES;
    UIScrollView *scrollView = self.webView.scrollView;
    if (!self.hasStory || self.webView.hidden || scrollView.contentSize.height <= 0) return;
    CGFloat targetY = floor(clamped * scrollView.contentSize.height);
    CGFloat maxY = MAX(-scrollView.adjustedContentInset.top, scrollView.contentSize.height - CGRectGetHeight(self.webView.frame));
    if (targetY > maxY) targetY = maxY;
    if (clamped <= 0.001) targetY = -scrollView.adjustedContentInset.top;
    [scrollView setContentOffset:CGPointMake(0, targetY) animated:NO];
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldReceiveTouch:(UITouch *)touch {
//    NSLog(@"%@: taps: %@, state: %@", gestureRecognizer.class, @(touch.tapCount), @(gestureRecognizer.state));
    if (self.isViewLoaded) {
        // StoryDetailObjCViewController.m yields touches starting on the bottom Home Indicator strip
        // so story tap and double-tap recognizers never compete with system Home Bar gestures.
        CGPoint viewLocation = [touch locationInView:self.view];
        if ([DuoPagedHomeIndicatorDecision isInBottomHomeIndicatorZoneWithPointY:viewLocation.y
                                                               containerHeight:CGRectGetHeight(self.view.bounds)
                                                           bottomSafeAreaInset:self.view.safeAreaInsets.bottom]) {
            return NO;
        }
    }
    if (self.duoPagedMode && [self isKindOfClass:StoryDetailViewController.class]) {
        StoryDetailViewController *storyVC = (StoryDetailViewController *)self;
        [self.duoPagedOwner noteInteractionIn:storyVC];
        // StoryDetailObjCViewController.m yields double-tap inside Duo's 16% page-turn edge zones
        // so single-taps turn pages immediately without waiting for UIKit's ~350ms double-tap timeout.
        if (gestureRecognizer == self.storyDoubleTapGesture && self.webView) {
            CGPoint touchPoint = [touch locationInView:self.webView];
            if ([self.duoPagedOwner isInEdgeTapZoneAtPoint:touchPoint from:storyVC]) {
                return NO;
            }
        }
    }
    inDoubleTap = (touch.tapCount == 2);
    if ([gestureRecognizer isKindOfClass:UITapGestureRecognizer.class] &&
        ((UITapGestureRecognizer *)gestureRecognizer).numberOfTapsRequired == 1) {
        // StoryDetailObjCViewController.m remembers momentum before this touch can stop it.
        self.suppressStoryImageTap = self.webView.scrollView.isDragging || self.webView.scrollView.isDecelerating;
    }
    
    CGPoint pt = [self pointForGesture:gestureRecognizer];
    if (pt.x == CGPointZero.x && pt.y == CGPointZero.y) return YES;
//    NSLog(@"Tapped point: %@", NSStringFromCGPoint(pt));
    
    if (inDoubleTap) {
        self.webView.scrollView.scrollEnabled = NO;
        [self performSelector:@selector(deferredEnableScrolling) withObject:nil afterDelay:0.0];
    }
    
    return YES;
}

- (void)setDuoPagedOwner:(DuoPagedReaderViewController *)duoPagedOwner {
    _duoPagedOwner = duoPagedOwner;
    [self configureDuoPagedTapGesture];
}

- (void)configureDuoPagedTapGesture {
    if (!self.duoPagedMode || !self.storyTapGesture) return;
    UIPanGestureRecognizer *duoPan = self.duoPagedOwner.pagePanGestureRecognizer;
    if (duoPan) {
        // StoryDetailObjCViewController.m ensures cancelled Duo page swipes never also fire webView single-taps.
        [self.storyTapGesture requireGestureRecognizerToFail:duoPan];
    }
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldRecognizeSimultaneouslyWithGestureRecognizer:(UIGestureRecognizer *)otherGestureRecognizer {
//    NSLog(@"Should conflict? \n\tgesture:%@ \n\t  other:%@",
//          gestureRecognizer, otherGestureRecognizer);
    if (self.duoPagedMode && self.duoPagedOwner) {
        UIPanGestureRecognizer *duoPan = self.duoPagedOwner.pagePanGestureRecognizer;
        if (duoPan &&
            ((gestureRecognizer == self.storyTapGesture && otherGestureRecognizer == duoPan) ||
             (gestureRecognizer == duoPan && otherGestureRecognizer == self.storyTapGesture))) {
            return NO;
        }
    }
    return YES;
}

- (BOOL)canOpenStoryImageForAccessibility:(BOOL)accessibility {
    UIScrollView *scrollView = self.webView.scrollView;
    return !scrollView.isDragging && !scrollView.isDecelerating &&
        (accessibility || (!self.suppressStoryImageTap && !inDoubleTap));
}

- (void)tap:(UITapGestureRecognizer *)gestureRecognizer {
//    NSLog(@"Gesture tap: %ld (%ld) - %d", (long)gestureRecognizer.state, (long)UIGestureRecognizerStateEnded, inDoubleTap);
    [[ReadTimeTracker shared] recordActivity];

    if (gestureRecognizer.state == UIGestureRecognizerStateEnded && gestureRecognizer.numberOfTouches == 1 && self.presentedViewController == nil) {
        if (![self canOpenStoryImageForAccessibility:NO]) return;
        if (self.duoPagedMode && self.duoPagedOwner.shouldSuppressStoryTap) return;
        CGPoint pt = [self pointForGesture:gestureRecognizer];
        if (pt.x == CGPointZero.x && pt.y == CGPointZero.y) return;
        if (inDoubleTap) return;
        NSUInteger generation = self.storyLoadGeneration;
        NSUInteger panGeneration = self.duoPagedMode ? self.duoPagedOwner.panGeneration : 0;
        CGPoint offset = self.webView.scrollView.contentOffset;

        if (self.duoPagedMode && [self isKindOfClass:StoryDetailViewController.class]) {
            // StoryDetailObjCViewController.m collapses image, highlight, and blank-tap detection into a single
            // JS IPC round-trip in Duo 2-up mode so page-turn edge taps feel instantaneous.
            StoryDetailViewController *storyVC = (StoryDetailViewController *)self;
            BOOL checkHighlight = storyVC.canHighlightCurrentStory;
            NSString *script = [NSString stringWithFormat:@"typeof newsblurClassifyDuoTapAt === 'function' ? newsblurClassifyDuoTapAt(%f, %f, %f, %f, %f, %@) : null",
                                pt.x, pt.y, offset.x, offset.y, self.webView.bounds.size.width,
                                checkHighlight ? @"true" : @"false"];
            [self.webView evaluateJavaScript:script completionHandler:^(id result, NSError *error) {
                if (generation != self.storyLoadGeneration || !self.isCurrentVisibleStoryPage) return;
                if (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap) return;
                if (![result isKindOfClass:NSDictionary.class]) {
                    [self continueTapAtPoint:pt panGeneration:panGeneration];
                    return;
                }
                NSDictionary *classified = (NSDictionary *)result;
                NSString *type = [classified[@"type"] isKindOfClass:NSString.class] ? classified[@"type"] : @"";
                if ([type isEqualToString:@"image"]) return;
                if ([type isEqualToString:@"highlight"]) {
                    NSDictionary *hit = [classified[@"highlight"] isKindOfClass:NSDictionary.class] ? classified[@"highlight"] : nil;
                    if (hit) {
                        [storyVC presentHighlightActionSheetForHit:hit atPoint:pt];
                        return;
                    }
                }
                if (![type isEqualToString:@"blank"]) return;
                [storyVC listenHandleTapAt:pt completion:^(BOOL handled) {
                    if (handled || generation != self.storyLoadGeneration || !self.isCurrentVisibleStoryPage) return;
                    if (![self canOpenStoryImageForAccessibility:NO]) return;
                    if (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap) return;
                    [self.duoPagedOwner handleBlankTapAt:pt from:storyVC];
                }];
            }];
            return;
        }

        // storyDetailView.js opens article images without triggering the reader's chrome gesture.
        [self.webView evaluateJavaScript:[NSString stringWithFormat:@"newsblurOpenImageAt(%f, %f, %f, %f, %f)",
                                         pt.x, pt.y, offset.x, offset.y, self.webView.bounds.size.width] completionHandler:^(id openedImage, NSError *error) {
            if (generation != self.storyLoadGeneration || !self.isCurrentVisibleStoryPage) return;
            if (self.duoPagedMode && (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap)) return;
            if ([openedImage isKindOfClass:NSNumber.class] && [openedImage boolValue]) return;
            if (![self isKindOfClass:StoryDetailViewController.class]) {
                [self continueTapAtPoint:pt panGeneration:panGeneration];
                return;
            }
            // StoryDetailViewController.swift offers Remove Highlight when tapping a highlighted passage.
            [(StoryDetailViewController *)self handleHighlightTapAt:pt completion:^(BOOL highlightHandled) {
                if (highlightHandled || generation != self.storyLoadGeneration || !self.isCurrentVisibleStoryPage) return;
                if (self.duoPagedMode && (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap)) return;
                // Listen/ListenStoryBridge.swift jumps playback to a tapped paragraph of the story being read aloud.
                [(StoryDetailViewController *)self listenHandleTapAt:pt completion:^(BOOL handled) {
                    if (!handled && generation == self.storyLoadGeneration && self.isCurrentVisibleStoryPage) {
                        [self continueTapAtPoint:pt panGeneration:panGeneration];
                    }
                }];
            }];
        }];
    }
}

- (void)continueTapAtPoint:(CGPoint)pt panGeneration:(NSUInteger)panGeneration {
    if (self.duoPagedMode && (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap)) {
        return;
    }
    NSUInteger generation = self.storyLoadGeneration;
    CGPoint offset = self.webView.scrollView.contentOffset;
    [self.webView evaluateJavaScript:[NSString stringWithFormat:@"newsblur_is_blank_story_tap_at(%f, %f, %f, %f, %f)",
                                     pt.x, pt.y, offset.x, offset.y, self.webView.bounds.size.width] completionHandler:^(id blank, NSError *error) {
        if (generation == self.storyLoadGeneration && self.isCurrentVisibleStoryPage &&
            [self canOpenStoryImageForAccessibility:NO] && [blank isKindOfClass:NSNumber.class] && [blank boolValue]) {
            if (self.duoPagedMode && [self isKindOfClass:StoryDetailViewController.class]) {
                if (self.duoPagedOwner.panGeneration != panGeneration || self.duoPagedOwner.shouldSuppressStoryTap) return;
                [self.duoPagedOwner handleBlankTapAt:pt from:(StoryDetailViewController *)self];
            } else {
                [self.appDelegate.storyPagesViewController tappedStory];
            }
        }
    }];
}

- (void)doubleTap:(UITapGestureRecognizer *)gestureRecognizer {
//    NSLog(@"Gesture double tap: %d (%d) - %d", gestureRecognizer.state, UIGestureRecognizerStateEnded, inDoubleTap);
    if (gestureRecognizer.state == UIGestureRecognizerStateEnded && inDoubleTap) {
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
        } else {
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
            [self showOriginalStory:gestureRecognizer];
        } else if (showText) {
            [self fetchTextView];
        } else if (markUnread) {
            [appDelegate.storiesCollection toggleStoryUnread];
            NSString *storyHash = appDelegate.activeStory[@"story_hash"];
            if (![appDelegate.feedDetailViewController refreshVisibleReadStateForStoryHash:storyHash]) {
                [appDelegate.feedDetailViewController reloadWithSizing];
            }
        } else if (saveStory) {
            [appDelegate.storiesCollection toggleStorySaved];
            [appDelegate.feedDetailViewController reloadWithSizing];
        }
        inDoubleTap = NO;
        [self performSelector:@selector(deferredEnableScrolling) withObject:nil afterDelay:0.0];
        appDelegate.storyPagesViewController.autoscrollActive = NO;
    }
}

- (void)pinchGesture:(UIPinchGestureRecognizer *)gestureRecognizer {
    if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone || gestureRecognizer.state != UIGestureRecognizerStateEnded) {
        return;
    }
    
    appDelegate.storyPagesViewController.forceNavigationBarShown = gestureRecognizer.scale < 1;
    [appDelegate.storyPagesViewController changedFullscreen];
}

- (void)screenEdgeSwipe:(UITapGestureRecognizer *)gestureRecognizer {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    BOOL swipeEnabled = [[userPreferences stringForKey:@"story_detail_swipe_left_edge"]
                         isEqualToString:@"pop_to_story_list"];
    
    if (swipeEnabled && gestureRecognizer.state == UIGestureRecognizerStateEnded) {
        [appDelegate hideStoryDetailView];
    }
}

- (void)deferredEnableScrolling {
    if (self.duoPagedMode) {
        self.webView.scrollView.scrollEnabled = NO;
        return;
    }
    StoryPagesViewController *pages = self.appDelegate.storyPagesViewController;
    BOOL horizontalPaging = pages.isHorizontal && pages.isDraggingScrollview;
    // StoryDetailObjCViewController.m keeps asynchronous article loading and double-tap callbacks from interrupting a page swipe.
    self.webView.scrollView.scrollEnabled = !horizontalPaging &&
        (self.appDelegate.detailViewController.isPhoneOrCompact || !self.appDelegate.detailViewController.storyTitlesInGridView);
}

- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];

    if (self.duoPagedMode && self.duoPagedOwner != nil) {
        return;
    }

    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    // StoryDetailObjCViewController.m retains only the captured article while UIKit temporarily removes the compact stack.
    if (self.parentViewController == pages && pages.currentPage == self && self.hasStory &&
        [appDelegate.detailViewController preservesArticleDuringSplitCollapse:self]) return;
    BOOL isOwnedActiveArticle = self.parentViewController == pages && pages.currentPage == self &&
        self.hasStory && [self.activeStoryId isEqualToString:appDelegate.activeStory[@"story_hash"]];
    BOOL isVisibleCompactReader = pages.parentViewController == appDelegate.feedsNavigationController &&
        appDelegate.feedsNavigationController.topViewController == pages;
    BOOL isOwnedExpandedReader = pages.parentViewController == appDelegate.detailViewController &&
        !appDelegate.detailViewController.isCompact;
    BOOL isOwnedInlineReader = !appDelegate.detailViewController.isPhoneOrCompact &&
        appDelegate.detailViewController.storyTitlesInGridView &&
        pages.parentViewController != nil;
    // StoryDetailObjCViewController.m can receive a departing split column's disappearance after its reader has moved,
    // or a SwiftUI inline List/Magazine/Grid host updating around a tall active story.
    if (isOwnedActiveArticle && (isVisibleCompactReader || isOwnedExpandedReader || isOwnedInlineReader)) return;

    UINavigationController *feedsNav = appDelegate.feedsNavigationController;
    BOOL isRetainedInCurrentFeedList = self.parentViewController == pages &&
        self.isPhoneOrCompact &&
        self.hasStory &&
        !self.webView.hidden &&
        self.readyStoryLoadGeneration == self.storyLoadGeneration &&
        self.activeStoryId.length > 0 &&
        feedsNav != nil &&
        feedsNav.topViewController == appDelegate.feedDetailViewController &&
        appDelegate.feedDetailViewController != nil &&
        [appDelegate.storiesCollection locationOfStoryId:self.activeStoryId] >= 0;
    // StoryDetailObjCViewController.m retains painted pages when popping back to Story Titles in the same feed
    // so re-opening the story or a preloaded neighbor slides in immediately; popping to Feeds or switching feeds still clears.
    if (isRetainedInCurrentFeedList) return;
    
    if (!appDelegate.showingSafariViewController &&
        appDelegate.feedsNavigationController.visibleViewController != (UIViewController *)appDelegate.shareViewController &&
        appDelegate.feedsNavigationController.visibleViewController != (UIViewController *)appDelegate.trainerViewController &&
        appDelegate.feedsNavigationController.visibleViewController != (UIViewController *)appDelegate.originalStoryViewController) {
        [self clearStory];
    }
}

- (void)viewWillDisappear:(BOOL)animated {
    [super viewWillDisappear:animated];
    if (!self.isPhoneOrCompact) {
        [appDelegate.feedDetailViewController.view endEditing:YES];
    }
    [self storeScrollPosition:NO];

    // StoryDetailObjCViewController.m keeps a visible document alive while Safari or sharing covers it.
    if (!self.hasStory || self.webView.hidden) {
        [self invalidateStoryLoad];
    }
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];

#if TARGET_OS_MACCATALYST
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    [self.navigationController setToolbarHidden:YES animated:animated];
#endif

    if (!self.isPhoneOrCompact) {
        [appDelegate.feedDetailViewController.view endEditing:YES];
    }

    UINavigationController *navController = appDelegate.storyPagesViewController.navigationController ?: self.navigationController;
    if (navController.interactivePopGestureRecognizer) {
        [self.webView.scrollView.panGestureRecognizer requireGestureRecognizerToFail:navController.interactivePopGestureRecognizer];
    }

    // Set initial content inset based on nav bar visibility
    [self updateContentInsetForNavigationBarAlpha:appDelegate.storyPagesViewController.navigationBarFadeAlpha];

    // When custom toolbar is hidden, scroll up to fill the toolbar gap
    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
    if (pagesVC.isCustomToolbarActive) {
        CGFloat toolbarOffset = pagesVC.toolbarScrollHandler.toolbarOffset;
        if (toolbarOffset > 0 && !self.restoredStoryScrollPosition && !self.hasScrolledAwayFromTop) {
            UIScrollView *sv = self.webView.scrollView;
            CGFloat topRest = -sv.contentInset.top;
            sv.contentOffset = CGPointMake(sv.contentOffset.x, topRest + toolbarOffset);
        }
    }

    if (_orientation != (self.view.window ?: self.webView.window).windowScene.interfaceOrientation) {
        _orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
        NSLog(@"Found stale orientation in story detail: %@", NSStringFromCGSize(self.view.bounds.size));
    }

    if (!self.hasStory) {
        [self drawStory];
    }
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    
    // Fix the position and size; can probably remove this once all views use auto layout
    CGRect viewFrame = self.view.frame;
    CGSize superSize = self.view.superview.bounds.size;
    
    if (viewFrame.size.height > superSize.height) {
        self.view.frame = CGRectMake(viewFrame.origin.x, viewFrame.origin.y, viewFrame.size.width, superSize.height);
    }
}

- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];

    BOOL preserveLivePosition = hasScrolled && !self.awaitingStoryScrollRestoration &&
        !self.preparingStoryPresentation && self.hasStory && self.webView.scrollView.contentSize.height > 0 &&
        !CGSizeEqualToSize(self.view.bounds.size, size);
    if (preserveLivePosition) {
        // StoryDetailObjCViewController.m captures current progress only for a real resize, never an overlay's return.
        scrollPct = MAX(0, self.webView.scrollView.contentOffset.y) / self.webView.scrollView.contentSize.height;
        self.hasLiveScrollFraction = YES;
    }
    NSUInteger generation = self.storyLoadGeneration;
    NSUInteger scrollActivity = self.storyScrollActivityGeneration;
    WKWebView *resizingWebView = self.webView;

    [coordinator animateAlongsideTransition:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
        self->_orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
        [self changeWebViewWidth];
        [self drawFeedGradient];
        if (preserveLivePosition && [self isCurrentStoryLoad:generation] && self.webView == resizingWebView &&
            self.storyScrollActivityGeneration == scrollActivity && !resizingWebView.scrollView.isTracking &&
            !resizingWebView.scrollView.isDragging && !resizingWebView.scrollView.isDecelerating) {
            self->hasScrolled = NO;
            [self scrollToLastPosition:NO];
        }
    } completion:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
    }];
}

- (void)viewWillLayoutSubviews {
    UIInterfaceOrientation orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
    [super viewWillLayoutSubviews];

    if ([self.appDelegate.storyPagesViewController hasHiddenReaderAncestor]) return;

    CGSize layoutSize = self.view.bounds.size;
    BOOL sizeChanged = !CGSizeEqualToSize(layoutSize, self.lastLayoutSize);
    BOOL orientationChanged = orientation != self.lastLayoutOrientation;
    BOOL missingGradient = self.webView != nil &&
        (self.feedTitleGradient == nil || self.feedTitleGradient.superview != self.webView);
    // StoryDetailObjCViewController.m: skip async redraws when bounds and orientation have not changed
    // so an Auto Layout subview pass cannot re-enter drawFeedGradient in an infinite loop.
    if (!sizeChanged && !orientationChanged && !missingGradient) {
        return;
    }

    self.lastLayoutSize = layoutSize;
    self.lastLayoutOrientation = orientation;

    dispatch_async(dispatch_get_main_queue(), ^{
        if ([self.appDelegate.storyPagesViewController hasHiddenReaderAncestor]) return;
        [self.appDelegate.storyPagesViewController layoutForInterfaceOrientation:orientation];
        [self changeWebViewWidth];
        [self drawFeedGradient];
    });

//    NSLog(@"viewWillLayoutSubviews: %.2f", self.webView.scrollView.bounds.size.width);
}

- (void)layoutForInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation {
    if (interfaceOrientation != _orientation) {
        _orientation = interfaceOrientation;
        [self changeWebViewWidth];
        [self drawFeedGradient];
        [self drawStory];
    }
}

- (BOOL)isPhoneOrCompact {
    if (self.appDelegate.detailViewController) return self.appDelegate.detailViewController.isPhoneOrCompact;
    return self.isPhone || self.appDelegate.isCompactWidth;
}

// allow keyboard commands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

#pragma mark -
#pragma mark Story setup

#if TARGET_OS_MACCATALYST
- (void)setActiveStory:(NSMutableDictionary *)story {
    // StoryDetailObjCViewController.m keeps an explicit unread marker with its story when article pages are reused.
    if (![activeStory[@"story_hash"] isEqual:story[@"story_hash"]]) {
        self.isRecentlyUnread = NO;
    }
    activeStory = story;
}
#endif

- (void)initStory {
    appDelegate.inStoryDetail = YES;
    self.noStoryMessage.hidden = YES;
    self.inTextView = NO;

    [appDelegate hideShareView:NO];
}

- (void)loadHTMLString:(NSString *)html {
    // StoryDetailViewController.swift keeps document readiness separate from URL navigation.
    WKUserContentController *contentController = self.webView.configuration.userContentController;
    [contentController removeScriptMessageHandlerForName:@"newsblurStoryReady"];
    [contentController addScriptMessageHandler:[[StoryReadyMessageHandler alloc] initWithPage:self]
                                         name:@"newsblurStoryReady"];
    [contentController removeScriptMessageHandlerForName:@"newsblurStoryImage"];
    [contentController addScriptMessageHandler:[[StoryReadyMessageHandler alloc] initWithPage:self]
                                         name:@"newsblurStoryImage"];
    // Listen/ListenMediaStoryBridge.swift plays the story's audio cards in the app's player.
    [contentController removeScriptMessageHandlerForName:@"newsblurStoryMedia"];
    [contentController addScriptMessageHandler:[[StoryReadyMessageHandler alloc] initWithPage:self]
                                         name:@"newsblurStoryMedia"];
    // FeedDetailStoryView.swift observes dynamic inline content height changes through this bridge.
    [contentController removeScriptMessageHandlerForName:@"newsblurStoryHeight"];
    [contentController addScriptMessageHandler:[[StoryReadyMessageHandler alloc] initWithPage:self]
                                         name:@"newsblurStoryHeight"];
    // DuoPagedReaderViewController.swift observes CSS multi-column page counts through this bridge.
    [contentController removeScriptMessageHandlerForName:@"newsblurDuoPagination"];
    [contentController addScriptMessageHandler:[[StoryReadyMessageHandler alloc] initWithPage:self]
                                         name:@"newsblurDuoPagination"];
    // Use HTTPS baseURL so YouTube embeds get a valid Referer header (fixes Error 153).
    // CSS/JS are inlined directly in the HTML to avoid custom scheme issues.
    static NSURL *baseURL;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        baseURL = [NSURL URLWithString:@"https://newsblur.com/"];
    });

    self.storyNavigation = [self.webView loadHTMLString:html baseURL:baseURL];
}

- (void)invalidateStoryLoad {
    self.storyLoadGeneration++;
    self.readyForPresentation = NO;
    self.presentationLayoutGeneration++;
    self.checkingPresentationLayout = NO;
    self.fullStoryHTML = nil;
    self.fallbackStoryHeaderHTML = nil;
    self.storyLoadHash = nil;
    self.storyNavigation = nil;
    self.awaitingStoryScrollRestoration = NO;
    self.scrollToTopGeneration = 0;
    if (self.webView.hidden) self.hasStory = NO;
}

- (BOOL)isCurrentStoryLoad:(NSUInteger)generation {
    NSString *storyHash = self.activeStory[@"story_hash"];
    return generation == self.storyLoadGeneration &&
        ((self.storyLoadHash == nil && storyHash == nil) || [self.storyLoadHash isEqualToString:storyHash]);
}

- (void)hideNoStoryMessage {
    self.noStoryMessage.hidden = YES;
}

- (NSString *)dataURLForImage:(UIImage *)image mimeType:(NSString *)mimeType {
    if (!image || !mimeType.length) {
        return nil;
    }

    NSData *data = [mimeType isEqualToString:@"image/jpeg"] ? UIImageJPEGRepresentation(image, 0.82) : UIImagePNGRepresentation(image);
    if (!data.length) {
        return nil;
    }

    NSString *base64 = [data base64EncodedStringWithOptions:0];
    return [NSString stringWithFormat:@"data:%@;base64,%@", mimeType, base64];
}

- (BOOL)isClusterMarkReadEnabled {
    return appDelegate.isPremiumArchive &&
        [StoryClusterDisplayDecision isClusterMarkReadEnabledWithUserProfile:appDelegate.dictUserProfile];
}

- (BOOL)isClusterStoryRead:(NSDictionary *)clusterStory {
    BOOL isClusterRead = [clusterStory[@"read_status"] boolValue];
    BOOL isParentRead = self.activeStory ? ![appDelegate.storiesCollection isStoryUnread:self.activeStory] : NO;

    return [StoryClusterDisplayDecision effectiveClusterReadStatusWithIsClusterRead:isClusterRead
                                                                         parentRead:isParentRead
                                                             clusterMarkReadEnabled:[self isClusterMarkReadEnabled]
                                                                   isPremiumArchive:appDelegate.isPremiumArchive];
}

- (NSString *)clusterSentimentHTMLForScore:(NSInteger)score {
    UIImage *indicatorImage = [UIImage imageNamed:[StoryClusterDisplayDecision indicatorImageNameForScore:score]];
    NSString *indicatorDataURL = [self dataURLForImage:indicatorImage mimeType:@"image/png"];
    if (!indicatorDataURL.length) {
        return @"";
    }

    NSString *sizeClass = score == 0 ? @" NB-cluster-sentiment-unread" : @"";
    return [NSString stringWithFormat:@"<img class=\"NB-cluster-sentiment%@\" src=\"%@\" />",
            sizeClass,
            indicatorDataURL];
}

- (NSString *)clusterTierBadgeHTMLForStory:(NSDictionary *)clusterStory {
    NSString *tierLabel = [StoryClusterDisplayDecision clusterTierLabelForValue:clusterStory[@"cluster_tier"]];
    if (!tierLabel.length) {
        return @"";
    }

    return [NSString stringWithFormat:@"<span class=\"NB-cluster-tier-badge\">%@</span>",
            [tierLabel stringByEncodingHTMLEntities]];
}

- (NSString *)clusterStoriesHTML {
    if (![[NSUserDefaults standardUserDefaults] boolForKey:@"story_clustering"]) {
        return @"";
    }

    NSArray<NSDictionary *> *clusterStories = [self.activeStory[@"cluster_stories"] isKindOfClass:[NSArray class]] ? self.activeStory[@"cluster_stories"] : nil;
    if (!clusterStories.count) {
        return @"";
    }

    NSArray<NSDictionary *> *allClusterStories = [StoryClusterDisplayDecision visibleClusterStories:clusterStories
                                                                                   subscribedFeedIds:[appDelegate subscribedFeedIdsForStoryClusters]
                                                                                    isPremiumArchive:YES];
    if (!allClusterStories.count) {
        return @"";
    }

    NSArray<NSDictionary *> *visibleClusterStories = [StoryClusterDisplayDecision visibleClusterStories:clusterStories
                                                                                       subscribedFeedIds:[appDelegate subscribedFeedIdsForStoryClusters]
                                                                                        isPremiumArchive:appDelegate.isPremiumArchive];
    NSInteger hiddenCount = allClusterStories.count - visibleClusterStories.count;

    // StoryDetailObjCViewController.m words the cluster counts with the interface language's plural rules.
    NSString *premiumArchiveLabel = [[NBLocalization text:@"Premium Archive"] stringByEncodingHTMLEntities];
    NSMutableString *clusterHTML = [NSMutableString string];
    [clusterHTML appendFormat:@"<div class=\"NB-story-cluster-detail\">"
     "<div class=\"NB-story-cluster-detail-header\">"
     "<span class=\"NB-story-cluster-detail-title\">%@</span>",
     [[NBLocalization plural:@"Also published by %@ sites" groupedCount:allClusterStories.count] stringByEncodingHTMLEntities]];

    if (!appDelegate.isPremiumArchive && hiddenCount == 0) {
        [clusterHTML appendFormat:@"<a href=\"http://ios.newsblur.com/premium-archive\" class=\"NB-clustering-detail-upgrade-pill\">%@</a>", premiumArchiveLabel];
    }

    [clusterHTML appendString:@"</div>"];

    for (NSDictionary *clusterStory in visibleClusterStories) {
        NSString *feedId = [NSString stringWithFormat:@"%@", clusterStory[@"story_feed_id"] ?: @""];
        NSString *storyHash = [NSString stringWithFormat:@"%@", clusterStory[@"story_hash"] ?: @""];
        NSString *storyTitle = [clusterStory[@"story_title"] isKindOfClass:[NSString class]] ?
            [[clusterStory[@"story_title"] stringByDecodingHTMLEntities] stringByEncodingHTMLEntities] : @"";
        NSString *encodedTitle = [clusterStory[@"story_title"] isKindOfClass:[NSString class]] ?
            [[clusterStory[@"story_title"] stringByDecodingHTMLEntities] stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLQueryAllowedCharacterSet]] : @"";
        NSDictionary *feed = [appDelegate feedMetadataForStory:clusterStory preferActiveFeeds:NO];
        NSString *borderOuter = [feed[@"favicon_color"] isKindOfClass:[NSString class]] ? feed[@"favicon_color"] : @"505050";
        NSString *borderInner = [feed[@"favicon_fade"] isKindOfClass:[NSString class]] ? feed[@"favicon_fade"] : @"707070";
        NSInteger score = [clusterStory[@"score"] respondsToSelector:@selector(integerValue)] ? [clusterStory[@"score"] integerValue] : 0;
        NSString *scoreClass = score > 0 ? @"NB-story-positive" : (score < 0 ? @"NB-story-negative" : @"NB-story-neutral");
        NSString *readClass = [self isClusterStoryRead:clusterStory] ? @" read" : @"";
        NSString *tierClass = [NSString stringWithFormat:@" NB-cluster-tier-%@",
                               [StoryClusterDisplayDecision normalizedClusterTierValue:clusterStory[@"cluster_tier"]]];
        NSString *tierBadgeHTML = [self clusterTierBadgeHTMLForStory:clusterStory];
        NSString *dateText = [Utilities formatClusterDateFromTimestamp:[clusterStory[@"story_timestamp"] integerValue]];
        NSString *sentimentHTML = [self clusterSentimentHTMLForScore:score];

        NSString *faviconDataURL = nil;
        UIImage *favicon = [Utilities roundCorneredImage:[appDelegate getFavicon:feedId] radius:4 convertToSize:CGSizeMake(16, 16)];
        if (favicon) {
            faviconDataURL = [self dataURLForImage:favicon mimeType:@"image/png"];
        }

        NSString *imageHTML = @"";
        UIImage *cachedStoryImage = [appDelegate cachedImageForStoryHash:storyHash];
        NSString *clusterImageURL = nil;
        if (cachedStoryImage && ![cachedStoryImage isKindOfClass:[NSNull class]]) {
            clusterImageURL = [self dataURLForImage:cachedStoryImage mimeType:@"image/jpeg"];
        } else {
            NSArray *imageURLs = [clusterStory[@"image_urls"] isKindOfClass:[NSArray class]] ? clusterStory[@"image_urls"] : nil;
            NSString *firstImageURL = imageURLs.firstObject;
            if ([firstImageURL hasPrefix:@"http://"]) {
                NSString *secureURL = [clusterStory[@"secure_image_thumbnails"] isKindOfClass:[NSDictionary class]] ? clusterStory[@"secure_image_thumbnails"][firstImageURL] : nil;
                if ([secureURL isKindOfClass:[NSString class]] && secureURL.length) {
                    firstImageURL = secureURL;
                }
            }
            clusterImageURL = [[firstImageURL ?: @"" stringByReplacingOccurrencesOfString:@"'" withString:@"%27"] stringByEncodingHTMLEntities];
        }

        if (clusterImageURL.length) {
            imageHTML = [NSString stringWithFormat:@"<span class=\"NB-cluster-detail-image\" style=\"background-image:url('%@');\"></span>", clusterImageURL];
        }

        [clusterHTML appendFormat:@"<a href=\"http://ios.newsblur.com/open-cluster-story?feed_id=%@&story_hash=%@&story_title=%@\" class=\"NB-story-cluster-detail-item %@%@%@\">"
         "<span class=\"NB-cluster-feed-border-outer\" style=\"background-color:#%@;\"></span>"
         "<span class=\"NB-cluster-feed-border-inner\" style=\"background-color:#%@;\"></span>"
         "%@"
         "%@"
         "<span class=\"NB-cluster-detail-title-text\"%@>%@</span>"
         "%@"
         "%@"
         "<span class=\"NB-cluster-detail-date\">%@</span>"
         "</a>",
         [feedId stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLQueryAllowedCharacterSet]] ?: @"",
         [storyHash stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLQueryAllowedCharacterSet]] ?: @"",
         encodedTitle ?: @"",
         scoreClass,
         readClass,
         tierClass,
         borderOuter,
         borderInner,
         sentimentHTML,
         faviconDataURL.length ? [NSString stringWithFormat:@"<img class=\"NB-cluster-detail-favicon\" src=\"%@\" />", faviconDataURL] : @"<span class=\"NB-cluster-detail-favicon NB-cluster-detail-favicon-empty\"></span>",
         [self contentDirectionAttribute],
         storyTitle,
         tierBadgeHTML,
         imageHTML,
         [dateText stringByEncodingHTMLEntities]];
    }

    if (!appDelegate.isPremiumArchive && hiddenCount > 0) {
        [clusterHTML appendFormat:@"<a href=\"http://ios.newsblur.com/premium-archive\" class=\"NB-cluster-locked-upsell\">"
         "<span class=\"NB-cluster-locked-text\">%@</span>"
         "<span class=\"NB-clustering-detail-upgrade-pill\">%@</span>"
         "</a>",
         [[NBLocalization plural:@"+ %@ more sites" groupedCount:hiddenCount] stringByEncodingHTMLEntities],
         premiumArchiveLabel];
    }

    [clusterHTML appendString:@"</div>"];

    return clusterHTML;
}

- (void)drawStory {
    UIInterfaceOrientation orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
    [self drawStory:NO withOrientation:orientation];
}

- (void)drawStory:(BOOL)force withOrientation:(UIInterfaceOrientation)orientation {
    if (!force && [self.activeStoryId isEqualToString:[self.activeStory objectForKey:@"story_hash"]]) {
//        NSLog(@"Already drawn story, drawing anyway: %@", [self.activeStory objectForKey:@"story_title"]);
//        return;
    }
    
    if (self.activeStory == nil) {
        [self invalidateStoryLoad];
        return;
    }

    if ([appDelegate.storyPagesViewController deferStoryRedrawDuringSelection:(StoryDetailViewController *)self]) return;

    [self invalidateStoryLoad];
    NSUInteger generation = self.storyLoadGeneration;
    self.storyLoadHash = [self.activeStory[@"story_hash"] copy];
    self.restoredStoryScrollPosition = NO;
    self.lastWidthClassKey = nil;
    scrollPct = 0;
    self.hasLiveScrollFraction = NO;
    hasScrolled = NO;
    self.hasScrolledAwayFromTop = NO;
    
    if (appDelegate.storyPagesViewController.currentPage == self) {
        self.appDelegate.feedDetailViewController.storyHeight = 200;
    }
    
    NSString *shareBarString = [self getShareBar];
    NSString *commentString = [self getComments];
    NSString *clusterStoriesString = [self clusterStoriesHTML];
    NSString *headerString;
    NSString *sharingHtmlString;
    NSString *footerString;
    NSString *fontStyleClass = @"";
    NSString *customStyle = @"";
    NSString *fontSizeClass = @"NB-";
    NSString *lineSpacingClass = @"NB-line-spacing-";
    NSString *premiumOnlyClass = (self.inTextView && !appDelegate.isPremium) ? @"NB-premium-only" : @"";
    NSString *storyContent = [self.activeStory objectForKey:@"story_content"];
    StoryHiddenTextState *hiddenText = [self currentHiddenText];
    if (self.inTextView && [self.activeStory objectForKey:@"original_text"]) {
        storyContent = [self.activeStory objectForKey:@"original_text"];
    } else if (hiddenText.showsHiddenText && hiddenText.revealedContent) {
        storyContent = hiddenText.revealedContent;
    }
    NSString *changes = self.activeStory[@"story_changes"];
    if (changes != nil) {
        storyContent = changes;
    }

    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    // StoryDetailObjCViewController.m translates the whole sentence with its link markup, which localization/manage.py
    // keeps intact in every language.
    NSString *premiumTextString = [NSString stringWithFormat:@"<div class=\"NB-feed-story-premium-only-divider\"></div>"
                                   "<div class=\"NB-feed-story-premium-only-text\">%@</div>",
                                   [NBLocalization text:@"The full Text view is a <a href=\"http://ios.newsblur.com/premium\">premium feature</a>"]];
    
    fontStyleClass = [userPreferences stringForKey:@"fontStyle"];
    if (!fontStyleClass) {
        fontStyleClass = @"GothamNarrow-Book";
    }
    
    fontSizeClass = [fontSizeClass stringByAppendingString:[userPreferences stringForKey:@"story_font_size"]];
    
    if (![fontStyleClass hasPrefix:@"NB-"]) {
        customStyle = [NSString stringWithFormat:@" style='font-family: %@;'", fontStyleClass];
    }
    
    if ([userPreferences stringForKey:@"story_line_spacing"]){
        lineSpacingClass = [lineSpacingClass stringByAppendingString:[userPreferences stringForKey:@"story_line_spacing"]];
    } else {
        lineSpacingClass = [lineSpacingClass stringByAppendingString:@"medium"];
    }
    
    NSInteger contentWidth = [self storyContentWidth];
    NSString *contentWidthClass;
#if TARGET_OS_MACCATALYST
    // CATALYST: probably will want to add custom CSS for Macs.
    contentWidthClass = @"NB-mac NB-ipad-pro-12-wide";
#else
    if (UIInterfaceOrientationIsLandscape(orientation) && !self.isPhoneOrCompact) {
        if (iPadPro12) {
            contentWidthClass = @"NB-ipad-wide NB-ipad-pro-12-wide";
        } else if (iPadPro10) {
            contentWidthClass = @"NB-ipad-wide NB-ipad-pro-10-wide";
        } else {
            contentWidthClass = @"NB-ipad-wide";
        }
    } else if (!UIInterfaceOrientationIsLandscape(orientation) && !self.isPhoneOrCompact) {
        if (iPadPro12) {
            contentWidthClass = @"NB-ipad-narrow NB-ipad-pro-12-narrow";
        } else if (iPadPro10) {
            contentWidthClass = @"NB-ipad-narrow NB-ipad-pro-10-narrow";
        } else {
            contentWidthClass = @"NB-ipad-narrow";
        }
    } else if (UIInterfaceOrientationIsLandscape(orientation) && self.isPhoneOrCompact) {
        contentWidthClass = @"NB-iphone-wide";
    } else {
        contentWidthClass = @"NB-iphone";
    }
#endif
    
    if (appDelegate.storyPagesViewController.usesVerticalReaderToolbar) {
        contentWidthClass = [contentWidthClass stringByAppendingString:@" NB-vertical-reader-toolbar"];
    }
    contentWidthClass = [NSString stringWithFormat:@"%@ NB-width-%ld",
                         contentWidthClass, (long)contentWidth];
    
    // if (appDelegate.feedsViewController.isOffline) {
        NSFileManager *manager = [NSFileManager defaultManager];
        NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];
        NSArray *imageUrls = [appDelegate.activeCachedImages objectForKey:storyHash];
        if (imageUrls) {
            NSString *storyImagesDirectory = [appDelegate.documentsURL.path
                                              stringByAppendingPathComponent:@"story_images"];
            for (NSString *imageUrl in imageUrls) {
                NSURL *cachedUrl = [NSURL fileURLWithPath:storyImagesDirectory];
                cachedUrl = [cachedUrl URLByAppendingPathComponent:[Utilities md5:imageUrl]];
                cachedUrl = [cachedUrl URLByAppendingPathExtension:@"jpeg"];
                
                if (![manager fileExistsAtPath:cachedUrl.path]) {
                    if (appDelegate.feedsViewController.isOffline) {
                        cachedUrl = [[NSBundle mainBundle] URLForResource:@"blank" withExtension:@"png"];
                    } else {
                        continue;
                    }
                }
                
                NSString *imageBase64 = [[NSData dataWithContentsOfURL:cachedUrl] base64EncodedStringWithOptions:0];
                
                if (imageBase64 != nil) {
                    cachedUrl = [NSURL URLWithString:[NSString stringWithFormat:@"data:image/jpeg;base64,%@", imageBase64]];
                }

                storyContent = [storyContent
                                stringByReplacingOccurrencesOfString:imageUrl
                                withString:cachedUrl.absoluteString];
                
                NSString *escapedURL = [imageUrl stringByEncodingHTMLEntities];
                
                storyContent = [storyContent
                                stringByReplacingOccurrencesOfString:escapedURL
                                withString:cachedUrl.absoluteString];
                storyContent = [StoryImageOfflineSource annotate:storyContent cachedURL:cachedUrl.absoluteString originalURL:imageUrl];
            }
        }
    // }
    
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                           [self.activeStory
                            objectForKey:@"story_feed_id"]];
    NSDictionary *feed = [appDelegate feedMetadataForStory:self.activeStory preferActiveFeeds:NO];
    NSString *storyClassSuffix = @"";
    
    if ([feed[@"is_newsletter"] isEqualToNumber:[NSNumber numberWithInt:1]]) {
        storyClassSuffix = @" NB-newsletter";
    }
    
    NSString *riverClass = (appDelegate.storiesCollection.isRiverView ||
                            appDelegate.storiesCollection.isSocialView ||
                            appDelegate.storiesCollection.isSavedView ||
                            appDelegate.storiesCollection.isWidgetView ||
                            appDelegate.storiesCollection.isReadView ||
                            appDelegate.storiesCollection.isTrending) ?
                            @"NB-river" : @"NB-non-river";
    
    // Inline CSS and JS to avoid custom URL scheme issues with HTTPS baseURL
    // (WKWebView blocks custom schemes as "insecure" when baseURL is HTTPS)
    NSBundle *bundle = [NSBundle mainBundle];
    StoryDetailAssetCache *assetCache = StoryDetailAssetCache.shared;

    // Read and inline CSS, embedding fonts and images as data URLs
    NSString *mainCSS = [assetCache embeddedMainCSSWithLoader:^NSString *(NSString *css) {
        return [self embedResourcesInCSS:css bundle:bundle];
    }];

    NSString *themeSuffix = [ThemeManager themeManager].themeCSSSuffix;
    NSString *themeCSS = @"";
    if (themeSuffix.length) {
        themeCSS = [assetCache textForResource:[NSString stringWithFormat:@"storyDetailView%@", themeSuffix] ofType:@"css"];
    }

    // Read and inline JS
    NSString *zeptoJS = [assetCache textForResource:@"zepto" ofType:@"js"];
    NSString *fitvidJS = [assetCache textForResource:@"fitvid" ofType:@"js"];
    NSString *markJS = [assetCache textForResource:@"mark" ofType:@"js"];
    NSString *storyDetailJS = [assetCache textForResource:@"storyDetailView" ofType:@"js"];
    NSString *fastTouchJS = [assetCache textForResource:@"fastTouch" ofType:@"js"];
    // Listen/ListenMediaStoryBridge.swift: labels and state for the audio cards storyDetailView.js draws. It goes
    // ahead of the bundled scripts so those stay one unchanged run (StoryDetailAssetPerformanceTests.swift).
    NSString *mediaConfigJS = [ListenMediaStoryBridge configScriptForStory:self.activeStory];

    // set up layout values based on iPad/iPhone
    headerString = [NSString stringWithFormat:@
                    "<style>%@</style><style id=\"NB-theme-style\">%@</style>"
                    "<meta name=\"newsblur-story-load\" content=\"%lu\"/>"
                    "<meta name=\"viewport\" id=\"viewport\" content=\"width=%ld, initial-scale=1.0, minimum-scale=1.0, maximum-scale=1.0, user-scalable=no\"/>",
                    mainCSS, themeCSS, (unsigned long)generation, (long)contentWidth];
    footerString = [NSString stringWithFormat:@
                    "<script>%@</script>"
                    "<script>%@</script>"
                    "<script>%@</script>"
                    "<script>%@</script>"
                    "<script>%@</script>"
                    "<script>%@</script>",
                    mediaConfigJS, zeptoJS, fitvidJS, markJS, storyDetailJS, fastTouchJS];
    
    sharingHtmlString = [self getSideOptions];

    NSString *storyHeader = [self getHeader];
    NSString *duoRootAttributes = @"";
    NSString *duoBodyClass = @"";
    NSString *duoFeedBarBlock = @"";
    NSString *duoSentinel = @"";
    if (self.duoPagedMode && self.duoPagedPageSize.width > 0 && self.duoPagedPageSize.height > 0) {
        CGFloat pageGap = self.duoPagedColumnGap > 0 ? self.duoPagedColumnGap : 48.0;
        CGFloat offsetX = MAX(0.0, self.duoPagedColumnOffsetX);
        duoRootAttributes = [NSString stringWithFormat:@" class=\"NB-duo-paged-root\" style=\"--nb-page-width: %.2fpx; --nb-page-height: %.2fpx; --nb-page-gap: %.2fpx; --nb-page-offset-x: -%.2fpx;\"",
                             self.duoPagedPageSize.width, self.duoPagedPageSize.height, pageGap, offsetX];
        duoBodyClass = @" NB-duo-paged";
        duoFeedBarBlock = [self duoPagedFeedBarHTMLForFeed:feed];
        duoSentinel = @"<span id=\"NB-duo-paged-end-sentinel\"></span>";
    }
    
    NSString *inlineBarClass = [self usesInlineSwiftUIFeedBar] ? @" NB-inline-sticky-bar" : @"";
    NSString *htmlTop = [NSString stringWithFormat:@
                            "<!DOCTYPE html>\n"
                            "<html%@%@>"
                            "<head>%@</head>" // header string
                            "<body id=\"story_pane\" class=\"%@ %@ %@%@%@\">"
                            "    <div class=\"%@\" id=\"NB-premium-check\">"
                            "    <div class=\"%@\" id=\"NB-font-style\"%@>"
                            "    <div class=\"%@\" id=\"NB-font-size\">"
                            "    <div class=\"%@\" id=\"NB-line-spacing\">"
                            "        %@" // duoFeedBarBlock (page 1 only)
                            "        <div id=\"NB-header-container\">%@</div>" // storyHeader
                            "        %@", // shareBar
                            [self interfaceDirectionAttributes],
                            duoRootAttributes,
                            headerString,
                            contentWidthClass,
                            riverClass,
                            [ReaderAppearance storyBodyClasses],
                            duoBodyClass,
                            inlineBarClass,
                            premiumOnlyClass,
                            fontStyleClass,
                            customStyle,
                            fontSizeClass,
                            lineSpacingClass,
                            duoFeedBarBlock,
                            storyHeader,
                            shareBarString
                            ];
    
    NSString *htmlBottom = [NSString stringWithFormat:@
                            "    %@</div>" // sentinel + line-spacing
                            "    </div>" // font-size
                            "    </div>" // font-style
                            "    </div>" // premium check
                            "</body>"
                            "</html>",
                            duoSentinel
                            ];
    
    NSString *htmlContent = [NSString stringWithFormat:@
                             "%@" // header
                             "        <div id=\"NB-story\" class=\"NB-story%@\"%@>%@</div>"
                             "        <div id=\"NB-cluster-stories-container\">%@</div>"
                             "        <div class=\"NB-text-view-premium-only\">%@</div>"
                             "        <div id=\"NB-sideoptions-container\">%@</div>"
                             "        <div id=\"NB-comments-wrapper\">"
                             "            %@" // friends comments
                             "        </div>"
                             "        %@"
                             "%@", // footer
                             htmlTop,
                             storyClassSuffix,
                             [self contentDirectionAttribute],
                             storyContent,
                             clusterStoriesString,
                             premiumTextString,
                             sharingHtmlString,
                             commentString,
                             footerString,
                             htmlBottom
                             ];
    
    // NSLog(@"\n\n\n\nStory html (%@):\n\n\n%@\n\n\n", self.activeStory[@"story_title"], htmlContent);
    self.hasStory = NO;
    self.fullStoryHTML = htmlContent;
    if (self.fontWarmupNavigation || self.failedWebViewFontPreparation) {
        self.fallbackStoryHeaderHTML = [htmlTop stringByAppendingString:htmlBottom];
    }
    
    dispatch_async(dispatch_get_main_queue(), ^{
        if (![self isCurrentStoryLoad:generation]) return;

        // StoryDetailObjCViewController.m already has the full document; avoid a header navigation and its resource wait.
        [self loadStory];
        [self.appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
    });
    
    self.activeStoryId = [self.activeStory objectForKey:@"story_hash"];
}

// StoryDetailObjCViewController.m: builds the Page-1-only site color bar for Duo 2-up paged mode.
- (NSString *)duoPagedFeedBarHTMLForFeed:(NSDictionary *)feed {
    if (!feed) return @"";
    NSString *rawFade = [feed[@"favicon_fade"] isKindOfClass:NSString.class] ? feed[@"favicon_fade"] : nil;
    NSString *rawColor = [feed[@"favicon_color"] isKindOfClass:NSString.class] ? feed[@"favicon_color"] : nil;
    NSString *rawBorder = [feed[@"favicon_border"] isKindOfClass:NSString.class] ? feed[@"favicon_border"] : nil;
    NSString *fadeHex = (rawFade.length >= 3) ? [rawFade stringByReplacingOccurrencesOfString:@"#" withString:@""] : @"D8DCE0";
    NSString *colorHex = (rawColor.length >= 3) ? [rawColor stringByReplacingOccurrencesOfString:@"#" withString:@""] : @"C2C8CE";
    NSString *borderHex = (rawBorder.length >= 3) ? [rawBorder stringByReplacingOccurrencesOfString:@"#" withString:@""] : colorHex;

    BOOL isRiver = [self storyIsAmongSeveralSites];
    if (!isRiver) {
        return [NSString stringWithFormat:@"<div id=\"NB-duo-page-feed-bar-container\">"
                "<div class=\"NB-duo-page-feed-bar NB-duo-page-feed-bar-accent\" "
                "style=\"background: linear-gradient(to bottom, #%@, #%@);\"></div></div>",
                fadeHex, colorHex];
    }

    NSString *feedTitle = [feed[@"feed_title"] isKindOfClass:NSString.class] ? feed[@"feed_title"] : @"";
    NSString *escapedTitle = [[[[feedTitle stringByReplacingOccurrencesOfString:@"&" withString:@"&amp;"]
                                stringByReplacingOccurrencesOfString:@"<" withString:@"&lt;"]
                               stringByReplacingOccurrencesOfString:@">" withString:@"&gt;"]
                              stringByReplacingOccurrencesOfString:@"\"" withString:@"&quot;"];
    id rawFeedId = feed[@"id"] ?: self.activeStory[@"story_feed_id"];
    NSString *feedIdStr = rawFeedId ? [NSString stringWithFormat:@"%@", rawFeedId] : nil;
    UIImage *favicon = feedIdStr ? [appDelegate getFavicon:feedIdStr] : nil;
    NSString *faviconHTML = @"";
    if (favicon) {
        NSString *dataURL = [self dataURLForImage:favicon mimeType:@"image/png"];
        if (dataURL.length > 0) {
            faviconHTML = [NSString stringWithFormat:@"<img class=\"feed_favicon\" src=\"%@\" alt=\"\">", dataURL];
        }
    }
    BOOL prefersBlack = [feed[@"favicon_text_color"] isKindOfClass:NSString.class] && [feed[@"favicon_text_color"] isEqualToString:@"black"];
    NSString *inkColor = prefersBlack ? @"#111111" : @"#FFFFFF";
    return [NSString stringWithFormat:@"<div id=\"NB-duo-page-feed-bar-container\">"
            "<a class=\"NB-duo-page-feed-bar\" href=\"http://ios.newsblur.com/open-site\" "
            "style=\"background: linear-gradient(to bottom, #%@, #%@); border: 1px solid #%@; color: %@;\">"
            "%@<span class=\"NB-duo-page-feed-bar-title\"><bdi>%@</bdi></span>"
            "</a></div>",
            fadeHex, colorHex, borderHex, inkColor, faviconHTML, escapedTitle];
}

// StoryDetailObjCViewController.m: inline iPad/Mac Grid, Magazine, and List accordions disable inner
// WKWebView scrolling and pin a SwiftUI feed bar section header instead (FeedDetailStoryView.swift).
- (BOOL)usesInlineSwiftUIFeedBar {
    return !self.duoPagedMode &&
        !self.isPhoneOrCompact &&
        appDelegate.detailViewController.storyTitlesInGridView;
}

- (void)drawFeedGradient {
    if (self.duoPagedMode || self.usesInlineSwiftUIFeedBar || ![ReaderAppearance storyHeaderShowsNativeFeedBar]) {
        if (self.feedTitleGradient) {
            [self.feedTitleGradient removeFromSuperview];
            self.feedTitleGradient = nil;
        }
        self.webView.scrollView.scrollIndicatorInsets = UIEdgeInsetsZero;
        return;
    }
    BOOL shouldHideStatusBar = appDelegate.storyPagesViewController.shouldHideStatusBar;
    CGFloat yOffset = [self feedTitleGradientBaseYOffset];
    NSDictionary *feed = [appDelegate feedMetadataForStory:self.activeStory preferActiveFeeds:NO];
    CGFloat width = CGRectGetWidth(self.webView.bounds) > 0
        ? CGRectGetWidth(self.webView.bounds)
        : CGRectGetWidth(self.view.bounds);
    BOOL isRiver = [self storyIsAmongSeveralSites];
    
    if (self.feedTitleGradient) {
        [self.feedTitleGradient removeFromSuperview];
        self.feedTitleGradient = nil;
    }
    
    // StoryDetailObjCViewController.m: unified StoryBandFeedBarView (StoryHeaderLayout.swift) renders the
    // style-matched Feed bar across all 17 presets (Classic gradient, Flat band, and the 16 other styles).
    id rawFeedId = feed[@"id"] ?: self.activeStory[@"story_feed_id"];
    NSString *feedIdStr = rawFeedId ? [NSString stringWithFormat:@"%@", rawFeedId] : nil;
    UIImage *favicon = feedIdStr ? [appDelegate getFavicon:feedIdStr] : nil;
    NSString *storyTitle = self.activeStory[@"story_title"];
    NSTimeInterval timestamp = [[self.activeStory objectForKey:@"story_timestamp"] doubleValue];
#if TARGET_OS_MACCATALYST
    CGFloat horizontalPadding = 30.0;
#else
    CGFloat horizontalPadding = (self.isPhoneOrCompact && !UIInterfaceOrientationIsLandscape(_orientation)) ? 12.0 : 30.0;
#endif
    StoryBandFeedBarView *barView = [[StoryBandFeedBarView alloc] initWithFrame:CGRectMake(0, yOffset, width, 34.0)
                                                                           feed:feed
                                                                        favicon:favicon
                                                                     storyTitle:storyTitle
                                                                      timestamp:timestamp
                                                                          river:isRiver
                                                              horizontalPadding:horizontalPadding];
    self.feedTitleGradient = barView;
    self.feedTitleGradient.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    self.feedTitleGradient.tag = FEED_TITLE_GRADIENT_TAG; // Not attached yet. Remove old gradients, first.

    if (isRiver || [ReaderAppearance.storyHeaderFeedBarMode isEqualToString:@"scroll"]) {
        self.feedTitleGradient.userInteractionEnabled = !barView.isOnScrollMode;
        UITapGestureRecognizer *tap = [[UITapGestureRecognizer alloc]
                                       initWithTarget:self
                                       action:@selector(openFeedFromGradient:)];
        [self.feedTitleGradient addGestureRecognizer:tap];
    }
    
    for (UIView *subview in self.webView.subviews) {
        if (subview.tag == FEED_TITLE_GRADIENT_TAG) {
            [subview removeFromSuperview];
        }
    }
    
    BOOL stickyFeedHeader = [ReaderAppearance storyHeaderFeedBarIsSticky];
    CGFloat scrollIndicatorTop = (!barView.isOnScrollMode && stickyFeedHeader)
        ? MAX(0, CGRectGetHeight(self.feedTitleGradient.bounds) - 1)
        : 0;
    self.webView.scrollView.scrollIndicatorInsets = UIEdgeInsetsMake(scrollIndicatorTop, 0, 0, 0);
    if (self.feedTitleGradient) {
        [self.webView insertSubview:feedTitleGradient aboveSubview:self.webView.scrollView];
    }
    [self updateFeedTitleGradientForHeaderLayout];
    
    if (!barView.isOnScrollMode && appDelegate.storyPagesViewController.view.safeAreaInsets.top > 0.0 && [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone && shouldHideStatusBar) {
        feedTitleGradient.alpha = appDelegate.storyPagesViewController.isNavigationBarHidden ? 1 : 0;
        
        [UIView animateWithDuration:0.3 animations:^{
            self.feedTitleGradient.alpha = self.appDelegate.storyPagesViewController.isNavigationBarHidden ? 0 : 1;
        }];
    }

    [self updateFeedTitleGradientPosition];
}

// StoryDetailObjCViewController.m: hides the native bar when Feed bar is Off on non-Standard styles,
// in Duo paged mode, or when inline iPad/Mac SwiftUI pins its own section header bar.
- (void)updateFeedTitleGradientForHeaderLayout {
    BOOL shouldHide = self.duoPagedMode || self.usesInlineSwiftUIFeedBar || ![ReaderAppearance storyHeaderShowsNativeFeedBar];
    if (shouldHide) {
        self.feedTitleGradient.hidden = YES;
    } else if (![self.feedTitleGradient isKindOfClass:[StoryBandFeedBarView class]] ||
               !((StoryBandFeedBarView *)self.feedTitleGradient).isOnScrollMode) {
        self.feedTitleGradient.hidden = NO;
    }
}

// StoryDetailObjCViewController.m: measures the true document-coordinate bottom edge of #NB-header-container
// (including collapsed/flow-root top margins like Overlap no-image 12px, Card 16px, and Terminal boxed 12px)
// so On scroll curtain-reveal and Top-bar story titles stay locked pixel-for-pixel to the real header bottom.
- (void)measureStoryHeaderHeight {
    if (!self.webView || self.duoPagedMode) return;
    __weak typeof(self) weakSelf = self;
    NSString *script = @"(function(){"
        "var el = document.getElementById('NB-header-container');"
        "if (!el) return 0;"
        "var root = document.documentElement;"
        "var rootTop = root ? root.getBoundingClientRect().top : 0;"
        "var bottom = el.getBoundingClientRect().bottom;"
        "var inner = el.querySelector('.NB-header-inner');"
        "if (inner) bottom = Math.max(bottom, inner.getBoundingClientRect().bottom);"
        "return Math.max(0, bottom - rootTop);"
        "})()";
    [self.webView evaluateJavaScript:script
                   completionHandler:^(id result, NSError *error) {
        if (!weakSelf) return;
        CGFloat height = [result isKindOfClass:[NSNumber class]] ? [result doubleValue] : 0;
        if (height > 0) {
            weakSelf.measuredHeaderHeight = height;
            [weakSelf updateFeedTitleGradientPosition];
        }
    }];
}

// StoryDetailObjCViewController.m: redraws the sticky feed bar live when Style or Feed bar choices change.
- (void)readerAppearanceDidChange:(NSNotification *)notification {
    if (![NSThread isMainThread]) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [self readerAppearanceDidChange:notification];
        });
        return;
    }
    NSString *changedKey = [notification.object isKindOfClass:[NSString class]] ? (NSString *)notification.object : nil;
    if (changedKey != nil &&
        ![changedKey isEqualToString:ReaderAppearance.scopeChangeKey] &&
        ![changedKey isEqualToString:@"sd_header"] &&
        ![changedKey isEqualToString:@"sd_variant"] &&
        ![changedKey isEqualToString:@"sd_date"] &&
        ![ReaderAppearance.feedBarPreferenceKeys containsObject:changedKey]) {
        return;
    }
    if (self.activeStory && self.webView) {
        [self drawFeedGradient];
        dispatch_async(dispatch_get_main_queue(), ^{
            [self measureStoryHeaderHeight];
        });
    } else {
        [self updateFeedTitleGradientForHeaderLayout];
        [self updateFeedTitleGradientPosition];
    }
}

- (void)openFeedFromGradient:(UITapGestureRecognizer *)recognizer {
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                           [self.activeStory objectForKey:@"story_feed_id"]];

    appDelegate.storiesCollection.isRiverView = NO;
    appDelegate.storiesCollection.isSocialView = NO;
    appDelegate.storiesCollection.isSavedView = NO;
    appDelegate.storiesCollection.isReadView = NO;
    appDelegate.storiesCollection.isWidgetView = NO;

    if (appDelegate.detailViewController.isPhoneOrCompact) {
        // Pop back from story pages to feed detail, then load the feed
        [appDelegate.feedsNavigationController popViewControllerAnimated:NO];
    }

    [appDelegate loadFolder:nil feedID:feedIdStr];
}

- (CGFloat)feedTitleGradientBaseYOffset {
    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
    if (pagesVC.isCustomToolbarActive) {
        CGFloat safeAreaTop = self.view.window.safeAreaInsets.top;
        if (safeAreaTop <= 0) safeAreaTop = self.view.safeAreaInsets.top;
        return safeAreaTop + StoryToolbar.toolbarHeight;
    }
    // With content inset, gradient should be at the top of visible content
    CGFloat contentInsetTop = self.webView.scrollView.contentInset.top;
    return contentInsetTop > 0 ? contentInsetTop : -1;
}

- (void)updateFeedTitleGradientContentLayout {
    // StoryDetailObjCViewController.m: StoryBandFeedBarView (StoryHeaderLayout.swift) owns its own manual frame layout.
    if ([self.feedTitleGradient isKindOfClass:[StoryBandFeedBarView class]]) {
        return;
    }

    BOOL fullscreen = appDelegate.detailViewController.isDuoFullscreenReader;
    if (!fullscreen && !self.appliesDuoFullscreenFeedTitleInset) return;

    // StoryDetailObjCViewController.m aligns fullscreen's favicon with storyDetailView.css's 30pt NB-ipad-wide/narrow header padding.
    CGFloat iconLeading = fullscreen ? 30 : 8;
    for (UIView *content in self.feedTitleGradient.subviews) {
        CGRect frame = content.frame;
        if ([content isKindOfClass:UIImageView.class]) {
            frame.origin.x = iconLeading;
        } else if ([content isKindOfClass:UILabel.class]) {
            frame.origin.x = iconLeading + 24;
            frame.size.width = MAX(0, CGRectGetWidth(self.feedTitleGradient.bounds) - frame.origin.x);
        } else {
            continue;
        }
        if (!CGRectEqualToRect(content.frame, frame)) content.frame = frame;
    }
    self.appliesDuoFullscreenFeedTitleInset = fullscreen;
}

- (void)updateFeedTitleGradientPosition {
    if (!self.feedTitleGradient || self.feedTitleGradient.superview != self.webView) {
        return;
    }

    [self updateFeedTitleGradientContentLayout];

    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
    BOOL stickyFeedHeader = [ReaderAppearance storyHeaderFeedBarIsSticky];
    BOOL pinsFeedHeader = pagesVC.usesVerticalReaderToolbar ||
        (appDelegate.detailViewController.isPhone && !self.isPhoneOrCompact);

    // NewsBlurAppDelegate.m draws the gradient with translucent layers. Back a sticky gradient
    // with the theme color so article text cannot show through. StoryHeaderLayout.swift fills Band.
    if (![self.feedTitleGradient isKindOfClass:[StoryBandFeedBarView class]]) {
        self.feedTitleGradient.backgroundColor = stickyFeedHeader ? UIColorFromRGB(NEWSBLUR_WHITE_COLOR) : nil;
    }

    CGFloat contentInsetTop = self.webView.scrollView.contentInset.top;
    CGFloat contentOffset = self.webView.scrollView.contentOffset.y;
    CGFloat scrolledAmount = contentOffset + contentInsetTop;
    CGFloat targetY;

    if (!stickyFeedHeader) {
        // StoryDetailObjCViewController.m: when sd_bar is off, keep the native feed bar locked to the
        // top of the HTML document (-contentOffset.y) so Standard scrolls smoothly offscreen with the story.
        CGFloat scale = self.webView.window.screen.scale ?: UIScreen.mainScreen.scale;
        targetY = floor((-contentOffset) * scale) / scale;
    } else if (pinsFeedHeader) {
        CGFloat scale = self.webView.window.screen.scale ?: UIScreen.mainScreen.scale;
        // StoryDetailObjCViewController.m follows the page only during a top pull; ordinary reading keeps the feed header pinned.
        CGFloat top = MAX(contentInsetTop, -contentOffset);
        targetY = floor(top * scale) / scale;
    } else {
        CGPoint webViewOriginInWindow = [self.webView convertPoint:CGPointZero toView:nil];
        BOOL isEdgeToEdge = webViewOriginInWindow.y < 1;
        CGFloat safeAreaTop = isEdgeToEdge ? self.view.window.safeAreaInsets.top : 0;

        if (pagesVC.isCustomToolbarActive) {
            // StoryToolbar.swift slides over the article. Keep the sticky bar below its visible edge
            // even when the top of the document has scrolled offscreen.
            CGFloat toolbarHeight = pagesVC.toolbarScrollHandler.toolbarHeight;
            CGFloat toolbarOffset = pagesVC.toolbarScrollHandler.toolbarOffset;
            targetY = safeAreaTop + toolbarHeight - toolbarOffset;
        } else {
            // Legacy alpha-fade path
            UINavigationBar *navBar = pagesVC.navigationController.navigationBar;
            CGFloat navBarAlpha = navBar.alpha;
            CGFloat navBarBottom = navBar.frame.origin.y + navBar.frame.size.height;
            CGFloat basePositionInWebView = navBarBottom - webViewOriginInWindow.y;

            targetY = safeAreaTop + (basePositionInWebView - safeAreaTop) * navBarAlpha;

            CGFloat naturalPositionWhenScrolled = basePositionInWebView - scrolledAmount;
            if (naturalPositionWhenScrolled < targetY) {
                targetY = naturalPositionWhenScrolled;
            }
        }

        // When overscrolling at top (pulling down), feed bar follows content down
        if (scrolledAmount < 0) {
            targetY -= scrolledAmount;
        }

        // Pixel-align and clamp to safe area top
        CGFloat scale = [UIScreen mainScreen].scale;
        CGFloat pixelAdjust = 1.0 / scale;
        CGFloat minY = safeAreaTop - pixelAdjust;

        targetY = MAX(minY, targetY);
        targetY = floor(targetY * scale) / scale;
    }

    // Update 1:1 physical curtain-reveal relative to the bar's actual Y position in webView coordinates
    // (`headerBottomInWebView - targetY == measuredHeaderHeight - (contentOffset + targetY)`), so sliding
    // the custom StoryToolbar up/down never reveals the bar early over the header card.
    if ([self.feedTitleGradient isKindOfClass:[StoryBandFeedBarView class]]) {
        StoryBandFeedBarView *barView = (StoryBandFeedBarView *)self.feedTitleGradient;
        CGFloat scrolledRelativeToBar = contentOffset + targetY;
        [barView updateScrollRevealWithHeaderHeight:self.measuredHeaderHeight scrolledAmount:scrolledRelativeToBar];
        CGFloat targetH = barView.currentBarHeight;
        if (fabs(barView.frame.size.height - targetH) > 0.5) {
            CGRect frame = barView.frame;
            frame.size.height = targetH;
            barView.frame = frame;
        }
    }

    [self updateReaderScrollIndicatorInsets:pinsFeedHeader];

    if (fabs(self.feedTitleGradient.frame.origin.y - targetY) > 0.5) {
        CGRect frame = self.feedTitleGradient.frame;
        frame.origin.y = targetY;
        self.feedTitleGradient.frame = frame;
    }
}

- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha {
    // Default to maintaining visual position - the main method handles scroll detection
    [self updateContentInsetForNavigationBarAlpha:alpha maintainVisualPosition:YES];
}

- (void)updateReaderScrollIndicatorInsets:(BOOL)independentHeader {
    UIScrollView *scroll = self.webView.scrollView;
    UIScrollView *previousScroll = self.readerIndicatorScrollView;
    if (previousScroll && (!independentHeader || previousScroll != scroll)) {
        // StoryDetailObjCViewController.m restores only its own manual geometry; a newer legacy layout may already have supplied its insets.
        if (UIEdgeInsetsEqualToEdgeInsets(previousScroll.verticalScrollIndicatorInsets, self.readerIndicatorAppliedInsets)) {
            previousScroll.verticalScrollIndicatorInsets = self.readerIndicatorPreviousInsets;
        }
        if (UIEdgeInsetsEqualToEdgeInsets(previousScroll.horizontalScrollIndicatorInsets, self.readerIndicatorAppliedHorizontalInsets)) {
            previousScroll.horizontalScrollIndicatorInsets = self.readerIndicatorPreviousHorizontalInsets;
        }
        if (!previousScroll.automaticallyAdjustsScrollIndicatorInsets) {
            previousScroll.automaticallyAdjustsScrollIndicatorInsets = self.readerIndicatorWasAutomatic;
        }
        self.readerIndicatorScrollView = nil;
    }
    if (!independentHeader || !scroll) return;

    if (!self.readerIndicatorScrollView) {
        self.readerIndicatorScrollView = scroll;
        self.readerIndicatorWasAutomatic = scroll.automaticallyAdjustsScrollIndicatorInsets;
        self.readerIndicatorPreviousInsets = scroll.verticalScrollIndicatorInsets;
        self.readerIndicatorPreviousHorizontalInsets = scroll.horizontalScrollIndicatorInsets;
    }

    // StoryDetailObjCViewController.m uses the pager's window protection for every cached page, excluding the other column's navigation header.
    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    UIView *viewport = pages.scrollView ?: self.webView;
    UIWindow *window = viewport.window;
    CGFloat protectedBottom = scroll.safeAreaInsets.bottom;
    if (window) {
        CGRect viewportFrame = [viewport convertRect:viewport.bounds toView:window];
        protectedBottom = MAX(0, CGRectGetMaxY(viewportFrame) - (CGRectGetMaxY(window.bounds) - window.safeAreaInsets.bottom));
    }
    // StoryDetailObjCViewController.m leaves the article's bottom clear when the native toolbar occupies the side rail.
    CGFloat bottomInset = pages.usesVerticalReaderToolbar ? scroll.contentInset.bottom :
        MAX(scroll.contentInset.bottom, protectedBottom);
    CGFloat headerInset = (!self.feedTitleGradient.hidden && [ReaderAppearance storyHeaderFeedBarIsSticky])
        ? MAX(0, CGRectGetHeight(self.feedTitleGradient.bounds) - 1)
        : 0;
    UIEdgeInsets insets = UIEdgeInsetsMake(MAX(0, scroll.contentInset.top) + headerInset,
                                          0, bottomInset, 0);
    UIEdgeInsets horizontalInsets = self.readerIndicatorPreviousHorizontalInsets;
    horizontalInsets.bottom = pages.usesVerticalReaderToolbar ? bottomInset :
        MAX(horizontalInsets.bottom, bottomInset);
    self.readerIndicatorAppliedInsets = insets;
    self.readerIndicatorAppliedHorizontalInsets = horizontalInsets;
    if (scroll.automaticallyAdjustsScrollIndicatorInsets) scroll.automaticallyAdjustsScrollIndicatorInsets = NO;
    if (!UIEdgeInsetsEqualToEdgeInsets(scroll.verticalScrollIndicatorInsets, insets)) {
        scroll.verticalScrollIndicatorInsets = insets;
    }
    if (!UIEdgeInsetsEqualToEdgeInsets(scroll.horizontalScrollIndicatorInsets, horizontalInsets)) {
        scroll.horizontalScrollIndicatorInsets = horizontalInsets;
    }
}

- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha maintainVisualPosition:(BOOL)maintainVisualPosition {
    [self updateContentInsetForNavigationBarAlpha:alpha maintainVisualPosition:maintainVisualPosition force:NO];
}

- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha maintainVisualPosition:(BOOL)maintainVisualPosition force:(BOOL)force {
    if (self.duoPagedMode) {
        UIScrollView *scrollView = self.webView.scrollView;
        if (!UIEdgeInsetsEqualToEdgeInsets(scrollView.contentInset, UIEdgeInsetsZero)) {
            scrollView.contentInset = UIEdgeInsetsZero;
        }
        if (!UIEdgeInsetsEqualToEdgeInsets(scrollView.scrollIndicatorInsets, UIEdgeInsetsZero)) {
            scrollView.scrollIndicatorInsets = UIEdgeInsetsZero;
        }
        scrollView.scrollEnabled = NO;
        return;
    }
    if ([appDelegate.storyPagesViewController hasHiddenReaderAncestor]) return;
    // StoryDetailObjCViewController.m keeps inline List/Magazine/Grid stories inset-free inside FeedDetailGridView's ScrollView.
    if (!self.isPhoneOrCompact && appDelegate.detailViewController.storyTitlesInGridView) {
        UIScrollView *scrollView = self.webView.scrollView;
        if (!UIEdgeInsetsEqualToEdgeInsets(scrollView.contentInset, UIEdgeInsetsZero)) {
            scrollView.contentInset = UIEdgeInsetsZero;
        }
        if (!UIEdgeInsetsEqualToEdgeInsets(scrollView.scrollIndicatorInsets, UIEdgeInsetsZero)) {
            scrollView.scrollIndicatorInsets = UIEdgeInsetsZero;
        }
        [self updateFeedTitleGradientPosition];
        return;
    }
    // StoryDetailObjCViewController.m clears a compact reader's old inset when unfolding into regular columns.
    if (!self.isPhoneOrCompact && !appDelegate.storyPagesViewController.usesVerticalReaderToolbar && fabs(self.webView.scrollView.contentInset.top) < 0.5) {
        [self updateFeedTitleGradientPosition];
        return;
    }

    // Prevent re-entry from KVO notifications when we change contentOffset
    if (self.isUpdatingContentInset) {
        return;
    }
    self.isUpdatingContentInset = YES;

    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;

    // When custom toolbar is active, content insets are fixed (toolbar overlays content)
    if (pagesVC.isCustomToolbarActive) {
        UIScrollView *scrollView = self.webView.scrollView;
        CGFloat topInset = [pagesVC topInsetForNavigationBarAlpha:1.0];
        UIEdgeInsets currentInset = scrollView.contentInset;
        if (fabs(currentInset.top - topInset) > 0.5) {
            UIEdgeInsets newInset = UIEdgeInsetsMake(topInset, 0, currentInset.bottom, 0);
            scrollView.contentInset = newInset;
            scrollView.scrollIndicatorInsets = newInset;
        }
        [self updateFeedTitleGradientPosition];
        self.isUpdatingContentInset = NO;
        return;
    }

    UIScrollView *scrollView = self.webView.scrollView;
    BOOL isCurrentPage = self == pagesVC.currentPage;

    // Don't update inset while this page is actively scrolling
    BOOL isActivelyScrolling = scrollView.isTracking || scrollView.isDragging || scrollView.isDecelerating;
    if (!force && isActivelyScrolling && isCurrentPage) {
        self.isUpdatingContentInset = NO;
        return;
    }

    UIEdgeInsets currentInset = scrollView.contentInset;
    CGFloat currentOffset = scrollView.contentOffset.y;

    UINavigationBar *navBar = pagesVC.navigationController.navigationBar;
    CGFloat actualAlpha = navBar.alpha;
    CGFloat topInset = [pagesVC topInsetForNavigationBarAlpha:actualAlpha];

    if (fabs(currentInset.top - topInset) > 0.5) {
        UIEdgeInsets newInset = UIEdgeInsetsMake(topInset, 0, currentInset.bottom, 0);
        self.webView.scrollView.contentInset = newInset;
        self.webView.scrollView.scrollIndicatorInsets = newInset;

        if (maintainVisualPosition) {
            CGFloat visualPosition = currentOffset + currentInset.top;
            CGFloat newOffset = visualPosition - topInset;
            self.webView.scrollView.contentOffset = CGPointMake(0, newOffset);
        }
    }

    [self updateFeedTitleGradientPosition];

    self.isUpdatingContentInset = NO;
}

- (void)showStory {
    id storyId = [self.activeStory objectForKey:@"story_hash"];
    [appDelegate.storiesCollection pushReadStory:storyId];
    [appDelegate resetShareComments];
}

- (void)clearStory {
    self.hasAppliedDuoPagedColumnOffset = NO;
    self.lastAppliedDuoPagedColumnOffsetX = 0.0;
    self.textFetchGeneration += 1;
    self.isFetchingText = NO;
    self.activeStoryId = nil;
    if (self.activeStory) self.activeStoryId = [self.activeStory objectForKey:@"story_hash"];
    
    [self clearWebView];
    [MBProgressHUD hideHUDForView:self.webView animated:NO];
    if (self.isActiveVisibleStoryPage) {
        [self.appDelegate.storyPagesViewController hideNotifier];
    }
}

- (void)hideStory {
    [self invalidateStoryLoad];
    self.hasStory = NO;
    self.activeStoryId = nil;
    self.webView.hidden = YES;
    self.noStoryMessage.hidden = NO;
    [self.activityIndicator stopAnimating];
    [appDelegate.storyPagesViewController setTextButton];
}

#pragma mark -
#pragma mark Story layout

- (void)clearWebView {
    [self invalidateStoryLoad];
    self.hasStory = NO;
    self.lastWidthClassKey = nil;

    [self applyPaperBackgroundColor];
    self.webView.hidden = YES;
    if (self.duoPagedMode) {
        // StoryDetailObjCViewController.m keeps the loading spinner hidden and WebView alpha at 0
        // in Duo 2-up mode until pagination and WebKit's first painted frame commit, preventing
        // any white/unpaginated flash on both primary and preloaded right-hand pages.
        self.webView.alpha = 0.0;
        self.activityIndicator.hidden = YES;
        [self.activityIndicator stopAnimating];
    } else {
        self.webView.alpha = 1.0;
        self.activityIndicator.hidden = NO;
        self.activityIndicator.color = UIColorFromRGB(NEWSBLUR_BLACK_COLOR);
        [self.activityIndicator startAnimating];
    }

    if (!self.preparedWebViewFonts && !self.failedWebViewFontPreparation) {
        self.fontWarmupStarted = [ReaderPerformance start];
        [self loadHTMLString:[self fontWarmupHTML]];
        self.fontWarmupNavigation = self.storyNavigation;
        self.measuredFontWarmupNavigation = self.fontWarmupStarted > 0 ? self.fontWarmupNavigation : nil;
    } else {
        [self loadHTMLString:@"<!DOCTYPE html><html style=\"background:transparent\"><body style=\"background:transparent\"></body></html>"];
    }
}

- (NSString *)fontWarmupHTML {
    static NSString *html;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        NSBundle *bundle = NSBundle.mainBundle;
        NSString *css = [StoryDetailAssetCache.shared embeddedMainCSSWithLoader:^NSString *(NSString *source) {
            return [self embedResourcesInCSS:source bundle:bundle];
        }];
        NSRegularExpression *fontFaces = [NSRegularExpression regularExpressionWithPattern:@"@font-face\\s*\\{[^}]+\\}" options:0 error:nil];
        NSMutableString *fonts = [NSMutableString string];
        for (NSTextCheckingResult *match in [fontFaces matchesInString:css ?: @"" options:0 range:NSMakeRange(0, css.length)]) {
            [fonts appendString:[css substringWithRange:match.range]];
        }
        // StoryDetailObjCViewController.m warms the exact local font bytes across Regular, Medium, and Bold without requesting an article or its images.
        html = [NSString stringWithFormat:@"<!DOCTYPE html><html style=\"background:transparent\"><head><style>%@</style></head><body style=\"background:transparent\">"
                "<span style=\"font-family:ChronicleSSm-Book;font-weight:400;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:ChronicleSSm-Book;font-weight:500;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:ChronicleSSm-Book;font-weight:700;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:GothamNarrow-Book;font-weight:400;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:GothamNarrow-Book;font-weight:500;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:GothamNarrow-Book;font-weight:700;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:WhitneySSm-Book;font-weight:400;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:WhitneySSm-Book;font-weight:500;font-size:1px\">Aa0</span>"
                "<span style=\"font-family:WhitneySSm-Book;font-weight:700;font-size:1px\">Aa0</span>"
                "</body></html>", fonts];
    });
    return html;
}

- (NSInteger)storyContentWidth {
    if (self.duoPagedMode && self.duoPagedPageSize.width > 0) {
        if (self.duoPagedPagesPerSpread == 1) {
            return (NSInteger)floor(self.duoPagedPageSize.width);
        }
        CGFloat gap = self.duoPagedColumnGap > 0 ? self.duoPagedColumnGap : 48.0;
        return (NSInteger)floor(self.duoPagedPageSize.width * 2.0 + gap);
    }
    CGFloat width = 0.0;
    if (self.webView) {
        width = CGRectGetWidth(self.webView.scrollView.bounds);
        if (width <= 0.0) {
            width = CGRectGetWidth(self.webView.bounds);
        }
    }
    if (width <= 0.0) {
        width = CGRectGetWidth(self.view.bounds);
    }
    if (self.webView) {
        UIEdgeInsets insets = self.webView.scrollView.adjustedContentInset;
        width -= (insets.left + insets.right);
    }
    // On iPhone/compact, the story page always fills the screen width.
    // Before the view is in the hierarchy, the webView may report its XIB
    // default size (414pt) which is wrong for narrower devices. Clamp to
    // the screen width so the viewport meta tag is never too wide.
    if (self.isPhoneOrCompact) {
        CGFloat screenWidth = CGRectGetWidth([UIScreen mainScreen].bounds);
        width = MIN(width, screenWidth);
    }
    if (width < 1.0) {
        width = CGRectGetWidth([UIScreen mainScreen].bounds);
    }
    return (NSInteger)floorf(width);
}

// Convert font and image URLs in CSS to inline base64 data URLs.
// This is needed because WKWebView with an HTTPS baseURL won't load resources
// from custom URL schemes (treats them as insecure).
- (NSString *)embedResourcesInCSS:(NSString *)css bundle:(NSBundle *)bundle {
    if (!css || css.length == 0) {
        return css;
    }

    NSMutableString *result = [css mutableCopy];

    // Regex to find url("filename") or url('filename') patterns
    NSError *error = nil;
    NSRegularExpression *regex = [NSRegularExpression
        regularExpressionWithPattern:@"url\\([\"']?([^\"')]+)[\"']?\\)"
        options:0
        error:&error];

    if (error) {
        NSLog(@"embedResourcesInCSS: Regex error: %@", error);
        return css;
    }

    // Process matches in reverse order to preserve indices
    NSArray *matches = [regex matchesInString:css options:0 range:NSMakeRange(0, css.length)];

    for (NSTextCheckingResult *match in [matches reverseObjectEnumerator]) {
        if (match.numberOfRanges < 2) continue;

        NSRange fullMatchRange = [match rangeAtIndex:0];
        NSRange filenameRange = [match rangeAtIndex:1];
        NSString *filename = [css substringWithRange:filenameRange];

        // Skip data URLs (already embedded) and external URLs
        if ([filename hasPrefix:@"data:"] || [filename hasPrefix:@"http"]) {
            continue;
        }

        // Get file extension and name
        NSString *extension = filename.pathExtension.lowercaseString;
        NSString *name = filename.stringByDeletingPathExtension;

        // Try to find the resource in the bundle
        NSString *path = [bundle pathForResource:name ofType:extension];
        if (!path) {
            path = [bundle pathForResource:name ofType:extension inDirectory:@"fonts"];
        }

        if (!path) {
            NSLog(@"embedResourcesInCSS: Resource not found: %@", filename);
            continue;
        }

        NSData *data = [NSData dataWithContentsOfFile:path];
        if (!data) {
            NSLog(@"embedResourcesInCSS: Cannot read resource: %@", filename);
            continue;
        }

        // Determine MIME type
        NSString *mimeType;
        if ([extension isEqualToString:@"otf"]) {
            mimeType = @"font/otf";
        } else if ([extension isEqualToString:@"ttf"]) {
            mimeType = @"font/ttf";
        } else if ([extension isEqualToString:@"woff"]) {
            mimeType = @"font/woff";
        } else if ([extension isEqualToString:@"woff2"]) {
            mimeType = @"font/woff2";
        } else if ([extension isEqualToString:@"png"]) {
            mimeType = @"image/png";
        } else if ([extension isEqualToString:@"jpg"] || [extension isEqualToString:@"jpeg"]) {
            mimeType = @"image/jpeg";
        } else if ([extension isEqualToString:@"gif"]) {
            mimeType = @"image/gif";
        } else if ([extension isEqualToString:@"svg"]) {
            mimeType = @"image/svg+xml";
        } else {
            mimeType = @"application/octet-stream";
        }

        // Convert to base64 data URL
        NSString *base64 = [data base64EncodedStringWithOptions:0];
        NSString *dataURL = [NSString stringWithFormat:@"url(\"data:%@;base64,%@\")", mimeType, base64];

        // Replace in result
        [result replaceCharactersInRange:fullMatchRange withString:dataURL];
    }

    return result;
}

- (NSString *)scoreIconHtml:(int)score {
    static NSString *thumbsUpBase64 = @"PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB3aWR0aD0iMTUwcHgiIGhlaWdodD0iMTUwcHgiIHZpZXdCb3g9IjAgMCAxNTAgMTUwIiB2ZXJzaW9uPSIxLjEiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgeG1sbnM6eGxpbms9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkveGxpbmsiPgogICAgPHRpdGxlPnRodW1icy11cDwvdGl0bGU+CiAgICA8ZyBpZD0idGh1bWJzLXVwIiBzdHJva2U9Im5vbmUiIHN0cm9rZS13aWR0aD0iMSIgZmlsbD0ibm9uZSIgZmlsbC1ydWxlPSJldmVub2RkIj4KICAgICAgICA8ZyBpZD0ibm91bi10aHVtYnMtdXAtMjAwMzU5Mi05NTk3OEUiIHRyYW5zZm9ybT0idHJhbnNsYXRlKDkuNzgyNiwgMTguNDc4MykiIGZpbGw9IiNGRkMwMjEiPgogICAgICAgICAgICA8cGF0aCBkPSJNNDguMDg0NjQ3OCw0MC40NjU3MDMzIEw0OC4wODQ2NDc4LDEwNy42Nzg5NTkgQzUyLjMwNzMwOTEsMTEwLjY1NjE5NiA1NS4wNDMwOTk1LDExMy4wNDM0NzggNjEuMTA5OTk0MSwxMTMuMDQzNDc4IEwxMTAuODI2NDI2LDExMy4wNDM0NzggQzEyMC43MDMzNzMsMTEzLjA0MzQ3OCAxMjcuMzU1Nzk0LDEwNS41NTM3OTkgMTI0Ljc2NDIxLDk3Ljg3MDcwNzQgQzEyOS42MzI2NDcsOTMuMDM3NDExNSAxMzAuODYwMzU5LDg3LjQxMDUwMzcgMTI3Ljg3ODEzNSw4MS42MDgxMTExIEMxMzIuMzgxMTYxLDc1LjUzOTc5NzYgMTMyLjk5Mjg5Nyw2OS4wMzcxNDM3IDEyOC4xMTYwMzIsNjIuOTY4OTE4NSBDMTM1LjQxNDMzNyw1MS43MzI0MTMgMTI4Ljc0NDc1NSwzOC43MjMzOTU4IDExMi41MDQ1MzksMzguNzIzMzk1OCBMOTIuNjQ0MDY3MiwzOC43MjMzOTU4IEM5Mi42NjUzMDc3LDMwLjc5MjEzNDUgOTIuMTQ3MDMzMywxNy44MzQ3ODI1IDg4Ljc3Mzk4MywxMC41MjA0MTE4IEM4MS44NzQ5MTA1LC00LjQ0MTI4MjcyIDYwLjI3NzQzNTUsLTIuNjc0OTUzMTYgNjAuOTUyNzkxNiwxMC45NTUwOTY3IEM2MC4zMzY4MDM4LDIxLjY4NzMxNTEgNTcuMTkzMjAwNiwzMi4zNDc5OTcxIDQ4LjA4NDY0NzgsNDAuNDY1MTY0NiBNMCwzOC45NzgyNjgzIEwwLDExMy4wNDMxMTYgTDQwLjE3NDQ0NDIsMTEzLjA0MzExNiBMNDAuMTc0NDQ0MiwzOC45NzgyNjgzIEwwLDM4Ljk3ODI2ODMgWiIgaWQ9IlNoYXBlIj48L3BhdGg+CiAgICAgICAgPC9nPgogICAgPC9nPgo8L3N2Zz4=";
    static NSString *thumbsDownBase64 = @"PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB3aWR0aD0iMTUwcHgiIGhlaWdodD0iMTUwcHgiIHZpZXdCb3g9IjAgMCAxNTAgMTUwIiB2ZXJzaW9uPSIxLjEiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgeG1sbnM6eGxpbms9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkveGxpbmsiPgogICAgPHRpdGxlPnRodW1icy1kb3duPC90aXRsZT4KICAgIDxnIGlkPSJ0aHVtYnMtZG93biIgc3Ryb2tlPSJub25lIiBzdHJva2Utd2lkdGg9IjEiIGZpbGw9Im5vbmUiIGZpbGwtcnVsZT0iZXZlbm9kZCI+CiAgICAgICAgPGcgaWQ9Im5vdW4tdGh1bWJzLXVwLTIwMDM1OTItOTU5NzhFIiB0cmFuc2Zvcm09InRyYW5zbGF0ZSg3NS41NDM1LCA3NSkgcm90YXRlKC0xODApIHRyYW5zbGF0ZSgtNzUuNTQzNSwgLTc1KXRyYW5zbGF0ZSg5Ljc4MjYsIDE4LjQ3ODMpIiBmaWxsPSIjRkZDMDIxIj4KICAgICAgICAgICAgPHBhdGggZD0iTTQ4LjA4NDY0NzgsNDAuNDY1NzAzMyBMNDguMDg0NjQ3OCwxMDcuNjc4OTU5IEM1Mi4zMDczMDkxLDExMC42NTYxOTYgNTUuMDQzMDk5NSwxMTMuMDQzNDc4IDYxLjEwOTk5NDEsMTEzLjA0MzQ3OCBMMTEwLjgyNjQyNiwxMTMuMDQzNDc4IEMxMjAuNzAzMzczLDExMy4wNDM0NzggMTI3LjM1NTc5NCwxMDUuNTUzNzk5IDEyNC43NjQyMSw5Ny44NzA3MDc0IEMxMjkuNjMyNjQ3LDkzLjAzNzQxMTUgMTMwLjg2MDM1OSw4Ny40MTA1MDM3IDEyNy44NzgxMzUsODEuNjA4MTExMSBDMTMyLjM4MTE2MSw3NS41Mzk3OTc2IDEzMi45OTI4OTcsNjkuMDM3MTQzNyAxMjguMTE2MDMyLDYyLjk2ODkxODUgQzEzNS40MTQzMzcsNTEuNzMyNDEzIDEyOC43NDQ3NTUsMzguNzIzMzk1OCAxMTIuNTA0NTM5LDM4LjcyMzM5NTggTDkyLjY0NDA2NzIsMzguNzIzMzk1OCBDOTIuNjY1MzA3NywzMC43OTIxMzQ1IDkyLjE0NzAzMzMsMTcuODM0NzgyNSA4OC43NzM5ODMsMTAuNTIwNDExOCBDODEuODc0OTEwNSwtNC40NDEyODI3MiA2MC4yNzc0MzU1LC0yLjY3NDk1MzE2IDYwLjk1Mjc5MTYsMTAuOTU1MDk2NyBDNjAuMzM2ODAzOCwyMS42ODczMTUxIDU3LjE5MzIwMDYsMzIuMzQ3OTk3MSA0OC4wODQ2NDc4LDQwLjQ2NTE2NDYgTS0yLjkzMzE1OTUzZS0xNCwzOC45NzgyNjgzIEwtMi45MzMxNTk1M2UtMTQsMTEzLjA0MzExNiBMNDAuMTc0NDQ0MiwxMTMuMDQzMTE2IEw0MC4xNzQ0NDQyLDM4Ljk3ODI2ODMgTC0yLjkzMzE1OTUzZS0xNCwzOC45NzgyNjgzIFoiIGlkPSJTaGFwZSI+PC9wYXRoPgogICAgICAgIDwvZz4KICAgIDwvZz4KPC9zdmc+";

    if (score >= 1) {
        return [NSString stringWithFormat:@"<img src=\"data:image/svg+xml;base64,%@\" class=\"NB-score-icon NB-score-icon-like\" />",
                thumbsUpBase64];
    } else if (score <= -2) {
        return [NSString stringWithFormat:@"<span class=\"NB-score-icon-double\">"
                "<img src=\"data:image/svg+xml;base64,%@\" class=\"NB-score-icon NB-score-icon-super-dislike NB-score-icon-super-dislike-back\" />"
                "<img src=\"data:image/svg+xml;base64,%@\" class=\"NB-score-icon NB-score-icon-super-dislike\" />"
                "</span>",
                thumbsDownBase64, thumbsDownBase64];
    } else if (score <= -1) {
        return [NSString stringWithFormat:@"<img src=\"data:image/svg+xml;base64,%@\" class=\"NB-score-icon NB-score-icon-dislike\" />",
                thumbsDownBase64];
    }
    return @"";
}

- (NSString *)getHeader {
    NSString *feedId = [NSString stringWithFormat:@"%@", [self.activeStory
                                                          objectForKey:@"story_feed_id"]];
    NSString *storyAuthor = @"";
    if ([[self.activeStory objectForKey:@"story_authors"] class] != [NSNull class] &&
        [[self.activeStory objectForKey:@"story_authors"] length]) {
        NSString *author = [NSString stringWithFormat:@"%@",
                            [[[[self.activeStory objectForKey:@"story_authors"] stringByReplacingOccurrencesOfString:@"\"" withString:@""]
                            stringByReplacingOccurrencesOfString:@"<" withString:@"&lt;"]
                            stringByReplacingOccurrencesOfString:@">" withString:@"&gt;"]];
        if (author && author.length) {
            int authorScore = [[[[appDelegate.storiesCollection.activeClassifiers objectForKey:feedId]
                                 objectForKey:@"authors"]
                                objectForKey:author] intValue];
            NSString *authorIcon = [self scoreIconHtml:authorScore];
            storyAuthor = [NSString stringWithFormat:@"<span class=\"NB-feed-story-author-wrapper\"><span class=\"NB-middot\">&middot;</span><a href=\"http://ios.newsblur.com/classify-author/%@\" "
                           "class=\"NB-story-author %@\" id=\"NB-story-author\"><div class=\"NB-highlight\"></div>%@%@</a></span>",
                           author,
                           authorScore > 0 ? @"NB-story-author-positive" : authorScore < 0 ? @"NB-story-author-negative" : @"",
                           author,
                           authorIcon];
        }
    }
    NSString *storyTags = @"";
    BOOL hasTimelessMeta = [[self.activeStory objectForKey:@"timeless"] isKindOfClass:[NSDictionary class]];
    if (!hasTimelessMeta && [self.activeStory objectForKey:@"story_tags"]) {
        NSArray *tagArray = [self.activeStory objectForKey:@"story_tags"];
        if ([tagArray count] > 0) {
            NSMutableArray *tagStrings = [NSMutableArray array];
            for (NSString *tag in tagArray) {
                int tagScore = [[[[appDelegate.storiesCollection.activeClassifiers objectForKey:feedId]
                                  objectForKey:@"tags"]
                                 objectForKey:tag] intValue];
                NSString *tagIcon = [self scoreIconHtml:tagScore];
                NSString *tagHtml = [NSString stringWithFormat:@"<a href=\"http://ios.newsblur.com/classify-tag/%@\" "
                                     "class=\"NB-story-tag %@\"><div class=\"NB-highlight\"></div>%@%@</a>",
                                     tag,
                                     tagScore > 0 ? @"NB-story-tag-positive" : tagScore < 0 ? @"NB-story-tag-negative" : @"",
                                     tag,
                                     tagIcon];
                [tagStrings addObject:tagHtml];
            }
            storyTags = [NSString
                         stringWithFormat:@"<div id=\"NB-story-tags\" class=\"NB-story-tags\">"
                         "%@"
                         "</div>",
                         [tagStrings componentsJoinedByString:@""]];
        }
    }
    NSString *storyStarred = @"";
    NSString *storyUserTags = @"";
    NSMutableArray *tagStrings = [NSMutableArray array];
    if ([self.activeStory objectForKey:@"starred"] && [self.activeStory objectForKey:@"starred_date"]) {
        storyStarred = [NSString stringWithFormat:@"<div class=\"NB-story-starred-date\">%@</div>",
                        [[NSString stringWithFormat:[NBLocalization text:@"Saved on %@"],
                          [self.activeStory objectForKey:@"starred_date"]] stringByEncodingHTMLEntities]];
        
        if ([self.activeStory objectForKey:@"user_tags"]) {
            NSArray *tagArray = [self.activeStory objectForKey:@"user_tags"];
            if ([tagArray count] > 0) {
                for (NSString *tag in tagArray) {
                    NSString *tagHtml = [NSString stringWithFormat:@"<a href=\"http://ios.newsblur.com/remove-user-tag/%@\" "
                                         "class=\"NB-user-tag\"><div class=\"NB-highlight\"></div>%@</a>",
                                         tag,
                                         tag];
                    [tagStrings addObject:tagHtml];
                }
            }
        }

        storyUserTags = [NSString
                         stringWithFormat:@"<div id=\"NB-user-tags\" class=\"NB-user-tags\">"
                         "%@"
                         "<a class=\"NB-user-tag NB-add-user-tag\" href=\"http://ios.newsblur.com/add-user-tag/add-user-tag/\"><div class=\"NB-highlight\"></div>%@</a>"
                         "</div>",
                         [tagStrings componentsJoinedByString:@""],
                         [[NBLocalization text:@"Add Tag"] stringByEncodingHTMLEntities]];

    }
    
    NSString *storyUnread = @"";
    BOOL showUnreadMarker = [appDelegate.storiesCollection isStoryUnread:self.activeStory];
#if TARGET_OS_MACCATALYST
    // StoryDetailObjCViewController.m avoids moving a prefetched Mac title when focus automatically marks it read.
    showUnreadMarker = showUnreadMarker && self.isRecentlyUnread;
#endif
    if (showUnreadMarker) {
        NSInteger score = [NewsBlurAppDelegate computeStoryScore:[self.activeStory objectForKey:@"intelligence"]];
        storyUnread = [NSString stringWithFormat:@"<div class=\"NB-story-unread NB-%@\"></div>",
                       score > 0 ? @"positive" : score < 0 ? @"negative" : @"neutral"];
    }
    
    NSString *storyTitle = [self.activeStory objectForKey:@"story_title"];
    NSString *storyPermalink = [self.activeStory objectForKey:@"story_permalink"];
    NSMutableDictionary *titleClassifiers = [[appDelegate.storiesCollection.activeClassifiers
                                              objectForKey:feedId]
                                             objectForKey:@"titles"];
    for (NSString *titleClassifier in titleClassifiers) {
        if ([storyTitle containsString:titleClassifier]) {
            int titleScore = [[titleClassifiers objectForKey:titleClassifier] intValue];
            NSString *titleIcon = [self scoreIconHtml:titleScore];
            storyTitle = [storyTitle
                          stringByReplacingOccurrencesOfString:titleClassifier
                          withString:[NSString stringWithFormat:@"<span class=\"NB-story-title-%@\">%@%@</span>",
                                       titleScore > 0 ? @"positive" : titleScore < 0 ? @"negative" : @"",
                                       titleClassifier,
                                       titleIcon]];
        }
    }

    // Title regex classifiers
    NSDictionary *titleRegexClassifiers = [[appDelegate.storiesCollection.activeClassifiers
                                            objectForKey:feedId]
                                           objectForKey:@"title_regex"];
    for (NSString *pattern in titleRegexClassifiers) {
        NSError *error = nil;
        NSRegularExpression *regex = [NSRegularExpression regularExpressionWithPattern:pattern options:NSRegularExpressionCaseInsensitive error:&error];
        if (!error && regex) {
            int regexScore = [[titleRegexClassifiers objectForKey:pattern] intValue];
            // TrainerRegexInput.swift stops a pattern that backtracks past its budget, leaving the title unmarked.
            NSArray<NSTextCheckingResult *> *matches = [TrainerRegexMatcher matchesOf:regex in:storyTitle budget:TrainerRegexMatcher.drawingBudget] ?: @[];
            NSString *regexIcon = [self scoreIconHtml:regexScore];
            // Apply replacements in reverse order to preserve indices
            for (NSTextCheckingResult *match in [matches reverseObjectEnumerator]) {
                NSString *matchedText = [storyTitle substringWithRange:match.range];
                NSString *replacement = [NSString stringWithFormat:@"<span class=\"NB-story-title-%@\">%@%@</span>",
                                         regexScore > 0 ? @"positive" : regexScore < 0 ? @"negative" : @"",
                                         matchedText,
                                         regexIcon];
                storyTitle = [storyTitle stringByReplacingCharactersInRange:match.range withString:replacement];
            }
        }
    }
    
    // URL match classifiers
    NSString *storyUrlMatch = @"";
    NSDictionary *urlClassifiers = [[appDelegate.storiesCollection.activeClassifiers objectForKey:feedId] objectForKey:@"urls"];
    NSDictionary *urlRegexClassifiers = [[appDelegate.storiesCollection.activeClassifiers objectForKey:feedId] objectForKey:@"url_regex"];
    if ((urlClassifiers.count > 0 || urlRegexClassifiers.count > 0) && storyPermalink.length > 0) {
        NSString *matchedBefore = nil, *matchedText = nil, *matchedAfter = nil;
        int matchScore = 0;
        NSInteger maxDisplayLength = 80;

        // Check exact URL matches
        for (NSString *classifierUrl in urlClassifiers) {
            NSRange range = [storyPermalink rangeOfString:classifierUrl options:NSCaseInsensitiveSearch];
            if (range.location != NSNotFound) {
                matchScore = [[urlClassifiers objectForKey:classifierUrl] intValue];
                matchedText = [storyPermalink substringWithRange:range];
                matchedBefore = [storyPermalink substringToIndex:range.location];
                matchedAfter = [storyPermalink substringFromIndex:NSMaxRange(range)];
                break;
            }
        }

        // Check regex URL matches
        if (!matchedText) {
            for (NSString *pattern in urlRegexClassifiers) {
                NSError *error = nil;
                NSRegularExpression *regex = [NSRegularExpression regularExpressionWithPattern:pattern options:NSRegularExpressionCaseInsensitive error:&error];
                if (!error && regex) {
                    // TrainerRegexInput.swift stops a pattern that backtracks past its budget, so it shows no URL match.
                    NSTextCheckingResult *result = [TrainerRegexMatcher firstMatchOf:regex in:storyPermalink budget:TrainerRegexMatcher.drawingBudget];
                    if (result) {
                        matchScore = [[urlRegexClassifiers objectForKey:pattern] intValue];
                        matchedText = [storyPermalink substringWithRange:result.range];
                        matchedBefore = [storyPermalink substringToIndex:result.range.location];
                        matchedAfter = [storyPermalink substringFromIndex:NSMaxRange(result.range)];
                        break;
                    }
                }
            }
        }

        if (matchedText && matchScore != 0) {
            // Truncate before/after for display
            NSInteger availableForContext = maxDisplayLength - (NSInteger)matchedText.length;
            NSInteger beforeMax = availableForContext / 2;
            NSInteger afterMax = availableForContext - beforeMax;
            if ((NSInteger)matchedBefore.length > beforeMax && beforeMax > 1) {
                matchedBefore = [NSString stringWithFormat:@"\u2026%@", [matchedBefore substringFromIndex:matchedBefore.length - beforeMax + 1]];
            }
            if ((NSInteger)matchedAfter.length > afterMax && afterMax > 1) {
                matchedAfter = [NSString stringWithFormat:@"%@\u2026", [matchedAfter substringToIndex:afterMax - 1]];
            }

            NSString *urlIcon = [self scoreIconHtml:matchScore];
            storyUrlMatch = [NSString stringWithFormat:@"<div class=\"NB-story-url-match\">"
                             "<span class=\"NB-story-url NB-score-%d\">"
                             "<span class=\"NB-story-url-label\">URL: </span>"
                             "<span class=\"NB-story-url-before\">%@</span>"
                             "<span class=\"NB-story-url-matched\">%@</span>"
                             "<span class=\"NB-story-url-after\">%@</span>"
                             "%@"
                             "</span></div>",
                             matchScore,
                             matchedBefore,
                             matchedText,
                             matchedAfter,
                             urlIcon];
        }
    }

    // StoryDetailObjCViewController.m shows matched natural language prompts like the web's story header (AIClassifiers.swift).
    NSString *storyAIClassifiers = [StoryAIClassifierPills headerHTMLFor:[self.activeStory objectForKey:@"prompt_classifiers"]];
    NSString *storyTimelessBar = [TimelessReadsStore storyHeaderHTMLFor:self.activeStory];

    NSString *storyToggleChanges = [self.activeStory[@"has_modifications"] boolValue] ? [NSString stringWithFormat:@"<a href=\"http://ios.newsblur.com/togglechanges\" "
                                                                           "class=\"NB-story-toggle-changes\" id=\"NB-story-toggle-changes\">%@</a><span class=\"NB-middot\">&middot;</span>", [(self.activeStory[@"story_changes"] != nil ? [NBLocalization text:@"Hide Changes"] : [NBLocalization text:@"Show Changes"]) stringByEncodingHTMLEntities]] : @"";
    
    NSString *storyToggleHiddenText = [self hiddenTextToggleHTML];

    NSString *storyDate = [Utilities formatLongDateFromTimestamp:[[self.activeStory
                                                                  objectForKey:@"story_timestamp"]
                                                                  integerValue]];
    // StoryDetailObjCViewController.m adds the S10 Quiet Stream team area (borderless action line with integrated
    // quiet Read by, hairline must-read row, shared note, and inline/collapsed team comments) right under the story
    // header above the story body (TeamStoryActions.swift). Avoid rendering a separate thick blue Read by bar when
    // the S10 team area already presents Read by on the action line.
    NSString *storyTeamArea = [TeamStoryActions teamAreaHTMLForStory:self.activeStory];
    NSString *storyTeamReadBy = storyTeamArea.length > 0 ? @"" : [TeamStoryList readByHTMLForStory:self.activeStory];
    BOOL teamReadByAfterSaved = storyStarred.length > 0;
    // StoryDetailObjCViewController.m: what the Header layouts draw beyond title, date, author and tags
    // (StoryHeaderLayout.swift): the site inside the header, the other date forms, the reading time and the
    // lead image. storyDetailView.css hides each piece until a layout shows it, so Standard is unchanged.
    NSDictionary *headerFeed = [appDelegate feedMetadataForStory:self.activeStory preferActiveFeeds:NO];
    NSString *headerFavicon = headerFeed ? [self dataURLForImage:[appDelegate getFavicon:feedId] mimeType:@"image/png"] : nil;
    StoryHeaderLayout *layout = [[StoryHeaderLayout alloc] initWithStory:self.activeStory
                                                                    feed:headerFeed
                                                                 favicon:headerFavicon
                                                                longDate:storyDate
                                                                   river:[self storyIsAmongSeveralSites]];
    NSString *storyHeader = [NSString stringWithFormat:@
                             "<div class=\"NB-header%@\"%@>%@<div class=\"NB-header-inner\">"
                             "%@"
                             "<div class=\"NB-story-title\"%@>"
                             "  %@"
                             "  <a href=\"%@\" class=\"NB-story-permalink\">%@</a>"
                             "</div>"
                             "<div class=\"NB-feed-story-date-line\">"
                             "%@"
                             "%@"
                             "%@"
                             "<div class=\"NB-story-date\">%@</div>"
                             "%@"
                             "%@"
                             "%@"
                             "</div>"
                             "%@"
                             "%@"
                             "%@"
                             "%@"
                             "%@"
                             "%@"
                             "%@"
                             "<div class=\"NB-feed-story-lead NB-feed-story-lead-inside\" aria-hidden=\"true\"></div>"
                             "</div><div class=\"NB-feed-story-lead NB-feed-story-lead-below\" aria-hidden=\"true\"></div></div>%@",
                             layout.headerClass,
                             layout.headerAttributes,
                             layout.band,
                             layout.preface,
                             [self contentDirectionAttribute],
                             storyUnread,
                             storyPermalink,
                             storyTitle,
                             storyToggleChanges,
                             storyToggleHiddenText,
                             layout.siteInline,
                             layout.dates,
                             storyAuthor,
                             layout.readTime,
                             storyTags,
                             teamReadByAfterSaved ? @"" : storyTeamReadBy,
                             storyUrlMatch,
                             storyAIClassifiers,
                             storyStarred,
                             teamReadByAfterSaved ? storyTeamReadBy : @"",
                             storyUserTags,
                             storyTeamArea,
                             storyTimelessBar];
    return storyHeader;
}

// StoryDetailObjCViewController.m: whether the story is open in a list that mixes sites, where its header names
// the site and the site's name opens it.
- (BOOL)storyIsAmongSeveralSites {
    StoriesCollection *stories = appDelegate.storiesCollection;
    return stories.isRiverView || stories.isSocialView || stories.isSavedView || stories.isWidgetView ||
        stories.isReadView || stories.isTrending;
}

// StoryDetailObjCViewController.m mirrors the reader's own controls for an Arabic or Hebrew interface
// (storyDetailView.css styles html[dir="rtl"]). A left-to-right interface keeps its markup unchanged.
- (NSString *)interfaceDirectionAttributes {
    if (!NBLocalization.isRightToLeft) return @"";
    return [NSString stringWithFormat:@" dir=\"rtl\" lang=\"%@\"", NBLocalization.resolvedLanguage];
}

// StoryDetailObjCViewController.m lets story text, titles and comments inside a right-to-left interface take
// their own direction, so an English story still reads left to right.
- (NSString *)contentDirectionAttribute {
    return NBLocalization.isRightToLeft ? @" dir=\"auto\"" : @"";
}

- (BOOL)showsManualReadButton {
    return self.storyAllowsReadChanges && self.activeStory[@"story_hash"] && appDelegate.feedDetailViewController.isMarkReadManually;
}

- (NSString *)getSideOptions {
    // StoryDetailObjCViewController.m keeps the displayed article's eligibility while Duo browses another source.
    if (!appDelegate.storyPagesViewController.retainsDuoSourceArticle) {
        self.storyAllowsReadChanges = appDelegate.storiesCollection.canMarkStoriesRead;
    }
    BOOL isDuoContext = self.duoPagedMode ||
        appDelegate.storyPagesViewController.isDuoPagedReaderActive ||
        appDelegate.detailViewController.canToggleDuoFullscreenReader ||
        appDelegate.storyPagesViewController.usesVerticalReaderToolbar;
    if (![StoryActions showsBottomActionsForDuo:isDuoContext defaults:NSUserDefaults.standardUserDefaults]) {
        return @"";
    }
    BOOL isSaved = [[self.activeStory objectForKey:@"starred"] boolValue];
    BOOL isShared = [[self.activeStory objectForKey:@"shared"] boolValue];

    // StoryDetailObjCViewController.m shows each story button unless it's hidden in preferences; the choices sync
    // through the server's show_sideoption_* preferences (Listen/ListenPreferences.swift).
    BOOL showTrain = [ListenStoryBridge showsStoryButton:@"train"];
    BOOL showShare = [ListenStoryBridge showsStoryButton:@"share"];
    BOOL showSave = [ListenStoryBridge showsStoryButton:@"save"];
    BOOL showAskAI = [ListenStoryBridge showsStoryButton:@"ask_ai"];
    BOOL showListen = [ListenStoryBridge showsStoryButton:@"listen"];

    // StoryDetailObjCViewController.m escapes the translated button labels for the story document. Each label is an
    // explicit NBLocalization call so localization/manage.py extracts it.
    NSString *(^label)(NSString *) = ^NSString *(NSString *translated) {
        return [translated stringByEncodingHTMLEntities];
    };

    NSMutableArray<NSString *> *buttons = [NSMutableArray array];
    if ([self showsManualReadButton]) {
        BOOL unread = [appDelegate.storiesCollection isStoryUnread:self.activeStory];
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-read-button NB-button %@'>"
                            "    <a href=\"http://ios.newsblur.com/read\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "      <span class=\"NB-icon\"></span>"
                            "    </div></a>"
                            "  </div>", unread ? @"" : @"NB-button-active",
                            label(unread ? [NBLocalization text:@"Mark Read"] : [NBLocalization text:@"Mark Unread"])]];
    }
    // StoryDetailObjCViewController.m: Email and the sharing services a reader turned on come first, then
    // Train, Save, Share, Ask AI and Listen, the web's order (StoryActions.swift).
    [buttons addObjectsFromArray:[StoryActions enabledButtonsHTML]];
    if (showTrain) {
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-train-button NB-button'>"
                            "    <a href=\"http://ios.newsblur.com/train\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "      <span class=\"NB-icon\"></span>"
                            "    </div></a>"
                            "  </div>", label([NBLocalization text:@"Train"])]];
    }
    // StoryDetailObjCViewController.m: More like this and Less like this beside Train, for an account with relevance
    // on a list of its own sites (RelevancePress.swift).
    BOOL relevanceButtons = [RelevancePressBridge listGetsPresses:appDelegate.storiesCollection app:appDelegate] && self.activeStory[@"story_hash"];
    if (relevanceButtons) {
        for (RelevanceButtonBox *button in [RelevancePressBridge buttonBoxesForStory:self.activeStory]) {
            [buttons addObject:[NSString stringWithFormat:@
                                "  <div class='NB-share-button NB-relevance-button NB-button %@'>"
                                "    <a href=\"http://ios.newsblur.com/%@\" aria-label=\"%@\"><div>"
                                "      <span class=\"NB-sideoption-text\">%@</span>"
                                "    </div></a>"
                                "  </div>", button.pressed ? @"NB-button-active" : @"",
                                button.more ? @"relevance-more" : @"relevance-less",
                                label(button.label), label(button.shortTitle)]];
        }
        // StoryDetailObjCViewController.m: "Why it's here" after More and Less (RelevanceWhy.swift).
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-relevance-button NB-relevance-why-button NB-button'>"
                            "    <a href=\"http://ios.newsblur.com/relevance-why\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "    </div></a>"
                            "  </div>", label([NBLocalization text:@"Why it's here"])]];
    }
    if (showSave) {
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-save-button NB-button %@'>"
                            "    <a href=\"http://ios.newsblur.com/save/save/\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "      <span class=\"NB-icon\"></span>"
                            "    </div></a>"
                            "  </div>",
                            isSaved ? @"NB-button-active" : @"",
                            isSaved ? label([NBLocalization text:@"Saved"]) : label([NBLocalization text:@"Save"])]];
    }
    if (showShare) {
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-share-share-button NB-button %@'>"
                            "    <a href=\"http://ios.newsblur.com/share\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "      <span class=\"NB-icon\"></span>"
                            "    </div></a>"
                            "  </div>",
                            isShared ? @"NB-button-active" : @"",
                            isShared ? label([NBLocalization text:@"Shared"]) : label([NBLocalization text:@"Share"])]];
    }
    if (showAskAI) {
        [buttons addObject:[NSString stringWithFormat:@
                            "  <div class='NB-share-button NB-ask-ai-button NB-button'>"
                            "    <a href=\"http://ios.newsblur.com/ask-ai\"><div>"
                            "      <span class=\"NB-sideoption-text\">%@</span>"
                            "      <span class=\"NB-icon\"></span>"
                            "    </div></a>"
                            "  </div>", label([NBLocalization text:@"Ask AI"])]];
    }
    if (showListen) {
        [buttons addObject:[ListenStoryBridge listenButtonHTMLForStory:self.activeStory]];
    }

    if (!buttons.count) {
        return @"";
    }

    // storyDetailView.css wraps longer rows after three buttons on a portrait iPhone, a row carrying More, Less
    // and Why it's here after four buttons on a portrait iPad, and rows of eight or more buttons on wider layouts.
    NSString *sideOptions = [NSString stringWithFormat:@
                             "<div class='NB-sideoptions%@%@%@'>"
                             "<div class='NB-share-header'></div>"
                             "<div class='NB-share-wrapper'><div class='NB-share-inner-wrapper'>"
                             "%@"
                             "</div></div></div>",
                             buttons.count >= 5 ? @" NB-sideoptions-wrap" : @"",
                             relevanceButtons ? @" NB-sideoptions-relevance" : @"",
                             buttons.count >= 8 ? @" NB-sideoptions-many" : @"",
                             [buttons componentsJoinedByString:@""]];

    return sideOptions;
}

- (NSString *)getAvatars:(NSString *)key {
    NSString *avatarString = @"";
    NSArray *shareUserIds = [self.activeStory objectForKey:key];
    
    for (int i = 0; i < shareUserIds.count; i++) {
        NSDictionary *user = [appDelegate getUser:[[shareUserIds objectAtIndex:i] intValue]];
        NSString *avatarClass = @"NB-user-avatar";
        if ([key isEqualToString:@"commented_by_public"] ||
            [key isEqualToString:@"shared_by_public"]) {
            avatarClass = @"NB-public-user NB-user-avatar";
        }
        NSString *avatar = [NSString stringWithFormat:@
                            "<div class=\"NB-story-share-profile\"><div class=\"%@\">"
                            "<a id=\"NB-user-share-bar-%@\" class=\"NB-show-profile\" "
                            " href=\"http://ios.newsblur.com/show-profile/%@\">"
                            "<div class=\"NB-highlight\"></div>"
                            "<img src=\"%@\" />"
                            "</a>"
                            "</div></div>",
                            avatarClass,
                            [user objectForKey:@"user_id"],
                            [user objectForKey:@"user_id"],
                            [user objectForKey:@"photo_url"]];
        avatarString = [avatarString stringByAppendingString:avatar];
    }

    return avatarString;
}

- (NSString *)getComments {
    NSString *comments = @"";

    if ([self.activeStory objectForKey:@"share_count"] != [NSNull null] &&
        [[self.activeStory objectForKey:@"share_count"] intValue] > 0) {
        NSDictionary *story = self.activeStory;
        NSArray *friendsCommentsArray =  [story objectForKey:@"friend_comments"];   
        NSArray *friendsShareArray =  [story objectForKey:@"friend_shares"];
        NSArray *publicCommentsArray =  [story objectForKey:@"public_comments"];
        
        if ([[story objectForKey:@"comment_count_friends"] intValue] > 0 ) {
            comments = [comments stringByAppendingString:@"<div class=\"NB-story-comments-group NB-story-comment-friend-comments\">"];
            NSString *commentHeader = [NSString stringWithFormat:@
                                       "<div class=\"NB-story-comments-friends-header-wrapper\">"
                                       "  <div class=\"NB-story-comments-friends-header\">%@</div>"
                                       "</div>",
                                       [[NBLocalization plural:@"%@ comments" groupedCount:[[story objectForKey:@"comment_count_friends"] integerValue]] stringByEncodingHTMLEntities]];
            comments = [comments stringByAppendingString:commentHeader];
            
            // add friends comments
            comments = [comments stringByAppendingFormat:@"<div class=\"NB-feed-story-comments\">"];
            for (int i = 0; i < friendsCommentsArray.count; i++) {
                NSString *comment = [self getComment:[friendsCommentsArray objectAtIndex:i]];
                comments = [comments stringByAppendingString:comment];
            }
            comments = [comments stringByAppendingString:@"</div>"];
            comments = [comments stringByAppendingString:@"</div>"];
        }
        
        NSInteger sharedByFriendsCount = [[story objectForKey:@"shared_by_friends"] count];
        if (sharedByFriendsCount > 0 ) {
            comments = [comments stringByAppendingString:@"<div class=\"NB-story-comments-group NB-story-comment-friend-shares\">"];
            NSString *commentHeader = [NSString stringWithFormat:@
                                       "<div class=\"NB-story-comments-friend-shares-header-wrapper\">"
                                       "  <div class=\"NB-story-comments-friends-header\">%@</div>"
                                       "</div>",
                                       [[NBLocalization plural:@"%@ shares" groupedCount:sharedByFriendsCount] stringByEncodingHTMLEntities]];
            comments = [comments stringByAppendingString:commentHeader];
            
            // add friend shares
            comments = [comments stringByAppendingFormat:@"<div class=\"NB-feed-story-comments\">"];
            for (int i = 0; i < friendsShareArray.count; i++) {
                NSString *comment = [self getComment:[friendsShareArray objectAtIndex:i]];
                comments = [comments stringByAppendingString:comment];
            }
            comments = [comments stringByAppendingString:@"</div>"];
            comments = [comments stringByAppendingString:@"</div>"];
        }
        
        if ([[[NSUserDefaults standardUserDefaults] objectForKey:@"show_public_comments"] boolValue] &&
            [[story objectForKey:@"comment_count_public"] intValue] > 0 ) {
            comments = [comments stringByAppendingString:@"<div class=\"NB-story-comments-group NB-story-comment-public-comments\">"];
            NSString *publicCommentHeader = [NSString stringWithFormat:@
                                             "<div class=\"NB-story-comments-public-header-wrapper\">"
                                             "  <div class=\"NB-story-comments-public-header\">%@</div>"
                                             "</div>",
                                             [[NBLocalization plural:@"%@ public comments" groupedCount:[[story objectForKey:@"comment_count_public"] integerValue]] stringByEncodingHTMLEntities]];
            
            comments = [comments stringByAppendingString:publicCommentHeader];
            comments = [comments stringByAppendingFormat:@"<div class=\"NB-feed-story-comments\">"];
            
            // add public comments
            for (int i = 0; i < publicCommentsArray.count; i++) {
                NSString *comment = [self getComment:[publicCommentsArray objectAtIndex:i]];
                comments = [comments stringByAppendingString:comment];
            }
            comments = [comments stringByAppendingString:@"</div>"];
            comments = [comments stringByAppendingString:@"</div>"];
        }
    }
    
    return comments;
}

- (NSString *)getShareBar {
    NSString *comments = @"<div id=\"NB-share-bar-wrapper\">";
    NSString *commentLabel = @"";
    NSString *shareLabel = @"";
    
    if (![[self.activeStory objectForKey:@"comment_count"] isKindOfClass:[NSNull class]] &&
        [[self.activeStory objectForKey:@"comment_count"] intValue]) {
        commentLabel = [commentLabel stringByAppendingString:[NSString stringWithFormat:@
                                                              "<div class=\"NB-story-comments-label\">"
                                                                "%@" // comment count
                                                                //"%@" // reply count
                                                              "</div>"
                                                              "<div class=\"NB-story-share-profiles NB-story-share-profiles-comments\">"
                                                                "%@" // friend avatars
                                                                "%@" // public avatars
                                                              "</div>",
                                                              [NSString stringWithFormat:@"<b>%@</b>",
                                                               [[NBLocalization plural:@"%@ comments" groupedCount:[[self.activeStory objectForKey:@"comment_count"] integerValue]] stringByEncodingHTMLEntities]],
                                                              
                                                              //replyStr,
                                                              [self getAvatars:@"commented_by_friends"],
                                                              [self getAvatars:@"commented_by_public"]]];
    }
    
    if (![[self.activeStory objectForKey:@"share_count"] isKindOfClass:[NSNull class]] &&
        [[self.activeStory objectForKey:@"share_count"] intValue]) {
        shareLabel = [shareLabel stringByAppendingString:[NSString stringWithFormat:@

                                                              "<div class=\"NB-right\">"
                                                                "<div class=\"NB-story-share-profiles NB-story-share-profiles-shares\">"
                                                                  "%@" // friend avatars
                                                                  "%@" // public avatars
                                                                "</div>"
                                                                "<div class=\"NB-story-share-label\">"
                                                                  "%@" // comment count
                                                                "</div>"
                                                              "</div>",
                                                              [self getAvatars:@"shared_by_public"],
                                                              [self getAvatars:@"shared_by_friends"],
                                                              [NSString stringWithFormat:@"<b>%@</b>",
                                                               [[NBLocalization plural:@"%@ shares" groupedCount:[[self.activeStory objectForKey:@"share_count"] integerValue]] stringByEncodingHTMLEntities]]]];
    }
    
    if ([self.activeStory objectForKey:@"share_count"] != [NSNull null] &&
        [[self.activeStory objectForKey:@"share_count"] intValue] > 0) {
        
        comments = [comments stringByAppendingString:[NSString stringWithFormat:@
                                                      "<div class=\"NB-story-shares\">"
                                                        "<div class=\"NB-story-comments-shares-teaser-wrapper\">"
                                                          "<div class=\"NB-story-comments-shares-teaser\">"
                                                            "%@"
                                                            "%@"
                                                          "</div>"
                                                        "</div>"
                                                      "</div>",
                                                      commentLabel,
                                                      shareLabel
                                                      ]];
    }
    comments = [comments stringByAppendingString:[NSString stringWithFormat:@"</div>"]];
    return comments;
}

- (NSString *)getComment:(NSDictionary *)commentDict {
    NSDictionary *user = [appDelegate getUser:[[commentDict objectForKey:@"user_id"] intValue]];
    NSString *userAvatarClass = @"NB-user-avatar";
    NSString *userReshareString = @"";
    NSString *userEditButton = @"";
    NSString *userLikeButton = @"";
    NSString *commentUserId = [NSString stringWithFormat:@"%@", [commentDict objectForKey:@"user_id"]];
    NSString *currentUserId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
    NSArray *likingUsersArray = [commentDict objectForKey:@"liking_users"];
    NSString *likingUsers = @"";
    
    if ([likingUsersArray count]) {
        likingUsers = @"<div class=\"NB-story-comment-likes-icon\"></div>";
        for (NSNumber *likingUser in likingUsersArray) {
            NSDictionary *sourceUser = [appDelegate getUser:[likingUser intValue]];
            NSString *likingUserString = [NSString stringWithFormat:@
                                          "<div class=\"NB-story-comment-likes-user\">"
                                          "    <div class=\"NB-user-avatar\"><img src=\"%@\"></div>"
                                          "</div>",
                                          [sourceUser objectForKey:@"photo_url"]];
            likingUsers = [likingUsers stringByAppendingString:likingUserString];
        }
    }
    
    if ([commentUserId isEqualToString:currentUserId]) {
        userEditButton = [NSString stringWithFormat:@
                          "<div class=\"NB-story-comment-edit-button NB-story-comment-share-edit-button NB-button\">"
                            "<a href=\"http://ios.newsblur.com/edit-share/%@\"><div class=\"NB-story-comment-edit-button-wrapper\">"
                                "%@"
                            "</div></a>"
                          "</div>",
                          commentUserId,
                          [[NBLocalization text:@"Edit"] stringByEncodingHTMLEntities]];
    } else {
        BOOL isInLikingUsers = NO;
        for (int i = 0; i < likingUsersArray.count; i++) {
            if ([[[likingUsersArray objectAtIndex:i] stringValue] isEqualToString:currentUserId]) {
                isInLikingUsers = YES;
                break;
            }
        }
        
        if (isInLikingUsers) {
            userLikeButton = [NSString stringWithFormat:@
                              "<div class=\"NB-story-comment-like-button NB-button selected\">"
                              "<a href=\"http://ios.newsblur.com/unlike-comment/%@\"><div class=\"NB-story-comment-like-button-wrapper\">"
                              "<span class=\"NB-favorite-icon\"></span>"
                              "</div></a>"
                              "</div>",
                              commentUserId]; 
        } else {
            userLikeButton = [NSString stringWithFormat:@
                              "<div class=\"NB-story-comment-like-button NB-button\">"
                              "<a href=\"http://ios.newsblur.com/like-comment/%@\"><div class=\"NB-story-comment-like-button-wrapper\">"
                              "<span class=\"NB-favorite-icon\"></span>"
                              "</div></a>"
                              "</div>",
                              commentUserId]; 
        }

    }

    if ([commentDict objectForKey:@"source_user_id"] != [NSNull null]) {
        userAvatarClass = @"NB-user-avatar NB-story-comment-reshare";

        NSDictionary *sourceUser = [appDelegate getUser:[[commentDict objectForKey:@"source_user_id"] intValue]];
        userReshareString = [NSString stringWithFormat:@
                             "<div class=\"NB-story-comment-reshares\">"
                             "    <div class=\"NB-story-share-profile\">"
                             "        <div class=\"NB-user-avatar\"><img src=\"%@\"></div>"
                             "    </div>"
                             "</div>",
                             [sourceUser objectForKey:@"photo_url"]];
    } 
    
    NSString *commentContent = [self textToHtml:[commentDict objectForKey:@"comments"]];
    
    NSString *comment;
    NSString *locationHtml = @"";
    NSString *location = [NSString stringWithFormat:@"%@", [user objectForKey:@"location"]];
    
    if (location.length && ![[user objectForKey:@"location"] isKindOfClass:[NSNull class]]) {
        locationHtml = [NSString stringWithFormat:@"<div class=\"NB-story-comment-location\">%@</div>", location];
    }
    
    // StoryDetailObjCViewController.m words the server's relative time (already in the request language) as a whole
    // translated sentence.
    NSString *commentDate = [[NSString stringWithFormat:[NBLocalization text:@"%@ ago"],
                              [commentDict objectForKey:@"shared_date"]] stringByEncodingHTMLEntities];
    NSString *replyLabel = [[NBLocalization text:@"Reply"] stringByEncodingHTMLEntities];
    if (!self.isPhoneOrCompact) {
        comment = [NSString stringWithFormat:@
                    "<div class=\"NB-story-comment\" id=\"NB-user-comment-%@\">"
                    "<div class=\"%@\">"
                    "<a class=\"NB-show-profile\" href=\"http://ios.newsblur.com/show-profile/%@\">"
                    "<div class=\"NB-highlight\"></div>"
                    "<img src=\"%@\" />"
                    "</a>"
                    "</div>"
                    "<div class=\"NB-story-comment-author-container\">"
                    "   %@"
                    "    <div class=\"NB-story-comment-username\">%@</div>"
                    "    <div class=\"NB-story-comment-date\">%@</div>"
                    "    <div class=\"NB-story-comment-likes\">%@</div>"
                    "</div>"
                    "<div class=\"NB-story-comment-content\"%@>%@</div>"
                    "%@" // location
                    "<div class=\"NB-button-wrapper\">"
                    "    <div class=\"NB-story-comment-reply-button NB-button\">"
                    "        <a href=\"http://ios.newsblur.com/reply/%@/%@\"><div class=\"NB-story-comment-reply-button-wrapper\">"
                    "            %@"
                    "        </div></a>"
                    "    </div>"
                    "    %@" //User Like Button
                    "    %@" //User Edit Button
                    "</div>"
                    "%@"
                    "</div>",
                    [commentDict objectForKey:@"user_id"],
                    userAvatarClass,
                    [commentDict objectForKey:@"user_id"],
                    [user objectForKey:@"photo_url"],
                    userReshareString,
                    [user objectForKey:@"username"],
                    commentDate,
                    likingUsers,
                    [self contentDirectionAttribute],
                    commentContent,
                    locationHtml,
                    [commentDict objectForKey:@"user_id"],
                    [user objectForKey:@"username"],
                    replyLabel,
                    userEditButton,
                    userLikeButton,
                    [self getReplies:[commentDict objectForKey:@"replies"] forUserId:[commentDict objectForKey:@"user_id"]]];
    } else {
        comment = [NSString stringWithFormat:@
                   "<div class=\"NB-story-comment\" id=\"NB-user-comment-%@\">"
                   "<div class=\"%@\">"
                   "<a class=\"NB-show-profile\" href=\"http://ios.newsblur.com/show-profile/%@\">"
                   "<div class=\"NB-highlight\"></div>"
                   "<img src=\"%@\" />"
                   "</a>"
                   "</div>"
                   "<div class=\"NB-story-comment-author-container\">"
                   "    %@"
                   "    <div class=\"NB-story-comment-username\">%@</div>"
                   "    <div class=\"NB-story-comment-date\">%@</div>"
                   "    <div class=\"NB-story-comment-likes\">%@</div>"
                   "</div>"
                   "<div class=\"NB-story-comment-content\"%@>%@</div>"
                   "%@" // location
                   "<div class=\"NB-button-wrapper\">"
                   "    <div class=\"NB-story-comment-reply-button NB-button\">"
                   "        <a href=\"http://ios.newsblur.com/reply/%@/%@\"><div class=\"NB-story-comment-reply-button-wrapper\">"
                   "            %@"
                   "        </div></a>"
                   "    </div>"
                   "    %@" // User Like Button
                   "    %@" // User Edit Button
                   "</div>"
                   "%@"
                   "</div>",
                   [commentDict objectForKey:@"user_id"],
                   userAvatarClass,
                   [commentDict objectForKey:@"user_id"],
                   [user objectForKey:@"photo_url"],
                   userReshareString,
                   [user objectForKey:@"username"],
                   commentDate,
                   likingUsers,
                   [self contentDirectionAttribute],
                   commentContent,
                   locationHtml,
                   [commentDict objectForKey:@"user_id"],
                   [user objectForKey:@"username"],
                   replyLabel,
                   userEditButton,
                   userLikeButton,
                   [self getReplies:[commentDict objectForKey:@"replies"] forUserId:[commentDict objectForKey:@"user_id"]]]; 

    }
    
    return comment;
}

- (NSString *)getReplies:(NSArray *)replies forUserId:(NSString *)commentUserId {
    NSString *repliesString = @"";
    if (replies.count > 0) {
        repliesString = [repliesString stringByAppendingString:@"<div class=\"NB-story-comment-replies\">"];
        for (int i = 0; i < replies.count; i++) {
            NSDictionary *replyDict = [replies objectAtIndex:i];
            NSDictionary *user = [appDelegate getUser:[[replyDict objectForKey:@"user_id"] intValue]];

            NSString *userEditButton = @"";
            NSString *replyUserId = [NSString stringWithFormat:@"%@", [replyDict objectForKey:@"user_id"]];
            NSString *replyId = [replyDict objectForKey:@"reply_id"];
            NSString *currentUserId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
            
            if ([replyUserId isEqualToString:currentUserId]) {
                userEditButton = [NSString stringWithFormat:@
                                  "<div class=\"NB-story-comment-edit-button NB-story-comment-share-edit-button NB-button\">"
                                  "<a href=\"http://ios.newsblur.com/edit-reply/%@/%@/%@\">"
                                  "<div class=\"NB-story-comment-edit-button-wrapper\">"
                                  "%@"
                                  "</div>"
                                  "</a>"
                                  "</div>",
                                  commentUserId,
                                  replyUserId,
                                  replyId,
                                  [[NBLocalization text:@"Edit"] stringByEncodingHTMLEntities]
                                  ];
            }
            
            NSString *replyContent = [self textToHtml:[replyDict objectForKey:@"comments"]];
            
            NSString *locationHtml = @"";
            NSString *location = [NSString stringWithFormat:@"%@", [user objectForKey:@"location"]];
            
            if (location.length) {
                locationHtml = [NSString stringWithFormat:@"<div class=\"NB-story-comment-location\">%@</div>", location];
            }
                        
            NSString *reply;
            NSString *replyDate = [[NSString stringWithFormat:[NBLocalization text:@"%@ ago"],
                                    [replyDict objectForKey:@"publish_date"]] stringByEncodingHTMLEntities];
            
            if (!self.isPhoneOrCompact) {
                reply = [NSString stringWithFormat:@
                         "<div class=\"NB-story-comment-reply\" id=\"NB-user-comment-%@\">"
                         "   <a class=\"NB-show-profile\" href=\"http://ios.newsblur.com/show-profile/%@\">"
                         "       <div class=\"NB-highlight\"></div>"
                         "       <img class=\"NB-story-comment-reply-photo\" src=\"%@\" />"
                         "   </a>"
                         "   <div class=\"NB-story-comment-username NB-story-comment-reply-username\">%@</div>"
                         "   <div class=\"NB-story-comment-date NB-story-comment-reply-date\">%@</div>"
                         "   <div class=\"NB-story-comment-reply-content\"%@>%@</div>"
                         "   %@" // location
                         "   <div class=\"NB-button-wrapper\">"
                         "       %@" // edit
                         "   </div>"
                         "</div>",
                         [replyDict objectForKey:@"reply_id"],
                         [user objectForKey:@"user_id"],
                         [user objectForKey:@"photo_url"],
                         [user objectForKey:@"username"],
                         replyDate,
                         [self contentDirectionAttribute],
                         replyContent,
                         locationHtml,
                         userEditButton];
            } else {
                reply = [NSString stringWithFormat:@
                         "<div class=\"NB-story-comment-reply\" id=\"NB-user-comment-%@\">"
                         "   <a class=\"NB-show-profile\" href=\"http://ios.newsblur.com/show-profile/%@\">"
                         "       <div class=\"NB-highlight\"></div>"
                         "       <img class=\"NB-story-comment-reply-photo\" src=\"%@\" />"
                         "   </a>"
                         "   <div class=\"NB-story-comment-username NB-story-comment-reply-username\">%@</div>"
                         "   <div class=\"NB-story-comment-date NB-story-comment-reply-date\">%@</div>"
                         "   <div class=\"NB-story-comment-reply-content\"%@>%@</div>"
                         "   %@"
                         "   <div class=\"NB-button-wrapper\">"
                         "       %@" // edit
                         "   </div>"
                         "</div>",
                         [replyDict objectForKey:@"reply_id"],
                         [user objectForKey:@"user_id"],  
                         [user objectForKey:@"photo_url"],
                         [user objectForKey:@"username"],
                         replyDate,
                         [self contentDirectionAttribute],
                         replyContent,
                         locationHtml,
                         userEditButton];
            }
            repliesString = [repliesString stringByAppendingString:reply];
        }
        repliesString = [repliesString stringByAppendingString:@"</div>"];
    }
    return repliesString;
}

#pragma mark - Scrolling

- (void)scrollViewWillBeginDragging:(UIScrollView *)scrollView {
    if (scrollView == self.webView.scrollView) {
        // StoryDetailObjCViewController.m keeps this touch suppressed even if the drag ends before image delivery.
        self.suppressStoryImageTap = YES;
    }
}

- (BOOL)scrollViewShouldScrollToTop:(UIScrollView *)scrollView {
    if (scrollView != self.webView.scrollView) return NO;
    // StoryDetailObjCViewController.m treats the native status-bar action as an explicit new reading position.
    self.storyScrollActivityGeneration++;
    self.awaitingStoryScrollRestoration = NO;
    self.scrollToTopGeneration = self.storyLoadGeneration;
    self.restoredStoryScrollPosition = NO;
    self.hasScrolledAwayFromTop = NO;
    hasScrolled = YES;
    scrollPct = 0;
    self.hasLiveScrollFraction = NO;
    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
    if (pagesVC.isCustomToolbarActive) {
        [pagesVC.toolbarScrollHandler reset];
        [UIView animateWithDuration:0.3 animations:^{
            [pagesVC setToolbarOffset:0];
        }];
    } else {
        pagesVC.navBarFadeAccumulator = 0.0;
        pagesVC.traverseFadeAccumulator = 0.0;
        [UIView animateWithDuration:0.3 animations:^{
            [pagesVC setNavigationBarFadeAlpha:1.0];
        }];
    }
    return YES;
}

- (void)scrollViewDidScrollToTop:(UIScrollView *)scrollView {
    if (scrollView != self.webView.scrollView || !self.scrollToTopGeneration ||
        ![self isCurrentStoryLoad:self.scrollToTopGeneration]) return;
    self.scrollToTopGeneration = 0;
    [self storeScrollPosition:NO];
}

- (void)observeValueForKeyPath:(NSString *)keyPath ofObject:(id)object change:(NSDictionary *)change context:(void *)context {
    if ([keyPath isEqual:@"contentOffset"]) {
        if (self.duoPagedMode) {
            UIScrollView *scrollView = self.webView.scrollView;
            if (fabs(scrollView.contentOffset.x) > 0.1 || fabs(scrollView.contentOffset.y) > 0.1) {
                [scrollView setContentOffset:CGPointZero animated:NO];
            }
            return;
        }
        BOOL isHorizontal = appDelegate.storyPagesViewController.isHorizontal;
        [self updateFeedTitleGradientPosition];
        
        if (appDelegate.storyPagesViewController.currentPage != self) return;

        UIScrollView *scrollView = self.webView.scrollView;
        CGPoint newOffset = [[change objectForKey:NSKeyValueChangeNewKey] CGPointValue];
        CGPoint oldOffset = [[change objectForKey:NSKeyValueChangeOldKey] CGPointValue];
        CGFloat deltaY = newOffset.y - oldOffset.y;
        BOOL isUserDragging = scrollView.isTracking || scrollView.isDragging;
        CGFloat panTranslationY = isUserDragging ? [scrollView.panGestureRecognizer translationInView:scrollView].y : 0.0;

        if (isUserDragging) {
            if (fabs(deltaY) > 0.1) {
                self.isUserScrolling = YES;
                self.storyScrollActivityGeneration++;
                self.awaitingStoryScrollRestoration = NO;
                // Track direction only during actual finger movement, not during
                // deceleration (isDragging can stay YES with momentum scrolling)
                UIGestureRecognizerState panState = scrollView.panGestureRecognizer.state;
                if (panState == UIGestureRecognizerStateChanged) {
                    if (deltaY > 0.5) {
                        self.lastDragDirectionDown = YES;
                    } else if (deltaY < -0.5) {
                        self.lastDragDirectionDown = NO;
                    }
                }
                [[ReadTimeTracker shared] recordActivity];
            } else {
                return;
            }
        } else if (!scrollView.isDecelerating) {
            if (self.isUserScrolling) {
                self.isUserScrolling = NO;
                if (appDelegate.storyPagesViewController.currentPage == self) {
                    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
                    if (pagesVC.isCustomToolbarActive) {
                        // Snap toolbar to fully shown or fully hidden
                        CGFloat target = [pagesVC.toolbarScrollHandler snapTarget];
                        [UIView animateWithDuration:0.2 animations:^{
                            [pagesVC setToolbarOffset:target];
                        }];
                    } else {
                        CGFloat currentAlpha = pagesVC.navigationBarFadeAlpha;
                        CGFloat targetAlpha = currentAlpha > 0.5 ? 1.0 : 0.0;
                        pagesVC.navBarFadeAccumulator = (targetAlpha < 0.5) ? 80.0 : 0.0;
                        if (fabs(currentAlpha - targetAlpha) > 0.01) {
                            [UIView animateWithDuration:0.2 animations:^{
                                [pagesVC setNavigationBarFadeAlpha:targetAlpha];
                            }];
                        }
                        [self updateContentInsetForNavigationBarAlpha:targetAlpha
                                               maintainVisualPosition:YES
                                                                force:YES];
                    }
                }
            }
            return;
        }

        if (!(isUserDragging || scrollView.isDecelerating) || !self.isUserScrolling) {
            return;
        }

        CGFloat webpageHeight = scrollView.contentSize.height;
        CGFloat viewportHeight = self.view.frame.size.height;
        CGFloat topPosition = newOffset.y;

        CGFloat bottomInset = appDelegate.detailViewController.view.safeAreaInsets.bottom;

        CGFloat safeBottomMargin = bottomInset;
        CGFloat bottomPosition = webpageHeight - topPosition - viewportHeight;
        BOOL singlePage = webpageHeight - 200 <= viewportHeight;
        BOOL atBottom = bottomPosition < 150;
        BOOL atTop = topPosition < 50;
        // Adjust for content inset so toolbar starts hiding from the very first scroll
        CGFloat insetAdjustedTop = topPosition + scrollView.contentInset.top;
        BOOL atTopForFade = insetAdjustedTop < 2;

        if (!hasScrolled && topPosition != 0) {
            hasScrolled = YES;
        }
        if ([self isActiveVisibleStoryPage]) {
            [self recordTimelessScrollDepth];
        }

        if (hasScrolled && !atTop && [appDelegate.feedDetailViewController markStoryReadIfNeeded:activeStory isScrolling:YES]) {
            [appDelegate.feedDetailViewController redrawUnreadStory];
            [self refreshHeader];
        }

        StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
        CGFloat revealDelta = deltaY;
        if (deltaY > 0 || atTopForFade) {
            pagesVC.traverseUpwardAccumulator = 0.0;
        } else if (deltaY < 0) {
            // StoryDetailObjCViewController.m shares the toolbar's upward intent threshold with traversal on every platform.
            CGFloat threshold = pagesVC.toolbarScrollHandler ? pagesVC.toolbarScrollHandler.showThreshold : 20.0;
            if (self.lastDragDirectionDown) {
                revealDelta = 0;
            } else {
                pagesVC.traverseUpwardAccumulator += -deltaY;
                if (insetAdjustedTop >= 50 && pagesVC.traverseUpwardAccumulator <= threshold) revealDelta = 0;
            }
        }

#if !TARGET_OS_MACCATALYST
        if (!atTopForFade) {
            self.hasScrolledAwayFromTop = YES;
        }

        if (pagesVC.isCustomToolbarActive) {
            // Scroll-based toolbar: translate toolbar with scroll deltas
            // Only reset toolbar when user actively scrolls to top (not on programmatic/bounce scrolls)
            if (atTopForFade && self.hasScrolledAwayFromTop && isUserDragging) {
                [pagesVC.toolbarScrollHandler reset];
                [pagesVC setToolbarOffset:0];
                pagesVC.traverseFadeAccumulator = 0.0;
            } else if (atTopForFade) {
                // At very top: hold current state
            } else if (self.canHideNavigationBar) {
                // Only apply upward (show toolbar) deltas when user is actively scrolling up,
                // not during bottom bounce from momentum or interactive scroll
                CGFloat effectiveDelta = deltaY;
                if (effectiveDelta < 0 && self.lastDragDirectionDown) {
                    effectiveDelta = 0;
                }
                if (effectiveDelta != 0) {
                    BOOL nearTop = insetAdjustedTop < 50;
                    [pagesVC.toolbarScrollHandler handleScrollDelta:effectiveDelta atTop:NO atBottom:NO nearTop:nearTop];
                    [pagesVC setToolbarOffset:pagesVC.toolbarScrollHandler.toolbarOffset];
                }
            }
        } else {
            // Legacy alpha-fade path (iPad, non-fullscreen)
            if (atTopForFade && self.hasScrolledAwayFromTop) {
                pagesVC.navBarFadeAccumulator = 0.0;
                pagesVC.traverseFadeAccumulator = 0.0;
                [pagesVC setNavigationBarFadeAlpha:1.0];
            } else if (atTopForFade || atBottom) {
                // At top (first load) or at bottom: hold current nav bar state
            } else if (self.canHideNavigationBar) {
                CGFloat fadeDistance = 80.0;
                CGFloat newAccum = pagesVC.navBarFadeAccumulator + revealDelta;
                newAccum = MAX(0.0, MIN(fadeDistance, newAccum));
                pagesVC.navBarFadeAccumulator = newAccum;
                CGFloat alpha = 1.0 - (newAccum / fadeDistance);
                [pagesVC setNavigationBarFadeAlpha:alpha];
            }
        }
#endif

        if (appDelegate.storyPagesViewController.usesVerticalReaderToolbar) {
            // StoryDetailObjCViewController.m must not relayout the hidden legacy footer or
            // outer pager while the native side toolbar's article is rubber-banding.
            [self storeScrollPosition:YES];
            return;
        }

        if (!atTopForFade && !atBottom && !singlePage) {
            CGFloat traverseFadeDistance = 80.0;
            BOOL isUserTraverseScroll = self.isUserScrolling && (isUserDragging || scrollView.isDecelerating);
            // StoryDetailObjCViewController.m leaves navigation in place when Preferences asks to always show it.
            CGFloat newAccum = pagesVC.alwaysShowsStoryNavigation ? 0.0 :
                [StoryTraverseFadeDecision accumulatorWithCurrentAccumulator:pagesVC.traverseFadeAccumulator
                                                                      deltaY:revealDelta
                                                                fadeDistance:traverseFadeDistance
                                                                isUserScroll:isUserTraverseScroll];
            pagesVC.traverseFadeAccumulator = newAccum;
            CGFloat traverseAlpha = [StoryTraverseFadeDecision alphaWithAccumulator:newAccum
                                                                       fadeDistance:traverseFadeDistance];
            pagesVC.traverseView.alpha = traverseAlpha;
            [pagesVC updateUITestTraverseFadeProbe];

            if (traverseAlpha == 0) {
                [pagesVC hideAutoscrollImmediately];
            }
        } else if (singlePage || !isHorizontal) {
            appDelegate.storyPagesViewController.traverseFadeAccumulator = 0.0;
            appDelegate.storyPagesViewController.traverseView.alpha = 1;
            [appDelegate.storyPagesViewController updateUITestTraverseFadeProbe];
//            NSLog(@" ---> Bottom position: %d", bottomPosition);
            CGFloat gap = appDelegate.storyPagesViewController.traverseBottomGap;
            if (bottomPosition >= 0 || !isHorizontal) {
                appDelegate.storyPagesViewController.traverseBottomConstraint.constant = gap;
            } else {
                if (webpageHeight > 0 && [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
                    appDelegate.storyPagesViewController.traverseBottomConstraint.constant = viewportHeight - (webpageHeight - topPosition) + gap;
                } else {
                    appDelegate.storyPagesViewController.traverseBottomConstraint.constant = gap;
                }
            }
        } else if ((!singlePage && (atTopForFade && !atBottom)) || [[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone || pagesVC.alwaysShowsStoryNavigation) {
            // Pin to bottom of viewport, regardless of scrollview
            // StoryDetailObjCViewController.m also pins here near the article end when navigation is always shown.
            appDelegate.storyPagesViewController.traversePinned = YES;
            appDelegate.storyPagesViewController.traverseFloating = NO;
            appDelegate.storyPagesViewController.traverseFadeAccumulator = 0.0;
            [appDelegate.storyPagesViewController.view layoutIfNeeded];

            appDelegate.storyPagesViewController.traverseBottomConstraint.constant = appDelegate.storyPagesViewController.traverseBottomGap;
            [appDelegate.storyPagesViewController.view layoutIfNeeded];
            [UIView animateWithDuration:.3 delay:0
                                options:UIViewAnimationOptionCurveEaseInOut
             animations:^{
                [self.appDelegate.storyPagesViewController.view layoutIfNeeded];
                self.appDelegate.storyPagesViewController.traverseView.alpha = 1;
            } completion:nil];
            [appDelegate.storyPagesViewController updateUITestTraverseFadeProbe];
        } else if (appDelegate.storyPagesViewController.traverseView.alpha == 1 &&
                   appDelegate.storyPagesViewController.traversePinned) {
            // Scroll with bottom of scrollview, but smoothly
            appDelegate.storyPagesViewController.traverseFloating = YES;
            [appDelegate.storyPagesViewController.view layoutIfNeeded];

            appDelegate.storyPagesViewController.traverseBottomConstraint.constant = appDelegate.storyPagesViewController.traverseBottomGap;
            [appDelegate.storyPagesViewController.view layoutIfNeeded];
            [UIView animateWithDuration:.3 delay:0
                                options:UIViewAnimationOptionCurveEaseInOut
             animations:^{
                 [self.appDelegate.storyPagesViewController.view layoutIfNeeded];
             } completion:^(BOOL finished) {
                 self.appDelegate.storyPagesViewController.traversePinned = NO;
             }];
        } else {
            // Scroll with bottom of scrollview
            appDelegate.storyPagesViewController.traversePinned = NO;
            appDelegate.storyPagesViewController.traverseFloating = YES;
            appDelegate.storyPagesViewController.traverseFadeAccumulator = 0.0;
            appDelegate.storyPagesViewController.traverseView.alpha = 1;
            appDelegate.storyPagesViewController.traverseBottomConstraint.constant = viewportHeight - (webpageHeight - topPosition) + appDelegate.storyPagesViewController.traverseBottomGap;
        }
        
        [appDelegate.storyPagesViewController resizeScrollView];
        [self storeScrollPosition:YES];
    }
}

- (NSInteger)scrollPosition {
    UIScrollView *scrollView = self.webView.scrollView;
    if (scrollView.contentSize.height <= 0) return 0;
    // StoryDetailObjCViewController.m keeps positive fractions unchanged and records inset-adjusted top offsets as zero.
    return floor(MAX(0, scrollView.contentOffset.y) / scrollView.contentSize.height * 1000);
}

- (void)storeScrollPosition:(BOOL)queue {
    if (self.awaitingStoryScrollRestoration || !self.hasStory ||
        ![self isCurrentStoryLoad:self.storyLoadGeneration]) return;
    __block NSInteger position = [self scrollPosition];
    __block NSDictionary *story = self.activeStory;
    __weak __typeof(&*self)weakSelf = self;

    if (position < 0) return;
    if (!hasScrolled) return;
    
    NSString *storyIdentifier = [NSString stringWithFormat:@"markScrollPosition:%@", [story objectForKey:@"story_hash"]];
    NSUInteger generation = self.storyLoadGeneration;
    if (queue) {
        NSTimeInterval interval = 2;
        [JNWThrottledBlock runBlock:^{
            __strong __typeof(&*weakSelf)strongSelf = weakSelf;
            if (!strongSelf || ![strongSelf isCurrentStoryLoad:generation]) return;
            NSInteger updatedPos = [strongSelf scrollPosition];
            [self.appDelegate markScrollPosition:updatedPos inStory:story];
        } withIdentifier:storyIdentifier throttle:interval];
    } else {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,
                                                 (unsigned long)NULL), ^(void) {
            [self.appDelegate markScrollPosition:position inStory:story];
        });
    }
}

- (void)realignScroll {
    hasScrolled = NO;
    [self scrollToLastPosition:YES];
}

- (void)scrollToLastPosition:(BOOL)animated {
    if (self.duoPagedMode) {
        hasScrolled = YES;
        self.awaitingStoryScrollRestoration = NO;
        [self finishPreparingStoryPresentation];
        return;
    }
    if (hasScrolled) return;
    hasScrolled = YES;
    self.awaitingStoryScrollRestoration = YES;
    if (!self.appDelegate.database) {
        self.awaitingStoryScrollRestoration = NO;
        [self finishPreparingStoryPresentation];
        return;
    }
    
    __block NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];
    NSUInteger generation = self.storyLoadGeneration;
    NSUInteger scrollActivity = self.storyScrollActivityGeneration;
    WKWebView *restoringWebView = self.webView;
    __weak __typeof(&*self)weakSelf = self;
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,
                                             (unsigned long)NULL), ^(void) {
        [self.appDelegate.database inDatabase:^(FMDatabase *db) {
            __strong __typeof(&*weakSelf)strongSelf = weakSelf;
            if (!strongSelf) {
                NSLog(@" !!! Lost strong reference to story detail vc");
                return;
            }
            FMResultSet *cursor = [db executeQuery:@"SELECT scroll, story_hash FROM story_scrolls s WHERE s.story_hash = ? LIMIT 1", storyHash];
            CGFloat savedFraction = 0;
            while ([cursor next]) {
                id scroll = [[cursor resultDictionary] objectForKey:@"scroll"];
                // NewsBlurAppDelegate.m persists an explicit top position as the legacy value one.
                if (![scroll isKindOfClass:[NSNull class]] && [scroll integerValue] > 1) savedFraction = [scroll floatValue] / 1000.f;
            }
            [cursor close];
            dispatch_async(dispatch_get_main_queue(), ^{
                // StoryDetailObjCViewController.m must not apply an old database result after page reuse or a user's scroll.
                if (![strongSelf isCurrentStoryLoad:generation] || strongSelf.webView != restoringWebView) return;
                if (scrollActivity != strongSelf.storyScrollActivityGeneration || restoringWebView.scrollView.isTracking ||
                    restoringWebView.scrollView.isDragging || restoringWebView.scrollView.isDecelerating) {
                    strongSelf.awaitingStoryScrollRestoration = NO;
                    [strongSelf finishPreparingStoryPresentation];
                    return;
                }
                // StoryDetailObjCViewController.m can receive DOM readiness before WK publishes its native content size.
                if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] restoreLayoutStart page=%p hash=%@ gen=%lu", strongSelf, strongSelf.activeStoryId, (unsigned long)generation);
                [restoringWebView callAsyncJavaScript:@"await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); return true;"
                                           arguments:nil inFrame:nil inContentWorld:WKContentWorld.pageWorld
                                   completionHandler:^(id result, NSError *error) {
                    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] restoreLayoutFinished page=%p gen=%lu current=%d error=%@", strongSelf, (unsigned long)generation, [strongSelf isCurrentStoryLoad:generation], error);
                    if (![strongSelf isCurrentStoryLoad:generation] || strongSelf.webView != restoringWebView) return;
                    if (error || scrollActivity != strongSelf.storyScrollActivityGeneration ||
                        restoringWebView.scrollView.isTracking || restoringWebView.scrollView.isDragging ||
                        restoringWebView.scrollView.isDecelerating) {
                        strongSelf.awaitingStoryScrollRestoration = NO;
                        [strongSelf finishPreparingStoryPresentation];
                        return;
                    }
                    strongSelf.awaitingStoryScrollRestoration = NO;
                    if (!strongSelf.hasLiveScrollFraction && !strongSelf->scrollPct) strongSelf->scrollPct = savedFraction;
                    NSInteger position = floor(strongSelf->scrollPct * restoringWebView.scrollView.contentSize.height);
                    NSInteger maxPosition = (NSInteger)floor(restoringWebView.scrollView.contentSize.height - restoringWebView.frame.size.height);
                    if (position > maxPosition) position = maxPosition;
                    if (position > 0) {
                        strongSelf.restoredStoryScrollPosition = YES;
                        [restoringWebView.scrollView setContentOffset:CGPointMake(0, position) animated:animated && !strongSelf.preparingStoryPresentation];
                    } else if (strongSelf->scrollPct == 0) {
                        // StoryDetailObjCViewController.m restores an explicit zero or missing row below the native toolbar.
                        // A new WK document can reset to y=0 even though the fixed toolbar inset is already installed.
                        StoryPagesObjCViewController *pagesVC = strongSelf.appDelegate.storyPagesViewController;
                        [strongSelf updateContentInsetForNavigationBarAlpha:pagesVC.navigationBarFadeAlpha];
                        CGFloat top = -restoringWebView.scrollView.adjustedContentInset.top;
                        if (pagesVC.isCustomToolbarActive) top += pagesVC.toolbarScrollHandler.toolbarOffset;
                        [restoringWebView.scrollView setContentOffset:CGPointMake(0, top) animated:NO];
                    }
                    [strongSelf finishPreparingStoryPresentation];
                }];
            });
            
        }];
    });
}

- (void)setActiveStoryAtIndex:(NSInteger)activeStoryIndex {
    if (activeStoryIndex >= 0) {
        self.activeStory = [[appDelegate.storiesCollection.activeFeedStories
                             objectAtIndex:activeStoryIndex] mutableCopy];
    } else {
        self.activeStory = [appDelegate.activeStory mutableCopy];
    }
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)navigationAction decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    NSURLRequest *request = navigationAction.request;
    NSURL *url = [request URL];
    NSArray *urlComponents = [url pathComponents];
    NSURLComponents *components = [NSURLComponents componentsWithURL:url resolvingAgainstBaseURL:NO];
    NSString *action = @"";
    NSString *feedId = [NSString stringWithFormat:@"%@", [self.activeStory
                                                          objectForKey:@"story_feed_id"]];
    if ([urlComponents count] > 1) {
         action = [NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:1]];
    }
    
//    NSLog(@"Tapped url: %@", url);
    // HACK: Using ios.newsblur.com to intercept the javascript share, reply, and edit events.
    // the pathComponents do not work correctly unless it is a correctly formed url
    // Is there a better way?  Someone show me the light
    if ([[url host] isEqualToString: @"ios.newsblur.com"]){
        if ([action isEqualToString:@"notify-loaded"]) {
            NSString *loadId = nil;
            for (NSURLQueryItem *item in components.queryItems) {
                if ([item.name isEqualToString:@"load_id"]) loadId = item.value;
            }
            NSString *expectedLoadId = [NSString stringWithFormat:@"%lu", (unsigned long)self.storyLoadGeneration];
            if (webView == self.webView && navigationAction.sourceFrame.isMainFrame &&
                self.hasStory && [self isCurrentStoryLoad:self.storyLoadGeneration] &&
                [loadId isEqualToString:expectedLoadId]) {
                [self webViewNotifyLoaded];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }

        if ([action isEqualToString:@"team-story"]) {
            [TeamStoryActions handleStoryURL:url story:self.activeStory presentingFrom:self];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }

        // reset the active comment
        appDelegate.activeComment = nil;
        appDelegate.activeShareType = action;

        if ([action isEqualToString:@"timeless-vote"] && urlComponents.count > 2) {
            NSInteger voteVal = [[urlComponents objectAtIndex:2] integerValue];
            NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];
            if (storyHash.length > 0) {
                [[TimelessReadsStore shared] sendFeedbackWithStoryHash:storyHash
                                                                 value:voteVal
                                                           appDelegate:appDelegate
                                                            completion:^(NSInteger savedVote) {
                    dispatch_async(dispatch_get_main_queue(), ^{
                        // StoryDetailObjCViewController.m: Update the matching cached story in activeFeedStories
                        // and only mutate/redraw self.activeStory if this recycled controller still shows storyHash.
                        NSMutableArray *feedStories = [appDelegate.storiesCollection.activeFeedStories mutableCopy];
                        for (NSUInteger idx = 0; idx < feedStories.count; idx++) {
                            NSDictionary *entry = feedStories[idx];
                            if ([entry[@"story_hash"] isEqualToString:storyHash]) {
                                NSMutableDictionary *updatedEntry = [entry mutableCopy];
                                NSMutableDictionary *entryTl = [[updatedEntry objectForKey:@"timeless"] mutableCopy];
                                if (entryTl) {
                                    entryTl[@"vote"] = @(savedVote);
                                    updatedEntry[@"timeless"] = entryTl;
                                    feedStories[idx] = updatedEntry;
                                    appDelegate.storiesCollection.activeFeedStories = feedStories;
                                }
                                break;
                            }
                        }

                        NSString *currentHash = [self.activeStory objectForKey:@"story_hash"];
                        if (![currentHash isEqualToString:storyHash]) {
                            return;
                        }
                        NSMutableDictionary *mutableStory = [self.activeStory mutableCopy];
                        NSMutableDictionary *tl = [[mutableStory objectForKey:@"timeless"] mutableCopy];
                        if (tl) {
                            tl[@"vote"] = @(savedVote);
                            mutableStory[@"timeless"] = tl;
                            self.activeStory = mutableStory;
                            [self drawStory];
                        }
                    });
                }];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }

        if ([action isEqualToString:@"timeless-topic"]) {
            NSString *topic = nil;
            for (NSURLQueryItem *item in components.queryItems) {
                if ([item.name isEqualToString:@"label"]) {
                    topic = item.value;
                    break;
                }
            }
            if (topic.length == 0 && urlComponents.count > 2) {
                topic = [[urlComponents objectAtIndex:2] stringByRemovingPercentEncoding];
            }
            NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];
            if (topic.length > 0) {
                [[TimelessReadsStore shared] toggleInterestWithLabel:topic
                                                                mode:@"boost"
                                                              action:@"toggle"
                                                         appDelegate:appDelegate
                                                          completion:^(BOOL updated) {
                    dispatch_async(dispatch_get_main_queue(), ^{
                        if (updated) {
                            if ([[self.activeStory objectForKey:@"story_hash"] isEqualToString:storyHash]) {
                                [self drawStory];
                            }
                        } else if (!TimelessReadsStore.shared.isArchive) {
                            [appDelegate showPremiumDialog];
                        }
                    });
                }];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }
        
        if ([action isEqualToString:@"reply"] || 
            [action isEqualToString:@"edit-reply"] ||
            [action isEqualToString:@"edit-share"] ||
            [action isEqualToString:@"like-comment"] ||
            [action isEqualToString:@"unlike-comment"]) {

            // search for the comment from friends comments and shares
            NSArray *friendComments = [self.activeStory objectForKey:@"friend_comments"];
            for (int i = 0; i < friendComments.count; i++) {
                NSString *userId = [NSString stringWithFormat:@"%@", 
                                    [[friendComments objectAtIndex:i] objectForKey:@"user_id"]];
                if([userId isEqualToString:[NSString stringWithFormat:@"%@", 
                                            [urlComponents objectAtIndex:2]]]){
                    appDelegate.activeComment = [friendComments objectAtIndex:i];
                }
            }
            
            
            NSArray *friendShares = [self.activeStory objectForKey:@"friend_shares"];
            for (int i = 0; i < friendShares.count; i++) {
                NSString *userId = [NSString stringWithFormat:@"%@",
                                    [[friendShares objectAtIndex:i] objectForKey:@"user_id"]];
                if([userId isEqualToString:[NSString stringWithFormat:@"%@",
                                            [urlComponents objectAtIndex:2]]]){
                    appDelegate.activeComment = [friendShares objectAtIndex:i];
                }
            }
            
            if (appDelegate.activeComment == nil) {
                NSArray *publicComments = [self.activeStory objectForKey:@"public_comments"];
                for (int i = 0; i < publicComments.count; i++) {
                    NSString *userId = [NSString stringWithFormat:@"%@", 
                                        [[publicComments objectAtIndex:i] objectForKey:@"user_id"]];
                    if([userId isEqualToString:[NSString stringWithFormat:@"%@", 
                                                [urlComponents objectAtIndex:2]]]){
                        appDelegate.activeComment = [publicComments objectAtIndex:i];
                    }
                }
            }
            
            if (appDelegate.activeComment == nil) {
                NSLog(@"PROBLEM! the active comment was not found in friend or public comments");
                decisionHandler(WKNavigationActionPolicyCancel);
                return;
            }
            
            if ([action isEqualToString:@"reply"]) {
                [appDelegate showShareView:@"reply"
                                 setUserId:[NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:2]]
                               setUsername:[NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:3]]
                                setReplyId:nil];
            } else if ([action isEqualToString:@"edit-reply"]) {
                [appDelegate showShareView:@"edit-reply"
                                 setUserId:[NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:2]]
                               setUsername:nil
                                setReplyId:[NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:4]]];
            } else if ([action isEqualToString:@"edit-share"]) {
                [appDelegate showShareView:@"edit-share"
                                 setUserId:nil
                               setUsername:nil
                                setReplyId:nil];
            } else if ([action isEqualToString:@"like-comment"]) {
                [self toggleLikeComment:YES];
            } else if ([action isEqualToString:@"unlike-comment"]) {
                [self toggleLikeComment:NO];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"open-site"]) {
            // StoryHeaderLayout.swift links the site's name in a header layout, as the bar over the story does.
            if ([self storyIsAmongSeveralSites]) {
                [self openFeedFromGradient:nil];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"togglechanges"]) {
            StoryHiddenTextState *hiddenText = [self currentHiddenText];
            if (self.activeStory[@"story_changes"] != nil) {
                [self.activeStory removeObjectForKey:@"story_changes"];
                if (hiddenText.showsHiddenText && !hiddenText.revealedContent) {
                    // The hidden text was shown alongside the changes, so it's fetched again without them.
                    [self fetchStoryShowingChanges:NO hiddenText:YES];
                } else {
                    [self drawStory];
                }
            } else {
                [self fetchStoryChanges];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"togglehiddentext"]) {
            [self toggleHiddenText];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"read"]) {
            if (![self showsManualReadButton]) {
                decisionHandler(WKNavigationActionPolicyCancel);
                return;
            }
            NSMutableDictionary *story = self.activeStory;
            BOOL wasUnread = [appDelegate.storiesCollection isStoryUnread:story];
            [appDelegate.storiesCollection toggleStoryUnread:story];
            // StoryPagesObjCViewController.m normally refreshes this snapshot. A retained or unlisted story may need its own update.
            if (self.activeStory == story) {
                if ([appDelegate.activeStory[@"story_hash"] isEqual:story[@"story_hash"]]) {
                    self.activeStory = [appDelegate.activeStory mutableCopy];
                } else {
                    story[@"read_status"] = @(wasUnread);
                }
                [self refreshHeader];
                [self refreshSideOptions];
            }
            [appDelegate.feedDetailViewController reload];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"share"] && [urlComponents count] > 5) {
            [self openShareDialog:[[urlComponents objectAtIndex:2] intValue]
                      yCoordinate:[[urlComponents objectAtIndex:3] intValue]
                            width:[[urlComponents objectAtIndex:4] intValue]
                           height:[[urlComponents objectAtIndex:5] intValue]];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"share"]) {
            [self openShareDialog];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"email"] || [action isEqualToString:@"send-to"]) {
            // StoryDetailObjCViewController.m: Email and the sharing services (StoryActions.swift). storyDetailView.js
            // sends the tapped button's frame, so a sheet or popover can point at it.
            // Sending a story's title and link somewhere is only ever done for one of this page's own buttons:
            // the navigation must start in the story's main frame, carry the token only those buttons hold, and
            // name a button the reader has turned on. A link or a frame in the story's content gets nothing.
            BOOL isService = [action isEqualToString:@"send-to"];
            NSString *service = (isService && urlComponents.count > 2) ? urlComponents[2] : nil;
            NSUInteger tokenIndex = isService ? 3 : 2;
            NSString *token = urlComponents.count > tokenIndex ? urlComponents[tokenIndex] : nil;
            BOOL fromStoryPage = navigationAction.sourceFrame.isMainFrame && navigationAction.targetFrame.isMainFrame;
            if (!fromStoryPage || (isService && !service) || ![StoryActions allowsService:service token:token]) {
                decisionHandler(WKNavigationActionPolicyCancel);
                return;
            }
            NSUInteger first = tokenIndex + 1;
            CGRect buttonRect = CGRectMake(CGRectGetMidX(self.webView.bounds), CGRectGetMidY(self.webView.bounds), 1, 1);
            if (urlComponents.count > first + 3) {
                buttonRect = CGRectMake([urlComponents[first] doubleValue], [urlComponents[first + 1] doubleValue],
                                        [urlComponents[first + 2] doubleValue], [urlComponents[first + 3] doubleValue]);
            }
            if (isService) {
                [StoryActions sendStory:self.activeStory toService:service webView:self.webView sourceRect:buttonRect];
            } else {
                [StoryActions emailStory:self.activeStory from:appDelegate.storyPagesViewController ?: self
                                 webView:self.webView sourceRect:buttonRect];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"ask-ai"] && [urlComponents count] > 5) {
            [self openAskAIDialog:[[urlComponents objectAtIndex:2] intValue]
                      yCoordinate:[[urlComponents objectAtIndex:3] intValue]
                            width:[[urlComponents objectAtIndex:4] intValue]
                           height:[[urlComponents objectAtIndex:5] intValue]];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"ask-ai"]) {
            [appDelegate openAskAIDialog:self.activeStory];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"relevance-more"] || [action isEqualToString:@"relevance-less"]) {
            // StoryDetailObjCViewController.m: a press of More or Less on the open story (RelevancePress.swift).
            [RelevancePressBridge pressStory:self.activeStory value:[action isEqualToString:@"relevance-more"] ? 1 : -1];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"relevance-why"]) {
            // StoryDetailObjCViewController.m: "Why it's here" for the open story (RelevanceWhy.swift).
            [RelevanceWhyPresenter showForStory:self.activeStory];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"listen"]) {
            // StoryDetailObjCViewController.m starts, pauses or resumes reading this story aloud (Listen/ListenPlayer.swift).
            [ListenStoryBridge toggleListenForStory:self.activeStory];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"listen-queue"]) {
            // StoryDetailObjCViewController.m: the + beside Listen adds this story to Up Next, or takes it back off.
            [ListenStoryBridge toggleQueueForStory:self.activeStory];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"train"] && [urlComponents count] > 5) {
            [self openTrainingDialog:[[urlComponents objectAtIndex:2] intValue]
                         yCoordinate:[[urlComponents objectAtIndex:3] intValue]
                               width:[[urlComponents objectAtIndex:4] intValue]
                              height:[[urlComponents objectAtIndex:5] intValue]];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"train"]) {
            // StoryDetailObjCViewController.m still opens the trainer if a header pill's tap arrives without coordinates.
            [self openTrainingDialog:0 yCoordinate:0 width:0 height:0];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"save"]) {
            BOOL isSaved = [appDelegate.storiesCollection toggleStorySaved:self.activeStory];
            if (isSaved) {
                [self openUserTagsDialog:[[urlComponents objectAtIndex:3] intValue]
                             yCoordinate:[[urlComponents objectAtIndex:4] intValue]
                                   width:[[urlComponents objectAtIndex:5] intValue]
                                  height:[[urlComponents objectAtIndex:6] intValue]];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"remove-user-tag"] || [action isEqualToString:@"add-user-tag"]) {
            [self openUserTagsDialog:[[urlComponents objectAtIndex:3] intValue]
                         yCoordinate:[[urlComponents objectAtIndex:4] intValue]
                               width:[[urlComponents objectAtIndex:5] intValue]
                              height:[[urlComponents objectAtIndex:6] intValue]];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"classify-author"]) {
            NSString *author = [NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:2]];
            [self.appDelegate toggleAuthorClassifier:author feedId:feedId];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"classify-tag"]) {
            NSString *tag = [NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:2]];
            [self.appDelegate toggleTagClassifier:tag feedId:feedId];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"open-cluster-story"]) {
            NSString *targetFeedId = nil;
            NSString *storyHash = nil;
            NSString *storyTitle = nil;
            for (NSURLQueryItem *queryItem in components.queryItems) {
                if ([queryItem.name isEqualToString:@"feed_id"]) {
                    targetFeedId = queryItem.value;
                } else if ([queryItem.name isEqualToString:@"story_hash"]) {
                    storyHash = queryItem.value;
                } else if ([queryItem.name isEqualToString:@"story_title"]) {
                    storyTitle = queryItem.value;
                }
            }
            if (targetFeedId.length && storyHash.length && [self.appDelegate isSubscribedFeedIdForStoryClusters:targetFeedId]) {
                [self.appDelegate loadFeed:targetFeedId withStory:storyHash storyTitle:storyTitle animated:NO];
            }
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"premium-archive"]) {
            [self.appDelegate showPremiumDialogForArchive];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"premium"]) {
            [self.appDelegate showPremiumDialog];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        } else if ([action isEqualToString:@"show-profile"] && [urlComponents count] > 6) {
            appDelegate.activeUserProfileId = [NSString stringWithFormat:@"%@", [urlComponents objectAtIndex:2]];
                        
            for (int i = 0; i < appDelegate.storiesCollection.activeFeedUserProfiles.count; i++) {
                NSString *userId = [NSString stringWithFormat:@"%@", [[appDelegate.storiesCollection.activeFeedUserProfiles objectAtIndex:i] objectForKey:@"user_id"]];
                if ([userId isEqualToString:appDelegate.activeUserProfileId]){
                    appDelegate.activeUserProfileName = [NSString stringWithFormat:@"%@", [[appDelegate.storiesCollection.activeFeedUserProfiles objectAtIndex:i] objectForKey:@"username"]];
                    break;
                }
            }
            
            
            [self showUserProfile:[urlComponents objectAtIndex:2]
                      xCoordinate:[[urlComponents objectAtIndex:3] intValue] 
                      yCoordinate:[[urlComponents objectAtIndex:4] intValue] 
                            width:[[urlComponents objectAtIndex:5] intValue] 
                           height:[[urlComponents objectAtIndex:6] intValue]];
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }
    } else if ([url.host hasSuffix:@"itunes.apple.com"]) {
        [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
        decisionHandler(WKNavigationActionPolicyCancel);
        return;
    }
    
    if (navigationAction.navigationType == WKNavigationTypeLinkActivated) {
        if ([self openDailyBriefingStoryForURL:url]) {
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }
//        NSLog(@"Link clicked, views: %@ = %@", appDelegate.navigationController.topViewController, appDelegate.masterContainerViewController.childViewControllers);
        if (appDelegate.isPresentingActivities) {
            decisionHandler(WKNavigationActionPolicyCancel);
            return;
        }
        [appDelegate showOriginalStory:url];
        decisionHandler(WKNavigationActionPolicyCancel);
        return;
    }
    
    decisionHandler(WKNavigationActionPolicyAllow);
}

- (BOOL)openDailyBriefingStoryForURL:(NSURL *)url {
    NSString *storyHash = [DailyBriefingLinkDecision storyHashForURL:url
                                                    isDailyBriefing:appDelegate.storiesCollection.isDailyBriefing];
    if (![storyHash length]) {
        return NO;
    }

    NSInteger location = [appDelegate.storiesCollection locationOfStoryId:storyHash];
    if (location < 0) {
        return NO;
    }

    [appDelegate.feedDetailViewController loadStoryAtRow:location];
    return YES;
}

- (void)showOriginalStory:(UIGestureRecognizer *)gesture {
    NSURL *url = [NSURL URLWithString:[appDelegate.activeStory
                                       objectForKey:@"story_permalink"]];
    [appDelegate hidePopover];

    if (!gesture || [gesture isKindOfClass:[UITapGestureRecognizer class]]) {
        [appDelegate showOriginalStory:url];
        return;
    }
    
    if ([gesture isKindOfClass:[UIPinchGestureRecognizer class]] &&
        gesture.state == UIGestureRecognizerStateChanged &&
        [gesture numberOfTouches] >= 2) {
        CGPoint touch1 = [gesture locationOfTouch:0 inView:self.view];
        CGPoint touch2 = [gesture locationOfTouch:1 inView:self.view];
        CGPoint slope = CGPointMake(touch2.x-touch1.x, touch2.y-touch1.y);
        CGFloat distance = sqrtf(slope.x*slope.x + slope.y*slope.y);
        CGFloat scale = [(UIPinchGestureRecognizer *)gesture scale];
        
//        NSLog(@"Gesture: %f - %f", [(UIPinchGestureRecognizer *)gesture scale], distance);
        
        if ((distance < 150 && scale <= 1.5) ||
            (distance < 500 && scale <= 1.2)) {
            return;
        }
        [appDelegate showOriginalStory:url];
        gesture.enabled = NO;
        gesture.enabled = YES;
    }
}

- (void)showUserProfile:(NSString *)userId xCoordinate:(int)x yCoordinate:(int)y width:(int)width height:(int)height {
    CGRect frame = CGRectZero;
    if (!self.isPhoneOrCompact) {
        // only adjust for the bar if user is scrolling
        if (appDelegate.storiesCollection.isRiverView ||
            appDelegate.storiesCollection.isSocialView ||
            appDelegate.storiesCollection.isSavedView ||
            appDelegate.storiesCollection.isWidgetView ||
            appDelegate.storiesCollection.isReadView) {
            if (self.webView.scrollView.contentOffset.y == -20) {
                y = y + 20;
            }
        } else {
            if (self.webView.scrollView.contentOffset.y == -9) {
                y = y + 9;
            }
        }  
        
        frame = CGRectMake(x, y, width, height);
    } 
    [appDelegate showUserProfileModal:[NSValue valueWithCGRect:frame]];
}

- (void)webView:(WKWebView *)webView didStartProvisionalNavigation:(WKNavigation *)navigation {
    if (webView == self.webView && navigation && navigation == self.measuredFontWarmupNavigation) {
        [ReaderPerformance finish:@"detail.font_bootstrap_navigation_started" since:self.fontWarmupStarted];
    }
    if (webView != self.webView || navigation != self.storyNavigation || !self.hasStory ||
        ![self isCurrentStoryLoad:self.storyLoadGeneration]) return;

    // DOM should already be set up here
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    [self changeFontSize:[userPreferences stringForKey:@"story_font_size"]];
    [self changeLineSpacing:[userPreferences stringForKey:@"story_line_spacing"]];
    [self.webView evaluateJavaScript:@"document.body.style.webkitTouchCallout='none';" completionHandler:nil];
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] navigationFinished page=%p hash=%@ currentWeb=%d storyNavigation=%d fontNavigation=%d gen=%lu readygen=%lu", self, self.activeStoryId, webView == self.webView, navigation == self.storyNavigation, navigation == self.fontWarmupNavigation, (unsigned long)self.storyLoadGeneration, (unsigned long)self.readyStoryLoadGeneration);
    if (webView == self.webView && navigation && navigation == self.measuredFontWarmupNavigation) {
        [ReaderPerformance finish:@"detail.font_bootstrap_navigation_finished" since:self.fontWarmupStarted];
    }
    if (webView == self.webView && navigation && navigation == self.fontWarmupNavigation) {
        __weak typeof(self) weakSelf = self;
        [webView callAsyncJavaScript:@"await Promise.all(Array.from(document.fonts, font => font.load())); await document.fonts.ready; return true;"
                          arguments:nil inFrame:nil inContentWorld:WKContentWorld.pageWorld
                  completionHandler:^(id result, NSError *error) {
            [weakSelf finishFontPreparationForWebView:webView navigation:navigation error:error];
        }];
        return;
    }
    if (webView == self.webView && navigation == self.storyNavigation && self.failedWebViewFontPreparation &&
        !self.hasStory && [self isCurrentStoryLoad:self.storyLoadGeneration]) {
        [self loadStory];
        return;
    }
    if (webView != self.webView || navigation != self.storyNavigation || !self.hasStory ||
        ![self isCurrentStoryLoad:self.storyLoadGeneration]) return;

    // After the full story HTML finishes loading, update the viewport width to
    // match the actual web view size. On initial load, drawStory may fire before
    // the view is laid out at its final device width (e.g., XIB default 414pt vs
    // iPhone 13's 390pt), baking the wrong width into the viewport meta tag.
    if (self.hasStory) {
        // StoryDetailObjCViewController.m may have cached a resize against the outgoing document before this navigation committed.
        self.lastWidthClassKey = nil;
        if (self.duoPagedMode) {
            self.webView.scrollView.scrollEnabled = NO;
            self.webView.scrollView.contentInset = UIEdgeInsetsZero;
            [self.webView.scrollView setContentOffset:CGPointZero animated:NO];
        }
        [self changeWebViewWidth];
        [self measureStoryHeaderHeight];
        [self notifyInlineHeightDidChange];
    }
}

- (void)finishFontPreparationForWebView:(WKWebView *)webView navigation:(WKNavigation *)navigation error:(NSError *)error {
    if (self.webView != webView || !navigation || self.fontWarmupNavigation != navigation) return;
    self.preparedWebViewFonts = error == nil;
    self.failedWebViewFontPreparation = error != nil;
    self.fontWarmupNavigation = nil;
    if (self.fontWarmupStarted > 0) {
        [ReaderPerformance finish:error ? @"detail.font_bootstrap_failed" : @"detail.font_bootstrap" since:self.fontWarmupStarted];
        if (error) {
            NSString *domain = [error.domain isEqualToString:WKErrorDomain] ? @"webkit" :
                               [error.domain isEqualToString:NSURLErrorDomain] ? @"url" : @"other";
            NSString *metric = [NSString stringWithFormat:@"detail.font_bootstrap_error.%@.%ld", domain, (long)error.code];
            [ReaderPerformance finish:metric since:self.fontWarmupStarted];
        }
    }
    [self loadStory];
}

- (void)webView:(WKWebView *)webView didFailNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] navigationFailed page=%p hash=%@ provisional=0 currentWeb=%d storyNavigation=%d preparing=%d gen=%lu error=%@", self, self.activeStoryId, webView == self.webView, navigation == self.storyNavigation, self.preparingStoryPresentation, (unsigned long)self.storyLoadGeneration, error);
    [self finishFontPreparationForWebView:webView navigation:navigation error:error];
    if (webView == self.webView && navigation == self.storyNavigation &&
        [self isCurrentStoryLoad:self.storyLoadGeneration]) {
        [self.appDelegate.storyPagesViewController storyDetailCouldNotPrepareForPresentation:(StoryDetailViewController *)self];
        [self invalidateStoryLoad];
        self.hasStory = NO;
    }
}

- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] navigationFailed page=%p hash=%@ provisional=1 currentWeb=%d storyNavigation=%d preparing=%d gen=%lu error=%@", self, self.activeStoryId, webView == self.webView, navigation == self.storyNavigation, self.preparingStoryPresentation, (unsigned long)self.storyLoadGeneration, error);
    [self finishFontPreparationForWebView:webView navigation:navigation error:error];
    if (webView == self.webView && navigation == self.storyNavigation &&
        [self isCurrentStoryLoad:self.storyLoadGeneration]) {
        [self.appDelegate.storyPagesViewController storyDetailCouldNotPrepareForPresentation:(StoryDetailViewController *)self];
        [self invalidateStoryLoad];
        self.hasStory = NO;
    }
}

- (void)loadStory {
    if (self.fontWarmupNavigation) {
        NSUInteger generation = self.storyLoadGeneration;
        if (self.fullStoryHTML && [self isCurrentStoryLoad:generation] && self.fontPreparationWaitGeneration != generation) {
            // StoryDetailObjCViewController.m bounds an article's wait; idle cold-process startup can finish later.
            self.fontPreparationWaitGeneration = generation;
            WKNavigation *navigation = self.fontWarmupNavigation;
            WKWebView *preparingWebView = self.webView;
            __weak typeof(self) weakSelf = self;
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)([self fontPreparationTimeout] * NSEC_PER_SEC)),
                           dispatch_get_main_queue(), ^{
                if (![weakSelf isCurrentStoryLoad:generation] || !weakSelf.fullStoryHTML) return;
                [weakSelf finishFontPreparationForWebView:preparingWebView navigation:navigation
                                                   error:[NSError errorWithDomain:NSURLErrorDomain code:NSURLErrorTimedOut userInfo:nil]];
            });
        }
        return;
    }
    if (!self.fullStoryHTML)
        return; // if we're loading anything other than a full story, the view will be hidden

    NSUInteger generation = self.storyLoadGeneration;
    if (![self isCurrentStoryLoad:generation]) return;
    if (self.failedWebViewFontPreparation && self.fallbackStoryHeaderHTML) {
        NSString *header = self.fallbackStoryHeaderHTML;
        self.fallbackStoryHeaderHTML = nil;
        [self loadHTMLString:header];
        // StoryDetailObjCViewController.m retains its previous two-stage recovery if local font preparation fails.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            if ([self isCurrentStoryLoad:generation]) [self loadStory];
        });
        return;
    }
    self.fallbackStoryHeaderHTML = nil;
    
    [self.activityIndicator stopAnimating];
    
    [self deferredEnableScrolling];

    self.lastWidthClassKey = nil; // Force viewport update after full HTML load
    NSString *html = self.fullStoryHTML;
    self.fullStoryHTML = nil;
    self.hasStory = YES;
    [self loadHTMLString:html];
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] loadStory page=%p hash=%@ gen=%lu", self, self.activeStoryId, (unsigned long)self.storyLoadGeneration);
    
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    
    if ([appDelegate.storiesCollection.activeFeedStories count] &&
        self.activeStoryId) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, .15 * NSEC_PER_SEC),
                       dispatch_get_main_queue(), ^{
                           if (![self isCurrentStoryLoad:generation] || !self.hasStory) return;
                           [self checkTryFeedStory];
                       });
    }
    
}

- (NSTimeInterval)fontPreparationTimeout {
    // StoryDetailObjCViewController.m gives an article one second of bundled-font preparation before falling back.
    return 1.0;
}

- (void)revealCurrentStory {
    NSUInteger generation = self.storyLoadGeneration;
    if (![self isCurrentStoryLoad:generation] || !self.hasStory) return;
    self.webView.hidden = NO;
    [self.webView setNeedsDisplay];

    // Initialize content inset for edge-to-edge layout
    [self updateContentInsetForNavigationBarAlpha:self.appDelegate.storyPagesViewController.navigationBarFadeAlpha];

    // Adjust initial scroll position for hidden toolbar. After setting the
    // inset, the scroll view rests at -contentInset.top (full toolbar space).
    // If the toolbar is partially/fully hidden, scroll down to fill the gap.
    StoryPagesObjCViewController *pagesVC = self.appDelegate.storyPagesViewController;
    if (pagesVC.isCustomToolbarActive) {
        CGFloat toolbarOffset = pagesVC.toolbarScrollHandler.toolbarOffset;
        if (toolbarOffset > 0 && !self.restoredStoryScrollPosition && !self.hasScrolledAwayFromTop) {
            UIScrollView *sv = self.webView.scrollView;
            CGFloat topRest = -sv.contentInset.top;
            sv.contentOffset = CGPointMake(sv.contentOffset.x, topRest + toolbarOffset);
        }
    }

    [self notifyInlineHeightDidChange];
}

- (BOOL)isActiveInlineGridStory {
    return self == self.appDelegate.storyPagesViewController.currentPage &&
        !self.appDelegate.detailViewController.isPhoneOrCompact &&
        self.appDelegate.detailViewController.storyTitlesInGridView;
}

- (void)notifyInlineHeightDidChange {
    [self notifyInlineHeightDidChangeWithHeight:nil];
}

- (void)notifyInlineHeightDidChangeWithHeight:(NSNumber *)height {
    if (![self isActiveInlineGridStory]) return;
    NSMutableDictionary *userInfo = [NSMutableDictionary dictionary];
    if (self.activeStoryId.length > 0) {
        userInfo[@"story_hash"] = self.activeStoryId;
    }
    if (height != nil && isfinite(height.doubleValue) && height.doubleValue > 0) {
        userInfo[@"height"] = height;
    }
    // FeedDetailStoryView.swift listens for this notification to resize inline iPad stories without reloading the feed list.
    [[NSNotificationCenter defaultCenter] postNotificationName:@"StoryDetailInlineHeightDidChange"
                                                        object:self
                                                      userInfo:userInfo.count > 0 ? userInfo : nil];
}

- (void)receiveStoryHeightMessage:(WKScriptMessage *)message {
    if (message.webView != self.webView || !message.frameInfo.isMainFrame ||
        ![message.name isEqualToString:@"newsblurStoryHeight"] || !self.hasStory ||
        ![self isCurrentStoryLoad:self.storyLoadGeneration]) return;
    NSNumber *heightNumber = nil;
    if ([message.body isKindOfClass:NSDictionary.class]) {
        NSDictionary *payload = (NSDictionary *)message.body;
        NSString *loadId = [payload[@"loadId"] isKindOfClass:NSString.class] ? payload[@"loadId"] : nil;
        if (loadId.length > 0) {
            NSString *expectedLoadId = [NSString stringWithFormat:@"%lu", (unsigned long)self.storyLoadGeneration];
            if (![loadId isEqualToString:expectedLoadId]) return;
        }
        if ([payload[@"height"] isKindOfClass:NSNumber.class]) {
            heightNumber = payload[@"height"];
        }
    } else if ([message.body isKindOfClass:NSNumber.class]) {
        heightNumber = (NSNumber *)message.body;
    }
    if (!heightNumber || !isfinite(heightNumber.doubleValue) || heightNumber.doubleValue <= 0) return;
    [self notifyInlineHeightDidChangeWithHeight:heightNumber];
}

- (void)receiveDuoPaginationMessage:(WKScriptMessage *)message {
    if (!self.duoPagedMode || !self.duoPagedOwner ||
        message.webView != self.webView || !message.frameInfo.isMainFrame ||
        ![message.name isEqualToString:@"newsblurDuoPagination"]) return;
    if (![message.body isKindOfClass:NSDictionary.class]) return;
    NSDictionary *payload = (NSDictionary *)message.body;
    NSString *loadId = [payload[@"loadID"] isKindOfClass:NSString.class] ? payload[@"loadID"] : nil;
    if (loadId.length > 0) {
        NSString *expectedLoadId = [NSString stringWithFormat:@"%lu", (unsigned long)self.storyLoadGeneration];
        if (![loadId isEqualToString:expectedLoadId]) return;
    }
    NSInteger pageCount = [payload[@"pageCount"] isKindOfClass:NSNumber.class] ? [payload[@"pageCount"] integerValue] : 1;
    NSInteger wordCount = [payload[@"wordCount"] isKindOfClass:NSNumber.class] ? [payload[@"wordCount"] integerValue] : 0;
    if ([self isKindOfClass:StoryDetailViewController.class]) {
        [self.duoPagedOwner receivePaginationMessageFrom:(StoryDetailViewController *)self
                                               pageCount:MAX(1, pageCount)
                                               wordCount:MAX(0, wordCount)];
    }
}

- (void)receiveStoryReadyMessage:(WKScriptMessage *)message {
    if (message.webView != self.webView || !message.frameInfo.isMainFrame ||
        ![message.name isEqualToString:@"newsblurStoryReady"] ||
        ![message.body isKindOfClass:NSString.class] || !self.hasStory ||
        ![self isCurrentStoryLoad:self.storyLoadGeneration]) return;
    NSString *expectedLoadId = [NSString stringWithFormat:@"%lu", (unsigned long)self.storyLoadGeneration];
    if (![message.body isEqualToString:expectedLoadId]) return;
    [self webViewNotifyLoaded];
}

- (BOOL)isCurrentStoryImageLoad:(NSString *)loadID {
    return self.hasStory && [self isCurrentStoryLoad:self.storyLoadGeneration] &&
        [loadID isEqualToString:[NSString stringWithFormat:@"%lu", (unsigned long)self.storyLoadGeneration]];
}

- (void)webViewNotifyLoaded {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] notify page=%p hash=%@ gen=%lu ready=%lu has=%d current=%d", self, self.activeStoryId, (unsigned long)self.storyLoadGeneration, (unsigned long)self.readyStoryLoadGeneration, self.hasStory, [self isCurrentStoryLoad:self.storyLoadGeneration]);
    if (!self.hasStory || ![self isCurrentStoryLoad:self.storyLoadGeneration] ||
        self.readyStoryLoadGeneration == self.storyLoadGeneration) return;
    self.readyStoryLoadGeneration = self.storyLoadGeneration;
    // StoryDetailObjCViewController.m also sizes ready content before slow subresources trigger didFinishNavigation.
    self.lastWidthClassKey = nil;
    [self revealCurrentStory];
    [self changeWebViewWidth];
    [self notifyInlineHeightDidChange];
    [self scrollToLastPosition:YES];
    [self applyStoryHighlights];
    [self applyClassifierHighlights];
    if ([self isKindOfClass:StoryDetailViewController.class]) {
        // Listen/ListenStoryBridge.swift maps the story's paragraphs for follow-along when it's being read aloud.
        [(StoryDetailViewController *)self listenStoryDidLoad];
    }
    if (self.duoPagedMode && self.duoPagedPageSize.width > 0 && self.duoPagedPageSize.height > 0) {
        CGFloat gap = self.duoPagedColumnGap > 0 ? self.duoPagedColumnGap : 48.0;
        CGFloat offsetX = MAX(0.0, self.duoPagedColumnOffsetX);
        self.hasAppliedDuoPagedColumnOffset = YES;
        self.lastAppliedDuoPagedColumnOffsetX = offsetX;
        NSUInteger loadGen = self.storyLoadGeneration;
        __weak typeof(self) weakSelf = self;
        NSString *script = [NSString stringWithFormat:@"if (typeof newsblurSetDuoPageOffset === 'function') { newsblurSetDuoPageOffset(%.2f); } if (typeof newsblurApplyDuoPagination === 'function') { newsblurApplyDuoPagination(%.2f, %.2f, %.2f); }",
                            offsetX, self.duoPagedPageSize.width, self.duoPagedPageSize.height, gap];
        [self.webView evaluateJavaScript:script completionHandler:^(id _Nullable result, NSError * _Nullable error) {
            __strong typeof(weakSelf) strongSelf = weakSelf;
            if (!strongSelf || ![strongSelf isCurrentStoryLoad:loadGen]) return;
            [strongSelf applyDuoPagedColumnOffsetX:offsetX waitFrames:2 forceWait:YES completion:^{
                if (![strongSelf isCurrentStoryLoad:loadGen]) return;
                strongSelf.webView.alpha = 1.0;
            }];
        }];
    } else if (self.duoPagedMode) {
        self.webView.alpha = 1.0;
    }
    [self finishPreparingStoryPresentation];
}

- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX {
    [self applyDuoPagedColumnOffsetX:offsetX waitFrames:2 forceWait:NO completion:nil];
}

- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX completion:(void (^)(void))completion {
    [self applyDuoPagedColumnOffsetX:offsetX waitFrames:2 forceWait:NO completion:completion];
}

- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX waitFrames:(NSInteger)waitFrames completion:(void (^)(void))completion {
    [self applyDuoPagedColumnOffsetX:offsetX waitFrames:waitFrames forceWait:NO completion:completion];
}

- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX waitFrames:(NSInteger)waitFrames forceWait:(BOOL)forceWait completion:(void (^)(void))completion {
    CGFloat clamped = MAX(0.0, offsetX);
    BOOL alreadyApplied = self.hasAppliedDuoPagedColumnOffset &&
        fabs(self.lastAppliedDuoPagedColumnOffsetX - clamped) < 0.5 &&
        self.hasStory &&
        self.readyStoryLoadGeneration == self.storyLoadGeneration;
    self.duoPagedColumnOffsetX = clamped;
    if (!self.webView) {
        if (completion) completion();
        return;
    }
    if (self.webView.scrollView.contentOffset.x != 0 || self.webView.scrollView.contentOffset.y != 0) {
        [self.webView.scrollView setContentOffset:CGPointZero animated:NO];
    }
    if (alreadyApplied && !forceWait) {
        // StoryDetailObjCViewController.m skips redundant JS/rAF waits when a preloaded story is already
        // painted in place at the destination offset for instant edge-tap turns.
        if (completion) completion();
        return;
    }
    self.hasAppliedDuoPagedColumnOffset = YES;
    self.lastAppliedDuoPagedColumnOffsetX = clamped;
    if (completion) {
        NSInteger frames = MAX(0, MIN(2, waitFrames));
        NSMutableString *rafChain = [NSMutableString string];
        for (NSInteger i = 0; i < frames; i++) {
            [rafChain appendString:@" await new Promise(requestAnimationFrame);"];
        }
        // StoryDetailObjCViewController.m waits 1 frame when reparenting/shifting for turns, and 2 frames for cancelled-swipe unmasking.
        NSString *asyncScript = alreadyApplied
            ? [NSString stringWithFormat:@"%@ return true;", rafChain]
            : [NSString stringWithFormat:
                @"if (typeof newsblurSetDuoPageOffset === 'function') { newsblurSetDuoPageOffset(%.2f); }"
                @" else { document.documentElement.style.setProperty('--nb-page-offset-x', '-%.2fpx'); }"
                @"%@ return true;",
                clamped, clamped, rafChain];
        [self.webView callAsyncJavaScript:asyncScript
                                arguments:nil
                                  inFrame:nil
                           inContentWorld:WKContentWorld.pageWorld
                        completionHandler:^(id result, NSError *error) {
            completion();
        }];
    } else if (!alreadyApplied) {
        NSString *script = [NSString stringWithFormat:@"if (typeof newsblurSetDuoPageOffset === 'function') { newsblurSetDuoPageOffset(%.2f); } else { document.documentElement.style.setProperty('--nb-page-offset-x', '-%.2fpx'); }",
                            clamped, clamped];
        [self.webView evaluateJavaScript:script completionHandler:nil];
    }
}

- (BOOL)isPaintedForPresentationAtViewportSize:(CGSize)viewport {
    // StoryDetailObjCViewController.m checks that the article is already revealed at the exact target viewport without pending fade or scroll restoration.
    return self.hasStory &&
        !self.webView.hidden &&
        self.webView.alpha > 0.99 &&
        !self.fadesPreparedStory &&
        !self.awaitingStoryScrollRestoration &&
        self.readyStoryLoadGeneration == self.storyLoadGeneration &&
        fabs(self.webView.bounds.size.width - viewport.width) < 0.5 &&
        fabs(self.webView.bounds.size.height - viewport.height) < 0.5;
}

- (void)prepareCurrentStoryForPresentation {
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] current page=%p hash=%@ gen=%lu ready=%lu has=%d hidden=%d current=%d", self, self.activeStoryId, (unsigned long)self.storyLoadGeneration, (unsigned long)self.readyStoryLoadGeneration, self.hasStory, self.webView.hidden, [self isCurrentStoryLoad:self.storyLoadGeneration]);
    self.preparingStoryPresentation = YES;
    self.readyForPresentation = NO;
    self.presentationLayoutGeneration++;
    self.checkingPresentationLayout = NO;
    if (self.readyStoryLoadGeneration == self.storyLoadGeneration && self.hasStory) {
        [self revealCurrentStory];
        [self changeWebViewWidth];
        [self finishPreparingStoryPresentation];
    }
}

- (void)beginStoryPresentationFade {
    // StoryDetailObjCViewController.m keeps the complete HTML header and body invisible until their shared paint gate.
    self.fadesPreparedStory = YES;
    [self.webView.layer removeAllAnimations];
    self.webView.alpha = 0;
    self.webView.accessibilityElementsHidden = YES;
}

- (void)cancelStoryPresentationFade {
    if (!self.fadesPreparedStory) return;
    self.webView.hidden = YES;
    [self invalidateStoryLoad];
    [self cancelStoryPresentationFadePreservingStory];
}

- (void)cancelStoryPresentationFadePreservingStory {
    // StoryDetailObjCViewController.m cancels only the entrance animation for a page swipe; its pending document still becomes readable.
    self.fadesPreparedStory = NO;
    [self.webView.layer removeAllAnimations];
    self.webView.alpha = 1;
    self.webView.accessibilityElementsHidden = NO;
}

- (void)finishStoryPresentation {
    self.preparingStoryPresentation = NO;
    if (!self.fadesPreparedStory || !self.readyForPresentation) return;
    self.fadesPreparedStory = NO;
    self.webView.accessibilityElementsHidden = NO;
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] fadePreparedStory hash=%@ page=%p gen=%lu", self.activeStoryId, self, (unsigned long)self.storyLoadGeneration);
    // StoryDetailObjCViewController.m reveals only the finished document; native reader controls are already usable.
    WKWebView *revealingWebView = self.webView;
    if (!revealingWebView) return;
    NSUInteger generation = self.storyLoadGeneration;
    NSString *entrance = [NSString stringWithFormat:@"newsblurAnimateStoryEntrance(%@)", ReaderMotion.reduceMotion ? @"true" : @"false"];
    __weak typeof(self) weakSelf = self;
    [revealingWebView evaluateJavaScript:entrance completionHandler:^(id _Nullable result, NSError * _Nullable error) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf || strongSelf.webView != revealingWebView || ![strongSelf isCurrentStoryLoad:generation]) return;
        // StoryDetailObjCViewController.m starts the native alpha fade after WebKit schedules its entrance keyframes
        // so the article smoothly fades in once without blinking back to opacity 0 mid-fade.
        [UIView animateWithDuration:.18
                              delay:0 options:UIViewAnimationOptionBeginFromCurrentState | UIViewAnimationOptionAllowUserInteraction
                         animations:^{ strongSelf.webView.alpha = 1; } completion:nil];
    }];
}

- (void)updateReaderMotionPreference {
    // StoryDetailObjCViewController.m updates comments arriving after the preference changes without replaying the article.
    NSString *script = [NSString stringWithFormat:@"newsblurReduceMotion = %@", ReaderMotion.reduceMotion ? @"true" : @"false"];
    [self.webView evaluateJavaScript:script completionHandler:nil];
}

- (void)finishPreparingStoryPresentation {
    NSUInteger generation = self.storyLoadGeneration;
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] finish page=%p prepare=%d ready=%d checking=%d has=%d hidden=%d restoring=%d gen=%lu readygen=%lu current=%d", self, self.preparingStoryPresentation, self.readyForPresentation, self.checkingPresentationLayout, self.hasStory, self.webView.hidden, self.awaitingStoryScrollRestoration, (unsigned long)generation, (unsigned long)self.readyStoryLoadGeneration, [self isCurrentStoryLoad:generation]);
    if (!self.preparingStoryPresentation || self.readyForPresentation || self.checkingPresentationLayout ||
        !self.hasStory || self.webView.hidden || self.awaitingStoryScrollRestoration ||
        self.readyStoryLoadGeneration != generation || ![self isCurrentStoryLoad:generation]) return;

    [self.view layoutIfNeeded];
    [self.webView layoutIfNeeded];
    [self changeWebViewWidth];
    CGSize size = self.webView.bounds.size;
    UIEdgeInsets inset = self.webView.scrollView.adjustedContentInset;
    CGPoint offset = self.webView.scrollView.contentOffset;
    WKWebView *preparingWebView = self.webView;
    NSUInteger layoutGeneration = self.presentationLayoutGeneration;
    self.checkingPresentationLayout = YES;
    __weak typeof(self) weakSelf = self;
    // StoryDetailObjCViewController.m waits for rendering opportunities after the final native viewport and reading offset.
    [preparingWebView callAsyncJavaScript:@"await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); return document.querySelector('#NB-story') !== null;"
                               arguments:nil inFrame:nil inContentWorld:WKContentWorld.pageWorld
                       completionHandler:^(id result, NSError *error) {
        if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] layoutFinished page=%p gen=%lu current=%d layoutGen=%lu/%lu result=%@ error=%@", weakSelf, (unsigned long)generation, [weakSelf isCurrentStoryLoad:generation], (unsigned long)layoutGeneration, (unsigned long)weakSelf.presentationLayoutGeneration, result, error);
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf || strongSelf.webView != preparingWebView || ![strongSelf isCurrentStoryLoad:generation] ||
            layoutGeneration != strongSelf.presentationLayoutGeneration) return;
        strongSelf.checkingPresentationLayout = NO;
        if (!strongSelf.preparingStoryPresentation) return;
        if (error || ![result boolValue]) {
            [strongSelf.appDelegate.storyPagesViewController storyDetailCouldNotPrepareForPresentation:(StoryDetailViewController *)strongSelf];
            return;
        }
        if (!CGSizeEqualToSize(size, preparingWebView.bounds.size) ||
            !UIEdgeInsetsEqualToEdgeInsets(inset, preparingWebView.scrollView.adjustedContentInset) ||
            !CGPointEqualToPoint(offset, preparingWebView.scrollView.contentOffset)) {
            [strongSelf finishPreparingStoryPresentation];
            return;
        }
        strongSelf.readyForPresentation = YES;
        [strongSelf.appDelegate.storyPagesViewController storyDetailReadyForPresentation:(StoryDetailViewController *)strongSelf];
    }];
}

- (void)applyStoryHighlights {
    id rawHighlights = [self.activeStory objectForKey:@"highlights"];
    NSMutableArray<NSString *> *highlights = [NSMutableArray array];
    if ([rawHighlights isKindOfClass:[NSArray class]]) {
        for (id item in rawHighlights) {
            if ([item isKindOfClass:[NSString class]] && [(NSString *)item length] > 0) {
                [highlights addObject:item];
            }
        }
    }

    NSData *jsonData = [NSJSONSerialization dataWithJSONObject:highlights options:0 error:nil];
    if (!jsonData) return;
    NSString *jsonString = [[NSString alloc] initWithData:jsonData encoding:NSUTF8StringEncoding];
    NSString *js = [NSString stringWithFormat:@"applyStoryHighlights(%@)", jsonString];
    [self.webView evaluateJavaScript:js completionHandler:nil];
}

- (void)applyClassifierHighlights {
    NSString *feedId = [NSString stringWithFormat:@"%@", [self.activeStory objectForKey:@"story_feed_id"]];
    NSDictionary *feedClassifiers = [appDelegate.storiesCollection.activeClassifiers objectForKey:feedId];
    NSDictionary *texts = [feedClassifiers objectForKey:@"texts"];
    NSDictionary *textRegex = [feedClassifiers objectForKey:@"text_regex"];
    if (!texts && !textRegex) return;

    NSMutableDictionary *classifiers = [NSMutableDictionary dictionary];
    if (texts) [classifiers setObject:texts forKey:@"texts"];
    if (textRegex) [classifiers setObject:textRegex forKey:@"text_regex"];

    NSData *jsonData = [NSJSONSerialization dataWithJSONObject:classifiers options:0 error:nil];
    NSString *jsonString = [[NSString alloc] initWithData:jsonData encoding:NSUTF8StringEncoding];
    NSString *js = [NSString stringWithFormat:@"applyClassifierHighlights(%@)", jsonString];
    [self.webView evaluateJavaScript:js completionHandler:nil];
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView {
    if (webView != self.webView) return;
    if (ReaderPerformance.recordsUITestPresentation) NSLog(@"[ReaderPresentation] webProcessTerminated page=%p hash=%@ preparing=%d has=%d gen=%lu readygen=%lu", self, self.activeStoryId, self.preparingStoryPresentation, self.hasStory, (unsigned long)self.storyLoadGeneration, (unsigned long)self.readyStoryLoadGeneration);
    NSLog(@"Web content process did terminate: %@", webView);  // log
    
    self.preparedWebViewFonts = NO;
    self.failedWebViewFontPreparation = NO;
    [self clearWebView];
    [self drawStory];
}

- (void)checkTryFeedStory {
    // see if it's a tryfeed for animation
    if (!self.webView.hidden &&
        appDelegate.tryFeedCategory &&
        ([[self.activeStory objectForKey:@"id"] isEqualToString:appDelegate.tryFeedStoryId] ||
         [[self.activeStory objectForKey:@"story_hash"] isEqualToString:appDelegate.tryFeedStoryId])) {
        [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:YES];
        if (appDelegate.storyPagesViewController.view) {
            [ReaderToastCardView hideInView:appDelegate.storyPagesViewController.view animated:YES];
        }
        
        if ([appDelegate.tryFeedCategory isEqualToString:@"comment_like"] ||
            [appDelegate.tryFeedCategory isEqualToString:@"comment_reply"]) {
            NSString *currentUserId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
            NSString *jsFlashString = [[NSString alloc] initWithFormat:@"slideToComment('%@', true, true);", currentUserId];
            [self.webView evaluateJavaScript:jsFlashString completionHandler:nil];
        } else if ([appDelegate.tryFeedCategory isEqualToString:@"story_reshare"] ||
                   [appDelegate.tryFeedCategory isEqualToString:@"reply_reply"]) {
            NSString *blurblogUserId = [NSString stringWithFormat:@"%@", [self.activeStory objectForKey:@"social_user_id"]];
            NSString *jsFlashString = [[NSString alloc] initWithFormat:@"slideToComment('%@', true, true);", blurblogUserId];
            [self.webView evaluateJavaScript:jsFlashString completionHandler:nil];
        }
        appDelegate.tryFeedCategory = nil;
    }
}

- (void)setFontStyle:(NSString *)fontStyle {
    NSString *jsString;
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    [userPreferences setObject:fontStyle forKey:@"fontStyle"];
    [userPreferences synchronize];
    
    jsString = [NSString stringWithFormat:@
                "document.getElementById('NB-font-style').setAttribute('class', '%@')",
                fontStyle];
    
    [self.webView evaluateJavaScript:jsString completionHandler:nil];
    
    if (![fontStyle hasPrefix:@"NB-"]) {
        jsString = [NSString stringWithFormat:@
                    "document.getElementById('NB-font-style').setAttribute('style', 'font-family: %@;')",
                    fontStyle];
    } else {
        jsString = @"document.getElementById('NB-font-style').setAttribute('style', '')";
    }
    
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf notifyInlineHeightDidChange];
    }];
}

- (void)changeFontSize:(NSString *)fontSize {
    NSString *jsString = [[NSString alloc] initWithFormat:@"document.getElementById('NB-font-size').setAttribute('class', 'NB-%@')",
                          fontSize];
    
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf measureStoryHeaderHeight];
        [weakSelf notifyInlineHeightDidChange];
    }];
}

- (void)changeLineSpacing:(NSString *)lineSpacing {
    NSString *jsString = [[NSString alloc] initWithFormat:@"document.getElementById('NB-line-spacing').setAttribute('class', 'NB-line-spacing-%@')",
                          lineSpacing];
    
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf measureStoryHeaderHeight];
        [weakSelf notifyInlineHeightDidChange];
    }];
}

// StoryDetailObjCViewController.m applies an account language change to stories that are already open with the
// same attributes drawStory writes, without reloading them.
- (void)updateStoryDirection {
    BOOL rightToLeft = NBLocalization.isRightToLeft;
    NSString *jsString = [NSString stringWithFormat:@
                          "(function(rightToLeft, language) {"
                          "  var html = document.documentElement;"
                          "  if (rightToLeft) { html.setAttribute('dir', 'rtl'); html.setAttribute('lang', language); }"
                          "  else { html.removeAttribute('dir'); html.removeAttribute('lang'); }"
                          "  var content = document.querySelectorAll('#NB-story, .NB-story-title, .NB-cluster-detail-title-text, .NB-story-comment-content, .NB-story-comment-reply-content');"
                          "  for (var i = 0; i < content.length; i++) {"
                          "    if (rightToLeft) { content[i].setAttribute('dir', 'auto'); } else { content[i].removeAttribute('dir'); }"
                          "  }"
                          "})(%@, %@);",
                          rightToLeft ? @"true" : @"false",
                          [self javaScriptStringFromString:NBLocalization.resolvedLanguage]];
    [self.webView evaluateJavaScript:jsString completionHandler:nil];
}

- (void)updateStoryTheme {
    [self applyPaperBackgroundColor];

    NSBundle *bundle = [NSBundle mainBundle];
    NSString *themeSuffix = [ThemeManager themeManager].themeCSSSuffix;
    NSString *themeCSSPath = [bundle pathForResource:[NSString stringWithFormat:@"storyDetailView%@", themeSuffix] ofType:@"css"];
    NSString *themeCSS = themeCSSPath ? [NSString stringWithContentsOfFile:themeCSSPath encoding:NSUTF8StringEncoding error:nil] : @"";
    themeCSS = [self embedResourcesInCSS:themeCSS bundle:bundle];
    NSString *escapedThemeCSS = [self javaScriptStringFromString:themeCSS];

    NSString *jsString = [NSString stringWithFormat:@"var theme = document.getElementById('NB-theme-style'); if (theme) { theme.textContent = %@; }",
                escapedThemeCSS];
    [self.webView evaluateJavaScript:jsString completionHandler:nil];

    [self applyPaperBackgroundColor];
    [self updateFeedTitleGradientPosition];
    
    if ([ThemeManager themeManager].isDarkTheme) {
        self.webView.scrollView.indicatorStyle = UIScrollViewIndicatorStyleWhite;
    } else {
        self.webView.scrollView.indicatorStyle = UIScrollViewIndicatorStyleBlack;
    }
}

- (NSString *)javaScriptStringFromString:(NSString *)string {
    if (!string) {
        return @"\"\"";
    }

    NSData *data = [NSJSONSerialization dataWithJSONObject:@[string] options:0 error:nil];
    if (!data) {
        return @"\"\"";
    }

    NSString *json = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    if (json.length < 2) {
        return @"\"\"";
    }

    return [json substringWithRange:NSMakeRange(1, json.length - 2)];
}

- (BOOL)canHideNavigationBar {
    StoryPagesObjCViewController *pagesVC = appDelegate.storyPagesViewController;
    if (!pagesVC.useCustomToolbar && !pagesVC.allowFullscreen) {
        return NO;
    }

    return YES;
}

- (BOOL)isSinglePage {
    NSInteger webpageHeight = self.webView.scrollView.contentSize.height;
    NSInteger viewportHeight = self.view.frame.size.height;
    
    return webpageHeight - 200 <= viewportHeight;
}

#pragma mark -
#pragma mark Actions

- (void)toggleLikeComment:(BOOL)likeComment {
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Favoriting"]];
    NSString *urlString;
    if (likeComment) {
        urlString = [NSString stringWithFormat:@"%@/social/like_comment",
                               self.appDelegate.url];
    } else {
        urlString = [NSString stringWithFormat:@"%@/social/remove_like_comment",
                               self.appDelegate.url];
    }
    
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[self.activeStory objectForKey:@"id"] forKey:@"story_id"];
    [params setObject:[self.activeStory objectForKey:@"story_feed_id"] forKey:@"story_feed_id"];
    [params setObject:[appDelegate.activeComment objectForKey:@"user_id"] forKey:@"comment_user_id"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishLikeComment:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self requestFailed:error statusCode:httpResponse.statusCode];
    }];
}

- (void)finishLikeComment:(NSDictionary *)results {
    // add the comment into the activeStory dictionary
    NSDictionary *newStory = [DataUtilities updateComment:results for:appDelegate];

    // update the current story and the activeFeedStories
    appDelegate.activeStory = newStory;
    [self setActiveStoryAtIndex:-1];
    
    NSMutableArray *newActiveFeedStories = [[NSMutableArray alloc] init];
    
    for (int i = 0; i < appDelegate.storiesCollection.activeFeedStories.count; i++)  {
        NSDictionary *feedStory = [appDelegate.storiesCollection.activeFeedStories objectAtIndex:i];
        NSString *storyId = [NSString stringWithFormat:@"%@", [feedStory objectForKey:@"story_hash"]];
        NSString *currentStoryId = [NSString stringWithFormat:@"%@", [self.activeStory objectForKey:@"story_hash"]];
        if ([storyId isEqualToString: currentStoryId]){
            [newActiveFeedStories addObject:newStory];
        } else {
            [newActiveFeedStories addObject:[appDelegate.storiesCollection.activeFeedStories objectAtIndex:i]];
        }
    }
    
    appDelegate.storiesCollection.activeFeedStories = [NSArray arrayWithArray:newActiveFeedStories];
    
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
    if (appDelegate.storyPagesViewController.view) {
        [ReaderToastCardView hideInView:appDelegate.storyPagesViewController.view animated:NO];
    }
    [self refreshComments:@"like"];
} 


- (void)requestFailed:(NSError *)error statusCode:(NSInteger)statusCode {
    NSLog(@"Error in story detail: %@", error);
    
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
    if (appDelegate.storyPagesViewController.view) {
        [ReaderToastCardView hideInView:appDelegate.storyPagesViewController.view animated:NO];
    }

    [self informError:error statusCode:statusCode];
}

- (void)openShareDialog {
    NSString *currentUserId = [appDelegate.dictSocialProfile objectForKey:@"user_id"]
        ? [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]]
        : nil;
    appDelegate.activeComment = [StoryShareQuoteHelper currentUserShareCommentInStory:self.activeStory
                                                                               userId:currentUserId];
    BOOL isShared = [StoryShareQuoteHelper isStorySharedByCurrentUser:self.activeStory
                                                               userId:currentUserId];
    NSString *type = isShared ? @"edit-share" : @"share";
    [appDelegate showShareView:type
                     setUserId:nil
                   setUsername:nil
                    setReplyId:nil];
}

- (void)openShareDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height {
    CGRect frame = CGRectZero;
    if (!self.isPhoneOrCompact) {
        // only adjust for the bar if user is scrolling
        if (appDelegate.storiesCollection.isRiverView ||
            appDelegate.storiesCollection.isSocialView ||
            appDelegate.storiesCollection.isSavedView ||
            appDelegate.storiesCollection.isWidgetView ||
            appDelegate.storiesCollection.isReadView) {
            if (self.webView.scrollView.contentOffset.y == -20) {
                y = y + 20;
            }
        } else {
            if (self.webView.scrollView.contentOffset.y == -9) {
                y = y + 9;
            }
        }

        frame = CGRectMake(x, y, width, height);
    }

    NSString *currentUserId = [appDelegate.dictSocialProfile objectForKey:@"user_id"]
        ? [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]]
        : nil;
    appDelegate.activeComment = [StoryShareQuoteHelper currentUserShareCommentInStory:self.activeStory
                                                                               userId:currentUserId];
    BOOL isShared = [StoryShareQuoteHelper isStorySharedByCurrentUser:self.activeStory
                                                               userId:currentUserId];
    NSString *type = isShared ? @"edit-share" : @"share";
    [appDelegate showShareView:type
                     setUserId:nil
                   setUsername:nil
                    setReplyId:nil
                    sourceRect:[NSValue valueWithCGRect:frame]];
}

- (void)openTrainingDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height {
    CGRect frame = CGRectZero;
    if (!self.isPhoneOrCompact) {
        // only adjust for the bar if user is scrolling
        if (appDelegate.storiesCollection.isRiverView ||
            appDelegate.storiesCollection.isSocialView ||
            appDelegate.storiesCollection.isSavedView ||
            appDelegate.storiesCollection.isWidgetView ||
            appDelegate.storiesCollection.isReadView) {
            if (self.webView.scrollView.contentOffset.y == -20) {
                y = y + 20;
            }
        } else {
            if (self.webView.scrollView.contentOffset.y == -9) {
                y = y + 9;
            }
        }
        
        frame = CGRectMake(x, y, width, height);
    }
    //    NSLog(@"Open trainer: %@ (%d/%d/%d/%d)", NSStringFromCGRect(frame), x, y, width, height);
    [appDelegate openTrainStory:[NSValue valueWithCGRect:frame]];
}

- (void)openUserTagsDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height {
    CGRect frame = CGRectZero;
    // only adjust for the bar if user is scrolling
    if (appDelegate.storiesCollection.isRiverView ||
        appDelegate.storiesCollection.isSocialView ||
        appDelegate.storiesCollection.isSavedView ||
        appDelegate.storiesCollection.isReadView) {
        if (self.webView.scrollView.contentOffset.y == -20) {
            y = y + 20;
        }
    } else {
        if (self.webView.scrollView.contentOffset.y == -9) {
            y = y + 9;
        }
    }

    frame = CGRectMake(x, y, width, height);

    [appDelegate openUserTagsStory:[NSValue valueWithCGRect:frame]];
}

- (void)openAskAIDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height {
    CGRect frame = CGRectZero;
    if (!self.isPhoneOrCompact) {
        // only adjust for the bar if user is scrolling
        if (appDelegate.storiesCollection.isRiverView ||
            appDelegate.storiesCollection.isSocialView ||
            appDelegate.storiesCollection.isSavedView ||
            appDelegate.storiesCollection.isWidgetView ||
            appDelegate.storiesCollection.isReadView) {
            if (self.webView.scrollView.contentOffset.y == -20) {
                y = y + 20;
            }
        } else {
            if (self.webView.scrollView.contentOffset.y == -9) {
                y = y + 9;
            }
        }

        frame = CGRectMake(x, y, width, height);
    }
    [appDelegate openAskAIDialog:self.activeStory sourceRect:[NSValue valueWithCGRect:frame]];
}

- (BOOL)isTag:(NSString *)tagName equalTo:(NSString *)tagValue {
    return [tagName isKindOfClass:[NSString class]] && [tagName isEqualToString:tagValue];
}

- (void)showLinkContextMenu:(CGPoint)pt {
    [self.webView evaluateJavaScript:[NSString stringWithFormat:@"linkAt(%li, %li, 'href');", (long)pt.x,(long)pt.y] completionHandler:^(NSString *href, NSError *error) {
        [self.webView evaluateJavaScript:[NSString stringWithFormat:@"linkAt(%li, %li, 'innerText');", (long)pt.x,(long)pt.y] completionHandler:^(NSString *title, NSError *error) {
            NSURL *url = [NSURL URLWithString:href];
            
            if (!href || ![href length]) return;
            
            NSValue *ptValue = [NSValue valueWithCGPoint:pt];
            [self.appDelegate showSendTo:self.appDelegate.storyPagesViewController
                             sender:ptValue
                            withUrl:url
                         authorName:nil
                               text:nil
                              title:title
                          feedTitle:nil
                             images:nil];
        }];
    }];
}

- (CGPoint)pointForEvent:(NSNotification*)notification {
    if (!self.isCurrentVisibleStoryPage) return CGPointZero;
    if (!self.view.window) return CGPointZero;
    
    CGPoint pt;
    NSDictionary *coord = [notification object];
    pt.x = [[coord objectForKey:@"x"] floatValue];
    pt.y = [[coord objectForKey:@"y"] floatValue];
    
    // convert point from window to view coordinate system
    pt = [self.webView convertPoint:pt fromView:nil];
    
    return pt;
}

- (CGPoint)pointForGesture:(UIGestureRecognizer *)gestureRecognizer {
    if (!self.isCurrentVisibleStoryPage) return CGPointZero;
    if (!self.view.window) return CGPointZero;
    
    CGPoint pt = [gestureRecognizer locationInView:self.webView];
    
    return pt;
}

- (void)previewImage:(NSURL *)url {
    [self hideHUDAnimated:YES];
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Previewing..."]];
    
    AFHTTPSessionManager *manager = [AFHTTPSessionManager manager];
    [manager setResponseSerializer:[AFImageResponseSerializer serializer]];
    [manager GET:url.absoluteString parameters:nil progress:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        UIImage *image = responseObject;
        
        if (!self.isCurrentVisibleStoryPage) {
            [self hideHUDAnimated:YES];
            return;
        }
        
        PreviewViewController *previewViewController = [PreviewViewController new];
        
        if ([previewViewController saveImage:image withFilename:url.URLByDeletingPathExtension.lastPathComponent]) {
            [self hideHUDAnimated:YES];
            [self presentViewController:previewViewController animated:YES completion:nil];
        } else {
            [self hideHUDAnimated:YES];
            [self informError:@"Could not preview image"];
        }
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self hideHUDAnimated:YES];
        [self informError:@"Could not fetch image"];
    }];
}

- (UIView *)readerToastHostView {
    // StoryDetailObjCViewController.m hosts 6F toasts on StoryPagesObjCViewController.view so Auto Layout never dirties WKWebView.
    return self.appDelegate.storyPagesViewController.view ?: self.view;
}

- (CGFloat)readerToastBottomOffset {
    if (self.appDelegate.storyPagesViewController) {
        return [self.appDelegate.storyPagesViewController readerToastBottomOffset];
    }
    return [super readerToastBottomOffset];
}

- (UIColor *)readerToastAccentColor {
    id feedId = self.activeStory[@"story_feed_id"];
    if (!feedId) return nil;
    NSDictionary *feed = [appDelegate getFeed:[NSString stringWithFormat:@"%@", feedId]];
    return [StoryHeaderLayout siteUIColorForFeed:feed];
}

- (void)hideHUDAnimated:(BOOL)animated {
    [MBProgressHUD hideHUDForView:self.webView animated:animated];
    [MBProgressHUD hideHUDForView:self.appDelegate.storyPagesViewController.view animated:animated];
    [MBProgressHUD hideHUDForView:self.appDelegate.storyPagesViewController.currentPage.view animated:animated];
    if (self.appDelegate.storyPagesViewController.view) {
        [ReaderToastCardView hideInView:self.appDelegate.storyPagesViewController.view animated:animated];
    }
}

- (BOOL)canPerformAction:(SEL)action withSender:(id)sender {
    if ([self respondsToSelector:action]) {
        return  [super canPerformAction:action withSender:sender] && self.noStoryMessage.hidden;
    } else {
        return [super canPerformAction:action withSender:sender];
    }
}

# pragma mark -
# pragma mark Subscribing to blurblog

- (void)subscribeToBlurblog {
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Following" context:@"in progress"]];
    NSString *urlString = [NSString stringWithFormat:@"%@/social/follow",
                     self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[appDelegate.storiesCollection.activeFeed
                           objectForKey:@"user_id"] 
                   forKey:@"user_id"];

    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishSubscribeToBlurblog:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self requestFailed:error statusCode:httpResponse.statusCode];
    }];
}

- (void)finishSubscribeToBlurblog:(NSDictionary *)results {
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    // StoryDetailObjCViewController.m presents follow confirmation in the unified 6F Top Band-Strip card.
    UIView *host = [self readerToastHostView];
    if (host) {
        [ReaderToastCardView showInView:host
                                  title:[NBLocalization text:@"Followed"]
                               subtitle:nil
                                  style:ReaderToastStyleSuccess
                            accentColor:nil
                          cancelHandler:nil
                     showsDismissButton:NO
                       autoDismissAfter:1.4
                           bottomOffset:[self readerToastBottomOffset]];
    }
    appDelegate.storyPagesViewController.navigationItem.leftBarButtonItem = nil;
    [appDelegate reloadFeedsView:NO];
}

- (void)refreshComments:(NSString *)replyId {
    NSString *shareBarString = [self getShareBar];  
    
    NSString *commentString = [self getComments];  
    NSString *jsString = [[NSString alloc] initWithFormat:@
                          "document.getElementById('NB-comments-wrapper').innerHTML = '%@';"
                          "document.getElementById('NB-share-bar-wrapper').innerHTML = '%@';",
                          commentString, 
                          shareBarString];
    NSString *shareType = appDelegate.activeShareType;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError * _Nullable error) {
        [self.webView evaluateJavaScript:@"attachFastClick(); newsblurRefreshStoryMotion();" completionHandler:^(id result, NSError * _Nullable error) {
            // HACK to make the scroll event happen after the replace innerHTML event above happens.
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, .15 * NSEC_PER_SEC),
                           dispatch_get_main_queue(), ^{
                if (!replyId) {
                    NSString *currentUserId = [NSString stringWithFormat:@"%@",
                                               [self.appDelegate.dictSocialProfile objectForKey:@"user_id"]];
                    NSString *jsFlashString = [[NSString alloc]
                                               initWithFormat:@"slideToComment('%@', true);", currentUserId];
                    [self.webView evaluateJavaScript:jsFlashString completionHandler:^(id result, NSError * _Nullable error) {
                        [self flashCheckmarkHud:shareType];
                        [self refreshSideOptions];
                        [self notifyInlineHeightDidChange];
                    }];
                } else if ([replyId isEqualToString:@"like"]) {
                    [self notifyInlineHeightDidChange];
                } else {
                    NSString *jsFlashString = [[NSString alloc]
                                               initWithFormat:@"slideToComment('%@', true);", replyId];
                    [self.webView evaluateJavaScript:jsFlashString completionHandler:^(id result, NSError * _Nullable error) {
                        [self flashCheckmarkHud:shareType];
                        [self refreshSideOptions];
                        [self notifyInlineHeightDidChange];
                    }];
                }
            });
        }];
    }];
}

- (void)flashCheckmarkHud:(NSString *)messageType {
    [MBProgressHUD hideHUDForView:self.webView animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];

    NSString *title = nil;
    ReaderToastStyle toastStyle = ReaderToastStyleSuccess;

    if ([messageType isEqualToString:@"reply"]) {
        title = [NBLocalization text:@"Replied"];
        toastStyle = ReaderToastStyleSuccess;
    } else if ([messageType isEqualToString:@"edit-reply"]) {
        title = [NBLocalization text:@"Edited Reply"];
        toastStyle = ReaderToastStyleSuccess;
    } else if ([messageType isEqualToString:@"edit-share"]) {
        title = [NBLocalization text:@"Edited Comment"];
        toastStyle = ReaderToastStyleSuccess;
    } else if ([messageType isEqualToString:@"share"]) {
        title = [NBLocalization text:@"Shared"];
        toastStyle = ReaderToastStyleSuccess;
    } else if ([messageType isEqualToString:@"unshare"]) {
        title = [NBLocalization text:@"Unshared"];
        toastStyle = ReaderToastStyleInfo;
    } else if ([messageType isEqualToString:@"like-comment"]) {
        title = [NBLocalization text:@"Favorited"];
        toastStyle = ReaderToastStyleSaved;
    } else if ([messageType isEqualToString:@"unlike-comment"]) {
        title = [NBLocalization text:@"Unfavorited"];
        toastStyle = ReaderToastStyleInfo;
    } else if ([messageType isEqualToString:@"saved"]) {
        title = [NBLocalization text:@"Saved"];
        toastStyle = ReaderToastStyleSaved;
    } else if ([messageType isEqualToString:@"unsaved"]) {
        title = [NBLocalization text:@"No longer saved"];
        toastStyle = ReaderToastStyleInfo;
    } else if ([messageType isEqualToString:@"unread"]) {
        title = [NBLocalization text:@"Unread"];
        toastStyle = ReaderToastStyleInfo;
    } else if ([messageType isEqualToString:@"added"]) {
        title = [NBLocalization text:@"Added"];
        toastStyle = ReaderToastStyleSuccess;
    } else if ([messageType isEqualToString:@"copied"]) {
        title = [NBLocalization text:@"Copied"];
        toastStyle = ReaderToastStyleSuccess;
    } else {
        title = messageType ?: @"";
    }

    // StoryDetailObjCViewController.m presents action confirmations in the 6F Top Band-Strip card (ReaderToastCardView.swift).
    UIView *host = [self readerToastHostView];
    if (!host) return;
    [ReaderToastCardView showInView:host
                              title:title
                           subtitle:nil
                              style:toastStyle
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:1.35
                       bottomOffset:[self readerToastBottomOffset]];
}

#pragma mark -
#pragma mark Scrolling

- (void)scrolltoComment {
    NSString *currentUserId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
    NSString *jsFlashString = [[NSString alloc] initWithFormat:@"slideToComment('%@', true);", currentUserId];
    if ([self getComments].length) {
        [self.webView evaluateJavaScript:jsFlashString completionHandler:nil];
    }
}

- (void)tryScrollingDown:(BOOL)down {
    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    if (!self.hasStory || self.pageIndex < 0 || !webView || webView.loading ||
        (pages.currentPage && pages.currentPage != self)) return;

    UIScrollView *scrollView = webView.scrollView;
    CGPoint contentOffset = scrollView.contentOffset;
    UIEdgeInsets insets = scrollView.adjustedContentInset;
    CGFloat viewportHeight = scrollView.bounds.size.height - insets.top - insets.bottom;
    CGFloat contentHeight = scrollView.contentSize.height;
    if (!isfinite(viewportHeight) || viewportHeight <= 0 ||
        !isfinite(contentHeight) || contentHeight <= 0 || !isfinite(contentOffset.y)) return;

    CGFloat top = -insets.top;
    CGFloat bottom = MAX(top, contentHeight - scrollView.bounds.size.height + insets.bottom);
    // StoryDetailObjCViewController.m checks the starting position so the final screen remains readable before advancing.
    CGFloat boundaryTolerance = 0.5;
    if (down && contentOffset.y >= bottom - boundaryTolerance) {
        [pages doNextUnreadStory:nil];
        return;
    } else if (!down && contentOffset.y <= top + boundaryTolerance) {
        [pages changeToPreviousPage:nil];
        return;
    }

    id preference = [[NSUserDefaults standardUserDefaults] objectForKey:@"space_scroll_spacing"];
    double percentage = [preference respondsToSelector:@selector(doubleValue)] ? [preference doubleValue] : 40;
    if (!isfinite(percentage) || percentage < 10 || percentage > 100) percentage = 40;
    CGFloat scrollHeight = viewportHeight * percentage / 100.0;
    contentOffset.y = MIN(bottom, MAX(top, contentOffset.y + (down ? scrollHeight : -scrollHeight)));
    if (CGPointEqualToPoint(contentOffset, scrollView.contentOffset)) return;
    // StoryDetailObjCViewController.m treats keyboard paging as user activity, including while a saved-position query is pending.
    self.storyScrollActivityGeneration++;
    self.awaitingStoryScrollRestoration = NO;
    hasScrolled = YES;
    if (contentOffset.y > top) self.hasScrolledAwayFromTop = YES;
    [scrollView setContentOffset:contentOffset animated:YES];
    NSString *timelessHash = [self.activeStory objectForKey:@"story_hash"];
    if (timelessHash.length > 0 && [self.activeStory objectForKey:@"timeless"] != nil && [self isActiveVisibleStoryPage]) {
        CGFloat scrollable = MAX(1.0, bottom - top);
        CGFloat depth = (contentOffset.y - top) / scrollable;
        [[TimelessReadsStore shared] recordScrollDepth:depth forStoryHash:timelessHash];
    }
}

- (void)scrollPageDown:(id)sender {
    [self tryScrollingDown:YES];
}

- (void)scrollPageUp:(id)sender {
    [self tryScrollingDown:NO];
}

- (NSString *)textToHtml:(NSString*)htmlString {
    if (![htmlString isKindOfClass:NSString.class]) return @"";
    htmlString = [htmlString stringByReplacingOccurrencesOfString:@"\r\n" withString:@"\n"];
    htmlString = [htmlString stringByReplacingOccurrencesOfString:@"\r" withString:@""];
    htmlString = [htmlString stringByReplacingOccurrencesOfString:@"'"  withString:@"&#039;"];
    htmlString = [htmlString stringByReplacingOccurrencesOfString:@"\n"  withString:@"<br/>"];
    return htmlString;
}

- (void)changeWebViewWidth {
    if (self.duoPagedMode) {
        if (self.duoPagedPageSize.width > 0 && self.duoPagedPageSize.height > 0) {
            CGFloat gap = self.duoPagedColumnGap > 0 ? self.duoPagedColumnGap : 48.0;
            NSString *script = [NSString stringWithFormat:@"if (typeof newsblurApplyDuoPagination === 'function') { newsblurApplyDuoPagination(%.2f, %.2f, %.2f); }",
                                self.duoPagedPageSize.width, self.duoPagedPageSize.height, gap];
            [self.webView evaluateJavaScript:script completionHandler:nil];
        }
        return;
    }
    if ([appDelegate.storyPagesViewController hasHiddenReaderAncestor]) return;
    // Don't do this in the background, to avoid scrolling to the top unnecessarily
    if ([UIApplication sharedApplication].applicationState == UIApplicationStateBackground) {
        return;
    }
    
//    NSLog(@"changeWebViewWidth: %@ / %@ / %@", NSStringFromCGSize(self.view.bounds.size), NSStringFromCGSize(webView.scrollView.bounds.size), NSStringFromCGSize(webView.scrollView.contentSize));

    NSInteger contentWidth = [self storyContentWidth];
    NSString *contentWidthClass;
    NSString *baseWidthClass;

#if TARGET_OS_MACCATALYST
    // CATALYST: probably will want to add custom CSS for Macs.
    contentWidthClass = @"NB-mac NB-ipad-pro-12-wide";
#else
    UIInterfaceOrientation orientation = (self.view.window ?: self.webView.window).windowScene.interfaceOrientation;
    
    if (UIInterfaceOrientationIsLandscape(orientation) && !self.isPhoneOrCompact) {
        if (iPadPro12) {
            contentWidthClass = @"NB-ipad-wide NB-ipad-pro-12-wide";
        } else if (iPadPro10) {
            contentWidthClass = @"NB-ipad-wide NB-ipad-pro-10-wide";
        } else {
            contentWidthClass = @"NB-ipad-wide";
        }
    } else if (!UIInterfaceOrientationIsLandscape(orientation) && !self.isPhoneOrCompact) {
        if (iPadPro12) {
            contentWidthClass = @"NB-ipad-narrow NB-ipad-pro-12-narrow";
        } else if (iPadPro10) {
            contentWidthClass = @"NB-ipad-narrow NB-ipad-pro-10-narrow";
        } else {
            contentWidthClass = @"NB-ipad-narrow";
        }
    } else if (UIInterfaceOrientationIsLandscape(orientation) && self.isPhoneOrCompact) {
        contentWidthClass = @"NB-iphone-wide";
    } else {
        contentWidthClass = @"NB-iphone";
    }
#endif
    
    // StoryDetailObjCViewController.m includes toolbar placement in the width cache so folding also updates footer spacing.
    if (appDelegate.storyPagesViewController.usesVerticalReaderToolbar) {
        contentWidthClass = [contentWidthClass stringByAppendingString:@" NB-vertical-reader-toolbar"];
    }
    baseWidthClass = contentWidthClass;
    contentWidthClass = [NSString stringWithFormat:@"%@ NB-width-%ld",
                         contentWidthClass, (long)contentWidth];
    
    NSString *alternateViewClass = @"";
    if (!self.isPhoneOrCompact) {
        if (!appDelegate.detailViewController.storyTitlesOnLeft) {
            alternateViewClass = @"NB-titles-bottom";
        } else {
            alternateViewClass = @"NB-titles-left";
        }
    }
    
    NSString *riverClass = (appDelegate.storiesCollection.isRiverView ||
                            appDelegate.storiesCollection.isSocialView ||
                            appDelegate.storiesCollection.isSavedView ||
                            appDelegate.storiesCollection.isWidgetView ||
                            appDelegate.storiesCollection.isReadView) ?
                            @"NB-river" : @"NB-non-river";

    NSString *inlineBarClass = [self usesInlineSwiftUIFeedBar] ? @"NB-inline-sticky-bar" : @"";
    NSString *widthClassKey = [NSString stringWithFormat:@"%@|%@|%@|%@|%ld",
                               baseWidthClass,
                               alternateViewClass,
                               riverClass,
                               inlineBarClass,
                               (long)contentWidth];
    if ([widthClassKey isEqualToString:self.lastWidthClassKey]) {
        return;
    }
    self.lastWidthClassKey = widthClassKey;

    // StoryDetailObjCViewController.m refreshes lead image state whenever body layout classes are rewritten.
    NSString *jsString = [[NSString alloc] initWithFormat:
                          @"var w = %li;"
                          "if (document.body) { document.body.className = '%@ %@ %@ %@ %@ NB-width-' + w; }"
                          "if (typeof newsblurMarkLeadImage === 'function') { newsblurMarkLeadImage(); }"
                          "var viewport = document.getElementById('viewport');"
                          "if (viewport) { viewport.setAttribute('content', 'width=%li, initial-scale=1.0, minimum-scale=1.0, maximum-scale=1.0, user-scalable=no'); }",
                          (long)contentWidth,
                          baseWidthClass,
                          alternateViewClass,
                          riverClass,
                          [ReaderAppearance storyBodyClasses],
                          inlineBarClass,
                          (long)contentWidth];
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf measureStoryHeaderHeight];
        [weakSelf notifyInlineHeightDidChange];
    }];
}

- (void)refreshHeader {
    NSString *headerString = [[[self getHeader] stringByReplacingOccurrencesOfString:@"\'" withString:@"\\'"]
                              stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
    // storyDetailView.js newsblurMarkLeadImage ties the new header's lead image to the story's own copy of it.
    NSString *jsString = [NSString stringWithFormat:@"var el = document.getElementById('NB-header-container'); if (el) { el.innerHTML = '%@'; }"
                          " if (typeof newsblurMarkLeadImage === 'function') { newsblurMarkLeadImage(); }",
                          headerString];
    
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf refreshClusterStories];
        [weakSelf measureStoryHeaderHeight];
        [weakSelf notifyInlineHeightDidChange];
    }];
}

- (void)refreshClusterStories {
    NSString *clusterStoriesString = [[[self clusterStoriesHTML] stringByReplacingOccurrencesOfString:@"\'" withString:@"\\'"]
                                      stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
    NSString *jsString = [NSString stringWithFormat:@"var el = document.getElementById('NB-cluster-stories-container'); if (el) { el.innerHTML = '%@'; }",
                          clusterStoriesString];

    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        [weakSelf.webView evaluateJavaScript:@"if (typeof attachFastClick === 'function') { attachFastClick(); } newsblurRefreshStoryMotion();" completionHandler:^(id innerResult, NSError *innerError) {
            [weakSelf notifyInlineHeightDidChange];
        }];
        [weakSelf applyStoryHighlights];
        [weakSelf applyClassifierHighlights];
    }];
}

- (void)refreshSideOptions {
    NSString *sideOptionsString = [[[self getSideOptions] stringByReplacingOccurrencesOfString:@"\'" withString:@"\\'"]
                              stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
    NSString *jsString = [NSString stringWithFormat:@"var el = document.getElementById('NB-sideoptions-container'); if (el) { el.innerHTML = '%@'; }",
                          sideOptionsString];
    
    __weak typeof(self) weakSelf = self;
    [self.webView evaluateJavaScript:jsString completionHandler:^(id result, NSError *error) {
        NSString *postScript = weakSelf.duoPagedMode
            ? @"if (typeof attachFastClick === 'function') { attachFastClick(); } newsblurRefreshStoryMotion(); if (typeof newsblurScheduleDuoPaginationMeasure === 'function') { newsblurScheduleDuoPaginationMeasure(40); }"
            : @"if (typeof attachFastClick === 'function') { attachFastClick(); } newsblurRefreshStoryMotion();";
        [weakSelf.webView evaluateJavaScript:postScript completionHandler:^(id innerResult, NSError *innerError) {
            [weakSelf notifyInlineHeightDidChange];
        }];
    }];
}

#pragma mark -
#pragma mark Text view

- (void)showTextOrStoryView {
    if ([self.activeStory[@"is_daily_briefing_summary"] boolValue]) {
        if (self.inTextView) {
            [self showStoryView];
        }
        return;
    }

    NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                           [self.activeStory objectForKey:@"story_feed_id"]];
    if ([appDelegate isFeedInTextView:feedIdStr]) {
        if (!self.inTextView) {
            [self fetchTextView];
        }
    } else {
        if (self.inTextView) {
            [self showStoryView];
        }
    }
}

- (void)toggleTextView:(id)sender {
    if ([self.activeStory[@"is_daily_briefing_summary"] boolValue]) {
        [self showStoryView];
        return;
    }

    if (self.inTextView)
        [self showStoryView];
    else
        [self fetchTextView];
}

- (void)showStoryView {
    self.textFetchGeneration += 1;
    self.isFetchingText = NO;
    self.inTextView = NO;
    [MBProgressHUD hideHUDForView:self.webView animated:YES];
    if (self.isActiveVisibleStoryPage) {
        [self.appDelegate.storyPagesViewController hideNotifier];
    }
    [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
    [self drawStory];
}

- (void)cancelActiveTextFetch {
    // StoryDetailObjCViewController.m cancels an in-flight Text View or story-changes fetch and reverts to Story View.
    self.textFetchGeneration += 1;
    self.isFetchingText = NO;
    self.inTextView = NO;
    id feedId = self.activeStory[@"story_feed_id"];
    if (feedId) {
        NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
        if ([appDelegate isFeedInTextView:feedIdStr]) {
            [appDelegate toggleFeedTextView:feedIdStr];
        }
    }
    [self.appDelegate.storyPagesViewController hideNotifier];
    [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
    if (self.duoPagedMode) {
        [self.duoPagedOwner toggleTextViewForActiveStory];
    }
}

- (void)fetchTextView {
    if (!self.activeStoryId || !self.activeStory) return;
    if ([self.activeStory[@"is_daily_briefing_summary"] boolValue]) {
        [self showStoryView];
        return;
    }
    self.inTextView = YES;
    self.isFetchingText = YES;
//    NSLog(@"Fetching Text: %@", [self.activeStory objectForKey:@"story_title"]);
    if (self.isActiveVisibleStoryPage) {
        [self.appDelegate.storyPagesViewController showFetchingTextNotifier];
    }
    [self fetchTextViewShowingHiddenText:NO checkCache:YES];
}

// StoryDetailObjCViewController.m fetches the Text view's article text, with the text the reader's Hide Text
// patterns removed marked when showHiddenText is on (apps/rss_feeds/views.py original_text).
- (void)fetchTextViewShowingHiddenText:(BOOL)showHiddenText checkCache:(BOOL)checkCache {
    NSUInteger generation = ++self.textFetchGeneration;
    NSString *storyId = [self.activeStory objectForKey:@"id"];
    NSString *storyHash = [self.activeStory objectForKey:@"story_hash"];

    [appDelegate fetchTextForStory:storyHash inFeed:[self.activeStory objectForKey:@"story_feed_id"] checkCache:checkCache showHiddenText:showHiddenText withCallback:^(NSString *text, BOOL hasHiddenText) {
        if (generation != self.textFetchGeneration) {
            return;
        }
        if (text != nil) {
            if ([storyHash isEqualToString:self.activeStory[@"story_hash"]]) {
                StoryHiddenTextState *hiddenText = [self currentHiddenText];
                hiddenText.originalTextHasHiddenText = hasHiddenText;
                hiddenText.showsHiddenOriginalText = showHiddenText && hasHiddenText;
            }
            [self finishFetchText:text storyId:storyId];
        } else {
            [self failedFetchText];
        }
    }];
}

- (void)failedFetchText {
    self.isFetchingText = NO;
    [MBProgressHUD hideHUDForView:self.webView animated:YES];
    self.inTextView = NO;
    [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
    if (self.isActiveVisibleStoryPage) {
        UIView *host = [self readerToastHostView];
        if (host) {
            [ReaderToastCardView showInView:host
                                      title:@"Could not fetch text"
                                   subtitle:[ReaderToastCardView hostSubtitleForStory:self.activeStory suffix:nil]
                                      style:ReaderToastStyleError
                                accentColor:nil
                              cancelHandler:nil
                         showsDismissButton:YES
                           autoDismissAfter:3.2
                               bottomOffset:[self readerToastBottomOffset]];
        }
    }
}

- (void)finishFetchText:(NSString *)text storyId:(NSString *)storyId {
    self.isFetchingText = NO;
    if (![storyId isEqualToString:[self.activeStory objectForKey:@"id"]]) {
        if (self.isActiveVisibleStoryPage) {
            [self.appDelegate.storyPagesViewController hideNotifier];
        }
        [MBProgressHUD hideHUDForView:self.webView animated:YES];
        self.inTextView = NO;
        [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
        return;
    }
    
    NSMutableDictionary *newActiveStory = [self.activeStory mutableCopy];
    [newActiveStory setObject:text forKey:@"original_text"];
    if ([[self.activeStory objectForKey:@"story_hash"] isEqualToString:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
        appDelegate.activeStory = newActiveStory;
    }
    self.activeStory = newActiveStory;
    
    if (self.isActiveVisibleStoryPage) {
        [self.appDelegate.storyPagesViewController hideNotifier];
    }
    [MBProgressHUD hideHUDForView:self.webView animated:YES];
    
    self.inTextView = YES;
    
    [self drawStory];
    
//    NSLog(@"Fetched Text: %@", [self.activeStory objectForKey:@"story_title"]);
}

- (void)fetchStoryChanges {
    if (!self.activeStoryId || !self.activeStory) return;
    NSUInteger generation = ++self.textFetchGeneration;
    self.inTextView = YES;
    self.isFetchingText = YES;
//    NSLog(@"Fetching Changes: %@", [self.activeStory objectForKey:@"story_title"]);
    if (self.isActiveVisibleStoryPage) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (generation != self.textFetchGeneration) return;
            [self.appDelegate.storyPagesViewController showFetchingTextNotifier];
        });
    }
    
    NSString *urlString = [NSString stringWithFormat:@"%@/rss_feeds/story_changes",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[self.activeStory objectForKey:@"story_hash"] forKey:@"story_hash"];
    [params setObject:@"true" forKey:@"show_changes"];
    // StoryDetailObjCViewController.m keeps text the reader asked to see from their Hide Text patterns showing.
    [params setObject:[self currentHiddenText].showsHiddenText ? @"true" : @"false" forKey:@"show_hidden_text"];
    NSString *storyId = [self.activeStory objectForKey:@"id"];
    [appDelegate GET:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (generation != self.textFetchGeneration) return;
        [self finishFetchStoryChanges:responseObject storyId:storyId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (generation != self.textFetchGeneration) return;
        [self failedFetchStoryChanges:error];
    }];
}

- (void)failedFetchStoryChanges:(NSError *)error {
    self.isFetchingText = NO;
    [MBProgressHUD hideHUDForView:self.webView animated:YES];
    self.inTextView = NO;
    [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
    if (self.isActiveVisibleStoryPage) {
        UIView *host = [self readerToastHostView];
        if (host) {
            [ReaderToastCardView showInView:host
                                      title:@"Could not fetch changes"
                                   subtitle:[ReaderToastCardView hostSubtitleForStory:self.activeStory suffix:nil]
                                      style:ReaderToastStyleError
                                accentColor:nil
                              cancelHandler:nil
                         showsDismissButton:YES
                           autoDismissAfter:3.2
                               bottomOffset:[self readerToastBottomOffset]];
        }
    }
}

- (void)finishFetchStoryChanges:(NSDictionary *)results storyId:(NSString *)storyId {
    self.isFetchingText = NO;
    if ([results[@"failed"] boolValue]) {
        [self failedFetchText];
        return;
    }
    
    if (![storyId isEqualToString:self.activeStory[@"id"]]) {
        if (self.isActiveVisibleStoryPage) {
            [self.appDelegate.storyPagesViewController hideNotifier];
        }
        [MBProgressHUD hideHUDForView:self.webView animated:YES];
        self.inTextView = NO;
        [appDelegate.storyPagesViewController setTextButton:(StoryDetailViewController *)self];
        return;
    }
    
    NSMutableDictionary *newActiveStory = [self.activeStory mutableCopy];
    NSDictionary *resultsStory = results[@"story"];
    newActiveStory[@"story_changes"] = resultsStory[@"story_content"];
    if ([self.activeStory[@"story_hash"] isEqualToString:appDelegate.activeStory[@"story_hash"]]) {
        appDelegate.activeStory = newActiveStory;
    }
    self.activeStory = newActiveStory;
    
    if (self.isActiveVisibleStoryPage) {
        [self.appDelegate.storyPagesViewController hideNotifier];
    }
    [MBProgressHUD hideHUDForView:self.webView animated:YES];
    
    self.inTextView = YES;
    
    [self drawStory];
    
//    NSLog(@"Fetched Changes: %@", self.activeStory[@"story_title"]);
}

#pragma mark -
#pragma mark Hide Text

// StoryDetailObjCViewController.m's hidden text state always belongs to the story the page shows.
- (StoryHiddenTextState *)currentHiddenText {
    if (!self.hiddenText) {
        self.hiddenText = [[StoryHiddenTextState alloc] init];
    }
    [self.hiddenText prepareForStoryHash:self.activeStory[@"story_hash"]];
    return self.hiddenText;
}

// The page shows the Text view's article text, as drawStory: picks it: story changes replace it.
- (BOOL)displaysOriginalText {
    return self.inTextView && self.activeStory[@"original_text"] != nil && self.activeStory[@"story_changes"] == nil;
}

// "Show hidden text" beside the date, like the web's story header (media/js/newsblur/views/story_detail_view.js),
// for a story the reader's Hide Text patterns took text out of (apps/analyzer/hidden_text.py).
- (NSString *)hiddenTextToggleHTML {
    StoryHiddenTextState *hiddenText = [self currentHiddenText];
    BOOL hasHiddenText;
    BOOL showing;
    if ([self displaysOriginalText]) {
        hasHiddenText = hiddenText.originalTextHasHiddenText;
        showing = hiddenText.showsHiddenOriginalText;
    } else {
        hasHiddenText = [self.activeStory[@"has_hidden_text"] boolValue];
        showing = hiddenText.showsHiddenText;
    }
    if (!hasHiddenText) return @"";

    NSString *title = showing ? [NBLocalization text:@"Hide text again"] : [NBLocalization text:@"Show hidden text"];
    return [NSString stringWithFormat:@"<a href=\"http://ios.newsblur.com/togglehiddentext\" "
            "class=\"NB-story-toggle-hidden-text\" id=\"NB-story-toggle-hidden-text\">%@</a>"
            "<span class=\"NB-middot\">&middot;</span>", [title stringByEncodingHTMLEntities]];
}

// Shows the hidden text marked like a story deletion, or takes it out again. The Text view fetches its article
// text again; the Story view fetches the story through /rss_feeds/story_changes, with its changes if they show.
- (void)toggleHiddenText {
    if (!self.activeStoryId || !self.activeStory) return;
    StoryHiddenTextState *hiddenText = [self currentHiddenText];

    if ([self displaysOriginalText]) {
        [self fetchTextViewShowingHiddenText:!hiddenText.showsHiddenOriginalText checkCache:NO];
        return;
    }

    BOOL showHiddenText = !hiddenText.showsHiddenText;
    BOOL showChanges = self.activeStory[@"story_changes"] != nil;
    if (!showHiddenText && !showChanges) {
        hiddenText.showsHiddenText = NO;
        hiddenText.revealedContent = nil;
        [self drawStory];
        return;
    }
    [self fetchStoryShowingChanges:showChanges hiddenText:showHiddenText];
}

- (void)fetchStoryShowingChanges:(BOOL)showChanges hiddenText:(BOOL)showHiddenText {
    NSString *urlString = [NSString stringWithFormat:@"%@/rss_feeds/story_changes", self.appDelegate.url];
    NSString *storyHash = self.activeStory[@"story_hash"];
    NSDictionary *params = @{@"story_hash": storyHash,
                             @"show_changes": showChanges ? @"true" : @"false",
                             @"show_hidden_text": showHiddenText ? @"true" : @"false"};
    [appDelegate GET:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSString *content = responseObject[@"story"][@"story_content"];
        if (![storyHash isEqualToString:self.activeStory[@"story_hash"]] || ![content isKindOfClass:[NSString class]]) return;
        StoryHiddenTextState *hiddenText = [self currentHiddenText];
        hiddenText.showsHiddenText = showHiddenText;
        if (showChanges) {
            hiddenText.revealedContent = nil;
            NSMutableDictionary *newActiveStory = [self.activeStory mutableCopy];
            newActiveStory[@"story_changes"] = content;
            if ([storyHash isEqualToString:appDelegate.activeStory[@"story_hash"]]) {
                appDelegate.activeStory = newActiveStory;
            }
            self.activeStory = newActiveStory;
        } else {
            hiddenText.revealedContent = showHiddenText ? content : nil;
        }
        [self drawStory];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (self.isActiveVisibleStoryPage) {
            [self informError:[NBLocalization text:@"Couldn't reach NewsBlur. Check your connection and try again."]];
        }
    }];
}

// HiddenTextRefresher.swift calls this after a Hide Text save fetched this page's story again. Revealed text went
// through the old patterns, so it's dropped, and the Text view asks for its article text again.
- (void)reloadHiddenTextAfterTraining:(BOOL)contentChanged {
    [[self currentHiddenText] reset];
    if ([self displaysOriginalText]) {
        [self fetchTextViewShowingHiddenText:NO checkCache:NO];
        return;
    }
    if (contentChanged) {
        NSInteger index = [appDelegate.storiesCollection indexOfStoryId:self.activeStoryId];
        [self setActiveStoryAtIndex:index];
        [self drawStory];
    } else {
        [self refreshHeader];
    }
}

@end
