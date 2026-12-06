//
//  MarkReadMenuViewController.m
//  NewsBlur
//
//  Created by David Sinclair on 2015-11-13.
//  Copyright © 2015 NewsBlur. All rights reserved.
//

#import "MarkReadMenuViewController.h"
#import "NewsBlurAppDelegate.h"
#import "StoriesCollection.h"
#import "MenuTableViewCell.h"
#import "NewsBlur-Swift.h"

NSString * const MarkReadMenuTitle = @"title";
NSString * const MarkReadMenuIcon = @"icon";
NSString * const MarkReadMenuIconColor = @"iconColor";
NSString * const MarkReadMenuDays = @"days";
NSString * const MarkReadMenuOlderNewer = @"olderNewer";
NSString * const MarkReadMenuHandler = @"handler";

typedef NS_ENUM(NSUInteger, MarkReadMenuOlderNewerMode)
{
    MarkReadMenuOlderNewerModeOlder = -1,
    MarkReadMenuOlderNewerModeToggle = 0,
    MarkReadMenuOlderNewerModeNewer = 1
};


@interface MarkReadMenuViewController ()

@property (nonatomic, strong, readonly) NewsBlurAppDelegate *appDelegate;
@property (nonatomic, strong) NSMutableArray *menuOptions;
@property (nonatomic) BOOL marked;

@end

@implementation MarkReadMenuViewController

#define kMenuOptionHeight 44

- (void)viewDidLoad {
    [super viewDidLoad];
    
    self.menuTableView.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    self.menuTableView.separatorStyle = UITableViewCellSeparatorStyleNone;
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
    [self buildMenuOptions];
    
    [self.menuTableView reloadData];
}

- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];
    
    if (self.completionHandler) {
        self.completionHandler(self.marked);
    }
}

// allow keyboard comands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

- (CGSize)preferredContentSize {
    CGSize size = CGSizeMake(300.0, 5 * kMenuOptionHeight);
    
    if (self.olderNewerStoriesCollection) {
        size = CGSizeMake(300.0, 3 * kMenuOptionHeight);
    } else if (self.visibleUnreadCount) {
        size = CGSizeMake(300.0, 6 * kMenuOptionHeight);
    }
    
    size.height = size.height + (self.extraItems.count * kMenuOptionHeight);
    
    return size;
}

