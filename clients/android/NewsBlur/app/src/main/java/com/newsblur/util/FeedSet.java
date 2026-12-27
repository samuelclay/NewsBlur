package com.newsblur.util;

import androidx.annotation.Nullable;

import java.io.Serializable;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

import com.newsblur.database.DatabaseConstants;
import com.newsblur.network.APIConstants;

/**
 * A subset of one, several, or all NewsBlur feeds or social feeds.  Used to encapsulate the
 * complexity of the fact that social feeds are special and requesting a river of feeds is not
 * the same as requesting one or more individual feeds.
 */
@SuppressWarnings("serial")
public class FeedSet implements Serializable {

    private static final long serialVersionUID = 0L;
    public static final String TRENDING_WELL_READ = "well_read";
    public static final String TRENDING_LONG_READS = "long_reads";
    public static final String TRENDING_GOOD_READS = "good_reads";
    public static final String TRENDING_TIMELESS_READS = "timeless_reads";

    private Set<String> feeds;
    /** Mapping of social feed IDs to usernames. */
    private Map<String,String> socialFeeds;
    private Set<String> savedTags;
    private boolean isAllHighlights;
    private boolean isAllRead;
    private boolean isGlobalShared;
    private boolean isInfrequent;
    private boolean isDailyBriefing;
    private boolean isForWidget;
    private String trendingType;
    private String timelessThemeSlug;

    private String folderName;
    private String searchQuery;
    private String searchFeedId;
    private boolean isFilterSaved = false;
    private boolean muted = false;
    private StateFilter stateFilterOverride;
    private ReadFilter readFilterOverride;

    private FeedSet() {
        // must use factory methods
    }

    /**
     * Convenience constructor for a single feed.
     */
    public static FeedSet singleFeed(String feedId) {
        FeedSet fs = new FeedSet();
        fs.feeds = new HashSet<String>(1);
        fs.feeds.add(feedId);
        fs.feeds = Collections.unmodifiableSet(fs.feeds);
        return fs;
    }

    /**
     * Convenience constructor for a single social feed.
     */
    public static FeedSet singleSocialFeed(String userId, String username) {
        FeedSet fs = new FeedSet();
        fs.socialFeeds = new HashMap<String,String>(1);
        fs.socialFeeds.put(userId, username);
        return fs;
    }

    /**
     * Convenience constructor for multiple social feeds with IDs but no usernames. Useful
     * for local operations only.
     */
    public static FeedSet multipleSocialFeeds(Set<String> userIds) {
        FeedSet fs = new FeedSet();
        fs.socialFeeds = new HashMap<String,String>(userIds.size());
        for (String id : userIds) {
            fs.socialFeeds.put(id, "");
        }
        return fs;
    }

    /** 
     * Convenience constructor for all (non-social) feeds.
     */
    public static FeedSet allFeeds() {
        FeedSet fs = new FeedSet();
        fs.feeds = Collections.emptySet();
        return fs;
    }

    /** 
     * Convenience constructor for the meta-feed for stories from feeds that publish infrequently.
     */
    public static FeedSet infrequentFeeds() {
        FeedSet fs = new FeedSet();
        fs.isInfrequent = true;
        return fs;
    }

    /**
     * Convenience constructor for the Daily Briefing pseudo-feed.
     */
    public static FeedSet dailyBriefing() {
        FeedSet fs = new FeedSet();
        fs.isDailyBriefing = true;
        return fs;
    }

    /**
     * Convenience constructor for permanent trending story pseudo-feeds.
     */
    public static FeedSet trendingStories(String trendingType) {
        FeedSet fs = new FeedSet();
        fs.trendingType = trendingType;
        return fs;
    }

    public static FeedSet widelyReadStories() {
        return trendingStories(TRENDING_WELL_READ);
    }

    public static FeedSet longReads() {
        return trendingStories(TRENDING_LONG_READS);
    }

    public static FeedSet goodReads() {
        return trendingStories(TRENDING_GOOD_READS);
    }

    public static FeedSet timelessReads() {
        return trendingStories(TRENDING_TIMELESS_READS);
    }

