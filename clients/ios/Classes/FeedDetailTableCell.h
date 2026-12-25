//
//  FeedDetailTableCell.h
//  NewsBlur
//
//  Created by Samuel Clay on 7/14/10.
//  Copyright 2010 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"
#import "NBSwipeableCell.h"

@class StoryTextLayoutCache;

typedef NS_ENUM(NSUInteger, FeedDetailTextSize)
{
    FeedDetailTextSizeTitleOnly = 0,
    FeedDetailTextSizeShort,
    FeedDetailTextSizeMedium,
    FeedDetailTextSizeLong
};

@interface FeedDetailTableCell : NBSwipeableCell {
    NewsBlurAppDelegate *appDelegate;
    
    // All views
    NSString *storyTitle;
    NSString *storyAuthor;
    NSString *storyDate;
    NSString *storyContent;
    NSString *storyHash;
    NSString *clusterTier;
    UIImage *storyImage;
    NSInteger storyTimestamp;
    int storyScore;
    BOOL isSaved;
    BOOL isShared;
    
    // River view    
    NSString *siteTitle;
    UIImage *siteFavicon;
    BOOL isRead;
    BOOL isRiverOrSocial;
    BOOL isDailyBriefingSummary;
    BOOL hasAlpha;

    UIColor *feedColorBar;
    UIColor *feedColorBarTopBorder;
    UIView *cellContent;
}

@property (nonatomic) NSString *siteTitle;
@property (nonatomic) UIImage *siteFavicon;
- (void)setPreparedSiteFavicon:(UIImage *)image;

@property (readwrite) int storyScore;
@property (nonatomic, readwrite) BOOL isSaved;
@property (readwrite) BOOL isShared;
/// FeedDetailTableCell.h: the story's More like this (1) or Less like this (-1) press, 0 for none (RelevancePress.swift).
@property (nonatomic, readwrite) NSInteger relevanceVote;

@property (nonatomic) NSString *storyTitle;
@property (nonatomic) NSString *storyAuthor;
@property (nonatomic) NSString *storyDate;
@property (nonatomic) NSString *storyContent;
@property (nonatomic) NSString *storyHash;
// FeedDetailTableCell.h: who on the team has read a team story, "Read by devon" or "3 of 5 read", drawn after its date
// (TeamReading.swift), and the names it stands for, for VoiceOver. nil on any other story.
@property (nonatomic, copy) NSString *teamReadText;
@property (nonatomic, copy) NSString *teamReadDetail;
@property (nonatomic) BOOL teamReadIsReceipts;
// FeedDetailTableCell.h: quiet one-line Reading together summary drawn under the date line (TeamStoryActions.swift).
@property (nonatomic, copy) NSAttributedString *teamStorySummary;
@property (nonatomic) BOOL teamStoryIgnored;
@property (nonatomic, copy) NSString *clusterTier;
@property (nonatomic) UIImage *storyImage;
@property (nonatomic) NSInteger storyTimestamp;

@property (nonatomic) UIColor *feedColorBar;
@property (nonatomic) UIColor *feedColorBarTopBorder;

// FeedDetailTableCell.h: what the row layouts (StoryRowLayout.swift) draw beyond the standard row. The line
// over the title and whether it is the story's site, the site's address, the story's number in the list, and
// whether the story is expected to show an image, which is what its row's height was measured with.
@property (nonatomic, copy) NSString *storyKicker;
@property (nonatomic) BOOL storyKickerIsSite;
@property (nonatomic, copy) NSString *siteDomain;
@property (nonatomic) NSInteger storyIndex;
@property (nonatomic) BOOL expectsImage;

@property (readwrite) BOOL isRead;
@property (nonatomic, readonly) BOOL readStateAnimationsEnabled;
- (void)setRead:(BOOL)read animated:(BOOL)animated;
@property (readwrite) BOOL isReadAvailable;
@property (readwrite) BOOL isShort;
@property (readwrite) BOOL isRiverOrSocial;
@property (readwrite) BOOL isClusterStory;
@property (readwrite) BOOL isDailyBriefingSummary;
@property (readwrite) BOOL hasAlpha;

@property (nonatomic) FeedDetailTextSize textSize;
@property (nonatomic, strong) StoryTextLayoutCache *storyTextLayoutCache;
// FeedDetailTableCell.h: optional surface override and separator suppression when rendering inside
// an embedded card (DiscoverStoryTitleRowView.swift) rather than the story titles table.
@property (nonatomic, strong) UIColor *rowBackgroundColor;
@property (nonatomic) BOOL hidesRowSeparator;

- (void)setupGestures;

@end

@interface FeedDetailTableCellView : UIView {
    UIImage *storyImage;
}

@property (nonatomic) NewsBlurAppDelegate *appDelegate;
@property (nonatomic, weak) FeedDetailTableCell *cell;
@property (nonatomic) UIImage *storyImage;

@end
