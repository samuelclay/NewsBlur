//
//  FontPopover.m
//  NewsBlur
//
//  Created by Roy Yang on 6/18/12.
//  Copyright (c) 2012-2015 NewsBlur. All rights reserved.
//

#import "FontSettingsViewController.h"
#import "NewsBlurAppDelegate.h"
#import "MenuTableViewCell.h"
#import "StoriesCollection.h"
#import "FontListViewController.h"
#import "MenuViewController.h"
#import "NewsBlur-Swift.h"

@interface FontSettingsViewController ()

@property (nonatomic, strong) NSMutableArray *fonts;
@property (nonatomic, strong) UISegmentedControl *duoPagedSegment;

@end

@implementation FontSettingsViewController

#define kMenuOptionHeight 48

- (BOOL)isAskAIEnabled {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    // Default to YES if the key doesn't exist
    if ([userPreferences objectForKey:@"show_ask_ai"] == nil) {
        return YES;
    }
    return [userPreferences boolForKey:@"show_ask_ai"];
}

- (BOOL)isGoToFeedEnabled {
    BOOL isRiver = self.appDelegate.storiesCollection.isRiverView ||
                   self.appDelegate.storiesCollection.isSocialRiverView;
    NSString *feedId = [NSString stringWithFormat:@"%@", self.appDelegate.activeStory[@"story_feed_id"]];
    return isRiver && [[self.appDelegate getFeed:feedId] isKindOfClass:NSDictionary.class];
}

- (BOOL)showsDuoPagedControls {
#if TARGET_OS_MACCATALYST
    return NO;
#else
    return YES;
#endif
}

- (DuoPagedLayoutMode)activeCandidatePagedLayoutMode {
    StoryPagesViewController *pages = self.appDelegate.storyPagesViewController;
    if (pages) {
        DuoPagedLayoutMode candidate = (DuoPagedLayoutMode)pages.candidatePagedLayoutModeRaw;
        if (candidate != DuoPagedLayoutModeDisabled) {
            return candidate;
        }
    }
    return self.appDelegate.detailViewController.isDuoFullscreenReader
        ? DuoPagedLayoutModeTwoUpSpread
        : DuoPagedLayoutModeSinglePage;
}

- (BOOL)isPagedEnabledForCurrentLayout {
    DuoPagedLayoutMode candidate = [self activeCandidatePagedLayoutMode];
    BOOL isDuoDevice = self.appDelegate.detailViewController.canToggleDuoFullscreenReader;
    return [DuoPagedReaderPreferences isPagedEnabledForLayoutMode:candidate
                                                      isDuoDevice:isDuoDevice
                                                         defaults:NSUserDefaults.standardUserDefaults];
}

// FontSettingsViewController.m groups actions independently of optional rows and phone-only controls.
- (NSArray<NSArray<NSNumber *> *> *)menuGroups {
    NSMutableArray *training = [NSMutableArray arrayWithObject:@3];
    if ([self isAskAIEnabled]) [training addObject:@5];
    if ([self isGoToFeedEnabled]) [training addObject:@6];
    [training addObject:@14];
    NSInteger last = UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPhone ? 13 : 12;
    // FontSettingsViewController.m: action 16 (Style) leads section 3 followed directly by action 7 (Font);
    // actions 17 (Paged / Scroll) and 18 (Reading Footer) sit right beside Scroll Orientation (row last - 1)
    // and switch whichever layout (1-up or 2-up) is currently active on iPhone, Duo, and iPad.
    NSMutableArray *appearance = [NSMutableArray arrayWithObject:@16];
    for (NSInteger row = 7; row < last; row++) [appearance addObject:@(row)];
    if ([self showsDuoPagedControls]) {
        [appearance addObject:@17];
        if ([self isPagedEnabledForCurrentLayout]) {
            [appearance addObject:@18];
        }
    }
    [appearance addObject:@(last)];
    // FontSettingsViewController.m: action 15 adds the story to Listen's Up Next (Listen/ListenQueue.swift); 14 is Keyboard Shortcuts.
    NSMutableArray *reading = [NSMutableArray arrayWithArray:@[@1, @0]];
    if ([ListenStoryBridge offersQueueForStory:self.appDelegate.activeStory]) [reading addObject:@15];
    return @[reading, @[@2, @4], training, appearance];
}

// FontSettingsViewController.m names the preset in use on the Style row.
- (NSString *)styleRowTitle {
    return [NSString stringWithFormat:@"%@ · %@", [NBLocalization text:@"Style"],
            [ReaderAppearance currentPresetTitleForArea:ReaderAppearanceAreaDetail]];
}

// FontSettingsViewController.m summarizes the left/right Duo reading footer selection on row 18.
- (NSString *)duoFooterRowTitle {
    return [NSString stringWithFormat:@"%@ · %@", [NBLocalization text:@"Reading Footer"],
            [DuoPagedReaderPreferences footerSummaryWithDefaults:NSUserDefaults.standardUserDefaults]];
}

- (NSInteger)actionAtIndexPath:(NSIndexPath *)indexPath {
    return [self menuGroups][indexPath.section][indexPath.row].integerValue;
}

- (NSInteger)numberOfSectionsInTableView:(UITableView *)tableView { return self.menuGroups.count; }

- (CGFloat)tableView:(UITableView *)tableView heightForHeaderInSection:(NSInteger)section {
    return section == 0 ? 0 : 12;
}

