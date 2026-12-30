//
//  FeedsObjCViewController.m
//  NewsBlur
//
//  Created by Samuel Clay on 6/16/10.
//  Copyright NewsBlur 2010. All rights reserved.
//

#import "FeedsObjCViewController.h"
#import "NewsBlurAppDelegate.h"
#import "ActivitiesViewController.h"
#import "InteractionsModule.h"
#import "ActivityModule.h"
#import "FeedTableCell.h"
#import "ActivitiesViewController.h"
#import "UserProfileViewController.h"
#import "MBProgressHUD.h"
#import "SBJson4.h"
#import "NSObject+SBJSON.h"
#import "NBNotifier.h"
#import "Utilities.h"
#import "UIBarButtonItem+Image.h"
#import "AddSiteViewController.h"
#import "FMDatabase.h"
#import "FMDatabaseAdditions.h"
#import "PINDiskCache.h"
#import "UIImageView+AFNetworking.h"
#import "NBBarButtonItem.h"
#import "UISearchBar+Field.h"
#import "StoriesCollection.h"
#import "PremiumManager.h"
#import "MenuViewController.h"
#import "NewsBlur-Swift.h"

static const CGFloat kPhoneTableViewRowHeight = 8.0f;
static const CGFloat kTableViewRowHeight = 8.0f;
static const CGFloat kBlurblogTableViewRowHeight = 9.0f;
static const CGFloat kPhoneBlurblogTableViewRowHeight = 9.0f;
static const CGFloat kFolderTitleHeight = 12.0f;
static const CGFloat kFeedHeaderStyleButtonGap = 8.0f;
#if TARGET_OS_MACCATALYST
static const CGFloat kMacFeedHeaderHorizontalInset = 12.0f;
static const CGFloat kMacFeedHeaderStyleButtonSize = 30.0f;
#else
static const CGFloat kScrollingFeedHeaderHorizontalInset = 16.0f;
static const CGFloat kScrollingFeedHeaderStyleButtonSize = 36.0f;
#endif
static UIFont *userLabelFont;

static UIImage *NBImageFromColor(UIColor *color) {
    CGRect rect = CGRectMake(0, 0, 1, 1);
    UIGraphicsBeginImageContextWithOptions(rect.size, NO, 0.0);
    [color setFill];
    UIRectFill(rect);
    UIImage *image = UIGraphicsGetImageFromCurrentImageContext();
    UIGraphicsEndImageContext();
    return image;
}

static NSArray<NSString *> *NewsBlurTopSectionNames;

static BOOL NBFeedListFailedForConnectivity(NSError *error, NSHTTPURLResponse *response) {
    if (response.statusCode >= 400 || ![error.domain isEqualToString:NSURLErrorDomain]) return NO;
    switch (error.code) {
        case NSURLErrorTimedOut:
        case NSURLErrorCannotFindHost:
        case NSURLErrorCannotConnectToHost:
        case NSURLErrorNetworkConnectionLost:
        case NSURLErrorDNSLookupFailed:
        case NSURLErrorNotConnectedToInternet:
        case NSURLErrorInternationalRoamingOff:
        case NSURLErrorCallIsActive:
        case NSURLErrorDataNotAllowed:
        // A captive network can interrupt TLS or present its own certificate. FeedsObjCViewController.m
        // retries the normal HTTPS request so the new connection validates the server again.
        case NSURLErrorSecureConnectionFailed:
        case NSURLErrorServerCertificateHasBadDate:
        case NSURLErrorServerCertificateUntrusted:
        case NSURLErrorServerCertificateHasUnknownRoot:
        case NSURLErrorServerCertificateNotYetValid:
            return YES;
        default:
            return NO;
    }
}

static BOOL NBBriefingEnabledFromResults(NSDictionary *results) {
    id explicitFlag = results[@"briefing_enabled"];
    if (explicitFlag && explicitFlag != [NSNull null]) {
        return [explicitFlag boolValue];
    }

    NSDictionary *userProfile = results[@"user_profile"];
    id preferencesValue = userProfile[@"preferences"];
    NSDictionary *preferences = nil;

    if ([preferencesValue isKindOfClass:[NSDictionary class]]) {
        preferences = preferencesValue;
    } else if ([preferencesValue isKindOfClass:[NSString class]]) {
        NSData *preferencesData = [(NSString *)preferencesValue dataUsingEncoding:NSUTF8StringEncoding];
        if (preferencesData) {
            preferences = [NSJSONSerialization JSONObjectWithData:preferencesData options:0 error:nil];
        }
    }

    id fallbackFlag = preferences[@"briefing_enabled"];
    if (fallbackFlag && fallbackFlag != [NSNull null]) {
        return [fallbackFlag boolValue];
    }

    return NO;
}

static NSDictionary *NBUserProfilePreferencesDictionary(NSDictionary *userProfile) {
    id preferencesValue = userProfile[@"preferences"];
    if ([preferencesValue isKindOfClass:[NSDictionary class]]) {
        return preferencesValue;
    } else if ([preferencesValue isKindOfClass:[NSString class]]) {
        NSData *preferencesData = [(NSString *)preferencesValue dataUsingEncoding:NSUTF8StringEncoding];
        if (preferencesData) {
            NSDictionary *preferences = [NSJSONSerialization JSONObjectWithData:preferencesData options:0 error:nil];
            if ([preferences isKindOfClass:[NSDictionary class]]) {
                return preferences;
            }
        }
    }

    return nil;
}

static BOOL NBBoolPreferenceValue(id value) {
    if (!value || value == [NSNull null]) {
        return NO;
    }

    if ([value isKindOfClass:[NSNumber class]]) {
        return [value boolValue];
    } else if ([value isKindOfClass:[NSString class]]) {
        return [(NSString *)value boolValue];
    }

    return NO;
}

@interface FeedsObjCViewController () <PreferencesViewDelegate>

@property (atomic) NSUInteger feedListAccountGeneration;
@property (atomic) NSUInteger feedListRequestGeneration;
// FeedsObjCViewController.m: which /reader/feeds request the profile being applied answers, so story button
// choices made after it was sent are not undone by it (Listen/ListenPreferences.swift). Zero when the profile
// did not come from a request.
@property (nonatomic) NSInteger feedListProfileRequestSerial;
@property (nonatomic) NSInteger feedListAppearanceRequestSerial;
@property (nonatomic) BOOL loadingFeedList;
@property (nonatomic) BOOL networkReturnedDuringFeedListRequest;
@property (nonatomic) BOOL feedListFailedWithoutNetwork;
@property (nonatomic) BOOL awaitingAuthenticatedFeedList;
@property (nonatomic, strong) NSMutableDictionary *updatedDictSocialFeeds_;
@property (nonatomic, strong) NSMutableDictionary *updatedDictFeeds_;
@property (readwrite) BOOL inPullToRefresh_;
@property (nonatomic) NSDate *leftAppDate;
@property (nonatomic, strong) NSMutableDictionary<NSIndexPath *, NSNumber *> *rowHeights;
// FeedsObjCViewController.m caches per-card closing index paths (NSNull when hidden) and leading card gaps.
@property (nonatomic, strong) NSMutableDictionary<NSString *, id> *cardClosers;
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, NSNumber *> *cardLeadingGaps;
@property (nonatomic, strong) NSMutableDictionary<NSNumber *, FolderTitleView *> *folderTitleViews;
@property (nonatomic, strong) NSIndexPath *lastRowAtIndexPath;
@property (nonatomic) NSInteger lastSection;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *defaultFeedToolbarItems;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *verticalFeedToolbarItems;
// FeedsObjCViewController.m: the feed list's Style button (ReaderStyleButton.swift) in the top bar:
// a navigation bar button on iPhone/iPad, and an account-header button when Mac Catalyst or Duo hides the nav bar.
@property (nonatomic, strong) UIBarButtonItem *styleBarButton;
@property (nonatomic, strong) UIBarButtonItem *verticalStyleItem;
@property (nonatomic, strong) UIBarButtonItem *verticalSettingsItem;
@property (nonatomic, strong) UIButton *headerStyleButton;
@property (nonatomic, strong) NSArray<UIBarButtonItem *> *verticalIntelligenceItems;
@property (nonatomic, strong) UIView *feedSearchContainerView;
@property (nonatomic, strong) UIView *scrollingFeedHeaderView;
@property (nonatomic) CGFloat horizontalFeedTopMargin;
@property (nonatomic) BOOL hidNavigationBarForFeedHeader;
@property (nonatomic) BOOL feedMotionPresentationScheduled;
@property (nonatomic, strong) UIBarButtonItem *sidebarBarButton;
@property (nonatomic, strong) NSLayoutConstraint *intelligenceControlWidthConstraint;
@property (nonatomic, strong) NSOperationQueue *faviconPrefetchQueue;
@property (nonatomic, strong) NSMutableDictionary<NSIndexPath *, NSBlockOperation *> *faviconPrefetchOperations;

- (BOOL)updateUnreadCountsForCell:(FeedTableCell *)cell feedID:(NSString *)feedID;

@end

@implementation FeedsObjCViewController

- (void)syncStoryClusteringDefaultsFromUserProfile:(NSDictionary *)userProfile {
    NSDictionary *preferences = NBUserProfilePreferencesDictionary(userProfile);
    if (!preferences.count) {
        return;
    }

    NSUserDefaults *defaults = [NSUserDefaults standardUserDefaults];
    id clusteringValue = preferences[@"story_clustering"];
    if (clusteringValue && clusteringValue != [NSNull null]) {
        [defaults setBool:NBBoolPreferenceValue(clusteringValue) forKey:@"story_clustering"];
    }

    id clusterModeValue = preferences[@"cluster_mode"];
    if (clusterModeValue && clusterModeValue != [NSNull null]) {
        [defaults setObject:[StoryClusterDisplayDecision normalizedClusterTierValue:clusterModeValue]
                     forKey:@"cluster_mode"];
    }
}

- (void)updateCachedUserProfilePreferenceWithKey:(NSString *)key value:(id)value {
    if (!self.appDelegate.dictUserProfile.count || !key.length) {
        return;
    }

    NSMutableDictionary *userProfile = [self.appDelegate.dictUserProfile mutableCopy];
    NSDictionary *existingPreferences = NBUserProfilePreferencesDictionary(userProfile);
    NSMutableDictionary *preferences = existingPreferences ? [existingPreferences mutableCopy] : [NSMutableDictionary dictionary];
    preferences[key] = value ?: @"";
    userProfile[@"preferences"] = preferences;
    self.appDelegate.dictUserProfile = userProfile;
}

- (void)saveProfilePreferenceWithKey:(NSString *)key value:(NSString *)value {
    if (!key.length || !value.length) {
        return;
    }

    [self updateCachedUserProfilePreferenceWithKey:key value:value];

    NSString *urlString = [NSString stringWithFormat:@"%@/profile/set_preference", self.appDelegate.url];
    [self.appDelegate POST:urlString
                parameters:@{key: value}
                   success:nil
                   failure:^(__unused NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSLog(@"Failed to save %@ preference: %@", key, error);
    }];
}

@synthesize feedTitlesTable;
@synthesize feedViewToolbar;
@synthesize feedScoreSlider;
@synthesize homeButton;
@synthesize intelligenceControl;
@synthesize activeFeedLocations;
@synthesize stillVisibleFeeds;
@synthesize visibleFolders;
@synthesize viewShowingAllFeeds;
@synthesize imageCache;
@synthesize currentRowAtIndexPath;
@synthesize currentSection;
@synthesize noFocusMessage;
@synthesize noFocusLabel;
@synthesize toolbarLeadingConstraint;
@synthesize toolbarTrailingConstraint;
@synthesize toolbarLeftMargin;
@synthesize updatedDictFeeds_;
@synthesize updatedDictSocialFeeds_;
@synthesize inPullToRefresh_;
@synthesize addBarButton;
@synthesize settingsBarButton;
@synthesize activitiesButton;
@synthesize userAvatarButton;
@synthesize neutralCount;
@synthesize positiveCount;
@synthesize userLabel;
@synthesize greenIcon;
@synthesize yellowIcon;
@synthesize notifier;
@synthesize isOffline;
@synthesize interactiveFeedDetailTransition;
@synthesize avatarImageView;

#pragma mark -
#pragma mark Globals

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    if (self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil]) {
    }
    return self;
}

+ (void)initialize {
    // keep in sync with NewsBlurTopSection
    NewsBlurTopSectionNames = @[/* 0 */ @"dashboard",
                                        /* 1 */ @"discover_sites",
                                        /* 2 */ @"daily_briefing",
                                        /* 3 */ @"infrequent",
                                        /* 4 */ @"everything"];
}

- (void)viewDidLoad {
    [super viewDidLoad];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(languageDidChange:)
                                                name:[NBLocalization changed] object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(updateOnboardingFeedLoading)
                                               name:@"OnboardingFeedLoadingChanged" object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(timelessThemesDidUpdate:)
                                               name:TimelessReadsStore.themesDidUpdateNotification object:nil];
    
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    
    self.rowHeights = [NSMutableDictionary dictionary];
    self.cardClosers = [NSMutableDictionary dictionary];
    self.cardLeadingGaps = [NSMutableDictionary dictionary];
    self.folderTitleViews = [NSMutableDictionary dictionary];
    self.faviconPrefetchQueue = [[NSOperationQueue alloc] init];
    self.faviconPrefetchQueue.maxConcurrentOperationCount = 2;
    self.faviconPrefetchQueue.qualityOfService = NSQualityOfServiceUtility;
    self.faviconPrefetchOperations = [NSMutableDictionary dictionary];
    self.feedTitlesTable.prefetchDataSource = self;
    
#if !TARGET_OS_MACCATALYST
    self.refreshControl = [UIRefreshControl new];
    self.refreshControl.tintColor = UIColorFromLightDarkRGB(0x0, 0xffffff);
    self.refreshControl.backgroundColor = UIColorFromRGB(0xE3E6E0);
    [self.refreshControl addTarget:self action:@selector(refresh:) forControlEvents:UIControlEventValueChanged];
    self.feedTitlesTable.refreshControl = self.refreshControl;
#endif
    self.feedViewToolbar.translatesAutoresizingMaskIntoConstraints = NO;
    // FeedsObjCViewController.m anchors directly to view edges so interactive navigation's
    // changing layout margins cannot narrow the toolbar or duplicate its native inner margins.
    if (self.feedViewToolbar && self.toolbarLeadingConstraint && self.toolbarTrailingConstraint) {
        [NSLayoutConstraint deactivateConstraints:@[self.toolbarLeadingConstraint, self.toolbarTrailingConstraint]];
        self.toolbarLeadingConstraint = [self.feedViewToolbar.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor];
        self.toolbarTrailingConstraint = [self.view.trailingAnchor constraintEqualToAnchor:self.feedViewToolbar.trailingAnchor];
        [NSLayoutConstraint activateConstraints:@[self.toolbarLeadingConstraint, self.toolbarTrailingConstraint]];
    }
    if (!self.defaultFeedToolbarItems) {
        self.defaultFeedToolbarItems = self.feedViewToolbar.items;
        // Clear storyboard items to prevent constraint conflicts during initial layout.
        // Items are restored by configureFeedToolbarItemsForOrientation: during layoutForInterfaceOrientation:.
        self.feedViewToolbar.items = @[];
    }
    
    // Create compact search field with theme colors
    UIView *searchContainerView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, CGRectGetWidth(self.feedTitlesTable.frame), 28.)];
    searchContainerView.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xf4f4f4, 0xF3E2CB, 0x333333, 0x222222);
    searchContainerView.tag = 100; // Tag for theme updates

#if TARGET_OS_MACCATALYST
    searchContainerView.backgroundColor = UIColor.clearColor;
    CGFloat searchHorizontalInset = kMacFeedHeaderHorizontalInset;
#else
    CGFloat searchHorizontalInset = 8;
#endif
    self.searchField = [[UITextField alloc] initWithFrame:CGRectMake(searchHorizontalInset, 2,
                                                                    CGRectGetWidth(self.feedTitlesTable.frame) - 2 * searchHorizontalInset, 24.)];
    self.searchField.delegate = self;
    self.searchField.returnKeyType = UIReturnKeySearch;
    self.searchField.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x444444, 0x333333);
    self.searchField.textColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.font = [UIFont systemFontOfSize:13];
    self.searchField.autocapitalizationType = UITextAutocapitalizationTypeNone;
    self.searchField.autocorrectionType = UITextAutocorrectionTypeNo;
    self.searchField.clearButtonMode = UITextFieldViewModeWhileEditing;
    self.searchField.placeholder = [NBLocalization text:@"Search feeds"];
    self.searchField.layer.cornerRadius = 6;
    self.searchField.layer.masksToBounds = YES;
    self.searchField.autoresizingMask = UIViewAutoresizingFlexibleWidth;

    // Add search icon as left view
    UIImageView *searchIcon = [[UIImageView alloc] initWithImage:[UIImage systemImageNamed:@"magnifyingglass"]];
    searchIcon.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0x8F918B, 0x8F918B);
    searchIcon.contentMode = UIViewContentModeScaleAspectFit;
    searchIcon.frame = CGRectMake(0, 0, 24, 16);
    searchIcon.tag = 101; // Tag for theme updates
    UIView *leftPaddingView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 28, 24)];
    searchIcon.center = CGPointMake(16, 12);
    [leftPaddingView addSubview:searchIcon];
    self.searchField.leftView = leftPaddingView;
    self.searchField.leftViewMode = UITextFieldViewModeAlways;
    [self configureSearchFieldForLanguage];

    // Add target for text change events
    [self.searchField addTarget:self action:@selector(searchFieldDidChange:) forControlEvents:UIControlEventEditingChanged];

    [searchContainerView addSubview:self.searchField];
    self.feedSearchContainerView = searchContainerView;
    self.horizontalFeedTopMargin = self.view.directionalLayoutMargins.top;
    self.feedTitlesTable.tableHeaderView = searchContainerView;
    self.feedTitlesTable.accessibilityIdentifier = @"feeds-list";
    
    userLabelFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:15.0];
    
    imageCache = [[NSCache alloc] init];
    [imageCache setDelegate:self];
    
    [[NSNotificationCenter defaultCenter] 
     addObserver:self
     selector:@selector(returnToApp)
     name:UIApplicationWillEnterForegroundNotification
     object:nil];
    
    [[NSNotificationCenter defaultCenter]
     addObserver:self
     selector:@selector(leavingApp)
     name:UIApplicationWillResignActiveNotification
     object:nil];
    
    [[NSNotificationCenter defaultCenter]
     addObserver:self
     selector:@selector(settingDidChange:)
     name:NSUserDefaultsDidChangeNotification
     object:nil];
    
    [self updateIntelligenceControlForOrientation:UIInterfaceOrientationUnknown];
    
    self.intelligenceControl.hidden = YES;

    // Set segmented control styling and size
    self.intelligenceControl.layer.cornerRadius = 8;
    self.intelligenceControl.clipsToBounds = YES;

    self.intelligenceControl.translatesAutoresizingMaskIntoConstraints = NO;
    [self.intelligenceControl.heightAnchor constraintEqualToConstant:36].active = YES;
    self.intelligenceControlWidthConstraint = [self.intelligenceControl.widthAnchor constraintEqualToConstant:232];
    self.intelligenceControlWidthConstraint.active = YES;

    [[UIBarButtonItem appearance] setTintColor:UIColorFromRGB(0x8F918B)];
    [[UIBarButtonItem appearance] setTitleTextAttributes:@{NSForegroundColorAttributeName:
                                                               UIColorFromFixedRGB(0x8F918B)}
                                                forState:UIControlStateNormal];
    [[UIBarButtonItem appearance] setTitleTextAttributes:@{NSForegroundColorAttributeName:
                                                               UIColorFromFixedRGB(0x4C4D4A)}
                                                forState:UIControlStateHighlighted];
#if TARGET_OS_MACCATALYST
    self.innerView.backgroundColor = UIColor.clearColor;
    
    self.view.backgroundColor = UIColor.clearColor;
    self.view.opaque = NO;
    self.navigationController.view.backgroundColor = UIColor.clearColor;
#else
    self.view.backgroundColor = UIColorFromRGB(0xf4f4f4);
#endif
    self.navigationController.navigationBar.tintColor = UIColorFromRGB(0x8F918B);
    self.navigationController.navigationBar.translucent = NO;
    UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
    // Call layout parts individually, deferring toolbar items to viewWillAppear
    // to avoid constraint conflicts when toolbar has zero width during initial load.
    self.notifier.offset = CGPointMake(0, 0);
    [self updateIntelligenceControlForOrientation:orientation];
    [self layoutHeaderCounts:orientation];
    [self refreshHeaderCounts];

    UILongPressGestureRecognizer *longpress = [[UILongPressGestureRecognizer alloc]
                                               initWithTarget:self action:@selector(handleLongPress:)];
    longpress.minimumPressDuration = 1.0;
    longpress.delegate = self;
    [self.feedTitlesTable addGestureRecognizer:longpress];
    
    [[ThemeManager themeManager] addThemeGestureRecognizerToView:self.feedTitlesTable];
    
    [self updateTheme];
    [self layoutHeaderCounts:0];

#if TARGET_OS_MACCATALYST
    self.feedTitlesTable.backgroundColor = UIColor.clearColor;
    self.feedTitlesTable.opaque = NO;
#else
    self.feedTitlesTable.backgroundColor = UIColorFromRGB(0xf4f4f4);
#endif
    self.feedTitlesTable.separatorColor = [UIColor clearColor];
    self.feedTitlesTable.translatesAutoresizingMaskIntoConstraints = NO;
    self.feedTitlesTable.estimatedRowHeight = 0;
    self.feedTitlesTable.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
    
#if TARGET_OS_MACCATALYST
    // FeedsObjCViewController.m uses the full sidebar width now that SplitViewController.swift removes the system background inset.
    self.feedTitlesLeadingConstraint.constant = 0;
    self.feedTitlesTrailingConstraint.constant = 0;
#endif
    
    if (@available(iOS 15.0, *)) {
        self.feedTitlesTable.sectionHeaderTopPadding = 0;
    }

    self.currentRowAtIndexPath = nil;
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *appOpening = [userPreferences stringForKey:@"app_opening"];
    
    if ([appOpening isEqualToString:@"feeds"]) {
        self.currentSection = -1;
    } else {
        self.currentSection = NewsBlurTopSectionAllStories;
    }
    
    self.lastRowAtIndexPath = nil;
    self.lastSection = NewsBlurTopSectionAllStories;
    
    userAvatarButton.hidden = YES;
    self.noFocusMessage.hidden = YES;

//    [self.navigationController.interactivePopGestureRecognizer addTarget:self action:@selector(handleGesture:)];
    
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierAlternate action:@selector(selectNextFeed:) discoverabilityTitle:@"Next Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierAlternate action:@selector(selectPreviousFeed:) discoverabilityTitle:@"Previous Site" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:UIKeyModifierShift action:@selector(selectNextFolder:) discoverabilityTitle:@"Next Folder" wantPriority:YES];
    [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:UIKeyModifierShift action:@selector(selectPreviousFolder:) discoverabilityTitle:@"Previous Folder" wantPriority:YES];
    [self addKeyCommandWithInput:@"d" modifierFlags:UIKeyModifierCommand action:@selector(selectDashboard:) discoverabilityTitle:@"Open Dashboard"];
    [self addKeyCommandWithInput:@"e" modifierFlags:UIKeyModifierCommand action:@selector(selectEverything:) discoverabilityTitle:@"Open All Stories"];
    [self addKeyCommandWithInput:@"a" modifierFlags:UIKeyModifierCommand action:@selector(tapAddSite:) discoverabilityTitle:@"Add Site"];
    [self addKeyCommandWithInput:@"a" modifierFlags:UIKeyModifierShift action:@selector(doMarkAllRead:) discoverabilityTitle:@"Mark All as Read"];
}

#if TARGET_OS_MACCATALYST
- (UIImage *)macFeedToolbarImageNamed:(NSString *)name {
    UIImage *image = [UIImage imageNamed:name];
    // FeedsObjCViewController.m removes only the original toolbar assets' transparent border before sizing their artwork.
    CGImageRef original = image.CGImage;
    if (!original) return image;
    size_t width = CGImageGetWidth(original), height = CGImageGetHeight(original);
    unsigned char *pixels = calloc(width * height, 4);
    if (!pixels) return image;
    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
    CGContextRef context = CGBitmapContextCreate(pixels, width, height, 8, width * 4, colorSpace, kCGImageAlphaPremultipliedLast);
    CGColorSpaceRelease(colorSpace);
    if (!context) { free(pixels); return image; }
    CGContextDrawImage(context, CGRectMake(0, 0, width, height), original);
    size_t left = width, top = height, right = 0, bottom = 0;
    for (size_t y = 0; y < height; y++) {
        for (size_t x = 0; x < width; x++) {
            if (pixels[(y * width + x) * 4 + 3]) {
                left = MIN(left, x); right = MAX(right, x);
                top = MIN(top, y); bottom = MAX(bottom, y);
            }
        }
    }
    CGContextRelease(context);
    free(pixels);
    if (left >= width || top >= height) return image;
    CGImageRef cropped = CGImageCreateWithImageInRect(original, CGRectMake(left, top, right - left + 1, bottom - top + 1));
    if (!cropped) return image;
    UIImage *artwork = [UIImage imageWithCGImage:cropped scale:image.scale orientation:image.imageOrientation];
    CGImageRelease(cropped);
    CGFloat scale = 20 / MAX(artwork.size.width, artwork.size.height);
    return [[Utilities imageWithImage:artwork convertToSize:CGSizeMake(artwork.size.width * scale, artwork.size.height * scale)] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
}
#endif

- (CGFloat)resolvedFeedToolbarWidth {
    CGFloat toolbarWidth = CGRectGetWidth(self.feedViewToolbar.bounds);
    if (toolbarWidth <= 0) {
        toolbarWidth = CGRectGetWidth(self.view.bounds);
        if (self.appDelegate.detailViewController.isPhoneOrCompact) toolbarWidth -= 16;
    }
    return toolbarWidth;
}

// FeedsObjCViewController.m: shared localized/English "All" segment metrics for updateIntelligenceControlForOrientation:.
- (CGFloat)compactIntelligenceBaseWidth:(BOOL *)localizedOut
                               allTitle:(NSString * _Nullable *)allTitleOut
                      firstSegmentWidth:(CGFloat *)firstSegmentWidthOut {
    BOOL localizedToolbar = ![[NBLocalization resolvedLanguage] isEqualToString:@"en"];
    NSString *allTitle = [NBLocalization text:@"All"];
    CGFloat firstSegmentWidth = MAX(55, [allTitle sizeWithAttributes:@{NSFontAttributeName: [UIFont systemFontOfSize:13]}].width + 24);
    if (localizedOut) *localizedOut = localizedToolbar;
    if (allTitleOut) *allTitleOut = allTitle;
    if (firstSegmentWidthOut) *firstSegmentWidthOut = firstSegmentWidth;
    return localizedToolbar ? firstSegmentWidth + 120 : 165;
}

- (void)configureFeedToolbarItemsForOrientation:(UIInterfaceOrientation)orientation {
    if (!self.feedViewToolbar || !self.intelligenceControl || !self.addBarButton || !self.settingsBarButton) {
        return;
    }

    if ([self usesVerticalFeedToolbar]) {
        [self configureVerticalFeedToolbar];
        return;
    }
    if (self.feedViewToolbar.hidden) {
        self.feedViewToolbar.hidden = NO;
        self.toolbarItems = nil;
        if (self.navigationController.topViewController == self) {
            [self.navigationController setToolbarHidden:YES animated:NO];
        }
    }

    UIBarButtonItem *intelligenceItem = nil;
    for (UIBarButtonItem *item in self.feedViewToolbar.items) {
        if (item.customView == self.intelligenceControl) {
            intelligenceItem = item;
            break;
        }
    }
    if (!intelligenceItem) {
        intelligenceItem = [[UIBarButtonItem alloc] initWithCustomView:self.intelligenceControl];
    }

    self.feedViewToolbar.accessibilityIdentifier = @"feed-list-toolbar";
    self.addBarButton.accessibilityIdentifier = @"feed-list-add";
    self.settingsBarButton.accessibilityIdentifier = @"feed-list-settings";
    self.intelligenceControl.accessibilityIdentifier = @"feed-list-intelligence";

#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
    if (@available(iOS 27.0, *)) {
        // FeedsObjCViewController.m supplies spacing between these controls. UIKit's additional
        // item padding can push the filter and the large legacy button images into overflow.
        self.addBarButton.paddingRemoved = YES;
        intelligenceItem.paddingRemoved = YES;
        self.settingsBarButton.paddingRemoved = YES;
        self.addBarButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
        intelligenceItem.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
        self.settingsBarButton.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
    }
#endif

    UIBarButtonItem * (^makeFlexSpace)(void) = ^{
        return [[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemFlexibleSpace
                                                             target:nil
                                                             action:nil];
    };
#if TARGET_OS_MACCATALYST
    self.addBarButton.image = [self macFeedToolbarImageNamed:@"nav_icn_add.png"];
    self.settingsBarButton.image = [self macFeedToolbarImageNamed:@"nav_icn_settings.png"];
    // FeedsObjCViewController.m separates the original action buttons without adding spacer items that can overflow.
    if (@available(iOS 26.0, *)) {
        self.addBarButton.sharesBackground = NO;
        intelligenceItem.sharesBackground = NO;
        self.settingsBarButton.sharesBackground = NO;
    }
    // FeedsObjCViewController.m keeps the feed list's Style button in the top account header (userInfoView),
    // leaving the bottom toolbar cleanly to Add, the filter control, and Settings.
    self.feedViewToolbar.items = @[self.addBarButton, intelligenceItem, self.settingsBarButton];
#else
    if (@available(iOS 27.0, *)) {
        // FeedsObjCViewController.m keeps toolbar controls in one native group on both iPhone and iPad.
        // Spacer items split them into separate glass groups whose gaps can overflow full filter labels.
        self.feedViewToolbar.items = @[self.addBarButton, intelligenceItem, self.settingsBarButton];
        return;
    }
    self.feedViewToolbar.items = @[
        self.addBarButton,
        makeFlexSpace(),
        intelligenceItem,
        makeFlexSpace(),
        self.settingsBarButton
    ];
#endif
}

- (BOOL)usesVerticalFeedToolbar {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        // FeedsObjCViewController.m can retain expanded traits offscreen after a fold; the navigation container already owns the destination bar layout.
        UITraitCollection *traits = self.navigationController ? self.navigationController.traitCollection : self.traitCollection;
        return traits.verticalBarEdge != UIVerticalBarEdgeUnspecified;
    }
#endif
    return NO;
}

- (void)configureVerticalFeedToolbar {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        if (!self.verticalFeedToolbarItems) {
            UIBarButtonItem *add = [[UIBarButtonItem alloc] initWithImage:[UIImage systemImageNamed:@"plus"]
                                                                 style:UIBarButtonItemStylePlain
                                                                target:self action:@selector(tapAddSite:)];
            add.title = [NBLocalization text:@"Add Site"];
            add.accessibilityIdentifier = @"feed-list-add";
            UIBarButtonItem *style = [ReaderStyleButton barButtonItemForArea:ReaderAppearanceAreaFeeds
                                                                      target:self
                                                                      action:@selector(showFeedListStyle:)];
            UIBarButtonItem *settings = [[UIBarButtonItem alloc] initWithImage:[UIImage systemImageNamed:@"gearshape"]
                                                                      style:UIBarButtonItemStylePlain
                                                                     target:self action:@selector(showSettingsPopover:)];
            settings.title = [NBLocalization text:@"Settings"];
            settings.accessibilityIdentifier = @"feed-list-settings";
            self.verticalStyleItem = style;
            self.verticalSettingsItem = settings;

            NSArray<NSString *> *titles = @[[NBLocalization text:@"All"], [NBLocalization text:@"Unread"], [NBLocalization text:@"Focus"], [NBLocalization text:@"Saved"]];
            // FeedsObjCViewController.m keeps UI test identifiers in English whatever the interface language.
            NSArray<NSString *> *identifiers = @[@"all", @"unread", @"focus", @"saved"];
            // FeedsObjCViewController.m uses IntelligenceFilterCalloutView's translucent glass selection and crisp vector icons.
            NSMutableArray<UIBarButtonItem *> *filters = [NSMutableArray array];
            for (NSInteger index = 0; index < titles.count; index++) {
                UIImage *icon = [IntelligenceFilterCalloutView verticalToolbarIconForSegment:index selected:NO size:16]
                    ?: [UIImage systemImageNamed:@"tray.full"];
                UIBarButtonItem *item = [[UIBarButtonItem alloc] initWithImage:icon
                                                                       style:UIBarButtonItemStylePlain
                                                                      target:self action:@selector(selectVerticalIntelligence:)];
                item.title = titles[index];
                item.tag = index;
                item.accessibilityIdentifier = [@"feed-list-intelligence-" stringByAppendingString:identifiers[index]];
                [filters addObject:item];
            }
            self.verticalIntelligenceItems = filters;
            // FeedsObjCViewController.m inserts a zero-width fixed space so the 4-filter glass pill and the
            // bottom [Style, Settings] glass pill stay two distinct segmented groups.
            UIBarButtonItem *groupSeparator = [UIBarButtonItem fixedSpaceItem];
            groupSeparator.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
            groupSeparator.identifier = @"feed-list-group-separator";
            self.verticalFeedToolbarItems = @[
                add, filters[0], filters[1], filters[2], filters[3], groupSeparator, style, settings
            ];
            for (UIBarButtonItem *item in self.verticalFeedToolbarItems) {
                item.axisBehavior = UIBarButtonItemAxisBehaviorVerticalPreferred;
                if (item == groupSeparator) continue;
                // FeedsObjCViewController.m assigns distinct transition identifiers so UIKit never matches
                // feed items against identically named SF Symbols on Story Titles or Story Detail during pops.
                item.identifier = item.accessibilityIdentifier;
                // FeedsObjCViewController.m gives Add its own pill, groups the 4 intelligence filters together,
                // and groups Style right above Settings in a shared bottom pill.
                item.sharesBackground = [self.verticalIntelligenceItems containsObject:item] || item == style || item == settings;
                item.accessibilityLabel = item.title;
            }
            add.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
            style.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
            settings.visibilityPriority = UIBarButtonItemVisibilityPriorityHigh;
        }
        self.feedViewToolbar.hidden = YES;
        if (self.toolbarItems != self.verticalFeedToolbarItems) {
            self.toolbarItems = self.verticalFeedToolbarItems;
        }
        [self updateVerticalFeedToolbarSelection];
        if (self.navigationController.topViewController == self && self.navigationController.toolbarHidden) {
            [self.navigationController setToolbarHidden:NO animated:NO];
        }
    }
#endif
}

