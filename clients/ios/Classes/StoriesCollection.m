//
//  StoriesCollection.m
//  NewsBlur
//
//  Created by Samuel Clay on 2/12/14.
//  Copyright (c) 2014 NewsBlur. All rights reserved.
//

#import "NewsBlurAppDelegate.h"
#import "StoriesCollection.h"
#import "SBJson4.h"
#import "NSObject+SBJSON.h"
#import "FMDatabase.h"
#import "Utilities.h"
#import "NewsBlur-Swift.h"

#import <stdatomic.h>

static _Atomic uint64_t NBStoriesDefaultsGeneration = 1;

static void NBRegisterStoriesDefaultsObserver(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        [[NSNotificationCenter defaultCenter] addObserverForName:NSUserDefaultsDidChangeNotification
                                                          object:[NSUserDefaults standardUserDefaults]
                                                           queue:nil
                                                      usingBlock:^(__unused NSNotification *note) {
            atomic_fetch_add_explicit(&NBStoriesDefaultsGeneration, 1, memory_order_release);
        }];
    });
}

@interface StoriesCollection ()

@property (nonatomic, strong) NSMutableDictionary *recentlyReadHashes;
@property (nonatomic, assign) uint64_t cachedTitlesPositionGeneration;
@property (nonatomic, assign) BOOL cachedTitlesPositionIsDashboard;
@property (nonatomic, assign) BOOL cachedTitlesPositionIsRiver;
@property (nonatomic, copy) NSString *cachedTitlesPositionFolder;
@property (nonatomic, strong) id cachedTitlesPositionFeedId;
@property (nonatomic, copy) NSString *cachedTitlesPositionValue;
@property (nonatomic, strong) NSMutableDictionary<NSString *, NSNumber *> *storyIndexByHash;
@property (nonatomic, weak) NSArray *storyIndexByHashSource;
@property (nonatomic, assign) NSUInteger storyIndexByHashCount;

- (BOOL)isClusterMarkReadEnabledForStory:(NSDictionary *)story;
- (NSInteger)indexOfActiveFeedStoryWithHash:(NSString *)storyHash;
- (void)markStoryRead:(NSString *)storyId feedId:(id)feedId fallbackStory:(NSDictionary *)fallbackStory;
- (void)markStoryUnread:(NSString *)storyId feedId:(id)feedId fallbackStory:(NSDictionary *)fallbackStory;

@end

@implementation StoriesCollection

@synthesize appDelegate;
@synthesize activeFeed;
@synthesize activeClassifiers;
@synthesize activePopularTags;
@synthesize activePopularAuthors;
@synthesize activeSavedStoryTag;
@synthesize activeFolder;
@synthesize activeFolderFeeds;
@synthesize activeFeedStories;
@synthesize activeFeedStoryLocations;
@synthesize activeFeedStoryLocationIds;
@synthesize activeFeedUserProfiles;
@synthesize storyCount;
@synthesize storyLocationsCount;
@synthesize visibleUnreadCount;
@synthesize feedPage;

@synthesize isRiverView;
@synthesize isSocialView;
@synthesize isSocialRiverView;
@synthesize isDailyBriefing;
@synthesize isSavedView;
@synthesize isHighlightsView;
@synthesize isReadView;
@synthesize inSearch;
@synthesize searchQuery;

- (id)init {
    if (self = [super init]) {
        self.visibleUnreadCount = 0;
        self.appDelegate = (NewsBlurAppDelegate *)[[UIApplication sharedApplication] delegate];
        self.activeClassifiers = [NSMutableDictionary dictionary];
        self.recentlyReadHashes = [NSMutableDictionary dictionary];
    }

    return self;
}

- (NSDictionary *)activeFeed {
    @synchronized (self) {
        return activeFeed;
    }
}

- (void)setActiveFeed:(NSDictionary *)newActiveFeed {
    @synchronized (self) {
        activeFeed = newActiveFeed;
    }
    [ReaderAppearance updateActiveScopeQuietlyFromCollection:self];
}

- (NSString *)activeFolder {
    @synchronized (self) {
        return activeFolder;
    }
}

- (void)setActiveFolder:(NSString *)newActiveFolder {
    @synchronized (self) {
        activeFolder = newActiveFolder;
    }
    [ReaderAppearance updateActiveScopeQuietlyFromCollection:self];
}

- (void)setActiveSavedStoryTag:(NSString *)newActiveSavedStoryTag {
    activeSavedStoryTag = newActiveSavedStoryTag;
    [ReaderAppearance updateActiveScopeQuietlyFromCollection:self];
}

- (void)reset {
    self.notificationStoryHash = nil;
    self.notificationStory = nil;
    [self setStories:nil];
    [self setFeedUserProfiles:nil];

    self.feedPage = 1;
    self.readFilterOverride = nil;
    self.activeFeed = nil;
    self.activeSavedStoryTag = nil;
    self.activeFolder = nil;
    self.activeFolderFeeds = nil;
    self.activeClassifiers = [NSMutableDictionary dictionary];
    
    self.isRiverView = NO;
    self.isSocialView = NO;
    self.isSocialRiverView = NO;
    self.isDailyBriefing = NO;
    self.isSavedView = NO;
    self.isHighlightsView = NO;
    self.isReadView = NO;
    self.isWidgetView = NO;
    [ReaderAppearance updateActiveScopeQuietlyFromCollection:self];
}

- (void)transferStoriesFromCollection:(StoriesCollection *)fromCollection {
    self.feedPage = fromCollection.feedPage;
    [self setStories:fromCollection.activeFeedStories];
    [self setFeedUserProfiles:fromCollection.activeFeedUserProfiles];
    self.activeFolderFeeds = fromCollection.activeFolderFeeds;
    self.activeClassifiers = fromCollection.activeClassifiers;
    self.inSearch = fromCollection.inSearch;
    self.searchQuery = fromCollection.searchQuery;
    self.savedSearchQuery = fromCollection.savedSearchQuery;
    [ReaderAppearance updateActiveScopeQuietlyFromCollection:self];
}

- (BOOL)isDashboard {
    return appDelegate.isDashboard;
}

- (BOOL)isDashboardOrFromDashboardStory {
    return self.isDashboard || appDelegate.fromDashboardStory;
}

- (BOOL)isEverything {
    return [activeFolder isEqualToString:@"everything"];
}

- (BOOL)isInfrequent {
    return [activeFolder isEqualToString:@"infrequent"];
}

- (BOOL)isTrending {
    return [activeFolder hasPrefix:@"trending:"];
}

- (BOOL)isRiverOrSocial {
    return self.isRiverView || self.isSavedView || self.isReadView || self.isWidgetView || self.isSocialView || self.isSocialRiverView;
}

- (BOOL)isCustomFolder {
    return self.isRiverView &&
    !self.isEverything &&
    !self.isInfrequent &&
    !self.isTrending &&
    !self.isDailyBriefing &&
    !self.isSavedView &&
    !self.isReadView &&
    !self.isSocialView &&
    !self.isWidgetView;
}

- (BOOL)canMarkStoriesRead {
    return ![self.activeFolder isEqualToString:@"saved_stories"];
}

- (BOOL)isCustomFolderOrFeed {
    return !self.isRiverView || self.isCustomFolder;
}

#pragma mark - Story Traversal

