#import "BaseViewController.h"
#import "NewsBlurAppDelegate.h"
#import "NewsBlur-Swift.h"

static BOOL NBHasKeyboardTextInput(UIView *view) {
    if (view.isFirstResponder &&
        ([view isKindOfClass:UITextField.class] || [view isKindOfClass:UITextView.class])) return YES;
    for (UIView *child in view.subviews) {
        if (NBHasKeyboardTextInput(child)) return YES;
    }
    return NO;
}

static BOOL NBReaderViewIsVisible(UIView *view, UIWindow *window) {
    if (!window || view.window != window) return NO;
    for (UIView *ancestor = view; ancestor; ancestor = ancestor.superview) {
        if (ancestor.hidden || ancestor.alpha == 0) return NO;
    }
    return YES;
}

static UISplitViewControllerSplitBehavior NBSplitBehaviorFromDecision(StorySplitPreferredBehavior behavior) {
    switch (behavior) {
        case StorySplitPreferredBehaviorTile:
            return UISplitViewControllerSplitBehaviorTile;
        case StorySplitPreferredBehaviorOverlay:
            return UISplitViewControllerSplitBehaviorOverlay;
        default:
            return UISplitViewControllerSplitBehaviorDisplace;
    }
}

@implementation BaseViewController

@synthesize appDelegate;

#pragma mark -
#pragma mark HTTP requests

- (instancetype)init {
    if (self = [super init]) {
        self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    }
    
    return self;
}

- (void)awakeFromNib {
    [super awakeFromNib];
    
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
}

- (BOOL)becomeFirstResponder {
    return [super becomeFirstResponder];
}

#pragma mark -
#pragma mark View methods

- (void)viewIsAppearing:(BOOL)animated {
    [super viewIsAppearing:animated];
    [ReaderMotion screen:self];
}

- (UIView *)readerToastHostView {
    return self.view;
}

- (CGFloat)readerToastBottomOffset {
    return 14.0;
}

- (UIColor *)readerToastAccentColor {
    return nil;
}

- (void)informError:(id)error {
    [self informError:error details:nil statusCode:0];
}

- (void)informError:(id)error statusCode:(NSInteger)statusCode {
    [self informError:error details:nil statusCode:statusCode];
}

- (void)informError:(id)error details:(NSString *)details statusCode:(NSInteger)statusCode {
    NSLog(@"informError: %@", error);
    NSString *errorMessage;
    if ([error isKindOfClass:[NSString class]]) {
        errorMessage = error;
    } else if (statusCode == 503) {
        return [self informError:@"In maintenance mode"];
    } else if (statusCode >= 400) {
        return [self informError:@"The server barfed!"];
    } else {
        errorMessage = [error localizedDescription];
        if ([(NSError *)error code] == 4 &&
            [errorMessage rangeOfString:@"cancelled"].location != NSNotFound) {
            return;
        }
    }

    // BaseViewController.m presents reader errors in the unified 6F Top Band-Strip card (ReaderToastCardView.swift).
    UIView *host = [self readerToastHostView];
    if (!host) return;
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView showInView:host
                              title:errorMessage ?: @""
                           subtitle:details
                              style:ReaderToastStyleError
                        accentColor:nil
                      cancelHandler:nil
                 showsDismissButton:YES
                   autoDismissAfter:(details ? 3.5 : 2.6)
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)informMessage:(NSString *)message {
    // BaseViewController.m presents transient status messages in the 6F Top Band-Strip card (ReaderToastCardView.swift).
    UIView *host = [self readerToastHostView];
    if (!host) return;
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView showInView:host
                              title:message ?: @""
                           subtitle:nil
                              style:ReaderToastStyleInfo
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:1.6
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)informLoadingMessage:(NSString *)message {
    // BaseViewController.m presents loading status messages in the 6F Top Band-Strip card (ReaderToastCardView.swift).
    UIView *host = [self readerToastHostView];
    if (!host) return;
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView showInView:host
                              title:message ?: @""
                           subtitle:nil
                              style:ReaderToastStyleLoading
                        accentColor:[self readerToastAccentColor]
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:2.0
                       bottomOffset:[self readerToastBottomOffset]];
}

- (void)systemAppearanceDidChange:(BOOL)isDark {
    [[ThemeManager themeManager] systemAppearanceDidChange:isDark];
}

- (void)updateTheme {
    // Subclasses should override this, calling super, to update their nav bar, table, etc
    
#if TARGET_OS_MACCATALYST
    appDelegate.splitViewController.view.backgroundColor = UIColor.clearColor;
#else
    appDelegate.splitViewController.view.backgroundColor = UIColorFromLightDarkRGB(0x555555, 0x777777);
#endif
}

- (void)tableView:(UITableView *)tableView redisplayCellAtIndexPath:(NSIndexPath *)indexPath {
    [[tableView cellForRowAtIndexPath:indexPath] setNeedsDisplay];
}

- (void)tableView:(UITableView *)tableView selectRowAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated {
    [self tableView:tableView selectRowAtIndexPath:indexPath animated:animated scrollPosition:UITableViewScrollPositionNone];
}

- (void)tableView:(UITableView *)tableView selectRowAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated scrollPosition:(UITableViewScrollPosition)scrollPosition {
    [tableView selectRowAtIndexPath:indexPath animated:animated scrollPosition:scrollPosition];
    [self tableView:tableView redisplayCellAtIndexPath:indexPath];
}

- (void)tableView:(UITableView *)tableView deselectRowAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated {
    [tableView deselectRowAtIndexPath:indexPath animated:animated];
    [self tableView:tableView redisplayCellAtIndexPath:indexPath];
}

