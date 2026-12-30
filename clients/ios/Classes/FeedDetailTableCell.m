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

// FeedDetailTableCell.m prefers a directly assigned cell.storyImage (used by embedded previews like
// DiscoverStoryTitleRowView.swift) before falling back to NewsBlurAppDelegate's story-hash cache.
static UIImage *NBResolvedStoryImage(FeedDetailTableCell *cell, NewsBlurAppDelegate *appDelegate) {
    id candidate = cell.storyImage ?: (cell.storyHash ? [appDelegate cachedImageForStoryHash:cell.storyHash] : nil);
    if (!candidate || candidate == [NSNull null] || ![candidate isKindOfClass:[UIImage class]]) {
        return nil;
    }
    UIImage *image = (UIImage *)candidate;
    return (image.size.width > 0 && image.size.height > 0) ? image : nil;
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
// FeedDetailTableCell.m: the row layout this row is drawn in (StoryRowLayout.swift), "standard" for the rows
// that keep their own shape whatever the reader chose.
@property (nonatomic, copy) NSString *activeRowLayout;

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
        ((FeedDetailTableCellView *)cellContent).cell = self;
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
    UIColor *surface = self.rowBackgroundColor ?: ThemeManager.shared.storyListBackgroundColor;
    if (![self.backgroundColor isEqual:surface]) self.backgroundColor = surface;
    ((FeedDetailTableCellView *)cellContent).cell = self;
    ((FeedDetailTableCellView *)cellContent).storyImage = nil;
    ((FeedDetailTableCellView *)cellContent).appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
    cellContent.frame = rect;
    [cellContent setNeedsDisplay];
}

// FeedDetailTableCell.m: always forward invalidation to cellContent so live style changes
// repaint immediately even when the row's frame does not change.
- (void)setNeedsDisplay {
    [super setNeedsDisplay];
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
        fade.duration = StoryReadFade.duration;
        fade.beginTime = [cellContent.layer convertTime:CACurrentMediaTime() fromLayer:nil];
        fade.timingFunction = [CAMediaTimingFunction functionWithName:kCAMediaTimingFunctionEaseOut];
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
        hasImage:hasCachedImage read:cell.isRead paragraphStyle:paragraphStyle
        layoutActive:(cell.storyTextLayoutCache != nil)];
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

// FeedDetailTableCell.m: draws an image to cover a frame, cropped at its middle. The row layouts
// (StoryRowLayout.swift) use it for the picture under a row's text, across its top or behind it.
- (void)drawImage:(UIImage *)image covering:(CGRect)frame radius:(CGFloat)radius alpha:(CGFloat)alpha {
    if (!image || image.size.height <= 0 || frame.size.width <= 0 || frame.size.height <= 0) return;
    CGContextRef context = UIGraphicsGetCurrentContext();
    CGContextSaveGState(context);
    if (radius > 0) {
        [[UIBezierPath bezierPathWithRoundedRect:frame cornerRadius:radius] addClip];
    } else {
        CGContextClipToRect(context, frame);
    }
    CGFloat aspect = image.size.width / image.size.height;
    CGRect drawingFrame;
    if (frame.size.width / aspect > frame.size.height) {
        CGFloat height = frame.size.width / aspect;
        drawingFrame = CGRectMake(frame.origin.x, frame.origin.y + (frame.size.height - height) / 2, frame.size.width, height);
    } else {
        CGFloat width = frame.size.height * aspect;
        drawingFrame = CGRectMake(frame.origin.x + (frame.size.width - width) / 2, frame.origin.y, width, frame.size.height);
    }
    [image drawInRect:drawingFrame blendMode:kCGBlendModeNormal alpha:alpha];
    CGContextRestoreGState(context);
}

- (UIColor *)clusterTierBadgeColorForTier:(NSString *)clusterTier {
    NSString *normalizedTier = [StoryClusterDisplayDecision normalizedClusterTierValue:clusterTier];
    if ([normalizedTier isEqualToString:@"title"]) {
        return UIColorFromLightSepiaMediumDarkRGB(0x5A8C6A, 0x6E865F, 0x7DC99A, 0x7DC99A);
    }

    return UIColorFromLightSepiaMediumDarkRGB(0xA88246, 0x9B7540, 0xD2A76B, 0xD2A76B);
}

typedef NS_ENUM(NSInteger, NBBylineParts) {
    NBBylinePartsAll = 0,
    NBBylinePartsSiteOnly = 1,
    NBBylinePartsAuthorAndTimeOnly = 2,
};

