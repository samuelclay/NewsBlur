//
//  FeedDetailObjCViewController.h
//  NewsBlur
//
//  Created by Samuel Clay on 6/20/10.
//  Copyright 2010 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"
#import "BaseViewController.h"
#import "Utilities.h"
#import "MCSwipeTableViewCell.h"
#import "FeedDetailTableCell.h"

@class MCSwipeTableViewCell;
@class StoryTitlesHeaderBar;
@class StoryFirstPageLoad;

@interface FeedDetailObjCViewController : BaseViewController
<UITableViewDelegate, UITableViewDataSource,
 UIPopoverControllerDelegate,
 MCSwipeTableViewCellDelegate,
 UIGestureRecognizerDelegate, UITextFieldDelegate,
 UITableViewDragDelegate> {
    BOOL pageFetching;
    BOOL pageFinished;
    BOOL finishedAnimatingIn;
    BOOL isOnline;
    BOOL isShowingFetching;
    BOOL inDoubleTap;
    BOOL invalidateFontCache;
     
    UITableView * storyTitlesTable;
    UIBarButtonItem * feedMarkReadButton;
    Class popoverClass;
}

@property (nonatomic, strong) IBOutlet UITableView *storyTitlesTable;
@property (nonatomic) IBOutlet UIBarButtonItem * feedMarkReadButton;
@property (nonatomic) IBOutlet UIBarButtonItem * feedsBarButton;
@property (nonatomic) IBOutlet UIBarButtonItem * settingsBarButton;
@property (nonatomic, strong, readonly) UIBarButtonItem *sidebarBarButton;
@property (nonatomic) IBOutlet UIBarButtonItem * titleImageBarButton;
@property (nonatomic, retain) StoriesCollection *storiesCollection;
#if !TARGET_OS_MACCATALYST
@property (nonatomic) UIRefreshControl *refreshControl;
#endif
@property (nonatomic) UITextField *searchField;
@property (nonatomic) IBOutlet UIView *messageView;
@property (nonatomic) IBOutlet UILabel *messageLabel;
@property (nonatomic, strong) id standardInteractivePopGestureDelegate;

- (void)updateStoryTitleSwipePreference;
- (void)updateDuoFullscreenSidebarGestures;
//@property (nonatomic, readonly) NSIndexPath *selectedIndexPath;
@property (nonatomic) CGFloat storyHeight;
@property (nonatomic) NSIndexPath *swipingIndexPath;
@property (nonatomic, strong) NSString *swipingStoryHash;

@property (nonatomic, strong) UIView *tryFeedBannerView;
@property (nonatomic, strong) UIView *fetchingBannerView;
@property (nonatomic, strong) StoryTitlesHeaderBar *storyTitlesHeaderBar;

@property (nonatomic, readonly) BOOL canPullToRefresh;
@property (nonatomic, readonly) BOOL isMarkReadOnScroll;
@property (nonatomic, readonly) BOOL isMarkReadOnScrollOrSelection;
@property (nonatomic, readonly) NSTimeInterval markReadAfterInterval;
@property (nonatomic, readonly) BOOL isMarkReadManually;
@property (nonatomic, readonly) BOOL isLegacyTable;

- (BOOL)canPullToNextUnreadList;

@property (nonatomic, readwrite) BOOL pageFetching;
@property (nonatomic, readwrite) BOOL pageFinished;
// FeedDetailObjCViewController.h: set while a list in relevance order moves itself to a new story placed in its group
// (NewStoriesPill.swift); the stories it passes are not marked read on scroll.
@property (nonatomic) BOOL holdsScrollMarkRead;
@property (nonatomic, readwrite) BOOL dashboardAwaitingFinish;
@property (nonatomic, readwrite) BOOL finishedAnimatingIn;
@property (nonatomic, readwrite) BOOL isOnline;
@property (nonatomic, readwrite) BOOL isShowingFetching;
@property (nonatomic) FeedDetailTextSize textSize;
@property (nonatomic, readwrite) BOOL showImagePreview;
@property (nonatomic, readwrite) BOOL invalidateFontCache;
@property (nonatomic, readwrite) BOOL cameFromFeedsList;
@property (nonatomic, readwrite) NSUInteger fetchRequestId;
@property (nonatomic, readwrite) NSInteger dashboardIndex;
@property (nonatomic, readwrite) BOOL dashboardSingleMode;
@property (nonatomic, strong, readonly) UIPanGestureRecognizer *feedListSwipeGesture;
@property (nonatomic, strong, readonly) UIPanGestureRecognizer *fullScreenPopGesture;