- (void)collectionView:(UICollectionView *)collectionView redisplayCellAtIndexPath:(NSIndexPath *)indexPath {
    [[collectionView cellForItemAtIndexPath:indexPath] setNeedsDisplay];
}

- (void)collectionView:(UICollectionView *)collectionView selectItemAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated {
    [self collectionView:collectionView selectItemAtIndexPath:indexPath animated:animated scrollPosition:UICollectionViewScrollPositionNone];
}

- (void)collectionView:(UICollectionView *)collectionView selectItemAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated scrollPosition:(UICollectionViewScrollPosition)scrollPosition {
    [collectionView selectItemAtIndexPath:indexPath animated:animated scrollPosition:scrollPosition];
    [self collectionView:collectionView redisplayCellAtIndexPath:indexPath];
}

- (void)collectionView:(UICollectionView *)collectionView deselectItemAtIndexPath:(NSIndexPath *)indexPath animated:(BOOL)animated {
    [collectionView deselectItemAtIndexPath:indexPath animated:animated];
    [self collectionView:collectionView redisplayCellAtIndexPath:indexPath];
}

#pragma mark -
#pragma mark Keyboard support
- (void)addKeyCommandWithInput:(NSString *)input modifierFlags:(UIKeyModifierFlags)modifierFlags action:(SEL)action discoverabilityTitle:(NSString *)discoverabilityTitle {
    [self addKeyCommandWithInput:input modifierFlags:modifierFlags action:action discoverabilityTitle:discoverabilityTitle wantPriority:NO];
}

- (void)addKeyCommandWithInput:(NSString *)input modifierFlags:(UIKeyModifierFlags)modifierFlags action:(SEL)action discoverabilityTitle:(NSString *)discoverabilityTitle wantPriority:(BOOL)wantPriority {
    UIKeyCommand *keyCommand = [UIKeyCommand keyCommandWithInput:input modifierFlags:modifierFlags action:action];
    if ([keyCommand respondsToSelector:@selector(discoverabilityTitle)] && [self respondsToSelector:@selector(addKeyCommand:)]) {
        // BaseViewController.m translates every shortcut title here; localization/manage.py extracts the
        // discoverabilityTitle:@"..." literals passed by callers.
        keyCommand.discoverabilityTitle = [NBLocalization text:discoverabilityTitle];
        if (@available(iOS 15.0, *)) {
            keyCommand.wantsPriorityOverSystemBehavior = wantPriority;
        }
        [self addKeyCommand:keyCommand];
    }
}

- (void)addCancelKeyCommandWithAction:(SEL)action discoverabilityTitle:(NSString *)discoverabilityTitle {
    [self addKeyCommandWithInput:UIKeyInputEscape modifierFlags:0 action:action discoverabilityTitle:discoverabilityTitle];
    [self addKeyCommandWithInput:@"." modifierFlags:UIKeyModifierCommand action:action discoverabilityTitle:discoverabilityTitle];
}

#pragma mark -
#pragma mark UIViewController

- (void) viewDidLoad {
    [super viewDidLoad];

    // BaseViewController.m uses ThemeManager.m's system appearance so Mac Catalyst ignores pinned NSWindow.appearance.
    BOOL isDark = [ThemeManager themeManager].isSystemDark;

    [[ThemeManager themeManager] addThemeGestureRecognizerToView:self.view];
    [[ThemeManager themeManager] systemAppearanceDidChange:isDark];

    [self addKeyCommandWithInput:@"/" modifierFlags:UIKeyModifierShift action:@selector(showKeyboardShortcuts:) discoverabilityTitle:@"Keyboard Shortcuts"];

    // BaseViewController.m keeps reader shortcuts available when UIKit focuses another split-view pane.
    if ([self isKindOfClass:FeedsObjCViewController.class] ||
        [self isKindOfClass:FeedDetailObjCViewController.class] ||
        [self isKindOfClass:DetailViewController.class]) {
        if (![self isKindOfClass:FeedDetailObjCViewController.class]) {
            [self addKeyCommandWithInput:UIKeyInputDownArrow modifierFlags:0 action:@selector(nextStory:) discoverabilityTitle:@"Next Story" wantPriority:YES];
            [self addKeyCommandWithInput:UIKeyInputUpArrow modifierFlags:0 action:@selector(previousStory:) discoverabilityTitle:@"Previous Story" wantPriority:YES];
        }
        [self addKeyCommandWithInput:@"s" modifierFlags:0 action:@selector(saveStoryFromKeyboard:) discoverabilityTitle:@"Save/Unsave Story" wantPriority:YES];

        // BaseViewController.m mirrors the reader's story shortcuts so the Mac story list doesn't beep at J or V (forum #13881).
        [self addKeyCommandWithInput:@"j" modifierFlags:0 action:@selector(nextStory:) discoverabilityTitle:@"Next Story" wantPriority:YES];
        [self addKeyCommandWithInput:@"k" modifierFlags:0 action:@selector(previousStory:) discoverabilityTitle:@"Previous Story" wantPriority:YES];
        [self addReaderShortcutWithInput:@"n" modifierFlags:0 readerAction:@selector(doNextUnreadStory:) discoverabilityTitle:@"Next Unread Story"];
        [self addReaderShortcutWithInput:@"u" modifierFlags:0 readerAction:@selector(toggleStoryUnread:) discoverabilityTitle:@"Toggle Read/Unread"];
        [self addReaderShortcutWithInput:@"m" modifierFlags:0 readerAction:@selector(toggleStoryUnread:) discoverabilityTitle:@"Toggle Read/Unread"];
        [self addReaderShortcutWithInput:@"o" modifierFlags:0 readerAction:@selector(showOriginalSubview:) discoverabilityTitle:@"Open in Browser"];
        [self addReaderShortcutWithInput:@"v" modifierFlags:0 readerAction:@selector(showOriginalSubview:) discoverabilityTitle:@"Open in Browser"];
        [self addReaderShortcutWithInput:@"t" modifierFlags:0 readerAction:@selector(openStoryTrainerFromKeyboard:) discoverabilityTitle:@"Open Story Trainer"];
        [self addReaderShortcutWithInput:@"\r" modifierFlags:UIKeyModifierShift readerAction:@selector(toggleTextView:) discoverabilityTitle:@"Text View"];
        [self addReaderShortcutWithInput:@" " modifierFlags:0 readerAction:@selector(scrollPageDown:) discoverabilityTitle:@"Page Down"];
        [self addReaderShortcutWithInput:@" " modifierFlags:UIKeyModifierShift readerAction:@selector(scrollPageUp:) discoverabilityTitle:@"Page Up"];
        [self addReaderShortcutWithInput:@"c" modifierFlags:0 readerAction:@selector(scrolltoComment) discoverabilityTitle:@"Scroll to Comments"];
        [self addReaderShortcutWithInput:@"s" modifierFlags:UIKeyModifierShift readerAction:@selector(openShareDialog) discoverabilityTitle:@"Share This Story"];
    }
}

