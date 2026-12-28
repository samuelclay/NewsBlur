//
//  ShareViewController.m
//  NewsBlur
//
//  Created by Roy Yang on 6/21/12.
//  Copyright (c) 2012 NewsBlur. All rights reserved.
//

#import "ShareViewController.h"
#import "NewsBlurAppDelegate.h"
#import <QuartzCore/QuartzCore.h>
#import "Utilities.h"
#import "DataUtilities.h"
#import "StoriesCollection.h"
#import "NSString+HTML.h"
#import "NewsBlur-Swift.h"

static NSString *NBShareIdentifier(id value) {
    if ([value isKindOfClass:NSString.class]) return [value length] ? value : nil;
    if ([value isKindOfClass:NSNumber.class]) return [value stringValue];
    return nil;
}

static BOOL NBShareStoriesMatch(NSDictionary *first, NSDictionary *second) {
    if (![first isKindOfClass:NSDictionary.class] || ![second isKindOfClass:NSDictionary.class]) return NO;
    NSString *firstHash = NBShareIdentifier(first[@"story_hash"]);
    NSString *secondHash = NBShareIdentifier(second[@"story_hash"]);
    if (firstHash && secondHash) return [firstHash isEqualToString:secondHash];
    NSString *firstFeed = NBShareIdentifier(first[@"story_feed_id"]);
    NSString *secondFeed = NBShareIdentifier(second[@"story_feed_id"]);
    NSString *firstID = NBShareIdentifier(first[@"id"]);
    NSString *secondID = NBShareIdentifier(second[@"id"]);
    return firstFeed && secondFeed && firstID && secondID &&
        [firstFeed isEqualToString:secondFeed] && [firstID isEqualToString:secondID];
}

static NSMutableDictionary *NBShareMergedStory(NSDictionary *existingStory, NSDictionary *responseStory) {
    // ShareViewController.m merges partial social responses without losing local intelligence or clustering metadata.
    NSMutableDictionary *merged = [existingStory mutableCopy];
    [merged addEntriesFromDictionary:responseStory];
    merged[@"read_status"] = @1;
    return merged;
}

@interface ShareViewController ()
@property (nonatomic, strong, readwrite) StoryShareComposerUI *composerUI;
@property (nonatomic, copy) NSString *activeReplyUsername;
@end

@implementation ShareViewController

@synthesize commentField;
@synthesize activeReplyId;
@synthesize activeCommentId;
@synthesize activeStoryId;
@synthesize currentType;
@synthesize storyTitle;
@synthesize quotedText = _quotedText;

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    if ((self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil])) {
    }
    return self;
}

- (void)viewDidLoad {
    // Hide navigation bar items — S10 uses inline controls in StoryShareComposerUI.
    self.navigationItem.leftBarButtonItem = nil;
    self.navigationItem.rightBarButtonItem = nil;

    self.composerUI = [[StoryShareComposerUI alloc] init];
    [self.composerUI installIn:self];

    // Keyboard shortcuts on iPad / macOS Catalyst (Esc closes, Cmd+Return submits).
    UIKeyCommand *escapeCommand = [UIKeyCommand keyCommandWithInput:UIKeyInputEscape
                                                      modifierFlags:0
                                                             action:@selector(doCancelButton:)];
    escapeCommand.discoverabilityTitle = [NBLocalization text:@"Close"];
    escapeCommand.wantsPriorityOverSystemBehavior = YES;
    [self addKeyCommand:escapeCommand];

    UIKeyCommand *submitCommand = [UIKeyCommand keyCommandWithInput:@"\r"
                                                      modifierFlags:UIKeyModifierCommand
                                                             action:@selector(doSubmitShortcut:)];
    submitCommand.discoverabilityTitle = [NBLocalization text:@"Share"];
    submitCommand.wantsPriorityOverSystemBehavior = YES;
    [self addKeyCommand:submitCommand];

    [[NSNotificationCenter defaultCenter]
     addObserver:self
     selector:@selector(onTextChange:)
     name:UITextViewTextDidChangeNotification
     object:self.commentField];

    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(keyboardWasShown:)
                                                 name:UIKeyboardWillShowNotification
                                               object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(keyboardWillBeHidden:)
                                                 name:UIKeyboardWillHideNotification
                                               object:nil];

    [super viewDidLoad];
}

