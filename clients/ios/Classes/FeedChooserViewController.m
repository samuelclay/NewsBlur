#import "NewsBlur-Swift.h"
//
//  FeedChooserViewController.m
//  NewsBlur
//
//  Created by David Sinclair on 2016-01-22.
//  Copyright © 2016 NewsBlur. All rights reserved.
//
//  FeedChooserViewController.m owns data loading, sorting, UserDefaults persistence,
//  and API mutations for Mute Sites, Organize Sites, Widget Sites, and Dashboard Sites,
//  hosting the Window Light SwiftUI presentation defined in FeedChooserView.swift.
//

#import "FeedChooserViewController.h"
#import "NewsBlurAppDelegate.h"
#import "NSObject+SBJSON.h"
#import "FeedChooserItem.h"

static NSString * const kWidgetGroupSuiteName = @"group.com.newsblur.NewsBlur-Group";
static NSString * const kWidgetFeedsArrayKey = @"widget:feeds_array";
static NSString * const kWidgetShowFolderKey = @"widget:show_folder";

@interface FeedChooserViewController ()

@property (nonatomic, strong) FeedChooserBridge *bridge;
@property (nonatomic, strong) UIViewController *hostingController;

@property (nonatomic, strong) NSArray<FeedChooserItem *> *sections;
@property (nonatomic, strong) NSArray<NSString *> *sectionKeys;
@property (nonatomic, strong) NSArray<FeedChooserItem *> *folders;
@property (nonatomic, strong) NSDictionary *dictFolders;
@property (nonatomic, strong) NSDictionary *inactiveFeeds;
@property (nonatomic, strong) NSSet<NSString *> *initialMutedIdentifiers;
@property (nonatomic) BOOL hasLoadedInactiveFeeds;
@property (nonatomic) BOOL isBusy;

@property (nonatomic, strong) NSMutableSet<NSString *> *selectedRowKeys;
@property (nonatomic, strong) NSArray<NSString *> *allRowKeys;
@property (nonatomic, strong) NSDictionary<NSString *, FeedChooserItem *> *rowItemByKey;
@property (nonatomic, strong) NSDictionary<NSString *, id> *rowSourceFolderByKey;
@property (nonatomic, strong) NSDictionary<NSString *, NSNumber *> *rowSectionIndexByKey;
@property (nonatomic, strong) NSDictionary<NSString *, NSArray<NSString *> *> *rowKeysByIdentifier;
@property (nonatomic, strong) NSArray<NSArray<NSString *> *> *rowKeysBySection;

@property (nonatomic) FeedChooserSort sort;
@property (nonatomic) BOOL ascending;
@property (nonatomic) BOOL flat;
@property (nonatomic) NSInteger selectedSection;
@property (nonatomic, strong) NSUserDefaults *groupDefaults;
@property (nonatomic, readonly) NSArray *widgetFeeds;

@end

@implementation FeedChooserViewController

- (void)dealloc {
    [[NSNotificationCenter defaultCenter] removeObserver:self];
}

- (void)loadView {
    // FeedChooserViewController.m uses a plain UIView so it never loads the legacy XIB.
    UIView *rootView = [[UIView alloc] initWithFrame:CGRectZero];
    rootView.backgroundColor = WindowLightSheetHelper.backgroundColor;
    self.view = rootView;
}

- (void)viewDidLoad {
    [super viewDidLoad];

    self.appDelegate = [NewsBlurAppDelegate sharedAppDelegate];
    self.selectedSection = -1;
    self.selectedRowKeys = [NSMutableSet set];
    self.allRowKeys = @[];
    self.rowItemByKey = @{};
    self.rowSourceFolderByKey = @{};
    self.rowSectionIndexByKey = @{};
    self.rowKeysByIdentifier = @{};
    self.rowKeysBySection = @[];
    self.sections = @[];
    self.sectionKeys = @[];
    self.folders = @[];

    if (self.operation == FeedChooserOperationWidgetSites) {
        self.groupDefaults = [[NSUserDefaults alloc] initWithSuiteName:kWidgetGroupSuiteName];
    }

    [self setupSwiftUIHost];
    [self addCancelKeyCommandWithAction:@selector(cancel)
                   discoverabilityTitle:[NBLocalization text:@"Cancel"]];

    [[NSNotificationCenter defaultCenter] addObserver:self
                                             selector:@selector(finishedLoadingFeedsNotification:)
                                                 name:@"FinishedLoadingFeedsNotification"
                                               object:nil];

    [self updateControls];

    if (self.operation == FeedChooserOperationMuteSites) {
        [self performGetInactiveFeeds];
    } else if (self.operation == FeedChooserOperationOrganizeSites) {
        [self updateDictFolders];
        [self rebuildItems];
    } else if (self.operation == FeedChooserOperationDashboardSites) {
        [self updateDictFolders];
        [self rebuildItems];
        [self applyInitialDashboardSelection];
    } else {
        [self updateDictFolders];
        [self rebuildItems];
        [self updateSelectedWidgets];
    }
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.navigationController setNavigationBarHidden:YES animated:animated];
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [self.bridge refreshTheme];
}

- (void)updateTheme {
    [super updateTheme];
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [self.bridge refreshTheme];
}

- (void)systemAppearanceDidChange:(BOOL)isDark {
    [super systemAppearanceDidChange:isDark];
    self.view.backgroundColor = WindowLightSheetHelper.backgroundColor;
    [self.bridge refreshTheme];
}

- (NewsBlurAppDelegate *)appDelegate {
    return super.appDelegate ?: [NewsBlurAppDelegate sharedAppDelegate];
}

#pragma mark - SwiftUI Host Setup