- (void)updateVerticalFeedToolbarSelection {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        UIColor *defaultTint = self.addBarButton.tintColor;
        for (UIBarButtonItem *item in self.verticalFeedToolbarItems) {
            if ([self.verticalIntelligenceItems containsObject:item] || (!item.image && !item.title)) continue;
            BOOL sameTint = (item.tintColor == defaultTint) || [item.tintColor isEqual:defaultTint];
            if (!sameTint) {
                item.tintColor = defaultTint;
            }
        }
        UIColor *selectionGlassTint = [IntelligenceFilterCalloutView verticalToolbarSelectionTint];
        for (UIBarButtonItem *item in self.verticalIntelligenceItems) {
            BOOL selected = item.tag == self.intelligenceControl.selectedSegmentIndex;
            if (item.selected != selected) item.selected = selected;
            UIColor *targetTint = selected ? selectionGlassTint : defaultTint;
            BOOL sameTint = (item.tintColor == targetTint) || [item.tintColor isEqual:targetTint];
            if (!sameTint) {
                item.tintColor = targetTint;
            }
            UIImage *icon = [IntelligenceFilterCalloutView verticalToolbarIconForSegment:item.tag selected:selected size:16];
            if (icon && item.image != icon) {
                item.image = icon;
            }
            UIBarButtonItemVisibilityPriority priority = selected ? UIBarButtonItemVisibilityPriorityHigh : UIBarButtonItemVisibilityPriorityStandard;
            if (item.visibilityPriority != priority) item.visibilityPriority = priority;
        }
    }
#endif
}

- (void)selectVerticalIntelligence:(UIBarButtonItem *)sender {
    self.intelligenceControl.selectedSegmentIndex = sender.tag;
    [self selectIntelligence];
}

- (void)updateFeedNavigationBarForHeader {
#if !TARGET_OS_MACCATALYST
    if (!self.feedSearchContainerView) return;
    BOOL scrollingHeader = [self usesVerticalFeedToolbar];
    NSDirectionalEdgeInsets margins = self.view.directionalLayoutMargins;
    CGFloat topMargin = scrollingHeader ? 0 : self.horizontalFeedTopMargin;
    if (margins.top != topMargin) {
        margins.top = topMargin;
        self.view.directionalLayoutMargins = margins;
    }
    if (self.navigationController.topViewController != self) return;
    if (scrollingHeader) {
        // FeedsObjCViewController.m keeps Duo's toolbar rail while removing the empty horizontal title bar.
        if (!self.navigationController.navigationBarHidden) {
            self.hidNavigationBarForFeedHeader = YES;
            // FeedsObjCViewController.m keeps the outgoing story header in UIKit's interactive Back animation until it finishes or cancels.
            id<UIViewControllerTransitionCoordinator> transition = self.transitionCoordinator ?: self.navigationController.transitionCoordinator;
            [self.navigationController setNavigationBarHidden:YES animated:transition.isAnimated];
        }
    } else if (self.hidNavigationBarForFeedHeader) {
        self.hidNavigationBarForFeedHeader = NO;
        [self.navigationController setNavigationBarHidden:NO animated:NO];
    }
#endif
}

- (void)viewWillAppear:(BOOL)animated {
//    NSTimeInterval start = [NSDate timeIntervalSinceReferenceDate];
    
    [self resetRowHeights];
    
//    if (!self.isPhone &&
//        !self.interactiveFeedDetailTransition) {
//
//        [appDelegate.masterContainerViewController transitionFromFeedDetail];
//    }
//    NSLog(@"Feed List timing 0: %f", [NSDate timeIntervalSinceReferenceDate] - start);
    [super viewWillAppear:animated];
    [[ReaderMotion session:self] prepareForAppearance];
    [self updateFeedNavigationBarForHeader];
    
#if TARGET_OS_MACCATALYST
    UINavigationController *navController = self.navigationController;
    UITitlebar *titlebar = navController.navigationBar.window.windowScene.titlebar;
    
    titlebar.titleVisibility = UITitlebarTitleVisibilityHidden;
    
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    [self.navigationController setToolbarHidden:YES animated:animated];
#endif

    [self updateSidebarButton];

    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSInteger intelligenceLevel = [userPreferences integerForKey:@"selectedIntelligence"];
    
    if (intelligenceLevel == 2) {
        self.viewShowingAllFeeds = NO;
        [self.intelligenceControl setSelectedSegmentIndex:3];
        [appDelegate setSelectedIntelligence:2];
    } else if (intelligenceLevel == 1) {
        self.viewShowingAllFeeds = NO;
        [self.intelligenceControl setSelectedSegmentIndex:2];
        [appDelegate setSelectedIntelligence:1];
    } else if (intelligenceLevel == 0) {
        self.viewShowingAllFeeds = NO;
        [self.intelligenceControl setSelectedSegmentIndex:1];
        [appDelegate setSelectedIntelligence:0];
    } else {
        // default state, ALL BLURBLOG STORIES
        self.viewShowingAllFeeds = YES;
        [self.intelligenceControl setSelectedSegmentIndex:0];
        [appDelegate setSelectedIntelligence:0];
    }

    if ([self usesVerticalFeedToolbar]) {
        // FeedsObjCViewController.m configures vertical toolbar items synchronously so UIKit reads the
        // settled items and selection before starting a navigation transition.
        [self configureFeedToolbarItemsForOrientation:self.view.window.windowScene.interfaceOrientation];
    } else {
        // Defer toolbar item configuration to the next run loop iteration so the toolbar
        // has been laid out with a non-zero width, avoiding constraint conflicts.
        dispatch_async(dispatch_get_main_queue(), ^{
            UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
            [self configureFeedToolbarItemsForOrientation:orientation];
        });
    }
    
//    [MBProgressHUD hideHUDForView:appDelegate.detailViewController.view animated:NO];
    
    // perform these only if coming from the feed detail view
    if (appDelegate.inFeedDetail) {
        appDelegate.inFeedDetail = NO;
        self.needsDeferredFeedTitlesReload = NO;
        self.needsDeferredFeedCountRefresh = NO;
        // Pull-up next unread navigation can mark several feeds read before returning here.
        [self calculateFeedLocations];
        [self reloadFeedTitlesTable];
        [self refreshHeaderCounts];
//        [self.feedTitlesTable selectRowAtIndexPath:self.currentRowAtIndexPath
//                                          animated:NO 
//                                    scrollPosition:UITableViewScrollPositionNone];
        
        if (self.notifier.pendingHide) {
            [self hideNotifier];
        }
    } else {
        [self flushDeferredFeedListUpdatesIfNeeded];
    }
    
    if (self.searchFeedIds) {
//        [self.feedTitlesTable setContentOffset:CGPointMake(0, 0)];
        [self.searchField becomeFirstResponder];
    } else {
        self.searchField.text = @"";
//        [self.feedTitlesTable setContentOffset:CGPointMake(0, CGRectGetHeight(self.searchField.frame))];
    }
    if (!self.isOffline && [appDelegate isTimelessReadsVisible]) {
        [[TimelessReadsStore shared] fetchThemesIfNeededWithAppDelegate:appDelegate force:NO];
    }
    
//    NSLog(@"Feed List timing 2: %f", [NSDate timeIntervalSinceReferenceDate] - start);
}

- (void)viewIsAppearing:(BOOL)animated {
    [super viewIsAppearing:animated];
    [ReaderMotion presentFeedRows:self.feedTitlesTable owner:self];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
#if TARGET_OS_MACCATALYST
    if (self.feedSearchContainerView) {
        // FeedsObjCViewController.m measures search against the visible sidebar bounds to preserve its margins.
        CGRect sidebarBounds = [self.feedSearchContainerView convertRect:self.innerView.bounds fromView:self.innerView];
        CGRect searchFrame = self.searchField.frame;
        searchFrame.origin.x = CGRectGetMinX(sidebarBounds) + kMacFeedHeaderHorizontalInset;
        searchFrame.size.width = MAX(0, CGRectGetWidth(sidebarBounds) - 2 * kMacFeedHeaderHorizontalInset);
        self.searchField.frame = searchFrame;
    }
#endif
    if (self.headerStyleButton.superview == self.userInfoView) {
        [self layoutHeaderStyleButton];
    }
    [self.syncNotifier updateFrameInSuperview];

    BOOL usesVerticalToolbar = [self usesVerticalFeedToolbar];
    BOOL hasScrollingHeader = self.scrollingFeedHeaderView && self.feedTitlesTable.tableHeaderView == self.scrollingFeedHeaderView;
    if (usesVerticalToolbar != hasScrollingHeader) {
        [self layoutHeaderCounts:UIInterfaceOrientationUnknown];
        [self refreshHeaderCounts];
    }
    if (usesVerticalToolbar != self.feedViewToolbar.hidden) {
        [self configureFeedToolbarItemsForOrientation:UIInterfaceOrientationUnknown];
    }
    if (usesVerticalToolbar) {
        // FeedsObjCViewController.m manually reserves only the bottom safe area because this table disables automatic adjustment.
        CGFloat bottomInset = MAX(0, self.view.safeAreaInsets.bottom) +
            [ListenStoryBridge miniPlayerInsetForView:self.feedTitlesTable];
        UIEdgeInsets inset = self.feedTitlesTable.contentInset;
        if (inset.bottom != bottomInset) {
            inset.bottom = bottomInset;
            self.feedTitlesTable.contentInset = inset;
        }
        UIEdgeInsets indicatorInsets = self.feedTitlesTable.verticalScrollIndicatorInsets;
        if (indicatorInsets.bottom != bottomInset) {
            indicatorInsets.bottom = bottomInset;
            self.feedTitlesTable.verticalScrollIndicatorInsets = indicatorInsets;
        }
        [self updateVerticalFeedToolbarSelection];
        return;
    }

    // Set content inset so feed list can scroll above the toolbar.
    // Toolbar is pinned to the superview bottom with an adaptive gap:
    // Face ID devices (safe area > 0): 12pt from screen edge
    // Non-Face ID devices (iPhone SE): 8pt to match side margins
    CGFloat safeAreaBottom = self.view.safeAreaInsets.bottom;
    CGFloat toolbarBottomGap = (safeAreaBottom > 0) ? 12.0 : 8.0;
#if TARGET_OS_MACCATALYST
    // FeedsObjCViewController.m keeps only the toolbar's native inner margins at every Mac width.
    self.toolbarLeadingConstraint.constant = 0;
    self.toolbarTrailingConstraint.constant = 0;
#else
    CGFloat toolbarSideInset = 8.0;
    if (@available(iOS 27.0, *)) {
        // FeedsObjCViewController.m uses UIKit's own 16pt inner margins on both device sizes
        // so full filter labels fit without a second outer inset.
        toolbarSideInset = 0;
    }
    // FeedsObjCViewController.m sizes the toolbar against the stationary navigation viewport.
    // During a completed interactive Back, UIKit temporarily clips this moving child view's
    // safe area; using that inset narrows the toolbar and swaps filter labels for icons.
    UIView *toolbarViewport = self.navigationController.view ?: self.view;
    UIEdgeInsets toolbarSafeAreaInsets = toolbarViewport.safeAreaInsets;
    self.toolbarLeadingConstraint.constant = toolbarSafeAreaInsets.left + toolbarSideInset;
    self.toolbarTrailingConstraint.constant = toolbarSafeAreaInsets.right + toolbarSideInset;
#endif
    self.toolbarBottomConstraint.constant = -toolbarBottomGap;
    CGFloat toolbarHeight = CGRectGetHeight(self.feedViewToolbar.frame);
    // FeedsObjCViewController.m also clears the Listen mini player (Listen/ListenMiniPlayer.swift) when it covers this list.
    CGFloat totalBottomInset = MAX(toolbarHeight + toolbarBottomGap, safeAreaBottom) +
        [ListenStoryBridge miniPlayerInsetForView:self.feedTitlesTable];

    UIEdgeInsets currentInset = self.feedTitlesTable.contentInset;
    if (currentInset.bottom != totalBottomInset) {
        self.feedTitlesTable.contentInset = UIEdgeInsetsMake(currentInset.top, currentInset.left, totalBottomInset, currentInset.right);
        self.feedTitlesTable.scrollIndicatorInsets = UIEdgeInsetsMake(0, 0, totalBottomInset, 0);
    }

    // FeedsObjCViewController.m fits filters to the available toolbar width after resizing either device.
    [self updateIntelligenceControlForOrientation:UIInterfaceOrientationUnknown];
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [ReaderMotion presentFeedRows:self.feedTitlesTable owner:self];
//    self.navigationController.navigationBar.backItem.title = @"All Sites";
    [self layoutHeaderCounts:0];
    [self refreshHeaderCounts];
    
    if (self.appDelegate.isCompactWidth) {
        [self performSelector:@selector(fadeSelectedCell) withObject:self afterDelay:0.2];
        [self performSelector:@selector(fadeSelectedHeader) withObject:nil afterDelay:0.2];
        self.currentRowAtIndexPath = nil;
    } else {
        [self highlightSelection];
    }
    
    self.interactiveFeedDetailTransition = NO;

    [self becomeFirstResponder];
}

- (void)fadeSelectedCell {
    [self fadeCellWithIndexPath:[self.feedTitlesTable indexPathForSelectedRow]];
}

- (void)fadeCellWithIndexPath:(NSIndexPath *)indexPath {
    if (!indexPath || indexPath.section < 0 ||
        indexPath.section >= (NSInteger)appDelegate.dictFoldersArray.count) {
        return;
    }
    
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
    NSArray *folder = [appDelegate.dictFolders objectForKey:folderName];
    
    if (indexPath.row < 0 || indexPath.row >= (NSInteger)folder.count) return;
    
    [self tableView:self.feedTitlesTable deselectRowAtIndexPath:indexPath animated:YES];
    
    id feedId = [folder objectAtIndex:indexPath.row];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];

    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
//    NSLog(@"Show feeds after being read (%@): %d / %@ -> %@", feedIdStr, [preferences boolForKey:@"show_feeds_after_being_read"], [self.stillVisibleFeeds objectForKey:feedIdStr], self.stillVisibleFeeds);
    id visiblePathValue = [self.stillVisibleFeeds objectForKey:feedIdStr];
    // Ensure visiblePath is actually an NSIndexPath (not a boolean marker from NewsBlurAppDelegate)
    NSIndexPath *visiblePath = [visiblePathValue isKindOfClass:[NSIndexPath class]] ? visiblePathValue : nil;
    if (visiblePath) {
        [self.feedTitlesTable beginUpdates];
        NSMutableArray *paths = (indexPath.section == visiblePath.section &&
                                 indexPath.row == visiblePath.row)
        ? @[indexPath].mutableCopy
        : @[indexPath, visiblePath].mutableCopy;
        if (![preferences boolForKey:@"show_feeds_after_being_read"]) {
            [self.stillVisibleFeeds removeObjectForKey:feedIdStr];
            for (NSString *feedId in [self.stillVisibleFeeds allKeys]) {
                NSLog(@"Found inadvertantly still visible feed: %@", feedId);
                [paths addObject:[self.stillVisibleFeeds objectForKey:feedId]];
            }
            // FeedsObjCViewController.m recomputes visibility only for rows deliberately hidden on deselection.
            [self.stillVisibleFeeds removeAllObjects];
            [self.rowHeights removeObjectsForKeys:paths];
            [self resetCardLayoutCache];
        }
        [self.feedTitlesTable reloadRowsAtIndexPaths:paths
                                    withRowAnimation:UITableViewRowAnimationFade];
        [self.feedTitlesTable endUpdates];
    }
}

- (void)fadeFeed:(id)feedId {
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    [self tableView:self.feedTitlesTable deselectRowAtIndexPath:[self.feedTitlesTable indexPathForSelectedRow] animated:YES];
    for (NSIndexPath *indexPath in [self.feedTitlesTable indexPathsForVisibleRows]) {
        NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
        id cellFeedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:indexPath.row];
        if ([feedIdStr isEqualToString:[NSString stringWithFormat:@"%@", cellFeedId]]) {
            [self.feedTitlesTable beginUpdates];
            [self.feedTitlesTable reloadRowsAtIndexPaths:@[indexPath]
                                        withRowAnimation:UITableViewRowAnimationFade];
            [self.feedTitlesTable endUpdates];
            break;
        }
    }
}

- (UIBarButtonItem *)ensureStyleBarButton {
    if (!self.styleBarButton) {
        // FeedsObjCViewController.m: match Story Titles and Story Detail's top navigation bar Style button.
        self.styleBarButton = [ReaderStyleButton buttonBarButtonItemForArea:ReaderAppearanceAreaFeeds
                                                                       side:30
                                                                     target:self
                                                                     action:@selector(showFeedListStyle:)];
    }
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);
    self.styleBarButton.tintColor = toolbarButtonTint;
    self.styleBarButton.customView.tintColor = toolbarButtonTint;
    return self.styleBarButton;
}

- (void)updateSidebarButton {
    [self updateSidebarButtonForDisplayMode:self.appDelegate.splitViewController.displayMode];
}

- (void)updateSidebarButtonForDisplayMode:(UISplitViewControllerDisplayMode)displayMode {
#if TARGET_OS_MACCATALYST
    return;
#else
    if (self.awaitingAuthenticatedFeedList || [self usesVerticalFeedToolbar]) {
        if (self.navigationItem.rightBarButtonItems.count > 0) {
            self.navigationItem.rightBarButtonItems = nil;
        }
        return;
    }

    UIBarButtonItem *styleItem = [self ensureStyleBarButton];
    NSMutableArray<UIBarButtonItem *> *rightItems = [NSMutableArray arrayWithCapacity:2];

    // FeedsObjCViewController.m keeps Sidebar on the outermost trailing edge on iPad when shown, with Style beside it.
    // In 3-column mode, feed detail toolbar has its own sidebar button.
    if (!self.isPhone && !self.isMac && displayMode != UISplitViewControllerDisplayModeTwoBesideSecondary) {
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
        [rightItems addObject:self.sidebarBarButton];
    }

    [rightItems addObject:styleItem];
    if (![self.navigationItem.rightBarButtonItems isEqualToArray:rightItems]) {
        self.navigationItem.rightBarButtonItems = rightItems;
    }
#endif
}

- (void)viewWillDisappear:(BOOL)animated {
    [self cancelFaviconPrefetch];
    BOOL dismissFeedPopover = YES;
#if !TARGET_OS_MACCATALYST
    UIPopoverPresentationController *popover = self.appDelegate.feedsNavigationController.presentedViewController.popoverPresentationController;
    if (popover) {
        // FeedsObjCViewController.m can disappear after a sibling has opened a menu through their shared split presenter.
        // The anchor identifies ownership; the primary navigation controller also forwards the sibling's popover.
        UIBarButtonItem *item = popover.barButtonItem;
        UIView *source = item ? item.customView : popover.sourceView;
        BOOL sourceInFeeds = source && self.isViewLoaded && [source isDescendantOfView:self.view];
        UINavigationController *navigation = self.navigationController;
        BOOL sourceInFeedBar = source && navigation.topViewController == self &&
            ([source isDescendantOfView:navigation.navigationBar] || [source isDescendantOfView:navigation.toolbar]);
        if (item) {
            dismissFeedPopover = item == self.settingsBarButton || item == self.addBarButton ||
                [self.navigationItem.leftBarButtonItems containsObject:item] ||
                [self.navigationItem.rightBarButtonItems containsObject:item] ||
                [self.toolbarItems containsObject:item] || [self.feedViewToolbar.items containsObject:item] ||
                [self.verticalFeedToolbarItems containsObject:item] || sourceInFeeds || sourceInFeedBar;
        } else if (source) {
            dismissFeedPopover = sourceInFeeds || sourceInFeedBar;
        }
        // FeedsObjCViewController.m keeps legacy cleanup for popovers without an inspectable anchor.
    }
#endif
    if (dismissFeedPopover) {
        [self.appDelegate hidePopoverAnimated:YES];
    }
    [super viewWillDisappear:animated];
    if (self.hidNavigationBarForFeedHeader) {
        // FeedsObjCViewController.m restores navigation chrome for the story or modal that follows the feed list.
        self.hidNavigationBarForFeedHeader = NO;
        [self.navigationController setNavigationBarHidden:NO animated:animated];
    }
    [self.searchField resignFirstResponder];
}

- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];
    
    [self.searchField resignFirstResponder];
}

- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    
    [coordinator animateAlongsideTransition:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
        UIInterfaceOrientation orientation = self.view.window.windowScene.interfaceOrientation;
        [self layoutForInterfaceOrientation:orientation];
        [self.notifier setNeedsLayout];
    } completion:^(id<UIViewControllerTransitionCoordinatorContext>  _Nonnull context) {
        [self reloadFeedTitlesTable];
    }];
}

- (void)layoutForInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation {
//    CGSize toolbarSize = [self.feedViewToolbar sizeThatFits:self.view.frame.size];
//    if (!self.isPhone) {
//        self.feedViewToolbar.frame = CGRectMake(-10.0f,
//                                                CGRectGetHeight(self.view.frame) - toolbarSize.height,
//                                                toolbarSize.width + 20, toolbarSize.height);
//    } else {
//        self.feedViewToolbar.frame = (CGRect){CGPointMake(0.f, CGRectGetHeight(self.view.frame) - toolbarSize.height), toolbarSize};
//    }
//    self.innerView.frame = (CGRect){CGPointZero, CGSizeMake(CGRectGetWidth(self.view.frame), CGRectGetMinY(self.feedViewToolbar.frame))};
    
//    if (!self.isPhone && !appDelegate.isCompactWidth) {
//        CGRect navFrame = appDelegate.navigationController.view.frame;
//        CGFloat limit = appDelegate.masterContainerViewController.rightBorder.frame.origin.x + 1;
//
//        if (navFrame.size.width > limit) {
//            navFrame.size.width = limit;
//            appDelegate.navigationController.view.frame = navFrame;
//        }
//    }
    
    self.notifier.offset = CGPointMake(0, 0);
    
    [self updateIntelligenceControlForOrientation:interfaceOrientation];
    [self configureFeedToolbarItemsForOrientation:interfaceOrientation];
    [self layoutHeaderCounts:interfaceOrientation];
    [self refreshHeaderCounts];
}

#if TARGET_OS_MACCATALYST
- (void)updateMacIntelligenceControlForWidth:(CGFloat)toolbarWidth {
    NSArray<NSString *> *titles = @[[NBLocalization text:@"All"], [NBLocalization text:@"Unread"],
                                    [NBLocalization text:@"Focus"], [NBLocalization text:@"Saved"]];
    NSInteger selected = self.intelligenceControl.selectedSegmentIndex;
    if (selected < 0 || selected >= titles.count) selected = 1;
    // FeedsObjCViewController.m uses semantically tinted vector icons from IntelligenceFilterCalloutView.swift.
    NSArray<UIImage *> *icons = @[
        [IntelligenceFilterCalloutView toolbarIconForSegment:1 active:(selected == 1) size:14] ?: [UIImage imageNamed:@"unread_yellow_icn.png"],
        [IntelligenceFilterCalloutView toolbarIconForSegment:2 active:(selected == 2) size:14] ?: [Utilities imageNamed:@"indicator-focus" sized:14],
        [IntelligenceFilterCalloutView toolbarIconForSegment:3 active:(selected == 3) size:14] ?: [Utilities imageNamed:@"unread_blue_icn.png" sized:14]
    ];
    UIFont *font = [UIFont systemFontOfSize:13];
    UIColor *textColor = UIColorFromLightSepiaMediumDarkRGB(0x555555, 0x6A5A4A, 0xAAAAAA, 0xAAAAAA);
    CGFloat allTextWidth = ceil([titles[0] sizeWithAttributes:@{NSFontAttributeName: font}].width);
    CGFloat selectedContentWidth = selected == 0 ? 0 : ceil([titles[selected] sizeWithAttributes:@{NSFontAttributeName: font}].width) + 18;
    NSInteger iconOnlyCount = selected == 0 ? 3 : 2;
    // FeedsObjCViewController.m budgets the measured 32pt inner margins, two 36pt buttons and two 12pt group gaps.
    CGFloat availableWidth = MAX(0, toolbarWidth - 128);
    CGFloat contentWidth = allTextWidth + selectedContentWidth + iconOnlyCount * 14;
    // FeedsObjCViewController.m reduces text only after all segment padding is exhausted for a longer translation.
    while (contentWidth > availableWidth && font.pointSize > 5.5) {
        font = [UIFont systemFontOfSize:font.pointSize - 0.5];
        allTextWidth = ceil([titles[0] sizeWithAttributes:@{NSFontAttributeName: font}].width);
        selectedContentWidth = selected == 0 ? 0 : ceil([titles[selected] sizeWithAttributes:@{NSFontAttributeName: font}].width) + 18;
        contentWidth = allTextWidth + selectedContentWidth + iconOnlyCount * 14;
    }
    // FeedsObjCViewController.m gives each segment 12pt on either side when space permits, reducing padding for narrow sidebars.
    CGFloat controlWidth = MIN(availableWidth, contentWidth + 4 * 24);
    CGFloat segmentPadding = MAX(0, (controlWidth - contentWidth) / 4);
    CGFloat allWidth = allTextWidth + segmentPadding;
    CGFloat selectedWidth = selectedContentWidth + segmentPadding;
    CGFloat iconSegmentWidth = 14 + segmentPadding;
    self.intelligenceControlWidthConstraint.constant = controlWidth;
    self.intelligenceControl.apportionsSegmentWidthsByContent = NO;
    for (NSNumber *state in @[@(UIControlStateNormal), @(UIControlStateSelected)]) {
        NSMutableDictionary *attributes = [[self.intelligenceControl titleTextAttributesForState:state.unsignedIntegerValue] mutableCopy] ?: [NSMutableDictionary dictionary];
        attributes[NSFontAttributeName] = font;
        [self.intelligenceControl setTitleTextAttributes:attributes forState:state.unsignedIntegerValue];
    }
    // FeedsObjCViewController.m renders All as text-only artwork to avoid UISegmentedControl's hidden title insets.
    [self.intelligenceControl setTitle:nil forSegmentAtIndex:0];
    BOOL rightToLeft = NBLocalization.isRightToLeft;
    for (NSInteger index = 0; index < titles.count; index++) {
        BOOL active = index == selected;
        CGFloat imageWidth = index == 0 ? allTextWidth : (active ? selectedContentWidth : 14);
        CGFloat iconAndGap = index == 0 ? 0 : 18;
        UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(imageWidth, 18)];
        UIImage *image = [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
            if (index > 0) {
                CGRect iconRect = CGRectMake(active && rightToLeft ? imageWidth - 14 : 0, 2, 14, 14);
                [icons[index - 1] drawInRect:iconRect];
            }
            if (index == 0 || active) {
                NSMutableParagraphStyle *paragraph = [[NSMutableParagraphStyle alloc] init];
                paragraph.lineBreakMode = NSLineBreakByTruncatingTail;
                paragraph.alignment = rightToLeft ? NSTextAlignmentRight : NSTextAlignmentLeft;
                paragraph.baseWritingDirection = rightToLeft ? NSWritingDirectionRightToLeft : NSWritingDirectionLeftToRight;
                CGRect textRect = CGRectMake(rightToLeft ? 0 : iconAndGap, (18 - font.lineHeight) / 2, MAX(0, imageWidth - iconAndGap), font.lineHeight);
                [titles[index] drawInRect:textRect withAttributes:@{NSFontAttributeName:font,
                                                                   NSForegroundColorAttributeName:textColor,
                                                                   NSParagraphStyleAttributeName:paragraph}];
            }
        }];
        image = [image imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];
        image.accessibilityLabel = titles[index];
        [self.intelligenceControl setImage:image forSegmentAtIndex:index];
        [self.intelligenceControl setWidth:index == 0 ? allWidth : (active ? selectedWidth : iconSegmentWidth) forSegmentAtIndex:index];
    }
    [self.intelligenceControl sizeToFit];
}
#endif

- (void)updateIntelligenceControlForOrientation:(UIInterfaceOrientation)orientation {
    if (orientation == UIInterfaceOrientationUnknown) {
        orientation = self.view.window.windowScene.interfaceOrientation;
    }

    CGFloat toolbarWidth = [self resolvedFeedToolbarWidth];
#if TARGET_OS_MACCATALYST
    [self updateMacIntelligenceControlForWidth:toolbarWidth];
    return;
#endif
    BOOL localizedToolbar = NO;
    NSString *allTitle = nil;
    CGFloat firstSegmentWidth = 55;
    CGFloat compactBaseWidth = [self compactIntelligenceBaseWidth:&localizedToolbar
                                                         allTitle:&allTitle
                                                firstSegmentWidth:&firstSegmentWidth];
    // FeedsObjCViewController.m reserves two buttons (add and settings) plus toolbar margins before choosing labels,
    // since the feed list's Style button lives in the top bar.
    BOOL useCompactIcons = localizedToolbar || (toolbarWidth > 0 ? toolbarWidth < 352 :
        (!self.appDelegate.detailViewController.isPhoneOrCompact && !UIInterfaceOrientationIsLandscape(orientation)));
    CGFloat controlWidth = useCompactIcons ? compactBaseWidth : 232;
    if (localizedToolbar && toolbarWidth > 0) {
        // FeedsObjCViewController.m avoids English words baked into the wide filter images.
        controlWidth = MIN(compactBaseWidth, MAX(0, toolbarWidth - 128));
    }
#if !TARGET_OS_MACCATALYST
    if (@available(iOS 27.0, *)) {
        // FeedsObjCViewController.m reserves the measured iOS 27 toolbar geometry so filters
        // remain visible: 16pt inner margins, two 48pt buttons (add and settings), and two 8pt gaps
        // inside the shared group.
        const CGFloat toolbarInnerMargins = 2 * 16;
        const CGFloat toolbarButtonGroups = 2 * 48;
        const CGFloat toolbarItemSpacing = 2 * 8;
        CGFloat availableWidth = MAX(0, toolbarWidth - toolbarInnerMargins - toolbarButtonGroups - toolbarItemSpacing);
        useCompactIcons = localizedToolbar || availableWidth < 230;
        controlWidth = useCompactIcons ? MIN(compactBaseWidth, availableWidth) : 230;
    }
#endif
    [self.intelligenceControl setTitle:allTitle forSegmentAtIndex:0];
    self.intelligenceControlWidthConstraint.constant = controlWidth;

    NSInteger selectedSegment = self.intelligenceControl.selectedSegmentIndex;
    UIImage *unreadImage;
    UIImage *focusImage;
    UIImage *savedImage;
    if (useCompactIcons) {
        // FeedsObjCViewController.m renders semantic tints as original artwork so iOS 26/27 Liquid Glass keeps dots distinct.
        unreadImage = [IntelligenceFilterCalloutView toolbarIconForSegment:1 active:(selectedSegment == 1) size:14] ?: [UIImage imageNamed:@"unread_yellow_icn.png"];
        focusImage = [IntelligenceFilterCalloutView toolbarIconForSegment:2 active:(selectedSegment == 2) size:14] ?: [Utilities imageNamed:@"indicator-focus" sized:14];
        savedImage = [IntelligenceFilterCalloutView toolbarIconForSegment:3 active:(selectedSegment == 3) size:14] ?: [Utilities imageNamed:@"unread_blue_icn.png" sized:14];

        CGFloat segmentScale = controlWidth / (localizedToolbar ? firstSegmentWidth + 120 : 165);
        [self.intelligenceControl setWidth:(localizedToolbar ? firstSegmentWidth : 45) * segmentScale forSegmentAtIndex:0];
        [self.intelligenceControl setWidth:40 * segmentScale forSegmentAtIndex:1];
        [self.intelligenceControl setWidth:40 * segmentScale forSegmentAtIndex:2];
        [self.intelligenceControl setWidth:40 * segmentScale forSegmentAtIndex:3];
    } else {
        unreadImage = [UIImage imageNamed:@"unread_yellow.png"];
        focusImage = [UIImage imageNamed:@"unread_green.png"];
        savedImage = [UIImage imageNamed:@"unread_blue.png"];
        
        [self.intelligenceControl setWidth:40 forSegmentAtIndex:0];
        [self.intelligenceControl setWidth:68 forSegmentAtIndex:1];
        [self.intelligenceControl setWidth:62 forSegmentAtIndex:2];
        [self.intelligenceControl setWidth:60 forSegmentAtIndex:3];
    }

    // FeedsObjCViewController.m labels segment images without depending on UIKit's private subview layout.
    unreadImage.accessibilityLabel = [NBLocalization text:@"Unread"];
    focusImage.accessibilityLabel = [NBLocalization text:@"Focus"];
    savedImage.accessibilityLabel = [NBLocalization text:@"Saved"];
    [self.intelligenceControl setImage:unreadImage forSegmentAtIndex:1];
    [self.intelligenceControl setImage:focusImage forSegmentAtIndex:2];
    [self.intelligenceControl setImage:savedImage forSegmentAtIndex:3];

    [self.intelligenceControl sizeToFit];

#if !defined(NS_BLOCK_ASSERTIONS)
    // FeedsObjCViewController.m records transient geometry for the real swipe-back UI regression.
    if ([NSProcessInfo.processInfo.arguments containsObject:@"-newsblur-toolbar-transition-probe"]) {
        static NSMutableArray *transitionSamples;
        if (self.transitionCoordinator.initiallyInteractive || transitionSamples.count > 0) {
            if (!transitionSamples) transitionSamples = [NSMutableArray array];
            if (transitionSamples.count < 200) {
                [transitionSamples addObject:@{
                    @"toolbar": @(toolbarWidth),
                    @"view": @(CGRectGetWidth(self.view.bounds)),
                    @"unread": @([self.intelligenceControl widthForSegmentAtIndex:1]),
                    @"leftMargin": @(self.view.layoutMargins.left),
                    @"rightMargin": @(self.view.layoutMargins.right),
                    @"leading": @(self.toolbarLeadingConstraint.constant),
                    @"trailing": @(self.toolbarTrailingConstraint.constant),
                    @"interactive": @(self.transitionCoordinator.initiallyInteractive)
                }];
                NSData *data = [NSJSONSerialization dataWithJSONObject:transitionSamples options:0 error:nil];
                self.feedViewToolbar.accessibilityValue = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
            }
        }
    }
#endif
    
//    NSInteger height = 16;
//    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone && UIInterfaceOrientationIsLandscape(orientation)) {
//        height = 8;
//    }
//
//    CGRect intelFrame = self.intelligenceControl.frame;
//    intelFrame.origin.x = (self.feedViewToolbar.frame.size.width / 2) - (intelFrame.size.width / 2) + 20;
//    intelFrame.size.height = self.feedViewToolbar.frame.size.height - height;
//    self.intelligenceControl.frame = intelFrame;
}