- (BOOL)isStoryUnread:(NSDictionary *)story {
    if ([story[@"_nb_provisional_read_state"] boolValue]) return [story[@"read_status"] intValue] == 0;
    BOOL readStatusUnread = [[story objectForKey:@"read_status"] intValue] == 0;
    BOOL storyHashUnread = [[appDelegate.unreadStoryHashes
                             objectForKey:[story objectForKey:@"story_hash"]] boolValue];
    BOOL recentlyRead = [[appDelegate.recentlyReadStories
                          objectForKey:[story objectForKey:@"story_hash"]] boolValue];
    
    //    NSLog(@"isUnread: (%d || %d) && %d (%@ / %@)", readStatusUnread, storyHashUnread,
    //          !recentlyRead, [[story objectForKey:@"story_title"] substringToIndex:10],
    //          [story objectForKey:@"story_hash"]);
    
    return (readStatusUnread || storyHashUnread) && !recentlyRead;
}

- (void)calculateStoryLocations {
    self.visibleUnreadCount = 0;
    self.activeFeedStoryLocations = [NSMutableArray array];
    self.activeFeedStoryLocationIds = [NSMutableArray array];
    
    // StoriesCollection.m: a list in relevance order hides nothing by training, since a story training hides sits in
    // Not at all relevant, and keeps a collapsed group's stories out of the list (RelevanceOrder.swift).
    BOOL grouped = [RelevanceList.shared groupsCollection:self];
    for (int i=0; i < self.storyCount; i++) {
        NSDictionary *story = [self.activeFeedStories objectAtIndex:i];
        NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
        BOOL want = NO;
        if (grouped) {
            want = ![RelevanceList.shared hidesStory:story];
        } else if (self.showHiddenStories) {
            want = YES;
        } else if (self.appDelegate.isSavedStoriesIntelligenceMode) {
            want = [story[@"starred"] boolValue];
        } else {
            want = score >= appDelegate.selectedIntelligence || [[story objectForKey:@"sticky"] boolValue];
        }
        
        if (want) {
            NSNumber *location = [NSNumber numberWithInt:i];
            [self.activeFeedStoryLocations addObject:location];
            [self.activeFeedStoryLocationIds addObject:[story objectForKey:@"story_hash"]];
            if ([[story objectForKey:@"read_status"] intValue] == 0) {
                self.visibleUnreadCount += 1;
            }
        }
    }
    self.storyLocationsCount = (int)[self.activeFeedStoryLocations count];
}

- (NSInteger)indexOfNextUnreadStory {
    NSInteger location = [self locationOfNextUnreadStory];
    return [self indexFromLocation:location];
}

- (NSInteger)locationOfNextUnreadStory {
    NSInteger activeLocation = [self locationOfActiveStory];
    
    for (NSInteger i=activeLocation+1; i < [self.activeFeedStoryLocations count]; i++) {
        NSInteger storyIndex = [[self.activeFeedStoryLocations objectAtIndex:i] intValue];
        NSDictionary *story = [activeFeedStories objectAtIndex:storyIndex];
        if ([self isStoryUnread:story]) {
            return i;
        }
    }
    if (activeLocation > 0) {
        for (NSInteger i=activeLocation-1; i >= 0; i--) {
            NSInteger storyIndex = [[self.activeFeedStoryLocations objectAtIndex:i] intValue];
            NSDictionary *story = [activeFeedStories objectAtIndex:storyIndex];
            if ([self isStoryUnread:story]) {
                return i;
            }
        }
    }
    return -1;
}

- (NSInteger)indexOfNextStory {
    NSInteger location = [self locationOfNextStory];
    return [self indexFromLocation:location];
}

- (NSInteger)locationOfNextStory {
    NSInteger activeLocation = [self locationOfActiveStory];
    NSInteger nextStoryLocation = activeLocation + 1;
    if (nextStoryLocation < [self.activeFeedStoryLocations count]) {
        return nextStoryLocation;
    }
    return -1;
}

- (NSInteger)indexOfActiveStory {
    for (NSInteger i=0; i < self.storyCount; i++) {
        NSDictionary *story = [activeFeedStories objectAtIndex:i];
        if ([[appDelegate.activeStory objectForKey:@"story_hash"] isEqualToString:[story objectForKey:@"story_hash"]]) {
            return i;
        }
    }
    return -1;
}

- (NSInteger)indexOfStoryId:(id)storyId {
    for (int i=0; i < self.storyCount; i++) {
        NSDictionary *story = [activeFeedStories objectAtIndex:i];
        if ([[story objectForKey:@"story_hash"] isEqualToString:storyId]) {
            return i;
        }
    }
    return -1;
}

- (NSInteger)locationOfStoryId:(id)storyId {
    for (int i=0; i < [activeFeedStoryLocations count]; i++) {
        if ([[activeFeedStoryLocationIds objectAtIndex:i] isEqualToString:storyId]) {
            return i;
        }
    }
    return -1;
}

