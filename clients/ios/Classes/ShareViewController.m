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

@implementation ShareViewController

@synthesize commentField;
@synthesize activeReplyId;
@synthesize activeCommentId;
@synthesize activeStoryId;
@synthesize currentType;
@synthesize storyTitle;

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {

    if ((self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil])) {

    }

    return self;
}

- (void)viewDidLoad {
    [[NSNotificationCenter defaultCenter]
     addObserver:self
     selector:@selector(onTextChange:)
     name:UITextViewTextDidChangeNotification
     object:self.commentField];

    // Hide the navigation bar items — we use inline controls instead
    self.navigationItem.leftBarButtonItem = nil;
    self.navigationItem.rightBarButtonItem = nil;

    // Comment field styling (Window Light continuous card)
    commentField.layer.borderWidth = 0.75f;
    commentField.layer.cornerRadius = 13.0f;
    commentField.layer.cornerCurve = kCACornerCurveContinuous;
    commentField.textContainerInset = UIEdgeInsetsMake(10, 10, 10, 10);
    commentField.font = [UIFont systemFontOfSize:15];

    // Create header label (Window Light bold 19pt)
    UILabel *header = [[UILabel alloc] init];
    header.text = [NBLocalization text:@"Share this story"];
    header.font = [UIFont systemFontOfSize:19 weight:UIFontWeightBold];
    header.textAlignment = NSTextAlignmentLeft;
    header.adjustsFontSizeToFitWidth = YES;
    header.minimumScaleFactor = 0.82;
    self.headerLabel = header;
    [self.view addSubview:header];

    // Circular close button matching WindowLightSheetHeader
    UIButton *closeBtn = [WindowLightSheetHelper makeCloseButtonWithTarget:self action:@selector(doCancelButton:)];
    closeBtn.translatesAutoresizingMaskIntoConstraints = YES;
    closeBtn.tag = 9201;
    closeBtn.accessibilityIdentifier = @"share-close-button";
    [self.view addSubview:closeBtn];

    // Create inline submit button (NewsBlur green primary CTA)
    UIButton *inlineBtn = [UIButton buttonWithType:UIButtonTypeCustom];
    [inlineBtn setTitle:[NBLocalization text:@"Share"] forState:UIControlStateNormal];
    inlineBtn.titleLabel.font = [UIFont systemFontOfSize:14 weight:UIFontWeightSemibold];
    [inlineBtn setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
    [inlineBtn setTitleColor:WindowLightSheetHelper.disabledActionForegroundColor forState:UIControlStateDisabled];
    inlineBtn.backgroundColor = WindowLightSheetHelper.primaryActionColor;
    inlineBtn.layer.cornerRadius = 11.0f;
    inlineBtn.layer.cornerCurve = kCACornerCurveContinuous;
    inlineBtn.contentEdgeInsets = UIEdgeInsetsMake(10, 20, 10, 20);
    [inlineBtn addTarget:self action:@selector(doShareThisStory:) forControlEvents:UIControlEventTouchUpInside];
    self.inlineSubmitButton = inlineBtn;
    [self.view addSubview:inlineBtn];

    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(keyboardWasShown:) name:UIKeyboardWillShowNotification object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(keyboardWillBeHidden:) name:UIKeyboardWillHideNotification object:nil];

    [super viewDidLoad];
}

- (void)dealloc {
    [[NSNotificationCenter defaultCenter] removeObserver:self];
}

- (bool)isHardwareKeyboardUsed:(NSNotification*)keyboardNotification {
    NSDictionary* info = [keyboardNotification userInfo];
    CGRect keyboardEndFrame;
    [[info valueForKey:UIKeyboardFrameEndUserInfoKey] getValue:&keyboardEndFrame];
    float height = [[UIScreen mainScreen] bounds].size.height - keyboardEndFrame.origin.y;
    float gThresholdForHardwareKeyboardToolbar = 160.f;
    return height < gThresholdForHardwareKeyboardToolbar;
}

- (void)keyboardWasShown:(NSNotification*)aNotification
{
    NSDictionary* info = [aNotification userInfo];
    CGRect keyboardFrame = [[info objectForKey:UIKeyboardFrameEndUserInfoKey] CGRectValue];
    CGRect keyboardInView = [self.view convertRect:keyboardFrame fromView:nil];
    CGFloat overlap = CGRectGetMaxY(self.view.bounds) - keyboardInView.origin.y;
    if (overlap < 0) overlap = 0;
    CGSize kbSize = CGSizeMake(keyboardInView.size.width, overlap);

    self.lastKeyboardSize = kbSize;
    [UIView animateWithDuration:0.2f animations:^{
        [self adjustCommentField:kbSize];
    }];
}