- (UIView *)tableView:(UITableView *)tableView viewForHeaderInSection:(NSInteger)section {
    if (section == 0) return nil;
    UIView *header = [[UIView alloc] initWithFrame:CGRectMake(0, 0, tableView.bounds.size.width, 12)];
    header.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    UIView *line = [[UIView alloc] initWithFrame:CGRectMake(14, 5.5, MAX(0, header.bounds.size.width - 28), 1 / MAX(1, self.traitCollection.displayScale))];
    line.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    line.backgroundColor = MenuTableViewCell.menuSeparatorColor;
    [header addSubview:line];
    return header;
}

- (CGFloat)tableView:(UITableView *)tableView heightForFooterInSection:(NSInteger)section { return 0; }

- (id)initWithNibName:(NSString *)nibNameOrNil bundle:(NSBundle *)nibBundleOrNil {
    self = [super initWithNibName:nibNameOrNil bundle:nibBundleOrNil];
    if (self) {
        // Custom initialization
    }
    return self;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    
    self.menuTableView.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    self.menuTableView.separatorStyle = UITableViewCellSeparatorStyleNone;
    self.menuTableView.sectionHeaderTopPadding = 0;
    self.menuTableView.contentInset = UIEdgeInsetsMake(8, 0, 8, 0);
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    
    self.title = [NBLocalization text:@"Story Options"];
    self.navigationItem.backBarButtonItem.title = [NBLocalization text:@"Options"];
    
    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    self.fonts = [NSMutableArray array];
    
    // Leave commented out for future use:
//    [self debugOutputFontNames];
    
    // Available fonts, in alphabetic order.  Remember to add bundled font filenames to the Info.plist.
    [self addBuiltInFontWithName:@"Avenir-Medium" styleClass:@"NB-avenir" displayName:nil];
    [self addBundledFontWithName:@"ChronicleSSm-Book" styleClass:@"ChronicleSSm-Book" displayName:@"Chronicle"];
    [self addBuiltInFontWithName:@"Georgia" styleClass:@"NB-georgia" displayName:nil];
    [self addBundledFontWithName:@"GothamNarrow-Book" styleClass:@"GothamNarrow-Book" displayName:nil];
    [self addBuiltInFontWithName:@"Helvetica" styleClass:@"NB-helvetica" displayName:nil];
    [self addBuiltInFontWithName:@"Palatino-Roman" styleClass:@"NB-palatino" displayName:nil];
    [self addBundledFontWithName:@"SanFrancisco" styleClass:@"NB-sanfrancisco" displayName:@"San Francisco"];
    [self addBundledFontWithName:@"WhitneySSm-Book" styleClass:@"WhitneySSm-Book" displayName:@"Whitney"];
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    
    if ([userPreferences stringForKey:@"story_font_size"]){
        NSString *fontSize = [userPreferences stringForKey:@"story_font_size"];
        if ([fontSize isEqualToString:@"xs"]) {
            [self.fontSizeSegment setSelectedSegmentIndex:0];
        } else if ([fontSize isEqualToString:@"small"]) {
            [self.fontSizeSegment setSelectedSegmentIndex:1];
        } else if ([fontSize isEqualToString:@"medium"]) {
            [self.fontSizeSegment setSelectedSegmentIndex:2];
        } else if ([fontSize isEqualToString:@"large"]) {
            [self.fontSizeSegment setSelectedSegmentIndex:3];
        } else if ([fontSize isEqualToString:@"xl"]) {
            [self.fontSizeSegment setSelectedSegmentIndex:4];
        }
    }
    
    if ([userPreferences stringForKey:@"story_line_spacing"]){
        NSString *lineSpacing = [userPreferences stringForKey:@"story_line_spacing"];
        if ([lineSpacing isEqualToString:@"xs"]) {
            [self.lineSpacingSegment setSelectedSegmentIndex:0];
        } else if ([lineSpacing isEqualToString:@"small"]) {
            [self.lineSpacingSegment setSelectedSegmentIndex:1];
        } else if ([lineSpacing isEqualToString:@"medium"]) {
            [self.lineSpacingSegment setSelectedSegmentIndex:2];
        } else if ([lineSpacing isEqualToString:@"large"]) {
            [self.lineSpacingSegment setSelectedSegmentIndex:3];
        } else if ([lineSpacing isEqualToString:@"xl"]) {
            [self.lineSpacingSegment setSelectedSegmentIndex:4];
        }
    }
    
    if ([userPreferences boolForKey:@"story_full_screen"]) {
        [self.fullscreenSegment setSelectedSegmentIndex:0];
    } else {
        [self.fullscreenSegment setSelectedSegmentIndex:1];
    }
    
    if ([userPreferences boolForKey:@"story_autoscroll"]) {
        [self.autoscrollSegment setSelectedSegmentIndex:1];
    } else {
        [self.autoscrollSegment setSelectedSegmentIndex:0];
    }
    
    if ([userPreferences objectForKey:@"scroll_stories_horizontally"]){
        BOOL scrollHorizontally = [userPreferences boolForKey:@"scroll_stories_horizontally"];
        if (scrollHorizontally) {
            [self.scrollOrientationSegment setSelectedSegmentIndex:0];
        } else {
            [self.scrollOrientationSegment setSelectedSegmentIndex:1];
        }
    }
    
    // Determine which theme segment to select based on user's actual choice
    // If user chose Auto, show Auto selected (not the resolved theme)
    // If user chose a specific theme mode, show the variant they selected
    NSString *themeStyle = [[NSUserDefaults standardUserDefaults] objectForKey:@"theme_style"];

    if ([themeStyle isEqualToString:@"auto"] || themeStyle == nil) {
        self.themeSegment.selectedSegmentIndex = 0; // Auto
    } else {
        // User chose light or dark mode - show the specific variant
        NSString *effectiveTheme = [ThemeManager themeManager].effectiveTheme;
        if ([effectiveTheme isEqualToString:ThemeStyleLight]) {
            self.themeSegment.selectedSegmentIndex = 1;
        } else if ([effectiveTheme isEqualToString:ThemeStyleSepia]) {
            self.themeSegment.selectedSegmentIndex = 2;
        } else if ([effectiveTheme isEqualToString:ThemeStyleMedium]) {
            self.themeSegment.selectedSegmentIndex = 3;
        } else if ([effectiveTheme isEqualToString:ThemeStyleDark]) {
            self.themeSegment.selectedSegmentIndex = 4;
        } else {
            self.themeSegment.selectedSegmentIndex = 0;
        }
    }
    
    [self.menuTableView reloadData];
    
    // -[NewsBlurAppDelegate navigationController:willShowViewController:animated:] hides this too late, so this gets mis-measured otherwise
    self.navigationController.navigationBarHidden = YES;
    CGSize available = self.view.window.bounds.size;
    if (CGSizeEqualToSize(available, CGSizeZero)) available = UIScreen.mainScreen.bounds.size;
    self.navigationController.preferredContentSize = CGSizeMake(MIN(300, available.width - 32), MIN(self.menuTableView.contentSize.height + 16, available.height - 100));
    
    self.menuTableView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentAlways;
}

