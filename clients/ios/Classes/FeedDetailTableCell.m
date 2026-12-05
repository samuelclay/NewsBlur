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
static NSMutableDictionary<NSString *, UIImage *> *preparedCellIcons = nil;

// FeedDetailTableCell.m rasterizes small SVG/asset-catalog icons once at their exact drawn point size
// so Core Graphics does not decompress 450x450 Deepmap2/LZFSE tiles and downsample them on every row draw.
static UIImage *NBPreparedCellIcon(NSString *name, CGSize pointSize, UITraitCollection *traits) {
    if (!name.length || pointSize.width <= 0 || pointSize.height <= 0) return nil;
    CGFloat scale = traits.displayScale > 0 ? traits.displayScale : UIScreen.mainScreen.scale;
    NSString *theme = ThemeManager.shared.effectiveTheme ?: @"";
    NSString *key = [NSString stringWithFormat:@"%@|%.1fx%.1f|%.1f|%ld|%@",
                     name, pointSize.width, pointSize.height, scale, (long)traits.userInterfaceStyle, theme];
    if (!preparedCellIcons) {
        preparedCellIcons = [NSMutableDictionary dictionary];
    }
    UIImage *cached = preparedCellIcons[key];
    if (cached) return cached;
    UIImage *source = [UIImage imageNamed:name inBundle:nil compatibleWithTraitCollection:traits] ?: [UIImage imageNamed:name];
    if (!source) return nil;
    UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat preferredFormat];
    format.scale = scale;
    format.opaque = NO;
    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:pointSize format:format];
    UIImage *prepared = [renderer imageWithActions:^(__unused UIGraphicsImageRendererContext *rendererContext) {
        [source drawInRect:CGRectMake(0, 0, pointSize.width, pointSize.height)];
    }];
    if (preparedCellIcons.count > 64) {
        [preparedCellIcons removeAllObjects];
    }
    preparedCellIcons[key] = prepared ?: source;
    return prepared ?: source;
}

@class FeedDetailViewController;

@interface FeedDetailTableCell ()

@property (nonatomic, strong) UIImage *cachedRoundedSiteFavicon;
@property (nonatomic) BOOL siteFaviconPrepared;

- (UIImage *)roundedSiteFaviconImage;

@end

@interface FeedDetailTableCellView ()

@property (nonatomic, strong) StoryTextLayoutRequest *cachedRegularLayoutKey;
@property (nonatomic, strong) StoryTextLayout *cachedRegularLayout;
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
    [output appendFormat:@". %@", self.storyContent ?: [NBLocalization text:@"no content"]];
    
    return output;
}

- (NSString *)accessibilityValue {
    return [NSString stringWithFormat:@"%@, %@",
            self.isRead ? [NBLocalization text:@"Read"] : [NBLocalization text:@"Unread"],
            self.isSaved ? [NBLocalization text:@"Saved"] : [NBLocalization text:@"Unsaved"]];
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
    // FeedDetailTableCell.m: story titles have their own size (ReaderAppearance.swift), apart from the feed list's.
    UIFontDescriptor *fontDescriptor = appDelegate.fontDescriptorTitleSize;
    if (fontDescriptor) return fontDescriptor;
    fontDescriptor = [ReaderAppearance titleFontDescriptorWithTextStyle:textStyle];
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
        contentWidth:contentRect.size.width
        fontPointSize:fontDescriptor.pointSize textSize:cell.textSize shortTitles:cell.isShort
        river:cell.isRiverOrSocial comfortMargin:comfortMargin riverPadding:riverPadding
        hasImage:hasCachedImage read:cell.isRead paragraphStyle:paragraphStyle];
    if ([self.cachedRegularLayoutKey isEqual:request] && self.cachedRegularLayout) {
        // FeedDetailTableCell.m: the same text in a row of another height only moves, it is not measured again.
        self.cachedRegularContentGap = [self.cachedRegularLayout contentGapForBoundsHeight:bounds.size.height];
        return;
    }
    self.cachedRegularLayoutKey = request;

    StoryTextLayout *layout = [cell.storyTextLayoutCache cachedLayoutForRequest:request];
    if (!layout) {
        // FeedDetailTableCell.m preserves immediate text on cold misses or when scrolling outruns prefetch.
        layout = [request measure];
        [cell.storyTextLayoutCache cacheLayout:layout forRequest:request];
    }
    self.cachedRegularTitleSize = layout.titleSize;
    self.cachedRegularContentSize = layout.previewSize;
    self.cachedRegularLayout = layout;
    self.cachedRegularContentGap = [layout contentGapForBoundsHeight:bounds.size.height];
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
        [ReaderAppearance storyColorForKey:@"st_color" read:NO]);