- (void)setupSwiftUIHost {
    FeedChooserBridge *bridge = [FeedChooserBridge new];
    [bridge configureWithOperation:(NSInteger)self.operation];

    __weak typeof(self) weakSelf = self;
    bridge.onToggleRow = ^(NSString *rowKey) {
        [weakSelf handleToggleRowKey:rowKey];
    };
    bridge.onToggleSection = ^(NSInteger sectionIndex, NSArray<NSString *> *visibleRowKeys) {
        [weakSelf handleToggleSection:sectionIndex visibleRowKeys:visibleRowKeys];
    };
    bridge.onSelectSort = ^(NSInteger sortValue) {
        [weakSelf sort:(FeedChooserSort)sortValue];
    };
    bridge.onSelectAscending = ^(BOOL ascending) {
        [weakSelf handleSetAscending:ascending];
    };
    bridge.onSelectFlat = ^(BOOL flat) {
        [weakSelf handleSetFlat:flat];
    };
    bridge.onSelectAll = ^{
        [weakSelf handleSelectAll:YES];
    };
    bridge.onSelectNone = ^{
        [weakSelf handleSelectAll:NO];
    };
    bridge.onMoveToFolderIndex = ^(NSInteger folderIndex) {
        [weakSelf handleMoveToFolderIndex:folderIndex];
    };
    bridge.onConfirmDelete = ^{
        [weakSelf performDeleteFeeds];
    };
    bridge.onDone = ^{
        [weakSelf done];
    };
    bridge.onCancel = ^{
        [weakSelf cancel];
    };

    self.bridge = bridge;

    UIViewController *hostingController = [bridge makeHostingController];
    self.hostingController = hostingController;

    [self addChildViewController:hostingController];
    hostingController.view.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:hostingController.view];
    [hostingController didMoveToParentViewController:self];

    [NSLayoutConstraint activateConstraints:@[
        [hostingController.view.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [hostingController.view.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [hostingController.view.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [hostingController.view.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];
}

#pragma mark - Network Requests

- (void)performGetInactiveFeeds {
    self.isBusy = YES;
    self.hasLoadedInactiveFeeds = NO;
    [self.bridge showErrorMessage:nil];
    [self.bridge updateLoading:YES saving:NO statusMessage:[NBLocalization text:@"Loading..."]];

    NSString *urlString = [NSString stringWithFormat:@"%@/reader/feeds?flat=true&update_counts=false&include_inactive=true", self.appDelegate.url];
    [self.appDelegate GET:urlString
               parameters:nil
                   target:self
                  success:@selector(finishLoadingInactiveFeeds:)
                  failure:@selector(finishedWithError:)];
}

- (void)finishLoadingInactiveFeeds:(NSDictionary *)results {
    self.isBusy = NO;
    if ([results isKindOfClass:[NSDictionary class]]) {
        NSDictionary *folders = results[@"flat_folders_with_inactive"];
        NSDictionary *inactive = results[@"inactive_feeds"];
        self.dictFolders = [folders isKindOfClass:[NSDictionary class]] ? folders : @{};
        self.inactiveFeeds = [inactive isKindOfClass:[NSDictionary class]] ? inactive : @{};
        self.hasLoadedInactiveFeeds = YES;
    }

    [self rebuildItems];

    NSMutableSet<NSString *> *mutedKeys = [NSMutableSet set];
    NSMutableSet<NSString *> *mutedIdentifiers = [NSMutableSet set];
    for (NSString *rowKey in self.allRowKeys) {
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        if (![item.info[@"active"] boolValue]) {
            [mutedKeys addObject:rowKey];
            if (item.identifierString.length) {
                [mutedIdentifiers addObject:item.identifierString];
            }
        }
    }

    self.selectedRowKeys = mutedKeys;
    self.initialMutedIdentifiers = [mutedIdentifiers copy];

    [self.bridge updateLoading:NO saving:NO statusMessage:@""];
    [self updateControls];
}

- (void)finishedWithError:(NSError *)error {
    NSLog(@"informError: %@", error);
    self.isBusy = NO;
    NSString *errorMessage = [error localizedDescription] ?: @"";

    [self.bridge updateLoading:NO saving:NO statusMessage:@""];
    [self.bridge showErrorMessage:errorMessage];

    if (self.operation == FeedChooserOperationMuteSites) {
        NSSet<NSString *> *preservedIdentifiers = [self selectedIdentifierSet];
        [self rebuildItems];
        [self selectRowsMatchingIdentifierSet:preservedIdentifiers];
    } else if (self.operation == FeedChooserOperationOrganizeSites) {
        NSSet<NSString *> *preservedPairs = [self selectedFolderFeedPairSet];
        [self rebuildItems];
        [self selectRowsMatchingFolderFeedPairSet:preservedPairs];
    } else {
        [self rebuildItems];
    }
    [self updateControls];
}

- (void)performMoveToFolder:(FeedChooserItem *)toFolder {
    if (!toFolder || !self.selectedRowKeys.count) {
        return;
    }

    self.isBusy = YES;
    [self.bridge showErrorMessage:nil];
    [self.bridge updateLoading:NO saving:YES statusMessage:[NBLocalization text:@"Moving..."]];

    NSMutableArray *feedsByFolder = [self selectedFeedsByFolderPayload];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/move_feeds_by_folder_to_folder", self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    params[@"feeds_by_folder"] = feedsByFolder.JSONRepresentation;
    params[@"to_folder"] = toFolder.identifier ?: @"";

    __weak typeof(self) weakSelf = self;
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) {
            return;
        }
        [strongSelf.bridge updateLoading:NO saving:YES statusMessage:[NBLocalization text:@"Reloading..."]];
        [strongSelf.appDelegate reloadFeedsView:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [weakSelf finishedWithError:error];
    }];
}

- (void)performDeleteFeeds {
    if (self.isBusy || !self.selectedRowKeys.count) {
        return;
    }

    self.isBusy = YES;
    [self.bridge showErrorMessage:nil];
    [self.bridge updateLoading:NO saving:YES statusMessage:[NBLocalization text:@"Deleting..."]];

    NSMutableArray *feedsByFolder = [self selectedFeedsByFolderPayload];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/delete_feeds_by_folder", self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    params[@"feeds_by_folder"] = feedsByFolder.JSONRepresentation;

    __weak typeof(self) weakSelf = self;
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) {
            return;
        }
        [strongSelf.bridge updateLoading:NO saving:YES statusMessage:[NBLocalization text:@"Reloading..."]];
        [strongSelf.appDelegate reloadFeedsView:YES];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [weakSelf finishedWithError:error];
    }];
}

- (void)performSaveActiveFeeds {
    if (!self.hasLoadedInactiveFeeds) {
        [self dismissViewControllerAnimated:YES completion:nil];
        return;
    }

    self.isBusy = YES;
    [self.bridge showErrorMessage:nil];
    [self.bridge updateLoading:NO saving:YES statusMessage:[NBLocalization text:@"Updating..."]];

    NSString *urlString = [NSString stringWithFormat:@"%@/reader/save_feed_chooser", self.appDelegate.url];
    NSSet<NSString *> *mutedIdentifiers = [self selectedIdentifierSet];
    NSMutableArray *feeds = [NSMutableArray array];
    NSMutableSet<NSString *> *addedIdentifiers = [NSMutableSet set];
    BOOL hasMutedRows = NO;

    // FeedChooserViewController.m always builds approved_feeds from all rows (ignoring any search filter).
    for (NSString *rowKey in self.allRowKeys) {
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        NSString *idStr = item.identifierString;
        if (!item.identifier || !idStr.length) {
            continue;
        }
        if ([mutedIdentifiers containsObject:idStr]) {
            hasMutedRows = YES;
        } else if (![addedIdentifiers containsObject:idStr]) {
            [addedIdentifiers addObject:idStr];
            [feeds addObject:item.identifier];
        }
    }

    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    if (hasMutedRows && feeds.count == 0) {
        params[@"mute_all"] = @"true";
    } else {
        params[@"approved_feeds"] = feeds;
    }

    __weak typeof(self) weakSelf = self;
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        __strong typeof(weakSelf) strongSelf = weakSelf;
        if (!strongSelf) {
            return;
        }
        strongSelf.isBusy = NO;
        [strongSelf.bridge updateLoading:NO saving:NO statusMessage:@""];
        [strongSelf.appDelegate reloadFeedsView:YES];
        [strongSelf dismissViewControllerAnimated:YES completion:nil];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [weakSelf finishedWithError:error];
    }];
}

