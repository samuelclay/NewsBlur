//
//  FeedTableCell.h
//  NewsBlur
//
//  Created by Samuel Clay on 7/18/11.
//  Copyright 2011 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"
#import "UnreadCountView.h"
#import "NBSwipeableCell.h"

@interface FeedTableCell : NBSwipeableCell {
    NewsBlurAppDelegate *appDelegate;
    
    NSString *feedTitle;
    UIImage *feedFavicon;
    int _positiveCount;
    int _neutralCount;
    int _negativeCount;
    NSString *_negativeCountStr;
    BOOL isSocial;
    BOOL isSaved;
    UIView *cellContent;
    UnreadCountView *unreadCount;
}

@property (nonatomic) NewsBlurAppDelegate *appDelegate;
@property (nonatomic) NSString *feedTitle;
@property (nonatomic) UIImage *feedFavicon;
@property (nonatomic) BOOL feedFaviconPrepared;
@property (assign, nonatomic) int positiveCount;
@property (assign, nonatomic) int neutralCount;
@property (assign, nonatomic) int negativeCount;
@property (assign, nonatomic) int savedStoriesCount;
@property (assign, nonatomic) BOOL isSocial;
@property (assign, nonatomic) BOOL isSearch;
@property (assign, nonatomic) BOOL isSaved;
@property (assign, nonatomic) BOOL isTimelessTheme;
@property (assign, nonatomic) BOOL isInactive;
@property (nonatomic) NSString *searchQuery;
// FeedTableCell.h: a row in the team's tree sits on the team's band (TeamFeedList.swift), a private copy of a team
// site carries the team badge on its favicon, and a site a teammate muted says who on a second line.
@property (assign, nonatomic) BOOL inTeamBand;
@property (assign, nonatomic) BOOL isTeamPrivateCopy;
@property (nonatomic, copy) NSString *teamMutedText;
@property (nonatomic) NSString *negativeCountStr;
@property (nonatomic, copy) NSString *timelessCountStr;
@property (nonatomic) UnreadCountView *unreadCount;
// FeedTableCell.h: what the feed list layouts (FeedListLayout.swift) draw with: the site's own color, whether
// the row is inside one of Cards' cards, and how far its content is moved over when the row draws in its own
// indent (Tree's guides, Cards' edges).
@property (nonatomic) UIColor *siteColor;
@property (assign, nonatomic) BOOL inCard;
// FeedTableCell.h: the last site showing in a card (FeedListLayout.swift) draws the card's rounded foot.
@property (assign, nonatomic) BOOL closesCard;
@property (assign, nonatomic) CGFloat contentIndent;

- (void)setupGestures;
- (void)redrawUnreadCounts;

@end

@interface FeedTableCellView : UIView

@property (nonatomic, weak) FeedTableCell *cell;

- (void)redrawUnreadCounts;

@end
