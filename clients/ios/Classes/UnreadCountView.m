//
//  UnreadCountView.m
//  NewsBlur
//
//  Created by Samuel Clay on 10/3/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import <QuartzCore/QuartzCore.h>
#import "UnreadCountView.h"
#import "UIView+TKCategory.h"
#import "NewsBlur-Swift.h"

static UIFont *indicatorFont = nil;

@implementation UnreadCountView

const int COUNT_HEIGHT = 18;
@synthesize appDelegate;
@synthesize psWidth, psPadding, ntWidth, ntPadding;
@synthesize psCount, ntCount, blueCount;
@synthesize rect;

+ (void) initialize {
    if (self == [UnreadCountView class]) {
        indicatorFont = [UIFont boldSystemFontOfSize:12];
    }
}

- (void)drawRect:(CGRect)r {
    self.userInteractionEnabled = NO;
    
    return [self drawInRect:r ps:psCount nt:ntCount listType:NBFeedListFolder rightToLeft:self.nb_isRightToLeft];
}

// UnreadCountView.m takes the direction from its caller because FeedTableCell.m draws counts with a view
// that is never added to the hierarchy.
- (void)drawInRect:(CGRect)r ps:(NSInteger)ps nt:(NSInteger)nt listType:(NBFeedListType)listType rightToLeft:(BOOL)rightToLeft {
    // UnreadCountView.m: the Feeds style choices (ReaderAppearance.swift) draw a count as a square badge, a
    // round one, a bare number in the color of its kind, or not at all.
    NSString *style = [ReaderAppearance choiceForKey:@"fl_counts"];
    if ([style isEqualToString:@"hidden"]) {
        psCount = 0;
        ntCount = 0;
        return;
    }
    BOOL plain = [style isEqualToString:@"plain"];
    // UnreadCountView.m: the feed list layouts (FeedListLayout.swift). Dots has no numbers, Terminal writes a
    // count in brackets, Tinted counts fills a site's badge with the site's color and makes focus stories a
    // starred number in it, Mail's bare count is as dark as the name beside it, and the open row of Sidebar
    // draws a bare count in white.
    BOOL savedCounts = listType == NBFeedListSaved || (listType == NBFeedListFolder && self.blueCount);
    if ([FeedListLayout countsAreDots] && !savedCounts) {
        blueCount = 0;
        psCount = ps;
        ntCount = nt;
        [self calculateOffsets:ps nt:nt];
        BOOL showsUnread = nt > 0 && appDelegate.selectedIntelligence <= 0;
        if (ps <= 0 && !showsUnread) return;
        CGFloat trailing = CGRectGetMaxX(r) - 12 - 18 + 20 - (listType == NBFeedListFolder ? 22 : 0);
        CGFloat diameter = 8 * [ReaderAppearance textScaleForKey:@"fl_csize"];
        CGRect dot = CGRectMake(trailing - 9 - diameter / 2,
                                CGRectGetMidY(r) - diameter / 2 - (listType == NBFeedListFolder ? 1 : 0),
                                diameter, diameter);
        dot = [NBLocalization directionalRect:dot within:r rightToLeft:rightToLeft];
        CGContextRef dotContext = UIGraphicsGetCurrentContext();
        CGContextSaveGState(dotContext);
        CGContextSetAlpha(dotContext, [ReaderAppearance countOpacity]);
        UIColor *dotColor = ps > 0 ? UIColorFromFixedRGB(0x6EA74A) : FeedListLayout.neutralColor;
        UIBezierPath *dotPath = [UIBezierPath bezierPathWithOvalInRect:dot];
        if ([FeedListLayout dotsAreRings]) {
            [dotColor setStroke];
            dotPath.lineWidth = 1.75;
            [dotPath stroke];
        } else {
            [dotColor setFill];
            [dotPath fill];
        }
        CGContextRestoreGState(dotContext);
        return;
    }
    BOOL brackets = [FeedListLayout usesTerminalBrackets];
    BOOL tinted = self.tintsWithSiteColor && !savedCounts && listType != NBFeedListFolder;
    BOOL darkName = [[FeedListLayout name] isEqualToString:@"mail"];
    // UnreadCountView.m: a count's size scales the whole badge, its color is how strongly the badge shows and
    // its weight is the number's (ReaderAppearance.swift).
    CGFloat countScale = [ReaderAppearance textScaleForKey:@"fl_csize"];
    CGFloat countHeight = round(COUNT_HEIGHT * countScale);
    UIFont *countFont = [ReaderAppearance countFont];
    CGFloat radius = [style isEqualToString:@"round"] ? countHeight / 2.0 : round(4 * countScale);
    CGContextRef context = UIGraphicsGetCurrentContext();
    CGContextSaveGState(context);
    UIColor *background = self.countBackgroundColor ?: FeedListLayout.siteBackgroundColor;
    rect = CGRectInset(r, 12, 0);
    rect.size.width -= 18; // Scrollbar padding
    
    if (listType == NBFeedListSaved || (listType == NBFeedListFolder && self.blueCount)) {
        blueCount = ps;
        psCount = ps;
        ntCount = 0;
    } else {
        blueCount = 0;
        psCount = ps;
        ntCount = nt;
    }
    [self calculateOffsets:ps nt:nt];
    
    NSInteger psOffset = ps == 0 ? 0 : psWidth - 20;
    NSInteger ntOffset = nt == 0 ? 0 : ntWidth - 20;
    
    if (ps > 0 || blueCount) {
        CGRect rr;
        
        if (listType == NBFeedListSocial) {
            if (!appDelegate.isPhone) {
                rr = CGRectMake(rect.size.width + rect.origin.x - psOffset, CGRectGetMidY(r)-countHeight/2, psWidth, countHeight);
            } else {
                rr = CGRectMake(rect.size.width + rect.origin.x - psOffset, CGRectGetMidY(r)-countHeight/2, psWidth, countHeight);
            }
        } else if (listType == NBFeedListFolder) {
            rr = CGRectMake(rect.size.width + rect.origin.x - psOffset - 22, CGRectGetMidY(r)-countHeight/2-1, psWidth, countHeight);
        } else {
            rr = CGRectMake(rect.size.width + rect.origin.x - psOffset, CGRectGetMidY(r)-countHeight/2, psWidth, countHeight);
        }
        // UnreadCountView.m moves the counts to the left edge in a right-to-left feed list.
        rr = [NBLocalization directionalRect:rr within:r rightToLeft:rightToLeft];
        
        BOOL tintedFocus = tinted && !blueCount;
        NSString *psStr = [NSString stringWithFormat:@"%ld", (long)ps];
        if (brackets) psStr = [NSString stringWithFormat:@"[%@]", psStr];
        if (tintedFocus) psStr = [psStr stringByAppendingString:@"\u2605"];
        CGSize size = [psStr sizeWithAttributes:@{NSFontAttributeName: countFont}];
        float x_pos = (rr.size.width - size.width) / 2;
        float y_pos = (rr.size.height - size.height) / 2;
        
        UIColor *numberColor;
        UIColor *shadowColor = nil;
        if (plain || tintedFocus) {
            numberColor = blueCount ? UIColorFromLightSepiaMediumDarkRGB(0x11448B, 0x11448B, 0x7FA6E0, 0x7FA6E0)
                                    : UIColorFromLightSepiaMediumDarkRGB(0x4F8A2C, 0x4F8A2C, 0x7FC75A, 0x7FC75A);
            if (tintedFocus) numberColor = [FeedListLayout siteInkForSiteColor:self.siteColor];
            numberColor = [FeedListLayout plainCountInkForColor:self.onAccent ? UIColor.whiteColor : numberColor
                                                    background:background];
        } else {
            UIColor *fill = blueCount ? UIColorFromFixedRGB(0x11448B) : UIColorFromFixedRGB(0x6EA74A);
            UIColor *badge = [FeedListLayout countBadgeForFillColor:fill background:background];
            [badge set];
            [UIView drawRoundRectangleInRect:rr withRadius:radius];
            UIColor *fullInk = UIColorFromFixedRGB(NEWSBLUR_WHITE_COLOR);
            numberColor = [FeedListLayout badgeInkForBadgeColor:badge fullStrengthInk:fullInk];
            if ([ReaderAppearance countOpacity] >= 0.99 && ![style isEqualToString:@"round"]) {
                shadowColor = blueCount ? [UIColor colorWithWhite:0 alpha:0.45] : UIColorFromFixedRGB(0x4E872A);
            }
        }
        if (shadowColor) {
            [psStr drawAtPoint:CGPointMake(rr.origin.x + x_pos, rr.origin.y + y_pos + 1)
                withAttributes:@{NSFontAttributeName: countFont, NSForegroundColorAttributeName: shadowColor}];
        }
        [psStr drawAtPoint:CGPointMake(rr.origin.x + x_pos, rr.origin.y + y_pos)
            withAttributes:@{NSFontAttributeName: countFont, NSForegroundColorAttributeName: numberColor}];
    }
    
    if (nt > 0 && appDelegate.selectedIntelligence <= 0) {        
        CGRect rr;
        if (listType == NBFeedListSocial) {
            if (!appDelegate.isPhone) {
                rr = CGRectMake(rect.size.width + rect.origin.x - psWidth - psPadding - ntOffset, CGRectGetMidY(r)-countHeight/2, ntWidth, countHeight);
            } else {
                rr = CGRectMake(rect.size.width + rect.origin.x - psWidth - psPadding - ntOffset, CGRectGetMidY(r)-countHeight/2, ntWidth, countHeight);
            }
        } else if (listType == NBFeedListFolder) {
            rr = CGRectMake(rect.size.width + rect.origin.x - psWidth - psPadding - ntOffset - 22, CGRectGetMidY(r)-countHeight/2-1, ntWidth, countHeight);
        } else {
            rr = CGRectMake(rect.size.width + rect.origin.x - psWidth - psPadding - ntOffset, CGRectGetMidY(r)-countHeight/2, ntWidth, countHeight);
        }
        
        if (rr.origin.x > CGFLOAT_MAX) {
            CGContextRestoreGState(context);
            return;
        }
        rr = [NBLocalization directionalRect:rr within:r rightToLeft:rightToLeft];
        
        NSString *ntStr = [NSString stringWithFormat:@"%ld", (long)nt];
        if (brackets) ntStr = [NSString stringWithFormat:@"[%@]", ntStr];
        CGSize size = [ntStr sizeWithAttributes:@{NSFontAttributeName: countFont}];
        float x_pos = (rr.size.width - size.width) / 2;
        float y_pos = (rr.size.height - size.height) / 2;
        
        UIColor *numberColor;
        UIColor *shadowColor = nil;
        if (plain) {
            numberColor = UIColorFromLightSepiaMediumDarkRGB(0x7B7E76, 0x7E7062, 0xA8AAA2, 0xA5A39C);
            if (darkName) numberColor = UIColorFromLightSepiaMediumDarkRGB(0x555852, 0x5A4D40, 0xC8CAC2, 0xD0CEC8);
            if (tinted) numberColor = [FeedListLayout siteInkForSiteColor:self.siteColor];
            numberColor = [FeedListLayout plainCountInkForColor:self.onAccent ? UIColor.whiteColor : numberColor
                                                    background:background];
        } else if (tinted && self.siteColor) {
            UIColor *fill = [FeedListLayout markColorForSiteColor:self.siteColor];
            numberColor = [self drawBadgeInRect:rr radius:radius fill:fill background:background];
        } else {
            UIColor *fill = UIColorFromLightSepiaMediumDarkRGB(0xB3B6AD, 0xB3B6AD, 0x6C6E69, 0x525550);
            UIColor *badge = [FeedListLayout countBadgeForFillColor:fill background:background];
            [badge set];
            [UIView drawRoundRectangleInRect:rr withRadius:radius];
            UIColor *fullInk = UIColorFromLightSepiaMediumDarkRGB(0xFFFFFF, 0xFAF5ED, 0xF4F4F4, 0xF0F0EC);
            numberColor = [FeedListLayout badgeInkForBadgeColor:badge fullStrengthInk:fullInk];
            if ([ReaderAppearance countOpacity] >= 0.99 && ![style isEqualToString:@"round"]) {
                shadowColor = UIColorFromLightSepiaMediumDarkRGB(0x93968D, 0x93968D, 0x4E504B, 0x363834);
            }
        }
        if (shadowColor) {
            [ntStr drawAtPoint:CGPointMake(rr.origin.x + x_pos, rr.origin.y + y_pos + 1)
                withAttributes:@{NSFontAttributeName: countFont, NSForegroundColorAttributeName: shadowColor}];
        }
        [ntStr drawAtPoint:CGPointMake(rr.origin.x + x_pos, rr.origin.y + y_pos)
            withAttributes:@{NSFontAttributeName: countFont, NSForegroundColorAttributeName: numberColor}];
    }
    CGContextRestoreGState(context);
}