- (void)addReaderShortcutWithInput:(NSString *)input modifierFlags:(UIKeyModifierFlags)modifierFlags readerAction:(SEL)readerAction discoverabilityTitle:(NSString *)discoverabilityTitle {
    // BaseViewController.m carries the reader's selector in the command so performReaderShortcut: can forward it to the story pane.
    UIKeyCommand *keyCommand = [UIKeyCommand commandWithTitle:@""
                                                        image:nil
                                                       action:@selector(performReaderShortcut:)
                                                        input:input
                                                modifierFlags:modifierFlags
                                                 propertyList:NSStringFromSelector(readerAction)];
    keyCommand.discoverabilityTitle = [NBLocalization text:discoverabilityTitle];
    keyCommand.wantsPriorityOverSystemBehavior = YES;
    [self addKeyCommand:keyCommand];
}

- (SEL)readerActionForShortcut:(id)sender {
    if (![sender isKindOfClass:UIKeyCommand.class]) return NULL;
    id propertyList = [(UIKeyCommand *)sender propertyList];
    if (![propertyList isKindOfClass:NSString.class]) return NULL;
    return NSSelectorFromString(propertyList);
}

- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    
    if ([self presentedViewController]) {
        [[self presentedViewController] viewWillTransitionToSize:size
                                       withTransitionCoordinator:coordinator];
    }
}

- (void)traitCollectionDidChange:(UITraitCollection *)previousTraitCollection {
    [super traitCollectionDidChange:previousTraitCollection];
    
    // BaseViewController.m uses ThemeManager.m's system appearance so Mac Catalyst ignores pinned NSWindow.appearance.
    BOOL isDark = [ThemeManager themeManager].isSystemDark;
    
    [self systemAppearanceDidChange:isDark];
}

- (UIStatusBarStyle)preferredStatusBarStyle {
    if (!ThemeManager.themeManager.isDarkTheme) {
        return UIStatusBarStyleDarkContent;
    }
    
    return UIStatusBarStyleLightContent;
}