- (void)updateIntelligenceControlAppearance {
#if !TARGET_OS_MACCATALYST
    if (@available(iOS 26.0, *)) {
        NSArray<NSNumber *> *barMetrics = @[@(UIBarMetricsDefault), @(UIBarMetricsCompact)];
        for (NSNumber *metric in barMetrics) {
            UIBarMetrics barMetric = metric.integerValue;
            [self.intelligenceControl setBackgroundImage:nil forState:UIControlStateNormal barMetrics:barMetric];
            [self.intelligenceControl setBackgroundImage:nil forState:UIControlStateSelected barMetrics:barMetric];
            [self.intelligenceControl setBackgroundImage:nil forState:UIControlStateHighlighted barMetrics:barMetric];
            [self.intelligenceControl setBackgroundImage:nil forState:UIControlStateDisabled barMetrics:barMetric];
            [self.intelligenceControl setDividerImage:nil forLeftSegmentState:UIControlStateNormal rightSegmentState:UIControlStateNormal barMetrics:barMetric];
            [self.intelligenceControl setDividerImage:nil forLeftSegmentState:UIControlStateSelected rightSegmentState:UIControlStateNormal barMetrics:barMetric];
            [self.intelligenceControl setDividerImage:nil forLeftSegmentState:UIControlStateNormal rightSegmentState:UIControlStateSelected barMetrics:barMetric];
            [self.intelligenceControl setDividerImage:nil forLeftSegmentState:UIControlStateSelected rightSegmentState:UIControlStateSelected barMetrics:barMetric];
        }
        self.intelligenceControl.backgroundColor = nil;
        self.intelligenceControl.selectedSegmentTintColor = nil;
        self.intelligenceControl.tintColor = nil;
        self.intelligenceControl.layer.borderWidth = 0.0;
        self.intelligenceControl.layer.borderColor = nil;
        self.intelligenceControl.layer.cornerRadius = 0.0;
        self.intelligenceControl.clipsToBounds = NO;
        return;
    }
#endif

#if !TARGET_OS_MACCATALYST
    UIColor *unselectedColor = UIColorFromLightSepiaMediumDarkRGB(0xe7e6e7, 0xE8DED0, 0x707070, 0x303030);
    UIColor *selectedColor = UIColorFromLightSepiaMediumDarkRGB(0xffffff, 0xFAF5ED, 0x555555, 0x6f6f75);
    UIImage *unselectedImage = NBImageFromColor(unselectedColor);
    UIImage *selectedImage = NBImageFromColor(selectedColor);

    NSArray<NSNumber *> *barMetrics = @[@(UIBarMetricsDefault), @(UIBarMetricsCompact)];
    for (NSNumber *metric in barMetrics) {
        UIBarMetrics barMetric = metric.integerValue;
        [self.intelligenceControl setBackgroundImage:unselectedImage forState:UIControlStateNormal barMetrics:barMetric];
        [self.intelligenceControl setBackgroundImage:selectedImage forState:UIControlStateSelected barMetrics:barMetric];
        [self.intelligenceControl setBackgroundImage:selectedImage forState:UIControlStateHighlighted barMetrics:barMetric];
        [self.intelligenceControl setBackgroundImage:unselectedImage forState:UIControlStateDisabled barMetrics:barMetric];
    }
#endif
    self.intelligenceControl.layer.borderWidth = 1.0 / UIScreen.mainScreen.scale;
    self.intelligenceControl.layer.borderColor = UIColorFromLightSepiaMediumDarkRGB(0xc0c0c0, 0xC8B8A8, 0x555555, 0x444444).CGColor;
}

// allow keyboard comands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

- (void)buildMenuWithBuilder:(id<UIMenuBuilder>)builder {
    [super buildMenuWithBuilder:builder];
}


#pragma mark -
#pragma mark State Restoration

- (void)encodeRestorableStateWithCoder:(NSCoder *)coder {
    [super encodeRestorableStateWithCoder:coder];
}

- (void)decodeRestorableStateWithCoder:(NSCoder *)coder {
    [super decodeRestorableStateWithCoder:coder];
}

#pragma mark -
#pragma mark Initialization

- (void)leavingApp {
    self.leftAppDate = [NSDate date];
}

- (void)returnToApp {
    NSDate *decayDate = [[NSDate alloc] initWithTimeIntervalSinceNow:(-1 * BACKGROUND_REFRESH_SECONDS)];
    NSLog(@"Left app: %@ - %f", self.leftAppDate, [self.leftAppDate timeIntervalSinceDate:decayDate]);
    // FeedsObjCViewController.m skips the reload when the realtime socket stayed connected the whole time
    // (the Mac app keeps it open while hidden), since RealtimeUpdates.swift already applied every change.
    if ([RealtimeUpdates.shared hasStayedConnectedSince:self.leftAppDate]) return;
    if ([self.leftAppDate timeIntervalSinceDate:decayDate] < 0) {
        [appDelegate reloadFeedsView:YES];
    }
}

- (void)resetForAccountChange {
    [appDelegate resetFeedSubscriptionForAccountChange];
    [TeamFeedList.shared reset];
    [TeamMacMenuBar handleTeamStateChanged];
    [TeamMarkRead removeNotice];
    self.feedListAccountGeneration++;
    self.feedListRequestGeneration++;
    self.loadingFeedList = NO;
    self.networkReturnedDuringFeedListRequest = NO;
    self.feedListFailedWithoutNetwork = NO;
    [[OnboardingFeedLoading shared] reset];
    self.awaitingAuthenticatedFeedList = YES;
    self.navigationItem.rightBarButtonItems = nil;
    [(FeedsViewController *)self cancelPendingFeedListWorkForAccountChange];
    [NSObject cancelPreviousPerformRequestsWithTarget:self];
    [self cancelFaviconPrefetch];
    self.currentRowAtIndexPath = nil;
    self.lastRowAtIndexPath = nil;
    self.userLabel.text = nil;
    self.userLabel.accessibilityLabel = nil;
    self.userLabel.hidden = YES;
    self.neutralCount.text = nil;
    self.neutralCount.accessibilityLabel = nil;
    self.neutralCount.hidden = YES;
    self.positiveCount.text = nil;
    self.positiveCount.accessibilityLabel = nil;
    self.positiveCount.hidden = YES;
    self.yellowIcon.hidden = YES;
    self.greenIcon.hidden = YES;
    self.userAvatarButton.hidden = YES;
    [self.userAvatarButton setImage:nil forState:UIControlStateNormal];

    self.searchFeedIds = nil;
    self.searchField.text = @"";
    self.stillVisibleFeeds = [NSMutableDictionary dictionary];
    self.activeFeedLocations = [NSMutableDictionary dictionary];
    [self.rowHeights removeAllObjects];
    [self resetCardLayoutCache];
    [self.folderTitleViews removeAllObjects];
    [self.imageCache removeAllObjects];
    self.updatedDictFeeds_ = nil;
    self.updatedDictSocialFeeds_ = nil;
    self.isOffline = NO;
    self.inPullToRefresh_ = NO;
}

- (void)retryOfflineFeedList {
    if (appDelegate.loginViewController.viewIfLoaded.window) return;
    if (!appDelegate.activeUsername.length && !self.awaitingAuthenticatedFeedList) return;
    if (self.loadingFeedList) {
        self.networkReturnedDuringFeedListRequest = YES;
    } else if (self.feedListFailedWithoutNetwork) {
        [self fetchFeedList:NO];
    }
}

-(void)fetchFeedList:(BOOL)showLoader {
    NSUInteger accountGeneration = self.feedListAccountGeneration;
    NSUInteger requestGeneration = ++self.feedListRequestGeneration;
    NSInteger profileRequestSerial = [ListenStoryBridge profileRequestStarted];
    NSInteger appearanceRequestSerial = [ReaderAppearance profileRequestStarted];
    self.loadingFeedList = YES;
    self.networkReturnedDuringFeedListRequest = NO;
    NSString *urlFeedList;
    NSLog(@"Fetching feed list");
    [appDelegate cancelOfflineQueue];
    // A feed list load ends in a full count refresh, which covers RealtimeUpdates.swift's catch-up.
    [RealtimeUpdates.shared noteFullCountRefresh];
    
    if (self.inPullToRefresh_) {
        urlFeedList = [NSString stringWithFormat:@"%@/reader/feeds?flat=true&update_counts=true&include_inactive=true",
                       self.appDelegate.url];
    } else {
        urlFeedList = [NSString stringWithFormat:@"%@/reader/feeds?flat=true&update_counts=false&include_inactive=true",
                       self.appDelegate.url];
    }
    
    if (appDelegate.backgroundAppRefreshTask) {
        urlFeedList = [urlFeedList stringByAppendingString:@"&background_ios=true"];
    }
    
    [appDelegate GET:urlFeedList parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
        self.loadingFeedList = NO;
        self.feedListFailedWithoutNetwork = NO;
        self.feedListProfileRequestSerial = profileRequestSerial;
        self.feedListAppearanceRequestSerial = appearanceRequestSerial;
        [self finishLoadingFeedList:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
        self.loadingFeedList = NO;
        self.feedListFailedWithoutNetwork = NBFeedListFailedForConnectivity(error, httpResponse);
        // Reachability.m can report recovery before the old request delivers its transport error.
        if (self.networkReturnedDuringFeedListRequest && self.feedListFailedWithoutNetwork) {
            [self fetchFeedList:NO];
            return;
        }
        [[OnboardingFeedLoading shared] refreshDidFinish];
        [self finishedWithError:error statusCode:httpResponse.statusCode];
    }];

    if (showLoader) {
//        [self.notifier hide];
    }
    [self showRefreshNotifier];
}

- (void)finishedWithError:(NSError *)error statusCode:(NSInteger)statusCode {
    [self finishRefresh];
    if (statusCode != 403) [appDelegate feedSubscriptionsDidFail];
    
    if (statusCode == 403) {
        NSLog(@"Showing login");
        return [appDelegate showLogin];
    } else if (statusCode >= 400) {
        if (statusCode == 429) {
            [self informError:@"Slow down. You're rate-limited."];
        } else if (statusCode == 503) {
            [self informError:@"In maintenance mode"];
        } else {
            [self informError:@"The server barfed!"];
        }
        
        self.isOffline = YES;
        appDelegate.tryFeedStoryId = nil;
        appDelegate.tryFeedStoryTitle = nil;
        appDelegate.inFindingStoryMode = NO;
        appDelegate.findingStoryStartDate = nil;
        
        [self showOfflineNotifier];
        
        return;
    }

    [MBProgressHUD hideHUDForView:self.view animated:YES];
    
    // User clicking on another link before the page loads is OK.
    [self informError:error];
    
    self.isOffline = YES;

    [self showOfflineNotifier];
    [self loadNotificationStory];
    [[NSNotificationCenter defaultCenter] postNotificationName:@"FinishedLoadingFeedsNotification" object:nil];
}

- (void)finishLoadingFeedList:(NSDictionary *)results {
    NSUInteger accountGeneration = self.feedListAccountGeneration;
    NSUInteger requestGeneration = self.feedListRequestGeneration;
    NSString *responseUsername = [results[@"user"] isKindOfClass:[NSString class]] ? results[@"user"] : nil;
    BOOL restoresAuthenticatedLayout = self.awaitingAuthenticatedFeedList;
    self.awaitingAuthenticatedFeedList = NO;
    appDelegate.hasNoSites = NO;
    appDelegate.recentlyReadStories = [NSMutableDictionary dictionary];
    appDelegate.unreadStoryHashes = [NSMutableDictionary dictionary];
    appDelegate.unsavedStoryHashes = [NSMutableDictionary dictionary];
    
    self.isOffline = NO;

    appDelegate.activeUsername = [results objectForKey:@"user"];
    // FeedsObjCViewController.m restores the confirmed account's layout only for its first authenticated response, never an ordinary refresh over a selected article.
    if (restoresAuthenticatedLayout &&
        [appDelegate.detailViewController restoreDuoFullscreenReaderForAccount:responseUsername]) {
        [appDelegate updateSplitBehavior:NO];
    }
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *preview = [userPreferences stringForKey:@"story_list_preview_images_size"];
    NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
    [defaults setObject:[results objectForKey:@"share_ext_token"] forKey:@"share:token"];
    [defaults setObject:self.appDelegate.url forKey:@"share:host"];
    [defaults setObject:appDelegate.activeUsername forKey:@"share:username"];
    NSMutableDictionary *shareTags = [NSMutableDictionary dictionary];
    for (NSString *tagKey in appDelegate.dictSavedStoryTags) {
        NSDictionary *tagInfo = appDelegate.dictSavedStoryTags[tagKey];
        if ([tagInfo[@"is_highlights"] boolValue] || [tagKey isEqualToString:@"saved-highlights"]) continue;
        shareTags[tagKey] = tagInfo;
    }
    [defaults setObject:shareTags forKey:@"share:tags"];
    [defaults setObject:appDelegate.dictFoldersArray forKey:@"share:folders"];
    [defaults setObject:preview forKey:@"widget:preview_images_size"];
    [defaults setObject:[userPreferences objectForKey:@"infrequent_stories_per_month"] forKey:@"widget:infrequent_stories_per_month"];
    [self validateWidgetFeedsForGroupDefaults:defaults usingResults:results];
    // FeedsObjCViewController.m publishes the complete catalog for per-widget folder/site selection, including team_folders.
    id rawTeamFolders = results[@"team_folders"];
    id widgetTeamFolders = ([rawTeamFolders isKindOfClass:[NSDictionary class]] || [rawTeamFolders isKindOfClass:[NSArray class]])
        ? rawTeamFolders : @{};
    NSDictionary *widgetCatalog = @{@"feeds": results[@"feeds"] ?: @{},
                                    @"flat_folders": results[@"flat_folders"] ?: @{},
                                    @"team_folders": widgetTeamFolders,
                                    @"username": appDelegate.activeUsername ?: @"",
                                    @"host": self.appDelegate.url ?: @""};
    NSData *widgetCatalogData = [NSJSONSerialization dataWithJSONObject:widgetCatalog options:0 error:nil];
    if (widgetCatalogData) [defaults setObject:widgetCatalogData forKey:@"widget:source_catalog"];
    [defaults synchronize];
    
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
        [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
            [db executeUpdate:@"DELETE FROM accounts WHERE username = ?", responseUsername];
            [db executeUpdate:@"INSERT INTO accounts"
             "(username, download_date, feeds_json) VALUES "
             "(?, ?, ?)",
             responseUsername,
             [NSDate date],
             [results JSONRepresentation]
             ];
            for (NSDictionary *feed in [results objectForKey:@"social_feeds"]) {
                [db executeUpdate:@"INSERT INTO unread_counts (feed_id, ps, nt, ng) VALUES "
                 "(?, ?, ?, ?)",
                 [feed objectForKey:@"id"],
                 [feed objectForKey:@"ps"],
                 [feed objectForKey:@"nt"],
                 [feed objectForKey:@"ng"]];
            }
            for (NSString *feedId in [results objectForKey:@"feeds"]) {
                NSDictionary *feed = [[results objectForKey:@"feeds"] objectForKey:feedId];
                [db executeUpdate:@"INSERT INTO unread_counts (feed_id, ps, nt, ng) VALUES "
                 "(?, ?, ?, ?)",
                 [feed objectForKey:@"id"],
                 [feed objectForKey:@"ps"],
                 [feed objectForKey:@"nt"],
                 [feed objectForKey:@"ng"]];
            }
        }];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
            [self finishLoadingFeedListWithDict:results finished:YES];
            // FeedsObjCViewController.m syncs the account language only from a network response, never from the
            // offline cache, and only after the feed list is rebuilt for the reload that a language change triggers.
            [NBLocalization syncProfile:results[@"user_profile"]];
            if (requestGeneration == self.feedListRequestGeneration) [[OnboardingFeedLoading shared] refreshDidFinish];
            // FeedsObjCViewController.m offers Reorganize with AI (ReorganizeViewController.swift) when the server says it's due.
            [ReorganizePrompt considerShowingWithResults:results appDelegate:self.appDelegate];
        });
    });

}

- (void)finishLoadingFeedListWithDict:(NSDictionary *)results finished:(BOOL)finished {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    // Doing this here avoids the search bar from appearing on initial load, but doesn't help when only a few rows visible.
//    if (!self.searchFeedIds && self.feedTitlesTable.contentOffset.y == 0) {
//        self.feedTitlesTable.contentOffset = CGPointMake(0, CGRectGetHeight(self.searchField.frame));
//    }
    
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    self.stillVisibleFeeds = [NSMutableDictionary dictionary];

    appDelegate.activeUsername = [results objectForKey:@"user"];
    if (appDelegate.activeUsername) {
        [userPreferences setObject:appDelegate.activeUsername forKey:@"active_username"];
        [userPreferences synchronize];
    }
    
    // Bottom toolbar
//    UIImage *addImage = [UIImage imageNamed:@"nav_icn_add.png"];
//    UIImage *settingsImage = [UIImage imageNamed:@"nav_icn_settings.png"];
//    addBarButton.enabled = YES;
    addBarButton.accessibilityLabel = [NBLocalization text:@"Add site"];
//    settingsBarButton.enabled = YES;
    settingsBarButton.accessibilityLabel = [NBLocalization text:@"Settings"];
//    NBBarButtonItem *addButton = [NBBarButtonItem buttonWithType:UIButtonTypeCustom];
//    [addButton setImage:[[ThemeManager themeManager] themedImage:addImage] forState:UIControlStateNormal];
//    [addButton sizeToFit];
//    [addButton addTarget:self action:@selector(tapAddSite:)
//        forControlEvents:UIControlEventTouchUpInside];
//    addButton.accessibilityLabel = @"Add feed";
//    [addBarButton setCustomView:addButton];

//    NBBarButtonItem *settingsButton = [NBBarButtonItem buttonWithType:UIButtonTypeCustom];
//    settingsButton.onRightSide = YES;
//    [settingsButton setImage:[[ThemeManager themeManager] themedImage:settingsImage] forState:UIControlStateNormal];
//    [settingsButton sizeToFit];
//    [settingsButton addTarget:self action:@selector(showSettingsPopover:)
//             forControlEvents:UIControlEventTouchUpInside];
//    settingsButton.accessibilityLabel = @"Settings";
//    [settingsBarButton setCustomView:settingsButton];
    
    // Activity button moved to sidebar as "Interactions" folder
    // Keeping code commented for reference:
    // UIImage *activityImage = [Utilities templateImageNamed:@"dialog-notifications" sized:32];
    // [self.activityButton removeFromSuperview];
    // self.activityButton = [NBBarButtonItem buttonWithType:UIButtonTypeCustom];
    // self.activityButton.accessibilityLabel = @"Activities";
    // [self.activityButton setImage:activityImage forState:UIControlStateNormal];
    // self.activityButton.tintColor = UIColorFromRGB(0x8F918B);
    // [self.activityButton setImageEdgeInsets:UIEdgeInsetsMake(4, 0, 4, 0)];
    // [self.activityButton addTarget:self
    //                    action:@selector(showInteractionsPopover:)
    //          forControlEvents:UIControlEventTouchUpInside];
    // activitiesButton = [[UIBarButtonItem alloc]
    //                     initWithCustomView:self.activityButton];
    // activitiesButton.width = 32;
    // self.navigationItem.rightBarButtonItem = activitiesButton;
    [self updateSidebarButton];
    
    NSMutableDictionary *sortedFolders = [[NSMutableDictionary alloc] init];
    NSArray *sortedArray;

    // FeedsObjCViewController.m keeps the team keys of this answer, network or cached, and drops them when it has none
    // (TeamFeedList.swift).
    [TeamFeedList.shared updateFromFeedList:results];

    // Set up dictSocialProfile and userActivitiesArray
    appDelegate.dictUnreadCounts = [NSMutableDictionary dictionary];
    appDelegate.dictSocialProfile = [results objectForKey:@"social_profile"];
    appDelegate.dictUserProfile = [results objectForKey:@"user_profile"];
    [self syncStoryClusteringDefaultsFromUserProfile:appDelegate.dictUserProfile];
    // Listen/ListenPreferences.swift adopts the synced Listen and story button preferences.
    if (self.feedListProfileRequestSerial > 0) {
        [ListenStoryBridge syncFromUserProfile:appDelegate.dictUserProfile requestSerial:self.feedListProfileRequestSerial];
        self.feedListProfileRequestSerial = 0;
    } else {
        [ListenStoryBridge syncFromUserProfile:appDelegate.dictUserProfile];
    }
    // ReaderAppearance.swift adopts synced per-feed/folder style and layout overrides from user_profile.view_settings.
    if (self.feedListAppearanceRequestSerial > 0) {
        [ReaderAppearance syncFromUserProfile:appDelegate.dictUserProfile requestSerial:self.feedListAppearanceRequestSerial];
        self.feedListAppearanceRequestSerial = 0;
    } else {
        [ReaderAppearance syncFromUserProfile:appDelegate.dictUserProfile];
    }
    appDelegate.dictSocialServices = [results objectForKey:@"social_services"];
    appDelegate.userActivitiesArray = [results objectForKey:@"activities"];
    
    appDelegate.dashboardArray = [results objectForKey:@"dashboard_rivers"];
    
    [appDelegate updatePremiumTiersFromProfile:appDelegate.dictUserProfile];
    id isStaffValue = [results objectForKey:@"is_staff"];
    if (isStaffValue != nil && ![isStaffValue isKindOfClass:[NSNull class]]) {
        appDelegate.isStaff = [isStaffValue boolValue];
        [[NSUserDefaults standardUserDefaults] setBool:appDelegate.isStaff forKey:@"is_staff"];
    }

    if (!appDelegate.premiumManager) {
        appDelegate.premiumManager = [PremiumManager new];
    }
    
    // Set up dictSocialFeeds
    NSArray *socialFeedsArray = [results objectForKey:@"social_feeds"];
    NSMutableArray *socialFolder = [[NSMutableArray alloc] init];
    NSMutableDictionary *socialDict = [[NSMutableDictionary alloc] init];
    NSMutableDictionary *tempActiveFeeds = [[NSMutableDictionary alloc] init];
    appDelegate.dictActiveFeeds = tempActiveFeeds;
    
    for (int i = 0; i < socialFeedsArray.count; i++) {
        NSString *userKey = [NSString stringWithFormat:@"%@", 
                             [[socialFeedsArray objectAtIndex:i] objectForKey:@"id"]];
        [socialFolder addObject: [[socialFeedsArray objectAtIndex:i] objectForKey:@"id"]];
        [socialDict setObject:[socialFeedsArray objectAtIndex:i] 
                       forKey:userKey];
    }
    
    appDelegate.dictSocialFeeds = socialDict;
    
    // set up dictFolders
    NSMutableDictionary * allFolders = [[NSMutableDictionary alloc] init];
    
    if (![[results objectForKey:@"flat_folders_with_inactive"] isKindOfClass:[NSArray class]]) {
        allFolders = [[results objectForKey:@"flat_folders_with_inactive"] mutableCopy];
    }
    
    [self fixFolderNames:allFolders];
    
    [allFolders setValue:socialFolder forKey:@"river_blurblogs"];
    [allFolders setValue:[[NSMutableArray alloc] init] forKey:@"river_global"];
    [allFolders setValue:@[] forKey:@"trending:well_read"];
    [allFolders setValue:@[] forKey:@"trending:long_reads"];
    [allFolders setValue:@[] forKey:@"trending:good_reads"];
    [allFolders setValue:[TimelessReadsStore sidebarThemeIDs] forKey:@"trending:timeless_reads"];
    
    NSArray *savedStories = [appDelegate updateStarredStoryCounts:results];
    [allFolders setValue:savedStories forKey:@"saved_stories"];

    NSArray *savedSearches = [appDelegate updateSavedSearches:results];
    [allFolders setValue:savedSearches forKey:@"saved_searches"];
    [allFolders setValue:@[] forKey:@"daily_briefing"];

    appDelegate.dictFolders = allFolders;
    appDelegate.briefingEnabled = NBBriefingEnabledFromResults(results);
    
    appDelegate.dictInactiveFeeds = [results[@"inactive_feeds"] mutableCopy];
    
    // set up dictFeeds
    appDelegate.dictFeeds = [[results objectForKey:@"feeds"] mutableCopy];
    [appDelegate.dictFeeds addEntriesFromDictionary:appDelegate.dictInactiveFeeds];
    [appDelegate populateDictUnreadCounts];
    [appDelegate populateDictTextFeeds];

    // Store custom folder and feed icons. FeedsObjCViewController.m keys a nested folder's icon by the name the feed
    // list gives the folder too ("A ▸ B", fixFolderNames), since the server keys it by its flat name ("A - B"), so a
    // nested folder, and every team folder, draws its icon.
    NSDictionary *serverFolderIcons = [results[@"folder_icons"] isKindOfClass:[NSDictionary class]] ? results[@"folder_icons"] : @{};
    NSMutableDictionary *folderIcons = [serverFolderIcons mutableCopy];
    for (NSString *flatName in serverFolderIcons) {
        if (![flatName containsString:@" - "]) continue;
        NSString *tidyName = [[flatName componentsSeparatedByString:@" - "] componentsJoinedByString:@" ▸ "];
        if (!folderIcons[tidyName]) folderIcons[tidyName] = serverFolderIcons[flatName];
    }
    appDelegate.dictFolderIcons = folderIcons;
    appDelegate.dictFeedIcons = [results objectForKey:@"feed_icons"];

    NSString *sortOrder = [userPreferences stringForKey:@"feed_list_sort_order"];
    BOOL sortByMostUsed = [sortOrder isEqualToString:@"usage"];
    
    NSMutableArray *sortDescriptors = [NSMutableArray array];
    
    if (sortByMostUsed) {
        [sortDescriptors addObject:[NSSortDescriptor sortDescriptorWithKey:@"feed_opens" ascending:NO]];
    }
    
    NSSortDescriptor *titleDescriptor = [NSSortDescriptor sortDescriptorWithKey:@"feed_title" ascending:YES comparator:^NSComparisonResult(id  _Nonnull obj1, id  _Nonnull obj2) {
        return [[self sortableString:obj1] localizedStandardCompare:[self sortableString:obj2]];
    }];
    
    [sortDescriptors addObject:titleDescriptor];
    
    // sort all the folders
    appDelegate.dictFoldersArray = [NSMutableArray array];
    for (id f in appDelegate.dictFolders) {
        NSArray *folder = [appDelegate.dictFolders objectForKey:f];
        NSString *folderTitle;
        if ([f isEqualToString:@" "]) {
            folderTitle = @"everything";
        } else {
            folderTitle = f;
        }
        [appDelegate.dictFoldersArray addObject:folderTitle];
        
        NSMutableArray *feeds = [NSMutableArray array];
        
        for (id feedId in folder) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
            NSDictionary *feed = nil;
            
            if ([appDelegate isSavedSearch:feedIdStr] || [appDelegate isSavedFeed:feedIdStr] || [TimelessReadsStore isTimelessThemeFeedID:feedIdStr]) {
                feed = @{@"id" : feedId};
            } else if ([appDelegate isSocialFeed:feedIdStr]) {
                feed = appDelegate.dictSocialFeeds[feedIdStr];
            } else {
                feed = appDelegate.dictFeeds[feedIdStr];
            }
            
            if (feed != nil) {
                [feeds addObject:feed];
            }
        }
        
        NSArray *sortedFeeds = [feeds sortedArrayUsingDescriptors:sortDescriptors];
        
        sortedArray = [sortedFeeds valueForKey:@"id"];
        
        [sortedFolders setValue:sortedArray forKey:folderTitle];
    }
    
    appDelegate.dictFolders = sortedFolders;
    [appDelegate.dictFoldersArray sortUsingSelector:@selector(caseInsensitiveCompare:)];
    appDelegate.dictSubfolders = [NSMutableDictionary dictionary];
    
    // Add feeds from subfolders
    [self addSubfolderFeeds];
    
    // Add all stories etc. to top
    [NewsBlurTopSectionNames enumerateObjectsUsingBlock:^(NSString * _Nonnull sectionName, NSUInteger sectionIndex, BOOL * _Nonnull stop) {
        [appDelegate.dictFoldersArray removeObject:sectionName];
        [appDelegate.dictFoldersArray insertObject:sectionName atIndex:sectionIndex];
    }];

    NSArray<NSString *> *orderedFolders = [DailyBriefingFolderPlacementDecision orderedFoldersFromFolderNames:appDelegate.dictFoldersArray
                                                                                                     isEnabled:appDelegate.briefingEnabled];
    // FeedsObjCViewController.m pins the team's folders above the person's own, right after All Site Stories.
    orderedFolders = [TeamFeedList.shared orderedFolderNames:orderedFolders];
    appDelegate.dictFoldersArray = [orderedFolders mutableCopy];
    
    // Add Widget Site Stories folder to bottom
//    [appDelegate.dictFoldersArray removeObject:@"widget_stories"];
//    NSUserDefaults *groupDefaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
//    NSMutableArray *feeds = [groupDefaults objectForKey:@"widget:feeds_array"];
//    if (feeds.count) {
//        [appDelegate.dictFoldersArray insertObject:@"widget_stories" atIndex:appDelegate.dictFoldersArray.count];
//    }
    
    // Add Read Stories folder to bottom
    [appDelegate.dictFoldersArray removeObject:@"read_stories"];
    [appDelegate.dictFoldersArray addObject:@"read_stories"];

    // Add Global Shared Stories folder to bottom
    [appDelegate.dictFoldersArray removeObject:@"river_global"];
    [appDelegate.dictFoldersArray addObject:@"river_global"];

    // Add trending story folders to bottom
    [appDelegate.dictFoldersArray removeObject:@"trending:well_read"];
    [appDelegate.dictFoldersArray addObject:@"trending:well_read"];
    [appDelegate.dictFoldersArray removeObject:@"trending:long_reads"];
    [appDelegate.dictFoldersArray addObject:@"trending:long_reads"];
    [appDelegate.dictFoldersArray removeObject:@"trending:good_reads"];
    [appDelegate.dictFoldersArray addObject:@"trending:good_reads"];
    [appDelegate.dictFoldersArray removeObject:@"trending:timeless_reads"];
    if (appDelegate.isStaff) {
        [appDelegate.dictFoldersArray addObject:@"trending:timeless_reads"];
    }
    
    // Add All Shared Stories folder to bottom
    [appDelegate.dictFoldersArray removeObject:@"river_blurblogs"];
    if ([[appDelegate.dictSocialFeeds allKeys] count] > 0) {
        [appDelegate.dictFoldersArray addObject:@"river_blurblogs"];
    }
    
    // Add Saved Searches folder to bottom
    [appDelegate.dictFoldersArray removeObject:@"saved_searches"];
    if (appDelegate.savedSearchesCount) {
        [appDelegate.dictFoldersArray addObject:@"saved_searches"];
    }
    
    // Add Saved Stories folder to bottom
    [appDelegate.dictFoldersArray removeObject:@"saved_stories"];
    if (appDelegate.savedStoriesCount) {
        [appDelegate.dictFoldersArray addObject:@"saved_stories"];
    }
    
    // test for empty    
    if ([[appDelegate.dictFeeds allKeys] count] == 0 &&
        [[appDelegate.dictSocialFeeds allKeys] count] == 0) {
        appDelegate.hasNoSites = YES;
    }
    
    [self calculateFeedLocations];
    [self reloadFeedTitlesTable];
    [self refreshHeaderCounts];

    // assign categories for FTUX    
    if (![[results objectForKey:@"categories"] isKindOfClass:[NSNull class]]){
        appDelegate.categories = [[results objectForKey:@"categories"] objectForKey:@"categories"];
        appDelegate.categoryFeeds = [[results objectForKey:@"categories"] objectForKey:@"feeds"];
    }
    
    if (!self.isOffline) {
        // start up the first time user experience
        if ([[results objectForKey:@"social_feeds"] count] == 0 &&
            [[[results objectForKey:@"feeds"] allKeys] count] == 0 &&
            [OnboardingViewController shouldShowForUsername:appDelegate.activeUsername]) {
            [self layoutHeaderCounts:0];
            [self refreshHeaderCounts];
            [appDelegate showFirstTimeUser];
            // FeedsObjCViewController.m also resumes a first subscription after an authenticated empty feed list.
            if (finished) [appDelegate feedSubscriptionsDidLoad];
            return;
        }
        
        [self showSyncingNotifier];
        [self.appDelegate flushQueuedReadStories:YES withCallback:^{
            [self refreshFeedList];
        }];
    }
    
    self.intelligenceControl.hidden = NO;
    
    [self showExplainerOnEmptyFeedlist];
    [self layoutHeaderCounts:0];
    [self refreshHeaderCounts];
    [appDelegate checkForFeedNotifications];

    if (!self.appDelegate.detailViewController.isPhoneOrCompact && finished) {
        [self cacheFeedRowLocations];
    }
    
    if (appDelegate.pendingDailyBriefingStoryHash != nil) {
        [self loadNotificationStory];
    } else if (appDelegate.pendingFolder != nil) {
        if ([appDelegate splitUnreadCountForFolder:appDelegate.pendingFolder].nt > 0) {
            [self loadNotificationStory];
        }
    } else {
        [self loadNotificationStory];
    }
    
    if (!self.isOffline && [appDelegate isTimelessReadsVisible]) {
        [[TimelessReadsStore shared] fetchThemesIfNeededWithAppDelegate:appDelegate force:finished];
    }
    if (finished && !self.isOffline) {
        [appDelegate feedSubscriptionsDidLoad];
        [RealtimeUpdates.shared feedListDidLoad];
    }
    [[NSNotificationCenter defaultCenter] postNotificationName:@"FinishedLoadingFeedsNotification" object:nil];
}

- (NSString *)sortableString:(NSString *)original {
    NSString *string = original.lowercaseString;
    
    string = [self stripPrefix:@"the " fromString:string];
    string = [self stripPrefix:@"a " fromString:string];
    string = [self stripPrefix:@"an " fromString:string];
    
    return string;
}

- (NSString *)stripPrefix:(NSString *)prefix fromString:(NSString *)original {
    if ([original hasPrefix:prefix]) {
        return [original substringFromIndex:prefix.length];
    } else {
        return original;
    }
}

- (void)fixFolderNames:(NSMutableDictionary *)folders {
    for (NSString *folderName in folders.copy) {
        if ([folderName containsString:@" - "]) {
            NSDictionary *folder = folders[folderName];
            NSArray *components = [folderName componentsSeparatedByString:@" - "];
            NSMutableArray *parentComponents = [components mutableCopy];
            [parentComponents removeLastObject];
            NSString *rawParentName = [parentComponents componentsJoinedByString:@" - "];
            NSString *tidyParentName = [parentComponents componentsJoinedByString:@" ▸ "];
            NSString *tidyName = [components componentsJoinedByString:@" ▸ "];
            
            if (folders[rawParentName] != nil || folders[tidyParentName] != nil) {
                folders[folderName] = nil;
                folders[tidyName] = folder;
            }
        }
    }
}

- (void)cacheFeedRowLocations {
    indexPathsForFeedIds = [NSMutableDictionary dictionary];
    dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0ul);

    dispatch_async(queue, ^{
        for (NSString *folderName in self.appDelegate.dictFoldersArray) {
            NSInteger section = [self.appDelegate.dictFoldersArray indexOfObject:folderName];
            NSArray *folder = [self.appDelegate.dictFolders objectForKey:folderName];
            for (NSInteger row=0; row < folder.count; row++) {
                NSIndexPath *indexPath = [NSIndexPath indexPathForRow:row inSection:section];
                [self->indexPathsForFeedIds setObject:indexPath forKey:[folder objectAtIndex:row]];
            }
        }
    });
}