- (UIColor *)drawBadgeInRect:(CGRect)badgeRect radius:(CGFloat)radius fill:(UIColor *)fill background:(UIColor *)background {
    UIColor *badge = [FeedListLayout countBadgeForFillColor:fill background:background];
    [badge set];
    [UIView drawRoundRectangleInRect:badgeRect withRadius:radius];
    return [FeedListLayout countInkForBadgeColor:badge];
}

- (void)calculateOffsets:(NSInteger)ps nt:(NSInteger)nt {
    psWidth = ps == 0 ? 0 : ps < 10 ? 16 : ps < 100 ? 24 : ps < 1000 ? 30 : ps < 10000 ? 36 : 42;
    ntWidth = nt == 0 ? 0 : nt < 10 ? 16 : nt < 100 ? 24 : nt < 1000 ? 30 : nt < 10000 ? 36 : 42;
    // UnreadCountView.m: the badge's width follows the count's size choice (ReaderAppearance.swift).
    CGFloat countScale = [ReaderAppearance textScaleForKey:@"fl_csize"];
    psWidth = (NSInteger)round(psWidth * countScale);
    ntWidth = (NSInteger)round(ntWidth * countScale);
    // UnreadCountView.m: the feed list layouts (FeedListLayout.swift). Terminal's brackets and Tinted counts'
    // star make a count wider; Dots is one dot, for the strongest kind of story.
    if ([FeedListLayout usesMono]) {
        if (psWidth > 0) psWidth += 8;
        if (ntWidth > 0) ntWidth += 8;
    }
    if (self.tintsWithSiteColor && psWidth > 0 && !self.blueCount) psWidth += 10;
    if ([FeedListLayout countsAreDots] && !self.blueCount) {
        psWidth = ps > 0 ? 18 : 0;
        ntWidth = (ps <= 0 && nt > 0) ? 18 : 0;
    }
    
    psPadding = ps == 0 ? 0 : 2;
    ntPadding = nt == 0 ? 0 : 2;
}

- (NSInteger)offsetWidth {
    NSInteger width = 0;
    if ([ReaderAppearance is:@"fl_counts" equalTo:@"hidden"]) return 0;
    if (self.psCount > 0) {
        width += psWidth + psPadding;
    }
    if (self.ntCount > 0 && appDelegate.selectedIntelligence <= 0) {
        width += ntWidth + ntPadding;
    }
    return width;
}

@end