- (void)drawRect:(CGRect)r {
    if (!cell) {
        return;
    }
    
    BOOL isHighlighted = cell.highlighted || cell.selected;
    // FeedDetailTableCell.m: the byline leads the row when Story titles choices (ReaderAppearance.swift)
    // put it above the title, or in Split mode when the river site header leads above the title.
    BOOL isRiver = cell.isRiverOrSocial;
    BOOL layoutActive = cell.storyTextLayoutCache != nil;
    NSString *metaPlace = [ReaderAppearance storyMetaPlaceWithRiver:isRiver layoutActive:layoutActive];
    BOOL metaAbove = [metaPlace isEqualToString:@"above"];
    BOOL metaBetween = [metaPlace isEqualToString:@"between"];
    BOOL metaSplit = [metaPlace isEqualToString:@"split"];
    BOOL splitHasTop = metaSplit && [ReaderAppearance storyRowHasTopBylineWithRiver:isRiver layoutActive:layoutActive];
    BOOL hasTopByline = metaAbove || splitHasTop;
    CGFloat riverPadding = hasTopByline ? 20 : -10;
    CGFloat riverPreview = hasTopByline ? 6 : 4;

    CGContextRef context = UIGraphicsGetCurrentContext();
    if (cell.isClusterStory) {
        BOOL isComfortable = ![ReaderAppearance titleSpacingIsCompact];
        CGFloat comfortMargin = isComfortable ? 4 : 0;
        UIColor *clusterBaseSurface = cell.rowBackgroundColor ?: ThemeManager.shared.storyListBackgroundColor;
        UIColor *backgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) :
            clusterBaseSurface;
        UIColor *clusterBackgroundColor = isHighlighted ?
            UIColorFromLightSepiaMediumDarkRGB(0xEEF5FD, 0xE7D8C6, 0x38424B, 0x1A1F23) :
            UIColorFromLightSepiaMediumDarkRGB(0xE8F0F8, 0xECDEC9, 0x363C43, 0x101418);
        [backgroundColor set];
        CGContextFillRect(context, r);

        BOOL dimReadRow = cell.isRead && ReaderAppearance.readOpacity < 0.999;
        if (dimReadRow) {
            CGContextSaveGState(context);
            CGContextSetAlpha(context, ReaderAppearance.readOpacity);
            CGContextBeginTransparencyLayer(context, NULL);
        }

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
        UIColor *titleColor = [ReaderAppearance storyColorForKey:@"st_color" read:NO background:clusterBackgroundColor];
        UIColor *metaColor = [ReaderAppearance storyColorForKey:@"st_mcolor" read:NO background:clusterBackgroundColor];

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

        CGFloat contentY = CGRectGetMinY(clusterRect) + comfortMargin;
        CGFloat contentHeight = CGRectGetHeight(clusterRect) - comfortMargin * 2;
        NSString *indicatorImageName = [StoryClusterDisplayDecision indicatorImageNameForScore:cell.storyScore];
        CGFloat indicatorSize = cell.storyScore == 0 ? 10.0 : 12.0;
        UIImage *indicatorImage = NBPreparedCellIcon(indicatorImageName, CGSizeMake(indicatorSize, indicatorSize), self.traitCollection);
        CGFloat indicatorX = CGRectGetMinX(clusterRect) + 11.0;
        CGFloat indicatorY = contentY + (contentHeight - indicatorSize) / 2.0;
        [indicatorImage drawInRect:[self nb_directionalRect:CGRectMake(indicatorX, indicatorY, indicatorSize, indicatorSize) within:r]
                         blendMode:0
                             alpha:1.0];

        UIImage *favicon = [cell roundedSiteFaviconImage];
        CGFloat faviconY = contentY + (contentHeight - 16.0) / 2.0;
        [favicon drawInRect:[self nb_directionalRect:CGRectMake(CGRectGetMinX(clusterRect) + 26.0, faviconY, 16.0, 16.0) within:r]
                  blendMode:0
                      alpha:1.0f];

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

        UIImage *cachedStoryImage = NBResolvedStoryImage(cell, appDelegate);
        if (cachedStoryImage) {
            imageFrame = CGRectMake(dateX - 30.0, contentY + (contentHeight - 24.0) / 2.0, 24.0, 24.0);
            hasCachedImage = YES;
            titleRightEdge = CGRectGetMinX(imageFrame) - 8.0;

            CGContextSaveGState(context);
            CGRect drawnImageFrame = [self nb_directionalRect:imageFrame within:r];
            [[UIBezierPath bezierPathWithRoundedRect:drawnImageFrame cornerRadius:4] addClip];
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
            [cachedStoryImage drawInRect:[self nb_directionalRect:drawingFrame within:r] blendMode:kCGBlendModeNormal alpha:1.0f];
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
            UIColor *badgeColor = [self clusterTierBadgeColorForTier:cell.clusterTier];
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
                NSForegroundColorAttributeName: [ReaderAppearance rowInkForColor:[badgeColor colorWithAlphaComponent:1]
                                                                           tone:@"gray" read:NO
                                                                     background:clusterBackgroundColor],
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
        if (dimReadRow) {
            CGContextEndTransparencyLayer(context);
            CGContextRestoreGState(context);
        }

        return;
    }
    
    // FeedDetailTableCell.m: the row layouts (StoryRowLayout.swift) apply to the rows whose height
    // FeedDetailObjCViewController.m measures with them: every story row but the Daily Briefing's.
    NSString *rowLayout = layoutActive ? [StoryRowLayout name] : @"standard";
    self.activeRowLayout = rowLayout;
    BOOL rowStandard = [rowLayout isEqualToString:@"standard"];
    UIFontDescriptor *fontDescriptor = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    BOOL drawsBlock = layoutActive && [StoryRowLayout drawsBlock];
    BOOL isCover = [rowLayout isEqualToString:@"cover"];
    BOOL isWire = [rowLayout isEqualToString:@"wire"];
    BOOL isPullquote = [rowLayout isEqualToString:@"pullquote"];
    BOOL isDuplex = [rowLayout isEqualToString:@"duplex"];
    BOOL hasCoverImage = NO;
    // A block shows it is open with a ring in its site's color, so its contents keep their own colors.
    BOOL isSelectedRow = isHighlighted;
    if (drawsBlock) isHighlighted = NO;
    BOOL rightToLeftRow = self.nb_isRightToLeft;
    UIColor *siteColor = cell.feedColorBarTopBorder ?: UIColorFromFixedRGB(0x6F6E68);
    UIColor *textSurface;
    CGRect rowBounds = r;
    CGRect blockRect = r;
    CGFloat leading = 0;
    BOOL savedRowState = NO;

    // Wire: crisp single-line scanner row (site dot · bold title · optional inline snippet · right-aligned favicon + site + tabular time).
    if (isWire) {
        UIColor *baseSurface = cell.rowBackgroundColor ?: ThemeManager.shared.storyListBackgroundColor;
        UIColor *bg = (isHighlighted && !cell.isDailyBriefingSummary)
            ? UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) : baseSurface;
        [bg setFill];
        CGContextFillRect(context, r);

        BOOL dimReadRow = cell.isRead && ReaderAppearance.readOpacity < 0.999;
        if (dimReadRow) {
            CGContextSaveGState(context);
            CGContextSetAlpha(context, ReaderAppearance.readOpacity);
            CGContextBeginTransparencyLayer(context, NULL);
        }

        CGFloat midY = CGRectGetMidY(r);
        CGFloat x = 12;
        if ([ReaderAppearance isLinearOn:@"st_dot"]) {
            if (cell.storyScore != 0) {
                CGFloat iconSize = 11.0;
                NSString *iconName = cell.storyScore > 0 ? @"indicator-focus" : @"indicator-hidden";
                UIImage *indicator = NBPreparedCellIcon(iconName, CGSizeMake(iconSize, iconSize), self.traitCollection);
                CGRect iconRect = [self nb_directionalRect:CGRectMake(x - 2.0, midY - iconSize / 2.0, iconSize, iconSize) within:r];
                [indicator drawInRect:iconRect
                            blendMode:0
                                alpha:1.0];
            } else {
                [siteColor setFill];
                CGRect dot = [self nb_directionalRect:CGRectMake(x, midY - 3.5, 7, 7) within:r];
                [[UIBezierPath bezierPathWithOvalInRect:dot] fill];
            }
            x += 16;
        }

        UIFont *metaFont = [ReaderAppearance bylineFontStrong:NO];
        UIFont *siteFont = [ReaderAppearance bylineFontStrong:YES];
        UIColor *metaColor = [ReaderAppearance storyColorForKey:@"st_mcolor" read:NO background:bg];
        UIColor *siteInk = [ReaderAppearance rowInkForColor:[StoryRowLayout siteInkForColor:siteColor]
                                                     tone:@"gray" read:NO background:bg];
        __block CGFloat rightEdge = r.size.width - 12;
        BOOL siteAtStart = [[ReaderAppearance linearChoiceForKey:@"st_place"] isEqualToString:@"above"];
        BOOL showSiteName = isRiver && [ReaderAppearance isLinearOn:@"st_site"] && cell.siteTitle.length > 0;
        UIImage *siteIcon = [ReaderAppearance isLinearOn:@"st_siteicon"] ? [cell roundedSiteFaviconImage] : nil;
        BOOL showAuthor = [ReaderAppearance isLinearOn:@"st_author"] && cell.storyAuthor.length > 0;
        BOOL showWireDate = [ReaderAppearance isLinearOn:@"st_time"];
        BOOL wireDateFirst = [ReaderAppearance bylineOrderIsDateFirst] && showAuthor && showWireDate;

        FeedDetailTableCell *rowCell = self->cell;
        void (^drawWireDate)(void) = ^{
            if (!showWireDate) return;
            NSString *date = rowCell.storyDate ?: [Utilities formatShortDateFromTimestamp:rowCell.storyTimestamp];
            if (date.length) {
                UIFont *tabFont = [UIFont monospacedDigitSystemFontOfSize:metaFont.pointSize weight:UIFontWeightRegular];
                CGFloat dateW = MIN(72, ceil([date sizeWithAttributes:@{NSFontAttributeName: tabFont}].width));
                CGRect dateRect = [self nb_directionalRect:CGRectMake(rightEdge - dateW, midY - ceil(tabFont.lineHeight) / 2, dateW, ceil(tabFont.lineHeight)) within:r];
                [date drawInRect:dateRect withAttributes:@{NSFontAttributeName: tabFont, NSForegroundColorAttributeName: metaColor}];
                rightEdge -= dateW + 8;
            }
        };
        void (^drawWireAuthor)(void) = ^{
            if (!showAuthor) return;
            CGFloat reservedForSiteAndTitle = (showSiteName ? 190.0 : 120.0);
            CGFloat authorBudget = rightEdge - x - reservedForSiteAndTitle;
            if (authorBudget >= 36.0) {
                CGFloat maxAuthorW = MIN(authorBudget, MIN(r.size.width > 520 ? 140.0 : 96.0, r.size.width * 0.22));
                CGFloat authorW = MIN(maxAuthorW, ceil([rowCell.storyAuthor sizeWithAttributes:@{NSFontAttributeName: metaFont}].width));
                NSMutableParagraphStyle *authorStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
                authorStyle.lineBreakMode = NSLineBreakByTruncatingTail;
                authorStyle.alignment = self.nb_leadingTextAlignment;
                CGRect authorRect = [self nb_directionalRect:CGRectMake(rightEdge - authorW, midY - ceil(metaFont.lineHeight) / 2, authorW, ceil(metaFont.lineHeight)) within:r];
                [rowCell.storyAuthor drawInRect:authorRect withAttributes:@{NSFontAttributeName: metaFont, NSForegroundColorAttributeName: metaColor, NSParagraphStyleAttributeName: authorStyle}];
                rightEdge -= authorW + 8;
            }
        };
        if (wireDateFirst) {
            drawWireAuthor();
            drawWireDate();
        } else {
            drawWireDate();
            drawWireAuthor();
        }
        if (showSiteName || siteIcon) {
            if (siteAtStart) {
                // Wire Start (st_place == "above"): Feed leads in a clean aligned column before Title and Preview.
                CGFloat iconSize = 13.0;
                if (showSiteName) {
                    CGFloat colW = r.size.width > 520 ? MIN(156.0, floor(r.size.width * 0.17)) : MIN(116.0, floor(r.size.width * 0.26));
                    CGFloat colGap = r.size.width > 520 ? 12.0 : 10.0;
                    CGFloat curX = x;
                    if (siteIcon) {
                        CGRect iconRect = [self nb_directionalRect:CGRectMake(curX, midY - iconSize / 2.0, iconSize, iconSize) within:r];
                        [siteIcon drawInRect:iconRect blendMode:0 alpha:1.0f];
                        curX += iconSize + 4.0;
                    }
                    CGFloat textW = MAX(16.0, colW - (curX - x) - colGap);
                    NSMutableParagraphStyle *siteStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
                    siteStyle.lineBreakMode = NSLineBreakByTruncatingTail;
                    siteStyle.alignment = self.nb_leadingTextAlignment;
                    CGRect siteRect = [self nb_directionalRect:CGRectMake(curX, midY - ceil(siteFont.lineHeight) / 2, textW, ceil(siteFont.lineHeight)) within:r];
                    [cell.siteTitle drawInRect:siteRect withAttributes:@{NSFontAttributeName: siteFont, NSForegroundColorAttributeName: siteInk, NSParagraphStyleAttributeName: siteStyle}];
                    x += colW;
                } else if (siteIcon) {
                    CGRect iconRect = [self nb_directionalRect:CGRectMake(x, midY - iconSize / 2.0, iconSize, iconSize) within:r];
                    [siteIcon drawInRect:iconRect blendMode:0 alpha:1.0f];
                    x += iconSize + 8.0;
                }
            } else {
                if (showSiteName) {
                    CGFloat maxSiteW = MIN(r.size.width > 520 ? 150.0 : 110.0, r.size.width * 0.24);
                    CGFloat siteW = MIN(maxSiteW, ceil([cell.siteTitle sizeWithAttributes:@{NSFontAttributeName: siteFont}].width));
                    NSMutableParagraphStyle *siteStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
                    siteStyle.lineBreakMode = NSLineBreakByTruncatingTail;
                    CGRect siteRect = [self nb_directionalRect:CGRectMake(rightEdge - siteW, midY - ceil(siteFont.lineHeight) / 2, siteW, ceil(siteFont.lineHeight)) within:r];
                    [cell.siteTitle drawInRect:siteRect withAttributes:@{NSFontAttributeName: siteFont, NSForegroundColorAttributeName: siteInk, NSParagraphStyleAttributeName: siteStyle}];
                    rightEdge -= siteW;
                }
                if (siteIcon) {
                    CGFloat iconSize = 13.0;
                    CGFloat iconGap = showSiteName ? 4.0 : 0.0;
                    CGRect iconRect = [self nb_directionalRect:CGRectMake(rightEdge - iconGap - iconSize, midY - iconSize / 2.0, iconSize, iconSize) within:r];
                    [siteIcon drawInRect:iconRect
                               blendMode:0
                                   alpha:1.0f];
                    rightEdge -= iconGap + iconSize;
                }
                rightEdge -= 10;
            }
        }

        CGFloat availW = MAX(20, rightEdge - x);
        UIFont *titleFont = [ReaderAppearance titleFontWithSize:fontDescriptor.pointSize read:cell.isRead];
        UIColor *titleColor = [ReaderAppearance storyColorForKey:@"st_color" read:NO background:bg];
        NSMutableParagraphStyle *singleLine = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
        singleLine.lineBreakMode = NSLineBreakByTruncatingTail;
        singleLine.alignment = self.nb_leadingTextAlignment;
        NSDictionary *titleAttrs = @{NSFontAttributeName: titleFont, NSForegroundColorAttributeName: titleColor, NSParagraphStyleAttributeName: singleLine};
        CGFloat fullTitleW = ceil([cell.storyTitle sizeWithAttributes:@{NSFontAttributeName: titleFont}].width);
        CGFloat titleW = MIN(availW, fullTitleW);
        CGRect titleRect = [self nb_directionalRect:CGRectMake(x, midY - ceil(titleFont.lineHeight) / 2, titleW, ceil(titleFont.lineHeight)) within:r];
        [cell.storyTitle drawInRect:titleRect withAttributes:titleAttrs];

        if (![StoryRowLayout wireTitlesOnly] && cell.storyContent.length && availW - titleW > 48) {
            NSString *snippet = [NSString stringWithFormat:@" — %@", cell.storyContent];
            UIFont *snipFont = [ReaderAppearance previewFontWithSize:fontDescriptor.pointSize - 1.5];
            CGFloat snipX = x + titleW + 2;
            CGFloat snipW = MAX(0, rightEdge - snipX);
            CGRect snipRect = [self nb_directionalRect:CGRectMake(snipX, midY - ceil(snipFont.lineHeight) / 2, snipW, ceil(snipFont.lineHeight)) within:r];
            [snippet drawInRect:snipRect withAttributes:@{NSFontAttributeName: snipFont, NSForegroundColorAttributeName: metaColor, NSParagraphStyleAttributeName: singleLine}];
        }
        if (dimReadRow) {
            CGContextEndTransparencyLayer(context);
            CGContextRestoreGState(context);
        }
        return;
    }

    NSString *preview = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey];
    BOOL prefersImages = preview.length && ![preview isEqualToString:@"none"];
    NSString *imageMode = @"side";
    if (layoutActive) {
        StoryRowLayout *layout = [[StoryRowLayout alloc] initWithBoundsWidth:r.size.width fontSize:fontDescriptor.pointSize
                                                                 imageStyle:preview ?: @"" river:isRiver timestamp:cell.storyTimestamp];
        preview = layout.previewStyle;
        imageMode = layout.previewMode;
    }
    BOOL isPreviewShown = ![preview isEqualToString:@"none"];
    BOOL isSmall = [preview isEqualToString:@"small"] || [preview isEqualToString:@"small_left"] || [preview isEqualToString:@"small_right"];
    BOOL isLeft = [preview isEqualToString:@"small_left"] || [preview isEqualToString:@"large_left"];
    CGFloat comfortMargin = [ReaderAppearance titleComfortMargin];
    BOOL isComfortable = ![ReaderAppearance titleSpacingIsCompact];
    
    // FeedDetailTableCell.m: paint the cell's normal ground (or selected cell background) FIRST at 100% opacity,
    // then composite the entire read story row in ONE unified transparency layer at ReaderAppearance.readOpacity
    // so every element dims uniformly toward the theme surface without double-dimming or black veils.
    UIColor *baseSurface = cell.rowBackgroundColor ?: ThemeManager.shared.storyListBackgroundColor;
    UIColor *defaultGround = nil;
    if (rowStandard) {
        UIColor *backgroundColor;
        if (cell.isDailyBriefingSummary) {
            backgroundColor = isHighlighted ?
                UIColorFromLightSepiaMediumDarkRGB(0xDCEAF8, 0xE9DCCB, 0x38414A, 0x30363E) :
                UIColorFromLightSepiaMediumDarkRGB(0xEAF3FC, 0xF1E6D7, 0x30363E, 0x232830);
        } else {
            backgroundColor = isHighlighted ?
                UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) :
                baseSurface;
        }
        textSurface = backgroundColor;
        [backgroundColor set];
        CGContextFillRect(context, r);
    } else {
        defaultGround = cell.rowBackgroundColor ?
            [StoryRowLayout groundColorForSurface:cell.rowBackgroundColor] : [StoryRowLayout groundColor];
        UIColor *ground = (isHighlighted && !cell.isDailyBriefingSummary) ?
            UIColorFromLightSepiaMediumDarkRGB(0xFFFDEF, 0xEEE0CE, 0x303A40, 0x303030) : defaultGround;
        textSurface = ground;
        [ground set];
        CGContextFillRect(context, r);
    }

    BOOL dimReadRow = cell.isRead && ReaderAppearance.readOpacity < 0.999;
    if (dimReadRow) {
        CGContextSaveGState(context);
        CGContextSetAlpha(context, ReaderAppearance.readOpacity);
        CGContextBeginTransparencyLayer(context, NULL);
    }

    if (!rowStandard) {
        // FeedDetailTableCell.m: a layout draws its block, then stands the standard row inside the block's
        // margins and beside its leading column. From here on `r` is that inner row, with its origin at
        // zero as the rest of this method expects, and `rowBounds` is the whole cell.
        CGContextSaveGState(context);
        savedRowState = YES;
        blockRect = UIEdgeInsetsInsetRect(r, [StoryRowLayout outerInsets]);
        CGFloat topBand = 0;
        CGFloat duplexLeftOffset = 0;
        CGFloat duplexRightTrim = 0;
        if (drawsBlock) {
            UIBezierPath *blockPath = [UIBezierPath bezierPathWithRoundedRect:blockRect cornerRadius:[StoryRowLayout blockRadius]];
            textSurface = [StoryRowLayout blockColorForSiteColor:siteColor read:NO selected:isSelectedRow surface:baseSurface];
            [textSurface setFill];
            [blockPath fill];
            [blockPath addClip];
            UIImage *blockImage = prefersImages ? NBResolvedStoryImage(cell, appDelegate) : nil;
            if (isCover) {
                hasCoverImage = blockImage != nil;
                [self drawImage:blockImage covering:blockRect radius:0 alpha:1];
                if ([StoryRowLayout coverIsDuotone]) {
                    [[siteColor colorWithAlphaComponent:0.42] setFill];
                    CGContextFillRect(context, blockRect);
                }
            } else if (isDuplex) {
                if (blockImage && prefersImages) {
                    // Duplex with photo: flush edge-to-edge split photo clipped cleanly by blockPath.
                    CGFloat photoW = [StoryRowLayout duplexImageWidthForBlockWidth:blockRect.size.width];
                    BOOL photoRight = [StoryRowLayout duplexPhotoRight];
                    CGRect photoRect = photoRight
                        ? CGRectMake(CGRectGetMaxX(blockRect) - photoW, blockRect.origin.y, photoW, blockRect.size.height)
                        : CGRectMake(blockRect.origin.x, blockRect.origin.y, photoW, blockRect.size.height);
                    [self drawImage:blockImage covering:photoRect radius:0 alpha:1.0f];
                    if (photoRight) {
                        duplexRightTrim = photoW;
                    } else {
                        duplexLeftOffset = photoW;
                    }
                } else {
                    // Duplex no-image card: STRAIGHT vertical bar clipped on outer corners only by blockPath (zero curved inner edge).
                    CGFloat barW = 5.0;
                    CGRect barRect = rightToLeftRow
                        ? CGRectMake(CGRectGetMaxX(blockRect) - barW, blockRect.origin.y, barW, blockRect.size.height)
                        : CGRectMake(blockRect.origin.x, blockRect.origin.y, barW, blockRect.size.height);
                    [siteColor setFill];
                    CGContextFillRect(context, barRect);
                    duplexLeftOffset = 8.0;
                }
            } else if ([imageMode isEqualToString:@"top"] && cell.expectsImage) {
                // Card: Banner variant — wide picture across the top of the card.
                topBand = [StoryRowLayout topBandHeightForWidth:blockRect.size.width];
                CGRect bandRect = CGRectMake(blockRect.origin.x, blockRect.origin.y, blockRect.size.width, topBand);
                if (!blockImage) {
                    [[StoryRowLayout fillColor] setFill];
                    CGContextFillRect(context, bandRect);
                }
                [self drawImage:blockImage covering:bandRect radius:0 alpha:1.0f];
            }
        }
        leading = [StoryRowLayout leadingWidthForFontSize:fontDescriptor.pointSize];
        // A right-to-left row mirrors within `r`, so its leading column is the space left over on the right.
        CGFloat innerOriginX = blockRect.origin.x + (rightToLeftRow ? duplexRightTrim : (leading + duplexLeftOffset));
        CGFloat innerWidth = MAX(60, blockRect.size.width - leading - duplexLeftOffset - duplexRightTrim);
        CGContextTranslateCTM(context, innerOriginX, blockRect.origin.y + topBand);
        r = CGRectMake(0, 0, innerWidth, blockRect.size.height - topBand);
    }
    // FeedDetailTableCell.m: a rect in the leading column, measured from the row's leading edge.
    CGRect (^leadingRect)(CGFloat, CGFloat, CGFloat, CGFloat) = ^CGRect(CGFloat x, CGFloat y, CGFloat width, CGFloat height) {
        return rightToLeftRow ? CGRectMake(r.size.width + leading - x - width, y, width, height)
                              : CGRectMake(x - leading, y, width, height);
    };

    CGRect rect = CGRectInset(r, 12, 12);
    
    riverPadding += comfortMargin;
    riverPreview += comfortMargin;
    
    // FeedDetailTableCell.m: a square or landscape image (ReaderAppearance.swift) sits inset and centered in the
    // row like the small image; the default runs the height of the row.
    preview = preview ?: @"";
    BOOL isShapedImage = [ReaderAppearance storyImageHeightForStyle:preview] > 0;
    BOOL isInsetImage = isPreviewShown && [ReaderAppearance storyImageIsInsetForStyle:preview];
    BOOL drawsOwnColorBar = layoutActive && [StoryRowLayout drawsOwnColorBar];
    // FeedDetailTableCell.m keeps tall left-side previews clear of the leading site color bar (ReaderAppearance.swift).
    CGFloat previewHorizMargin = isPreviewShown
        ? [ReaderAppearance storyImageHorizontalMarginForStyle:preview drawsOwnColorBar:drawsOwnColorBar]
        : 0;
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
    
    // FeedDetailTableCell.m lays out story rows with left-to-right coordinates and mirrors each frame within the
    // row when the story list is right to left, so the feed bar, indicator and favicon lead and the thumbnail trails.
    BOOL hasCachedImageForLayout = NO;
    if ((cell.storyImage || cell.storyHash) && isPreviewShown) {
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
        
        UIImage *cachedImage = NBResolvedStoryImage(cell, appDelegate);
        
        if (cachedImage) {
            hasCachedImageForLayout = YES;
//            NSLog(@"Found cached image: %@", cell.storyTitle);
            CGContextRef context = UIGraphicsGetCurrentContext();
            CGContextSaveGState(context);
            CGRect drawnImageFrame = [self nb_directionalRect:imageFrame within:r];
            
            if (isInsetImage || [rowLayout isEqualToString:@"reader"]) {
                CGFloat imageRadius = isShapedImage ? 6 : 8;
                if (layoutActive) imageRadius = [StoryRowLayout sideImageRadius:imageRadius];
                [[UIBezierPath bezierPathWithRoundedRect:drawnImageFrame cornerRadius:imageRadius] addClip];
            }
            
            CGFloat alpha = isHighlighted ? 0.85f : 1.0f;
            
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
    
    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByWordWrapping;
    paragraphStyle.alignment = NSTextAlignmentLeft;
    paragraphStyle.lineHeightMultiple = 0.95f;
    // FeedDetailTableCell.m measures with the left-aligned style FeedDetailObjCViewController.m prefetches and
    // aligns only when drawing: a right-to-left list keeps the feed name on the leading edge and lets the
    // title and preview align by their own script.
    NSMutableParagraphStyle *contentParagraphStyle = [paragraphStyle mutableCopy];
    contentParagraphStyle.alignment = self.nb_contentTextAlignment;
    
    // FeedDetailTableCell.m uses the same surface for the headline, preview, timestamp and byline.
    font = [ReaderAppearance titleFontWithSize:fontDescriptor.pointSize + 1 read:cell.isRead layoutActive:layoutActive];
    textColor = [ReaderAppearance storyColorForKey:@"st_color" read:NO background:textSurface];
    UIColor *metaColor = [ReaderAppearance storyColorForKey:@"st_mcolor" read:NO background:textSurface];
    UIColor *siteInk = [ReaderAppearance rowInkForColor:[StoryRowLayout siteInkForColor:siteColor]
                                                 tone:@"gray" read:NO background:textSurface];
    if (isCover) textColor = [ReaderAppearance overlayColorForTone:[ReaderAppearance linearChoiceForKey:@"st_color"] read:NO];
    CGFloat bottomReserve = [ReaderAppearance storyRowBottomReserveForPlace:metaPlace river:isRiver layoutActive:layoutActive];
    CGFloat betweenReserve = [ReaderAppearance storyRowBetweenReserveForPlace:metaPlace];
    // FeedDetailTableCell.m: what a row layout adds around the text (StoryRowLayout.swift): a line over the title
    // and an image under the text. The text is placed in the height that is left, which is the height
    // StoryTextLayoutCache.swift fitted it to.
    NSString *kicker = layoutActive ? cell.storyKicker : nil;
    CGFloat kickerHeight = kicker.length ? StoryRowLayout.kickerHeight : 0;
    CGSize bandSize = CGSizeZero;
    if ([imageMode isEqualToString:@"below"] && cell.expectsImage) {
        bandSize = [StoryRowLayout bandSizeForWidth:rect.size.width];
    }
    BOOL hasTeamSummary = cell.teamStorySummary.length > 0;
    CGFloat textHeight = r.size.height - kickerHeight - (bandSize.height > 0 ? bandSize.height + StoryRowLayout.bandGap : 0) - (hasTeamSummary ? 16.0f : 0);
    [self updateRegularLayoutCacheWithBounds:CGRectMake(0, 0, r.size.width, textHeight)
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
        CGFloat topEdge = hasTopByline ? riverPadding : 0;
        // FeedDetailTableCell.m keeps the title close under a byline that leads the row.
        storyTitleY = (int)(topEdge + (hasTopByline ? MIN(contentGap, 6) : contentGap));
    } else if (!cell.storyContent && hasTopByline) {
        CGFloat dateY = textHeight - bottomReserve - comfortMargin;
        CGFloat centeredY = riverPadding + (dateY - riverPadding - theSize.height) / 2;
        storyTitleY = (int)MAX(centeredY, riverPadding);
    }
    if (isCover) {
        if (self.cachedRegularLayout) {
            storyTitleY += (int)MAX(0, textHeight - self.cachedRegularLayout.fittedHeight);
        }
        // FeedDetailTableCell.m shades the photo down to the first line measured by StoryTextLayoutCache.swift.
        CGFloat firstLine = MIN(1, MAX(0, storyTitleY / MAX(1.0, textHeight)));
        CGFloat stops[] = {0, firstLine, 1};
        NSArray *fade = hasCoverImage
            ? @[(id)[UIColor colorWithWhite:0 alpha:0.05].CGColor,
                (id)[UIColor colorWithWhite:0 alpha:0.68].CGColor,
                (id)[UIColor colorWithWhite:0 alpha:0.88].CGColor]
            : @[(id)UIColor.clearColor.CGColor, (id)[UIColor colorWithWhite:0 alpha:0.45].CGColor];
        CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
        CGGradientRef gradient = CGGradientCreateWithColors(colorSpace, (__bridge CFArrayRef)fade, hasCoverImage ? stops : NULL);
        CGContextDrawLinearGradient(context, gradient, CGPointZero, CGPointMake(0, r.size.height), 0);
        CGGradientRelease(gradient);
        CGColorSpaceRelease(colorSpace);
    }
    if (kickerHeight > 0) {
        [self drawKicker:kicker at:CGPointMake(leftMargin, storyTitleY) width:rect.size.width within:r
               siteColor:siteColor siteInk:siteInk];
        storyTitleY += (int)kickerHeight;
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
    // StoryTextLayoutCache.swift reserves a between-title byline even when the preview text is off.
    CGFloat textBottom = storyTitleY + theSize.height + betweenReserve;
    if (leading > 0) {
        [self drawLeadingColumnWithRect:leadingRect height:r.size.height titleY:storyTitleY titleFont:font
                              siteColor:siteColor siteInk:siteInk titleColor:textColor metaColor:metaColor];
    }
    
//    CGContextStrokeRect(context, storyTitleFrame);
    
    // FeedDetailTableCell.m: the preview has its own size, color and weight (ReaderAppearance.swift).
    textColor = [ReaderAppearance storyColorForKey:@"st_pcolor" read:NO background:textSurface];
    font = [ReaderAppearance previewFontWithSize:fontDescriptor.pointSize - 1 layoutActive:layoutActive];

    if (cell.storyContent) {
        CGSize contentSize = self.cachedRegularContentSize;

        // FeedDetailTableCell.m: the preview follows the title (and a byline under it) closely, as on the web;
        // StoryTextLayoutCache.swift sizes the row to the two together.
        CGFloat bottomOfTitle = storyTitleY + theSize.height + betweenReserve;
        int storyContentY = (int)(bottomOfTitle + StoryTextLayout.previewLead);
        CGFloat contentDrawX = storyTitleX;
        CGFloat contentDrawW = rect.size.width - storyTitleX + leftMargin;

        if (isPullquote) {
            // Pullquote: left-accented site-colored bar + soft tinted quote box around italic serif preview.
            CGRect quoteBox = CGRectMake(storyTitleX, storyContentY - 2, contentDrawW, contentSize.height + 10);
            CGRect dirBox = [self nb_directionalRect:quoteBox within:r];
            if (![StoryRowLayout pullquoteIsClean]) {
                [[siteColor colorWithAlphaComponent:0.09] setFill];
                [[UIBezierPath bezierPathWithRoundedRect:dirBox cornerRadius:5] fill];
            }
            CGRect rail = [self nb_directionalRect:CGRectMake(storyTitleX, storyContentY - 2, 3, contentSize.height + 10) within:r];
            [[siteColor colorWithAlphaComponent:0.92] setFill];
            CGContextFillRect(context, rail);
            contentDrawX += 11;
            contentDrawW = MAX(40, contentDrawW - 18);
            storyContentY += 3;
        }

        CFTimeInterval previewDrawStarted = [ReaderPerformance start];
        [cell.storyContent
         drawWithRect:[self nb_directionalRect:CGRectMake(contentDrawX, storyContentY,
                                                          contentDrawW, contentSize.height) within:r]
         options:NSStringDrawingTruncatesLastVisibleLine|NSStringDrawingUsesLineFragmentOrigin
         attributes:@{NSFontAttributeName: font,
                      NSForegroundColorAttributeName: textColor,
                      NSParagraphStyleAttributeName: contentParagraphStyle}
         context:nil];
        if (previewDrawStarted > 0) [ReaderPerformance finish:@"story.preview.draw" since:previewDrawStarted];
        textBottom = storyContentY + contentSize.height + (isPullquote ? 6 : 0);
        
//        CGContextStrokeRect(context, CGRectMake(storyTitleX, storyContentY,
//                                                rect.size.width - storyTitleX + leftMargin, contentSize.height));
    }
    
    if (bandSize.height > 0) {
        // StoryRowLayout.swift reserves this band until a below-text photo arrives.
        CGRect bandRect = [self nb_directionalRect:CGRectMake(leftMargin, textBottom + StoryRowLayout.bandGap,
                                                              bandSize.width, bandSize.height) within:r];
        UIImage *bandImage = NBResolvedStoryImage(cell, appDelegate);
        if (!bandImage) {
            [[StoryRowLayout fillColor] setFill];
            [[UIBezierPath bezierPathWithRoundedRect:bandRect cornerRadius:StoryRowLayout.bandRadius] fill];
        }
        [self drawImage:bandImage covering:bandRect radius:StoryRowLayout.bandRadius alpha:1.0f];
    }

    // FeedDetailTableCell.m: draw either a split header (site above, author/date below) or a single combined
    // byline wherever the Story titles choices (ReaderAppearance.swift) place it.
    CGFloat bylineY = -1;
    if (metaPlace.length) {
        UIColor *siteNameColor = [ReaderAppearance bylineColorIsStrong] ? metaColor :
            [ReaderAppearance rowInkForColor:nil tone:@"dark" read:NO background:textSurface];
        if ([rowLayout isEqualToString:@"terminal"] || [rowLayout isEqualToString:@"tinted"]) {
            siteNameColor = siteInk;
        }
        if (isCover) {
            metaColor = [ReaderAppearance overlayColorForTone:[ReaderAppearance linearChoiceForKey:@"st_mcolor"]];
            siteNameColor = metaColor;
        }
        if (splitHasTop) {
            CGFloat topY = floor((20 + comfortMargin) / 2) - 2;
            CGFloat topX = leftMargin;
            CGFloat topWidth = rect.size.width;
            bylineY = topY;
            [self drawBylineAt:CGPointMake(topX, topY) width:topWidth within:r
                     metaColor:metaColor siteColor:siteNameColor chipColor:siteColor chipInk:siteInk
                         parts:NBBylinePartsSiteOnly];

            CGFloat bottomY = r.size.height - (hasTeamSummary ? 34 : 18) - comfortMargin;
            CGFloat bottomX = leftMargin;
            CGFloat bottomWidth = dateRect.size.width - 12;
            [self drawBylineAt:CGPointMake(bottomX, bottomY) width:bottomWidth within:r
                     metaColor:metaColor siteColor:siteNameColor chipColor:siteColor chipInk:siteInk
                         parts:NBBylinePartsAuthorAndTimeOnly];
        } else {
            CGFloat metaY = r.size.height - (hasTeamSummary ? 34 : 18) - comfortMargin;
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
            bylineY = metaY;
            [self drawBylineAt:CGPointMake(metaX, metaY) width:metaWidth within:r
                     metaColor:metaColor siteColor:siteNameColor chipColor:siteColor chipInk:siteInk
                         parts:NBBylinePartsAll];
        }
    }
    if (hasTeamSummary) {
        // FeedDetailTableCell.m draws the quiet one-line team story state right under the date line (TeamStoryActions.swift).
        CGFloat teamSummaryY = r.size.height - 18 - comfortMargin;
        CGContextSaveGState(context);
        if (cell.isRead || cell.teamStoryIgnored) CGContextSetAlpha(context, 0.72);
        [cell.teamStorySummary drawWithRect:[self nb_directionalRect:CGRectMake(leftMargin, teamSummaryY, dateRect.size.width - 12, 15.0) within:r]
                                    options:NSStringDrawingTruncatesLastVisibleLine | NSStringDrawingUsesLineFragmentOrigin
                                    context:nil];
        CGContextRestoreGState(context);
    }
    paragraphStyle.alignment = NSTextAlignmentLeft;
    
    // feed bar
    // FeedDetailTableCell.m: the site color is a short rounded mark, the full double bar, a hairline or nothing
    // (ReaderAppearance.swift).
    CGFloat feedBarOffset = isHighlighted ? 2 : 0;
    NSString *barStyle = [ReaderAppearance linearChoiceForKey:@"st_bar"];
    // Dateline's rail and Block's block are this bar, redrawn (StoryRowLayout.swift).
    if (drawsOwnColorBar) barStyle = @"none";
    if ([barStyle isEqualToString:@"two-tone"]) {
        // Classic NewsBlur two-tone feed bar: outer primary + inner fade full-height stripes.
        CGFloat outerFeedBarX = [self nb_directionalX:2.0f + feedBarOffset within:r];
        CGFloat innerFeedBarX = [self nb_directionalX:6.0f + feedBarOffset within:r];
        CGContextSetStrokeColorWithColor(context, cell.feedColorBarTopBorder.CGColor);
        CGContextSetLineWidth(context, 4.0f);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, outerFeedBarX, 0);
        CGContextAddLineToPoint(context, outerFeedBarX, r.size.height);
        CGContextStrokePath(context);
        
        CGContextSetStrokeColorWithColor(context, cell.feedColorBar.CGColor);
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, innerFeedBarX, 0);
        CGContextAddLineToPoint(context, innerFeedBarX, r.size.height);
        CGContextStrokePath(context);
    } else if ([barStyle isEqualToString:@"bar"]) {
        // Full-height wider solid feed bar extending top-to-bottom.
        CGRect barRect = CGRectMake(feedBarOffset, 0, 5.0, r.size.height);
        UIColor *barColor = cell.feedColorBarTopBorder ?: cell.feedColorBar;
        CGContextSetFillColorWithColor(context, barColor.CGColor);
        CGContextFillRect(context, [self nb_directionalRect:barRect within:r]);
    } else if ([barStyle isEqualToString:@"hair"]) {
        CGRect hairRect = CGRectMake(3.0 + feedBarOffset, 0, 1.5, r.size.height);
        CGContextSetFillColorWithColor(context, cell.feedColorBar.CGColor);
        CGContextFillRect(context, [self nb_directionalRect:hairRect within:r]);
    } else if (![barStyle isEqualToString:@"none"]) {
        CGFloat barInset = isComfortable ? 9 : 6;
        CGRect markRect = CGRectMake(4.0 + feedBarOffset, barInset, 3, MAX(r.size.height - barInset * 2, 6));
        CGContextSetFillColorWithColor(context, cell.feedColorBar.CGColor);
        [[UIBezierPath bezierPathWithRoundedRect:[self nb_directionalRect:markRect within:r] cornerRadius:1.5] fill];
    }
    
    // story indicator
    if (dotShift <= 0) {
        CGFloat storyIndicatorBase = isLeft ? rect.origin.x + 2 : 15;
        CGFloat storyIndicatorX = storyIndicatorBase + (isHighlighted ? 2 : 0);
        CGFloat storyIndicatorY = storyTitleFrame.origin.y + (fontDescriptor.pointSize / 2);
        BOOL isInbox = [rowLayout isEqualToString:@"inbox"];
        // Inbox: the mark sits beside the sender, on the row's first line.
        if (isInbox && hasTopByline && bylineY >= 0) storyIndicatorY = bylineY + 6;

        CFTimeInterval indicatorDrawStarted = [ReaderPerformance start];
        UIImage *unreadIcon;
        CGFloat size = 12;
        if (cell.storyScore < 0) {
            unreadIcon = NBPreparedCellIcon(@"indicator-hidden", CGSizeMake(size, size), self.traitCollection);
        } else if (cell.storyScore > 0) {
            unreadIcon = NBPreparedCellIcon(@"indicator-focus", CGSizeMake(size, size), self.traitCollection);
        } else {
            size = 10;
            unreadIcon = NBPreparedCellIcon(@"indicator-unread", CGSizeMake(size, size), self.traitCollection);
        }

        [unreadIcon drawInRect:[self nb_directionalRect:CGRectMake(storyIndicatorX, storyIndicatorY - (size / 2) + 1, size, size) within:r] blendMode:0 alpha:1.0];
        if (indicatorDrawStarted > 0) [ReaderPerformance finish:@"story.indicator.draw" since:indicatorDrawStarted];
    }

    // FeedDetailTableCell.m: back in the whole cell's coordinates, finish the unselected card border inside
    // the read transparency layer, then end the layer BEFORE drawing the outer selection ring and row rules.
    if (savedRowState) CGContextRestoreGState(context);
    if (drawsBlock && !isSelectedRow &&
        ([rowLayout isEqualToString:@"card"] || isDuplex || ([rowLayout isEqualToString:@"tinted"] && [StoryRowLayout tintedIsFramed]))) {
        UIBezierPath *edge = [UIBezierPath bezierPathWithRoundedRect:CGRectInset(blockRect, 0.5, 0.5)
                                                        cornerRadius:MAX([StoryRowLayout blockRadius] - 0.5, 0)];
        edge.lineWidth = 1;
        UIColor *strokeColor = [rowLayout isEqualToString:@"tinted"]
            ? [siteColor colorWithAlphaComponent:0.35]
            : [StoryRowLayout.strongRuleColor colorWithAlphaComponent:0.55];
        [strokeColor setStroke];
        [edge stroke];
    }
    if (dimReadRow) {
        CGContextEndTransparencyLayer(context);
        CGContextRestoreGState(context);
    }
    if (drawsBlock && isSelectedRow) {
        UIBezierPath *ring = [UIBezierPath bezierPathWithRoundedRect:CGRectInset(blockRect, 1, 1)
                                                        cornerRadius:MAX([StoryRowLayout blockRadius] - 1, 0)];
        ring.lineWidth = 2;
        [[StoryRowLayout selectionRingForSiteColor:siteColor] setStroke];
        [ring stroke];
    }
    NSString *separator = layoutActive ? [StoryRowLayout separator] : @"rule";
    if (!cell.hidesRowSeparator && ([separator isEqualToString:@"dashed"] || [separator isEqualToString:@"double"])) {
        // Terminal's dashed rule and Gazette's double rule close the row where the table's own rule would.
        CGContextSaveGState(context);
        CGContextSetStrokeColorWithColor(context, StoryRowLayout.strongRuleColor.CGColor);
        CGContextSetLineWidth(context, 1);
        CGFloat ruleY = CGRectGetMaxY(rowBounds) - 0.5;
        if ([separator isEqualToString:@"dashed"]) {
            CGFloat dashes[] = {4, 3};
            CGContextSetLineDash(context, 0, dashes, 2);
        } else {
            CGContextBeginPath(context);
            CGContextMoveToPoint(context, 0, ruleY - 2);
            CGContextAddLineToPoint(context, CGRectGetMaxX(rowBounds), ruleY - 2);
            CGContextStrokePath(context);
        }
        CGContextBeginPath(context);
        CGContextMoveToPoint(context, 0, ruleY);
        CGContextAddLineToPoint(context, CGRectGetMaxX(rowBounds), ruleY);
        CGContextStrokePath(context);
        CGContextRestoreGState(context);
    }

    // reset for borders
    // FeedDetailTableCell.m: a selected row is edged above and below by the same light rule the table draws
    // between rows (ReaderAppearance.swift), one line each, where it used to draw a white line over a shadow.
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
        
        // Rounded frame (skipped on embedded custom surfaces such as Discover cards, where a gray/black corner
        // stroke would clash with the card's own rounded background).
        if (!cell.rowBackgroundColor) {
            UIColor *borderColor = UIColorFromLightDarkRGB(0xeeeeee, 0x0);
            CGContextSaveGState(context);
            CGContextSetLineWidth(context, 7);
            CGContextSetStrokeColorWithColor(context, borderColor.CGColor);
            UIBezierPath *path = [UIBezierPath bezierPathWithRoundedRect:rowBounds cornerRadius:8];
            CGContextAddPath(context, path.CGPath);
            CGContextDrawPath(context, kCGPathStroke);
            CGContextRestoreGState(context);
        }
    }
}

