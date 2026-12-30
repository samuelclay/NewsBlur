//  NewsBlurAppDelegate.m
//  NewsBlur
//
//  Created by Samuel Clay on 6/16/10.
//  Copyright NewsBlur 2010. All rights reserved.
//

#import "NewsBlurAppDelegate.h"
#import <WebKit/WebKit.h>
#import "ActivitiesViewController.h"
#import "MarkReadMenuViewController.h"
#import "FirstTimeUserViewController.h"
#import "FriendsListViewController.h"
#import "LoginViewController.h"
#import "AddSiteViewController.h"
#import "MoveSiteViewController.h"
#import "NotificationsViewController.h"
#import "UserTagsViewController.h"
#import "OriginalStoryViewController.h"
#import "ShareViewController.h"
#import "FontSettingsViewController.h"
#import "FeedChooserViewController.h"
#import "UserProfileViewController.h"
#import "PremiumViewController.h"
#import "InteractionsModule.h"
#import "ActivityModule.h"
#import "FirstTimeUserViewController.h"
#import "FirstTimeUserAddSitesViewController.h"
#import "FirstTimeUserAddFriendsViewController.h"
#import "FirstTimeUserAddNewsBlurViewController.h"
#import "TUSafariActivity.h"
#import "ARChromeActivity.h"
#import "NBCopyLinkActivity.h"
#import "MBProgressHUD.h"
#import "Utilities.h"
#import "StringHelper.h"
#import "AuthorizeServicesViewController.h"
#import "Reachability.h"
#import "FMDatabase.h"
#import "FMDatabaseQueue.h"
#import "FMDatabaseAdditions.h"
#import "SBJson4.h"
#import "NSObject+SBJSON.h"
#import "OfflineSyncUnreads.h"
#import "OfflineFetchStories.h"
#import "OfflineFetchText.h"
#import "OfflineFetchImages.h"
#import "OfflineCleanImages.h"
#import "NBBarButtonItem.h"
#import "PINCache.h"
#import "StoriesCollection.h"
#import "NSString+HTML.h"
#import "UIView+ViewController.h"
#import "NBURLCache.h"
#import "NBActivityItemSource.h"
#import "NSNull+JSON.h"
#import "UISearchBar+Field.h"
#import "UIViewController+HidePopover.h"
#import "MenuViewController.h"
#import "PINCache.h"
#import "NewsBlur-Swift.h"
#import <float.h>
#import <UserNotifications/UserNotifications.h>
#import <Intents/Intents.h>
#import <CoreSpotlight/CoreSpotlight.h>
#import <CoreServices/CoreServices.h>
#import <BackgroundTasks/BackgroundTasks.h>

static UISplitViewControllerSplitBehavior NBSplitBehaviorFromDecision(StorySplitPreferredBehavior behavior) {
    switch (behavior) {
        case StorySplitPreferredBehaviorTile:
            return UISplitViewControllerSplitBehaviorTile;
        case StorySplitPreferredBehaviorOverlay:
            return UISplitViewControllerSplitBehaviorOverlay;
        default:
            return UISplitViewControllerSplitBehaviorDisplace;
    }
}

static UISplitViewControllerDisplayMode NBSplitDisplayModeFromDecision(StorySplitPreferredDisplayMode displayMode) {
    switch (displayMode) {
        case StorySplitPreferredDisplayModeOneBesideSecondary:
            return UISplitViewControllerDisplayModeOneBesideSecondary;
        case StorySplitPreferredDisplayModeOneOverSecondary:
            return UISplitViewControllerDisplayModeOneOverSecondary;
        case StorySplitPreferredDisplayModeTwoBesideSecondary:
            return UISplitViewControllerDisplayModeTwoBesideSecondary;
        case StorySplitPreferredDisplayModeTwoOverSecondary:
            return UISplitViewControllerDisplayModeTwoOverSecondary;
        case StorySplitPreferredDisplayModeTwoDisplaceSecondary:
            return UISplitViewControllerDisplayModeTwoDisplaceSecondary;
        default:
            return UISplitViewControllerDisplayModeSecondaryOnly;
    }
}

static NSString *NBNormalizedServerURLString(NSString *rawURLString) {
    NSString *trimmedURLString = [rawURLString stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    if (!trimmedURLString.length) {
        return nil;
    }

    if ([trimmedURLString rangeOfString:@"://"].location == NSNotFound) {
        trimmedURLString = [@"https://" stringByAppendingString:trimmedURLString];
    }

    NSURLComponents *components = [NSURLComponents componentsWithString:trimmedURLString];
    if (!components.scheme.length || !components.host.length) {
        return nil;
    }

    components.path = @"";
    components.query = nil;
    components.fragment = nil;

    NSString *normalizedURLString = components.URL.absoluteString;
    while ([normalizedURLString hasSuffix:@"/"]) {
        normalizedURLString = [normalizedURLString substringToIndex:normalizedURLString.length - 1];
    }

    return normalizedURLString.length ? normalizedURLString : nil;
}

@interface NewsBlurAppDelegate () <UIViewControllerTransitioningDelegate, UNUserNotificationCenterDelegate>

@property (nonatomic, strong) NSString *cachedURL;
@property (nonatomic, strong) NSString *customDomainOverrideForTesting;
@property (nonatomic, strong) UIApplicationShortcutItem *launchedShortcutItem;
@property (nonatomic, strong) SFSafariViewController *safariViewController;
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSNumber *> *networkBackgroundTasks;
@property (nonatomic, copy) NSArray<Class> *networkProtocolClassesForTesting;
@property (nonatomic, strong) NSCache<NSString *, NSNumber *> *missingFavicons;
@property (atomic, strong) NSCache<NSString *, NSNumber *> *missingStoryImages;
@property (nonatomic, strong) NSCache<NSString *, NSArray *> *storyImageSources;
@property (nonatomic, strong) NSCache<NSString *, NSDictionary *> *storyImageRequests;
@property (nonatomic) NSUInteger storyImageRequestRevision;
@property (nonatomic) NSUInteger storyImageCacheGeneration;
@property (nonatomic) NSUInteger faviconCacheGeneration;
@property (nonatomic) NSUInteger faviconWriteGeneration;
@property (nonatomic, strong) FeedIconRenderer *feedIconRenderer;
@property (nonatomic, copy) NSDictionary<NSString *, NSString *> *pendingNotificationStory;
@property (nonatomic, copy) NSDictionary<NSString *, NSString *> *pendingWidgetNavigation;
@property (nonatomic, copy) NSDictionary<NSString *, NSString *> *openingWidgetNavigation;
@property (nonatomic, strong, readwrite) StoryScoreRefresher *storyScoreRefresher;

- (void)presentFeedDetailAfterFeedSelection;

@end

@implementation NewsBlurAppDelegate

#define CURRENT_DB_VERSION 37

#define CURRENT_STATE_VERSION 1

@synthesize window;

@synthesize ftuxNavigationController;
@synthesize feedsNavigationController;
@synthesize modalNavigationController;
@synthesize shareNavigationController;
@synthesize trainNavigationController;
@synthesize notificationsNavigationController;
@synthesize premiumNavigationController;
@synthesize userProfileNavigationController;
//@synthesize masterContainerViewController;
@synthesize detailViewController;
@synthesize activitiesViewController;
@synthesize feedsViewController;
@synthesize friendsListViewController;
@synthesize fontSettingsViewController;
@synthesize storyDetailViewController;
@synthesize shareViewController;
@synthesize loginViewController;
@synthesize addSiteViewController;
@synthesize moveSiteViewController;
@synthesize trainerViewController;
@synthesize notificationsViewController;
@synthesize userTagsViewController;
@synthesize originalStoryViewController;
@synthesize originalStoryViewNavController;
@synthesize userProfileViewController;
@synthesize premiumViewController;

@synthesize firstTimeUserViewController;
@synthesize firstTimeUserAddSitesViewController;
@synthesize firstTimeUserAddFriendsViewController;
@synthesize firstTimeUserAddNewsBlurViewController;

@synthesize networkManager;
@synthesize feedDetailPortraitYCoordinate;
@synthesize cachedFavicons;
@synthesize missingFavicons = _missingFavicons;
@synthesize feedIconRenderer = _feedIconRenderer;
@synthesize cachedStoryImages;
@synthesize cachedUserAvatars;
@synthesize activeUsername;
@synthesize activeUserProfileId;
@synthesize activeUserProfileName;
@synthesize hasNoSites;
@synthesize isTryFeedView;
@synthesize skipTryFeedCleanup;

@synthesize inFindingStoryMode;
@synthesize hasLoadedFeedDetail;
@synthesize tryFeedStoryId;
@synthesize tryFeedFeedId;
@synthesize tryFeedStoryTitle;
@synthesize tryFeedCategory;
@synthesize popoverHasFeedView;
@synthesize inFeedDetail;
@synthesize inStoryDetail;
@synthesize isPresentingActivities;
@synthesize activeComment;
@synthesize activeShareType;

@synthesize storiesCollection;

@synthesize activeStory;
@synthesize savedStoriesCount;
@synthesize originalStoryCount;
@synthesize selectedIntelligence;
@synthesize activeOriginalStoryURL;
@synthesize recentlyReadStories;
@synthesize recentlyReadFeeds;
@synthesize readStories;
@synthesize unreadStoryHashes;
@synthesize unsavedStoryHashes;
@synthesize folderCountCache;
@synthesize collapsedFolders;
@synthesize fontDescriptorTitleSize;

@synthesize dictFolders;
@synthesize dictFeeds;
@synthesize dictActiveFeeds;
@synthesize dictSocialFeeds;
@synthesize dictSavedStoryTags;
@synthesize dictSocialProfile;
@synthesize dictUserProfile;
@synthesize dictSocialServices;
@synthesize dictUnreadCounts;
@synthesize dictTextFeeds;
@synthesize isPremium;
@synthesize isPremiumArchive;
@synthesize isPremiumArchiveExtra;
@synthesize isPremiumPro;
@synthesize isStaff;
@synthesize briefingEnabled;
@synthesize premiumExpire;
@synthesize userInteractionsArray;
@synthesize userActivitiesArray;
@synthesize dictFoldersArray;
@synthesize notificationFeedIds;
@synthesize pendingDailyBriefingStoryHash;

@synthesize database;
@synthesize categories;
@synthesize categoryFeeds;
@synthesize activeCachedImages;
@synthesize hasQueuedReadStories;
@synthesize offlineQueue;
@synthesize offlineCleaningQueue;
@synthesize backgroundAppRefreshTask;
@synthesize cacheImagesOperationQueue;

@synthesize totalUnfetchedStoryCount;
@synthesize remainingUnfetchedStoryCount;
@synthesize latestFetchedStoryDate;
@synthesize latestCachedImageDate;
@synthesize totalUncachedImagesCount;
@synthesize remainingUncachedImagesCount;

+ (instancetype)sharedAppDelegate {
    return (NewsBlurAppDelegate *)[UIApplication sharedApplication].delegate;
}

+ (instancetype)shared {
    return (NewsBlurAppDelegate *)[UIApplication sharedApplication].delegate;
}

+ (AppDelegateHelper *)helper {
    return [AppDelegateHelper shared];
}

- (AppDelegateHelper *)helper {
    return [AppDelegateHelper shared];
}

- (BOOL)application:(UIApplication *)application willFinishLaunchingWithOptions:(NSDictionary *)launchOptions {
    [self registerDefaultsFromSettingsBundle];
    
    self.storiesCollection = [StoriesCollection new];
    
    [self clearNetworkManager];
    
    [self createDatabaseConnection];
    
    cachedFavicons = [[PINCache alloc] initWithName:@"NBFavicons"];
    cachedFavicons.memoryCache.removeAllObjectsOnEnteringBackground = NO;
    cachedFavicons.memoryCache.costLimit = 5 * 1024 * 1024; // 5 MB
    cachedStoryImages = [[PINCache alloc] initWithName:@"NBStoryImages"];
    cachedStoryImages.memoryCache.removeAllObjectsOnEnteringBackground = NO;
    cachedStoryImages.memoryCache.costLimit = 20 * 1024 * 1024; // 20 MB
    cachedStoryImages.diskCache.byteLimit = 64 * 1024 * 1024;
    cachedStoryImages.diskCache.ageLimit = 30 * 24 * 60 * 60;
    cachedUserAvatars = [[PINCache alloc] initWithName:@"NBUserAvatars"];
    cachedUserAvatars.memoryCache.removeAllObjectsOnEnteringBackground = NO;
    cachedUserAvatars.memoryCache.costLimit = 10 * 1024 * 1024; // 10 MB
    isPremium = NO;
    isPremiumArchive = NO;
    isPremiumArchiveExtra = NO;
    isPremiumPro = NO;
    isStaff = [[NSUserDefaults standardUserDefaults] boolForKey:@"is_staff"];
    briefingEnabled = NO;
    premiumExpire = 0;
    
    NBURLCache *urlCache = [[NBURLCache alloc] init];
    [NSURLCache setSharedURLCache:urlCache];
    // Uncomment below line to test image caching
    //    [[NSURLCache sharedURLCache] removeAllCachedResponses];
    
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        [self setupReachability];
        self.cacheImagesOperationQueue = [NSOperationQueue new];
        if (!self.isPhone) {
            self.cacheImagesOperationQueue.maxConcurrentOperationCount = 2;
        } else {
            self.cacheImagesOperationQueue.maxConcurrentOperationCount = 1;
        }
    });
    
    return YES;
}

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)launchOptions {
    [NBLocalization configureDirection];
    [ReaderPerformance install];
    // NewsBlurAppDelegate.m: style choices (ReaderAppearance.swift) redraw the reader as they change.
    [[ReaderAppearanceRefresher shared] start];
    if ([UIApplicationShortcutItem class] && launchOptions[UIApplicationLaunchOptionsShortcutItemKey]) {
        self.launchedShortcutItem = launchOptions[UIApplicationLaunchOptionsShortcutItemKey];
        return NO;
    }
    
    if (launchOptions[UIApplicationLaunchOptionsRemoteNotificationKey]) {
        NSDictionary *notification = launchOptions[UIApplicationLaunchOptionsRemoteNotificationKey];
        [self processNotification:notification
                           action:@"com.apple.UNNotificationDefaultActionIdentifier"
            withCompletionHandler:nil];
    }
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *appOpening = [userPreferences stringForKey:@"app_opening"];
    
    if (![appOpening isEqualToString:@"feeds"]) {
        self.pendingFolder = appOpening;
        //        [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:appOpening];
    }
    
    [self registerBackgroundTask];
#if TARGET_OS_MACCATALYST
    [CatalystModalDismissal install];
#endif

    return YES;
}

- (void)applicationDidBecomeActive:(UIApplication *)application {
    [self resumeFeedSubscription];
    // NewsBlurAppDelegate.m reports this device on every return to the foreground (NotificationDevice.swift).
    [NotificationDevice.shared report];
    [self.detailViewController restoreDuoPagedReaderAfterActivation];
    (void)StoryFirstPageCache.shared;
    if (self.launchedShortcutItem) {
        [self handleShortcutItem:self.launchedShortcutItem];
        self.launchedShortcutItem = nil;
    }
    
    if (self.storyPagesViewController.temporarilyMarkedUnread && [storiesCollection isStoryUnread:activeStory]) {
        [storiesCollection markStoryRead:activeStory];
        [storiesCollection syncStoryAsRead:activeStory];
        self.storyPagesViewController.temporarilyMarkedUnread = NO;
        
        [self.feedDetailViewController reloadWithSizing];
        [self.storyPagesViewController refreshHeaders];
        [self.storyPagesViewController reorientPages];
    }
}

- (void)applicationWillResignActive:(UIApplication *)application {
    [self.feedsViewController refreshHeaderCounts];
}

- (void)applicationWillTerminate:(UIApplication *)application {
    [self.feedsViewController refreshHeaderCounts];
    
#if TARGET_OS_MACCATALYST
    [SceneDelegate closeAuxWindows];
#endif
}

- (void)applicationDidEnterBackground:(UIApplication *)application {
    [self.feedsViewController refreshHeaderCounts];
    [[ReadTimeTracker shared] harvestAndFlush];
    [self scheduleAppRefresh];
}

- (BOOL)application:(UIApplication *)application shouldSaveSecureApplicationState:(NSCoder *)coder {
    return YES;
}

- (void)application:(UIApplication *)application willEncodeRestorableStateWithCoder:(NSCoder *)coder {
    [coder encodeInteger:CURRENT_STATE_VERSION forKey:@"version"];
    [coder encodeObject:[NSDate date] forKey:@"last_saved_state_date"];
}

- (BOOL)application:(UIApplication *)application shouldRestoreSecureApplicationState:(NSCoder *)coder {
    // state restoration disabled; uses other options now
    return NO;
    
    //    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    //    NSString *option = [preferences stringForKey:@"restore_state"];
    //
    //    if ([option isEqualToString:@"never"]) {
    //        return NO;
    //    } else if ([option isEqualToString:@"always"]) {
    //        return YES;
    //    }
    //
    //    NSTimeInterval daysInterval = 60 * 60;
    //    NSTimeInterval limitInterval = option.doubleValue * daysInterval;
    //    NSInteger version = [coder decodeIntegerForKey:@"version"];
    //    NSDate *lastSavedDate = [coder decodeObjectOfClass:[NSDate class] forKey:@"last_saved_state_date"];
    //
    //    if (limitInterval == 0) {
    //        limitInterval = 24 * daysInterval;
    //    }
    //
    //    if (version > CURRENT_STATE_VERSION || lastSavedDate == nil) {
    //        return NO;
    //    }
    //
    //    NSTimeInterval savedInterval = -[lastSavedDate timeIntervalSinceNow];
    //
    //    return savedInterval < limitInterval;
}

- (UIViewController *)application:(UIApplication *)application viewControllerWithRestorationIdentifierPath:(NSArray<NSString *> *)identifierComponents coder:(NSCoder *)coder {
    NSString *identifier = identifierComponents.lastObject;
    
    NSLog(@"restoring: %@", identifierComponents);  // log
    
    if ([identifier isEqualToString:@"FeedsNavigationController"]) {
        return self.feedsNavigationController;
    } else if ([identifier isEqualToString:@"FeedsViewController"]) {
        return self.feedsViewController;
    } else if ([identifier isEqualToString:@"FeedDetailNavigationController"]) {
        return self.feedDetailNavigationController;
    } else if ([identifier isEqualToString:@"FeedDetailViewController"]) {
        return self.feedDetailViewController;
    } else if ([identifier isEqualToString:@"DetailNavigationController"]) {
        return self.detailNavigationController;
    } else if ([identifier isEqualToString:@"DetailViewController"]) {
        return self.detailViewController;
    } else if ([identifier isEqualToString:@"StoryPagesViewController"]) {
        return self.storyPagesViewController;
    } else if ([identifier isEqualToString:@"SplitViewController"]) {
        return self.splitViewController;
    } else {
        return nil;
    }
}

- (void)application:(UIApplication *)application didDecodeRestorableStateWithCoder:(NSCoder *)coder {
    // All done; could do any cleanup here
}

- (UISceneConfiguration *)application:(UIApplication *)application configurationForConnectingSceneSession:(UISceneSession *)connectingSceneSession options:(UISceneConnectionOptions *)options {
    if ([options.userActivities.anyObject.activityType isEqualToString:@"aux"]) {
        UISceneConfiguration *configuration = [UISceneConfiguration configurationWithName:@"Default Configuration" sessionRole:connectingSceneSession.role];
        configuration.delegateClass = [AuxSceneDelegate class];
        configuration.storyboard = [UIStoryboard storyboardWithName:@"AuxInterface" bundle:[NSBundle mainBundle]];
        return configuration;
    } else {
        UISceneConfiguration *configuration = [UISceneConfiguration configurationWithName:@"Default Configuration" sessionRole:connectingSceneSession.role];
        configuration.delegateClass = [SceneDelegate class];
        configuration.storyboard = [UIStoryboard storyboardWithName:@"MainInterface" bundle:[NSBundle mainBundle]];
        return configuration;
    }
}

- (BOOL)application:(UIApplication *)application continueUserActivity:(NSUserActivity *)userActivity restorationHandler:(void (^)(NSArray<id<UIUserActivityRestoring>> *restorableObjects))restorationHandler {
    [self handleUserActivity:userActivity];
    
    return YES;
}

- (void)application:(UIApplication *)application performActionForShortcutItem:(UIApplicationShortcutItem *)shortcutItem completionHandler:(void (^)(BOOL))completionHandler {
    completionHandler([self handleShortcutItem:shortcutItem]);
}

- (BOOL)handleShortcutItem:(UIApplicationShortcutItem *)shortcutItem {
    NSString *type = shortcutItem.type;
    NSString *prefix = [[NSBundle mainBundle].bundleIdentifier stringByAppendingString:@"."];
    BOOL handled = YES;
    
    if (!self.activeUsername) {
        handled = NO;
    } else if ([type startsWith:prefix]) {
        type = [type substringFromIndex:[prefix length]];
        if ([type isEqualToString:@"AddFeed"]) {
            [self showFeedsListAnimated:NO];
            [self performSelector:@selector(delayedAddSite) withObject:nil afterDelay:0.0];
        } else if ([type isEqualToString:@"AllStories"]) {
            [self showFeedsListAnimated:NO];
            [self.feedsViewController didSelectSectionHeaderWithTag:NewsBlurTopSectionAllStories];
        } else if ([type isEqualToString:@"Search"]) {
            [self showFeedsListAnimated:NO];
            [self.feedsViewController didSelectSectionHeaderWithTag:NewsBlurTopSectionAllStories];
            self.feedDetailViewController.storiesCollection.searchQuery = @"";
            self.feedDetailViewController.storiesCollection.savedSearchQuery = nil;
            self.feedDetailViewController.storiesCollection.inSearch = YES;
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
                [self.feedDetailViewController.searchField becomeFirstResponder];
            });
        } else {
            handled = NO;
        }
    } else {
        handled = NO;
    }
    
    return handled;
}

- (void)delayedAddSite {
    [self.feedsViewController tapAddSite:self];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
    self.title = [NBLocalization text:@"All"];
}

- (void)registerBackgroundTask {
    [BGTaskScheduler.sharedScheduler registerForTaskWithIdentifier:@"com.newsblur.NewsBlur.refresh" usingQueue:dispatch_get_main_queue() launchHandler:^(__kindof BGTask * _Nonnull task) {
        [self handleAppRefresh:task];
    }];
}

- (void)scheduleAppRefresh {
    BGAppRefreshTaskRequest *request = [[BGAppRefreshTaskRequest alloc] initWithIdentifier:@"com.newsblur.NewsBlur.refresh"];
    NSError *error = nil;
    
    request.earliestBeginDate = [NSDate dateWithTimeIntervalSinceNow:15 * 60];
    
    [BGTaskScheduler.sharedScheduler submitTaskRequest:request error:&error];
}

- (void)handleAppRefresh:(BGAppRefreshTask *)task {
    [self createDatabaseConnection];
    [self.feedsViewController fetchFeedList:NO];
    
    [self scheduleAppRefresh];
}

- (void)finishBackground {
    if (!backgroundAppRefreshTask) return;
    
    NSLog(@"Background fetch complete. Found data: %ld/%ld = %d",
          (long)self.totalUnfetchedStoryCount, (long)self.totalUncachedImagesCount,
          self.totalUnfetchedStoryCount || self.totalUncachedImagesCount);
    if (self.totalUnfetchedStoryCount || self.totalUncachedImagesCount) {
        [backgroundAppRefreshTask setTaskCompletedWithSuccess:YES];
    } else {
        [backgroundAppRefreshTask setTaskCompletedWithSuccess:NO];
    }
    backgroundAppRefreshTask = nil;
}

- (void)registerDefaultsFromSettingsBundle {
    [GesturePreferences migrateLegacyPreferences];
    [StoryTitleSwipePreference migrateLegacyStyle];
    NSString *settingsBundle = [[NSBundle mainBundle] pathForResource:@"Settings" ofType:@"bundle"];
    if(!settingsBundle) {
        NSLog(@"Could not find Settings.bundle");
        return;
    }
    
    if (self.isMac) {
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"Root.plist"];
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"StoryList.plist"];
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"Appearance.plist"];
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"Advanced.plist"];
    } else if (self.isPhone) {
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"Root.plist"];
    } else {
        [self registerDefaultsFromSettingsBundle:settingsBundle withPlistName:@"Root~ipad.plist"];
    }
    
    NSString *version = [[[NSBundle mainBundle] infoDictionary] objectForKey:@"CFBundleShortVersionString"];
    NSInteger release = [[[[NSBundle mainBundle] infoDictionary] objectForKey:@"CFBundleVersion"] integerValue];
    [[NSUserDefaults standardUserDefaults] setObject:version forKey:@"version"];

    // Reads the previously stored release, runs any pending migrations, then
    // stores the current release. See AppDelegateHelper.applyReleaseUpgrade.
    [self.helper applyReleaseUpgradeWithCurrentRelease:release];
}

- (void)registerDefaultsFromSettingsBundle:(NSString *)settingsPath withPlistName:(NSString *)name {
    NSDictionary *settings = [NSDictionary dictionaryWithContentsOfFile:[settingsPath stringByAppendingPathComponent:name]];
    NSArray *preferences = [settings objectForKey:@"PreferenceSpecifiers"];
    NSMutableDictionary *defaultsToRegister = [[NSMutableDictionary alloc] initWithCapacity:[preferences count]];
    
    for(NSDictionary *prefSpecification in preferences) {
        NSString *key = [prefSpecification objectForKey:@"Key"];
        if (key && [[prefSpecification allKeys] containsObject:@"DefaultValue"]) {
            [defaultsToRegister setObject:[prefSpecification objectForKey:@"DefaultValue"] forKey:key];
        }
    }
    
    [[NSUserDefaults standardUserDefaults] registerDefaults:defaultsToRegister];
}

- (void)registerForRemoteNotifications {
    UNUserNotificationCenter *center = [UNUserNotificationCenter currentNotificationCenter];
    center.delegate = self;
    // NewsBlurAppDelegate.m asks through NotificationDevice.swift, which registers for the token and reports the answer.
    [NotificationDevice.shared askPermission];
    
    //    UNNotificationAction *viewAction = [UNNotificationAction actionWithIdentifier:@"VIEW_STORY_IDENTIFIER"
    //                                                                            title:@"View story"
    //                                                                          options:UNNotificationActionOptionForeground];
    UNNotificationAction *readAction = [UNNotificationAction actionWithIdentifier:@"MARK_READ_IDENTIFIER"
                                                                            title:[NBLocalization text:@"Mark read"]
                                                                          options:UNNotificationActionOptionNone];
    UNNotificationAction *starAction = [UNNotificationAction actionWithIdentifier:@"STAR_IDENTIFIER"
                                                                            title:[NBLocalization text:@"Save story"]
                                                                          options:UNNotificationActionOptionNone];
    UNNotificationAction *dismissAction = [UNNotificationAction actionWithIdentifier:@"DISMISS_IDENTIFIER"
                                                                               title:[NBLocalization text:@"Dismiss"]
                                                                             options:UNNotificationActionOptionDestructive];
    UNNotificationCategory *storyCategory = [UNNotificationCategory categoryWithIdentifier:@"STORY_CATEGORY"
                                                                                   actions:@[readAction, starAction, dismissAction]
                                                                         intentIdentifiers:@[@"INSendMessageIntent"]
                                                                                   options:UNNotificationCategoryOptionNone];
    [center setNotificationCategories:[NSSet setWithObject:storyCategory]];
}


- (void)registerForBadgeNotifications {
    UNUserNotificationCenter *center = [UNUserNotificationCenter currentNotificationCenter];
    center.delegate = self;
    [center requestAuthorizationWithOptions:(UNAuthorizationOptionBadge) completionHandler:^(BOOL granted, NSError * _Nullable error){
        // NewsBlurAppDelegate.m reports the permission once this prompt is answered too (NotificationDevice.swift).
        dispatch_async(dispatch_get_main_queue(), ^{
            [NotificationDevice.shared report];
        });
    }];
}

//Called when a notification is delivered to a foreground app.
-(void)userNotificationCenter:(UNUserNotificationCenter *)center willPresentNotification:(UNNotification *)notification withCompletionHandler:(void (^)(UNNotificationPresentationOptions options))completionHandler{
    NSLog(@"User Info : %@",notification.request.content.userInfo);
    completionHandler(UNAuthorizationOptionSound | UNAuthorizationOptionAlert | UNAuthorizationOptionBadge);
}

//Called to let your app know which action was selected by the user for a given notification.
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response withCompletionHandler:(void (^)(void))completionHandler {
    [self processNotification:response.notification.request.content.userInfo
                       action:response.actionIdentifier
        withCompletionHandler:completionHandler];
}

- (void)processNotification:(NSDictionary *)content action:(NSString *)action withCompletionHandler:(void(^)(void))completionHandler {
    void (^handler)(void) = ^{
        NSLog(@"User Info : %@ / %@", content, action);
        // NewsBlurAppDelegate.m opens a summary's site, not the newest story it names: with no story hash it is kept
        // pending as an empty one, which loadFeed opens as the site's story list.
        NSString *storyHash = [[content objectForKey:@"type"] isEqual:@"summary"] ? nil : [content objectForKey:@"story_hash"];
        NSNumber *storyFeedId = [content objectForKey:@"story_feed_id"];
        NSString *feedIdStr = [NSString stringWithFormat:@"%@", storyFeedId];
        
        if (!self.activeUsername) {
            return;
        } else if ([action isEqualToString:@"MARK_READ_IDENTIFIER"]) {
            [self markStoryAsRead:storyHash inFeed:feedIdStr withCallback:^{
                if (completionHandler) completionHandler();
            }];
        } else if ([action isEqualToString:@"STAR_IDENTIFIER"]) {
            [self markStoryAsStarred:storyHash withCallback:^{
                if (completionHandler) completionHandler();
            }];
        } else if ([action isEqualToString:@"VIEW_STORY_IDENTIFIER"] ||
                   [action isEqualToString:@"com.apple.UNNotificationDefaultActionIdentifier"]) {
            self.pendingWidgetNavigation = nil;
            BOOL isDailyBriefing = [[content objectForKey:@"is_daily_briefing"] boolValue];
#if TARGET_OS_MACCATALYST
            if (!self.window) {
                // NewsBlurAppDelegate.m waits for SceneDelegate.swift to replace the reader retained after Command-W.
                self.pendingFolder = nil;
                self.pendingNotificationStory = isDailyBriefing ? nil : @{@"feedId": feedIdStr, @"storyHash": storyHash ?: @""};
                self.pendingDailyBriefingStoryHash = isDailyBriefing ?
                    [DailyBriefingStartupDecision pendingStoryHashForStoryHash:storyHash] : nil;
                if (completionHandler) completionHandler();
                return;
            }
#endif
            if (isDailyBriefing) {
                self.pendingNotificationStory = nil;
                [self openDailyBriefingWithStoryHash:storyHash];
                if (completionHandler) completionHandler();
            } else {
                [self popToRootWithCompletion:^{
                    // NewsBlurAppDelegate.m keeps a notification's lookup within its source feed.
                    self.pendingFolder = nil;
                    self.pendingDailyBriefingStoryHash = nil;
                    self.pendingNotificationStory = @{@"feedId": feedIdStr, @"storyHash": storyHash ?: @""};
                    [self loadFeed:feedIdStr withStory:storyHash animated:NO];
                    if (completionHandler) completionHandler();
                }];
            }
        } else if ([action isEqualToString:@"DISMISS_IDENTIFIER"]) {
            if (completionHandler) completionHandler();
        }
    };
    
    // If the app is still launching, perform this after a moment, otherwise do it now.
    if (!self.activeUsername) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC), dispatch_get_main_queue(), handler);
    } else {
        handler();
    }
}

-(void)application:(UIApplication *)application didRegisterForRemoteNotificationsWithDeviceToken:(NSData *)deviceToken {
    // NewsBlurAppDelegate.m hands the token to NotificationDevice.swift, which registers it in the signed in account's
    // list unless the server already took it for that account, and reports a new one with this device.
    [NotificationDevice.shared tokenArrived:deviceToken];
}

- (void)application:(UIApplication *)application didFailToRegisterForRemoteNotificationsWithError:(NSError *)error {
    NSLog(@" -> Failed to register for APNS: %@", error);
}

- (BOOL)application:(UIApplication *)app openURL:(NSURL *)url options:(NSDictionary<UIApplicationOpenURLOptionsKey,id> *)options {
    return [self openURL:url];
}

- (BOOL)openURL:(NSURL *)url {
    // NewsBlurAppDelegate.m hands newsblur-auth://sso to the single sign-on this app started, which takes it only while
    // its sheet is open and ignores it otherwise (SingleSignOn.swift).
    if ([SingleSignOnLandings openLanding:url]) return YES;
    if ([self handleFeedSubscriptionURL:url]) return YES;
    // NewsBlurAppDelegate.m opens newsblur://team/join/<token> on the team join screen (TeamJoin.swift).
    if ([TeamJoinScreen openLink:url]) return YES;
    if ([url.scheme isEqualToString:@"newsblurwidget"]) {
        NSMutableDictionary *query = [NSMutableDictionary dictionary];
        
        for (NSURLQueryItem *item in [NSURLComponents componentsWithURL:url resolvingAgainstBaseURL:NO].queryItems) {
            if (item.name && item.value) query[item.name] = item.value;
        }

        NSString *feedId = query[@"feedId"];
        NSString *storyHash = query[@"storyHash"];
        NSString *error = query[@"error"];
        
        BOOL opensConfiguredSource = [query[@"source"] length] &&
            ([error isEqualToString:@"noStories"] || [error isEqualToString:@"loading"]);
        if (error.length && !opensConfiguredSource) {
            if (self.activeUsername.length && ![error isEqualToString:@"notLoggedIn"]) {
                [self popToRootWithCompletion:^{ [self showWidgetSites]; }];
            }
            return YES;
        }
        
        if ((![query[@"source"] length] && !feedId.length) || (feedId.length > 0) != (storyHash.length > 0)) return NO;

        self.pendingNotificationStory = nil;
        self.pendingDailyBriefingStoryHash = nil;
        self.pendingFolder = nil;
        self.pendingWidgetNavigation = query;
        [self openPendingWidgetNavigation];
        return YES;
    }

    return NO;
}

- (void)openPendingWidgetNavigation {
    NSDictionary *query = self.pendingWidgetNavigation;
    // SceneDelegate.swift may deliver the URL before the account and its folder paths are available.
    if (!query || !self.activeUsername.length || !self.feedsViewController || !self.dictFoldersArray.count) return;
#if TARGET_OS_MACCATALYST
    if (!self.window) return;
#endif
    self.pendingWidgetNavigation = nil;
    self.pendingFolder = nil;
    NSString *feedId = query[@"feedId"];
    NSString *source = query[@"source"];
    NSString *siteSource = feedId.length ? [@"feed:" stringByAppendingString:feedId] : nil;
    [self cleanUpTryFeed];
    self.openingWidgetNavigation = query;
    BOOL selected = [self.feedsViewController selectWidgetSource:source ?: siteSource];
    if (!selected && siteSource && ![source isEqualToString:siteSource]) {
        // NewsBlurAppDelegate.m can still open a story after its widget folder was renamed or deleted.
        selected = [self.feedsViewController selectWidgetSource:siteSource];
    }
    if (!selected && feedId.length) {
        if (![self getFeed:feedId] && [query[@"siteTitle"] length]) {
            NSDictionary *site = @{@"id": feedId, @"feed_title": query[@"siteTitle"],
                                   @"feed_address": query[@"siteAddress"] ?: @""};
            [self.storiesCollection reset];
            [self prepareWidgetStoryLookup];
            [self loadTryFeedDetailView:feedId withStory:query[@"storyHash"] isSocial:NO withUser:site showFindingStory:YES];
        } else {
            [self loadFeed:feedId withStory:query[@"storyHash"] animated:NO];
        }
    }
    self.openingWidgetNavigation = nil;
}

- (void)prepareWidgetStoryLookup {
    NSDictionary *query = self.openingWidgetNavigation;
    if (!query) return;
    NSString *hash = query[@"storyHash"];
    self.tryFeedFeedId = query[@"feedId"];
    self.tryFeedStoryId = hash;
    self.tryFeedStoryTitle = nil;
    self.inFindingStoryMode = hash.length > 0;
    self.findingStoryStartDate = hash.length ? [NSDate date] : nil;
    self.findingStoryDictionary = nil;
    if (hash.length) {
        self.storiesCollection.notificationStoryHash = hash;
        self.storiesCollection.readFilterOverride = @"all";
    }
}

- (void)didReceiveMemoryWarning {
    // Releases the view if it doesn't have a superview.
    [super didReceiveMemoryWarning];

#if !TARGET_OS_MACCATALYST
    // Release any cached data, images, etc that aren't in use.
    // Only clear memory caches, not disk caches
    @synchronized (cachedStoryImages) {
        // NewsBlurAppDelegate.m releases bitmaps in publication order without discarding verified source metadata.
        self.storyImageCacheGeneration++;
        [cachedStoryImages.memoryCache removeAllObjects];
    }
    NSCache *missingFavicons = self.missingFavicons;
    @synchronized (missingFavicons) {
        self.faviconCacheGeneration++;
        [missingFavicons removeAllObjects];
        [cachedFavicons.memoryCache removeAllObjects];
        [self.feedIconRenderer removeAllImages];
    }
    [cachedUserAvatars.memoryCache removeAllObjects];
    [activeCachedImages removeAllObjects];
    [recentlyReadStories removeAllObjects];
#endif
}

- (void)setupReachability {
    Reachability* reach = [Reachability reachabilityWithHostname:self.host];
    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(reachabilityChanged:)
                                                 name:kReachabilityChangedNotification
                                               object:reach];
    reach.reachableBlock = ^(Reachability *reach) {
        NSLog(@"Reachable: %@", reach);
    };
    reach.unreachableBlock = ^(Reachability *reach) {
        NSLog(@"Un-Reachable: %@", reach);
        dispatch_sync(dispatch_get_main_queue(), ^{
            [self.feedsViewController loadOfflineFeeds:NO];
        });
    };
    [reach startNotifier];
}

