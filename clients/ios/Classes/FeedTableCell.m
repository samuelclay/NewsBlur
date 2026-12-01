//
//  FeedTableCell.m
//  NewsBlur
//
//  Created by Samuel Clay on 7/18/11.
//  Copyright 2011 NewsBlur. All rights reserved.
//

#import "NewsBlurAppDelegate.h"
#import "FeedTableCell.h"
#import "UnreadCountView.h"
#import "ABTableViewCell.h"
#import "MCSwipeTableViewCell.h"
#import "NewsBlur-Swift.h"

static UIFont *textFont = nil;

@interface FeedTableCell ()
@property (nonatomic, strong) UIView *teamStripe;
@end

@implementation FeedTableCell

@synthesize appDelegate;
@synthesize feedTitle;
@synthesize feedFavicon;
@synthesize positiveCount = _positiveCount;
@synthesize neutralCount = _neutralCount;
@synthesize negativeCount = _negativeCount;
@synthesize negativeCountStr;
@synthesize isSocial;
@synthesize isSaved;
@synthesize unreadCount;

+ (void) initialize{
    if (self == [FeedTableCell class]) {
        textFont = [UIFont boldSystemFontOfSize:18];
    }
}

- (id)initWithStyle:(UITableViewCellStyle)style reuseIdentifier:(NSString *)reuseIdentifier {
    if (self = [super initWithStyle:style reuseIdentifier:reuseIdentifier]) {
        appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
        
        unreadCount = [UnreadCountView alloc];
        unreadCount.appDelegate = self.appDelegate;
        self.unreadCount = unreadCount;
        
        cellContent = [[FeedTableCellView alloc] initWithFrame:self.frame];
        cellContent.opaque = YES;
#if TARGET_OS_MACCATALYST
        cellContent.opaque = NO;
        cellContent.contentMode = UIViewContentModeRedraw;
        ((FeedTableCellView *)cellContent).cell = self;
#endif
        
        // Clear out half pixel border on top and bottom that the draw code can't touch
        UIView *selectedBackground = [[UIView alloc] init];
        [selectedBackground setBackgroundColor:[UIColor clearColor]];
        self.selectedBackgroundView = selectedBackground;

        [self.contentView addSubview:cellContent];
        // FeedTableCell.m redraws its mirrored layout when the account language changes direction.
#if TARGET_OS_MACCATALYST
        [self registerForTraitChanges:@[UITraitLayoutDirection.class] withAction:@selector(setNeedsLayout)];
#else
        [self registerForTraitChanges:@[UITraitLayoutDirection.class] withAction:@selector(setNeedsDisplay)];
#endif
    }

    return self;
}

// FeedTableCell.m: the team band's leading stripe runs the row's full height in the indentation, which cellContent
// never covers, so it is a view of its own beside cellContent.
- (void)layoutTeamStripe {
    if (!self.inTeamBand) {
        self.teamStripe.hidden = YES;
        return;
    }
    if (!self.teamStripe) {
        self.teamStripe = [[UIView alloc] init];
        self.teamStripe.userInteractionEnabled = NO;
        [self.contentView addSubview:self.teamStripe];
    }
    self.teamStripe.hidden = NO;
    self.teamStripe.backgroundColor = TeamFeedListLook.accent;
    CGRect bounds = self.contentView.bounds;
    self.teamStripe.frame = [self nb_directionalRect:CGRectMake(0, 0, 3, CGRectGetHeight(bounds)) within:bounds];
}

#if TARGET_OS_MACCATALYST
- (void)layoutSubviews {
    [super layoutSubviews];
    [self layoutTeamStripe];
    // FeedTableCell.m establishes outer margins and indentation before first paint, within UIKit's actual content area.
    CGRect contentBounds = self.contentView.bounds;
    // FeedTableCell.m measures the stable row, so swiping contentView cannot change its outer margins.
    CGRect rect = [MacSidebarLayout contentRectForView:self bounds:contentBounds];
    CGFloat indentationOffset = MIN(CGRectGetWidth(rect), self.indentationLevel * self.indentationWidth);
    rect.origin.x += indentationOffset;
    rect.size.width -= indentationOffset;
    cellContent.frame = [self nb_directionalRect:rect within:contentBounds];
    [cellContent setNeedsDisplay];
}
#else
- (void)drawRect:(CGRect)rect {
    ((FeedTableCellView *)cellContent).cell = self;
    
    CGRect cellRect = rect;
    CGFloat indentationOffset = self.indentationLevel * self.indentationWidth;
    rect.origin.x += indentationOffset;
    rect.size.width -= indentationOffset;
    
    // FeedTableCell.m indents nested feeds from the right edge in a right-to-left feed list.
    cellContent.frame = [self nb_directionalRect:rect within:cellRect];
    [cellContent setNeedsDisplay];
    [self layoutTeamStripe];
}
#endif