#endif
    // FeedDetailTableCell.m: the byline leads the row only when the Story titles choices (ReaderAppearance.swift)
    // put it above the title; otherwise the title starts the row.
    BOOL isRiver = cell.isRiverOrSocial;
    NSString *metaPlace = [ReaderAppearance storyMetaPlaceWithRiver:isRiver];
    BOOL metaAbove = [metaPlace isEqualToString:@"above"];
    BOOL metaBetween = [metaPlace isEqualToString:@"between"];
    CGFloat riverPadding = metaAbove ? 20 : -10;
    CGFloat riverPreview = metaAbove ? 6 : 4;
    CGFloat readBlend = cell.isRead ? [ReaderAppearance readBlend] : 0;

    CGContextRef context = UIGraphicsGetCurrentContext();
    if (cell.isClusterStory) {
        BOOL isComfortable = ![ReaderAppearance titleSpacingIsCompact];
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
            UIColorFromLightSepiaMediumDarkRGB(0x8A8A8A, 0x8A8A8A, 0x8E8E8E, 0x7A7A7A) :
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
        CGFloat indicatorSize = cell.storyScore == 0 ? 10.0 : 12.0;
        UIImage *indicatorImage = NBPreparedCellIcon(indicatorImageName, CGSizeMake(indicatorSize, indicatorSize), self.traitCollection);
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
    BOOL isComfortable = ![ReaderAppearance titleSpacingIsCompact];
    
    CGRect rect = CGRectInset(r, 12, 12);
    CGFloat comfortMargin = isComfortable ? 10 : 0;
    
    riverPadding += comfortMargin;
    riverPreview += comfortMargin;
    
    // FeedDetailTableCell.m: a square or landscape image (ReaderAppearance.swift) sits inset and centered in the
    // row like the small image; the default runs the height of the row.
    preview = preview ?: @"";
    BOOL isShapedImage = [ReaderAppearance storyImageHeightForStyle:preview] > 0;
    BOOL isInsetImage = isPreviewShown && [ReaderAppearance storyImageIsInsetForStyle:preview];
    CGFloat previewHorizMargin = isInsetImage ? 14 : 0;
    CGFloat previewVertMargin = isSmall ? 46 : 0;
    CGFloat imageWidth = [ReaderAppearance storyImageWidthForStyle:preview];
    CGFloat imageHeight = r.size.height - previewVertMargin;
    CGFloat leftOffset = isLeft ? imageWidth : 0;
    // FeedDetailTableCell.m: without the unread mark the text moves into its column.
    CGFloat dotShift = [ReaderAppearance storyDotShift];
    CGFloat leftMargin = leftOffset + 34 - dotShift;
    CGFloat topMargin = isSmall ? riverPreview : 0;
    if (isShapedImage) {
        imageHeight = MIN([ReaderAppearance storyImageHeightForStyle:preview], MAX(r.size.height - 16, 24));
        topMargin = floor((r.size.height - imageHeight) / 2);
    }
    rect.size.width += dotShift;
    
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
            
            if (isInsetImage) {
                [[UIBezierPath bezierPathWithRoundedRect:drawnImageFrame cornerRadius:(isShapedImage ? 6 : 8)] addClip];
            }
            
            CGFloat alpha = 1.0f;
            if (isHighlighted) {
                alpha = cell.isRead ? 0.5f : 0.85f;
            } else if (cell.isRead) {
                alpha = [ReaderAppearance readAlphaFromFaded:0.34f];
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
            
            if ((!isSmall && !isRoomForDateBelowImage) || isShapedImage) {
                dateRect = rect;
            }
        }
    }
    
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
    NSMutableParagraphStyle *contentParagraphStyle = [paragraphStyle mutableCopy];
    contentParagraphStyle.alignment = self.nb_contentTextAlignment;
    
    // story title
    // FeedDetailTableCell.m: weight, size and color come from the Story titles choices; a read story keeps its
    // own color and moves toward the read color by the chosen read style (ReaderAppearance.swift).
    font = [ReaderAppearance titleFontWithSize:fontDescriptor.pointSize + 1 read:cell.isRead];
    textColor = [ReaderAppearance mixColor:[ReaderAppearance storyColorForKey:@"st_color" read:cell.isRead]
                                 withColor:UIColorFromLightSepiaMediumDarkRGB(0x8A8A8A, 0x8A8A8A, 0x8E8E8E, 0x7A7A7A)
                                    amount:readBlend];
    if (isHighlighted) {
        textColor = UIColorFromLightDarkRGB(0x686868, 0xA0A0A0);
    }