- (void)reachabilityChanged:(NSNotification *)notification {
    Reachability *reach = notification.object;
    if (reach.isReachable) [self.feedsViewController retryOfflineFeedList];
}

- (NSString *)url {
    if (!self.cachedURL) {
        NSString *customDomain = self.customDomainOverrideForTesting;
        if (!customDomain.length) {
            customDomain = [[NSUserDefaults standardUserDefaults] objectForKey:@"custom_domain"];
        }

        NSString *url = NBNormalizedServerURLString(customDomain);
        if (!url.length) {
            url = DEFAULT_NEWSBLUR_URL;
        }

        self.cachedURL = url;
    }
    
    return self.cachedURL;
}

+ (NSString *)normalizedServerURLString:(NSString *)urlString {
    return NBNormalizedServerURLString(urlString);
}

- (void)setCustomDomainPreference:(NSString *)urlString {
    NSString *trimmedURLString = [urlString stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    NSUserDefaults *defaults = [NSUserDefaults standardUserDefaults];
    NSString *previousURL = self.url;

    if (trimmedURLString.length) {
        [defaults setObject:trimmedURLString forKey:@"custom_domain"];
    } else {
        [defaults removeObjectForKey:@"custom_domain"];
    }

    self.cachedURL = nil;
    if (![self.url isEqualToString:previousURL]) {
        // NewsBlurAppDelegate.m cancels old-server requests before login accepts credentials again.
        [ListenStoryBridge stopForAccountChange];
        [ReaderAppearance resetForAccountChange];
        [[TimelessReadsStore shared] resetForAccountChange];
        [self clearNetworkManager];
    }
}

- (NSString *)host {
    NSURL *url = [NSURL URLWithString:self.url];
    if (url.host.length) {
        return url.host;
    }

    NSString *urlString = self.url;
    NSRange range = [urlString rangeOfString:@"://"];
    if (urlString.length && range.location != NSNotFound) {
        return [urlString substringFromIndex:range.location + range.length];
    }

    return nil;
}

#pragma mark -
#pragma mark Social Views

- (NSDictionary *)getUser:(NSInteger)userId {
    for (int i = 0; i < storiesCollection.activeFeedUserProfiles.count; i++) {
        if ([[[storiesCollection.activeFeedUserProfiles objectAtIndex:i] objectForKey:@"user_id"] intValue] == userId) {
            return [storiesCollection.activeFeedUserProfiles objectAtIndex:i];
        }
    }

    // Check DB if not found in active feed
    __block NSDictionary *user;
    [self.database inDatabase:^(FMDatabase *db) {
        NSString *userSql = [NSString stringWithFormat:@"SELECT * FROM users WHERE user_id = %ld", (long)userId];
        FMResultSet *cursor = [db executeQuery:userSql];
        while ([cursor next]) {
            user = [NSJSONSerialization
                    JSONObjectWithData:[[cursor stringForColumn:@"user_json"]
                                        dataUsingEncoding:NSUTF8StringEncoding]
                    options:0 error:nil];
            if (user) break;
        }
        [cursor close];
    }];

    if (user) return user;

    // Fall back to current user's social profile (handles Catalyst timing where
    // activeFeedUserProfiles may not yet include the current user)
    if (self.dictSocialProfile &&
        [[self.dictSocialProfile objectForKey:@"user_id"] integerValue] == userId) {
        return self.dictSocialProfile;
    }

    return nil;
}

- (void)showUserProfileModal:(id)sender {
    [self hidePopoverAnimated:NO];
    UserProfileViewController *newUserProfile = [[UserProfileViewController alloc] init];
    self.userProfileViewController = newUserProfile;
    UINavigationController *navController = [[UINavigationController alloc] initWithRootViewController:self.userProfileViewController];
    self.userProfileNavigationController = navController;
    self.userProfileNavigationController.navigationBar.translucent = NO;

    newUserProfile.navigationItem.title = self.activeUserProfileName;
    newUserProfile.navigationItem.backBarButtonItem.title = self.activeUserProfileName;
    [newUserProfile getUserProfile];
    if (!self.isPhone) {
        // iPad: show as popover, tap outside to dismiss
        [self showPopoverWithViewController:self.userProfileNavigationController contentSize:CGSizeMake(320, 454) sender:sender];
    } else {
        // iPhone: show as sheet with grabber, no Close button needed
        navController.modalPresentationStyle = UIModalPresentationPageSheet;
        if (navController.sheetPresentationController) {
            navController.sheetPresentationController.prefersGrabberVisible = YES;
        }
        [self.feedsNavigationController presentViewController:navController animated:YES completion:nil];
    }

}

- (void)pushUserProfile {
    UserProfileViewController *userProfileView = [[UserProfileViewController alloc] init];

    userProfileView.navigationItem.title = self.activeUserProfileName;
    userProfileView.navigationItem.backBarButtonItem.title = self.activeUserProfileName;
    [userProfileView getUserProfile];
    if (self.modalNavigationController.view.window == nil) {
        [self.userProfileNavigationController showViewController:userProfileView sender:self];
    } else {
        [self.modalNavigationController showViewController:userProfileView sender:self];
    };
    
}

- (void)hideUserProfileModal {
    if (!self.isPhone) {
        [self hidePopover];
    } else {
        [self.feedsNavigationController dismissViewControllerAnimated:YES completion:nil];
    }
}

- (void)resizePreviewSize {
    [feedsViewController resizePreviewSize];
}

- (void)resizeFontSize {
    [feedsViewController resizeFontSize];
}

- (void)popToRootWithCompletion:(void (^)(void))completion {
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    [self showColumn:UISplitViewControllerColumnPrimary debugInfo:@"popToRootWithCompletion" animated:YES];

    if (!completion) return;

    // NewsBlurAppDelegate.m waits for navigation, independent of repeating loading or toolbar animations.
    id<UIViewControllerTransitionCoordinator> coordinator = self.detailViewController.isCompact ?
        self.feedsNavigationController.transitionCoordinator : self.splitViewController.transitionCoordinator;
    __block BOOL completed = NO;
    void (^completeOnce)(void) = ^{
        if (completed) return;
        completed = YES;
        completion();
    };
    if (![coordinator animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
        completeOnce();
    }]) {
        completeOnce();
    }
}

- (void)showColumn:(UISplitViewControllerColumn)column debugInfo:(NSString *)debugInfo animated:(BOOL)animated {
    NSLog(@"⚠️ show column for %@: split view controller: %@ split nav: %@; split controllers: %@; detail controller: %@; detail nav: %@; detail nav controllers: %@", debugInfo, self.splitViewController, self.splitViewController.navigationController, self.splitViewController.viewControllers, self.detailViewController, self.detailViewController.navigationController, self.detailViewController.navigationController.viewControllers);

    [self.detailViewController showColumn:column animated:animated];

    NSLog(@"...shown");
}

- (void)showPremiumDialog {
    [self showPremiumDialogScrollTo:PremiumTierPremium];
}

// NewsBlurAppDelegate.m reads the tier flags from /reader/feeds (FeedsObjCViewController.m) and from
// /profile/save_ios_receipt (PremiumManager.m). Premium Archive Extra is Premium Archive with more Listen time,
// so an Extra subscriber passes every Archive check.
- (void)updatePremiumTiersFromProfile:(NSDictionary *)profile {
    self.isPremium = [[profile objectForKey:@"is_premium"] integerValue] == 1;
    self.isPremiumArchiveExtra = [[profile objectForKey:@"is_archive_extra"] integerValue] == 1;
    self.isPremiumArchive = [[profile objectForKey:@"is_archive"] integerValue] == 1 || self.isPremiumArchiveExtra;
    self.isPremiumPro = [[profile objectForKey:@"is_pro"] integerValue] == 1;
    id premiumExpire = [profile objectForKey:@"premium_expire"];
    if (premiumExpire && ![premiumExpire isKindOfClass:[NSNull class]] && premiumExpire != 0) {
        self.premiumExpire = [premiumExpire integerValue];
    }
}

- (BOOL)isTimelessReadsVisible {
    if (!self.isStaff) {
        return NO;
    }
    NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
    if ([prefs objectForKey:@"show_timeless_reads"] != nil &&
        ![prefs boolForKey:@"show_timeless_reads"]) {
        return NO;
    }
    return YES;
}

- (void)showPremiumDialogForArchive {
    [self showPremiumDialogScrollTo:PremiumTierArchive];
}

- (void)showPremiumDialogForArchiveExtra {
    [self showPremiumDialogScrollTo:PremiumTierArchiveExtra];
}

- (void)showPremiumDialogForPro {
    [self showPremiumDialogScrollTo:PremiumTierPro];
}

// NewsBlurAppDelegate.m opens the premium screen with its "For teams" row in view (TeamCallouts.swift).
- (void)showPremiumDialogForTeams {
    [self showPremiumDialogScrollTo:PremiumTierTeams];
}

- (void)showPremiumDialogScrollTo:(PremiumTier)section {
    if (self.premiumNavigationController == nil) {
        self.premiumNavigationController = [[UINavigationController alloc]
                                            initWithRootViewController:self.premiumViewController];
    }
    self.premiumNavigationController.navigationBarHidden = YES;

    [self.premiumViewController configureForSection:section];

    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    premiumNavigationController.modalPresentationStyle = UIModalPresentationPageSheet;
    if (premiumNavigationController.sheetPresentationController) {
        [WindowLightSheetHelper configureLargeSheet:premiumNavigationController.sheetPresentationController];
    }
    [self.splitViewController presentViewController:premiumNavigationController animated:YES completion:nil];
    [self.premiumViewController.view setNeedsLayout];
}

// NewsBlurAppDelegate.m opens the AI credits screen (AICreditsView.swift) from the settings menu and the trainer's AI
// sections, replacing whatever sheet or popover is showing. startingSetup goes straight on to Stripe checkout for usage
// billing, which AICreditsView.swift only does while UsageBillingFeature.swift lets the app open Stripe.
- (void)showAICreditsDialogStartingSetup:(BOOL)startingSetup {
    UIViewController *credits = [AICreditsViewController makePresentableWithStartingSetup:startingSetup];
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    [self.splitViewController presentViewController:credits animated:YES completion:nil];
}

- (void)updateSplitBehavior:(BOOL)refresh {
    if (self.detailViewController.isDuoFullscreenReader) {
        [self.detailViewController updateDuoFullscreenSplitBehavior];
        return;
    }
    if (self.detailViewController.isBrowsingDuoSources) {
        // NewsBlurAppDelegate.m reserves the second Duo column for titles until an explicit story selection needs the reader.
        self.splitViewController.preferredSplitBehavior = UISplitViewControllerSplitBehaviorTile;
        self.splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneBesideSecondary;
        if (refresh) [self.storyPagesViewController refreshPages];
        return;
    }
    if (self.detailViewController.preservesExpandedFeedsReveal) {
        // NewsBlurAppDelegate.m refreshes source content without superseding the user's newer Feeds navigation.
        if (refresh) [self.storyPagesViewController refreshPages];
        return;
    }
    if (self.detailViewController.isDiscoverSitesVisible && !self.detailViewController.isPhoneOrCompact) {
        self.splitViewController.preferredSplitBehavior = UISplitViewControllerSplitBehaviorTile;
        self.splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneBesideSecondary;
        return;
    }
    NSString *behavior = self.detailViewController.behaviorString;
    
    if (self.detailViewController.storyTitlesOnLeft) {
        CGSize screenSize = self.splitViewController.view.bounds.size;
        if (screenSize.width <= 0) {
            screenSize = UIScreen.mainScreen.bounds.size;
        }

        StorySplitPreferredBehavior preferredBehavior = [StorySplitBehaviorDecision preferredBehaviorFor:behavior
                                                                                                   width:screenSize.width
                                                                                                  height:screenSize.height
                                                                                                   isMac:detailViewController.isMac];
        StorySplitPreferredDisplayMode preferredDisplayMode = [StorySplitBehaviorDecision preferredDisplayModeFor:behavior
                                                                                                             width:screenSize.width
                                                                                                            height:screenSize.height
                                                                                                             isMac:detailViewController.isMac];
        if (self.detailViewController.isPhone && !self.detailViewController.isPhoneOrCompact &&
            self.splitViewController.style == UISplitViewControllerStyleDoubleColumn &&
            (self.storiesCollection.activeFeed != nil || self.storiesCollection.activeFolder != nil) &&
            preferredBehavior == StorySplitPreferredBehaviorDisplace) {
            // NewsBlurAppDelegate.m preserves DetailViewController.swift's native Duo overlay for selected sources, leaving the empty launch layout unchanged.
            self.splitViewController.preferredDisplayMode = NBSplitDisplayModeFromDecision(preferredDisplayMode);
            self.splitViewController.preferredSplitBehavior = UISplitViewControllerSplitBehaviorOverlay;
        } else {
            self.splitViewController.preferredSplitBehavior = NBSplitBehaviorFromDecision(preferredBehavior);
            self.splitViewController.preferredDisplayMode = NBSplitDisplayModeFromDecision(preferredDisplayMode);
        }

        if (preferredDisplayMode == StorySplitPreferredDisplayModeTwoBesideSecondary &&
            !self.splitViewController.isCollapsed) {
            dispatch_async(dispatch_get_main_queue(), ^{
                [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
            });
        }
    } else {
        if ([behavior isEqualToString:@"overlay"]) {
            self.splitViewController.preferredSplitBehavior = UISplitViewControllerSplitBehaviorOverlay;
            self.splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneOverSecondary;
        } else {
            self.splitViewController.preferredSplitBehavior = UISplitViewControllerSplitBehaviorDisplace;
            self.splitViewController.preferredDisplayMode = UISplitViewControllerDisplayModeOneBesideSecondary;
        }
    }
    
    if (refresh) {
        [self.storyPagesViewController refreshPages];
    }

    dispatch_async(dispatch_get_main_queue(), ^{
        [self.detailViewController resetStoryTitlesRevealOverride];
        [self.detailViewController collapseFeedListIfNeededForStory];
    });
}

- (void)addSplitControlToMenuController:(MenuViewController *)menuViewController {
    NSString *preferenceKey = @"split_behavior";
#if TARGET_OS_MACCATALYST
    NSArray *titles = @[[NBLocalization text:@"Auto"], @"columns_triple.png", @"columns_double.png", [NBLocalization text:@"Full window"]];
#else
    NSArray *titles = @[[NBLocalization text:@"Auto"], @"columns_triple.png", @"columns_double.png", [NBLocalization text:@"Full screen"]];
#endif
    NSArray *values = @[@"auto", @"tile", @"displace", @"overlay"];
    
    [menuViewController addSegmentedControlWithTitles:titles values:values preferenceKey:preferenceKey selectionShouldDismiss:YES handler:^(NSUInteger selectedIndex) {
        [UIView animateWithDuration:0.5 animations:^{
            [self updateSplitBehavior:YES];
        }];
        [self.detailViewController updateLayoutWithReload:NO fetchFeeds:YES];
    }];
}

- (void)showPreferences {
    UIViewController *presenter = self.feedsNavigationController;
    BOOL presentsOverLogin = NO;
    if (self.isMac) {
        // NewsBlurAppDelegate.m keeps server settings reachable when full-screen login hides the reader.
        LoginViewController *login = self.loginViewController;
        if (login.viewIfLoaded.window && login.presentingViewController && !login.isBeingDismissed) {
            if (login.presentedViewController || login.isBeingPresented) {
                return;
            }
            presenter = login;
            presentsOverLogin = YES;
        } else if (!self.splitViewController.viewIfLoaded.window ||
                   self.splitViewController.presentedViewController) {
            return;
        }
    }

    [self hidePopover];

    [[NSUserDefaults standardUserDefaults] setObject:[NBLocalization text:@"Delete offline stories..."]
                                              forKey:@"offline_cache_empty_stories"];

    if (@available(iOS 15.0, *)) {
        PreferencesViewHostingController *swiftUIPrefs = [[PreferencesViewHostingController alloc] init];
        if (presentsOverLogin) {
            __weak NewsBlurAppDelegate *weakSelf = self;
            [swiftUIPrefs configureForLoginPresentation:^{
                NewsBlurAppDelegate *appDelegate = weakSelf;
                if (!appDelegate) {
                    return;
                }
                [appDelegate setCustomDomainPreference:[[NSUserDefaults standardUserDefaults] stringForKey:@"custom_domain"]];
                if ([appDelegate.loginViewController isKindOfClass:[OnboardingAccountViewController class]]) {
                    [(OnboardingAccountViewController *)appDelegate.loginViewController customServerDidChange];
                }
            }];
        }

        swiftUIPrefs.modalPresentationStyle = self.isMac ? UIModalPresentationFormSheet : UIModalPresentationPageSheet;
        if (self.isMac) {
            swiftUIPrefs.preferredContentSize = CGSizeMake(720.0, 800.0);
        }
        if (swiftUIPrefs.sheetPresentationController) {
            [WindowLightSheetHelper configureLargeSheet:swiftUIPrefs.sheetPresentationController];
        }

        [presenter presentViewController:swiftUIPrefs animated:YES completion:^{
            if (!presentsOverLogin) {
                [swiftUIPrefs configureDelegate:(id<PreferencesViewDelegate>)self.feedsViewController];
            }
            [[ThemeManager themeManager] addThemeGestureRecognizerToView:swiftUIPrefs.view];
        }];
    }
}

- (void)showKeyboardShortcuts {
    if (@available(iOS 15.0, *)) {
        KeyboardShortcutsHostingController *shortcutsVC = [[KeyboardShortcutsHostingController alloc] init];

        shortcutsVC.modalPresentationStyle = UIModalPresentationPageSheet;
        if (shortcutsVC.sheetPresentationController) {
            [WindowLightSheetHelper configureMediumSheet:shortcutsVC.sheetPresentationController];
        }

        // NewsBlurAppDelegate.m waits for the story settings popover before presenting its shortcuts dialog.
        [self hidePopoverAnimated:YES completion:^{
            [self.navigationControllerForPopover presentViewController:shortcutsVC animated:YES completion:^{
                [[ThemeManager themeManager] addThemeGestureRecognizerToView:shortcutsVC.view];
            }];
        }];
    }
}

- (void)showFeedChooserForOperation:(FeedChooserOperation)operation dashboardRiverId:(NSString *)dashboardRiverId {
    [self hidePopover];
    
    self.feedChooserViewController = [FeedChooserViewController new];
    self.feedChooserViewController.operation = operation;
    self.feedChooserViewController.dashboardRiverId = dashboardRiverId;
    
    UINavigationController *nav = [[UINavigationController alloc] initWithRootViewController:self.feedChooserViewController];
    
    self.modalNavigationController = nav;
    self.modalNavigationController.navigationBar.translucent = NO;

    nav.modalPresentationStyle = UIModalPresentationPageSheet;
    if (nav.sheetPresentationController) {
        [WindowLightSheetHelper configureLargeSheet:nav.sheetPresentationController];
    }

    [self.splitViewController presentViewController:modalNavigationController animated:YES completion:nil];
}

- (void)showMuteSites {
    [self showFeedChooserForOperation:FeedChooserOperationMuteSites dashboardRiverId:nil];
}

// NewsBlurAppDelegate.m opens Organize Sites on ReorganizeViewController.swift, whose "Reorganize with AI |
// Manually Organize" switch shows the AI tab first and FeedChooserViewController.m's organize mode as the other.
- (void)showOrganizeSites {
    [self hidePopover];

    FeedChooserViewController *manualViewController = [FeedChooserViewController new];
    manualViewController.operation = FeedChooserOperationOrganizeSites;
    self.feedChooserViewController = manualViewController;

    ReorganizeViewController *reorganizeViewController = [ReorganizeViewController new];
    reorganizeViewController.manualViewController = manualViewController;

    UINavigationController *nav = [[UINavigationController alloc] initWithRootViewController:reorganizeViewController];
    self.modalNavigationController = nav;
    self.modalNavigationController.navigationBar.translucent = NO;

    nav.modalPresentationStyle = UIModalPresentationPageSheet;
    if (nav.sheetPresentationController) {
        nav.sheetPresentationController.detents = @[UISheetPresentationControllerDetent.largeDetent];
        nav.sheetPresentationController.prefersGrabberVisible = YES;
        nav.sheetPresentationController.preferredCornerRadius = 12.0;
        // The review puts its list and sidebar side by side, so on iPad and Mac the sheet takes the window's width.
        if (!self.isPhone) {
            nav.sheetPresentationController.prefersPageSizing = NO;
        }
    }
    nav.preferredContentSize = CGSizeMake(1100, 820);

    [self.splitViewController presentViewController:modalNavigationController animated:YES completion:nil];
}

- (void)showWidgetSites {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:[NBLocalization text:@"Widgets"]
        message:[NBLocalization text:@"Touch and hold a NewsBlur widget, or right-click it on Mac, then choose Edit Widget. Choose a folder or site for each widget."]
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"OK"] style:UIAlertActionStyleDefault handler:nil]];
    [self.splitViewController presentViewController:alert animated:YES completion:nil];
}

- (void)showDashboardSites:(NSString *)selectedRiverId {
    [self showFeedChooserForOperation:FeedChooserOperationDashboardSites dashboardRiverId:selectedRiverId];
}

- (void)showFindFriends {
    [self hidePopover];
    
    FriendsListViewController *friendsBVC = [[FriendsListViewController alloc] init];
    UINavigationController *friendsNav = [[UINavigationController alloc] initWithRootViewController:friendsBVC];
    
    self.friendsListViewController = friendsBVC;
    self.modalNavigationController = friendsNav;
    self.modalNavigationController.navigationBar.translucent = NO;
    
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    self.modalNavigationController.modalPresentationStyle = UIModalPresentationPageSheet;
    if (self.modalNavigationController.sheetPresentationController) {
        [WindowLightSheetHelper configureLargeSheet:self.modalNavigationController.sheetPresentationController];
    }
    [self.splitViewController presentViewController:modalNavigationController animated:YES completion:nil];
    
    [self.friendsListViewController loadSuggestedFriendsList];
}

- (void)showSendTo:(UIViewController *)vc sender:(id)sender {
    [self showSendTo:vc sender:sender quotedText:nil];
}

- (void)showSendTo:(UIViewController *)vc sender:(id)sender quotedText:(NSString *)quotedText {
    NSString *authorName = [activeStory objectForKey:@"story_authors"];
    NSString *text = [activeStory objectForKey:@"story_content"];
    NSString *title = [[activeStory objectForKey:@"story_title"] stringByDecodingHTMLEntities];
    NSArray *images = [activeStory objectForKey:@"image_urls"];
    NSURL *url = [NSURL URLWithString:[activeStory objectForKey:@"story_permalink"]];
    NSString *feedId = [NSString stringWithFormat:@"%@", [activeStory objectForKey:@"story_feed_id"]];
    NSDictionary *feed = [self getFeed:feedId];
    NSString *feedTitle = [feed objectForKey:@"feed_title"];

    if ([activeStory objectForKey:@"original_text"]) {
        text = [activeStory objectForKey:@"original_text"];
    }

    return [self showSendTo:vc
                     sender:sender
                    withUrl:url
                 authorName:authorName
                       text:text
                      title:title
                  feedTitle:feedTitle
                     images:images
                 quotedText:quotedText];
}

- (void)showSendTo:(UIViewController *)vc sender:(id)sender
           withUrl:(NSURL *)url
        authorName:(NSString *)authorName
              text:(NSString *)text
             title:(NSString *)title
         feedTitle:(NSString *)feedTitle
            images:(NSArray *)images {
    [self showSendTo:vc
              sender:sender
             withUrl:url
          authorName:authorName
                text:text
               title:title
           feedTitle:feedTitle
              images:images
          quotedText:nil];
}

- (void)showSendTo:(UIViewController *)vc sender:(id)sender
           withUrl:(NSURL *)url
        authorName:(NSString *)authorName
              text:(NSString *)text
             title:(NSString *)title
         feedTitle:(NSString *)feedTitle
            images:(NSArray *)images
        quotedText:(NSString *)quotedText {
    if (url == nil) {
        return;
    }

    NSString *trimmedQuote = [quotedText stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    BOOL hasQuote = trimmedQuote.length > 0;

    if (text && !hasQuote) {
        NSString *maybeFeedTitle = feedTitle ? [NSString stringWithFormat:[NBLocalization text:@" via %@"], feedTitle] : @"";
        text = [NSString stringWithFormat:@"<html><body><br><br><hr style=\"border: none; overflow: hidden; height: 1px;width: 100%%;background-color: #C0C0C0;\"><br><a href=\"%@\">%@</a>%@<br>%@</body></html>", [url absoluteString], title, maybeFeedTitle, text];
    }

    NBActivityItemSource *activityItemSource = [[NBActivityItemSource alloc] initWithUrl:url
                                                                              authorName:authorName
                                                                                    text:text
                                                                                   title:title
                                                                               feedTitle:feedTitle
                                                                              quotedText:hasQuote ? trimmedQuote : nil];
    // NewsBlurAppDelegate.m omits the duplicate raw URL item when sharing a quote so Messages, Copy, Mail, and Notes get exact formatted text.
    NSArray *activityItems = hasQuote ? @[activityItemSource] : @[activityItemSource, url];

    NSMutableArray *appActivities = [[NSMutableArray alloc] init];
    if (TeamFeedList.shared.isOnTeam && activeStory) {
        // NewsBlurAppDelegate.m offers "Send to a teammate" in the Share sheet on both team and private sites (Step 17 Q10).
        [appActivities addObject:[[TeamSendToTeammateActivity alloc] initWithStory:activeStory]];
    }
    if (url && !hasQuote) [appActivities addObject:[[TUSafariActivity alloc] init]];
    if (url && !hasQuote) [appActivities addObject:[[ARChromeActivity alloc]
                                                    initWithCallbackURL:[NSURL URLWithString:@"newsblur://"]]];
    if (url && !hasQuote) [appActivities addObject:[[NBCopyLinkActivity alloc] init]];
    UIActivityViewController *activityViewController = [[UIActivityViewController alloc]
                                                        initWithActivityItems:activityItems
                                                        applicationActivities:appActivities];
    [activityViewController setTitle:title];
    [activityViewController setCompletionWithItemsHandler:^(NSString *activityType, BOOL completed, NSArray *returnedItems, NSError *activityError) {
        self.isPresentingActivities = NO;

        NSString *_completedString;
        NSLog(@"activityType: %@", activityType);
        if (!activityType) return;

        if ([activityType isEqualToString:UIActivityTypePostToTwitter]) {
            _completedString = @"Posted";
        } else if ([activityType isEqualToString:UIActivityTypePostToFacebook]) {
            _completedString = @"Posted";
        } else if ([activityType isEqualToString:UIActivityTypeMail]) {
            _completedString = @"Sent";
        } else if ([activityType isEqualToString:UIActivityTypeMessage]) {
            _completedString = @"Sent";
        } else if ([activityType isEqualToString:UIActivityTypeCopyToPasteboard]) {
            _completedString = @"Copied";
        } else if ([activityType isEqualToString:UIActivityTypeAirDrop]) {
            _completedString = @"Airdropped";
        } else if ([activityType isEqualToString:@"com.ideashower.ReadItLaterPro.AddToPocketExtension"]) {
            return;
        } else if ([activityType isEqualToString:@"TUSafariActivity"]) {
            return;
        } else if ([activityType isEqualToString:@"ARChromeActivity"]) {
            return;
        } else if ([activityType isEqualToString:@"NBCopyLinkActivity"]) {
            _completedString = @"Copied Link";
        } else {
            _completedString = @"Saved";
        }
        [MBProgressHUD hideHUDForView:vc.view animated:NO];
        if (completed) {
            UIView *host = vc.view;
            CGFloat bottomOffset = 14.0;
            UIColor *accent = nil;
            if ([vc isKindOfClass:[BaseViewController class]]) {
                BaseViewController *baseVC = (BaseViewController *)vc;
                host = [baseVC readerToastHostView] ?: vc.view;
                bottomOffset = [baseVC readerToastBottomOffset];
                accent = [baseVC readerToastAccentColor];
            }
            ReaderToastStyle style = [_completedString isEqualToString:@"Saved"]
                ? ReaderToastStyleSaved
                : ReaderToastStyleSuccess;
            // NewsBlurAppDelegate.m presents share-sheet completion in the unified 6F Top Band-Strip card.
            [ReaderToastCardView showInView:host
                                      title:_completedString ?: @""
                                   subtitle:nil
                                      style:style
                                accentColor:accent
                              cancelHandler:nil
                         showsDismissButton:NO
                           autoDismissAfter:1.35
                               bottomOffset:bottomOffset];
        }
    }];

    BOOL usesCompactPhonePresentation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    if (!usesCompactPhonePresentation) {
        BOOL fromPopover = [self hidePopoverAnimated:NO];
        // Configure popover BEFORE presenting so the anchor is applied on Catalyst
        activityViewController.modalPresentationStyle = UIModalPresentationPopover;
        UIPopoverPresentationController *popPC = activityViewController.popoverPresentationController;
        popPC.permittedArrowDirections = UIPopoverArrowDirectionAny;
        popPC.backgroundColor = UIColorFromLightDarkRGB(NEWSBLUR_WHITE_COLOR, 0x707070);

        if ([sender isKindOfClass:[UIBarButtonItem class]]) {
            popPC.barButtonItem = sender;
        } else if ([sender isKindOfClass:[NSValue class]]) {
            NSValue *value = (NSValue *)sender;
            if (strcmp(value.objCType, @encode(CGRect)) == 0) {
                popPC.sourceRect = [value CGRectValue];
                popPC.sourceView = self.storyPagesViewController.currentPage.webView ?: self.storyPagesViewController.view;
            } else {
                CGPoint pt = [value CGPointValue];
                popPC.sourceRect = CGRectMake(pt.x, pt.y, 1, 1);
                popPC.sourceView = self.storyPagesViewController.view;
            }
        } else if ([sender isKindOfClass:[UIView class]]) {
            UIView *senderView = (UIView *)sender;
            if (senderView.superview) {
                popPC.sourceRect = senderView.frame;
                popPC.sourceView = senderView.superview;
            } else {
                popPC.sourceRect = senderView.bounds;
                popPC.sourceView = senderView;
            }
        } else {
            popPC.sourceView = vc.view;
            popPC.sourceRect = CGRectMake(CGRectGetMidX(vc.view.bounds), CGRectGetMidY(vc.view.bounds), 1, 1);
        }
        UIViewController *presenter = self.splitViewController;
        while (presenter.presentedViewController != nil && !presenter.presentedViewController.isBeingDismissed) {
            presenter = presenter.presentedViewController;
        }
        [presenter presentViewController:activityViewController animated:!fromPopover completion:nil];
    } else {
        UIViewController *presenter = self.feedsNavigationController;
        while (presenter.presentedViewController != nil && !presenter.presentedViewController.isBeingDismissed) {
            presenter = presenter.presentedViewController;
        }
        [presenter presentViewController:activityViewController animated:YES completion:^{}];
    }
    self.isPresentingActivities = YES;
}

- (void)showShareView:(NSString *)type
            setUserId:(NSString *)userId
          setUsername:(NSString *)username
           setReplyId:(NSString *)replyId {
    [self showShareView:type setUserId:userId setUsername:username setReplyId:replyId sourceRect:nil quotedText:nil];
}

- (void)showShareView:(NSString *)type
            setUserId:(NSString *)userId
          setUsername:(NSString *)username
           setReplyId:(NSString *)replyId
           sourceRect:(NSValue *)sourceRectValue {
    [self showShareView:type setUserId:userId setUsername:username setReplyId:replyId sourceRect:sourceRectValue quotedText:nil];
}

- (void)showShareView:(NSString *)type
            setUserId:(NSString *)userId
          setUsername:(NSString *)username
           setReplyId:(NSString *)replyId
           sourceRect:(NSValue *)sourceRectValue
           quotedText:(NSString *)quotedText {
    // NewsBlurAppDelegate.m presents S10 undimmed Story Share slide-over via StoryShareSlideOverPresenter.swift.
    [[StoryShareSlideOverPresenter shared] presentForAppDelegate:self
                                                            type:type
                                                          userId:userId
                                                        username:username
                                                         replyId:replyId
                                                      quotedText:quotedText];
}

- (void)hideShareView:(BOOL)resetComment {
    if (resetComment) {
        self.shareViewController.commentField.text = @"";
        self.shareViewController.currentType = nil;
        if ([self.shareViewController respondsToSelector:@selector(setQuotedText:)]) {
            self.shareViewController.quotedText = nil;
        }
    }

    if (!self.showingSafariViewController) {
        if ([[StoryShareSlideOverPresenter shared] isFloatingOverlayVisibleFor:self.shareViewController]) {
            [[StoryShareSlideOverPresenter shared] dismissFloatingOverlayWithAnimated:YES];
        }
        // NewsBlurAppDelegate.m only closes the share composer; story preparation must leave other dialogs open.
        if (self.shareViewController.presentingViewController &&
            self.shareViewController.modalPresentationStyle == UIModalPresentationPopover) {
            [self.shareViewController dismissViewControllerAnimated:YES completion:nil];
        } else if (self.shareViewController && self.shareNavigationController.presentingViewController &&
                   [self.shareNavigationController.viewControllers containsObject:self.shareViewController]) {
            [self.shareNavigationController dismissViewControllerAnimated:YES completion:nil];
        }
        [self.shareViewController.commentField resignFirstResponder];
    }
}

- (void)resetShareComments {
    [shareViewController clearComments];
}

#pragma mark -
#pragma mark Menus

- (void)buildMenuWithBuilder:(id<UIMenuBuilder>)builder {
    [super buildMenuWithBuilder:builder];
}

#pragma mark -
#pragma mark View Management

- (void)prepareViewControllers {
    self.appDelegate = self;
    self.splitViewController = (SplitViewController *)self.window.rootViewController;
    
    NSArray <UIViewController *> *splitChildren = self.splitViewController.viewControllers;
    
    if (splitChildren.count < 2) {
        NSLog(@"Missing split view controllers: %@", splitChildren);  // log
        return;
    }
    
    self.splitViewController.showsSecondaryOnlyButton = YES;
    
    self.feedsNavigationController = (UINavigationController *)splitChildren[0];
    self.feedsViewController = self.feedsNavigationController.viewControllers.firstObject;
    self.detailNavigationController = (UINavigationController *)splitChildren[1];
    self.detailViewController = self.detailNavigationController.viewControllers.firstObject;
    self.activitiesViewController = [ActivitiesViewController new];
    self.friendsListViewController = [FriendsListViewController new];
    self.storyDetailViewController = [StoryDetailViewController new];
    self.loginViewController = [OnboardingAccountViewController new];
    self.addSiteViewController = [AddSiteViewController new];
    self.moveSiteViewController = [MoveSiteViewController new];
    self.trainerViewController = [TrainerViewController new];
    self.notificationsViewController = [NotificationsViewController new];
    self.shareViewController = [ShareViewController new];
    self.fontSettingsViewController = [FontSettingsViewController new];
    self.userProfileViewController = [UserProfileViewController new];
    self.premiumViewController = [PremiumViewController new];
    self.firstTimeUserViewController = [FirstTimeUserViewController new];
    self.firstTimeUserAddSitesViewController = [FirstTimeUserAddSitesViewController new];
    self.firstTimeUserAddFriendsViewController = [FirstTimeUserAddFriendsViewController new];
    self.firstTimeUserAddNewsBlurViewController = [FirstTimeUserAddNewsBlurViewController new];

    NSUserDefaults *preferences = NSUserDefaults.standardUserDefaults;
    BOOL restoredDuoFullscreen = [self.detailViewController restoreDuoFullscreenReaderForAccount:[preferences stringForKey:@"active_username"]];
    if (restoredDuoFullscreen && !self.pendingNotificationStory && !self.pendingDailyBriefingStoryHash &&
        !self.inFindingStoryMode && !self.tryFeedFeedId &&
        [self.pendingFolder isEqualToString:[preferences stringForKey:@"app_opening"]]) {
        // NewsBlurAppDelegate.m starts restored fullscreen at Feeds, while explicit notification and deep-link requests keep their destinations.
        self.pendingFolder = nil;
    }
    
    [self updateSplitBehavior:NO];
    
    [window makeKeyAndVisible];
    
    [[ThemeManager themeManager] prepareForWindow:self.window];
    
    [feedsViewController view];
    [feedsViewController loadOfflineFeeds:NO];
    
    [self.detailViewController view];
    
    [[UIMenuSystem mainSystem] setNeedsRebuild];
}

- (FeedDetailViewController *)feedDetailViewController {
    return self.detailViewController.feedDetailViewController;
}

- (StoryPagesViewController *)storyPagesViewController {
    return self.detailViewController.storyPagesViewController;
}

- (void)showLogin {
    [self resetFeedSubscriptionForAccountChange];
    // NewsBlurAppDelegate.m closes the realtime socket so the next account never hears this one's updates.
    [RealtimeUpdates.shared stop];
    // NewsBlurAppDelegate.m stops a story being read aloud so it can't carry over to the next account.
    [ListenStoryBridge stopForAccountChange];
    [ReaderAppearance resetForAccountChange];
    [[TimelessReadsStore shared] resetForAccountChange];
    [self.detailViewController resetDiscoveryForAccountChange];
    if (self.loginViewController.view.window != nil) {
        return;
    }
    
    self.dictFeeds = nil;
    self.dictSocialFeeds = nil;
    self.dictSavedStoryTags = nil;
    self.dictSavedStoryFeedCounts = nil;
    self.dictFolders = nil;
    self.dictFoldersArray = nil;
    self.notificationFeedIds = nil;
    self.userActivitiesArray = nil;
    self.userInteractionsArray = nil;
    self.dictUnreadCounts = nil;
    self.dictTextFeeds = nil;
    self.isStaff = NO;
    [[NSUserDefaults standardUserDefaults] removeObjectForKey:@"is_staff"];
    
    [self popToRootWithCompletion:^{
        [self.feedsViewController.feedTitlesTable reloadData];
        [self.feedsViewController resetToolbar];
        
        [self.activitiesViewController.interactionsModule.interactionsTable reloadData];
        [self.activitiesViewController.activitiesModule.activitiesTable reloadData];
        
        NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
        [userPreferences setInteger:-1 forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        self.loginViewController.modalPresentationStyle = UIModalPresentationFullScreen;
        
        if (self.feedsNavigationController.isViewLoaded && self.feedsNavigationController.view.window) {
            if ([self.feedsNavigationController visibleViewController] == self.loginViewController) {
                NSLog(@"Already showing login!");
                return;
            }
            [self.feedsNavigationController presentViewController:self.loginViewController animated:NO completion:nil];
        }
    }];
}

- (void)showFirstTimeUser {
    if (self.ftuxNavigationController.presentingViewController) return;
    //    [self.feedsViewController changeToAllMode];
    
    UINavigationController *ftux = [[UINavigationController alloc] initWithRootViewController:[OnboardingViewController new]];
    
    self.ftuxNavigationController = ftux;
    self.ftuxNavigationController.navigationBar.translucent = NO;
    
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    // NewsBlurAppDelegate.m keeps import and discovery dismissible over the current reader.
    self.ftuxNavigationController.modalPresentationStyle = self.isPhone ? UIModalPresentationPageSheet : UIModalPresentationFormSheet;
    self.ftuxNavigationController.preferredContentSize = CGSizeMake(760, 900);
    self.ftuxNavigationController.sheetPresentationController.prefersGrabberVisible = YES;
    [self.splitViewController presentViewController:self.ftuxNavigationController animated:YES completion:nil];
    
}

- (void)showMoveSite {
    UINavigationController *navController = self.feedsNavigationController;
    
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    moveSiteViewController.modalPresentationStyle = UIModalPresentationFormSheet;
    [navController presentViewController:moveSiteViewController animated:YES completion:nil];
}

- (void)openTrainSite {
    [self hidePopover];
    // Needs a delay because the menu will close the popover.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 0.01 * NSEC_PER_SEC),
                   dispatch_get_main_queue(), ^{
        [self
         openTrainSiteWithFeedLoaded:YES
         from:self.feedDetailViewController.settingsBarButton];
    });
}

- (void)openTrainSiteWithFeedLoaded:(BOOL)feedLoaded from:(id)sender {
    UINavigationController *navController = self.feedsNavigationController;
    trainerViewController.isStoryTrainer = NO;
    trainerViewController.isFeedLoaded = feedLoaded;
    [trainerViewController reload];
    
    BOOL usesCompactPhonePresentation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    if (!usesCompactPhonePresentation) {
        // NewsBlurAppDelegate.m preserves a trainer's existing navigation parent when reopening after a fold.
        UIViewController *presentation = self.trainNavigationController ?: self.trainerViewController;
        [self showPopoverWithViewController:presentation contentSize:CGSizeMake(500, 630) sender:sender];
    } else {
        if (self.trainNavigationController == nil) {
            self.trainNavigationController = [[UINavigationController alloc]
                                              initWithRootViewController:self.trainerViewController];
        }
        self.trainNavigationController.navigationBarHidden = YES;
        self.trainNavigationController.modalPresentationStyle = UIModalPresentationPageSheet;

        UISheetPresentationController *sheet = self.trainNavigationController.sheetPresentationController;
        [WindowLightSheetHelper configureMediumSheet:sheet];

        [navController presentViewController:self.trainNavigationController animated:YES completion:nil];
    }
}

- (void)openTrainStory:(id)sender {
    [self openTrainStory:sender hiddenText:nil];
}

- (void)openTrainStory:(id)sender hiddenText:(NSString *)text {
    UINavigationController *navController = self.feedsNavigationController;
    [trainerViewController beginStoryTrainingWithHiddenText:text];

    BOOL usesCompactPhonePresentation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    if (!usesCompactPhonePresentation) {
        UIViewController *presentation = self.trainNavigationController ?: self.trainerViewController;
        [self showPopoverWithViewController:presentation contentSize:CGSizeMake(500, 630) sender:sender];
    } else {
        // Dismiss any existing presented controller (e.g. font settings popover adapted to modal on iPhone)
        void (^presentTrainer)(void) = ^{
            if (self.trainNavigationController == nil) {
                self.trainNavigationController = [[UINavigationController alloc]
                                                  initWithRootViewController:self.trainerViewController];
            }
            self.trainNavigationController.navigationBarHidden = YES;
            self.trainNavigationController.modalPresentationStyle = UIModalPresentationPageSheet;

            UISheetPresentationController *sheet = self.trainNavigationController.sheetPresentationController;
            [WindowLightSheetHelper configureMediumSheet:sheet];

            [navController presentViewController:self.trainNavigationController animated:YES completion:nil];
        };

        if (navController.presentedViewController) {
            [navController.presentedViewController dismissViewControllerAnimated:NO completion:presentTrainer];
        } else {
            presentTrainer();
        }
    }
}

- (void)openAskAIDialog:(NSDictionary *)story {
    if (@available(iOS 15.0, *)) {
        UINavigationController *navController = self.feedsNavigationController;
        AskAIViewController *askAIViewController = [[AskAIViewController alloc] initWithStory:story];
        UINavigationController *askAINavController = [[UINavigationController alloc] initWithRootViewController:askAIViewController];

        askAINavController.modalPresentationStyle = UIModalPresentationPageSheet;

        // Configure navigation bar to be hidden - we don't need the title bar
        askAINavController.navigationBarHidden = YES;

        UISheetPresentationController *sheet = askAINavController.sheetPresentationController;
        [WindowLightSheetHelper configureSheet:sheet halfHeight:YES undimmedMedium:YES scrollsExpand:NO];

        [navController presentViewController:askAINavController animated:YES completion:^{
            // Add tap gesture to container view to dismiss on tap outside sheet (iOS only)
            UIView *containerView = askAINavController.presentationController.containerView;
            if (containerView && !self.isMac) {
                UITapGestureRecognizer *tapToDismiss = [[UITapGestureRecognizer alloc]
                    initWithTarget:self
                    action:@selector(dismissAskAIOnTap:)];
                tapToDismiss.cancelsTouchesInView = NO;
                tapToDismiss.delegate = (id<UIGestureRecognizerDelegate>)self;
                [containerView addGestureRecognizer:tapToDismiss];
            }
        }];
    } else {
        // iOS 14 fallback - show alert that feature requires iOS 15
        UIAlertController *alert = [UIAlertController alertControllerWithTitle:[NBLocalization text:@"Ask AI"]
                                                                       message:[NBLocalization text:@"This feature requires iOS 15 or later."]
                                                                preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"OK"] style:UIAlertActionStyleDefault handler:nil]];
        [self.feedsNavigationController presentViewController:alert animated:YES completion:nil];
    }
}