- (NSInteger)locationOfActiveStory {
    for (int i=0; i < [activeFeedStoryLocations count]; i++) {
        if ([[activeFeedStoryLocationIds objectAtIndex:i]
             isEqualToString:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
            return i;
        }
    }
    return -1;
}

- (NSInteger)indexFromLocation:(NSInteger)location {
    if (location == -1) return -1;
    if (location >= [activeFeedStoryLocations count]) return -1;
    return [[activeFeedStoryLocations objectAtIndex:location] intValue];
}

- (NSString *)activeFeedIdStr {
    return [NSString stringWithFormat:@"%@", [activeFeed objectForKey:@"id"]];
}

- (NSString *)activeOrder {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *orderPrefDefault = [userPreferences stringForKey:@"default_order"];
    NSString *orderPref = [userPreferences stringForKey:[self orderKey]];
    
    NSString *saved;
    if (orderPref) {
        saved = orderPref;
    } else if (!self.isDashboardOrFromDashboardStory && orderPrefDefault) {
        saved = orderPrefDefault;
    } else {
        saved = @"newest";
    }
    // StoriesCollection.m serves a saved Relevance only to an account with the plan, on a list of its own sites
    // (RelevanceOrder.swift); every other order is returned as saved.
    return [RelevanceList activeOrderForSaved:saved collection:self];
}

- (NSString *)activeReadFilter {
    // StoriesCollection.m keeps notification visits inclusive without changing the saved feed preference.
    if (self.readFilterOverride) {
        return self.readFilterOverride;
    }

    if (self.appDelegate.isSavedStoriesIntelligenceMode) {
        return @"starred";
    }
    
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *readFilterFeedPrefDefault = [userPreferences stringForKey:@"default_feed_read_filter"];
    NSString *readFilterFolderPrefDefault = [userPreferences stringForKey:@"default_folder_read_filter"];
    NSString *readFilterPref = [userPreferences stringForKey:[self readFilterKey]];
    
    if (readFilterPref) {
        return readFilterPref;
    } else if (self.activeFolder && (self.isRiverView || self.isSocialRiverView)) {
        if (!self.isDashboardOrFromDashboardStory && readFilterFolderPrefDefault) {
            return readFilterFolderPrefDefault;
        } else {
            return @"unread";
        }
    } else {
        if (!self.isDashboardOrFromDashboardStory && readFilterFeedPrefDefault) {
            return readFilterFeedPrefDefault;
        } else if (self.isDashboardOrFromDashboardStory) {
            return @"unread";
        } else {
            return @"all";
        }
    }
}

- (NSString *)activeStoryTitlesPosition {
    // StoriesCollection.m caches the resolved layout position per source until UserDefaults or source changes,
    // avoiding per-frame string formatting and UserDefaults lookups from isLegacyTable during scrolling.
    NBRegisterStoriesDefaultsObserver();
    uint64_t generation = atomic_load_explicit(&NBStoriesDefaultsGeneration, memory_order_acquire);
    BOOL dashboard = self.isDashboard;
    BOOL river = self.isRiverView;
    NSString *folder = river ? self.activeFolder : nil;
    id feedId = (!dashboard && !river) ? [self.activeFeed objectForKey:@"id"] : nil;

    BOOL sameFolder = (folder == self.cachedTitlesPositionFolder) ||
                      (folder && [folder isEqualToString:self.cachedTitlesPositionFolder]);
    BOOL sameFeed = (feedId == self.cachedTitlesPositionFeedId) ||
                    (feedId && [feedId isEqual:self.cachedTitlesPositionFeedId]);

    if (self.cachedTitlesPositionValue != nil &&
        self.cachedTitlesPositionGeneration == generation &&
        self.cachedTitlesPositionIsDashboard == dashboard &&
        self.cachedTitlesPositionIsRiver == river &&
        sameFolder &&
        sameFeed) {
        return self.cachedTitlesPositionValue;
    }

    NSString *positionKey = [self storyTitlesPositionKey];
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *positionPref = [userPreferences stringForKey:positionKey];
    NSString *resolved = positionPref;
    if (!resolved) {
        resolved = [userPreferences stringForKey:@"story_titles_position"] ?: @"titles_on_left";
    }

    uint64_t latestGeneration = atomic_load_explicit(&NBStoriesDefaultsGeneration, memory_order_acquire);
    if (latestGeneration == generation) {
        self.cachedTitlesPositionGeneration = generation;
        self.cachedTitlesPositionIsDashboard = dashboard;
        self.cachedTitlesPositionIsRiver = river;
        self.cachedTitlesPositionFolder = folder;
        self.cachedTitlesPositionFeedId = feedId;
        self.cachedTitlesPositionValue = resolved;
    }
    return resolved;
}

- (NSString *)activeStoryView {
    NSUserDefaults *userPreferences = [NSUserDefaults standardUserDefaults];
    NSString *storyViewPref = [userPreferences stringForKey:[self storyViewKey]];
//    NSLog(@"Story pref: %@ (%d)", storyViewPref, self.isRiverView);
    if (storyViewPref) {
        return storyViewPref;
    } else {
        return @"story";
    }
}

- (NSString *)orderKey {
    if (self.isRiverView) {
        return [NSString stringWithFormat:@"%@folder:%@:order", self.isDashboardOrFromDashboardStory ? @"dashboard:" : @"", self.activeFolder];
    } else {
        return [NSString stringWithFormat:@"%@%@:order", self.isDashboardOrFromDashboardStory ? @"dashboard:" : @"", [self.activeFeed objectForKey:@"id"]];
    }
}

- (NSString *)readFilterKey {
    if (self.isRiverView) {
        return [NSString stringWithFormat:@"%@folder:%@:read_filter", self.isDashboardOrFromDashboardStory ? @"dashboard:" : @"", self.activeFolder];
    } else {
        return [NSString stringWithFormat:@"%@%@:read_filter", self.isDashboardOrFromDashboardStory ? @"dashboard:" : @"", [self.activeFeed objectForKey:@"id"]];
    }
}

- (NSString *)storyTitlesPositionKey {
    if (self.isDashboard) {
        return [NSString stringWithFormat:@"dashboard:story_titles_position"];
    } else if (self.isRiverView) {
        return [NSString stringWithFormat:@"folder:%@:story_titles_position", self.activeFolder];
    } else {
        return [NSString stringWithFormat:@"%@:story_titles_position", [self.activeFeed objectForKey:@"id"]];
    }
}

- (NSString *)storyViewKey {
    if (self.isRiverView) {
        return [NSString stringWithFormat:@"folder:%@:story_view", self.activeFolder];
    } else {
        return [NSString stringWithFormat:@"%@:story_view", [self.activeFeed objectForKey:@"id"]];
    }
}

- (NSString *)activeTitle {
    if (isRiverView) {
        if ([activeFolder isEqualToString:@"river_blurblogs"]) {
            return @"All Shared Stories";
        } else if ([activeFolder isEqualToString:@"river_global"]) {
            return @"Global Shared Stories";
        } else if ([activeFolder isEqualToString:@"everything"]) {
            return @"All Site Stories";
        } else if ([activeFolder isEqualToString:@"dashboard"]) {
            return @"NewsBlur Dashboard";
        } else if ([activeFolder isEqualToString:@"infrequent"]) {
            return @"Infrequent Site Stories";
        } else if ([activeFolder isEqualToString:@"trending:well_read"]) {
            return @"Widely Read Stories";
        } else if ([activeFolder isEqualToString:@"trending:long_reads"]) {
            return @"Long Reads";
        } else if ([activeFolder isEqualToString:@"trending:good_reads"]) {
            return @"Good Reads";
        } else if ([TimelessReadsStore isTimelessFolder:activeFolder]) {
            return [TimelessReadsStore folderTitleFor:activeFolder];
        } else if ([activeFolder isEqualToString:@"daily_briefing"]) {
            return @"Daily Briefing";
        } else if (isSavedView && isHighlightsView) {
            return [NBLocalization text:@"Highlights"];
        } else if (isSavedView && activeSavedStoryTag) {
            return activeSavedStoryTag;
        } else if ([activeFolder isEqualToString:@"widget_stories"]) {
            return @"Widget Site Stories";
        } else if ([activeFolder isEqualToString:@"read_stories"]) {
            return @"Read Stories";
        } else if ([activeFolder isEqualToString:@"saved_searches"]) {
            return @"Saved Searches";
        } else if ([activeFolder isEqualToString:@"saved_stories"]) {
            return @"Saved Stories";
        } else {
            return activeFolder;
        }
    } else {
        return [activeFeed objectForKey:@"feed_title"]
            ?: (isSavedView ? (isHighlightsView ? [NBLocalization text:@"Highlights"] : activeSavedStoryTag) : nil);
    }
}

#pragma mark - Story Management

- (NSArray *)storiesByIncludingNotificationStory:(NSArray *)stories {
    NSDictionary *target = self.notificationStory;
    if (!stories || !target || !self.readFilterOverride ||
        ![target[@"story_hash"] isEqualToString:self.notificationStoryHash]) return stories;

    if (self.isTrending) {
        // StoriesCollection.m preserves the server's ranking when the article is still on the list.
        for (NSDictionary *story in stories) {
            if ([story[@"story_hash"] isEqualToString:target[@"story_hash"]]) return stories;
        }
        return [stories arrayByAddingObject:target];
    }

    // StoriesCollection.m retains one exact lookup beyond the loaded pages, without changing their page numbers.
    BOOL hasCurrentTarget = NO;
    for (NSDictionary *story in self.activeFeedStories) {
        if ([story[@"story_hash"] isEqualToString:target[@"story_hash"]]) {
            target = story;
            hasCurrentTarget = YES;
            break;
        }
    }
    NSMutableArray *merged = [NSMutableArray arrayWithCapacity:stories.count + 1];
    for (NSDictionary *story in stories) {
        if ([story[@"story_hash"] isEqualToString:target[@"story_hash"]]) {
            if (!hasCurrentTarget) target = story;
        } else {
            [merged addObject:story];
        }
    }
    BOOL oldestFirst = [self.activeOrder isEqualToString:@"oldest"];
    double timestamp = [target[@"story_timestamp"] doubleValue];
    NSUInteger insertion = merged.count;
    for (NSUInteger index = 0; index < merged.count; index++) {
        double otherTimestamp = [merged[index][@"story_timestamp"] doubleValue];
        if (oldestFirst ? timestamp < otherTimestamp : timestamp > otherTimestamp) {
            insertion = index;
            break;
        }
    }
    [merged insertObject:target atIndex:insertion];
    return merged;
}

- (void)addStories:(NSArray *)stories {
    if (self.activeFeedStories == nil) {
        NSLog(@"addStories: activeFeedStories was nil!");
        self.activeFeedStories = [NSMutableArray array];
    }
    self.activeFeedStories = [self storiesByIncludingNotificationStory:[self.activeFeedStories arrayByAddingObjectsFromArray:stories]];
    self.storyCount = (int)[self.activeFeedStories count];
    [self calculateStoryLocations];
    self.storyLocationsCount = (int)[self.activeFeedStoryLocations count];
}

// StoriesCollection.m puts stories that arrived over the socket (RealtimeUpdates.swift) at the top of a newest-first
// list and at the end of an oldest-first one, in the list's order among themselves, whatever their dates: a story
// published days ago but fetched just now still arrives where the reader is looking. The list stays out of date
// order until it loads again; a later page skips stories already listed (FeedDetailObjCViewController.m).
- (NSInteger)insertRealtimeStories:(NSArray *)stories {
    NSMutableArray *merged = [NSMutableArray arrayWithArray:self.activeFeedStories ?: @[]];
    NSMutableSet *listedHashes = [NSMutableSet setWithCapacity:merged.count];
    for (NSDictionary *story in merged) {
        if (story[@"story_hash"]) [listedHashes addObject:story[@"story_hash"]];
    }
    BOOL oldestFirst = [self.activeOrder isEqualToString:@"oldest"];
    NSMutableArray *arriving = [NSMutableArray array];
    for (NSDictionary *story in stories) {
        NSString *storyHash = story[@"story_hash"];
        if (![storyHash isKindOfClass:[NSString class]] || [listedHashes containsObject:storyHash]) continue;
        [arriving addObject:story];
        [listedHashes addObject:storyHash];
    }
    if (!arriving.count) return 0;
    [arriving sortWithOptions:NSSortStable usingComparator:^NSComparisonResult(NSDictionary *first, NSDictionary *second) {
        double firstTimestamp = [first[@"story_timestamp"] doubleValue];
        double secondTimestamp = [second[@"story_timestamp"] doubleValue];
        if (firstTimestamp == secondTimestamp) return NSOrderedSame;
        BOOL firstLeads = oldestFirst ? firstTimestamp < secondTimestamp : firstTimestamp > secondTimestamp;
        return firstLeads ? NSOrderedAscending : NSOrderedDescending;
    }];
    if (oldestFirst) {
        [merged addObjectsFromArray:arriving];
    } else {
        [merged insertObjects:arriving atIndexes:[NSIndexSet indexSetWithIndexesInRange:NSMakeRange(0, arriving.count)]];
    }
    self.activeFeedStories = merged;
    self.storyCount = (int)merged.count;
    [self calculateStoryLocations];
    return arriving.count;
}

// StoriesCollection.m takes NewStoriesNewestPage.swift's list without starting the list over: unlike setStories:, it
// keeps the stories read this session and adds no notification story.
- (void)replaceStoriesKeepingReadState:(NSArray *)stories {
    self.activeFeedStories = stories;
    self.storyCount = (int)stories.count;
    [self calculateStoryLocations];
}

- (void)setStories:(NSArray *)activeFeedStoriesValue {
    self.activeFeedStories = [self storiesByIncludingNotificationStory:activeFeedStoriesValue];
    self.storyCount = (int)[self.activeFeedStories count];
    appDelegate.recentlyReadFeeds = [NSMutableSet set];
    [self calculateStoryLocations];
    self.storyLocationsCount = (int)[self.activeFeedStoryLocations count];
}

- (void)setFeedUserProfiles:(NSArray *)activeFeedUserProfilesValue{
    self.activeFeedUserProfiles = activeFeedUserProfilesValue;
}

- (void)addFeedUserProfiles:(NSArray *)activeFeedUserProfilesValue {
    self.activeFeedUserProfiles = [self.activeFeedUserProfiles arrayByAddingObjectsFromArray:activeFeedUserProfilesValue];
}

- (void)pushReadStory:(id)storyId {
    if (![[appDelegate.readStories lastObject] isEqual:storyId]) {
        [appDelegate.readStories addObject:storyId];
    }
}

- (id)popReadStory {
    if (storyCount == 0) {
        return nil;
    } else {
        [appDelegate.readStories removeLastObject];
        id lastStory = [appDelegate.readStories lastObject];
        return lastStory;
    }
}


#pragma mark -
#pragma mark Story Actions - read on server

- (void)syncStoryAsRead:(NSDictionary *)story {
    if (!story) {
        NSLog(@" ***> ERROR: No story found for syncStoryAsRead!");
        return;
    }
    NSString *hash = story[@"story_hash"];
    NSString *title = story[@"story_title"];
    
    if (!hash) {
        NSLog(@"🔧 trying to sync as read with no hash: %@: %@", hash, title);  // log
        return;
    }
    if (self.recentlyReadHashes[hash]) {
        NSLog(@"🔧 trying to sync as read when already read: %@: %@", hash, title);  // log
        return;
    }
    self.recentlyReadHashes[hash] = [NSString stringWithFormat:@"IN PROGRESS - %@", title];
    [self addOwnTeamReadToStoryWithHash:hash];
    [TeamStoryList noteLocalReadChange:hash];
    
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_hashes_as_read",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    [params setObject:hash
               forKey:@"story_hash"];
    [params setObject:[story objectForKey:@"story_feed_id"]
               forKey:@"story_feed_id"];

    NSString *readTimesJSON = [[ReadTimeTracker shared] consumeQueuedReadTimesJSON];
    if (readTimesJSON) {
        [params setObject:readTimesJSON forKey:@"read_times"];
    }

    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        self.recentlyReadHashes[hash] = [NSString stringWithFormat:@"SYNCED - %@", title];
        [self finishMarkAsRead:responseObject];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        NSString *failedReadTimes = [params objectForKey:@"read_times"];
        if (failedReadTimes) {
            [[ReadTimeTracker shared] restoreQueuedReadTimesWithJson:failedReadTimes];
        }
        self.recentlyReadHashes[hash] = nil;
        [self failedMarkAsRead:params];
    }];
}