#if TARGET_OS_MACCATALYST
    textColor = cell.isRead ? [ReaderAppearance mixColor:UIColorFromLightSepiaMediumDarkRGB(0x111111, 0x333333, 0xD0D0D0, 0xCCCCCC)
                                               withColor:readTextColor amount:readBlend] : headingTextColor;
#endif
    CGFloat bottomReserve = [ReaderAppearance storyRowBottomReserveWithRiver:isRiver];
    CGFloat betweenReserve = [ReaderAppearance storyRowBetweenReserveWithRiver:isRiver];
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
        CGFloat topEdge = metaAbove ? riverPadding : 0;
        // FeedDetailTableCell.m keeps the title close under a byline that leads the row.
        storyTitleY = (int)(topEdge + (metaAbove ? MIN(contentGap, 6) : contentGap));
    } else if (!cell.storyContent && metaAbove) {
        CGFloat dateY = r.size.height - bottomReserve - comfortMargin;
        CGFloat centeredY = riverPadding + (dateY - riverPadding - theSize.height) / 2;
        storyTitleY = (int)MAX(centeredY, riverPadding);
    }
    int storyTitleX = leftMargin;
    if (cell.isSaved) {
        UIImage *savedIcon = NBPreparedCellIcon(@"saved-stories", CGSizeMake(16, 16), self.traitCollection);
        [savedIcon drawInRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyTitleY - 1, 16, 16) within:r] blendMode:0 alpha:1];
        storyTitleX += 22;
    }
    if (cell.isShared) {
        UIImage *savedIcon = NBPreparedCellIcon(@"menu_icn_share", CGSizeMake(16, 16), self.traitCollection);
        [savedIcon drawInRect:[self nb_directionalRect:CGRectMake(storyTitleX, storyTitleY - 1, 16, 16) within:r] blendMode:0 alpha:1];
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
    
    // FeedDetailTableCell.m: the preview has its own size, color and weight (ReaderAppearance.swift).
    UIColor *readBodyColor = UIColorFromLightSepiaMediumDarkRGB(0xB8B8B8, 0xB8B8B8, 0xA0A0A0, 0x707070);
    UIColor *previewColor = [ReaderAppearance storyColorForKey:@"st_pcolor" read:cell.isRead];
    textColor = [ReaderAppearance mixColor:previewColor withColor:readBodyColor amount:readBlend];
    font = [ReaderAppearance previewFontWithSize:fontDescriptor.pointSize - 1];
    if (isHighlighted) {
        if (cell.isRead) {
            textColor = UIColorFromLightSepiaMediumDarkRGB(0xB8B8B8, 0xB8B8B8, 0xA0A0A0, 0x707070);
        } else {
            textColor = UIColorFromLightSepiaMediumDarkRGB(0x888785, 0x686868, 0xA9A9A9, 0x989898);
        }
    }
    
    if (cell.storyContent) {
        CGSize contentSize = self.cachedRegularContentSize;

        // FeedDetailTableCell.m: the preview follows the title (and a byline under it) closely, as on the web;
        // StoryTextLayoutCache.swift sizes the row to the two together.
        CGFloat bottomOfTitle = storyTitleY + theSize.height + betweenReserve;
        int storyContentY = (int)(bottomOfTitle + StoryTextLayout.previewLead);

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
    
    // FeedDetailTableCell.m: one byline carries the site, author and time, wherever the Story titles choices
    // (ReaderAppearance.swift) place it.
    if (metaPlace.length) {
        UIColor *bylineColor = [ReaderAppearance storyColorForKey:@"st_mcolor" read:cell.isRead];
        UIColor *metaColor = [ReaderAppearance mixColor:bylineColor withColor:readBodyColor amount:readBlend];
        // FeedDetailTableCell.m: a site name in bold is a shade darker than the byline, until the byline's own
        // color (ReaderAppearance.swift) is darker than that.
        UIColor *siteBase = (!cell.isRead && [ReaderAppearance bylineColorIsStrong]) ? bylineColor :
            UIColorFromLightSepiaMediumDarkRGB(0x505050, 0x5A4E42, 0xC8C8C8, 0xA8A8A8);
        UIColor *siteColor = [ReaderAppearance mixColor:siteBase withColor:readBodyColor amount:readBlend];
        if (isHighlighted) {
            metaColor = textColor;
            siteColor = textColor;
        }
        CGFloat metaY = r.size.height - 18 - comfortMargin;
        CGFloat metaX = leftMargin;
        CGFloat metaWidth = dateRect.size.width - 12;
        if (metaAbove) {
            metaY = floor((20 + comfortMargin) / 2) - 2;
            metaX = storyTitleX;
            metaWidth = rect.size.width - storyTitleX + leftMargin;
        } else if (metaBetween) {
            metaY = storyTitleY + theSize.height + 4;
            metaX = storyTitleX;
            metaWidth = rect.size.width - storyTitleX + leftMargin;
        }
        [self drawBylineAt:CGPointMake(metaX, metaY) width:metaWidth within:r
                 metaColor:metaColor siteColor:siteColor];
    }
    paragraphStyle.alignment = NSTextAlignmentLeft;
    
    // feed bar
    // FeedDetailTableCell.m: the site color is a short rounded mark, the full double bar, a hairline or nothing
    // (ReaderAppearance.swift).
    CGFloat feedBarOffset = isHighlighted ? 2 : 0;
    NSString *barStyle = [ReaderAppearance choiceForKey:@"st_bar"];
    CGContextSetAlpha(context, cell.isRead ? [ReaderAppearance readAlphaFromFaded:0.15] : 1.0);
    if ([barStyle isEqualToString:@"bar"]) {
        // FeedDetailTableCell.m draws the feed color bars on the leading edge.
        CGFloat outerFeedBarX = [self nb_directionalX:2.0f + feedBarOffset within:r];
        CGFloat innerFeedBarX = [self nb_directionalX:6.0f + feedBarOffset within:r];
        CGContextSetStrokeColorWithColor(context, cell.feedColorBarTopBorder.CGColor);
        CGContextSetLineWidth(context, 4.0f);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, outerFeedBarX, 0);
        CGContextAddLineToPoint(context, outerFeedBarX, cell.frame.size.height);
        CGContextStrokePath(context);
        
        CGContextSetStrokeColorWithColor(context, cell.feedColorBar.CGColor);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, innerFeedBarX, 0);
        CGContextAddLineToPoint(context, innerFeedBarX, cell.frame.size.height);
        CGContextStrokePath(context);
    } else if ([barStyle isEqualToString:@"hair"]) {
        CGRect hairRect = CGRectMake(3.0 + feedBarOffset, 0, 1.5, cell.frame.size.height);
        CGContextSetFillColorWithColor(context, cell.feedColorBar.CGColor);
        CGContextFillRect(context, [self nb_directionalRect:hairRect within:r]);
    } else if (![barStyle isEqualToString:@"none"]) {
        CGFloat barInset = isComfortable ? 9 : 6;
        CGRect markRect = CGRectMake(4.0 + feedBarOffset, barInset, 3, MAX(cell.frame.size.height - barInset * 2, 6));
        CGContextSetFillColorWithColor(context, cell.feedColorBar.CGColor);
        [[UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:markRect within:r] cornerRadius:1.5] fill];
    }
    
    // reset for borders
    // FeedDetailTableCell.m: a selected row is edged above and below by the same light rule the table draws
    // between rows (ReaderAppearance.swift), one line each, where it used to draw a white line over a shadow.
    CGContextSetAlpha(context, 1.0);
    if (isHighlighted) {
        // top border
        CGFloat lineWidth = 0.5f;
        CGContextSetLineWidth(context, lineWidth);
        CGContextSetStrokeColorWithColor(context, [ReaderAppearance storyRowRuleColor].CGColor);

        CGContextBeginPath(context);
        CGContextMoveToPoint(context, 0, 0.5f*lineWidth);
        CGContextAddLineToPoint(context, cell.bounds.size.width, 0.5f*lineWidth);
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
    if (dotShift > 0) return;
    CGFloat storyIndicatorBase = isLeft ? rect.origin.x + 2 : 15;
    CGFloat storyIndicatorX = storyIndicatorBase + (isHighlighted ? 2 : 0);
    CGFloat storyIndicatorY = storyTitleFrame.origin.y + (fontDescriptor.pointSize / 2);
    
    CFTimeInterval indicatorDrawStarted = [ReaderPerformance start];
    UIImage *unreadIcon;
    CGFloat size = 12;
    if (cell.storyScore == -1) {
        unreadIcon = NBPreparedCellIcon(@"indicator-hidden", CGSizeMake(size, size), self.traitCollection);
    } else if (cell.storyScore == 1) {
        unreadIcon = NBPreparedCellIcon(@"indicator-focus", CGSizeMake(size, size), self.traitCollection);
    } else {
        size = 10;
        unreadIcon = NBPreparedCellIcon(@"indicator-unread", CGSizeMake(size, size), self.traitCollection);
    }
    
    [unreadIcon drawInRect:[self nb_directionalRect:CGRectMake(storyIndicatorX, storyIndicatorY - (size / 2) + 1, size, size) within:r] blendMode:0 alpha:(cell.isRead ? [ReaderAppearance readAlphaFromFaded:0.15] : 1)];
    if (indicatorDrawStarted > 0) [ReaderPerformance finish:@"story.indicator.draw" since:indicatorDrawStarted];
}