- (void)openAskAIDialog:(NSDictionary *)story sourceRect:(NSValue *)sourceRectValue {
    if (@available(iOS 15.0, *)) {
        CGRect sourceRect = [sourceRectValue CGRectValue];

        // On iPad/Mac with valid coordinates, show as popover anchored to the Ask AI button
        if (!self.isPhone && !CGRectIsEmpty(sourceRect)) {
            AskAIViewController *askAIVC = [[AskAIViewController alloc] initWithStory:story];
            askAIVC.modalPresentationStyle = UIModalPresentationPopover;
            askAIVC.preferredContentSize = CGSizeMake(500, 480);

            // Set up popover presentation
            UIPopoverPresentationController *popover = askAIVC.popoverPresentationController;
            popover.delegate = self;
            popover.sourceView = self.storyPagesViewController.currentPage.webView;
            popover.sourceRect = sourceRect;
            popover.permittedArrowDirections = UIPopoverArrowDirectionAny;

            [self.navigationControllerForPopover presentViewController:askAIVC animated:YES completion:nil];
        } else {
            // On iPhone or if no coordinates, use the existing sheet presentation
            [self openAskAIDialog:story];
        }
    } else {
        [self openAskAIDialog:story];
    }
}

- (void)presentDiscoverFeedsController:(DiscoverFeedsViewController *)discoverVC sourceView:(UIView *)sourceView API_AVAILABLE(ios(15.0)) {
    UINavigationController *presenter = self.navigationControllerForPopover;
    CGSize presenterSize = presenter.view.bounds.size;
    BOOL phoneLandscape = self.isPhone && presenterSize.width > presenterSize.height;

    if (!self.isPhone || phoneLandscape) {
        StoryTitlesHeaderBar *header = self.feedDetailViewController.storyTitlesHeaderBar;
        UIView *anchorView = sourceView;
        CGRect anchorRect = sourceView.bounds;
        UIPopoverArrowDirection arrows = UIPopoverArrowDirectionAny;
        if (sourceView.window && [sourceView isDescendantOfView:header.headerContainer]) {
            // NewsBlurAppDelegate.m anchors Related Sites outside the glass so the footer stays available for dismissal.
            anchorView = header.headerContainer;
            CGRect buttonRect = [sourceView convertRect:sourceView.bounds toView:anchorView];
            CGFloat anchorY = header.usesFloatingBottomBar
                ? [header popoverSourceRectFor:anchorView].origin.y
                : CGRectGetMaxY(buttonRect) + 8;
            anchorRect = CGRectMake(CGRectGetMinX(buttonRect), anchorY, CGRectGetWidth(buttonRect), 1);
            arrows = header.usesFloatingBottomBar ? UIPopoverArrowDirectionDown : UIPopoverArrowDirectionUp;
        } else if (!sourceView.window) {
            anchorView = presenter.view;
            anchorRect = CGRectMake(CGRectGetMidX(anchorView.bounds), CGRectGetMaxY(anchorView.bounds) - 16, 1, 1);
        }
        [self showPopoverWithViewController:discoverVC contentSize:CGSizeMake(500, 550) sourceView:anchorView sourceRect:anchorRect permittedArrowDirections:arrows];
        return;
    }

    UINavigationController *discoverNavController = [[UINavigationController alloc] initWithRootViewController:discoverVC];
    discoverNavController.modalPresentationStyle = UIModalPresentationPageSheet;
    discoverNavController.navigationBarHidden = YES;
    discoverNavController.preferredContentSize = CGSizeMake(500, 550);

    UISheetPresentationController *sheet = discoverNavController.sheetPresentationController;
    [WindowLightSheetHelper configureMediumSheet:sheet];
    // NewsBlurAppDelegate.m keeps an already-open portrait sheet dismissible when the phone rotates.
    sheet.prefersEdgeAttachedInCompactHeight = YES;
    sheet.widthFollowsPreferredContentSizeWhenEdgeAttached = YES;

    [presenter presentViewController:discoverNavController animated:YES completion:nil];
}

- (void)openDiscoverFeedsDialog:(NSString *)feedId {
    [self openDiscoverFeedsDialogFromSettingsButton:feedId];
}

- (void)openDiscoverFeedsDialogFromSettingsButton:(NSString *)feedId {
    [self openDiscoverFeedsDialogFromSettingsButton:feedId sourceView:self.feedDetailViewController.storyTitlesHeaderBar.discoverPill];
}

- (void)openDiscoverFeedsDialogFromSettingsButton:(NSString *)feedId sourceView:(UIView *)sourceView {
    if (@available(iOS 15.0, *)) {
        DiscoverFeedsViewController *discoverVC = [[DiscoverFeedsViewController alloc] initWithFeedId:feedId];
        [self presentDiscoverFeedsController:discoverVC sourceView:sourceView];
    }
}

- (void)openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:(NSArray *)feedIds {
    [self openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:feedIds sourceView:self.feedDetailViewController.storyTitlesHeaderBar.discoverPill];
}

- (void)openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:(NSArray *)feedIds sourceView:(UIView *)sourceView {
    if (@available(iOS 15.0, *)) {
        NSMutableArray *feedIdStrings = [NSMutableArray array];
        for (id feedId in feedIds) {
            [feedIdStrings addObject:[NSString stringWithFormat:@"%@", feedId]];
        }
        DiscoverFeedsViewController *discoverVC = [[DiscoverFeedsViewController alloc] initWithFeedIds:feedIdStrings];
        [self presentDiscoverFeedsController:discoverVC sourceView:sourceView];
    }
}

- (void)openDiscoverFeedsDialogWithFeedIds:(NSArray *)feedIds {
    [self openDiscoverFeedsDialogFromSettingsButtonWithFeedIds:feedIds];
}

- (void)openAddSiteWithFeedAddress:(NSString *)feedAddress {
    if (@available(iOS 16.0, *)) {
        AddSiteSheetViewController *addSiteVC = [[AddSiteSheetViewController alloc] init];
        addSiteVC.initialFeedAddress = feedAddress;
        addSiteVC.onSuccess = ^{
            [self reloadFeedsView:NO];
        };

        UINavigationController *nav = [[UINavigationController alloc] initWithRootViewController:addSiteVC];
        nav.modalPresentationStyle = UIModalPresentationPageSheet;
        nav.navigationBarHidden = YES;

        UISheetPresentationController *sheet = nav.sheetPresentationController;
        [addSiteVC setSheetController:sheet];

        [self.feedsNavigationController presentViewController:nav animated:YES completion:nil];
    }
}

- (void)openDiscoverSitesView {
    if (@available(iOS 15.0, *)) {
        if (self.detailViewController.canReturnToDiscoverSites) {
            [self.detailViewController returnToDiscoverSites];
            return;
        }
        DiscoverSitesViewController *discoverVC = [[DiscoverSitesViewController alloc] init];

        [self.detailViewController showDiscoverSites:discoverVC];
    }
}

- (void)dismissAskAIOnTap:(UITapGestureRecognizer *)gesture {
    UIViewController *presentedVC = self.feedsNavigationController.presentedViewController;
    if (!presentedVC) {
        presentedVC = self.splitViewController.presentedViewController;
    }
    if (presentedVC) {
        [presentedVC dismissViewControllerAnimated:YES completion:nil];
    }
}

- (BOOL)gestureRecognizer:(UIGestureRecognizer *)gestureRecognizer shouldReceiveTouch:(UITouch *)touch {
    // Only allow the tap if it's outside the presented sheet view
    UIViewController *presentedVC = self.feedsNavigationController.presentedViewController;
    if (presentedVC && presentedVC.view) {
        CGPoint location = [touch locationInView:presentedVC.view];
        // If touch is inside the sheet's view bounds, don't receive it
        if (CGRectContainsPoint(presentedVC.view.bounds, location)) {
            return NO;
        }
    }
    return YES;
}

- (void)openNotificationsWithFeed:(NSString *)feedId {
    [self hidePopover];
    // Needs a delay because the menu will close the popover.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 0.01 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        [self openNotificationsWithFeed:feedId sender:self.feedDetailViewController.settingsBarButton];
    });
}

- (void)openNotificationsWithFeed:(NSString *)feedId sender:(id)sender {
    UINavigationController *navController = self.feedsNavigationController;
    self.notificationsViewController.feedId = feedId;
    
    BOOL usesCompactPhonePresentation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    if (!usesCompactPhonePresentation) {
        // NewsBlurAppDelegate.m reuses a compact notification sheet's wrapper as the expanded popover owner.
        UIViewController *presentation = self.notificationsNavigationController ?: self.notificationsViewController;
        [self showPopoverWithViewController:presentation contentSize:CGSizeMake(420, 382) sender:sender];
    } else {
        if (self.notificationsNavigationController == nil) {
            self.notificationsNavigationController = [[UINavigationController alloc]
                                                      initWithRootViewController:self.notificationsViewController];
        }
        self.notificationsNavigationController.navigationBarHidden = YES;
        self.notificationsNavigationController.modalPresentationStyle = UIModalPresentationPageSheet;

        UISheetPresentationController *sheet = self.notificationsNavigationController.sheetPresentationController;
        [WindowLightSheetHelper configureMediumSheet:sheet];

        [navController presentViewController:self.notificationsNavigationController animated:YES completion:nil];
    }
}

- (void)updateNotifications:(NSDictionary *)params feed:(NSString *)feedId {
    // NewsBlurAppDelegate.m sends own=1 with every save: the channels and filter are the person's own setting. On a
    // site team rules reach them on, that setting is saved apart from what the rules send (TeamNotifyYours.swift).
    params = [TeamNotifyOwn ownParameters:params];
    if ([TeamNotifyOwn saveOnTeamSite:params feedId:feedId failed:^(NSString *message) {
        [self.notificationsViewController informError:message];
    }]) return;
    NSString *urlString = [NSString stringWithFormat:@"%@/notifications/feed/",
                           self.url];
    NSMutableDictionary *feed = [[self.dictFeeds objectForKey:feedId] mutableCopy];
    
    [feed setObject:params[@"notification_types"] forKey:@"notification_types"];
    [feed setObject:params[@"notification_filter"] forKey:@"notification_filter"];
    // NewsBlurAppDelegate.m keeps How often as chosen (NotificationFrequency.swift). With every channel off the server
    // deletes the setting, its frequency included, so the site reads Immediately again.
    if (params[@"notification_frequency"]) {
        [feed setObject:params[@"notification_frequency"] forKey:@"notification_frequency"];
    } else if (![params[@"notification_types"] count]) {
        [feed removeObjectForKey:@"notification_frequency"];
    }
    
    [self.dictFeeds setObject:feed forKey:feedId];
    
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSLog(@"Saved notifications %@: %@", feedId, params);
        [self checkForFeedNotifications];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed to save notifications: %@", params);
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self.notificationsViewController informError:error statusCode:httpResponse.statusCode];
    }];
}

- (void)checkForFeedNotifications {
    NSMutableArray *foundNotificationFeedIds = [NSMutableArray array];
    // NewsBlurAppDelegate.m asks for the permission when a site sends to this app from any source, a team's rules
    // after the person's choices included (TeamNotifyYours.swift wantsPhonePermission).
    BOOL hasIOSNotifications = [TeamNotifyOwn wantsPhonePermission:self.dictFeeds.allValues];

    for (NSDictionary *feed in self.dictFeeds.allValues) {
        if (![feed isKindOfClass:[NSDictionary class]]) {
            continue;
        }

        NSArray *types = [feed objectForKey:@"notification_types"];
        if (types) {
            if ([types count]) {
                [foundNotificationFeedIds addObject:[feed objectForKey:@"id"]];
            }
        }
    }

    // NewsBlurAppDelegate.m reports this device once the feed list says who is signed in (NotificationDevice.swift).
    [NotificationDevice.shared signedIn];
    if (hasIOSNotifications) {
        [self registerForRemoteNotifications];
    }
    
    self.notificationFeedIds = [foundNotificationFeedIds sortedArrayUsingComparator:^NSComparisonResult(id  _Nonnull obj1, id  _Nonnull obj2) {
        NSString *feed1Title = [[[self.dictFeeds objectForKey:[NSString stringWithFormat:@"%@", obj1]] objectForKey:@"feed_title"] lowercaseString];
        NSString *feed2Title = [[[self.dictFeeds objectForKey:[NSString stringWithFormat:@"%@", obj2]] objectForKey:@"feed_title"] lowercaseString];
        
        return [feed1Title compare:feed2Title];
    }];
}

- (void)openStatisticsWithFeed:(NSString *)feedId sender:(id)sender {
    feedId = [self feedIdWithoutSearchQuery:feedId];
    NSString *urlString = [NSString stringWithFormat:@"%@/rss_feeds/statistics_embedded/%@", self.url, feedId];
    NSURL *url = [NSURL URLWithString:urlString];
    NSDictionary *feed = self.dictFeeds[feedId];
    NSString *title = feed[@"feed_title"];
    
    [self showInAppBrowser:url withCustomTitle:title fromSender:sender];
}

- (void)openUserTagsStory:(id)sender {
    if (!self.userTagsViewController) {
        self.userTagsViewController = [[UserTagsViewController alloc] init];
    }
    
    [self.userTagsViewController view]; // Force viewDidLoad
    CGRect frame = [sender CGRectValue];
    [self showPopoverWithViewController:self.userTagsViewController contentSize:CGSizeMake(220, 382) sourceView:self.storyPagesViewController.view sourceRect:frame permittedArrowDirections:UIPopoverArrowDirectionUp | UIPopoverArrowDirectionDown];
}

#pragma mark - UIPopoverPresentationControllerDelegate

- (UIModalPresentationStyle)adaptivePresentationStyleForPresentationController:(UIPresentationController *)controller traitCollection:(UITraitCollection *)traitCollection {
    return UIModalPresentationNone;
}

- (void)presentationControllerDidDismiss:(UIPresentationController *)presentationController {
//    [self.feedsNavigationController.topViewController becomeFirstResponder];
}

#pragma mark - Network

- (void)cancelRequests {
    [self clearNetworkManager];
}

- (void)resetNetworkManagerForTesting {
    [self clearNetworkManager];
}

- (void)setCustomDomainForTesting:(NSString *)urlString {
    if (urlString.length) {
        self.customDomainOverrideForTesting = urlString;
    } else {
        self.customDomainOverrideForTesting = nil;
    }
    self.cachedURL = nil;
}

- (void)setNetworkProtocolClassesForTesting:(NSArray<Class> *)protocolClasses {
    _networkProtocolClassesForTesting = [protocolClasses copy];
}

- (void)replaceUnreadCountsForTesting:(NSArray<NSDictionary *> *)unreadRows {
    [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
        for (NSDictionary *row in unreadRows) {
            NSString *feedId = [NSString stringWithFormat:@"%@", row[@"feed_id"] ?: @""];
            NSNumber *positive = row[@"ps"] ?: @0;
            NSNumber *neutral = row[@"nt"] ?: @0;
            NSNumber *negative = row[@"ng"] ?: @0;

            [db executeUpdate:@"DELETE FROM unread_counts WHERE feed_id = ?", feedId];
            [db executeUpdate:@"INSERT INTO unread_counts (feed_id, ps, nt, ng) VALUES (?, ?, ?, ?)",
             feedId, positive, neutral, negative];
        }
    }];
}

- (void)clearNetworkManager {
    // NewsBlurAppDelegate.m walks a copy, since ending each operation removes it from networkBackgroundTasks.
    for (NSString *networkOperationIdentifier in self.networkBackgroundTasks.allKeys) {
        [self endNetworkOperation:networkOperationIdentifier];
    }
    
    self.networkBackgroundTasks = [NSMutableDictionary new];
    
    [networkManager invalidateSessionCancelingTasks:YES];

    NSURLSessionConfiguration *configuration = nil;
    if (self.networkProtocolClassesForTesting.count) {
        configuration = [NSURLSessionConfiguration ephemeralSessionConfiguration];
        configuration.protocolClasses = self.networkProtocolClassesForTesting;
    }

    networkManager = [[AFHTTPSessionManager alloc] initWithSessionConfiguration:configuration];
    networkManager.responseSerializer = [AFJSONResponseSerializer serializer];
    [networkManager.requestSerializer setCachePolicy:NSURLRequestReloadIgnoringLocalCacheData];

    // NewsBlurAppDelegate.m: a simulator build pointed at a local stack accepts its self-signed certificate
    // (DevelopmentServerTrust.swift answers no for every other host and outside the simulator).
    if ([DevelopmentServerTrust allowsUntrustedCertificatesForHost:self.host]) {
        AFSecurityPolicy *developmentPolicy = [AFSecurityPolicy defaultPolicy];
        developmentPolicy.allowInvalidCertificates = YES;
        developmentPolicy.validatesDomainName = NO;
        networkManager.securityPolicy = developmentPolicy;
    }
    
    NSString *currentVersion = [[[NSBundle mainBundle] infoDictionary]
                                objectForKey:@"CFBundleVersion"];
    NSString *UA;
    if (self.isMac) {
        UA = [NSString stringWithFormat:@"NewsBlur Mac App v%@", currentVersion];
    } else if (self.isVision) {
        UA = [NSString stringWithFormat:@"NewsBlur Vision App v%@", currentVersion];
    } else if (self.isPhone) {
        UA = [NSString stringWithFormat:@"NewsBlur iPhone App v%@", currentVersion];
    } else {
        UA = [NSString stringWithFormat:@"NewsBlur iPad App v%@", currentVersion];
    }
    [networkManager.requestSerializer setValue:UA forHTTPHeaderField:@"User-Agent"];
    [networkManager.requestSerializer setValue:[NBLocalization resolvedLanguage] forHTTPHeaderField:@"Accept-Language"];
}

- (NSString *)beginNetworkOperation {
    NSString *networkOperationIdentifier = [NSUUID UUID].UUIDString;
    
    UIBackgroundTaskIdentifier backgroundTaskIdentifier = [[UIApplication sharedApplication] beginBackgroundTaskWithExpirationHandler:^{
        [self endNetworkOperation:networkOperationIdentifier];
    }];
    
    if (backgroundTaskIdentifier != UIBackgroundTaskInvalid) {
        self.networkBackgroundTasks[networkOperationIdentifier] = @(backgroundTaskIdentifier);
    }
    
    return networkOperationIdentifier;
}

- (void)endNetworkOperation:(NSString *)networkOperationIdentifier {
    UIBackgroundTaskIdentifier identifier = self.networkBackgroundTasks[networkOperationIdentifier].integerValue;
    
    if (identifier != UIBackgroundTaskInvalid) {
        [[UIApplication sharedApplication] endBackgroundTask:identifier];
    }
    
    [self.networkBackgroundTasks removeObjectForKey:networkOperationIdentifier];
}

- (void)safelyInvokeTarget:(id _Nonnull)target withSelector:(SEL _Nullable)selector passingObject:(id _Nullable)object {
    if (selector == NULL) {
        return;
    }
    
    IMP imp = [target methodForSelector:selector];
    void (*func)(id, SEL, id _Nullable) = (void *)imp;
    func(target, selector, object);
}

- (void)GET:(NSString *)urlString
 parameters:(id)parameters
    success:(void (^)(NSURLSessionDataTask * _Nonnull, id _Nullable))success
    failure:(void (^)(NSURLSessionDataTask * _Nullable, NSError * _Nonnull))failure {
    NSString *networkOperationIdentifier = [self beginNetworkOperation];
    
    [networkManager GET:urlString parameters:parameters progress:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (success) {
            success(task, responseObject);
        }
        
        [self endNetworkOperation:networkOperationIdentifier];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (failure) {
            failure(task, error);
        }
        
        [self endNetworkOperation:networkOperationIdentifier];
    }];
}

- (NSURLSessionDataTask *)GETreturningTask:(NSString *)urlString
 parameters:(id)parameters
    success:(void (^)(NSURLSessionDataTask * _Nonnull, id _Nullable))success
    failure:(void (^)(NSURLSessionDataTask * _Nullable, NSError * _Nonnull))failure {
    NSString *networkOperationIdentifier = [self beginNetworkOperation];

    NSURLSessionDataTask *dataTask = [networkManager GET:urlString parameters:parameters progress:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (success) {
            success(task, responseObject);
        }

        [self endNetworkOperation:networkOperationIdentifier];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (failure) {
            failure(task, error);
        }

        [self endNetworkOperation:networkOperationIdentifier];
    }];

    return dataTask;
}

- (void)GET:(NSString *)urlString
 parameters:(id)parameters
     target:(id)target
    success:(SEL)success
    failure:(SEL)failure {
    [self GET:urlString parameters:parameters success:^(NSURLSessionDataTask * _Nonnull task, id _Nullable responseObject) {
        [self safelyInvokeTarget:target withSelector:success passingObject:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self safelyInvokeTarget:target withSelector:failure passingObject:error];
    }];
}

- (void)POST:(NSString *)urlString
  parameters:(id)parameters
     success:(void (^)(NSURLSessionDataTask * _Nonnull, id _Nullable))success
     failure:(void (^)(NSURLSessionDataTask * _Nullable, NSError * _Nonnull))failure {
    NSString *networkOperationIdentifier = [self beginNetworkOperation];
    
    [networkManager POST:urlString parameters:parameters progress:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (success) {
            success(task, responseObject);
        }
        
        [self endNetworkOperation:networkOperationIdentifier];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (failure) {
            failure(task, error);
        }
        
        [self endNetworkOperation:networkOperationIdentifier];
    }];
}

- (void)POST:(NSString *)urlString
  parameters:(id)parameters
      target:(id)target
     success:(SEL)success
     failure:(SEL)failure {
    [self POST:urlString parameters:parameters success:^(NSURLSessionDataTask * _Nonnull task, id _Nullable responseObject) {
        [self safelyInvokeTarget:target withSelector:success passingObject:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self safelyInvokeTarget:target withSelector:failure passingObject:error];
    }];
}

- (NSHTTPCookie *)sessionIdCookie {
    NSURL *url = [NSURL URLWithString:self.url];
    NSArray *cookies = [[NSHTTPCookieStorage sharedHTTPCookieStorage] cookiesForURL: url];
    
    for (NSHTTPCookie *cookie in cookies) {
        if ([cookie.name isEqualToString:@"newsblur_sessionid"]) {
            return cookie;
        }
    }
    
    return nil;
}

- (void)prepareWebView:(WKWebView *)webView completionHandler:(void (^)(void))completion {
    NSHTTPCookie *cookie = self.sessionIdCookie;
    
    if (cookie != nil) {
        [webView.configuration.websiteDataStore.httpCookieStore setCookie:cookie completionHandler:completion];
    } else if (completion) {
        completion();
    }
}

#pragma mark -

- (void)loadFolder:(NSString *)folder feedID:(NSString *)feedIdStr {
    feedIdStr = [self feedIdWithoutSearchQuery:feedIdStr];
    NSDictionary *feed;
    storiesCollection.isReadView = NO;
    storiesCollection.isWidgetView = NO;
    if ([self isSocialFeed:feedIdStr]) {
        feed = [dictSocialFeeds objectForKey:feedIdStr];
        storiesCollection.isSocialView = YES;
        storiesCollection.isSavedView = NO;
        storiesCollection.isHighlightsView = NO;
    } else if ([self isSavedFeed:feedIdStr]) {
        feed = [dictSavedStoryTags objectForKey:feedIdStr];
        storiesCollection.isSocialView = NO;
        storiesCollection.isSavedView = YES;
        BOOL isHighlights = feed
            ? [[feed objectForKey:@"is_highlights"] boolValue]
            : [feedIdStr isEqualToString:@"saved-highlights"];
        storiesCollection.isHighlightsView = isHighlights;
        NSString *fallbackTag = [feedIdStr hasPrefix:@"saved:"] ? [feedIdStr substringFromIndex:[@"saved:" length]] : nil;
        storiesCollection.activeSavedStoryTag = isHighlights ? nil : ([feed objectForKey:@"tag"] ?: fallbackTag);
    } else {
        feed = [dictFeeds objectForKey:feedIdStr];
        storiesCollection.isSocialView = NO;
        storiesCollection.isSavedView = NO;
        storiesCollection.isHighlightsView = NO;
    }
    
    [storiesCollection setActiveFeed:feed];
    [storiesCollection setActiveFolder:folder];
    if (self.openingWidgetNavigation) {
        [self prepareWidgetStoryLookup];
        self.skipTryFeedCleanup = YES;
    }
    readStories = [NSMutableArray array];
    if (folder != nil) {
        [folderCountCache removeObjectForKey:folder];
    }
    storiesCollection.activeClassifiers = [NSMutableDictionary dictionary];
    
    [self loadFeedDetailView];
}

- (void)finishAuthentication {
    // NewsBlurAppDelegate.m starts a new browsing session only after authentication succeeds.
    [RealtimeUpdates.shared stop];
    [self.detailViewController resetDiscoveryForAccountChange];
    [self.feedsViewController resetForAccountChange];
    [self cancelOfflineQueue];

    self.activeUsername = nil;
    // FeedsObjCViewController.m selects persisted accounts using this key. Until /reader/feeds
    // identifies the new account, a relaunch must not restore an earlier account's subscriptions.
    [[NSUserDefaults standardUserDefaults] removeObjectForKey:@"active_username"];
    self.pendingFolder = nil;
    self.pendingDailyBriefingStoryHash = nil;
    self.pendingNotificationStory = nil;
    self.pendingWidgetNavigation = nil;
    self.tryFeedFeedId = nil;
    self.tryFeedStoryId = nil;
    self.tryFeedStoryTitle = nil;
    self.tryFeedCategory = nil;
    self.isTryFeedView = NO;
    self.skipTryFeedCleanup = NO;
    self.inFindingStoryMode = NO;
    self.findingStoryStartDate = nil;
    self.findingStoryDictionary = nil;
    self.inFeedDetail = NO;
    self.inStoryDetail = NO;
    self.detailViewController.storyTitlesFromDashboardStory = NO;
    self.activeOriginalStoryURL = nil;
    self.activeComment = nil;
    self.activeShareType = nil;
    self.activeUserProfileId = nil;
    self.activeUserProfileName = nil;

    [self.feedDetailViewController resetForAccountChange];
    self.activeStory = nil;
    self.dictFeeds = nil; // NewsBlurAppDelegate.m's setter invalidates account-owned image generations.
    self.dictFeeds = [NSMutableDictionary dictionary];
    self.dictInactiveFeeds = [NSMutableDictionary dictionary];
    self.dictActiveFeeds = [NSMutableDictionary dictionary];
    self.dictFolders = @{};
    self.dictFoldersArray = [NSMutableArray array];
    self.dictSubfolders = @{};
    self.dictSocialFeeds = @{};
    self.dictSocialProfile = nil;
    self.dictUserProfile = nil;
    [NBLocalization resetForAccountChange];
    [ReaderAppearance resetForAccountChange];
    [[TimelessReadsStore shared] resetForAccountChange];
    self.dictSocialServices = nil;
    self.dictSavedStoryTags = @{};
    self.dictSavedStoryFeedCounts = @{};
    self.dictUnreadCounts = [NSMutableDictionary dictionary];
    self.dictTextFeeds = [NSMutableDictionary dictionary];
    self.dictFolderIcons = @{};
    self.dictFeedIcons = @{};
    self.userInteractionsArray = @[];
    self.userActivitiesArray = @[];
    self.dashboardArray = @[];
    self.notificationFeedIds = @[];
    self.savedSearchesCount = 0;
    self.savedStoriesCount = 0;
    self.hasNoSites = NO;
    [self.folderCountCache removeAllObjects];

    [self.feedsViewController calculateFeedLocations];
    [self.feedsViewController reloadFeedTitlesTable];
    [self.feedsViewController refreshHeaderCounts];
    [self.feedsNavigationController popToRootViewControllerAnimated:NO];
    [self showColumn:UISplitViewControllerColumnPrimary debugInfo:@"finishAuthentication" animated:NO];
    [self reloadFeedsView:YES];
}

- (void)reloadFeedsView:(BOOL)showLoader {
    [feedsViewController fetchFeedList:showLoader];
}

- (void)loadFeedDetailView {
    [self loadFeedDetailView:YES];
}

- (void)updateFeedDetailTitleView {
    detailViewController.navigationItem.titleView = [self makeFeedTitle:storiesCollection.activeFeed];
    self.feedDetailViewController.navigationItem.titleView = [self makeFeedTitle:storiesCollection.activeFeed];
    // NewsBlurAppDelegate.m updates the visible Duo overlay immediately when a source or favicon changes without a navigation layout pass.
    if ([self.feedsNavigationController isKindOfClass:CompactPhoneNavigationController.class]) {
        [(CompactPhoneNavigationController *)self.feedsNavigationController updateFullscreenTitleRendering];
    }
}

- (void)loadFeedDetailView:(BOOL)transition {
    [self.detailViewController resetTemporaryFullScreenIfNeeded];

    if (!self.skipTryFeedCleanup) {
        [self cleanUpTryFeed];
    }
    self.skipTryFeedCleanup = NO;

    self.inFeedDetail = YES;
    popoverHasFeedView = YES;

    [self.feedDetailViewController resetFeedDetail];
    self.feedDetailViewController.storiesCollection = storiesCollection;
    [ReaderAppearance refreshActiveScope];
    [self updateFeedDetailTitleView];
    
    if (transition) {
        UIBarButtonItem *newBackButton = [[UIBarButtonItem alloc]
                                          initWithTitle: [NBLocalization text:@"All"]
                                          style: UIBarButtonItemStylePlain
                                          target: nil
                                          action: nil];
        [feedsViewController.navigationItem setBackBarButtonItem:newBackButton];
        
        [self.feedDetailViewController checkScroll];
        
        if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone) {
            [self.storyPagesViewController refreshPages];
        }
        
        [self adjustStoryDetailWebView];
        [self.feedDetailViewController loadingFeed];
        
        if (!self.detailViewController.isBrowsingDuoSources) {
            [self showColumn:UISplitViewControllerColumnSecondary debugInfo:@"loadFeedDetailView" animated:YES];
        }
        [self.detailViewController dismissFullscreenSidebarOverlayAfterFeedSelection];
    }
    
    FeedDetailViewController *feedDetailView = self.feedDetailViewController;
    StoryFirstPageLoad *firstPageLoad = [feedDetailView prepareCachedFirstPage];
    [self flushQueuedReadStories:NO withCallback:^{
        [StoryFirstPageLoad continueOnMain:^{
        if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
        [self flushQueuedSavedStories:NO withCallback:^{
            [StoryFirstPageLoad continueOnMain:^{
            if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
            dispatch_async(dispatch_get_main_queue(), ^{
                if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
                [feedDetailView fetchFeedDetail:1 withCallback:nil];
            });
            }];
        }];
        }];
    }];
}

- (void)loadFeed:(NSString *)feedId
       withStory:(NSString *)contentId
        animated:(BOOL)animated {
    [self loadFeed:feedId withStory:contentId storyTitle:nil animated:animated];
}

