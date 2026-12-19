//
//  FeedDetailTableCell.m
//  NewsBlur
//
//  Created by Samuel Clay on 7/14/10.
//  Copyright 2010 NewsBlur. All rights reserved.
//

#import "NewsBlurAppDelegate.h"
#import "FeedDetailTableCell.h"
#import "ActivitiesViewController.h"
#import "ABTableViewCell.h"
#import "UIView+TKCategory.h"
#import "UIImageView+AFNetworking.h"
#import "Utilities.h"
#import "MCSwipeTableViewCell.h"
#import "PINCache.h"
#import "NewsBlur-Swift.h"

static UIFont *textFont = nil;
static UIFont *indicatorFont = nil;

@class FeedDetailViewController;

@interface FeedDetailTableCell ()

@property (nonatomic, strong) UIImage *cachedRoundedSiteFavicon;
@property (nonatomic) BOOL siteFaviconPrepared;

- (UIImage *)roundedSiteFaviconImage;

@end

@interface FeedDetailTableCellView ()

@property (nonatomic, strong) StoryTextLayoutRequest *cachedRegularLayoutKey;
@property (nonatomic) CGSize cachedRegularTitleSize;
@property (nonatomic) CGSize cachedRegularContentSize;
@property (nonatomic) CGFloat cachedRegularContentGap;

- (void)updateRegularLayoutCacheWithBounds:(CGRect)bounds
                               contentRect:(CGRect)contentRect
                            fontDescriptor:(UIFontDescriptor *)fontDescriptor
                            paragraphStyle:(NSMutableParagraphStyle *)paragraphStyle
                             comfortMargin:(CGFloat)comfortMargin
                              riverPadding:(CGFloat)riverPadding
                            hasCachedImage:(BOOL)hasCachedImage;

@end

@implementation FeedDetailTableCell

@synthesize storyTitle;
@synthesize storyAuthor;
@synthesize storyDate;
@synthesize storyContent;
@synthesize storyHash;
@synthesize clusterTier;
@synthesize storyTimestamp;
@synthesize storyScore;
@synthesize storyImage;
@synthesize siteTitle;
@synthesize siteFavicon;
@synthesize isRead;
@synthesize isShared;
@synthesize isSaved;
@synthesize textSize;
@synthesize isRiverOrSocial;
@synthesize isClusterStory;
@synthesize isDailyBriefingSummary;
@synthesize feedColorBar;
@synthesize feedColorBarTopBorder;
@synthesize hasAlpha;


#define rightMargin 18


+ (void) initialize {
    if (self == [FeedDetailTableCell class]) {
        textFont = [UIFont boldSystemFontOfSize:18];
        indicatorFont = [UIFont boldSystemFontOfSize:12];
    }
}

- (id)initWithStyle:(UITableViewCellStyle)style reuseIdentifier:(NSString *)reuseIdentifier {
    if (self = [super initWithStyle:style reuseIdentifier:reuseIdentifier]) {
        self.backgroundColor = ThemeManager.shared.storyListBackgroundColor;
        cellContent = [[FeedDetailTableCellView alloc] initWithFrame:self.frame];
        cellContent.opaque = YES;
        self.isReadAvailable = YES;
        
        // Clear out half pixel border on top and bottom that the draw code can't touch
        UIView *selectedBackground = [[UIView alloc] init];
        [selectedBackground setBackgroundColor:[UIColor clearColor]];
        self.selectedBackgroundView = selectedBackground;
        
        [self.contentView addSubview:cellContent];
        // FeedDetailTableCell.m redraws its mirrored layout when the account language changes direction.
        [self registerForTraitChanges:@[UITraitLayoutDirection.class] withAction:@selector(setNeedsDisplay)];
    }
    
    return self;
}

- (void)drawRect:(CGRect)rect {
    // FeedDetailTableCell.m leaves the themed surface visible while contentView fades into place.
    UIColor *surface = ThemeManager.shared.storyListBackgroundColor;
    if (![self.backgroundColor isEqual:surface]) self.backgroundColor = surface;
    ((FeedDetailTableCellView *)cellContent).cell = self;
    ((FeedDetailTableCellView *)cellContent).storyImage = nil;
    ((FeedDetailTableCellView *)cellContent).appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
    cellContent.frame = rect;
    [cellContent setNeedsDisplay];
}

- (void)setHighlighted:(BOOL)highlighted animated:(BOOL)animated {
    [super setHighlighted:highlighted animated:animated];
    
    [self setNeedsDisplay];
}

// FeedDetailTableCell.m reads each part of the row as a translated phrase for VoiceOver.
- (NSString *)accessibilityLabel {
    NSString *siteTitle = self.siteTitle ?: [NBLocalization text:@"no site"];
    NSString *storyTitle = self.storyTitle ?: [NBLocalization text:@"no story"];
    NSString *storyDate = self.storyDate ?: [NBLocalization text:@"no date"];
    if (self.isClusterStory) {
        NSString *tierLabel = [StoryClusterDisplayDecision clusterTierLabelForValue:self.clusterTier];
        return [NSString stringWithFormat:@"%@, \"%@\", %@, %@",
                siteTitle,
                storyTitle,
                tierLabel ?: [NBLocalization text:@"Related"],
                storyDate];
    }

    NSMutableString *output = [NSMutableString stringWithString:siteTitle];
    
    [output appendFormat:@", \"%@\"", storyTitle];
    
    if (self.storyAuthor.length) {
        [output appendFormat:@", %@", [NSString stringWithFormat:[NBLocalization text:@"by %@"], self.storyAuthor]];
    }
    
    [output appendFormat:@", %@", [NSString stringWithFormat:[NBLocalization text:@"at %@"], storyDate]];
    if (self.teamReadDetail.length) {
        [output appendFormat:@", %@", self.teamReadDetail];
    }
    [output appendFormat:@". %@", self.storyContent ?: [NBLocalization text:@"no content"]];
    
    return output;
}

- (NSString *)accessibilityValue {
    NSString *value = [NSString stringWithFormat:@"%@, %@",
            self.isRead ? [NBLocalization text:@"Read"] : [NBLocalization text:@"Unread"],
            self.isSaved ? [NBLocalization text:@"Saved"] : [NBLocalization text:@"Unsaved"]];
    if (self.relevanceVote > 0) return [NSString stringWithFormat:@"%@, %@", value, [NBLocalization text:@"More like this"]];
    if (self.relevanceVote < 0) return [NSString stringWithFormat:@"%@, %@", value, [NBLocalization text:@"Less like this"]];
    return value;
}