//- (BOOL)shouldAutorotateToInterfaceOrientation:(UIInterfaceOrientation)interfaceOrientation {
//	return YES;
//}

// allow keyboard comands
- (BOOL)canBecomeFirstResponder {
    return YES;
}

- (void)debugOutputFontNames {
    NSLog(@"Debugging font names");
    for (NSString *family in [[UIFont familyNames] sortedArrayUsingSelector:@selector(compare:)]) {
        NSLog(@"%@", family);
        
        for (NSString *name in [UIFont fontNamesForFamilyName:family]) {
            NSLog(@"  %@", name);
        }
    }
}
                   
- (void)addBuiltInFontWithName:(NSString *)fontName styleClass:(NSString *)styleClass displayName:(NSString *)displayName {
    UIFont *font = [UIFont fontWithName:fontName size:16.0];
    if ([fontName isEqualToString:@"SanFrancisco"]) {
        font = [UIFont systemFontOfSize:16.0 weight:UIFontWeightRegular];
    }
    
    if (font) {
        if (!displayName) {
            displayName = font.familyName;
        }
        NSAttributedString *attrb = [[NSAttributedString alloc] initWithString:displayName
                                                                    attributes:@{NSFontAttributeName : font}];
        [self.fonts addObject:@{@"name" : attrb, @"style" : styleClass}];
    }
}

- (void)addBundledFontWithName:(NSString *)fontName styleClass:(NSString *)styleClass displayName:(NSString *)displayName {
    [self addBuiltInFontWithName:fontName styleClass:styleClass displayName:displayName];
}

- (IBAction)changeFontSize:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    if ([sender selectedSegmentIndex] == 0) {
        [self.appDelegate.storyPagesViewController changeFontSize:@"xs"];
        [userPreferences setObject:@"xs" forKey:@"story_font_size"];
    } else if ([sender selectedSegmentIndex] == 1) {
        [self.appDelegate.storyPagesViewController changeFontSize:@"small"];
        [userPreferences setObject:@"small" forKey:@"story_font_size"];
    } else if ([sender selectedSegmentIndex] == 2) {
        [self.appDelegate.storyPagesViewController changeFontSize:@"medium"];
        [userPreferences setObject:@"medium" forKey:@"story_font_size"];
    } else if ([sender selectedSegmentIndex] == 3) {
        [self.appDelegate.storyPagesViewController changeFontSize:@"large"];
        [userPreferences setObject:@"large" forKey:@"story_font_size"];
    } else if ([sender selectedSegmentIndex] == 4) {
        [self.appDelegate.storyPagesViewController changeFontSize:@"xl"];
        [userPreferences setObject:@"xl" forKey:@"story_font_size"];
    }
    [userPreferences synchronize];
}

- (IBAction)changeLineSpacing:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    if ([sender selectedSegmentIndex] == 0) {
        [self.appDelegate.storyPagesViewController changeLineSpacing:@"xs"];
        [userPreferences setObject:@"xs" forKey:@"story_line_spacing"];
    } else if ([sender selectedSegmentIndex] == 1) {
        [self.appDelegate.storyPagesViewController changeLineSpacing:@"small"];
        [userPreferences setObject:@"small" forKey:@"story_line_spacing"];
    } else if ([sender selectedSegmentIndex] == 2) {
        [self.appDelegate.storyPagesViewController changeLineSpacing:@"medium"];
        [userPreferences setObject:@"medium" forKey:@"story_line_spacing"];
    } else if ([sender selectedSegmentIndex] == 3) {
        [self.appDelegate.storyPagesViewController changeLineSpacing:@"large"];
        [userPreferences setObject:@"large" forKey:@"story_line_spacing"];
    } else if ([sender selectedSegmentIndex] == 4) {
        [self.appDelegate.storyPagesViewController changeLineSpacing:@"xl"];
        [userPreferences setObject:@"xl" forKey:@"story_line_spacing"];
    }
    [userPreferences synchronize];
}