// FeedDetailTableCell.m: the line over the title (StoryRowLayout.swift). Section's is the story's first tag, or
// its site, in small spaced capitals after a square of the site's color. Front Page's is the site as a wordmark
// in that color. A read story's goes gray.
- (void)drawKicker:(NSString *)kicker at:(CGPoint)origin width:(CGFloat)width within:(CGRect)r
         siteColor:(UIColor *)siteColor siteInk:(UIColor *)siteInk {
    BOOL isSection = [self.activeRowLayout isEqualToString:@"section"];
    BOOL isCover = [self.activeRowLayout isEqualToString:@"cover"];
    BOOL isSectionPill = isSection && [StoryRowLayout sectionIsPill];
    UIColor *color = isCover ? UIColor.whiteColor : siteInk;
    NSMutableParagraphStyle *style = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    style.lineBreakMode = NSLineBreakByTruncatingTail;
    style.alignment = self.nb_leadingTextAlignment;
    CGFloat x = origin.x;
    CGFloat lineHeight = StoryRowLayout.kickerHeight;
    NSMutableDictionary *attributes = [@{NSForegroundColorAttributeName: color,
                                         NSParagraphStyleAttributeName: style} mutableCopy];
    BOOL showKickerFavicon = [ReaderAppearance isLinearOn:@"st_siteicon"] &&
        (!isSection || cell.storyKickerIsSite);
    if (isSection) {
        UIFont *font = [UIFont fontWithName:@"WhitneySSm-Bold" size:9.5] ?: [UIFont boldSystemFontOfSize:9.5];
        attributes[NSFontAttributeName] = font;
        attributes[NSKernAttributeName] = @0.9;
        kicker = [kicker localizedUppercaseString];
        UIImage *siteIcon = showKickerFavicon ? [cell roundedSiteFaviconImage] : nil;
        if (isSectionPill) {
            // FeedDetailTableCell.m: Section's Pill kicker wraps the kicker (and optional site icon) in a soft site-tinted capsule.
            CGFloat padH = 7.0f;
            CGFloat iconSize = 11.0f;
            CGFloat iconGap = 5.0f;
            CGFloat iconSpace = siteIcon ? (iconSize + iconGap) : 0.0f;
            CGFloat maxTextWidth = MAX(0.0f, width - padH * 2.0f - iconSpace);
            CGSize measured = [kicker boundingRectWithSize:CGSizeMake(maxTextWidth, ceil(font.lineHeight))
                                                   options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
                                                attributes:attributes context:nil].size;
            CGFloat textWidth = MIN(ceil(measured.width), maxTextWidth);
            CGFloat pillHeight = 17.0f;
            CGFloat pillY = origin.y;
            CGFloat pillWidth = MIN(width, textWidth + iconSpace + padH * 2.0f);
            CGRect pillRect = [self nb_directionalRect:CGRectMake(x, pillY, pillWidth, pillHeight) within:r];
            CGContextRef context = UIGraphicsGetCurrentContext();
            CGContextSaveGState(context);
            UIColor *pillFill = [siteColor colorWithAlphaComponent:0.14f];
            [pillFill setFill];
            [[UIBezierPath bezierPathWithRoundedRect:pillRect cornerRadius:pillHeight / 2.0f] fill];
            CGContextRestoreGState(context);

            CGFloat innerX = x + padH;
            if (siteIcon) {
                CGRect iconRect = [self nb_directionalRect:CGRectMake(innerX, pillY + floor((pillHeight - iconSize) / 2.0f), iconSize, iconSize) within:r];
                [siteIcon drawInRect:iconRect blendMode:0 alpha:1.0f];
                innerX += iconSpace;
            }
            CGRect textFrame = CGRectMake(innerX, pillY + floor((pillHeight - font.lineHeight) / 2.0f), textWidth, ceil(font.lineHeight));
            [kicker drawWithRect:[self nb_directionalRect:textFrame within:r]
                         options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
                      attributes:attributes context:nil];
            return;
        }
        if (siteIcon) {
            CGRect iconRect = [self nb_directionalRect:CGRectMake(x, origin.y + 1, 13, 13) within:r];
            [siteIcon drawInRect:iconRect blendMode:0 alpha:1.0f];
            x += 18;
            width -= 18;
        } else {
            CGRect square = CGRectMake(x, origin.y + 3, 7, 7);
            CGContextRef context = UIGraphicsGetCurrentContext();
            CGContextSaveGState(context);
            [siteColor setFill];
            CGContextFillRect(context, [self nb_directionalRect:square within:r]);
            CGContextRestoreGState(context);
            x += 13;
            width -= 13;
        }
    } else {
        UIFont *strong = [ReaderAppearance bylineFontStrong:YES];
        attributes[NSFontAttributeName] = [UIFont fontWithName:@"WhitneySSm-Bold" size:strong.pointSize + 1] ?: strong;
        if (showKickerFavicon) {
            UIImage *siteIcon = [cell roundedSiteFaviconImage];
            if (siteIcon) {
                CGRect iconRect = [self nb_directionalRect:CGRectMake(x, origin.y + floor((lineHeight - 4 - 14) / 2), 14, 14) within:r];
                [siteIcon drawInRect:iconRect blendMode:0 alpha:1.0f];
                x += 19;
                width -= 19;
            }
        }
    }
    UIFont *font = attributes[NSFontAttributeName];
    CGRect frame = CGRectMake(x, origin.y + floor((lineHeight - 4 - font.lineHeight) / 2), width, ceil(font.lineHeight));
    [kicker drawWithRect:[self nb_directionalRect:frame within:r]
                 options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
              attributes:attributes context:nil];
}