- (BOOL)isPhone {
    return [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone;
}

- (BOOL)isMac {
    return [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomMac;
}

- (BOOL)isVision {
    if (@available(iOS 17.0, *)) {
        return [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomVision;
    } else {
        return NO;
    }
}

- (BOOL)isOS26OrLater {
    if (@available(iOS 26.0, *)) {
        return YES;
    } else {
        return NO;
    }
}

- (BOOL)isPortrait {
    UIWindow *window = [NewsBlurAppDelegate sharedAppDelegate].window;
    UIInterfaceOrientation orientation = window.windowScene.interfaceOrientation;
    if (orientation == UIInterfaceOrientationPortrait || orientation == UIInterfaceOrientationPortraitUpsideDown) {
        return YES;
    } else {
        return NO;
    }
}

- (BOOL)isCompactWidth {
    UIWindow *window = [NewsBlurAppDelegate sharedAppDelegate].window;
    UITraitCollection *traits = window.windowScene.traitCollection;
    
    return traits.horizontalSizeClass == UIUserInterfaceSizeClassCompact;
    //return self.compactWidth > 0.0;
}

- (BOOL)isGrid {
    return self.appDelegate.detailViewController.storyTitlesInGrid;
}

- (BOOL)isGridView {
    return self.appDelegate.detailViewController.storyTitlesInGridView;
}

- (BOOL)isDashboard {
    return self.appDelegate.detailViewController.storyTitlesInDashboard;
}

- (BOOL)fromDashboardStory {
    return self.appDelegate.detailViewController.storyTitlesFromDashboardStory;
}

- (BOOL)isFeedShown {
    return appDelegate.storiesCollection.activeFeed != nil || appDelegate.storiesCollection.activeFolder != nil;
}

- (BOOL)isStoryShown {
    StoryPagesViewController *pages = appDelegate.storyPagesViewController;
    if (pages.isDuoPagedReaderActive) {
        return pages.duoPagedReaderViewController.activeStoryController.activeStoryId != nil ||
            appDelegate.activeStory != nil;
    }
    BOOL pageShown = !pages.currentPage.view.isHidden;
    BOOL hasStory = pages.currentPage.activeStoryId != nil;
    
    return pageShown && hasStory;
}

#pragma mark -
#pragma mark Menus

- (void)buildMenuWithBuilder:(id<UIMenuBuilder>)builder {
    [super buildMenuWithBuilder:builder];
}

- (BOOL)readerKeyboardContextAvailable {
    // BaseViewController.m ignores cached readers after Back and leaves search fields and dialogs in charge of input.
    UIWindow *window = self.viewIfLoaded.window;
    if (self.presentingViewController || self.presentedViewController ||
        self.navigationController.presentedViewController ||
        appDelegate.splitViewController.presentedViewController ||
        appDelegate.feedsNavigationController.presentedViewController || NBHasKeyboardTextInput(window)) return NO;
    return NBReaderViewIsVisible(appDelegate.storyPagesViewController.viewIfLoaded, window) ||
        NBReaderViewIsVisible(appDelegate.feedDetailViewController.viewIfLoaded, window);
}

- (BOOL)canPerformAction:(SEL)action withSender:(id)sender {
    [AppMenuHelper.shared prepareIfNeeded];

    if (action == @selector(nextStory:) || action == @selector(previousStory:) ||
        action == @selector(saveStoryFromKeyboard:)) {
        if (![self readerKeyboardContextAvailable]) return NO;
        if (action == @selector(saveStoryFromKeyboard:)) {
            return self.isStoryShown && NBReaderViewIsVisible(appDelegate.storyPagesViewController.viewIfLoaded, self.viewIfLoaded.window);
        }
        return self.isStoryShown || (self.isFeedShown && appDelegate.storiesCollection.storyLocationsCount > 0);
    }
    
    if (action == @selector(performReaderShortcut:)) {
        // BaseViewController.m enables a mirrored shortcut only when the open reader would accept it from its own pane.
        StoryPagesViewController *reader = appDelegate.storyPagesViewController;
        SEL readerAction = [self readerActionForShortcut:sender];
        if (!readerAction || ![self readerKeyboardContextAvailable]) return NO;
        BOOL storyOpen = self.isStoryShown && NBReaderViewIsVisible(reader.viewIfLoaded, self.viewIfLoaded.window);
        // BaseViewController.m lets N open the first unread story from the list, the way J and the arrows open the first story.
        BOOL opensFirstUnread = readerAction == @selector(doNextUnreadStory:) &&
            self.isFeedShown && appDelegate.storiesCollection.storyLocationsCount > 0;
        if (!storyOpen && !opensFirstUnread) return NO;
        return [reader respondsToSelector:readerAction] && [reader canPerformAction:readerAction withSender:sender];
    }

    if (action == @selector(showStoryStyle:)) {
        return self.isStoryShown;
    }
    if (action == @selector(chooseLayout:) || action == @selector(findInFeedDetail:) ||
        action == @selector(showStoryTitlesStyle:)) {
        return self.isFeedShown;
    } else if (action == @selector(chooseTitle:) || action == @selector(choosePreview:)) {
        return self.isFeedShown && !self.isGrid;
    } else if (action == @selector(chooseGridColumns:) || action == @selector(chooseGridHeight:)) {
        return self.isFeedShown && self.isGrid;
    } else if (action == @selector(openTrainSite) ||
        action == @selector(openTrainSite:) ||
        action == @selector(openNotifications:) ||
        action == @selector(openStatistics:) ||
        action == @selector(moveSite:) ||
        action == @selector(openRenameSite:) ||
        action == @selector(deleteSite:)) {
        return self.isFeedShown && !self.isDashboard && appDelegate.storiesCollection.isCustomFolderOrFeed;
    } else if (action == @selector(muteSite) ||
               action == @selector(muteSite:)) {
        return self.isFeedShown && !self.isDashboard && !appDelegate.storiesCollection.isRiverView;
    } else if (action == @selector(instaFetchFeed:) ||
               action == @selector(doMarkAllRead:)) {
        return self.isFeedShown && !self.isDashboard;
    } else if (action == @selector(toggleListen:)) {
        // BaseViewController.m offers Listen (Y) for the story on screen, but not while typing or in a dialog.
        return self.isStoryShown && [self readerKeyboardContextAvailable];
    } else if (action == @selector(toggleListenPlayback:)) {
        return ListenStoryBridge.isPlayerActive || self.isStoryShown;
    } else if (action == @selector(toggleListenQueue:)) {
        return self.isStoryShown && [ListenStoryBridge offersQueueForStory:self.appDelegate.storyPagesViewController.currentPage.activeStory];
    } else if (action == @selector(showSendTo:) ||
               action == @selector(showTrain:) ||
               action == @selector(showShare:) ||
               action == @selector(nextUnreadStory:) ||
               action == @selector(nextStory:) ||
               action == @selector(previousStory:) ||
               action == @selector(toggleTextStory:) ||
               action == @selector(openInBrowser:)) {
        return self.isStoryShown;
    } else {
        return [super canPerformAction:action withSender:sender];
    }
}

- (void)validateCommand:(UICommand *)command {
    [super validateCommand:command];
    
    if (command.action == @selector(chooseColumns:)) {
        command.state = [command.propertyList isEqualToString:appDelegate.detailViewController.behaviorString];
    } else if (command.action == @selector(chooseLayout:)) {
        NSString *value = self.appDelegate.storiesCollection.activeStoryTitlesPosition;
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseIntelligence:)) {
        NSInteger intelligence = [[NSUserDefaults standardUserDefaults] integerForKey:@"selectedIntelligence"];
        NSString *value = [NSString stringWithFormat:@"%@", @(intelligence + 1)];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseDashboard:)) {
        NSString *value = [[NSUserDefaults standardUserDefaults] objectForKey:@"dashboard_layout"];
        if (value == nil) {
            value = @"vertical";
        }
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(toggleSidebar:)) {
        BOOL isSidebarVisible = !self.appDelegate.splitViewController.isFeedsListHidden;
        command.title = isSidebarVisible ? [NBLocalization text:@"Hide Sidebar"] : [NBLocalization text:@"Show Sidebar"];
    } else if (command.action == @selector(chooseTitle:)) {
        NSString *value = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewTextKey];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(choosePreview:)) {
        NSString *value = [ReaderAppearance linearChoiceForKey:ReaderAppearance.previewImageKey];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseGridColumns:)) {
        NSString *value = [ReaderAppearance choiceForKey:@"sg_cols"];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseGridHeight:)) {
        NSString *value = [ReaderAppearance choiceForKey:@"sg_height"];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseFontSize:)) {
        NSString *value = [[NSUserDefaults standardUserDefaults] objectForKey:@"feed_list_font_size"];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseSpacing:)) {
        NSString *value = [[NSUserDefaults standardUserDefaults] objectForKey:@"feed_list_spacing"];
        command.state = [command.propertyList isEqualToString:value];
    } else if (command.action == @selector(chooseTheme:)) {
        // Check user's actual choice - if Auto, only Auto should be checked
        // If user chose a specific mode, check the effective theme
        NSString *themeStyle = [[NSUserDefaults standardUserDefaults] objectForKey:@"theme_style"];
        if ([themeStyle isEqualToString:@"auto"] || themeStyle == nil) {
            command.state = [command.propertyList isEqualToString:ThemeStyleAuto];
        } else {
            command.state = [command.propertyList isEqualToString:ThemeManager.themeManager.effectiveTheme];
        }
    } else if (command.action == @selector(openRenameSite:)) {
        if (appDelegate.storiesCollection.isRiverOrSocial) {
            command.title = [NBLocalization text:@"Rename Folder…"];
        } else {
            command.title = [NBLocalization text:@"Rename Site…"];
        }
    } else if (command.action == @selector(deleteSite:)) {
        if (appDelegate.storiesCollection.isRiverOrSocial) {
            command.title = [NBLocalization text:@"Delete Folder…"];
        } else {
            command.title = [NBLocalization text:@"Delete Site…"];
        }
    } else if (command.action == @selector(toggleListen:)) {
        command.title = [ListenStoryBridge menuTitleForStory:self.appDelegate.storyPagesViewController.currentPage.activeStory];
    } else if (command.action == @selector(toggleListenQueue:)) {
        NSDictionary *story = self.appDelegate.storyPagesViewController.currentPage.activeStory;
        command.title = [ListenStoryBridge queueMenuTitleForStory:story];
        command.image = [UIImage systemImageNamed:[ListenStoryBridge isQueued:story] ? @"text.badge.minus" : @"text.badge.plus"];
    } else if (command.action == @selector(toggleStorySaved:)) {
        BOOL isRead = [[self.appDelegate.activeStory objectForKey:@"starred"] boolValue];
        if (isRead) {
            command.title = [NBLocalization text:@"Unsave This Story"];
        } else {
            command.title = [NBLocalization text:@"Save This Story"];
        }
    } else if (command.action == @selector(toggleStoryUnread:)) {
        BOOL isRead = [[self.appDelegate.activeStory objectForKey:@"read_status"] boolValue];
        if (isRead) {
            command.title = [NBLocalization text:@"Mark as Unread"];
        } else {
            command.title = [NBLocalization text:@"Mark as Read"];
        }
    } else if (command.action == @selector(chooseMarkRead:)) {
        BOOL isTimeless = [TimelessReadsStore isTimelessFolder:self.appDelegate.storiesCollection.activeFolder];
        NSString *value = isTimeless
            ? ([[NSUserDefaults standardUserDefaults] stringForKey:@"timeless_mark_read_filter"] ?: @"selection")
            : [[NSUserDefaults standardUserDefaults] stringForKey:@"default_mark_read_filter"];
        command.state = [command.propertyList isEqualToString:value];
    }
}

