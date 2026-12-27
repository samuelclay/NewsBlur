//
//  StoryDetailObjCViewController.h
//  NewsBlur
//
//  Created by Samuel Clay on 6/24/10.
//  Copyright 2010 __MyCompanyName__. All rights reserved.
//

#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>
#import "BaseViewController.h"
@import WebKit;

@class DuoPagedReaderViewController;

@interface StoryDetailObjCViewController : BaseViewController
<UIScrollViewDelegate, UIGestureRecognizerDelegate,
UIActionSheetDelegate, WKNavigationDelegate> {
    NSString *activeStoryId;
    NSMutableDictionary *activeStory;
    UIView *innerView;
    WKWebView *webView;
    NSInteger pageIndex;
    BOOL pullingScrollview;
    BOOL inTextView;
    BOOL inDoubleTap;
    BOOL hasScrolled;
    CGSize preRotateSize;
    CGFloat scrollPct;
    
    UIInterfaceOrientation _orientation;
}

@property (nonatomic) NSString *activeStoryId;
@property (nonatomic, readwrite) NSMutableDictionary *activeStory;
@property (nonatomic) IBOutlet UIView *innerView;
@property (nonatomic) IBOutlet WKWebView *webView;
@property (nonatomic) IBOutlet UIView *feedTitleGradient;
@property (nonatomic) IBOutlet UIView *noStoryMessage;
@property (nonatomic) IBOutlet UIActivityIndicatorView *activityIndicator;

@property (nonatomic, assign) BOOL pullingScrollview;
@property (nonatomic, assign) BOOL inTextView;
@property (nonatomic, assign) NSUInteger textFetchGeneration;
@property (nonatomic, assign) BOOL isRecentlyUnread;
@property (nonatomic, assign) BOOL duoPagedMode;
@property (nonatomic, assign) NSInteger duoPagedPagesPerSpread;
@property (nonatomic, assign) CGSize duoPagedPageSize;
@property (nonatomic, assign) CGFloat duoPagedColumnGap;
@property (nonatomic, assign) CGFloat duoPagedColumnOffsetX;
@property (nonatomic, weak) DuoPagedReaderViewController *duoPagedOwner;
@property (nonatomic, strong, readonly) UITapGestureRecognizer *storyTapGesture;
@property (nonatomic, strong, readonly) UITapGestureRecognizer *storyDoubleTapGesture;
@property (nonatomic, readonly) BOOL isCurrentVisibleStoryPage;
@property (nonatomic, readonly) BOOL isActiveVisibleStoryPage;
@property (nonatomic, assign) BOOL isFetchingText;
@property (nonatomic, readonly) CGFloat currentScrollFraction;
@property (nonatomic) BOOL hasStory;
@property (nonatomic, readonly) BOOL readyForPresentation;
- (BOOL)isPaintedForPresentationAtViewportSize:(CGSize)viewport;
- (void)prepareCurrentStoryForPresentation;
- (void)finishStoryPresentation;
- (void)beginStoryPresentationFade;
- (void)cancelStoryPresentationFade;
- (void)cancelStoryPresentationFadePreservingStory;
- (void)receiveStoryReadyMessage:(WKScriptMessage *)message;
- (void)receiveStoryHeightMessage:(WKScriptMessage *)message;
- (void)receiveDuoPaginationMessage:(WKScriptMessage *)message;
- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX;
- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX completion:(void (^ _Nullable)(void))completion;
- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX waitFrames:(NSInteger)waitFrames completion:(void (^ _Nullable)(void))completion;
- (void)applyDuoPagedColumnOffsetX:(CGFloat)offsetX waitFrames:(NSInteger)waitFrames forceWait:(BOOL)forceWait completion:(void (^ _Nullable)(void))completion;
- (void)configureDuoPagedTapGesture;
- (void)restoreScrollFraction:(CGFloat)fraction;
- (void)recordTimelessScrollDepth;
- (void)notifyInlineHeightDidChange;
- (BOOL)isCurrentStoryImageLoad:(NSString *)loadID;
- (BOOL)canOpenStoryImageForAccessibility:(BOOL)accessibility NS_SWIFT_NAME(canOpenStoryImage(accessibility:));
@property (nonatomic) BOOL lastDragDirectionDown;
@property (nonatomic,  readonly) BOOL isSinglePage;

@property NSInteger pageIndex;
@property (nonatomic) MBProgressHUD *storyHUD;

- (void)initStory;
- (void)hideNoStoryMessage;
- (void)drawStory;
- (void)drawStory:(BOOL)force withOrientation:(UIInterfaceOrientation)orientation;
- (void)updateStoryTheme;
- (void)updateStoryDirection;
@property (nonatomic, readonly) CGFloat measuredHeaderHeight;

- (void)drawFeedGradient;
- (void)updateFeedTitleGradientPosition;
- (void)measureStoryHeaderHeight;
- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha;
- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha maintainVisualPosition:(BOOL)maintainVisualPosition;
- (void)updateContentInsetForNavigationBarAlpha:(CGFloat)alpha maintainVisualPosition:(BOOL)maintainVisualPosition force:(BOOL)force;
- (void)showStory;
- (void)clearStory;
- (void)hideStory;

- (void)toggleLikeComment:(BOOL)likeComment;
- (void)flashCheckmarkHud:(NSString *)messageType;
- (void)scrolltoComment;
- (void)tryScrollingDown:(BOOL)down;
- (void)scrollPageDown:(id)sender;
- (void)scrollPageUp:(id)sender;
- (void)realignScroll;
- (void)changeWebViewWidth;
- (void)showUserProfile:(NSString *)userId xCoordinate:(int)x yCoordinate:(int)y width:(int)width height:(int)height;
- (void)checkTryFeedStory;
- (void)setFontStyle:(NSString *)fontStyle;
- (void)changeFontSize:(NSString *)fontSize;
- (void)changeLineSpacing:(NSString *)lineSpacing;
- (void)refreshComments:(NSString *)replyId;

- (void)openShareDialog;
- (void)openTrainingDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height;
- (void)openUserTagsDialog:(int)x yCoordinate:(int)y width:(int)width height:(int)height;
- (void)subscribeToBlurblog;
- (void)setActiveStoryAtIndex:(NSInteger)activeStoryIndex;
- (NSString *)getHeader;
- (NSString *)getShareBar;
- (NSString *)getComments;
- (NSString *)getComment:(NSDictionary *)commentDict;
- (NSString *)getReplies:(NSArray *)replies forUserId:(NSString *)commentUserId;
- (NSString *)getAvatars:(NSString *)key;
- (void)refreshHeader;
- (void)refreshSideOptions;
- (BOOL)showsManualReadButton;

- (CGPoint)pointForGesture:(UIGestureRecognizer *)gestureRecognizer;

- (void)showTextOrStoryView;
- (void)showStoryView;
- (void)fetchTextView;
- (void)cancelActiveTextFetch;
- (void)applyStoryHighlights;
- (void)reloadHiddenTextAfterTraining:(BOOL)contentChanged NS_SWIFT_NAME(reloadHiddenText(contentChanged:));

@end
