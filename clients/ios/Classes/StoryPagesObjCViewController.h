//
//  StoryPagesObjCViewController.h
//  NewsBlur
//
//  Created by Samuel Clay on 11/2/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"
#import "BaseViewController.h"
#import "THCircularProgressView.h"

@class StoryDetailViewController;
@class StoryTraverseBar;
@class StoryToolbar;
@class StoryToolbarScrollHandler;
@class DuoPagedReaderViewController;

@interface StoryPagesObjCViewController : BaseViewController
<UIScrollViewDelegate, UIPopoverControllerDelegate, UIPopoverPresentationControllerDelegate, UIGestureRecognizerDelegate> {
    THCircularProgressView *circularProgressView;
    UIButton *buttonPrevious;
    UIButton *buttonNext;
    UIButton *buttonText;
    UIBarButtonItem *markReadBarButton;
    UIActivityIndicatorView *loadingIndicator;
    UIBarButtonItem *buttonBack;
    UIView *traverseView;
    UIView *progressView;
    UIView *progressViewContainer;
    
    BOOL isDraggingScrollview;
    BOOL isAnimatedIntoPlace;
    BOOL inRotation;
    BOOL waitingForNextUnreadFromServer;
    UIInterfaceOrientation _orientation;
    CGFloat scrollPct;
}

@property (nonatomic) StoryDetailViewController *currentPage;
@property (nonatomic) StoryDetailViewController *nextPage;
@property (nonatomic) StoryDetailViewController *previousPage;
@property (nonatomic, strong) IBOutlet UIScrollView *scrollView;
@property (nonatomic, strong) IBOutlet UIPageControl *pageControl;
@property (weak, nonatomic) IBOutlet NSLayoutConstraint *scrollViewTopConstraint;

@property (weak, nonatomic) IBOutlet UIView *autoscrollView;
@property (weak, nonatomic) IBOutlet UIImageView *autoscrollBackgroundImageView;
@property (weak, nonatomic) IBOutlet UIButton *autoscrollDisableButton;
@property (weak, nonatomic) IBOutlet UIButton *autoscrollPauseResumeButton;
@property (weak, nonatomic) IBOutlet UIButton *autoscrollSlowerButton;
@property (weak, nonatomic) IBOutlet UIButton *autoscrollFasterButton;
@property (weak, nonatomic) IBOutlet NSLayoutConstraint *autoscrollBottomConstraint;