- (IBAction)changeFullscreen:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    [userPreferences setBool:[sender selectedSegmentIndex] == 0 forKey:@"story_full_screen"];
    [userPreferences synchronize];
    [self.appDelegate.storyPagesViewController changedFullscreen];
}

- (IBAction)changeAutoscroll:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    [userPreferences setBool:[sender selectedSegmentIndex] == 1 forKey:@"story_autoscroll"];
    [userPreferences synchronize];
    [self.appDelegate.storyPagesViewController changedAutoscroll];
}

- (IBAction)changeScrollOrientation:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    [userPreferences setBool:[sender selectedSegmentIndex] == 0 forKey:@"scroll_stories_horizontally"];
    [userPreferences synchronize];
    [self.appDelegate.storyPagesViewController changedScrollOrientation];
}

- (IBAction)changeTheme:(id)sender {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSInteger selectedIndex = [sender selectedSegmentIndex];

    // Update the new theme system: theme_style + theme_light/theme_dark
    switch (selectedIndex) {
        case 0:
            // Auto - follow system
            [userPreferences setObject:@"auto" forKey:@"theme_style"];
            break;
        case 1:
            // Light (Normal)
            [userPreferences setObject:@"light" forKey:@"theme_style"];
            [userPreferences setObject:ThemeStyleLight forKey:@"theme_light"];
            break;
        case 2:
            // Sepia
            [userPreferences setObject:@"light" forKey:@"theme_style"];
            [userPreferences setObject:ThemeStyleSepia forKey:@"theme_light"];
            break;
        case 3:
            // Gray (Medium)
            [userPreferences setObject:@"dark" forKey:@"theme_style"];
            [userPreferences setObject:ThemeStyleMedium forKey:@"theme_dark"];
            break;
        case 4:
            // Black (Dark)
            [userPreferences setObject:@"dark" forKey:@"theme_style"];
            [userPreferences setObject:ThemeStyleDark forKey:@"theme_dark"];
            break;

        default:
            break;
    }

    [userPreferences synchronize];
    [[ThemeManager themeManager] updateTheme];

    self.menuTableView.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    self.menuTableView.separatorStyle = UITableViewCellSeparatorStyleNone;
    self.menuTableView.sectionHeaderTopPadding = 0;
    self.menuTableView.contentInset = UIEdgeInsetsMake(8, 0, 8, 0);
    [self.menuTableView reloadData];
}