- (void)setupGestures {
    appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    BOOL right = [StoryTitleSwipePreference usesRowSwipeRight:YES canMarkRead:self.isReadAvailable];
    BOOL left = [StoryTitleSwipePreference usesRowSwipeRight:NO canMarkRead:self.isReadAvailable];
    self.shouldDrag = (right || left) && !self.isClusterStory;
    self.mode = self.shouldDrag ? MCSwipeTableViewCellModeSwitch : MCSwipeTableViewCellModeNone;
    self.delegate = self.shouldDrag ? appDelegate.feedDetailViewController : nil;
    if (!self.shouldDrag) return;

    StoryTitleSwipeAction rightAction = StoryTitleSwipePreference.rightAction;
    StoryTitleSwipeAction leftAction = StoryTitleSwipePreference.leftAction;
    NSString *rightIcon = right ? [StoryTitleSwipePreference iconNameForAction:rightAction isRead:self.isRead score:storyScore] : nil;
    NSString *leftIcon = left ? [StoryTitleSwipePreference iconNameForAction:leftAction isRead:self.isRead score:storyScore] : nil;
    UIColor *rightColor = right ? [StoryTitleSwipePreference colorForAction:rightAction isSaved:self.isSaved isRead:self.isRead] : nil;
    UIColor *leftColor = left ? [StoryTitleSwipePreference colorForAction:leftAction isSaved:self.isSaved isRead:self.isRead] : nil;
    [self setFirstStateIconName:rightIcon firstColor:rightColor
          secondStateIconName:nil secondColor:nil
                 thirdIconName:leftIcon thirdColor:leftColor
                fourthIconName:nil fourthColor:nil];
    self.shouldAnimatesIcons = NO;
}

- (BOOL)gestureRecognizerShouldBegin:(UIGestureRecognizer *)gestureRecognizer {
    if ([gestureRecognizer isKindOfClass:UIPanGestureRecognizer.class]) {
        UIPanGestureRecognizer *pan = (UIPanGestureRecognizer *)gestureRecognizer;
        CGPoint velocity = [pan velocityInView:self];
        if (!self.shouldDrag && !GesturePreferences.storiesEnabled) {
            // FeedDetailTableCell.m consumes disabled row swipes while reserving the leading edge for navigation.
            CGFloat startX = [pan locationInView:self].x - [pan translationInView:self].x;
            // FeedDetailTableCell.m reserves the right edge instead when navigation swipes back from it.
            BOOL backSwipe = self.nb_isRightToLeft ? (velocity.x < 0 && startX > CGRectGetWidth(self.bounds) - 20)
                                                   : (velocity.x > 0 && startX < 20);
            return fabs(velocity.x) > fabs(velocity.y) && !backSwipe;
        }
        // FeedDetailTableCell.m leaves menu swipes to UITableView and back swipes to navigation.
        if (![StoryTitleSwipePreference usesRowSwipeRight:velocity.x > 0 canMarkRead:self.isReadAvailable]) return NO;
    }
    return [super gestureRecognizerShouldBegin:gestureRecognizer];
}

- (BOOL)readStateAnimationsEnabled {
    return !UIAccessibilityIsReduceMotionEnabled();
}

- (BOOL)isRead {
    return isRead;
}

- (void)setIsRead:(BOOL)read {
    // FeedDetailTableCell.m uses Core Animation's reserved key because CATransition ignores custom keys.
    [cellContent.layer removeAnimationForKey:kCATransition];
    isRead = read;
}

- (void)setRead:(BOOL)read animated:(BOOL)animated {
    if (isRead == read) return;

    BOOL shouldAnimate = animated && self.readStateAnimationsEnabled && self.window &&
        !self.hidden && !self.window.hidden &&
        CGRectIntersectsRect([self convertRect:self.bounds toView:self.window], self.window.bounds);
    if (shouldAnimate) {
        // FeedDetailTableCell.m finishes pending unread drawing before capturing the existing layer contents.
        [self.layer displayIfNeeded];
        [cellContent.layer displayIfNeeded];
        shouldAnimate = cellContent.layer.contents != nil;
    }

    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    self.isRead = read;
    if (shouldAnimate) {
        CATransition *fade = [CATransition animation];
        fade.type = kCATransitionFade;
        fade.duration = 0.2;
        fade.beginTime = [cellContent.layer convertTime:CACurrentMediaTime() fromLayer:nil];
        fade.timingFunction = [CAMediaTimingFunction functionWithName:kCAMediaTimingFunctionEaseInEaseOut];
        [cellContent.layer addAnimation:fade forKey:kCATransition];
    }
    [self setNeedsDisplay];
    if (shouldAnimate) {
        // FeedDetailTableCell.m changes all read artwork in the same transaction as its fade, without a row reload.
        [self.layer displayIfNeeded];
        [cellContent.layer displayIfNeeded];
    }
    [CATransaction commit];
}

- (void)setStoryHash:(NSString *)newStoryHash {
    if (storyHash != newStoryHash && ![storyHash isEqualToString:newStoryHash]) {
        [cellContent.layer removeAnimationForKey:kCATransition];
        [self.contentView.layer removeAnimationForKey:@"readerEntrance"];
        [self.contentView.layer removeAnimationForKey:@"readerWaitingForAppearance"];
    }
    storyHash = newStoryHash;
}

- (void)prepareForReuse {
    [cellContent.layer removeAnimationForKey:kCATransition];
    [self.contentView.layer removeAnimationForKey:@"readerEntrance"];
    [self.contentView.layer removeAnimationForKey:@"readerWaitingForAppearance"];
    [super prepareForReuse];
}

- (void)didMoveToWindow {
    [super didMoveToWindow];
    if (!self.window) {
        [cellContent.layer removeAnimationForKey:kCATransition];
        [self.contentView.layer removeAnimationForKey:@"readerWaitingForAppearance"];
    }
}

- (void)setSiteFavicon:(UIImage *)newSiteFavicon {
    if (siteFavicon == newSiteFavicon && !self.siteFaviconPrepared) {
        return;
    }

    self.siteFaviconPrepared = NO;
    siteFavicon = newSiteFavicon;
    self.cachedRoundedSiteFavicon = nil;
}

- (void)setPreparedSiteFavicon:(UIImage *)image {
    // FeedDetailTableCell.m consumes the same rounded artwork without applying its edge clipping twice.
    self.siteFavicon = image;
    self.cachedRoundedSiteFavicon = image;
    self.siteFaviconPrepared = image != nil;
}

- (UIImage *)roundedSiteFaviconImage {
    if (!self.cachedRoundedSiteFavicon && self.siteFavicon) {
        self.cachedRoundedSiteFavicon = [Utilities roundCorneredImage:self.siteFavicon radius:4 convertToSize:CGSizeMake(16, 16)];
    }

    return self.cachedRoundedSiteFavicon;
}


- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle {
    UIFontDescriptor *fontDescriptor = appDelegate.fontDescriptorTitleSize;

    if (fontDescriptor) return fontDescriptor;
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    fontDescriptor = [UIFontDescriptor preferredFontDescriptorWithTextStyle:textStyle];
    if (![userPreferences boolForKey:@"use_system_font_size"]) {
        if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xs"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:11.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"small"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:13.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"medium"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:14.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"large"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:16.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xl"]) {
            fontDescriptor = [fontDescriptor fontDescriptorWithSize:18.0f];
        }
    }

    appDelegate.fontDescriptorTitleSize = fontDescriptor;
    
    return fontDescriptor;
}

@end

@implementation FeedDetailTableCellView

@synthesize cell;
@synthesize storyImage;
@synthesize appDelegate;

- (void)updateRegularLayoutCacheWithBounds:(CGRect)bounds
                               contentRect:(CGRect)contentRect
                            fontDescriptor:(UIFontDescriptor *)fontDescriptor
                            paragraphStyle:(NSMutableParagraphStyle *)paragraphStyle
                             comfortMargin:(CGFloat)comfortMargin
                              riverPadding:(CGFloat)riverPadding
                            hasCachedImage:(BOOL)hasCachedImage {
    StoryTextLayoutRequest *request = [[StoryTextLayoutRequest alloc]
        initWithTitle:cell.storyTitle ?: @"" preview:cell.storyContent ?: @""
        contentWidth:contentRect.size.width boundsHeight:bounds.size.height
        fontPointSize:fontDescriptor.pointSize textSize:cell.textSize shortTitles:cell.isShort
        river:cell.isRiverOrSocial comfortMargin:comfortMargin riverPadding:riverPadding
        hasImage:hasCachedImage paragraphStyle:paragraphStyle];
    if ([self.cachedRegularLayoutKey isEqual:request]) return;
    self.cachedRegularLayoutKey = request;

    StoryTextLayout *layout = [cell.storyTextLayoutCache cachedLayoutForRequest:request];
    if (!layout) {
        // FeedDetailTableCell.m preserves immediate text on cold misses or when scrolling outruns prefetch.
        layout = [request measure];
        [cell.storyTextLayoutCache cacheLayout:layout forRequest:request];
    }
    self.cachedRegularTitleSize = layout.titleSize;
    self.cachedRegularContentSize = layout.previewSize;
    self.cachedRegularContentGap = layout.contentGap;
}

- (UIColor *)clusterTierBadgeColorForTier:(NSString *)clusterTier {
    NSString *normalizedTier = [StoryClusterDisplayDecision normalizedClusterTierValue:clusterTier];
    if ([normalizedTier isEqualToString:@"title"]) {
        return UIColorFromLightSepiaMediumDarkRGB(0x5A8C6A, 0x6E865F, 0x7DC99A, 0x7DC99A);
    }

    return UIColorFromLightSepiaMediumDarkRGB(0xA88246, 0x9B7540, 0xD2A76B, 0xD2A76B);
}

- (void)drawRect:(CGRect)r {
    if (!cell) {
        return;
    }
    
    BOOL isHighlighted = cell.highlighted || cell.selected;
#if TARGET_OS_MACCATALYST
    // FeedDetailTableCell.m keeps read text consistent without changing cached title and preview metrics.
    UIColor *readTextColor = UIColorFromLightSepiaMediumDarkRGB(0xB8B8B8, 0xB8B8B8, 0xA0A0A0, 0x707070);
    UIColor *headingTextColor = cell.isRead ? readTextColor : (isHighlighted ?
        UIColorFromLightDarkRGB(0x686868, 0xA0A0A0) :
        UIColorFromLightSepiaMediumDarkRGB(0x111111, 0x333333, 0xD0D0D0, 0xCCCCCC));
#endif
    CGFloat riverPadding = -10;
    CGFloat riverPreview = 4;
    
    if (cell.isRiverOrSocial) {
        riverPadding = 20;
        riverPreview = 6;
    }

    CGContextRef context = UIGraphicsGetCurrentContext();
    if (cell.isClusterStory) {
        NSString *spacing = [[NSUserDefaults standardUserDefaults] objectForKey:@"feed_list_spacing"];
        BOOL isComfortable = ![spacing isEqualToString:@"compact"];
        CGFloat comfortMargin = isComfortable ? 4 : 0;
        UIColor *backgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) :
            ThemeManager.shared.storyListBackgroundColor;
        UIColor *clusterBackgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xEEF5FD, 0xE7D8C6, 0x38424B, 0x1A1F23) :
            UIColorFromLightSepiaMediumDarkRGB(0xE8F0F8, 0xECDEC9, 0x363C43, 0x101418);
        [backgroundColor set];
        CGContextFillRect(context, r);

        CGFloat clusterIndent = 18.0 + (isHighlighted ? 2.0 : 0);
        CGFloat trailingInset = 10.0;
        CGFloat verticalInset = 0.0;
        CGRect clusterRect = CGRectMake(clusterIndent,
                                        verticalInset,
                                        MAX(r.size.width - clusterIndent - trailingInset, 40.0),
                                        MAX(r.size.height - (verticalInset * 2.0), 1.0));
        // FeedDetailTableCell.m lays out related rows with left-to-right coordinates and mirrors each frame within
        // the row when the story list is right to left.
        BOOL rightToLeft = self.nb_isRightToLeft;
        UIBezierPath *clusterPath = [UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:clusterRect within:r]
                                                               cornerRadius:(isComfortable ? 8.0 : 6.0)];
        [clusterBackgroundColor setFill];
        [clusterPath fill];
        CGContextSaveGState(context);
        [clusterPath addClip];

        UIFontDescriptor *fontDescriptor = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
        UIFont *titleFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:MAX(fontDescriptor.pointSize - 1, 11)];
        UIFont *dateFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:10];
        UIColor *titleColor = cell.isRead ?
            UIColorFromLightSepiaMediumDarkRGB(0x585858, 0x585858, 0x989898, 0x888888) :
            UIColorFromLightSepiaMediumDarkRGB(0x202020, 0x333333, 0xD8D8D8, 0xD0D0D0);
        UIColor *metaColor = cell.isRead ?
            UIColorFromLightSepiaMediumDarkRGB(0x9A9A9A, 0x8B7B6B, 0x7F7F7F, 0x707070) :
            UIColorFromLightSepiaMediumDarkRGB(0x808080, 0x8B7B6B, 0xA0A0A0, 0x8F8F8F);
        if (isHighlighted) {
            titleColor = UIColorFromLightSepiaMediumDarkRGB(0x444444, 0x444444, 0xC6C6C6, 0xBCBCBC);
            metaColor = UIColorFromLightSepiaMediumDarkRGB(0x707070, 0x8B7B6B, 0x8F8F8F, 0x808080);
        }