- (void)setHighlighted:(BOOL)highlighted animated:(BOOL)animated {
    [super setHighlighted:highlighted animated:animated];
    
    [self setNeedsDisplay];
}

- (void)setFeedFavicon:(UIImage *)image {
    feedFavicon = image;
    self.feedFaviconPrepared = NO;
}

- (void) setPositiveCount:(int)ps {
    if (ps == _positiveCount) return;
    
    _positiveCount = ps;
//    [cellContent setNeedsDisplay];
}

- (void) setNeutralCount:(int)nt {
    if (nt == _neutralCount) return;
    
    _neutralCount = nt;
//    [cellContent setNeedsDisplay];
}

- (void) setNegativeCount:(int)ng {
    if (ng == _negativeCount) return;
    
    _negativeCount = ng;
    _negativeCountStr = [NSString stringWithFormat:@"%d", ng];
//    [cellContent setNeedsDisplay];
}

- (void)setupGestures {
    self.shouldDrag = GesturePreferences.feedsEnabled && !self.isSaved;
    self.mode = self.shouldDrag ? MCSwipeTableViewCellModeSwitch : MCSwipeTableViewCellModeNone;
    if (!self.shouldDrag) return;
    NSString *right = GesturePreferences.feedRightAction;
    NSString *left = GesturePreferences.feedLeftAction;
    
    [self setDelegate:(FeedsViewController <MCSwipeTableViewCellDelegate> *)appDelegate.feedsViewController];
    [self setFirstStateIconName:[GesturePreferences feedIconWithAction:right social:self.isSocial]
                     firstColor:UIColorFromLightSepiaMediumDarkRGB(0xA4D97B, 0x98C572, 0x52763A, 0x3D592D)
            secondStateIconName:nil
                    secondColor:nil
                  thirdIconName:[GesturePreferences feedIconWithAction:left social:self.isSocial]
                     thirdColor:UIColorFromLightSepiaMediumDarkRGB(0x6A6659, 0x6A604F, 0x545458, 0x48484A)
                 fourthIconName:nil
                    fourthColor:nil];
    
    self.mode = MCSwipeTableViewCellModeSwitch;
    self.shouldAnimatesIcons = NO;
}

- (BOOL)gestureRecognizerShouldBegin:(UIGestureRecognizer *)gestureRecognizer {
    if (!self.shouldDrag && !GesturePreferences.feedsEnabled &&
        [gestureRecognizer isKindOfClass:UIPanGestureRecognizer.class]) {
        CGPoint velocity = [(UIPanGestureRecognizer *)gestureRecognizer velocityInView:self];
        // FeedTableCell.m consumes disabled horizontal swipes so UITableView does not select the row.
        return fabs(velocity.x) > fabs(velocity.y);
    }
    return [super gestureRecognizerShouldBegin:gestureRecognizer];
}

- (void)redrawUnreadCounts {
    [((FeedTableCellView *)cellContent) redrawUnreadCounts];
}


- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle {
    UIFontDescriptor *fontDescriptor = appDelegate.fontDescriptorTitleSize;
    if (fontDescriptor) return fontDescriptor;
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];

    fontDescriptor = [UIFontDescriptor preferredFontDescriptorWithTextStyle:textStyle];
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


@end

@implementation FeedTableCellView

@synthesize cell;