- (void)loadOfflineFeeds:(BOOL)failed {
    if (self.awaitingAuthenticatedFeedList) return;
    NSUInteger accountGeneration = self.feedListAccountGeneration;
    NSUInteger requestGeneration = self.feedListRequestGeneration;
    __block __typeof__(self) _self = self;
    self.isOffline = YES;
    NSLog(@"Loading offline feeds: %d", failed);
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    if (!appDelegate.activeUsername) {
        appDelegate.activeUsername = [userPreferences stringForKey:@"active_username"];
        if (!appDelegate.activeUsername) {
            if (failed) {
                return;
            } else {
                dispatch_async(dispatch_get_main_queue(), ^{
                    if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
                    [self fetchFeedList:YES];
                });
                return;
            }
        }
    }

    [self showRefreshNotifier];
    NSString *accountUsername = [appDelegate.activeUsername copy];

    // FeedsObjCViewController.m issues the network request after publishing its cache. Let that load finish first.
    if (appDelegate.database) self.loadingFeedList = YES;
    [appDelegate.database inDatabase:^(FMDatabase *db) {
        if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
        NSDictionary *results;

        
        FMResultSet *cursor = [db executeQuery:@"SELECT * FROM accounts WHERE username = ? LIMIT 1",
                               accountUsername];
        
        while ([cursor next]) {
            NSDictionary *feedsCache = [cursor resultDictionary];
            results = [NSJSONSerialization
                       JSONObjectWithData:[[feedsCache objectForKey:@"feeds_json"]
                                           dataUsingEncoding:NSUTF8StringEncoding]
                       options:0 error:nil];
            break;
        }
        
        [cursor close];
        
        dispatch_async(dispatch_get_main_queue(), ^{
            if (accountGeneration != self.feedListAccountGeneration || requestGeneration != self.feedListRequestGeneration) return;
            [_self finishLoadingFeedListWithDict:results finished:failed];
            [_self fetchFeedList:NO];
        });
    }];
}

- (void)clearDashboard {
    @throw [NSException exceptionWithName:@"Missing clearDashboard implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)loadDashboard {
    @throw [NSException exceptionWithName:@"Missing loadDashboard implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)loadNotificationStory {
    @throw [NSException exceptionWithName:@"Missing loadNotificationStory implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)addSubfolderFeeds {
    @throw [NSException exceptionWithName:@"Missing addSubfolderFeeds implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (NSString *)parentTitleForFolderTitle:(NSString *)folderTitle {
    @throw [NSException exceptionWithName:@"Missing parentTitleForFolderTitle: implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (NSArray<NSString *> *)parentTitlesForFolderTitle:(NSString *)folderTitle {
    @throw [NSException exceptionWithName:@"Missing parentsTitlesForFolderTitle: implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (NSString *)folderTitleForFullFolderPath:(NSString *)fullFolderPath {
    @throw [NSException exceptionWithName:@"Missing folderTitleForFullFolderPath: implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (NSString *)fullFolderPathForFolderTitle:(NSString *)folderTitle {
    @throw [NSException exceptionWithName:@"Missing fullFolderPathForFolderTitle: implementation" reason:@"This is implemented in the Swift subclass, so should never reach here." userInfo:nil];
}

- (void)showUserProfile {
    appDelegate.activeUserProfileId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
    appDelegate.activeUserProfileName = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"username"]];
//    appDelegate.activeUserProfileName = @"You";
#if TARGET_OS_MACCATALYST
        [appDelegate showUserProfileModal:self.userAvatarButton];
#else
        [appDelegate showUserProfileModal:[self usesVerticalFeedToolbar] ? self.userAvatarButton : self.navigationItem.titleView];
#endif
}

- (IBAction)tapAddSite:(id)sender {
    [self.appDelegate showFeedsListAnimated:NO];
    [self.appDelegate openAddSiteWithFeedAddress:@""];
}

- (IBAction)showSettingsPopover:(id)sender {
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:YES completion:nil];
        return;
    }
    
    MenuViewController *viewController = [MenuViewController new];
    
    if (!self.isMac) {
        [viewController addFeedListTitle:[NBLocalization text:@"Preferences"] iconName:@"feed-menu-preferences" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showPreferences];
        }];
    }
    
    [viewController startNewSection];

    [viewController addFeedListTitle:[NBLocalization text:@"Import or upload sites"] iconName:@"dialog-import" selectionShouldDismiss:YES handler:^{
        [self.appDelegate showFirstTimeUser];
    }];

    [viewController addFeedListTitle:[NBLocalization text:@"Mute Sites"] iconName:@"feed-menu-mute" selectionShouldDismiss:YES handler:^{
        [self.appDelegate showMuteSites];
    }];
    
    [viewController addFeedListTitle:[NBLocalization text:@"Organize Sites"] iconName:@"feed-menu-organize" selectionShouldDismiss:YES handler:^{
        [self.appDelegate showOrganizeSites];
    }];
    
    [viewController addFeedListTitle:[NBLocalization text:@"Notifications"] iconName:@"feed-menu-notifications" selectionShouldDismiss:YES handler:^{
        [self.appDelegate openNotificationsWithFeed:nil];
    }];

    [viewController startNewSection];

    [viewController addFeedListTitle:[NBLocalization text:@"Interactions"] iconName:@"feed-menu-interactions" selectionShouldDismiss:YES handler:^{
        [self showInteractionsPopover:nil];
    }];

    [viewController addFeedListTitle:[NBLocalization text:@"Find Friends"] iconName:@"feed-menu-friends" selectionShouldDismiss:YES handler:^{
        [self.appDelegate showFindFriends];
    }];
    
    [viewController startNewSection];

    // FeedsObjCViewController.m lists Team on a team, or "Have an invite link?" on none (TeamDialogView.swift).
    [TeamDialogPresenter addSettingsMenuItemsTo:viewController];

    if (appDelegate.isPremium && appDelegate.isPremiumArchiveExtra) {
        [viewController addFeedListTitle:[NBLocalization text:@"Premium Archive Extra"] iconName:@"feed-menu-subscription" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showPremiumDialog];
        }];
    } else if (appDelegate.isPremium && appDelegate.isPremiumArchive) {
        [viewController addFeedListTitle:[NBLocalization text:@"Premium Archive"] iconName:@"feed-menu-subscription" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showPremiumDialog];
        }];
    } else if (appDelegate.isPremium) {
        [viewController addFeedListTitle:[NBLocalization text:@"Upgrade to Archive"] iconName:@"feed-menu-subscription" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showPremiumDialog];
        }];
    } else {
        [viewController addFeedListTitle:[NBLocalization text:@"Upgrade to Premium"] iconName:@"feed-menu-subscription" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showPremiumDialog];
        }];
    }

    // FeedsObjCViewController.m lists the month's AI credits (AICreditsView.swift) beside the subscription for plans
    // that include them and for readers with usage billing.
    if ([AICreditsViewController showsMenuItemWithUserProfile:self.appDelegate.dictUserProfile]) {
        [viewController addFeedListTitle:[NBLocalization text:@"Usage credits"] iconName:@"icons8-prompt-100" selectionShouldDismiss:YES handler:^{
            [self.appDelegate showAICreditsDialogStartingSetup:NO];
        }];
    }

    // FeedsObjCViewController.m lists what relevance has learned for an account with relevance (RelevanceLearnedView.swift).
    if (RelevanceLearnedPresenter.offered) {
        [viewController addTitle:[NBLocalization text:@"What relevance has learned"]
                       iconImage:[[UIImage systemImageNamed:@"lightbulb"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate]
                     destructive:NO selectionShouldDismiss:YES handler:^{
            [RelevanceLearnedPresenter showFromMenu];
        }];
    }

    [viewController addFeedListTitle:[NBLocalization text:@"Support Forum"] iconName:@"feed-menu-feedback" selectionShouldDismiss:YES handler:^{
        NSURL *url = [NSURL URLWithString:@"https://forum.newsblur.com"];
        [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
    }];
    
    [viewController startNewSection];

    [viewController addFeedListTitle:[NBLocalization text:@"Logout"] iconName:@"feed-menu-logout" selectionShouldDismiss:YES handler:^{
        [self.appDelegate confirmLogout];
    }];
    
    if ([appDelegate.activeUsername isEqualToString:@"samuel"] || [appDelegate.activeUsername isEqualToString:@"Dejal"]) {
        [viewController addFeedListTitle:[NBLocalization text:@"Login as…"] iconName:@"feed-menu-login-as" selectionShouldDismiss:YES handler:^{
            [self showLoginAsDialog];
        }];
    }
    
    [viewController startNewSection];

    if ([[UIDevice currentDevice] userInterfaceIdiom] != UIUserInterfaceIdiomPhone) {
        [appDelegate addSplitControlToMenuController:viewController];
    }
    
    // FeedsObjCViewController.m: size, spacing and every other look of the feed list are on the Style screen
    // (ReaderAppearanceView.swift). The row names the preset in use.
    NSString *styleTitle = [NSString stringWithFormat:@"%@ · %@", [NBLocalization text:@"Style"],
                            [ReaderAppearance currentPresetTitleForArea:ReaderAppearanceAreaFeeds]];
    [viewController addFeedListTitle:styleTitle systemIconName:@"slider.horizontal.3" selectionShouldDismiss:YES handler:^{
        [ReaderAppearancePresenter presentArea:ReaderAppearanceAreaFeeds fromViewController:self
                                    sourceView:self.isPhone ? nil : self.feedViewToolbar barButtonItem:nil];
    }];

    [viewController addThemeSegmentedControl];
    
    UINavigationController *navController = self.navigationController;
    
#if !TARGET_OS_MACCATALYST
    if ([self usesVerticalFeedToolbar]) {
        // FeedsObjCViewController.m anchors Duo settings to the visible side control after folding.
        [viewController showFromNavigationController:navController
                                       barButtonItem:self.verticalSettingsItem ?: self.verticalFeedToolbarItems.lastObject
                            permittedArrowDirections:UIPopoverArrowDirectionAny];
        return;
    }
    if (@available(iOS 17.0, *)) {
        [self.feedViewToolbar layoutIfNeeded];
        CGRect settingsFrame = [self.settingsBarButton frameInView:self.view];
        CGRect toolbarFrame = [self.feedViewToolbar convertRect:self.feedViewToolbar.bounds toView:self.view];
        // FeedsObjCViewController.m: a view anchor keeps UIKit from morphing the shared glass toolbar into the menu.
        CGRect sourceRect = CGRectMake(CGRectGetMinX(settingsFrame), CGRectGetMinY(toolbarFrame) - 9.0,
                                       CGRectGetWidth(settingsFrame), 1.0);
        [viewController showFromNavigationController:navController barButtonItem:nil
                                          sourceView:self.view sourceRect:sourceRect
                            permittedArrowDirections:UIPopoverArrowDirectionDown];
        return;
    }
#endif
    [viewController showFromNavigationController:navController barButtonItem:self.settingsBarButton permittedArrowDirections:UIPopoverArrowDirectionDown];
}

// FeedsObjCViewController.m: the top bar's Style button opens the Style screen (ReaderAppearanceView.swift) on the
// feed list: a sheet on iPhone, a popover pointing at the top button on iPad and Mac.
- (IBAction)showFeedListStyle:(id)sender {
    if (sender == self.verticalStyleItem && self.verticalStyleItem) {
        [ReaderStyleButton openArea:ReaderAppearanceAreaFeeds fromViewController:self
                         sourceView:nil sourceRect:CGRectNull barButtonItem:self.verticalStyleItem];
        return;
    }
    if (self.headerStyleButton.window) {
        // FeedsObjCViewController.m converts the header button's rect into self.view so theme changes that
        // rebuild userInfoView keep the open Style popover anchored cleanly.
        CGRect sourceRect = [self.headerStyleButton convertRect:self.headerStyleButton.bounds toView:self.view];
        [ReaderStyleButton openArea:ReaderAppearanceAreaFeeds fromViewController:self
                         sourceView:self.view sourceRect:sourceRect barButtonItem:nil];
        return;
    }
    UIView *sourceView = self.styleBarButton.customView.window ? self.styleBarButton.customView : self.view;
    [ReaderStyleButton openArea:ReaderAppearanceAreaFeeds fromViewController:self
                     sourceView:sourceView sourceRect:CGRectNull barButtonItem:nil];
}

- (void)showLoginAsDialog {
    UIAlertController *alertController = [UIAlertController alertControllerWithTitle:[NBLocalization text:@"Login as..."] message:nil preferredStyle:UIAlertControllerStyleAlert];
    [alertController addTextFieldWithConfigurationHandler:nil];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Login"] style:UIAlertActionStyleDefault handler:^(UIAlertAction * action) {
        [alertController dismissViewControllerAnimated:YES completion:nil];
        NSString *username = alertController.textFields[0].text;
        NSString *urlString = [NSString stringWithFormat:@"%@/reader/login_as?user=%@",
                               self.appDelegate.url, username];
        
        [self.appDelegate GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
            NSLog(@"Login as %@ successful", username);
            [MBProgressHUD hideHUDForView:self.appDelegate.feedsViewController.view animated:YES];
            [ReaderToastCardView hideInView:self.appDelegate.feedsViewController.view animated:YES];
            [self.appDelegate reloadFeedsView:YES];
        } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
            NSLog(@"Login as %@ gave error, but probably worked: %@", username, error);
            [MBProgressHUD hideHUDForView:self.appDelegate.feedsViewController.view animated:YES];
            [ReaderToastCardView hideInView:self.appDelegate.feedsViewController.view animated:YES];
            [self.appDelegate reloadFeedsView:YES];
        }];
        
        [MBProgressHUD hideHUDForView:self.view animated:YES];
        [ReaderToastCardView showInView:self.appDelegate.feedsViewController.view
                                  title:[NSString stringWithFormat:[NBLocalization text:@"Login: %@"], username]
                               subtitle:nil
                                  style:ReaderToastStyleLoading
                            accentColor:nil
                          cancelHandler:nil
                     showsDismissButton:NO
                       autoDismissAfter:0
                           bottomOffset:74.0];
    }]];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"]
                                                        style:UIAlertActionStyleCancel handler:nil]];
    [appDelegate.feedsViewController presentViewController:alertController animated:YES completion:nil];
}

- (IBAction)showInteractionsPopover:(id)sender {
    if (self.presentedViewController) {
        [self.presentedViewController dismissViewControllerAnimated:YES completion:nil];
        return;
    }

    if (!self.appDelegate.isPhone) {
        CGSize size = CGSizeMake(self.view.frame.size.width - 36,
                                 self.view.frame.size.height - 60);

        // Use settings button as the popover anchor since activities button was removed from nav bar
        [self.appDelegate showPopoverWithViewController:self.appDelegate.activitiesViewController contentSize:size barButtonItem:self.settingsBarButton];
    } else {
        UINavigationController *navController = [[UINavigationController alloc] initWithRootViewController:self.appDelegate.activitiesViewController];
        navController.navigationBarHidden = YES;
        navController.modalPresentationStyle = UIModalPresentationPageSheet;
        if (navController.sheetPresentationController) {
            [WindowLightSheetHelper configureLargeSheet:navController.sheetPresentationController];
        }
        [self.appDelegate.feedsNavigationController presentViewController:navController animated:YES completion:nil];
    }

    [appDelegate.activitiesViewController refreshInteractions];
    [appDelegate.activitiesViewController refreshActivity];
}

- (void)handleLongPress:(UILongPressGestureRecognizer *)gestureRecognizer {
    CGPoint p = [gestureRecognizer locationInView:self.feedTitlesTable];
    NSIndexPath *indexPath = [self.feedTitlesTable indexPathForRowAtPoint:p];
    
    if (gestureRecognizer.state != UIGestureRecognizerStateBegan) return;
    if (indexPath == nil) return;

    FeedTableCell *cell = (FeedTableCell *)[self.feedTitlesTable cellForRowAtIndexPath:indexPath];
    if (!cell.highlighted) return;

    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSString *longPressTitle = [preferences stringForKey:@"long_press_feed_title"];
    
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
    id feedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:indexPath.row];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
//    BOOL isSocial = [appDelegate isSocialFeed:feedIdStr];
    BOOL isSaved = [appDelegate isSavedFeed:feedIdStr] || self.appDelegate.isSavedStoriesIntelligenceMode;
    
    if (isSaved) return;
    
    [self performSelector:@selector(highlightCell:) withObject:cell afterDelay:0.0];

    if ([longPressTitle isEqualToString:@"mark_read_choose_days"]) {
//        NSDictionary *feed = isSocial ?
//                            [appDelegate.dictSocialFeeds objectForKey:feedIdStr] :
//                            [appDelegate.dictFeeds objectForKey:feedIdStr];
        
        [self.appDelegate showMarkReadMenuWithFeedIds:@[feedIdStr] collectionTitle:@"site" sourceView:self.feedTitlesTable sourceRect:cell.frame completionHandler:^(BOOL marked){
            for (FeedTableCell *cell in [self.feedTitlesTable visibleCells]) {
                if (cell.highlighted) {
                    [self performSelector:@selector(unhighlightCell:) withObject:cell afterDelay:0.0];
                    break;
                }
            }
        }];
        
    } else if ([longPressTitle isEqualToString:@"mark_read_immediate"]) {
        [self markFeedRead:feedId cutoffDays:0];
        
        if ([preferences boolForKey:@"show_feeds_after_being_read"]) {
            [self.stillVisibleFeeds setObject:indexPath forKey:feedIdStr];
        }
        [self.feedTitlesTable beginUpdates];
        [self.feedTitlesTable reloadRowsAtIndexPaths:@[indexPath]
                                    withRowAnimation:UITableViewRowAnimationFade];
        [self.feedTitlesTable endUpdates];
    }
    
}

- (void)highlightCell:(FeedTableCell *)cell {
    [cell setHighlighted:YES];
}
- (void)unhighlightCell:(FeedTableCell *)cell {
    [cell setHighlighted:NO];
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSLog(@"unhighlight cell");
    if (![preferences boolForKey:@"show_feeds_after_being_read"]) {
        NSIndexPath *indexPath = [self.feedTitlesTable indexPathForCell:cell];
        [self.feedTitlesTable beginUpdates];
        [self.feedTitlesTable reloadRowsAtIndexPaths:@[indexPath]
                                    withRowAnimation:UITableViewRowAnimationFade];
        [self.feedTitlesTable endUpdates];
    }
}

#pragma mark -
#pragma mark Preferences

- (void)resizePreviewSize {
    [self reloadFeedTitlesTable];
    
    [appDelegate.feedDetailViewController reloadWithSizing];
}

- (void)resizeFontSize {
    appDelegate.fontDescriptorTitleSize = nil;
    [self reloadFeedTitlesTable];
    
    appDelegate.feedDetailViewController.invalidateFontCache = YES;
    [appDelegate.feedDetailViewController reloadWithSizing];
}

- (void)systemAppearanceDidChange:(BOOL)isDark {
    [super systemAppearanceDidChange:isDark];
    
#if TARGET_OS_MACCATALYST
    self.view.backgroundColor = UIColor.clearColor;
    self.view.opaque = NO;
    self.navigationController.view.backgroundColor = UIColor.clearColor;
#endif
}

- (void)updateTheme {
    [super updateTheme];
   
    [self.appDelegate hidePopoverAnimated:YES];
    
    UIColor *tintColor = [UINavigationBar appearance].tintColor;
    if (!tintColor) {
        tintColor = UIColorFromLightSepiaMediumDarkRGB(0x0, 0x0, 0x9a8f73, 0x9a8f73);
    }
    UINavigationBarAppearance *appearance = [[UINavigationBarAppearance alloc] initWithIdiom:[[UIDevice currentDevice] userInterfaceIdiom]];
    appearance.backgroundColor = [UINavigationBar appearance].barTintColor;
    appearance.titleTextAttributes = [UINavigationBar appearance].titleTextAttributes;
#if TARGET_OS_MACCATALYST
    // FeedsObjCViewController.m shares the native window material with SceneDelegate.swift's toolbar.
    [appearance configureWithTransparentBackground];
    self.navigationController.navigationBar.backgroundColor = UIColor.clearColor;
    self.navigationController.navigationBar.translucent = YES;
#endif
    if (@available(iOS 13.0, *)) {
        UIBarButtonItemAppearance *buttonAppearance = [[UIBarButtonItemAppearance alloc] init];
        NSDictionary *textAttributes = @{NSForegroundColorAttributeName: tintColor};
        [buttonAppearance.normal setTitleTextAttributes:textAttributes];
        [buttonAppearance.highlighted setTitleTextAttributes:textAttributes];
        [buttonAppearance.disabled setTitleTextAttributes:textAttributes];
        appearance.buttonAppearance = buttonAppearance;
        appearance.backButtonAppearance = buttonAppearance;
        appearance.doneButtonAppearance = buttonAppearance;
    }
    
    self.navigationController.navigationBar.scrollEdgeAppearance = appearance;
    self.navigationController.navigationBar.standardAppearance = appearance;
    self.navigationController.navigationBar.compactAppearance = appearance;
    self.navigationController.navigationBar.tintColor = tintColor;
    self.navigationController.navigationBar.barTintColor = [UINavigationBar appearance].barTintColor;
    self.navigationController.navigationBar.barStyle = ThemeManager.shared.isDarkTheme ? UIBarStyleBlack : UIBarStyleDefault;
    self.navigationController.toolbar.tintColor = [UIToolbar appearance].tintColor;
    self.navigationController.toolbar.barTintColor = [UIToolbar appearance].barTintColor;
    if (@available(iOS 15.0, *)) {
        self.feedViewToolbar.translucent = YES;
        UIToolbarAppearance *toolbarAppearance = [[UIToolbarAppearance alloc] init];
        [toolbarAppearance configureWithTransparentBackground];

        UIBlurEffectStyle blurStyle = UIBlurEffectStyleSystemChromeMaterial;
        if (ThemeManager.shared.isDarkTheme) {
            blurStyle = UIBlurEffectStyleSystemChromeMaterialDark;
        }

        toolbarAppearance.backgroundEffect = [UIBlurEffect effectWithStyle:blurStyle];

        UIColor *toolbarColor = UIColorFromLightSepiaMediumDarkRGB(0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222);
        CGFloat backgroundAlpha = ThemeManager.shared.isDarkTheme ? 0.85 : 0.75;
        toolbarAppearance.backgroundColor = [toolbarColor colorWithAlphaComponent:backgroundAlpha];

        self.feedViewToolbar.standardAppearance = toolbarAppearance;
        self.feedViewToolbar.scrollEdgeAppearance = toolbarAppearance;
        self.feedViewToolbar.compactAppearance = toolbarAppearance;
        self.feedViewToolbar.tintColor = tintColor;
    } else {
        self.feedViewToolbar.tintColor = tintColor;
        self.feedViewToolbar.barTintColor = [UINavigationBar appearance].barTintColor;
    }
    UIColor *toolbarButtonTint = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);
    self.addBarButton.tintColor = toolbarButtonTint;
    self.settingsBarButton.tintColor = toolbarButtonTint;
    self.styleBarButton.tintColor = toolbarButtonTint;
    self.styleBarButton.customView.tintColor = toolbarButtonTint;
    self.headerStyleButton.tintColor = toolbarButtonTint;
    [self updateVerticalFeedToolbarSelection];
    if (self.sidebarBarButton) {
        self.sidebarBarButton.tintColor = tintColor;
    }
#if TARGET_OS_MACCATALYST
    self.view.backgroundColor = UIColor.clearColor;
    self.view.opaque = NO;
    self.navigationController.view.backgroundColor = UIColor.clearColor;
#else
    self.refreshControl.tintColor = UIColorFromLightDarkRGB(0x0, 0xffffff);
    self.refreshControl.backgroundColor = UIColorFromRGB(0xE3E6E0);
    self.view.backgroundColor = UIColorFromRGB(0xf4f4f4);
#endif
    
    [[ThemeManager themeManager] updateSegmentedControl:self.intelligenceControl];
    [self updateIntelligenceControlAppearance];
    [self updateIntelligenceControlForOrientation:UIInterfaceOrientationUnknown];
    
#if TARGET_OS_MACCATALYST
    UIImage *addImage = [self macFeedToolbarImageNamed:@"nav_icn_add.png"];
#else
    UIImage *addImage = [[UIImage imageNamed:@"nav_icn_add.png"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
#endif
    if ([self.addBarButton.customView isKindOfClass:[UIButton class]]) {
        UIButton *addButton = (UIButton *)self.addBarButton.customView;
        [addButton setImage:addImage forState:UIControlStateNormal];
        addButton.tintColor = toolbarButtonTint;
    } else {
        self.addBarButton.image = addImage;
    }
    
#if TARGET_OS_MACCATALYST
    UIImage *settingsImage = [self macFeedToolbarImageNamed:@"nav_icn_settings.png"];
#else
    UIImage *settingsImage = [[UIImage imageNamed:@"nav_icn_settings.png"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
#endif
    if ([self.settingsBarButton.customView isKindOfClass:[UIButton class]]) {
        UIButton *settingsButton = (UIButton *)self.settingsBarButton.customView;
        [settingsButton setImage:settingsImage forState:UIControlStateNormal];
        settingsButton.tintColor = toolbarButtonTint;
    } else {
        self.settingsBarButton.image = settingsImage;
    }
    
    [self layoutHeaderCounts:0];
    [self refreshHeaderCounts];
    
    // Update search field colors for theme
    self.feedTitlesTable.tableHeaderView.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xf4f4f4, 0xF3E2CB, 0x333333, 0x222222);
#if TARGET_OS_MACCATALYST
    self.feedTitlesTable.tableHeaderView.backgroundColor = UIColor.clearColor;
#endif
    self.feedSearchContainerView.backgroundColor = self.feedTitlesTable.tableHeaderView.backgroundColor;
    self.searchField.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x444444, 0x333333);
    self.searchField.textColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    self.searchField.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x333333, 0x333333, 0xd0d0d0, 0xd0d0d0);
    // Update search icon color
    // FeedsObjCViewController.m holds the icon as rightView in a right-to-left field (configureSearchFieldForLanguage).
    UIImageView *searchIcon = [(self.searchField.leftView ?: self.searchField.rightView) viewWithTag:101];
    searchIcon.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0x8F918B, 0x8F918B);

    if ([ThemeManager themeManager].isDarkTheme) {
        self.feedTitlesTable.indicatorStyle = UIScrollViewIndicatorStyleWhite;
        self.searchField.keyboardAppearance = UIKeyboardAppearanceDark;
    } else {
        self.feedTitlesTable.indicatorStyle = UIScrollViewIndicatorStyleBlack;
        self.searchField.keyboardAppearance = UIKeyboardAppearanceDefault;
    }
    
#if TARGET_OS_MACCATALYST
    self.feedTitlesTable.backgroundColor = UIColor.clearColor;
    self.feedTitlesTable.opaque = NO;
#else
    self.feedTitlesTable.backgroundColor = UIColorFromRGB(0xf4f4f4);
#endif
    
    [self reloadFeedTitlesTable];
    
    [self resetupGestures];
}

- (void)updateThemeBrightness {
    if ([[ThemeManager themeManager] autoChangeTheme]) {
        [[ThemeManager themeManager] updateTheme];
    }
}

- (void)updateThemeStyle {
    [[ThemeManager themeManager] updateTheme];
}

- (void)settingsUpdateSpecifierDictionary:(NSMutableDictionary *)dictionary {
    NSMutableArray *titles = dictionary[@"Titles"];
    NSMutableArray *values = dictionary[@"Values"];
    
    [titles removeAllObjects];
    [values removeAllObjects];
    
    [titles addObject:[NBLocalization text:@"Show feed list"]];
    [titles addObject:[NBLocalization text:@"Open All Site Stories"]];
    
    [values addObject:@"feeds"];
    [values addObject:@"everything"];
    
    for (NSString *folder in self.appDelegate.dictFoldersArray) {
        if ([folder hasPrefix:@"river_"] ||
            [folder isEqualToString:@"dashboard"] ||
            [folder isEqualToString:@"discover_sites"] ||
            [folder isEqualToString:@"everything"] ||
            [folder isEqualToString:@"infrequent"] ||
            [folder isEqualToString:@"widget"] ||
            [folder isEqualToString:@"read_stories"] ||
            [folder hasPrefix:@"saved_"]) {
            continue;
        }
        
        [titles addObject:[NSString stringWithFormat:[NBLocalization text:@"Open %@"], folder]];
        [values addObject:folder];
    }
}

// FeedsObjCViewController.m translates the search placeholder again after an account language sync and keeps the
// magnifying glass on the leading edge (NBLocalization.swift).
- (void)configureSearchFieldForLanguage {
    self.searchField.placeholder = [NBLocalization text:@"Search feeds"];
    [self.searchField nb_placeLeadingAccessoryForLanguage];
}

- (void)languageDidChange:(NSNotification *)notification {
    // FeedsObjCViewController.m refreshes already visible controls after an account language changes.
    // The cached vertical toolbar items carry their titles, so they are rebuilt.
    [self configureSearchFieldForLanguage];
    self.appDelegate.feedDetailViewController.searchField.placeholder = [NBLocalization text:@"Search stories"];
    [self.appDelegate.feedDetailViewController.searchField nb_placeLeadingAccessoryForLanguage];
    [self layoutHeaderCounts:UIInterfaceOrientationUnknown];
    self.verticalFeedToolbarItems = nil;
    self.verticalIntelligenceItems = nil;
    [self updateIntelligenceControlForOrientation:UIInterfaceOrientationUnknown];
    [self configureFeedToolbarItemsForOrientation:self.view.window.windowScene.interfaceOrientation];
    [self reloadFeedTitlesTable];
    [self.appDelegate.feedDetailViewController reload];
    [self.appDelegate.storyPagesViewController updateStoriesDirection];
}

- (void)settingDidChange:(NSNotification*)notification {
    NSString *identifier = notification.object;
    
    if (![identifier isKindOfClass:[NSString class]]) {
        identifier = notification.userInfo.allKeys.firstObject;
    }

    // MenuViewController.m also changes this preference directly, producing a defaults notification without a key.
    if (!identifier || [identifier isEqual:@"infrequent_stories_per_month"]) {
        NSNumber *limit = [[NSUserDefaults standardUserDefaults] objectForKey:@"infrequent_stories_per_month"];
        NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
        if (limit && ![limit isEqual:[defaults objectForKey:@"widget:infrequent_stories_per_month"]]) {
            [defaults setObject:limit forKey:@"widget:infrequent_stories_per_month"];
            [self.appDelegate.storyPagesViewController reloadWidget];
        }
    }
    
    // Listen/ListenPreferences.swift sends Listen and story button preferences to the server.
    if ([ListenStoryBridge preferenceDidChange:identifier]) return;

    if ([identifier isEqualToString:@"split_behavior"]) {
        [self.appDelegate updateSplitBehavior:YES];
    } else if ([identifier isEqualToString:@"dashboard_layout"]) {
        // FeedsObjCViewController.m applies the localized Preferences choice through the existing menu action.
        NSString *layout = [[NSUserDefaults standardUserDefaults] stringForKey:identifier];
        [self chooseDashboard:[UICommand commandWithTitle:@"" image:nil action:@selector(chooseDashboard:) propertyList:layout]];
    } else if ([identifier isEqualToString:@"feed_list_sort_order"]) {
        [self.appDelegate reloadFeedsView:YES];
    } else if ([identifier isEqual:@"feed_list_font_size"]) {
        [self resizeFontSize];
    } else if ([identifier isEqual:@"theme_auto_brightness"]) {
        [self updateThemeBrightness];
    } else if ([identifier isEqual:@"theme_style"]) {
        [self updateThemeStyle];
    } else if ([identifier isEqual:@"theme_light"] || [identifier isEqual:@"theme_dark"]) {
        [self updateThemeStyle];
    } else if ([identifier isEqual:@"theme_auto_toggle"]) {
        [self updateThemeStyle];
    } else if ([identifier isEqual:self.appDelegate.storiesCollection.storyTitlesPositionKey]) {
        [self.appDelegate.detailViewController updateLayoutWithReload:YES fetchFeeds:YES];
    } else if ([identifier isEqual:@"story_titles_style"]) {
        [self.appDelegate.detailViewController updateLayoutWithReload:YES fetchFeeds:YES];
    } else if ([identifier isEqual:@"story_title_swipe_right"] || [identifier isEqual:@"story_title_swipe_left"] || [identifier isEqual:@"enable_story_swipes"]) {
        [self.appDelegate.feedDetailViewController updateStoryTitleSwipePreference];
    } else if ([identifier isEqual:@"feed_title_swipe_right"] || [identifier isEqual:@"feed_title_swipe_left"] || [identifier isEqual:@"enable_feed_swipes"]) {
        [self reloadFeedTitlesTable];
    } else if ([identifier isEqual:@"story_always_show_navigation"]) {
        [self.appDelegate.storyPagesViewController changedAlwaysShowStoryNavigation];
    } else if ([identifier isEqual:@"story_clustering"]) {
        NSString *value = [[NSUserDefaults standardUserDefaults] boolForKey:@"story_clustering"] ? @"true" : @"false";
        [self saveProfilePreferenceWithKey:@"story_clustering" value:value];
        [self.appDelegate.feedDetailViewController reload];
    } else if ([identifier isEqual:@"cluster_mode"]) {
        NSString *clusterMode = [[NSUserDefaults standardUserDefaults] stringForKey:@"cluster_mode"] ?: @"related";
        [self saveProfilePreferenceWithKey:@"cluster_mode" value:clusterMode];
        [self.appDelegate.feedDetailViewController reload];
    } else if ([identifier isEqual:@"story_list_preview_images_size"]) {
        NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
        NSString *preview = [userPreferences stringForKey:@"story_list_preview_images_size"];
        NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:@"group.com.newsblur.NewsBlur-Group"];
        [defaults setObject:preview forKey:@"widget:preview_images_size"];
        [self.appDelegate.storyPagesViewController reloadWidget];
    }
}

#pragma mark - PreferencesViewDelegate