#pragma mark -
#pragma mark File menu

- (IBAction)newSite:(id)sender {
    [appDelegate.feedsViewController tapAddSite:nil];
}

- (IBAction)reloadFeeds:(id)sender {
    [appDelegate reloadFeedsView:NO];
}

- (IBAction)showMuteSites:(id)sender {
    [self.appDelegate showMuteSites];
}

- (IBAction)showOrganizeSites:(id)sender {
    [self.appDelegate showOrganizeSites];
}

- (IBAction)showWidgetSites:(id)sender {
    [self.appDelegate showWidgetSites];
}

- (IBAction)showNotifications:(id)sender {
    [self.appDelegate openNotificationsWithFeed:nil];
}

- (IBAction)showFindFriends:(id)sender {
    [self.appDelegate showFindFriends];
}

- (IBAction)showPremium:(id)sender {
    [self.appDelegate showPremiumDialog];
}

- (IBAction)showSupportForum:(id)sender {
    NSURL *url = [NSURL URLWithString:@"https://forum.newsblur.com"];
    [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
}

- (IBAction)showManageAccount:(id)sender {
    NSURL *url = [NSURL URLWithString:@"https://www.newsblur.com/?next=account"];
    [[UIApplication sharedApplication] openURL:url options:@{} completionHandler:nil];
}

- (IBAction)showLogout:(id)sender {
    [self.appDelegate confirmLogout];
}

#pragma mark -
#pragma mark Edit menu

- (IBAction)findInFeeds:(id)sender {
    [self.appDelegate showColumn:UISplitViewControllerColumnPrimary debugInfo:@"findInFeeds" animated:YES];
    [self.appDelegate.feedsViewController.searchField becomeFirstResponder];
}

- (IBAction)findInFeedDetail:(id)sender {
    [self.appDelegate showColumn:UISplitViewControllerColumnSecondary debugInfo:@"findInFeedDetail" animated:YES];
    [self.appDelegate.feedDetailViewController.searchField becomeFirstResponder];
}

#pragma mark -
#pragma mark View menu

- (IBAction)chooseColumns:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:@"split_behavior"];
    
    [UIView animateWithDuration:0.5 animations:^{
        [self.appDelegate updateSplitBehavior:YES];
    }];
    
    [self.appDelegate.detailViewController updateLayoutWithReload:NO fetchFeeds:YES];
}

