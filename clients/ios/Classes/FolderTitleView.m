//
//  FolderTitleView.m
//  NewsBlur
//
//  Created by Samuel Clay on 10/2/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import <QuartzCore/QuartzCore.h>
#import "NewsBlurAppDelegate.h"
#import "FolderTitleView.h"
#import "UnreadCountView.h"
#import "NewsBlur-Swift.h"

static NSString *NBAccessibilitySlug(NSString *value) {
    if (value.length == 0) {
        return @"unknown";
    }

    NSMutableString *slug = [NSMutableString string];
    BOOL lastWasSeparator = NO;

    for (NSUInteger index = 0; index < value.length; index++) {
        unichar character = [value characterAtIndex:index];
        NSCharacterSet *alphanumeric = [NSCharacterSet alphanumericCharacterSet];

        if ([alphanumeric characterIsMember:character]) {
            [slug appendFormat:@"%C", (unichar)tolower(character)];
            lastWasSeparator = NO;
        } else if (!lastWasSeparator) {
            [slug appendString:@"-"];
            lastWasSeparator = YES;
        }
    }

    while ([slug hasPrefix:@"-"]) {
        [slug deleteCharactersInRange:NSMakeRange(0, 1)];
    }

    while ([slug hasSuffix:@"-"]) {
        [slug deleteCharactersInRange:NSMakeRange(slug.length - 1, 1)];
    }

    return slug.length ? slug : @"unknown";
}

@implementation FolderTitleView

@synthesize appDelegate;
@synthesize section;
@synthesize unreadCount;
@synthesize invisibleHeaderButton;

#if TARGET_OS_MACCATALYST
- (instancetype)initWithFrame:(CGRect)frame {
    if (self = [super initWithFrame:frame]) {
        // FolderTitleView.m redraws its text and click targets as the sidebar resizes, before window activation.
        self.contentMode = UIViewContentModeRedraw;
    }
    return self;
}
#endif

- (void)setNeedsDisplay {
    [unreadCount setNeedsDisplay];
    
    fontDescriptorSize = nil;
    
    [super setNeedsDisplay];
}

- (void) drawRect:(CGRect)rect {
    // FolderTitleView.m disables implicit UIView animations during drawRect: so recreating
    // subviews during sidebar resizes or row updates never animates their frames or scale.
    [UIView performWithoutAnimation:^{
        [self drawHeaderInRect:rect];
    }];
}

