#import "NewsBlur-Swift.h"
//
//  FriendsListViewController.m
//  NewsBlur
//
//  Created by Roy Yang on 7/1/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import "FriendsListViewController.h"
#import "NewsBlurAppDelegate.h"
#import "UserProfileViewController.h"
#import "ProfileBadge.h"
#import "MBProgressHUD.h"
#import "UISearchBar+Field.h"

@implementation UINavigationController (DelegateAutomaticDismissKeyboard)
- (BOOL)disablesAutomaticKeyboardDismissal {
    return [self.topViewController disablesAutomaticKeyboardDismissal];
}
@end

@interface FriendsListViewController()

@property (readwrite) BOOL inSearch_;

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

- (void)viewDidLoad
{
    [super viewDidLoad];
    
    self.navigationItem.title = [NBLocalization text:@"Find Friends"];
    self.navigationItem.rightBarButtonItem = [WindowLightSheetHelper makeCloseBarButtonItemWithTarget:self action:@selector(dismissFriendsSheet)];
    
    // Do any additional setup after loading the view from its nib.
    self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate]; 
    
    self.view.frame = CGRectMake(0, 0, 320, 416);
    self.preferredContentSize = self.view.frame.size;
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
    [self updateTheme];
    [WindowLightSheetHelper styleNavigationBar:self.navigationController.navigationBar];
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    self.friendsTable.backgroundColor = WindowLightSheetHelper.backgroundColor;
    self.friendsTable.separatorColor = WindowLightSheetHelper.separatorColor;
    self.friendSearchBar.barTintColor = WindowLightSheetHelper.backgroundColor;
    self.friendSearchBar.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [self.friendSearchBar becomeFirstResponder];
}

- (void)dismissFriendsSheet {
    [self dismissViewControllerAnimated:YES completion:nil];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];

    // FriendsListViewController.m follows the system search height instead of the XIB's original 44-point bar.
    CGRect bounds = self.view.bounds;
    CGSize searchSize = [self.friendSearchBar sizeThatFits:CGSizeMake(CGRectGetWidth(bounds), CGFLOAT_MAX)];
    CGFloat searchHeight = MAX(44, searchSize.height);
    CGRect searchFrame = CGRectMake(0, 0, CGRectGetWidth(bounds), searchHeight);
    if (!CGRectEqualToRect(self.friendSearchBar.frame, searchFrame)) {
        self.friendSearchBar.frame = searchFrame;
    }
    CGRect tableFrame = CGRectMake(0, CGRectGetMaxY(searchFrame), CGRectGetWidth(bounds),
                                  MAX(0, CGRectGetHeight(bounds) - CGRectGetMaxY(searchFrame)));
    if (!CGRectEqualToRect(self.friendsTable.frame, tableFrame)) {
        self.friendsTable.frame = tableFrame;
    }
    [self.friendsTable layoutIfNeeded];
    for (UITableViewCell *cell in self.friendsTable.visibleCells) {
        [self layoutProfileContentInCell:cell];
    }
}

- (void)layoutProfileContentInCell:(UITableViewCell *)cell {
    [cell layoutIfNeeded];
    for (UIView *content in cell.contentView.subviews) {
        if ([content isKindOfClass:[ProfileBadge class]]) {
            ProfileBadge *badge = (ProfileBadge *)content;
            // FriendsListViewController.m sizes the badge inside the area reserved by the outer cell for content.
            badge.frame = CGRectInset(cell.contentView.bounds, 5, 5);
            [badge setNeedsLayout];
            [badge layoutIfNeeded];
            CGFloat width = CGRectGetWidth(badge.contentView.bounds);
            UILabel *labels[] = {badge.username, badge.userDescription, badge.userLocation};
            for (NSUInteger index = 0; index < sizeof(labels) / sizeof(labels[0]); index++) {
                UILabel *label = labels[index];
                if (!label) continue;
                CGRect frame = label.frame;
                frame.size.width = MAX(0, width - CGRectGetMinX(frame) - 10);
                label.frame = frame;
            }
        } else if ([content isKindOfClass:[UILabel class]]) {
            content.frame = cell.contentView.bounds;
        }
    }
}