// StoriesCollection.m lists the reader among a team story's readers as soon as they read it here, as the web does
// (TeamReading.swift). Only a read made on this device is sent from here; a read heard from a teammate or another
// device names its reader through team:read.
- (void)addOwnTeamReadToStoryWithHash:(NSString *)hash {
    if (!TeamFeedList.shared.isOnTeam) return;
    NSDictionary *loaded = [self activeFeedStoryWithHash:hash];
    NSDictionary *withOwnRead = loaded ? [TeamStoryList storyAddingOwnRead:loaded] : nil;
    if (withOwnRead) [self replaceStory:withOwnRead withId:hash];
    NSDictionary *active = appDelegate.activeStory;
    if ([[active objectForKey:@"story_hash"] isEqualToString:hash]) {
        NSDictionary *activeWithOwnRead = [TeamStoryList storyAddingOwnRead:active];
        if (activeWithOwnRead) appDelegate.activeStory = activeWithOwnRead;
    }
}

- (void)finishMarkAsRead:(NSDictionary *)results {

}

- (void)failedMarkAsRead:(NSDictionary *)params {
    NSString *storyFeedId = [params objectForKey:@"story_feed_id"];
    NSString *storyHash = [params objectForKey:@"story_hash"];
    
    [appDelegate queueReadStories:@{storyFeedId: @[storyHash]}];
}