#if TARGET_OS_MACCATALYST
        if (cell.isRead) {
            titleColor = readTextColor;
            metaColor = readTextColor;
        }
#endif

        NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
        paragraphStyle.lineBreakMode = NSLineBreakByTruncatingTail;
        if (rightToLeft) {
            paragraphStyle.alignment = NSTextAlignmentRight;
        }

        CGFloat feedBarOffset = CGRectGetMinX(clusterRect) + 2.0;
        // FeedDetailTableCell.m draws the feed color bars on the leading edge of the related row.
        CGFloat feedBarDirection = rightToLeft ? -1.0 : 1.0;
        feedBarOffset = [self nb_directionalX:feedBarOffset within:r];
        CGContextSetStrokeColorWithColor(context, cell.feedColorBarTopBorder.CGColor);
        CGContextSetAlpha(context, cell.isRead ? 0.15 : 1.0);
        CGContextSetLineWidth(context, 4.0f);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, feedBarOffset, CGRectGetMinY(clusterRect));
        CGContextAddLineToPoint(context, feedBarOffset, CGRectGetMaxY(clusterRect));
        CGContextStrokePath(context);

        CGContextSetStrokeColorWithColor(context, cell.feedColorBar.CGColor);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, feedBarOffset + 4.0f * feedBarDirection, CGRectGetMinY(clusterRect));
        CGContextAddLineToPoint(context, feedBarOffset + 4.0f * feedBarDirection, CGRectGetMaxY(clusterRect));
        CGContextStrokePath(context);
        CGContextSetAlpha(context, 1.0);

        CGFloat contentY = CGRectGetMinY(clusterRect) + comfortMargin;
        CGFloat contentHeight = CGRectGetHeight(clusterRect) - comfortMargin * 2;
        NSString *indicatorImageName = [StoryClusterDisplayDecision indicatorImageNameForScore:cell.storyScore];
        UIImage *indicatorImage = [UIImage imageNamed:indicatorImageName];
        CGFloat indicatorSize = cell.storyScore == 0 ? 10.0 : 12.0;
        CGFloat indicatorX = CGRectGetMinX(clusterRect) + 11.0;
        CGFloat indicatorY = contentY + (contentHeight - indicatorSize) / 2.0;
        [indicatorImage drawInRect:[self nb_directionalRect:CGRectMake(indicatorX, indicatorY, indicatorSize, indicatorSize) within:r]
                         blendMode:0
                             alpha:(cell.isRead ? 0.15 : 1.0)];

        UIImage *favicon = [cell roundedSiteFaviconImage];
        CGFloat faviconY = contentY + (contentHeight - 16.0) / 2.0;
        [favicon drawInRect:[self nb_directionalRect:CGRectMake(CGRectGetMinX(clusterRect) + 26.0, faviconY, 16.0, 16.0) within:r]
                  blendMode:0
                      alpha:(cell.isRead ? 0.4f : 1.0f)];

        NSString *dateText = cell.storyDate ?: @"";
        CGSize dateSize = [dateText sizeWithAttributes:@{NSFontAttributeName: dateFont}];
#if TARGET_OS_MACCATALYST
        // FeedDetailTableCell.m preserves the existing related-row date allocation and adjacent image/badge positions.
        dateFont = [UIFont fontWithName:@"WhitneySSm-Book" size:10];
