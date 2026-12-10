//
//  ActivitiesViewController.m
//  NewsBlur
//
//  Created by Roy Yang on 7/10/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import "ActivitiesViewController.h"
#import "NewsBlurAppDelegate.h"
#import "ActivityModule.h"
#import "InteractionsModule.h"
#import "FeedsObjCViewController.h"
#import "NewsBlur-Swift.h"

@interface ActivitiesViewController ()
@property (nonatomic, strong) ActivitiesSheetBridge *sheetBridge;
@end

@implementation ActivitiesViewController

@synthesize appDelegate;
@synthesize interactionsModule;
@synthesize activitiesModule;
@synthesize topToolbar;
@synthesize toolbar;
@synthesize segmentedButton;

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil];
    if (self) {
        // Custom initialization
    }
    return self;
}

- (void)loadView {
    // ActivitiesViewController.m creates a plain root view so the legacy XIB is never loaded.
    self.view = [[UIView alloc] initWithFrame:CGRectZero];
}

- (void)viewDidLoad {
    [super viewDidLoad];
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];

    [self ensureBackingModules];
    [self installSwiftUIHostIfNeeded];
    [self updateTheme];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.sheetBridge syncClearedArraysIfNeeded];
    [self updateTheme];
}

// allow keyboard comands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

- (IBAction)doLogout:(id)sender {
    NewsBlurAppDelegate *delegate = self.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate];
    [delegate confirmLogout];
}

- (void)updateTheme {
    if (!self.isViewLoaded) {
        return;
    }
    UIColor *sheetBg = WindowLightSheetHelper.backgroundColor;
    self.view.backgroundColor = sheetBg;
    [self.sheetBridge updateTheme];
}

#pragma mark - SwiftUI Hosting & Legacy Module Backing

- (void)ensureBackingModules {
    // ActivitiesViewController.m retains hidden zero-frame legacy modules so KVC assertions in
    // ActivityModulesLayoutTests and logout table reloads in NewsBlurAppDelegate.m stay compatible.
    if (!self.interactionsModule) {
        InteractionsModule *module = [[InteractionsModule alloc] initWithFrame:CGRectZero];
        module.hidden = YES;
        module.userInteractionEnabled = NO;
        module.accessibilityElementsHidden = YES;
        self.interactionsModule = module;
        [self.view addSubview:module];
    }
    if (!self.interactionsModule.interactionsTable) {
        [self.interactionsModule layoutSubviews];
    }

    if (!self.activitiesModule) {
        ActivityModule *module = [[ActivityModule alloc] initWithFrame:CGRectZero];
        module.hidden = YES;
        module.userInteractionEnabled = NO;
        module.accessibilityElementsHidden = YES;
        self.activitiesModule = module;
        [self.view addSubview:module];
    }
    if (!self.activitiesModule.activitiesTable) {
        [self.activitiesModule layoutSubviews];
    }
}

- (void)installSwiftUIHostIfNeeded {
    if (self.sheetBridge) {
        return;
    }

    __weak typeof(self) weakSelf = self;
    self.sheetBridge = [[ActivitiesSheetBridge alloc]
        initWithFaviconBaseURLProvider:^NSString * {
            return [weakSelf faviconBaseURLString] ?: @"";
        }
        onDismiss:^{
            [weakSelf dismissActivities];
        }
        onShowUserProfile:^(NSString *userId, NSString *username) {
            [weakSelf showUserProfileWithId:userId username:username];
        }
        onDidNavigate:^{
            [weakSelf dismissPhoneSheetIfNeededAfterNavigation];
        }];

    UIViewController *hostingController = self.sheetBridge.hostingController;
    [self addChildViewController:hostingController];
    hostingController.view.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:hostingController.view];

    [NSLayoutConstraint activateConstraints:@[
        [hostingController.view.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [hostingController.view.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [hostingController.view.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [hostingController.view.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];

    [hostingController didMoveToParentViewController:self];
}

- (NSString *)faviconBaseURLString {
    // Matches ActivityCell.m favicon host resolution using build-config macros from NewsBlur_Prefix.pch.
    NSString *url = (self.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate]).url ?: @"";
    if ([url isEqualToString:DEFAULT_NEWSBLUR_URL]) {
        return DEFAULT_ICONS_HOST;
    }
    if (url.length == 0) {
        return @"";
    }
    NSString *trimmed = [url hasSuffix:@"/"] ? [url substringToIndex:url.length - 1] : url;
    return [trimmed stringByAppendingString:@"/rss_feeds/icon"];
}

- (void)dismissActivities {
    NewsBlurAppDelegate *delegate = self.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate];
    if (!delegate.isPhone && [delegate hidePopoverAnimated:YES]) {
        return;
    }
    if (self.navigationController && self.navigationController.presentingViewController) {
        [self.navigationController dismissViewControllerAnimated:YES completion:nil];
    } else if (self.presentingViewController) {
        [self dismissViewControllerAnimated:YES completion:nil];
    } else {
        [delegate hidePopover];
    }
}

- (void)showUserProfileWithId:(NSString *)userId username:(NSString *)username {
    NewsBlurAppDelegate *delegate = self.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate];
    delegate.activeUserProfileId = userId;
    delegate.activeUserProfileName = username;

    if (delegate.isPhone) {
        // Dismiss the Interactions sheet first on iPhone so feedsNavigationController can present UserProfileViewController.
        UIViewController *presentedRoot = self.navigationController ?: self;
        if (presentedRoot.presentingViewController) {
            [presentedRoot dismissViewControllerAnimated:YES completion:^{
                [delegate showUserProfileModal:delegate.feedsViewController.view];
            }];
            return;
        }
        [delegate showUserProfileModal:self.view];
    } else {
        id anchor = delegate.feedsViewController.settingsBarButton ?: (id)delegate.feedsViewController.view;
        [delegate showUserProfileModal:anchor];
    }
}

- (void)dismissPhoneSheetIfNeededAfterNavigation {
    NewsBlurAppDelegate *delegate = self.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate];
    if (!delegate.isPhone) {
        return;
    }
    // Compact iPhone navigation already dismisses via NewsBlurAppDelegate.m; catch regular-width phone sheets too.
    UIViewController *presentedRoot = self.navigationController ?: self;
    if (presentedRoot.presentingViewController && !presentedRoot.isBeingDismissed) {
        [presentedRoot dismissViewControllerAnimated:YES completion:nil];
    }
}

#pragma mark - Navigation

- (IBAction)tapSegmentedButton:(id)sender {
    NSInteger selectedSegmentIndex = [self.segmentedButton selectedSegmentIndex];
    if ([sender isKindOfClass:[UISegmentedControl class]]) {
        selectedSegmentIndex = [(UISegmentedControl *)sender selectedSegmentIndex];
    }
    [self.sheetBridge selectTabIndex:selectedSegmentIndex];
}

#pragma mark - Interactions

- (void)loadActivitiesModulesIfNeeded {
    [self loadViewIfNeeded];
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    [self ensureBackingModules];
    [self installSwiftUIHostIfNeeded];
}

- (void)refreshInteractions {
    [self loadActivitiesModulesIfNeeded];
    self.appDelegate.userInteractionsArray = nil;
    [self.sheetBridge refreshInteractions];
}

#pragma mark - Activities

- (void)refreshActivity {
    [self loadActivitiesModulesIfNeeded];
    self.appDelegate.userActivitiesArray = nil;
    [self.sheetBridge refreshActivities];
}

@end
