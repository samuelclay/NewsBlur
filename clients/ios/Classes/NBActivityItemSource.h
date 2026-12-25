//
//  NBActivityItemSource.h
//  NewsBlur
//
//  Created by Samuel Clay on 12/15/14.
//  Copyright (c) 2014 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>

@interface NBActivityItemSource : NSObject <UIActivityItemSource> {
    NSURL *url;
    NSString *authorName;
    NSString *text;
    NSString *title;
    NSString *feedTitle;
    NSString *quotedText;
}

@property (nonatomic, copy, readonly, nullable) NSString *quotedText;

- (instancetype)initWithUrl:(NSURL *)url
                 authorName:(nullable NSString *)authorName
                       text:(nullable NSString *)text
                      title:(nullable NSString *)title
                  feedTitle:(nullable NSString *)feedTitle;

- (instancetype)initWithUrl:(NSURL *)url
                 authorName:(nullable NSString *)authorName
                       text:(nullable NSString *)text
                      title:(nullable NSString *)title
                  feedTitle:(nullable NSString *)feedTitle
                 quotedText:(nullable NSString *)quotedText;
@end