#pragma mark - Table view data source

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return self.menuGroups[section].count;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    static NSString *CellIndentifier = @"Cell";

    UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:CellIndentifier];
    NSUInteger iPadOffset = [[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomPhone ? 0 : 1;
    NSInteger adjustedRow = [self actionAtIndexPath:indexPath];

    if (adjustedRow == 8) {
        return [self makeFontSizeTableCell];
    } else if (adjustedRow == 9) {
        return [self makeLineSpacingTableCell];
    } else if (adjustedRow == 10 && iPadOffset == 0) {
        return [self makeFullScreenTableCell];
    } else if (adjustedRow == 11 - iPadOffset) {
        return [self makeAutoscrollTableCell];
    } else if (adjustedRow == 12 - iPadOffset) {
        return [self makeScrollOrientationTableCell];
    } else if (adjustedRow == 13 - iPadOffset) {
        return [self makeThemeTableCell];
    } else if (adjustedRow == 17) {
        return [self makeDuoPagedModeTableCell];
    }

    if (cell == nil) {
        cell = [[MenuTableViewCell alloc]
                initWithStyle:UITableViewCellStyleDefault
                reuseIdentifier:CellIndentifier];
    }

    // FontSettingsViewController.m reuses font-preview cells for actions, so reset both text and font.
    cell.textLabel.attributedText = nil;
    cell.accessoryType = UITableViewCellAccessoryNone;
    cell.textLabel.font = MenuTableViewCell.menuFont;
    cell.textLabel.textColor = UIColorFromRGB(0x303030);
    cell.textLabel.highlightedTextColor = UIColorFromRGB(0x303030);
    cell.textLabel.shadowColor = UIColorFromRGB(0xF0F0F0);
    cell.backgroundView.backgroundColor = UIColorFromRGB(0xFFFFFF);
    cell.selectedBackgroundView.backgroundColor = UIColorFromRGB(0xECEEEA);
    cell.imageView.tintColor = UIColorFromRGB(0x303030);

    if (adjustedRow == 0) {
        bool isSaved = [[self.appDelegate.activeStory objectForKey:@"starred"] boolValue];
        if (isSaved) {
            cell.textLabel.text = [NBLocalization text:@"Unsave this story"];
        } else {
            cell.textLabel.text = [NBLocalization text:@"Save this story"];
        }
        cell.imageView.image = [Utilities templateImageNamed:@"saved-stories" sized:20];
        cell.imageView.tintColor = UIColorFromRGB(0x95968F);
    } else if (adjustedRow == 1) {
        bool isRead = [[self.appDelegate.activeStory objectForKey:@"read_status"] boolValue];
        if (isRead) {
            cell.textLabel.text = [NBLocalization text:@"Mark as unread"];
        } else {
            cell.textLabel.text = [NBLocalization text:@"Mark as read"];
        }
        cell.imageView.image = [Utilities templateImageNamed:@"indicator-unread" sized:16];
        cell.imageView.tintColor = UIColorFromRGB(0x6A6659);
    } else if (adjustedRow == 2) {
        cell.textLabel.text = [NBLocalization text:@"Send to..."];
        cell.imageView.image = [Utilities templateImageNamed:@"sendto" sized:20];
        cell.imageView.tintColor = UIColorFromRGB(0xBD9146);
    } else if (adjustedRow == 3) {
        cell.textLabel.text = [NBLocalization text:@"Train this story"];
        cell.imageView.image = [Utilities templateImageNamed:@"dialog-trainer" sized:20];
        cell.imageView.tintColor = UIColorFromRGB(0x689ED7);
    } else if (adjustedRow == 4) {
        cell.textLabel.text = [NBLocalization text:@"Share on NewsBlur…"];
        cell.imageView.image = [Utilities templateImageNamed:@"share" sized:20];
        cell.imageView.tintColor = UIColorFromRGB(0x94968E);
    } else if (adjustedRow == 5) {
        cell.textLabel.text = [NBLocalization text:@"Ask AI"];
        if (@available(iOS 13.0, *)) {
            cell.imageView.image = [[UIImage systemImageNamed:@"sparkles"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        }
        cell.imageView.tintColor = UIColorFromRGB(0x709E5D);
    } else if (adjustedRow == 15) {
        BOOL isQueued = [ListenStoryBridge isQueued:self.appDelegate.activeStory];
        cell.textLabel.text = [ListenStoryBridge queueMenuTitleForStory:self.appDelegate.activeStory];
        cell.imageView.image = [[UIImage systemImageNamed:isQueued ? @"text.badge.minus" : @"text.badge.plus"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        cell.imageView.tintColor = UIColorFromRGB(0x8C59D9);
    } else if (adjustedRow == 6) {
        cell.textLabel.text = [NBLocalization text:@"Go to feed"];
        cell.imageView.image = [[UIImage systemImageNamed:@"newspaper"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        cell.imageView.tintColor = UIColorFromRGB(0x95968F);
    } else if (adjustedRow == 16) {
        cell.textLabel.text = [self styleRowTitle];
        cell.imageView.image = [[UIImage systemImageNamed:@"slider.horizontal.3"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        cell.imageView.tintColor = UIColorFromRGB(0x95968F);
    } else if (adjustedRow == 18) {
        cell.textLabel.text = [self duoFooterRowTitle];
        cell.imageView.image = [[UIImage systemImageNamed:@"dock.rectangle"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        cell.imageView.tintColor = UIColorFromRGB(0x95968F);
        cell.accessoryType = UITableViewCellAccessoryDisclosureIndicator;
    } else if (adjustedRow == 14) {
        cell.textLabel.text = [NBLocalization text:@"Keyboard Shortcuts"];
        cell.imageView.image = [[UIImage systemImageNamed:@"keyboard"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
        cell.imageView.tintColor = UIColorFromRGB(0x95968F);
    } else if (adjustedRow == 7) {
        NSString *fontStyle = [[NSUserDefaults standardUserDefaults] stringForKey:@"fontStyle"];
        if (!fontStyle) {
            fontStyle = @"GothamNarrow-Book";
        }
        NSUInteger idx = [self.fonts indexOfObjectPassingTest:^BOOL(NSDictionary *obj, NSUInteger idx, BOOL * _Nonnull stop) {
            return [obj[@"style"] isEqualToString:fontStyle];
        }];
        if (idx != NSNotFound) {
            NSDictionary *font = self.fonts[idx];
            NSAttributedString *name = font[@"name"];
            cell.textLabel.text = name.string;
            UIFont *previewFont = name.length ? [name attribute:NSFontAttributeName atIndex:0 effectiveRange:NULL] : nil;
            if (previewFont) {
                cell.textLabel.font = [[UIFontMetrics metricsForTextStyle:UIFontTextStyleBody]
                                      scaledFontForFont:previewFont];
            }
        } else {
            cell.textLabel.text = [NBLocalization text:@"Font..."];
        }
        cell.imageView.image = [[UIImage imageNamed:@"choose_font.png"] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate];
    }

    return cell;
}

- (CGFloat)tableView:(UITableView *)tableView heightForRowAtIndexPath:(NSIndexPath *)indexPath {
    NSInteger action = [self actionAtIndexPath:indexPath];
    if (action == 14) {
        return MAX(kMenuOptionHeight, [MenuTableViewCell heightForTitle:[NBLocalization text:@"Keyboard Shortcuts"] width:tableView.bounds.size.width]);
    }
    if (action == 16) {
        return MAX(kMenuOptionHeight, [MenuTableViewCell heightForTitle:[self styleRowTitle] width:tableView.bounds.size.width]);
    }
    if (action == 18) {
        return MAX(kMenuOptionHeight, [MenuTableViewCell heightForTitle:[self duoFooterRowTitle] width:tableView.bounds.size.width]);
    }
    if (action == 15) {
        NSString *queueTitle = [ListenStoryBridge queueMenuTitleForStory:self.appDelegate.activeStory];
        return MAX(kMenuOptionHeight, [MenuTableViewCell heightForTitle:queueTitle width:tableView.bounds.size.width]);
    }
    if (action >= 8) return kMenuOptionHeight;
    NSArray *titles = @[[NBLocalization text:@"Unsave this story"], [NBLocalization text:@"Mark as unread"], [NBLocalization text:@"Send to…"], [NBLocalization text:@"Train this story"],
                        [NBLocalization text:@"Share on NewsBlur…"], [NBLocalization text:@"Ask AI"], [NBLocalization text:@"Go to feed"], [NBLocalization text:@"Font…"]];
    return MAX(kMenuOptionHeight, [MenuTableViewCell heightForTitle:titles[action] width:tableView.bounds.size.width]);
}

- (NSIndexPath *)tableView:(UITableView *)tableView willSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    NSInteger adjustedRow = [self actionAtIndexPath:indexPath];
    if (adjustedRow >= 8 && adjustedRow != 14 && adjustedRow != 15 && adjustedRow != 16 && adjustedRow != 18) {
        return nil;
    }
    return indexPath;
}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    NSInteger adjustedRow = [self actionAtIndexPath:indexPath];
    if (adjustedRow == 18) {
        DuoPagedFooterSettingsViewController *controller = [[DuoPagedFooterSettingsViewController alloc] init];
        [self.navigationController pushViewController:controller animated:YES];
        return;
    }
    if (adjustedRow == 14) {
        [self.appDelegate showKeyboardShortcuts];
        return;
    }
    if (adjustedRow == 16) {
        NewsBlurAppDelegate *appDelegate = self.appDelegate;
        [self dismissViewControllerAnimated:YES completion:^{
            StoryPagesViewController *pages = appDelegate.storyPagesViewController;
#if TARGET_OS_MACCATALYST
            // FontSettingsViewController.m: the Mac's gear is a window toolbar item, so the popover points at the
            // same spot this menu did (StoryPagesObjCViewController.m toggleFontSize).
            UIView *storiesView = pages.navigationController.view;
            [ReaderAppearancePresenter presentArea:ReaderAppearanceAreaDetail fromViewController:pages
                                        sourceView:storiesView
                                        sourceRect:CGRectMake(storiesView.frame.size.width - 59, 0, 20, 20) barButtonItem:nil];
#else
            [ReaderAppearancePresenter presentArea:ReaderAppearanceAreaDetail fromViewController:pages
                                        sourceView:nil barButtonItem:appDelegate.isPhone ? nil : pages.settingsPresentationBarButton];
#endif
        }];
        return;
    }
    if (adjustedRow != 7 && adjustedRow != 3) {
        [self dismissViewControllerAnimated:adjustedRow != 4 && adjustedRow != 5 completion:nil];
    }

    if (adjustedRow == 0) {
        [self.appDelegate.storiesCollection toggleStorySaved];
        [self.appDelegate.feedDetailViewController reloadWithSizing];
        [self.appDelegate.storyPagesViewController refreshHeaders];
    } else if (adjustedRow == 1) {
        [self.appDelegate.storiesCollection toggleStoryUnread];
        NSString *storyHash = self.appDelegate.activeStory[@"story_hash"];
        if (![self.appDelegate.feedDetailViewController refreshVisibleReadStateForStoryHash:storyHash]) {
            [self.appDelegate.feedDetailViewController reloadWithSizing];
        }
        [self.appDelegate.storyPagesViewController refreshHeaders];
    } else if (adjustedRow == 2) {
        [self.appDelegate.storyPagesViewController openSendToDialog:self.appDelegate.storyPagesViewController.settingsPresentationBarButton];
    } else if (adjustedRow == 3) {
        [self.appDelegate openTrainStory:self.appDelegate.storyPagesViewController.settingsPresentationBarButton];
    } else if (adjustedRow == 4) {
        [self.appDelegate.storyPagesViewController openShareDialog];
    } else if (adjustedRow == 5) {
        [self.appDelegate openAskAIDialog:self.appDelegate.activeStory];
    } else if (adjustedRow == 6) {
        [self goToFeed];
    } else if (adjustedRow == 7) {
        [self showFontList];
    } else if (adjustedRow == 15) {
        [ListenStoryBridge toggleQueueForStory:self.appDelegate.activeStory];
    }
}

- (void)goToFeed {
    NewsBlurAppDelegate *appDelegate = self.appDelegate;
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",
                           [appDelegate.activeStory objectForKey:@"story_feed_id"]];
    // FontSettingsViewController.m captures social source metadata before switching to a regular feed preview.
    NSDictionary *feed = [appDelegate getFeed:feedIdStr];
    NSString *targetFolder = nil;

    for (NSString *folderName in appDelegate.dictFoldersArray) {
        NSArray *feeds = [appDelegate.dictFolders objectForKey:folderName];
        for (id fId in feeds) {
            if ([[NSString stringWithFormat:@"%@", fId] isEqualToString:feedIdStr]) {
                targetFolder = folderName;
                break;
            }
        }
        if (targetFolder) break;
    }

    if (targetFolder || [feed isKindOfClass:NSDictionary.class]) {
        // Clear story state so isStoryShown returns NO,
        // preventing showColumn:Secondary from pushing storyPagesVC
        appDelegate.activeStory = nil;
        appDelegate.storyPagesViewController.currentPage.activeStoryId = nil;
        appDelegate.storyPagesViewController.currentPage.view.hidden = YES;
        // Reset river view so it loads as a single feed, not a folder
        appDelegate.storiesCollection.isRiverView = NO;
        appDelegate.storiesCollection.isSocialRiverView = NO;
        appDelegate.storiesCollection.isSocialView = NO;

        if (targetFolder) {
            [appDelegate.feedsNavigationController popToRootViewControllerAnimated:NO];
            [appDelegate loadFolder:targetFolder feedID:feedIdStr];
        } else {
            [appDelegate loadTryFeedDetailView:feedIdStr withStory:nil isSocial:NO
                                     withUser:feed showFindingStory:NO];
        }
    }
}

- (void)deleteSite {
    [MBProgressHUD hideHUDForView:self.view animated:YES];
    [ReaderToastCardView showInView:self.view
                              title:[NBLocalization text:@"Deleting..."]
                           subtitle:nil
                              style:ReaderToastStyleLoading
                        accentColor:nil
                      cancelHandler:nil
                 showsDismissButton:NO
                   autoDismissAfter:0
                       bottomOffset:18.0];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/delete_feed",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:[self.appDelegate.storiesCollection.activeFeed objectForKey:@"id"] forKey:@"feed_id"];
    [params setObject:[self.appDelegate extractFolderName:self.appDelegate.storiesCollection.activeFolder] forKey:@"in_folder"];
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self.appDelegate reloadFeedsView:YES];
        [self.appDelegate.feedsNavigationController
         popToViewController:[self.appDelegate.feedsNavigationController.viewControllers
                              objectAtIndex:0]
         animated:YES];
        [ReaderToastCardView hideInView:self.view animated:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [ReaderToastCardView hideInView:self.view animated:YES];
        NSLog(@"Error: %@", error);
        [self.appDelegate informError:error];
    }];
}

- (void)showFontList {
    FontListViewController *controller = [[FontListViewController alloc] initWithNibName:@"FontListViewController" bundle:nil];
    
    controller.fonts = self.fonts;
    
    [self.navigationController showViewController:controller sender:self];
}

- (UITableViewCell *)makeFontSizeTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    
    self.fontSizeSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    // FontSettingsViewController.m keeps the size abbreviations language-neutral, like clothing sizes.
    NSArray<NSString *> *sizeTitles = @[@"XS", @"S", @"M", @"L", @"XL"];
    for (NSUInteger index = 0; index < sizeTitles.count; index++) {
        [self.fontSizeSegment setTitle:sizeTitles[index] forSegmentAtIndex:index];
    }
#if !TARGET_OS_MACCATALYST
    self.fontSizeSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.fontSizeSegment setTitleTextAttributes:@{NSFontAttributeName:[UIFont fontWithName:@"WhitneySSm-Medium" size:12.0f]} forState:UIControlStateNormal];
    [self.fontSizeSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:0];
    [self.fontSizeSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:1];
    [self.fontSizeSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:2];
    [self.fontSizeSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:3];
    [self.fontSizeSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:4];
    
    [[ThemeManager themeManager] updateSegmentedControl:self.fontSizeSegment];
    
    self.fontSizeSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.fontSizeSegment];
    
    return cell;
}

- (UITableViewCell *)makeLineSpacingTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    
    self.lineSpacingSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    [self.lineSpacingSegment setImage:[UIImage imageNamed:@"line_spacing_xs"] forSegmentAtIndex:0];
    [self.lineSpacingSegment setImage:[UIImage imageNamed:@"line_spacing_s"] forSegmentAtIndex:1];
    [self.lineSpacingSegment setImage:[UIImage imageNamed:@"line_spacing_m"] forSegmentAtIndex:2];
    [self.lineSpacingSegment setImage:[UIImage imageNamed:@"line_spacing_l"] forSegmentAtIndex:3];
    [self.lineSpacingSegment setImage:[UIImage imageNamed:@"line_spacing_xl"] forSegmentAtIndex:4];
#if !TARGET_OS_MACCATALYST
    self.lineSpacingSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    
    [[ThemeManager themeManager] updateSegmentedControl:self.lineSpacingSegment];
    
    self.lineSpacingSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.lineSpacingSegment];
    
    return cell;
}

- (UITableViewCell *)makeFullScreenTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    
    self.fullscreenSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    [self.fullscreenSegment setTitle:[NBLocalization text:@"Full Screen"] forSegmentAtIndex:0];
    [self.fullscreenSegment setTitle:[NBLocalization text:@"Toolbar"] forSegmentAtIndex:1];
#if !TARGET_OS_MACCATALYST
    self.fullscreenSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.fullscreenSegment setTitleTextAttributes:@{NSFontAttributeName:[UIFont fontWithName:@"WhitneySSm-Medium" size:12.0f]} forState:UIControlStateNormal];
    [self.fullscreenSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:0];
    [self.fullscreenSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:1];
    
    [[ThemeManager themeManager] updateSegmentedControl:self.fullscreenSegment];
    
    self.fullscreenSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.fullscreenSegment];
    
    return cell;
}