    public static FeedSet timelessTheme(@Nullable String themeSlug) {
        FeedSet fs = trendingStories(TRENDING_TIMELESS_READS);
        fs.timelessThemeSlug = (themeSlug != null && !themeSlug.isEmpty()) ? themeSlug : null;
        return fs;
    }

    /**
     * Convenience constructor for read stories meta-feed.
     */
    public static FeedSet allRead() {
        FeedSet fs = new FeedSet();
        fs.isAllRead = true;
        return fs;
    }

    /**
     * Convenience constructor for saved stories feed.
     */
    public static FeedSet allSaved() {
        FeedSet fs = new FeedSet();
        fs.savedTags = Collections.emptySet();
        return fs;
    }

    /**
     * Convenience constructor for saved stories with highlights.
     */
    public static FeedSet allHighlights() {
        FeedSet fs = new FeedSet();
        fs.isAllHighlights = true;
        return fs;
    }

    /**
     * Convenience constructor for a single saved tag.
     */
    public static FeedSet singleSavedTag(String tag) {
        FeedSet fs = new FeedSet();
        fs.savedTags = new HashSet<>(1);
        fs.savedTags.add(tag);
        fs.savedTags = Collections.unmodifiableSet(fs.savedTags);
        return fs;
    }

    /**
     * Convenience constructor for a single saved search.
     */
    public static FeedSet singleSavedSearch(String feedId, String searchQuery) {
        FeedSet fs = new FeedSet();
        fs.searchQuery = searchQuery;
        fs.searchFeedId = feedId;
        return fs;
    }

    /**
     * Convenience constructor for global shared stories feed.
     */
    public static FeedSet globalShared() {
        FeedSet fs = new FeedSet();
        fs.isGlobalShared = true;
        return fs;
    }

    /** 
     * Convenience constructor for all shared/social feeds.
     */
    public static FeedSet allSocialFeeds() {
        FeedSet fs = new FeedSet();
        fs.socialFeeds = Collections.emptyMap();
        return fs;
    }

    /**
     * Convenience constructor for widget feed.
     */
    public static FeedSet widgetFeeds(@Nullable Set<String> feedIds){
        FeedSet fs = new FeedSet();
        fs.isForWidget = true;
        if (feedIds != null) {
            fs.feeds = new HashSet<>(feedIds.size());
            fs.feeds.addAll(feedIds);
            fs.feeds = Collections.unmodifiableSet(fs.feeds);
        } else {
            fs.feeds = Collections.emptySet();
        }
        return fs;
    }

    /** 
     * Convenience constructor for a folder.
     */
    public static FeedSet folder(String folderName, Set<String> feedIds) {
        FeedSet fs = new FeedSet();
        fs.feeds = Collections.unmodifiableSet(feedIds);
        fs.setFolderName(folderName);
        return fs;
    }

    /**
     * Gets a single feed ID iff there is only one or null otherwise.
     */
    public String getSingleFeed() {
        if (folderName != null) return null;
        if (feeds != null && feeds.size() == 1) return feeds.iterator().next(); else return null;
    }

    /**
     * Gets a set of feed IDs iff there are multiples or null otherwise.
     */
    public Set<String> getMultipleFeeds() {
        if (feeds != null && ((feeds.size() > 1) || (folderName != null))) return feeds; else return null;
    }

    /**
     * Gets a set of all feed IDs if there are any or null otherwise.
     */
    public Set<String> getAllFeeds() {
        if (feeds != null) return feeds; else return null;
    }

    /**
     * Gets a single social feed ID and username iff there is only one or null otherwise.
     */
    public Map.Entry<String,String> getSingleSocialFeed() {
        if (socialFeeds != null && socialFeeds.size() == 1) return socialFeeds.entrySet().iterator().next(); else return null;
    }

    /**
     * Gets a set of social feed IDs and usernames iff there are multiples or null otherwise.
     */
    public Map<String,String> getMultipleSocialFeeds() {
        if (socialFeeds != null && socialFeeds.size() > 1) return socialFeeds; else return null;
    }

    public boolean isAllNormal() {
        return ((feeds != null) && (feeds.size() < 1));
    }