- (void)drawHeaderInRect:(CGRect)rect {
#if TARGET_OS_MACCATALYST
    // FolderTitleView.m keeps the complete folder layout and click targets when activation redraws only a dirty region.
    rect = self.bounds;
#endif
    
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    CGContextRef context = UIGraphicsGetCurrentContext();
    for (UIView *subview in self.subviews) {
        [subview removeFromSuperview];
    }
    
#if TARGET_OS_MACCATALYST
    // FolderTitleView.m preserves the shared sidebar material behind folder headings.
    self.opaque = NO;
    self.backgroundColor = UIColor.clearColor;
    CGContextClearRect(context, rect);
#else
    [UIColorFromLightSepiaMediumDarkRGB(0xF7F8F5, 0xF3E2CB, 0x48484A, 0x38383A) set];
    CGContextFillRect(context, rect);
#endif
    
    NSString *folderName = appDelegate.dictFoldersArray[section];
    NSString *collapseKey = [NSString stringWithFormat:@"folderCollapsed:%@", folderName];
    BOOL isFolderCollapsed = [userPreferences boolForKey:collapseKey];
    BOOL isSavedStoriesFeed = self.appDelegate.isSavedStoriesIntelligenceMode;
    NSInteger countWidth = 0;
    // FolderTitleView.m builds a complete translated count phrase, then places it in a folder label template.
    NSString *accessibilityCount = nil;
    BOOL accessibilityCollapsed = NO;
    NSArray *folderComponents = [folderName componentsSeparatedByString:@" ▸ "];
    NSString *folderDisplayName = folderComponents.lastObject;
    
    // FolderTitleView.m lays out with left-to-right coordinates and mirrors each frame within the header when
    // the feed list is right to left, so icons lead, counts and disclosure buttons trail, and nesting indents
    // from the right edge.
    CGRect headerBounds = rect;
#if TARGET_OS_MACCATALYST
    // FolderTitleView.m completes the outer margin already supplied by UIKit's sidebar layout.
    rect = [MacSidebarLayout contentRectForView:self bounds:headerBounds];
#endif
    // FolderTitleView.m: the feed list layouts (FeedListLayout.swift) change the reader's own folders: how far
    // a nested one is indented, whether it has an icon, and in Cards, that it is the top of a card. The rows
    // above the folders (All Site Stories, Saved Stories and the rest) keep their own look.
    BOOL isUserFolder = section > NewsBlurTopSectionAllStories && [FeedListLayout isUserFolder:folderName];
    NSInteger folderDepth = folderComponents.count - 1;
    BOOL isCardFolder = isUserFolder && [FeedListLayout isCards];
    BOOL countsLead = isUserFolder && [FeedListLayout countsLead];
    CGRect outerRect = rect;
    CGFloat indentationOffset = isUserFolder ? [FeedListLayout folderIndentForDepth:folderDepth] : folderDepth * 28;
    rect.origin.x += indentationOffset;
    rect.size.width -= indentationOffset;
    if (isCardFolder) {
        rect.origin.x += FeedListLayout.cardMargin;
        rect.size.width -= FeedListLayout.cardMargin * 2;
    }
    
    if ([folderName isEqual:@"saved_stories"]) {
        unreadCount = [[UnreadCountView alloc] initWithFrame:[self nb_directionalRect:CGRectInset(rect, 0, 2) within:headerBounds]];
        unreadCount.appDelegate = appDelegate;
        unreadCount.opaque = NO;
        unreadCount.psCount = appDelegate.savedStoriesCount;
        unreadCount.blueCount = appDelegate.savedStoriesCount;
        
        [unreadCount calculateOffsets:appDelegate.savedStoriesCount nt:0];
        countWidth = [unreadCount offsetWidth];
        [self addSubview:unreadCount];
        
        accessibilityCount = [NBLocalization plural:@"%@ stories" count:@(appDelegate.savedStoriesCount)];
    } else if ([folderName isEqual:@"saved_searches"]) {
        NSInteger count = appDelegate.savedSearchesCount;
        unreadCount = [[UnreadCountView alloc] initWithFrame:[self nb_directionalRect:CGRectInset(rect, 0, 2) within:headerBounds]];
        unreadCount.appDelegate = appDelegate;
        unreadCount.opaque = NO;
        unreadCount.psCount = count;
        unreadCount.blueCount = count;
        
        [unreadCount calculateOffsets:count nt:0];
        countWidth = [unreadCount offsetWidth];
        [self addSubview:unreadCount];
        
        accessibilityCount = [NBLocalization plural:@"%@ searches" count:@(count)];
    } else if (isFolderCollapsed && !isSavedStoriesFeed) {
        UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:folderName];
        NSInteger folderPs = counts.ps;
        NSInteger folderNt = counts.nt;
        CGRect countFrame = CGRectMake(rect.origin.x, 0, CGRectGetWidth(rect), CGRectGetHeight(rect));
        if (countsLead) {
            // Ledger: a collapsed folder's count joins the column before the names, one number as for a site.
            BOOL focusOnly = appDelegate.selectedIntelligence > 0 || folderNt == 0;
            folderPs = focusOnly ? folderPs : 0;
            folderNt = focusOnly ? 0 : folderNt;
            countFrame.size.width = MIN(74, countFrame.size.width);
        }
        unreadCount = [[UnreadCountView alloc] initWithFrame:[self nb_directionalRect:countFrame within:headerBounds]];
        unreadCount.appDelegate = appDelegate;
        unreadCount.opaque = NO;
        unreadCount.psCount = folderPs;
        unreadCount.ntCount = folderNt;
        
        [unreadCount calculateOffsets:folderPs nt:folderNt];
        countWidth = countsLead ? 0 : [unreadCount offsetWidth];
        [self addSubview:unreadCount];
        
        accessibilityCount = [NBLocalization plural:@"%@ unread stories" count:@(counts.nt)];
        accessibilityCollapsed = YES;
    } else if (UIAccessibilityIsVoiceOverRunning()) {
        UnreadCounts *counts = [appDelegate splitUnreadCountForFolder:folderName];
        
        accessibilityCount = [NBLocalization plural:@"%@ unread stories" count:@(counts.nt)];
    }
    
    // create the parent view that will hold header Label
    UIView* customView = [[UIView alloc] initWithFrame:[self nb_directionalRect:rect within:headerBounds]];
    
    // Folder title
#if !TARGET_OS_MACCATALYST
    UIColor *backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xEAECE6, 0xEBDDCC, 0x3A3A3C, 0x2C2C2E);