- (void)preferencesButtonTappedWithKey:(NSString *)key action:(NSString *)action {
    if ([key isEqualToString:@"offline_cache_empty_stories"]) {
        if (self.appDelegate.clearingOfflineCache) return;
        self.appDelegate.clearingOfflineCache = YES;
        [self.appDelegate cancelOfflineQueue];
        // FeedsObjCViewController.m stores the translated status that PreferencesView.swift shows on the button.
        [[NSUserDefaults standardUserDefaults] setObject:[NBLocalization text:@"Deleting..."] forKey:key];
        dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_HIGH, 0), ^{
            __block BOOL success = NO;
            [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
                success = [OfflineCacheCleanup clearDatabase:db];
                *rollback = !success;
            }];
            BOOL databaseCleared = success;
            void (^finishDeletion)(BOOL) = ^(BOOL imagesRemoved) {
                success = success && imagesRemoved;
                dispatch_async(dispatch_get_main_queue(), ^{
                    if (databaseCleared) [self.appDelegate.activeCachedImages removeAllObjects];
                    self.appDelegate.clearingOfflineCache = NO;
                    NSString *message = success ? [NBLocalization text:@"Cleared all stories and images!"] : [NBLocalization text:@"Could not completely clear the cache. Please try again."];
                    [[NSUserDefaults standardUserDefaults] setObject:message forKey:key];
                });
            };
            if (success) {
                [self.appDelegate.database inDatabase:^(FMDatabase *db) {
                    BOOL imagesRemoved = [OfflineCacheCleanup removeUnreferencedImagesWithDatabase:db directory:[self.appDelegate.documentsURL URLByAppendingPathComponent:@"story_images"]];
                    BOOL compacted = [OfflineCacheCleanup compactDatabase:db force:YES];
                    success = imagesRemoved && compacted;
                }];
                BOOL snapshotsRemoved = [[StoryFirstPageCache shared] clearSnapshots];
                success = success && snapshotsRemoved;
                [self.appDelegate deleteAllCachedImagesWithCompletion:finishDeletion];
            } else {
                finishDeletion(NO);
            }
        });
    } else if ([key isEqualToString:@"import_prefs"]) {
        UIViewController *presenter = [self.appDelegate.feedsNavigationController presentedViewController];
        if (presenter) {
            [ImportExportPreferences importFromController:presenter];
        }
    } else if ([key isEqualToString:@"export_prefs"]) {
        UIViewController *presenter = [self.appDelegate.feedsNavigationController presentedViewController];
        if (presenter) {
            [ImportExportPreferences exportFromController:presenter];
        }
    } else if ([key isEqualToString:@"delete_account"]) {
        [self.appDelegate.feedsNavigationController dismissViewControllerAnimated:YES completion:^{
            [AccountDeletionController presentFromController:self.appDelegate.splitViewController];
        }];
    } else if ([key isEqualToString:@"listen_voice"]) {
        UIViewController *presenter = [self.appDelegate.feedsNavigationController presentedViewController];
        [ListenStoryBridge presentVoiceSettingsFrom:presenter];
    } else if ([key isEqualToString:@"app_icon"]) {
        [self.appDelegate.feedsNavigationController dismissViewControllerAnimated:YES completion:^{
            [self.appDelegate showPremiumDialog];
        }];
    } else if ([key isEqualToString:@"open_titles_style"]) {
        [self.appDelegate.feedsNavigationController dismissViewControllerAnimated:YES completion:^{
            [ReaderAppearancePresenter presentArea:ReaderAppearanceAreaTitles
                                fromViewController:self.appDelegate.splitViewController
                                        sourceView:nil
                                     barButtonItem:nil];
        }];
    }
}

- (void)preferenceValueChangedWithKey:(NSString *)key value:(id)value {
    NSNotification *notification = [NSNotification notificationWithName:@"PreferenceValueChanged"
                                                                 object:key
                                                               userInfo:@{key: value}];
    [self settingDidChange:notification];
}

- (void)preferencesDidDismiss {
    [self.appDelegate.feedsNavigationController dismissViewControllerAnimated:YES completion:nil];
    [self resizeFontSize];
    [self resetupGestures];
}

- (void)validateWidgetFeedsForGroupDefaults:(NSUserDefaults *)groupDefaults usingResults:(NSDictionary *)results {
    NSMutableArray *feeds = [groupDefaults objectForKey:@"widget:feeds_array"];
    
    if (feeds == nil) {
        feeds = [NSMutableArray array];
        
        NSDictionary *resultsFeeds = results[@"feeds"];
        
        [resultsFeeds enumerateKeysAndObjectsUsingBlock:^(id key, NSDictionary *obj, BOOL *stop) {
            NSMutableDictionary *feed = [NSMutableDictionary dictionary];
            NSString *fade = obj[@"favicon_fade"];
            NSString *color = obj[@"favicon_color"];
            
            feed[@"id"] = [NSString stringWithFormat:@"%@", key];
            feed[@"feed_title"] = [NSString stringWithFormat:@"%@", obj[@"feed_title"]];
            
            if (fade != nil && ![fade isKindOfClass:[NSNull class]]) {
                feed[@"favicon_fade"] = fade;
            }
            
            if (color != nil && ![color isKindOfClass:[NSNull class]]) {
                feed[@"favicon_color"] = color;
            }
            
            [feeds addObject:feed];
        }];
        
        [groupDefaults setObject:feeds forKey:@"widget:feeds_array"];
    }
}

#pragma mark -
#pragma mark Table View - Feed List

- (void)cancelFaviconPrefetch {
    [self.faviconPrefetchQueue cancelAllOperations];
    [self.faviconPrefetchOperations removeAllObjects];
    [appDelegate cancelFaviconPreparation];
}

- (FeedIconPreparationRequest *)faviconPreparationRequestForIndexPath:(NSIndexPath *)indexPath tableView:(UITableView *)tableView {
    if (indexPath.section >= appDelegate.dictFoldersArray.count) return nil;
    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    NSArray *folder = appDelegate.dictFolders[folderName];
    if (indexPath.row >= folder.count) return nil;
    // FeedsObjCViewController.m uses the table's retained geometry until an explicit visibility update.
    if ([self tableView:tableView heightForRowAtIndexPath:indexPath] <= 0) return nil;
    NSString *identifier = [NSString stringWithFormat:@"%@", folder[indexPath.row]];
    NSString *feedID = [appDelegate feedIdWithoutSearchQuery:identifier];
    if ([appDelegate isSavedFeed:feedID]) return nil;
    BOOL social = [appDelegate isSocialFeed:feedID];
    NSDictionary *customIcon = appDelegate.dictFeedIcons[feedID];
    if (!social && customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) return nil;
    CGFloat side = social ? (appDelegate.isPhone ? 26 : 28) : 16;
    return [[FeedIconPreparationRequest alloc] initWithKey:feedID size:CGSizeMake(side, side)];
}

- (void)prepareVisibleFeedFavicons {
    CFTimeInterval started = [ReaderPerformance start];
    NSMutableArray<FeedIconPreparationRequest *> *requests = [NSMutableArray array];
    NSMutableSet<NSString *> *seen = [NSMutableSet set];
    // FeedsObjCViewController.m spends the preparation budget in displayed order, excluding every zero-height row.
    for (NSInteger section = 0; section < appDelegate.dictFoldersArray.count && requests.count < 1024; section++) {
        NSArray *folder = appDelegate.dictFolders[appDelegate.dictFoldersArray[section]];
        for (NSInteger row = 0; row < MIN(folder.count, 5000) && requests.count < 1024; row++) {
            NSIndexPath *path = [NSIndexPath indexPathForRow:row inSection:section];
            FeedIconPreparationRequest *request = [self faviconPreparationRequestForIndexPath:path tableView:self.feedTitlesTable];
            if (request && ![seen containsObject:request.key]) {
                [requests addObject:request];
                [seen addObject:request.key];
            }
        }
    }
    [appDelegate prepareFavicons:requests];
    if (started > 0) [ReaderPerformance finish:@"prepare.feed-icons" since:started];
}

- (void)tableView:(UITableView *)tableView prefetchRowsAtIndexPaths:(NSArray<NSIndexPath *> *)indexPaths {
    for (NSIndexPath *indexPath in indexPaths) {
        if (self.faviconPrefetchOperations[indexPath]) continue;
        FeedIconPreparationRequest *request = [self faviconPreparationRequestForIndexPath:indexPath tableView:tableView];
        if (!request) continue;
        // FeedsObjCViewController.m snapshots identifiers on the main thread before preparing exact cell artwork.
        NewsBlurAppDelegate *delegate = appDelegate;
        NSBlockOperation *operation = [NSBlockOperation blockOperationWithBlock:^{
            @autoreleasepool {
                [delegate preparedFavicon:request.key size:request.size];
            }
        }];
        __weak typeof(self) weakSelf = self;
        __weak NSBlockOperation *weakOperation = operation;
        operation.completionBlock = ^{
            dispatch_async(dispatch_get_main_queue(), ^{
                typeof(self) strongSelf = weakSelf;
                NSBlockOperation *finishedOperation = weakOperation;
                if (finishedOperation && strongSelf.faviconPrefetchOperations[indexPath] == finishedOperation) {
                    [strongSelf.faviconPrefetchOperations removeObjectForKey:indexPath];
                }
            });
        };
        self.faviconPrefetchOperations[indexPath] = operation;
        [self.faviconPrefetchQueue addOperation:operation];
    }
}

- (void)tableView:(UITableView *)tableView cancelPrefetchingForRowsAtIndexPaths:(NSArray<NSIndexPath *> *)indexPaths {
    for (NSIndexPath *indexPath in indexPaths) {
        [self.faviconPrefetchOperations[indexPath] cancel];
        [self.faviconPrefetchOperations removeObjectForKey:indexPath];
    }
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView {
    if (appDelegate.hasNoSites) {
        return 0;
    }
    return [appDelegate.dictFoldersArray count];
}

- (NSString *)tableView:(UITableView *)tableView titleForHeaderInSection:(NSInteger)section {
    return [appDelegate.dictFoldersArray objectAtIndex:section];
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    if (appDelegate.hasNoSites) {
        return 1;
    }

    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:section];

    if ([folderName isEqualToString:@"trending:timeless_reads"]) {
        if (![appDelegate isTimelessReadsVisible]) {
            return 0;
        }
    }

    NSInteger count = [[appDelegate.dictFolders objectForKey:folderName] count];
    NSInteger limit = 5000;
    
    if (count > limit) {
        NSLog(@"Folder %@ contains %@ feeds; limiting to %@", folderName, @(count), @(limit));  // log
        
        count = limit;
    }
    
//    NSLog(@"Folder %@ contains %@ feeds", folderName, @(count));  // log
    
    return count;
}

- (UITableViewCell *)blankFeedCellForTableView:(UITableView *)tableView {
    NSString *identifier = @"BlankCellIdentifier";
    UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:identifier];
    if (!cell) {
        cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:identifier];
    }
    return cell;
}

- (UITableViewCell *)tableView:(UITableView *)tableView 
                     cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    // FeedsObjCViewController.m retains row visibility with its height; count changes must not create positive-height blanks.
    if ([self tableView:tableView heightForRowAtIndexPath:indexPath] <= 0) {
        return [self blankFeedCellForTableView:tableView];
    }
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
    NSArray *folder = [appDelegate.dictFolders objectForKey:folderName];
    
    if (indexPath.row >= folder.count) {
        NSLog(@"Detected attempt to access row %@ of %@ when there are only %@; this will crash!", @(indexPath.row), folderName, @(folder.count));  // log
    }
    
    id feedId = [folder objectAtIndex:indexPath.row];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
    BOOL isSavedSearch = [appDelegate isSavedSearch:feedIdStr];
    NSString *searchQuery = [appDelegate searchQueryForFeedId:feedIdStr];
    NSString *searchFolder = [appDelegate searchFolderForFeedId:feedIdStr];
    feedIdStr = [appDelegate feedIdWithoutSearchQuery:feedIdStr];
    BOOL isSocial = [appDelegate isSocialFeed:feedIdStr];
    BOOL isSaved = [appDelegate isSavedFeed:feedIdStr];
    BOOL isTimelessTheme = [TimelessReadsStore isTimelessThemeFeedID:feedIdStr];
    BOOL isInactive = appDelegate.dictInactiveFeeds[feedIdStr] != nil;
    NSString *CellIdentifier;
    
    if (indexPath.section == 0 || indexPath.section == 1) {
        CellIdentifier = @"BlurblogCellIdentifier";
    } else if (isSaved) {
        CellIdentifier = @"SavedCellIdentifier";
    } else {
        CellIdentifier = @"FeedCellIdentifier";
    }
    
    FeedTableCell *cell = (FeedTableCell *)[tableView dequeueReusableCellWithIdentifier:CellIdentifier];
    BOOL newCell = cell == nil;
    if (newCell) {
        cell = [[FeedTableCell alloc]
                initWithStyle:UITableViewCellStyleDefault
                reuseIdentifier:CellIdentifier];
        cell.appDelegate = appDelegate;
    }
    
    NSDictionary *feed = isSocial ?
                         [appDelegate.dictSocialFeeds objectForKey:feedIdStr] :
                         isSaved ?
                         [appDelegate.dictSavedStoryTags objectForKey:feedIdStr] :
                         [appDelegate.dictFeeds objectForKey:feedIdStr];
    // Check for custom feed icon (only for regular feeds, not social or saved)
    UIImage *customFeedIcon = nil;
    if (!isSocial && !isSaved) {
        NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
        if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
            customFeedIcon = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(16, 16)];
        }
    }
    CGFloat faviconSide = isSocial ? (appDelegate.isPhone ? 26 : 28) : 16;
    UIImage *preparedFavicon = (customFeedIcon || isSaved || isTimelessTheme) ? nil : [appDelegate preparedFavicon:feedIdStr size:CGSizeMake(faviconSide, faviconSide)];
    cell.feedFavicon = isTimelessTheme ? [TimelessReadsStore themeDotIconFor:feedIdStr] : (customFeedIcon ?: preparedFavicon ?: [appDelegate getFavicon:feedIdStr isSocial:isSocial isSaved:isSaved]);
    cell.feedFaviconPrepared = preparedFavicon != nil || isTimelessTheme;

    NSString *fallbackFeedTitle = isTimelessTheme
        ? [TimelessReadsStore themeTitleFor:feedIdStr]
        : ([feedIdStr isEqualToString:@"saved-highlights"]
            ? [NBLocalization text:@"Highlights"]
            : ([feedIdStr hasPrefix:@"saved:"] ? [feedIdStr substringFromIndex:[@"saved:" length]] : nil));
    cell.feedTitle     = [feed objectForKey:@"feed_title"] ?: fallbackFeedTitle;
    cell.isSocial      = isSocial;
    cell.isSearch      = isSavedSearch;
    cell.isSaved       = isSaved;
    cell.isTimelessTheme = isTimelessTheme;
    cell.isInactive    = isInactive;
    cell.searchQuery   = searchQuery;
    
    NSArray *folderComponents = [folderName componentsSeparatedByString:@" ▸ "];
    BOOL isTopLevel = [folderName isEqualToString:@"everything"] || [folderName isEqualToString:@"widget_stories"] || [folderName isEqualToString:@"saved_searches"] || [folderName isEqualToString:@"saved_stories"] || [folderName isEqualToString:@"trending:timeless_reads"];
    
    cell.indentationLevel = isTopLevel ? 0 : folderComponents.count;
    cell.indentationWidth = 28;
    // FeedsObjCViewController.m draws the team's tree on the team's band, the team badge on a private copy of a team
    // site, and who muted a team site for the team (TeamFeedList.swift). On no team all three stay off.
    TeamFeedList *team = TeamFeedList.shared;
    cell.inTeamBand = !isSocial && !isSaved && [team isTeamFolder:folderName];
    cell.isTeamPrivateCopy = !isSocial && !isSaved && !cell.inTeamBand && searchQuery == nil && [team isTeamSite:feedIdStr];
    cell.teamMutedText = (!isSocial && !isSaved && isInactive) ? [team mutedTextForFeed:feed] : nil;

    // FeedsObjCViewController.m: what the feed list layouts (FeedListLayout.swift) draw a site with: its own
    // color, and whether it is inside one of Cards' cards, which only the reader's own folders are.
    cell.siteColor = (isSocial || isSaved) ? nil : [FeedListLayout siteColorForHex:[feed[@"favicon_color"] isKindOfClass:[NSString class]] ? feed[@"favicon_color"] : nil];
    cell.inCard = !isTopLevel && indexPath.section > NewsBlurTopSectionAllStories && [FeedListLayout isUserFolder:folderName];
    cell.closesCard = cell.inCard && [[self cardCloserForSection:indexPath.section] isEqual:indexPath];
    [cell setupGestures];
    
    if (searchQuery != nil) {
        cell.feedTitle = [NSString stringWithFormat:[NBLocalization text:@"\"%1$@\" in %2$@"], cell.searchQuery, cell.feedTitle];
        
        if (searchFolder != nil) {
            cell.feedFavicon = [appDelegate folderIcon:searchFolder];
            cell.feedTitle = [NSString stringWithFormat:[NBLocalization text:@"\"%1$@\" in %2$@"], cell.searchQuery, [appDelegate folderTitle:searchFolder]];
        }
    }
    
    [self updateUnreadCountsForCell:cell feedID:feedIdStr];
    cell.accessibilityIdentifier = [NSString stringWithFormat:@"feed-row-%@", feedIdStr];
    cell.accessibilityHint = [(FeedsViewController *)self teamAccessibilityHintForFeed:feedIdStr
                                                                          inFolder:folderName
                                                                       privateCopy:cell.isTeamPrivateCopy
                                                                         mutedText:cell.teamMutedText];
    
    [cell setNeedsDisplay];
    
    return cell;
}

- (void)tableView:(UITableView *)tableView 
        didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    
    if (appDelegate.hasNoSites) {
        return;
    }
    NSString *previewFolder = appDelegate.dictFoldersArray[indexPath.section];
    if (!appDelegate.detailViewController.isPhoneOrCompact &&
        [previewFolder isEqualToString:@"discover_sites"] &&
        (appDelegate.detailViewController.canReturnToDiscoverSites || appDelegate.detailViewController.isDiscoverSitesVisible)) {
        NSString *previewFeedId = [NSString stringWithFormat:@"%@", appDelegate.dictFolders[previewFolder][indexPath.row]];
        NSString *activeFeedId = [NSString stringWithFormat:@"%@", appDelegate.storiesCollection.activeFeed[@"id"]];
        if ([previewFeedId isEqualToString:appDelegate.tryFeedFeedId] && [previewFeedId isEqualToString:activeFeedId]) {
            // FeedsObjCViewController.m resumes the retained preview without resetting its titles, selected story, or Discover page.
            [appDelegate.detailViewController beginDiscoverPreview];
            [self clearSelectedHeader];
            if (self.currentRowAtIndexPath && ![self.currentRowAtIndexPath isEqual:indexPath]) {
                [self fadeCellWithIndexPath:self.currentRowAtIndexPath];
            }
            self.currentRowAtIndexPath = indexPath;
            self.currentSection = -1;
            self.lastRowAtIndexPath = indexPath;
            self.lastSection = -1;
            [[tableView cellForRowAtIndexPath:indexPath] setNeedsDisplay];
            return;
        }
    }
    [appDelegate.detailViewController dismissDiscoverSites];
    
    [self.appDelegate.feedDetailViewController beginExplicitFeedSelection];
    [self.appDelegate.feedDetailViewController cancelMarkStoryReadTimer];
    [appDelegate.storiesCollection reset];
    
    [self clearSelectedHeader];
    
    if (self.currentRowAtIndexPath != nil && self.currentRowAtIndexPath != indexPath) {
        [self fadeCellWithIndexPath:self.currentRowAtIndexPath];
    }
    
    // set the current row pointer
    self.currentRowAtIndexPath = indexPath;
    self.currentSection = -1;
    self.lastRowAtIndexPath = indexPath;
    self.lastSection = -1;
    
    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    id feedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:indexPath.row];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
    NSString *searchQuery = [appDelegate searchQueryForFeedId:feedIdStr];
    NSString *searchFolder = [appDelegate searchFolderForFeedId:feedIdStr];
    feedIdStr = [appDelegate feedIdWithoutSearchQuery:feedIdStr];
    
    // If all feeds are already showing, no need to remember this one.
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    if (!self.viewShowingAllFeeds && [preferences boolForKey:@"show_feeds_after_being_read"]) {
        [self.stillVisibleFeeds setObject:indexPath forKey:feedIdStr];
    }
    
    [[tableView cellForRowAtIndexPath:indexPath] setNeedsDisplay];
    
    [self clearDashboard];
    
    if ([TimelessReadsStore isTimelessFolder:feedIdStr]) {
        [appDelegate loadRiverFeedDetailView:appDelegate.feedDetailViewController withFolder:feedIdStr];
    } else if (searchFolder != nil) {
        [appDelegate loadRiverFeedDetailView:appDelegate.feedDetailViewController withFolder:searchFolder];
    } else {
        [appDelegate loadFolder:folderName feedID:feedIdStr];
    }
    if (searchQuery != nil) {
        appDelegate.storiesCollection.inSearch = YES;
        appDelegate.storiesCollection.searchQuery = searchQuery;
        appDelegate.storiesCollection.savedSearchQuery = searchQuery;
    }
    
    if (!appDelegate.detailViewController.isPhoneOrCompact &&
        !appDelegate.detailViewController.isDuoFullscreenReader) {
        [appDelegate.feedDetailViewController viewWillAppear:NO];
        [appDelegate.feedDetailViewController viewDidAppear:NO];
    }
}

- (CGFloat)tableView:(UITableView *)tableView
           heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    NSNumber *cachedHeight = self.rowHeights[indexPath];

    if (cachedHeight != nil) {
//        NSLog(@"Got cached height: %@", cachedHeight);  // log

        return cachedHeight.floatValue;
    }

    CGFloat height = [self calculateHeightForRowAtIndexPath:indexPath];
    
    self.rowHeights[indexPath] = @(height);
    
//    NSLog(@"Calculated height: %@", @(height));  // log
    
    return height;
}

- (CGFloat)calculateHeightForRowAtIndexPath:(NSIndexPath *)indexPath {
    if (appDelegate.hasNoSites) {
        if (!self.appDelegate.detailViewController.isPhoneOrCompact) {
            return kBlurblogTableViewRowHeight;
        } else {
            return kPhoneBlurblogTableViewRowHeight;
        }
    }
    
    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    id feedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:indexPath.row];
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    
    if (self.searchFeedIds && ![appDelegate isSavedFeed:feedIdStr]) {
        if (![self.searchFeedIds containsObject:feedIdStr]) {
            return 0;
        }
    } else {
        BOOL isFolderCollapsed = [appDelegate isFolderCollapsed:folderName];
        if (isFolderCollapsed) {
            return 0;
        }
        
        for (NSString *parentName in [self parentTitlesForFolderTitle:folderName]) {
            if ([appDelegate isFolderCollapsed:parentName]) {
                return 0;
            }
        }
        
        if (![self isFeedVisible:feedId]) {
            return 0;
        }
    }
    
    NSArray *subfolderFeeds = appDelegate.dictSubfolders[folderName];
    
    for (id subFeedId in subfolderFeeds) {
        if ([subFeedId isEqual:feedId]) {
            return 0;
        }
    }
    
    NSInteger height;
    
    if ([folderName isEqualToString:@"river_blurblogs"] ||
        [folderName isEqualToString:@"river_global"]) { // blurblogs
        if (!self.appDelegate.detailViewController.isPhoneOrCompact) {
            height = kBlurblogTableViewRowHeight;
        } else {
            height = kPhoneBlurblogTableViewRowHeight;
        }
    } else {
        if (!self.appDelegate.detailViewController.isPhoneOrCompact) {
            height = kTableViewRowHeight;
        } else {
            height = kPhoneTableViewRowHeight;
        }
    }
    
    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    // FeedsObjCViewController.m: a row grows and shrinks with the site names' own size (ReaderAppearance.swift),
    // as FeedTableCell.m draws them.
    UIFont *font = [UIFont fontWithName:@"WhitneySSm-Medium"
                                   size:round(fontDescriptor.pointSize * [ReaderAppearance textScaleForKey:@"fl_ssize"] * 2) / 2];
    CGFloat spacingDelta = [ReaderAppearance feedSpacingAdjustment];
    
    // FeedsObjCViewController.m: with two-line site names (ReaderAppearance.swift) a row whose name does not fit on
    // one line gets room for the second. The width allows for the icon and a typical pair of counts.
    CGFloat secondLine = 0;
    if ([ReaderAppearance is:@"fl_lines" equalTo:@"two"]) {
        NSString *title = [[appDelegate getFeed:feedIdStr] objectForKey:@"feed_title"];
        CGFloat available = CGRectGetWidth(self.feedTitlesTable.bounds) - 36 - 10 - 46;
        if ([title isKindOfClass:[NSString class]] && available > 0 &&
            [title sizeWithAttributes:@{NSFontAttributeName: font}].width > available) {
            secondLine = ceil(font.lineHeight);
        }
    }
    
    // FeedsObjCViewController.m: Shelf tiles and Large's second line add extra row height (FeedListLayout.swift).
    // The friends rows above the folders have a height of their own.
    CGFloat layoutExtra = 0;
    if (![folderName isEqualToString:@"river_blurblogs"] && ![folderName isEqualToString:@"river_global"]) {
        layoutExtra = [FeedListLayout extraRowHeightForFontSize:font.pointSize compact:[ReaderAppearance feedSpacingIsCompact]];
    }

    // FeedsObjCViewController.m makes room for FeedTableCell.m's second line on a site a teammate muted for the team.
    CGFloat teamNoteHeight = 0;
    if (appDelegate.dictInactiveFeeds[feedIdStr] != nil &&
        [TeamFeedList.shared mutedTextForFeed:appDelegate.dictFeeds[feedIdStr]] != nil &&
        !([FeedListLayout isLarge] && [FeedListLayout showsUnreadLine])) {
        teamNoteHeight = ceil(MAX(9.0, font.pointSize * 0.85) * 1.3);
    }
    
    return MAX(26, height + (font.pointSize * 2) + spacingDelta + secondLine + layoutExtra + teamNoteHeight);
}

// FeedsObjCViewController.m: Cards (FeedListLayout.swift). A top folder and the folders inside it are one card,
// which FolderTitleView.m opens and FeedTableCell.m carries down beside each site. The card is closed in the
// last section that belongs to the top folder, by its last showing site or else its heading; that section's
// footer is the gap before the next card.
- (BOOL)sectionClosesCard:(NSInteger)section {
    NSArray *folders = appDelegate.dictFoldersArray;
    if (![FeedListLayout isCards] || appDelegate.hasNoSites ||
        section <= NewsBlurTopSectionAllStories || section >= (NSInteger)folders.count) return NO;
    NSString *folderName = folders[section];
    if (![FeedListLayout isUserFolder:folderName]) return NO;
    NSString *topFolder = [FeedListLayout topFolderOf:folderName];
    if (section + 1 < (NSInteger)folders.count &&
        [[FeedListLayout topFolderOf:folders[section + 1]] isEqualToString:topFolder]) return NO;
    return [self cardCloserForSection:section] != nil;
}

// FeedsObjCViewController.m: the last row of a section that has any height (a collapsed folder's and a
// filtered site's rows have none), or -1.
- (NSInteger)lastShowingRowInSection:(NSInteger)section {
    NSInteger rowCount = [self tableView:self.feedTitlesTable numberOfRowsInSection:section];
    for (NSInteger row = rowCount - 1; row >= 0; row--) {
        NSIndexPath *indexPath = [NSIndexPath indexPathForRow:row inSection:section];
        if ([self tableView:self.feedTitlesTable heightForRowAtIndexPath:indexPath] > 0.01f) return row;
    }
    return -1;
}

// FeedsObjCViewController.m: Cards. What draws the rounded foot of the card that `section` belongs to: the last
// thing showing in it. That is the last showing site of its last folder (FeedTableCell.m), or, when that folder
// shows no sites, its heading (FolderTitleView.m; the row is NSNotFound), or, when the filter hides that folder
// altogether, whatever shows last in the folder before it. Nil when nothing in the card is showing. Cached once
// per top-level folder until resetCardLayoutCache clears it on folder, filter, row-height, or collapse changes.
- (NSIndexPath *)cardCloserForSection:(NSInteger)section {
    NSArray *folders = appDelegate.dictFoldersArray;
    if (![FeedListLayout isCards] || appDelegate.hasNoSites ||
        section <= NewsBlurTopSectionAllStories || section >= (NSInteger)folders.count) return nil;
    if (![FeedListLayout isUserFolder:folders[section]]) return nil;
    NSString *topFolder = [FeedListLayout topFolderOf:folders[section]];
    id cached = self.cardClosers[topFolder];
    if (cached != nil) {
        return cached == [NSNull null] ? nil : (NSIndexPath *)cached;
    }
    NSInteger last = section;
    while (last + 1 < (NSInteger)folders.count &&
           [[FeedListLayout topFolderOf:folders[last + 1]] isEqualToString:topFolder]) last++;
    NSIndexPath *closer = nil;
    for (NSInteger member = last; member > NewsBlurTopSectionAllStories; member--) {
        if (![[FeedListLayout topFolderOf:folders[member]] isEqualToString:topFolder]) break;
        NSInteger row = [self lastShowingRowInSection:member];
        if (row >= 0) {
            closer = [NSIndexPath indexPathForRow:row inSection:member];
            break;
        }
        if ([self tableView:self.feedTitlesTable heightForHeaderInSection:member] > 0.01f) {
            closer = [NSIndexPath indexPathForRow:NSNotFound inSection:member];
            break;
        }
    }
    if (!self.cardClosers) {
        self.cardClosers = [NSMutableDictionary dictionary];
    }
    self.cardClosers[topFolder] = closer ?: (id)[NSNull null];
    return closer;
}

- (BOOL)headingClosesCardInSection:(NSInteger)section {
    NSIndexPath *closer = [self cardCloserForSection:section];
    return closer != nil && closer.section == section && closer.row == NSNotFound;
}

// FeedsObjCViewController.m: Cards. True when at least one user folder card in the contiguous block starting at
// `startSection` is visible, avoiding an empty leading gap when filters hide every folder card.
- (BOOL)hasVisibleFolderCardStartingAtSection:(NSInteger)startSection {
    NSNumber *key = @(startSection);
    NSNumber *cached = self.cardLeadingGaps[key];
    if (cached != nil) {
        return cached.boolValue;
    }
    NSArray *folders = appDelegate.dictFoldersArray;
    BOOL visible = NO;
    NSString *previousTop = nil;
    for (NSInteger idx = startSection; idx < (NSInteger)folders.count; idx++) {
        NSString *folderName = folders[idx];
        if (![FeedListLayout isUserFolder:folderName]) break;
        if (idx <= NewsBlurTopSectionAllStories) continue;
        NSString *topFolder = [FeedListLayout topFolderOf:folderName];
        if ([topFolder isEqualToString:previousTop]) continue;
        previousTop = topFolder;
        if ([self cardCloserForSection:idx] != nil) {
            visible = YES;
            break;
        }
    }
    if (!self.cardLeadingGaps) {
        self.cardLeadingGaps = [NSMutableDictionary dictionary];
    }
    self.cardLeadingGaps[key] = @(visible);
    return visible;
}

// FeedsObjCViewController.m: Cards. The gap under a card, and the same gap over the first visible card, between
// it and the rows above the folders.
- (BOOL)sectionEndsWithCardGap:(NSInteger)section {
    if ([self sectionClosesCard:section]) return YES;
    NSArray *folders = appDelegate.dictFoldersArray;
    if (![FeedListLayout isCards] || appDelegate.hasNoSites || section + 1 >= (NSInteger)folders.count) return NO;
    if ([FeedListLayout isUserFolder:folders[section]] || ![FeedListLayout isUserFolder:folders[section + 1]]) {
        return NO;
    }
    return [self hasVisibleFolderCardStartingAtSection:section + 1];
}

- (CGFloat)tableView:(UITableView *)tableView heightForFooterInSection:(NSInteger)section {
    return [self sectionEndsWithCardGap:section] ? FeedListLayout.cardFootHeight : 0;
}

- (UIView *)tableView:(UITableView *)tableView viewForFooterInSection:(NSInteger)section {
    if (![self sectionEndsWithCardGap:section]) return nil;
    return [[FeedListCardFootView alloc] initWithFrame:CGRectMake(0, 0, CGRectGetWidth(tableView.bounds), FeedListLayout.cardFootHeight)];
}

- (void)resetCardLayoutCache {
    [self.cardClosers removeAllObjects];
    [self.cardLeadingGaps removeAllObjects];
}

- (void)resetRowHeights {
    [self.rowHeights removeAllObjects];
    [self resetCardLayoutCache];
}

- (void)reloadFeedTitlesTable {
    self.needsDeferredFeedTitlesReload = NO;
    self.needsDeferredFeedCountRefresh = NO;
    [self cancelFaviconPrefetch];
    [self resetRowHeights];
    [appDelegate.folderCountCache removeAllObjects];
    [self.feedTitlesTable reloadData];
    [self highlightSelection];
    [self prepareVisibleFeedFavicons];
    // FeedsObjCViewController.m: repaint visible feed rows and folder headers immediately when
    // feed style options change without altering row heights.
    for (UITableViewCell *cell in self.feedTitlesTable.visibleCells) {
        [cell setNeedsDisplay];
    }
    for (FolderTitleView *header in self.folderTitleViews.allValues) {
        [header setNeedsDisplay];
    }
}

// FeedsObjCViewController.m flushes realtime reloads or count updates deferred while off-screen or while scrolling story titles.
- (void)flushDeferredFeedListUpdatesIfNeeded {
    if (self.feedTitlesTable.window == nil) {
        return;
    }
    if (self.needsDeferredFeedTitlesReload) {
        self.needsDeferredFeedTitlesReload = NO;
        self.needsDeferredFeedCountRefresh = NO;
        [self reloadFeedTitlesTable];
        [self refreshHeaderCounts];
    } else if (self.needsDeferredFeedCountRefresh) {
        self.needsDeferredFeedCountRefresh = NO;
        [self refreshVisibleFeedCounts];
        [self refreshFolderCounts];
        [self refreshHeaderCounts];
    }
}

// FeedsObjCViewController.m keys entrances by feed identity so count refreshes never replay them.
- (void)tableView:(UITableView *)tableView willDisplayCell:(UITableViewCell *)cell forRowAtIndexPath:(NSIndexPath *)indexPath {
    NSString *key = cell.accessibilityIdentifier;
    if (key.length == 0) key = [NSString stringWithFormat:@"feed-section-%ld-row-%ld", (long)indexPath.section, (long)indexPath.row];
    [ReaderMotion registerFeedView:cell key:key owner:self];
    [self scheduleFeedMotionPresentation];
}

- (void)tableView:(UITableView *)tableView willDisplayHeaderView:(UIView *)view forSection:(NSInteger)section {
    NSString *key = [NSString stringWithFormat:@"folder-%@", section < appDelegate.dictFoldersArray.count ? appDelegate.dictFoldersArray[section] : @(section)];
    [ReaderMotion registerFeedView:view key:key owner:self];
    [self scheduleFeedMotionPresentation];
}

- (void)tableView:(UITableView *)tableView didEndDisplayingCell:(UITableViewCell *)cell forRowAtIndexPath:(NSIndexPath *)indexPath {
    [ReaderMotion removeFeedView:cell owner:self];
}

- (void)tableView:(UITableView *)tableView didEndDisplayingHeaderView:(UIView *)view forSection:(NSInteger)section {
    [ReaderMotion removeFeedView:view owner:self];
}

- (void)scheduleFeedMotionPresentation {
    if (self.feedMotionPresentationScheduled) return;
    self.feedMotionPresentationScheduled = YES;
    // FeedsObjCViewController.m presents one settled batch after UIKit attaches and positions all visible headers and cells.
    dispatch_async(dispatch_get_main_queue(), ^{
        [ReaderMotion presentFeedRows:self.feedTitlesTable owner:self];
        self.feedMotionPresentationScheduled = NO;
    });
}

// FeedsObjCViewController.m stops feed-list row entrances once the reader scrolls, matching FeedDetailObjCViewController.m.
- (void)scrollViewWillBeginDragging:(UIScrollView *)scrollView {
    if (scrollView == self.feedTitlesTable) {
        [[ReaderMotion session:self] stopEntrances];
    }
}

- (void)scrollViewDidScroll:(UIScrollView *)scrollView {
    if (scrollView == self.feedTitlesTable && (scrollView.dragging || scrollView.decelerating)) {
        [[ReaderMotion session:self] stopEntrances];
    }
}

