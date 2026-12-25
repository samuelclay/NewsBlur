#import "NewsBlur-Swift.h"
//
//  NotificationsViewController.m
//  NewsBlur
//
//  Created by Samuel Clay on 11/23/16.
//  Copyright © 2016 NewsBlur. All rights reserved.
//

#import "NotificationsViewController.h"
#import "NotificationFeedCell.h"

@interface NotificationsViewController ()
// NotificationsViewController.m draws the rows TeamNotifyYoursView.swift lists: the team's blocks, "From your team"
// and "Your checkup" for someone on a team, and for everyone else the rows it always had.
@property (nonatomic, strong) TeamNotifyYoursRows *teamRows;
@property (nonatomic, strong) UIView *sheetHeaderView;
@end

@implementation NotificationsViewController

@synthesize notificationsTable;
@synthesize feedId;

- (void)viewDidLoad {
    [super viewDidLoad];
    
    self.sheetHeaderView = [WindowLightSheetHelper makeHeaderViewWithTitle:[NBLocalization text:@"Notifications"]
                                                                  subtitle:nil
                                                                    target:self
                                                               closeAction:@selector(doCancelButton)];
    [self.view addSubview:self.sheetHeaderView];

    notificationsTable = [[UITableView alloc] init];
    notificationsTable.translatesAutoresizingMaskIntoConstraints = NO;
    notificationsTable.delegate = self;
    notificationsTable.dataSource = self;
    notificationsTable.separatorStyle = UITableViewCellSeparatorStyleNone;
    if (@available(iOS 15.0, *)) {
        notificationsTable.sectionHeaderTopPadding = 0;
    }

    [self.view addSubview:notificationsTable];

    [NSLayoutConstraint activateConstraints:@[
        [self.sheetHeaderView.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor],
        [self.sheetHeaderView.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [self.sheetHeaderView.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [notificationsTable.topAnchor constraintEqualToAnchor:self.sheetHeaderView.bottomAnchor],
        [notificationsTable.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [notificationsTable.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [notificationsTable.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];
}

- (void)didReceiveMemoryWarning {
    [super didReceiveMemoryWarning];
    // Dispose of any resources that can be recreated.
}

- (void)doCancelButton {
    [self dismissViewControllerAnimated:YES completion:nil];
}


- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [WindowLightSheetHelper refreshHeaderTheme:self.sheetHeaderView title:nil subtitle:nil];
    notificationsTable.backgroundColor = WindowLightSheetHelper.backgroundColor;
    notificationsTable.separatorColor = WindowLightSheetHelper.separatorColor;
    notificationsTable.sectionIndexColor = WindowLightSheetHelper.textSecondaryColor;
    notificationsTable.sectionIndexBackgroundColor = WindowLightSheetHelper.backgroundColor;
    
    notificationFeedIds = [appDelegate.notificationFeedIds copy];
    [TeamNotifyOwn screenOpened];
    self.teamRows = [[TeamNotifyYoursRows alloc] initWithFeedId:self.feedId feedIds:notificationFeedIds];
    __weak NotificationsViewController *weakSelf = self;
    self.teamRows.reload = ^{
        [weakSelf.notificationsTable reloadData];
    };
    [notificationsTable reloadData];
    
    [notificationsTable setContentOffset:CGPointZero];
}

// NotificationsViewController.m opens at the top every time, with the site's own section first. The sheet brought the
// table back to where it was last left after viewWillAppear, so the top is set again once the view is in place.
- (void)viewIsAppearing:(BOOL)animated {
    [super viewIsAppearing:animated];
    [notificationsTable layoutIfNeeded];
    [notificationsTable setContentOffset:CGPointMake(0, -notificationsTable.adjustedContentInset.top) animated:NO];
}

- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    NSLog(@"notifications table: %@ / %@", NSStringFromCGRect(notificationsTable.frame), NSStringFromCGRect(self.view.frame));
}
#pragma mark - Table view delegate


- (CGFloat)tableView:(UITableView *)tableView heightForHeaderInSection:(NSInteger)section {
    return 36;
}

- (UIView *)tableView:(UITableView *)tableView
viewForHeaderInSection:(NSInteger)section {
    const CGFloat headerLabelHeight = 36.0;
    
    UIControl *customView = [[UIControl alloc]
                             initWithFrame:CGRectMake(0.0, 0.0, tableView.bounds.size.width, headerLabelHeight)];
    customView.backgroundColor = WindowLightSheetHelper.backgroundColor;

    UILabel *headerLabel = [[UILabel alloc] initWithFrame:CGRectMake(20.0, 10.0, tableView.bounds.size.width - 40.0, 20.0)];
    headerLabel.backgroundColor = [UIColor clearColor];
    headerLabel.textColor = WindowLightSheetHelper.textSecondaryColor;
    headerLabel.font = [UIFont systemFontOfSize:12 weight:UIFontWeightSemibold];
    headerLabel.text = [self.teamRows headerForSection:section];
    [customView addSubview:headerLabel];
    [customView setAutoresizingMask:UIViewAutoresizingNone];
    return customView;
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView {
    return self.teamRows.sectionCount;
}

- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    if ([self.teamRows isDrawnHereAtIndexPath:indexPath]) {
        return UITableViewAutomaticDimension;
    }
    // NotificationsViewController.m makes room for How often under a site with a channel on (NotificationFrequency.swift),
    // reading the person's own setting on a team site.
    NSString *rowFeedId = [self.teamRows feedIdAtIndexPath:indexPath];
    NSDictionary *feed = rowFeedId ? [appDelegate.dictFeeds objectForKey:rowFeedId] : nil;
    return [NotificationFrequencyControl rowHeightForFeed:[TeamNotifyOwn ownSettingOf:feed] width:CGRectGetWidth(tableView.bounds)];
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return [self.teamRows rowCountInSection:section];
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    UITableViewCell *drawn = [self.teamRows cellForIndexPath:indexPath];
    if (drawn) {
        return drawn;
    }
    if ([self.teamRows isEmptyAtIndexPath:indexPath]) {
        UITableViewCell *cell = [[UITableViewCell alloc] init];
        cell.selectionStyle = UITableViewCellSelectionStyleNone;
        cell.backgroundColor = [UIColor clearColor];
        CGRect vb = self.view.bounds;
        CGFloat height = [self tableView:tableView heightForRowAtIndexPath:indexPath];
        UILabel *msg = [[UILabel alloc] initWithFrame:CGRectMake(0, 0, vb.size.width, height)];
        [cell.contentView addSubview:msg];
        msg.text = [NBLocalization text:@"No notifications yet."];
        msg.textColor = UIColorFromRGB(0x7a7a7a);
        if (vb.size.width > 320) {
            msg.font = [UIFont fontWithName:@"WhitneySSm-Medium" size: 21.0];
        } else {
            msg.font = [UIFont fontWithName:@"WhitneySSm-Medium" size: 15.0];
        }
        msg.textAlignment = NSTextAlignmentCenter;
        
        return cell;
    }
    
    static NSString *CellIdentifier = @"NotificationFeedCellIdentifier";
    NotificationFeedCell *cell = [tableView
                             dequeueReusableCellWithIdentifier:CellIdentifier];
    
    if (cell == nil) {
        cell = [[NotificationFeedCell alloc]
                initWithStyle:UITableViewCellStyleValue1
                reuseIdentifier:CellIdentifier];
    }

    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    
    NSString *feedIdStr = [self.teamRows feedIdAtIndexPath:indexPath];
    NSDictionary *feed = [appDelegate.dictFeeds objectForKey:feedIdStr];
    cell.feedId = feedIdStr;
    cell.textLabel.text = [feed objectForKey:@"feed_title"];
    cell.imageView.image = [self.appDelegate getFavicon:feedIdStr isSocial:NO isSaved:NO];
    cell.detailTextLabel.text = [NBLocalization plural:@"%@ stories/month" count:feed[@"average_stories_per_month"]];
    
    return cell;
}

@end