- (void)dealloc {
    [[NSNotificationCenter defaultCenter] removeObserver:self];
}

- (BOOL)hasVisibleQuoteCard {
    return self.composerUI.isQuoteCardVisible;
}

- (void)setQuotedText:(NSString *)quotedText {
    NSString *trimmed = [quotedText stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    _quotedText = trimmed.length > 0 ? [trimmed copy] : nil;

    if (self.isViewLoaded) {
        [self.composerUI setQuoteText:_quotedText animated:self.view.window != nil];
        [self refreshHighlightsUI];
        [[StoryShareSlideOverPresenter shared] updateLayoutFor:self animated:self.view.window != nil];
    }
}

- (void)setIsExpanded:(BOOL)isExpanded {
    _isExpanded = isExpanded;
    [self.composerUI setExpanded:isExpanded];
}

- (void)syncExpandedStateFromDetent:(BOOL)expanded {
    _isExpanded = expanded;
    [self.composerUI setExpanded:expanded];
}

- (IBAction)toggleExpandedDetent {
    BOOL nextExpanded = !self.isExpanded;
    [[StoryShareSlideOverPresenter shared] setExpanded:nextExpanded for:self animated:self.view.window != nil];
}

- (void)refreshHighlightsUI {
    NSArray<NSString *> *highlights = [StoryShareQuoteHelper storyHighlightsFromStory:appDelegate.activeStory];
    [self.composerUI refreshHighlights:highlights currentQuote:self.quotedText];
}

- (void)applyFloatingPresentationLayout {
    [self.composerUI updateKeyboardOverlap:0 safeAreaBottom:0 isFloatingCard:YES];
    [self.composerUI applyTheme];
}

- (bool)isHardwareKeyboardUsed:(NSNotification *)keyboardNotification {
    NSDictionary *info = [keyboardNotification userInfo];
    CGRect keyboardEndFrame;
    [[info valueForKey:UIKeyboardFrameEndUserInfoKey] getValue:&keyboardEndFrame];
    float height = [[UIScreen mainScreen] bounds].size.height - keyboardEndFrame.origin.y;
    float gThresholdForHardwareKeyboardToolbar = 160.f;
    return height < gThresholdForHardwareKeyboardToolbar;
}

- (void)keyboardWasShown:(NSNotification *)aNotification {
    if ([[StoryShareSlideOverPresenter shared] isFloatingOverlayVisibleFor:self]) {
        self.lastKeyboardSize = CGSizeZero;
        return;
    }

    NSDictionary *info = [aNotification userInfo];
    CGRect keyboardFrame = [[info objectForKey:UIKeyboardFrameEndUserInfoKey] CGRectValue];
    CGRect keyboardInView = [self.view convertRect:keyboardFrame fromView:nil];
    CGFloat overlap = CGRectGetMaxY(self.view.bounds) - keyboardInView.origin.y;
    if (overlap < 0) overlap = 0;
    CGSize kbSize = CGSizeMake(keyboardInView.size.width, overlap);

    self.lastKeyboardSize = kbSize;
    [UIView animateWithDuration:0.2f animations:^{
        [self adjustCommentField:kbSize];
        [self.view layoutIfNeeded];
    }];
}

- (void)keyboardWillBeHidden:(NSNotification *)aNotification {
    if ([[StoryShareSlideOverPresenter shared] isFloatingOverlayVisibleFor:self]) {
        self.lastKeyboardSize = CGSizeZero;
        return;
    }

    self.lastKeyboardSize = CGSizeZero;
    [UIView animateWithDuration:0.2f animations:^{
        [self adjustCommentField:CGSizeZero];
        [self.view layoutIfNeeded];
    }];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    CGSize currentSize = self.view.bounds.size;
    if (!CGSizeEqualToSize(currentSize, _lastLayoutSize)) {
        _lastLayoutSize = currentSize;
        [self adjustCommentField:self.lastKeyboardSize];
    }
}

- (void)viewSafeAreaInsetsDidChange {
    [super viewSafeAreaInsetsDidChange];
    [self adjustCommentField:self.lastKeyboardSize];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];

    self.navigationController.navigationBarHidden = YES;
    [self.composerUI applyTheme];
    [self refreshHighlightsUI];
    [self adjustCommentField:self.lastKeyboardSize];

    if (self.isPhone) {
        [self.commentField becomeFirstResponder];
    }
}