#endif
    // FolderTitleView.m: a folder name has its own size, color and weight (ReaderAppearance.swift).
    UIColor *textColor = [ReaderAppearance feedColorForKey:@"fl_fcolor"
                                                      base:UIColorFromLightSepiaMediumDarkRGB(0x4C4D4A, 0x5C4A3D, 0xE0E0E0, 0xE8E8E8)
                                                 strongest:UIColorFromLightSepiaMediumDarkRGB(0x000000, 0x2B2118, 0xFFFFFF, 0xFFFFFF)];
    UIFontDescriptor *boldFontDescriptor = [self fontDescriptorUsingPreferredSize:UIFontTextStyleCaption1];
    UIFont *font = [UIFont fontWithName:[ReaderAppearance fontNameForKey:@"fl_fweight"]
                                   size:round(boldFontDescriptor.pointSize * [ReaderAppearance textScaleForKey:@"fl_fsize"] * 2) / 2];
    if ([FeedListLayout usesMono]) {
        // Terminal: folders in the same fixed width face as the sites (FeedListLayout.swift).
        NSDictionary *weights = @{@"medium": @(UIFontWeightMedium), @"semibold": @(UIFontWeightBold), @"bold": @(UIFontWeightBold)};
        NSNumber *weight = weights[[ReaderAppearance choiceForKey:@"fl_fweight"]];
        font = [UIFont monospacedSystemFontOfSize:round(font.pointSize * 0.94 * 2) / 2
                                           weight:(weight ? weight.doubleValue : UIFontWeightRegular)];
    } else if ([FeedListLayout isIndex] && isUserFolder) {
        // Index: italic serif folder headings with double top rule (FeedListLayout.swift).
        UIFont *base = [UIFont systemFontOfSize:font.pointSize + 1 weight:UIFontWeightSemibold];
        UIFontDescriptor *serif = [base.fontDescriptor fontDescriptorWithDesign:UIFontDescriptorSystemDesignSerif] ?: base.fontDescriptor;
        UIFontDescriptor *italic = [serif fontDescriptorWithSymbolicTraits:(serif.symbolicTraits | UIFontDescriptorTraitItalic)] ?: serif;
        font = [UIFont fontWithDescriptor:italic size:font.pointSize + 1];
    }
    NSInteger titleOffsetY = ((rect.size.height - font.pointSize) / 2) - 1;
    NSString *folderTitle;
    BOOL isUserFolderName = NO;
    if (section == NewsBlurTopSectionDashboard) {
        folderTitle = [NBLocalization text:@"NewsBlur Dashboard"];
    } else if (section == NewsBlurTopSectionDiscoverSites) {
        folderTitle = [NBLocalization text:@"Add + Discover Sites"];
    } else if (section == NewsBlurTopSectionInfrequentSiteStories) {
        folderTitle = [NBLocalization text:@"Infrequent Site Stories"];
    } else if (section == NewsBlurTopSectionAllStories) {
        folderTitle = [NBLocalization text:@"All Site Stories"];
    } else if ([folderName isEqual:@"daily_briefing"]) {
        folderTitle = [NBLocalization text:@"Daily Briefing"];
    } else if ([folderName isEqual:@"widget_stories"]) {
        folderTitle = [NBLocalization text:@"Widget Site Stories"];
    } else if ([folderName isEqual:@"read_stories"]) {
        folderTitle = [NBLocalization text:@"Read Stories"];
    } else if ([folderName isEqual:@"river_global"]) {
        folderTitle = [NBLocalization text:@"Global Shared Stories"];
    } else if ([folderName isEqual:@"trending:well_read"]) {
        folderTitle = [NBLocalization text:@"Widely Read Stories"];
    } else if ([folderName isEqual:@"trending:long_reads"]) {
        folderTitle = [NBLocalization text:@"Long Reads"];
    } else if ([folderName isEqual:@"trending:good_reads"]) {
        folderTitle = [NBLocalization text:@"Good Reads"];
    } else if ([TimelessReadsStore isTimelessFolder:folderName]) {
        folderTitle = [TimelessReadsStore folderTitleFor:folderName];
    } else if ([folderName isEqual:@"river_blurblogs"]) {
        folderTitle = [NBLocalization text:@"All Shared Stories"];
    } else if ([folderName isEqual:@"saved_stories"]) {
        folderTitle = [NBLocalization text:@"Saved Stories"];
    } else if ([folderName isEqual:@"saved_searches"]) {
        folderTitle = [NBLocalization text:@"Saved Searches"];
    } else if ([folderName isEqual:@"try_feed"]) {
        folderTitle = [NBLocalization text:@"Trying Feed"];
    } else {
        folderTitle = folderDisplayName;
        isUserFolderName = YES;
#if !TARGET_OS_MACCATALYST
        backgroundColor = UIColorFromLightSepiaMediumDarkRGB(0xF0F2ED, 0xF3E2CB, 0x414143, 0x323234);
#endif
    }

    // FolderTitleView.m draws a team folder on the team's band, across the whole header so the team's tree reads as one
    // band with its rows (TeamFeedList.swift).
    BOOL isTeamFolder = isUserFolderName && [TeamFeedList.shared isTeamFolder:folderName];
    BOOL isTeamRoot = isTeamFolder && [TeamFeedList.shared isTeamRootFolder:folderName];
#if TARGET_OS_MACCATALYST
    unreadCount.countBackgroundColor = FeedListLayout.sidebarCountBackgroundColor;
#else
    unreadCount.countBackgroundColor = backgroundColor;
    if (isCardFolder) {
        // FolderTitleView.m: a card stands on the same ground the sites outside folders do (FeedTableCell.m).
        [UIColorFromLightSepiaMediumDarkRGB(0xF7F8F5, 0xF8ECD8, 0x48484A, 0x000000) set];
        CGContextFillRect(context, headerBounds);
    } else {
        [backgroundColor set];
        CGContextFillRect(context, isTeamFolder ? headerBounds : [self nb_directionalRect:rect within:headerBounds]);
    }
