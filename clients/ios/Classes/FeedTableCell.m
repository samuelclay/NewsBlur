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

#if TARGET_OS_MACCATALYST
- (void)layoutSubviews {
    [super layoutSubviews];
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
    BOOL isPlainSite = !cell.isSocial && !cell.isSaved && !cell.isSearch;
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
        [FeedListLayout.ruleColor setFill];
        for (NSInteger level = 0; level < cell.indentationLevel; level++) {
            CGRect guide = CGRectMake(level * cell.indentationWidth + 19, rowRect.origin.y, 1, rowRect.size.height);
            CGContextFillRect(context, [self nb_directionalRect:guide within:rowRect]);
        }
        CGRect tick = CGRectMake((cell.indentationLevel - 1) * cell.indentationWidth + 19, CGRectGetMidY(rowRect), 11, 1);
        CGContextFillRect(context, [self nb_directionalRect:tick within:rowRect]);
    }
    if (isSidebar) {
        // Sidebar: every row is inset, so what is open is a rounded highlight clear of the list's edges.
        leadInset += 8;
        trailInset += 8;
    }
    if (leadInset > 0 || trailInset > 0) {
        CGContextTranslateCTM(context, rowRect.origin.x + (rightToLeft ? trailInset : leadInset), 0);
        r = CGRectMake(0, rowRect.origin.y, MAX(rowRect.size.width - leadInset - trailInset, 40), rowRect.size.height);
    }

    if (isHighlighted) {
        // FeedTableCell.m matches the composited Sepia folder highlight in FolderTitleView.m.
        UIColor *highlightColor = UIColorFromLightSepiaMediumDarkRGB(0xFFFFD2, 0xF5D1A2, 0x304050, 0x000022);
        CGRect highlightRect = r;
        CGFloat highlightRadius = 8;
        if (isSidebar) {
            highlightColor = FeedListLayout.accentColor;
            highlightRect = CGRectInset(r, 0, 1);
            highlightRadius = 7;
        }
        countBackground = highlightColor;
        
        CGContextSetFillColorWithColor(context, highlightColor.CGColor);
        UIBezierPath *path = [UIBezierPath bezierPathWithRoundedRect:highlightRect cornerRadius:highlightRadius];
        CGContextAddPath(context, path.CGPath);
        CGContextFillPath(context);
    }
    
    cell.unreadCount.tintsWithSiteColor = [FeedListLayout tintsCounts] && isPlainSite;
    cell.unreadCount.siteColor = cell.siteColor;
    cell.unreadCount.countBackgroundColor = countBackground;
    cell.unreadCount.onAccent = isSidebar && isHighlighted;
    NBFeedListType countListType = cell.isSocial ? NBFeedListSocial : cell.isSaved ? NBFeedListSaved : NBFeedListFeed;
    if (cell.isInactive) {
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
    if (isSidebar && isHighlighted) {
        textColor = UIColor.whiteColor;
    } else if (!isHighlighted && [FeedListLayout graysReadSites]) {
        // Mail, Dots, Spine and Terminal: a site with nothing to read is gray, one with stories is dark.
        UIColor *ink = UIColorFromRGB(NEWSBLUR_BLACK_COLOR);
        textColor = [ReaderAppearance feedColorForKey:@"fl_scolor"
                                                 base:[ink colorWithAlphaComponent:(hasStories ? 0.92 : 0.5)]
                                            strongest:[ink colorWithAlphaComponent:(hasStories ? 1.0 : 0.6)]];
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
        NSDictionary *weights = @{@"medium": @(UIFontWeightMedium), @"semibold": @(UIFontWeightSemibold), @"bold": @(UIFontWeightBold)};
        NSNumber *weight = siteHasCounts ? weights[[ReaderAppearance choiceForKey:@"fl_sweight"]] : nil;
        font = [UIFont monospacedSystemFontOfSize:round(font.pointSize * 0.94 * 2) / 2
                                           weight:(weight ? weight.doubleValue : UIFontWeightRegular)];
    }
    NSInteger titleOffsetY = ((r.size.height - font.pointSize) / 2) - 1;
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
        CGRect spine = CGRectMake(0, r.origin.y + 3, 3, MAX(r.size.height - 6, 2));
        [[spineColor colorWithAlphaComponent:(hasStories ? 1.0 : 0.22)] setFill];
        [[UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:spine within:r] cornerRadius:1.5] fill];
        iconX += 5;
        titleX += 5;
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
            // Color dots: a dot of the site's own color where its icon was.
            CGRect dot = CGRectMake(iconX + 3.5, CGRectGetMidY(r) - 4.5, 9, 9);
            [[[FeedListLayout markColorForSiteColor:cell.siteColor] colorWithAlphaComponent:(cell.isInactive ? 0.5 : 1)] setFill];
            [[UIBezierPath bezierPathWithOvalInRect:[self nb_directionalRect:dot within:r]] fill];
        } else {
            UIImage *feedIcon = cell.feedFaviconPrepared ? cell.feedFavicon : [Utilities roundCorneredImage:cell.feedFavicon radius:4 convertToSize:faviconSize];
            [feedIcon drawInRect:[self nb_directionalRect:iconRect within:r]];
        }
    }
    CGFloat titleWidth = r.size.width - ([cell.unreadCount offsetWidth] + 36) - 10 - titleTrim;
    // Ledger's counts are in their column, so the name runs to the row's end, clear of a muted site's mark.
    if (countsLead) titleWidth = r.size.width - titleX - 28;
    NSDictionary *titleAttributes = @{NSFontAttributeName: font,
                                      NSForegroundColorAttributeName: textColor,
                                      NSParagraphStyleAttributeName: paragraphStyle};
    // Large: the unread count written out under the name. A saved tag counts stories, not unread ones, and has none.
    NSString *unreadLine = (isLarge && !cell.isSaved && [FeedListLayout showsUnreadLine])
        ? [FeedListLayout unreadLineForCount:filteredCount muted:cell.isInactive] : nil;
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
        CGRect titleRect = CGRectMake(titleX, floor(CGRectGetMidY(r) - titleHeight / 2), titleWidth, titleHeight);
        [cell.feedTitle drawWithRect:[self nb_directionalRect:titleRect within:r] options:options
                          attributes:titleAttributes context:nil];
    } else {
        [cell.feedTitle drawInRect:[self nb_directionalRect:CGRectMake(titleX, titleOffsetY, titleWidth, font.pointSize*1.4) within:r]
                    withAttributes:titleAttributes];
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
