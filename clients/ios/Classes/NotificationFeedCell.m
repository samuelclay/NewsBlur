#import "NewsBlur-Swift.h"
//
//  NotificationFeedCell.m
//  NewsBlur
//
//  Created by Samuel Clay on 11/23/16.
//  Copyright © 2016 NewsBlur. All rights reserved.
//

#import "NotificationFeedCell.h"
#import "NewsBlurAppDelegate.h"

@interface NotificationFeedCell ()

// NotificationFeedCell.m keeps each control's left-to-right frame so a right-to-left layout pass can mirror it
// without compounding earlier passes.
@property (nonatomic, strong) NSMapTable<UIView *, NSValue *> *leftToRightControlFrames;

@end

@implementation NotificationFeedCell

- (id)initWithStyle:(UITableViewCellStyle)style reuseIdentifier:(NSString *)reuseIdentifier
{
    if ((self = [super initWithStyle:style reuseIdentifier:reuseIdentifier])) {
        // Initialization code
        self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];

        self.tintColor = UIColorFromRGB(0x707070);
        self.textLabel.font = [UIFont fontWithName:@"WhitneySSm-Medium" size:15.0];
        self.detailTextLabel.font = [UIFont fontWithName:@"WhitneySSm-Book" size:14.0];
        [self setSeparatorInset:UIEdgeInsetsMake(0, 38, 0, 0)];
        UIView *background = [[UIView alloc] init];
        [background setBackgroundColor:UIColorFromRGB(0xFFFFFF)];
        [self setBackgroundView:background];
        
        UIView *selectedBackground = [[UIView alloc] init];
        [selectedBackground setBackgroundColor:UIColorFromRGB(0xECEEEA)];
        [self setSelectedBackgroundView:selectedBackground];
        
        NSDictionary *controlAttrs = @{NSForegroundColorAttributeName: [UIColor lightGrayColor]};
        self.filterControl = [[UISegmentedControl alloc] initWithItems:@[[NBLocalization text:@"Unread Stories"],
                                                                         [NBLocalization text:@"Focus Stories"]]];
        self.filterControl.tintColor = UIColorFromRGB(0x8F918B);
        [self.filterControl.subviews objectAtIndex:1].accessibilityLabel = [NBLocalization text:@"Focus Stories"];
        [self.filterControl.subviews objectAtIndex:0].accessibilityLabel = [NBLocalization text:@"Unread Stories"];
        [self.filterControl setTitle:[NBLocalization text:@"Unread Stories"] forSegmentAtIndex:0];
        [self.filterControl setTitle:[NBLocalization text:@"Focus Stories"] forSegmentAtIndex:1];
        [self.filterControl setImage:[UIImage imageNamed:@"unread_yellow.png"] forSegmentAtIndex:0];
        [self.filterControl setImage:[UIImage imageNamed:@"unread_green.png"] forSegmentAtIndex:1];
        [self.filterControl setTitleTextAttributes:controlAttrs forState:UIControlStateNormal];
        self.filterControl.frame = CGRectMake(36, 38, CGRectGetWidth(self.frame), 28);
        [self.filterControl addTarget:self action:@selector(changeFilter:) forControlEvents:UIControlEventValueChanged];
        [self.contentView addSubview:self.filterControl];
        self.leftToRightControlFrames = [NSMapTable weakToStrongObjectsMapTable];
        [self.leftToRightControlFrames setObject:[NSValue valueWithCGRect:self.filterControl.frame] forKey:self.filterControl];
        
        CGFloat offset = 0;

        self.emailNotificationTypeButton = [self makeNotificationTypeControlWithTitle:@"Email" offset:&offset];
        self.webNotificationTypeButton = [self makeNotificationTypeControlWithTitle:@"Web" offset:&offset];
        self.iOSNotificationTypeButton = [self makeNotificationTypeControlWithTitle:@"iOS" offset:&offset];
        self.androidNotificationTypeButton = [self makeNotificationTypeControlWithTitle:@"Android" offset:&offset];

        // NotificationFeedCell.m saves How often, under the channels, with the channels and filter as they are
        // (NotificationFrequency.swift).
        self.frequencyControl = [[NotificationFrequencyControl alloc] initWithFrame:CGRectZero];
        __weak NotificationFeedCell *weakSelf = self;
        self.frequencyControl.chosen = ^(NSString *frequency) {
            [weakSelf saveNotificationsWithFrequency:frequency];
        };
        [self.contentView addSubview:self.frequencyControl];
        [self applyTheme];
    }

    return self;
}