- (IBAction)chooseLayout:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    NSString *key = self.appDelegate.storiesCollection.storyTitlesPositionKey;
    NSString *previous = [[NSUserDefaults standardUserDefaults] stringForKey:key];
    
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:key];
    [ReaderAppearance syncLayoutOverrideForActiveFeedPosition:string
                                                 compactPhone:(self.appDelegate.detailViewController.isPhone && self.appDelegate.detailViewController.isPhoneOrCompact)
                                             previousPosition:previous];
    
    [self.appDelegate.detailViewController updateLayoutWithReload:YES fetchFeeds:YES];
}

- (IBAction)chooseIntelligence:(id)sender {
    UICommand *command = sender;
    NSInteger index = [command.propertyList integerValue];
    
    [self.appDelegate.feedsViewController.intelligenceControl setSelectedSegmentIndex:index];
    [self.appDelegate.feedsViewController selectIntelligence];
}

- (IBAction)chooseDashboard:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    NSString *key = @"dashboard_layout";
    
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:key];
    
    if ([string isEqualToString:@"none"]) {
        [self.appDelegate.feedsViewController reloadFeeds:nil];
        [self.appDelegate.feedsViewController selectEverything:nil];
    } else if (self.isDashboard) {
        [self.appDelegate.feedDetailViewController reload];
    } else {
        [self.appDelegate.feedsViewController reloadFeeds:nil];
        [self.appDelegate.feedsViewController selectDashboard:nil];
    }
}


- (IBAction)chooseTitle:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    NSString *key = [ReaderAppearance activeLinearKeyForKey:ReaderAppearance.previewTextKey];
    [ReaderAppearance setChoice:string forKey:key];
    
    [self.appDelegate resizePreviewSize];
}

- (IBAction)choosePreview:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    NSString *key = [ReaderAppearance activeLinearKeyForKey:ReaderAppearance.previewImageKey];
    [ReaderAppearance setChoice:string forKey:key];
    
    [self.appDelegate resizePreviewSize];
}

- (IBAction)chooseGridColumns:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;

    [ReaderAppearance setChoice:string forKey:@"sg_cols"];
}

- (IBAction)chooseGridHeight:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;

    [ReaderAppearance setChoice:string forKey:@"sg_height"];
}

- (IBAction)chooseFontSize:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    // BaseViewController.m: the menu bar's size applies to both lists; the Style screen (ReaderAppearance.swift)
    // sets the feed list, split story titles, and list story titles apart.
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:@"feed_list_font_size"];
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:ReaderAppearance.titleFontSizeKey];
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:ReaderAppearance.splitFontSizeKey];
    
    [self.appDelegate resizeFontSize];
    [self.appDelegate.feedDetailViewController reloadWithSizing];
}

- (IBAction)showReaderStyle:(id)sender {
    // BaseViewController.m: the Style screen opens on the part of the reader this window is showing.
    ReaderAppearanceArea area = ReaderAppearanceAreaFeeds;
    if (self.appDelegate.storyPagesViewController.view.window && self.appDelegate.activeStory) {
        area = ReaderAppearanceAreaDetail;
    } else if (self.appDelegate.feedDetailViewController.view.window) {
        area = ReaderAppearance.activeTitlesArea;
    }
    [self presentStyleArea:area sender:nil];
}

// BaseViewController.m: opens the feed list, story titles, or story Style screen (ToolbarDelegate.swift & FeedsObjCViewController.m).
- (IBAction)showFeedsStyle:(id)sender {
#if TARGET_OS_MACCATALYST
    if (self.appDelegate.feedsViewController.viewIfLoaded.window) {
        [self.appDelegate.feedsViewController showFeedListStyle:sender];
        return;
    }
#endif
    [self presentStyleArea:ReaderAppearanceAreaFeeds sender:sender];
}

- (IBAction)showStoryTitlesStyle:(id)sender {
    [self presentStyleArea:ReaderAppearance.activeTitlesArea sender:sender];
}

- (IBAction)showStoryStyle:(id)sender {
    [self presentStyleArea:ReaderAppearanceAreaDetail sender:sender];
}