@property (nonatomic, strong) IBOutlet UIActivityIndicatorView *loadingIndicator;
@property (nonatomic) IBOutlet UIImageView *textStorySendBackgroundImageView;
@property (nonatomic) IBOutlet UIImageView *prevNextBackgroundImageView;
@property (nonatomic) IBOutlet THCircularProgressView *circularProgressView;
@property (nonatomic) IBOutlet UIButton *buttonPrevious;
@property (nonatomic) IBOutlet UIButton *buttonNext;
@property (nonatomic) IBOutlet UIButton *buttonText;
@property (nonatomic) IBOutlet UIButton *buttonSend;
@property (nonatomic) UIBarButtonItem *buttonBack;
@property (nonatomic) IBOutlet UIBarButtonItem *buttonAction;
@property (nonatomic) IBOutlet UIView *bottomSize;
@property (nonatomic) IBOutlet NSLayoutConstraint *bottomSizeHeightConstraint;
@property (nonatomic) IBOutlet UIView *traverseView;
@property (nonatomic) IBOutlet UIView *progressView;
@property (nonatomic) IBOutlet UIView *progressViewContainer;
@property (nonatomic) IBOutlet UIBarButtonItem *fontSettingsButton;
@property (nonatomic) IBOutlet UIBarButtonItem *originalStoryButton;
@property (nonatomic, strong) IBOutlet UIBarButtonItem *subscribeButton;
@property (nonatomic) IBOutlet NSLayoutConstraint *traverseBottomConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *scrollBottomConstraint;
@property (nonatomic) IBOutlet UIView *statusBarBackgroundView;
@property (nonatomic) BOOL autoscrollAvailable;
@property (nonatomic) BOOL autoscrollActive;
@property (nonatomic) NSTimeInterval autoscrollSpeed;
@property (readwrite) BOOL traversePinned;
@property (readwrite) BOOL traverseFloating;
@property (nonatomic, readonly) CGFloat traverseBottomGap;
@property (nonatomic, strong) StoryTraverseBar *traverseBar;
@property (readwrite) CGFloat inTouchMove;
@property (assign) BOOL isDraggingScrollview;
@property (assign) BOOL isAnimatedIntoPlace;
@property (assign) BOOL waitingForNextUnreadFromServer;
@property (nonatomic) MBProgressHUD *storyHUD;
@property (nonatomic) NSInteger scrollingToPage;
@property (nonatomic, readonly) BOOL shouldHideStatusBar;
@property (nonatomic, readonly) BOOL isNavigationBarHidden;
@property (nonatomic, readonly) CGFloat navigationBarFadeAlpha;
@property (nonatomic, readonly) BOOL allowFullscreen;
@property (nonatomic, readonly) BOOL alwaysShowsStoryNavigation;
@property (nonatomic, readonly) BOOL useCustomToolbar;
@property (nonatomic, readonly) BOOL usesVerticalReaderToolbar;
@property (nonatomic, readonly) UIBarButtonItem *settingsPresentationBarButton;
@property (nonatomic, readonly, nullable) NSDictionary *activeStoryForActions;
@property (nonatomic, readonly) BOOL retainsDuoSourceArticle;
@property (nonatomic) BOOL forceNavigationBarShown;
@property (nonatomic) BOOL currentlyTogglingNavigationBar;
@property (nonatomic, readonly) BOOL isHorizontal;
@property (nonatomic, strong) UIPanGestureRecognizer *fullScreenPopGesture;
@property (nonatomic) BOOL temporarilyMarkedUnread;
@property (nonatomic) BOOL needsNextPreviousButtonsUpdate;
@property (nonatomic) CGFloat navBarFadeAccumulator;
@property (nonatomic) CGFloat traverseFadeAccumulator;
@property (nonatomic) CGFloat traverseUpwardAccumulator;
@property (nonatomic, strong) StoryToolbar *storyToolbar;
@property (nonatomic, strong) StoryToolbarScrollHandler *toolbarScrollHandler;
@property (nonatomic, strong) DuoPagedReaderViewController *duoPagedReaderViewController;
@property (nonatomic, readonly) BOOL isInlineGridStoryPager;
@property (nonatomic, readonly) BOOL isDuoPagedReaderActive;
@property (nonatomic, readonly) BOOL isPagedChromeImmersive;
@property (nonatomic, readonly) BOOL prefersDuoStatusBarHidden;
@property (nonatomic, readonly) NSInteger candidatePagedLayoutModeRaw;
@property (nonatomic, readonly) NSInteger activePagedLayoutModeRaw;

- (void)updateDuoPagedReaderMode;
- (void)applyDuoPagedHUDVisible:(BOOL)visible animated:(BOOL)animated;
- (void)updateDuoStatusBarAppearanceAnimated:(BOOL)animated;
- (void)changedDuoPagedMode;

- (void)resizeScrollView;
- (BOOL)hasHiddenReaderAncestor;
- (void)applyNewIndex:(NSInteger)newIndex pageController:(StoryDetailViewController *)pageController;
- (void)applyNewIndex:(NSInteger)newIndex pageController:(StoryDetailViewController *)pageController supressRedraw:(BOOL)suppressRedraw;
- (void)layoutForInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation;
- (void)updateStatusBarState;
- (void)setNavigationBarHidden:(BOOL)hide;
- (void)setNavigationBarHidden:(BOOL)hide alsoTraverse:(BOOL)alsoTraverse;
- (void)setNavigationBarFadeAlpha:(CGFloat)alpha;
- (void)setToolbarOffset:(CGFloat)offset;
- (BOOL)isCustomToolbarActive;
- (CGFloat)topInsetForNavigationBarAlpha:(CGFloat)alpha;
- (void)updateUITestTraverseFadeProbe;
- (void)flushPendingNextPreviousButtonsIfNeeded;

