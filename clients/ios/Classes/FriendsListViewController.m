//
//  FriendsListViewController.m
//  NewsBlur
//
//  Created by Roy Yang on 7/1/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import "FriendsListViewController.h"
#import "NewsBlur-Swift.h"
#import "NewsBlurAppDelegate.h"
#import "UserProfileViewController.h"

// FriendsListViewController.m preserves keyboard-dismissal forwarding used by navigation controllers across the app.
@implementation UINavigationController (DelegateAutomaticDismissKeyboard)
- (BOOL)disablesAutomaticKeyboardDismissal {
    return [self.topViewController disablesAutomaticKeyboardDismissal];
}
@end

@interface FriendsListViewController ()

@property (nonatomic, readwrite) BOOL inSearch_;
@property (nonatomic, strong) FindFriendsHostingController *hostingController;
@property (nonatomic) BOOL isSyncingFromSwift;
@property (nonatomic) BOOL needsInitialSuggestionsLoad;
@property (nonatomic, copy) NSString *pendingSearchQuery;

@end

@implementation FriendsListViewController

@synthesize friendSearchBar;
@synthesize friendsTable;
@synthesize suggestedUserProfiles;
@synthesize userProfiles;
@synthesize inSearch_;

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    if ((self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil])) {
    }
    return self;
}

// FriendsListViewController.m builds a plain container view so UIKit never loads the legacy FriendsListViewController.xib.
- (void)loadView {
    UIView *rootView = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 390, 640)];
    rootView.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    rootView.backgroundColor = WindowLightSheetHelper.backgroundColor;
    self.view = rootView;
}