#endif
        CGFloat rightPadding = 12.0;
        CGFloat dateX = CGRectGetMaxX(clusterRect) - rightPadding - dateSize.width;
        CGFloat titleRightEdge = dateX - 8.0;
        CGRect imageFrame = CGRectZero;
        BOOL hasCachedImage = NO;

        id cachedImage = [appDelegate cachedImageForStoryHash:cell.storyHash];
        if (cachedImage && cachedImage != [NSNull null]) {
            imageFrame = CGRectMake(dateX - 30.0, contentY + (contentHeight - 24.0) / 2.0, 24.0, 24.0);
            hasCachedImage = YES;
            titleRightEdge = CGRectGetMinX(imageFrame) - 8.0;

            CGContextSaveGState(context);
            CGRect drawnImageFrame = [self nb_directionalRect:imageFrame within:r];
            [[UIBezierPath bezierPathWithRoundedRect:drawnImageFrame cornerRadius:4] addClip];
            UIImage *cachedStoryImage = (UIImage *)cachedImage;
            CGFloat aspect = cachedStoryImage.size.width / cachedStoryImage.size.height;
            CGRect drawingFrame = imageFrame;
            if (imageFrame.size.width / aspect > imageFrame.size.height) {
                CGFloat height = imageFrame.size.width / aspect;
                drawingFrame = CGRectMake(imageFrame.origin.x,
                                          imageFrame.origin.y + ((imageFrame.size.height - height) / 2.0),
                                          imageFrame.size.width,
                                          height);
            } else {
                CGFloat width = imageFrame.size.height * aspect;
                drawingFrame = CGRectMake(imageFrame.origin.x + ((imageFrame.size.width - width) / 2.0),
                                          imageFrame.origin.y,
                                          width,
                                          imageFrame.size.height);
            }

            CGContextClipToRect(context, drawnImageFrame);
            [cachedStoryImage drawInRect:[self nb_directionalRect:drawingFrame within:r] blendMode:kCGBlendModeNormal alpha:(cell.isRead ? 0.55 : 1.0)];
            CGContextRestoreGState(context);
        }

        CGFloat titleX = CGRectGetMinX(clusterRect) + 50.0;
        CGRect badgeFrame = CGRectZero;
        NSString *badgeText = [[StoryClusterDisplayDecision clusterTierBadgeTextForValue:cell.clusterTier]
            stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
        if (badgeText.length) {
            UIFont *badgeFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:9];
            if (!badgeFont) {
                badgeFont = [UIFont systemFontOfSize:9 weight:UIFontWeightSemibold];
            }
            NSDictionary *badgeAttributes = @{
                NSFontAttributeName: badgeFont,
                NSKernAttributeName: @0.45
            };
            CGSize badgeTextSize = [badgeText sizeWithAttributes:badgeAttributes];
            CGFloat badgeWidth = ceil(badgeTextSize.width) + 14.0;
            CGFloat badgeHeight = 16.0;
            CGFloat badgeMaxX = hasCachedImage ? CGRectGetMinX(imageFrame) - 6.0 : dateX - 8.0;
            CGFloat minimumTitleWidth = 48.0;
            if ((badgeMaxX - badgeWidth) - titleX >= minimumTitleWidth) {
                badgeFrame = CGRectMake(badgeMaxX - badgeWidth,
                                        contentY + (contentHeight - badgeHeight) / 2.0,
                                        badgeWidth,
                                        badgeHeight);
                titleRightEdge = CGRectGetMinX(badgeFrame) - 8.0;
            }
        }

        CGRect titleFrame = CGRectMake(titleX,
                                       contentY + (contentHeight - titleFont.lineHeight) / 2.0 - 1.0,
                                       MAX(titleRightEdge - titleX, 40.0),
                                       ceil(titleFont.lineHeight));
        [cell.storyTitle drawWithRect:[self nb_directionalRect:titleFrame within:r]
                              options:NSStringDrawingTruncatesLastVisibleLine|NSStringDrawingUsesLineFragmentOrigin
                           attributes:@{NSFontAttributeName: titleFont,
                                        NSForegroundColorAttributeName: titleColor,
                                        NSParagraphStyleAttributeName: paragraphStyle}
                              context:nil];

        if (!CGRectIsEmpty(badgeFrame)) {
            UIColor *badgeColor = [[self clusterTierBadgeColorForTier:cell.clusterTier]
                                   colorWithAlphaComponent:(cell.isRead ? 0.45 : 1.0)];
            badgeFrame = [self nb_directionalRect:badgeFrame within:r];
            UIBezierPath *badgePath = [UIBezierPath bezierPathWithRoundedRect:badgeFrame
                                                                 cornerRadius:(CGRectGetHeight(badgeFrame) / 2.0)];
            CGContextSaveGState(context);
            CGContextSetStrokeColorWithColor(context, badgeColor.CGColor);
            CGContextSetLineWidth(context, 1.0);
            [badgePath stroke];

            UIFont *badgeFont = [UIFont fontWithName:@"WhitneySSm-Medium" size:9];
            if (!badgeFont) {
                badgeFont = [UIFont systemFontOfSize:9 weight:UIFontWeightSemibold];
            }
            NSDictionary *badgeAttributes = @{
                NSFontAttributeName: badgeFont,
                NSForegroundColorAttributeName: badgeColor,
                NSKernAttributeName: @0.45
            };
            CGSize badgeTextSize = [badgeText sizeWithAttributes:badgeAttributes];
            CGRect badgeTextFrame = CGRectMake(CGRectGetMidX(badgeFrame) - (badgeTextSize.width / 2.0),
                                               CGRectGetMidY(badgeFrame) - (badgeFont.lineHeight / 2.0) - 0.5,
                                               badgeTextSize.width,
                                               ceil(badgeFont.lineHeight));
            [badgeText drawInRect:badgeTextFrame withAttributes:badgeAttributes];
            CGContextRestoreGState(context);
        }

        CGRect dateFrame = CGRectMake(dateX,
                                      contentY + (contentHeight - dateFont.lineHeight) / 2.0,
                                      dateSize.width,
                                      ceil(dateFont.lineHeight));
        [dateText drawInRect:[self nb_directionalRect:dateFrame within:r]
              withAttributes:@{NSFontAttributeName: dateFont,
                               NSForegroundColorAttributeName: metaColor}];

        CGContextRestoreGState(context);

        return;
    }
    
    NSString *preview = [[NSUserDefaults standardUserDefaults] stringForKey:@"story_list_preview_images_size"];
    BOOL isPreviewShown = ![preview isEqualToString:@"none"];
    BOOL isSmall = [preview isEqualToString:@"small"] || [preview isEqualToString:@"small_left"] || [preview isEqualToString:@"small_right"];
    BOOL isLeft = [preview isEqualToString:@"small_left"] || [preview isEqualToString:@"large_left"];
    NSString *spacing = [[NSUserDefaults standardUserDefaults] objectForKey:@"feed_list_spacing"];
    BOOL isComfortable = ![spacing isEqualToString:@"compact"];
    
    CGRect rect = CGRectInset(r, 12, 12);
    CGFloat comfortMargin = isComfortable ? 10 : 0;
    
    riverPadding += comfortMargin;
    riverPreview += comfortMargin;
    
    CGFloat previewHorizMargin = isSmall ? 14 : 0;
    CGFloat previewVertMargin = isSmall ? 46 : 0;
    CGFloat imageWidth = isSmall ? 60 : 80;
    CGFloat imageHeight = r.size.height - previewVertMargin;
    CGFloat leftOffset = isLeft ? imageWidth : 0;
    CGFloat leftMargin = leftOffset + 34;
    CGFloat topMargin = isSmall ? riverPreview : 0;
    
    if (isLeft) {
        leftMargin += previewHorizMargin;
        rect.origin.x += (leftOffset + previewHorizMargin);
        rect.size.width -= (leftOffset + previewHorizMargin);
    } else {
        rect.size.width -= previewHorizMargin;
    }
    
    if (isHighlighted) {
        leftMargin += 2;
    }
    
    rect.size.width -= 18; // Scrollbar padding
    CGRect dateRect = rect;
    
    UIColor *backgroundColor;
    if (cell.isDailyBriefingSummary) {
        backgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xDCEAF8, 0xE9DCCB, 0x38414A, 0x30363E) :
            UIColorFromLightSepiaMediumDarkRGB(0xEAF3FC, 0xF1E6D7, 0x30363E, 0x232830);
    } else {
        backgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) :
            ThemeManager.shared.storyListBackgroundColor;
    }
    [backgroundColor set];
    
    CGContextFillRect(context, r);
    
    // FeedDetailTableCell.m lays out story rows with left-to-right coordinates and mirrors each frame within the
    // row when the story list is right to left, so the feed bar, indicator and favicon lead and the thumbnail trails.
    BOOL rightToLeft = self.nb_isRightToLeft;
    BOOL hasCachedImageForLayout = NO;
    if (cell.storyHash && isPreviewShown) {
        CGRect imageFrame = CGRectMake(r.size.width - imageWidth - previewHorizMargin, topMargin,
                                       imageWidth, imageHeight);
        
        if (isLeft) {
            imageFrame.origin.x = previewHorizMargin + 2;
            
            if (isHighlighted) {
                imageFrame.origin.x += 2;
            }
        } else {
            if (isHighlighted) {
                imageFrame.origin.x -= 2;
            }
        }
        
        UIImage *cachedImage = [appDelegate cachedImageForStoryHash:cell.storyHash];
        
        if (cachedImage && ![cachedImage isKindOfClass:[NSNull class]]) {
            hasCachedImageForLayout = YES;
//            NSLog(@"Found cached image: %@", cell.storyTitle);
            CGContextRef context = UIGraphicsGetCurrentContext();
            CGContextSaveGState(context);
            CGRect drawnImageFrame = [self nb_directionalRect:imageFrame within:r];
            
            if (isSmall) {
                [[UIBezierPath bezierPathWithRoundedRect:drawnImageFrame cornerRadius:8] addClip];
            }
            
            CGFloat alpha = 1.0f;
            if (isHighlighted) {
                alpha = cell.isRead ? 0.5f : 0.85f;
            } else if (cell.isRead) {
                alpha = 0.34f;
            }
            
            CGFloat aspect = cachedImage.size.width / cachedImage.size.height;
            CGRect drawingFrame;
            
            if (imageFrame.size.width / aspect > imageFrame.size.height) {
                CGFloat height = imageFrame.size.width / aspect;
                
                drawingFrame = CGRectMake(imageFrame.origin.x, imageFrame.origin.y + ((imageFrame.size.height - height) / 2), imageFrame.size.width, height);
            } else {
                CGFloat width = imageFrame.size.height * aspect;
                
                drawingFrame = CGRectMake(imageFrame.origin.x + ((imageFrame.size.width - width) / 2), imageFrame.origin.y, width, imageFrame.size.height);
            }
            
            CGContextClipToRect(context, drawnImageFrame);
            
            CFTimeInterval imageDrawStarted = [ReaderPerformance start];
            [cachedImage drawInRect:[self nb_directionalRect:drawingFrame within:r] blendMode:0 alpha:alpha];
            if (imageDrawStarted > 0) [ReaderPerformance finish:@"story.thumbnail.draw" since:imageDrawStarted];
            
            if (!isLeft) {
                rect.size.width -= imageFrame.size.width;
            }
            
            CGContextRestoreGState(context);
            
            BOOL isRoomForDateBelowImage = CGRectGetMaxY(imageFrame) < r.size.height - 10;
            
            if (!isSmall && !isRoomForDateBelowImage) {
                dateRect = rect;
            }
        }
    }
    
    CGFloat feedOffset = isLeft ? 23 : 0;
    UIColor *textColor;
    UIFont *font;
    UIFontDescriptor *fontDescriptor = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    
    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByWordWrapping;
    paragraphStyle.alignment = NSTextAlignmentLeft;
    paragraphStyle.lineHeightMultiple = 0.95f;
    // FeedDetailTableCell.m measures with the left-aligned style FeedDetailObjCViewController.m prefetches and
    // aligns only when drawing: a right-to-left list keeps the feed name on the leading edge and lets the
    // title and preview align by their own script.
    NSMutableParagraphStyle *leadingParagraphStyle = [paragraphStyle mutableCopy];
    leadingParagraphStyle.alignment = self.nb_leadingTextAlignment;
    NSMutableParagraphStyle *contentParagraphStyle = [paragraphStyle mutableCopy];
    contentParagraphStyle.alignment = self.nb_contentTextAlignment;
    
    if (cell.isRiverOrSocial) {
        if (cell.isRead) {
            font = [UIFont fontWithName:@"WhitneySSm-Book" size:fontDescriptor.pointSize];
            textColor = UIColorFromLightSepiaMediumDarkRGB(0x808080, 0x808080, 0xB0B0B0, 0x707070);
        } else {
            UIFontDescriptor *boldFontDescriptor = [fontDescriptor fontDescriptorWithSymbolicTraits: UIFontDescriptorTraitBold];
            font = [UIFont fontWithName:@"WhitneySSm-Medium" size:boldFontDescriptor.pointSize];
            textColor = UIColorFromLightSepiaMediumDarkRGB(0x606060, 0x606060, 0xD0D0D0, 0x909090);
        }
        if (isHighlighted) {
            textColor = UIColorFromLightSepiaMediumDarkRGB(0x686868, 0x686868, 0xA0A0A0, 0x808080);
        }
#if TARGET_OS_MACCATALYST
        textColor = headingTextColor;
#endif
        
        NSInteger siteTitleY = (20 + comfortMargin - font.pointSize/2)/2;
        [cell.siteTitle drawInRect:[self nb_directionalRect:CGRectMake(leftMargin - feedOffset + 24, siteTitleY, rect.size.width - 20, 20) within:r]
                    withAttributes:@{NSFontAttributeName: font,
                                     NSForegroundColorAttributeName: textColor,
                                     NSParagraphStyleAttributeName: leadingParagraphStyle}];
        
        CFTimeInterval faviconDrawStarted = [ReaderPerformance start];
        UIImage *siteIcon = [cell roundedSiteFaviconImage];
        [siteIcon drawInRect:[self nb_directionalRect:CGRectMake(leftMargin - feedOffset, siteTitleY, 16.0, 16.0) within:r]
                   blendMode:0
                       alpha:(cell.isRead ? 0.25f : 1.0f)];
        if (faviconDrawStarted > 0) [ReaderPerformance finish:@"story.favicon.draw" since:faviconDrawStarted];
    }
    
    // story title
    UIFontDescriptor *boldFontDescriptor = [fontDescriptor fontDescriptorWithSymbolicTraits: UIFontDescriptorTraitBold];
    font = [UIFont fontWithName:@"WhitneySSm-Medium" size:boldFontDescriptor.pointSize + 1];
    if (cell.isRead) {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0x585858, 0x585858, 0x989898, 0x888888);
    } else {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0x111111, 0x333333, 0xD0D0D0, 0xCCCCCC);
    }
    if (isHighlighted) {
        textColor = UIColorFromLightDarkRGB(0x686868, 0xA0A0A0);
    }