- (NSMutableArray *)selectedFeedsByFolderPayload {
    NSMutableArray *feedsByFolder = [NSMutableArray arrayWithCapacity:self.selectedRowKeys.count];
    for (NSString *rowKey in self.allRowKeys) {
        if (![self.selectedRowKeys containsObject:rowKey]) {
            continue;
        }
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        id fromFolderIdentifier = self.rowSourceFolderByKey[rowKey] ?: @"";
        if (item.identifier) {
            [feedsByFolder addObject:@[item.identifier, fromFolderIdentifier]];
        }
    }
    return feedsByFolder;
}

#pragma mark - Notifications

- (void)finishedLoadingFeedsNotification:(NSNotification *)note {
    BOOL wasMute = (self.operation == FeedChooserOperationMuteSites);
    NSSet<NSString *> *preservedIdentifiers = wasMute ? [self selectedIdentifierSet] : nil;
    NSString *preservedDashboardId = (self.operation == FeedChooserOperationDashboardSites) ? [self currentDashboardIdentifier] : nil;

    if (!wasMute) {
        [self updateDictFolders];
    }

    if (self.operation == FeedChooserOperationOrganizeSites) {
        [self.selectedRowKeys removeAllObjects];
    }

    [self rebuildItems];

    if (wasMute) {
        [self selectRowsMatchingIdentifierSet:preservedIdentifiers];
    } else if (self.operation == FeedChooserOperationWidgetSites) {
        [self updateSelectedWidgets];
    } else if (self.operation == FeedChooserOperationDashboardSites && preservedDashboardId.length) {
        [self restoreDashboardIdentifier:preservedDashboardId scrollToSelection:NO];
    }

    self.isBusy = NO;
    [self.bridge updateLoading:NO saving:NO statusMessage:@""];
    [self updateControls];
}

#pragma mark - Data Building & Sorting

- (void)updateDictFolders {
    NSMutableDictionary *folders = [self.appDelegate.dictFolders mutableCopy] ?: [NSMutableDictionary dictionary];
    if (folders[@"everything"]) {
        id everything = folders[@"everything"];
        [folders removeObjectForKey:@"everything"];
        folders[@" "] = everything;
    }
    self.dictFolders = folders;
}

- (void)rebuildItems {
    NewsBlurAppDelegate *delegate = self.appDelegate;
    BOOL isDashboard = (self.operation == FeedChooserOperationDashboardSites);
    FeedChooserItem *section = nil;

    NSMutableArray<FeedChooserItem *> *sections = [NSMutableArray array];
    NSMutableArray<FeedChooserItem *> *folders = [NSMutableArray array];

    NSMutableDictionary<NSValue *, id> *sourceFolderByItemPtr = [NSMutableDictionary dictionary];
    NSMutableDictionary<NSValue *, NSString *> *faviconKeyByItemPtr = [NSMutableDictionary dictionary];
    NSMutableDictionary<NSValue *, NSString *> *rawFolderTitleByItemPtr = [NSMutableDictionary dictionary];
    NSMutableSet<NSValue *> *folderRowPtrs = [NSMutableSet set];

    if (self.flat) {
        if (isDashboard) {
            [sections addObject:[FeedChooserItem makeFolderWithIdentifier:@"dash:folders" title:[NBLocalization text:@"Folders"]]];
            [sections addObject:[FeedChooserItem makeFolderWithIdentifier:@"dash:feeds" title:[NBLocalization text:@"Sites"]]];
            [sections addObject:[FeedChooserItem makeFolderWithIdentifier:@"dash:river_blurblogs" title:[NBLocalization text:@"All Shared Stories"]]];
            [sections addObject:[FeedChooserItem makeFolderWithIdentifier:@"dash:saved_searches" title:[NBLocalization text:@"Saved Searches"]]];
            [sections addObject:[FeedChooserItem makeFolderWithIdentifier:@"dash:saved_stories" title:[NBLocalization text:@"Saved Stories"]]];
        } else {
            section = [FeedChooserItem makeFolderWithIdentifier:@"" title:@""];
            [sections addObject:section];
        }
    }

    NSMutableDictionary<NSString *, FeedChooserItem *> *flatSectionsDict = [NSMutableDictionary dictionary];
    if (isDashboard && self.flat) {
        for (FeedChooserItem *item in sections) {
            flatSectionsDict[item.identifierString] = item;
        }
    }
    NSMutableDictionary *allFoldersDict = [self.dictFolders mutableCopy] ?: [NSMutableDictionary dictionary];
    NSArray<NSString *> *specialFolders = @[
        @"river_blurblogs",
        @"trending:well_read",
        @"trending:long_reads",
        @"trending:good_reads",
        @"trending:timeless_reads",
        @"saved_searches",
        @"saved_stories",
    ];
    [allFoldersDict removeObjectsForKeys:specialFolders];

    NSMutableArray<NSString *> *folderArray = [[allFoldersDict.allKeys sortedArrayUsingSelector:@selector(caseInsensitiveCompare:)] mutableCopy];
    if (isDashboard) {
        [folderArray addObjectsFromArray:specialFolders];
    }

    for (NSString *folderName in folderArray) {
        NSString *identifier = [self identifierForFolderName:folderName];
        NSString *title = [self titleForFolderName:folderName];
        FeedChooserItem *folder = [FeedChooserItem makeFolderWithIdentifier:identifier title:title];
        [folders addObject:folder];

        if (!self.flat) {
            section = folder;
        } else if (isDashboard) {
            section = flatSectionsDict[@"dash:folders"];
            [section addItem:folder];
            NSValue *folderPtr = [NSValue valueWithNonretainedObject:folder];
            [folderRowPtrs addObject:folderPtr];
            rawFolderTitleByItemPtr[folderPtr] = folderName ?: @"";
            sourceFolderByItemPtr[folderPtr] = section.identifier ?: @"";
        }

        id folderContents = self.dictFolders[folderName];
        if ([folderContents isKindOfClass:[NSArray class]]) {
            for (id feedId in folderContents) {
                NSString *rawFeedIdStr = [NSString stringWithFormat:@"%@", feedId];
                NSString *searchQuery = [delegate searchQueryForFeedId:rawFeedIdStr];
                NSString *feedIdStr = [delegate feedIdWithoutSearchQuery:rawFeedIdStr];
                NSDictionary *info = delegate.dictFeeds[feedIdStr];

                if (!info) {
                    info = self.inactiveFeeds[feedIdStr];
                }

                BOOL isSocialFeed = [delegate isSocialFeed:feedIdStr];
                BOOL isSavedFeed = [delegate isSavedFeed:feedIdStr];
                BOOL wantFeed = (!isSocialFeed && !isSavedFeed) || isDashboard;

                if (wantFeed && isSocialFeed) {
                    info = delegate.dictSocialFeeds[feedIdStr];
                }

                if (wantFeed && isSavedFeed) {
                    info = delegate.dictSavedStoryTags[feedIdStr];
                }

                if (wantFeed && !info && searchQuery.length) {
                    NSString *fallbackTitle = [delegate folderTitle:feedIdStr] ?: feedIdStr;
                    info = @{@"id": feedIdStr, @"feed_title": fallbackTitle};
                }

                if (!info) {
                    wantFeed = NO;
                }

                if (wantFeed && self.operation == FeedChooserOperationWidgetSites && ![info[@"active"] boolValue]) {
                    wantFeed = NO;
                }

                if (wantFeed) {
                    FeedChooserItem *targetSection = section;
                    if (self.flat && isDashboard) {
                        if (searchQuery.length) {
                            targetSection = flatSectionsDict[@"dash:saved_searches"];
                        } else if (isSocialFeed) {
                            targetSection = flatSectionsDict[@"dash:river_blurblogs"];
                        } else if (isSavedFeed) {
                            targetSection = flatSectionsDict[@"dash:saved_stories"];
                        } else {
                            targetSection = flatSectionsDict[@"dash:feeds"];
                        }
                    }

                    FeedChooserItem *createdItem = [FeedChooserItem makeItemWithInfo:info search:searchQuery];
                    [targetSection addItem:createdItem];

                    NSValue *itemPtr = [NSValue valueWithNonretainedObject:createdItem];
                    // Preserve each row's true folder identifier so Organize Sites Move/Delete also works in Flat mode.
                    sourceFolderByItemPtr[itemPtr] = folder.identifier ?: @"";
                    faviconKeyByItemPtr[itemPtr] = feedIdStr ?: @"";
                }
            }
        }

        if (!self.flat && section.contents.count) {
            [sections addObject:section];
        }
    }

    self.sections = sections;
    self.folders = folders;

    [self sortSectionContents];
    [self publishSectionsSnapshotWithSourceFolders:sourceFolderByItemPtr
                                       faviconKeys:faviconKeyByItemPtr
                                   rawFolderTitles:rawFolderTitleByItemPtr
                                     folderRowPtrs:folderRowPtrs];
    [self updateControls];
}

