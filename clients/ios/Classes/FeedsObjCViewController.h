//
//  FeedsObjCViewController.h
//  NewsBlur
//
//  Created by Samuel Clay on 6/16/10.
//  Copyright NewsBlur 2010. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"
#import "FolderTitleView.h"
#import "BaseViewController.h"
#import "NBNotifier.h"
#import "MCSwipeTableViewCell.h"

@class SyncNotifierView;

// indices in appDelegate.dictFoldersArray and button tags
// keep in sync with NewsBlurTopSectionNames
static enum {
    NewsBlurTopSectionDashboard = 0,
    NewsBlurTopSectionDiscoverSites = 1,
    NewsBlurTopSectionDailyBriefing = 2,
    NewsBlurTopSectionInfrequentSiteStories = 3,
    NewsBlurTopSectionAllStories = 4
} NewsBlurTopSection;

@interface FeedsObjCViewController : BaseViewController
<UITableViewDelegate, UITableViewDataSource, UITableViewDataSourcePrefetching,
NSCacheDelegate,
UIPopoverControllerDelegate,
MCSwipeTableViewCellDelegate,
UIGestureRecognizerDelegate, UITextFieldDelegate> {
    NSMutableDictionary * activeFeedLocations;
    NSMutableDictionary *stillVisibleFeeds;
    NSMutableDictionary *visibleFolders;
    NSMutableDictionary *indexPathsForFeedIds;
    
    BOOL isOffline;
    BOOL viewShowingAllFeeds;
    BOOL interactiveFeedDetailTransition;
    NSCache *imageCache;
    
	UITableView * feedTitlesTable;
	UIToolbar * feedViewToolbar;
    UISlider * feedScoreSlider;
    UIBarButtonItem * homeButton;
    UIBarButtonItem * addBarButton;
    UIBarButtonItem * settingsBarButton;
    UIBarButtonItem * activitiesButton;
    UISegmentedControl * intelligenceControl;
    NBNotifier *notifier;
}

@property (nonatomic) IBOutlet UIView *innerView;
@property (nonatomic) IBOutlet UITableView *feedTitlesTable;
@property (nonatomic) IBOutlet NSLayoutConstraint *feedTitlesTopConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *feedTitlesLeadingConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *feedTitlesTrailingConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *toolbarLeadingConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *toolbarTrailingConstraint;
@property (nonatomic) IBOutlet NSLayoutConstraint *toolbarBottomConstraint;
@property (nonatomic) IBOutlet UIToolbar *feedViewToolbar;
@property (nonatomic) IBOutlet UISlider * feedScoreSlider;
@property (nonatomic) IBOutlet UIBarButtonItem * homeButton;
@property (nonatomic) IBOutlet UIBarButtonItem * addBarButton;
@property (nonatomic) IBOutlet UIBarButtonItem * settingsBarButton;
@property (nonatomic) UIButton *activityButton;
@property (nonatomic) IBOutlet UIBarButtonItem * activitiesButton;
#if TARGET_OS_MACCATALYST
@property (nonatomic) IBOutlet UIBarButtonItem * spacerBarButton;
@property (nonatomic) IBOutlet UIBarButtonItem * userBarButton;
#endif
@property (nonatomic) IBOutlet UIView *userInfoView;
@property (nonatomic) IBOutlet UIButton *userAvatarButton;
@property (nonatomic) IBOutlet UILabel *neutralCount;
@property (nonatomic) IBOutlet UILabel *positiveCount;
@property (nonatomic) IBOutlet UILabel *userLabel;
@property (nonatomic) IBOutlet UIImageView *yellowIcon;
@property (nonatomic) IBOutlet UIImageView *greenIcon;
@property (nonatomic) NSMutableDictionary *activeFeedLocations;
@property (nonatomic) NSMutableDictionary *stillVisibleFeeds;
@property (nonatomic) NSMutableDictionary *visibleFolders;
@property (nonatomic, readwrite) BOOL viewShowingAllFeeds;
@property (nonatomic, readwrite) BOOL interactiveFeedDetailTransition;
@property (nonatomic, readwrite) BOOL isOffline;
#if !TARGET_OS_MACCATALYST
@property (nonatomic) UIRefreshControl *refreshControl;
#endif
@property (nonatomic) UITextField *searchField;
@property (nonatomic, strong) NSArray<NSString *> *searchFeedIds;
@property (nonatomic) NSCache *imageCache;
@property (nonatomic) IBOutlet UISegmentedControl * intelligenceControl;
@property (nonatomic) NSIndexPath *currentRowAtIndexPath;
@property (nonatomic) NSInteger currentSection;
@property (strong, nonatomic) IBOutlet UIView *noFocusMessage;
@property (strong, nonatomic) IBOutlet UILabel *noFocusLabel;
@property (strong, nonatomic) IBOutlet UIBarButtonItem *toolbarLeftMargin;
@property (nonatomic, retain) NBNotifier *notifier;
@property (nonatomic, strong) SyncNotifierView *syncNotifier;
@property (nonatomic, retain) UIImageView *avatarImageView;

