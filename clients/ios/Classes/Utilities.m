#import "NewsBlur-Swift.h"
//
//  Utilities.m
//  NewsBlur
//
//  Created by Samuel Clay on 10/17/11.
//  Copyright (c) 2011 NewsBlur. All rights reserved.
//

#import "Utilities.h"
#import <CommonCrypto/CommonCrypto.h>

void drawLinearGradient(CGContextRef context, CGRect rect, CGColorRef startColor, 
                        CGColorRef  endColor) {
    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
    CGFloat locations[] = { 0.0, 1.0 };
    
    NSArray *colors = [NSArray arrayWithObjects:(__bridge id)startColor, (__bridge id)endColor, nil];
    
    CGGradientRef gradient = CGGradientCreateWithColors(colorSpace, 
                                                        (__bridge CFArrayRef) colors, locations);
    
    CGPoint startPoint = CGPointMake(CGRectGetMidX(rect), CGRectGetMinY(rect));
    CGPoint endPoint = CGPointMake(CGRectGetMidX(rect), CGRectGetMaxY(rect));
    
    CGContextSaveGState(context);
    CGContextAddRect(context, rect);
    CGContextClip(context);
    CGContextDrawLinearGradient(context, gradient, startPoint, endPoint, 0);
    CGContextRestoreGState(context);
    
    CGGradientRelease(gradient);
    CGColorSpaceRelease(colorSpace);
}

@implementation Utilities

+ (BOOL)usesSystemVerticalBar:(UITraitCollection *)traits {
    // Utilities.m keeps newer UIKit symbols out of Swift when building with an earlier SDK.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        return traits.verticalBarEdge != UIVerticalBarEdgeUnspecified;
    }
#endif
    return NO;
}

+ (void)updateVerticalBarConfigurationForViewController:(UIViewController *)controller {
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        [controller setNeedsUpdateOfVerticalBarConfiguration];
    }
#endif
}

+ (void)keepBarButtonInHorizontalBar:(UIBarButtonItem *)item {
    // Utilities.m keeps the native leading title item out of Duo's side rail without requiring newer Swift SDK symbols.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        item.axisBehavior = UIBarButtonItemAxisBehaviorHorizontalOnly;
    }
#endif
}

+ (BOOL)divisionReservedRegionInView:(UIView *)view
                               frame:(CGRect *)outFrame
                            isActive:(BOOL *)outIsActive {
    // Utilities.m bridges UIView.reservedRegions(ofKind: .division) so earlier SDKs and Mac Catalyst still build.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        NSArray<UIViewReservedRegion *> *regions =
            [view reservedRegionsOfKind:[UIViewReservedRegionKind divisionRegionKind]
                                options:UIViewReservedRegionQueryOptionsIncludeInactive];
        UIViewReservedRegion *selected = nil;
        for (UIViewReservedRegion *region in regions) {
            CGRect rect = region.frame;
            if (CGRectIsNull(rect) || CGRectIsInfinite(rect)) continue;
            if (rect.size.width <= 0 && rect.size.height <= 0) continue;
            if (region.isActive) {
                selected = region;
                break;
            }
            if (!selected) {
                selected = region;
            }
        }
        if (selected) {
            if (outFrame) *outFrame = selected.frame;
            if (outIsActive) *outIsActive = selected.isActive;
            return YES;
        }
    }
#endif
    if (outFrame) *outFrame = CGRectNull;
    if (outIsActive) *outIsActive = NO;
    return NO;
}

+ (NSArray<NSValue *> *)occlusionReservedRegionsInView:(UIView *)view {
    // Utilities.m bridges UIView.reservedRegions(ofKind: .occlusion) so earlier SDKs and Mac Catalyst still build.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        NSArray<UIViewReservedRegion *> *regions =
            [view reservedRegionsOfKind:[UIViewReservedRegionKind occlusionRegionKind]
                                options:UIViewReservedRegionQueryOptionsNone];
        NSMutableArray<NSValue *> *frames = [NSMutableArray arrayWithCapacity:regions.count];
        for (UIViewReservedRegion *region in regions) {
            CGRect rect = region.frame;
            if (!region.isActive || CGRectIsNull(rect) || CGRectIsInfinite(rect)) continue;
            if (rect.size.width <= 0 || rect.size.height <= 0) continue;
            [frames addObject:[NSValue valueWithCGRect:rect]];
        }
        return [frames copy];
    }
#endif
    return @[];
}