- (void)updateTheme {
    self.view.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x1C1C1E, 0x111111);
    self.friendsTable.backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0x1C1C1E, 0x111111);

    UIColor *searchBarBackground = UIColorFromLightSepiaMediumDarkRGB(0xE3E6E0, 0xF3E2CB, 0x2C2C2E, 0x1C1C1E);
    UIColor *searchFieldBackground = UIColorFromLightSepiaMediumDarkRGB(0xF7F8F5, 0xF3E2CB, 0x3A3A3C, 0x2C2C2E);
    UIColor *searchTextColor = UIColorFromLightSepiaMediumDarkRGB(0x0, 0x3C3226, 0xFFFFFF, 0xFFFFFF);
    UIColor *searchTintColor = UIColorFromLightSepiaMediumDarkRGB(0x4C4C4C, 0x5C4A3D, 0xFFFFFF, 0xFFFFFF);
    UIColor *searchPlaceholderColor = UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0x8F918B, 0x8F918B);

    self.friendSearchBar.barStyle = ThemeManager.shared.isDarkTheme ? UIBarStyleBlack : UIBarStyleDefault;
    self.friendSearchBar.backgroundColor = searchBarBackground;
    self.friendSearchBar.barTintColor = searchBarBackground;
    self.friendSearchBar.tintColor = searchTintColor;
    self.friendSearchBar.keyboardAppearance = ThemeManager.shared.isDarkTheme ? UIKeyboardAppearanceDark : UIKeyboardAppearanceDefault;

    UITextField *searchField = self.friendSearchBar.nb_searchField;
    if (searchField) {
        searchField.backgroundColor = searchFieldBackground;
        searchField.textColor = searchTextColor;
        searchField.tintColor = searchTintColor;
        if (searchField.placeholder.length > 0) {
            searchField.attributedPlaceholder = [[NSAttributedString alloc]
                                                 initWithString:searchField.placeholder
                                                 attributes:@{NSForegroundColorAttributeName: searchPlaceholderColor}];
        }
    }
}

//- (BOOL)shouldAutorotateToInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation {
//	return YES;
//}
//
//- (void)didRotateFromInterfaceOrientation:(UIInterfaceOrientation)fromInterfaceOrientation {
//    [self.friendsTable reloadData];
//}

- (void)doCancelButton {
    [appDelegate.modalNavigationController dismissViewControllerAnimated:YES completion:nil];
}

#pragma mark - UISearchBar delegate methods

- (void)searchBar:(UISearchBar *)searchBar textDidChange:(NSString *)searchText {
    if (searchText.length == 0) {
        self.userProfiles = nil; 
        self.inSearch_ = NO;
        [self.friendsTable reloadData];
    } else {
        self.inSearch_ = YES;
        [self loadFriendsList:searchText];
    }
}

- (void)searchBarTextDidEndEditing:(UISearchBar *)theSearchBar {
    [theSearchBar resignFirstResponder];
}

- (void)searchBarSearchButtonClicked:(UISearchBar *)searchBar {
    [searchBar resignFirstResponder];
}

- (void)searchBarCancelButtonClicked:(UISearchBar *)searchBar {
    searchBar.text = nil;
}

- (void)loadFriendsList:(NSString *)query {    
    NSString *urlString = [NSString stringWithFormat:@"%@/social/find_friends?query=%@&limit=10",
                           self.appDelegate.url,
                           query];
    [appDelegate GET:urlString parameters:nil target:self success:@selector(requestFinished:) failure:@selector(informError:)];
}

- (void)loadSuggestedFriendsList {
    NSString *urlString = [NSString stringWithFormat:@"%@/social/load_user_friends",
                           self.appDelegate.url];
    [appDelegate GET:urlString parameters:nil target:self success:@selector(loadSuggestedFriendsListFinished:) failure:@selector(informError:)];
}

- (void)loadSuggestedFriendsListFinished:(NSDictionary *)results {
    int code = [[results valueForKey:@"code"] intValue];
    if (code == -1) {
        return;
    }
    
    self.suggestedUserProfiles = [results objectForKey:@"recommended_users"];
    [self.friendsTable reloadData];
}