// A toolbar button gets a popover pointing at itself; a menu command has nothing to point at and gets a sheet.
- (void)presentStyleArea:(ReaderAppearanceArea)area sender:(id)sender {
    UIViewController *presenter = self.appDelegate.window.rootViewController;
    while (presenter.presentedViewController) {
        presenter = presenter.presentedViewController;
    }
    if ([sender conformsToProtocol:@protocol(UIPopoverPresentationControllerSourceItem)] &&
        ![sender isKindOfClass:[UIBarButtonItem class]] && ![sender isKindOfClass:[UIView class]]) {
        [ReaderAppearancePresenter presentArea:area fromViewController:presenter sourceItem:sender];
        return;
    }
    [ReaderAppearancePresenter presentArea:area fromViewController:presenter sourceView:nil barButtonItem:nil];
}

- (IBAction)chooseSpacing:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:@"feed_list_spacing"];
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:ReaderAppearance.titleSpacingKey];
    [[NSUserDefaults standardUserDefaults] setObject:string forKey:ReaderAppearance.splitSpacingKey];
    
    [self.appDelegate.feedsViewController reloadFeedTitlesTable];
    [self.appDelegate.feedDetailViewController reloadWithSizing];
}

- (IBAction)chooseTheme:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    
    [ThemeManager themeManager].theme = string;
}

- (IBAction)toggleTemporaryFullScreen:(id)sender {
    [self.appDelegate.detailViewController toggleTemporaryFullScreen:sender];
}

- (IBAction)toggleFeeds:(id)sender {
    if (self.appDelegate.detailViewController.isDuoFullscreenReader) {
        [self.appDelegate.detailViewController showDuoFullscreenFeeds:sender];
        return;
    }
    // If in temporary full-screen, exit it instead of normal sidebar toggle.
    if (self.appDelegate.detailViewController.isTemporaryFullScreen) {
        [self.appDelegate.detailViewController resetTemporaryFullScreenIfNeeded];
        return;
    }

    if (self.appDelegate.detailViewController.isUsingNativeFullscreenSidebar &&
        self.appDelegate.detailViewController.fullscreenSidebarPresentation != FullscreenSidebarPresentationFullscreen) {
        FullscreenSidebarPresentation currentPresentation = self.appDelegate.detailViewController.fullscreenSidebarPresentation;
        FullscreenSidebarPresentation nextPresentation = [FullscreenSidebarPresentationDecision presentationAfterSidebarTap:currentPresentation];
        [self.appDelegate.detailViewController applyFullscreenSidebarPresentation:nextPresentation sender:sender];
        return;
    }

    UISplitViewController *splitViewController = self.appDelegate.splitViewController;
    
    NSLog(@"toggleSidebar: displayMode: %@; preferredDisplayMode: %@; splitBehavior: %@", @(splitViewController.displayMode), @(splitViewController.preferredDisplayMode), @(splitViewController.splitBehavior));  // log

    NSString *behavior = self.appDelegate.detailViewController.behaviorString;
    CGSize size = splitViewController.view.bounds.size;
    if (size.width <= 0) {
        size = UIScreen.mainScreen.bounds.size;
    }
    
    StorySplitPreferredBehavior preferredBehavior = [StorySplitBehaviorDecision preferredBehaviorFor:behavior
                                                                                               width:size.width
                                                                                              height:size.height
                                                                                               isMac:self.isMac];
    BOOL shouldShowFeeds = self.appDelegate.splitViewController.isFeedsListHidden;
    if (shouldShowFeeds && self.appDelegate.detailViewController.isPhone &&
        !self.appDelegate.detailViewController.isPhoneOrCompact &&
        splitViewController.style == UISplitViewControllerStyleDoubleColumn) {
        // BaseViewController.m shares DetailViewController.swift's supported native reveal with the Feeds title action.
        [self.appDelegate.detailViewController showColumn:UISplitViewControllerColumnPrimary animated:YES];
        return;
    }
    splitViewController.preferredSplitBehavior = NBSplitBehaviorFromDecision(preferredBehavior);
    // BaseViewController.m lets UIKit choose a valid display mode for the actual split style and behavior.
    if (shouldShowFeeds) {
        [splitViewController showColumn:UISplitViewControllerColumnPrimary];
    } else {
        [splitViewController hideColumn:UISplitViewControllerColumnPrimary];
    }
}

- (IBAction)hideStoryTitlesSidebar:(id)sender {
    [self.appDelegate.detailViewController hideStoryTitlesFromKeyboard:sender];
}

- (IBAction)showStoryTitlesSidebar:(id)sender {
    [self.appDelegate.detailViewController showStoryTitlesFromKeyboard:sender];
}

#pragma mark -
#pragma mark Site menu

- (IBAction)moveSite:(id)sender {
    [self.appDelegate.feedDetailViewController openMoveView:self.appDelegate.navigationController];
}

- (IBAction)openRenameSite:(id)sender {
    [self.appDelegate.feedDetailViewController openRenameSite];
}

- (IBAction)muteSite:(id)sender {
    UIAlertController *alertController = [UIAlertController alertControllerWithTitle:[NSString stringWithFormat:[NBLocalization text:@"Are you sure you wish to mute %@?"], self.appDelegate.storiesCollection.activeTitle] message:nil preferredStyle:UIAlertControllerStyleAlert];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Mute Site"] style:UIAlertActionStyleDestructive handler:^(UIAlertAction * action) {
        [alertController dismissViewControllerAnimated:YES completion:nil];
        [self.appDelegate.feedDetailViewController muteSite];
    }]];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"]
                                                        style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alertController animated:YES completion:nil];
}