- (UITableViewCell *)makeAutoscrollTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    
    self.autoscrollSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    [self.autoscrollSegment setTitle:[NBLocalization text:@"Manual scroll"] forSegmentAtIndex:0];
    [self.autoscrollSegment setTitle:[NBLocalization text:@"Auto scroll"] forSegmentAtIndex:1];
#if !TARGET_OS_MACCATALYST
    self.autoscrollSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.autoscrollSegment setTitleTextAttributes:@{NSFontAttributeName:[UIFont fontWithName:@"WhitneySSm-Medium" size:12.0f]} forState:UIControlStateNormal];
    [self.autoscrollSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:0];
    [self.autoscrollSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:1];
    
    [[ThemeManager themeManager] updateSegmentedControl:self.autoscrollSegment];
    
    self.autoscrollSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.autoscrollSegment];
    
    return cell;
}

- (IBAction)changeDuoPagedMode:(UISegmentedControl *)sender {
    BOOL paged = (sender.selectedSegmentIndex == 0);
    DuoPagedLayoutMode candidate = [self activeCandidatePagedLayoutMode];
    BOOL isDuoDevice = self.appDelegate.detailViewController.canToggleDuoFullscreenReader;
    [DuoPagedReaderPreferences setPagedEnabled:paged
                                 forLayoutMode:candidate
                                   isDuoDevice:isDuoDevice
                                      defaults:NSUserDefaults.standardUserDefaults];
    [self.appDelegate.storyPagesViewController changedDuoPagedMode];
    [self.menuTableView reloadData];
    CGSize available = self.view.window.bounds.size;
    if (CGSizeEqualToSize(available, CGSizeZero)) available = UIScreen.mainScreen.bounds.size;
    self.navigationController.preferredContentSize = CGSizeMake(
        MIN(300, available.width - 32),
        MIN(self.menuTableView.contentSize.height + 16, available.height - 100)
    );
}