- (void)syncStoryAsUnread:(NSDictionary *)story {
    NSString *hash = story[@"story_hash"];
    // StoriesCollection.m: an open list following a teammate's bulk mark leaves a story changed here a moment ago as
    // it is (TeamReading.swift).
    [TeamStoryList noteLocalReadChange:hash];
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_as_unread",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    
    [params setObject:hash
                   forKey:@"story_id"];
    [params setObject:[story objectForKey:@"story_feed_id"]
                   forKey:@"feed_id"];
    
    [appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishMarkAsUnread:responseObject];
        self.recentlyReadHashes[hash] = nil;
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self failedMarkAsUnread:params];
    }];
}

- (void)finishMarkAsUnread:(NSDictionary *)results {
    
}

- (void)failedMarkAsUnread:(NSDictionary *)params {
    NSString *storyFeedId = [params objectForKey:@"story_feed_id"];
    NSString *storyHash = [params objectForKey:@"story_hash"];
    
    dispatch_async(dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT,
                                             (unsigned long)NULL), ^(void) {
        BOOL dequeued = [self.appDelegate dequeueReadStoryHash:storyHash inFeed:storyFeedId];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!dequeued) {
                // Offline means can't unread a story unless it was read while offline.
                [self markStoryRead:storyHash feedId:storyFeedId];
        //        [self.storyTitlesTable reloadData];
                [self.appDelegate failedMarkAsUnread:params];
            } else {
                // Offline but read story while offline, so it never touched the server.
                [self.appDelegate.unreadStoryHashes setObject:[NSNumber numberWithBool:YES] forKey:storyHash];
        //        [self.storyTitlesTable reloadData];
            }
        });
    });
}

#pragma mark - Story Actions

- (void)toggleStoryUnread {
    [self toggleStoryUnread:appDelegate.activeStory];
}

- (void)toggleStoryUnread:(NSDictionary *)story {
    BOOL isUnread = [self isStoryUnread:story];
    if (!isUnread) {
        [self markStoryUnread:story];
        [self syncStoryAsUnread:story];
    } else {
        [self markStoryRead:story];
        [self syncStoryAsRead:story];
    }
}

- (void)markStoryRead:(NSDictionary *)story {
    [self markStoryRead:[story objectForKey:@"story_hash"]
                 feedId:[story objectForKey:@"story_feed_id"]
          fallbackStory:story];
}

- (void)markStoryRead:(NSString *)storyId feedId:(id)feedId {
    NSDictionary *retainedStory = [[appDelegate.activeStory objectForKey:@"story_hash"] isEqualToString:storyId] ?
        appDelegate.activeStory : nil;
    [self markStoryRead:storyId feedId:feedId fallbackStory:retainedStory];
}

- (void)rebuildStoryIndexByHashForStories:(NSArray *)stories {
    NSMutableDictionary<NSString *, NSNumber *> *indexMap = [NSMutableDictionary dictionaryWithCapacity:stories.count];
    NSUInteger count = stories.count;
    for (NSUInteger i = 0; i < count; i++) {
        NSDictionary *thisStory = [stories objectAtIndex:i];
        id candidate = [thisStory objectForKey:@"story_hash"];
        // StoriesCollection.m formats nil hashes as "(null)" to retain stringWithFormat:@"%@" replacement semantics.
        NSString *key = [candidate isKindOfClass:[NSString class]] ?
            candidate : (candidate ? [NSString stringWithFormat:@"%@", candidate] : @"(null)");
        // StoriesCollection.m keeps the first occurrence for duplicate hashes.
        if (indexMap[key] == nil) {
            indexMap[key] = @(i);
        }
    }
    self.storyIndexByHash = indexMap;
    self.storyIndexByHashSource = stories;
    self.storyIndexByHashCount = count;
}

- (NSInteger)indexOfActiveFeedStoryWithHash:(NSString *)storyHash {
    if (!storyHash) return NSNotFound;
    NSArray *stories = self.activeFeedStories;
    NSUInteger count = stories.count;
    if (!count) return NSNotFound;
    if (self.storyIndexByHash == nil ||
        self.storyIndexByHashSource != stories ||
        self.storyIndexByHashCount != count) {
        [self rebuildStoryIndexByHashForStories:stories];
    }
    NSNumber *cachedIndex = self.storyIndexByHash[storyHash];
    if (cachedIndex != nil) {
        NSUInteger idx = cachedIndex.unsignedIntegerValue;
        if (idx < count) {
            id candidate = [[stories objectAtIndex:idx] objectForKey:@"story_hash"];
            NSString *candidateStr = [candidate isKindOfClass:[NSString class]] ?
                candidate : (candidate ? [NSString stringWithFormat:@"%@", candidate] : @"(null)");
            if ([storyHash isEqualToString:candidateStr]) {
                return (NSInteger)idx;
            }
        }
        [self rebuildStoryIndexByHashForStories:stories];
        NSNumber *rebuilt = self.storyIndexByHash[storyHash];
        return rebuilt != nil ? rebuilt.integerValue : NSNotFound;
    }
    return NSNotFound;
}

- (NSDictionary *)activeFeedStoryWithHash:(NSString *)storyHash {
    NSInteger index = [self indexOfActiveFeedStoryWithHash:storyHash];
    return index != NSNotFound ? [self.activeFeedStories objectAtIndex:(NSUInteger)index] : nil;
}

// StoriesCollection.m serializes read and unread SQLite writes across local actions and realtime updates
// so a delayed unread_hashes delete can never overtake a later unread insert.
+ (dispatch_queue_t)readStateDatabaseQueue {
    static dispatch_queue_t queue = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        dispatch_queue_attr_t attr = dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL,
                                                                            QOS_CLASS_DEFAULT,
                                                                            0);
        queue = dispatch_queue_create("com.newsblur.read-state-db", attr);
    });
    return queue;
}