- (void)drawRect:(CGRect)r {
    if (!cell) {
        return;
    }
#if TARGET_OS_MACCATALYST
    // FeedTableCell.m keeps title, icon and count positions independent of the region UIKit invalidates on activation.
    r = self.bounds;
#endif
    
    CGContextRef context = UIGraphicsGetCurrentContext();
    
    BOOL isHighlighted = cell.highlighted || cell.selected;
    UIColor *backgroundColor;
#if TARGET_OS_MACCATALYST
    // FeedTableCell.m lets the shared window material continue through every sidebar row.
    backgroundColor = UIColor.clearColor;
#else
    backgroundColor = cell.isSocial ? UIColorFromLightSepiaMediumDarkRGB(0xD8E3DB, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      cell.isSearch ? UIColorFromLightSepiaMediumDarkRGB(0xDBDFE6, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      cell.isSaved ? UIColorFromLightSepiaMediumDarkRGB(0xDFDCD6, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      UIColorFromLightSepiaMediumDarkRGB(0xF7F8F5, 0xF8ECD8, 0x48484A, 0x000000);
#endif
    if (cell.inTeamBand) {
        // FeedTableCell.m lays the team's band over the whole row, its indentation included (TeamFeedList.swift).
        backgroundColor = [TeamFeedListLook bandOver:backgroundColor];
    }
    self.backgroundColor = backgroundColor;
    cell.backgroundColor = backgroundColor;
    
    if (isHighlighted) {
        // FeedTableCell.m matches the composited Sepia folder highlight in FolderTitleView.m.
        UIColor *highlightColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFD2, 0xF5D1A2, 0x304050, 0x000022);
        
        CGContextSetFillColorWithColor(context, highlightColor.CGColor);
        UIBezierPath *path = [UIBezierPath bezierPathWithRoundedRect:r cornerRadius:8];
        CGContextAddPath(context, path.CGPath);
        CGContextFillPath(context);
    }
    
    // FeedTableCell.m lays out with left-to-right coordinates and mirrors each frame within the row when the
    // feed list is right to left, so favicons lead and counts trail on either side.
    BOOL rightToLeft = self.nb_isRightToLeft;
    if (cell.isInactive) {
        CGRect imageRect = CGRectMake(CGRectGetMaxX(r) - 25, CGRectGetMidY(r) - 8, 16, 16);
        [[UIImage imageNamed:@"mute_gray.png"] drawInRect:[self nb_directionalRect:imageRect within:r]];
    } else if (cell.savedStoriesCount > 0) {
        [cell.unreadCount drawInRect:r ps:cell.savedStoriesCount nt:0 listType:NBFeedListSaved rightToLeft:rightToLeft];
    } else {
        [cell.unreadCount drawInRect:r ps:cell.positiveCount nt:cell.neutralCount
                        listType:(cell.isSocial ? NBFeedListSocial : cell.isSaved ? NBFeedListSaved : NBFeedListFeed)
                     rightToLeft:rightToLeft];
    }
    
    UIColor *textColor = isHighlighted ?
                         UIColorFromRGB(NEWSBLUR_BLACK_COLOR):
                         UIColorFromRGB(0x3A3A3A);
    UIFont *font;
    UIFontDescriptor *fontDescriptor = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleFootnote];
    if (cell.negativeCount || cell.neutralCount || cell.positiveCount) {
        UIFontDescriptor *boldFontDescriptor = [fontDescriptor fontDescriptorWithSymbolicTraits:UIFontDescriptorTraitBold];
        font = [UIFont fontWithName:@"WhitneySSm-Medium" size:boldFontDescriptor.pointSize];
    } else {
        font = [UIFont fontWithName:@"WhitneySSm-Book" size:fontDescriptor.pointSize];
    }
    NSInteger titleOffsetY = ((r.size.height - font.pointSize) / 2) - 1;
    // FeedTableCell.m: a site a teammate muted for the team says who on a second line, so the two lines are
    // centered together (FeedsObjCViewController.m gives that row the height for both).
    UIFont *teamNoteFont = nil;
    if (cell.teamMutedText.length) {
        teamNoteFont = [UIFont fontWithName:@"WhitneySSm-Book" size:MAX(9.0, font.pointSize * 0.85)];
        CGFloat linesHeight = font.pointSize * 1.3 + teamNoteFont.pointSize * 1.3;
        titleOffsetY = (r.size.height - linesHeight) / 2;
    }
    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByTruncatingTail;
    // FeedTableCell.m keeps a feed title beside its favicon; the title's own script still orders its characters.
    paragraphStyle.alignment = self.nb_leadingTextAlignment;
    CGSize faviconSize;
    if (cell.isSocial) {
        if (!cell.appDelegate.isPhone) {
            faviconSize = CGSizeMake(28, 28);
            UIImage *feedIcon = cell.feedFaviconPrepared ? cell.feedFavicon : [Utilities roundCorneredImage:cell.feedFavicon radius:4 convertToSize:faviconSize];
            [feedIcon drawInRect:[self nb_directionalRect:CGRectMake(9.0, CGRectGetMidY(r)-faviconSize.height/2, faviconSize.width, faviconSize.height) within:r]];
            [cell.feedTitle drawInRect:[self nb_directionalRect:CGRectMake(46, titleOffsetY, r.size.width - ([cell.unreadCount offsetWidth] + 36) - 10 - 16, font.pointSize*1.4) within:r]
                   withAttributes:@{NSFontAttributeName: font,
                                    NSForegroundColorAttributeName: textColor,
                                    NSParagraphStyleAttributeName: paragraphStyle}];
        } else {
            faviconSize = CGSizeMake(26, 26);
            UIImage *feedIcon = cell.feedFaviconPrepared ? cell.feedFavicon : [Utilities roundCorneredImage:cell.feedFavicon radius:4 convertToSize:faviconSize];
            [feedIcon drawInRect:[self nb_directionalRect:CGRectMake(9.0, CGRectGetMidY(r)-faviconSize.height/2, faviconSize.width, faviconSize.height) within:r]];
            [cell.feedTitle drawInRect:[self nb_directionalRect:CGRectMake(42, titleOffsetY, r.size.width - ([cell.unreadCount offsetWidth] + 36) - 10 - 12, font.pointSize*1.4) within:r]
                   withAttributes:@{NSFontAttributeName: font,
                                    NSForegroundColorAttributeName: textColor,
                                    NSParagraphStyleAttributeName: paragraphStyle}];
        }
    } else {
        faviconSize = CGSizeMake(16, 16);
        UIImage *feedIcon = cell.feedFaviconPrepared ? cell.feedFavicon : [Utilities roundCorneredImage:cell.feedFavicon radius:4 convertToSize:faviconSize];
        CGFloat faviconX = cell.appDelegate.isPhone ? 9.0 : 12.0;
        CGFloat titleX = cell.appDelegate.isPhone ? 34.0 : 36.0;
        CGFloat titleWidth = r.size.width - ([cell.unreadCount offsetWidth] + 36) - 10;
        CGRect faviconRect = [self nb_directionalRect:CGRectMake(faviconX, CGRectGetMidY(r)-faviconSize.height/2, faviconSize.width, faviconSize.height) within:r];
        [feedIcon drawInRect:faviconRect];
        if (cell.isTeamPrivateCopy) {
            // FeedTableCell.m marks a private copy of a team site with the team badge on its favicon (TeamFeedList.swift).
            [TeamFeedListLook drawPrivateCopyBadgeOnFavicon:faviconRect ring:backgroundColor];
        }
        [cell.feedTitle drawInRect:[self nb_directionalRect:CGRectMake(titleX, titleOffsetY, titleWidth, font.pointSize*1.4) within:r]
               withAttributes:@{NSFontAttributeName: font,
                                NSForegroundColorAttributeName: textColor,
                                NSParagraphStyleAttributeName: paragraphStyle}];
        if (teamNoteFont) {
            [cell.teamMutedText drawInRect:[self nb_directionalRect:CGRectMake(titleX, titleOffsetY + font.pointSize * 1.3, titleWidth, teamNoteFont.pointSize * 1.4) within:r]
                            withAttributes:@{NSFontAttributeName: teamNoteFont,
                                             NSForegroundColorAttributeName: UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xA0A0A0, 0x8F918B),
                                             NSParagraphStyleAttributeName: paragraphStyle}];
        }
    }
}

- (void)redrawUnreadCounts {
    if (cell.savedStoriesCount) {
        cell.unreadCount.blueCount = cell.savedStoriesCount;
    } else if (cell.isSaved) {
        cell.unreadCount.blueCount = cell.positiveCount;
    } else {
        cell.unreadCount.psCount = cell.positiveCount;
        cell.unreadCount.ntCount = cell.neutralCount;
    }
    [cell.unreadCount setNeedsLayout];
}

@end