    public boolean isAllSocial() {
        return ((socialFeeds != null) && (socialFeeds.size() < 1));
    }

    public boolean isInfrequent() {
        return this.isInfrequent;
    }

    public boolean isDailyBriefing() {
        return this.isDailyBriefing;
    }

    public boolean isTrending() {
        return this.trendingType != null;
    }

    public boolean isWidelyReadStories() {
        return TRENDING_WELL_READ.equals(this.trendingType);
    }

    public boolean isLongReads() {
        return TRENDING_LONG_READS.equals(this.trendingType);
    }

    public boolean isGoodReads() {
        return TRENDING_GOOD_READS.equals(this.trendingType);
    }

    public boolean isTimelessReads() {
        return TRENDING_TIMELESS_READS.equals(this.trendingType);
    }

    @Nullable
    public String getTimelessThemeSlug() {
        return this.timelessThemeSlug;
    }

    public String getTrendingType() {
        return this.trendingType;
    }

    public String getTrendingFeedId() {
        if (this.trendingType == null) return null;
        if (isTimelessReads() && this.timelessThemeSlug != null && !this.timelessThemeSlug.isEmpty()) {
            return "timeless:" + this.timelessThemeSlug;
        }
        return "trending:" + this.trendingType;
    }

    public String getTrendingPreferenceName() {
        if (isLongReads()) {
            return PrefConstants.LONG_READS_FOLDER_NAME;
        } else if (isGoodReads()) {
            return PrefConstants.GOOD_READS_FOLDER_NAME;
        } else if (isTimelessReads()) {
            return PrefConstants.TIMELESS_READS_FOLDER_NAME;
        } else {
            return PrefConstants.WIDELY_READ_STORIES_FOLDER_NAME;
        }
    }

    public boolean isAllRead() {
        return this.isAllRead;
    }

    public boolean isAllSaved() {
        return ((savedTags != null) && (savedTags.size() < 1));
    }

    public boolean isAllHighlights() {
        return this.isAllHighlights;
    }

    public boolean isUnfilteredSavedList() {
        return isAllSaved() && (searchQuery == null || searchQuery.isEmpty());
    }

    public boolean isSingleSavedTag() {
        return ((savedTags != null) && (savedTags.size() == 1));
    }

    public boolean isForWidget() {
        return this.isForWidget;
    }

    /**
     * Gets a single saved tag iff there is only one or null otherwise.
     */
    public String getSingleSavedTag() {
        if (folderName != null) return null;
        if (savedTags != null && savedTags.size() == 1) return savedTags.iterator().next(); else return null;
    }

    public boolean isSingleNormal() {
        return getSingleFeed() != null;
    }

    public boolean isSingleSocial() {
        return ((socialFeeds != null) && (socialFeeds.size() == 1));
    }

    public boolean isGlobalShared() {
        return this.isGlobalShared;
    }

    public boolean canMarkStoryRead() {
        return !isFilterSaved() && !isAllSaved() && !isAllHighlights() && getSingleSavedTag() == null && !isGlobalShared();
    }

    public void setFolderName(String folderName) {
        this.folderName = folderName;
    }

    public String getFolderName() {
        return this.folderName;
    }

    public boolean isFolder() {
        return (this.folderName != null);
    }

    public void setSearchQuery(String searchQuery) {
        this.searchQuery = searchQuery;
    }

    public String getSearchQuery() {
        return this.searchQuery;
    }

    public String getSearchFeedId() {
        return this.searchFeedId;
    }

    public void setFilterSaved(boolean isFilterSaved) {
        this.isFilterSaved = isFilterSaved;
    }

    public boolean isFilterSaved() {
        return this.isFilterSaved;
    }

    public void setMuted(boolean muted) {
        this.muted = muted;
    }

    public boolean isMuted() { return this.muted; }

    public void setStateFilterOverride(@Nullable StateFilter stateFilterOverride) {
        this.stateFilterOverride = stateFilterOverride;
    }

    @Nullable
    public StateFilter getStateFilterOverride() {
        return stateFilterOverride;
    }

    public void setReadFilterOverride(@Nullable ReadFilter readFilterOverride) {
        this.readFilterOverride = readFilterOverride;
    }

