//
//  ShareViewController.h
//  NewsBlur
//
//  Created by Roy Yang on 6/21/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import <UIKit/UIKit.h>
#import "NewsBlurAppDelegate.h"

@class StoryShareComposerUI;

@interface ShareViewController : BaseViewController <UITextViewDelegate> {
    NSString *activeReplyId;
    CGSize _lastLayoutSize;
}

@property (nonatomic) IBOutlet UITextView *commentField;
@property (nonatomic, strong) UIButton *inlineSubmitButton;
@property (nonatomic, strong) UILabel *headerLabel;
@property (nonatomic) IBOutlet UILabel *storyTitle;
@property (nonatomic) NSString *activeReplyId;
@property (nonatomic) NSString *activeCommentId;
@property (nonatomic) NSString *activeStoryId;
@property (nonatomic) NSString *currentType;
@property (nonatomic, copy, nullable) NSString *quotedText;
@property (nonatomic, assign) BOOL isExpanded;
@property (nonatomic, readonly) BOOL hasVisibleQuoteCard;
@property (nonatomic, strong, readonly, nullable) StoryShareComposerUI *composerUI;
@property (nonatomic, assign) CGSize lastKeyboardSize;
@property (weak, nonatomic) IBOutlet NSLayoutConstraint *keyboardHeight;

- (void)setCommentType:(NSString *)type;
- (void)setSiteInfo:(NSString *)type setUserId:(NSString *)userId setUsername:(NSString *)username setReplyId:(NSString *)commentIndex;
- (void)clearComments;
- (void)refreshHighlightsUI;
- (void)applyFloatingPresentationLayout;
- (void)syncExpandedStateFromDetent:(BOOL)expanded;
- (IBAction)toggleExpandedDetent;
- (IBAction)doCancelButton:(id)sender;
- (IBAction)doShareThisStory:(id)sender;
- (IBAction)doDeleteShare:(id)sender;
- (IBAction)doReplyToComment:(id)sender;
- (IBAction)doSubmitShortcut:(id)sender;
- (void)finishUnshareThisStory:(NSDictionary *)results;
- (void)replaceStory:(NSDictionary *)newStory withReplyId:(NSString *)replyId;
- (void)adjustCommentField:(CGSize)kbSize;
- (NSString *)stringByStrippingHTML:(NSString *)s;

@end