// NotificationFeedCell.m colours its controls for the theme as it is now. The Notifications screen keeps its rows from
// one opening to the next, so a row made before the theme changed takes the new one when it is laid out again.
- (void)applyTheme {
    [[ThemeManager themeManager] updateSegmentedControl:self.filterControl];
    for (UIButton *button in @[self.emailNotificationTypeButton, self.webNotificationTypeButton,
                               self.iOSNotificationTypeButton, self.androidNotificationTypeButton]) {
        button.layer.borderColor = UIColorFromLightDarkRGB(0xe7e6e7, 0x303030).CGColor;
        [button setTitleColor:UIColorFromLightDarkRGB(0x909090, 0xaaaaaa) forState:UIControlStateNormal];
        [button setTitleColor:UIColorFromLightDarkRGB(0x0, 0xffffff) forState:UIControlStateSelected];
    }
}

- (UIButton *)makeNotificationTypeControlWithTitle:(NSString *)title offset:(CGFloat *)offset {
    CGRect frame = CGRectMake(36 + *offset, 76, CGRectGetWidth(self.frame) * 0.25, 28);
    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    button.frame = frame;
    
    button.layer.borderWidth = 1.5;
    button.layer.cornerRadius = 8.0;

    button.titleLabel.font = [UIFont systemFontOfSize:14];
    [button setTitle:title forState:UIControlStateNormal];
    
    [button addTarget:self action:@selector(changeNotification:) forControlEvents:UIControlEventTouchUpInside];
    
    *offset += CGRectGetWidth(button.bounds);
    
    [self.contentView addSubview:button];
    [self.leftToRightControlFrames setObject:[NSValue valueWithCGRect:frame] forKey:button];
    
    return button;
}

- (void)layoutSubviews {
    [super layoutSubviews];
    
    self.textLabel.backgroundColor = [UIColor clearColor];
    self.textLabel.textColor = UIColorFromRGB(0x303030);
    self.textLabel.shadowColor = UIColorFromRGB(0xF0F0F0);
    self.textLabel.shadowOffset = CGSizeMake(0, 1);
    self.textLabel.highlightedTextColor = UIColorFromRGB(0x303030);
    self.detailTextLabel.highlightedTextColor = UIColorFromRGB(0x505050);
    self.detailTextLabel.textColor = UIColorFromRGB(0x505050);
    self.backgroundColor = UIColorFromRGB(0xFFFFFF);
    self.backgroundView.backgroundColor = UIColorFromRGB(0xFFFFFF);
    self.selectedBackgroundView.backgroundColor = UIColorFromRGB(0xECEEEA);
    [self applyTheme];

    // NotificationFeedCell.m measures with left-to-right frames. UITableViewCell has already mirrored its labels
    // for a right-to-left interface, so they are read back in left-to-right space first.
    BOOL rightToLeft = self.contentView.nb_isRightToLeft;
    CGRect contentBounds = self.contentView.bounds;
    if (rightToLeft) {
        self.textLabel.frame = [NBLocalization directionalRect:self.textLabel.frame within:contentBounds rightToLeft:YES];
        self.detailTextLabel.frame = [NBLocalization directionalRect:self.detailTextLabel.frame within:contentBounds rightToLeft:YES];
    }
    
    self.imageView.frame = CGRectMake(10.0, 10.0, 16.0, 16.0);
    self.imageView.contentMode = UIViewContentModeScaleAspectFit;
    
    [self.textLabel sizeToFit];
    CGRect frame = self.textLabel.frame;
    frame.origin.x = 35.0;
    frame.size.width = self.detailTextLabel.frame.origin.x - self.textLabel.frame.origin.x;
    self.textLabel.frame = frame;
        CGRect textFrame = self.textLabel.frame;
    textFrame.origin.y = 10;
    self.textLabel.frame = textFrame;

    CGRect detailFrame = self.detailTextLabel.frame;
    detailFrame.origin.y = 10;
    self.detailTextLabel.frame = detailFrame;

    CGFloat detailTextLabelWidth = self.detailTextLabel.attributedText.size.width;
    CGRect detailTextLabelFrame = self.detailTextLabel.frame;
    CGFloat detailTextLabelExtraWidth = detailTextLabelWidth - detailTextLabelFrame.size.width;
    if (detailTextLabelExtraWidth > 0) {
        detailTextLabelFrame.origin.x -= detailTextLabelExtraWidth;
        detailTextLabelFrame.size.width = detailTextLabelWidth;
        self.detailTextLabel.frame = detailTextLabelFrame;
        
        CGRect textLabelFrame = self.textLabel.frame;
        textLabelFrame.size.width = self.detailTextLabel.frame.origin.x - self.textLabel.frame.origin.x;
        self.textLabel.frame = textLabelFrame;
    }
    
    // NotificationFeedCell.m puts the favicon and controls on the right and the statistics on the left.
    if (rightToLeft) {
        for (UIView *view in @[self.imageView, self.textLabel, self.detailTextLabel]) {
            view.frame = [NBLocalization directionalRect:view.frame within:contentBounds rightToLeft:YES];
        }
        for (UIView *control in self.leftToRightControlFrames) {
            CGRect frame = [[self.leftToRightControlFrames objectForKey:control] CGRectValue];
            control.frame = [NBLocalization directionalRect:frame within:contentBounds rightToLeft:YES];
        }
    } else {
        // NotificationFeedCell.m restores the original frames if the language switched back to left to right.
        for (UIView *control in self.leftToRightControlFrames) {
            control.frame = [[self.leftToRightControlFrames objectForKey:control] CGRectValue];
        }
    }
    
    // NotificationFeedCell.m shows the person's own setting alone on a site team rules reach them on ("Also notify
    // me"), never what the rules send them, and the site's setting everywhere else (TeamNotifyYours.swift).
    NSDictionary *feed = [TeamNotifyOwn ownSettingOf:[self.appDelegate.dictFeeds objectForKey:self.feedId]];
    if ([[feed objectForKey:@"notification_filter"] isEqualToString:@"focus"]) {
        self.filterControl.selectedSegmentIndex = 1;
    } else {
        self.filterControl.selectedSegmentIndex = 0;
    }
    
    NSArray *notificationTypes = [feed objectForKey:@"notification_types"];
    [self updateNotificationTypeButton:self.emailNotificationTypeButton forCondition:[notificationTypes containsObject:@"email"]];
    [self updateNotificationTypeButton:self.webNotificationTypeButton forCondition:[notificationTypes containsObject:@"web"]];
    [self updateNotificationTypeButton:self.iOSNotificationTypeButton forCondition:[notificationTypes containsObject:@"ios"]];
    [self updateNotificationTypeButton:self.androidNotificationTypeButton forCondition:[notificationTypes containsObject:@"android"]];

    // NotificationFeedCell.m shows How often for the site as it is now, placed and mirrored like the other controls.
    [self.frequencyControl showFeed:feed];
    CGRect frequencyFrame = [NotificationFrequencyControl frameForFeed:feed width:CGRectGetWidth(contentBounds)];
    self.frequencyControl.frame = [NBLocalization directionalRect:frequencyFrame within:contentBounds rightToLeft:rightToLeft];
}