- (BOOL)scrollViewShouldScrollToTop:(UIScrollView *)scrollView {
    if (scrollView == self.feedTitlesTable) {
        [[ReaderMotion session:self] stopEntrances];
    }
    return YES;
}

- (void)refreshFolderCounts {
    [appDelegate.folderCountCache removeAllObjects];

    for (NSNumber *section in self.folderTitleViews) {
        [self.folderTitleViews[section] setNeedsDisplay];
    }
}

- (BOOL)updateUnreadCountsForCell:(FeedTableCell *)cell feedID:(NSString *)feedID {
    int positiveCount = 0;
    int neutralCount = 0;
    int negativeCount = 0;
    int savedStoriesCount = 0;
    BOOL isTimelessTheme = [TimelessReadsStore isTimelessThemeFeedID:feedID];
    NSString *timelessCountStr = isTimelessTheme ? [TimelessReadsStore formattedThemeCountFor:feedID] : nil;
    if (cell.searchQuery == nil && !cell.isInactive && !isTimelessTheme) {
        NSInteger savedCount = appDelegate.isSavedStoriesIntelligenceMode ? [appDelegate savedStoriesCountForFeed:feedID] : 0;
        if (savedCount > 0) {
            savedStoriesCount = (int)savedCount;
        } else {
            NSDictionary *unreadCounts = appDelegate.dictUnreadCounts[feedID];
            positiveCount = [unreadCounts[@"ps"] intValue];
            neutralCount = [unreadCounts[@"nt"] intValue];
            negativeCount = [unreadCounts[@"ng"] intValue];
        }
    }
    NSString *accessibilityLabel;
    if (isTimelessTheme) {
        NSInteger timelessCount = [TimelessReadsStore themeCountFor:feedID];
        accessibilityLabel = timelessCount > 0 ?
            [NSString stringWithFormat:@"%@, %@", cell.feedTitle,
             [NBLocalization plural:@"%@ stories" count:@(timelessCount)]] :
            cell.feedTitle;
    } else {
        accessibilityLabel = neutralCount ?
            [NSString stringWithFormat:[NBLocalization text:@"%1$@ feed, %2$@"], cell.feedTitle,
             [NBLocalization plural:@"%@ unread stories" count:@(neutralCount)]] :
            [NSString stringWithFormat:[NBLocalization text:@"%@ feed"], cell.feedTitle];
    }
    BOOL timelessChanged = (cell.timelessCountStr != timelessCountStr &&
                            ![cell.timelessCountStr isEqualToString:timelessCountStr]);
    BOOL changed = cell.positiveCount != positiveCount || cell.neutralCount != neutralCount ||
        cell.negativeCount != negativeCount || cell.savedStoriesCount != savedStoriesCount ||
        cell.isTimelessTheme != isTimelessTheme || timelessChanged ||
        ![cell.accessibilityLabel isEqualToString:accessibilityLabel];
    cell.isTimelessTheme = isTimelessTheme;
    cell.timelessCountStr = timelessCountStr;
    cell.positiveCount = positiveCount;
    cell.neutralCount = neutralCount;
    cell.negativeCount = negativeCount;
    cell.savedStoriesCount = savedStoriesCount;
    cell.accessibilityLabel = accessibilityLabel;
    return changed;
}

- (void)timelessThemesDidUpdate:(NSNotification *)notification {
    [self refreshVisibleFeedCounts];
}

- (void)refreshVisibleFeedCounts {
    if (!self.isViewLoaded) return;

    for (NSIndexPath *indexPath in self.feedTitlesTable.indexPathsForVisibleRows) {
        UITableViewCell *visibleCell = [self.feedTitlesTable cellForRowAtIndexPath:indexPath];
        if (![visibleCell isKindOfClass:[FeedTableCell class]] || indexPath.section >= appDelegate.dictFoldersArray.count) continue;
        NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
        NSArray *folder = appDelegate.dictFolders[folderName];
        if (indexPath.row >= folder.count) continue;
        NSString *feedID = [appDelegate feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", folder[indexPath.row]]];
        FeedTableCell *cell = (FeedTableCell *)visibleCell;
        if ([self updateUnreadCountsForCell:cell feedID:feedID]) {
            [cell setNeedsDisplay];
        }
    }
}

- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle {
    // FeedsObjCViewController.m: the feed list sizes itself; appDelegate.fontDescriptorTitleSize belongs to story titles
    // (ReaderAppearance.swift), which can be set apart.
    UIFontDescriptor *fontDescriptor;
    
    fontDescriptor = [UIFontDescriptor preferredFontDescriptorWithTextStyle:textStyle];
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    if (![userPreferences boolForKey:@"use_system_font_size"]) {
        if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xs"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:10.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"small"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:12.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"medium"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:13.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"large"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:16.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xl"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:18.0f];
        }
    }
    return fontDescriptor;
}

- (UIView *)tableView:(UITableView *)tableView 
            viewForHeaderInSection:(NSInteger)section {
    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    UIFont *font = [UIFont fontWithName:@"WhitneySSm-Medium" size:fontDescriptor.pointSize];
    NSInteger height = kFolderTitleHeight;
    
    CGRect rect = CGRectMake(0.0, 0.0, tableView.frame.size.width, height + font.pointSize*2);
    FolderTitleView *folderTitle = [[FolderTitleView alloc] initWithFrame:rect];
#if TARGET_OS_MACCATALYST
    folderTitle.opaque = NO;
    folderTitle.backgroundColor = UIColor.clearColor;
#endif
    folderTitle.section = (int)section;
    [(FeedsViewController *)self installFolderContextMenu:folderTitle];
    
    self.folderTitleViews[@(section)] = folderTitle;
    
    if (self.currentSection == section) {
        dispatch_async(dispatch_get_main_queue(), ^{
            [self highlightSelection];
        });
    }
    
    return folderTitle;
}

- (IBAction)sectionTapped:(UIButton *)button {
    button.backgroundColor = UIColorFromRGB(0x214607);
}

- (IBAction)sectionUntapped:(UIButton *)button {
}

- (IBAction)sectionUntappedOutside:(UIButton *)button {
    button.backgroundColor = [UIColor clearColor];
    
    [self highlightSelection];
}

- (void)fadeSelectedHeader {
    if (self.currentSection >= 0) {
        FolderTitleView *title = self.folderTitleViews[@(self.currentSection)];
        
        title.selectionColor = [UIColor clearColor];
        
        [UIView animateWithDuration:0.2 animations:^{
            title.invisibleHeaderButton.layer.backgroundColor = [UIColor clearColor].CGColor;
        } completion:NULL];
        
        self.currentSection = -1;
    }
}

- (void)clearSelectedHeader {
    if (self.currentSection >= 0) {
        FolderTitleView *title = self.folderTitleViews[@(self.currentSection)];
        
        title.selectionColor = [UIColor clearColor];
        title.invisibleHeaderButton.backgroundColor = UIColor.clearColor;
        
        self.currentSection = -1;
    }
}

- (void)highlightSelection {
    if (self.currentRowAtIndexPath != nil) {
        [self.feedTitlesTable selectRowAtIndexPath:self.currentRowAtIndexPath
                                          animated:NO
                                    scrollPosition:UITableViewScrollPositionNone];
    } else if (self.currentSection >= 0) {
        FolderTitleView *title = self.folderTitleViews[@(self.currentSection)];
        UIColor *color = UIColorFromLightSepiaMediumDarkRGB(0xFFFFD2, 0xF7E9D8, 0x304050, 0x000022);
        CGFloat hue;
        CGFloat saturation;
        CGFloat brightness;
        CGFloat alpha;
        [color getHue:&hue saturation:&saturation brightness:&brightness alpha:&alpha];
        color = [UIColor colorWithHue:hue saturation:1 brightness:1 alpha:alpha];
        
        title.selectionColor = color;
        title.invisibleHeaderButton.backgroundColor = color;
        [title.invisibleHeaderButton setNeedsDisplay];
    }
}

- (void)highlightDiscoverySelection {
    [self clearSelectedHeader];
    if (self.currentRowAtIndexPath) {
        [self.feedTitlesTable deselectRowAtIndexPath:self.currentRowAtIndexPath animated:NO];
    }
    self.currentRowAtIndexPath = nil;
    self.currentSection = NewsBlurTopSectionDiscoverSites;
    self.lastRowAtIndexPath = nil;
    self.lastSection = NewsBlurTopSectionDiscoverSites;
    [self highlightSelection];
}

- (CGFloat)tableView:(UITableView *)tableView
heightForHeaderInSection:(NSInteger)section {
    NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
    
    if ([appDelegate.dictFoldersArray count] == 0) return 0;
    
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:section];
    
    BOOL visibleFeeds = [[self.visibleFolders objectForKey:folderName] boolValue];
    if (!visibleFeeds && section != NewsBlurTopSectionDashboard &&
        section != NewsBlurTopSectionDiscoverSites &&
        section != NewsBlurTopSectionInfrequentSiteStories &&
        section != NewsBlurTopSectionAllStories &&
        ![folderName isEqualToString:@"daily_briefing"] &&
        ![folderName isEqualToString:@"river_global"] &&
        ![folderName isEqualToString:@"river_blurblogs"] &&
        ![folderName hasPrefix:@"trending:"] &&
        ![folderName isEqualToString:@"saved_searches"] &&
        ![folderName isEqualToString:@"saved_stories"] &&
        ![folderName isEqualToString:@"read_stories"] &&
        ![folderName isEqualToString:@"widget_stories"] &&
        ![folderName isEqualToString:@"try_feed"]) {
        return 0;
    }
    
    if (section == NewsBlurTopSectionDashboard &&
        [[prefs stringForKey:@"dashboard_layout"] isEqualToString:@"none"]) {
        return 0;
    }

    // FeedsObjCViewController.m keeps the Dashboard entry on iPad while its Mac implementation is unfinished.
    if (section == NewsBlurTopSectionDashboard && (self.isPhone || self.isMac)) {
        return 0;
    }

    if (section == NewsBlurTopSectionInfrequentSiteStories &&
        ![prefs boolForKey:@"show_infrequent_site_stories"]) {
        return 0;
    }

    if ([folderName isEqualToString:@"daily_briefing"] &&
        !appDelegate.briefingEnabled) {
        return 0;
    }

    if ([folderName isEqual:@"river_global"] &&
        ![prefs boolForKey:@"show_global_shared_stories"]) {
        return 0;
    }

    if ([folderName isEqualToString:@"trending:well_read"] &&
        ![prefs boolForKey:@"show_widely_read_stories"]) {
        return 0;
    }

    if ([folderName isEqualToString:@"trending:long_reads"] &&
        ![prefs boolForKey:@"show_long_reads"]) {
        return 0;
    }

    if ([folderName isEqualToString:@"trending:good_reads"] &&
        ![prefs boolForKey:@"show_good_reads"]) {
        return 0;
    }

    if ([folderName isEqualToString:@"trending:timeless_reads"] &&
        ![appDelegate isTimelessReadsVisible]) {
        return 0;
    }
    
    for (NSString *parentName in [self parentTitlesForFolderTitle:folderName]) {
        if ([appDelegate isFolderCollapsed:parentName]) {
            return 0;
        }
    }
    
    UIFontDescriptor *fontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    UIFont *font = [UIFont fontWithName:@"WhitneySSm-Medium" size:fontDescriptor.pointSize];
    NSInteger height = kFolderTitleHeight;
    
    return height + font.pointSize*2;
}

- (void)didSelectSectionHeader:(UIButton *)button {
    [self didSelectSectionHeaderWithTag:button.tag];
}

- (void)didSelectSectionHeaderWithTag:(NSInteger)tag {
    if (tag != NewsBlurTopSectionDiscoverSites) {
        [appDelegate.detailViewController dismissDiscoverSites];
    }
    if (self.currentRowAtIndexPath != nil) {
        [self fadeCellWithIndexPath:self.currentRowAtIndexPath];
    }
    
    [self.appDelegate.feedDetailViewController cancelMarkStoryReadTimer];
    [self clearSelectedHeader];
    
    // reset pointer to the cells
    self.currentRowAtIndexPath = nil;
    self.currentSection = tag;
    self.lastRowAtIndexPath = nil;
    self.lastSection = tag;
    
    [self highlightSelection];
    
    NSString *folder = [appDelegate.dictFoldersArray objectAtIndex:tag];
    
    if (tag >= 0 && tag < [NewsBlurTopSectionNames count]) {
        folder = NewsBlurTopSectionNames[tag];
    } else if (![folder isEqualToString:@"river_global"] &&
               ![folder isEqualToString:@"river_blurblogs"] &&
               ![folder hasPrefix:@"trending:"]) {
        folder = [NSString stringWithFormat:@"%ld", (long)tag];
    }
    
    [self clearDashboard];

    if ([folder isEqualToString:@"dashboard"]) {
        appDelegate.detailViewController.storyTitlesInDashboard = YES;
        [self loadDashboard];
    } else if ([folder isEqualToString:@"discover_sites"]) {
        [appDelegate openDiscoverSitesView];
    } else {
        [self.appDelegate.feedDetailViewController beginExplicitFeedSelection];
        [appDelegate loadRiverFeedDetailView:appDelegate.feedDetailViewController withFolder:folder];
    }

    if (![folder isEqualToString:@"discover_sites"]) {
        if (!appDelegate.detailViewController.isPhoneOrCompact &&
            !appDelegate.detailViewController.isDuoFullscreenReader) {
            [appDelegate.feedDetailViewController viewWillAppear:NO];
            [appDelegate.feedDetailViewController viewDidAppear:NO];
        }
    }
}

- (NSArray *)allIndexPaths {
    NSMutableArray *array = [NSMutableArray array];
    NSInteger sectionCount = [self numberOfSectionsInTableView:self.feedTitlesTable];

    for (NSInteger section = 0; section < sectionCount; section++) {
        NSInteger rowCount = [self tableView:self.feedTitlesTable numberOfRowsInSection:section];

        for (NSInteger row = 0; row < rowCount; row++) {
            [array addObject:[NSIndexPath indexPathForRow:row inSection:section]];
        }
    }
    
    return array;
}

- (void)selectNextFolderOrFeed {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 0.3 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        [self selectNextUnreadFolderOrFeed];
    });
}

- (BOOL)selectNextUnreadFolderOrFeed {
    NSDictionary *target = [self nextUnreadNavigationTarget];
    NSString *type = target[@"type"];

    if ([type isEqualToString:@"feed"]) {
        NSIndexPath *indexPath = target[@"indexPath"];
        if (indexPath == nil) return NO;

        [self.feedTitlesTable selectRowAtIndexPath:indexPath animated:YES scrollPosition:UITableViewScrollPositionMiddle];
        [self tableView:self.feedTitlesTable didSelectRowAtIndexPath:indexPath];
        return YES;
    } else if ([type isEqualToString:@"folder"]) {
        NSNumber *sectionNumber = target[@"section"];
        if (sectionNumber == nil) return NO;

        NSInteger section = sectionNumber.integerValue;
        [self didSelectSectionHeaderWithTag:section];
        [self scrollToSection:section];
        return YES;
    }

    return NO;
}

- (NSString *)nextUnreadNavigationKind {
    NSString *type = [self nextUnreadNavigationTarget][@"type"];
    return [type isEqualToString:@"folder"] ? @"folder" : @"site";
}

- (NSString *)nextUnreadNavigationTitle {
    return [self nextUnreadNavigationTarget][@"title"];
}

- (UIImage *)nextUnreadNavigationIcon {
    NSDictionary *target = [self nextUnreadNavigationTarget];
    NSString *type = target[@"type"];

    if ([type isEqualToString:@"feed"]) {
        return [self iconForFeedAtIndexPath:target[@"indexPath"]];
    } else if ([type isEqualToString:@"folder"]) {
        NSNumber *sectionNumber = target[@"section"];
        return [self iconForFolderAtSection:sectionNumber.integerValue];
    }

    return nil;
}

- (NSDictionary *)nextUnreadNavigationTarget {
    if (self.lastRowAtIndexPath != nil) {
        return [self nextUnreadFeedNavigationTarget];
    } else {
        return [self nextUnreadFolderNavigationTarget];
    }
}

- (NSDictionary *)nextUnreadFeedNavigationTarget {
    NSArray *indexPaths = [self allIndexPaths];
    if (indexPaths.count == 0) return nil;

    NSIndexPath *currentIndexPath = self.lastRowAtIndexPath;
    NSInteger currentIndex = currentIndexPath ? [indexPaths indexOfObject:currentIndexPath] : NSNotFound;
    if (currentIndex == NSNotFound) {
        currentIndex = -1;
    }

    for (NSInteger offset = 1; offset <= indexPaths.count; offset++) {
        NSInteger nextIndex = (currentIndex + offset) % indexPaths.count;
        NSIndexPath *indexPath = indexPaths[nextIndex];
        if (currentIndexPath != nil && [indexPath isEqual:currentIndexPath]) {
            continue;
        }

        if (![self feedAtIndexPathHasUnreadForNextNavigation:indexPath]) {
            continue;
        }

        NSString *title = [self titleForFeedAtIndexPath:indexPath];
        return @{@"type": @"feed", @"indexPath": indexPath, @"title": title ?: @"Next Site"};
    }

    return nil;
}

- (NSDictionary *)nextUnreadFolderNavigationTarget {
    NSInteger sectionCount = self.feedTitlesTable.numberOfSections;
    if (sectionCount <= 0) return nil;

    NSInteger currentSection = self.lastSection;
    if (currentSection < 0 && self.lastRowAtIndexPath != nil) {
        currentSection = self.lastRowAtIndexPath.section;
    }
    if (currentSection < 0 || currentSection >= sectionCount) {
        currentSection = -1;
    }

    for (NSInteger offset = 1; offset <= sectionCount; offset++) {
        NSInteger section = (currentSection + offset) % sectionCount;
        if (self.lastSection >= 0 && section == self.lastSection) {
            continue;
        }

        if (![self folderAtSectionHasUnreadForNextNavigation:section]) {
            continue;
        }

        NSString *title = [self titleForFolderAtSection:section];
        return @{@"type": @"folder", @"section": @(section), @"title": title ?: @"Next Folder"};
    }

    return nil;
}

- (BOOL)feedAtIndexPathHasUnreadForNextNavigation:(NSIndexPath *)indexPath {
    if (indexPath.section < 0 || indexPath.section >= appDelegate.dictFoldersArray.count) {
        return NO;
    }

    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    NSArray *feedsInFolder = appDelegate.dictFolders[folderName];
    if (indexPath.row < 0 || indexPath.row >= feedsInFolder.count) {
        return NO;
    }

    if ([appDelegate isFolderOrParentCollapsed:folderName]) {
        return NO;
    }

    id feedId = feedsInFolder[indexPath.row];
    NSString *feedIdStr = [appDelegate feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", feedId]];
    if (appDelegate.dictInactiveFeeds[feedIdStr] != nil) {
        return NO;
    }

    if (self.searchFeedIds && ![self.searchFeedIds containsObject:feedIdStr]) {
        return NO;
    }

    return [self feedIdHasUnreadForNextNavigation:feedIdStr];
}

- (BOOL)feedIdHasUnreadForNextNavigation:(NSString *)feedId {
    if (!feedId.length) return NO;

    if (appDelegate.isSavedStoriesIntelligenceMode) {
        return [appDelegate savedStoriesCountForFeed:feedId] > 0 ||
            [appDelegate isSavedFeed:feedId] ||
            [appDelegate isSavedSearch:feedId];
    }

    UnreadCounts *counts = [appDelegate splitUnreadCountForFeed:feedId];
    return [self unreadCountsMatchNextNavigation:counts];
}

- (BOOL)folderAtSectionHasUnreadForNextNavigation:(NSInteger)section {
    if (section < 0 || section >= appDelegate.dictFoldersArray.count) {
        return NO;
    }

    if ([self tableView:self.feedTitlesTable heightForHeaderInSection:section] <= 0.01f) {
        return NO;
    }

    NSString *folderName = appDelegate.dictFoldersArray[section];
    UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:folderName];
    return [self unreadCountsMatchNextNavigation:counts];
}

- (BOOL)unreadCountsMatchNextNavigation:(UnreadCounts *)counts {
    if (counts == nil) return NO;

    if (appDelegate.selectedIntelligence >= 1) {
        return counts.ps > 0;
    } else if (self.viewShowingAllFeeds) {
        return counts.ps + counts.nt + counts.ng > 0;
    } else {
        return counts.ps + counts.nt > 0;
    }
}

- (NSString *)titleForFeedAtIndexPath:(NSIndexPath *)indexPath {
    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    NSArray *feedsInFolder = appDelegate.dictFolders[folderName];
    id feedId = feedsInFolder[indexPath.row];
    NSString *feedIdStr = [appDelegate feedIdWithoutSearchQuery:[NSString stringWithFormat:@"%@", feedId]];
    NSDictionary *feed = appDelegate.dictFeeds[feedIdStr] ?: appDelegate.dictSocialFeeds[feedIdStr];
    NSString *title = feed[@"feed_title"] ?: feed[@"username"] ?: feed[@"title"];

    return title.length ? title : nil;
}

- (NSString *)titleForFolderAtSection:(NSInteger)section {
    NSString *folderName = appDelegate.dictFoldersArray[section];

    if ([folderName isEqualToString:@"dashboard"]) {
        return @"Dashboard";
    } else if ([folderName isEqualToString:@"daily_briefing"]) {
        return @"Daily Briefing";
    } else if ([folderName isEqualToString:@"infrequent"]) {
        return @"Infrequent Site Stories";
    } else if ([folderName isEqualToString:@"everything"]) {
        return @"All Site Stories";
    } else if ([folderName isEqualToString:@"river_global"]) {
        return @"Global Shared Stories";
    } else if ([folderName isEqualToString:@"trending:well_read"]) {
        return @"Widely Read Stories";
    } else if ([folderName isEqualToString:@"trending:long_reads"]) {
        return @"Long Reads";
    } else if ([folderName isEqualToString:@"trending:good_reads"]) {
        return @"Good Reads";
    } else if ([TimelessReadsStore isTimelessFolder:folderName]) {
        return [TimelessReadsStore folderTitleFor:folderName];
    } else if ([folderName isEqualToString:@"river_blurblogs"]) {
        return @"All Shared Stories";
    } else if ([folderName isEqualToString:@"saved_stories"]) {
        return @"Saved Stories";
    } else if ([folderName isEqualToString:@"saved_searches"]) {
        return @"Saved Searches";
    } else if ([folderName isEqualToString:@"read_stories"]) {
        return @"Read Stories";
    } else if ([folderName isEqualToString:@"widget_stories"]) {
        return @"Widget Site Stories";
    }

    return folderName;
}

- (UIImage *)iconForFeedAtIndexPath:(NSIndexPath *)indexPath {
    if (indexPath == nil ||
        indexPath.section < 0 ||
        indexPath.section >= appDelegate.dictFoldersArray.count) {
        return nil;
    }

    NSString *folderName = appDelegate.dictFoldersArray[indexPath.section];
    NSArray *feedsInFolder = appDelegate.dictFolders[folderName];
    if (indexPath.row < 0 || indexPath.row >= feedsInFolder.count) {
        return nil;
    }

    NSString *rawFeedId = [NSString stringWithFormat:@"%@", feedsInFolder[indexPath.row]];
    NSString *feedIdStr = [appDelegate feedIdWithoutSearchQuery:rawFeedId];
    BOOL isSocial = [appDelegate isSocialFeed:feedIdStr];
    BOOL isSaved = [appDelegate isSavedFeed:feedIdStr];

    if (!isSocial && !isSaved) {
        NSDictionary *customIcon = appDelegate.dictFeedIcons[feedIdStr];
        if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
            UIImage *customFeedIcon = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(28, 28)];
            if (customFeedIcon) {
                return customFeedIcon;
            }
        }
    }

    return [appDelegate getFavicon:feedIdStr isSocial:isSocial isSaved:isSaved];
}

- (UIImage *)iconForFolderAtSection:(NSInteger)section {
    if (section < 0 || section >= appDelegate.dictFoldersArray.count) {
        return nil;
    }

    NSString *folderName = appDelegate.dictFoldersArray[section];
    return [appDelegate folderIcon:folderName];
}

- (void)selectNextFeed:(id)sender {
    NSArray *indexPaths = [self allIndexPaths];
    NSIndexPath *indexPath = self.lastRowAtIndexPath;
    NSIndexPath *stopAtIndexPath = indexPath;
    BOOL foundNext;
    
    do {
        foundNext = YES;
        
        if (indexPath == nil) {
            if (self.lastSection < 0) {
                indexPath = indexPaths.firstObject;
            } else {
                indexPath = [NSIndexPath indexPathForRow:0 inSection:self.lastSection];
            }
            
            stopAtIndexPath = indexPath;
        } else {
            NSInteger index = [indexPaths indexOfObject:indexPath];
            
            if (index == NSNotFound) {
                index = -1;
            }
            
            index += 1;
            
            if (index >= indexPaths.count) {
                index = 0;
            }
            
            indexPath = indexPaths[index];
        }
        
        if (sender == nil) {
            NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
            id feedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:indexPath.row];
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
            BOOL isInactive = appDelegate.dictInactiveFeeds[feedIdStr] != nil;
            
            if (isInactive || [appDelegate isFolderOrParentCollapsed:folderName]) {
                foundNext = NO;
            } else {
                FeedTableCell *cell = (FeedTableCell *)[self tableView:feedTitlesTable cellForRowAtIndexPath:indexPath];
                
                if ([cell.reuseIdentifier isEqualToString:@"BlankCellIdentifier"]) {
                    foundNext = NO;
                } else {
                    BOOL hasUnread = cell.positiveCount > 0 || cell.neutralCount > 0 || cell.negativeCount > 0;
                    
                    if (!hasUnread) {
                        foundNext = NO;
                    }
                }
            }
        }
    } while (!foundNext && ![indexPath isEqual:stopAtIndexPath]);
    
    [self.feedTitlesTable selectRowAtIndexPath:indexPath animated:YES scrollPosition:UITableViewScrollPositionMiddle];
    [self tableView:self.feedTitlesTable didSelectRowAtIndexPath:indexPath];
}

- (void)selectPreviousFeed:(id)sender {
    NSArray *indexPaths = [self allIndexPaths];
    NSIndexPath *indexPath = self.lastRowAtIndexPath;
    
    if (indexPath == nil) {
        if (self.lastSection < 0) {
            indexPath = indexPaths.firstObject;
        } else {
            indexPath = [NSIndexPath indexPathForRow:0 inSection:self.lastSection];
        }
    }
    
    NSInteger index = [indexPaths indexOfObject:indexPath];
    
    if (index == NSNotFound) {
        index = 0;
    }
    
    index -= 1;
    
    if (index < 0) {
        index = indexPaths.count - 1;
    }
    
    indexPath = indexPaths[index];
    
    [self.feedTitlesTable selectRowAtIndexPath:indexPath animated:YES scrollPosition:UITableViewScrollPositionMiddle];
    [self tableView:self.feedTitlesTable didSelectRowAtIndexPath:indexPath];
}

- (void)selectNextFolder:(id)sender {
    NSInteger section = self.lastSection;
    NSInteger stopAtSection = section;
    BOOL foundNext;

    do {
        foundNext = YES;

        if (section < self.feedTitlesTable.numberOfSections - 1) {
            section += 1;
        } else {
            section = 0;
        }

        NSString *folderName = appDelegate.dictFoldersArray[section];
        UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:folderName];
        BOOL hasUnread = counts.ps > 0 || counts.nt > 0;

        if (!hasUnread) {
            foundNext = NO;
        }
    } while (!foundNext && section != stopAtSection);

    [self didSelectSectionHeaderWithTag:section];
    [self scrollToSection:section];
}

- (void)selectPreviousFolder:(id)sender {
    NSInteger section = self.lastSection;
    NSInteger stopAtSection = section;
    BOOL foundNext;

    do {
        foundNext = YES;

        if (section > 0) {
            section -= 1;
        } else {
            section = self.feedTitlesTable.numberOfSections - 1;
        }

        NSString *folderName = appDelegate.dictFoldersArray[section];
        UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:folderName];
        BOOL hasUnread = counts.ps > 0 || counts.nt > 0;

        if (!hasUnread) {
            foundNext = NO;
        }
    } while (!foundNext && section != stopAtSection);

    [self didSelectSectionHeaderWithTag:section];
    [self scrollToSection:section];
}

- (void)selectDashboard:(id)sender {
    [self didSelectSectionHeaderWithTag:NewsBlurTopSectionDashboard];
}

- (void)selectEverything:(id)sender {
    [self didSelectSectionHeaderWithTag:NewsBlurTopSectionAllStories];
}

- (void)selectWidgetStories {
    NSInteger tag = [appDelegate.dictFoldersArray indexOfObject:self.appDelegate.widgetFolder];
    
    if (tag != NSNotFound) {
        [self didSelectSectionHeaderWithTag:tag];
    }
}

- (void)selectFolder:(NSString *)folder {
    NSInteger tag = [appDelegate.dictFoldersArray indexOfObject:folder];
    
    if (tag != NSNotFound) {
        [self didSelectSectionHeaderWithTag:tag];
        [self scrollToSection:tag];
    }
}

- (void)selectFeed:(NSString *)feedId inFolder:(NSString *)folder {
    NSInteger section = [appDelegate.dictFoldersArray indexOfObject:folder];
    NSArray *feedsInFolder = [appDelegate.dictFolders objectForKey:folder];
    
    if (section != NSNotFound) {
        for (NSInteger row = 0; row < feedsInFolder.count; row++) {
            id thisFeedId = [feedsInFolder objectAtIndex:row];
            NSString *thisFeedIdStr = [NSString stringWithFormat:@"%@", thisFeedId];
            
            if ([thisFeedIdStr isEqualToString:feedId]) {
                NSIndexPath *indexPath = [NSIndexPath indexPathForRow:row inSection:section];
                
                [self expandFolderIfNecessary:folder];
                [feedTitlesTable selectRowAtIndexPath:indexPath animated:YES scrollPosition:UITableViewScrollPositionMiddle];
                [self tableView:feedTitlesTable didSelectRowAtIndexPath:indexPath];
            }
        }
    }
}

- (void)scrollToSection:(NSInteger)section {
    NSIndexPath *indexPath = [NSIndexPath indexPathForRow:0 inSection:section];
    
    if ([self.feedTitlesTable numberOfRowsInSection:section] > 0) {
        [self.feedTitlesTable scrollToRowAtIndexPath:indexPath atScrollPosition:UITableViewScrollPositionMiddle animated:YES];
    }
}

#pragma mark - MCSwipeTableViewCellDelegate

// When the user starts swiping the cell this method is called
- (void)swipeTableViewCellDidStartSwiping:(MCSwipeTableViewCell *)cell {
//    NSLog(@"Did start swiping the cell!");
}

// When the user is dragging, this method is called and return the dragged percentage from the border
- (void)swipeTableViewCell:(MCSwipeTableViewCell *)cell didSwipWithPercentage:(CGFloat)percentage {
//    NSLog(@"Did swipe with percentage : %f", percentage);
}

- (void)swipeTableViewCell:(MCSwipeTableViewCell *)cell didEndSwipingSwipingWithState:(MCSwipeTableViewCellState)state mode:(MCSwipeTableViewCellMode)mode {
    if (!GesturePreferences.feedsEnabled ||
        (state != MCSwipeTableViewCellState1 && state != MCSwipeTableViewCellState3)) return;
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSIndexPath *indexPath = [self.feedTitlesTable indexPathForCell:cell];
    if (!indexPath || indexPath.section >= appDelegate.dictFoldersArray.count) return;
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
    if (indexPath.row >= [appDelegate.dictFolders[folderName] count]) return;
    NSString *feedId = [NSString stringWithFormat:@"%@",
                        [[appDelegate.dictFolders objectForKey:folderName]
                         objectAtIndex:indexPath.row]];
    feedId = [appDelegate feedIdWithoutSearchQuery:feedId];
    
    NSString *swipe = state == MCSwipeTableViewCellState1 ? GesturePreferences.feedRightAction : GesturePreferences.feedLeftAction;
    if (![swipe isEqualToString:@"read"]) {
        
        if (indexPath.section == 1) {
            // Profile
            NSDictionary *feed = [appDelegate.dictSocialFeeds objectForKey:feedId];
            appDelegate.activeUserProfileId = [NSString stringWithFormat:@"%@", [feed objectForKey:@"user_id"]];
            appDelegate.activeUserProfileName = [NSString stringWithFormat:@"%@", [feed objectForKey:@"username"]];
            [appDelegate showUserProfileModal:cell];
        } else {
            if ([swipe isEqualToString:@"notifications"]) {
                [appDelegate openNotificationsWithFeed:feedId sender:cell];
            } else if ([swipe isEqualToString:@"statistics"]) {
                [appDelegate openStatisticsWithFeed:feedId sender:cell];
            } else {
                // Train
                appDelegate.storiesCollection.activeFeed = [appDelegate.dictFeeds objectForKey:feedId];
                [appDelegate openTrainSiteWithFeedLoaded:NO from:cell];
            }
        }
    } else {
        // Mark read
        [self markFeedRead:feedId cutoffDays:0];
        if ([preferences boolForKey:@"show_feeds_after_being_read"]) {
            [self.stillVisibleFeeds setObject:indexPath forKey:feedId];
        }
        [self.feedTitlesTable beginUpdates];
        [self.feedTitlesTable reloadRowsAtIndexPaths:@[indexPath]
                                    withRowAnimation:UITableViewRowAnimationFade];
        [self.feedTitlesTable endUpdates];
        
        [self refreshHeaderCounts];
    }
}

#pragma mark -
#pragma mark Mark Feeds as read

- (void)markFeedRead:(NSString *)feedId cutoffDays:(NSInteger)days {
    [self markFeedsRead:@[feedId] cutoffDays:days];
}

- (void)markFeedsRead:(NSArray *)feedIds cutoffDays:(NSInteger)days {
    // FeedsObjCViewController.m asks first when the mark reaches teammates, whatever the confirmation preference
    // says, and marks once they agree (TeamMarkRead.swift). Any other mark is sent as it always was.
    BOOL asked = [TeamMarkRead askBeforeMarkingFeedIds:feedIds wholeSites:days == 0 confirmed:^{
        [self markFeedsReadWithoutAsking:feedIds cutoffDays:days];
        [self reloadFeedTitlesTable];
        [self refreshHeaderCounts];
    }];
    if (asked) return;
    [self markFeedsReadWithoutAsking:feedIds cutoffDays:days];
}