- (void)loadFeed:(NSString *)feedId
       withStory:(NSString *)contentId
      storyTitle:(NSString *)storyTitle
        animated:(BOOL)animated {
    // NewsBlurAppDelegate.m: a summary notification is pending with an empty story hash and opens with no story.
    BOOL openingNotification = [self.pendingNotificationStory[@"feedId"] isEqualToString:feedId] &&
                               [self.pendingNotificationStory[@"storyHash"] isEqualToString:contentId ?: @""];
    if (!contentId.length) contentId = nil;
    if (!openingNotification) self.pendingNotificationStory = nil;
    NSDictionary *feed = [self getFeed:feedId];
    NSLog(@"loadFeed: %@", feed);
    
    if (!feed || [feed isKindOfClass:[NSNull class]]) {
        if (self.tryFeedFeedId && !openingNotification) {
            self.tryFeedStoryId = nil;
            self.tryFeedFeedId = nil;
            self.tryFeedStoryTitle = nil;
        } else {
            self.tryFeedFeedId = feedId;
            self.tryFeedStoryId = contentId;
            self.tryFeedStoryTitle = storyTitle;
        }
        return;
    }
    
    self.isTryFeedView = [TryFeedPresentationDecision isTryFeedPreviewWithFeed:feed];
    self.inFindingStoryMode = YES;
    self.findingStoryStartDate = [NSDate date];
    self.findingStoryDictionary = nil;
    self.tryFeedStoryId = contentId;
    self.tryFeedFeedId = feedId;
    self.tryFeedStoryTitle = storyTitle;
    
    [self.storiesCollection reset];
    [self prepareWidgetStoryLookup];
    if (openingNotification) {
        if (contentId) {
            self.storiesCollection.readFilterOverride = @"all";
            self.storiesCollection.notificationStoryHash = contentId;
        }
        self.pendingNotificationStory = nil;
    }
    
    storiesCollection.isSocialView = NO;
    storiesCollection.activeFeed = feed;
    storiesCollection.activeFolder = nil;
    
    [self reloadFeedsView:NO];
    self.skipTryFeedCleanup = YES;
    [self presentFeedDetailAfterFeedSelection];
    
    //    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
    //        if (!self.isPhone) {
    //            [self loadFeedDetailView];
    //        } else if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
    //    //        [self.feedsNavigationController popToRootViewControllerAnimated:NO];
    //            [self showFeedsListAnimated:NO];
    //    //        [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
    //            [self hidePopoverAnimated:NO completion:^{
    //                if (self.feedsNavigationController.presentedViewController) {
    //                    [self.feedsNavigationController dismissViewControllerAnimated:NO completion:^{
    //                        [self loadFeedDetailView];
    //                    }];
    //                } else {
    //                    [self loadFeedDetailView];
    //                }
    //            }];
    //        }
    //    });
}

- (void)presentFeedDetailAfterFeedSelection {
    // NewsBlurAppDelegate.m keeps the regular-width phone reader in its split columns when selecting a feed.
    BOOL usesPhoneNavigation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    FeedSelectionPresentation presentation = [FeedSelectionPresentationDecision presentationWithIsPhone:usesPhoneNavigation
                                                                                  userInterfaceIdiomPhone:[[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone];

    if (presentation == FeedSelectionPresentationLoadFeedDetail) {
        [self loadFeedDetailView];
    } else if (presentation == FeedSelectionPresentationShowFeedsListThenLoadFeedDetail) {
        [self showFeedsListAnimated:NO];
        [self hidePopoverAnimated:YES completion:^{
            void (^showFeedDetail)(void) = ^{
                [self loadFeedDetailView];
            };

            if (self.feedsNavigationController.presentedViewController) {
                [self.feedsNavigationController dismissViewControllerAnimated:YES completion:showFeedDetail];
            } else {
                showFeedDetail();
            }
        }];
    }
}

- (void)loadTryFeedDetailView:(NSString *)feedId
                    withStory:(NSString *)contentId
                     isSocial:(BOOL)social
                     withUser:(NSDictionary *)user
             showFindingStory:(BOOL)showHUD {
    // Clean up any previous try feed before loading a new one
    [self cleanUpTryFeed];

    NSDictionary *feed = [self getFeed:feedId];

    if (social) {
        storiesCollection.isSocialView = YES;
        self.inFindingStoryMode = YES;

        if (feed == nil) {
            feed = user;
            self.isTryFeedView = YES;
        }
    } else {
        if (feed == nil) {
            feed = user;
            self.isTryFeedView = YES;
            
        }
        storiesCollection.isSocialView = NO;
        //        [self setInFindingStoryMode:NO];
    }
    
    self.tryFeedStoryId = contentId;
    self.tryFeedStoryTitle = nil;
    storiesCollection.activeFeed = feed;
    storiesCollection.activeFolder = nil;
    storiesCollection.isRiverView = NO;

    // NewsBlurAppDelegate.m keeps subscribed and unsubscribed Discovery previews under the same sidebar heading.
    if (self.isTryFeedView || self.detailViewController.canReturnToDiscoverSites) {
        [self addTryFeedToSidebar:feed];
    }

    // Download favicon for try feed from favicon_url
    NSString *faviconUrlStr = feed[@"favicon_url"];
    if (self.isTryFeedView && faviconUrlStr.length > 0) {
        NSURL *faviconURL = [NSURL URLWithString:faviconUrlStr];
        if (faviconURL) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feed[@"id"]];
            dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_HIGH, 0), ^{
                NSData *data = [NSData dataWithContentsOfURL:faviconURL];
                if (data) {
                    UIImage *favicon = [UIImage imageWithData:data];
                    if (favicon) {
                        dispatch_async(dispatch_get_main_queue(), ^{
                            [self saveFavicon:favicon feedId:feedIdStr];
                            [self updateFeedDetailTitleView];
                            [self.feedsViewController reloadFeedTitlesTable];
                            // Update the try-feed subscribe banner favicon
                            UIImageView *bannerFavicon = [self.feedDetailViewController.tryFeedBannerView viewWithTag:1001];
                            if (bannerFavicon) {
                                bannerFavicon.image = [Utilities roundCorneredImage:favicon radius:4 convertToSize:CGSizeMake(20, 20)];
                            }
                        });
                    }
                }
            });
        }
    }

    self.skipTryFeedCleanup = YES;
    if (@available(iOS 15.0, *)) {
        if ([self.feedsNavigationController.topViewController isKindOfClass:DiscoverSitesViewController.class] ||
            self.detailViewController.canReturnToDiscoverSites) {
            // NewsBlurAppDelegate.m keeps Discover beneath its preview instead of starting a competing pop to root.
            [self loadFeedDetailView];
            return;
        }
    }
    [self presentFeedDetailAfterFeedSelection];
}

- (void)addTryFeedToSidebar:(NSDictionary *)feed {
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feed[@"id"]];

    // Clean up any existing try feed first
    [self removeTryFeedFromSidebar];

    // Store the try feed ID for cleanup
    self.tryFeedFeedId = feedIdStr;

    // Add feed data to dictFeeds so the cell can render it
    if (self.dictFeeds && !self.dictFeeds[feedIdStr]) {
        NSMutableDictionary *mutableFeed = [feed mutableCopy];
        mutableFeed[@"temp"] = @YES;
        self.dictFeeds[feedIdStr] = mutableFeed;
    }

    // NewsBlurAppDelegate.m uses the existing Discover section so fixed sidebar section indexes stay intact.
    NSMutableDictionary *mutableFolders = [self.dictFolders mutableCopy] ?: [NSMutableDictionary dictionary];
    mutableFolders[@"discover_sites"] = @[feedIdStr];
    self.dictFolders = mutableFolders;

    // Select the try feed cell in the sidebar
    NSUInteger discoverySection = self.dictFoldersArray ?
        [self.dictFoldersArray indexOfObject:@"discover_sites"] : NSNotFound;
    self.feedsViewController.currentRowAtIndexPath = discoverySection == NSNotFound ? nil :
        [NSIndexPath indexPathForRow:0 inSection:discoverySection];
    self.feedsViewController.currentSection = -1;
    [self.feedsViewController reloadFeedTitlesTable];
}

- (void)removeTryFeedFromSidebar {
    NSString *feedIdStr = self.tryFeedFeedId;
    NSIndexPath *selectedRow = self.feedsViewController.currentRowAtIndexPath;
    BOOL selectedPreview = selectedRow && selectedRow.section < self.dictFoldersArray.count &&
        [self.dictFoldersArray[selectedRow.section] isEqualToString:@"discover_sites"];

    // NewsBlurAppDelegate.m also removes the legacy section when replacing an older preview.
    [self.dictFoldersArray removeObject:@"try_feed"];

    NSMutableDictionary *mutableFolders = [self.dictFolders mutableCopy];
    [mutableFolders removeObjectForKey:@"try_feed"];
    [mutableFolders removeObjectForKey:@"discover_sites"];
    self.dictFolders = mutableFolders;

    // Remove temp feed from dictFeeds (only if it was temporary)
    if (feedIdStr) {
        NSDictionary *feed = self.dictFeeds[feedIdStr];
        if ([feed[@"temp"] boolValue]) {
            [self.dictFeeds removeObjectForKey:feedIdStr];
        }
    }

    if (selectedPreview) {
        [self.feedsViewController highlightDiscoverySelection];
    }
    [self.feedsViewController reloadFeedTitlesTable];
}

- (void)cleanUpTryFeed {
    [self.feedDetailViewController hideTryFeedSubscribeBanner];
    if (self.tryFeedFeedId) {
        [self removeTryFeedFromSidebar];
    }
    if (self.pendingNotificationStory) {
        self.pendingNotificationStory = nil;
        self.tryFeedFeedId = nil;
        self.tryFeedStoryId = nil;
        self.inFindingStoryMode = NO;
        self.findingStoryStartDate = nil;
        self.findingStoryDictionary = nil;
    }
    self.tryFeedStoryTitle = nil;
    self.isTryFeedView = NO;
}

- (void)backgroundLoadNotificationStory {
#if TARGET_OS_MACCATALYST
    // NewsBlurAppDelegate.m preserves pending navigation when a late feed refresh finishes after the window closes.
    if (!self.window) return;
#endif
    if (self.pendingWidgetNavigation) {
        [self openPendingWidgetNavigation];
        return;
    }
    NSString *startupFolder = [DailyBriefingStartupDecision startupFolderWithPendingStoryHash:self.pendingDailyBriefingStoryHash
                                                                                pendingFolder:self.pendingFolder];

    if (self.pendingDailyBriefingStoryHash != nil && [startupFolder isEqualToString:@"daily_briefing"]) {
        NSString *storyHash = self.pendingDailyBriefingStoryHash.length ? self.pendingDailyBriefingStoryHash : nil;
        self.pendingDailyBriefingStoryHash = nil;
        self.pendingFolder = nil;
        [self openDailyBriefingWithStoryHash:storyHash];
    } else if (self.pendingNotificationStory) {
        [self loadFeed:self.pendingNotificationStory[@"feedId"]
            withStory:self.pendingNotificationStory[@"storyHash"] animated:NO];
    } else if (self.inFindingStoryMode) {
        if (storiesCollection.readFilterOverride &&
            ([storiesCollection.notificationStoryHash isEqualToString:self.tryFeedStoryId] ||
             (!storiesCollection.isRiverOrSocial && [storiesCollection.activeFeedIdStr isEqualToString:self.tryFeedFeedId]))) {
            // NewsBlurAppDelegate.m leaves an active notification lookup on its current page while feeds refresh.
            self.pendingFolder = nil;
            return;
        } else if ([storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
            if (!self.isPhone) {
                [self.feedsViewController selectWidgetStories];
            } else {
                [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:self.widgetFolder];
            }
        } else if (storiesCollection.activeFolder) {
            [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:storiesCollection.activeFolder];
        } else {
            NSString *folder = [self parentFoldersForFeed:self.tryFeedFeedId].firstObject;
            [self loadFolder:folder feedID:self.tryFeedFeedId];
        }
    } else if (self.tryFeedFeedId && !self.isTryFeedView) {
        [self loadFeed:self.tryFeedFeedId withStory:self.tryFeedStoryId animated:NO];
    } else if (!self.isPhone && !self.isCompactWidth && self.storiesCollection == nil) {
        [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:storiesCollection.activeFolder];
    } else if (startupFolder != nil) {
        [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:startupFolder];
    }
    
    self.pendingFolder = nil;
}

- (NSString *)widgetFolder {
    NSUserDefaults *groupDefaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
    NSString *folder = [groupDefaults objectForKey:@"widget:show_folder"];
    
    if (folder == nil) {
        folder = @"everything";
    }
    
    return folder;
}

- (void)loadStarredDetailViewWithStory:(NSString *)contentId
                      showFindingStory:(BOOL)showHUD {
    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
        //        [self.feedsNavigationController popToRootViewControllerAnimated:NO];
        //        [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
        [self showFeedsListAnimated:NO];
        [self.feedsNavigationController dismissViewControllerAnimated:YES completion:nil];
        [self hidePopoverAnimated:NO];
    }
    
    self.inFindingStoryMode = YES;
    [storiesCollection reset];
    storiesCollection.isRiverView = YES;
    
    self.tryFeedStoryId = contentId;
    self.tryFeedStoryTitle = nil;
    storiesCollection.activeFolder = @"saved_stories";
    
    [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:@"saved_stories"];
    
    if (showHUD) {
        if (!self.isPhone) {
            [self.storyPagesViewController showShareHUD:[NBLocalization text:@"Finding story..."]];
        } else {
            [ReaderToastCardView showInView:self.feedDetailViewController.view
                                      title:[NBLocalization text:@"Finding story..."]
                                   subtitle:nil
                                      style:ReaderToastStyleLoading
                                accentColor:[self.feedDetailViewController readerToastAccentColor]
                              cancelHandler:nil
                         showsDismissButton:NO
                           autoDismissAfter:0
                               bottomOffset:[self.feedDetailViewController readerToastBottomOffset]];
        }
    }
}

- (BOOL)isSocialFeed:(NSString *)feedIdStr {
    if ([feedIdStr length] > 6) {
        NSString *feedIdSubStr = [feedIdStr substringToIndex:6];
        if ([feedIdSubStr isEqualToString:@"social"]) {
            return YES;
        }
    }
    return NO;
}

- (BOOL)isSavedSearch:(NSString *)feedIdStr {
    return [feedIdStr containsString:@"?"];
}

- (BOOL)isSavedFeed:(NSString *)feedIdStr {
    return [feedIdStr startsWith:@"saved:"] || [feedIdStr isEqualToString:@"saved-highlights"];
}

- (NSInteger)savedStoriesCountForFeed:(NSString *)feedIdStr {
    return [self.dictSavedStoryFeedCounts[feedIdStr] integerValue];
}

- (BOOL)isSavedStoriesIntelligenceMode {
    return self.selectedIntelligence == 2;
}

- (NSArray *)allFeedIds {
    NSMutableArray *mutableFeedIds = [NSMutableArray array];
    
    for (NSString *folderName in self.dictFoldersArray) {
        for (id feedId in self.dictFolders[folderName]) {
            if (![feedId isKindOfClass:[NSString class]] || ![self isSavedFeed:feedId]) {
                [mutableFeedIds addObject:feedId];
            }
        }
    }
    
    return mutableFeedIds;
}

- (BOOL)shouldIncludeFeedIdInUnreadTopLevelRiver:(NSString *)feedId {
    NSDictionary *feed = self.dictFeeds[feedId];
    if (![feed isKindOfClass:[NSDictionary class]] || [feed[@"temp"] boolValue]) {
        return NO;
    }

    if (self.dictInactiveFeeds[feedId] != nil) {
        return NO;
    }

    NSDictionary *unreadCounts = self.dictUnreadCounts[feedId];
    NSInteger positiveCount = [unreadCounts[@"ps"] integerValue];
    NSInteger neutralCount = [unreadCounts[@"nt"] integerValue];
    NSInteger negativeCount = [unreadCounts[@"ng"] integerValue];

    if (self.feedsViewController.viewShowingAllFeeds) {
        return positiveCount > 0 || neutralCount > 0 || negativeCount > 0;
    }

    if (self.selectedIntelligence >= 1) {
        return positiveCount > 0;
    }

    return positiveCount > 0 || neutralCount > 0;
}

- (NSArray *)feedIdsForTopLevelRiverWithReadFilter:(NSString *)readFilter {
    NSMutableArray *mutableFeedIds = [NSMutableArray array];
    NSMutableSet<NSString *> *seenFeedIds = [NSMutableSet set];
    NSSet<NSString *> *subscribedFeedIds = [self subscribedFeedIdsForStoryClusters];
    BOOL unreadOnly = [readFilter isEqualToString:@"unread"];
    // Note: "everything" is the renamed key for top-level unfoldered feeds (flat_folders_with_inactive's " " bucket),
    // so it must NOT be excluded — otherwise the All Site Stories river silently drops every unfoldered feed.
    NSSet<NSString *> *excludedFolders = [NSSet setWithObjects:
                                          @"dashboard",
                                          @"infrequent",
                                          @"daily_briefing",
                                          @"read_stories",
                                          @"saved_searches",
                                          @"saved_stories",
                                          @"river_global",
                                          @"river_blurblogs",
                                          @"trending:well_read",
                                          @"trending:long_reads",
                                          @"trending:good_reads",
                                          @"trending:timeless_reads",
                                          @"widget_stories",
                                          nil];

    for (NSString *folderName in self.dictFoldersArray) {
        if ([excludedFolders containsObject:folderName]) continue;

        NSArray *folderFeedIds = self.dictFolders[folderName];
        if (![folderFeedIds isKindOfClass:[NSArray class]]) continue;

        for (id feedId in folderFeedIds) {
            NSString *normalizedFeedId = [NSString stringWithFormat:@"%@", feedId ?: @""];
            if (!normalizedFeedId.length) continue;
            if (![subscribedFeedIds containsObject:normalizedFeedId]) continue;
            if ([seenFeedIds containsObject:normalizedFeedId]) continue;
            if (unreadOnly && ![self shouldIncludeFeedIdInUnreadTopLevelRiver:normalizedFeedId]) continue;

            [seenFeedIds addObject:normalizedFeedId];
            [mutableFeedIds addObject:feedId];
        }
    }

    return mutableFeedIds;
}

- (NSArray *)feedIdsForFolderTitle:(NSString *)folderTitle {
    if ([folderTitle isEqualToString:@"dashboard"] || [folderTitle isEqualToString:@"everything"] || [folderTitle isEqualToString:@"infrequent"]) {
        return @[folderTitle];
    } else if ([folderTitle hasPrefix:@"trending:"]) {
        return @[];
    } else if ([folderTitle isEqualToString:@"daily_briefing"]) {
        return @[];
    } else if ([folderTitle isEqualToString:@"widget_stories"]) {
        NSUserDefaults *groupDefaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
        NSArray *feedInfo = [groupDefaults objectForKey:@"widget:feeds_array"];
        NSMutableArray *feedIDs = [NSMutableArray array];
        
        for (NSDictionary *info in feedInfo) {
            [feedIDs addObject:info[@"id"]];
        }
        
        return feedIDs;
    } else {
        return self.dictFolders[folderTitle];
    }
}

- (void)confirmLogout {
    UIAlertController *alertController = [UIAlertController alertControllerWithTitle:[NBLocalization text:@"Positive?"] message:nil preferredStyle:UIAlertControllerStyleAlert];
    
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Logout"] style:UIAlertActionStyleDefault handler:^(UIAlertAction * action) {
        [alertController dismissViewControllerAnimated:YES completion:nil];
        [self actuallyLogout];
    }]];
//#if TARGET_OS_MACCATALYST
//    [alertController addAction:[UIAlertAction actionWithTitle: @"Delete Account" style:UIAlertActionStyleDestructive handler:^(UIAlertAction * action) {
//        [alertController dismissViewControllerAnimated:YES completion:nil];
//        [self actuallyLogout];
//        NSURL *url = [NSURL URLWithString:@"https://www.newsblur.com/profile/delete_account"];
//        [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
//    }]];
//#endif
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"]
                                                        style:UIAlertActionStyleCancel handler:nil]];
    [self.feedsViewController presentViewController:alertController animated:YES completion:nil];
}

- (void)actuallyLogout {
    NSLog(@"Logging out...");
    // NewsBlurAppDelegate.m forgets this device while the login still holds, then signs out with the request
    // NotificationDevice.swift gives, which names this device so the server forgets it with the sign out.
    [NotificationDevice.shared forgetThenSignOut:^(NSString *signOutRequest) {
        NSString *urlString = [NSString stringWithFormat:@"%@%@", self.url, signOutRequest];
        [self GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
            [MBProgressHUD hideHUDForView:self.view animated:YES];
            [ReaderToastCardView hideInView:self.view animated:YES];
            [self showLogin];
        } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
            [MBProgressHUD hideHUDForView:self.view animated:YES];
            [ReaderToastCardView hideInView:self.view animated:YES];
        }];
    }];
    
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView showInView:self.view
                              title:[NBLocalization text:@"Logging out..."]
                           subtitle:nil
                              style:ReaderToastStyleLoading
                        accentColor:nil
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:0
                       bottomOffset:18.0];
}

- (void)showConnectToService:(NSString *)serviceName {
    AuthorizeServicesViewController *serviceVC = [[AuthorizeServicesViewController alloc] init];
    serviceVC.url = [NSString stringWithFormat:@"/oauth/%@_connect", serviceName];
    serviceVC.type = serviceName;
    serviceVC.fromStory = YES;
    
    UINavigationController *connectNav = [[UINavigationController alloc]
                                          initWithRootViewController:serviceVC];
    self.modalNavigationController = connectNav;
    [self.splitViewController dismissViewControllerAnimated:NO completion:nil];
    self.modalNavigationController.modalPresentationStyle = UIModalPresentationFormSheet;
    self.modalNavigationController.navigationBar.translucent = NO;
    [self.splitViewController presentViewController:modalNavigationController
                                           animated:YES completion:nil];
}

- (void)showAlert:(UIAlertController *)alert withViewController:(UIViewController *)vc {
    [self.splitViewController presentViewController:alert animated:YES completion:nil];
}

- (void)refreshUserProfile:(void(^)(void))callback {
    NSString *urlString = [NSString stringWithFormat:@"%@/social/load_user_profile",
                           self.url];
    [self GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        self.dictUserProfile = [responseObject objectForKey:@"user_profile"];
        self.dictSocialServices = [responseObject objectForKey:@"services"];
        callback();
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed user profile");
        callback();
    }];
}

- (void)refreshFeedCount:(id)feedId {
    //    [feedsViewController fadeFeed:feedId];
    [feedsViewController redrawFeedCounts:feedId];
    [feedsViewController refreshHeaderCounts];
}

- (void)loadRiverFeedDetailView:(FeedDetailViewController *)feedDetailView withFolder:(NSString *)folder {
    [self cleanUpTryFeed];

    self.readStories = [NSMutableArray array];
    NSMutableArray *feeds = [NSMutableArray array];

    if (self.loginViewController.view.window != nil) {
        return;
    }
    
    if ([folder isEqualToString:@"dashboard"]) {
        NSLog(@"⚠️ Called loadRiverFeedDetailView with dashboard; this should never occur");  // log
        return;
    }
    
    self.inFeedDetail = YES;
    [feedDetailView resetFeedDetail];
    if (feedDetailView == self.feedDetailViewController) {
        feedDetailView.storiesCollection = storiesCollection;
    }
    
    [feedDetailView.storiesCollection reset];
    [self prepareWidgetStoryLookup];

    if ([folder isEqualToString:@"river_global"]) {
        feedDetailView.storiesCollection.isSocialRiverView = YES;
        feedDetailView.storiesCollection.isRiverView = YES;
        [feedDetailView.storiesCollection setActiveFolder:@"river_global"];
    } else if ([folder hasPrefix:@"trending:"]) {
        feedDetailView.storiesCollection.isRiverView = YES;
        [feedDetailView.storiesCollection setActiveFolder:folder];
    } else if ([folder isEqualToString:@"river_blurblogs"]) {
        feedDetailView.storiesCollection.isSocialRiverView = YES;
        feedDetailView.storiesCollection.isRiverView = YES;
        // add all the feeds from every NON blurblog folder
        [feedDetailView.storiesCollection setActiveFolder:@"river_blurblogs"];
        for (NSString *folderName in self.feedsViewController.activeFeedLocations) {
            if ([folderName isEqualToString:@"river_blurblogs"]) { // remove all blurblugs which is a blank folder name
                NSArray *originalFolder = [self.dictFolders objectForKey:folderName];
                NSArray *folderFeeds = [self.feedsViewController.activeFeedLocations objectForKey:folderName];
                for (int l=0; l < [folderFeeds count]; l++) {
                    [feeds addObject:[originalFolder objectAtIndex:[[folderFeeds objectAtIndex:l] intValue]]];
                }
            }
        }
    } else if ([folder isEqualToString:@"everything"] || [folder isEqualToString:@"infrequent"]) {
        feedDetailView.storiesCollection.isRiverView = YES;
        [feedDetailView.storiesCollection setActiveFolder:folder];
        // Snapshot top-level rivers from model unread counts, not sidebar visibility state.
        [feeds addObjectsFromArray:[self feedIdsForTopLevelRiverWithReadFilter:feedDetailView.storiesCollection.activeReadFilter]];
        [self.folderCountCache removeAllObjects];
    } else {
        feedDetailView.storiesCollection.isRiverView = YES;
        NSString *folderName = [self.dictFoldersArray objectAtIndex:[folder intValue]];
        
        if ([folder integerValue] == 0) {
            folderName = folder;
        }
        
        if ([folder isEqualToString:@"saved_stories"] || [folderName isEqualToString:@"saved_stories"]) {
            feedDetailView.storiesCollection.isSavedView = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"saved_stories"];
        } else if ([folder isEqualToString:@"daily_briefing"] || [folderName isEqualToString:@"daily_briefing"]) {
            feedDetailView.storiesCollection.isDailyBriefing = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"daily_briefing"];
        } else if ([folder isEqualToString:@"saved_searches"] || [folderName isEqualToString:@"saved_searches"]) {
            feedDetailView.storiesCollection.isSavedView = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"saved_searches"];
        } else if ([folder isEqualToString:@"read_stories"] || [folderName isEqualToString:@"read_stories"]) {
            feedDetailView.storiesCollection.isReadView = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"read_stories"];
        } else if ([folder isEqualToString:@"widget_stories"] || [folderName isEqualToString:@"widget_stories"]) {
            feedDetailView.storiesCollection.isWidgetView = YES;
            feedDetailView.storiesCollection.isRiverView = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"widget_stories"];

            NSUserDefaults *groupDefaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
            NSArray *feedInfo = [groupDefaults objectForKey:@"widget:feeds_array"];

            for (NSDictionary *info in feedInfo) {
                [feeds addObject:info[@"id"]];
            }
        } else if ([folder isEqualToString:@"notifications"] || [folderName isEqualToString:@"notifications"]) {
            feedDetailView.storiesCollection.isRiverView = YES;
            [feedDetailView.storiesCollection setActiveFolder:@"notifications"];

            for (NSString *feedId in self.dictActiveFeeds) {
                NSDictionary *feed = [self.dictActiveFeeds objectForKey:feedId];
                if (![feed isKindOfClass:[NSDictionary class]]) continue;
                NSArray *types = [feed objectForKey:@"notification_types"];
                if (types && [types count] > 0) {
                    [feeds addObject:[feed objectForKey:@"id"]];
                }
            }
        } else {
            [feedDetailView.storiesCollection setActiveFolder:folderName];
        }
        NSArray *originalFolder = [self.dictFolders objectForKey:folderName];
        NSArray *activeFeedLocations = [self.feedsViewController.activeFeedLocations objectForKey:folderName];
        for (int l=0; l < [activeFeedLocations count]; l++) {
            id feed = [originalFolder safeObjectAtIndex:[[activeFeedLocations safeObjectAtIndex:l] intValue]];
            
            if (feed != nil) {
                [feeds addObject:feed];
            }
        }
        
    }
    feedDetailView.storiesCollection.activeFolderFeeds = feeds;
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    if (!self.feedsViewController.viewShowingAllFeeds &&
        [preferences boolForKey:@"show_feeds_after_being_read"]) {
        for (id feedId in feeds) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
            [self.feedsViewController.stillVisibleFeeds setObject:[NSNumber numberWithBool:YES] forKey:feedIdStr];
        }
    }
    
    if (feedDetailView.storiesCollection.activeFolder) {
        [self.folderCountCache removeObjectForKey:feedDetailView.storiesCollection.activeFolder];
    }
    
    [ReaderAppearance refreshActiveScope];
    [self updateFeedDetailTitleView];
    
    if (self.isCompactWidth && feedDetailView == self.feedDetailViewController && feedDetailView.view.window == nil) {
        UIBarButtonItem *newBackButton = [[UIBarButtonItem alloc] initWithTitle: [NBLocalization text:@"All"]
                                                                          style: UIBarButtonItemStylePlain
                                                                         target: nil
                                                                         action: nil];
        [feedsViewController.navigationItem setBackBarButtonItem: newBackButton];
        UINavigationController *navController = self.feedsNavigationController;
        
        if (navController.viewControllers.count > 1) {
            [navController popToRootViewControllerAnimated:NO];
        }
    }
    
    if (!self.detailViewController.isBrowsingDuoSources) {
        [self showColumn:UISplitViewControllerColumnSecondary debugInfo:@"loadRiverFeedDetailView" animated:YES];
    }
    [self.detailViewController dismissFullscreenSidebarOverlayAfterFeedSelection];
    
    StoryFirstPageLoad *firstPageLoad = [feedDetailView prepareCachedFirstPage];
    [self flushQueuedReadStories:NO withCallback:^{
        [StoryFirstPageLoad continueOnMain:^{
        if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
        [self flushQueuedSavedStories:NO withCallback:^{
            [StoryFirstPageLoad continueOnMain:^{
            if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
            dispatch_async(dispatch_get_main_queue(), ^{
                if (firstPageLoad && ![feedDetailView isCurrentFirstPageLoad:firstPageLoad]) return;
                [feedDetailView fetchRiver];
            });
            }];
        }];
        }];
    }];
}

- (void)adjustStoryDetailWebView {
    // change the web view
    [self.storyPagesViewController.currentPage changeWebViewWidth];
    [self.storyPagesViewController.nextPage changeWebViewWidth];
    [self.storyPagesViewController.previousPage changeWebViewWidth];
}

- (void)calibrateStoryTitles {
    [self.feedDetailViewController checkScroll];
    [self.feedDetailViewController changeActiveFeedDetailRow];
    
}

- (StoryScoreRefresher *)storyScoreRefresher {
    if (!_storyScoreRefresher) {
        _storyScoreRefresher = [[StoryScoreRefresher alloc] initWithAppDelegate:self];
    }
    return _storyScoreRefresher;
}

- (void)recalculateIntelligenceScores:(id)feedId {
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    NSMutableArray *newFeedStories = [NSMutableArray array];
    NSDictionary *classifiers = [storiesCollection.activeClassifiers objectForKey:feedIdStr];
    StoryClassifierScorer *scorer = [[StoryClassifierScorer alloc] initWithClassifiers:classifiers
                                                                           isPremium:self.isPremium
                                                                    isPremiumArchive:self.isPremiumArchive
                                                                        isPremiumPro:self.isPremiumPro];

    for (NSDictionary *story in storiesCollection.activeFeedStories) {
        NSString *storyFeedId = [NSString stringWithFormat:@"%@",
                                 [story objectForKey:@"story_feed_id"]];
        if (![storyFeedId isEqualToString:feedIdStr]) {
            [newFeedStories addObject:story];
            continue;
        }
        
        NSMutableDictionary *newStory = [story mutableCopy];
        
        // If the story is visible, mark it as sticky so it doesn't go away on page loads.
        NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
        if (score >= self.selectedIntelligence) {
            [newStory setObject:[NSNumber numberWithBool:YES] forKey:@"sticky"];
        }
        
        // NewsBlurAppDelegate.m recomputes every score the app has the story's data for: the title, author, tag,
        // text, URL and regex scores in StoryClassifierScorer.swift, which matches them the way apps/analyzer/models.py
        // does, and the site score below. So a removed classifier stops counting on loaded stories. A score
        // StoryClassifierScorer.swift can't settle is left as the server sent it, and so is the AI prompt score: the
        // app can't run the AI, so saving a classifier never drops an AI match, which computeStoryScore counts as
        // the like or dislike it is.
        NSNumber *zero = [NSNumber numberWithInt:0];
        id existingIntelligence = [story objectForKey:@"intelligence"];
        NSMutableDictionary *intelligence = [existingIntelligence isKindOfClass:[NSDictionary class]] ?
                                            [existingIntelligence mutableCopy] : [NSMutableDictionary dictionary];
        [intelligence setObject:[zero copy] forKey:@"feed"];
        [intelligence addEntriesFromDictionary:[scorer scoresForStory:story]];

        for (NSString *feed in [classifiers objectForKey:@"feeds"]) {
            int currentFeed = [[intelligence objectForKey:@"feed"] intValue];
            if (currentFeed > -2 && currentFeed <= 0 &&
                [storyFeedId isEqualToString:feed]) {
                int score = [[[classifiers objectForKey:@"feeds"] objectForKey:feed] intValue];
                [intelligence setObject:[NSNumber numberWithInt:score] forKey:@"feed"];
            }
        }
        
        [newStory setObject:intelligence forKey:@"intelligence"];
        [newFeedStories addObject:newStory];
    }

    // StoryScoreRefresher.swift asks the server for the stories whose scores StoryClassifierScorer.swift couldn't settle.
    [self.storyScoreRefresher noteUncertainStories:scorer.uncertainStoryHashes forFeedId:feedIdStr];
    [self showRescoredStories:newFeedStories];
}

// NewsBlurAppDelegate.m puts the loaded stories back once recalculateIntelligenceScores: or StoryScoreRefresher.swift
// has rescored them, and works out again which ones the list shows: a story whose score rose to the selected
// intelligence level joins the list, and a sticky one stays though its score fell. When the stories shown change, the
// pager lays out the open story's neighbors and scroll size again around it, so paging shows the stories the list
// does: the open story's page moves down when one joins above it, and the next page changes when one joins after it.
- (void)showRescoredStories:(NSArray *)stories {
    NSArray *shownStoryHashes = [storiesCollection.activeFeedStoryLocationIds copy];
    storiesCollection.activeFeedStories = stories;
    storiesCollection.storyCount = (int)stories.count;
    [storiesCollection calculateStoryLocations];
    if ([storiesCollection.activeFeedStoryLocationIds isEqualToArray:shownStoryHashes]) return;

    StoryPagesViewController *pages = self.storyPagesViewController;
    if (pages.retainsDuoSourceArticle || [self.feedDetailViewController hasRetainedFirstPageStory]) return;
    NSInteger openLocation = [storiesCollection locationOfStoryId:pages.currentPage.activeStoryId];
    if (openLocation >= 0) {
        [pages relayoutPagesKeepingCurrentPageAtLocation:openLocation];
    }
}

- (void)changeActiveFeedDetailRow {
    [self.feedDetailViewController changeActiveFeedDetailRow];
}

- (void)loadStoryDetailView {
    [self loadStoryDetailViewAnimated:YES];
}

- (void)loadStoryDetailViewAnimated:(BOOL)animated {
    //    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone || self.isCompactWidth) {
    //        [self showDetailViewController:detailViewController sender:self];
    //        feedsNavigationController.navigationItem.hidesBackButton = YES;
    //    }
    
    if (-appDelegate.findingStoryStartDate.timeIntervalSinceNow > 10) {
        self.inFindingStoryMode = NO;
        self.findingStoryStartDate = nil;
        self.findingStoryDictionary = nil;
        self.tryFeedStoryId = nil;
        self.tryFeedFeedId = nil;
        self.tryFeedStoryTitle = nil;
    }
    
    NSInteger activeStoryLocation = [storiesCollection locationOfActiveStory];
    [self loadStoryDetailViewAtLocation:activeStoryLocation animated:animated];
}

- (void)loadStoryDetailViewAtLocation:(NSInteger)location animated:(BOOL)animated {
    if (location >= 0) {
        if (self.storyPagesViewController == nil) {
            [self.detailViewController checkLayout];
        }

        animated = animated && !self.tryFeedCategory;
        [self.storyPagesViewController view];
        [self.storyPagesViewController.view setNeedsLayout];
        [self.storyPagesViewController.view layoutIfNeeded];

        self.feedDetailViewController.cameFromFeedsList = NO;
        NSDictionary *params = @{@"location" : @(location), @"animated" : @(animated)};

        if (self.isCompactWidth) {
            [self performSelector:@selector(deferredChangePage:) withObject:params afterDelay:0.0];
        } else {
            [self deferredChangePage:params];
        }
    }

    [MBProgressHUD hideHUDForView:self.storyPagesViewController.view animated:YES];
    if (self.storyPagesViewController.view) {
        [ReaderToastCardView hideInView:self.storyPagesViewController.view animated:YES];
    }
}

- (void)deferredChangePage:(NSDictionary *)params {
    __weak typeof(self) weakSelf = self;
    BOOL openingReader = [self.storyPagesViewController shouldOpenReaderImmediately];
    [self.storyPagesViewController preparePageForPresentation:[params[@"location"] integerValue] animated:[params[@"animated"] boolValue] openReaderImmediately:openingReader completion:^(NSInteger location) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) return;
        [strongSelf.storyPagesViewController changePage:location animated:[params[@"animated"] boolValue]];
        [strongSelf.storyPagesViewController animateIntoPlace:YES];
        // NewsBlurAppDelegate.m keeps the loaded article behind an explicitly reopened Duo feed sidebar.
        if (!strongSelf.detailViewController.preservesExpandedFeedsReveal) {
            [strongSelf showDetailViewController:strongSelf.detailViewController sender:strongSelf];
        }
        [strongSelf.detailViewController collapseFeedListIfNeededForStory];
    }];
}

- (void)setTitle:(NSString *)title {
    UILabel *label = [[UILabel alloc] init];
    [label setFont:[UIFont boldSystemFontOfSize:16.0]];
    [label setBackgroundColor:[UIColor clearColor]];
    [label setTextColor:UIColorFromRGB(0x404040)];
    [label setText:title];
    [label setShadowOffset:CGSizeMake(0, -1)];
    [label setShadowColor:UIColorFromRGB(0xFAFAFA)];
    [label sizeToFit];
    [feedsNavigationController.navigationBar.topItem setTitleView:label];
}

- (void)showOriginalStory:(NSURL *)url {
    [self showOriginalStory:url sender:nil];
}