// StoriesCollection.m lets RealtimeUpdates.swift check read state without bridging NSDictionary elements to Swift.
- (NSInteger)loadedStoryUnreadStateForHash:(NSString *)storyHash {
    if (!storyHash.length) return -1;
    NSDictionary *story = [self activeFeedStoryWithHash:storyHash];
    if (!story) {
        NSDictionary *active = appDelegate.activeStory;
        if ([[active objectForKey:@"story_hash"] isEqualToString:storyHash]) {
            story = active;
        }
    }
    if (!story) return -1;
    return [self isStoryUnread:story] ? 1 : 0;
}

- (void)markStoryRead:(NSString *)storyId feedId:(id)feedId fallbackStory:(NSDictionary *)fallbackStory {
    NSString *feedIdStr = [feedId isKindOfClass:[NSString class]] ? feedId : [NSString stringWithFormat:@"%@", feedId];
    NSDictionary *feed = [appDelegate getFeed:feedIdStr];
    // StoriesCollection.m keeps the retained reader's story available while Duo browses another source.
    NSDictionary *story = [self activeFeedStoryWithHash:storyId] ?: fallbackStory;
    [self markStoryRead:story feed:feed];
    
    NSArray *otherFriendShares = [story objectForKey:@"shared_by_friends"];
    if ([otherFriendShares count]) {
        NSLog(@"Shared by friends: %@", otherFriendShares);
    }
    
    // decrement all other friend feeds if they have the same story
    if (![feedIdStr hasPrefix:@"social:"]) {
        for (int i = 0; i < otherFriendShares.count; i++) {
            feedIdStr = [NSString stringWithFormat:@"social:%@",
                         [otherFriendShares objectAtIndex:i]];
            NSDictionary *feed = [appDelegate getFeed:feedIdStr];
            [self markStoryRead:story feed:feed];
        }
    }
}