- (void)sortSectionContents {
    NSString *key = [FeedChooserItem keyForSort:self.sort];
    NSArray<NSSortDescriptor *> *descriptors;
    if (self.sort == FeedChooserSortName) {
        descriptors = @[
            [NSSortDescriptor sortDescriptorWithKey:key ascending:self.ascending selector:@selector(caseInsensitiveCompare:)],
            [NSSortDescriptor sortDescriptorWithKey:@"info.feed_title" ascending:self.ascending selector:@selector(caseInsensitiveCompare:)],
        ];
    } else {
        descriptors = @[
            [NSSortDescriptor sortDescriptorWithKey:key ascending:self.ascending],
            [NSSortDescriptor sortDescriptorWithKey:@"info.feed_title" ascending:self.ascending selector:@selector(caseInsensitiveCompare:)],
        ];
    }

    for (FeedChooserItem *folder in self.sections) {
        if (folder.contents.count > 1) {
            [folder.contents sortUsingDescriptors:descriptors];
        }
    }
}

- (void)publishSectionsSnapshotWithSourceFolders:(NSDictionary<NSValue *, id> *)sourceFolderByItemPtr
                                     faviconKeys:(NSDictionary<NSValue *, NSString *> *)faviconKeyByItemPtr
                                 rawFolderTitles:(NSDictionary<NSValue *, NSString *> *)rawFolderTitleByItemPtr
                                   folderRowPtrs:(NSSet<NSValue *> *)folderRowPtrs {
    NewsBlurAppDelegate *delegate = self.appDelegate;
    BOOL isDashboard = (self.operation == FeedChooserOperationDashboardSites);
    BOOL isMute = (self.operation == FeedChooserOperationMuteSites);

    NSMutableArray<FeedChooserSectionData *> *sectionSnapshots = [NSMutableArray arrayWithCapacity:self.sections.count];
    NSMutableArray<NSString *> *sectionKeys = [NSMutableArray arrayWithCapacity:self.sections.count];
    NSMutableArray<NSString *> *allRowKeys = [NSMutableArray array];
    NSMutableDictionary<NSString *, FeedChooserItem *> *rowItemByKey = [NSMutableDictionary dictionary];
    NSMutableDictionary<NSString *, id> *rowSourceFolderByKey = [NSMutableDictionary dictionary];
    NSMutableDictionary<NSString *, NSNumber *> *rowSectionIndexByKey = [NSMutableDictionary dictionary];
    NSMutableDictionary<NSString *, NSMutableArray<NSString *> *> *rowKeysByIdentifier = [NSMutableDictionary dictionary];
    NSMutableArray<NSArray<NSString *> *> *rowKeysBySection = [NSMutableArray arrayWithCapacity:self.sections.count];
    NSMutableSet<NSString *> *uniqueFeedIdentifiers = [NSMutableSet set];

    for (NSUInteger sectionIdx = 0; sectionIdx < self.sections.count; sectionIdx++) {
        FeedChooserItem *folder = self.sections[sectionIdx];
        NSString *sectionId = folder.identifierString ?: @"";
        NSString *sectionKey = [NSString stringWithFormat:@"%lu:%@", (unsigned long)sectionIdx, sectionId];
        [sectionKeys addObject:sectionKey];

        NSString *rawTitle = folder.title ?: @"";
        BOOL isTopLevel = (!self.flat && !rawTitle.length) || [sectionId isEqualToString:@"river:everything"];
        NSString *displayTitle = rawTitle;
        if (!self.flat && !rawTitle.length) {
            displayTitle = [NBLocalization text:@"Top Level"];
        }

        NSMutableArray<FeedChooserRowData *> *rowSnapshots = [NSMutableArray arrayWithCapacity:folder.contents.count];
        NSMutableArray<NSString *> *sectionRowKeys = [NSMutableArray arrayWithCapacity:folder.contents.count];
        NSMutableDictionary<NSString *, NSNumber *> *occurrenceByIdentifier = [NSMutableDictionary dictionary];

        for (FeedChooserItem *item in folder.contents) {
            NSValue *itemPtr = [NSValue valueWithNonretainedObject:item];
            NSString *identifierStr = item.identifierString ?: @"";
            NSUInteger occurrence = occurrenceByIdentifier[identifierStr].unsignedIntegerValue;
            occurrenceByIdentifier[identifierStr] = @(occurrence + 1);

            NSString *rowKey = [NSString stringWithFormat:@"%@\x1F%@\x1F%lu", sectionKey, identifierStr, (unsigned long)occurrence];
            id sourceFolder = sourceFolderByItemPtr[itemPtr] ?: (folder.identifier ?: @"");
            NSString *sourceFolderStr = [NSString stringWithFormat:@"%@", sourceFolder];
            NSString *faviconKey = faviconKeyByItemPtr[itemPtr] ?: identifierStr;
            BOOL isFolderRow = [folderRowPtrs containsObject:itemPtr];
            NSString *rawFolderTitle = rawFolderTitleByItemPtr[itemPtr] ?: (item.title ?: @"");
            BOOL isSocial = !isFolderRow && [delegate isSocialFeed:faviconKey];
            BOOL isSaved = !isFolderRow && [delegate isSavedFeed:faviconKey];
            BOOL isSearch = item.search.length > 0;

            NSString *title = item.title ?: @"";
            if (isFolderRow && !title.length) {
                title = [NBLocalization text:@"Top Level"];
            }
            NSString *detail = [item detailForSort:self.sort] ?: @"";
            BOOL isFaded = detail.length > 2 ? [[detail substringToIndex:2] isEqualToString:@"0 "] : NO;

            FeedChooserRowData *rowData = [[FeedChooserRowData alloc]
                initWithRowKey:rowKey
                    identifier:identifierStr
                    faviconKey:faviconKey
              folderIdentifier:sourceFolderStr
                         title:title
                        detail:detail
                       isFaded:isFaded
                      isSocial:isSocial
                       isSaved:isSaved
                      isSearch:isSearch
                   isFolderRow:isFolderRow
                rawFolderTitle:rawFolderTitle];

            [rowSnapshots addObject:rowData];
            [sectionRowKeys addObject:rowKey];
            [allRowKeys addObject:rowKey];
            rowItemByKey[rowKey] = item;
            rowSourceFolderByKey[rowKey] = sourceFolder;
            rowSectionIndexByKey[rowKey] = @(sectionIdx);

            if (identifierStr.length) {
                NSMutableArray<NSString *> *keysForId = rowKeysByIdentifier[identifierStr];
                if (!keysForId) {
                    keysForId = [NSMutableArray array];
                    rowKeysByIdentifier[identifierStr] = keysForId;
                }
                [keysForId addObject:rowKey];
                [uniqueFeedIdentifiers addObject:identifierStr];
            }
        }

        [rowKeysBySection addObject:sectionRowKeys];

        FeedChooserSectionData *sectionData = [[FeedChooserSectionData alloc]
            initWithSectionIndex:(NSInteger)sectionIdx
                      sectionKey:sectionKey
                      identifier:sectionId
                        rawTitle:rawTitle
                    displayTitle:displayTitle
                      isTopLevel:isTopLevel
              isSelectableHeader:(isDashboard && !self.flat)
                    isFlatHeader:(isDashboard && self.flat)
                            rows:rowSnapshots];
        [sectionSnapshots addObject:sectionData];
    }

    NSMutableArray<FeedChooserFolderOption *> *moveFolders = [NSMutableArray array];
    if (self.operation == FeedChooserOperationOrganizeSites) {
        for (NSUInteger idx = 0; idx < self.folders.count; idx++) {
            FeedChooserItem *folder = self.folders[idx];
            NSString *rawTitle = folder.title ?: @"";
            NSString *displayTitle = rawTitle;
            NSInteger depth = 0;
            BOOL isTopLevel = NO;
            if (!rawTitle.length) {
                displayTitle = [NBLocalization text:@"Top Level"];
                isTopLevel = YES;
            } else {
                NSArray<NSString *> *components = [rawTitle componentsSeparatedByString:@" ▸ "];
                displayTitle = components.lastObject ?: rawTitle;
                depth = (NSInteger)components.count;
            }
            FeedChooserFolderOption *option = [[FeedChooserFolderOption alloc]
                initWithFolderIndex:(NSInteger)idx
                         identifier:folder.identifierString ?: @""
                           rawTitle:rawTitle
                       displayTitle:displayTitle
                              depth:depth
                         isTopLevel:isTopLevel];
            [moveFolders addObject:option];
        }
    }

    self.sectionKeys = sectionKeys;
    self.allRowKeys = allRowKeys;
    self.rowItemByKey = rowItemByKey;
    self.rowSourceFolderByKey = rowSourceFolderByKey;
    self.rowSectionIndexByKey = rowSectionIndexByKey;
    self.rowKeysByIdentifier = rowKeysByIdentifier;
    self.rowKeysBySection = rowKeysBySection;

    NSInteger totalCount = isMute ? (NSInteger)uniqueFeedIdentifiers.count : (NSInteger)allRowKeys.count;
    [self.bridge updateSections:sectionSnapshots
                    moveFolders:moveFolders
                           sort:(NSInteger)self.sort
                      ascending:self.ascending
                           flat:self.flat
                     hasNoSites:delegate.hasNoSites
                 totalItemCount:totalCount];
}