- (void)showOriginalStory:(NSURL *)url sender:(id)sender {
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    
    if (!url) {
        UIAlertController* alert = [UIAlertController alertControllerWithTitle:[NBLocalization text:@"Nowhere to go"]
                                                                       message:[NBLocalization text:@"The story doesn't link anywhere."]
                                                                preferredStyle:UIAlertControllerStyleAlert];
        
        UIAlertAction* defaultAction = [UIAlertAction actionWithTitle:[NBLocalization text:@"Oh well"] style:UIAlertActionStyleDefault
                                                              handler:^(UIAlertAction * action) {}];
        
        [alert addAction:defaultAction];
        [feedsNavigationController presentViewController:alert animated:YES completion:nil];
        return;
    }
    
    NSString *storyBrowser = [preferences stringForKey:@"story_browser"];
    
    if ([storyBrowser isEqualToString:@"system"] || [storyBrowser isEqualToString:@"safari"]) {
        // There is no way to force opening in Safari if the default browser on macOS is not Safari.
        [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
        //        [[UIApplication sharedApplication] openURL:url];
        return;
    } else if ([storyBrowser isEqualToString:@"chrome"] &&
               [[UIApplication sharedApplication] canOpenURL:[NSURL URLWithString:@"googlechrome-x-callback://"]]) {
        NSString *openingURL = [url.absoluteString stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]];
        NSURL *callbackURL = [NSURL URLWithString:@"newsblur://"];
        NSString *callback = [callbackURL.absoluteString stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]];
        NSString *sourceName = [[[NSBundle mainBundle]objectForInfoDictionaryKey:@"CFBundleName"] stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]];
        
        NSURL *activityURL = [NSURL URLWithString:
                              [NSString stringWithFormat:@"googlechrome-x-callback://x-callback-url/open/?url=%@&x-success=%@&x-source=%@",
                               openingURL,
                               callback,
                               sourceName]];
        
        [[UIApplication sharedApplication] openURL:activityURL options:@{} completionHandler:nil];
        return;
    } else if ([storyBrowser isEqualToString:@"opera_mini"] &&
               [[UIApplication sharedApplication] canOpenURL:[NSURL URLWithString:@"opera-http://"]]) {
        
        
        NSString *operaURL;
        NSRange prefix = [[url absoluteString] rangeOfString: @"http"];
        if (NSNotFound != prefix.location) {
            operaURL = [[url absoluteString]
                        stringByReplacingCharactersInRange: prefix
                        withString:                         @"opera-http"];
        }
        
        [[UIApplication sharedApplication] openURL:[NSURL URLWithString:operaURL] options:@{} completionHandler:nil];
        return;
    } else if ([storyBrowser isEqualToString:@"firefox"]) {
        NSString *encodedURL = [url.absoluteString stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]];
        NSString *firefoxURL = [NSString stringWithFormat:@"%@%@", @"firefox://open-url?url=", encodedURL];
        [[UIApplication sharedApplication] openURL:[NSURL URLWithString:firefoxURL] options:@{} completionHandler:nil];
    } else if ([storyBrowser isEqualToString:@"edge"]){
        NSString *edgeURL;
        NSRange prefix = [[url absoluteString] rangeOfString: @"http"];
        
        if (NSNotFound != prefix.location) {
            edgeURL = [[url absoluteString]
                       stringByReplacingCharactersInRange: prefix
                       withString: @"microsoft-edge-http"];
        }
        
        [[UIApplication sharedApplication] openURL:[NSURL URLWithString:edgeURL] options:@{} completionHandler:nil];
    } else if ([storyBrowser isEqualToString:@"brave"]){
        NSString *encodedURL = [url.absoluteString stringByAddingPercentEncodingWithAllowedCharacters:[NSCharacterSet URLHostAllowedCharacterSet]];
        NSString *braveURL = [NSString stringWithFormat:@"%@%@", @"brave://open-url?url=", encodedURL];
        [[UIApplication sharedApplication] openURL:[NSURL URLWithString:braveURL] options:@{} completionHandler:nil];
    } else if ([storyBrowser isEqualToString:@"inappsafari"]) {
        [self showSafariViewControllerWithURL:url useReader:NO];
    } else if ([storyBrowser isEqualToString:@"inappsafarireader"]) {
        [self showSafariViewControllerWithURL:url useReader:YES];
    } else {
        [self showInAppBrowser:url withCustomTitle:nil fromSender:sender];
    }
}

- (void)showInAppBrowser:(NSURL *)url withCustomTitle:(NSString *)customTitle fromSender:(id)sender {
#if TARGET_OS_MACCATALYST
//    [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
    [AuxSceneDelegate openWindowForURL:url customTitle:customTitle];
#else
    if (!originalStoryViewController) {
        originalStoryViewController = [[OriginalStoryViewController alloc] init];
    }
    
    self.activeOriginalStoryURL = url;
    originalStoryViewController.customPageTitle = customTitle;
    
    BOOL usesCompactPhoneNavigation = self.isPhone && (!self.detailViewController || self.detailViewController.isPhoneOrCompact);
    if (!usesCompactPhoneNavigation) {
        if ([sender isKindOfClass:[UIBarButtonItem class]]) {
            [originalStoryViewController view]; // Force viewDidLoad
            [originalStoryViewController loadInitialStory];
            [self showPopoverWithViewController:originalStoryViewController contentSize:CGSizeMake(600.0, 1000.0) barButtonItem:sender];
        } else if ([sender isKindOfClass:[UITableViewCell class]]) {
            UITableViewCell *cell = (UITableViewCell *)sender;
            
            [originalStoryViewController view]; // Force viewDidLoad
            [originalStoryViewController loadInitialStory];
            [self showPopoverWithViewController:originalStoryViewController contentSize:CGSizeMake(600.0, 1000.0) sourceView:cell sourceRect:cell.bounds];
        } else {
            [originalStoryViewController view]; // Force viewDidLoad
            [originalStoryViewController loadInitialStory];
            [self showPopoverWithViewController:originalStoryViewController contentSize:CGSizeMake(600.0, 1000.0) sender:sender];
        }
    } else {
        if ([[feedsNavigationController viewControllers]
             containsObject:originalStoryViewController]) {
            return;
        }
        [originalStoryViewController view]; // Force viewDidLoad
        [originalStoryViewController loadInitialStory];
        [feedsNavigationController showViewController:originalStoryViewController sender:self];
    }
#endif
}

- (void)showSafariViewControllerWithURL:(NSURL *)url useReader:(BOOL)useReader {
#if TARGET_OS_MACCATALYST
    [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
#else
    SFSafariViewControllerConfiguration *config = [SFSafariViewControllerConfiguration new];
    config.entersReaderIfAvailable = useReader;
    
    NSRange prefix = [[url absoluteString] rangeOfString: @"http"];
    if (url == nil || NSNotFound == prefix.location) {
        [self informError:@"URL scheme invalid"];
        return;
    }
    
    self.safariViewController = [[SFSafariViewController alloc] initWithURL:url configuration:config];
    self.safariViewController.delegate = self;
    [self.storyPagesViewController setNavigationBarHidden:NO];
    
    [feedsNavigationController presentViewController:self.safariViewController animated:YES completion:nil];
#endif
}

- (BOOL)showingSafariViewController {
    return self.safariViewController.delegate != nil;
}

- (void)safariViewControllerDidFinish:(SFSafariViewController *)controller {
    // You'd think doing this in the dismiss completion block would work... but nope.
    [self performSelector:@selector(deferredSafariCleanup) withObject:nil afterDelay:0.2];
    controller.delegate = nil;
    [controller dismissViewControllerAnimated:YES completion:nil];
}

- (void)deferredSafariCleanup {
    //    if (!self.isPhone) {
    //        self.navigationController.view.frame = CGRectMake(self.navigationController.view.frame.origin.x, self.navigationController.view.frame.origin.y, self.isPortrait ? 270.0 : 370.0, self.navigationController.view.frame.size.height);
    //    }
    
    [self.storyPagesViewController reorientPages];
}

- (void)navigationController:(UINavigationController *)_navigationController willShowViewController:(UIViewController *)viewController animated:(BOOL)animated {
    if ([viewController isKindOfClass:[SFSafariViewController class]] || [viewController isKindOfClass:[FontSettingsViewController class]]) {
        [_navigationController setNavigationBarHidden:YES animated:YES];
    } else {
        [_navigationController setNavigationBarHidden:NO animated:YES];
    }
}

- (UINavigationController *)addSiteNavigationController {
    if (!_addSiteNavigationController) {
        self.addSiteNavigationController = [[UINavigationController alloc] initWithRootViewController:self.addSiteViewController];
        self.addSiteNavigationController.delegate = self;
    }
    
    return _addSiteNavigationController;
}

- (UINavigationController *)fontSettingsNavigationController {
    if (!_fontSettingsNavigationController) {
        self.fontSettingsNavigationController = [[UINavigationController alloc] initWithRootViewController:self.fontSettingsViewController];
        self.fontSettingsNavigationController.delegate = self;
    }
    
    return _fontSettingsNavigationController;
}

- (void)closeOriginalStory {
    if (self.originalStoryViewController.presentingViewController) {
        [self.originalStoryViewController dismissViewControllerAnimated:YES completion:nil];
    } else if (self.isPhone) {
        if ([[feedsNavigationController viewControllers] containsObject:originalStoryViewController]) {
            [feedsNavigationController popToViewController:self.storyPagesViewController animated:YES];
        }
    }
}

- (void)hideStoryDetailView {
    [self showFeedsListAnimated:YES];
}

- (void)showFeedsListAnimated:(BOOL)animated {
    [self.detailViewController cancelCompactNavigationRestoration];
    [self.storyPagesViewController cancelPendingStoryPresentation];
    if (self.splitViewController.isCollapsed) {
        [self.feedsNavigationController popToRootViewControllerAnimated:animated];
    } else {
        [self showColumn:UISplitViewControllerColumnPrimary debugInfo:@"showFeedsListAnimated" animated:animated];
    }
}

//- (NSDictionary *)activeStory {
//    return activeStory;
//}
//
//- (void)setActiveStory:(NSDictionary *)newActiveStory {
//    NSLog(@"🪿 setActiveStory: %@ -> %@", activeStory[@"story_title"], newActiveStory[@"story_title"]);  // log
//
//    activeStory = newActiveStory;
//}

#pragma mark -
#pragma mark Siri Shortcuts

- (void)handleUserActivity:(NSUserActivity *)activity {
    if ([activity.activityType isEqualToString:NSUserActivityTypeBrowsingWeb]) {
        [self handleUniversalLink:activity.webpageURL];
    } else if ([activity.activityType isEqualToString:@"com.newsblur.refresh"]) {
        //        [self.feedsNavigationController popToRootViewControllerAnimated:NO];
        //        [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
        [self showFeedsListAnimated:NO];
        [self.feedsViewController refreshFeedList];
    } else if ([activity.activityType isEqualToString:@"com.newsblur.gotoFolder"]) {
        NSString *folder = activity.userInfo[@"folder"];

        //        [self.feedsNavigationController popToRootViewControllerAnimated:NO];
        //        [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
        [self showFeedsListAnimated:NO];
        [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:folder];
    } else if ([activity.activityType isEqualToString:@"com.newsblur.gotoFeed"]) {
        NSString *folder = activity.userInfo[@"folder"];
        NSString *feedID = activity.userInfo[@"feedID"];

        //        [self.feedsNavigationController popToRootViewControllerAnimated:NO];
        //        [self.splitViewController showColumn:UISplitViewControllerColumnPrimary];
        [self showFeedsListAnimated:NO];

        if (folder != nil) {
            [self loadFolder:folder feedID:feedID];
        }
    }
}

- (void)handleUniversalLink:(NSURL *)url {
    if (!url) return;

    // NewsBlurAppDelegate.m opens an invite link, /team/join/<token>, on the team join screen (TeamJoin.swift).
    if ([TeamJoinScreen openLink:url]) return;
    NSString *path = url.path;
    if ([path hasPrefix:@"/briefing"]) {
        // Extract story hash from query parameter: /briefing?story=hash
        NSURLComponents *components = [NSURLComponents componentsWithURL:url resolvingAgainstBaseURL:NO];
        NSString *storyHash = nil;
        for (NSURLQueryItem *item in components.queryItems) {
            if ([item.name isEqualToString:@"story"]) {
                storyHash = item.value;
                break;
            }
        }
        [self openDailyBriefingWithStoryHash:storyHash];
    }
}

- (void)openDailyBriefingWithStoryHash:(NSString *)storyHash {
    if (!self.activeUsername) {
        self.pendingDailyBriefingStoryHash = [DailyBriefingStartupDecision pendingStoryHashForStoryHash:storyHash];
        return;
    }

    self.pendingDailyBriefingStoryHash = nil;

    [self popToRootWithCompletion:^{
        if (storyHash.length > 0) {
            self.inFindingStoryMode = YES;
            self.findingStoryStartDate = [NSDate date];
            self.findingStoryDictionary = nil;
            self.tryFeedStoryId = storyHash;
            self.tryFeedFeedId = nil;
            self.tryFeedStoryTitle = nil;
        }
        [self loadRiverFeedDetailView:self.feedDetailViewController withFolder:@"daily_briefing"];
    }];
}

- (void)donateRefresh {
    NSUserActivity *activity = [[NSUserActivity alloc] initWithActivityType:@"com.newsblur.refresh"];
    
    activity.title = [NBLocalization text:@"Refresh NewsBlur"];
    activity.userInfo = @{};
    activity.requiredUserInfoKeys = [NSSet new];
    activity.eligibleForSearch = YES;
    activity.eligibleForPrediction = YES;
    activity.suggestedInvocationPhrase = @"Refresh NewsBlur";
    
    CSSearchableItemAttributeSet *attributes = [[CSSearchableItemAttributeSet alloc] initWithItemContentType:(NSString *)kUTTypeItem];
    
    attributes.contentDescription = @"Fetch new stories in NewsBlur.";
    
    activity.contentAttributeSet = attributes;
    
    self.userActivity = activity;
    [self.userActivity becomeCurrent];
}

- (void)donateFolder {
    NSUserActivity *activity = [[NSUserActivity alloc] initWithActivityType:@"com.newsblur.gotoFolder"];
    NSString *folder = storiesCollection.activeFolder;
    NSString *title = storiesCollection.activeTitle;
    
    if (folder == nil || title == nil) {
        return;
    } else if ([folder isEqualToString:@"river_blurblogs"]) {
        activity.title = [NBLocalization text:@"Read All Shared Stories"];
    } else if ([folder isEqualToString:@"river_global"]) {
        activity.title = [NBLocalization text:@"Read Global Shared Stories"];
    } else if ([folder isEqualToString:@"trending:well_read"]) {
        activity.title = [NBLocalization text:@"Read Widely Read Stories"];
    } else if ([folder isEqualToString:@"trending:long_reads"]) {
        activity.title = [NBLocalization text:@"Read Long Reads"];
    } else if ([folder isEqualToString:@"trending:good_reads"]) {
        activity.title = [NBLocalization text:@"Read Good Reads"];
    } else if ([folder isEqualToString:@"dashboard"]) {
        activity.title = [NBLocalization text:@"NewsBlur Dashboard"];
    } else if ([folder isEqualToString:@"everything"]) {
        activity.title = [NBLocalization text:@"Read All the Stories"];
    } else if ([folder isEqualToString:@"infrequent"]) {
        activity.title = [NBLocalization text:@"Read Infrequent Site Stories"];
    } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
        activity.title = [NSString stringWithFormat:[NBLocalization text:@"Read %@"], [NBLocalization text:@"Highlights"]];
    } else if (storiesCollection.isSavedView && storiesCollection.activeSavedStoryTag) {
        activity.title = [NSString stringWithFormat:[NBLocalization text:@"Read %@"], storiesCollection.activeSavedStoryTag];
    } else if ([folder isEqualToString:@"widget_stories"]) {
        activity.title = [NBLocalization text:@"Read Widget Site Stories"];
    } else if ([folder isEqualToString:@"read_stories"]) {
        activity.title = [NBLocalization text:@"Re-read Stories"];
    } else if ([folder isEqualToString:@"saved_searches"]) {
        activity.title = [NBLocalization text:@"Re-read Saved Searches"];
    } else if ([folder isEqualToString:@"saved_stories"]) {
        activity.title = [NBLocalization text:@"Re-read Saved Stories"];
    } else {
        activity.title = [NSString stringWithFormat:[NBLocalization text:@"Read %@"], title];
    }
    
    activity.userInfo = @{@"folder" : folder};
    activity.requiredUserInfoKeys = [NSSet setWithObject:@"folder"];
    activity.eligibleForSearch = YES;
    activity.eligibleForPrediction = YES;
    activity.suggestedInvocationPhrase = activity.title;
    
    CSSearchableItemAttributeSet *attributes = [[CSSearchableItemAttributeSet alloc] initWithItemContentType:(NSString *)kUTTypeItem];
    
    attributes.contentDescription = [NSString stringWithFormat:[NBLocalization text:@"Go to the %@ folder in NewsBlur."], title];
    
    activity.contentAttributeSet = attributes;
    
    self.userActivity = activity;
    [self.userActivity becomeCurrent];
}

- (void)donateFeed {
    NSUserActivity *activity = [[NSUserActivity alloc] initWithActivityType:@"com.newsblur.gotoFeed"];
    NSString *folder = storiesCollection.activeFolder;
    NSDictionary *feed = storiesCollection.activeFeed;
    NSString *title = storiesCollection.activeTitle;
    NSString *feedID = [NSString stringWithFormat:@"%@", feed[@"id"]];
    
    activity.title = [NSString stringWithFormat:[NBLocalization text:@"Read %@"], title];
    activity.eligibleForSearch = YES;
    
    if (folder != nil) {
        activity.userInfo = @{@"folder" : folder, @"feedID" : feedID};
        activity.requiredUserInfoKeys = [NSSet setWithArray:@[@"folder", @"feedID"]];
    } else {
        activity.userInfo = @{@"feedID" : feedID};
        activity.requiredUserInfoKeys = [NSSet setWithArray:@[@"feedID"]];
    }
    
    activity.eligibleForPrediction = YES;
    activity.suggestedInvocationPhrase = activity.title;
    
    CSSearchableItemAttributeSet *attributes = [[CSSearchableItemAttributeSet alloc] initWithItemContentType:(NSString *)kUTTypeItem];
    BOOL isSocial = [self isSocialFeed:feedID];
    BOOL isSaved = [self isSavedFeed:feedID];
    UIImage *thumbnailImage = [self getFavicon:feedID isSocial:isSocial isSaved:isSaved];
    UIImage *scaledImage = [Utilities imageWithImage:thumbnailImage convertToSize:CGSizeMake(128, 128)];
    
    attributes.contentDescription = [NSString stringWithFormat:[NBLocalization text:@"Go to the %@ feed in NewsBlur."], title];
    attributes.thumbnailData = UIImagePNGRepresentation(scaledImage);
    
    activity.contentAttributeSet = attributes;
    
    self.userActivity = activity;
    [self.userActivity becomeCurrent];
}

#pragma mark - Text View

- (void)populateDictTextFeeds {
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSDictionary *textFeeds = [preferences dictionaryForKey:@"feeds:text"];
    if (!textFeeds) {
        self.dictTextFeeds = [[NSMutableDictionary alloc] init];
    } else {
        self.dictTextFeeds = [textFeeds mutableCopy];
    }
    
}

- (BOOL)isFeedInTextView:(id)feedId {
    id text = [self.dictTextFeeds objectForKey:feedId];
    if (text != nil) return YES;
    return NO;
}

- (void)toggleFeedTextView:(id)feedId {
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    if ([self.dictTextFeeds objectForKey:feedId]) {
        [self.dictTextFeeds removeObjectForKey:feedId];
    } else {
        [self.dictTextFeeds setObject:[NSNumber numberWithBool:YES] forKey:feedId];
    }
    
    [preferences setObject:self.dictTextFeeds forKey:@"feeds:text"];
    [preferences synchronize];
}

#pragma mark - Unread Counts

- (void)populateDictUnreadCounts {
    [self.database inDatabase:^(FMDatabase *db) {
        FMResultSet *cursor = [db executeQuery:@"SELECT * FROM unread_counts"];
        
        while ([cursor next]) {
            NSDictionary *unreadCounts = [cursor resultDictionary];
            [self.dictUnreadCounts setObject:unreadCounts forKey:[unreadCounts objectForKey:@"feed_id"]];
        }
        
        [cursor close];
    }];
}

- (NSInteger)unreadCount {
    if (storiesCollection.isRiverView || storiesCollection.isSocialRiverView) {
        return [self unreadCountForFolder:nil];
    } else {
        return [self unreadCountForFeed:nil];
    }
}

- (NSInteger)allUnreadCount {
    NSInteger total = 0;
    for (id key in self.dictSocialFeeds) {
        NSDictionary *feed = [self.dictSocialFeeds objectForKey:key];
        total += [[feed objectForKey:@"ps"] integerValue];
        total += [[feed objectForKey:@"nt"] integerValue];
        NSLog(@"feed title and number is %@ %i", [feed objectForKey:@"feed_title"], ([[feed objectForKey:@"ps"] intValue] + [[feed objectForKey:@"nt"] intValue]));
        NSLog(@"total is %ld", (long)total);
    }
    
    for (id key in self.dictUnreadCounts) {
        NSDictionary *feed = [self.dictUnreadCounts objectForKey:key];
        total += [[feed objectForKey:@"ps"] intValue];
        total += [[feed objectForKey:@"nt"] intValue];
        //        NSLog(@"feed title and number is %@ %i", [feed objectForKey:@"feed_title"], ([[feed objectForKey:@"ps"] intValue] + [[feed objectForKey:@"nt"] intValue]));
        //        NSLog(@"total is %i", total);
    }
    
    return total;
}

- (NSInteger)unreadCountForFeed:(NSString *)feedId {
    NSInteger total = 0;
    NSDictionary *feed;
    
    if (feedId) {
        NSString *feedIdStr = [feedId isKindOfClass:[NSString class]] ? feedId : [NSString stringWithFormat:@"%@", feedId];
        // NewsBlurAppDelegate.m uses hasPrefix: instead of containsString: to avoid StringHelper's lowercaseString allocations.
        if ([feedIdStr hasPrefix:@"social:"]) {
            feed = [self.dictSocialFeeds objectForKey:feedIdStr];
        } else {
            feed = [self.dictUnreadCounts objectForKey:feedIdStr];
        }
        
    } else {
        id activeId = [storiesCollection.activeFeed objectForKey:@"id"];
        NSString *feedIdStr = [activeId isKindOfClass:[NSString class]] ? activeId : [NSString stringWithFormat:@"%@", activeId];
        feed = [self.dictUnreadCounts objectForKey:feedIdStr];
    }
    
    total += [[feed objectForKey:@"ps"] intValue];
    if (self.isSavedStoriesIntelligenceMode) {
        NSInteger savedCount = [self.dictSavedStoryFeedCounts[feedId] integerValue];
        total += savedCount;
    }
    NSInteger intelligence = [self selectedIntelligence];
    if (intelligence <= 0) {
        total += [[feed objectForKey:@"nt"] intValue];
    }
    if (intelligence <= -1) {
        total += [[feed objectForKey:@"ng"] intValue];
    }
    
    return total;
}

- (NSInteger)unreadCountForFolder:(NSString *)folderName {
    NSInteger total = 0;
    NSArray *folder;
    
    if ([folderName isEqual:@"river_blurblogs"] ||
        (!folderName && [storiesCollection.activeFolder isEqual:@"river_blurblogs"])) {
        for (id feedId in self.dictSocialFeeds) {
            total += [self unreadCountForFeed:feedId];
        }
    } else if ([folderName isEqual:@"river_global"] ||
               (!folderName && [storiesCollection.activeFolder isEqual:@"river_global"])) {
        total = 0;
    } else if ([folderName hasPrefix:@"trending:"] ||
               (!folderName && [storiesCollection.activeFolder hasPrefix:@"trending:"])) {
        total = 0;
    } else if ([folderName isEqual:@"dashboard"] ||
               [folderName isEqual:@"everything"] ||
               [folderName isEqual:@"infrequent"] ||
               (!folderName && ([storiesCollection.activeFolder isEqual:@"dashboard"] ||
                                [storiesCollection.activeFolder isEqual:@"everything"] ||
                                [storiesCollection.activeFolder isEqual:@"infrequent"]))) {
        NSInteger intelligence = [self selectedIntelligence];
        BOOL savedMode = self.isSavedStoriesIntelligenceMode;
        NSDictionary *unreadCounts = self.dictUnreadCounts;
        if (!savedMode) {
            NSDictionary *socialFeeds = self.dictSocialFeeds;
            for (id feedId in unreadCounts) {
                NSDictionary *feed = ([feedId isKindOfClass:[NSString class]] && [feedId hasPrefix:@"social:"]) ?
                    [socialFeeds objectForKey:feedId] : [unreadCounts objectForKey:feedId];
                total += [[feed objectForKey:@"ps"] intValue];
                if (intelligence <= 0) {
                    total += [[feed objectForKey:@"nt"] intValue];
                }
                if (intelligence <= -1) {
                    total += [[feed objectForKey:@"ng"] intValue];
                }
            }
        } else {
            for (id feedId in unreadCounts) {
                total += [self unreadCountForFeed:feedId];
            }
        }
    } else {
        if (!folderName) {
            folder = [self.dictFolders objectForKey:storiesCollection.activeFolder];
        } else {
            folder = [self.dictFolders objectForKey:folderName];
        }
        
        for (id feedId in folder) {
            total += [self unreadCountForFeed:feedId];
        }
    }
    
    return total;
}


- (UnreadCounts *)splitUnreadCountForFeed:(NSString *)feedId {
    UnreadCounts *counts = [UnreadCounts alloc];
    NSDictionary *feedCounts;
    
    if (!feedId) {
        feedId = [storiesCollection.activeFeed objectForKey:@"id"];
    }
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    feedCounts = [self.dictUnreadCounts objectForKey:feedIdStr];
    
    NSDictionary *feed = [self.dictFeeds objectForKey:feedIdStr];
    BOOL isActive = [[feed objectForKey:@"active"] boolValue];
    
    if (!isActive) {
        return counts;
    }
    
    counts.ps += [[feedCounts objectForKey:@"ps"] intValue];
    counts.nt += [[feedCounts objectForKey:@"nt"] intValue];
    counts.ng += [[feedCounts objectForKey:@"ng"] intValue];
    
    return counts;
}

- (UnreadCounts *)splitUnreadCountForFolder:(NSString *)folderName {
    UnreadCounts *counts = [UnreadCounts alloc];
    NSArray *folder;
    
    if ([[self.folderCountCache objectForKey:folderName] boolValue]) {
        counts.ps = [[self.folderCountCache objectForKey:[NSString stringWithFormat:@"%@-ps", folderName]] intValue];
        counts.nt = [[self.folderCountCache objectForKey:[NSString stringWithFormat:@"%@-nt", folderName]] intValue];
        counts.ng = [[self.folderCountCache objectForKey:[NSString stringWithFormat:@"%@-ng", folderName]] intValue];
        return counts;
    }
    
    if ([folderName isEqual:@"river_blurblogs"] ||
        (!folderName && [storiesCollection.activeFolder isEqual:@"river_blurblogs"])) {
        for (id feedId in self.dictSocialFeeds) {
            [counts addCounts:[self splitUnreadCountForFeed:feedId]];
        }
    } else if ([folderName isEqual:@"river_global"] ||
               (!folderName && [storiesCollection.activeFolder isEqual:@"river_global"])) {
        // Nothing for global
    } else if ([folderName hasPrefix:@"trending:"] ||
               (!folderName && [storiesCollection.activeFolder hasPrefix:@"trending:"])) {
        // Nothing for trending
    } else if ([folderName isEqual:@"dashboard"] ||
               [folderName isEqual:@"everything"] ||
               [folderName isEqual:@"infrequent"] ||
               (!folderName && ([storiesCollection.activeFolder isEqual:@"dashboard"] ||
                                [storiesCollection.activeFolder isEqual:@"everything"] ||
                                [storiesCollection.activeFolder isEqual:@"infrequent"]))) {
        NSMutableSet *uniqueFeeds = [NSMutableSet new];
        for (NSArray *folder in [self.dictFolders allValues]) {
            for (id feedId in folder) {
                if ([feedId isKindOfClass:[NSString class]] && [self isSavedFeed:feedId]) {
                    // Skip saved feeds which have fake unread counts.
                    continue;
                }
                [uniqueFeeds addObject:feedId];
            }
        }
        for (NSString *feedId in uniqueFeeds) {
            [counts addCounts:[self splitUnreadCountForFeed:feedId]];
        }
    } else {
        if (!folderName) {
            folder = [self.dictFolders objectForKey:storiesCollection.activeFolder];
        } else {
            folder = [self.dictFolders objectForKey:folderName];
        }
        
        for (id feedId in folder) {
            [counts addCounts:[self splitUnreadCountForFeed:feedId]];
        }
    }
    
    if (!self.folderCountCache) {
        self.folderCountCache = [[NSMutableDictionary alloc] init];
    }
    [self.folderCountCache setObject:[NSNumber numberWithBool:YES] forKey:folderName];
    [self.folderCountCache setObject:[NSNumber numberWithInt:counts.ps] forKey:[NSString stringWithFormat:@"%@-ps", folderName]];
    [self.folderCountCache setObject:[NSNumber numberWithInt:counts.nt] forKey:[NSString stringWithFormat:@"%@-nt", folderName]];
    [self.folderCountCache setObject:[NSNumber numberWithInt:counts.ng] forKey:[NSString stringWithFormat:@"%@-ng", folderName]];
    
    return counts;
}

- (BOOL)isFolderCollapsed:(NSString *)folderName {
    if (!self.collapsedFolders) {
        self.collapsedFolders = [[NSMutableDictionary alloc] init];
        NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
        for (NSString *folderName in self.dictFoldersArray) {
            NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@",
                                     folderName];
            if ([userPreferences boolForKey:collapseKey]) {
                [self.collapsedFolders setObject:folderName forKey:folderName];
            }
        }
    }
    return !![self.collapsedFolders objectForKey:folderName];
}

- (BOOL)isFolderOrParentCollapsed:(NSString *)folderName {
    if ([self isFolderCollapsed:folderName]) {
        return YES;
    }
    
    if (![self hasParentFolder:folderName]) {
        return NO;
    }
    
    NSString *parentFolder = [self extractParentFolderName:folderName];
    
    return [self isFolderOrParentCollapsed:parentFolder];
}

#pragma mark - Story Management

- (NSDictionary *)markVisibleStoriesRead {
    NSMutableDictionary *feedsStories = [NSMutableDictionary dictionary];
    for (NSDictionary *story in storiesCollection.activeFeedStories) {
        if ([[story objectForKey:@"read_status"] intValue] != 0) {
            continue;
        }
        NSString *feedIdStr = [NSString stringWithFormat:@"%@",[story objectForKey:@"story_feed_id"]];
        NSDictionary *feed = [self getFeed:feedIdStr];
        if (![feedsStories objectForKey:feedIdStr]) {
            [feedsStories setObject:[NSMutableArray array] forKey:feedIdStr];
        }
        NSMutableArray *stories = [feedsStories objectForKey:feedIdStr];
        [stories addObject:[story objectForKey:@"story_hash"]];
        [storiesCollection markStoryRead:story feed:feed];
    }
    return feedsStories;
}

#pragma mark -
#pragma mark Mark as read

- (void)markActiveFolderAllRead {
    if ([storiesCollection.activeFolder isEqual:@"dashboard"] || [storiesCollection.activeFolder isEqual:@"everything"] || [storiesCollection.activeFolder isEqual:@"infrequent"]) {
        for (NSString *folderName in self.dictFoldersArray) {
            for (id feedId in [self.dictFolders objectForKey:folderName]) {
                [self markFeedAllRead:feedId];
            }
        }
    } else {
        for (id feedId in [self.dictFolders objectForKey:storiesCollection.activeFolder]) {
            [self markFeedAllRead:feedId];
        }
    }
}

- (void)markFeedAllRead:(id)feedId {
    // NewsBlurAppDelegate.m applies bulk reads optimistically, including when their requests fail offline.
    [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:self.activeUsername host:self.url];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
    NSMutableDictionary *unreadCounts = [NSMutableDictionary dictionary];
    
    [unreadCounts setValue:[NSNumber numberWithInt:0] forKey:@"ps"];
    [unreadCounts setValue:[NSNumber numberWithInt:0] forKey:@"nt"];
    [unreadCounts setValue:[NSNumber numberWithInt:0] forKey:@"ng"];
    
    [self.dictUnreadCounts setObject:unreadCounts forKey:feedIdStr];
}

- (void)markFeedReadInCache:(NSArray *)feedIds {
    if (feedIds.count) {
        [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:self.activeUsername host:self.url];
    }
    dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_HIGH, 0ul);
    dispatch_async(queue, ^{
        [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            [db executeUpdate:[NSString
                               stringWithFormat:@"UPDATE unread_counts SET ps = 0, nt = 0, ng = 0 "
                               "WHERE feed_id IN (\"%@\")",
                               [feedIds componentsJoinedByString:@"\",\""]]];
            [db executeUpdate:[NSString
                               stringWithFormat:@"DELETE FROM unread_hashes "
                               "WHERE story_feed_id IN (\"%@\")",
                               [feedIds componentsJoinedByString:@"\",\""]]];
        }];
    });
}

- (void)markFeedReadInCache:(NSArray *)feedIds cutoffTimestamp:(NSInteger)cutoff {
    [self markFeedReadInCache:feedIds cutoffTimestamp:cutoff older:YES];
}

- (void)markFeedReadInCache:(NSArray *)feedIds cutoffTimestamp:(NSInteger)cutoff older:(BOOL)older {
    if (feedIds.count) {
        [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:self.activeUsername host:self.url];
    }
    // NewsBlurAppDelegate.m includes the selected story, matching reader/models.py's cutoff adjustment.
    NSString *direction = older ? @"<=" : @">=";
    // NewsBlurAppDelegate.m finds the feeds with a cached unread story in range in one query, so marking a river of
    // hundreds of feeds only reads and writes the few that have something to change.
    NSMutableSet *feedIdsInRange = [NSMutableSet set];
    [self.database inDatabase:^(FMDatabase *db) {
        NSString *sql = [NSString stringWithFormat:@"SELECT DISTINCT story_feed_id FROM unread_hashes "
                         "WHERE story_timestamp %@ ?", direction];
        FMResultSet *cursor = [db executeQuery:sql, @(cutoff)];
        while ([cursor next]) {
            NSString *feedIdInRange = [cursor stringForColumnIndex:0];
            if (feedIdInRange) [feedIdsInRange addObject:feedIdInRange];
        }
        [cursor close];
    }];
    for (NSString *feedId in feedIds) {
        NSString *feedIdString = [NSString stringWithFormat:@"%@", feedId];
        if (![feedIdsInRange containsObject:feedIdString]) continue;
        NSDictionary *unreadCounts = [self.dictUnreadCounts objectForKey:feedIdString];
        NSMutableDictionary *newUnreadCounts = [unreadCounts mutableCopy] ?: [@{@"ps": @0, @"nt": @0, @"ng": @0} mutableCopy];
        NSMutableArray *stories = [NSMutableArray array];
        
        [self.database inDatabase:^(FMDatabase *db) {
            NSString *sql = [NSString stringWithFormat:@"SELECT * FROM stories s "
                             "INNER JOIN unread_hashes uh ON s.story_hash = uh.story_hash "
                             "WHERE s.story_feed_id = ? AND s.story_timestamp %@ ?", direction];
            FMResultSet *cursor = [db executeQuery:sql, feedIdString, @(cutoff)];
            
            while ([cursor next]) {
                NSDictionary *story = [cursor resultDictionary];
                [stories addObject:[NSJSONSerialization
                                    JSONObjectWithData:[[story objectForKey:@"story_json"]
                                                        dataUsingEncoding:NSUTF8StringEncoding]
                                    options:0 error:nil]];
            }
            
            [cursor close];
        }];
        
        for (NSDictionary *story in stories) {
            NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
            if (score > 0) {
                int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ps"] intValue] - 1);
                [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ps"];
            } else if (score == 0) {
                int unreads = MAX(0, [[newUnreadCounts objectForKey:@"nt"] intValue] - 1);
                [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"nt"];
            } else if (score < 0) {
                int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ng"] intValue] - 1);
                [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ng"];
            }
            [self.dictUnreadCounts setObject:newUnreadCounts forKey:feedIdString];
        }
        
        [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            for (NSDictionary *story in stories) {
                NSMutableDictionary *newStory = [story mutableCopy];
                [newStory setObject:[NSNumber numberWithInt:1] forKey:@"read_status"];
                NSString *storyHash = [newStory objectForKey:@"story_hash"];
                [db executeUpdate:@"UPDATE stories SET story_json = ? WHERE story_hash = ?",
                 [newStory JSONRepresentation],
                 storyHash];
            }
            NSString *deleteSql = [NSString
                                   stringWithFormat:@"DELETE FROM unread_hashes "
                                   "WHERE story_feed_id = ? "
                                   "AND story_timestamp %@ ?", direction];
            [db executeUpdate:deleteSql, feedIdString, @(cutoff)];
            [db executeUpdate:@"UPDATE unread_counts SET ps = ?, nt = ?, ng = ? WHERE feed_id = ?",
             [newUnreadCounts objectForKey:@"ps"],
             [newUnreadCounts objectForKey:@"nt"],
             [newUnreadCounts objectForKey:@"ng"],
             feedIdString];
        }];
    }
    [self.folderCountCache removeAllObjects];
}

- (void)markStoryAsRead:(NSString *)storyHash inFeed:(NSString *)feed withCallback:(void(^)(void))callback {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_hashes_as_read",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:storyHash forKey:@"story_hash"];
    
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSLog(@"Marked as read: %@", storyHash);
        callback();
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed marked as read, queueing: %@", storyHash);
        NSMutableDictionary *stories = [NSMutableDictionary dictionary];
        [stories setObject:@[storyHash] forKey:feed];
        [self queueReadStories:stories];
        callback();
    }];
}

- (void)markStoryAsStarred:(NSString *)storyHash withCallback:(void(^)(void))callback {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_hash_as_starred",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:storyHash forKey:@"story_hash"];
    
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSLog(@"Marked as starred: %@", storyHash);
        [[TimelessReadsStore shared] recordSaved:YES forStoryHash:storyHash appDelegate:self];
        callback();
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed marked as starred: %@", storyHash);
        callback();
    }];
}