- (void)keyboardWillBeHidden:(NSNotification*)aNotification
{
    NSDictionary* info = [aNotification userInfo];
    CGRect keyboardFrame = [[info objectForKey:UIKeyboardFrameEndUserInfoKey] CGRectValue];
    CGRect keyboardInView = [self.view convertRect:keyboardFrame fromView:nil];
    CGFloat overlap = CGRectGetMaxY(self.view.bounds) - keyboardInView.origin.y;
    if (overlap < 0) overlap = 0;
    CGSize kbSize = CGSizeMake(keyboardInView.size.width, overlap);

    self.lastKeyboardSize = kbSize;
    [UIView animateWithDuration:0.2f animations:^{
        [self adjustCommentField:kbSize];
    }];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    // Re-layout when the popover resizes our view (e.g. first presentation).
    // Guard against infinite recursion: sizeToFit -> layout -> viewDidLayoutSubviews.
    CGSize currentSize = self.view.bounds.size;
    if (!CGSizeEqualToSize(currentSize, _lastLayoutSize)) {
        _lastLayoutSize = currentSize;
        [self adjustCommentField:self.lastKeyboardSize];
    }
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];

    // Hide navigation bar for compact popover look
    self.navigationController.navigationBarHidden = YES;

    [self adjustCommentField:CGSizeZero];

    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    self.commentField.layer.borderColor = [WindowLightSheetHelper.borderColor CGColor];
    self.commentField.backgroundColor = WindowLightSheetHelper.surfaceColor;
    self.commentField.textColor = WindowLightSheetHelper.textPrimaryColor;
    self.commentField.tintColor = WindowLightSheetHelper.primaryActionColor;
    self.headerLabel.textColor = WindowLightSheetHelper.textPrimaryColor;
    self.storyTitle.textColor = WindowLightSheetHelper.textSecondaryColor;
    self.storyTitle.font = [UIFont systemFontOfSize:12.5 weight:UIFontWeightRegular];
    self.storyTitle.shadowColor = nil;
    self.inlineSubmitButton.backgroundColor = WindowLightSheetHelper.primaryActionColor;
    UIButton *closeBtn = [self.view viewWithTag:9201];
    if (closeBtn.subviews.firstObject) {
        closeBtn.subviews.firstObject.backgroundColor = WindowLightSheetHelper.closeFillColor;
        UIImageView *img = (UIImageView *)closeBtn.subviews.firstObject.subviews.firstObject;
        if ([img isKindOfClass:[UIImageView class]]) {
            img.tintColor = WindowLightSheetHelper.textSecondaryColor;
        }
    }

    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
        self.storyTitle.text = [[appDelegate.activeStory objectForKey:@"story_title"]
                                stringByDecodingHTMLEntities];
        [self.commentField becomeFirstResponder];

        NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                               [appDelegate.activeStory objectForKey:@"story_feed_id"]];
        UIImage *titleImage  = [appDelegate getFavicon:feedIdStr];
        UIImageView *titleImageView = [[UIImageView alloc] initWithImage:titleImage];
        UIImageView *titleImageViewWrapper = [[UIImageView alloc] init];
        titleImageView.frame = CGRectMake(0.0, 2.0, 16.0, 16.0);
        titleImageView.hidden = YES;
        titleImageView.contentMode = UIViewContentModeScaleAspectFit;
        [titleImageViewWrapper addSubview:titleImageView];
        [titleImageViewWrapper setFrame:titleImageView.frame];
        self.navigationItem.titleView = titleImageViewWrapper;
        titleImageView.hidden = NO;
    }
}