- (NSString *)identifierForFolderName:(NSString *)folderName {
    NSString *identifier = [self.appDelegate extractFolderName:folderName];

    if (self.operation == FeedChooserOperationDashboardSites) {
        if ([folderName isEqualToString:@" "]) {
            identifier = @"river:everything";
        } else if ([folderName isEqualToString:@"river_blurblogs"]) {
            identifier = @"river:blurblogs";
        } else if ([folderName isEqualToString:@"river_global"]) {
            identifier = @"river:global";
        } else if ([folderName hasPrefix:@"trending:"]) {
            // Already correct.
        } else if ([folderName isEqualToString:@"saved_searches"] || [folderName isEqualToString:@"saved_stories"]) {
            // Already correct.
        } else {
            identifier = [NSString stringWithFormat:@"river:%@", folderName];
        }
    }

    return identifier;
}

- (NSString *)titleForFolderName:(NSString *)folderName {
    if (self.operation == FeedChooserOperationDashboardSites) {
        return [self.appDelegate folderTitle:folderName];
    }
    return folderName;
}

#pragma mark - Selection Helpers

- (NSSet<NSString *> *)selectedIdentifierSet {
    NSMutableSet<NSString *> *identifiers = [NSMutableSet set];
    for (NSString *rowKey in self.selectedRowKeys) {
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        if (item.identifierString.length) {
            [identifiers addObject:item.identifierString];
        }
    }
    return identifiers;
}

- (NSSet<NSString *> *)selectedFolderFeedPairSet {
    NSMutableSet<NSString *> *pairs = [NSMutableSet set];
    for (NSString *rowKey in self.selectedRowKeys) {
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        id sourceFolder = self.rowSourceFolderByKey[rowKey] ?: @"";
        if (item.identifierString.length) {
            [pairs addObject:[NSString stringWithFormat:@"%@\x1F%@", sourceFolder, item.identifierString]];
        }
    }
    return pairs;
}

- (void)selectRowsMatchingIdentifierSet:(NSSet<NSString *> *)identifiers {
    [self.selectedRowKeys removeAllObjects];
    if (!identifiers.count) {
        return;
    }
    for (NSString *idStr in identifiers) {
        NSArray<NSString *> *matchingKeys = self.rowKeysByIdentifier[idStr];
        if (matchingKeys.count) {
            [self.selectedRowKeys addObjectsFromArray:matchingKeys];
        }
    }
}