#if TARGET_OS_MACCATALYST
    textColor = headingTextColor;
#endif
    [self updateRegularLayoutCacheWithBounds:r
                                 contentRect:rect
                              fontDescriptor:fontDescriptor
                              paragraphStyle:paragraphStyle
                               comfortMargin:comfortMargin
                                riverPadding:riverPadding
                              hasCachedImage:hasCachedImageForLayout];

    CGSize theSize = self.cachedRegularTitleSize;
    CGFloat contentGap = self.cachedRegularContentGap;

    int storyTitleY = 14 + riverPadding;
    if (cell.isShort) {
        storyTitleY = 14 + riverPadding - (theSize.height/font.pointSize*2);
    }
    if (cell.storyContent && cell.storyContent.length > 0) {
        CGFloat topEdge = cell.isRiverOrSocial ? riverPadding : 0;
        storyTitleY = (int)(topEdge + contentGap);
    } else if (!cell.storyContent && cell.isRiverOrSocial) {
        CGFloat dateY = r.size.height - 18 - comfortMargin;
        CGFloat centeredY = riverPadding + (dateY - riverPadding - theSize.height) / 2;
        storyTitleY = (int)MAX(centeredY, riverPadding);
    }
    int storyTitleX = leftMargin;
    if (cell.isSaved) {
        UIImage *savedIcon = [UIImage imageNamed:@"saved-stories"];
        [savedIcon drawInRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyTitleY - 1, 16, 16) within:r] blendMode:0 alpha:1];
        storyTitleX += 22;
    }
    if (cell.isShared) {
        UIImage *savedIcon = [UIImage imageNamed:@"menu_icn_share"];
        [savedIcon drawInRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyTitleY - 1, 16, 16) within:r] blendMode:0 alpha:1];
        storyTitleX += 22;
    }
    // FeedDetailTableCell.m marks a story the reader said More like this or Less like this about, beside the saved
    // and shared marks (RelevancePress.swift).
    if (cell.relevanceVote != 0) {
        UIImage *pressIcon = [[UIImage systemImageNamed:cell.relevanceVote > 0 ? @"arrow.up.circle.fill" : @"arrow.down.circle.fill"]
                              imageWithTintColor:UIColorFromLightSepiaMediumDarkRGB(0x6F7A86, 0x8B7B6B, 0xB5BCC4, 0xA4ABB3)
                              renderingMode:UIImageRenderingModeAlwaysOriginal];
        [pressIcon drawInRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyTitleY - 1, 16, 16) within:r] blendMode:0 alpha:1];
        storyTitleX += 22;
    }
    CGRect storyTitleFrame = CGRectMake(storyTitleX, storyTitleY,
                                        rect.size.width - storyTitleX + leftMargin, theSize.height);
    CFTimeInterval titleDrawStarted = [ReaderPerformance start];
    [cell.storyTitle drawWithRect:[self nb_directionalRect:storyTitleFrame within:r]
                          options:NSStringDrawingTruncatesLastVisibleLine|NSStringDrawingUsesLineFragmentOrigin
                       attributes:@{NSFontAttributeName: font,
                                    NSForegroundColorAttributeName: textColor,
                                    NSParagraphStyleAttributeName: contentParagraphStyle}
                          context:nil];
    if (titleDrawStarted > 0) [ReaderPerformance finish:@"story.title.draw" since:titleDrawStarted];
    