- (void)adjustCommentField:(CGSize)kbSize {
    BOOL isFloating = [[StoryShareSlideOverPresenter shared] isFloatingOverlayVisibleFor:self];
    CGFloat overlap = (self.isPhone && !isFloating) ? kbSize.height : 0;
    [self.composerUI updateKeyboardOverlap:overlap
                            safeAreaBottom:self.view.safeAreaInsets.bottom
                            isFloatingCard:isFloating];
    [self onTextChange:nil];
}

- (IBAction)doCancelButton:(id)sender {
    [appDelegate hideShareView:NO];
}

- (IBAction)doSubmitShortcut:(id)sender {
    if (!self.inlineSubmitButton.enabled) return;
    if ([self.currentType isEqualToString:@"reply"] || [self.currentType isEqualToString:@"edit-reply"]) {
        [self doReplyToComment:sender];
    } else {
        [self doShareThisStory:sender];
    }
}

- (void)setCommentType:(NSString *)type {
    self.currentType = type;
    if (self.isViewLoaded) {
        [self.composerUI applyMode:type replyUsername:self.activeReplyUsername];
    }
}

- (void)setSiteInfo:(NSString *)type
          setUserId:(NSString *)userId
        setUsername:(NSString *)username
         setReplyId:(NSString *)replyId {
    [self loadViewIfNeeded];
    NSString *previousType = self.currentType;
    NSString *storyHash = NBShareIdentifier(appDelegate.activeStory[@"story_hash"]);
    self.currentType = type;
    self.activeReplyUsername = username;

    if ([type isEqualToString:@"edit-reply"]) {
        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doReplyToComment:) forControlEvents:UIControlEventTouchUpInside];
        self.activeReplyId = replyId;
        self.activeStoryId = storyHash;
        _quotedText = nil;

        // Locate existing reply
        NSArray *replies = [appDelegate.activeComment objectForKey:@"replies"];
        NSDictionary *reply = nil;
        for (int i = 0; i < replies.count; i++) {
            NSString *existingReplyId = [NSString stringWithFormat:@"%@",
                                         [[replies objectAtIndex:i] valueForKey:@"reply_id"]];
            if ([existingReplyId isEqualToString:self.activeReplyId]) {
                reply = [replies objectAtIndex:i];
                break;
            }
        }
        if (reply) {
            self.commentField.text = [StoryShareQuoteHelper stripHTML:[reply objectForKey:@"comments"]];
        }
    } else if ([type isEqualToString:@"reply"]) {
        self.activeReplyId = nil;
        _quotedText = nil;
        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doReplyToComment:) forControlEvents:UIControlEventTouchUpInside];

        if (!self.activeCommentId || ![self.activeCommentId isEqualToString:userId] ||
            !self.activeStoryId || ![self.activeStoryId isEqualToString:storyHash]) {
            self.activeCommentId = userId;
            self.activeStoryId = storyHash;
            self.commentField.text = @"";
        }
    } else if ([type isEqualToString:@"edit-share"]) {
        self.activeReplyId = nil;
        self.activeStoryId = storyHash;
        // Extract structured quote and comment body separately so edit-share never loses or duplicates quotes.
        StoryShareQuoteParts *parts = [StoryShareQuoteHelper extractQuoteAndCommentFromStory:appDelegate.activeStory
                                                                                     comment:appDelegate.activeComment];
        _quotedText = parts.hasQuote ? [parts.quote copy] : nil;
        self.commentField.text = parts.comment;

        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doShareThisStory:) forControlEvents:UIControlEventTouchUpInside];
    } else if ([type isEqualToString:@"share"]) {
        self.activeReplyId = nil;
        BOOL switchedStory = (storyHash != nil && self.activeStoryId != nil && ![self.activeStoryId isEqualToString:storyHash]);
        BOOL switchedMode = ![previousType isEqualToString:@"share"];
        self.activeStoryId = storyHash;

        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doShareThisStory:) forControlEvents:UIControlEventTouchUpInside];

        if (switchedStory || switchedMode) {
            self.commentField.text = @"";
            _quotedText = nil;
        }
    }

    [self.composerUI applyMode:type replyUsername:username];
    [self.composerUI setQuoteText:_quotedText animated:NO];
    [self refreshHighlightsUI];
    [self onTextChange:nil];
}