- (void)markStoriesRead:(NSDictionary *)stories inFeeds:(NSArray *)feeds cutoffTimestamp:(NSInteger)cutoff {
    // Must be offline and marking all as read, so load all stories.
    
    if (stories && [[stories allKeys] count]) {
        [self queueReadStories:stories];
    }
    
    if ([feeds count]) {
        NSMutableDictionary *feedsStories = [NSMutableDictionary dictionary];
        
        [self.database inDatabase:^(FMDatabase *db) {
            NSString *sql = [NSString stringWithFormat:@"SELECT u.story_feed_id, u.story_hash "
                             "FROM unread_hashes u WHERE u.story_feed_id IN (\"%@\")",
                             [feeds componentsJoinedByString:@"\",\""]];
            if (cutoff) {
                sql = [NSString stringWithFormat:@"%@ AND u.story_timestamp <= %ld", sql, (long)cutoff];
            }
            FMResultSet *cursor = [db executeQuery:sql];
            
            while ([cursor next]) {
                NSDictionary *story = [cursor resultDictionary];
                NSString *feedIdStr = [story objectForKey:@"story_feed_id"];
                NSString *storyHash = [story objectForKey:@"story_hash"];
                
                if (![feedsStories objectForKey:feedIdStr]) {
                    [feedsStories setObject:[NSMutableArray array] forKey:feedIdStr];
                }
                
                NSMutableArray *stories = [feedsStories objectForKey:feedIdStr];
                [stories addObject:storyHash];
            }
            
            [cursor close];
        }];
        [self queueReadStories:feedsStories];
        if (cutoff) {
            [self markFeedReadInCache:[feedsStories allKeys] cutoffTimestamp:cutoff];
        } else {
            for (NSString *feedId in [feedsStories allKeys]) {
                [self markFeedAllRead:feedId];
            }
            [self markFeedReadInCache:[feedsStories allKeys]];
        }
    }
}

- (void)finishMarkAsRead:(NSDictionary *)story {
    StoryDetailViewController *pages[] = {self.storyPagesViewController.previousPage,
                                        self.storyPagesViewController.currentPage,
                                        self.storyPagesViewController.nextPage};
    for (NSUInteger index = 0; index < 3; index++) {
        StoryDetailViewController *page = pages[index];
        if (!page) continue;
        if ([[page.activeStory objectForKey:@"story_hash"]
             isEqualToString:[story objectForKey:@"story_hash"]] &&
            (page.isRecentlyUnread || self.feedDetailViewController.isMarkReadManually)) {
            page.isRecentlyUnread = NO;
            [self.storyPagesViewController refreshHeaders];
        }
    }
    
    // NewsBlurAppDelegate.m updates traversal after the read count changes, deferring off-screen toolbar work
    // while the story titles table is actively scrolling.
    UITableView *titlesTable = self.feedDetailViewController.storyTitlesTable;
    BOOL activelyScrollingTitles = titlesTable.window != nil && (titlesTable.dragging || titlesTable.decelerating);
    if (activelyScrollingTitles && self.storyPagesViewController.viewIfLoaded.window == nil) {
        self.storyPagesViewController.needsNextPreviousButtonsUpdate = YES;
    } else {
        [self.storyPagesViewController setNextPreviousButtons];
    }
    [self.feedsViewController deferredReloadFeedTitlesTable];
    
    [self.storyPagesViewController reloadWidget];
}

- (void)finishMarkAsUnread:(NSDictionary *)story {
    StoryDetailViewController *pages[] = {self.storyPagesViewController.previousPage,
                                        self.storyPagesViewController.currentPage,
                                        self.storyPagesViewController.nextPage};
    for (NSUInteger index = 0; index < 3; index++) {
        StoryDetailViewController *page = pages[index];
        if (!page) continue;
        if ([[page.activeStory objectForKey:@"story_hash"]
             isEqualToString:[story objectForKey:@"story_hash"]]) {
            page.isRecentlyUnread = YES;
            [self.storyPagesViewController refreshHeaders];
        }
    }
    BOOL storyIsInCurrentCollection = self.storiesCollection == nil;
    for (NSDictionary *listedStory in self.storiesCollection.activeFeedStories) {
        if ([[listedStory objectForKey:@"story_hash"] isEqualToString:[story objectForKey:@"story_hash"]]) {
            storyIsInCurrentCollection = YES;
            break;
        }
    }
    // NewsBlurAppDelegate.m must not change source progress for an article retained outside the browsed collection.
    if (storyIsInCurrentCollection) {
        [self.storyPagesViewController setNextPreviousButtons];
        originalStoryCount += 1;
    }
    
    [self.feedsViewController reloadFeedTitlesTable];
}

- (void)failedMarkAsUnread:(NSDictionary *)params {
    if (![self.storyPagesViewController failedMarkAsUnread:params]) {
        [self.feedDetailViewController failedMarkAsUnread:params];
        [self.storyPagesViewController failedMarkAsUnread:params];
    }
    [self.feedDetailViewController reloadWithSizing];
}

- (void)finishMarkAsSaved:(NSDictionary *)params {
    [self.storyPagesViewController finishMarkAsSaved:params];
    [self.feedDetailViewController finishMarkAsSaved:params];
}

- (void)failedMarkAsSaved:(NSDictionary *)params {
    if (![self.storyPagesViewController failedMarkAsSaved:params]) {
        [self.feedDetailViewController failedMarkAsSaved:params];
        [self.storyPagesViewController failedMarkAsSaved:params];
    }
    [self.feedDetailViewController reloadWithSizing];
}

- (void)finishMarkAsUnsaved:(NSDictionary *)params {
    [self.storyPagesViewController finishMarkAsUnsaved:params];
    [self.feedDetailViewController finishMarkAsUnsaved:params];
}

- (void)failedMarkAsUnsaved:(NSDictionary *)params {
    if (![self.storyPagesViewController failedMarkAsUnsaved:params]) {
        [self.feedDetailViewController failedMarkAsUnsaved:params];
        [self.storyPagesViewController failedMarkAsUnsaved:params];
    }
    [self.feedDetailViewController reloadWithSizing];
}


- (NSInteger)adjustSavedStoryCount:(NSString *)tagName direction:(NSInteger)direction {
    NSString *savedTagId = [NSString stringWithFormat:@"saved:%@", tagName];
    NSMutableDictionary *newTag = [[self.dictSavedStoryTags objectForKey:savedTagId] mutableCopy];
    if (!newTag) {
        newTag = [@{@"ps": [NSNumber numberWithInt:0],
                    @"feed_title": tagName
                  } mutableCopy];
    }
    NSInteger newCount = [[newTag objectForKey:@"ps"] integerValue] + direction;
    [newTag setObject:[NSNumber numberWithInteger:newCount] forKey:@"ps"];
    NSMutableDictionary *savedStoryDict = [[NSMutableDictionary alloc] init];
    for (NSString *tagId in [self.dictSavedStoryTags allKeys]) {
        if ([tagId isEqualToString:savedTagId]) {
            if (newCount > 0) {
                [savedStoryDict setObject:newTag forKey:tagId];
            }
        } else {
            [savedStoryDict setObject:[self.dictSavedStoryTags objectForKey:tagId]
                               forKey:tagId];
        }
    }
    
    // If adding a tag, it won't already be in dictSavedStoryTags
    if (![self.dictSavedStoryTags objectForKey:savedStoryDict] && newCount > 0) {
        [savedStoryDict setObject:newTag forKey:savedTagId];
    }
    self.dictSavedStoryTags = savedStoryDict;
    
    return newCount;
}

// NewsBlurAppDelegate.m reloads the interactions list when RealtimeUpdates.swift hears of a new one while it's showing.
- (void)refreshVisibleInteractions {
    if (!self.activitiesViewController.isViewLoaded || !self.activitiesViewController.view.window) return;
    [self.activitiesViewController refreshInteractions];
}

- (NSArray *)updateStarredStoryCounts:(NSDictionary *)results {
    if ([results objectForKey:@"starred_count"]) {
        self.savedStoriesCount = [[results objectForKey:@"starred_count"] intValue];
    }
    
    if (!self.savedStoriesCount) return [[NSArray alloc] init];
    
    NSMutableDictionary *savedStoryDict = [NSMutableDictionary dictionary];
    NSMutableDictionary *savedStoryFeedCounts = [NSMutableDictionary dictionary];
    NSMutableArray *savedStories = [NSMutableArray array];
    
    if (![results objectForKey:@"starred_counts"] ||
        [[results objectForKey:@"starred_counts"] isKindOfClass:[NSNull class]]) {
        return savedStories;
    }
    
    for (NSDictionary *userTag in [results objectForKey:@"starred_counts"]) {
        id feedId = [userTag objectForKey:@"feed_id"];
        
        if (![feedId isKindOfClass:[NSNull class]]) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
            savedStoryFeedCounts[feedIdStr] = userTag[@"count"];
            
            continue;
        }

        // NewsBlurAppDelegate.m pins Highlights first under Saved Stories whenever count > 0.
        if ([[userTag objectForKey:@"is_highlights"] boolValue]) {
            NSInteger count = [[userTag objectForKey:@"count"] integerValue];
            if (count <= 0) continue;
            NSString *savedHighlightsId = @"saved-highlights";
            NSDictionary *highlightsEntry = @{@"ps": [userTag objectForKey:@"count"],
                                              @"feed_title": [NBLocalization text:@"Highlights"],
                                              @"id": savedHighlightsId,
                                              @"is_highlights": @YES};
            [savedStories insertObject:savedHighlightsId atIndex:0];
            [savedStoryDict setObject:highlightsEntry forKey:savedHighlightsId];
            [self.dictUnreadCounts setObject:@{@"ps": [userTag objectForKey:@"count"],
                                               @"nt": [NSNumber numberWithInt:0],
                                               @"ng": [NSNumber numberWithInt:0]}
                                      forKey:savedHighlightsId];
            continue;
        }
        
        if ([[userTag objectForKey:@"tag"] isKindOfClass:[NSNull class]] ||
            [[userTag objectForKey:@"tag"] isEqualToString:@""]) continue;
        NSString *savedTagId = [NSString stringWithFormat:@"saved:%@", [userTag objectForKey:@"tag"]];
        NSDictionary *savedTag = @{@"ps": [userTag objectForKey:@"count"],
                                   @"feed_title": [userTag objectForKey:@"tag"],
                                   @"id": [userTag objectForKey:@"tag"],
                                   @"tag": [userTag objectForKey:@"tag"]};
        [savedStories addObject:savedTagId];
        [savedStoryDict setObject:savedTag forKey:savedTagId];
        [self.dictUnreadCounts setObject:@{@"ps": [userTag objectForKey:@"count"],
                                           @"nt": [NSNumber numberWithInt:0],
                                           @"ng": [NSNumber numberWithInt:0]}
                                  forKey:savedTagId];
    }
    
    self.dictSavedStoryTags = savedStoryDict;
    self.dictSavedStoryFeedCounts = savedStoryFeedCounts;
    
    return savedStories;
}

- (NSArray *)updateSavedSearches:(NSDictionary *)results {
    NSArray *savedSearches = results[@"saved_searches"];
    NSInteger count = 0;
    NSMutableArray *feedIds = [NSMutableArray arrayWithCapacity:savedSearches.count];
    
    for (NSDictionary *search in savedSearches) {
        NSString *feedStr = search[@"feed_id"];
        NSString *prefix = @"feed:";
        
        if ([feedStr hasPrefix:prefix]) {
            feedStr = [feedStr substringFromIndex:prefix.length];
        }
        
        if ([feedStr isEqualToString:@"river:"]) {
            feedStr = @"river:everything";
        } else if ([feedStr isEqualToString:@"starred"]) {
            feedStr = @"river:saved_stories";
        } else if ([feedStr isEqualToString:@"starred-highlights"] ||
                   ([feedStr isEqualToString:@"starred:highlights"] && ![self.dictSavedStoryTags objectForKey:@"saved:highlights"])) {
            feedStr = @"saved-highlights";
        } else if ([feedStr hasPrefix:@"starred:"]) {
            feedStr = [@"saved:" stringByAppendingString:[feedStr substringFromIndex:[@"starred:" length]]];
        }
        
        NSString *feedId = [NSString stringWithFormat:@"%@?%@", feedStr, search[@"query"]];
        
        [feedIds addObject:feedId];
        count++;
    }
    
    self.savedSearchesCount = count;
    
    return feedIds;
}

- (void)renameFeed:(NSString *)newTitle {
    NSMutableDictionary *newActiveFeed = [storiesCollection.activeFeed mutableCopy];
    [newActiveFeed setObject:newTitle forKey:@"feed_title"];
    storiesCollection.activeFeed = newActiveFeed;
}

- (void)renameFolder:(NSString *)newTitle {
    storiesCollection.activeFolder = newTitle;
}

- (void)showMarkReadMenuWithFeedIds:(NSArray *)feedIds collectionTitle:(NSString *)collectionTitle visibleUnreadCount:(NSInteger)visibleUnreadCount barButtonItem:(UIBarButtonItem *)barButtonItem completionHandler:(void (^)(BOOL marked))completionHandler {
    [self showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:visibleUnreadCount olderNewerCollection:nil olderNewerStory:nil barButtonItem:barButtonItem sourceView:nil sourceRect:CGRectZero extraItems:nil completionHandler:completionHandler];
}

- (void)showMarkReadMenuWithFeedIds:(NSArray *)feedIds collectionTitle:(NSString *)collectionTitle sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect completionHandler:(void (^)(BOOL marked))completionHandler {
    [self showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:0 olderNewerCollection:nil olderNewerStory:nil barButtonItem:nil sourceView:sourceView sourceRect:sourceRect extraItems:nil completionHandler:completionHandler];
}

- (void)showMarkReadMenuWithFeedIds:(NSArray *)feedIds collectionTitle:(NSString *)collectionTitle visibleUnreadCount:(NSInteger)visibleUnreadCount sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect completionHandler:(void (^)(BOOL marked))completionHandler {
    [self showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle visibleUnreadCount:visibleUnreadCount olderNewerCollection:nil olderNewerStory:nil barButtonItem:nil sourceView:sourceView sourceRect:sourceRect extraItems:nil completionHandler:completionHandler];
}

- (void)showMarkOlderNewerReadMenuWithStoriesCollection:(StoriesCollection *)olderNewerCollection story:(NSDictionary *)olderNewerStory sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect extraItems:(NSArray *)extraItems completionHandler:(void (^)(BOOL marked))completionHandler {
    [self showMarkReadMenuWithFeedIds:nil collectionTitle:nil visibleUnreadCount:0 olderNewerCollection:storiesCollection olderNewerStory:olderNewerStory barButtonItem:nil sourceView:sourceView sourceRect:sourceRect extraItems:extraItems completionHandler:completionHandler];
}

- (void)showMarkReadMenuWithFeedIds:(NSArray *)feedIds collectionTitle:(NSString *)collectionTitle visibleUnreadCount:(NSInteger)visibleUnreadCount olderNewerCollection:(StoriesCollection *)olderNewerCollection olderNewerStory:(NSDictionary *)olderNewerStory barButtonItem:(UIBarButtonItem *)barButtonItem sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect extraItems:(NSArray *)extraItems completionHandler:(void (^)(BOOL marked))completionHandler {
    if (!self.markReadMenuViewController) {
        self.markReadMenuViewController = [MarkReadMenuViewController new];
        self.markReadMenuViewController.modalPresentationStyle = UIModalPresentationPopover;
    }
    
    self.markReadMenuViewController.collectionTitle = collectionTitle;
    self.markReadMenuViewController.feedIds = feedIds;
    self.markReadMenuViewController.visibleUnreadCount = visibleUnreadCount;
    self.markReadMenuViewController.olderNewerStoriesCollection = olderNewerCollection;
    self.markReadMenuViewController.olderNewerStory = olderNewerStory;
    self.markReadMenuViewController.extraItems = extraItems;
    self.markReadMenuViewController.completionHandler = completionHandler;
    self.markReadMenuViewController.menuTableView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentAlways;
    
    [self showPopoverWithViewController:self.markReadMenuViewController contentSize:CGSizeZero barButtonItem:barButtonItem sourceView:sourceView sourceRect:sourceRect permittedArrowDirections:UIPopoverArrowDirectionAny];
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize sender:(id)sender {
#if TARGET_OS_MACCATALYST
    if ([sender conformsToProtocol:@protocol(UIPopoverPresentationControllerSourceItem)] &&
        ![sender isKindOfClass:[UIBarButtonItem class]] && ![sender isKindOfClass:[UIView class]]) {
        [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:nil sourceItem:sender sourceView:nil sourceRect:CGRectZero permittedArrowDirections:UIPopoverArrowDirectionAny];
        return;
    }
#endif
    if ([sender isKindOfClass:[UITableViewCell class]]) {
        UITableViewCell *cell = (UITableViewCell *)sender;

        [self showPopoverWithViewController:viewController contentSize:contentSize sourceView:cell sourceRect:cell.bounds];
    } else if ([sender isKindOfClass:[UIBarButtonItem class]]) {
        [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:sender];
    } else if ([sender isKindOfClass:[UIView class]]) {
        UIView *view = (UIView *)sender;
        [self showPopoverWithViewController:viewController contentSize:contentSize sourceView:view sourceRect:view.bounds];
    } else if ([sender isKindOfClass:[NSValue class]]) {
        CGRect frame = [sender CGRectValue];

        [self showPopoverWithViewController:viewController contentSize:contentSize sourceView:self.storyPagesViewController.view sourceRect:frame];
    } else {
        // Fallback: use the feeds view as source
        [self showPopoverWithViewController:viewController contentSize:contentSize sourceView:self.feedsViewController.view sourceRect:CGRectMake(0, 0, 1, 1)];
    }
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize barButtonItem:(UIBarButtonItem *)barButtonItem {
    [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:barButtonItem sourceView:nil sourceRect:CGRectZero permittedArrowDirections:UIPopoverArrowDirectionAny];
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect {
    [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:nil sourceView:sourceView sourceRect:sourceRect permittedArrowDirections:UIPopoverArrowDirectionAny];
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect permittedArrowDirections:(UIPopoverArrowDirection)permittedArrowDirections {
    [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:nil sourceView:sourceView sourceRect:sourceRect permittedArrowDirections:permittedArrowDirections];
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize barButtonItem:(UIBarButtonItem *)barButtonItem sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect permittedArrowDirections:(UIPopoverArrowDirection)permittedArrowDirections {
    [self showPopoverWithViewController:viewController contentSize:contentSize barButtonItem:barButtonItem sourceItem:nil sourceView:sourceView sourceRect:sourceRect permittedArrowDirections:permittedArrowDirections];
}

- (void)showPopoverWithViewController:(UIViewController *)viewController contentSize:(CGSize)contentSize barButtonItem:(UIBarButtonItem *)barButtonItem sourceItem:(id<UIPopoverPresentationControllerSourceItem>)sourceItem sourceView:(UIView *)sourceView sourceRect:(CGRect)sourceRect permittedArrowDirections:(UIPopoverArrowDirection)permittedArrowDirections {
    if (viewController == self.navigationControllerForPopover.presentedViewController) {
        return; // nothing to do, already showing this controller
    }
    
    viewController.modalPresentationStyle = UIModalPresentationPopover;
    viewController.preferredContentSize = contentSize;
    
    if ([viewController respondsToSelector:@selector(addKeyCommand:)]) {
        [viewController addKeyCommand:[UIKeyCommand keyCommandWithInput:@"." modifierFlags:UIKeyModifierCommand action:@selector(hidePopover)]];
        [viewController addKeyCommand:[UIKeyCommand keyCommandWithInput:UIKeyInputEscape modifierFlags:0 action:@selector(hidePopover)]];
    }
    
    UIPopoverPresentationController *popoverPresentationController = viewController.popoverPresentationController;
    popoverPresentationController.delegate = self;
    popoverPresentationController.backgroundColor = UIColorFromRGB(NEWSBLUR_WHITE_COLOR);
    popoverPresentationController.permittedArrowDirections = permittedArrowDirections;
    
#if TARGET_OS_MACCATALYST
    if (barButtonItem && barButtonItem == self.feedDetailViewController.settingsBarButton) {
        UINavigationController *feedDetailNavController = self.feedDetailViewController.navigationController;
        barButtonItem = nil;
        sourceView = feedDetailNavController.view;
        if (self.splitViewController.isFeedsListHidden) {
            sourceRect = CGRectMake(224, 0, 20, 20);
        } else {
            sourceRect = CGRectMake(152, 0, 20, 20);
        }
    } else if (barButtonItem && barButtonItem == self.storyPagesViewController.fontSettingsButton) {
        UINavigationController *storiesNavController = self.storyPagesViewController.navigationController;
        barButtonItem = nil;
        sourceView = storiesNavController.view;
        sourceRect = CGRectMake(storiesNavController.view.frame.size.width - 59, 0, 20, 20);
    }
#endif
    
    if (sourceItem) {
        // NewsBlurAppDelegate.m lets Catalyst track the native toolbar item through window and sidebar changes.
        popoverPresentationController.sourceItem = sourceItem;
    } else if (barButtonItem) {
        popoverPresentationController.barButtonItem = barButtonItem;
    } else {
        popoverPresentationController.sourceView = sourceView;
        popoverPresentationController.sourceRect = sourceRect;
    }
    
    // NewsBlurAppDelegate.m waits for the previous menu to finish dismissing before opening its destination.
    [self hidePopoverAnimated:YES completion:^{
        [self.navigationControllerForPopover presentViewController:viewController animated:YES completion:^{
            popoverPresentationController.passthroughViews = nil;
        }];
    }];
}

- (void)hidePopoverAnimated:(BOOL)animated completion:(void (^)(void))completion {
    UIViewController *presentedViewController = self.navigationControllerForPopover.presentedViewController;
    if (!presentedViewController || presentedViewController.presentationController.presentationStyle != UIModalPresentationPopover) {
        if (completion) {
            completion();
        }
        return;
    }
    
    [presentedViewController dismissViewControllerAnimated:animated completion:completion];
    [self.feedsNavigationController.topViewController becomeFirstResponder];
}

- (BOOL)hidePopoverAnimated:(BOOL)animated {
    UIViewController *presentedViewController = self.navigationControllerForPopover.presentedViewController;
    if (!presentedViewController || presentedViewController.presentationController.presentationStyle != UIModalPresentationPopover)
        return NO;
    
    [presentedViewController dismissViewControllerAnimated:animated completion:nil];
    [self.feedsNavigationController.topViewController becomeFirstResponder];
    return YES;
}

- (void)hidePopover {
    [self hidePopoverAnimated:YES];
    [self.modalNavigationController dismissViewControllerAnimated:YES completion:nil];
}

- (UINavigationController *)navigationControllerForPopover {
#if TARGET_OS_MACCATALYST
    return self.storyPagesViewController.navigationController ?: self.feedsNavigationController;
#else
    return self.feedsNavigationController;
#endif
}

#pragma mark -
#pragma mark Story functions

+ (int)computeStoryScore:(NSDictionary *)intelligence {
    int score = 0;
    int title = [[intelligence objectForKey:@"title"] intValue];
    int titleRegex = [[intelligence objectForKey:@"title_regex"] intValue];
    int author = [[intelligence objectForKey:@"author"] intValue];
    int authorRegex = [[intelligence objectForKey:@"author_regex"] intValue];
    int tags = [[intelligence objectForKey:@"tags"] intValue];
    int text = [[intelligence objectForKey:@"text"] intValue];
    int textRegex = [[intelligence objectForKey:@"text_regex"] intValue];
    int url = [[intelligence objectForKey:@"url"] intValue];
    int urlRegex = [[intelligence objectForKey:@"url_regex"] intValue];
    int prompt = [[intelligence objectForKey:@"prompt"] intValue];

    // NewsBlurAppDelegate.m: Same order as compute_story_score in apps/analyzer/models.py. The AI prompt score
    // is a classifier like any other: +1 for a focus match, -1 for a hidden match, 0 when it didn't match.
    int score_max = MAX(title, MAX(titleRegex, MAX(author, MAX(authorRegex, MAX(tags, MAX(text, MAX(textRegex, MAX(url, MAX(urlRegex, prompt)))))))));
    int score_min = MIN(title, MIN(titleRegex, MIN(author, MIN(authorRegex, MIN(tags, MIN(text, MIN(textRegex, MIN(url, MIN(urlRegex, prompt)))))))));

    // A Hide (-2) on any classifier always wins, even over likes
    if (score_min <= -2) return score_min;

    if (score_max > 0)      score = score_max;
    else if (score_min < 0) score = score_min;

    if (score == 0) score = [[intelligence objectForKey:@"feed"] intValue];

//    NSLog(@"%d/%d -- %d: %@", score_max, score_min, score, intelligence);
    return score;
}

#pragma mark - Feed Management

- (BOOL)hasParentFolder:(NSString *)folderName {
    return [folderName containsString:@" ▸ "];
}

- (NSString *)extractParentFolderName:(NSString *)folderName {
    if ([folderName containsString:@"Top Level"] ||
        [folderName isEqual:@"dashboard"] ||
        [folderName isEqual:@"everything"] ||
        [folderName isEqual:@"infrequent"]) {
        folderName = @"";
    }
    
    if ([folderName containsString:@" ▸ "]) {
        NSInteger lastFolderLoc = [folderName rangeOfString:@" ▸ "
                                                    options:NSBackwardsSearch].location;
        folderName = [folderName substringToIndex:lastFolderLoc];
    } else {
        folderName = @"— Top Level —";
    }
    
    return folderName;
}

- (NSString *)extractFolderName:(NSString *)folderName {
    if (folderName == nil) {
        return @"";
    }

    if ([folderName containsString:@"Top Level"] ||
        [folderName isEqual:@"dashboard"] ||
        [folderName isEqual:@"everything"] ||
        [folderName isEqual:@"infrequent"]) {
        folderName = @"";
    }
    if ([folderName containsString:@" ▸ "]) {
        NSInteger folder_loc = [folderName rangeOfString:@" ▸ "
                                                 options:NSBackwardsSearch].location;
        folderName = [folderName substringFromIndex:(folder_loc + 3)];
    }
    
    return folderName;
}

- (NSArray *)parentFoldersForFeed:(NSString *)feedId {
    NSMutableArray *folderNames = [[NSMutableArray alloc] init];
    
    for (NSString *folderName in self.dictFoldersArray) {
        NSArray *folder = [self.dictFolders objectForKey:folderName];
        if ([folder containsObject:feedId] || [folder containsObject:@(feedId.integerValue)]) {
            [folderNames addObject:[self extractFolderName:folderName]];
            [folderNames addObject:[self extractParentFolderName:folderName]];
        }
    }
    NSMutableArray *uniqueFolderNames = [[NSMutableArray alloc] init];
    for (NSString *folderName in folderNames) {
        if ([uniqueFolderNames containsObject:folderName]) continue;
        if ([folderName containsString:@"Top Level"]) continue;
        if ([folderName length] < 1) continue;
        
        [uniqueFolderNames addObject:folderName];
    }
    
    return uniqueFolderNames;
}

- (NSString *)feedIdWithoutSearchQuery:(NSString *)feedId {
    NSRange range = [feedId rangeOfString:@"?"];
    
    if (range.location == NSNotFound) {
        return feedId;
    } else {
        return [feedId substringToIndex:range.location];
    }
}

- (NSString *)searchQueryForFeedId:(NSString *)feedId {
    NSRange range = [feedId rangeOfString:@"?"];
    
    if (range.location == NSNotFound) {
        return nil;
    } else {
        return [feedId substringFromIndex:range.location + range.length];
    }
}

- (NSString *)searchFolderForFeedId:(NSString *)feedId {
    NSString *prefix = @"river:";
    
    if (![feedId hasPrefix:prefix]) {
        return nil;
    }
    
    return [[self feedIdWithoutSearchQuery:feedId] substringFromIndex:prefix.length];
}

- (NSSet<NSString *> *)subscribedFeedIdsForStoryClusters {
    NSMutableSet<NSString *> *feedIds = [NSMutableSet set];

    [self.dictFeeds enumerateKeysAndObjectsUsingBlock:^(id key, id obj, BOOL *stop) {
        NSDictionary *feed = [obj isKindOfClass:[NSDictionary class]] ? obj : nil;
        if (!feed || [feed[@"temp"] boolValue]) {
            return;
        }

        NSString *feedId = [NSString stringWithFormat:@"%@", key];
        if (feedId.length) {
            [feedIds addObject:feedId];
        }
    }];

    return [feedIds copy];
}

- (BOOL)isSubscribedFeedIdForStoryClusters:(NSString *)feedId {
    NSString *normalizedFeedId = [self feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", feedId ?: @""]];
    NSDictionary *feed = self.dictFeeds[normalizedFeedId];

    return [feed isKindOfClass:[NSDictionary class]] && ![feed[@"temp"] boolValue];
}

- (NSDictionary *)feedMetadataForStory:(NSDictionary *)story preferActiveFeeds:(BOOL)preferActiveFeeds {
    if (![story isKindOfClass:[NSDictionary class]]) {
        return nil;
    }

    id feedId = story[@"story_feed_id"];
    NSString *feedIdStr = [self feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", feedId ?: @""]];
    if (!feedIdStr.length) {
        return nil;
    }

    NSDictionary *activeFeed = [self.dictActiveFeeds[feedIdStr] isKindOfClass:[NSDictionary class]] ?
        self.dictActiveFeeds[feedIdStr] : nil;
    NSDictionary *subscribedFeed = [self.dictFeeds[feedIdStr] isKindOfClass:[NSDictionary class]] ?
        self.dictFeeds[feedIdStr] : nil;

    if (preferActiveFeeds) {
        if (activeFeed) return activeFeed;
        if (subscribedFeed) return subscribedFeed;
    } else {
        if (subscribedFeed) return subscribedFeed;
        if (activeFeed) return activeFeed;
    }

    NSMutableDictionary *storyFeed = [@{@"id": feedIdStr} mutableCopy];
    NSArray *keys = @[@"feed_title", @"favicon_fade", @"favicon_color", @"favicon_border", @"favicon_text_color", @"favicon_url", @"favicon"];
    for (NSString *key in keys) {
        id value = story[key];
        if (value && value != [NSNull null]) {
            storyFeed[key] = value;
        }
    }

    return storyFeed[@"feed_title"] ? storyFeed : nil;
}

- (NSDictionary *)getFeedWithId:(id)feedId {
     NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    
    return [self getFeed:feedIdStr];
}

- (NSDictionary *)getFeed:(NSString *)feedId {
    feedId = [self feedIdWithoutSearchQuery:feedId];
    
    NSDictionary *feed;
    if (storiesCollection.isSocialView ||
        storiesCollection.isSocialRiverView ||
        [feedId startsWith:@"social:"]) {
        feed = [self.dictActiveFeeds objectForKey:feedId];
        // this is to catch when a user is already subscribed
        if (!feed) {
            feed = [self.dictSocialFeeds objectForKey:feedId];
        }
        if (!feed) {
            feed = [self.dictFeeds objectForKey:feedId];
        }
    } else {
        feed = [self.dictFeeds objectForKey:feedId];
    }
    
    return feed;
}

- (NSDictionary *)getStory:(NSString *)storyHash {
    for (NSDictionary *story in storiesCollection.activeFeedStories) {
        if ([[story objectForKey:@"story_hash"] isEqualToString:storyHash]) {
            return story;
        }
    }
    return nil;
}

#pragma mark -
#pragma mark Feed Templates

+ (void)fillGradient:(CGRect)r startColor:(UIColor *)startColor endColor:(UIColor *)endColor {
    CGContextRef context = UIGraphicsGetCurrentContext();
    UIGraphicsPushContext(context);
    
    CGGradientRef gradient;
    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
    CGFloat locations[2] = {0.0f, 1.0f};
    CGFloat startRed, startGreen, startBlue, startAlpha;
    CGFloat endRed, endGreen, endBlue, endAlpha;
    
    [startColor getRed:&startRed green:&startGreen blue:&startBlue alpha:&startAlpha];
    [endColor getRed:&endRed green:&endGreen blue:&endBlue alpha:&endAlpha];
    
    CGFloat components[8] = {
        startRed, startGreen, startBlue, startAlpha,
        endRed, endGreen, endBlue, endAlpha
    };
    gradient = CGGradientCreateWithColorComponents(colorSpace, components, locations, 2);
    CGColorSpaceRelease(colorSpace);
    
    CGPoint startPoint = CGPointMake(CGRectGetMinX(r), r.origin.y);
    CGPoint endPoint = CGPointMake(startPoint.x, r.origin.y + r.size.height);
    
    CGContextDrawLinearGradient(context, gradient, startPoint, endPoint, 0);
    CGGradientRelease(gradient);
    UIGraphicsPopContext();
}

+ (UIView *)makeSimpleGradientView:(CGRect)rect startColor:(UIColor *)startColor endColor:(UIColor *)endColor {
    UIView *gradientView = [[UIView alloc] initWithFrame:rect];
    
    CAGradientLayer *gradient = [CAGradientLayer layer];
    gradient.frame = CGRectMake(0, 0, rect.size.width, rect.size.height);
    gradient.colors = @[(id)[startColor CGColor], (id)[endColor CGColor]];
    
    [gradientView.layer addSublayer:gradient];
    
    return gradientView;
}

+ (UIColor *)faviconColor:(NSString *)colorString {
    if ([colorString class] == [NSNull class] || !colorString) {
        colorString = @"505050";
    }
    unsigned int color = 0;
    NSScanner *scanner = [NSScanner scannerWithString:colorString];
    [scanner scanHexInt:&color];

    return UIColorFromFixedRGB(color);
}

+ (UIView *)makeGradientView:(CGRect)rect startColor:(NSString *)start endColor:(NSString *)end borderColor:(NSString *)borderColor {
    UIView *gradientView = [[UIView alloc] initWithFrame:rect];
    
    CAGradientLayer *gradient = [CAGradientLayer layer];
    gradient.frame = CGRectMake(0, 0, rect.size.width, rect.size.height);
    gradient.opacity = 0.7;
    if ([start class] == [NSNull class] || !start) {
        start = @"505050";
    }
    if ([end class] == [NSNull class] || !end) {
        end = @"303030";
    }
    gradient.colors = [NSArray arrayWithObjects:(id)[[self faviconColor:start] CGColor], (id)[[self faviconColor:end] CGColor], nil];
    
    CALayer *whiteBackground = [CALayer layer];
    whiteBackground.frame = CGRectMake(0, 0, rect.size.width, rect.size.height);
    whiteBackground.backgroundColor = [UIColorFromRGB(NEWSBLUR_WHITE_COLOR) colorWithAlphaComponent:0.7].CGColor;
    [gradientView.layer addSublayer:whiteBackground];
    
    [gradientView.layer addSublayer:gradient];
    
    return gradientView;
}

- (UIView *)makeFeedTitleGradient:(NSDictionary *)feed withRect:(CGRect)rect {
    UIView *gradientView;
    if (storiesCollection.isRiverView ||
        storiesCollection.isSocialView ||
        storiesCollection.isSocialRiverView ||
        storiesCollection.isSavedView ||
        storiesCollection.isReadView ||
        storiesCollection.isWidgetView) {
        gradientView = [NewsBlurAppDelegate 
                        makeGradientView:rect
                        startColor:[feed objectForKey:@"favicon_fade"] 
                        endColor:[feed objectForKey:@"favicon_color"]
                        borderColor:[feed objectForKey:@"favicon_border"]];

        UILabel *titleLabel = [[UILabel alloc] init];
        titleLabel.text = [feed objectForKey:@"feed_title"];
        titleLabel.backgroundColor = [UIColor clearColor];
        titleLabel.textAlignment = NSTextAlignmentLeft;
        titleLabel.lineBreakMode = NSLineBreakByTruncatingTail;
        titleLabel.numberOfLines = 1;
        titleLabel.font = [UIFont fontWithName:@"WhitneySSm-Medium" size:13.0];
        titleLabel.textColor = [StoryHeaderLayout feedTitleInkForBar:gradientView
                                                              paper:UIColorFromRGB(NEWSBLUR_WHITE_COLOR)
                                                       prefersBlack:[feed[@"favicon_text_color"] isEqual:@"black"]];
        titleLabel.shadowOffset = CGSizeMake(0, 1);
        titleLabel.shadowColor = [titleLabel.textColor isEqual:UIColor.blackColor]
            ? [UIColor.whiteColor colorWithAlphaComponent:0.2]
            : [UIColor.blackColor colorWithAlphaComponent:0.2];
        titleLabel.frame = CGRectMake(32, 2, rect.size.width-32, 22);
        
        NSString *feedIdStr = [NSString stringWithFormat:@"%@", [feed objectForKey:@"id"]];
        UIImage *titleImage = [self getFavicon:feedIdStr];
        UIImageView *titleImageView = [[UIImageView alloc] initWithImage:titleImage];
        titleImageView.frame = CGRectMake(8, 5, 16.0, 16.0);
        [titleLabel addSubview:titleImageView];
        
        [gradientView addSubview:titleLabel];
        [gradientView addSubview:titleImageView];
    } else {
        gradientView = [NewsBlurAppDelegate 
                        makeGradientView:CGRectMake(0, rect.origin.y, rect.size.width, 10)
                        // hard coding the 1024 as a hack for window.frame.size.width
                        startColor:[feed objectForKey:@"favicon_fade"]
                        endColor:[feed objectForKey:@"favicon_color"]
                        borderColor:[feed objectForKey:@"favicon_border"]];
    }
    
    gradientView.opaque = YES;
    
    return gradientView;
}

- (UIView *)makeFeedTitle:(NSDictionary *)feed {
    // FeedsViewController.swift reuses the active collection for each background dashboard module.
    BOOL isDashboard = self.detailViewController.storyTitlesInDashboard ||
        (storiesCollection.isRiverView && [storiesCollection.activeFolder isEqualToString:@"dashboard"]);
    // Return nil if no feed is provided and no special folder is active
    if (!feed && !storiesCollection.activeFolder && !isDashboard) {
        return nil;
    }

    UILabel *titleLabel = [[UILabel alloc] init];
    // NewsBlurAppDelegate.m indents titles in code so each title reuses its unpadded translation.
    if (isDashboard) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"NewsBlur Dashboard"]];
    } else if (storiesCollection.isSocialRiverView &&
        [storiesCollection.activeFolder isEqualToString:@"river_blurblogs"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"All Shared Stories"]];
    } else if (storiesCollection.isSocialRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"river_global"]) {
            titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Global Shared Stories"]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"trending:well_read"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Widely Read Stories"]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"trending:long_reads"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Long Reads"]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"trending:good_reads"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Good Reads"]];
    } else if (storiesCollection.isRiverView &&
               [TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
        titleLabel.text = [@"     " stringByAppendingString:[TimelessReadsStore folderTitleFor:storiesCollection.activeFolder]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"everything"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"All Site Stories"]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Infrequent Site Stories"]];
    } else if (storiesCollection.isRiverView &&
               [storiesCollection.activeFolder isEqualToString:@"daily_briefing"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Daily Briefing"]];
    } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
        if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
            titleLabel.text = [NSString stringWithFormat:@"     %@", [NBLocalization text:@"Highlights"]];
        } else {
            titleLabel.text = [NSString stringWithFormat:[NBLocalization text:@"     Saved Stories - %@"], [NBLocalization text:@"Highlights"]];
        }
    } else if (storiesCollection.isSavedView && storiesCollection.activeSavedStoryTag) {
        if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
            titleLabel.text = [NSString stringWithFormat:@"     %@", storiesCollection.activeSavedStoryTag];
        } else {
            titleLabel.text = [NSString stringWithFormat:[NBLocalization text:@"     Saved Stories - %@"], storiesCollection.activeSavedStoryTag];
        }
    } else if ([storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Widget Site Stories"]];
    } else if ([storiesCollection.activeFolder isEqualToString:@"read_stories"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Read Stories"]];
    } else if ([storiesCollection.activeFolder isEqualToString:@"saved_stories"]) {
        titleLabel.text = [@"     " stringByAppendingString:[NBLocalization text:@"Saved Stories"]];
    } else if (storiesCollection.isSocialView) {
        NSString *feedTitle = [feed objectForKey:@"feed_title"];
        if (!feedTitle || [feedTitle isKindOfClass:[NSNull class]]) {
            return nil;
        }
        titleLabel.text = [NSString stringWithFormat:@"     %@", feedTitle];
    } else if (storiesCollection.isRiverView) {
        titleLabel.text = [NSString stringWithFormat:@"     %@", storiesCollection.activeFolder];
    } else {
        NSString *feedTitle = [feed objectForKey:@"feed_title"];
        if (!feedTitle || [feedTitle isKindOfClass:[NSNull class]]) {
            return nil;
        }
        titleLabel.text = [NSString stringWithFormat:@"     %@", feedTitle];
    }
    titleLabel.backgroundColor = [UIColor clearColor];
    titleLabel.textAlignment = NSTextAlignmentLeft;
    titleLabel.font = [UIFont fontWithName:@"WhitneySSm-Medium" size:16.0];
    titleLabel.textColor = UIColorFromRGB(0x4D4C4A);
    titleLabel.lineBreakMode = NSLineBreakByTruncatingTail;
    titleLabel.numberOfLines = 1;
    titleLabel.shadowColor = UIColorFromRGB(0xF0F0F0);
    titleLabel.shadowOffset = CGSizeMake(0, 1);
    titleLabel.center = CGPointMake(0, -2);
    if (!storiesCollection.isSocialView || isDashboard) {
        titleLabel.center = CGPointMake(28, -2);
        NSString *feedIdStr = [NSString stringWithFormat:@"%@", [feed objectForKey:@"id"]];
        UIImage *titleImage;
        if (isDashboard) {
            titleImage = [UIImage imageNamed:@"saved-stories"];
        } else if (storiesCollection.isSocialRiverView &&
            [storiesCollection.activeFolder isEqualToString:@"river_global"]) {
            titleImage = [UIImage imageNamed:@"global-shares"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"trending:well_read"]) {
            titleImage = [UIImage imageNamed:@"trending-well-read"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"trending:long_reads"]) {
            titleImage = [UIImage imageNamed:@"trending-long-reads"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"trending:good_reads"]) {
            titleImage = [UIImage systemImageNamed:@"star.fill"];
        } else if (storiesCollection.isRiverView &&
                   [TimelessReadsStore isTimelessFolder:storiesCollection.activeFolder]) {
            titleImage = [TimelessReadsStore folderIconFor:storiesCollection.activeFolder];
        } else if (storiesCollection.isSocialRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"river_blurblogs"]) {
            titleImage = [UIImage imageNamed:@"all-shares"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"everything"]) {
            titleImage = [UIImage imageNamed:@"all-stories"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
            titleImage = [UIImage imageNamed:@"ak-icon-infrequent.png"];
        } else if (storiesCollection.isRiverView &&
                   [storiesCollection.activeFolder isEqualToString:@"daily_briefing"]) {
            titleImage = [UIImage imageNamed:@"briefing"];
        } else if (storiesCollection.isSavedView && storiesCollection.isHighlightsView) {
            titleImage = [UIImage imageNamed:@"highlights"];
        } else if (storiesCollection.isSavedView && storiesCollection.activeSavedStoryTag) {
            titleImage = [UIImage imageNamed:@"tag.png"];
        } else if ([storiesCollection.activeFolder isEqualToString:@"widget_stories"]) {
            titleImage = [UIImage imageNamed:@"g_icn_folder_widget.png"];
        } else if ([storiesCollection.activeFolder isEqualToString:@"read_stories"]) {
            titleImage = [UIImage imageNamed:@"indicator-unread"];
        } else if ([storiesCollection.activeFolder isEqualToString:@"saved_stories"]) {
            titleImage = [UIImage imageNamed:@"saved-stories"];
        } else if (storiesCollection.isRiverView) {
            // Check for custom folder icon
            NSString *folderName = storiesCollection.activeFolder;
            NSDictionary *customIcon = self.dictFolderIcons[folderName];
            if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(16, 16)];
            }
            if (!titleImage) {
                titleImage = [UIImage imageNamed:@"folder-open"];
            }
        } else {
            // Check for custom feed icon
            NSDictionary *customIcon = self.dictFeedIcons[feedIdStr];
            if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
                titleImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(16, 16)];
            }
            if (!titleImage) {
                titleImage = [self getFavicon:feedIdStr];
            }
        }
        UIImageView *titleImageView = [[UIImageView alloc] initWithImage:titleImage];
        titleImageView.frame = CGRectMake(0.0, 2.0, 16.0, 16.0);
        [titleLabel addSubview:titleImageView];
    }
    [titleLabel sizeToFit];

    return titleLabel;
}