// FeedDetailTableCell.m: the byline reads site, author, time. The site appears only where several sites are mixed.
// Its style (ReaderAppearance.swift) makes the site stand out, keeps everything quiet, sets the site in small
// capitals, or moves the time to the trailing edge. The byline's size choice scales its text around the line's
// middle, so the row's measurements (StoryTextLayoutCache.swift) do not depend on it.
- (void)drawBylineAt:(CGPoint)origin width:(CGFloat)width within:(CGRect)r
           metaColor:(UIColor *)metaColor siteColor:(UIColor *)siteColor {
    NSString *style = [ReaderAppearance choiceForKey:@"st_meta"];
    BOOL showSite = cell.isRiverOrSocial && [ReaderAppearance isOn:@"st_site"] && cell.siteTitle.length > 0;
    BOOL showAuthor = [ReaderAppearance isOn:@"st_author"] && cell.storyAuthor.length > 0;
    BOOL showTime = [ReaderAppearance isOn:@"st_time"];
    BOOL timeTrailing = showTime && [style isEqualToString:@"time"];
    BOOL rightToLeft = self.nb_isRightToLeft;
    UIFont *regularFont = [ReaderAppearance bylineFontStrong:NO];
    UIFont *strongFont = [ReaderAppearance bylineFontStrong:YES];
    CGFloat lineHeight = MAX(15.0, ceil(regularFont.lineHeight));
    CGFloat lineY = origin.y - floor((lineHeight - 15.0) / 2);
    NSString *date = showTime ? (cell.storyDate ?: [Utilities formatShortDateFromTimestamp:cell.storyTimestamp]) : nil;
    CGFloat x = origin.x;
    CGFloat remaining = width;

    if (showSite) {
        CFTimeInterval faviconDrawStarted = [ReaderPerformance start];
        UIImage *siteIcon = [cell roundedSiteFaviconImage];
        [siteIcon drawInRect:[self nb_directionalRect:CGRectMake(x, origin.y, 14.0, 14.0) within:r]
                   blendMode:0
                       alpha:(cell.isRead ? [ReaderAppearance readAlphaFromFaded:0.25f] : 1.0f)];
        if (faviconDrawStarted > 0) [ReaderPerformance finish:@"story.favicon.draw" since:faviconDrawStarted];
        x += 20;
        remaining -= 20;
    }

    NSMutableParagraphStyle *lineStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    lineStyle.lineBreakMode = NSLineBreakByTruncatingTail;
    lineStyle.alignment = self.nb_leadingTextAlignment;
    // FeedDetailTableCell.m orders the site, author and time in the interface's direction.
    lineStyle.baseWritingDirection = self.nb_interfaceWritingDirection;
    NSDictionary *regular = @{NSFontAttributeName: regularFont, NSForegroundColorAttributeName: metaColor,
                              NSParagraphStyleAttributeName: lineStyle};

    if (timeTrailing && date.length) {
        CGFloat dateWidth = ceil([date sizeWithAttributes:regular].width);
        NSMutableParagraphStyle *trailingStyle = [lineStyle mutableCopy];
        trailingStyle.alignment = rightToLeft ? NSTextAlignmentLeft : NSTextAlignmentRight;
        NSMutableDictionary *trailing = [regular mutableCopy];
        trailing[NSParagraphStyleAttributeName] = trailingStyle;
        [date drawInRect:[self nb_directionalRect:CGRectMake(x + remaining - dateWidth, lineY, dateWidth, lineHeight) within:r]
          withAttributes:trailing];
        remaining -= dateWidth + 10;
    }

    NSMutableAttributedString *line = [NSMutableAttributedString new];
    NSAttributedString *separator = [[NSAttributedString alloc] initWithString:@" · " attributes:regular];
    if (showSite) {
        NSMutableDictionary *site = [regular mutableCopy];
        NSString *siteTitle = cell.siteTitle;
        if ([style isEqualToString:@"caps"]) {
            siteTitle = [siteTitle localizedUppercaseString];
            site[NSFontAttributeName] = [strongFont fontWithSize:round(strongFont.pointSize * 10 / 11 * 2) / 2];
            site[NSKernAttributeName] = @0.6;
            site[NSForegroundColorAttributeName] = siteColor;
        } else if (![style isEqualToString:@"quiet"]) {
            site[NSFontAttributeName] = strongFont;
            site[NSForegroundColorAttributeName] = siteColor;
        }
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:siteTitle attributes:site]];
    }
    if (showAuthor) {
        if (line.length) [line appendAttributedString:separator];
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:cell.storyAuthor attributes:regular]];
    }
    if (showTime && !timeTrailing && date.length) {
        if (line.length) [line appendAttributedString:separator];
        [line appendAttributedString:[[NSAttributedString alloc] initWithString:date attributes:regular]];
    }
    if (line.length && remaining > 20) {
        [line drawWithRect:[self nb_directionalRect:CGRectMake(x, lineY, remaining, lineHeight) within:r]
                   options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
                   context:nil];
    }
}

@end