    @Nullable
    public ReadFilter getReadFilterOverride() {
        return readFilterOverride;
    }

    /**
     * Gets a flat set of feed IDs that can be passed to API calls that take raw numeric IDs or
     * social IDs prefixed with "social:". Returns an empty set for feed sets that don't track
     * unread counts or that are essentially "everything".
     */
    public Set<String> getFlatFeedIds() {
        Set<String> result = new HashSet<String>();
        if (feeds != null) {
            result.addAll(feeds);
        }
        if (socialFeeds != null) {
            for (Map.Entry<String,String> e : socialFeeds.entrySet()) {
                result.add(APIConstants.VALUE_PREFIX_SOCIAL + e.getKey());
            }
        }
        return result;
    }

    public String toCompactSerial() {
        return DatabaseConstants.JsonHelper.toJson(this);
    }

    public static FeedSet fromCompactSerial(String s) {
        FeedSet feedSet = DatabaseConstants.JsonHelper.fromJson(s, FeedSet.class);
        // FeedSet.java travels in reader Intents. Gson's map needs a private serialization hook
        // that R8 removes, so restore social feeds into a platform-serializable collection.
        if (feedSet != null && feedSet.socialFeeds != null) {
            feedSet.socialFeeds = new HashMap<>(feedSet.socialFeeds);
        }
        return feedSet;
    }

    @Override
    public boolean equals(Object o) {
        if (!( o instanceof FeedSet)) return false;
        FeedSet s = (FeedSet) o;

        if ( !FeedUtils.textUtilsEquals(searchQuery, s.searchQuery)) return false;
        if ( !FeedUtils.textUtilsEquals(folderName, s.folderName)) return false;
        if ( isFilterSaved != s.isFilterSaved ) return false;
        if ( stateFilterOverride != s.stateFilterOverride ) return false;
        if ( readFilterOverride != s.readFilterOverride ) return false;
        if ( isTrending() && s.isTrending() ) {
            return FeedUtils.textUtilsEquals(trendingType, s.trendingType) &&
                   FeedUtils.textUtilsEquals(timelessThemeSlug, s.timelessThemeSlug);
        }
        if ( (feeds != null) && (s.feeds != null) && s.feeds.equals(feeds) ) return true;
        if ( (socialFeeds != null) && (s.socialFeeds != null) && s.socialFeeds.equals(socialFeeds) ) return true;
        if ( (savedTags != null) && (s.savedTags != null) && s.savedTags.equals(savedTags) ) return true;
        if ( isAllHighlights && s.isAllHighlights ) return true;
        if ( isAllRead && s.isAllRead ) return true;
        if ( isGlobalShared && s.isGlobalShared ) return true;
        if ( isInfrequent && s.isInfrequent ) return true;
        if ( isDailyBriefing && s.isDailyBriefing ) return true;
        return false;
    }

    @Override
    public int hashCode() {
        int result = 17;
        if (isAllNormal()) result = 11;
        if (isAllSocial()) result = 12;
        if (isAllSaved()) result = 13;
        if (isAllHighlights) result = 20;
        if (isGlobalShared) result = 14;
        if (isAllRead) result = 15;
        if (isInfrequent) result = 16;
        if (isDailyBriefing) result = 18;
        if (trendingType != null) result = 19;
        if (feeds != null) result = 31 * result + feeds.hashCode();
        if (socialFeeds != null) result = 37 * result + socialFeeds.hashCode();
        if (folderName != null) result = 41 * result + folderName.hashCode();
        if (searchQuery != null) result = 43 * result + searchQuery.hashCode();
        if (savedTags != null) result = 53 * result + savedTags.hashCode();
        if (isFilterSaved) result = 59 * result;
        if (stateFilterOverride != null) result = 61 * result + stateFilterOverride.hashCode();
        if (readFilterOverride != null) result = 67 * result + readFilterOverride.hashCode();
        if (trendingType != null) result = 71 * result + trendingType.hashCode();
        if (timelessThemeSlug != null) result = 73 * result + timelessThemeSlug.hashCode();
        return result;
    }

}