- (NSString *)folderTitle:(NSString *)folder {
    if ([folder isEqualToString:@"river_blurblogs"]) {
        return @"All Shared Stories";
    } else if ([folder isEqualToString:@"river_global"]) {
        return @"Global Shared Stories";
    } else if ([folder isEqualToString:@"trending:well_read"]) {
        return @"Widely Read Stories";
    } else if ([folder isEqualToString:@"trending:long_reads"]) {
        return @"Long Reads";
    } else if ([folder isEqualToString:@"trending:good_reads"]) {
        return @"Good Reads";
    } else if ([TimelessReadsStore isTimelessFolder:folder]) {
        return [TimelessReadsStore folderTitleFor:folder];
    } else if ([folder isEqualToString:@"dashboard"]) {
        return @"NewsBlur Dashboard";
    } else if ([folder isEqualToString:@"everything"] || [folder isEqualToString:@" "]) {
        return @"All Site Stories";
    } else if ([folder isEqualToString:@"infrequent"]) {
        return @"Infrequent Site Stories";
    } else if ([folder isEqualToString:@"daily_briefing"]) {
        return @"Daily Briefing";
    } else if ([folder isEqualToString:@"widget_stories"]) {
        return @"Widget Site Stories";
    } else if ([folder isEqualToString:@"read_stories"]) {
        return @"Read Stories";
    } else if ([folder isEqualToString:@"saved_searches"]) {
        return @"Saved Searches";
    } else if ([folder isEqualToString:@"saved_stories"]) {
        return @"Saved Stories";
    } else {
        return folder;
    }
}

- (UIImage *)folderIcon:(NSString *)folder {
    if ([folder isEqualToString:@"river_global"]) {
        return [UIImage imageNamed:@"global-shares"];
    } else if ([folder isEqualToString:@"trending:well_read"]) {
        return [UIImage imageNamed:@"trending-well-read"];
    } else if ([folder isEqualToString:@"trending:long_reads"]) {
        return [UIImage imageNamed:@"trending-long-reads"];
    } else if ([folder isEqualToString:@"trending:good_reads"]) {
        return [UIImage systemImageNamed:@"star.fill"];
    } else if ([TimelessReadsStore isTimelessFolder:folder]) {
        return [TimelessReadsStore folderIconFor:folder];
    } else if ([folder isEqualToString:@"river_blurblogs"]) {
        return [UIImage imageNamed:@"all-shares"];
    } else if ([folder isEqualToString:@"dashboard"]) {
        return [UIImage imageNamed:@"saved-stories"];
    } else if ([folder isEqualToString:@"everything"]) {
        return [UIImage imageNamed:@"all-stories"];
    } else if ([folder isEqualToString:@"infrequent"]) {
        return [UIImage imageNamed:@"ak-icon-infrequent.png"];
    } else if ([folder isEqualToString:@"daily_briefing"]) {
        return [UIImage imageNamed:@"briefing"];
    } else if ([folder isEqualToString:@"widget_stories"]) {
        return [UIImage imageNamed:@"g_icn_folder_widget.png"];
    } else if ([folder isEqualToString:@"read_stories"]) {
        return [UIImage imageNamed:@"indicator-unread"];
    } else if ([folder isEqualToString:@"saved_searches"]) {
        return [UIImage imageNamed:@"search"];
    } else if ([folder isEqualToString:@"saved_stories"]) {
        return [UIImage imageNamed:@"saved-stories"];
    } else {
        // Check for custom folder icon
        NSDictionary *customIcon = self.dictFolderIcons[folder];
        if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
            UIImage *customImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(20, 20)];
            if (customImage) {
                return customImage;
            }
        }
        return [UIImage imageNamed:@"folder-open"];
    }
}

- (NSCache<NSString *, NSNumber *> *)missingFavicons {
    @synchronized (self) {
        if (!_missingFavicons) {
            _missingFavicons = [[NSCache alloc] init];
            _missingFavicons.countLimit = 4096;
        }
        return _missingFavicons;
    }
}

- (void)setDictFeeds:(NSMutableDictionary *)feeds {
    dictFeeds = feeds;
    [_feedIconRenderer cancelPreparation];
    NSCache *missingFavicons = self.missingFavicons;
    @synchronized (missingFavicons) {
        self.faviconCacheGeneration++;
        [missingFavicons removeAllObjects];
        if (!feeds) {
            [self.cachedFavicons.memoryCache removeAllObjects];
            [self.feedIconRenderer removeAllImages];
        }
    }
    if (!feeds) {
        [self.feedDetailViewController resetStoryImageSources];
        @synchronized (self.cachedStoryImages) {
            self.storyImageCacheGeneration++;
            [self.storyImageSources removeAllObjects];
            [self.storyImageRequests removeAllObjects];
        }
    }
}

- (FeedIconRenderer *)feedIconRenderer {
    @synchronized (self) {
        if (!_feedIconRenderer) {
            _feedIconRenderer = [[FeedIconRenderer alloc] init];
        }
        return _feedIconRenderer;
    }
}

- (UIImage *)preparedFavicon:(NSString *)filename size:(CGSize)size {
    if (!filename.length) return nil;
    // NewsBlurAppDelegate.m retains the original for larger uses and caches only the cell's exact rounded artwork.
    return [self.feedIconRenderer imageForKey:filename size:size loader:^UIImage *{
        return [self faviconImageForKey:filename];
    }];
}

- (void)prepareFavicons:(NSArray<FeedIconPreparationRequest *> *)requests {
    [self prepareFavicons:requests maximumRequestCount:1024];
}

- (NSObject *)prepareFavicons:(NSArray<FeedIconPreparationRequest *> *)requests maximumRequestCount:(NSInteger)maximumRequestCount {
    __weak typeof(self) weakSelf = self;
    return [self.feedIconRenderer prepare:requests maximumRequestCount:maximumRequestCount loader:^UIImage *(NSString *key) {
        return [weakSelf faviconImageForKey:key promoteOriginal:NO];
    }];
}

- (void)cancelFaviconPreparation {
    [_feedIconRenderer cancelPreparation];
}

- (void)cancelFaviconPreparation:(NSObject *)preparation {
    if (preparation) [_feedIconRenderer cancelPreparation:preparation];
}

- (NSUInteger)faviconMemoryCost:(UIImage *)image {
    if (image.CGImage) {
        return CGImageGetBytesPerRow(image.CGImage) * CGImageGetHeight(image.CGImage);
    }
    return (NSUInteger)(image.size.width * image.scale * image.size.height * image.scale * 4);
}

- (UIImage *)faviconImageForKey:(NSString *)filename {
    return [self faviconImageForKey:filename promoteOriginal:YES];
}

- (UIImage *)faviconImageForKey:(NSString *)filename promoteOriginal:(BOOL)promoteOriginal {
    if (![filename isKindOfClass:[NSString class]] || filename.length == 0) return nil;

    // NewsBlurAppDelegate.m bypasses PINCache's disk timestamp write on every memory hit.
    UIImage *image = [self.cachedFavicons.memoryCache objectForKey:filename];
    if (image) return image;

    NSCache *missingFavicons = self.missingFavicons;
    NSUInteger generation;
    NSUInteger writeGeneration;
    @synchronized (missingFavicons) {
        generation = self.faviconCacheGeneration;
        writeGeneration = self.faviconWriteGeneration;
        if ([missingFavicons objectForKey:filename]) return nil;
    }

    // NewsBlurAppDelegate.m keeps a synchronous cold fallback so existing icons never flash placeholders.
    image = [self.cachedFavicons.diskCache objectForKey:filename];
    @synchronized (missingFavicons) {
        if (generation != self.faviconCacheGeneration) return nil;
        UIImage *newerImage = [self.cachedFavicons.memoryCache objectForKey:filename];
        if (newerImage) return newerImage;
        // NewsBlurAppDelegate.m must not publish an old disk result over a concurrent favicon save.
        if (writeGeneration != self.faviconWriteGeneration) return image;
        if (image) {
            // NewsBlurAppDelegate.m keeps proactive preparation from filling memory with large originals.
            if (promoteOriginal) {
                [self.cachedFavicons.memoryCache setObject:image forKey:filename withCost:[self faviconMemoryCost:image]];
            }
        } else {
            [missingFavicons setObject:@YES forKey:filename];
        }
    }
    return image;
}

- (void)saveFavicon:(UIImage *)image feedId:(NSString *)filename {
    if (image && filename && ![image isKindOfClass:[NSNull class]] &&
        [filename class] != [NSNull class]) {
        NSCache *missingFavicons = self.missingFavicons;
        @synchronized (missingFavicons) {
            self.faviconWriteGeneration++;
            [missingFavicons removeObjectForKey:filename];
            [self.cachedFavicons.memoryCache setObject:image forKey:filename withCost:[self faviconMemoryCost:image]];
            [self.feedIconRenderer removeImageForKey:filename];
        }
        [self.cachedFavicons.diskCache setObject:image forKey:filename];
    }
}

- (UIImage *)getFavicon:(NSString *)filename {
    return [self getFavicon:filename isSocial:NO];
}

- (UIImage *)getFavicon:(NSString *)filename isSocial:(BOOL)isSocial {
    return [self getFavicon:filename isSocial:isSocial isSaved:NO];
}

- (UIImage *)getFavicon:(NSString *)filename isSocial:(BOOL)isSocial isSaved:(BOOL)isSaved {
    UIImage *image = [self faviconImageForKey:filename];
    
    if (image) {
        return image;
    } else {
        if (isSocial) {
            //            return [UIImage imageNamed:@"user_light.png"];
            return nil;
        } else if (isSaved) {
            if ([filename isEqualToString:@"saved-highlights"]) {
                return [UIImage imageNamed:@"highlights"];
            }
            return [UIImage imageNamed:@"tag.png"];
        } else {
            return [UIImage imageNamed:@"world.png"];
        }
    }
}

- (void)saveUserAvatar:(UIImage *)image forUserId:(NSString *)userId {
    if (image && userId && ![image isKindOfClass:[NSNull class]] &&
        [userId class] != [NSNull class]) {
        // Set cost based on image memory size for proper cache eviction
        NSUInteger cost = (NSUInteger)(image.size.width * image.size.height * 4);
        [self.cachedUserAvatars.memoryCache setObject:image forKey:userId withCost:cost];
        [self.cachedUserAvatars.diskCache setObject:image forKey:userId];
    }
}

- (UIImage *)getCachedUserAvatar:(NSString *)userId {
    if (!userId || [userId class] == [NSNull class]) {
        return nil;
    }
    return [self.cachedUserAvatars objectForKey:userId];
}

- (UIImage *)defaultUserAvatar {
    return [UIImage imageNamed:@"default_profile_avatar"];
}

#pragma mark -
#pragma mark Classifiers

// NewsBlurAppDelegate.m shows why a classifier save failed, and still asks the server for the site's loaded stories'
// scores: StoryScoreRefresher.swift explains why a failed save refreshes too.
- (void)failedClassifierSave:(NSURLSessionDataTask *)task feedId:(NSString *)feedId {
    BaseViewController *view;
    if (self.trainerViewController.isViewLoaded && self.trainerViewController.view.window) {
        view = self.trainerViewController;
    } else {
        view = self.storyPagesViewController.currentPage;
    }

    NSHTTPURLResponse *response = (NSHTTPURLResponse *)task.response;
    if (response.statusCode == 503) {
        [view informError:@"In maintenance mode"];
    } else {
        [view informError:@"The server barfed!"];
    }
    [self.storyScoreRefresher saveDidFailForFeedId:feedId];
}

// NewsBlurAppDelegate.m calls this just before sending each classifier save, so a score refresh asked for before the
// change can't land over its local recalculation.
- (void)startingClassifierSave:(NSString *)feedId {
    [self startingClassifierSave:feedId changesScoresOnlyTheServerKnows:NO];
}

// An AI prompt save or a scope move changes scores recalculateIntelligenceScores: can't work out, so
// StoryScoreRefresher.swift asks the server for the stories near the screen once it lands.
- (void)startingClassifierSave:(NSString *)feedId changesScoresOnlyTheServerKnows:(BOOL)serverOnly {
    [self.storyScoreRefresher saveWillStartForFeedId:feedId changesScoresOnlyTheServerKnows:serverOnly];
}

// NewsBlurAppDelegate.m refreshes the site's unread counts once a classifier save lands, then asks the server for
// loaded stories' scores if the save changed any the app couldn't settle: recalculateIntelligenceScores: can't run
// AI prompts and keeps the server's old score wherever StoryClassifierScorer.swift can't tell.
- (void)finishedClassifierSave:(NSString *)feedId {
    [self.feedsViewController refreshFeedList:feedId];
    [self.storyScoreRefresher saveDidEndForFeedId:feedId];
}

- (void)toggleAuthorClassifier:(NSString *)author feedId:(NSString *)feedId {
    [self toggleAuthorClassifier:author feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleAuthorClassifier:(NSString *)author feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    [self.trainerViewController restoreRetainedStoryClassifiers];
    int authorScore = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                         objectForKey:@"authors"]
                        objectForKey:author] intValue];
    authorScore = (authorScore > 0) ? -1 : (authorScore < 0) ? 0 : 1;
    [self _applyAuthorClassifier:author feedId:feedId score:authorScore scope:scope folderName:folderName];
}

- (void)toggleAuthorClassifier:(NSString *)author feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int authorScore = (int)explicitScore;
    if (authorScore == 0) {
        [self toggleAuthorClassifier:author feedId:feedId scope:scope folderName:folderName];
        return;
    }
    [self _applyAuthorClassifier:author feedId:feedId score:authorScore scope:scope folderName:folderName];
}

- (void)_applyAuthorClassifier:(NSString *)author feedId:(NSString *)feedId score:(int)authorScore scope:(NSString *)scope folderName:(NSString *)folderName {
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *authors = [[feedClassifiers objectForKey:@"authors"] mutableCopy];
    if (!authors) authors = [NSMutableDictionary dictionary];
    [authors setObject:[NSNumber numberWithInt:authorScore] forKey:author];
    [feedClassifiers setObject:authors forKey:@"authors"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.trainerViewController captureRetainedStoryContext];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:author
               forKey:authorScore >= 1 ? @"like_author" :
     authorScore <= -2 ? @"super_dislike_author" :
     authorScore <= -1 ? @"dislike_author" :
     @"remove_like_author"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleAuthorRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId {
    [self toggleAuthorRegexClassifier:pattern feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleAuthorRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"author_regex"]
                  objectForKey:pattern] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"author_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"author_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_author_regex" :
     score <= -2 ? @"super_dislike_author_regex" :
     score <= -1 ? @"dislike_author_regex" :
     @"remove_like_author_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleAuthorRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleAuthorRegexClassifier:pattern feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"author_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"author_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_author_regex" :
     score <= -2 ? @"super_dislike_author_regex" :
     score <= -1 ? @"dislike_author_regex" :
     @"remove_like_author_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTagClassifier:(NSString *)tag feedId:(NSString *)feedId {
    [self toggleTagClassifier:tag feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleTagClassifier:(NSString *)tag feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    [self.trainerViewController restoreRetainedStoryClassifiers];
    int tagScore = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                      objectForKey:@"tags"]
                     objectForKey:tag] intValue];
    tagScore = (tagScore > 0) ? -1 : (tagScore < 0) ? 0 : 1;
    [self _applyTagClassifier:tag feedId:feedId score:tagScore scope:scope folderName:folderName];
}

- (void)toggleTagClassifier:(NSString *)tag feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int tagScore = (int)explicitScore;
    if (tagScore == 0) {
        [self toggleTagClassifier:tag feedId:feedId scope:scope folderName:folderName];
        return;
    }
    [self _applyTagClassifier:tag feedId:feedId score:tagScore scope:scope folderName:folderName];
}

- (void)_applyTagClassifier:(NSString *)tag feedId:(NSString *)feedId score:(int)tagScore scope:(NSString *)scope folderName:(NSString *)folderName {
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *tags = [[feedClassifiers objectForKey:@"tags"] mutableCopy];
    if (!tags) tags = [NSMutableDictionary dictionary];
    [tags setObject:[NSNumber numberWithInt:tagScore] forKey:tag];
    [feedClassifiers setObject:tags forKey:@"tags"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.trainerViewController captureRetainedStoryContext];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:tag
               forKey:tagScore >= 1 ? @"like_tag" :
     tagScore <= -2 ? @"super_dislike_tag" :
     tagScore <= -1 ? @"dislike_tag" :
     @"remove_like_tag"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTitleClassifier:(NSString *)title feedId:(NSString *)feedId score:(NSInteger)score {
    [self toggleTitleClassifier:title feedId:feedId score:score scope:@"feed" folderName:@""];
}

- (void)toggleTitleClassifier:(NSString *)title feedId:(NSString *)feedId score:(NSInteger)score scope:(NSString *)scope folderName:(NSString *)folderName {
    NSLog(@"toggle Title: %@ (%@) / %ld", title, feedId, (long)score);
    NSInteger titleScore = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                              objectForKey:@"titles"]
                             objectForKey:title] intValue];

    if (score) {
        titleScore = score;
    } else {
        titleScore = (titleScore > 0) ? 0 : 1;
    }

    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *titles = [[feedClassifiers objectForKey:@"titles"] mutableCopy];
    if (!titles) titles = [NSMutableDictionary dictionary];
    [titles setObject:[NSNumber numberWithInteger:titleScore] forKey:title];
    [feedClassifiers setObject:titles forKey:@"titles"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:title
               forKey:titleScore >= 1 ? @"like_title" :
     titleScore <= -2 ? @"super_dislike_title" :
     titleScore <= -1 ? @"dislike_title" :
     @"remove_like_title"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleFeedClassifier:(NSString *)feedId {
    int feedScore = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                       objectForKey:@"feeds"]
                      objectForKey:feedId] intValue];
    
    if (feedScore > 0) {
        feedScore = -1;
    } else if (feedScore < 0) {
        feedScore = 0;
    } else {
        feedScore = 1;
    }
    
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *feeds = [[feedClassifiers objectForKey:@"feeds"] mutableCopy];
    [feeds setObject:[NSNumber numberWithInt:feedScore] forKey:feedId];
    [feedClassifiers setObject:feeds forKey:@"feeds"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save",
                           self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:feedId
                   forKey:feedScore >= 1 ? @"like_feed" :
                          feedScore <= -1 ? @"dislike_feed" :
                          @"remove_like_feed"];
    [params setObject:feedId forKey:@"feed_id"];
    
    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedRequest:task.response];
        [self.storyScoreRefresher saveDidFailForFeedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
//    [self.feedDetailViewController.feedCollectionView reloadData];
    [self.feedDetailViewController reload];
}

- (void)toggleTitleRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId {
    [self toggleTitleRegexClassifier:pattern feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleTitleRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"title_regex"]
                  objectForKey:pattern] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"title_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"title_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_title_regex" :
     score <= -2 ? @"super_dislike_title_regex" :
     score <= -1 ? @"dislike_title_regex" :
     @"remove_like_title_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTitleRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleTitleRegexClassifier:pattern feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"title_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"title_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_title_regex" :
     score <= -2 ? @"super_dislike_title_regex" :
     score <= -1 ? @"dislike_title_regex" :
     @"remove_like_title_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTextClassifier:(NSString *)text feedId:(NSString *)feedId {
    [self toggleTextClassifier:text feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleTextClassifier:(NSString *)text feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"texts"]
                  objectForKey:text] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"texts"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:text];
    [feedClassifiers setObject:items forKey:@"texts"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:text
               forKey:score >= 1 ? @"like_text" :
     score <= -2 ? @"super_dislike_text" :
     score <= -1 ? @"dislike_text" :
     @"remove_like_text"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTextClassifier:(NSString *)text feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleTextClassifier:text feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"texts"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:text];
    [feedClassifiers setObject:items forKey:@"texts"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:text
               forKey:score >= 1 ? @"like_text" :
     score <= -2 ? @"super_dislike_text" :
     score <= -1 ? @"dislike_text" :
     @"remove_like_text"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTextRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId {
    [self toggleTextRegexClassifier:pattern feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleTextRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"text_regex"]
                  objectForKey:pattern] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"text_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"text_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_text_regex" :
     score <= -2 ? @"super_dislike_text_regex" :
     score <= -1 ? @"dislike_text_regex" :
     @"remove_like_text_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleTextRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleTextRegexClassifier:pattern feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"text_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"text_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_text_regex" :
     score <= -2 ? @"super_dislike_text_regex" :
     score <= -1 ? @"dislike_text_regex" :
     @"remove_like_text_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleUrlClassifier:(NSString *)url feedId:(NSString *)feedId {
    [self toggleUrlClassifier:url feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleUrlClassifier:(NSString *)url feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"urls"]
                  objectForKey:url] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"urls"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:url];
    [feedClassifiers setObject:items forKey:@"urls"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:url
               forKey:score >= 1 ? @"like_url" :
     score <= -2 ? @"super_dislike_url" :
     score <= -1 ? @"dislike_url" :
     @"remove_like_url"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleUrlRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId {
    [self toggleUrlRegexClassifier:pattern feedId:feedId scope:@"feed" folderName:@""];
}

- (void)toggleUrlRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = [[[[storiesCollection.activeClassifiers objectForKey:feedId]
                   objectForKey:@"url_regex"]
                  objectForKey:pattern] intValue];
    score = (score > 0) ? 0 : 1;
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"url_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"url_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_url_regex" :
     score <= -2 ? @"super_dislike_url_regex" :
     score <= -1 ? @"dislike_url_regex" :
     @"remove_like_url_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleUrlClassifier:(NSString *)url feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleUrlClassifier:url feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"urls"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:url];
    [feedClassifiers setObject:items forKey:@"urls"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:url
               forKey:score >= 1 ? @"like_url" :
     score <= -2 ? @"super_dislike_url" :
     score <= -1 ? @"dislike_url" :
     @"remove_like_url"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)toggleUrlRegexClassifier:(NSString *)pattern feedId:(NSString *)feedId score:(NSInteger)explicitScore scope:(NSString *)scope folderName:(NSString *)folderName {
    int score = (int)explicitScore;
    if (score == 0) {
        [self toggleUrlRegexClassifier:pattern feedId:feedId scope:scope folderName:folderName];
        return;
    }
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *items = [[feedClassifiers objectForKey:@"url_regex"] mutableCopy];
    if (!items) items = [NSMutableDictionary dictionary];
    [items setObject:[NSNumber numberWithInt:score] forKey:pattern];
    [feedClassifiers setObject:items forKey:@"url_regex"];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:pattern
               forKey:score >= 1 ? @"like_url_regex" :
     score <= -2 ? @"super_dislike_url_regex" :
     score <= -1 ? @"dislike_url_regex" :
     @"remove_like_url_regex"];
    [params setObject:feedId forKey:@"feed_id"];
    if (scope && ![scope isEqualToString:@"feed"]) {
        [params setObject:scope forKey:@"scope"];
        if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
            [params setObject:folderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

// NewsBlurAppDelegate.m saves a natural language prompt from TrainerAIPromptSection.swift. A score of 0 removes it,
// but the trainer keeps showing it as neutral until the classifiers reload so it can be turned back on.
- (void)savePromptClassifier:(NSString *)prompt feedId:(NSString *)feedId score:(NSInteger)score includeImages:(BOOL)includeImages scope:(NSString *)scope folderName:(NSString *)folderName {
    if (!prompt.length || !feedId.length) return;
    [self.trainerViewController restoreRetainedStoryClassifiers];
    NSString *classifierKey = includeImages ? @"image_prompts" : @"prompts";
    NSMutableDictionary *feedClassifiers = [[storiesCollection.activeClassifiers objectForKey:feedId]
                                            mutableCopy];
    if (!feedClassifiers) feedClassifiers = [NSMutableDictionary dictionary];
    NSMutableDictionary *prompts = [[feedClassifiers objectForKey:classifierKey] mutableCopy];
    if (!prompts) prompts = [NSMutableDictionary dictionary];
    NSInteger previousScore = [[prompts objectForKey:prompt] integerValue];
    NSDictionary *params = [PromptClassifierSave parametersWithPrompt:prompt
                                                               feedId:feedId
                                                                score:score
                                                        previousScore:previousScore
                                                        includeImages:includeImages
                                                                scope:scope
                                                           folderName:folderName];
    if (!params) return;

    [prompts setObject:[NSNumber numberWithInteger:score] forKey:prompt];
    [feedClassifiers setObject:prompts forKey:classifierKey];
    [storiesCollection.activeClassifiers setObject:feedClassifiers forKey:feedId];
    [self.trainerViewController captureRetainedStoryContext];
    [self.storyPagesViewController refreshHeaders];
    [self.trainerViewController reload];

    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];
    [self startingClassifierSave:feedId changesScoresOnlyTheServerKnows:YES];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishedClassifierSave:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)changeClassifierScope:(NSString *)classifierType value:(NSString *)value
                       feedId:(NSString *)feedId score:(NSInteger)score
                     oldScope:(NSString *)oldScope oldFolderName:(NSString *)oldFolderName
                        scope:(NSString *)scope folderName:(NSString *)folderName {
    NSString *urlString = [NSString stringWithFormat:@"%@/classifier/save", self.url];

    NSString *likeKey;
    if (score >= 1) {
        likeKey = [NSString stringWithFormat:@"like_%@", classifierType];
    } else if (score <= -2) {
        likeKey = [NSString stringWithFormat:@"super_dislike_%@", classifierType];
    } else if (score <= -1) {
        likeKey = [NSString stringWithFormat:@"dislike_%@", classifierType];
    } else {
        return;
    }

    // Step 1: Remove classifier at old scope
    NSString *removeKey = [NSString stringWithFormat:@"remove_%@", likeKey];
    NSMutableDictionary *removeParams = [NSMutableDictionary dictionary];
    [removeParams setObject:value forKey:removeKey];
    [removeParams setObject:feedId forKey:@"feed_id"];
    if (oldScope && ![oldScope isEqualToString:@"feed"]) {
        [removeParams setObject:oldScope forKey:@"scope"];
        if ([oldScope isEqualToString:@"folder"] && oldFolderName.length > 0) {
            [removeParams setObject:oldFolderName forKey:@"folder_name"];
        }
    }

    [self startingClassifierSave:feedId changesScoresOnlyTheServerKnows:YES];
    [self POST:urlString parameters:removeParams success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        // Step 2: Add classifier at new scope after remove succeeds
        NSMutableDictionary *addParams = [NSMutableDictionary dictionary];
        [addParams setObject:value forKey:likeKey];
        [addParams setObject:feedId forKey:@"feed_id"];
        if (scope && ![scope isEqualToString:@"feed"]) {
            [addParams setObject:scope forKey:@"scope"];
            if ([scope isEqualToString:@"folder"] && folderName.length > 0) {
                [addParams setObject:folderName forKey:@"folder_name"];
            }
        }

        [self POST:urlString parameters:addParams success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
            [self finishedClassifierSave:feedId];
        } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
            [self failedClassifierSave:task feedId:feedId];
        }];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedClassifierSave:task feedId:feedId];
    }];

    [self recalculateIntelligenceScores:feedId];
    [self.feedDetailViewController reload];
}

- (void)failedRequest:(NSURLResponse *)response {
    NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)response;
    BaseViewController *view;
    if (self.trainerViewController.isViewLoaded && self.trainerViewController.view.window) {
        view = self.trainerViewController;
    } else {
        view = self.storyPagesViewController.currentPage;
    }
    if (httpResponse.statusCode == 503) {
        return [view informError:@"In maintenance mode"];
    } else if (httpResponse.statusCode != 200) {
        return [view informError:@"The server barfed!"];
    }
}

#pragma mark -
#pragma mark Storing Stories for Offline

// Returns the URL to the application's Documents directory.
- (NSURL *)documentsURL
{
    return [[[NSFileManager defaultManager] URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask] firstObject];
}

- (NSInteger)databaseSchemaVersion:(FMDatabase *)db {
    int version = 0;
    FMResultSet *resultSet = [db executeQuery:@"PRAGMA user_version"];
    if ([resultSet next]) {
        version = [resultSet intForColumnIndex:0];
    }
    [resultSet close];
    return version;
}

- (void)copyFrom:(NSURL *)sourceFolderURL to:(NSURL *)destFolderURL name:(NSString *)filename isDirectory:(BOOL)isDirectory {
    NSURL *sourceURL = [sourceFolderURL URLByAppendingPathComponent:filename isDirectory:isDirectory];
    NSURL *destURL = [destFolderURL URLByAppendingPathComponent:filename isDirectory:isDirectory];
    
    [[NSFileManager defaultManager] copyItemAtURL:sourceURL toURL:destURL error:nil];
}

- (void)createDatabaseConnection {
    NSURL *documentsURL = self.documentsURL;
    NSFileManager *fileManager = [[NSFileManager alloc] init];
    NSString *dbPath = documentsURL.path;
    NSString *dbName = [NSString stringWithFormat:@"%@.sqlite", self.host];
    NSString *path = [dbPath stringByAppendingPathComponent:dbName];
    
    // Move data from Caches directory to Documents directory.
    if (![fileManager fileExistsAtPath:path]) {
        NSURL *oldURL = [[fileManager URLsForDirectory:NSCachesDirectory inDomains:NSUserDomainMask] firstObject];
        [self copyFrom:oldURL to:documentsURL name:@"com.pinterest.PINDiskCache.NBFavicons" isDirectory:YES];
        [self copyFrom:oldURL to:documentsURL name:@"com.pinterest.PINDiskCache.NBStoryImages" isDirectory:YES];
        [self copyFrom:oldURL to:documentsURL name:@"story_images" isDirectory:YES];
        [self copyFrom:oldURL to:documentsURL name:dbName isDirectory:YES];
    }
    
    database = [FMDatabaseQueue databaseQueueWithPath:path];
    [database inDatabase:^(FMDatabase *db) {
//        db.traceExecution = YES;
        [self setupDatabase:db force:NO];
    }];
}