// FeedDetailTableCell.m: what a layout stands in front of the row (StoryRowLayout.swift): Timeline's round
// avatar, Dateline's clock, rail and bead, Block's block of the site's color with the site's icon on it, and
// Index's numeral. `leadingRect` places a rect measured from the row's leading edge.
- (void)drawLeadingColumnWithRect:(CGRect (^)(CGFloat, CGFloat, CGFloat, CGFloat))leadingRect height:(CGFloat)height
                           titleY:(CGFloat)titleY titleFont:(UIFont *)titleFont
                        siteColor:(UIColor *)siteColor siteInk:(UIColor *)siteInk
                       titleColor:(UIColor *)titleColor metaColor:(UIColor *)metaColor {
    NSString *rowLayout = self.activeRowLayout;
    CGContextRef context = UIGraphicsGetCurrentContext();
    BOOL rightToLeft = self.nb_isRightToLeft;
    CGFloat fontSize = [cell fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1].pointSize;
    CGFloat leading = [StoryRowLayout leadingWidthForFontSize:fontSize];
    CGFloat titleMiddle = titleY + titleFont.lineHeight * 0.95 / 2;
    CGContextSaveGState(context);
    if ([rowLayout isEqualToString:@"timeline"]) {
        CGFloat side = 32;
        CGFloat top = MIN(MAX(titleY - 22, 8), MAX(height - side - 6, 4));
        UIColor *avatarSurface = cell.rowBackgroundColor ?: ThemeManager.shared.storyListBackgroundColor;
        [[StoryRowLayout avatarColorForSiteColor:siteColor surface:avatarSurface] setFill];
        CGRect circle = leadingRect(12, top, side, side);
        [[UIBezierPath bezierPathWithOvalInRect:circle] fill];
        [[cell roundedSiteFaviconImage] drawInRect:CGRectMake(CGRectGetMidX(circle) - 8, CGRectGetMidY(circle) - 8, 16, 16)];
    } else if ([rowLayout isEqualToString:@"block"]) {
        BOOL slim = [StoryRowLayout blockIsSlim];
        BOOL showEmblem = !slim && [ReaderAppearance isLinearOn:@"st_siteicon"];
        CGFloat blockWidth = slim ? 6 : (showEmblem ? 40 : leading);
        [siteColor setFill];
        CGRect block = leadingRect(0, 0, blockWidth, height);
        CGContextFillRect(context, block);
        if (showEmblem) {
            CGRect tile = CGRectMake(CGRectGetMidX(block) - 11, CGRectGetMidY(block) - 11, 22, 22);
            [UIColor.whiteColor setFill];
            [[UIBezierPath bezierPathWithRoundedRect:tile cornerRadius:6] fill];
            [[cell roundedSiteFaviconImage] drawInRect:CGRectInset(tile, 3, 3)];
        }
    } else if ([rowLayout isEqualToString:@"dateline"]) {
        CGFloat railX = leading + 6;
        CGFloat clockWidth = railX - 10 - 12;
        // The rail runs through every row, so the list reads as one line down the day.
        if ([StoryRowLayout datelineIsDashed]) {
            CGContextSaveGState(context);
            CGContextSetStrokeColorWithColor(context, StoryRowLayout.strongRuleColor.CGColor);
            CGContextSetLineWidth(context, 1.5);
            CGFloat dashes[] = {3, 3};
            CGContextSetLineDash(context, 0, dashes, 2);
            CGRect railRect = leadingRect(railX - 1, 0, 2, height);
            CGContextMoveToPoint(context, CGRectGetMidX(railRect), CGRectGetMinY(railRect));
            CGContextAddLineToPoint(context, CGRectGetMidX(railRect), CGRectGetMaxY(railRect));
            CGContextStrokePath(context);
            CGContextRestoreGState(context);
        } else {
            [StoryRowLayout.strongRuleColor setFill];
            CGContextFillRect(context, leadingRect(railX - 1, 0, 2, height));
        }
        [siteColor setFill];
        [[UIBezierPath bezierPathWithOvalInRect:leadingRect(railX - 4.5, titleMiddle - 4.5, 9, 9)] fill];

        // FeedDetailTableCell.m: honor st_time / ss_time for Dateline's clock while keeping the rail and bead visible,
        // and omit the clock when an embedded row (such as an undated Describe headline) has no timestamp.
        if ([ReaderAppearance isLinearOn:@"st_time"] && cell.storyTimestamp > 0) {
            NSMutableParagraphStyle *style = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
            style.lineBreakMode = NSLineBreakByClipping;
            style.alignment = rightToLeft ? NSTextAlignmentLeft : NSTextAlignmentRight;
            CGFloat leadSize = round(fontSize * 0.95 * 2) / 2;
            UIFont *leadFont = [UIFont monospacedDigitSystemFontOfSize:leadSize weight:UIFontWeightBold];
            UIFont *restFont = [UIFont monospacedDigitSystemFontOfSize:round(fontSize * 0.78 * 2) / 2 weight:UIFontWeightRegular];
            NSString *lead = [StoryRowLayout clockLeadForTimestamp:cell.storyTimestamp];
            NSString *rest = [StoryRowLayout clockRestForTimestamp:cell.storyTimestamp];
            CGFloat clockY = titleMiddle - leadFont.lineHeight / 2;
            [lead drawInRect:leadingRect(10, clockY, clockWidth, ceil(leadFont.lineHeight))
              withAttributes:@{NSFontAttributeName: leadFont, NSForegroundColorAttributeName: titleColor,
                               NSParagraphStyleAttributeName: style}];
            if (rest.length) {
                [rest drawInRect:leadingRect(10, clockY + ceil(leadFont.lineHeight), clockWidth, ceil(restFont.lineHeight))
                  withAttributes:@{NSFontAttributeName: restFont, NSForegroundColorAttributeName: metaColor,
                                   NSParagraphStyleAttributeName: style}];
            }
        }
    } else if ([rowLayout isEqualToString:@"index"]) {
        NSMutableParagraphStyle *style = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
        style.lineBreakMode = NSLineBreakByClipping;
        style.alignment = rightToLeft ? NSTextAlignmentLeft : NSTextAlignmentRight;
        BOOL monoBold = [StoryRowLayout indexIsMono];
        UIFont *font = monoBold
            ? [UIFont monospacedSystemFontOfSize:round(fontSize * 1.3) weight:UIFontWeightBold]
            : [UIFont monospacedDigitSystemFontOfSize:round(fontSize * 1.6) weight:UIFontWeightLight];
        NSString *number = [StoryRowLayout indexLabelForNumber:cell.storyIndex];
        [number drawInRect:leadingRect(0, titleMiddle - font.lineHeight / 2, leading + 12, ceil(font.lineHeight))
            withAttributes:@{NSFontAttributeName: font, NSKernAttributeName: @(-0.4),
                             NSForegroundColorAttributeName: siteInk,
                             NSParagraphStyleAttributeName: style}];
    }
    CGContextRestoreGState(context);
}