- (void)clearComments {
    self.commentField.text = nil;
    self.currentType = nil;
    self.activeReplyUsername = nil;
    self.quotedText = nil;
}

#pragma mark - Share Story

- (IBAction)doShareThisStory:(id)sender {
    BOOL isEditShare = [self.currentType isEqualToString:@"edit-share"];
    appDelegate.activeShareType = isEditShare ? @"edit-share" : @"share";
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Sharing"]];

    NSString *urlString = [NSString stringWithFormat:@"%@/social/share_story",
                           self.appDelegate.url];

    NSString *feedIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"story_feed_id"]];
    NSString *storyIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"id"]];
    NSString *sourceUserIdStr = nil;

    if (appDelegate.storiesCollection.isSocialRiverView) {
        if ([[appDelegate.activeStory objectForKey:@"friend_user_ids"] count] > 0) {
            sourceUserIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"friend_user_ids"][0]];
        } else if ([[appDelegate.activeStory objectForKey:@"public_user_ids"] count] > 0) {
            sourceUserIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"public_user_ids"][0]];
        }
    } else if ([appDelegate.activeStory objectForKey:@"social_user_id"] != nil) {
        sourceUserIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"social_user_id"]];
    }

    NSDictionary *params = [StoryShareQuoteHelper buildShareParametersWithFeedId:feedIdStr
                                                                         storyId:storyIdStr
                                                                        comments:self.commentField.text
                                                                           quote:self.quotedText
                                                                    sourceUserId:sourceUserIdStr
                                                                  postToServices:@[]];

    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishShareThisStory:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self requestFailed:error statusCode:httpResponse.statusCode];
    }];

    [appDelegate hideShareView:YES];
}

- (void)finishShareThisStory:(NSDictionary *)results {
    if (![self validateSocialResponse:results payloadKey:@"story"]) return;
    NSArray *userProfiles = [results objectForKey:@"user_profiles"];
    if ([userProfiles isKindOfClass:NSArray.class]) {
        appDelegate.storiesCollection.activeFeedUserProfiles = [DataUtilities
                                                                updateUserProfiles:appDelegate.storiesCollection.activeFeedUserProfiles
                                                                withNewUserProfiles:userProfiles];
    }
    [self replaceStory:[results objectForKey:@"story"] withReplyId:nil];
    id sharedHash = results[@"story"][@"story_hash"];
    if ([sharedHash isKindOfClass:[NSString class]]) {
        [[TimelessReadsStore shared] recordShared:YES forStoryHash:sharedHash appDelegate:appDelegate];
    }
    if (NBShareStoriesMatch(appDelegate.activeStory, results[@"story"])) {
        [appDelegate.feedDetailViewController redrawUnreadStory];
    } else {
        UIView *host = [appDelegate.storyPagesViewController readerToastHostView];
        if (host) {
            [ReaderToastCardView hideLoadingInView:host animated:YES];
        }
    }

    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
}

#pragma mark - Delete Share / Unshare

- (IBAction)doDeleteShare:(id)sender {
    id feedId = [appDelegate.activeStory objectForKey:@"story_feed_id"];
    id storyId = [appDelegate.activeStory objectForKey:@"id"];
    if (!feedId || !storyId) return;

    appDelegate.activeShareType = @"unshare";
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Deleting share"]];

    NSString *urlString = [NSString stringWithFormat:@"%@/social/unshare_story",
                           self.appDelegate.url];
    NSDictionary *params = [StoryShareQuoteHelper buildUnshareParametersWithFeedId:[NSString stringWithFormat:@"%@", feedId]
                                                                           storyId:[NSString stringWithFormat:@"%@", storyId]];

    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishUnshareThisStory:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self requestFailed:error statusCode:httpResponse.statusCode];
    }];

    [appDelegate hideShareView:YES];
}