#endif
    UIColor *teamRingColor = nil;
    if (isTeamFolder) {
        if (!isCardFolder) {
            [TeamFeedListLook drawBandIn:headerBounds stripe:YES rightToLeft:self.nb_isRightToLeft];
        }
#if TARGET_OS_MACCATALYST
        teamRingColor = isCardFolder ? FeedListLayout.paperColor : [TeamFeedListLook bandOver:UIColorFromLightSepiaMediumDarkRGB(0xF0F2ED, 0xF3E2CB, 0x414143, 0x323234)];
#else
        teamRingColor = isCardFolder ? FeedListLayout.paperColor : [TeamFeedListLook bandOver:backgroundColor];
        if (!isCardFolder) {
            unreadCount.countBackgroundColor = teamRingColor;
        }
#endif
    }
    if (isCardFolder) {
        // FolderTitleView.m: Cards (FeedListLayout.swift). A top folder's heading is the rounded top of its card,
        // and a folder inside it carries the card's edges down. FeedTableCell.m draws the edges beside each
        // site and FeedsObjCViewController.m closes the card under the last one.
        unreadCount.countBackgroundColor = FeedListLayout.paperColor;
        CGFloat margin = FeedListLayout.cardMargin;
        CGRect card = CGRectMake(outerRect.origin.x + margin + 0.5, (folderDepth == 0 ? 0.5 : -FeedListLayout.cardRadius),
                                 outerRect.size.width - margin * 2 - 1, outerRect.size.height + FeedListLayout.cardRadius * 2);
        // With no site showing under it (a collapsed folder, or one the filter has emptied) the heading is
        // also the card's foot, so the card ends where the heading does.
        if ([self.appDelegate.feedsViewController headingClosesCardInSection:section]) {
            card.size.height = CGRectGetMaxY(headerBounds) - 0.5 - card.origin.y;
        }
        UIBezierPath *cardPath = [UIBezierPath bezierPathWithRoundedRect:card cornerRadius:FeedListLayout.cardRadius];
        CGContextSaveGState(context);
        CGContextClipToRect(context, headerBounds);
        [FeedListLayout.paperColor setFill];
        [cardPath fill];
        [FeedListLayout.ruleColor setStroke];
        cardPath.lineWidth = 1;
        [cardPath stroke];
        if (folderDepth == 0 && !isFolderCollapsed) {
            // A rule under the heading sets it off from the sites inside.
            [FeedListLayout.ruleColor setFill];
            CGContextFillRect(context, CGRectMake(card.origin.x, CGRectGetMaxY(headerBounds) - 1, card.size.width, 1));
        }
        CGContextRestoreGState(context);
    }
    if (isUserFolder && [FeedListLayout isIndex]) {
        // Index: editorial double top rule above each folder heading.
        [[FeedListLayout.ruleColor colorWithAlphaComponent:0.9] setFill];
        CGContextFillRect(context, CGRectMake(12, 1.5, MAX(0, outerRect.size.width - 24), 1));
        CGContextFillRect(context, CGRectMake(12, 3.5, MAX(0, outerRect.size.width - 24), 1));
    }
    if (isUserFolder && [FeedListLayout isTree] && folderDepth > 0) {
        // FolderTitleView.m: Tree (FeedListLayout.swift). The guide lines of the folders this one is inside run
        // through its heading, with a tick out to it, as FeedTableCell.m draws them beside each site.
        [FeedListLayout.ruleColor setFill];
        for (NSInteger level = 0; level < folderDepth; level++) {
            CGRect guide = CGRectMake(outerRect.origin.x + level * 28 + 19, 0, 1, CGRectGetHeight(headerBounds));
            CGContextFillRect(context, [self nb_directionalRect:guide within:headerBounds]);
        }
        CGRect tick = CGRectMake(outerRect.origin.x + (folderDepth - 1) * 28 + 19, CGRectGetMidY(headerBounds), 14, 1);
        CGContextFillRect(context, [self nb_directionalRect:tick within:headerBounds]);
    }

    UIColor *shadowColor = UIColorFromLightSepiaMediumDarkRGB(0xF0F2E9, 0xEBDDCC, 0x2C2C2E, 0x1C1C1E);
    CGContextSetShadowWithColor(context, CGSizeMake(0, 1), 0, [shadowColor CGColor]);

    NSMutableParagraphStyle *paragraphStyle = [[NSMutableParagraphStyle defaultParagraphStyle] mutableCopy];
    paragraphStyle.lineBreakMode = NSLineBreakByTruncatingTail;
    paragraphStyle.alignment = self.nb_leadingTextAlignment;
    // FolderTitleView.m orders a folder's own name by its script and a translated section name by the interface.
    if (!isUserFolderName) {
        paragraphStyle.baseWritingDirection = self.nb_interfaceWritingDirection;
    }
    // FolderTitleView.m: the Feeds style choices (ReaderAppearance.swift) can set folder names in small spaced
    // capitals.
    NSString *folderStyle = [ReaderAppearance choiceForKey:@"fl_folders"];
    UIFont *titleFont = font;
    NSMutableDictionary *titleAttributes = [@{NSFontAttributeName: font,
                                              NSForegroundColorAttributeName: textColor,
                                              NSParagraphStyleAttributeName: paragraphStyle} mutableCopy];
    if ([folderStyle isEqualToString:@"caps"]) {
        folderTitle = [folderTitle localizedUppercaseString];
        titleFont = [font fontWithSize:round(font.pointSize * 0.86)];
        titleAttributes[NSFontAttributeName] = titleFont;
        titleAttributes[NSKernAttributeName] = @(font.pointSize * 0.08);
    }
    // FolderTitleView.m: where the name starts (FeedListLayout.swift). Folders keep their icon unless
    // fl_foldericons is off; Ledger places the icon after its leading count column, and Terminal draws
    // a disclosure arrow when fl_foldericons is off so the title still clears the leading glyph.
    BOOL hidesFolderIcon = isUserFolder && [FeedListLayout hidesFolderIcon];
    BOOL usesDisclosure = isUserFolder && [FeedListLayout foldersUseDisclosure];
    BOOL hidesLeadingGlyph = hidesFolderIcon && !usesDisclosure;
    CGFloat titleX = countsLead ? (hidesLeadingGlyph ? 50.0 : 72.0) : (hidesLeadingGlyph ? 14.0 : 36.0);
    if (isUserFolder && [FeedListLayout usesMono]) {
        folderTitle = [folderTitle stringByAppendingString:@"/"];
    }
    CGFloat staffBadgeWidth = 0;
    if ([folderName isEqualToString:@"trending:timeless_reads"]) {
        // FolderTitleView.m: Render a subtle uppercase STAFF ONLY badge on the main Timeless Reads folder row.
        NSString *badgeText = @"STAFF ONLY";
        UIColor *badgeColor = UIColorFromLightSepiaMediumDarkRGB(0x8B7355, 0x7A6245, 0xA89880, 0xA89880);
        UIFont *badgeFont = [UIFont systemFontOfSize:9.0 weight:UIFontWeightMedium];
        NSDictionary *badgeAttrs = @{
            NSFontAttributeName: badgeFont,
            NSForegroundColorAttributeName: badgeColor,
            NSKernAttributeName: @(0.3),
        };
        CGSize badgeSize = [badgeText sizeWithAttributes:badgeAttrs];
        CGFloat badgeW = ceil(badgeSize.width) + 2.0;
        CGFloat badgeH = ceil(badgeSize.height) + 1.0;
        staffBadgeWidth = badgeW + 8.0;
        CGFloat badgeX = rect.origin.x + customView.frame.size.width - 36.0 - badgeW;
        CGFloat badgeY = floor((rect.size.height - badgeSize.height) / 2.0);
        [badgeText drawInRect:[self nb_directionalRect:CGRectMake(badgeX, badgeY, badgeW, badgeH) within:headerBounds]
               withAttributes:badgeAttrs];
    }
    CGFloat titleWidth = rect.size.width - titleX - 36 - countWidth - staffBadgeWidth;
    if (isTeamFolder) {
        // FolderTitleView.m: faces of who is assigned sit just before the folder's count, and the name gives way to them.
        CGFloat faceSize = MAX(14.0, round(font.pointSize * 1.3));
        CGContextSaveGState(context);
        CGContextSetShadowWithColor(context, CGSizeZero, 0, NULL);
        CGFloat facesWidth = [TeamFeedListLook drawFacesForNativeFolder:folderName
                                               trailingX:rect.origin.x + rect.size.width - 40 - countWidth
                                                    midY:CGRectGetMidY(rect)
                                                    size:faceSize
                                                    ring:teamRingColor
                                             rightToLeft:self.nb_isRightToLeft
                                                  within:headerBounds];
        CGContextRestoreGState(context);
        if (facesWidth > 0) titleWidth -= facesWidth + 6;
        NSArray *ownFeedIds = [(FeedsViewController *)appDelegate.feedsViewController ownFeedIdsForFolder:folderName];
        NSAttributedString *teamTitle = [TeamFeedListLook folderTitle:folderTitle
                                                         nativeName:folderName
                                                         ownFeedIds:ownFeedIds
                                                               font:titleFont
                                                          textColor:textColor
                                                     paragraphStyle:paragraphStyle];
        [teamTitle drawInRect:[self nb_directionalRect:CGRectMake(rect.origin.x + titleX, titleOffsetY, titleWidth, font.pointSize + 5) within:headerBounds]];
    } else {
        [folderTitle
         drawInRect:[self nb_directionalRect:CGRectMake(rect.origin.x + titleX, titleOffsetY, titleWidth, font.pointSize + 5) within:headerBounds]
         withAttributes:titleAttributes];
    }
        
    invisibleHeaderButton = [UIButton buttonWithType:UIButtonTypeCustom];
