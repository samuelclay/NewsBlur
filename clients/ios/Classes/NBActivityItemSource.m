//
//  NBActivityItemSource.m
//  NewsBlur
//
//  Created by Samuel Clay on 12/15/14.
//  Copyright (c) 2014 NewsBlur. All rights reserved.
//

#import "NBActivityItemSource.h"
#import "NewsBlur-Swift.h"

@implementation NBActivityItemSource

@synthesize quotedText;

- (instancetype)initWithUrl:(NSURL *)_url
                 authorName:(NSString *)_authorName
                       text:(NSString *)_text
                      title:(NSString *)_title
                  feedTitle:(NSString *)_feedTitle {
    return [self initWithUrl:_url
                  authorName:_authorName
                        text:_text
                       title:_title
                   feedTitle:_feedTitle
                  quotedText:nil];
}

- (instancetype)initWithUrl:(NSURL *)_url
                 authorName:(NSString *)_authorName
                       text:(NSString *)_text
                      title:(NSString *)_title
                  feedTitle:(NSString *)_feedTitle
                 quotedText:(NSString *)_quotedText {
    if (self = [super init]) {
        url = _url;
        authorName = _authorName;
        text = _text;
        title = _title;
        feedTitle = _feedTitle;
        NSString *trimmedQuote = [_quotedText stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
        quotedText = trimmedQuote.length > 0 ? [trimmedQuote copy] : nil;
    }

    return self;
}

- (NSString *)formattedQuotedShareText {
    return [StoryShareQuoteHelper formatSendToTextWithQuote:quotedText
                                                      title:title
                                                  urlString:url.absoluteString];
}

- (id)activityViewControllerPlaceholderItem:(UIActivityViewController *)activityViewController {
    if (quotedText.length > 0) {
        return [self formattedQuotedShareText];
    }
    return @"";
}

- (id)activityViewController:(UIActivityViewController *)activityViewController itemForActivityType:(NSString *)activityType {
    if (quotedText.length > 0) {
        if ([activityType isEqualToString:@"NBCopyLinkActivity"] ||
            [activityType isEqualToString:@"TUSafariActivity"] ||
            [activityType isEqualToString:@"ARChromeActivity"] ||
            [activityType isEqualToString:UIActivityTypeAddToReadingList]) {
            return url ?: [self formattedQuotedShareText];
        }
        return [self formattedQuotedShareText];
    }

    if ([activityType isEqualToString:UIActivityTypeMail]) {
        return text;
    } else if ([activityType isEqualToString:UIActivityTypeMessage]) {
        return url;
    } else if ([activityType isEqualToString:@"com.evernote.iPhone.Evernote.EvernoteShare"]) {
        return @{@"body": text ?: (url ?: @""), @"subject": title};
    } else if ([activityType isEqualToString:UIActivityTypeAddToReadingList] ||
               [activityType isEqualToString:UIActivityTypePostToTwitter] ||
               [activityType isEqualToString:UIActivityTypePostToFacebook] ||
               [activityType isEqualToString:UIActivityTypePostToWeibo] ||
               [activityType isEqualToString:UIActivityTypeCopyToPasteboard] ||
               [activityType isEqualToString:@"NBCopyLinkActivity"] ||
               [activityType isEqualToString:@"TUSafariActivity"] ||
               [activityType isEqualToString:@"ARChromeActivity"] ||
               [activityType isEqualToString:@"com.apple.mobilenotes.SharingExtension"] ||
               [activityType isEqualToString:@"com.omnigroup.OmniFocus2.iPad.QuickEntry"] ||
               [activityType isEqualToString:@"com.tapbots.Tweetbot4.shareextension"]) {
        return title;
    }

    return [NSString stringWithFormat:@"%@\n%@", title, url];
}

- (NSString *)activityViewController:(UIActivityViewController *)activityViewController subjectForActivityType:(NSString *)activityType {
    return title;
}

@end