//    CGContextStrokeRect(context, storyTitleFrame);
    
    if (cell.isRead) {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0xB8B8B8, 0xB8B8B8, 0xA0A0A0, 0x707070);
        font = [UIFont fontWithName:@"WhitneySSm-Book" size:fontDescriptor.pointSize - 1];
    } else {
        textColor = UIColorFromLightSepiaMediumDarkRGB(0x404040, 0x404040, 0xC0C0C0, 0xB0B0B0);
        font = [UIFont fontWithName:@"WhitneySSm-Book" size:fontDescriptor.pointSize - 1];
    }
    if (isHighlighted) {
        if (cell.isRead) {
            textColor = UIColorFromLightSepiaMediumDarkRGB(0xB8B8B8, 0xB8B8B8, 0xA0A0A0, 0x707070);
        } else {
            textColor = UIColorFromLightSepiaMediumDarkRGB(0x888785, 0x686868, 0xA9A9A9, 0x989898);
        }
    }
    
    if (cell.storyContent) {
        CGSize contentSize = self.cachedRegularContentSize;

        // Equal spacing: center content between title bottom and date
        CGFloat bottomOfTitle = storyTitleY + theSize.height;
        CGFloat dateY = r.size.height - 18 - comfortMargin;
        int storyContentY = (int)(bottomOfTitle + (dateY - bottomOfTitle - contentSize.height) / 2);

        CFTimeInterval previewDrawStarted = [ReaderPerformance start];
        [cell.storyContent
         drawWithRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyContentY,
                                                          rect.size.width - storyTitleX + leftMargin, contentSize.height) within:r]
         options:NSStringDrawingTruncatesLastVisibleLine|NSStringDrawingUsesLineFragmentOrigin
         attributes:@{NSFontAttributeName: font,
                      NSForegroundColorAttributeName: textColor,
                      NSParagraphStyleAttributeName: contentParagraphStyle}
         context:nil];
        if (previewDrawStarted > 0) [ReaderPerformance finish:@"story.preview.draw" since:previewDrawStarted];
        
//        CGContextStrokeRect(context, CGRectMake(storyTitleX, storyContentY,
//                                                rect.size.width - storyTitleX + leftMargin, contentSize.height));
    }
    
    // story date
    BOOL hasTeamSummary = cell.teamStorySummary.length > 0;
    int storyAuthorDateY = r.size.height - (hasTeamSummary ? 34 : 18) - comfortMargin;
    
#if TARGET_OS_MACCATALYST
    font = [UIFont fontWithName:@"WhitneySSm-Book" size:11];
#else
    font = [UIFont fontWithName:@"WhitneySSm-Medium" size:11];