- (void)markFeedsReadWithoutAsking:(NSArray *)feedIds cutoffDays:(NSInteger)days {
    if (feedIds.count == 1 && ([feedIds.firstObject isEqual:@"dashboard"] || [feedIds.firstObject isEqual:@"everything"] || [feedIds.firstObject isEqual:@"infrequent"])) {
        [self markEverythingReadWithDays:days infrequent:[feedIds.firstObject isEqual:@"infrequent"]];
        return;
    }
    NSString *teamTitle = [TeamMarkRead titleForFeedIds:feedIds];
    
    NSString *account = [appDelegate.activeUsername copy] ?: @"";
    NSString *host = [appDelegate.url copy] ?: @"";
    NSTimeInterval cutoffTimestamp = [[NSDate date] timeIntervalSince1970];
    cutoffTimestamp -= (days * 60*60*24);
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_feed_as_read",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:feedIds forKey:@"feed_id"];
    if (days) {
        [params setObject:[NSNumber numberWithInteger:cutoffTimestamp]
                       forKey:@"cutoff_timestamp"];
    }
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:account host:host];
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        [self finishMarkAllAsRead:params];
        // FeedsObjCViewController.m offers Undo when the mark reached teammates (TeamMarkRead.swift).
        [TeamMarkRead showNoticeAfterMark:responseObject scope:(days ? TeamMarkRead.scopeSome : TeamMarkRead.scopeAll) title:teamTitle];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        [self requestFailedMarkStoryRead:error withParams:params];
    }];
    
    if (!days) {
        for (NSString *feedId in feedIds) {
            [appDelegate markFeedAllRead:feedId];
        }
    } else {
        //        [self showRefreshNotifier];
    }
    
    [self resetRowHeights];
}

- (void)markEverythingReadWithDays:(NSInteger)days {
    [self markEverythingReadWithDays:days infrequent:NO];
}

- (void)markEverythingReadWithDays:(NSInteger)days infrequent:(BOOL)infrequent {
    BOOL infrequentList = infrequent || [appDelegate.storiesCollection.activeFolder isEqualToString:@"infrequent"];
    NSString *teamTitle = [TeamMarkRead titleForFeedIds:@[infrequentList ? @"infrequent" : @"everything"]];
    NSString *account = [appDelegate.activeUsername copy] ?: @"";
    NSString *host = [appDelegate.url copy] ?: @"";
    NSArray *feedIds = [appDelegate allFeedIds];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_all_as_read",
                           self.appDelegate.url];

    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[NSNumber numberWithInteger:days]
               forKey:@"days"];

    if (infrequent || [appDelegate.storiesCollection.activeFolder isEqualToString:@"infrequent"]) {
        NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
        NSString *infrequent = [NSString stringWithFormat:@"%ld", (long)[prefs integerForKey:@"infrequent_stories_per_month"]];
        [params setObject:infrequent forKey:@"infrequent"];
    }

    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [[StoryFirstPageCache shared] invalidateSnapshotsForAccount:account host:host];
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        [self finishMarkAllAsRead:params];
        // FeedsObjCViewController.m offers Undo when the mark reached teammates (TeamMarkRead.swift).
        [TeamMarkRead showNoticeAfterMark:responseObject
                                    scope:(days || infrequentList ? TeamMarkRead.scopeSome : TeamMarkRead.scopeEverything)
                                    title:teamTitle];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (![(self.appDelegate.activeUsername ?: @"") isEqualToString:account] ||
            ![(self.appDelegate.url ?: @"") isEqualToString:host]) return;
        [self requestFailedMarkStoryRead:error withParams:params];
    }];
    
    if (!days) {
        for (NSString *feedId in feedIds) {
            [appDelegate markFeedAllRead:feedId];
        }
        [self reloadFeedTitlesTable];
    } else {
        [self resetRowHeights];
        //        [self showRefreshNotifier];
    }
}

- (void)markVisibleStoriesRead {
    // FeedsObjCViewController.m: marking the visible stories read marks them read for teammates on shared team sites,
    // so it asks first when it reaches them (TeamMarkRead.swift), and nothing changes until they agree.
    BOOL asked = [TeamMarkRead askBeforeMarkingStoriesOfFeedIds:[TeamMarkRead visibleUnreadFeedIds] confirmed:^{
        [self markVisibleStoriesReadWithoutAsking];
    }];
    if (asked) return;
    [self markVisibleStoriesReadWithoutAsking];
}

- (void)markVisibleStoriesReadWithoutAsking {
    NSDictionary *feedsStories = [appDelegate markVisibleStoriesRead];
    if (appDelegate.storiesCollection.storyLocationsCount > 0) {
        NSIndexSet *allLocations = [NSIndexSet indexSetWithIndexesInRange:NSMakeRange(0, (NSUInteger)appDelegate.storiesCollection.storyLocationsCount)];
        [appDelegate.feedDetailViewController refreshVisibleReadStateForStoryLocations:allLocations];
    }
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_feed_stories_as_read",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[feedsStories JSONRepresentation] forKey:@"feeds_stories"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishMarkAllAsRead:params];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self requestFailedMarkStoryRead:error withParams:params];
    }];
}

- (void)requestFailedMarkStoryRead:(NSError *)error withParams:(NSDictionary *)params {
    [appDelegate markStoriesRead:[params objectForKey:@"stories"]
                         inFeeds:[params objectForKey:@"feed_id"]
                 cutoffTimestamp:[[params objectForKey:@"cutoff_timestamp"] integerValue]];
    [self showOfflineNotifier];
    self.isOffline = YES;
    [self reloadFeedTitlesTable];
}

- (void)finishMarkAllAsRead:(NSDictionary *)params {
    // This seems fishy post-ASI rewrite. This needs to know about a cutoff timestamp which it is never given.
    self.isOffline = NO;
    
    if ([[params objectForKey:@"cutoff_timestamp"] integerValue]) {
        id feed;
        if ([[params objectForKey:@"feed_id"] count] == 1) {
            feed = [[params objectForKey:@"feed_id"] objectAtIndex:0];
        }
        [self refreshFeedList:feed];
    } else if ([params objectForKey:@"feed_id"]) {
        [appDelegate markFeedReadInCache:[params objectForKey:@"feed_id"]];
    }
    
    [appDelegate.storyPagesViewController reloadWidget];
}

#pragma mark - Table Actions

// FeedsObjCViewController.m redraws an existing folder header in place so toggling collapse
// never tears down or stretches Mac Catalyst sidebar section headers.
- (void)crossfadeFolderHeaderInSection:(NSInteger)section {
    FolderTitleView *header = self.folderTitleViews[@(section)];
    if (!header) {
        return;
    }
    if (ReaderMotion.reduceMotion || header.window == nil) {
        [header setNeedsDisplay];
        return;
    }
    [UIView transitionWithView:header
                      duration:0.18
                       options:UIViewAnimationOptionTransitionCrossDissolve | UIViewAnimationOptionAllowUserInteraction
                    animations:^{
                        [header setNeedsDisplay];
                        [header.layer displayIfNeeded];
                    }
                    completion:nil];
}

// FeedsObjCViewController.m collects row index paths for affected sections so folder collapse
// and expand can update rows without calling reloadSections: on headers.
- (NSArray<NSIndexPath *> *)rowIndexPathsInSections:(NSIndexSet *)sections {
    NSMutableArray<NSIndexPath *> *indexPaths = [NSMutableArray array];
    NSInteger sectionCount = [self.feedTitlesTable numberOfSections];
    [sections enumerateIndexesUsingBlock:^(NSUInteger section, BOOL *stop) {
        if ((NSInteger)section >= sectionCount) {
            return;
        }
        NSInteger rowCount = [self.feedTitlesTable numberOfRowsInSection:(NSInteger)section];
        for (NSInteger row = 0; row < rowCount; row++) {
            [indexPaths addObject:[NSIndexPath indexPathForRow:row inSection:(NSInteger)section]];
        }
    }];
    return indexPaths;
}

- (void)didCollapseFolder:(UIButton *)button {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];

    NSString *folderName = appDelegate.dictFoldersArray[button.tag];
    NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@", folderName];
    bool isFolderCollapsed = [userPreferences boolForKey:collapseKey];
    
    if (isFolderCollapsed) {
        // Expand folder
        [userPreferences setBool:NO forKey:collapseKey];
    } else {
        // Collapse folder
        [userPreferences setBool:YES forKey:collapseKey];
    }
    [userPreferences synchronize];
    appDelegate.collapsedFolders = nil;
    
    [self resetRowHeights];
    NSMutableIndexSet *affectedSections = [NSMutableIndexSet indexSetWithIndex:button.tag];
    for (NSInteger i = 0; i < (NSInteger)appDelegate.dictFoldersArray.count; i++) {
        NSString *candidate = appDelegate.dictFoldersArray[i];
        if ([[self parentTitlesForFolderTitle:candidate] containsObject:folderName]) {
            [affectedSections addIndex:i];
        }
    }
    NSArray<NSIndexPath *> *rowPaths = [self rowIndexPathsInSections:affectedSections];
    [self.feedTitlesTable beginUpdates];
    if (rowPaths.count > 0) {
        [self.feedTitlesTable reloadRowsAtIndexPaths:rowPaths
                                    withRowAnimation:UITableViewRowAnimationFade];
    }
    [self.feedTitlesTable endUpdates];

    [self crossfadeFolderHeaderInSection:button.tag];
    if ([FeedListLayout isCards] && [FeedListLayout isUserFolder:folderName]) {
        // FeedsObjCViewController.m redraws sibling and parent headers in the same card so
        // rounded card foot corners stay accurate without calling reloadSections:.
        NSString *topFolder = [FeedListLayout topFolderOf:folderName];
        for (NSInteger i = 0; i < (NSInteger)appDelegate.dictFoldersArray.count; i++) {
            if (i == button.tag) continue;
            NSString *candidate = appDelegate.dictFoldersArray[i];
            if ([FeedListLayout isUserFolder:candidate] &&
                [[FeedListLayout topFolderOf:candidate] isEqualToString:topFolder]) {
                [self crossfadeFolderHeaderInSection:i];
            }
        }
    }

    if (isFolderCollapsed) {
        dispatch_async(dispatch_get_main_queue(), ^{
            NSMutableArray *rows = [NSMutableArray array];
            for (UITableViewCell *cell in self.feedTitlesTable.visibleCells) {
                NSIndexPath *path = [self.feedTitlesTable indexPathForCell:cell];
                if (path && [affectedSections containsIndex:path.section]) [rows addObject:cell.contentView];
            }
            [ReaderMotion cascade:rows];
        });
    }
    [self updateAllStoriesCollapseButton];
}

- (BOOL)anyFolderExpanded {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    for (NSString *folderName in appDelegate.dictFoldersArray) {
        // Skip special folders that don't have collapse functionality
        if ([folderName isEqualToString:@"dashboard"] ||
            [folderName isEqualToString:@"discover_sites"] ||
            [folderName isEqualToString:@"everything"] ||
            [folderName isEqualToString:@"infrequent"] ||
            [folderName isEqualToString:@"daily_briefing"] ||
            [folderName isEqualToString:@"saved_stories"] ||
            [folderName isEqualToString:@"saved_searches"] ||
            [folderName isEqualToString:@"read_stories"] ||
            [folderName isEqualToString:@"interactions"] ||
            [folderName isEqualToString:@"river_global"] ||
            [folderName isEqualToString:@"river_blurblogs"] ||
            [folderName hasPrefix:@"trending:"] ||
            [folderName isEqualToString:@"widget_stories"]) {
            continue;
        }

        NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@", folderName];
        if (![userPreferences boolForKey:collapseKey]) {
            return YES;
        }
    }
    return NO;
}

- (void)didToggleAllFolders:(UIButton *)button {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    BOOL shouldCollapse = [self anyFolderExpanded];
    NSMutableIndexSet *sectionsToReload = [NSMutableIndexSet indexSet];

    for (NSInteger i = 0; i < appDelegate.dictFoldersArray.count; i++) {
        NSString *folderName = appDelegate.dictFoldersArray[i];
        // Skip special folders that don't have collapse functionality
        if ([folderName isEqualToString:@"dashboard"] ||
            [folderName isEqualToString:@"discover_sites"] ||
            [folderName isEqualToString:@"everything"] ||
            [folderName isEqualToString:@"infrequent"] ||
            [folderName isEqualToString:@"daily_briefing"] ||
            [folderName isEqualToString:@"saved_stories"] ||
            [folderName isEqualToString:@"saved_searches"] ||
            [folderName isEqualToString:@"read_stories"] ||
            [folderName isEqualToString:@"interactions"] ||
            [folderName isEqualToString:@"river_global"] ||
            [folderName isEqualToString:@"river_blurblogs"] ||
            [folderName hasPrefix:@"trending:"] ||
            [folderName isEqualToString:@"widget_stories"]) {
            continue;
        }

        NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@", folderName];
        [userPreferences setBool:shouldCollapse forKey:collapseKey];
        [sectionsToReload addIndex:i];
    }
    [userPreferences synchronize];
    appDelegate.collapsedFolders = nil;

    [self resetRowHeights];
    NSArray<NSIndexPath *> *rowPaths = [self rowIndexPathsInSections:sectionsToReload];
    [self.feedTitlesTable beginUpdates];
    if (rowPaths.count > 0) {
        [self.feedTitlesTable reloadRowsAtIndexPaths:rowPaths
                                    withRowAnimation:UITableViewRowAnimationFade];
    }
    [self.feedTitlesTable endUpdates];

    [sectionsToReload enumerateIndexesUsingBlock:^(NSUInteger section, BOOL *stop) {
        [self crossfadeFolderHeaderInSection:(NSInteger)section];
    }];
    [self crossfadeFolderHeaderInSection:NewsBlurTopSectionAllStories];

    if (!shouldCollapse) {
        dispatch_async(dispatch_get_main_queue(), ^{
            NSMutableArray *rows = [NSMutableArray array];
            for (UITableViewCell *cell in self.feedTitlesTable.visibleCells) {
                NSIndexPath *path = [self.feedTitlesTable indexPathForCell:cell];
                if (path && [sectionsToReload containsIndex:path.section]) [rows addObject:cell.contentView];
            }
            [ReaderMotion cascade:rows];
        });
    }
}

- (void)updateAllStoriesCollapseButton {
    [self crossfadeFolderHeaderInSection:NewsBlurTopSectionAllStories];
}

- (void)expandFolderIfNecessary:(NSString *)folderName {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@", folderName];
    bool isFolderCollapsed = [userPreferences boolForKey:collapseKey];
    
    if (isFolderCollapsed) {
        // Expand folder
        [userPreferences setBool:NO forKey:collapseKey];
        [userPreferences synchronize];
        appDelegate.collapsedFolders = nil;
        
        [self resetRowHeights];
        
        NSInteger tag = [appDelegate.dictFoldersArray indexOfObject:folderName];
        if (tag == NSNotFound) {
            [self updateAllStoriesCollapseButton];
            return;
        }

        NSMutableIndexSet *affectedSections = [NSMutableIndexSet indexSetWithIndex:tag];
        for (NSInteger i = 0; i < (NSInteger)appDelegate.dictFoldersArray.count; i++) {
            NSString *candidate = appDelegate.dictFoldersArray[i];
            if ([[self parentTitlesForFolderTitle:candidate] containsObject:folderName]) {
                [affectedSections addIndex:i];
            }
        }
        NSArray<NSIndexPath *> *rowPaths = [self rowIndexPathsInSections:affectedSections];
        
        [self.feedTitlesTable beginUpdates];
        if (rowPaths.count > 0) {
            [self.feedTitlesTable reloadRowsAtIndexPaths:rowPaths
                                        withRowAnimation:UITableViewRowAnimationFade];
        }
        [self.feedTitlesTable endUpdates];

        [self crossfadeFolderHeaderInSection:tag];
        if ([FeedListLayout isCards] && [FeedListLayout isUserFolder:folderName]) {
            NSString *topFolder = [FeedListLayout topFolderOf:folderName];
            for (NSInteger i = 0; i < (NSInteger)appDelegate.dictFoldersArray.count; i++) {
                if (i == tag) continue;
                NSString *candidate = appDelegate.dictFoldersArray[i];
                if ([FeedListLayout isUserFolder:candidate] &&
                    [[FeedListLayout topFolderOf:candidate] isEqualToString:topFolder]) {
                    [self crossfadeFolderHeaderInSection:i];
                }
            }
        }
        [self updateAllStoriesCollapseButton];
    }
}

- (BOOL)isFeedVisible:(id)feedId {
    if (![feedId isKindOfClass:[NSString class]]) {
        feedId = [NSString stringWithFormat:@"%@",feedId];
    }

    // Try feeds are always visible; Timeless theme rows follow the Show Timeless Reads preference
    if ([feedId isEqualToString:self.appDelegate.tryFeedFeedId]) {
        return YES;
    }
    if ([TimelessReadsStore isTimelessThemeFeedID:feedId]) {
        return [self.appDelegate isTimelessReadsVisible];
    }

    NSDictionary *unreadCounts = self.appDelegate.dictUnreadCounts[feedId];
    NSIndexPath *stillVisible = self.stillVisibleFeeds[feedId];
    if (!stillVisible && self.appDelegate.isSavedStoriesIntelligenceMode) {
        return [self.appDelegate savedStoriesCountForFeed:feedId] > 0 || [self.appDelegate isSavedFeed:feedId] || [self.appDelegate isSavedSearch:feedId];
    } else if (!stillVisible && [self.appDelegate isSavedSearch:feedId]) {
        return YES;
    } else if (!stillVisible &&
        appDelegate.selectedIntelligence >= 1 &&
        [[unreadCounts objectForKey:@"ps"] intValue] <= 0) {
        return NO;
    } else if (!stillVisible &&
               !self.viewShowingAllFeeds &&
               ([[unreadCounts objectForKey:@"ps"] intValue] <= 0 &&
                [[unreadCounts objectForKey:@"nt"] intValue] <= 0)) {
        return NO;
    } else if (!stillVisible &&
               !self.viewShowingAllFeeds &&
               appDelegate.dictInactiveFeeds[feedId] != nil) {
        return NO;
    }

    return YES;
}

- (void)changeToAllMode {
    [self.intelligenceControl setSelectedSegmentIndex:0];
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    [userPreferences setInteger:-1 forKey:@"selectedIntelligence"];
    [userPreferences synchronize];
}

- (void)selectPreviousIntelligence:(id)sender {
    NSInteger selectedSegmentIndex = intelligenceControl.selectedSegmentIndex;
    if (selectedSegmentIndex <= 0)
        return;
    [intelligenceControl setSelectedSegmentIndex:selectedSegmentIndex - 1];
    [self selectIntelligence];
}

- (void)selectNextIntelligence:(id)sender {
    NSInteger selectedSegmentIndex = intelligenceControl.selectedSegmentIndex;
    if (selectedSegmentIndex >= intelligenceControl.numberOfSegments - 1)
        return;
    [intelligenceControl setSelectedSegmentIndex:selectedSegmentIndex + 1];
    [self selectIntelligence];
}

- (IBAction)selectIntelligence {
    NSInteger selectedSegmentIndex = self.intelligenceControl.selectedSegmentIndex;
    NSInteger previousSegmentIndex = self.viewShowingAllFeeds ? 0 : appDelegate.selectedIntelligence + 1;
    if (selectedSegmentIndex == previousSegmentIndex) return;
    [self updateVerticalFeedToolbarSelection];
    [self updateIntelligenceControlForOrientation:UIInterfaceOrientationUnknown];
    NSIndexPath *topRow = self.feedTitlesTable.indexPathsForVisibleRows.firstObject;
    self.stillVisibleFeeds = [NSMutableDictionary dictionary];
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    if (selectedSegmentIndex == 0) {
        [userPreferences setInteger:-1 forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        self.viewShowingAllFeeds = YES;
        [appDelegate setSelectedIntelligence:0];
    } else if (selectedSegmentIndex == 1) {
        [userPreferences setInteger:0 forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        self.viewShowingAllFeeds = NO;
        [appDelegate setSelectedIntelligence:0];
    } else if (selectedSegmentIndex == 2) {
        [userPreferences setInteger:1 forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        self.viewShowingAllFeeds = NO;
        [appDelegate setSelectedIntelligence:1];
    } else {
        [userPreferences setInteger:2 forKey:@"selectedIntelligence"];
        [userPreferences synchronize];
        
        self.viewShowingAllFeeds = NO;
        [appDelegate setSelectedIntelligence:2];
    }
    
    if (self.feedTitlesTable.decelerating) {
        // FeedsObjCViewController.m halts residual scroll momentum so an explicit filter switch still cascades.
        [self.feedTitlesTable setContentOffset:self.feedTitlesTable.contentOffset animated:NO];
    }
    [[ReaderMotion session:self] reset];
    [self calculateFeedLocations];
    [self reloadFeedTitlesTable];

    NSIndexPath *newMiddleRow = nil;
    if (topRow && topRow.section < self.feedTitlesTable.numberOfSections) {
        if ([self.feedTitlesTable numberOfRowsInSection:topRow.section] == 0) {
            newMiddleRow = self.feedTitlesTable.indexPathsForVisibleRows.firstObject;
        } else {
            newMiddleRow = [NSIndexPath indexPathForRow:0 inSection:topRow.section];
        }
    }
    if (newMiddleRow) {
        [self.feedTitlesTable scrollToRowAtIndexPath:newMiddleRow
                                    atScrollPosition:UITableViewScrollPositionTop
                                            animated:NO];
    }
    for (UITableViewCell *cell in self.feedTitlesTable.visibleCells) {
        [cell setNeedsDisplay];
    }
    [ReaderMotion presentFeedRows:self.feedTitlesTable owner:self];
    [self presentIntelligenceFilterCalloutForSegment:selectedSegmentIndex previousSegment:previousSegmentIndex];
    [self showExplainerOnEmptyFeedlist];
    
//    if (!self.isPhone) {
//        FeedDetailViewController *storiesModule = self.appDelegate.activitiesViewController.storiesModule;
//
//        storiesModule.storiesCollection.feedPage = 0;
//        storiesModule.storiesCollection.storyCount = 0;
//        storiesModule.pageFinished = NO;
//        [storiesModule.storiesCollection calculateStoryLocations];
//        [storiesModule reloadData];
//    }
}

- (void)presentIntelligenceFilterCalloutForSegment:(NSInteger)segment previousSegment:(NSInteger)previousSegment {
    // FeedsObjCViewController.m announces the active filter with IntelligenceFilterCalloutView.swift (Liquid Ink Stamp + live count).
    NSString *title;
    NSString *countText = nil;
    if (segment == 0) {
        title = [NBLocalization text:@"All Site Stories"];
        if (appDelegate.dictFeeds != nil) {
            NSInteger siteCount = 0;
            for (id feedId in appDelegate.dictFeeds) {
                if (appDelegate.dictInactiveFeeds[feedId] == nil) {
                    siteCount += 1;
                }
            }
            NSString *word = [[NBLocalization text:(siteCount == 1 ? @"Site" : @"Sites")] localizedLowercaseString];
            countText = [NSString stringWithFormat:@"%@ %@", [NBLocalization formattedCount:siteCount], word];
        }
    } else if (segment == 1) {
        title = [NBLocalization text:@"Unread Stories"];
        if (appDelegate.dictUnreadCounts != nil) {
            UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:@"everything"];
            NSInteger totalUnread = MAX(0, counts.nt) + MAX(0, counts.ps);
            countText = [NBLocalization formattedCount:totalUnread];
        }
    } else if (segment == 2) {
        title = [NBLocalization text:@"Focus Stories"];
        if (appDelegate.dictUnreadCounts != nil) {
            UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:@"everything"];
            countText = [NBLocalization formattedCount:MAX(0, counts.ps)];
        }
    } else {
        title = [NBLocalization text:@"Saved Stories"];
        if (appDelegate.savedStoriesCount > 0 || appDelegate.dictSavedStoryTags != nil) {
            countText = [NBLocalization formattedCount:MAX(0, appDelegate.savedStoriesCount)];
        }
    }
    [IntelligenceFilterCalloutView presentSegment:segment
                                  previousSegment:previousSegment
                                            title:title
                                        countText:countText
                                           inView:self.view
                                    anchorControl:self.intelligenceControl
                                          toolbar:self.feedViewToolbar];
}

- (void)showExplainerOnEmptyFeedlist {
    NSInteger intelligenceLevel = [appDelegate selectedIntelligence];
    if (intelligenceLevel > 0) {
        BOOL hasFocusStory = NO;
        for (id feedId in appDelegate.dictUnreadCounts) {
            NSDictionary *unreadCounts = [appDelegate.dictUnreadCounts objectForKey:feedId];
            if ([[unreadCounts objectForKey:@"ps"] intValue] > 0) {
                hasFocusStory = YES;
                break;
            }
        }
        if (!hasFocusStory) {
            self.noFocusMessage.hidden = NO;
        } else {
            self.noFocusMessage.hidden = YES;
        }
    } else {
        self.noFocusMessage.hidden = YES;
    }
    
    if (appDelegate.isSavedStoriesIntelligenceMode) {
        self.noFocusLabel.text = [NBLocalization text:@"You have no saved stories."];
    } else {
        self.noFocusLabel.text = [NBLocalization text:@"You have no unread stories in Focus mode."];
    }
}

- (void)redrawUnreadCounts {
    FeedTableCell *cell = (FeedTableCell *)[self.feedTitlesTable
                           cellForRowAtIndexPath:self.currentRowAtIndexPath];
    if (cell) {
        NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:self.currentRowAtIndexPath.section];
        
        if ([folderName isEqualToString:@"saved_searches"]) {
            return;
        }
        
        id feedId = [[appDelegate.dictFolders objectForKey:folderName] objectAtIndex:self.currentRowAtIndexPath.row];
        NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
        NSDictionary *unreadCounts = [appDelegate.dictUnreadCounts objectForKey:feedIdStr];
        if (![cell respondsToSelector:@selector(setPositiveCount:)]) return;
        [cell setPositiveCount:[[unreadCounts objectForKey:@"ps"] intValue]];
        [cell setNeutralCount:[[unreadCounts objectForKey:@"nt"] intValue]];
        [cell setNegativeCount:[[unreadCounts objectForKey:@"ng"] intValue]];
    } else {
        [self reloadFeedTitlesTable];
    }
}

- (void)resetupGestures {
    while ([self.feedTitlesTable dequeueReusableCellWithIdentifier:@"FeedCellIdentifier"]) {}
    [self reloadFeedTitlesTable];
}

- (void)calculateFeedLocations {
    self.activeFeedLocations = [NSMutableDictionary dictionary];
    self.visibleFolders = [NSMutableDictionary dictionary];
    [self resetCardLayoutCache];
    
    for (NSString *folderName in appDelegate.dictFoldersArray) {
        if ([folderName isEqualToString:@"river_global"]) continue;
        if ([folderName hasPrefix:@"trending:"]) continue;
        NSArray *folder = [appDelegate.dictFolders objectForKey:folderName];
        NSMutableArray *feedLocations = [NSMutableArray array];
        for (int f = 0; f < [folder count]; f++) {
            id feedId = [folder objectAtIndex:f];
            if ([self isFeedVisible:feedId]) {
                NSNumber *location = [NSNumber numberWithInt:f];
                [feedLocations addObject:location];
                if (![[self.visibleFolders objectForKey:folderName] boolValue]) {
                    [self.visibleFolders setObject:[NSNumber numberWithBool:YES] forKey:folderName];
                }
            }
        }
        [self.activeFeedLocations setObject:feedLocations forKey:folderName];
    }
}

+ (int)computeMaxScoreForFeed:(NSDictionary *)feed {
    int maxScore = -2;
    if ([[feed objectForKey:@"ng"] intValue] > 0) maxScore = -1;
    if ([[feed objectForKey:@"nt"] intValue] > 0) maxScore = 0;
    if ([[feed objectForKey:@"ps"] intValue] > 0) maxScore = 1;
    return maxScore;
}

#pragma mark -
#pragma mark Favicons


- (void)loadFavicons {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/favicons",
                           self.appDelegate.url];

    [appDelegate GET:urlString parameters:nil target:self success:@selector(saveAndDrawFavicons:) failure:@selector(requestFailed:)];
}

- (void)loadAvatars {
    dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0ul);
    dispatch_async(queue, ^{
        for (NSString *feed_id in [self.appDelegate.dictSocialFeeds allKeys]) {
            NSDictionary *feed = [self.appDelegate.dictSocialFeeds objectForKey:feed_id];
            NSURL *imageURL = [NSURL URLWithString:[feed objectForKey:@"photo_url"]];
            NSData *imageData = [NSData dataWithContentsOfURL:imageURL];
            if (!imageData) continue;
            UIImage *faviconImage = [UIImage imageWithData:imageData];
            if (!faviconImage) continue;
            faviconImage = [Utilities roundCorneredImage:faviconImage radius:6];
            
            [self.appDelegate saveFavicon:faviconImage feedId:feed_id];
        }
        
        dispatch_async(dispatch_get_main_queue(), ^{
            [self reloadFeedTitlesTable];
        });
    });
}



- (void)saveAndDrawFavicons:(NSDictionary *)results {
    dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_LOW, 0ul);
    dispatch_async(queue, ^{
        for (id feed_id in results) {
//            NSMutableDictionary *feed = [[appDelegate.dictFeeds objectForKey:feed_id] mutableCopy]; 
//            [feed setValue:[results objectForKey:feed_id] forKey:@"favicon"];
//            [appDelegate.dictFeeds setValue:feed forKey:feed_id];
            
            if (![self.appDelegate.dictFeeds objectForKey:feed_id]) continue;
            NSString *favicon = [results objectForKey:feed_id];
            if ((NSNull *)favicon != [NSNull null] && [favicon length] > 0) {
                NSData *imageData = [[NSData alloc] initWithBase64EncodedString:favicon options:NSDataBase64DecodingIgnoreUnknownCharacters];
//                NSData *imageData = [NSData dataWithBase64EncodedString:favicon];
                UIImage *faviconImage = [UIImage imageWithData:imageData];
                [self.appDelegate saveFavicon:faviconImage feedId:feed_id];
            }
        }
        
        dispatch_async(dispatch_get_main_queue(), ^{
            [self reloadFeedTitlesTable];
            [self loadAvatars];
        });
    });
}

- (void)requestFailed:(NSError *)error {
    NSLog(@"Error: %@", error);
    [appDelegate informError:error];
}

#pragma mark -
#pragma mark Search (UITextFieldDelegate)

- (BOOL)textFieldShouldBeginEditing:(UITextField *)textField {
    if (textField == self.searchField) {
        [self updateTheme];
    }
    return YES;
}

- (void)textFieldDidBeginEditing:(UITextField *)textField {
    // Search field is now active
}

- (void)textFieldDidEndEditing:(UITextField *)textField {
    // Search field editing ended
}

- (BOOL)textFieldShouldReturn:(UITextField *)textField {
    if (textField == self.searchField) {
        [self.searchField resignFirstResponder];
    }
    return YES;
}

- (BOOL)textFieldShouldClear:(UITextField *)textField {
    if (textField == self.searchField) {
        self.searchFeedIds = nil;
        [self reloadFeedTitlesTable];
    }
    return YES;
}

- (BOOL)disablesAutomaticKeyboardDismissal {
    return NO;
}

- (void)searchFieldDidChange:(UITextField *)textField {
    NSString *searchText = textField.text;
    if (searchText.length) {
        NSMutableArray *array = [NSMutableArray array];

        for (NSString *folderName in appDelegate.dictFoldersArray) {
            NSArray *folder = [appDelegate.dictFolders objectForKey:folderName];

            for (id feedId in folder) {
                NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
                NSDictionary *feed = [appDelegate getFeed:feedIdStr];
                NSString *title = [feed objectForKey:@"feed_title"];

                if ([title localizedStandardContainsString:searchText]) {
                    [array addObject:feedIdStr];
                }
            }
        }

        NSLog(@"search: '%@' matches %@ feeds", searchText, @(array.count));  // log

        if (array.count) {
            self.searchFeedIds = array;
            [self reloadFeedTitlesTable];
        }
    } else {
        self.searchFeedIds = nil;
        [self reloadFeedTitlesTable];
    }
}

#pragma mark -
#pragma mark PullToRefresh

#if !TARGET_OS_MACCATALYST
- (void)refresh:(UIRefreshControl *)refreshControl {
    self.inPullToRefresh_ = YES;
    [appDelegate reloadFeedsView:NO];
    [appDelegate donateRefresh];
}
#endif

- (void)finishRefresh {
    self.inPullToRefresh_ = NO;
#if !TARGET_OS_MACCATALYST
    [ReaderMotion finishRefresh:self.refreshControl];
#endif
    dispatch_async(dispatch_get_main_queue(), ^{
        [self.syncNotifier updateFrameInSuperview];
    });
}

- (void)refreshFeedList {
    [self refreshFeedList:nil];
}

- (void)refreshFeedList:(id)feedId {
    // refresh the feed
    NSUInteger accountGeneration = self.feedListAccountGeneration;
    NSString *urlString;
    
    if (feedId) {
        urlString = [NSString stringWithFormat:@"%@/reader/feed_unread_count?feed_id=%@",
                     self.appDelegate.url, feedId];
    } else {
        urlString = [NSString stringWithFormat:@"%@/reader/refresh_feeds",
                     self.appDelegate.url];
    }
    
    if (!feedId) {
        [self.appDelegate cancelOfflineQueue];
        [RealtimeUpdates.shared noteFullCountRefresh];
    }
    
    [appDelegate GET:urlString parameters:nil success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        if (accountGeneration != self.feedListAccountGeneration) return;
        [self finishRefreshingFeedList:responseObject feedId:feedId];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        if (accountGeneration != self.feedListAccountGeneration) return;
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;

        [self finishRefresh];

        if ([httpResponse statusCode] == 403) {
            NSLog(@"Showing login after refresh");
            return [self.appDelegate showLogin];
        } else if ([httpResponse statusCode] == 503) {
            return [self informError:@"In maintenance mode"];
        } else if ([httpResponse statusCode] >= 500) {
            return [self informError:@"The server barfed!"];
        }

        [self requestFailed:error];
    }];

    dispatch_async(dispatch_get_main_queue(), ^{
        if (accountGeneration != self.feedListAccountGeneration) return;
        if (!feedId) {
            [self showCountingNotifier];
        }
    });
    
}

- (void)dispatchFeedRefreshPublication:(dispatch_block_t)publication {
    dispatch_async(dispatch_get_main_queue(), publication);
}

- (void)finishRefreshingFeedList:(NSDictionary *)results feedId:(NSString *)feedId {
    [self finishRefreshingFeedList:results feedId:feedId loadFavicons:YES];
}

// FeedsObjCViewController.m applies the counts RealtimeUpdates.swift fetched for the feeds the socket named. It
// skips the favicon download a full refresh does, and updates blurblog rows, which read dictSocialFeeds.
- (void)applyRealtimeUnreadCounts:(NSDictionary *)results {
    NSDictionary *socialCounts = [results[@"social_feeds"] isKindOfClass:[NSDictionary class]] ? results[@"social_feeds"] : nil;
    if (socialCounts.count) {
        NSMutableDictionary *socialFeeds = [self.appDelegate.dictSocialFeeds mutableCopy] ?: [NSMutableDictionary dictionary];
        for (NSString *socialId in socialCounts) {
            NSDictionary *counts = socialCounts[socialId];
            NSString *key = [NSString stringWithFormat:@"%@", socialId];
            if (![counts isKindOfClass:[NSDictionary class]] || ![socialFeeds[key] isKindOfClass:[NSDictionary class]]) continue;
            NSMutableDictionary *socialFeed = [socialFeeds[key] mutableCopy];
            [socialFeed addEntriesFromDictionary:[counts dictionaryWithValuesForKeys:@[@"ps", @"nt", @"ng"]]];
            socialFeeds[key] = socialFeed;
        }
        self.appDelegate.dictSocialFeeds = socialFeeds;
    }
    [self finishRefreshingFeedList:results feedId:@"realtime" loadFavicons:NO];
}