- (UITableViewCell *)makeDuoPagedModeTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;

    if (!self.duoPagedSegment) {
        self.duoPagedSegment = [[UISegmentedControl alloc] initWithItems:@[
            [NBLocalization text:@"Paged"],
            [NBLocalization text:@"Scroll"]
        ]];
        self.duoPagedSegment.accessibilityIdentifier = @"duo-paged-mode-segment";
        [self.duoPagedSegment addTarget:self action:@selector(changeDuoPagedMode:) forControlEvents:UIControlEventValueChanged];
    }
    self.duoPagedSegment.selectedSegmentIndex = [self isPagedEnabledForCurrentLayout] ? 0 : 1;
    self.duoPagedSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
#if !TARGET_OS_MACCATALYST
    self.duoPagedSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.duoPagedSegment setTitleTextAttributes:@{NSFontAttributeName:[UIFont fontWithName:@"WhitneySSm-Medium" size:12.0f]} forState:UIControlStateNormal];
    [[ThemeManager themeManager] updateSegmentedControl:self.duoPagedSegment];
    self.duoPagedSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.duoPagedSegment];

    return cell;
}

- (UITableViewCell *)makeScrollOrientationTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;
    
    self.scrollOrientationSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    UIImageSymbolConfiguration *scrollIconConfig = [UIImageSymbolConfiguration configurationWithPointSize:14 weight:UIImageSymbolWeightMedium];
    [self.scrollOrientationSegment setImage:[[UIImage systemImageNamed:@"arrow.left.and.right" withConfiguration:scrollIconConfig] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate] forSegmentAtIndex:0];
    [self.scrollOrientationSegment setImage:[[UIImage systemImageNamed:@"arrow.up.and.down" withConfiguration:scrollIconConfig] imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate] forSegmentAtIndex:1];