#if TARGET_OS_MACCATALYST
    // FolderTitleView.m has already positioned customView in header coordinates; its button fills that local content area.
    invisibleHeaderButton.frame = customView.bounds;
#else
    invisibleHeaderButton.frame = [self nb_directionalRect:CGRectMake(rect.origin.x, 0, customView.frame.size.width, customView.frame.size.height) within:customView.bounds];
#endif
    invisibleHeaderButton.layer.cornerRadius = 10;
    invisibleHeaderButton.clipsToBounds = YES;
    invisibleHeaderButton.alpha = .2;
    invisibleHeaderButton.backgroundColor = self.selectionColor;
    invisibleHeaderButton.tag = section;
    invisibleHeaderButton.accessibilityIdentifier = [NSString stringWithFormat:@"folder-header-%@",
                                                     NBAccessibilitySlug(folderName)];
    if (accessibilityCollapsed) {
        invisibleHeaderButton.accessibilityLabel = [NSString stringWithFormat:[NBLocalization text:@"%1$@ folder, collapsed, %2$@"], folderTitle, accessibilityCount];
    } else if (accessibilityCount) {
        invisibleHeaderButton.accessibilityLabel = [NSString stringWithFormat:[NBLocalization text:@"%1$@ folder, %2$@"], folderTitle, accessibilityCount];
    } else {
        invisibleHeaderButton.accessibilityLabel = [NSString stringWithFormat:[NBLocalization text:@"%@ folder"], folderTitle];
    }
    if (isTeamFolder) {
        // FolderTitleView.m reads a team folder's teammates, assignees and read mode after its name.
        invisibleHeaderButton.accessibilityHint = [(FeedsViewController *)appDelegate.feedsViewController teamAccessibilityDetailForFolder:folderName];
    }
    invisibleHeaderButton.accessibilityTraits = UIAccessibilityTraitNone;
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(didSelectSectionHeader:)
                    forControlEvents:UIControlEventTouchUpInside];
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(sectionTapped:)
                    forControlEvents:UIControlEventTouchDown];
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(sectionUntapped:)
                    forControlEvents:UIControlEventTouchUpInside];
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(sectionUntappedOutside:)
                    forControlEvents:UIControlEventTouchUpOutside];
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(sectionUntappedOutside:)
                    forControlEvents:UIControlEventTouchCancel];
    [invisibleHeaderButton addTarget:appDelegate.feedsViewController
                              action:@selector(sectionUntappedOutside:)
                    forControlEvents:UIControlEventTouchDragOutside];
    [customView addSubview:invisibleHeaderButton];
    
    if (!appDelegate.hasNoSites) {
        NSInteger disclosureHeight = 29;
        UIButton *disclosureButton = [UIButton buttonWithType:UIButtonTypeCustom];
        // FolderTitleView.m points the collapsed disclosure arrow toward the reading direction.
        UIImage *collapsedImage = [UIImage imageNamed:@"disclosure.png"];
        if (self.nb_isRightToLeft) {
            collapsedImage = [collapsedImage imageWithHorizontallyFlippedOrientation];
        }
        UIImage *disclosureImage = collapsedImage;
        [disclosureButton setImage:disclosureImage forState:UIControlStateNormal];
        disclosureButton.frame = [self nb_directionalRect:CGRectMake(customView.frame.size.width - 32, CGRectGetMidY(rect)-disclosureHeight/2-1, disclosureHeight, disclosureHeight) within:customView.bounds];

        // Add collapse-all button for All Site Stories
        if (section == NewsBlurTopSectionAllStories) {
            BOOL anyExpanded = [appDelegate.feedsViewController anyFolderExpanded];
            UIImage *disclosureImage = anyExpanded ?
                [UIImage imageNamed:@"disclosure_down.png"] :
                collapsedImage;
            [disclosureButton setImage:disclosureImage forState:UIControlStateNormal];

            disclosureButton.tag = section;
            [disclosureButton addTarget:appDelegate.feedsViewController action:@selector(didToggleAllFolders:) forControlEvents:UIControlEventTouchUpInside];

            UIImage *disclosureBorder = [UIImage imageNamed:@"disclosure_border"];
            if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleSepia]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_sepia"];
            } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleMedium]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_medium"];
            } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleDark]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_dark"];
            }
            [disclosureBorder drawInRect:[self nb_directionalRect:CGRectMake(rect.origin.x + customView.frame.size.width - 32, CGRectGetMidY(rect)-disclosureHeight/2 - 1, disclosureHeight, disclosureHeight) within:headerBounds]];
        // Add collapse button to regular folders and Timeless Reads
        } else if (section != NewsBlurTopSectionDashboard && section != NewsBlurTopSectionDiscoverSites && section != NewsBlurTopSectionInfrequentSiteStories && ![folderName isEqual:@"daily_briefing"] && ![folderName isEqual:@"read_stories"] && ![folderName isEqual:@"interactions"] && ![folderName isEqual:@"river_global"] && (![folderName hasPrefix:@"trending:"] || [folderName isEqualToString:@"trending:timeless_reads"]) && ![folderName isEqual:@"widget_stories"] && ![folderName isEqual:@"try_feed"]) {
            if (!isFolderCollapsed) {
                UIImage *disclosureImage = [UIImage imageNamed:@"disclosure_down.png"];
                [disclosureButton setImage:disclosureImage forState:UIControlStateNormal];
            }

            disclosureButton.tag = section;
            [disclosureButton addTarget:appDelegate.feedsViewController action:@selector(didCollapseFolder:) forControlEvents:UIControlEventTouchUpInside];

            UIImage *disclosureBorder = [UIImage imageNamed:@"disclosure_border"];
            if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleSepia]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_sepia"];
            } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleMedium]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_medium"];
            } else if ([[[ThemeManager themeManager] effectiveTheme] isEqualToString:ThemeStyleDark]) {
                disclosureBorder = [UIImage imageNamed:@"disclosure_border_dark"];
            }
            [disclosureBorder drawInRect:[self nb_directionalRect:CGRectMake(rect.origin.x + customView.frame.size.width - 32, CGRectGetMidY(rect)-disclosureHeight/2 - 1, disclosureHeight, disclosureHeight) within:headerBounds]];
        } else {
            // Dashboard/Infrequent/other special sections don't get a button
            [disclosureButton setUserInteractionEnabled:NO];
        }
        [customView addSubview:disclosureButton];
    }
    
    UIImage *folderImage;
    int folderImageViewX = 10;
    BOOL allowLongPress = NO;
    BOOL hasCustomIcon = NO;
    int width = 20;
    int height = 20;

    if (section == NewsBlurTopSectionDashboard) {
        folderImage = [UIImage imageNamed:@"saved-stories"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = YES;
    } else if (section == NewsBlurTopSectionDiscoverSites) {
        folderImage = [UIImage imageNamed:@"discover"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = NO;
    } else if (section == NewsBlurTopSectionInfrequentSiteStories) {
        folderImage = [UIImage imageNamed:@"ak-icon-infrequent.png"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = YES;
    } else if ([folderName isEqual:@"daily_briefing"]) {
        folderImage = [UIImage imageNamed:@"briefing"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = NO;
    } else if (section == NewsBlurTopSectionAllStories) {
        folderImage = [UIImage imageNamed:@"all-stories"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = NO;
    } else if ([folderName isEqual:@"river_global"]) {
        folderImage = [UIImage imageNamed:@"global-shares"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([folderName isEqual:@"trending:well_read"]) {
        folderImage = [UIImage imageNamed:@"trending-well-read"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([folderName isEqual:@"trending:long_reads"]) {
        folderImage = [UIImage imageNamed:@"trending-long-reads"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([folderName isEqual:@"trending:good_reads"]) {
        folderImage = [UIImage systemImageNamed:@"star.fill"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([TimelessReadsStore isTimelessFolder:folderName]) {
        folderImage = [TimelessReadsStore folderIconFor:folderName];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([folderName isEqual:@"river_blurblogs"]) {
        folderImage = [UIImage imageNamed:@"all-shares"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 8;
        }
    } else if ([folderName isEqual:@"saved_searches"]) {
        folderImage = [UIImage imageNamed:@"search"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
    } else if ([folderName isEqual:@"saved_stories"]) {
        folderImage = [UIImage imageNamed:@"saved-stories"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
    } else if ([folderName isEqual:@"read_stories"]) {
        folderImage = [UIImage imageNamed:@"indicator-unread"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
    } else if ([folderName isEqual:@"widget_stories"]) {
        folderImage = [UIImage imageNamed:@"g_icn_folder_widget.png"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
    } else if ([folderName isEqual:@"try_feed"]) {
        folderImage = [UIImage imageNamed:@"discover"];
        if (!appDelegate.isPhone) {
            folderImageViewX = 10;
        } else {
            folderImageViewX = 7;
        }
    } else {
        // Check for custom folder icon first
        NSDictionary *customIcon = appDelegate.dictFolderIcons[folderName];
        if (customIcon && ![customIcon[@"icon_type"] isEqualToString:@"none"]) {
            UIImage *customImage = [CustomIconRenderer renderIcon:customIcon size:CGSizeMake(width, height)];
            if (customImage) {
                folderImage = customImage;
                hasCustomIcon = YES;
            }
        }

        // Fall back to default folder icon if no custom icon
        if (!folderImage) {
            if (isFolderCollapsed) {
                folderImage = [UIImage imageNamed:@"folder-closed"];
            } else {
                folderImage = [UIImage imageNamed:@"folder-open"];
            }
        }
        if (!appDelegate.isPhone) {
        } else {
            folderImageViewX = 7;
        }
        allowLongPress = YES;
    }

    if (isUserFolder && countsLead) {
        folderImageViewX = 50;
    }

    // Only tint default icons, not custom icons (custom icons already have their color applied)
    if (isTeamRoot && !hasCustomIcon) {
        // FolderTitleView.m marks the team's top level folder with the team glyph in the team's blue.
        folderImage = [TeamFeedListLook teamGlyphWithPointSize:14] ?: folderImage;
        hasCustomIcon = YES;
    }
    if (!hasCustomIcon) {
        folderImage = [folderImage imageWithTintColor:UIColorFromLightDarkRGB(0x95968F, 0x95968F)];
    }
    
    CGRect rawFolderImageRect = CGRectMake(rect.origin.x + folderImageViewX, CGRectGetMidY(rect)-height/2, width, height);
    CGRect folderImageRect = [self nb_directionalRect:rawFolderImageRect within:headerBounds];
    if (isUserFolder && [FeedListLayout foldersUseDisclosure]) {
        // FolderTitleView.m: Terminal puts a disclosure arrow where the folder's icon was when fl_foldericons
        // is off (FeedListLayout.swift): down for an open folder, toward the reading direction for a closed one.
        CGFloat middleX = CGRectGetMidX(folderImageRect);
        CGFloat middleY = CGRectGetMidY(folderImageRect);
        UIBezierPath *arrow = [UIBezierPath bezierPath];
        if (isFolderCollapsed) {
            CGFloat direction = self.nb_isRightToLeft ? -1 : 1;
            [arrow moveToPoint:CGPointMake(middleX - 3 * direction, middleY - 5)];
            [arrow addLineToPoint:CGPointMake(middleX + 4 * direction, middleY)];
            [arrow addLineToPoint:CGPointMake(middleX - 3 * direction, middleY + 5)];
        } else {
            [arrow moveToPoint:CGPointMake(middleX - 5, middleY - 3)];
            [arrow addLineToPoint:CGPointMake(middleX + 5, middleY - 3)];
            [arrow addLineToPoint:CGPointMake(middleX, middleY + 4)];
        }
        [arrow closePath];
        CGContextSaveGState(context);
        CGContextSetShadowWithColor(context, CGSizeZero, 0, NULL);
        [[UIColorFromLightDarkRGB(0x95968F, 0x95968F) colorWithAlphaComponent:0.8] setFill];
        [arrow fill];
        CGContextRestoreGState(context);
    } else if (!hidesFolderIcon) {
        CGRect drawRect = rawFolderImageRect;
        if (isTeamRoot && folderImage.size.width > 0 && folderImage.size.height > 0) {
            // FolderTitleView.m keeps the wide team glyph's proportions inside the folder icon's square.
            CGFloat scale = MIN(width / folderImage.size.width, height / folderImage.size.height);
            CGSize fitted = CGSizeMake(folderImage.size.width * scale, folderImage.size.height * scale);
            drawRect = CGRectMake(CGRectGetMidX(drawRect) - fitted.width / 2, CGRectGetMidY(drawRect) - fitted.height / 2,
                                  fitted.width, fitted.height);
        }
        [folderImage drawInRect:[self nb_directionalRect:drawRect within:headerBounds]];
    }
    
    [customView setAutoresizingMask:UIViewAutoresizingNone];
    
    if (isFolderCollapsed && !isSavedStoriesFeed) {
        [self insertSubview:customView belowSubview:unreadCount];
    } else {
        [self addSubview:customView];
    }

    if (allowLongPress) {
        UILongPressGestureRecognizer *longpress = [[UILongPressGestureRecognizer alloc]
                                                   initWithTarget:self action:@selector(handleLongPress:)];
        longpress.minimumPressDuration = 1.0;
        longpress.delegate = self;
        [self addGestureRecognizer:longpress];
    }
}

- (UIFontDescriptor *)fontDescriptorUsingPreferredSize:(NSString *)textStyle {
    if (fontDescriptorSize) return fontDescriptorSize;

    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    UIFontDescriptor *fontDescriptor = [UIFontDescriptor preferredFontDescriptorWithTextStyle: textStyle];
    fontDescriptorSize = [fontDescriptor fontDescriptorWithSymbolicTraits: UIFontDescriptorTraitBold];

    if (![userPreferences boolForKey:@"use_system_font_size"]) {
        if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xs"]) {
            fontDescriptorSize = [fontDescriptorSize fontDescriptorWithSize:11.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"small"]) {
            fontDescriptorSize = [fontDescriptorSize fontDescriptorWithSize:13.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"medium"]) {
            fontDescriptorSize = [fontDescriptorSize fontDescriptorWithSize:14.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"large"]) {
            fontDescriptorSize = [fontDescriptorSize fontDescriptorWithSize:17.0f];
        } else if ([[userPreferences stringForKey:@"feed_list_font_size"] isEqualToString:@"xl"]) {
            fontDescriptorSize = [fontDescriptorSize fontDescriptorWithSize:19.0f];
        }
    }
    
    return fontDescriptorSize;
}

- (void)handleLongPress:(UILongPressGestureRecognizer *)gestureRecognizer {
    if (gestureRecognizer.state != UIGestureRecognizerStateBegan) return;
    if (section < NewsBlurTopSectionInfrequentSiteStories) return;
    
    NSUserDefaults *preferences = [NSUserDefaults standardUserDefaults];
    NSString *longPressTitle = [preferences stringForKey:@"long_press_feed_title"];
    NSString *folderTitle = [appDelegate.dictFoldersArray objectAtIndex:section];
    NSArray *feedIds = [self.appDelegate feedIdsForFolderTitle:folderTitle];
    NSString *collectionTitle = [folderTitle isEqual:@"everything"] ? @"everything" : @"entire folder";
    
    if ([longPressTitle isEqualToString:@"mark_read_choose_days"]) {
        [self.appDelegate showMarkReadMenuWithFeedIds:feedIds collectionTitle:collectionTitle sourceView:self sourceRect:self.bounds completionHandler:^(BOOL marked){
            [self.appDelegate.folderCountCache removeObjectForKey:folderTitle];
            [self.appDelegate.feedsViewController sectionUntappedOutside:self.invisibleHeaderButton];
            [self.appDelegate.feedsViewController.feedTitlesTable reloadData];
        }];
    } else if ([longPressTitle isEqualToString:@"mark_read_immediate"]) {
        [self.appDelegate.folderCountCache removeObjectForKey:folderTitle];
        [self.appDelegate.feedsViewController markFeedsRead:feedIds cutoffDays:0];
        [self.appDelegate.feedsViewController.feedTitlesTable reloadData];
    }
}

@end