//- (void)changedStoryHeight:(CGFloat)storyHeight;
- (void)loadingFeed;
- (void)changedLayout;
- (void)reload;
- (void)reloadImmediately;
- (void)reloadTable;
- (void)reloadIndexPath:(NSIndexPath *)indexPath withRowAnimation:(UITableViewRowAnimation)rowAnimation;
- (void)reloadWithSizing;
- (void)doneDashboardChooseSite:(NSString *)riverId;
- (void)resetFeedDetail;
- (StoryFirstPageLoad *)prepareCachedFirstPage;
- (void)beginExplicitFeedSelection;
- (BOOL)isCurrentFirstPageLoad:(StoryFirstPageLoad *)load;
- (BOOL)hasRetainedFirstPageStory;
- (NSInteger)consumeRetainedFirstPageStoryInDirection:(NSInteger)direction;
- (void)resetStoryImageSources;
- (void)reloadStories;
- (void)updateSidebarButtonForDisplayMode:(UISplitViewControllerDisplayMode)displayMode;
- (void)fetchNextPage:(void(^)(void))callback;
- (void)fetchFeedDetail:(int)page withCallback:(void(^)(void))callback;
- (void)finishedLoadingFeed:(NSDictionary *)results feedPage:(NSInteger)feedPage feedId:(NSString *)sentFeedId;
- (void)loadOfflineStories;
- (void)fetchRiver;
- (void)fetchRiverPage:(int)page withCallback:(void(^)(void))callback;
- (NSString *)newestStoriesRequestURLForPage:(NSInteger)page;
- (void)absorbStoryPageFeedsAndClassifiers:(NSDictionary *)results feedId:(NSString *)receivedFeedId;
- (void)abandonPageInFlight;
- (void)forgetFirstPageLoad;
- (void)newStoriesRowDidChange;
- (BOOL)isNewStoriesRowVisible;
- (void)testForTryFeed;
- (void)flashInfrequentStories;
- (void)gotoFolder:(NSString *)folder feedID:(NSString *)feedID;

//- (CGFloat)heightForRowAtIndexPath:(NSIndexPath *)indexPath;

//- (void)prepareFeedCell:(FeedDetailCollectionCell *)cell indexPath:(NSIndexPath *)indexPath;
//- (void)prepareStoryCell:(UICollectionViewCell *)cell indexPath:(NSIndexPath *)indexPath;
//- (void)prepareLoadingCell:(UICollectionViewCell *)cell indexPath:(NSIndexPath *)indexPath;

- (void)renderStories:(NSArray *)newStories;
- (void)cacheImagesForStories:(NSArray *)stories;
- (void)scrollViewDidScroll:(UIScrollView *)scroll;
- (void)scrollViewWillBeginDragging:(UIScrollView *)scroll;
- (void)scrollViewDidEndDragging:(UIScrollView *)scroll willDecelerate:(BOOL)decelerate;
- (void)scrollViewDidEndDecelerating:(UIScrollView *)scroll;
- (void)changeIntelligence:(NSInteger)newLevel;
- (void)refreshVisibleReadStateForStoryLocations:(NSIndexSet *)locations;
- (BOOL)refreshVisibleReadStateForStoryHash:(NSString *)storyHash;
- (NSDictionary *)getStoryAtLocation:(NSInteger)storyLocation;
- (NSInteger)storyLocationForIndexPath:(NSIndexPath *)indexPath;
- (NSIndexPath *)indexPathForStoryLocation:(NSInteger)location;

- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle;
- (void)checkScroll;
- (void)setUserAvatarLayout:(UIInterfaceOrientation)orientation;

- (void)fadeSelectedCell;
- (void)fadeSelectedCell:(BOOL)deselect;
- (void)loadStoryAtRow:(NSInteger)row;
- (void)redrawUnreadStory;
- (IBAction)doOpenMarkReadMenu:(id)sender;
- (IBAction)doMarkAllRead:(id)sender;
- (IBAction)doOpenSettingsMenu:(id)sender;
- (void)deleteSite;
- (void)deleteFolder;
- (IBAction)muteSite;
- (IBAction)unmuteSite;
- (IBAction)openTrainSite;
- (IBAction)openNotifications:(id)sender;
- (void)openNotificationsWithFeed:(NSString *)feedId;
- (IBAction)openStatistics:(id)sender;
- (IBAction)openRenameSite;
- (void)showUserProfile;
- (void)changeActiveFeedDetailRow;
- (IBAction)instafetchFeed;
- (void)finishRefresh;
- (void)changeActiveStoryTitleCellLayout;
- (void)didSelectItemAtIndexPath:(NSIndexPath *)indexPath;
- (void)loadFaviconsFromActiveFeed;
- (void)markFeedsReadFromTimestamp:(NSInteger)cutoffTimestamp andOlder:(BOOL)older;
- (void)cancelMarkStoryReadTimer;
- (BOOL)markStoryReadIfNeeded:(NSDictionary *)story isScrolling:(BOOL)isScrolling;
- (void)prepareStorySelectionAtLocation:(NSInteger)location;
- (void)finishMarkAsSaved:(NSDictionary *)params;
- (void)failedMarkAsSaved:(NSDictionary *)params;
- (void)finishMarkAsUnsaved:(NSDictionary *)params;
- (void)failedMarkAsUnsaved:(NSDictionary *)params;
- (void)failedMarkAsUnread:(NSDictionary *)params;

- (void)showTryFeedSubscribeBanner;
- (void)hideTryFeedSubscribeBanner;
- (void)showFetchingBanner:(NSString *)title isOffline:(BOOL)isOffline;
- (void)hideFetchingBanner;
- (void)updateTopBannerInsets;

- (void)confirmDeleteSite:(UINavigationController *)menuNavigationController;
- (void)openMoveView:(UINavigationController *)menuNavigationController;
- (IBAction)doOpenOptionsMenu:(id)sender;
- (IBAction)doOpenDiscoverFromPill:(id)sender;
- (IBAction)doActivateSearch:(id)sender;
- (IBAction)doDeactivateSearch:(id)sender;
- (void)reloadTimelessStories;
- (void)clearTimelessSearchAndReload;
- (void)deactivateSearch;
- (void)updateStoryTitlesHeaderPillState;
- (void)configureAdaptiveStoryToolbar;

@end