- (void)markStoryRead:(NSDictionary *)story feed:(NSDictionary *)feed {
    NSString *storyHash = [story objectForKey:@"story_hash"];
    if (!storyHash.length) return;
    NSInteger storyIndex = [self indexOfActiveFeedStoryWithHash:storyHash];
    BOOL storyIsInActiveFeed = storyIndex != NSNotFound;
    NSString *feedIdStr;
    if (feed) {
        id rawFeedId = [feed objectForKey:@"id"];
        feedIdStr = [rawFeedId isKindOfClass:[NSString class]] ? rawFeedId : [NSString stringWithFormat:@"%@", rawFeedId];
    } else {
        feedIdStr = @"0";
    }

    NSMutableDictionary *newStory = [story mutableCopy];
    [newStory setValue:[NSNumber numberWithInt:1] forKey:@"read_status"];
    if ([self isClusterMarkReadEnabledForStory:story]) {
        NSArray *updatedClusterStories = [StoryClusterDisplayDecision
                                          updatedClusterStories:[story objectForKey:@"cluster_stories"]
                                          parentRead:YES
                                          clusterMarkReadEnabled:YES
                                          isPremiumArchive:self.appDelegate.isPremiumArchive];
        if (updatedClusterStories) {
            [newStory setObject:updatedClusterStories forKey:@"cluster_stories"];
        }
    }

    if ([[appDelegate.activeStory objectForKey:@"story_hash"]
         isEqualToString:[newStory objectForKey:@"story_hash"]]) {
        appDelegate.activeStory = newStory;
    }

    // make the story as read in self.activeFeedStories (copying the array preserves prior snapshots for readers/tests).
    if (storyIsInActiveFeed) {
        NSMutableArray *newActiveFeedStories = [self.activeFeedStories mutableCopy];
        [newActiveFeedStories replaceObjectAtIndex:(NSUInteger)storyIndex withObject:newStory];
        self.activeFeedStories = newActiveFeedStories;
        self.storyIndexByHashSource = newActiveFeedStories;
        self.storyIndexByHashCount = newActiveFeedStories.count;
    }
    if (appDelegate.activeUsername.length) {
        [StoryFirstPageCache.shared recordStory:newStory fields:@[@"read_status"] account:appDelegate.activeUsername host:appDelegate.url];
        if ([self isClusterMarkReadEnabledForStory:story]) {
            for (NSDictionary *child in newStory[@"cluster_stories"]) {
                [StoryFirstPageCache.shared recordStory:child fields:@[@"read_status"] account:appDelegate.activeUsername host:appDelegate.url];
            }
        }
    }


    // StoriesCollection.m also tracks explicit reads for stories whose feed metadata or counts are missing.
    appDelegate.recentlyReadStories[storyHash] = @YES;
    [appDelegate.unreadStoryHashes removeObjectForKey:storyHash];
    id storyFeedId = [newStory objectForKey:@"story_feed_id"];

    // If not a feed, then don't bother updating local feed
    if (!feed || !storyFeedId) return;
    
    if (storyIsInActiveFeed) self.visibleUnreadCount -= 1;
    if (![appDelegate.recentlyReadFeeds containsObject:storyFeedId]) {
        [appDelegate.recentlyReadFeeds addObject:storyFeedId];
    }
    
    NSDictionary *unreadCounts = [appDelegate.dictUnreadCounts objectForKey:feedIdStr];
    if (unreadCounts) {
        NSMutableDictionary *newUnreadCounts = [unreadCounts mutableCopy];
        NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
        if (score > 0) {
            int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ps"] intValue] - 1);
            [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ps"];
        } else if (score == 0) {
            int unreads = MAX(0, [[newUnreadCounts objectForKey:@"nt"] intValue] - 1);
            [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"nt"];
        } else if (score < 0) {
            int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ng"] intValue] - 1);
            [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ng"];
        }
        [appDelegate.dictUnreadCounts setObject:newUnreadCounts forKey:feedIdStr];
        
        dispatch_async([StoriesCollection readStateDatabaseQueue], ^(void) {
            [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
                NSString *storyHash = [newStory objectForKey:@"story_hash"];
                [db executeUpdate:@"UPDATE stories SET story_json = ? WHERE story_hash = ?",
                 [[StoryFirstPageCache publicStory:newStory] JSONRepresentation],
                 storyHash];
                [db executeUpdate:@"DELETE FROM unread_hashes WHERE story_hash = ?",
                 storyHash];
                [db executeUpdate:@"UPDATE unread_counts SET ps = ?, nt = ?, ng = ? WHERE feed_id = ?",
                 [newUnreadCounts objectForKey:@"ps"],
                 [newUnreadCounts objectForKey:@"nt"],
                 [newUnreadCounts objectForKey:@"ng"],
                 feedIdStr];
            }];
        });
    }
    [appDelegate finishMarkAsRead:story];
}

- (BOOL)isClusterMarkReadEnabledForStory:(NSDictionary *)story {
    NSArray *clusterStories = [story[@"cluster_stories"] isKindOfClass:[NSArray class]] ? story[@"cluster_stories"] : nil;

    return self.appDelegate.isPremiumArchive &&
        clusterStories.count > 0 &&
        [StoryClusterDisplayDecision isClusterMarkReadEnabledWithUserProfile:self.appDelegate.dictUserProfile];
}

- (void)replaceStory:(NSDictionary *)newStory withId:(NSString *)newStoryIdStr {
    NSInteger index = [self indexOfActiveFeedStoryWithHash:newStoryIdStr];
    if (index == NSNotFound) {
        return;
    }
    NSMutableArray *newActiveFeedStories = [self.activeFeedStories mutableCopy];
    [newActiveFeedStories replaceObjectAtIndex:(NSUInteger)index withObject:newStory];
    self.activeFeedStories = newActiveFeedStories;
    id replacementHash = [newStory objectForKey:@"story_hash"];
    NSString *replacementStr = [replacementHash isKindOfClass:[NSString class]] ?
        replacementHash : (replacementHash ? [NSString stringWithFormat:@"%@", replacementHash] : @"(null)");
    if ([newStoryIdStr isEqualToString:replacementStr]) {
        self.storyIndexByHashSource = newActiveFeedStories;
        self.storyIndexByHashCount = newActiveFeedStories.count;
    } else {
        self.storyIndexByHash = nil;
    }
}

- (void)markStoryUnread:(NSDictionary *)story {
    [self markStoryUnread:[story objectForKey:@"story_hash"]
                   feedId:[story objectForKey:@"story_feed_id"]
            fallbackStory:story];
}

- (void)markStoryUnread:(NSString *)storyId feedId:(id)feedId {
    NSDictionary *retainedStory = [[appDelegate.activeStory objectForKey:@"story_hash"] isEqualToString:storyId] ?
        appDelegate.activeStory : nil;
    [self markStoryUnread:storyId feedId:feedId fallbackStory:retainedStory];
}

- (void)markStoryUnread:(NSString *)storyId feedId:(id)feedId fallbackStory:(NSDictionary *)fallbackStory {
    NSString *feedIdStr = [NSString stringWithFormat:@"%@",feedId];
    NSDictionary *feed = [appDelegate getFeed:feedIdStr];
    NSDictionary *story = [self activeFeedStoryWithHash:storyId] ?: fallbackStory;
    [self markStoryUnread:story feed:feed];
    
    NSArray *otherFriendShares = [story objectForKey:@"shared_by_friends"];
    if ([otherFriendShares count]) {
        NSLog(@"Shared by friends: %@", otherFriendShares);
    }
    
    // decrement all other friend feeds if they have the same story
    if (![feedIdStr hasPrefix:@"social:"]) {
        for (int i = 0; i < otherFriendShares.count; i++) {
            feedIdStr = [NSString stringWithFormat:@"social:%@",
                         [otherFriendShares objectAtIndex:i]];
            NSDictionary *feed = [appDelegate getFeed:feedIdStr];
            [self markStoryUnread:story feed:feed];
        }
    }
}

- (void)markStoryUnread:(NSDictionary *)story feed:(NSDictionary *)feed {
    NSString *storyHash = [story objectForKey:@"story_hash"];
    if (!storyHash.length) return;
    BOOL storyIsInActiveFeed = [self activeFeedStoryWithHash:storyHash] != nil;
    NSString *feedIdStr = [NSString stringWithFormat:@"%@", [feed objectForKey:@"id"]];
    if (!feed) {
        feedIdStr = @"0";
    }
        
    NSMutableDictionary *newStory = [story mutableCopy];
    [newStory setValue:[NSNumber numberWithInt:0] forKey:@"read_status"];
    
    if ([[appDelegate.activeStory objectForKey:@"story_hash"]
         isEqualToString:[newStory objectForKey:@"story_hash"]]) {
        appDelegate.activeStory = newStory;
    }
    
    // make the story as read in self.activeFeedStories
    NSString *newStoryIdStr = [NSString stringWithFormat:@"%@", [newStory valueForKey:@"story_hash"]];
    if (storyIsInActiveFeed) [self replaceStory:newStory withId:newStoryIdStr];
    if (appDelegate.activeUsername.length) [StoryFirstPageCache.shared recordStory:newStory fields:@[@"read_status"] account:appDelegate.activeUsername host:appDelegate.url];


    [appDelegate.recentlyReadStories removeObjectForKey:storyHash];
    // If not a feed, then don't bother updating local feed.
    if (!feed) return;
    
    if (storyIsInActiveFeed) self.visibleUnreadCount += 1;
    //    if ([self.recentlyReadFeeds containsObject:[newStory objectForKey:@"story_feed_id"]]) {
    [appDelegate.recentlyReadFeeds removeObject:[newStory objectForKey:@"story_feed_id"]];
    //    }
    
    NSDictionary *unreadCounts = [appDelegate.dictUnreadCounts objectForKey:feedIdStr];
    NSMutableDictionary *newUnreadCounts = [unreadCounts mutableCopy];
    NSInteger score = [NewsBlurAppDelegate computeStoryScore:[story objectForKey:@"intelligence"]];
    if (score > 0) {
        int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ps"] intValue] + 1);
        [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ps"];
    } else if (score == 0) {
        int unreads = MAX(0, [[newUnreadCounts objectForKey:@"nt"] intValue] + 1);
        [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"nt"];
    } else if (score < 0) {
        int unreads = MAX(0, [[newUnreadCounts objectForKey:@"ng"] intValue] + 1);
        [newUnreadCounts setValue:[NSNumber numberWithInt:unreads] forKey:@"ng"];
    }
    if (newUnreadCounts) {
        [appDelegate.dictUnreadCounts setObject:newUnreadCounts forKey:feedIdStr];

        dispatch_async([StoriesCollection readStateDatabaseQueue], ^(void) {
            [self.appDelegate.database inTransaction:^(FMDatabase *db, BOOL *rollback) {
                NSString *storyHash = [newStory objectForKey:@"story_hash"];
                [db executeUpdate:@"UPDATE stories SET story_json = ? WHERE story_hash = ?",
                 [[StoryFirstPageCache publicStory:newStory] JSONRepresentation],
                 storyHash];
                [db executeUpdate:@"INSERT INTO unread_hashes "
                 "(story_hash, story_feed_id, story_timestamp) VALUES (?, ?, ?)",
                 storyHash, feedIdStr, [newStory objectForKey:@"story_timestamp"]];
                [db executeUpdate:@"UPDATE unread_counts SET ps = ?, nt = ?, ng = ? WHERE feed_id = ?",
                 [newUnreadCounts objectForKey:@"ps"],
                 [newUnreadCounts objectForKey:@"nt"],
                 [newUnreadCounts objectForKey:@"ng"],
                 feedIdStr];
            }];
        });
    }
    [appDelegate finishMarkAsUnread:story];
}

#pragma mark - Saved Stories

- (void)toggleStorySaved {
    [self toggleStorySaved:appDelegate.activeStory];
}

- (BOOL)toggleStorySaved:(NSDictionary *)story {
    BOOL isSaved = [[story objectForKey:@"starred"] boolValue];
    
    if (isSaved) {
        story = [self markStory:story asSaved:NO];
        [self syncStoryAsUnsaved:story];
    } else {
        story = [self markStory:story asSaved:YES];
        [self syncStoryAsSaved:story];
    }
    
    return !isSaved;
}

- (NSDictionary *)markStory:(NSDictionary *)story asSaved:(BOOL)saved {
    return [self markStory:story asSaved:saved forceUpdate:NO];
}
    
- (NSDictionary *)markStory:(NSDictionary *)story asSaved:(BOOL)saved forceUpdate:(BOOL)forceUpdate {
    BOOL firstSaved = NO;
    NSMutableDictionary *newStory = [story mutableCopy];
    BOOL isSaved = [[story objectForKey:@"starred"] boolValue];
    if (isSaved == saved && !forceUpdate) {
        return newStory;
    }
    [newStory setValue:[NSNumber numberWithBool:saved] forKey:@"starred"];
    if (saved && ![newStory objectForKey:@"starred_date"]) {
        [newStory setObject:[Utilities formatLongDateFromTimestamp:0] forKey:@"starred_date"];
        appDelegate.savedStoriesCount += 1;
        firstSaved = YES;
    } else if (!saved) {
        [newStory removeObjectForKey:@"starred_date"];
        [newStory removeObjectForKey:@"highlights"];
        appDelegate.savedStoriesCount -= 1;
    }
    
    if ([[newStory objectForKey:@"story_hash"]
         isEqualToString:[appDelegate.activeStory objectForKey:@"story_hash"]]) {
        appDelegate.activeStory = newStory;
    }
    
    // Add folder tags if no user tags
    if (![story objectForKey:@"user_tags"]) {
        NSArray *parentFolders = [appDelegate parentFoldersForFeed:[story objectForKey:@"story_feed_id"]];
        NSLog(@"Saving in folders: %@", parentFolders);
        [newStory setObject:parentFolders forKey:@"user_tags"];
    }

    // Fake increased count on saved tags if saving for the first time,
    // will be recounted when save request returns
    if (firstSaved) {
        for (NSString *userTag in [newStory objectForKey:@"user_tags"]) {
            [appDelegate adjustSavedStoryCount:userTag direction:(saved ? 1 : -1)];
        }
    }

    // make the story as read in self.activeFeedStories
    NSString *newStoryIdStr = [NSString stringWithFormat:@"%@", [newStory valueForKey:@"story_hash"]];
    [self replaceStory:newStory withId:newStoryIdStr];
    if (appDelegate.activeUsername.length) [StoryFirstPageCache.shared recordStory:newStory fields:@[@"starred", @"starred_date", @"user_tags", @"highlights"] account:appDelegate.activeUsername host:appDelegate.url];
    id savedHash = [newStory objectForKey:@"story_hash"];
    if ([savedHash isKindOfClass:[NSString class]]) {
        [[TimelessReadsStore shared] recordSaved:saved forStoryHash:savedHash appDelegate:self.appDelegate];
    }

    
    return newStory;
}

- (NSDictionary *)updateStoryHighlights:(NSArray<NSString *> *)highlights forStory:(NSDictionary *)story {
    if (!story) return nil;
    NSMutableArray<NSString *> *cleanHighlights = [NSMutableArray array];
    for (id item in highlights) {
        if ([item isKindOfClass:[NSString class]] && [(NSString *)item length] > 0) {
            [cleanHighlights addObject:item];
        }
    }
    NSMutableDictionary *updated = [story mutableCopy];
    [updated setObject:cleanHighlights forKey:@"highlights"];
    NSDictionary *savedStory = [self markStory:updated asSaved:YES forceUpdate:YES];
    [self syncStoryAsSaved:savedStory];
    return savedStory;
}

- (void)syncStoryAsSaved:(NSDictionary *)story {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_as_starred",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *storyHash = [story objectForKey:@"story_hash"];
    NSString *storyFeedId = [story objectForKey:@"story_feed_id"];
    NSMutableArray *tags = [NSMutableArray array];
    for (NSString *userTag in [story objectForKey:@"user_tags"]) {
        [tags addObject:userTag];
    }
    NSMutableArray *highlights = [NSMutableArray array];
    id rawHighlights = [story objectForKey:@"highlights"];
    if ([rawHighlights isKindOfClass:[NSArray class]]) {
        for (id highlight in rawHighlights) {
            if ([highlight isKindOfClass:[NSString class]] && [(NSString *)highlight length] > 0) {
                [highlights addObject:highlight];
            }
        }
    }
    
    if (storyHash == nil || storyFeedId == nil || tags == nil) {
        return;
    }
    
    [params setObject:storyHash forKey:@"story_id"];
    [params setObject:storyFeedId forKey:@"feed_id"];
    [params setObject:tags forKey:@"user_tags"];
    if (highlights.count > 0) {
        [params setObject:highlights forKey:@"highlights"];
    }
    id userNotes = [story objectForKey:@"user_notes"];
    if ([userNotes isKindOfClass:[NSString class]] && [(NSString *)userNotes length] > 0) {
        [params setObject:userNotes forKey:@"user_notes"];
    }
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishMarkAsSaved:responseObject withParams:params];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self.appDelegate queueSavedStory:story];
    }];
}