- (void)finishRefreshingFeedList:(NSDictionary *)results feedId:(NSString *)feedId loadFavicons:(BOOL)loadFavicons {
    NSUInteger accountGeneration = self.feedListAccountGeneration;
    NSInteger intelligenceLevel = self.appDelegate.selectedIntelligence;
    BOOL isRealtimeUpdate = [feedId isKindOfClass:[NSString class]] && [feedId isEqualToString:@"realtime"];
    // FeedsObjCViewController.m computes visibility on snapshots, then publishes on main
    // only if authentication has not replaced the account while this work was queued.
    NSDictionary *previousCounts;
    NSArray *folderNames = nil;
    NSDictionary *folderFeeds = nil;
    NSDictionary *activeLocations = nil;
    if (isRealtimeUpdate) {
        // Realtime updates typically carry a few changed feeds; snapshot only those keys instead of deep-copying every subscription.
        NSMutableDictionary *subset = [NSMutableDictionary dictionary];
        NSDictionary *allCounts = self.appDelegate.dictUnreadCounts;
        BOOL needsFolderSnapshot = NO;
        NSDictionary *incomingFeeds = [results[@"feeds"] isKindOfClass:[NSDictionary class]] ? results[@"feeds"] : nil;
        for (id key in incomingFeeds) {
            NSString *feedIdStr = [key isKindOfClass:[NSString class]] ? key : [NSString stringWithFormat:@"%@", key];
            NSDictionary *existing = allCounts[feedIdStr];
            if (![existing isKindOfClass:[NSDictionary class]]) continue;
            subset[feedIdStr] = [existing copy];
            if (!needsFolderSnapshot) {
                NSDictionary *incoming = incomingFeeds[key];
                if ([incoming isKindOfClass:[NSDictionary class]] &&
                    ((intelligenceLevel > 0 && [existing[@"ps"] intValue] > 0 && [incoming[@"ps"] intValue] == 0) ||
                     (intelligenceLevel == 0 && ([existing[@"ps"] intValue] > 0 || [existing[@"nt"] intValue] > 0) &&
                      [incoming[@"ps"] intValue] == 0 && [incoming[@"nt"] intValue] == 0))) {
                    needsFolderSnapshot = YES;
                }
            }
        }
        NSDictionary *incomingSocial = [results[@"social_feeds"] isKindOfClass:[NSDictionary class]] ? results[@"social_feeds"] : nil;
        for (id key in incomingSocial) {
            NSString *feedIdStr = [key isKindOfClass:[NSString class]] ? key : [NSString stringWithFormat:@"%@", key];
            NSDictionary *existing = allCounts[feedIdStr];
            if ([existing isKindOfClass:[NSDictionary class]]) {
                subset[feedIdStr] = [existing copy];
            }
        }
        previousCounts = subset;
        if (needsFolderSnapshot) {
            folderNames = [self.appDelegate.dictFoldersArray copy];
            folderFeeds = [[NSDictionary alloc] initWithDictionary:self.appDelegate.dictFolders ?: @{} copyItems:YES];
            activeLocations = [[NSDictionary alloc] initWithDictionary:self.activeFeedLocations ?: @{} copyItems:YES];
        }
    } else {
        previousCounts = [[NSDictionary alloc] initWithDictionary:self.appDelegate.dictUnreadCounts ?: @{} copyItems:YES];
        folderNames = [self.appDelegate.dictFoldersArray copy];
        folderFeeds = [[NSDictionary alloc] initWithDictionary:self.appDelegate.dictFolders ?: @{} copyItems:YES];
        activeLocations = [[NSDictionary alloc] initWithDictionary:self.activeFeedLocations ?: @{} copyItems:YES];
    }
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        if (accountGeneration != self.feedListAccountGeneration) return;
        NSMutableDictionary *countUpdates = [NSMutableDictionary dictionary];
        NSMutableDictionary *visibleUpdates = [NSMutableDictionary dictionary];
        NSDictionary *newFeedCounts = [results objectForKey:@"feeds"];
        for (id feed in newFeedCounts) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feed];
            NSDictionary *unreadCount = [previousCounts objectForKey:feedIdStr];
            NSDictionary *newFeedCount = [newFeedCounts objectForKey:feed];

            if (![unreadCount isKindOfClass:[NSDictionary class]]) continue;

            // Check if a feed goes from visible to hidden, but doesn't disappear.
            if ((intelligenceLevel > 0 &&
                 [[unreadCount objectForKey:@"ps"] intValue] > 0 &&
                 [[newFeedCount objectForKey:@"ps"] intValue] == 0) ||
                (intelligenceLevel == 0 &&
                 ([[unreadCount objectForKey:@"ps"] intValue] > 0 ||
                  [[unreadCount objectForKey:@"nt"] intValue] > 0) &&
                 [[newFeedCount objectForKey:@"ps"] intValue] == 0 &&
                 [[newFeedCount objectForKey:@"nt"] intValue] == 0)) {
                NSIndexPath *indexPath = nil;
                for (NSUInteger s=0; s < folderNames.count; s++) {
                    NSString *folderName = folderNames[s];
                    NSArray *activeFolderFeeds = activeLocations[folderName];
                    NSArray *originalFolder = folderFeeds[folderName];
                    for (int l=0; l < [activeFolderFeeds count]; l++) {
                        NSUInteger originalIndex = [activeFolderFeeds[l] unsignedIntegerValue];
                        if (originalIndex < originalFolder.count && [originalFolder[originalIndex] intValue] == [feed intValue]) {
                            indexPath = [NSIndexPath indexPathForRow:l inSection:s];
                            break;
                        }
                    }
                    if (indexPath) break;
                }
                if (indexPath) {
                    visibleUpdates[feedIdStr] = indexPath;
                }
            }
            countUpdates[feedIdStr] = [newFeedCount dictionaryWithValuesForKeys:@[@"ng", @"nt", @"ps"]];
        }
        
        NSDictionary *newSocialFeedCounts = [results objectForKey:@"social_feeds"];
        for (id feed in newSocialFeedCounts) {
            NSString *feedIdStr = [NSString stringWithFormat:@"%@", feed];
            NSDictionary *unreadCount = [previousCounts objectForKey:feedIdStr];
            NSDictionary *newFeedCount = [newSocialFeedCounts objectForKey:feed];

            if (![unreadCount isKindOfClass:[NSDictionary class]]) continue;
            countUpdates[feedIdStr] = [newFeedCount dictionaryWithValuesForKeys:@[@"ng", @"nt", @"ps"]];
        }
        
        // FeedsObjCViewController.m replaces provisional partial-cache counts on disk as well as in the sidebar.
        [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
            if (accountGeneration != self.feedListAccountGeneration) return;
            for (NSString *feed in countUpdates) {
                NSDictionary *counts = countUpdates[feed];
                [db executeUpdate:@"INSERT OR REPLACE INTO unread_counts (feed_id, ps, nt, ng) VALUES (?, ?, ?, ?)",
                 feed, counts[@"ps"], counts[@"nt"], counts[@"ng"]];
            }
        }];

        [self dispatchFeedRefreshPublication:^{
            if (accountGeneration != self.feedListAccountGeneration) return;
            for (NSString *feed in countUpdates) {
                NSMutableDictionary *unreadCount = [self.appDelegate.dictUnreadCounts[feed] mutableCopy];
                if (![unreadCount isKindOfClass:[NSDictionary class]]) continue;
                [unreadCount addEntriesFromDictionary:countUpdates[feed]];
                self.appDelegate.dictUnreadCounts[feed] = unreadCount;
            }
            [self.stillVisibleFeeds addEntriesFromDictionary:visibleUpdates];
            [self.appDelegate.folderCountCache removeAllObjects];
            UITableView *titlesTable = self.appDelegate.feedDetailViewController.storyTitlesTable;
            BOOL titlesOnScreen = titlesTable.window != nil;
            BOOL readerOnScreen = titlesOnScreen || self.appDelegate.storyPagesViewController.viewIfLoaded.window != nil;
            BOOL hiddenBehindReader = readerOnScreen && self.feedTitlesTable.window == nil;
            BOOL storyTitlesScrolling = titlesOnScreen && (titlesTable.dragging || titlesTable.decelerating);
            if (isRealtimeUpdate && (hiddenBehindReader || storyTitlesScrolling)) {
                // FeedsObjCViewController.m avoids full off-screen or mid-scroll sidebar reloads during realtime count bursts.
                self.needsDeferredFeedTitlesReload = YES;
            } else {
                [self reloadFeedTitlesTable];
                [self refreshHeaderCounts];
            }
            if (!feedId) {
                [self.appDelegate startOfflineQueue];
            }
            if (loadFavicons) [self loadFavicons];
//            if (!self.searchFeedIds && self.feedTitlesTable.contentOffset.y == 0) {
//                [UIView animateWithDuration:0.2 animations:^{
//                    self.feedTitlesTable.contentOffset = CGPointMake(0, CGRectGetHeight(self.searchField.frame));
//                }];
//
//            }
        }];
    });
}

//- (BOOL)canPerformAction:(SEL)action withSender:(id)sender {
//    NSLog(@"canPerformAction: %@ withSender: %@", NSStringFromSelector(action, sender);  // log
//    return YES;
//}

- (void)resetToolbar {
//    self.navigationItem.leftBarButtonItem = nil;
    self.navigationItem.titleView = nil;
    self.navigationItem.rightBarButtonItems = nil;
}

- (void)layoutHeaderCounts:(UIInterfaceOrientation)orientation {
    // FeedsObjCViewController.m keeps the cleared account header intact until the authenticated subscription response arrives.
    if (self.awaitingAuthenticatedFeedList) return;
    [self.userInfoView removeFromSuperview];
    [self updateFeedNavigationBarForHeader];
#if TARGET_OS_MACCATALYST
    int yOffset = 10;
    
    self.userInfoView = [[UIView alloc]
                         initWithFrame:CGRectMake(0, 0, self.innerView.bounds.size.width, 50)];
    // FeedsObjCViewController.m shares these margins with SyncNotifierView.swift and the search field.
    self.userInfoView.directionalLayoutMargins = NSDirectionalEdgeInsetsMake(0, kMacFeedHeaderHorizontalInset,
                                                                             0, kMacFeedHeaderHorizontalInset);
    self.userInfoView.backgroundColor = UIColor.clearColor;
#else
    if (!orientation) {
        orientation = self.view.window.windowScene.interfaceOrientation;
    }
    
    BOOL isShort = NO;
    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone &&
        UIInterfaceOrientationIsLandscape(orientation)) {
        isShort = YES;
    }
    
    BOOL scrollingHeader = [self usesVerticalFeedToolbar];
    int yOffset = scrollingHeader ? 10 : (isShort ? 0 : 12);
    
    self.userInfoView = [[UIView alloc]
                         initWithFrame:CGRectMake(0, 0,
                                                  scrollingHeader ? self.feedTitlesTable.bounds.size.width : self.navigationController.navigationBar.frame.size.width,
                                                  scrollingHeader ? 58 : self.navigationController.navigationBar.frame.size.height)];
#endif
    
    // adding user avatar to left
    NSString *userId = [NSString stringWithFormat:@"%@", [appDelegate.dictSocialProfile objectForKey:@"user_id"]];
    NSURL *imageURL = [NSURL URLWithString:[NSString stringWithFormat:@"%@",
                                            [appDelegate.dictSocialProfile
                                             objectForKey:@"large_photo_url"]]];

    // Check for cached avatar first, otherwise use default
    UIImage *cachedAvatar = [appDelegate getCachedUserAvatar:userId];
    UIImage *initialImage = cachedAvatar ?: [appDelegate defaultUserAvatar];
    initialImage = [Utilities roundCorneredImage:initialImage radius:6 convertToSize:CGSizeMake(38, 38)];
    initialImage = [initialImage imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];

    userAvatarButton = [UIButton buttonWithType:UIButtonTypeCustom];
    [userAvatarButton setImage:initialImage forState:UIControlStateNormal];
    [userAvatarButton addTarget:self action:@selector(showUserProfile) forControlEvents:UIControlEventTouchUpInside];
    userAvatarButton.imageView.contentMode = UIViewContentModeScaleAspectFill;
    userAvatarButton.pointerInteractionEnabled = YES;
    userAvatarButton.accessibilityLabel = [NBLocalization text:@"User info"];
#if TARGET_OS_MACCATALYST
    userAvatarButton.accessibilityHint = [NBLocalization text:@"Double-click for information about your account."];
    userAvatarButton.frame = CGRectMake(kMacFeedHeaderHorizontalInset,
                                       (CGRectGetHeight(self.userInfoView.bounds) - 38) / 2, 38, 38);
    CGFloat avatarXOffset = kMacFeedHeaderHorizontalInset + 48; // FeedsObjCViewController.m keeps 10 points after the 38-point avatar.
#else
    userAvatarButton.accessibilityHint = [NBLocalization text:@"Double-tap for information about your account."];
    userAvatarButton.frame = CGRectMake(scrollingHeader ? 16 : -10, yOffset, 38, 38);
    int avatarXOffset = scrollingHeader ? 64 : 38; // FeedsObjCViewController.m keeps 10 points between avatar and account text.
#endif
//    userAvatarButton.backgroundColor = UIColor.blueColor;

    // Fetch avatar from network and cache it
    NSMutableURLRequest *avatarRequest = [NSMutableURLRequest requestWithURL:imageURL];
    [avatarRequest addValue:@"image/*" forHTTPHeaderField:@"Accept"];
    [avatarRequest setTimeoutInterval:30.0];
    avatarImageView = [[UIImageView alloc] initWithFrame:userAvatarButton.frame];
    typeof(self) __weak weakSelf = self;
    NSString *currentUserId = userId;
    NSUInteger avatarAccountGeneration = self.feedListAccountGeneration;
    NewsBlurAppDelegate *appDelegate = self.appDelegate;
    
    [avatarImageView setImageWithURLRequest:avatarRequest placeholderImage:nil success:^(NSURLRequest *request, NSHTTPURLResponse *response, UIImage *image) {
        typeof(weakSelf) __strong strongSelf = weakSelf;
        if (avatarAccountGeneration != strongSelf.feedListAccountGeneration) return;
        // Cache the original image for future use
        [appDelegate saveUserAvatar:image forUserId:currentUserId];
        // Apply rounded corners for display
        image = [Utilities roundCorneredImage:image radius:6 convertToSize:CGSizeMake(38, 38)];
        image = [image imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];
        UIButton *button = strongSelf.userAvatarButton;
        [button setImage:image forState:UIControlStateNormal];
    } failure:^(NSURLRequest * _Nonnull request, NSHTTPURLResponse * _Nonnull response, NSError * _Nonnull error) {
        NSLog(@"Could not fetch user avatar: %@", error);
        // If we don't have a cached avatar, show the default
        typeof(weakSelf) __strong strongSelf = weakSelf;
        if (avatarAccountGeneration != strongSelf.feedListAccountGeneration) return;
        if (![appDelegate getCachedUserAvatar:currentUserId]) {
            UIImage *defaultAvatar = [appDelegate defaultUserAvatar];
            defaultAvatar = [Utilities roundCorneredImage:defaultAvatar radius:6 convertToSize:CGSizeMake(38, 38)];
            defaultAvatar = [defaultAvatar imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];
            [strongSelf.userAvatarButton setImage:defaultAvatar forState:UIControlStateNormal];
        }
    }];

    [self.userInfoView addSubview:userAvatarButton];

    userLabel = [[UILabel alloc] initWithFrame:CGRectMake(avatarXOffset, yOffset, self.userInfoView.frame.size.width, 16)];
    userLabel.text = appDelegate.activeUsername;
    userLabel.font = userLabelFont;
    userLabel.textColor = UIColorFromRGB(0x404040);
    userLabel.backgroundColor = [UIColor clearColor];
    userLabel.accessibilityLabel = [NSString stringWithFormat:[NBLocalization text:@"Logged in as %@"], appDelegate.activeUsername];
    [userLabel sizeToFit];
#if TARGET_OS_MACCATALYST
    if (CGRectGetWidth(self.userInfoView.bounds) > 0) {
        CGFloat maxUserLabelWidth = MAX(0, CGRectGetWidth(self.userInfoView.bounds) - avatarXOffset - kMacFeedHeaderHorizontalInset - kMacFeedHeaderStyleButtonSize - kFeedHeaderStyleButtonGap);
        if (CGRectGetWidth(userLabel.frame) > maxUserLabelWidth) {
            CGRect clampedFrame = userLabel.frame;
            clampedFrame.size.width = maxUserLabelWidth;
            userLabel.frame = clampedFrame;
        }
    }
#else
    if (scrollingHeader && CGRectGetWidth(self.userInfoView.bounds) > 0) {
        CGFloat maxUserLabelWidth = MAX(0, CGRectGetWidth(self.userInfoView.bounds) - avatarXOffset - kScrollingFeedHeaderHorizontalInset - kScrollingFeedHeaderStyleButtonSize - kFeedHeaderStyleButtonGap);
        if (CGRectGetWidth(userLabel.frame) > maxUserLabelWidth) {
            CGRect clampedFrame = userLabel.frame;
            clampedFrame.size.width = maxUserLabelWidth;
            userLabel.frame = clampedFrame;
        }
    } else if (self.isPhone && CGRectGetWidth(self.userInfoView.bounds) > avatarXOffset + 68.0) {
        CGFloat maxUserLabelWidth = CGRectGetWidth(self.userInfoView.bounds) - avatarXOffset - 68.0;
        if (CGRectGetWidth(userLabel.frame) > maxUserLabelWidth) {
            CGRect clampedFrame = userLabel.frame;
            clampedFrame.size.width = maxUserLabelWidth;
            userLabel.frame = clampedFrame;
        }
    }
#endif
    [self placeHeaderView:userAvatarButton frame:userAvatarButton.frame];
    [self placeHeaderView:userLabel frame:userLabel.frame];
    [self.userInfoView addSubview:userLabel];
    
    [appDelegate.folderCountCache removeObjectForKey:@"everything"];
    // FeedsObjCViewController.m builds these views inside the rotation animation.
    // Start at their display size so the asset's intrinsic size never animates down.
    yellowIcon = [[UIImageView alloc] initWithFrame:CGRectMake(0, 0, 10, 10)];
    yellowIcon.image = [UIImage imageNamed:@"indicator-unread"];
    yellowIcon.contentMode = UIViewContentModeScaleAspectFit;
    [self.userInfoView addSubview:yellowIcon];
    yellowIcon.hidden = YES;
    
    neutralCount = [[UILabel alloc] init];
    neutralCount.font = [UIFont fontWithName:@"WhitneySSm-Book" size:12];
    neutralCount.textColor = UIColorFromRGB(0x707070);
    neutralCount.backgroundColor = [UIColor clearColor];
    [self.userInfoView addSubview:neutralCount];
    
    greenIcon = [[UIImageView alloc] initWithFrame:CGRectMake(0, 0, 10, 10)];
    greenIcon.image = [UIImage imageNamed:@"indicator-focus"];
    greenIcon.contentMode = UIViewContentModeScaleAspectFit;
    [self.userInfoView addSubview:greenIcon];
    greenIcon.hidden = YES;
    
    positiveCount = [[UILabel alloc] init];
    positiveCount.font = [UIFont fontWithName:@"WhitneySSm-Book" size:12];
    positiveCount.textColor = UIColorFromRGB(0x707070);
    positiveCount.backgroundColor = [UIColor clearColor];
    [self.userInfoView addSubview:positiveCount];

    // Add sync notifier to userInfoView (titleView) so it only appears on feed list
    if (!self.syncNotifier) {
        self.syncNotifier = [[SyncNotifierView alloc] initWithTitle:@""];
    }
    self.syncNotifier.horizontalLayoutView = self.view;
    self.syncNotifier.accountNameLabel = UI_USER_INTERFACE_IDIOM() == UIUserInterfaceIdiomPad ? userLabel : nil;
    // Re-add to userInfoView since userInfoView is recreated each time
    [self.syncNotifier removeFromSuperview];
    [self.userInfoView addSubview:self.syncNotifier];
    if ([OnboardingFeedLoading shared].loading) [self updateOnboardingFeedLoading];

//    self.userInfoView.backgroundColor = UIColor.blueColor;

#if TARGET_OS_MACCATALYST
    UIButton *styleButton = [self ensureHeaderStyleButton];
    [self.userInfoView addSubview:styleButton];
    [self layoutHeaderStyleButton];
    self.syncNotifier.trailingAccessoryView = styleButton;
    self.syncNotifier.trailingReservedWidth = kMacFeedHeaderHorizontalInset + kMacFeedHeaderStyleButtonSize + kFeedHeaderStyleButtonGap;

    [self.innerView addSubview:self.userInfoView];

    self.userInfoView.autoresizingMask = UIViewAutoresizingFlexibleWidth;

    self.feedTitlesTopConstraint.constant = 50;
#else
    if (scrollingHeader) {
        // FeedsObjCViewController.m puts account details and search in the table so both scroll away together on Duo.
        // Style lives in Duo's vertical toolbar right above Settings, so no duplicate Style button is needed here.
        self.navigationItem.titleView = nil;
        [self.headerStyleButton removeFromSuperview];
        [self updateSidebarButton];
        self.syncNotifier.trailingAccessoryView = nil;
        self.syncNotifier.trailingReservedWidth = 0.0;
        if (!self.scrollingFeedHeaderView) {
            self.scrollingFeedHeaderView = [[UIView alloc] init];
            self.scrollingFeedHeaderView.autoresizingMask = UIViewAutoresizingFlexibleWidth;
        }
        CGFloat width = CGRectGetWidth(self.feedTitlesTable.bounds);
        self.scrollingFeedHeaderView.frame = CGRectMake(0, 0, width, 86);
        self.scrollingFeedHeaderView.backgroundColor = self.feedSearchContainerView.backgroundColor;
        self.userInfoView.autoresizingMask = UIViewAutoresizingFlexibleWidth;
        [self.scrollingFeedHeaderView addSubview:self.userInfoView];
        self.feedSearchContainerView.frame = CGRectMake(0, 58, width, 28);
        self.feedSearchContainerView.autoresizingMask = UIViewAutoresizingFlexibleWidth;
        [self.scrollingFeedHeaderView addSubview:self.feedSearchContainerView];
        self.feedTitlesTable.tableHeaderView = self.scrollingFeedHeaderView;
    } else {
        if (self.feedTitlesTable.tableHeaderView == self.scrollingFeedHeaderView) {
            [self.feedSearchContainerView removeFromSuperview];
            self.feedSearchContainerView.frame = CGRectMake(0, 0, CGRectGetWidth(self.feedTitlesTable.bounds), 28);
            self.feedTitlesTable.tableHeaderView = self.feedSearchContainerView;
        }
        [self.headerStyleButton removeFromSuperview];
        [self updateSidebarButton];
        self.syncNotifier.trailingAccessoryView = self.styleBarButton.customView;
        self.syncNotifier.trailingReservedWidth = self.isPhone ? 56.0 : 0.0;
        [self.userInfoView sizeToFit];
        self.navigationItem.titleView = self.userInfoView;
    }
#endif
}

// FeedsObjCViewController.m measures the account header from the left edge. A right-to-left header mirrors
// each frame and pins it to the right edge, so it keeps its layout when the navigation bar resizes the title view.
- (void)placeHeaderView:(UIView *)headerView frame:(CGRect)frame {
    // The header is laid out before it joins the navigation bar, so it reads the account language's direction.
    BOOL rightToLeft = NBLocalization.isRightToLeft;
    headerView.frame = [NBLocalization directionalRect:frame within:self.userInfoView.bounds rightToLeft:rightToLeft];
    if (rightToLeft) {
        headerView.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin;
    }
}

- (UIButton *)ensureHeaderStyleButton {
    if (!self.headerStyleButton) {
        // FeedsObjCViewController.m places the feed list's Style button opposite the user avatar and counts
        // inside userInfoView when the navigation bar is hidden (Mac Catalyst sidebar and Duo scrolling header).
        UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
#if TARGET_OS_MACCATALYST
        [button setImage:[ReaderStyleButton imageWithPointSize:16] forState:UIControlStateNormal];
        UIHoverGestureRecognizer *hover = [[UIHoverGestureRecognizer alloc] initWithTarget:self
                                                                                    action:@selector(handleHeaderStyleButtonHover:)];
        [button addGestureRecognizer:hover];
        if (@available(macCatalyst 15.0, *)) {
            [button addInteraction:[[UIToolTipInteraction alloc] initWithDefaultToolTip:[NBLocalization text:@"Feeds Style"]]];
        }
#else
        [button setImage:[ReaderStyleButton imageWithPointSize:20] forState:UIControlStateNormal];
#endif
        [button addTarget:self action:@selector(showFeedListStyle:) forControlEvents:UIControlEventTouchUpInside];
        [button addTarget:self action:@selector(headerStyleButtonTouchDown:) forControlEvents:UIControlEventTouchDown];
        [button addTarget:self action:@selector(headerStyleButtonTouchUp:)
         forControlEvents:UIControlEventTouchUpInside | UIControlEventTouchUpOutside | UIControlEventTouchCancel];
        button.layer.cornerRadius = 7.0;
        button.pointerInteractionEnabled = YES;
        [ReaderStyleButton describe:button area:ReaderAppearanceAreaFeeds];
        self.headerStyleButton = button;
    }
    self.headerStyleButton.tintColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xAEAFAF, 0xAEAFAF);
    return self.headerStyleButton;
}

- (void)layoutHeaderStyleButton {
    if (!self.headerStyleButton || !self.userInfoView) return;
    BOOL rightToLeft = NBLocalization.isRightToLeft;
#if TARGET_OS_MACCATALYST
    CGFloat horizontalInset = kMacFeedHeaderHorizontalInset;
    CGFloat buttonSize = kMacFeedHeaderStyleButtonSize;
#else
    CGFloat horizontalInset = kScrollingFeedHeaderHorizontalInset;
    CGFloat buttonSize = kScrollingFeedHeaderStyleButtonSize;
#endif
    CGRect styleFrame = CGRectMake(CGRectGetWidth(self.userInfoView.bounds) - horizontalInset - buttonSize,
                                   round((CGRectGetHeight(self.userInfoView.bounds) - buttonSize) / 2.0),
                                   buttonSize,
                                   buttonSize);
    self.headerStyleButton.frame = [NBLocalization directionalRect:styleFrame
                                                            within:self.userInfoView.bounds
                                                       rightToLeft:rightToLeft];
    self.headerStyleButton.autoresizingMask = rightToLeft ? UIViewAutoresizingFlexibleRightMargin : UIViewAutoresizingFlexibleLeftMargin;
}

#if TARGET_OS_MACCATALYST
- (void)handleHeaderStyleButtonHover:(UIHoverGestureRecognizer *)recognizer {
    if (recognizer.state == UIGestureRecognizerStateBegan || recognizer.state == UIGestureRecognizerStateChanged) {
        UIColor *hoverBase = UIColorFromLightSepiaMediumDarkRGB(0x000000, 0x5C4B37, 0xFFFFFF, 0xFFFFFF);
        self.headerStyleButton.backgroundColor = [hoverBase colorWithAlphaComponent:0.08];
    } else {
        self.headerStyleButton.backgroundColor = UIColor.clearColor;
    }
}
#endif

- (void)headerStyleButtonTouchDown:(UIButton *)sender {
    [UIView animateWithDuration:0.08 animations:^{
        sender.alpha = 0.5;
    }];
}

- (void)headerStyleButtonTouchUp:(UIButton *)sender {
    [UIView animateWithDuration:0.2 animations:^{
        sender.alpha = 1.0;
    }];
}

- (void)refreshHeaderCounts {
    if (self.awaitingAuthenticatedFeedList || !appDelegate.activeUsername) {
        userAvatarButton.hidden = YES;
        return;
    }
    
#if TARGET_OS_MACCATALYST
    int yOffset = 2;
#else
    int yOffset = 0;
#endif
    
    userAvatarButton.hidden = NO;
    [appDelegate.folderCountCache removeObjectForKey:@"everything"];

    UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:@"everything"];
    
    // FeedsObjCViewController.m groups digits like the account language (NBLocalization.swift).
    positiveCount.text = [NBLocalization formattedCount:counts.ps];
    positiveCount.accessibilityLabel = [NBLocalization plural:@"%@ focused stories" count:@(counts.ps)];
    
    neutralCount.text = [NBLocalization formattedCount:counts.nt];
    neutralCount.accessibilityLabel = [NBLocalization plural:@"%@ unread stories" count:@(counts.nt)];

    // FeedsObjCViewController.m chains the counts with left-to-right frames, mirroring each one as it is placed.
    CGRect userLabelFrame = [NBLocalization directionalRect:userLabel.frame within:self.userInfoView.bounds
                                                rightToLeft:NBLocalization.isRightToLeft];
    CGFloat countY = CGRectGetMaxY(userLabelFrame) + 2 - yOffset;
    CGFloat iconY = countY + 3;

    CGRect yellowIconFrame = CGRectMake(CGRectGetMinX(userLabelFrame), iconY, 10, 10);

    neutralCount.frame = CGRectMake(CGRectGetMaxX(yellowIconFrame) + 2,
                                    countY, 100, 16);
    [neutralCount sizeToFit];
    CGRect neutralCountFrame = neutralCount.frame;

    CGRect greenIconFrame = CGRectMake(CGRectGetMaxX(neutralCountFrame) + 8,
                                       iconY, 10, 10);
    positiveCount.frame = CGRectMake(CGRectGetMaxX(greenIconFrame) + 2,
                                     countY, 100, 16);
    [positiveCount sizeToFit];
    [self placeHeaderView:yellowIcon frame:yellowIconFrame];
    [self placeHeaderView:neutralCount frame:neutralCountFrame];
    [self placeHeaderView:greenIcon frame:greenIconFrame];
    [self placeHeaderView:positiveCount frame:positiveCount.frame];
    
    yellowIcon.hidden = NO;
    greenIcon.hidden = NO;
    
    NSUserDefaults *prefs = [NSUserDefaults standardUserDefaults];
    NSString *appUnreadBadge = [prefs stringForKey:@"app_unread_badge"];
    if ([appUnreadBadge isEqualToString:@"unread"]) {
        [appDelegate registerForBadgeNotifications];
        [UIApplication sharedApplication].applicationIconBadgeNumber = counts.ps + counts.nt;
    } else if ([appUnreadBadge isEqualToString:@"focus"]) {
        [appDelegate registerForBadgeNotifications];
        [UIApplication sharedApplication].applicationIconBadgeNumber = counts.ps;
    } else {
        [UIApplication sharedApplication].applicationIconBadgeNumber = 0;
    }

    // FeedsObjCViewController.m keeps the Mac status bar team folder unread counts synchronized.
    [TeamMacMenuBar syncStatusBar];
}

- (void)redrawFeedCounts:(id)feedId {
    NSIndexPath *indexPath = [indexPathsForFeedIds objectForKey:feedId];
    NSString *folderName = [appDelegate.dictFoldersArray objectAtIndex:indexPath.section];
    BOOL isFolderCollapsed = [appDelegate isFolderCollapsed:folderName];

    if (indexPath) {
        [self resetRowHeights];
        [self.feedTitlesTable beginUpdates];
        if (isFolderCollapsed) {
            [appDelegate.folderCountCache removeObjectForKey:folderName];
            NSIndexSet *indexSet = [[NSIndexSet alloc] initWithIndex:indexPath.section];
            [self.feedTitlesTable reloadSections:indexSet withRowAnimation:UITableViewRowAnimationNone];
        } else {
            [self.feedTitlesTable reloadRowsAtIndexPaths:@[indexPath]
                                        withRowAnimation:UITableViewRowAnimationNone];
        }
        [self.feedTitlesTable endUpdates];
    }
    
    [self refreshHeaderCounts];
}

- (void)updateOnboardingFeedLoading {
    if ([OnboardingFeedLoading shared].loading) {
        [self.syncNotifier showWithStyle:SyncNotifierStyleSyncing title:[NBLocalization text:@"Loading your feeds…"]];
    } else {
        [self.syncNotifier hideAfter:0.25];
        [self finishRefresh];
    }
}

- (void)showRefreshNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier showWithStyle:SyncNotifierStyleSyncing title:[NBLocalization text:@"On its way..."]];
    [self finishRefresh];
}

- (void)showCountingNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier showWithStyle:SyncNotifierStyleSyncing title:[NBLocalization text:@"Counting is difficult..."]];
    [self finishRefresh];
}

- (void)showSyncingNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier showWithStyle:SyncNotifierStyleSyncing title:[NBLocalization text:@"Syncing stories..."]];
    [self finishRefresh];
}

- (void)showDoneNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier showWithStyle:SyncNotifierStyleDone title:[NBLocalization text:@"All done"]];
    [self finishRefresh];

    // Auto-hide after 5 seconds (cancels if new sync starts)
    [self.syncNotifier hideAfter:5.0];
}

- (void)showSyncingNotifier:(float)progress hoursBack:(NSInteger)hours {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    NSString *title;
    if (hours < 2) {
        title = [NBLocalization text:@"Storing past hour"];
    } else if (hours < 24) {
        title = [NBLocalization plural:@"Storing past %@ hours" count:@(hours)];
    } else if (hours < 48) {
        title = [NBLocalization text:@"Storing yesterday"];
    } else {
        title = [NBLocalization plural:@"Storing past %@ days" count:@((int)round(hours / 24.f))];
    }
    [self.syncNotifier showWithStyle:SyncNotifierStyleSyncingProgress title:title progress:progress];
}

- (void)showCachingNotifier:(NSString *)prefix progress:(float)progress hoursBack:(NSInteger)hours {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    // FeedsObjCViewController.m words each offline caching step as a complete translated sentence; the prefix
    // identifies what is being cached ("Images" or "Text").
    BOOL images = [prefix isEqualToString:@"Images"];
    NSString *title;
    if (hours < 2) {
        title = images ? [NBLocalization text:@"Images from last hour"] : [NBLocalization text:@"Text from last hour"];
    } else if (hours < 24) {
        title = images ? [NBLocalization plural:@"Images from %@ hours ago" count:@(hours)]
                       : [NBLocalization plural:@"Text from %@ hours ago" count:@(hours)];
    } else if (hours < 48) {
        title = images ? [NBLocalization text:@"Images from yesterday"] : [NBLocalization text:@"Text from yesterday"];
    } else {
        NSNumber *days = @((int)round(hours / 24.f));
        title = images ? [NBLocalization plural:@"Images from %@ days ago" count:days]
                       : [NBLocalization plural:@"Text from %@ days ago" count:days];
    }
    [self.syncNotifier showWithStyle:SyncNotifierStyleSyncingProgress title:title progress:progress];
}

- (void)showOfflineNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier showWithStyle:SyncNotifierStyleOffline title:[NBLocalization text:@"Offline"]];
}

- (void)hideNotifier {
    if ([OnboardingFeedLoading shared].loading) { [self updateOnboardingFeedLoading]; return; }
    [self.syncNotifier hideAfter:0.25];
}

@end