- (void)finishUnshareThisStory:(NSDictionary *)results {
    if (![self validateSocialResponse:results payloadKey:@"story"]) return;
    NSArray *userProfiles = [results objectForKey:@"user_profiles"];
    if ([userProfiles isKindOfClass:NSArray.class]) {
        appDelegate.storiesCollection.activeFeedUserProfiles = [DataUtilities
                                                                updateUserProfiles:appDelegate.storiesCollection.activeFeedUserProfiles
                                                                withNewUserProfiles:userProfiles];
    }
    NSDictionary *unsharedStory = [StoryShareQuoteHelper normalizedUnsharedStoryFromResponse:results[@"story"]];
    if (NBShareStoriesMatch(appDelegate.activeStory, unsharedStory)) {
        appDelegate.activeComment = nil;
    }
    [self replaceStory:unsharedStory withReplyId:nil];
    id unsharedHash = unsharedStory[@"story_hash"];
    if ([unsharedHash isKindOfClass:[NSString class]]) {
        [[TimelessReadsStore shared] recordShared:NO forStoryHash:unsharedHash appDelegate:appDelegate];
    }
    if (NBShareStoriesMatch(appDelegate.activeStory, unsharedStory)) {
        [appDelegate.feedDetailViewController redrawUnreadStory];
    } else {
        UIView *host = [appDelegate.storyPagesViewController readerToastHostView];
        if (host) {
            [ReaderToastCardView hideLoadingInView:host animated:YES];
        }
    }

    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
}

#pragma mark - Reply to Story

- (IBAction)doReplyToComment:(id)sender {
    NSString *comments = [self.commentField.text stringByTrimmingCharactersInSet:[NSCharacterSet whitespaceAndNewlineCharacterSet]];
    if ([comments length] == 0) {
        return;
    }

    appDelegate.activeShareType = [self.currentType isEqualToString:@"edit-reply"] ? @"edit-reply" : @"reply";
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Replying"]];

    NSString *urlString = [NSString stringWithFormat:@"%@/social/save_comment_reply",
                           self.appDelegate.url];

    id feedId = [appDelegate.activeStory objectForKey:@"story_feed_id"];
    id storyId = [appDelegate.activeStory objectForKey:@"id"];
    id commentUserId = [appDelegate.activeComment objectForKey:@"user_id"];

    if (!feedId || !storyId || !commentUserId) {
        [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Cannot reply to this story"]];
        return;
    }

    NSString *feedIdStr = [NSString stringWithFormat:@"%@", feedId];
    NSString *storyIdStr = [NSString stringWithFormat:@"%@", storyId];

    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:feedIdStr forKey:@"story_feed_id"];
    [params setObject:storyIdStr forKey:@"story_id"];
    [params setObject:commentUserId forKey:@"comment_user_id"];
    [params setObject:self.commentField.text forKey:@"reply_comments"];

    if (self.activeReplyId) {
        [params setObject:activeReplyId forKey:@"reply_id"];
    }

    NSDictionary *requestedStory = [appDelegate.activeStory copy];
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishAddReply:responseObject forStory:requestedStory];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSHTTPURLResponse *httpResponse = (NSHTTPURLResponse *)task.response;
        [self requestFailed:error statusCode:httpResponse.statusCode];
    }];

    [appDelegate hideShareView:NO];
}

- (void)finishAddReply:(NSDictionary *)results {
    [self finishAddReply:results forStory:appDelegate.activeStory];
}

- (void)finishAddReply:(NSDictionary *)results forStory:(NSDictionary *)requestedStory {
    if (![self validateSocialResponse:results payloadKey:@"comment"]) return;
    NSDictionary *comment = results[@"comment"];
    NSString *commentUserID = NBShareIdentifier(comment[@"user_id"]);
    if (!commentUserID || !NBShareStoriesMatch(requestedStory, requestedStory)) return;

    NSDictionary *existingStory = requestedStory;
    for (NSDictionary *story in appDelegate.storiesCollection.activeFeedStories) {
        if (NBShareStoriesMatch(story, requestedStory)) { existingStory = story; break; }
    }
    if (NBShareStoriesMatch(appDelegate.activeStory, requestedStory)) existingStory = appDelegate.activeStory;

    NSMutableDictionary *patch = [NSMutableDictionary dictionary];
    for (NSString *key in @[@"story_hash", @"story_feed_id", @"id"]) {
        if (existingStory[key]) patch[key] = existingStory[key];
    }
    // ShareViewController.m applies a reply to its captured story even if the reader changed during the request.
    for (NSString *key in @[@"friend_comments", @"friend_shares", @"public_comments"]) {
        NSArray *comments = existingStory[key];
        if (![comments isKindOfClass:NSArray.class]) continue;
        NSMutableArray *updated = [comments mutableCopy];
        BOOL found = NO;
        for (NSUInteger index = 0; index < comments.count; index++) {
            NSDictionary *existing = comments[index];
            if ([existing isKindOfClass:NSDictionary.class] &&
                [NBShareIdentifier(existing[@"user_id"]) isEqualToString:commentUserID]) {
                updated[index] = comment;
                found = YES;
            }
        }
        if (found) { patch[key] = updated; break; }
    }
    NSArray *profiles = results[@"user_profiles"];
    if ([profiles isKindOfClass:NSArray.class]) {
        appDelegate.storiesCollection.activeFeedUserProfiles = [DataUtilities updateUserProfiles:appDelegate.storiesCollection.activeFeedUserProfiles withNewUserProfiles:profiles];
    }
    [self replaceStory:patch withReplyId:NBShareIdentifier(results[@"reply_id"])];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
}