// FeedDetailTableCell.m: the byline reads site, author, time (or site, time, author when st_order/ss_order is
// "date-author"), or only the site/author+time half when Split places them above and below the row.
// Its style (ReaderAppearance.swift) makes the site stand out, keeps everything quiet, sets the site in small
// capitals, or moves the time to the trailing edge. The byline's size choice scales its text around the line's
// middle, so the row's measurements (StoryTextLayoutCache.swift) do not depend on it.
- (void)drawBylineAt:(CGPoint)origin width:(CGFloat)width within:(CGRect)r
           metaColor:(UIColor *)metaColor siteColor:(UIColor *)siteColor
           chipColor:(UIColor *)chipColor chipInk:(UIColor *)chipInk
               parts:(NBBylineParts)parts {
    // FeedDetailTableCell.m: a row layout (StoryRowLayout.swift) can take the site or the time out of the byline to
    // draw it elsewhere, drop the site's icon, and set the line its own way: Reader and Gazette carry capitals
    // through the whole line, Inbox enlarges the sender, Terminal writes the site's address, the author in lower
    // case and a time that sorts, and Chip sets the site in a pill of its color.
    NSString *rowLayout = self.activeRowLayout ?: @"standard";
    BOOL isTerminal = [rowLayout isEqualToString:@"terminal"];
    BOOL isChip = [rowLayout isEqualToString:@"chip"];
    BOOL isInbox = [rowLayout isEqualToString:@"inbox"];
    BOOL siteIsKicker = (([rowLayout isEqualToString:@"gazette"] && [StoryRowLayout isFrontPage]) ||
        ([rowLayout isEqualToString:@"section"] && cell.storyKickerIsSite)) && cell.storyKicker.length > 0;
    NSString *style = [ReaderAppearance linearChoiceForKey:@"st_meta"];
    BOOL capsThrough = [style isEqualToString:@"caps"] &&
        ([rowLayout isEqualToString:@"reader"] || [rowLayout isEqualToString:@"gazette"]);
    BOOL includeSite = (parts != NBBylinePartsAuthorAndTimeOnly);
    BOOL includeAuthorAndTime = (parts != NBBylinePartsSiteOnly);
    BOOL showSite = includeSite && cell.isRiverOrSocial && [ReaderAppearance isLinearOn:@"st_site"] && cell.siteTitle.length > 0 && !siteIsKicker;
    BOOL authorEnabled = [ReaderAppearance isLinearOn:@"st_author"];
    BOOL timeEnabled = [ReaderAppearance isLinearOn:@"st_time"] && ![rowLayout isEqualToString:@"dateline"];
    BOOL showAuthor = includeAuthorAndTime && authorEnabled && cell.storyAuthor.length > 0;
    BOOL showTime = includeAuthorAndTime && timeEnabled;
    UIImage *siteIcon = (includeSite && !siteIsKicker && [ReaderAppearance isLinearOn:@"st_siteicon"] &&
                         ([rowLayout isEqualToString:@"standard"] || ![StoryRowLayout hidesBylineFavicon]))
        ? [cell roundedSiteFaviconImage] : nil;
    BOOL showIcon = siteIcon != nil;
    BOOL timeTrailing = showTime && [style isEqualToString:@"time"];
    BOOL dateFirst = [ReaderAppearance bylineOrderIsDateFirst] && !timeTrailing;
    BOOL rightToLeft = self.nb_isRightToLeft;
    BOOL siteOnly = showSite && !authorEnabled && !timeEnabled;
    UIFont *regularFont = [ReaderAppearance bylineFontStrong:NO];
    UIFont *strongFont = siteOnly ? regularFont : [ReaderAppearance bylineFontStrong:YES];
    CGFloat lineHeight = MAX(15.0, ceil(regularFont.lineHeight));
    CGFloat lineY = origin.y - floor((lineHeight - 15.0) / 2);
    NSString *date = showTime ? (cell.storyDate ?: [Utilities formatShortDateFromTimestamp:cell.storyTimestamp]) : nil;
    if (showTime && isTerminal) {
        date = cell.storyTimestamp > 0 ? [StoryRowLayout stampForTimestamp:cell.storyTimestamp] : @"";
    }
    NSString *author = isTerminal ? [cell.storyAuthor localizedLowercaseString] : cell.storyAuthor;
    if (capsThrough) {
        date = [date localizedUppercaseString];
        author = [author localizedUppercaseString];
    }
    CGFloat x = origin.x;
    CGFloat remaining = width;

    if (showIcon) {
        CFTimeInterval faviconDrawStarted = [ReaderPerformance start];
        [siteIcon drawInRect:[self nb_directionalRect:CGRectMake(x, origin.y, 14.0, 14.0) within:r]
                   blendMode:0
                       alpha:1.0f];
        if (faviconDrawStarted > 0) [ReaderPerformance finish:@"story.favicon.draw" since:faviconDrawStarted];
        x += 20;
        remaining -= 20;
    }

    NSMutableParagraphStyle *lineStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    lineStyle.lineBreakMode = NSLineBreakByTruncatingTail;
    lineStyle.alignment = self.nb_leadingTextAlignment;
    // FeedDetailTableCell.m orders the site, author and time in the interface's direction.
    lineStyle.baseWritingDirection = self.nb_interfaceWritingDirection;
    NSMutableDictionary *regular = [@{NSFontAttributeName: regularFont, NSForegroundColorAttributeName: metaColor,
                                      NSParagraphStyleAttributeName: lineStyle} mutableCopy];
    if (capsThrough) {
        regular[NSFontAttributeName] = [regularFont fontWithSize:round(regularFont.pointSize * 0.9 * 2) / 2];
        regular[NSKernAttributeName] = @0.7;
    }

    if (remaining <= 0) return;
    if (timeTrailing && date.length) {
        CGFloat dateWidth = MIN(remaining, ceil([date sizeWithAttributes:regular].width));
        NSMutableParagraphStyle *trailingStyle = [lineStyle mutableCopy];
        trailingStyle.alignment = rightToLeft ? NSTextAlignmentLeft : NSTextAlignmentRight;
        NSMutableDictionary *trailing = [regular mutableCopy];
        trailing[NSParagraphStyleAttributeName] = trailingStyle;
        [date drawInRect:[self nb_directionalRect:CGRectMake(x + remaining - dateWidth, lineY, dateWidth, lineHeight) within:r]
          withAttributes:trailing];
        remaining -= dateWidth + 10;
        if (remaining <= 0) return;
    }

    NSMutableAttributedString *line = [NSMutableAttributedString new];
    // Terminal leaves a gap where the other rows have a dot.
    NSAttributedString *separator = [[NSAttributedString alloc] initWithString:(isTerminal ? @"  " : @" · ") attributes:regular];
    NSAttributedString *siteText = nil;
    NSAttributedString *authorText = showAuthor ? [[NSAttributedString alloc] initWithString:author attributes:regular] : nil;
    NSAttributedString *timeText = !timeTrailing && date.length ? [[NSAttributedString alloc] initWithString:date attributes:regular] : nil;
    // FeedDetailTableCell.m keeps the clock intact and shares the available space between long names.
    // FeedDetailTableCell.m measures Terminal's spaces without an RTL paragraph style, which trims them.
    CGFloat gap = isTerminal ? ceil([separator.string sizeWithAttributes:@{NSFontAttributeName: regularFont}].width)
                             : ceil(separator.size.width);
    CGFloat timeWidth = timeText ? ceil(timeText.size.width) : 0;
    // StoryRowLayout.swift includes the full date in older Terminal stamps. Tighten the two spaces
    // between fields when the domain and author would have fewer than four characters apiece.
    if (isTerminal && showSite && showAuthor && remaining - timeWidth < 6 * gap) {
        gap = floor(gap / 2);
    }
    CGFloat namesWidth = remaining;
    if (timeText) namesWidth -= timeWidth + (showSite && isChip && !showAuthor ? 8 : gap);
    if (showSite && showAuthor) namesWidth -= isChip ? 8 : gap;
    CGFloat siteLimit = showAuthor ? MAX(floor(namesWidth / 2), namesWidth - ceil(authorText.size.width)) : namesWidth;
    if (showSite && isChip) {
        // Chip: the site is a filled pill in its own color, dimmed uniformly with the whole read row.
        UIFont *chipFont = [UIFont fontWithName:@"WhitneySSm-Bold" size:round(regularFont.pointSize * 0.92 * 2) / 2] ?: strongFont;
        NSMutableParagraphStyle *chipStyle = [lineStyle mutableCopy];
        chipStyle.alignment = NSTextAlignmentCenter;
        UIColor *fill = [StoryRowLayout chipIsOutline]
            ? [chipColor colorWithAlphaComponent:0.12]
            : [StoryRowLayout chipColorForSiteColor:chipColor read:NO];
        UIColor *label = [StoryRowLayout chipIsOutline]
            ? chipInk
            : [ReaderAppearance rowInkForColor:UIColor.whiteColor
                                          tone:@"black" read:NO background:fill];
        NSDictionary *chipAttributes = @{NSFontAttributeName: chipFont,
                                         NSForegroundColorAttributeName: label,
                                         NSParagraphStyleAttributeName: chipStyle};
        CGFloat chipWidth = MIN(ceil([cell.siteTitle sizeWithAttributes:chipAttributes].width) + 16, MAX(siteLimit, 24));
        CGFloat chipHeight = ceil(chipFont.lineHeight) + 3;
        CGRect chipRect = [self nb_directionalRect:CGRectMake(x, origin.y + 7 - chipHeight / 2, chipWidth, chipHeight) within:r];
        UIBezierPath *chipPath = [UIBezierPath bezierPathWithRoundedRect:chipRect cornerRadius:chipHeight / 2];
        [fill setFill];
        [chipPath fill];
        if ([StoryRowLayout chipIsOutline]) {
            [[chipColor colorWithAlphaComponent:0.5] setStroke];
            chipPath.lineWidth = 1;
            [chipPath stroke];
        }
        [cell.siteTitle drawWithRect:CGRectMake(chipRect.origin.x + 7, chipRect.origin.y + 1, chipRect.size.width - 14, ceil(chipFont.lineHeight))
                             options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
                          attributes:chipAttributes context:nil];
        x += chipWidth + 8;
        remaining -= chipWidth + 8;
    } else if (showSite) {
        NSMutableDictionary *site = [regular mutableCopy];
        NSString *siteTitle = cell.siteTitle;
        if (isTerminal) {
            if (cell.siteDomain.length) siteTitle = cell.siteDomain;
            site[NSFontAttributeName] = strongFont;
            site[NSForegroundColorAttributeName] = siteColor;
        } else if ([style isEqualToString:@"caps"]) {
            siteTitle = [siteTitle localizedUppercaseString];
            site[NSFontAttributeName] = [strongFont fontWithSize:round(strongFont.pointSize * 10 / 11 * 2) / 2];
            site[NSKernAttributeName] = @0.6;
            site[NSForegroundColorAttributeName] = siteColor;
        } else if (![style isEqualToString:@"quiet"]) {
            site[NSFontAttributeName] = strongFont;
            site[NSForegroundColorAttributeName] = siteColor;
        }
        if (isInbox) {
            // Inbox: who it is from is larger than the rest of the line, and a step lighter once read.
            CGFloat senderSize = round(regularFont.pointSize * 1.15 * 2) / 2;
            UIFont *senderFont = cell.isRead ? [UIFont fontWithName:@"WhitneySSm-Medium" size:senderSize]
                                             : [strongFont fontWithSize:senderSize];
            site[NSFontAttributeName] = senderFont ?: strongFont;
            site[NSForegroundColorAttributeName] = siteColor;
        }
        if (siteOnly) {
            // ReaderAppearance.swift uses the byline settings directly when only the site remains.
            BOOL usesSiteInk = isTerminal || [rowLayout isEqualToString:@"tinted"];
            site[NSForegroundColorAttributeName] = usesSiteInk ? siteColor : metaColor;
        }
        siteText = [[NSAttributedString alloc] initWithString:siteTitle attributes:site];
        [line appendAttributedString:siteText];
    }
    if (dateFirst) {
        if (timeText) {
            if (line.length) [line appendAttributedString:separator];
            [line appendAttributedString:timeText];
        }
        if (authorText) {
            if (line.length) [line appendAttributedString:separator];
            [line appendAttributedString:authorText];
        }
    } else {
        if (authorText) {
            if (line.length) [line appendAttributedString:separator];
            [line appendAttributedString:authorText];
        }
        if (timeText) {
            if (line.length) [line appendAttributedString:separator];
            [line appendAttributedString:timeText];
        }
    }
    NSAttributedString *teamPill = nil;
    CGFloat teamPillWidth = 0;
    if (cell.teamReadText.length && remaining > 12) {
        // FeedDetailTableCell.m puts who on the team read the story on the byline so the line stays one line
        // and a long author is the part that gives way (TeamReading.swift).
        teamPill = [TeamStoryList pillAttributedText:cell.teamReadText
                                          isReceipts:cell.teamReadIsReceipts
                                                font:regularFont];
        teamPillWidth = MIN(ceil(teamPill.size.width) + 12, remaining);
    }
    void (^drawTeamPill)(CGFloat, CGFloat) = ^(CGFloat pillX, CGFloat pillWidth) {
        if (!teamPill || pillWidth <= 12) return;
        CGFloat pillHeight = MAX(15.0, lineHeight);
        CGRect pillRect = [self nb_directionalRect:CGRectMake(pillX, lineY - 1.5, pillWidth, pillHeight) within:r];
        CGContextRef context = UIGraphicsGetCurrentContext();
        CGContextSaveGState(context);
        if (cell.isRead) CGContextSetAlpha(context, 0.75);
        [[TeamStoryList pillBackgroundColor] setFill];
        [[UIBezierPath bezierPathWithRoundedRect:pillRect cornerRadius:pillHeight / 2.0] fill];
        [teamPill drawWithRect:[self nb_directionalRect:CGRectMake(pillX + 6, lineY - 0.5, pillWidth - 12, pillHeight) within:r]
                       options:NSStringDrawingTruncatesLastVisibleLine | NSStringDrawingUsesLineFragmentOrigin
                       context:nil];
        CGContextRestoreGState(context);
    };

    if (!line.length || remaining <= 0) {
        drawTeamPill(x, teamPillWidth);
        return;
    }
    void (^draw)(NSAttributedString *, CGFloat, CGFloat) = ^(NSAttributedString *text, CGFloat start, CGFloat span) {
        if (!text.length || span <= 0) return;
        CGRect rect = CGRectMake(start, lineY - (isInbox ? 1 : 0), span, lineHeight + (isInbox ? 3 : 0));
        [text drawWithRect:[self nb_directionalRect:rect within:r]
                   options:NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingTruncatesLastVisibleLine
                  context:nil];
    };
    CGFloat lineWidth = ceil(line.size.width);
    if (teamPill && teamPillWidth > 12) {
        if (lineWidth + 6 + teamPillWidth <= remaining) {
            draw(line, x, lineWidth);
            drawTeamPill(x + lineWidth + 6, teamPillWidth);
            return;
        }
        CGFloat pillReserve = teamPillWidth + 6;
        if (remaining > pillReserve) {
            remaining -= pillReserve;
            namesWidth -= pillReserve;
            drawTeamPill(x + remaining + 6, teamPillWidth);
        } else {
            drawTeamPill(x, teamPillWidth);
            return;
        }
    }
    if (line.size.width <= remaining || (!authorText && !siteText)) {
        draw(line, x, remaining);
        return;
    }
    if (namesWidth <= 0) {
        draw(timeText ?: line, x, remaining);
        return;
    }
    // FeedDetailTableCell.m centers the dot explicitly because a separate text run drops trailing spaces in RTL.
    NSAttributedString *dot = isTerminal ? nil : [[NSAttributedString alloc] initWithString:@"·" attributes:regular];
    CGFloat dotWidth = dot ? ceil(dot.size.width) : 0;
    CGFloat dotInset = floor((gap - dotWidth) / 2);
    if (dateFirst) {
        if (siteText && (timeText || authorText)) {
            CGFloat siteWidth = MIN(ceil(siteText.size.width), siteLimit);
            draw(siteText, x, siteWidth);
            draw(dot, x + siteWidth + dotInset, dotWidth);
            x += siteWidth + gap;
            remaining -= siteWidth + gap;
        }
        if (timeText) {
            CGFloat drawnTimeWidth = MIN(timeWidth, remaining);
            draw(timeText, x, drawnTimeWidth);
            if (authorText && remaining > drawnTimeWidth + gap) {
                draw(dot, x + drawnTimeWidth + dotInset, dotWidth);
                x += drawnTimeWidth + gap;
                remaining -= drawnTimeWidth + gap;
                draw(authorText, x, remaining);
            }
            return;
        }
        draw(authorText ?: siteText, x, remaining);
        return;
    }
    if (siteText && authorText) {
        CGFloat siteWidth = MIN(ceil(siteText.size.width), siteLimit);
        draw(siteText, x, siteWidth);
        draw(dot, x + siteWidth + dotInset, dotWidth);
        x += siteWidth + gap;
        remaining -= siteWidth + gap;
    }
    if (timeText) {
        remaining -= timeWidth + gap;
        draw(dot, x + remaining + dotInset, dotWidth);
        draw(timeText, x + remaining + gap, timeWidth);
    }
    draw(authorText ?: siteText, x, remaining);
}

@end