- (void)requestFinished:(NSDictionary *)results {
    if (self.inSearch_) {
        [MBProgressHUD hideHUDForView:self.view animated:YES];
        int code = [[results valueForKey:@"code"] intValue];
        if (code == -1) {
            return;
        }
        
        self.userProfiles = [results objectForKey:@"profiles"];
        
        [self.friendsTable reloadData];
    }
    
}

- (BOOL)disablesAutomaticKeyboardDismissal {
    return NO;
}

#pragma mark - Table view data source

- (CGFloat)tableView:(UITableView *)tableView heightForHeaderInSection:(NSInteger)section {
    return 0;
//    if (self.inSearch_){
//        return 0;
//    } else {
//        if (!self.isPhone){
//            return 28;
//        }else{
//            return 21;
//        }
//    }
}

- (UIView *)tableView:(UITableView *)tableView 
viewForHeaderInSection:(NSInteger)section {
    int headerLabelHeight, folderImageViewY;
    
    if (!self.isPhone) {
        headerLabelHeight = 28;
        folderImageViewY = 3;
    } else {
        headerLabelHeight = 20;
        folderImageViewY = 0;
    }
    
    // create the parent view that will hold header Label
    UIControl* customView = [[UIControl alloc] 
                             initWithFrame:CGRectMake(0.0, 0.0, 
                                                      tableView.bounds.size.width, headerLabelHeight + 1)];
    UIView *borderTop = [[UIView alloc] 
                         initWithFrame:CGRectMake(0.0, 0, 
                                                  tableView.bounds.size.width, 1.0)];
    borderTop.backgroundColor = UIColorFromRGB(0xe0e0e0);
    borderTop.opaque = NO;
    [customView addSubview:borderTop];
    
    
    UIView *borderBottom = [[UIView alloc] 
                            initWithFrame:CGRectMake(0.0, headerLabelHeight, 
                                                     tableView.bounds.size.width, 1.0)];
    borderBottom.backgroundColor = [UIColorFromRGB(0xB7BDC6) colorWithAlphaComponent:0.5];
    borderBottom.opaque = NO;
    [customView addSubview:borderBottom];
    
    UILabel * headerLabel = [[UILabel alloc] initWithFrame:CGRectZero];
    customView.opaque = NO;
    headerLabel.backgroundColor = [UIColor clearColor];
    headerLabel.opaque = NO;
    headerLabel.textColor = [UIColor colorWithRed:0.3 green:0.3 blue:0.3 alpha:1.0];
    headerLabel.highlightedTextColor = UIColorFromRGB(NEWSBLUR_WHITE_COLOR);
    headerLabel.font = [UIFont boldSystemFontOfSize:11];
    headerLabel.frame = CGRectMake(36.0, 1.0, 286.0, headerLabelHeight);
    headerLabel.shadowColor = [UIColor colorWithRed:.94 green:0.94 blue:0.97 alpha:1.0];
    headerLabel.shadowOffset = CGSizeMake(0.0, 1.0);
    headerLabel.text = [NBLocalization text:@"RECOMMENDED PEOPLE TO FOLLOW"];
    
    customView.backgroundColor = [UIColorFromRGB(0xD7DDE6)
                                  colorWithAlphaComponent:0.8];
    [customView addSubview:headerLabel];
    
    UIImage *folderImage;
    int folderImageViewX = 10;
    
    folderImage = [UIImage imageNamed:@"group.png"];
    folderImageViewX = 9;
    UIImageView *folderImageView = [[UIImageView alloc] initWithImage:folderImage];
    folderImageView.frame = CGRectMake(folderImageViewX, folderImageViewY, 20, 20);
    [customView addSubview:folderImageView];    
    // FriendsListViewController.m lays the header out from the left edge and mirrors it for Arabic and Hebrew.
    if (NBLocalization.isRightToLeft) {
        headerLabel.frame = [NBLocalization directionalRect:headerLabel.frame within:customView.bounds rightToLeft:YES];
        headerLabel.textAlignment = NSTextAlignmentRight;
        folderImageView.frame = [NBLocalization directionalRect:folderImageView.frame within:customView.bounds rightToLeft:YES];
    }
    [customView setAutoresizingMask:UIViewAutoresizingNone];
    return customView;
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView {
    return 1;
}

- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    return 140;
}