- (void)selectRowsMatchingFolderFeedPairSet:(NSSet<NSString *> *)pairs {
    [self.selectedRowKeys removeAllObjects];
    if (!pairs.count) {
        return;
    }
    for (NSString *rowKey in self.allRowKeys) {
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        id sourceFolder = self.rowSourceFolderByKey[rowKey] ?: @"";
        NSString *pair = [NSString stringWithFormat:@"%@\x1F%@", sourceFolder, item.identifierString ?: @""];
        if ([pairs containsObject:pair]) {
            [self.selectedRowKeys addObject:rowKey];
        }
    }
}

- (void)setMuted:(BOOL)muted forIdentifier:(NSString *)identifierString fallbackRowKey:(NSString *)rowKey {
    NSArray<NSString *> *matchingKeys = identifierString.length ? self.rowKeysByIdentifier[identifierString] : nil;
    if (matchingKeys.count) {
        if (muted) {
            [self.selectedRowKeys addObjectsFromArray:matchingKeys];
        } else {
            for (NSString *key in matchingKeys) {
                [self.selectedRowKeys removeObject:key];
            }
        }
    } else if (rowKey.length) {
        if (muted) {
            [self.selectedRowKeys addObject:rowKey];
        } else {
            [self.selectedRowKeys removeObject:rowKey];
        }
    }
}

- (void)deselectRowsOutsideSection:(NSInteger)sectionIndex {
    NSMutableSet<NSString *> *keptKeys = [NSMutableSet set];
    for (NSString *rowKey in self.selectedRowKeys) {
        NSNumber *rowSection = self.rowSectionIndexByKey[rowKey];
        if (rowSection && rowSection.integerValue == sectionIndex) {
            [keptKeys addObject:rowKey];
        }
    }
    self.selectedRowKeys = keptKeys;
}

- (NSString *)currentDashboardIdentifier {
    if (self.selectedSection >= 0 && self.selectedSection < (NSInteger)self.sections.count) {
        return self.sections[self.selectedSection].identifierString;
    }
    NSString *firstKey = self.selectedRowKeys.anyObject;
    return firstKey ? self.rowItemByKey[firstKey].identifierString : nil;
}

- (void)applyInitialDashboardSelection {
    if (!self.dashboardRiverId.length) {
        return;
    }

    NSString *identifier = self.dashboardRiverId;
    if ([identifier hasPrefix:@"feed:"]) {
        identifier = [NSString stringWithFormat:@"%ld", (long)[identifier substringFromIndex:@"feed:".length].integerValue];
    } else if ([identifier hasPrefix:@"starred:"]) {
        identifier = [identifier stringByReplacingOccurrencesOfString:@"starred:" withString:@"saved:"];
    }

    if (![self restoreDashboardIdentifier:identifier scrollToSelection:YES] &&
        ![identifier isEqualToString:self.dashboardRiverId]) {
        [self restoreDashboardIdentifier:self.dashboardRiverId scrollToSelection:YES];
    }

    [self updateControls];
}

- (BOOL)restoreDashboardIdentifier:(NSString *)identifier scrollToSelection:(BOOL)scrollToSelection {
    self.selectedSection = -1;
    [self.selectedRowKeys removeAllObjects];

    if (!identifier.length) {
        return NO;
    }

    NSArray<NSString *> *matchingRowKeys = self.rowKeysByIdentifier[identifier];
    if (matchingRowKeys.count) {
        NSString *targetKey = matchingRowKeys.firstObject;
        [self.selectedRowKeys addObject:targetKey];
        if (scrollToSelection) {
            [self.bridge requestScrollToId:targetKey];
        }
        return YES;
    }

    if (!self.flat) {
        for (NSUInteger idx = 0; idx < self.sections.count; idx++) {
            FeedChooserItem *section = self.sections[idx];
            if ([section.identifierString isEqualToString:identifier]) {
                self.selectedSection = (NSInteger)idx;
                if (scrollToSelection && idx < self.sectionKeys.count) {
                    [self.bridge requestScrollToId:self.sectionKeys[idx]];
                }
                return YES;
            }
        }
    }

    return NO;
}

#pragma mark - Title & Controls State

- (NSString *)formattedTitleForCount:(NSUInteger)count {
    if (self.operation == FeedChooserOperationMuteSites) {
        if (count == 0) {
            return [NBLocalization text:@"Mute Sites"];
        } else if (count == 1) {
            return [NBLocalization text:@"Mute 1 Site"];
        } else {
            return [NBLocalization plural:@"Mute %@ Sites" groupedCount:(NSInteger)count];
        }
    } else if (self.operation == FeedChooserOperationOrganizeSites) {
        return [NBLocalization text:@"Organize Sites"];
    } else if (self.operation == FeedChooserOperationDashboardSites) {
        return [NBLocalization text:@"Choose Story List"];
    } else {
        if (count == 0) {
            return [NBLocalization text:@"No Widget Sites"];
        } else if (count == 1) {
            return [NBLocalization text:@"1 Widget Site"];
        } else {
            return [NBLocalization plural:@"%@ Widget Sites" groupedCount:(NSInteger)count];
        }
    }
}

- (void)updateControls {
    NSUInteger selectedCount = self.selectedRowKeys.count;
    NSUInteger activeCount = 0;
    NSUInteger mutedCount = 0;
    BOOL hasChanges = NO;
    NSString *dashboardLabel = nil;

    if (self.operation == FeedChooserOperationMuteSites) {
        NSSet<NSString *> *mutedIdentifiers = [self selectedIdentifierSet];
        NSUInteger totalUnique = self.rowKeysByIdentifier.count;
        mutedCount = mutedIdentifiers.count;
        activeCount = totalUnique >= mutedCount ? (totalUnique - mutedCount) : 0;
        selectedCount = mutedCount;
        hasChanges = [self didChangeActiveFeeds];
    } else if (self.operation == FeedChooserOperationDashboardSites) {
        if (self.selectedSection >= 0 && self.selectedSection < (NSInteger)self.sections.count) {
            FeedChooserItem *section = self.sections[self.selectedSection];
            dashboardLabel = section.title.length ? section.title : [NBLocalization text:@"Top Level"];
        } else {
            NSString *firstKey = self.selectedRowKeys.anyObject;
            FeedChooserItem *item = firstKey ? self.rowItemByKey[firstKey] : nil;
            if (item) {
                dashboardLabel = item.title.length ? item.title : [NBLocalization text:@"Top Level"];
            }
        }
    }

    BOOL canFinish = YES;
    if (self.operation == FeedChooserOperationDashboardSites) {
        canFinish = (self.selectedSection >= 0 || self.selectedRowKeys.count > 0);
    }

    NSString *title = [self formattedTitleForCount:selectedCount];
    self.navigationItem.title = title;

    [self.bridge updateSelectionWithRowKeys:self.selectedRowKeys.allObjects
                       selectedSectionIndex:self.selectedSection
                                      title:title
                              selectedCount:(NSInteger)selectedCount
                                activeCount:(NSInteger)activeCount
                                 mutedCount:(NSInteger)mutedCount
                          hasUnsavedChanges:hasChanges
                                  canFinish:canFinish
                     selectedDashboardLabel:dashboardLabel];
}