+ (void)configureCompactHorizontalBarItem:(UIBarButtonItem *)item compact:(BOOL)compact {
    // Utilities.m bridges iOS 26/27 horizontal bar compaction so earlier SDKs and Mac Catalyst still build.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
    if (@available(iOS 26.0, *)) {
        item.hidesSharedBackground = compact;
    }
#endif
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
    if (@available(iOS 27.0, *)) {
        item.paddingRemoved = compact;
        item.visibilityPriority = compact
            ? UIBarButtonItemVisibilityPriorityHigh
            : UIBarButtonItemVisibilityPriorityStandard;
    }
#endif
}

+ (nullable id<UIInteraction>)installHingeInteractionOnView:(UIView *)view
                                                    handler:(void (^)(NBDuoHingeStatus status, CGFloat angleRadians, BOOL available))handler {
    // Utilities.m bridges UIHingeInteraction so Duo posture logic stays in Swift while compiling cleanly on older SDKs.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
    if (@available(iOS 27.1, *)) {
        UIHingeInteraction *interaction = [[UIHingeInteraction alloc] initWithUpdateHandler:^(UIHingeInteraction * _Nonnull _, UIHingeInteractionUpdate * _Nonnull update) {
            UIHinge *hinge = update.hinge;
            if (!hinge) {
                handler(NBDuoHingeStatusUnknown, 0, NO);
                return;
            }
            NBDuoHingeStatus mapped = NBDuoHingeStatusUnknown;
            switch (hinge.status) {
                case UIHingeStatusClosed:
                    mapped = NBDuoHingeStatusClosed;
                    break;
                case UIHingeStatusPartiallyOpen:
                    mapped = NBDuoHingeStatusPartiallyOpen;
                    break;
                case UIHingeStatusFullyOpen:
                    mapped = NBDuoHingeStatusFullyOpen;
                    break;
                default:
                    mapped = NBDuoHingeStatusUnknown;
                    break;
            }
            handler(mapped, hinge.angle, YES);
        }];
        [view addInteraction:interaction];
        return interaction;
    }
#endif
    return nil;
}

+ (dispatch_block_t)beginNavigationBarMinimization:(UINavigationItem *)item {
    // Utilities.m returns an ownership-aware restore operation while keeping newer UIKit configuration types out of Swift.
#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
    if (@available(iOS 27.0, *)) {
        UIBarMinimization *previous = [item.navigationBarMinimization copy];
        UIBarMinimization *configuration = [previous copy];
        configuration.minimizationBehavior = UIBarMinimizationBehaviorOnScrollDown;
        configuration.safeAreaAdjustment = UIBarMinimizationSafeAreaAdjustmentEnabled;
        configuration.restorationBehavior = UIBarMinimizationRestorationBehaviorAutomatic;
        item.navigationBarMinimization = configuration;
        UIBarMinimization *installed = item.navigationBarMinimization;
        return [^{
            if (item.navigationBarMinimization == installed) {
                item.navigationBarMinimization = previous;
            }
        } copy];
    }
#endif
    return ^{};
}

+ (void)drawLinearGradientWithRect:(CGRect)rect startColor:(CGColorRef)startColor endColor:(CGColorRef)endColor {
    CGContextRef context = UIGraphicsGetCurrentContext(); 
    CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
    CGFloat locations[] = { 0.0, 1.0 };
    
    NSArray *colors = [NSArray arrayWithObjects:(__bridge id)startColor, (__bridge id)endColor, nil];
    
    CGGradientRef gradient = CGGradientCreateWithColors(colorSpace, 
                                                        (__bridge CFArrayRef) colors, locations);
    
    CGPoint startPoint = CGPointMake(CGRectGetMidX(rect), CGRectGetMinY(rect));
    CGPoint endPoint = CGPointMake(CGRectGetMidX(rect), CGRectGetMaxY(rect));
    
    CGContextSaveGState(context);
    CGContextAddRect(context, rect);
    CGContextClip(context);
    
    CGContextDrawLinearGradient(context, gradient, startPoint, endPoint, 0);
    CGContextRestoreGState(context);
    
    CGGradientRelease(gradient);
    CGColorSpaceRelease(colorSpace);
}

+ (UIImage *)roundCorneredImage:(UIImage*)orig radius:(CGFloat)r {
    return [self roundCorneredImage:orig radius:r convertToSize:orig.size];
}

+ (UIImage *)roundCorneredImage:(UIImage*)orig radius:(CGFloat)r convertToSize:(CGSize)size {
    if (!orig) return nil;
    UIGraphicsBeginImageContextWithOptions(size, NO, 0);
    [[UIBezierPath bezierPathWithRoundedRect:(CGRect){CGPointZero, size}
                                cornerRadius:r] addClip];
    [orig drawInRect:(CGRect){CGPointZero, size}];
    UIImage* result = UIGraphicsGetImageFromCurrentImageContext();
    UIGraphicsEndImageContext();
    return result;
}