- (BOOL)validateSocialResponse:(NSDictionary *)results payloadKey:(NSString *)payloadKey {
    BOOL valid = [results isKindOfClass:NSDictionary.class];
    id code = valid ? results[@"code"] : nil;
    valid = valid && (!code || ([code respondsToSelector:@selector(integerValue)] && [code integerValue] >= 0));
    valid = valid && [results[payloadKey] isKindOfClass:NSDictionary.class];
    if (valid && [payloadKey isEqualToString:@"story"]) valid = NBShareStoriesMatch(results[payloadKey], results[payloadKey]);
    if (valid && [payloadKey isEqualToString:@"comment"]) valid = NBShareIdentifier(results[payloadKey][@"user_id"]) != nil;
    if (!valid) {
        NSString *message = [results isKindOfClass:NSDictionary.class] && [results[@"message"] isKindOfClass:NSString.class] ? results[@"message"] : @"The server could not update this story. Please try again.";
        NSError *error = [NSError errorWithDomain:@"NewsBlurSocialResponse" code:-1 userInfo:@{NSLocalizedDescriptionKey:message}];
        [self requestFailed:error statusCode:0];
    }
    return valid;
}

- (void)requestFailed:(NSError *)error statusCode:(NSInteger)statusCode {
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
    UIView *host = [appDelegate.storyPagesViewController readerToastHostView];
    if (host) {
        [ReaderToastCardView hideLoadingInView:host animated:NO];
    }

    NSLog(@"Error: %@", error);
    [appDelegate.storyPagesViewController.currentPage informError:error statusCode:statusCode];
}

- (void)replaceStory:(NSDictionary *)newStory withReplyId:(NSString *)replyId {
    if (!NBShareStoriesMatch(newStory, newStory)) return;
    BOOL updatesActiveStory = NBShareStoriesMatch(appDelegate.activeStory, newStory);
    NSMutableArray *stories = [appDelegate.storiesCollection.activeFeedStories mutableCopy];
    BOOL updatedList = NO;
    for (NSUInteger index = 0; index < stories.count; index++) {
        NSDictionary *story = stories[index];
        if (NBShareStoriesMatch(story, newStory)) {
            stories[index] = NBShareMergedStory(story, newStory);
            updatedList = YES;
        }
    }
    if (updatedList) appDelegate.storiesCollection.activeFeedStories = stories;
    if (updatesActiveStory) {
        appDelegate.activeStory = NBShareMergedStory(appDelegate.activeStory, newStory);
        [appDelegate.storyPagesViewController.currentPage setActiveStoryAtIndex:-1];
    }
    if (updatedList || updatesActiveStory) [appDelegate.feedDetailViewController reloadWithSizing];
    if (updatesActiveStory) {
        self.commentField.text = nil;
        self.quotedText = nil;
        [appDelegate.storyPagesViewController.currentPage refreshComments:replyId];
        [appDelegate changeActiveFeedDetailRow];
    }
}

- (NSString *)stringByStrippingHTML:(NSString *)s {
    return [StoryShareQuoteHelper stripHTML:s];
}

- (void)onTextChange:(NSNotification *)notification {
    [self.composerUI updateSubmitAndPlaceholderState];
}

@end