//- (void)transitionFromFeedDetail;
- (void)resetPages;
- (void)hidePages;
- (void)refreshPages;
- (void)reorientPages;
- (void)preserveCurrentPageAtLocation:(NSInteger)location;
- (void)relayoutPagesKeepingCurrentPageAtLocation:(NSInteger)location;
- (void)refreshHeaders;
- (void)setStoryFromScroll;
- (void)setStoryFromScroll:(BOOL)force;
- (void)advanceToNextUnread;
- (void)updatePageWithActiveStory:(NSInteger)location updateFeedDetail:(BOOL)updateFeedDetail;
- (void)animateIntoPlace:(BOOL)animated;
- (BOOL)shouldOpenReaderImmediately;
- (void)preparePageForPresentation:(NSInteger)pageIndex completion:(void (^)(NSInteger location))completion;
- (void)preparePageForPresentation:(NSInteger)pageIndex animated:(BOOL)animated completion:(void (^)(NSInteger location))completion;
- (void)preparePageForPresentation:(NSInteger)pageIndex animated:(BOOL)animated openReaderImmediately:(BOOL)openImmediately completion:(void (^)(NSInteger location))completion;
- (void)cancelPendingStoryPresentation;
- (void)storyDetailReadyForPresentation:(StoryDetailViewController *)page;
- (void)storyDetailCouldNotPrepareForPresentation:(StoryDetailViewController *)page;
- (BOOL)deferStoryRedrawDuringSelection:(StoryDetailViewController *)page;
- (void)changePage:(NSInteger)pageIndex;
- (void)changePage:(NSInteger)pageIndex animated:(BOOL)animated;

- (void)setNextPreviousButtons;
- (void)setTextButton;
- (void)setTextButton:(StoryDetailViewController *)storyViewController;
- (void)updateStoryTitleNavigationButtons;
- (void)subscribeToBlurblog;

- (IBAction)toggleFontSize:(id)sender;
- (IBAction)openStoryStyle:(id)sender;
- (IBAction)openStoryActions:(id)sender;
- (void)openStoryStyleFromActionsMenu;
- (void)setFontStyle:(NSString *)fontStyle;
- (void)changeFontSize:(NSString *)fontSize;
- (void)changeLineSpacing:(NSString *)lineSpacing;
- (void)applyReaderAppearance;
- (void)changedFullscreen;
- (void)changedAutoscroll;
- (void)changedAlwaysShowStoryNavigation;
- (void)changedScrollOrientation;
- (void)updateStoriesTheme;
- (void)updateStoriesDirection;
- (void)updateReaderDirection;
- (void)showShareHUD:(NSString *)msg;
- (void)showFetchingTextNotifier;
- (void)showFetchingTextNotifierWithTitle:(NSString *)title
                                 subtitle:(NSString *)subtitle
                              accentColor:(UIColor *)accentColor
                            cancelHandler:(void (^)(void))cancelHandler;
- (void)hideNotifier;

- (IBAction)showOriginalSubview:(id)sender;

- (void)flashCheckmarkHud:(NSString *)messageType;

- (void)tappedStory;
- (void)showAutoscrollBriefly:(BOOL)briefly;
- (void)hideAutoscrollAfterDelay;
- (void)hideAutoscrollImmediately;

- (IBAction)autoscrollDisable:(UIButton *)sender;
- (IBAction)autoscrollPauseResume:(UIButton *)sender;
- (IBAction)autoscrollSlower:(UIButton *)sender;
- (IBAction)autoscrollFaster:(UIButton *)sender;

- (IBAction)openSendToDialog:(id)sender;
- (void)openShareDialog;
- (void)openStoryTrainerFromKeyboard:(id)sender;
- (IBAction)doNextUnreadStory:(id)sender;
- (IBAction)doPreviousStory:(id)sender;
- (void)changeToNextPage:(id)sender;
- (void)changeToPreviousPage:(id)sender;
- (IBAction)tapProgressBar:(id)sender;
- (IBAction)toggleTextView:(id)sender;

- (IBAction)toggleStorySaved:(id)sender;
- (IBAction)toggleStoryUnread:(id)sender;

- (void)finishMarkAsSaved:(NSDictionary *)params;
- (BOOL)failedMarkAsSaved:(NSDictionary *)params;
- (void)finishMarkAsUnsaved:(NSDictionary *)params;
- (BOOL)failedMarkAsUnsaved:(NSDictionary *)params;
- (BOOL)failedMarkAsUnread:(NSDictionary *)params;
- (void)prepareVerticalReaderToolbarForNavigationPush;

@end