- (BOOL)didChangeActiveFeeds {
    if (!self.hasLoadedInactiveFeeds) {
        return NO;
    }

    NSSet<NSString *> *currentMuted = [self selectedIdentifierSet];
    NSSet<NSString *> *initialMuted = self.initialMutedIdentifiers ?: [NSSet set];
    return ![currentMuted isEqualToSet:initialMuted];
}

#pragma mark - Widget Defaults

- (NSArray *)widgetFeeds {
    NSArray *feeds = [self.groupDefaults objectForKey:kWidgetFeedsArrayKey];

    if (feeds == nil) {
        NSMutableArray *initialFeeds = [NSMutableArray arrayWithCapacity:self.allRowKeys.count];
        for (NSString *rowKey in self.allRowKeys) {
            FeedChooserItem *item = self.rowItemByKey[rowKey];
            if (item) {
                [initialFeeds addObject:[self widgetFeedForItem:item]];
            }
        }
        [self.groupDefaults setObject:initialFeeds forKey:kWidgetFeedsArrayKey];
        return initialFeeds;
    }

    return feeds;
}

- (NSDictionary *)widgetFeedForItem:(FeedChooserItem *)item {
    NSMutableDictionary *dict = [NSMutableDictionary dictionary];
    dict[@"id"] = item.identifierString ?: @"";
    dict[@"feed_title"] = item.title ?: @"";

    if (item.info[@"favicon_fade"] && item.info[@"favicon_fade"] != [NSNull null]) {
        dict[@"favicon_fade"] = item.info[@"favicon_fade"];
    }

    if (item.info[@"favicon_color"] && item.info[@"favicon_color"] != [NSNull null]) {
        dict[@"favicon_color"] = item.info[@"favicon_color"];
    }

    return dict;
}

- (void)syncWidgetFeedsForCurrentSelection {
    if (self.operation != FeedChooserOperationWidgetSites) {
        return;
    }

    NSMutableArray *feeds = [NSMutableArray arrayWithCapacity:self.selectedRowKeys.count];
    NSMutableSet<NSString *> *addedIds = [NSMutableSet set];
    for (NSString *rowKey in self.allRowKeys) {
        if (![self.selectedRowKeys containsObject:rowKey]) {
            continue;
        }
        FeedChooserItem *item = self.rowItemByKey[rowKey];
        NSString *idStr = item.identifierString;
        if (idStr.length && ![addedIds containsObject:idStr]) {
            [addedIds addObject:idStr];
            [feeds addObject:[self widgetFeedForItem:item]];
        }
    }
    [self.groupDefaults setObject:feeds forKey:kWidgetFeedsArrayKey];
}

- (void)updateSelectedWidgets {
    NSMutableSet<NSString *> *widgetIds = [NSMutableSet set];
    for (id obj in self.widgetFeeds) {
        if ([obj isKindOfClass:[NSDictionary class]]) {
            NSString *feedId = obj[@"id"];
            if (feedId.length) {
                [widgetIds addObject:feedId];
            }
        }
    }

    [self selectRowsMatchingIdentifierSet:widgetIds];
    [self updateControls];
}

#pragma mark - UserDefaults Persistence

- (NSString *)operationKey {
    switch (self.operation) {
        case FeedChooserOperationMuteSites:
            return @"mute";
        case FeedChooserOperationOrganizeSites:
            return @"organize";
        case FeedChooserOperationWidgetSites:
            return @"widget";
        case FeedChooserOperationDashboardSites:
            return @"dashboard";
    }
}

- (NSString *)keyForProperty:(NSString *)property {
    return [NSString stringWithFormat:@"chooser:%@:%@", self.operationKey, property];
}

- (FeedChooserSort)sort {
    return [[NSUserDefaults standardUserDefaults] integerForKey:[self keyForProperty:@"sort"]];
}

- (void)setSort:(FeedChooserSort)newSort {
    [[NSUserDefaults standardUserDefaults] setInteger:newSort forKey:[self keyForProperty:@"sort"]];
}

- (BOOL)ascending {
    return [[NSUserDefaults standardUserDefaults] boolForKey:[self keyForProperty:@"ascending"]];
}

- (void)setAscending:(BOOL)newAscending {
    [[NSUserDefaults standardUserDefaults] setBool:newAscending forKey:[self keyForProperty:@"ascending"]];
}

- (BOOL)flat {
    return [[NSUserDefaults standardUserDefaults] boolForKey:[self keyForProperty:@"flat"]];
}

- (void)setFlat:(BOOL)newFlat {
    [[NSUserDefaults standardUserDefaults] setBool:newFlat forKey:[self keyForProperty:@"flat"]];
}

#pragma mark - Interaction Handlers

- (void)handleToggleRowKey:(NSString *)rowKey {
    if (self.isBusy || !rowKey.length) {
        return;
    }

    FeedChooserItem *item = self.rowItemByKey[rowKey];
    if (!item) {
        return;
    }

    if (self.operation == FeedChooserOperationMuteSites) {
        BOOL shouldMute = ![self.selectedRowKeys containsObject:rowKey];
        [self setMuted:shouldMute forIdentifier:item.identifierString fallbackRowKey:rowKey];
    } else if (self.operation == FeedChooserOperationOrganizeSites) {
        if ([self.selectedRowKeys containsObject:rowKey]) {
            [self.selectedRowKeys removeObject:rowKey];
        } else {
            [self.selectedRowKeys addObject:rowKey];
        }
    } else if (self.operation == FeedChooserOperationWidgetSites) {
        BOOL shouldSelect = ![self.selectedRowKeys containsObject:rowKey];
        NSNumber *sectionNum = self.rowSectionIndexByKey[rowKey];
        if (shouldSelect && sectionNum) {
            NSInteger sectionIndex = sectionNum.integerValue;
            [self deselectRowsOutsideSection:sectionIndex];
            [self.selectedRowKeys addObject:rowKey];
            if (sectionIndex >= 0 && sectionIndex < (NSInteger)self.sections.count) {
                FeedChooserItem *folderItem = self.sections[sectionIndex];
                [self.groupDefaults setObject:folderItem.identifierString ?: @"" forKey:kWidgetShowFolderKey];
            }
        } else {
            [self.selectedRowKeys removeObject:rowKey];
        }
        [self syncWidgetFeedsForCurrentSelection];
    } else if (self.operation == FeedChooserOperationDashboardSites) {
        self.selectedSection = -1;
        [self.selectedRowKeys removeAllObjects];
        [self.selectedRowKeys addObject:rowKey];
    }

    [self updateControls];
}

