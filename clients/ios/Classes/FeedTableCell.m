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
        ((FeedTableCellView *)cellContent).cell = self;
#if TARGET_OS_MACCATALYST
        cellContent.opaque = NO;
        cellContent.contentMode = UIViewContentModeRedraw;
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
    // FeedTableCell.m: a feed list layout (FeedListLayout.swift) can flatten the indent, or draw in it, in which
    // case the content view covers the whole row and moves its own content over.
    CGFloat indentationOffset = MIN(CGRectGetWidth(rect), [FeedListLayout indentForLevel:self.indentationLevel
                                                                                   width:self.indentationWidth]);
    self.contentIndent = [FeedListLayout drawsInIndent] ? indentationOffset : 0;
    if ([FeedListLayout drawsInIndent]) indentationOffset = 0;
    rect.origin.x += indentationOffset;
    rect.size.width -= indentationOffset;
    cellContent.frame = [self nb_directionalRect:rect within:contentBounds];
    [cellContent setNeedsDisplay];
}
#else
- (void)drawRect:(CGRect)rect {
    ((FeedTableCellView *)cellContent).cell = self;
    
    CGRect cellRect = rect;
    // FeedTableCell.m: a feed list layout (FeedListLayout.swift) can flatten the indent, or draw in it, in which
    // case the content view covers the whole row and moves its own content over.
    CGFloat indentationOffset = [FeedListLayout indentForLevel:self.indentationLevel width:self.indentationWidth];
    self.contentIndent = [FeedListLayout drawsInIndent] ? indentationOffset : 0;
    if ([FeedListLayout drawsInIndent]) indentationOffset = 0;
    rect.origin.x += indentationOffset;
    rect.size.width -= indentationOffset;
    
    // FeedTableCell.m indents nested feeds from the right edge in a right-to-left feed list.
    cellContent.frame = [self nb_directionalRect:rect within:cellRect];
    [cellContent setNeedsDisplay];
    [self layoutTeamStripe];
}
#endif

// FeedTableCell.m: always forward invalidation to cellContent and recompute Mac Catalyst
// sidebar indentation when feed style options change without resizing the row.
- (void)setNeedsDisplay {
    [super setNeedsDisplay];
#if TARGET_OS_MACCATALYST
    [self setNeedsLayout];
#endif
    [cellContent setNeedsDisplay];
}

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
    // FeedTableCell.m: the feed list sizes itself; appDelegate.fontDescriptorTitleSize belongs to story titles
    // (ReaderAppearance.swift), which can be set apart.
    UIFontDescriptor *fontDescriptor;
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
    UIColor *countBackground = FeedListLayout.sidebarCountBackgroundColor;