- (void)finishMarkAsSaved:(NSDictionary *)results withParams:(NSDictionary *)params {
    [self updateSavedStoryCounts:results withParams:params];
    
    [self.appDelegate finishMarkAsSaved:params];
}

- (void)updateSavedStoryCounts:(NSDictionary *)results withParams:(NSDictionary *)params {
    NSArray *savedStories = [self.appDelegate updateStarredStoryCounts:results];
    NSMutableDictionary *allFolders = [self.appDelegate.dictFolders mutableCopy];
    [allFolders setValue:savedStories forKey:@"saved_stories"];
    self.appDelegate.dictFolders = allFolders;
    [self.appDelegate.feedsViewController reloadFeedTitlesTable];
}

- (void)syncStoryAsUnsaved:(NSDictionary *)story {
    NSString *urlString = [NSString stringWithFormat:@"%@/reader/mark_story_as_unstarred",
                           self.appDelegate.url];
    NSMutableDictionary *params = [NSMutableDictionary dictionary];
    NSString *storyHash = [story objectForKey:@"story_hash"];
    NSString *storyFeedId = [story objectForKey:@"story_feed_id"];
    
    [params setObject:storyHash forKey:@"story_id"];
    [params setObject:storyFeedId forKey:@"feed_id"];
    
    [self.appDelegate POST:urlString parameters:params success:^(NSURLSessionDataTask * _Nonnull task, id  _Nullable responseObject) {
        [self finishMarkAsUnsaved:responseObject withParams:params];
    } failure:^(NSURLSessionDataTask * _Nullable task, NSError * _Nonnull error) {
        [self.appDelegate queueSavedStory:story];
    }];
}

- (void)finishMarkAsUnsaved:(NSDictionary *)results withParams:(NSDictionary *)params {
    [self updateSavedStoryCounts:results withParams:params];
    [self.appDelegate finishMarkAsUnsaved:params];
}

- (void)failedMarkAsUnsaved:(NSDictionary *)params {
    NSString *storyFeedId = [params objectForKey:@"story_feed_id"];
    NSString *storyHash = [params objectForKey:@"story_hash"];
    BOOL dequeued = [self.appDelegate dequeueReadStoryHash:storyHash inFeed:storyFeedId];
    dispatch_async(dispatch_get_main_queue(), ^{
        if (!dequeued) {
            // Offline means can't unsave a story unless it was saved while offline.
            NSDictionary *story = [self.appDelegate getStory:storyHash];
            
            if (story) {
                [self markStory:story asSaved:NO];
                [self.appDelegate failedMarkAsUnsaved:params];
            }
        } else {
            // Offline but saved story while offline, so it never touched the server.
            [self.appDelegate.unsavedStoryHashes setObject:[NSNumber numberWithBool:YES] forKey:storyHash];
        }
    });
}

@end