- (void)layoutForInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation;
- (void)returnToApp;
- (void)fetchFeedList:(BOOL)showLoader;
- (void)retryOfflineFeedList;
@property (atomic, readonly) NSUInteger feedListAccountGeneration;
- (void)resetForAccountChange;
- (void)finishLoadingFeedListWithDict:(NSDictionary *)results finished:(BOOL)finished;
- (void)didSelectSectionHeader:(UIButton *)button;
- (void)didSelectSectionHeaderWithTag:(NSInteger)tag;
- (void)selectNextFolderOrFeed;
- (BOOL)selectNextUnreadFolderOrFeed;
- (NSString *)nextUnreadNavigationKind;
- (NSString *)nextUnreadNavigationTitle;
- (UIImage *)nextUnreadNavigationIcon;

- (IBAction)selectIntelligence;
- (void)selectDashboard:(id)sender;
- (void)selectEverything:(id)sender;
- (void)selectNextFeed:(id)sender;
- (void)selectPreviousFeed:(id)sender;
- (void)selectNextFolder:(id)sender;
- (void)selectPreviousFolder:(id)sender;

- (void)selectWidgetStories;

- (void)selectFolder:(NSString *)folder;
- (void)expandFolderIfNecessary:(NSString *)folderName;
- (void)selectFeed:(NSString *)feedId inFolder:(NSString *)folder;


- (void)markFeedRead:(NSString *)feedId cutoffDays:(NSInteger)days;
- (void)markFeedsRead:(NSArray *)feedIds cutoffDays:(NSInteger)days;
- (void)markFeedsReadWithoutAsking:(NSArray *)feedIds cutoffDays:(NSInteger)days;
- (void)markEverythingReadWithDays:(NSInteger)days;
- (void)markVisibleStoriesRead;
- (void)markVisibleStoriesReadWithoutAsking;
- (void)didCollapseFolder:(UIButton *)button;
- (void)didToggleAllFolders:(UIButton *)button;
- (BOOL)anyFolderExpanded;
- (void)updateAllStoriesCollapseButton;
- (BOOL)isFeedVisible:(id)feedId;
- (void)changeToAllMode;
- (void)calculateFeedLocations;
- (IBAction)sectionTapped:(UIButton *)button;
- (IBAction)sectionUntapped:(UIButton *)button;
- (IBAction)sectionUntappedOutside:(UIButton *)button;
- (void)redrawUnreadCounts;
- (void)showExplainerOnEmptyFeedlist;
+ (int)computeMaxScoreForFeed:(NSDictionary *)feed;
- (void)loadFavicons;
- (void)loadAvatars;
- (void)refreshFeedList;
- (void)refreshFeedList:(id)feedId;
- (void)loadOfflineFeeds:(BOOL)failed;
- (void)showUserProfile;
- (IBAction)showSettingsPopover:(id)sender;
- (IBAction)showFeedListStyle:(id)sender;
- (IBAction)showInteractionsPopover:(id)sender;
- (void)fadeSelectedCell;
- (void)fadeFeed:(NSString *)feedId;
- (IBAction)tapAddSite:(id)sender;

@property (nonatomic) BOOL needsDeferredFeedTitlesReload;
@property (nonatomic) BOOL needsDeferredFeedCountRefresh;

- (void)reloadFeedTitlesTable;
- (void)flushDeferredFeedListUpdatesIfNeeded;
- (void)refreshVisibleFeedCounts;
- (void)refreshFolderCounts;
- (void)resetToolbar;
- (void)layoutHeaderCounts:(UIInterfaceOrientation)orientation;
- (void)refreshHeaderCounts;
- (void)applyRealtimeUnreadCounts:(NSDictionary *)results;
- (void)redrawFeedCounts:(id)feedId;

- (void)resizePreviewSize;
- (void)resizeFontSize;
- (void)settingDidChange:(NSNotification*)notification;

- (void)updateSidebarButton;
- (void)updateSidebarButtonForDisplayMode:(UISplitViewControllerDisplayMode)displayMode;

- (void)showRefreshNotifier;
- (void)showCountingNotifier;
- (void)showSyncingNotifier;
- (void)showSyncingNotifier:(float)progress hoursBack:(NSInteger)hours;
- (void)showCachingNotifier:(NSString *)prefix progress:(float)progress hoursBack:(NSInteger)hours;
- (void)showOfflineNotifier;
- (void)showDoneNotifier;
- (void)hideNotifier;

- (void)highlightDiscoverySelection;
// FeedsObjCViewController.h: Cards (FeedListLayout.swift). Whether a folder's heading is also its card's foot,
// because no site is showing under it (FolderTitleView.m).
- (BOOL)headingClosesCardInSection:(NSInteger)section;

@end