- (IBAction)deleteSite:(id)sender {
    UIAlertController *alertController = [UIAlertController alertControllerWithTitle:[NSString stringWithFormat:[NBLocalization text:@"Are you sure you wish to delete %@?"], self.appDelegate.storiesCollection.activeTitle] message:nil preferredStyle:UIAlertControllerStyleAlert];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Delete Site"] style:UIAlertActionStyleDestructive handler:^(UIAlertAction * action) {
        [alertController dismissViewControllerAnimated:YES completion:nil];
        [self.appDelegate.feedDetailViewController deleteSite];
    }]];
    [alertController addAction:[UIAlertAction actionWithTitle:[NBLocalization text:@"Cancel"]
                                                        style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alertController animated:YES completion:nil];
}

- (IBAction)chooseMarkRead:(id)sender {
    UICommand *command = sender;
    NSString *string = command.propertyList;
    BOOL isTimeless = [TimelessReadsStore isTimelessFolder:self.appDelegate.storiesCollection.activeFolder];
    NSString *prefKey = isTimeless ? @"timeless_mark_read_filter" : @"default_mark_read_filter";

    [[NSUserDefaults standardUserDefaults] setObject:string forKey:prefKey];
}

- (IBAction)openTrainSite:(id)sender {
    [self.appDelegate.feedDetailViewController openTrainSite];
}

- (IBAction)openNotifications:(id)sender {
    [self.appDelegate.feedDetailViewController openNotifications:sender];
}

- (IBAction)openStatistics:(id)sender {
    [self.appDelegate.feedDetailViewController openStatistics:sender];
}

- (IBAction)instaFetchFeed:(id)sender {
    [self.appDelegate.feedDetailViewController instafetchFeed];
}

- (IBAction)doMarkAllRead:(id)sender {
    [self.appDelegate.feedDetailViewController doMarkAllRead:sender];
}

// These two are needed for the toolbar in Grid view.
- (IBAction)openMarkReadMenu:(id)sender {
    [self.appDelegate.feedDetailViewController doOpenMarkReadMenu:sender];
}

- (IBAction)openSettingsMenu:(id)sender {
    [self.appDelegate.feedDetailViewController doOpenSettingsMenu:sender];
}

- (IBAction)nextSite:(id)sender {
    [self.appDelegate.feedsViewController selectNextFeed:sender];
}

- (IBAction)previousSite:(id)sender {
    [self.appDelegate.feedsViewController selectPreviousFeed:sender];
}

- (IBAction)nextFolder:(id)sender {
    [self.appDelegate.feedsViewController selectNextFolder:sender];
}

- (IBAction)previousFolder:(id)sender {
    [self.appDelegate.feedsViewController selectPreviousFolder:sender];
}

- (IBAction)openDashboard:(id)sender {
    [self.appDelegate.feedsViewController selectDashboard:sender];
}

- (IBAction)openAllStories:(id)sender {
    [self.appDelegate.feedsViewController selectEverything:sender];
}

#pragma mark -
#pragma mark Story menu

- (IBAction)showSendTo:(id)sender {
    [appDelegate showSendTo:self sender:sender];
}

- (IBAction)showTrain:(id)sender {
    [self.appDelegate.storyPagesViewController openStoryTrainerFromKeyboard:sender];
}

- (IBAction)showShare:(id)sender {
    [self.appDelegate.storyPagesViewController.currentPage openShareDialog];
}

- (IBAction)toggleListen:(id)sender {
    // BaseViewController.m starts or pauses reading the story on screen aloud (Listen/ListenPlayer.swift).
    NSDictionary *story = self.appDelegate.storyPagesViewController.activeStoryForActions
        ?: self.appDelegate.storyPagesViewController.currentPage.activeStory;
    [ListenStoryBridge toggleListenForStory:story];
}

- (IBAction)toggleListenQueue:(id)sender {
    // BaseViewController.m: the Story menu's Add to Up Next for the story on screen (Listen/ListenQueue.swift).
    NSDictionary *story = self.appDelegate.storyPagesViewController.activeStoryForActions
        ?: self.appDelegate.storyPagesViewController.currentPage.activeStory;
    [ListenStoryBridge toggleQueueForStory:story];
}

- (IBAction)toggleListenPlayback:(id)sender {
    // BaseViewController.m: the Mac toolbar's play/pause controls whatever is playing, else starts the story on screen.
    if (ListenStoryBridge.isPlayerActive) {
        [ListenStoryBridge togglePlayback];
    } else {
        [self toggleListen:sender];
    }
}

- (IBAction)nextUnreadStory:(id)sender {
    [self.appDelegate.storyPagesViewController doNextUnreadStory:sender];
}

- (IBAction)nextStory:(id)sender {
    [self.appDelegate.storyPagesViewController changeToNextPage:sender];
}

- (IBAction)saveStoryFromKeyboard:(id)sender {
    [self.appDelegate.storyPagesViewController toggleStorySaved:sender];
}

- (IBAction)performReaderShortcut:(id)sender {
    SEL readerAction = [self readerActionForShortcut:sender];
    if (!readerAction) return;
    [UIApplication.sharedApplication sendAction:readerAction to:self.appDelegate.storyPagesViewController from:sender forEvent:nil];
}

- (IBAction)previousStory:(id)sender {
    [self.appDelegate.storyPagesViewController changeToPreviousPage:sender];
}

- (IBAction)toggleTextStory:(id)sender {
    [self.appDelegate.storyPagesViewController toggleTextView:sender];
}

- (IBAction)openInBrowser:(id)sender {
    [self.appDelegate.storyPagesViewController showOriginalSubview:sender];
}

- (IBAction)showKeyboardShortcuts:(id)sender {
    [self.appDelegate showKeyboardShortcuts];
}

- (void)noopKeyCommand:(id)sender {
}

@end