- (void)viewDidLoad {
    [super viewDidLoad];

    if (!self.appDelegate) {
        self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
    }

    self.navigationItem.title = [NBLocalization text:@"Find Friends"];
    self.preferredContentSize = CGSizeMake(390, 640);

    FindFriendsHostingController *hosting = [[FindFriendsHostingController alloc] init];
    __weak typeof(self) weakSelf = self;
    hosting.appDelegateProvider = ^NewsBlurAppDelegate * _Nullable {
        return weakSelf.appDelegate;
    };
    hosting.onClose = ^{
        [weakSelf dismissFriendsSheet];
    };
    hosting.onSelectProfile = ^(NSDictionary<NSString *, id> *profile) {
        [weakSelf openUserProfile:profile];
    };
    hosting.onProfilesChanged = ^(NSArray<NSDictionary<NSString *, id> *> * _Nullable suggested,
                                  NSArray<NSDictionary<NSString *, id> *> * _Nullable results,
                                  BOOL searching) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) {
            return;
        }
        strongSelf.isSyncingFromSwift = YES;
        strongSelf.suggestedUserProfiles = suggested;
        strongSelf.userProfiles = results;
        strongSelf.inSearch_ = searching;
        strongSelf.isSyncingFromSwift = NO;
    };
    hosting.onError = ^(id error) {
        [weakSelf informError:error];
    };

    self.hostingController = hosting;
    [self addChildViewController:hosting];
    hosting.view.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:hosting.view];
    [hosting didMoveToParentViewController:self];

    [NSLayoutConstraint activateConstraints:@[
        [hosting.view.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [hosting.view.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [hosting.view.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [hosting.view.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];

    if (self.suggestedUserProfiles != nil) {
        [hosting updateSuggestedProfiles:self.suggestedUserProfiles];
    }
    if (self.userProfiles != nil) {
        [hosting updateSearchProfiles:self.userProfiles];
    }
    if (self.inSearch_) {
        [hosting updateIsSearching:YES];
    }

    if (self.needsInitialSuggestionsLoad) {
        self.needsInitialSuggestionsLoad = NO;
        [hosting loadSuggestedFriends];
    }
    if (self.pendingSearchQuery != nil) {
        NSString *query = self.pendingSearchQuery;
        self.pendingSearchQuery = nil;
        [hosting loadFriendsWithQuery:query];
    }

    [self addCancelKeyCommandWithAction:@selector(dismissFriendsSheet)
                   discoverabilityTitle:[NBLocalization text:@"Close"]];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];

    // FriendsListViewController.m uses WindowLightSheetHeader in FindFriendsView.swift and only shows
    // the UIKit navigation bar when UserProfileViewController is pushed onto the stack.
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    [self updateTheme];
}

- (void)updateTheme {
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [WindowLightSheetHelper styleNavigationBar:self.navigationController.navigationBar];
    [self.hostingController refreshTheme];
}

#pragma mark - Synchronized Properties

- (void)setSuggestedUserProfiles:(NSArray *)profiles {
    suggestedUserProfiles = [profiles copy];
    if (!self.isSyncingFromSwift) {
        [self.hostingController updateSuggestedProfiles:suggestedUserProfiles];
    }
}

- (void)setUserProfiles:(NSArray *)profiles {
    userProfiles = [profiles copy];
    if (!self.isSyncingFromSwift) {
        [self.hostingController updateSearchProfiles:userProfiles];
    }
}

- (void)setInSearch_:(BOOL)searching {
    inSearch_ = searching;
    if (!self.isSyncingFromSwift) {
        [self.hostingController updateIsSearching:inSearch_];
    }
}

#pragma mark - Actions & Navigation

- (void)dismissFriendsSheet {
    if (self.navigationController) {
        [self.navigationController dismissViewControllerAnimated:YES completion:nil];
    } else {
        [self dismissViewControllerAnimated:YES completion:nil];
    }
}

- (void)doCancelButton {
    if (self.appDelegate.modalNavigationController) {
        [self.appDelegate.modalNavigationController dismissViewControllerAnimated:YES completion:nil];
    } else {
        [self dismissFriendsSheet];
    }
}

- (void)loadFriendsList:(NSString *)query {
    if (self.isViewLoaded && self.hostingController) {
        [self.hostingController loadFriendsWithQuery:query ?: @""];
    } else {
        self.pendingSearchQuery = query ?: @"";
    }
}

- (void)loadSuggestedFriendsList {
    if (self.isViewLoaded && self.hostingController) {
        [self.hostingController loadSuggestedFriends];
    } else {
        self.needsInitialSuggestionsLoad = YES;
    }
}

- (void)openUserProfile:(NSDictionary<NSString *, id> *)profile {
    NewsBlurAppDelegate *delegate = self.appDelegate ?: NewsBlurAppDelegate.shared;
    id userId = profile[@"user_id"];
    if (!userId || userId == [NSNull null]) {
        return;
    }

    NSString *username = [profile[@"username"] isKindOfClass:[NSString class]] ? profile[@"username"] : @"";
    delegate.activeUserProfileId = [NSString stringWithFormat:@"%@", userId];
    delegate.activeUserProfileName = username;
    [self.view endEditing:YES];

    UserProfileViewController *newUserProfile = [[UserProfileViewController alloc] init];
    newUserProfile.navigationItem.rightBarButtonItem = [WindowLightSheetHelper makeCloseBarButtonItemWithTarget:self action:@selector(hideUserProfileModal)];
    newUserProfile.navigationItem.title = username;
    delegate.userProfileViewController = newUserProfile;

    UINavigationController *navigation = self.navigationController ?: delegate.modalNavigationController;
    [WindowLightSheetHelper styleNavigationBar:navigation.navigationBar];
    [navigation setNavigationBarHidden:NO animated:YES];
    [navigation pushViewController:newUserProfile animated:YES];
    [newUserProfile getUserProfile];
}

- (void)hideUserProfileModal {
    [self doCancelButton];
}

- (BOOL)disablesAutomaticKeyboardDismissal {
    return NO;
}

#pragma mark - UITableViewDataSource (Legacy Header Conformance)

// FriendsListViewController.h retains <UITableViewDataSource> so the header signature stays unchanged.
- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return 0;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    return [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:nil];
}

@end