+ (UIImage *)templateImageNamed:(NSString *)imageName sized:(CGFloat)size {
    UIImage *image = [self imageWithImage:[UIImage imageNamed:imageName] convertToSize:CGSizeMake(size, size)];
    
    image = [image imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    
    return image;
}

+ (UIImage *)imageNamed:(NSString *)imageName sized:(CGFloat)size {
    return [self imageWithImage:[UIImage imageNamed:imageName] convertToSize:CGSizeMake(size, size)];
}

+ (UIImage *)imageWithImage:(UIImage *)image convertToSize:(CGSize)size {
    UIGraphicsBeginImageContextWithOptions(size, NO, 0);
    [image drawInRect:CGRectMake(0, 0, size.width, size.height)];
    UIImage *destImage = UIGraphicsGetImageFromCurrentImageContext();
    UIGraphicsEndImageContext();
    return destImage;
}

// These methods were an experiment in replacing the offline image filenames while tracing the images not appearing; an improvement, but skip for now; keep for future consideration.

//+ (NSString *)removeIllegalCharactersForFilename:(NSString *)filename {
//    NSCharacterSet *illegalCharacterSet = [NSCharacterSet characterSetWithCharactersInString:@"\\/:"];
//    NSString *cleanedFilename = [[filename componentsSeparatedByCharactersInSet:illegalCharacterSet] componentsJoinedByString:@"-"];
//    
//    return cleanedFilename;
//}
//
//+ (NSUInteger)checksum:(NSString *)string {
//    NSUInteger base = string.length;
//    NSUInteger result = base * base;
//    
//    for (NSUInteger i = 0; i < string.length; i++) {
//        result = (result + ([string characterAtIndex:i] * (i + 34)) + (732 * i) + (base * (i + 83))) % 999999999;
//    }
//    
//    return result;
//}
//
//+ (NSString *)md5:(NSString *)string storyHash:(NSString *)storyHash {
//    NSUInteger checksum = [self checksum:string];
//    NSString *cleanedStoryHash = [self removeIllegalCharactersForFilename:storyHash];
//    return [NSString stringWithFormat:@"%@-%@-%@", cleanedStoryHash, @(checksum), [self md5:string]];
//}

+ (NSString *)md5:(NSString *)string {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    const char *cStr = [string UTF8String];
    unsigned char result[16];
    CC_MD5( cStr, (CC_LONG)strlen(cStr), result ); // This is the md5 call
    return [NSString stringWithFormat:
            @"%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x",
            result[0], result[1], result[2], result[3],
            result[4], result[5], result[6], result[7],
            result[8], result[9], result[10], result[11],
            result[12], result[13], result[14], result[15]
            ];  
#pragma GCC diagnostic pop
}

+ (NSString *)formatLongDateFromTimestamp:(NSInteger)timestamp {
    if (!timestamp) timestamp = [[NSDate date] timeIntervalSince1970];
    
    NSDate *date = [NSDate dateWithTimeIntervalSince1970:(double)timestamp];
    
    static NSCalendar *calendar = nil;
    static NSDateFormatter *todayFormatter = nil;
    static NSDateFormatter *otherFormatter = nil;
    
    if (!calendar || !todayFormatter || !otherFormatter) {
        calendar = [NSCalendar currentCalendar];
        
        todayFormatter = [NSDateFormatter new];
        todayFormatter.dateStyle = NSDateFormatterNoStyle;
        todayFormatter.timeStyle = NSDateFormatterShortStyle;
        
        otherFormatter = [NSDateFormatter new];
        otherFormatter.dateStyle = NSDateFormatterLongStyle;
        otherFormatter.timeStyle = NSDateFormatterShortStyle;
        otherFormatter.doesRelativeDateFormatting = YES;
    }
    
    // Utilities.m writes a non-English interface's story dates in its language (NBLocalization.swift); English
    // keeps the device-locale format it always had.
    NSDateFormatter *interfaceFormatter = [NBLocalization interfaceDateFormatterWithDateStyle:NSDateFormatterLongStyle
                                                                                   timeStyle:NSDateFormatterShortStyle
                                                                                    relative:YES];
    return [interfaceFormatter ?: otherFormatter stringFromDate:date];
    
    
    
    
    
    /*
    static NSDateFormatter *dateFormatter = nil;
    static NSDateFormatter *todayFormatter = nil;
    static NSDateFormatter *yesterdayFormatter = nil;
    static NSDateFormatter *formatterPeriod = nil;
    
    NSDate *today = [NSDate date];
    NSDateComponents *components = [[NSCalendar currentCalendar]
                                    components:NSIntegerMax
                                    fromDate:today];
    [components setHour:0];
    [components setMinute:0];
    [components setSecond:0];
    NSDate *midnight = [[NSCalendar currentCalendar] dateFromComponents:components];
    NSDate *yesterday = [NSDate dateWithTimeInterval:-60*60*24 sinceDate:midnight];
    
    if (!dateFormatter || !todayFormatter || !yesterdayFormatter || !formatterPeriod) {
        dateFormatter = [[NSDateFormatter alloc] init];
        [dateFormatter setDateFormat:@"EEEE, MMMM d'Sth', y h:mm"];
        todayFormatter = [[NSDateFormatter alloc] init];
        [todayFormatter setDateFormat:@"'Today', MMMM d'Sth' h:mm"];
        yesterdayFormatter = [[NSDateFormatter alloc] init];
        [yesterdayFormatter setDateFormat:@"'Yesterday', MMMM d'Sth' h:mm"];
        formatterPeriod = [[NSDateFormatter alloc] init];
        [formatterPeriod setDateFormat:@"a"];
    }
    
    NSString *dateString;
    if ([date compare:midnight] == NSOrderedDescending) {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [todayFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    } else if ([date compare:yesterday] == NSOrderedDescending) {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [yesterdayFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    } else {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [dateFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    }
    dateString = [dateString stringByReplacingOccurrencesOfString:@"Sth"
                                                       withString:[Utilities suffixForDayInDate:date]];

    return dateString;
     */
}

+ (NSString *)formatShortDateFromTimestamp:(NSInteger)timestamp {
    if (!timestamp) timestamp = [[NSDate date] timeIntervalSince1970];
    
    NSDate *date = [NSDate dateWithTimeIntervalSince1970:(double)timestamp];
    
    static NSCalendar *calendar = nil;
    static NSDateFormatter *todayFormatter = nil;
    static NSDateFormatter *otherFormatter = nil;
    
    if (!calendar || !todayFormatter || !otherFormatter) {
        calendar = [NSCalendar currentCalendar];
        
        todayFormatter = [NSDateFormatter new];
        todayFormatter.dateStyle = NSDateFormatterNoStyle;
        todayFormatter.timeStyle = NSDateFormatterShortStyle;
        
        otherFormatter = [NSDateFormatter new];
        otherFormatter.dateStyle = NSDateFormatterMediumStyle;
        otherFormatter.timeStyle = NSDateFormatterShortStyle;
        otherFormatter.doesRelativeDateFormatting = YES;
    }
    
    // Utilities.m writes a non-English interface's dates in its language (NBLocalization.swift).
    if ([calendar isDateInToday:date]) {
        NSDateFormatter *interfaceFormatter = [NBLocalization interfaceDateFormatterWithDateStyle:NSDateFormatterNoStyle
                                                                                       timeStyle:NSDateFormatterShortStyle
                                                                                        relative:NO];
        return [interfaceFormatter ?: todayFormatter stringFromDate:date];
    } else {
        NSDateFormatter *interfaceFormatter = [NBLocalization interfaceDateFormatterWithDateStyle:NSDateFormatterMediumStyle
                                                                                       timeStyle:NSDateFormatterShortStyle
                                                                                        relative:YES];
        return [interfaceFormatter ?: otherFormatter stringFromDate:date];
    }
    
    /*
    static NSDateFormatter *dateFormatter = nil;
    static NSDateFormatter *todayFormatter = nil;
    static NSDateFormatter *yesterdayFormatter = nil;
    static NSDateFormatter *formatterPeriod = nil;
    
    NSDate *today = [NSDate date];
    NSDateComponents *components = [[NSCalendar currentCalendar]
                                    components:NSIntegerMax
                                    fromDate:today];
    [components setHour:0];
    [components setMinute:0];
    [components setSecond:0];
    NSDate *midnight = [[NSCalendar currentCalendar] dateFromComponents:components];
    NSDate *yesterday = [NSDate dateWithTimeInterval:-60*60*24 sinceDate:midnight];
    
    if (!dateFormatter || !todayFormatter || !yesterdayFormatter || !formatterPeriod) {
        dateFormatter = [[NSDateFormatter alloc] init];
        [dateFormatter setDateFormat:@"dd LLL y, h:mm"];
        todayFormatter = [[NSDateFormatter alloc] init];
        [todayFormatter setDateFormat:@"h:mm"];
        yesterdayFormatter = [[NSDateFormatter alloc] init];
        [yesterdayFormatter setDateFormat:@"'Yesterday', h:mm"];
        formatterPeriod = [[NSDateFormatter alloc] init];
        [formatterPeriod setDateFormat:@"a"];
    }

    NSString *dateString;
    if ([date compare:midnight] == NSOrderedDescending) {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [todayFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    } else if ([date compare:yesterday] == NSOrderedDescending) {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [yesterdayFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    } else {
        dateString = [NSString stringWithFormat:@"%@%@",
                      [dateFormatter stringFromDate:date],
                      [[formatterPeriod stringFromDate:date] lowercaseString]];
    }
    
    return dateString;
     */
}

+ (NSString *)formatClusterDateFromTimestamp:(NSInteger)timestamp {
    if (!timestamp) {
        return @"";
    }

    NSTimeInterval secondsAgo = [[NSDate date] timeIntervalSince1970] - timestamp;
    if (secondsAgo < 0) {
        secondsAgo = 0;
    }

    NSInteger minutesAgo = MAX(1, (NSInteger)floor(secondsAgo / 60.0));
    if (minutesAgo < 60) {
        return [NSString stringWithFormat:[NBLocalization text:@"%ldm ago"], (long)minutesAgo];
    }

    NSInteger hoursAgo = MAX(1, (NSInteger)floor(secondsAgo / 3600.0));
    if (hoursAgo < 24) {
        return [NSString stringWithFormat:[NBLocalization text:@"%ldh ago"], (long)hoursAgo];
    }

    NSInteger daysAgo = MAX(1, (NSInteger)floor(secondsAgo / (3600.0 * 24.0)));
    if (daysAgo < 7) {
        return [NSString stringWithFormat:[NBLocalization text:@"%ldd ago"], (long)daysAgo];
    }

    NSInteger weeksAgo = MAX(1, (NSInteger)floor(secondsAgo / (3600.0 * 24.0 * 7.0)));
    if (weeksAgo < 5) {
        return [NSString stringWithFormat:[NBLocalization text:@"%ldw ago"], (long)weeksAgo];
    }

    static NSDateFormatter *formatter = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        formatter = [NSDateFormatter new];
        formatter.dateStyle = NSDateFormatterShortStyle;
        formatter.timeStyle = NSDateFormatterNoStyle;
    });

    NSDate *date = [NSDate dateWithTimeIntervalSince1970:(NSTimeInterval)timestamp];
    // Utilities.m writes a non-English interface's cluster dates in its language (NBLocalization.swift).
    NSDateFormatter *interfaceFormatter = [NBLocalization interfaceDateFormatterWithDateStyle:NSDateFormatterShortStyle
                                                                                   timeStyle:NSDateFormatterNoStyle
                                                                                    relative:NO];

    return [interfaceFormatter ?: formatter stringFromDate:date];
}