- (void)updateNotificationTypeButton:(UIButton *)button forCondition:(BOOL)on {
    button.selected = on;
    button.backgroundColor = on ? UIColorFromLightDarkRGB(0xffffff, 0x6f6f75) : UIColorFromLightDarkRGB(0xe7e6e7, 0x3b3b3d);
}

- (void)changeNotification:(UIButton *)button {
    [self updateNotificationTypeButton:button forCondition:!button.selected];
    
    [self saveNotifications];
}

// NotificationFeedCell.m saves Unread or Focus at once while one of the row's channels is on, with the channels as the
// row shows them. With no channel on there is no setting to save, so nothing is sent.
- (void)changeFilter:(UISegmentedControl *)control {
    BOOL channelOn = self.emailNotificationTypeButton.selected || self.webNotificationTypeButton.selected ||
        self.iOSNotificationTypeButton.selected || self.androidNotificationTypeButton.selected;
    if (!channelOn) return;
    [self saveNotifications];
}

- (void)saveNotifications {
    [self saveNotificationsWithFrequency:nil];
}

// NotificationFeedCell.m sends notification_frequency only when the reader chose one in How often; a channel change
// leaves it out, so the server keeps the frequency it holds.
- (void)saveNotificationsWithFrequency:(NSString *)frequency {
    NSMutableArray *notificationTypes = [NSMutableArray array];
    NSString *notificationFilter = self.filterControl.selectedSegmentIndex == 0 ? @"unread": @"focus";
    
    if (self.emailNotificationTypeButton.selected) {
        [notificationTypes addObject:@"email"];
    }
    if (self.webNotificationTypeButton.selected) {
        [notificationTypes addObject:@"web"];
    }
    if (self.iOSNotificationTypeButton.selected) {
        [notificationTypes addObject:@"ios"];
    }
    if (self.androidNotificationTypeButton.selected) {
        [notificationTypes addObject:@"android"];
    }
    
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:self.feedId forKey:@"feed_id"];
    [params setObject:notificationTypes forKey:@"notification_types"];
    [params setObject:notificationFilter forKey:@"notification_filter"];
    if (frequency) {
        [params setObject:frequency forKey:@"notification_frequency"];
    }
    
    [self.appDelegate updateNotifications:params feed:self.feedId];

    // NotificationFeedCell.m redraws How often for the site as it is now, and its row grows or shrinks with it.
    [self setNeedsLayout];
    [NotificationFrequencyControl refreshRowHeightAround:self];
}

@end