- (void)adjustCommentField:(CGSize)kbSize {
    CGSize v = self.view.frame.size;
    int k = kbSize.height;
    CGFloat margin = 16;
    CGFloat headerTop = 18;
    CGFloat headerHeight = 26;
    CGFloat btnHeight = 41;
    CGFloat btnPadding = 10;
    CGFloat closeSize = 44;

    if (!self.isPhone) {
        k = 0;
    }

    // Header label + trailing circular close button aligned with WindowLightSheetHeader
    UIButton *closeBtn = [self.view viewWithTag:9201];
    closeBtn.frame = CGRectMake(v.width - 9 - closeSize, headerTop - 9, closeSize, closeSize);
    self.headerLabel.frame = CGRectMake(margin + 4, headerTop, v.width - (margin + 4) - closeSize - 12, headerHeight);

    CGFloat fieldTop = CGRectGetMaxY(self.headerLabel.frame) + 10;
    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone && self.storyTitle.text.length > 0) {
        self.storyTitle.hidden = NO;
        self.storyTitle.frame = CGRectMake(margin + 4, CGRectGetMaxY(self.headerLabel.frame) + 2, v.width - (margin + 4) - closeSize - 12, 18);
        fieldTop = CGRectGetMaxY(self.storyTitle.frame) + 10;
    } else if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone) {
        self.storyTitle.hidden = YES;
    }

    // Comment field below header
    CGFloat bottomInset = self.view.safeAreaInsets.bottom;
    CGFloat effectiveBottom = MAX(k, bottomInset);
    CGFloat fieldHeight = v.height - effectiveBottom - fieldTop - btnHeight - btnPadding * 2;
    if (fieldHeight < 64) fieldHeight = 64;
    self.commentField.frame = CGRectMake(margin, fieldTop, v.width - margin * 2, fieldHeight);

    // Position inline submit button below the comment field, right-aligned
    [self.inlineSubmitButton sizeToFit];
    CGFloat btnWidth = self.inlineSubmitButton.frame.size.width;
    if (btnWidth < 100) btnWidth = 100;
    self.inlineSubmitButton.frame = CGRectMake(v.width - margin - btnWidth,
                                               CGRectGetMaxY(self.commentField.frame) + btnPadding,
                                               btnWidth,
                                               btnHeight);

    [self onTextChange:nil];
}

- (IBAction)doCancelButton:(id)sender {
    [appDelegate hideShareView:NO];
}

- (void)setCommentType:(NSString *)type {
    self.currentType = type;
}

- (void)setSiteInfo:(NSString *)type
          setUserId:(NSString *)userId
        setUsername:(NSString *)username
         setReplyId:(NSString *)replyId {
    if ([type isEqualToString: @"edit-reply"]) {
        self.headerLabel.text = [NBLocalization text:@"Edit your reply"];
        [self.inlineSubmitButton setTitle:[NBLocalization text:@"Save reply"] forState:UIControlStateNormal];
        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doReplyToComment:) forControlEvents:UIControlEventTouchUpInside];
        self.activeReplyId = replyId;

        // get existing reply
        NSArray *replies = [appDelegate.activeComment objectForKey:@"replies"];
        NSDictionary *reply = nil;
        for (int i = 0; i < replies.count; i++) {
            NSString *replyId = [NSString stringWithFormat:@"%@",
                                 [[replies objectAtIndex:i] valueForKey:@"reply_id"]];
            if ([replyId isEqualToString:self.activeReplyId]) {
                reply = [replies objectAtIndex:i];
            }
        }
        if (reply) {
            self.commentField.text = [self stringByStrippingHTML:[reply objectForKey:@"comments"]];
        }
    } else if ([type isEqualToString: @"reply"]) {
        self.activeReplyId = nil;
        self.headerLabel.text = [NSString stringWithFormat:[NBLocalization text:@"Reply to %@"], username];
        [self.inlineSubmitButton setTitle:[NSString stringWithFormat:[NBLocalization text:@"Reply to %@"], username] forState:UIControlStateNormal];
        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doReplyToComment:) forControlEvents:UIControlEventTouchUpInside];

        if (!self.activeCommentId || ![self.activeCommentId isEqualToString:userId] ||
            !self.activeStoryId || ![self.activeStoryId isEqualToString:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
            self.activeCommentId = userId;
            self.activeStoryId = [appDelegate.activeStory objectForKey:@"story_hash"];
            self.commentField.text = @"";
        }
    } else if ([type isEqualToString: @"edit-share"]) {
        self.headerLabel.text = [NBLocalization text:@"Edit your comment"];
        // get old comment
        self.commentField.text = [self stringByStrippingHTML:[appDelegate.activeComment objectForKey:@"comments"]];

        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doShareThisStory:) forControlEvents:UIControlEventTouchUpInside];
    } else if ([type isEqualToString: @"share"]) {
        self.headerLabel.text = [NBLocalization text:@"Share this story"];
        [self.inlineSubmitButton removeTarget:self action:NULL forControlEvents:UIControlEventTouchUpInside];
        [self.inlineSubmitButton addTarget:self action:@selector(doShareThisStory:) forControlEvents:UIControlEventTouchUpInside];
        if (![self.currentType isEqualToString:@"share"] &&
            ![self.currentType isEqualToString:@"reply"]) {
            self.commentField.text = @"";
        }
    }

    [self onTextChange:nil];
}