#if !TARGET_OS_MACCATALYST
    self.scrollOrientationSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.scrollOrientationSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:0];
    [self.scrollOrientationSegment setContentOffset:CGSizeMake(0, 1) forSegmentAtIndex:1];
    
    [[ThemeManager themeManager] updateSegmentedControl:self.scrollOrientationSegment];
    
    self.scrollOrientationSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.scrollOrientationSegment];
    
    return cell;
}

- (UITableViewCell *)makeThemeTableCell {
    UITableViewCell *cell = [[UITableViewCell alloc] init];
    cell.frame = CGRectMake(0, 0, 240, kMenuOptionHeight);
    cell.selectionStyle = UITableViewCellSelectionStyleNone;
    cell.separatorInset = UIEdgeInsetsZero;
    cell.backgroundColor = MenuTableViewCell.menuBackgroundColor;

    UIImage *lightImage = [self themeImageWithName:@"theme_color_light" selected:NO];
    UIImage *sepiaImage = [self themeImageWithName:@"theme_color_sepia" selected:NO];
    UIImage *mediumImage = [self themeImageWithName:@"theme_color_medium" selected:NO];
    UIImage *darkImage = [self themeImageWithName:@"theme_color_dark" selected:NO];

    self.themeSegment.frame = CGRectMake(8, 7, cell.frame.size.width - 8*2, kMenuOptionHeight - 7*2);
    [self.themeSegment setTitle:[NBLocalization text:@"Auto"] forSegmentAtIndex:0];
    [self.themeSegment setImage:lightImage forSegmentAtIndex:1];
    [self.themeSegment setImage:sepiaImage forSegmentAtIndex:2];
    [self.themeSegment setImage:mediumImage forSegmentAtIndex:3];
    [self.themeSegment setImage:darkImage forSegmentAtIndex:4];

#if !TARGET_OS_MACCATALYST
    self.themeSegment.backgroundColor = UIColorFromRGB(0xeeeeee);
#endif
    [self.themeSegment setTitleTextAttributes:@{NSFontAttributeName:[UIFont fontWithName:@"WhitneySSm-Medium" size:12.0f]} forState:UIControlStateNormal];

    // Use standard segmented control styling
    [[ThemeManager themeManager] updateSegmentedControl:self.themeSegment];

    // Show white pill for all selections (Auto and color themes)
    self.themeSegment.selectedSegmentTintColor = UIColorFromLightSepiaMediumDarkRGB(0xdce6f0, 0xFAF5ED, 0xbbbbbb, 0x888890);

    self.themeSegment.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [cell.contentView addSubview:self.themeSegment];

    return cell;
}

- (UIImage *)themeImageWithName:(NSString *)name selected:(BOOL)selected {
    if (selected) {
        name = [name stringByAppendingString:@"-sel"];
    }

    UIImage *image = [UIImage imageNamed:name];

    // Scale to a consistent size that fits well in the segmented control
    CGFloat size = 22.0;
    if ([[UIDevice currentDevice] userInterfaceIdiom] == UIUserInterfaceIdiomMac) {
        size = 20.0;
    }

    image = [Utilities imageWithImage:image convertToSize:CGSizeMake(size, size)];
    image = [image imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];

    return image;
}

@end
