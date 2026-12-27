//
//  Utilities.h
//  NewsBlur
//
//  Created by Samuel Clay on 10/17/11.
//  Copyright (c) 2011 NewsBlur. All rights reserved.
//

#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>

void drawLinearGradient(CGContextRef context, CGRect rect, CGColorRef startColor, 
                        CGColorRef  endColor);

typedef NS_ENUM(NSInteger, NBDuoHingeStatus) {
    NBDuoHingeStatusUnknown = 0,
    NBDuoHingeStatusClosed = 1,
    NBDuoHingeStatusPartiallyOpen = 2,
    NBDuoHingeStatusFullyOpen = 3,
};

@interface Utilities : NSObject <NSCacheDelegate> {
    NSCache *imageCache;
}

+ (BOOL)usesSystemVerticalBar:(UITraitCollection *)traits NS_SWIFT_NAME(usesSystemVerticalBar(_:));
+ (void)updateVerticalBarConfigurationForViewController:(UIViewController *)controller NS_SWIFT_NAME(updateVerticalBarConfiguration(for:));
+ (void)keepBarButtonInHorizontalBar:(UIBarButtonItem *)item NS_SWIFT_NAME(keepBarButtonInHorizontalBar(_:));
+ (dispatch_block_t)beginNavigationBarMinimization:(UINavigationItem *)item NS_SWIFT_NAME(beginNavigationBarMinimization(_:));
+ (BOOL)divisionReservedRegionInView:(UIView *)view
                               frame:(CGRect *)outFrame
                            isActive:(BOOL *)outIsActive
    NS_SWIFT_NAME(divisionReservedRegion(in:frame:isActive:));
+ (NSArray<NSValue *> *)occlusionReservedRegionsInView:(UIView *)view
    NS_SWIFT_NAME(occlusionReservedRegions(in:));
+ (void)configureCompactHorizontalBarItem:(UIBarButtonItem *)item compact:(BOOL)compact
    NS_SWIFT_NAME(configureCompactHorizontalBarItem(_:compact:));
+ (nullable id<UIInteraction>)installHingeInteractionOnView:(UIView *)view
                                                    handler:(void (^)(NBDuoHingeStatus status, CGFloat angleRadians, BOOL available))handler
    NS_SWIFT_NAME(installHingeInteraction(on:handler:));
+ (void)drawLinearGradientWithRect:(CGRect)rect startColor:(CGColorRef)startColor endColor:(CGColorRef)endColor;
+ (UIImage *)roundCorneredImage:(UIImage *)orig radius:(CGFloat)r;
+ (UIImage *)roundCorneredImage: (UIImage*)orig radius:(CGFloat)r convertToSize:(CGSize)size;
+ (UIImage *)templateImageNamed:(NSString *)imageName sized:(CGFloat)size;
+ (UIImage *)imageNamed:(NSString *)imageName sized:(CGFloat)size;
+ (UIImage *)imageWithImage:(UIImage *)image convertToSize:(CGSize)size;
//+ (NSString *)md5:(NSString *)string storyHash:(NSString *)storyHash;
+ (NSString *)md5:(NSString *)string;
+ (NSString *)formatLongDateFromTimestamp:(NSInteger)timestamp;
+ (NSString *)formatShortDateFromTimestamp:(NSInteger)timestamp;
+ (NSString *)formatClusterDateFromTimestamp:(NSInteger)timestamp;

@end

@interface UIResponder (FirstResponder)

+(id)currentFirstResponder;

@end