#endif
    // Story author and date
    NSString *date = cell.storyDate ?: [Utilities formatShortDateFromTimestamp:cell.storyTimestamp];
    NSString *author = cell.storyAuthor.length > 0 ? [NSString stringWithFormat:@" · %@", cell.storyAuthor] : @"";
    paragraphStyle.alignment = NSTextAlignmentLeft;
    // FeedDetailTableCell.m orders the date before the author in the interface's direction.
    leadingParagraphStyle.baseWritingDirection = self.nb_interfaceWritingDirection;
    if (cell.teamReadText.length) {
        // FeedDetailTableCell.m puts who on the team read the story right after its date, so the line stays one line
        // and a long author is the part that gives way (TeamReading.swift).
        NSDictionary *dateAttributes = @{NSFontAttributeName: font, NSForegroundColorAttributeName: textColor};
        CGFloat lineWidth = dateRect.size.width - 12;
        CGFloat dateWidth = MIN(ceil([date sizeWithAttributes:dateAttributes].width), lineWidth);
        [date drawInRect:[self nb_directionalRect:CGRectMake(leftMargin, storyAuthorDateY, dateWidth, 15.0) within:r]
          withAttributes:dateAttributes];
        NSAttributedString *pill = [TeamStoryList pillAttributedText:cell.teamReadText isReceipts:cell.teamReadIsReceipts font:font];
        CGFloat pillTextWidth = ceil(pill.size.width);
        CGFloat pillX = leftMargin + dateWidth + 6;
        CGFloat pillWidth = MIN(pillTextWidth + 12, MAX(0, leftMargin + lineWidth - pillX));
        if (pillWidth > 12) {
            CGRect pillRect = [self nb_directionalRect:CGRectMake(pillX, storyAuthorDateY - 1.5, pillWidth, 15.0) within:r];
            CGContextSaveGState(context);
            if (cell.isRead) CGContextSetAlpha(context, 0.75);
            [[TeamStoryList pillBackgroundColor] setFill];
            [[UIBezierPath bezierPathWithRoundedRect:pillRect cornerRadius:7.5] fill];
            [pill drawWithRect:[self nb_directionalRect:CGRectMake(pillX + 6, storyAuthorDateY - 0.5, pillWidth - 12, 15.0) within:r]
                       options:NSStringDrawingTruncatesLastVisibleLine | NSStringDrawingUsesLineFragmentOrigin context:nil];
            CGContextRestoreGState(context);
        }
        CGFloat authorX = pillX + pillWidth + 2;
        if (author.length && authorX < leftMargin + lineWidth - 12) {
            NSMutableParagraphStyle *authorStyle = [(rightToLeft ? leadingParagraphStyle : paragraphStyle) mutableCopy];
            authorStyle.lineBreakMode = NSLineBreakByTruncatingTail;
            [author drawInRect:[self nb_directionalRect:CGRectMake(authorX, storyAuthorDateY, leftMargin + lineWidth - authorX, 15.0) within:r]
                withAttributes:@{NSFontAttributeName: font,
                                 NSForegroundColorAttributeName: textColor,
                                 NSParagraphStyleAttributeName: authorStyle}];
        }
    } else {
        [[NSString stringWithFormat:@"%@%@", date, author]
         drawInRect:[self nb_directionalRect:CGRectMake(leftMargin, storyAuthorDateY, dateRect.size.width - 12, 15.0) within:r]
         withAttributes:@{NSFontAttributeName: font,
                          NSForegroundColorAttributeName: textColor,
                          NSParagraphStyleAttributeName: rightToLeft ? leadingParagraphStyle : paragraphStyle}];
    }
    if (hasTeamSummary) {
        // FeedDetailTableCell.m draws the quiet one-line team story state right under the date line (TeamStoryActions.swift).
        CGContextSaveGState(context);
        if (cell.isRead || cell.teamStoryIgnored) CGContextSetAlpha(context, 0.72);
        [cell.teamStorySummary drawWithRect:[self nb_directionalRect:CGRectMake(leftMargin, storyAuthorDateY + 16, dateRect.size.width - 12, 15.0) within:r]
                                    options:NSStringDrawingTruncatesLastVisibleLine | NSStringDrawingUsesLineFragmentOrigin
                                    context:nil];
        CGContextRestoreGState(context);
    }
    
    // feed bar
    CGFloat feedBarOffset = isHighlighted ? 2 : 0;
    // FeedDetailTableCell.m draws the feed color bars on the leading edge.
    CGFloat outerFeedBarX = [self nb_directionalX:2.0f + feedBarOffset within:r];
    CGFloat innerFeedBarX = [self nb_directionalX:6.0f + feedBarOffset within:r];
    CGContextSetStrokeColor(context, CGColorGetComponents([cell.feedColorBarTopBorder CGColor]));
    if (cell.isRead) {
        CGContextSetAlpha(context, 0.15);
    }
    CGContextSetLineWidth(context, 4.0f);
    CGContextBeginPath(context);
    CGContextMoveToPoint(context, outerFeedBarX, 0);
    CGContextAddLineToPoint(context, outerFeedBarX, cell.frame.size.height);
    CGContextStrokePath(context);
    
    CGContextSetStrokeColor(context, CGColorGetComponents([cell.feedColorBar CGColor]));
    CGContextBeginPath(context);
    CGContextMoveToPoint(context, innerFeedBarX, 0);
    CGContextAddLineToPoint(context, innerFeedBarX, cell.frame.size.height);
    CGContextStrokePath(context);
    
    // reset for borders
    UIColor *white = UIColorFromRGB(0xffffff);
    CGContextSetAlpha(context, 1.0);
    if (isHighlighted) {
        // top border
        CGContextSetStrokeColor(context, CGColorGetComponents([white CGColor]));
        
        CGContextSetLineWidth(context, 1.0f);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, 0, 0.5f);
        CGContextAddLineToPoint(context, cell.bounds.size.width, 0.5f);
        CGContextStrokePath(context);
        
        CGFloat lineWidth = 0.5f;
        CGContextSetLineWidth(context, lineWidth);
        UIColor *blue = UIColorFromRGB(0xDFDDCF);
        
        CGContextSetStrokeColor(context, CGColorGetComponents([blue CGColor]));
        
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, 0, 1.0f + 0.5f*lineWidth);
        CGContextAddLineToPoint(context, cell.bounds.size.width, 1.0f + 0.5f*lineWidth);
        CGContextStrokePath(context);
        
        // bottom border
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, 0, cell.bounds.size.height - .5f*lineWidth);
        CGContextAddLineToPoint(context, cell.bounds.size.width, cell.bounds.size.height - .5f*lineWidth);
        CGContextStrokePath(context);
        
        // Rounded frame
        UIColor *borderColor = UIColorFromLightDarkRGB(0xeeeeee, 0x0);
        CGContextSaveGState(context);
        CGContextSetLineWidth(context, 7);
        CGContextSetStrokeColorWithColor(context, borderColor.CGColor);
        UIBezierPath *path = [UIBezierPath bezierPathWithRoundedRect:r cornerRadius:8];
        CGContextAddPath(context, path.CGPath);
        CGContextDrawPath(context, kCGPathStroke);
        CGContextRestoreGState(context);
    }
    
    // story indicator
    CGFloat storyIndicatorBase = isLeft ? rect.origin.x + 2 : 15;
    CGFloat storyIndicatorX = storyIndicatorBase + (isHighlighted ? 2 : 0);
    CGFloat storyIndicatorY = storyTitleFrame.origin.y + (fontDescriptor.pointSize / 2);
    
    CFTimeInterval indicatorDrawStarted = [ReaderPerformance start];
    UIImage *unreadIcon;
    CGFloat size = 12;
    if (cell.storyScore == -1) {
        unreadIcon = [UIImage imageNamed:@"indicator-hidden"];
    } else if (cell.storyScore == 1) {
        unreadIcon = [UIImage imageNamed:@"indicator-focus"];
    } else {
        unreadIcon = [UIImage imageNamed:@"indicator-unread"];
        size = 10;
    }
    
    [unreadIcon drawInRect:[self nb_directionalRect:CGRectMake(storyIndicatorX, storyIndicatorY - (size / 2) + 1, size, size) within:r] blendMode:0 alpha:(cell.isRead ? .15 : 1)];
    if (indicatorDrawStarted > 0) [ReaderPerformance finish:@"story.indicator.draw" since:indicatorDrawStarted];
}

@end