#else
    backgroundColor = cell.isSocial ? UIColorFromLightSepiaMediumDarkRGB(0xD8E3DB, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      cell.isSearch ? UIColorFromLightSepiaMediumDarkRGB(0xDBDFE6, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      cell.isSaved ? UIColorFromLightSepiaMediumDarkRGB(0xDFDCD6, 0xE0D8D0, 0x3A3A3C, 0x2C2C2E) :
                      FeedListLayout.siteBackgroundColor;
    UIColor *countBackground = backgroundColor;
#endif
    if (cell.inTeamBand) {
        // FeedTableCell.m lays the team's band over the whole row, its indentation included (TeamFeedList.swift).
        backgroundColor = [TeamFeedListLook bandOver:backgroundColor];
#if !TARGET_OS_MACCATALYST
        countBackground = backgroundColor;
#endif
    }
    self.backgroundColor = backgroundColor;
    cell.backgroundColor = backgroundColor;
    
    // FeedTableCell.m lays out with left-to-right coordinates and mirrors each frame within the row when the
    // feed list is right to left, so favicons lead and counts trail on either side.
    BOOL rightToLeft = self.nb_isRightToLeft;

    // FeedTableCell.m: the feed list layouts (FeedListLayout.swift). What a site has to read under the feed
    // list's filter decides how several of them draw it.
    NSInteger intelligence = cell.appDelegate.selectedIntelligence;
    NSInteger filteredCount = intelligence > 0 ? cell.positiveCount :
        (intelligence == 0 ? cell.positiveCount + cell.neutralCount
                           : cell.positiveCount + cell.neutralCount + cell.negativeCount);
    BOOL hasStories = !cell.isInactive && (filteredCount > 0 || cell.savedStoriesCount > 0);
    BOOL isPlainSite = !cell.isSocial && !cell.isSaved && !cell.isSearch && !cell.isTimelessTheme;
    BOOL isSidebar = [FeedListLayout isSidebar];
    BOOL isLarge = [FeedListLayout isLarge] && !cell.isSocial && !cell.isSearch;
    BOOL countsLead = [FeedListLayout countsLead] && !cell.isSocial;

    // Tree's guides and the edges of a card are drawn across the whole row, then the row's content is moved
    // inside them. From there `r` is the content's own rect, with its origin at zero as the rest expects.
    CGRect rowRect = r;
    CGFloat leadInset = cell.contentIndent;
    CGFloat trailInset = 0;
    if ([FeedListLayout isCards] && cell.inCard) {
        countBackground = FeedListLayout.paperColor;
        CGFloat margin = FeedListLayout.cardMargin;
        CGRect card = CGRectMake(rowRect.origin.x + margin, rowRect.origin.y - 1, rowRect.size.width - margin * 2, rowRect.size.height + 2);
        if (cell.closesCard) {
            // FeedTableCell.m: the last site showing in a card is the card's rounded foot, so the card ends
            // where its last row does and has no more room at the bottom than at the top.
            CGFloat radius = FeedListLayout.cardRadius;
            CGRect foot = CGRectMake(CGRectGetMinX(card) + 0.5, rowRect.origin.y - radius * 2,
                                     card.size.width - 1, rowRect.size.height + radius * 2 - 0.5);
            UIBezierPath *footPath = [UIBezierPath bezierPathWithRoundedRect:foot cornerRadius:radius];
            CGContextSaveGState(context);
            CGContextClipToRect(context, rowRect);
            [FeedListLayout.paperColor setFill];
            [footPath fill];
            [FeedListLayout.ruleColor setStroke];
            footPath.lineWidth = 1;
            [footPath stroke];
            CGContextRestoreGState(context);
        } else {
            [FeedListLayout.paperColor setFill];
            CGContextFillRect(context, card);
            [FeedListLayout.ruleColor setFill];
            CGContextFillRect(context, CGRectMake(CGRectGetMinX(card), rowRect.origin.y, 1, rowRect.size.height));
            CGContextFillRect(context, CGRectMake(CGRectGetMaxX(card) - 1, rowRect.origin.y, 1, rowRect.size.height));
        }
        leadInset += margin;
        trailInset += margin;
    } else if ([FeedListLayout isCards] && !cell.isSocial) {
        // A site outside any folder sits on the ground between the cards, in line with their contents.
        leadInset += FeedListLayout.cardMargin;
        trailInset += FeedListLayout.cardMargin;
    }
    if ([FeedListLayout isTree] && cell.indentationLevel > 0 && cell.contentIndent > 0) {
        if ([FeedListLayout treeIsDotted]) {
            CGContextSaveGState(context);
            CGContextSetStrokeColorWithColor(context, FeedListLayout.ruleColor.CGColor);
            CGContextSetLineWidth(context, 1.0);
            CGFloat dashes[] = {2.0, 2.0};
            CGContextSetLineDash(context, 0, dashes, 2);
            for (NSInteger level = 0; level < cell.indentationLevel; level++) {
                CGRect guide = [self nb_directionalRect:CGRectMake(level * cell.indentationWidth + 19, rowRect.origin.y, 1, rowRect.size.height) within:rowRect];
                CGContextMoveToPoint(context, CGRectGetMidX(guide), CGRectGetMinY(guide));
                CGContextAddLineToPoint(context, CGRectGetMidX(guide), CGRectGetMaxY(guide));
            }
            CGRect tick = [self nb_directionalRect:CGRectMake((cell.indentationLevel - 1) * cell.indentationWidth + 19, CGRectGetMidY(rowRect), 11, 1) within:rowRect];
            CGContextMoveToPoint(context, CGRectGetMinX(tick), CGRectGetMidY(tick));
            CGContextAddLineToPoint(context, CGRectGetMaxX(tick), CGRectGetMidY(tick));
            CGContextStrokePath(context);
            CGContextRestoreGState(context);
        } else {
            [FeedListLayout.ruleColor setFill];
            for (NSInteger level = 0; level < cell.indentationLevel; level++) {
                CGRect guide = CGRectMake(level * cell.indentationWidth + 19, rowRect.origin.y, 1, rowRect.size.height);
                CGContextFillRect(context, [self nb_directionalRect:guide within:rowRect]);
            }
            CGRect tick = CGRectMake((cell.indentationLevel - 1) * cell.indentationWidth + 19, CGRectGetMidY(rowRect), 11, 1);
            CGContextFillRect(context, [self nb_directionalRect:tick within:rowRect]);
        }
    }
    if (isSidebar || [FeedListLayout isShelf] || [FeedListLayout isMeter]) {
        leadInset += 8;
        trailInset += 8;
    }
    if (leadInset > 0 || trailInset > 0) {
        CGContextTranslateCTM(context, rowRect.origin.x + (rightToLeft ? trailInset : leadInset), 0);
        r = CGRectMake(0, rowRect.origin.y, MAX(rowRect.size.width - leadInset - trailInset, 40), rowRect.size.height);
    }

    // Shelf: elevated rounded tile card per feed (FeedListLayout.swift).
    if ([FeedListLayout isShelf] && isPlainSite) {
        CGRect tileRect = CGRectInset(r, 0, [FeedListLayout shelfIsCompact] ? 1.5 : 2.5);
        UIBezierPath *tilePath = [UIBezierPath bezierPathWithRoundedRect:tileRect cornerRadius:9];
        countBackground = FeedListLayout.paperColor;
        [FeedListLayout.paperColor setFill];
        [tilePath fill];
        [FeedListLayout.ruleColor setStroke];
        tilePath.lineWidth = 1;
        [tilePath stroke];
    }

    // Tinted counts wash variant: subtle row tint in site color.
    if ([FeedListLayout tintCountsIsWash] && isPlainSite && hasStories && !isHighlighted) {
        UIColor *washColor = [[FeedListLayout markColorForSiteColor:cell.siteColor] colorWithAlphaComponent:0.10];
        [washColor setFill];
        [[UIBezierPath bezierPathWithRoundedRect:CGRectInset(r, 4, 1) cornerRadius:6] fill];
    }

    // Meter: proportional unread volume bar or bottom progress underline (FeedListLayout.swift).
    if ([FeedListLayout isMeter] && isPlainSite) {
        CGFloat fraction = [FeedListLayout meterFractionForUnreadCount:filteredCount];
        if (fraction > 0) {
            UIColor *meterColor = [FeedListLayout markColorForSiteColor:cell.siteColor];
            CGRect meterBounds = CGRectInset(r, 0, 1.5);
            if ([FeedListLayout meterIsUnderline]) {
                CGFloat barW = MAX(10, (meterBounds.size.width - 16) * fraction);
                CGRect barRect = [self nb_directionalRect:CGRectMake(8, CGRectGetMaxY(meterBounds) - 3, barW, 2.5) within:r];
                [[meterColor colorWithAlphaComponent:0.65] setFill];
                [[UIBezierPath bezierPathWithRoundedRect:barRect cornerRadius:1.25] fill];
            } else {
                CGContextSaveGState(context);
                UIBezierPath *clipPath = [UIBezierPath bezierPathWithRoundedRect:meterBounds cornerRadius:7];
                [clipPath addClip];
                CGFloat fillW = MAX(8, meterBounds.size.width * fraction);
                CGRect fillRect = [self nb_directionalRect:CGRectMake(0, meterBounds.origin.y, fillW, meterBounds.size.height) within:r];
                [[meterColor colorWithAlphaComponent:0.14] setFill];
                CGContextFillRect(context, fillRect);
                CGFloat edgeX = rightToLeft ? CGRectGetMinX(fillRect) : (CGRectGetMaxX(fillRect) - 2);
                [[meterColor colorWithAlphaComponent:0.42] setFill];
                CGContextFillRect(context, CGRectMake(edgeX, meterBounds.origin.y, 2, meterBounds.size.height));
                CGContextRestoreGState(context);
            }
        }
    }

    if (isHighlighted) {
        // FeedTableCell.m matches the composited Sepia folder highlight in FolderTitleView.m.
        UIColor *highlightColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFD2, 0xF5D1A2, 0x304050, 0x000022);
        CGRect highlightRect = r;
        CGFloat highlightRadius = 8;
        if (isSidebar) {
            highlightColor = [FeedListLayout sidebarIsTinted]
                ? [FeedListLayout.accentColor colorWithAlphaComponent:0.16]
                : FeedListLayout.accentColor;
            highlightRect = CGRectInset(r, 0, 1);
            highlightRadius = 7;
        }
        countBackground = highlightColor;
        
        CGContextSetFillColorWithColor(context, highlightColor.CGColor);
        UIBezierPath *path = [UIBezierPath bezierPathWithRoundedRect:highlightRect cornerRadius:highlightRadius];
        CGContextAddPath(context, path.CGPath);
        CGContextFillPath(context);
    }

    // Mail: subtle hairline row separator at bottom.
    if ([FeedListLayout isMail] && isPlainSite && !isHighlighted) {
        [[FeedListLayout.ruleColor colorWithAlphaComponent:0.6] setFill];
        CGContextFillRect(context, CGRectMake(12, CGRectGetMaxY(r) - 0.5, MAX(0, r.size.width - 24), 0.5));
    }
    
    cell.unreadCount.tintsWithSiteColor = [FeedListLayout tintsCounts] && isPlainSite;
    cell.unreadCount.siteColor = cell.siteColor;
    cell.unreadCount.countBackgroundColor = countBackground;
    cell.unreadCount.onAccent = isSidebar && ![FeedListLayout sidebarIsTinted] && isHighlighted;
    NBFeedListType countListType = cell.isSocial ? NBFeedListSocial : cell.isSaved ? NBFeedListSaved : NBFeedListFeed;
    CGFloat timelessCountWidth = 0;
    if (cell.isTimelessTheme) {
        // FeedTableCell.m renders Timeless Reads theme/format totals in muted tabular numerals
        // matching Web's .NB-timeless-theme-count instead of unread pills.
        BOOL hidesCounts = [[ReaderAppearance choiceForKey:@"fl_counts"] isEqualToString:@"hidden"];
        if (!hidesCounts && cell.timelessCountStr.length > 0) {
            CGFloat countScale = [ReaderAppearance textScaleForKey:@"fl_csize"];
            CGFloat countPointSize = round(11.0 * countScale * 2.0) / 2.0;
            UIFont *timelessFont = [FeedListLayout usesMono]
                ? [UIFont monospacedSystemFontOfSize:countPointSize weight:UIFontWeightRegular]
                : [UIFont monospacedDigitSystemFontOfSize:countPointSize weight:UIFontWeightRegular];
            UIColor *timelessColor = (isSidebar && ![FeedListLayout sidebarIsTinted] && isHighlighted)
                ? [UIColor colorWithWhite:1.0 alpha:0.85]
                : UIColorFromLightSepiaMediumDarkRGB(0x8B8D87, 0x8B7B6B, 0x9A9A96, 0x8E8E8A);
            NSDictionary *timelessAttrs = @{
                NSFontAttributeName: timelessFont,
                NSForegroundColorAttributeName: timelessColor,
            };
            CGSize countSize = [cell.timelessCountStr sizeWithAttributes:timelessAttrs];
            timelessCountWidth = ceil(countSize.width);
            CGFloat countHeight = ceil(countSize.height);
            CGFloat countY = floor(CGRectGetMidY(r) - countHeight / 2.0);
            CGRect countRect;
            if (countsLead) {
                CGFloat leadRight = 44.0;
                CGFloat drawW = MIN(timelessCountWidth, 40.0);
                countRect = CGRectMake(MAX(4.0, leadRight - drawW), countY, drawW, countHeight);
            } else {
                countRect = CGRectMake(CGRectGetMaxX(r) - 12.0 - timelessCountWidth, countY, timelessCountWidth, countHeight);
            }
            [cell.timelessCountStr drawInRect:[self nb_directionalRect:countRect within:r] withAttributes:timelessAttrs];
        }
    } else if (cell.isInactive) {
        CGRect imageRect = CGRectMake(CGRectGetMaxX(r) - 25, CGRectGetMidY(r) - 8, 16, 16);
        [[UIImage imageNamed:@"mute_gray.png"] drawInRect:[self nb_directionalRect:imageRect within:r]];
    } else if (countsLead) {
        // Ledger: one count a site, in a column before the names and lined up on its inner edge. It is the
        // unread count, or the focus count under the Focus filter or when focus stories are all the site has.
        // A site with nothing to read holds its place in the column with a dot.
        CGRect column = CGRectMake(rightToLeft ? CGRectGetMaxX(r) - 52 : r.origin.x, r.origin.y, 52, r.size.height);
        if (cell.savedStoriesCount > 0) {
            [cell.unreadCount drawInRect:column ps:cell.savedStoriesCount nt:0 listType:NBFeedListSaved rightToLeft:rightToLeft];
        } else {
            BOOL focusOnly = intelligence > 0 || cell.neutralCount == 0 || cell.isSaved;
            [cell.unreadCount drawInRect:column ps:(focusOnly ? cell.positiveCount : 0) nt:(focusOnly ? 0 : cell.neutralCount)
                                listType:countListType rightToLeft:rightToLeft];
        }
        if (!hasStories && !cell.isSaved) {
            UIColor *placeColor = [UIColorFromLightSepiaMediumDarkRGB(0x8B8E86, 0x8B7B6B, 0xA5A39C, 0xA5A39C) colorWithAlphaComponent:0.7];
            CGRect place = CGRectMake(34, CGRectGetMidY(r) - 1.5, 3, 3);
            [placeColor setFill];
            [[UIBezierPath bezierPathWithOvalInRect:[self nb_directionalRect:place within:r]] fill];
        }
    } else if (cell.savedStoriesCount > 0) {
        [cell.unreadCount drawInRect:r ps:cell.savedStoriesCount nt:0 listType:NBFeedListSaved rightToLeft:rightToLeft];
    } else {
        [cell.unreadCount drawInRect:r ps:cell.positiveCount nt:cell.neutralCount
                        listType:countListType
                     rightToLeft:rightToLeft];
    }
    
    // FeedTableCell.m: a site name has its own size, color and weight (ReaderAppearance.swift). The weight is
    // for sites with unread stories; a site with none stays in the regular face, so the two still tell apart.
    UIColor *textColor = isHighlighted ?
                         UIColorFromRGB(NEWSBLUR_BLACK_COLOR):
                         [ReaderAppearance feedColorForKey:@"fl_scolor" base:UIColorFromRGB(0x3A3A3A)
                                                 strongest:UIColorFromRGB(NEWSBLUR_BLACK_COLOR)];
    if (isSidebar && ![FeedListLayout sidebarIsTinted] && isHighlighted) {
        textColor = UIColor.whiteColor;
    } else if (!isHighlighted && !cell.isTimelessTheme && [FeedListLayout graysReadSites]) {
        // Mail, Dots, Spine, Terminal, Index and Meter: a site with nothing to read is gray, one with stories is dark.
        UIColor *ink = UIColorFromRGB(NEWSBLUR_BLACK_COLOR);
        CGFloat readAlpha = [FeedListLayout mailUnreadOnlyFade] ? 0.34 : 0.5;
        textColor = [ReaderAppearance feedColorForKey:@"fl_scolor"
                                                 base:[ink colorWithAlphaComponent:(hasStories ? 0.92 : readAlpha)]
                                            strongest:[ink colorWithAlphaComponent:(hasStories ? 1.0 : readAlpha + 0.1)]];
    }
    UIFont *font;
    UIFontDescriptor *fontDescriptor = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleFootnote];
    CGFloat siteScale = [ReaderAppearance textScaleForKey:@"fl_ssize"];
    BOOL siteHasCounts = cell.negativeCount || cell.neutralCount || cell.positiveCount;
    if (siteHasCounts) {
        UIFontDescriptor *boldFontDescriptor = [fontDescriptor fontDescriptorWithSymbolicTraits:UIFontDescriptorTraitBold];
        font = [UIFont fontWithName:[ReaderAppearance fontNameForKey:@"fl_sweight"]
                               size:round(boldFontDescriptor.pointSize * siteScale * 2) / 2];
    } else {
        font = [UIFont fontWithName:@"WhitneySSm-Book" size:round(fontDescriptor.pointSize * siteScale * 2) / 2];
    }
    if ([FeedListLayout usesMono]) {
        // Terminal: site names in a fixed width face, at the weight chosen for sites with stories.
        NSDictionary *weights = @{@"medium": @(UIFontWeightMedium), @"semibold": @(UIFontWeightBold), @"bold": @(UIFontWeightBold)};
        NSNumber *weight = siteHasCounts ? weights[[ReaderAppearance choiceForKey:@"fl_sweight"]] : nil;
        font = [UIFont monospacedSystemFontOfSize:round(font.pointSize * 0.94 * 2) / 2
                                           weight:(weight ? weight.doubleValue : UIFontWeightRegular)];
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
    paragraphStyle.lineBreakMode = [ReaderAppearance is:@"fl_lines" equalTo:@"two"] ? NSLineBreakByWordWrapping : NSLineBreakByTruncatingTail;
    // FeedTableCell.m keeps a feed title beside its favicon; the title's own script still orders its characters.
    paragraphStyle.alignment = self.nb_leadingTextAlignment;
    // FeedTableCell.m: the Feeds style choices (ReaderAppearance.swift) can hide the site icon, which moves the
    // title to the row's edge, and can let a long site name run to a second line.
    BOOL showIcon = cell.isSocial || [ReaderAppearance isOn:@"fl_favicons"];
    BOOL twoLines = [ReaderAppearance is:@"fl_lines" equalTo:@"two"];
    BOOL isPhone = cell.appDelegate.isPhone;
    CGSize faviconSize = cell.isSocial ? (isPhone ? CGSizeMake(26, 26) : CGSizeMake(28, 28)) : CGSizeMake(16, 16);
    CGFloat iconX = cell.isSocial ? 9.0 : (isPhone ? 9.0 : 12.0);
    CGFloat titleX = cell.isSocial ? (isPhone ? 42.0 : 46.0) : (isPhone ? 34.0 : 36.0);
    CGFloat titleTrim = cell.isSocial ? (isPhone ? 12.0 : 16.0) : 0.0;
    // FeedTableCell.m: where a feed list layout (FeedListLayout.swift) moves the icon and the name. Ledger
    // starts them after its column of counts, Large after its tile, and Spine clear of its bar.
    CGFloat standardTitleX = titleX;
    if (countsLead) {
        iconX = 50;
        titleX = 72;
    } else if (isLarge) {
        iconX = 12;
        titleX = 46;
    }
    if ([FeedListLayout drawsSpine] && !cell.isSocial) {
        UIColor *spineColor = [FeedListLayout markColorForSiteColor:(isPlainSite ? cell.siteColor : nil)];
        BOOL insetSpine = [FeedListLayout spineIsInset];
        CGRect spine = insetSpine
            ? CGRectMake(4, r.origin.y + 6, 3.5, MAX(r.size.height - 12, 4))
            : CGRectMake(0, r.origin.y + 2, 3, MAX(r.size.height - 4, 2));
        [[spineColor colorWithAlphaComponent:(hasStories ? 1.0 : 0.22)] setFill];
        [[UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:spine within:r] cornerRadius:1.75] fill];
        iconX += insetSpine ? 9 : 5;
        titleX += insetSpine ? 9 : 5;
    }
    if ([FeedListLayout isMail] && isPlainSite) {
        if (hasStories) {
            [FeedListLayout.mailUnreadDotColor setFill];
            CGRect mailDot = CGRectMake(iconX, CGRectGetMidY(r) - 3.5, 7, 7);
            [[UIBezierPath bezierPathWithOvalInRect:[self nb_directionalRect:mailDot within:r]] fill];
        }
        iconX += 12;
        titleX += 12;
    }
    titleTrim += titleX - standardTitleX;
    if (!showIcon) {
        titleTrim -= titleX - iconX;
        titleX = iconX;
    }
    if (showIcon) {
        CGRect iconRect = CGRectMake(iconX, CGRectGetMidY(r)-faviconSize.height/2, faviconSize.width, faviconSize.height);
        if (isLarge) {
            // Large: the icon keeps its own size on a rounded tile tinted with the site's color.
            [[FeedListLayout tileColorForSiteColor:(isPlainSite ? cell.siteColor : nil)] setFill];
            [[UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:CGRectInset(iconRect, -6, -6) within:r] cornerRadius:7] fill];
        }
        if ([FeedListLayout iconsAreColorDots] && isPlainSite) {
            // Color dots: a dot (or ring variant) of the site's own color where its icon was.
            CGRect dot = CGRectMake(iconX + 3.5, CGRectGetMidY(r) - 4.5, 9, 9);
            UIColor *dotColor = [[FeedListLayout markColorForSiteColor:cell.siteColor] colorWithAlphaComponent:(cell.isInactive ? 0.5 : 1)];
            UIBezierPath *dotPath = [UIBezierPath bezierPathWithOvalInRect:[self nb_directionalRect:dot within:r]];
            if ([FeedListLayout colorDotsAreRings]) {
                [dotColor setStroke];
                dotPath.lineWidth = 2.0;
                [dotPath stroke];
            } else {
                [dotColor setFill];
                [dotPath fill];
            }
        } else {
            UIImage *feedIcon = cell.feedFaviconPrepared ? cell.feedFavicon : [Utilities roundCorneredImage:cell.feedFavicon radius:4 convertToSize:faviconSize];
            CGRect drawnIconRect = [self nb_directionalRect:iconRect within:r];
            [feedIcon drawInRect:drawnIconRect];
            if (cell.isTeamPrivateCopy) {
                // FeedTableCell.m marks a private copy of a team site with the team badge on its favicon (TeamFeedList.swift).
                [TeamFeedListLook drawPrivateCopyBadgeOnFavicon:drawnIconRect ring:countBackground];
            }
        }
    }
    CGFloat titleWidth = r.size.width - ([cell.unreadCount offsetWidth] + 36) - 10 - titleTrim;
    // Ledger's counts are in their column, so the name runs to the row's end, clear of a muted site's mark.
    if (countsLead) {
        titleWidth = r.size.width - titleX - 28;
    } else if (timelessCountWidth > 0) {
        titleWidth = MAX(40.0, r.size.width - titleX - timelessCountWidth - 22.0);
    }
    NSDictionary *titleAttributes = @{NSFontAttributeName: font,
                                      NSForegroundColorAttributeName: textColor,
                                      NSParagraphStyleAttributeName: paragraphStyle};
    // Large: the unread count written out under the name. Saved tags and Timeless themes count catalog stories, not unread ones.
    NSString *unreadLine = (isLarge && !cell.isSaved && !cell.isTimelessTheme && [FeedListLayout showsUnreadLine])
        ? (teamNoteFont ? cell.teamMutedText : [FeedListLayout unreadLineForCount:filteredCount muted:cell.isInactive]) : nil;
    if (unreadLine.length) {
        NSMutableParagraphStyle *lineStyle = [paragraphStyle mutableCopy];
        lineStyle.lineBreakMode = NSLineBreakByTruncatingTail;
        NSMutableDictionary *nameAttributes = [titleAttributes mutableCopy];
        nameAttributes[NSParagraphStyleAttributeName] = twoLines ? paragraphStyle : lineStyle;
        BOOL lineHasStories = filteredCount > 0 && !cell.isInactive;
        UIFont *lineFont = [UIFont fontWithName:(lineHasStories ? @"WhitneySSm-Medium" : @"WhitneySSm-Book")
                                           size:round(font.pointSize * 0.86 * 2) / 2] ?: [UIFont systemFontOfSize:font.pointSize * 0.86];
        UIColor *lineColor = (isSidebar && isHighlighted) ? [UIColor colorWithWhite:1 alpha:0.88] :
            lineHasStories ? [FeedListLayout siteInkForSiteColor:(isPlainSite ? cell.siteColor : nil)] :
            [UIColorFromRGB(NEWSBLUR_BLACK_COLOR) colorWithAlphaComponent:0.5];
        // FeedTableCell.m: allow up to two wrapped lines in Large when fl_lines is "two", matching
        // FeedsObjCViewController.m calculateHeightForRowAtIndexPath:, and place the unread caption below.
        CGFloat singleLineHeight = ceil(font.lineHeight);
        CGFloat nameHeight = singleLineHeight;
        NSStringDrawingOptions nameOptions = NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine;
        if (twoLines && titleWidth > 0 && cell.feedTitle.length > 0) {
            CGFloat maxNameHeight = ceil(font.lineHeight * 2);
            CGRect measured = [cell.feedTitle boundingRectWithSize:CGSizeMake(titleWidth, maxNameHeight)
                                                           options:nameOptions
                                                        attributes:nameAttributes
                                                           context:nil];
            nameHeight = MAX(singleLineHeight, MIN(maxNameHeight, ceil(measured.size.height)));
        }
        CGFloat lineHeight = ceil(lineFont.lineHeight);
        CGFloat top = floor(CGRectGetMidY(r) - (nameHeight + lineHeight) / 2);
        CGRect nameRect = [self nb_directionalRect:CGRectMake(titleX, top, titleWidth, nameHeight) within:r];
        if (twoLines) {
            [cell.feedTitle drawWithRect:nameRect options:nameOptions attributes:nameAttributes context:nil];
        } else {
            [cell.feedTitle drawInRect:nameRect withAttributes:nameAttributes];
        }
        [unreadLine drawInRect:[self nb_directionalRect:CGRectMake(titleX, top + nameHeight, titleWidth, lineHeight) within:r]
                withAttributes:@{NSFontAttributeName: lineFont, NSForegroundColorAttributeName: lineColor,
                                 NSParagraphStyleAttributeName: lineStyle}];
    } else if (twoLines) {
        NSStringDrawingOptions options = NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine;
        CGFloat maxHeight = ceil(font.lineHeight * 2);
        CGRect measured = [cell.feedTitle boundingRectWithSize:CGSizeMake(titleWidth, maxHeight) options:options
                                                    attributes:titleAttributes context:nil];
        CGFloat titleHeight = MIN(maxHeight, ceil(measured.size.height));
        CGFloat noteHeight = teamNoteFont ? ceil(teamNoteFont.pointSize * 1.4) : 0;
        CGFloat top = floor(CGRectGetMidY(r) - (titleHeight + noteHeight) / 2);
        CGRect titleRect = CGRectMake(titleX, top, titleWidth, titleHeight);
        [cell.feedTitle drawWithRect:[self nb_directionalRect:titleRect within:r] options:options
                          attributes:titleAttributes context:nil];
        if (teamNoteFont) {
            NSMutableParagraphStyle *noteStyle = [paragraphStyle mutableCopy];
            noteStyle.lineBreakMode = NSLineBreakByTruncatingTail;
            [cell.teamMutedText drawInRect:[self nb_directionalRect:CGRectMake(titleX, top + titleHeight, titleWidth, noteHeight) within:r]
                            withAttributes:@{NSFontAttributeName: teamNoteFont,
                                             NSForegroundColorAttributeName: UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xA0A0A0, 0x8F918B),
                                             NSParagraphStyleAttributeName: noteStyle}];
        }
    } else {
        [cell.feedTitle drawInRect:[self nb_directionalRect:CGRectMake(titleX, titleOffsetY, titleWidth, font.pointSize*1.4) within:r]
                    withAttributes:titleAttributes];
        if (teamNoteFont) {
            [cell.teamMutedText drawInRect:[self nb_directionalRect:CGRectMake(titleX, titleOffsetY + font.pointSize * 1.3, titleWidth, teamNoteFont.pointSize * 1.4) within:r]
                            withAttributes:@{NSFontAttributeName: teamNoteFont,
                                             NSForegroundColorAttributeName: UIColorFromLightSepiaMediumDarkRGB(0x8F918B, 0x8B7B6B, 0xA0A0A0, 0x8F918B),
                                             NSParagraphStyleAttributeName: paragraphStyle}];
        }
        // Index: dotted leader line bridging between feed title and unread count (FeedListLayout.swift).
        if ([FeedListLayout isIndex] && isPlainSite && cell.feedTitle.length > 0) {
            CGFloat drawnW = MIN(titleWidth, ceil([cell.feedTitle sizeWithAttributes:@{NSFontAttributeName: font}].width));
            CGFloat leaderStart = titleX + drawnW + 8;
            CGFloat leaderEnd = titleX + titleWidth - 2;
            if (leaderEnd - leaderStart > 12) {
                CGContextSaveGState(context);
                CGContextSetStrokeColorWithColor(context, [FeedListLayout.ruleColor colorWithAlphaComponent:0.9].CGColor);
                CGContextSetLineWidth(context, 1.25);
                CGFloat dots[] = {1.5, 3.0};
                CGContextSetLineDash(context, 0, dots, 2);
                CGRect leaderRect = [self nb_directionalRect:CGRectMake(leaderStart, titleOffsetY + font.ascender - 1, leaderEnd - leaderStart, 1) within:r];
                CGContextMoveToPoint(context, CGRectGetMinX(leaderRect), CGRectGetMidY(leaderRect));
                CGContextAddLineToPoint(context, CGRectGetMaxX(leaderRect), CGRectGetMidY(leaderRect));
                CGContextStrokePath(context);
                CGContextRestoreGState(context);
            }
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