- (void)setupDatabase:(FMDatabase *)db force:(BOOL)force {
    NSUInteger databaseVersion = [self databaseSchemaVersion:db];
    
    if (databaseVersion < CURRENT_DB_VERSION || force) {
        // FMDB cannot execute this query because FMDB tries to use prepared statements
        [db closeOpenResultSets];
        
        // Perform just the needed updates (in the future, if any of these table schemas change, move their drop statement to a new block below)
        if (databaseVersion < 35) {
            [db executeUpdate:@"drop table if exists `stories`"];
            [db executeUpdate:@"drop table if exists `unread_hashes`"];
            [db executeUpdate:@"drop table if exists `accounts`"];
            [db executeUpdate:@"drop table if exists `unread_counts`"];
            [db executeUpdate:@"drop table if exists `cached_images`"];
            [db executeUpdate:@"drop table if exists `users`"];
            //        [db executeUpdate:@"drop table if exists `queued_read_hashes`"]; // Nope, don't clear this.
            //        [db executeUpdate:@"drop table if exists `queued_saved_hashes`"]; // Nope, don't clear this.
            
            NSFileManager *fileManager = [NSFileManager defaultManager];
            NSString *cacheDirectory = [self.documentsURL.path stringByAppendingPathComponent:@"story_images"];
            NSError *error = nil;
            BOOL success = [fileManager removeItemAtPath:cacheDirectory error:&error];
            if (!success || error) {
                // something went wrong
            }
        }
        
        if (databaseVersion < 36) {
            [db executeUpdate:@"drop table if exists `queued_saved_hashes`"];
        }
        
        if (databaseVersion < 37) {
            [db executeUpdate:@"drop table if exists `cached_text`"];
        }
        
        NSLog(@"Dropped db: %@", [db lastErrorMessage]);
        sqlite3_exec(db.sqliteHandle, [[NSString stringWithFormat:@"PRAGMA user_version = %d", CURRENT_DB_VERSION] UTF8String], NULL, NULL, NULL);
    }
    NSString *createAccountsTable = [NSString stringWithFormat:@"create table if not exists accounts "
                                  "("
                                  " username varchar(36),"
                                  " download_date date,"
                                  " feeds_json text,"
                                  " UNIQUE(username) ON CONFLICT REPLACE"
                                  ")"];
    [db executeUpdate:createAccountsTable];
    
    NSString *createCountsTable = [NSString stringWithFormat:@"create table if not exists unread_counts "
                                  "("
                                  " feed_id varchar(20),"
                                  " ps number,"
                                  " nt number,"
                                  " ng number,"
                                  " UNIQUE(feed_id) ON CONFLICT REPLACE"
                                  ")"];
    [db executeUpdate:createCountsTable];
    
    NSString *createStoryTable = [NSString stringWithFormat:@"create table if not exists stories "
                                  "("
                                  " story_feed_id varchar(20),"
                                  " story_hash varchar(24),"
                                  " story_timestamp number,"
                                  " story_json text,"
                                  " scroll number,"
                                  " UNIQUE(story_hash) ON CONFLICT REPLACE"
                                  ")"];
    [db executeUpdate:createStoryTable];
    NSString *indexStoriesFeed = @"CREATE INDEX IF NOT EXISTS stories_story_feed_id ON stories (story_feed_id)";
    [db executeUpdate:indexStoriesFeed];
    
    
    NSString *createStoryScrollsTable = [NSString stringWithFormat:@"create table if not exists story_scrolls "
                                  "("
                                  " story_feed_id varchar(20),"
                                  " story_hash varchar(24),"
                                  " story_timestamp number,"
                                  " scroll number,"
                                  " UNIQUE(story_hash) ON CONFLICT REPLACE"
                                  ")"];
    [db executeUpdate:createStoryScrollsTable];
    NSString *indexStoriesHash = @"CREATE INDEX IF NOT EXISTS story_scrolls_story_hash ON story_scrolls (story_hash)";
    [db executeUpdate:indexStoriesHash];
    
    NSString *createUnreadHashTable = [NSString stringWithFormat:@"create table if not exists unread_hashes "
                                       "("
                                       " story_feed_id varchar(20),"
                                       " story_hash varchar(24),"
                                       " story_timestamp number,"
                                       " UNIQUE(story_hash) ON CONFLICT IGNORE"
                                       ")"];
    [db executeUpdate:createUnreadHashTable];
    NSString *indexUnreadHashes = @"CREATE INDEX IF NOT EXISTS unread_hashes_story_feed_id ON unread_hashes (story_feed_id)";
    [db executeUpdate:indexUnreadHashes];
    NSString *indexUnreadTimestamp = @"CREATE INDEX IF NOT EXISTS unread_hashes_timestamp ON stories (story_timestamp)";
    [db executeUpdate:indexUnreadTimestamp];
    
    NSString *createReadTable = [NSString stringWithFormat:@"create table if not exists queued_read_hashes "
                                 "("
                                 " story_feed_id varchar(20),"
                                 " story_hash varchar(24),"
                                 " UNIQUE(story_hash) ON CONFLICT IGNORE"
                                 ")"];
    [db executeUpdate:createReadTable];
    
    NSString *createSavedTable = [NSString stringWithFormat:@"create table if not exists queued_saved_hashes "
                                 "("
                                 " story_feed_id varchar(20),"
                                 " story_hash varchar(24),"
                                 " saved boolean,"
                                 " info_json text,"
                                 " UNIQUE(story_hash) ON CONFLICT IGNORE"
                                 ")"];
    [db executeUpdate:createSavedTable];
    
    NSString *createTextTable = [NSString stringWithFormat:@"create table if not exists cached_text "
                                 "("
                                 " story_feed_id varchar(20),"
                                 " story_hash varchar(24),"
                                 " story_timestamp number,"
                                 " text_json text"
                                 ")"];
    [db executeUpdate:createTextTable];
    NSString *indexTextFeedId = @"CREATE INDEX IF NOT EXISTS cached_text_story_feed_id ON cached_text (story_feed_id)";
    [db executeUpdate:indexTextFeedId];
    NSString *indexTextStoryHash = @"CREATE INDEX IF NOT EXISTS cached_text_story_hash ON cached_text (story_hash)";
    [db executeUpdate:indexTextStoryHash];
    
    NSString *createImagesTable = [NSString stringWithFormat:@"create table if not exists cached_images "
                                   "("
                                   " story_feed_id varchar(20),"
                                   " story_hash varchar(24),"
                                   " image_url varchar(1024),"
                                   " image_cached boolean,"
                                   " failed boolean"
                                   ")"];
    [db executeUpdate:createImagesTable];
    NSString *indexImagesFeedId = @"CREATE INDEX IF NOT EXISTS cached_images_story_feed_id ON cached_images (story_feed_id)";
    [db executeUpdate:indexImagesFeedId];
    NSString *indexImagesStoryHash = @"CREATE INDEX IF NOT EXISTS cached_images_story_hash ON cached_images (story_hash)";
    [db executeUpdate:indexImagesStoryHash];
    
    
    NSString *createUsersTable = [NSString stringWithFormat:@"create table if not exists users "
                                  "("
                                  " user_id number,"
                                  " username varchar(64),"
                                  " location varchar(128),"
                                  " image_url varchar(1024),"
                                  " image_cached boolean,"
                                  " user_json text,"
                                  " UNIQUE(user_id) ON CONFLICT REPLACE"
                                  ")"];
    [db executeUpdate:createUsersTable];
    NSString *indexUsersUserId = @"CREATE INDEX IF NOT EXISTS users_user_id ON users (user_id)";
    [db executeUpdate:indexUsersUserId];
    
    NSError *error;
    NSString *storyImagesDirectory = [self.documentsURL.path stringByAppendingPathComponent:@"story_images"];
    if (![[NSFileManager defaultManager] fileExistsAtPath:storyImagesDirectory]) {
        [[NSFileManager defaultManager] createDirectoryAtPath:storyImagesDirectory
                                  withIntermediateDirectories:NO
                                                   attributes:nil
                                                        error:&error];
    }

//    NSLog(@"Create db %d: %@", [db lastErrorCode], [db lastErrorMessage]);
}

- (void)cancelOfflineQueue {
    @synchronized (self) {
        if (offlineQueue) {
            [offlineQueue cancelAllOperations];
        }
        if (offlineCleaningQueue) {
            [offlineCleaningQueue cancelAllOperations];
        }
    }
}

- (void)startOfflineQueue {
    @synchronized (self) {
        if (self.clearingOfflineCache) return;
        if (!offlineQueue) {
            offlineQueue = [NSOperationQueue new];
        }
        offlineQueue.name = @"Offline Queue";
    //    NSLog(@"Operation queue: %lu", (unsigned long)offlineQueue.operationCount);
        [offlineQueue cancelAllOperations];
        [offlineQueue setMaxConcurrentOperationCount:1];
        OfflineSyncUnreads *operationSyncUnreads = [[OfflineSyncUnreads alloc] init];

        [offlineQueue addOperation:operationSyncUnreads];
    }
}

- (void)startOfflineFetchStories {
    @synchronized (self) {
        if (self.clearingOfflineCache) return;
        OfflineFetchStories *operationFetchStories = [[OfflineFetchStories alloc] init];

        [offlineQueue addOperation:operationFetchStories];

    //    NSLog(@"Done start offline fetch stories");
    }
}

- (void)startOfflineFetchText {
    @synchronized (self) {
        if (self.clearingOfflineCache) return;
        OfflineFetchText *operationFetchText = [[OfflineFetchText alloc] init];

        [offlineQueue addOperation:operationFetchText];
    }
}

- (void)startOfflineFetchImages {
    @synchronized (self) {
        if (self.clearingOfflineCache) return;
        OfflineFetchImages *operationFetchImages = [[OfflineFetchImages alloc] init];

        [offlineQueue addOperation:operationFetchImages];
    }
}

- (BOOL)isReachableForOffline {
    Reachability *reachability = [Reachability reachabilityForInternetConnection];
    NetworkStatus remoteHostStatus = [reachability currentReachabilityStatus];
    
    NSString *connection = [[NSUserDefaults standardUserDefaults]
                            stringForKey:@"offline_download_connection"];
    
//    NSLog(@"Reachable via: %d / %d", remoteHostStatus == ReachableViaWWAN, remoteHostStatus == ReachableViaWiFi);
    if ([connection isEqualToString:@"wifi"] && remoteHostStatus != ReachableViaWiFi) {
        return NO;
    }
    
    return YES;
}

- (void)storeUserProfiles:(NSArray *)userProfiles {
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            for (NSDictionary *user in userProfiles) {
                [db executeUpdate:@"INSERT INTO users "
                 "(user_id, username, location, image_url, user_json) VALUES "
                 "(?, ?, ?, ?, ?)",
                 [user objectForKey:@"user_id"],
                 [user objectForKey:@"username"],
                 [user objectForKey:@"location"],
                 [user objectForKey:@"photo_url"],
                 [user JSONRepresentation]
                 ];
            }
        }];
    });
}

- (void)markScrollPosition:(NSInteger)position inStory:(NSDictionary *)story {
    if (position < 0) return;
    
    if (position == 0) {
        position = 1;
    }
    
    __block NSNumber *positionNum = @(position);
    __block NSDictionary *storyDict = story;
    
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,
                                             (unsigned long)NULL), ^(void) {
        [self.database inDatabase:^(FMDatabase *db) {
            [db executeUpdate:@"INSERT INTO story_scrolls (story_feed_id, story_hash, story_timestamp, scroll) VALUES (?, ?, ?, ?)",
             [storyDict objectForKey:@"story_feed_id"],
             [storyDict objectForKey:@"story_hash"],
             [storyDict objectForKey:@"story_timestamp"],
             positionNum];
        }];
    });
}

- (void)queueReadStories:(NSDictionary *)feedsStories {
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            for (NSString *feedIdStr in [feedsStories allKeys]) {
                for (NSString *storyHash in [feedsStories objectForKey:feedIdStr]) {
                    [db executeUpdate:@"INSERT INTO queued_read_hashes "
                     "(story_feed_id, story_hash) VALUES "
                     "(?, ?)", feedIdStr, storyHash];
                }
            }
        }];
    });
    self.hasQueuedReadStories = YES;
}

- (BOOL)dequeueReadStoryHash:(NSString *)storyHash inFeed:(NSString *)storyFeedId {
    __block BOOL storyQueued = NO;
    
    [self.database inDatabase:^(FMDatabase *db) {
        FMResultSet *stories = [db executeQuery:@"SELECT * FROM queued_read_hashes "
                                "WHERE story_hash = ? AND story_feed_id = ? LIMIT 1",
                                storyHash, storyFeedId];
        while ([stories next]) {
            storyQueued = YES;
            break;
        }
        [stories close];
        if (storyQueued) {
            [db executeUpdate:@"DELETE FROM queued_read_hashes "
             "WHERE story_hash = ? AND story_feed_id = ?",
             storyHash, storyFeedId];
        }
    }];
    
    return storyQueued;
}

- (void)flushQueuedReadStories:(BOOL)forceCheck withCallback:(void(^)(void))callback {
    if (self.feedsViewController.isOffline) {
        if (callback) callback();
        return;
    }
    
    if (self.hasQueuedReadStories || forceCheck) {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,
                                                 (unsigned long)NULL), ^(void) {
            [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
                NSMutableDictionary *hashes = [NSMutableDictionary dictionary];
                FMResultSet *stories = [db executeQuery:@"SELECT * FROM queued_read_hashes"];
                while ([stories next]) {
                    NSString *storyFeedId = [NSString stringWithFormat:@"%@", [stories objectForColumnName:@"story_feed_id"]];
                    NSString *storyHash = [stories objectForColumnName:@"story_hash"];
                    if (![hashes objectForKey:storyFeedId]) {
                        [hashes setObject:[NSMutableArray array] forKey:storyFeedId];
                    }
                    [[hashes objectForKey:storyFeedId] addObject:storyHash];
                }
                
                if ([[hashes allKeys] count]) {
                    self.hasQueuedReadStories = NO;
                    [self syncQueuedReadStories:db withStories:hashes withCallback:callback];
                } else {
                    if (callback) callback();
                }
                [stories close];
            }];
        });
    } else {
        if (callback) callback();
    }
}

- (void)syncQueuedReadStories:(FMDatabase *)db withStories:(NSDictionary *)hashes withCallback:(void(^)(void))callback {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_feed_stories_as_read",
                           self.url];
    NSMutableArray *completedHashes = [NSMutableArray array];
    for (NSArray *storyHashes in [hashes allValues]) {
        [completedHashes addObjectsFromArray:storyHashes];
    }
    NSLog(@"Marking %lu queued read stories as read...", (unsigned long)[completedHashes count]);
    NSString *completedHashesStr = [completedHashes componentsJoinedByString:@"\",\""];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[hashes JSONRepresentation] forKey:@"feeds_stories"];
    
    NSString *cacheAccount = [self.activeUsername copy];
    NSString *cacheHost = [self.url copy];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSLog(@"Completed clearing %@ hashes", completedHashesStr);
        [db executeUpdate:[NSString stringWithFormat:@"DELETE FROM queued_read_hashes "
                           "WHERE story_hash in (\"%@\")", completedHashesStr]];
        [self pruneQueuedReadHashes];
        if (callback) callback();
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed mark read queued.");
        self.hasQueuedReadStories = YES;
        [self pruneQueuedReadHashes];
        [StoryFirstPageCache.shared reassertFields:@[@"read_status"] storyHashes:completedHashes account:cacheAccount host:cacheHost completion:^{
            if (callback) callback();
        }];
    }];
}

- (void)pruneQueuedReadHashes {
    [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
        NSString *unreadSql = [NSString stringWithFormat:@"SELECT qrh.story_hash FROM queued_read_hashes qrh "
                               "INNER JOIN unread_hashes uh ON qrh.story_hash = uh.story_hash"];
        FMResultSet *cursor = [db executeQuery:unreadSql];
        while ([cursor next]) {
            NSLog(@"Story: %@", [cursor objectForColumnName:@"story_hash"]);
        }
//        NSLog(@"Found %lu stories queued to be read but already read", (unsigned long)[[cursor.resultDictionary allKeys] count]);
        NSString *deleteSql = [NSString stringWithFormat:@"DELETE FROM queued_read_hashes "
                               "WHERE story_hash not in (%@)", unreadSql];
        [db executeUpdate:deleteSql];
    }];
}


- (void)queueSavedStory:(NSDictionary *)story {
    NSString *storyHash = [story objectForKey:@"story_hash"];
    NSString *storyFeedId = [story objectForKey:@"story_feed_id"];
    if (!storyHash || !storyFeedId) {
        return;
    }
    BOOL isSaved = [[story objectForKey:@"starred"] boolValue];
    NSArray *userTags = [[story objectForKey:@"user_tags"] copy] ?: @[];
    NSMutableDictionary *info = [NSMutableDictionary dictionaryWithObject:userTags forKey:@"user_tags"];
    id rawHighlights = [story objectForKey:@"highlights"];
    if ([rawHighlights isKindOfClass:[NSArray class]]) {
        [info setObject:[rawHighlights copy] forKey:@"highlights"];
    }
    id userNotes = [story objectForKey:@"user_notes"];
    if ([userNotes isKindOfClass:[NSString class]] && [(NSString *)userNotes length] > 0) {
        [info setObject:[userNotes copy] forKey:@"user_notes"];
    }
    NSString *infoJSON = info.JSONRepresentation;

    // NewsBlurAppDelegate.m: replace any previously queued save/unsave for the same story so
    // successive offline highlight/tag edits and later unsaves converge to the user's final state.
    [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
        [db executeUpdate:@"DELETE FROM queued_saved_hashes "
         "WHERE story_hash = ? AND story_feed_id = ?",
         storyHash, storyFeedId];
        [db executeUpdate:@"INSERT INTO queued_saved_hashes "
         "(story_feed_id, story_hash, saved, info_json) VALUES "
         "(?, ?, ?, ?)", storyFeedId, storyHash, @(isSaved), infoJSON];
    }];
    self.hasQueuedSavedStories = YES;
}

- (BOOL)dequeueSavedStoryHash:(NSString *)storyHash inFeed:(NSString *)storyFeedId {
    __block BOOL storyQueued = NO;
    
    [self.database inDatabase:^(FMDatabase *db) {
        FMResultSet *stories = [db executeQuery:@"SELECT * FROM queued_saved_hashes "
                                "WHERE story_hash = ? AND story_feed_id = ? LIMIT 1",
                                storyHash, storyFeedId];
        while ([stories next]) {
            storyQueued = YES;
            break;
        }
        [stories close];
        if (storyQueued) {
            [db executeUpdate:@"DELETE FROM queued_saved_hashes "
             "WHERE story_hash = ? AND story_feed_id = ?",
             storyHash, storyFeedId];
        }
    }];
    
    return storyQueued;
}

- (void)flushQueuedSavedStories:(BOOL)forceCheck withCallback:(void(^)(void))callback {
    if (self.feedsViewController.isOffline) {
        if (callback) callback();
        return;
    }
    
    if (self.hasQueuedSavedStories || forceCheck) {
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW,
                                                 (unsigned long)NULL), ^(void) {
            [self.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
                FMResultSet *stories = [db executeQuery:@"SELECT * FROM queued_saved_hashes"];
                __block NSMutableArray *requests = [NSMutableArray array];
                
                while ([stories next]) {
                    NSString *storyFeedId = [NSString stringWithFormat:@"%@", [stories objectForColumnName:@"story_feed_id"]];
                    NSString *storyHash = [stories objectForColumnName:@"story_hash"];
                    BOOL saved = [stories boolForColumn:@"saved"];
                    NSDictionary *info = [NSJSONSerialization
                                          JSONObjectWithData:[[stories stringForColumn:@"info_json"]
                                                              dataUsingEncoding:NSUTF8StringEncoding]
                                          options:0 error:nil];
                    
                    NSMutableDictionary *params = [NSMutableDictionary dictionary];
                    NSArray *userTags = info[@"user_tags"];
                    NSArray *highlights = info[@"highlights"];
                    NSString *userNotes = info[@"user_notes"];
                    
                    [params setObject:storyHash forKey:@"story_id"];
                    [params setObject:storyFeedId forKey:@"feed_id"];
                    
                    if (saved) {
                        [params setObject:(userTags ?: @[]) forKey:@"user_tags"];
                        if ([highlights isKindOfClass:[NSArray class]] && highlights.count > 0) {
                            [params setObject:highlights forKey:@"highlights"];
                        }
                        if ([userNotes isKindOfClass:[NSString class]] && userNotes.length > 0) {
                            [params setObject:userNotes forKey:@"user_notes"];
                        }
                    }
                    
                    [requests addObject:params];
                }
                
                [stories close];
                
                self.hasQueuedSavedStories = NO;
                [self syncQueuedSavedStoriesRequests:requests withCallback:callback];
            }];
        });
    } else {
        if (callback) callback();
    }
}

- (void)syncQueuedSavedStoriesRequests:(NSMutableArray *)requests withCallback:(void(^)(void))callback {
    NSDictionary *params = requests.firstObject;
    [requests removeObject:params];
    
    if (!params) {
        if (callback) callback();
        return;
    }
    
    [self syncQueuedSavedStoryParams:params withCallback:^{
        [self syncQueuedSavedStoriesRequests:requests withCallback:callback];
    }];
}

- (void)syncQueuedSavedStoryParams:(NSDictionary *)params withCallback:(void(^)(void))callback {
    BOOL saved = [params objectForKey:@"user_tags"] != nil;
    NSString *endpoint = saved ? @"mark_story_as_starred" : @"mark_story_as_unstarred";
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/%@", self.url, endpoint];
    
    NSString *cacheAccount = [self.activeUsername copy];
    NSString *cacheHost = [self.url copy];
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSString *storyHash = [params objectForKey:@"story_id"];
        NSString *storyFeedId = [params objectForKey:@"feed_id"];
        [self dequeueSavedStoryHash:storyHash inFeed:storyFeedId];
        if (callback) callback();
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        self.hasQueuedSavedStories = YES;
        NSString *storyHash = params[@"story_id"];
        NSArray *storyHashes = [storyHash isKindOfClass:[NSString class]] ? @[storyHash] : @[];
        [StoryFirstPageCache.shared reassertFields:@[@"starred", @"starred_date", @"user_tags", @"highlights"] storyHashes:storyHashes account:cacheAccount host:cacheHost completion:^{
            if (callback) callback();
        }];
    }];
}

// NewsBlurAppDelegate.m answers with the article text and whether the reader's Hide Text patterns took text out of
// it (apps/rss_feeds/views.py original_text). showHiddenText asks for that text marked instead, which is never cached.
- (void)fetchTextForStory:(NSString *)storyHash inFeed:(NSString *)feedId checkCache:(BOOL)checkCache showHiddenText:(BOOL)showHiddenText withCallback:(void(^)(NSString *text, BOOL hasHiddenText))callback {
    if (checkCache && !showHiddenText) {
        [self privateGetCachedTextForStory:storyHash inFeed:feedId withCallback:^(NSString *text, BOOL hasHiddenText) {
            if (text != nil) {
                if (callback) {
                    callback(text, hasHiddenText);
                }
            } else {
                [self privateFetchTextForStory:storyHash inFeed:feedId showHiddenText:showHiddenText withCallback:callback];
            }
        }];
    } else {
        [self privateFetchTextForStory:storyHash inFeed:feedId showHiddenText:showHiddenText withCallback:callback];
    }
}

- (void)privateGetCachedTextForStory:(NSString *)storyHash inFeed:(NSString *)feedId withCallback:(void(^)(NSString *text, BOOL hasHiddenText))callback {
    [self.database inDatabase:^(FMDatabase *db) {
        NSString *text = nil;
        BOOL hasHiddenText = NO;
        FMResultSet *cursor = [db executeQuery:@"SELECT * FROM cached_text "
                               "WHERE story_hash = ? AND story_feed_id = ? LIMIT 1",
                               storyHash, feedId];
        while ([cursor next]) {
            NSDictionary *textCache = [cursor resultDictionary];
            NSString *json = [textCache objectForKey:@"text_json"];
            
            if (json.length > 0) {
                NSDictionary *results = [NSJSONSerialization
                                         JSONObjectWithData:[json
                                                             dataUsingEncoding:NSUTF8StringEncoding]
                                         options:0 error:nil];
                text = results[@"text"];
                hasHiddenText = [results[@"has_hidden_text"] boolValue];
                
                if (text) {
                    NSLog(@"Found cached text: %@ bytes", @(text.length));
                } else {
                    NSLog(@"Found cached failure");
                }
            }
        }
        [cursor close];
        
        if (callback) {
            callback(text, hasHiddenText);
        }
    }];
}

- (void)privateFetchTextForStory:(NSString *)storyHash inFeed:(NSString *)feedId showHiddenText:(BOOL)showHiddenText withCallback:(void(^)(NSString *text, BOOL hasHiddenText))callback {
    NSString *urlString = [NSString stringWithFormat:@"%@/rss_feeds/original_text", self.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:storyHash forKey:@"story_id"];
    [params setObject:feedId forKey:@"feed_id"];
    [params setObject:showHiddenText ? @"true" : @"false" forKey:@"show_hidden_text"];
    
    [self POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        NSString *text = [responseObject objectForKey:@"original_text"];
        
        if ([[responseObject objectForKey:@"failed"] boolValue]) {
            text = nil;
        }
        
        if (callback) {
            callback(text, [[responseObject objectForKey:@"has_hidden_text"] boolValue]);
        }
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (callback) {
            callback(nil, NO);
        }
    }];
}

- (void)prepareActiveCachedImages:(FMDatabase *)db {
    activeCachedImages = [NSMutableDictionary dictionary];
    NSArray *feedIds;
    
    if (storiesCollection.isRiverView) {
        feedIds = storiesCollection.activeFolderFeeds;
    } else if (storiesCollection.activeFeed) {
        feedIds = @[[storiesCollection.activeFeed objectForKey:@"id"]];
    }
    NSString *sql = [NSString stringWithFormat:@"SELECT c.image_url, c.story_hash FROM cached_images c "
                     "WHERE c.image_cached = 1 AND c.story_feed_id in (\"%@\")",
                     [feedIds componentsJoinedByString:@"\",\""]];
    FMResultSet *cursor = [db executeQuery:sql];
    
    while ([cursor next]) {
        NSString *storyHash = [cursor objectForColumnName:@"story_hash"];
        NSMutableArray *imageUrls;
        if (![activeCachedImages objectForKey:storyHash]) {
            imageUrls = [NSMutableArray array];
            [activeCachedImages setObject:imageUrls forKey:storyHash];
        } else {
            imageUrls = [activeCachedImages objectForKey:storyHash];
        }
        [imageUrls addObject:[cursor objectForColumnName:@"image_url"]];
        [activeCachedImages setObject:imageUrls forKey:storyHash];
    }
    
//    NSLog(@"Pre-cached %d images", cached);
}

- (NSUInteger)storyImageMemoryCost:(UIImage *)image {
    CGImageRef bitmap = image.CGImage;
    if (bitmap) return CGImageGetBytesPerRow(bitmap) * CGImageGetHeight(bitmap);
    return MAX(1, (NSUInteger)(image.size.width * image.scale * image.size.height * image.scale * 4));
}

// NewsBlurAppDelegate.m: a story whose image was looked for and not found. FeedDetailObjCViewController.m
// sizes such a row for text alone.
- (BOOL)isStoryImageKnownMissingForStoryHash:(NSString *)storyHash {
    return storyHash.length && [self.missingStoryImages objectForKey:storyHash] != nil;
}

- (UIImage *)cachedImageForStoryHash:(NSString *)storyHash {
    if (!storyHash.length) return nil;

    PINCache *cache = self.cachedStoryImages;
    id image = [cache.memoryCache objectForKey:storyHash];
    if ([image isKindOfClass:[UIImage class]] && [StoryThumbnailPrefetcher imageMatchesCurrentDisplay:image]) {
        return image;
    }
    if (image == [NSNull null] && [self.missingStoryImages objectForKey:storyHash]) {
        return nil;
    }

    // NewsBlurAppDelegate.m resolves legacy placeholders once; memory eviction also invalidates known misses.
    @synchronized (cache) {
        image = [cache.memoryCache objectForKey:storyHash];
        if ([image isKindOfClass:[UIImage class]]) {
            if ([StoryThumbnailPrefetcher imageMatchesCurrentDisplay:image]) return image;
            // NewsBlurAppDelegate.m falls back to the original disk image if a prepared bitmap belongs to a different display scale or gamut.
            self.storyImageCacheGeneration++;
            [cache.memoryCache removeObjectForKey:storyHash];
        }
        if (image == [NSNull null] && [self.missingStoryImages objectForKey:storyHash]) return nil;

        NSUInteger generation = self.storyImageCacheGeneration;
        image = [cache.diskCache objectForKey:storyHash];
        id completedImage = [cache.memoryCache objectForKey:storyHash];
        if ([completedImage isKindOfClass:[UIImage class]]) return completedImage;
        if (generation != self.storyImageCacheGeneration) return nil;

        if ([image isKindOfClass:[UIImage class]]) {
            [self.missingStoryImages removeObjectForKey:storyHash];
            [cache.memoryCache setObject:image forKey:storyHash withCost:[self storyImageMemoryCost:image]];
            return image;
        }

        if (!self.missingStoryImages) {
            self.missingStoryImages = [[NSCache alloc] init];
            self.missingStoryImages.countLimit = 4096;
        }
        [self.missingStoryImages setObject:@YES forKey:storyHash];
        [cache.memoryCache setObject:[NSNull null] forKey:storyHash withCost:1];
        return nil;
    }
}

- (void)prefetchCachedStoryImageForStoryHash:(NSString *)storyHash operation:(NSOperation *)operation {
    if (!storyHash.length || operation.isCancelled) return;
    PINCache *cache = self.cachedStoryImages;
    id image = [cache.memoryCache objectForKey:storyHash];
    if (([image isKindOfClass:[UIImage class]] && [StoryThumbnailPrefetcher imageMatchesCurrentDisplay:image]) ||
        (image == [NSNull null] && [self.missingStoryImages objectForKey:storyHash])) return;

    NSUInteger generation;
    @synchronized (cache) {
        image = [cache.memoryCache objectForKey:storyHash];
        if ([image isKindOfClass:[UIImage class]]) {
            if ([StoryThumbnailPrefetcher imageMatchesCurrentDisplay:image]) return;
            self.storyImageCacheGeneration++;
            [cache.memoryCache removeObjectForKey:storyHash];
        }
        if (image == [NSNull null] && [self.missingStoryImages objectForKey:storyHash]) return;
        generation = self.storyImageCacheGeneration;
    }

    // NewsBlurAppDelegate.m reads disk without holding the shared publication lock, so nearby prefetch cannot block another row's warm draw or a new download.
    image = [cache.diskCache objectForKey:storyHash];
    if ([image isKindOfClass:[UIImage class]] && !operation.isCancelled) {
        // NewsBlurAppDelegate.m also resolves deferred image decoding on the same bounded worker, before its final publication checks.
        image = [StoryThumbnailPrefetcher preparedImageForDisplay:image];
    }
    @synchronized (cache) {
        if (operation.isCancelled || generation != self.storyImageCacheGeneration ||
            [[cache.memoryCache objectForKey:storyHash] isKindOfClass:[UIImage class]]) return;
        if ([image isKindOfClass:[UIImage class]]) {
            [self.missingStoryImages removeObjectForKey:storyHash];
            [cache.memoryCache setObject:image forKey:storyHash withCost:[self storyImageMemoryCost:image]];
        } else {
            if (!self.missingStoryImages) {
                self.missingStoryImages = [[NSCache alloc] init];
                self.missingStoryImages.countLimit = 4096;
            }
            [self.missingStoryImages setObject:@YES forKey:storyHash];
            [cache.memoryCache setObject:[NSNull null] forKey:storyHash withCost:1];
        }
    }
}

- (BOOL)cachedStoryImageForStoryHash:(NSString *)storyHash matchesSourceURLs:(NSArray *)sourceURLs {
    if (!storyHash.length || !sourceURLs.count) return NO;
    @synchronized (self.cachedStoryImages) {
        return [[self.storyImageSources objectForKey:storyHash] isEqualToArray:sourceURLs];
    }
}

- (void)cacheStoryImage:(UIImage *)image forStoryHash:(NSString *)storyHash {
    if (!image || !storyHash.length) return;
    @synchronized (self.cachedStoryImages) {
        [self.storyImageRequests removeObjectForKey:storyHash];
        [self cacheStoryImage:image forStoryHash:storyHash sourceURLs:nil];
    }
}

- (NSUInteger)beginStoryImageSourceRefresh {
    @synchronized (self.cachedStoryImages) {
        return ++self.storyImageRequestRevision;
    }
}

- (NSDictionary *)storyImageRequestForStoryHash:(NSString *)storyHash sourceURLs:(NSArray *)sourceURLs minimumRevision:(NSUInteger)minimumRevision {
    if (!storyHash.length || !sourceURLs.count) return nil;
    @synchronized (self.cachedStoryImages) {
        NSDictionary *request = [self.storyImageRequests objectForKey:storyHash];
        if ([request[@"urls"] isEqualToArray:sourceURLs] &&
            [request[@"revision"] unsignedIntegerValue] >= minimumRevision) {
            return request;
        }

        if (!self.storyImageRequests) {
            self.storyImageRequests = [[NSCache alloc] init];
            self.storyImageRequests.countLimit = 4096;
            self.storyImageRequests.totalCostLimit = 1024 * 1024;
        }
        // NewsBlurAppDelegate.m shares ownership of identical sources across controllers, while source changes and explicit refreshes reject older completions.
        request = @{@"story_hash": storyHash, @"urls": [sourceURLs copy],
                    @"revision": @(++self.storyImageRequestRevision)};
        NSUInteger sourceCost = storyHash.length * 2 + 128;
        for (NSString *source in sourceURLs) sourceCost += source.length * 2 + 64;
        [self.storyImageRequests setObject:request forKey:storyHash cost:sourceCost];
        return request;
    }
}

- (BOOL)isCurrentStoryImageRequest:(NSDictionary *)request {
    NSString *storyHash = request[@"story_hash"];
    if (!storyHash.length) return NO;
    @synchronized (self.cachedStoryImages) {
        return [self.storyImageRequests objectForKey:storyHash] == request;
    }
}

- (BOOL)cacheStoryImage:(UIImage *)image forRequest:(NSDictionary *)request {
    if (!image) return NO;
    @synchronized (self.cachedStoryImages) {
        if (![self isCurrentStoryImageRequest:request]) return NO;
        [self cacheStoryImage:image forStoryHash:request[@"story_hash"] sourceURLs:request[@"urls"]];
        return YES;
    }
}

- (void)cacheStoryImage:(UIImage *)image forStoryHash:(NSString *)storyHash sourceURLs:(NSArray *)sourceURLs {
    if (!image || !storyHash) return;

    PINCache *cache = self.cachedStoryImages;
    @synchronized (cache) {
        // NewsBlurAppDelegate.m serializes saves with disk promotion while warm reads remain independent.
        self.storyImageCacheGeneration++;
        [self.missingStoryImages removeObjectForKey:storyHash];
        [cache.memoryCache setObject:image forKey:storyHash withCost:[self storyImageMemoryCost:image]];
        // NewsBlurAppDelegate.m publishes source ownership with the shared bitmap so another controller cannot leave an obsolete completed-source match.
        [self.storyImageSources removeObjectForKey:storyHash];
        if (sourceURLs.count) {
            if (!self.storyImageSources) {
                self.storyImageSources = [[NSCache alloc] init];
                self.storyImageSources.countLimit = 4096;
                self.storyImageSources.totalCostLimit = 1024 * 1024;
            }
            NSUInteger sourceCost = storyHash.length * 2 + 64;
            for (NSString *source in sourceURLs) sourceCost += source.length * 2 + 64;
            if (sourceCost <= self.storyImageSources.totalCostLimit) {
                [self.storyImageSources setObject:[sourceURLs copy] forKey:storyHash cost:sourceCost];
            }
        }
        [cache.diskCache setObject:image forKey:storyHash];
    }
}

- (void)cacheStoryImagePlaceholder:(NSString *)storyHash {
    if (!storyHash) return;

    // NewsBlurAppDelegate.m installs the placeholder during resolution, avoiding a later overwrite of a completed image.
    [self cachedImageForStoryHash:storyHash];
}

- (void)removeCachedStoryImageForStoryHash:(NSString *)storyHash {
    if (!storyHash.length) return;

    PINCache *cache = self.cachedStoryImages;
    @synchronized (cache) {
        // NewsBlurAppDelegate.m serializes removal with saves and rejects a disk result read before invalidation.
        self.storyImageCacheGeneration++;
        [self.missingStoryImages removeObjectForKey:storyHash];
        [self.storyImageSources removeObjectForKey:storyHash];
        [self.storyImageRequests removeObjectForKey:storyHash];
        [cache removeObjectForKey:storyHash];
    }
}

- (void)removeAllCachedStoryImages {
    if ([NSThread isMainThread]) {
        [self.feedDetailViewController resetStoryImageSources];
    } else {
        dispatch_sync(dispatch_get_main_queue(), ^{ [self.feedDetailViewController resetStoryImageSources]; });
    }
    PINCache *cache = self.cachedStoryImages;
    @synchronized (cache) {
        self.storyImageCacheGeneration++;
        [self.missingStoryImages removeAllObjects];
        [self.storyImageSources removeAllObjects];
        [self.storyImageRequests removeAllObjects];
        [cache removeAllObjects];
    }
}

- (void)cleanImageCache {
    @synchronized (self) {
        if (self.clearingOfflineCache) return;
        OfflineCleanImages *operationCleanImages = [[OfflineCleanImages alloc] init];
        if (!offlineCleaningQueue) {
            offlineCleaningQueue = [NSOperationQueue new];
        }
        [offlineCleaningQueue addOperation:operationCleanImages];
    }
}

- (void)deleteAllCachedImagesWithCompletion:(void (^)(BOOL))completion {
    [self deleteAllCachedImages];
    [PINDiskCache emptyTrashWithCompletion:^(BOOL imagesRemoved) {
        dispatch_async(dispatch_get_main_queue(), ^{
            // NewsBlurAppDelegate.m deletes only WebKit caches, preserving cookies and signed-in websites.
            NSSet *cacheTypes = [NSSet setWithObjects:WKWebsiteDataTypeDiskCache, WKWebsiteDataTypeMemoryCache, nil];
            [[WKWebsiteDataStore defaultDataStore] removeDataOfTypes:cacheTypes modifiedSince:[NSDate distantPast] completionHandler:^{
                completion(imagesRemoved);
            }];
        });
    }];
}

- (void)deleteAllCachedImages {
    // NewsBlurAppDelegate.m clears the existing URL cache instead of replacing its configured capacities.
    [[NSURLCache sharedURLCache] removeAllCachedResponses];
    [[PINCache sharedCache] removeAllObjects];
    [self removeAllCachedStoryImages];
    [self.feedIconRenderer cancelPreparation];
    NSCache *missing = self.missingFavicons;
    @synchronized (missing) {
        self.faviconCacheGeneration++;
        [missing removeAllObjects];
        [self.cachedFavicons removeAllObjects];
        [self.feedIconRenderer removeAllImages];
    }
    [self.cachedUserAvatars removeAllObjects];
}
@end

#pragma mark -
#pragma mark Unread Counts


@implementation UnreadCounts

@synthesize ps, nt, ng;


- (id)init {
    if (self = [super init]) {
        ps = 0;
        nt = 0;
        ng = 0;
    }
    return self;
}

- (void)addCounts:(UnreadCounts *)counts {
    ps += counts.ps;
    nt += counts.nt;
    ng += counts.ng;
}

- (NSString *)description {
    return [NSString stringWithFormat:@"PS: %d, NT: %d, NG: %d", ps, nt, ng];
}

@end