- (void)buildMenuOptions {
    self.marked = NO;
    self.menuOptions = [NSMutableArray array];
    
    if (self.olderNewerStoriesCollection) {
        [self.olderNewerStoriesCollection calculateStoryLocations];
        
        if ([self.olderNewerStoriesCollection isStoryUnread:self.olderNewerStory]) {
            [self addTitle:[NBLocalization text:@"Mark as read"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeToggle];
        } else {
            [self addTitle:[NBLocalization text:@"Mark as unread"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeToggle];
        }
        
        // MarkReadMenuViewController.m: newer and older go by dates, in relevance order as in Newest first.
        if (![self.olderNewerStoriesCollection.activeOrder isEqualToString:@"oldest"]) {
            [self addTitle:[NBLocalization text:@"Mark newer stories read"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeNewer];
            [self addTitle:[NBLocalization text:@"Mark older stories read"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeOlder];
        } else {
            [self addTitle:[NBLocalization text:@"Mark older stories read"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeOlder];
            [self addTitle:[NBLocalization text:@"Mark newer stories read"] iconName:@"menu_icn_markread.png" olderNewerMode:MarkReadMenuOlderNewerModeNewer];
        }
    } else {
        [self addTitle:[NBLocalization markReadTitle:self.collectionTitle] iconName:@"menu_icn_markread.png" days:0];
        
        if (self.visibleUnreadCount) {
            NSString *stories = self.visibleUnreadCount == 1 ? [NBLocalization text:@"Mark this story as read"] : [NBLocalization plural:@"Mark these %@ stories read" count:@(self.visibleUnreadCount)];
            
            [self addTitle:stories iconName:@"menu_icn_markread.png" days:-1];
        }
        
        // Might want different icons for each
        [self addTitle:[NBLocalization text:@"Mark read older than 1 day"] iconName:@"menu_icn_markread.png" days:1];
        [self addTitle:[NBLocalization text:@"Mark read older than 3 days"] iconName:@"menu_icn_markread.png" days:3];
        [self addTitle:[NBLocalization text:@"Mark read older than 7 days"] iconName:@"menu_icn_markread.png" days:7];
        [self addTitle:[NBLocalization text:@"Mark read older than 14 days"] iconName:@"menu_icn_markread.png" days:14];
    }
    
    for (NSDictionary *item in self.extraItems) {
        if (item[MarkReadMenuIconColor]) {
            [self addTitle:item[MarkReadMenuTitle] iconName:item[MarkReadMenuIcon] iconColor:item[MarkReadMenuIconColor] handler:item[MarkReadMenuHandler]];
        } else {
            [self addTitle:item[MarkReadMenuTitle] iconName:item[MarkReadMenuIcon] handler:item[MarkReadMenuHandler]];
        }
    }
}

- (void)addTitle:(NSString *)title iconName:(NSString *)iconName olderNewerMode:(MarkReadMenuOlderNewerMode)mode {
    [self.menuOptions addObject:@{MarkReadMenuTitle : title, MarkReadMenuIcon : [UIImage imageNamed:iconName], MarkReadMenuOlderNewer : @(mode)}];
}

- (void)addTitle:(NSString *)title iconName:(NSString *)iconName days:(NSInteger)days {
    [self.menuOptions addObject:@{MarkReadMenuTitle : title, MarkReadMenuIcon : [UIImage imageNamed:iconName], MarkReadMenuDays : @(days)}];
}

- (void)addTitle:(NSString *)title iconName:(NSString *)iconName handler:(void (^)(void))handler {
    [self.menuOptions addObject:@{MarkReadMenuTitle : title, MarkReadMenuIcon : [UIImage imageNamed:iconName], MarkReadMenuHandler : handler}];
}

- (void)addTitle:(NSString *)title iconName:(NSString *)iconName iconColor:(UIColor *)iconColor handler:(void (^)(void))handler {
    UIImage *image = [Utilities imageWithImage:[UIImage imageNamed:iconName] convertToSize:CGSizeMake(20.0, 20.0)];
    image = [image imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    
    [self.menuOptions addObject:@{MarkReadMenuTitle : title, MarkReadMenuIcon : image, MarkReadMenuIconColor : iconColor, MarkReadMenuHandler : handler}];
}

#pragma mark -
#pragma mark - Table view data source

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return self.menuOptions.count;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    static NSString *CellIndentifier = @"Cell";
    UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:CellIndentifier];
    
    if (cell == nil) {
        cell = [[MenuTableViewCell alloc] initWithStyle:UITableViewCellStyleDefault reuseIdentifier:CellIndentifier];
    }
    
    NSDictionary *options = self.menuOptions[indexPath.row];
    
    cell.textLabel.text = options[MarkReadMenuTitle];
    cell.imageView.image = options[MarkReadMenuIcon];
    cell.imageView.contentMode = UIViewContentModeScaleAspectFit;
    
    if (options[MarkReadMenuIconColor]) {
        cell.imageView.tintColor = options[MarkReadMenuIconColor];
    } else {
        cell.imageView.tintColor = nil;
    }
    
    return cell;
}

- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    return kMenuOptionHeight;
}

- (NSIndexPath *)tableView:(UITableView *)tableView willSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    if (indexPath.row >= self.menuOptions.count) {
        return nil;
    }
    return indexPath;
}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    self.marked = YES;
    
    NSDictionary *options = self.menuOptions[indexPath.row];
    
    if (options[MarkReadMenuHandler]) {
        void (^handler)(void) = options[MarkReadMenuHandler];
        
        [self dismissViewControllerAnimated:YES completion:^{
            handler();
            [tableView deselectRowAtIndexPath:indexPath animated:YES];
        }];
        
        return;
    }
    else if (self.olderNewerStoriesCollection) {
        MarkReadMenuOlderNewerMode mode = [options[MarkReadMenuOlderNewer] integerValue];
        
        if (mode == MarkReadMenuOlderNewerModeToggle) {
            [self.olderNewerStoriesCollection toggleStoryUnread];
        } else {
            NSInteger timestamp = [[self.olderNewerStory objectForKey:@"story_timestamp"] integerValue];
            BOOL older = mode == MarkReadMenuOlderNewerModeOlder;
            
            // MarkReadMenuViewController.m closes the menu before marking, so a question the mark asks first
            // (TeamMarkRead.swift) is not closed along with the menu.
            FeedDetailViewController *feedDetail = self.appDelegate.feedDetailViewController;
            [self dismissViewControllerAnimated:YES completion:^{
                [feedDetail markFeedsReadFromTimestamp:timestamp andOlder:older];
            }];
            [tableView deselectRowAtIndexPath:indexPath animated:YES];
            return;
        }
    } else {
        NSInteger days = [options[MarkReadMenuDays] integerValue];
        
        if (days < 0 && [TeamMarkRead needsQuestionForStoriesOfFeedIds:[TeamMarkRead visibleUnreadFeedIds]]) {
            // MarkReadMenuViewController.m closes the menu as not yet marked and asks whether to mark the visible
            // stories, which reaches teammates (TeamMarkRead.swift); only once they agree are the stories marked.
            self.marked = NO;
            void (^completionHandler)(BOOL) = self.completionHandler;
            FeedsViewController *feeds = self.appDelegate.feedsViewController;
            [self dismissViewControllerAnimated:YES completion:^{
                [TeamMarkRead askBeforeMarkingStoriesOfFeedIds:[TeamMarkRead visibleUnreadFeedIds] confirmed:^{
                    [feeds markVisibleStoriesReadWithoutAsking];
                    if (completionHandler) completionHandler(YES);
                }];
            }];
            [tableView deselectRowAtIndexPath:indexPath animated:YES];
            return;
        } else if (days < 0) {
            [self.appDelegate.feedsViewController markVisibleStoriesReadWithoutAsking];
        } else if ([TeamMarkRead needsQuestionForFeedIds:self.feedIds wholeSites:days == 0]) {
            // MarkReadMenuViewController.m closes the menu as not yet marked, asks whether to mark the team's sites
            // (TeamMarkRead.swift), and only once they agree marks them and tells its caller, which may move on.
            self.marked = NO;
            void (^completionHandler)(BOOL) = self.completionHandler;
            NSArray *feedIds = self.feedIds;
            NewsBlurAppDelegate *appDelegate = self.appDelegate;
            [self dismissViewControllerAnimated:YES completion:^{
                [TeamMarkRead askBeforeMarkingFeedIds:feedIds wholeSites:days == 0 confirmed:^{
                    [appDelegate.feedsViewController markFeedsReadWithoutAsking:feedIds cutoffDays:days];
                    [appDelegate.feedsViewController reloadFeedTitlesTable];
                    [appDelegate.feedsViewController refreshHeaderCounts];
                    if (completionHandler) completionHandler(YES);
                }];
            }];
            [tableView deselectRowAtIndexPath:indexPath animated:YES];
            return;
        } else {
            [self.appDelegate.feedsViewController markFeedsRead:self.feedIds cutoffDays:days];
        }
    }
    
    [self dismissViewControllerAnimated:YES completion:nil];
    
    [tableView deselectRowAtIndexPath:indexPath animated:YES];
}

- (NewsBlurAppDelegate *)appDelegate {
    return [NewsBlurAppDelegate sharedAppDelegate];
}

@end