- (void)searchDisplayController:(UISearchController *)controller didLoadSearchResultsTableView:(UITableView *)tableView {
    tableView.rowHeight = 140.0f;
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {    
    NSArray *profiles = self.inSearch_ ? self.userProfiles : self.suggestedUserProfiles;
    return MAX(1, profiles.count);
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    CGRect vb = self.view.bounds;
    
    static NSString *CellIdentifier = @"ProfileBadgeCellIdentifier";
    UITableViewCell *cell = [tableView 
                             dequeueReusableCellWithIdentifier:CellIdentifier];
    
    if (cell == nil) {
        cell = [[UITableViewCell alloc] 
                initWithStyle:UITableViewCellStyleDefault 
                reuseIdentifier:CellIdentifier];
    } else {
        [[[cell contentView] subviews] makeObjectsPerformSelector: @selector(removeFromSuperview)];
    }
    
    // FriendsListViewController.m uses the same source for recommended profiles, search results, and profile navigation.
    NSArray *profiles = self.inSearch_ ? self.userProfiles : self.suggestedUserProfiles;
    cell.accessoryType = UITableViewCellAccessoryNone;
    if (indexPath.row < profiles.count) {
        ProfileBadge *badge = [[ProfileBadge alloc] init];
        CGFloat badgeWidth = MAX(0, CGRectGetWidth(cell.contentView.bounds) - 10);
        badge.frame = CGRectMake(5, 5, badgeWidth, 130);
        [badge refreshWithProfile:profiles[indexPath.row] showStats:NO withWidth:badgeWidth];
        [cell.contentView addSubview:badge];
        cell.accessoryType = UITableViewCellAccessoryDetailDisclosureButton;
    } else {
        UILabel *message = [[UILabel alloc] initWithFrame:CGRectMake(0, 0, vb.size.width, 140)];
        message.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
        message.text = self.inSearch_ ? [NBLocalization text:@"No results."] : [NBLocalization text:@"No friends to suggest."];
        message.textColor = UIColorFromRGB(0x7a7a7a);
        message.font = [UIFont fontWithName:@"WhitneySSm-Medium" size:vb.size.width > 320 ? 21.0 : 15.0];
        message.textAlignment = NSTextAlignmentCenter;
        [cell.contentView addSubview:message];
    }
    
    cell.backgroundColor = UIColorFromRGB(NEWSBLUR_WHITE_COLOR);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    
    return cell;
}

- (void)tableView:(UITableView *)tableView willDisplayCell:(UITableViewCell *)cell forRowAtIndexPath:(NSIndexPath *)indexPath {
    [self layoutProfileContentInCell:cell];
}

- (void)scrollViewWillBeginDragging:(UIScrollView *)scrollView {
    [self.friendSearchBar resignFirstResponder];
}

-(void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    [self.friendSearchBar resignFirstResponder];
}

- (void)tableView:(UITableView *)tableView accessoryButtonTappedForRowWithIndexPath:(NSIndexPath *)indexPath {
    NSArray *profiles = self.inSearch_ ? self.userProfiles : self.suggestedUserProfiles;
    if (indexPath.row >= profiles.count) return;
    NSDictionary *profile = profiles[indexPath.row];
    appDelegate.activeUserProfileId = [NSString stringWithFormat:@"%@", profile[@"user_id"]];
    appDelegate.activeUserProfileName = profile[@"username"];
    [self.friendSearchBar resignFirstResponder];
    
    // adding Done button
    UIBarButtonItem *donebutton = [[UIBarButtonItem alloc]
                                   initWithTitle:[NBLocalization text:@"Close"]
                                   style:UIBarButtonItemStyleDone 
                                   target:self 
                                   action:@selector(hideUserProfileModal)];
    
    // instantiate a new userProfileController
    UserProfileViewController *newUserProfile = [[UserProfileViewController alloc] init];
    newUserProfile.navigationItem.rightBarButtonItem = donebutton;
    newUserProfile.navigationItem.title = appDelegate.activeUserProfileName;
    appDelegate.userProfileViewController = newUserProfile; 
    [appDelegate.modalNavigationController showViewController:newUserProfile sender:self];
    [appDelegate.userProfileViewController getUserProfile];
}

- (void)hideUserProfileModal {
    [appDelegate.modalNavigationController dismissViewControllerAnimated:YES completion:nil];

}

@end