- (void)handleToggleSection:(NSInteger)sectionIndex visibleRowKeys:(NSArray<NSString *> *)visibleRowKeys {
    if (self.isBusy || sectionIndex < 0 || sectionIndex >= (NSInteger)self.sections.count) {
        return;
    }

    if (self.operation == FeedChooserOperationDashboardSites) {
        if (self.flat) {
            return;
        }
        [self.selectedRowKeys removeAllObjects];
        self.selectedSection = sectionIndex;
        [self updateControls];
        return;
    }

    NSArray<NSString *> *targetKeys = visibleRowKeys.count ? visibleRowKeys : self.rowKeysBySection[sectionIndex];
    BOOL hasSelection = NO;
    for (NSString *key in targetKeys) {
        if ([self.selectedRowKeys containsObject:key]) {
            hasSelection = YES;
            break;
        }
    }
    BOOL select = !hasSelection;

    if (select && self.operation == FeedChooserOperationWidgetSites) {
        [self deselectRowsOutsideSection:sectionIndex];
    }

    for (NSString *key in targetKeys) {
        if (self.operation == FeedChooserOperationMuteSites) {
            FeedChooserItem *item = self.rowItemByKey[key];
            [self setMuted:select forIdentifier:item.identifierString fallbackRowKey:key];
        } else if (select) {
            [self.selectedRowKeys addObject:key];
        } else {
            [self.selectedRowKeys removeObject:key];
        }
    }

    if (self.operation == FeedChooserOperationWidgetSites) {
        [self syncWidgetFeedsForCurrentSelection];
        FeedChooserItem *folderItem = self.sections[sectionIndex];
        [self.groupDefaults setObject:folderItem.identifierString ?: @"" forKey:kWidgetShowFolderKey];
    }

    [self updateControls];
}

- (void)handleSelectAll:(BOOL)selectAll {
    if (self.isBusy || self.operation == FeedChooserOperationDashboardSites) {
        return;
    }

    if (selectAll) {
        self.selectedRowKeys = [NSMutableSet setWithArray:self.allRowKeys];
    } else {
        [self.selectedRowKeys removeAllObjects];
    }

    if (self.operation == FeedChooserOperationWidgetSites) {
        [self syncWidgetFeedsForCurrentSelection];
        [self.groupDefaults setObject:@"everything" forKey:kWidgetShowFolderKey];
    }

    [self updateControls];
}

- (void)rebuildPreservingSelectionWithBlock:(void (^)(void))mutationBlock {
    if (self.operation == FeedChooserOperationDashboardSites) {
        NSString *preservedDashboardId = [self currentDashboardIdentifier];
        if (mutationBlock) {
            mutationBlock();
        }
        [self rebuildItems];
        if (preservedDashboardId.length) {
            [self restoreDashboardIdentifier:preservedDashboardId scrollToSelection:NO];
        }
    } else if (self.operation == FeedChooserOperationOrganizeSites) {
        NSSet<NSString *> *preservedPairs = [self selectedFolderFeedPairSet];
        if (mutationBlock) {
            mutationBlock();
        }
        [self rebuildItems];
        [self selectRowsMatchingFolderFeedPairSet:preservedPairs];
    } else {
        NSSet<NSString *> *preservedIdentifiers = [self selectedIdentifierSet];
        if (mutationBlock) {
            mutationBlock();
        }
        [self rebuildItems];
        [self selectRowsMatchingIdentifierSet:preservedIdentifiers];
    }

    [self updateControls];
}

- (void)sort:(FeedChooserSort)sort {
    if (self.isBusy || self.sort == sort) {
        return;
    }
    [self rebuildPreservingSelectionWithBlock:^{
        self.sort = sort;
    }];
}

- (void)handleSetAscending:(BOOL)ascending {
    if (self.isBusy || self.ascending == ascending) {
        return;
    }
    [self rebuildPreservingSelectionWithBlock:^{
        self.ascending = ascending;
    }];
}

- (void)handleSetFlat:(BOOL)flat {
    if (self.isBusy || self.flat == flat) {
        return;
    }
    [self rebuildPreservingSelectionWithBlock:^{
        self.flat = flat;
    }];
}

- (void)handleMoveToFolderIndex:(NSInteger)folderIndex {
    if (self.isBusy || folderIndex < 0 || folderIndex >= (NSInteger)self.folders.count) {
        return;
    }
    FeedChooserItem *toFolder = self.folders[folderIndex];
    [self performMoveToFolder:toFolder];
}

- (NSString *)normalizedDashboardRiverId:(NSString *)riverId {
    if (!riverId.length) {
        return riverId;
    }

    // FeedChooserViewController.m: split any saved-search query before normalizing the base river ID
    // so saved-highlights?query serializes to search:starred-highlights:query (matching web).
    NSString *baseId = riverId;
    NSString *searchQuery = nil;
    NSRange queryRange = [riverId rangeOfString:@"?"];
    if (queryRange.location != NSNotFound) {
        baseId = [riverId substringToIndex:queryRange.location];
        searchQuery = [riverId substringFromIndex:queryRange.location + 1];
    }

    if ([baseId isEqualToString:@"saved-highlights"]) {
        baseId = @"starred-highlights";
    } else if ([baseId hasPrefix:@"saved:"]) {
        baseId = [@"starred:" stringByAppendingString:[baseId substringFromIndex:[@"saved:" length]]];
    } else if ([baseId isEqualToString:@"river:saved_stories"]) {
        baseId = @"starred";
    } else if ([baseId containsString:@" ▸ "]) {
        baseId = [NSString stringWithFormat:@"river:%@", [appDelegate.feedsViewController folderTitleForFullFolderPath:baseId]];
    }

    if (searchQuery != nil) {
        return [NSString stringWithFormat:@"search:%@:%@", baseId, searchQuery];
    }
    return baseId;
}

- (void)done {
    if (self.isBusy) {
        return;
    }

    if (self.operation == FeedChooserOperationMuteSites && [self didChangeActiveFeeds]) {
        [self performSaveActiveFeeds];
    } else {
        if (self.operation == FeedChooserOperationWidgetSites) {
            [self.appDelegate.storyPagesViewController reloadWidget];
        } else if (self.operation == FeedChooserOperationDashboardSites) {
            NSString *riverId = nil;

            if (self.selectedSection >= 0 && self.selectedSection < (NSInteger)self.sections.count) {
                FeedChooserItem *section = self.sections[self.selectedSection];
                riverId = section.identifierString;
            } else {
                NSString *firstKey = self.selectedRowKeys.anyObject;
                FeedChooserItem *item = firstKey ? self.rowItemByKey[firstKey] : nil;
                riverId = item.identifierString;

                if (riverId.integerValue) {
                    riverId = [NSString stringWithFormat:@"feed:%@", riverId];
                }
            }
            riverId = [self normalizedDashboardRiverId:riverId];
            [self.appDelegate.feedDetailViewController doneDashboardChooseSite:riverId];
        }

        [self dismissViewControllerAnimated:YES completion:nil];
    }
}

- (void)cancel {
    [self dismissViewControllerAnimated:YES completion:nil];
}

@end