- (void)clearComments {
    self.commentField.text = nil;
    self.currentType = nil;
}

# pragma mark
# pragma mark Share Story

- (IBAction)doShareThisStory:(id)sender {
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Sharing"]];
    NSString *urlString = [NSString stringWithFormat:@"%@/social/share_story",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];

    NSString *feedIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"story_feed_id"]];
    NSString *storyIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"id"]];

    [params setObject:feedIdStr forKey:@"feed_id"];
    [params setObject:storyIdStr forKey:@"story_id"];
    [params setObject:@[] forKey:@"post_to_services"];

    if (appDelegate.storiesCollection.isSocialRiverView) {
        if ([[appDelegate.activeStory objectForKey:@"friend_user_ids"] count] > 0) {
            [params setObject:[NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"friend_user_ids"][0]] forKey:@"source_user_id"];
        } else if ([[appDelegate.activeStory objectForKey:@"public_user_ids"] count] > 0) {
            [params setObject:[NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"public_user_ids"][0]] forKey:@"source_user_id"];
        }
    } else {
        if ([appDelegate.activeStory objectForKey:@"social_user_id"] != nil) {
            NSString *sourceUserIdStr = [NSString stringWithFormat:@"%@", [appDelegate.activeStory objectForKey:@"social_user_id"]];
            [params setObject:sourceUserIdStr forKey:@"source_user_id"];
        }
    }

    NSString *comments = commentField.text;
    if ([comments length]) {
        [params setObject:comments forKey:@"comments"];
    }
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
    if ([userProfiles isKindOfClass:NSArray.class]) appDelegate.storiesCollection.activeFeedUserProfiles = [DataUtilities
                                                            updateUserProfiles:appDelegate.storiesCollection.activeFeedUserProfiles
                                                            withNewUserProfiles:userProfiles];
    [self replaceStory:[results objectForKey:@"story"] withReplyId:nil];
    if (NBShareStoriesMatch(appDelegate.activeStory, results[@"story"])) {
        [appDelegate.feedDetailViewController redrawUnreadStory];
    }

    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.view animated:NO];
    [MBProgressHUD hideHUDForView:appDelegate.storyPagesViewController.currentPage.view animated:NO];
}

# pragma mark
# pragma mark Reply to Story

- (IBAction)doReplyToComment:(id)sender {
    [appDelegate.storyPagesViewController showShareHUD:[NBLocalization text:@"Replying"]];
    NSString *comments = commentField.text;
    if ([comments length] == 0) {
        return;
    }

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
    [params setObject:commentField.text forKey:@"reply_comments"];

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
        [appDelegate.storyPagesViewController.currentPage refreshComments:replyId];
        [appDelegate changeActiveFeedDetailRow];
    }
}


- (NSString *)stringByStrippingHTML:(NSString *)s {
    NSRange r;
    while ((r = [s rangeOfString:@"<[^>]+>" options:NSRegularExpressionSearch]).location != NSNotFound)
        s = [s stringByReplacingCharactersInRange:r withString:@""];
    return s;
}

-(void)onTextChange:(NSNotification*)notification {
    NSString *text = self.commentField.text;
    if ([self.currentType isEqualToString: @"share"] ||
        [self.currentType isEqualToString:@"edit-share"]) {
        if (text.length) {
            [self.inlineSubmitButton setTitle:[NBLocalization text:@"Share with comment"] forState:UIControlStateNormal];
        } else {
            [self.inlineSubmitButton setTitle:[NBLocalization text:@"Share"] forState:UIControlStateNormal];
        }
        self.inlineSubmitButton.enabled = YES;
    } else if ([self.currentType isEqualToString: @"reply"] ||
               [self.currentType isEqualToString:@"edit-reply"]) {
        self.inlineSubmitButton.enabled = [self.commentField.text length] > 0;
    }

    // Resize button for new title text
    [self.inlineSubmitButton sizeToFit];
    CGFloat margin = 12;
    CGFloat btnWidth = self.inlineSubmitButton.frame.size.width + 40; // add back content insets
    if (btnWidth < 100) btnWidth = 100;
    CGFloat v = self.view.frame.size.width;
    CGRect f = self.inlineSubmitButton.frame;
    self.inlineSubmitButton.frame = CGRectMake(v - margin - btnWidth, f.origin.y, btnWidth, f.size.height);
}
@end