/*
+ (NSString *)suffixForDayInDate:(NSDate *)date {
    NSInteger day = [[[[NSCalendar alloc] initWithCalendarIdentifier:NSCalendarIdentifierGregorian]
                      components:NSCalendarUnitDay fromDate:date] day];
    if (day == 11 || day == 12 || day == 13) {
        return @"th";
    } else if (day % 10 == 1) {
        return @"st";
    } else if (day % 10 == 2) {
        return @"nd";
    } else if (day % 10 == 3) {
        return @"rd";
    } else {
        return @"th";
    }
}
*/

@end


static __weak id currentFirstResponder;

@implementation UIResponder (FirstResponder)

/**
 This is primarily as a debugging aid.
*/

+(id)currentFirstResponder {
    currentFirstResponder = nil;
    [[UIApplication sharedApplication] sendAction:@selector(findFirstResponder:) to:nil from:nil forEvent:nil];
    return currentFirstResponder;
}

-(void)findFirstResponder:(id)sender {
    currentFirstResponder = self;
}

@end

#if !TARGET_OS_MACCATALYST && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
/// Utilities.m opts out of Duo's vertical system bar during chrome-free 2-up reading on iOS 27.1+
/// while keeping newer SDK symbols guarded out of older Xcode builds and Mac Catalyst.
@implementation SplitViewController (DuoVerticalBar)

- (nullable UIViewController *)childViewControllerForPreferredVerticalBarBehavior API_AVAILABLE(ios(27.1)) {
    return nil;
}

- (UIVerticalBarBehavior)preferredVerticalBarBehavior API_AVAILABLE(ios(27.1)) {
    return self.prefersDuoVerticalBarDisabled ? UIVerticalBarBehaviorDisabled : UIVerticalBarBehaviorAutomatic;
}

@end
#endif
