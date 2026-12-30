package com.newsblur.database;

import static com.newsblur.util.AppConstants.CLASSIFIERS_FEED_ID_PLACEHOLDER;
import static java.util.Collections.emptySet;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteDoneException;
import android.database.sqlite.SQLiteStatement;
import android.os.CancellationSignal;
import android.text.TextUtils;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.annotation.StringRes;

import com.newsblur.domain.Classifier;
import com.newsblur.domain.Comment;
import com.newsblur.domain.Feed;
import com.newsblur.domain.Folder;
import com.newsblur.domain.Reply;
import com.newsblur.domain.SocialFeed;
import com.newsblur.domain.StarredCount;
import com.newsblur.domain.Story;
import com.newsblur.domain.UserProfile;
import com.newsblur.network.domain.CommentResponse;
import com.newsblur.network.domain.StoriesResponse;
import com.newsblur.util.AppConstants;
import com.newsblur.util.CursorFilters;
import com.newsblur.util.FeedSet;
import com.newsblur.util.ReadFilter;
import com.newsblur.util.ReadingAction;
import com.newsblur.util.StateFilter;
import com.newsblur.util.StoryOrder;
import com.newsblur.util.CustomIconRenderer;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.Collection;
import java.util.Collections;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.BiPredicate;
import java.util.function.Predicate;

import com.newsblur.domain.CustomIcon;

/**
 * Utility class for executing DB operations on the local, private NB database.
 * It is the intent of this class to be the single location of SQL executed on
 * our DB, replacing the deprecated ContentProvider access pattern.
 */
public class BlurDatabaseHelper {

    // Removing the manual synchro will cause ANRs
    // because the db transactions are made on the main thread
    public final static Object RW_MUTEX = new Object();

    // Custom icons are stored in memory, refreshed with each sync
    private static volatile Map<String, CustomIcon> folderIcons = Collections.emptyMap();
    private static volatile Map<String, CustomIcon> feedIcons = Collections.emptyMap();

    private final Context context;
    private final BlurDatabase dbWrapper;
    private final SQLiteDatabase dbRO;
    private final SQLiteDatabase dbRW;

    // BlurDatabaseHelper.java lists the stories NewStoriesPill.kt added at the edge of the open list, whatever
    // their dates, until the reading session restarts and they fall back into date order.
    private final Set<String> pinnedSessionStoryHashes = new LinkedHashSet<>();

    // BlurDatabaseHelper.java bumps this when the reading session is cleared, moves to another list (a switch or a
    // reload) or the account's tables are dropped, never while a page of the same session loads, so a delayed
    // NewStoriesPill.kt tap can't change another session.
    private final java.util.concurrent.atomic.AtomicLong readingSessionVersion = new java.util.concurrent.atomic.AtomicLong();

    /** The reading session's version; check it under RW_MUTEX, which every session change takes. */
    public long getReadingSessionVersion() {
        return readingSessionVersion.get();
    }

    public BlurDatabaseHelper(Context context) {
        com.newsblur.util.Log.d(this.getClass().getName(), "new DB conn requested");
        this.context = context;
        synchronized (RW_MUTEX) {
            dbWrapper = new BlurDatabase(context);
            dbRW = dbWrapper.getRW();
            dbRO = dbWrapper.getRO();
        }
        // Load custom icons from SQLite if not already in memory
        if (folderIcons.isEmpty() && feedIcons.isEmpty()) {
            loadCustomIconsFromDb();
        }
    }

    public String getString(@StringRes int resId) {
        return context.getString(resId);
    }

    public void close() {
        // when asked to close, do so via an AsyncTask. This is so that (since becoming serial in android 4.0)
        // the closure will happen after other async tasks are done using the conn
        ExecutorService executorService = Executors.newSingleThreadExecutor();
        executorService.execute(() -> {
            synchronized (RW_MUTEX) {
                dbWrapper.close();
            }
        });
        executorService.shutdown();
    }

    /**
     * Set custom folder icons from API response and persist to SQLite.
     */
    public void setFolderIcons(@Nullable Map<String, CustomIcon> icons) {
        folderIcons = icons != null ? new HashMap<>(icons) : Collections.emptyMap();
        saveCustomIconsToDb(folderIcons, false);
    }

    /**
     * Set custom feed icons from API response and persist to SQLite.
     */
    public void setFeedIcons(@Nullable Map<String, CustomIcon> icons) {
        feedIcons = icons != null ? new HashMap<>(icons) : Collections.emptyMap();
        saveCustomIconsToDb(feedIcons, true);
    }

    /**
     * Get custom icon for a folder, or null if none set.
     */
    @Nullable
    public static CustomIcon getFolderIcon(String folderName) {
        CustomIcon icon = folderIcons.get(folderName);
        return icon != null ? icon : folderIcons.get(com.newsblur.network.FolderPath.serverName(folderName));
    }

    /**
     * Get custom icon for a feed, or null if none set.
     */
    @Nullable
    public static CustomIcon getFeedIcon(String feedId) {
        return feedIcons.get(feedId);
    }

    /**
     * Clear all custom icons from memory and SQLite (e.g., on logout).
     */
    public void clearCustomIcons() {
        resetCustomIcons();
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.CUSTOM_ICON_TABLE, null, null);
        }
    }

    private static void resetCustomIcons() {
        folderIcons = Collections.emptyMap();
        feedIcons = Collections.emptyMap();
        CustomIconRenderer.clearCache();
    }

    /**
     * Load custom icons from SQLite into memory.
     */
    private void loadCustomIconsFromDb() {
        Map<String, CustomIcon> loadedFolderIcons = new HashMap<>();
        Map<String, CustomIcon> loadedFeedIcons = new HashMap<>();

        synchronized (RW_MUTEX) {
            try (Cursor cursor = dbRO.query(
                DatabaseConstants.CUSTOM_ICON_TABLE,
                null, null, null, null, null, null
            )) {
                while (cursor.moveToNext()) {
                    String iconId = cursor.getString(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_ID));
                    int isFeed = cursor.getInt(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_IS_FEED));
                    String iconType = cursor.getString(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_TYPE));
                    String iconData = cursor.getString(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_DATA));
                    String iconColor = cursor.getString(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_COLOR));
                    String iconSet = cursor.getString(cursor.getColumnIndexOrThrow(DatabaseConstants.CUSTOM_ICON_SET));

                    CustomIcon icon = new CustomIcon();
                    icon.iconType = iconType;
                    icon.iconData = iconData;
                    icon.iconColor = iconColor;
                    icon.iconSet = iconSet;

                    if (isFeed == 1) {
                        loadedFeedIcons.put(iconId, icon);
                    } else {
                        loadedFolderIcons.put(iconId, icon);
                    }
                }
            }
        }

        folderIcons = loadedFolderIcons;
        feedIcons = loadedFeedIcons;
    }

    /**
     * Save custom icons to SQLite.
     */
    private void saveCustomIconsToDb(Map<String, CustomIcon> icons, boolean isFeed) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                // Delete existing icons of this type
                dbRW.delete(
                    DatabaseConstants.CUSTOM_ICON_TABLE,
                    DatabaseConstants.CUSTOM_ICON_IS_FEED + " = ?",
                    new String[]{isFeed ? "1" : "0"}
                );

                // Insert new icons
                for (Map.Entry<String, CustomIcon> entry : icons.entrySet()) {
                    ContentValues values = new ContentValues();
                    values.put(DatabaseConstants.CUSTOM_ICON_ID, entry.getKey());
                    values.put(DatabaseConstants.CUSTOM_ICON_IS_FEED, isFeed ? 1 : 0);
                    values.put(DatabaseConstants.CUSTOM_ICON_TYPE, entry.getValue().iconType);
                    values.put(DatabaseConstants.CUSTOM_ICON_DATA, entry.getValue().iconData);
                    values.put(DatabaseConstants.CUSTOM_ICON_COLOR, entry.getValue().iconColor);
                    values.put(DatabaseConstants.CUSTOM_ICON_SET, entry.getValue().iconSet);
                    dbRW.insert(DatabaseConstants.CUSTOM_ICON_TABLE, null, values);
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void dropAndRecreateTables() {
        com.newsblur.util.Log.i(this.getClass().getName(), "dropping and recreating all tables . . .");
        synchronized (RW_MUTEX) {
            readingSessionVersion.incrementAndGet();
            resetCustomIcons();
            com.newsblur.team.TeamStateStore.clear();
            com.newsblur.team.TeamMarkNotices.clear();
            com.newsblur.relevance.RelevanceLists.clear();
            dbWrapper.dropAndRecreateTables();
        }
        com.newsblur.viewModel.AllFoldersViewModel.forgetLastPublished();
        com.newsblur.util.Log.i(this.getClass().getName(), ". . . tables recreated.");
    }

    @NonNull
    public Set<String> getAllFeeds() {
        return getAllFeeds(false);
    }

    @NonNull
    private Set<String> getAllFeeds(boolean activeOnly) {
        String q1 = "SELECT " + DatabaseConstants.FEED_ID +
                " FROM " + DatabaseConstants.FEED_TABLE;
        if (activeOnly) {
            q1 = q1 + " WHERE " + DatabaseConstants.FEED_ACTIVE + " = 1";
        }
        Cursor c = dbRO.rawQuery(q1, null);
        LinkedHashSet<String> feedIds = new LinkedHashSet<>();
        while (c.moveToNext()) {
            feedIds.add(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.FEED_ID)));
        }
        c.close();
        return feedIds;
    }

    @NonNull
    public Set<String> getAllActiveFeeds() {
        return getAllFeeds(true);
    }

    @NonNull
    public List<String> getAllSocialFeeds() {
        String q1 = "SELECT " + DatabaseConstants.SOCIAL_FEED_ID +
                " FROM " + DatabaseConstants.SOCIALFEED_TABLE;
        Cursor c = dbRO.rawQuery(q1, null);
        List<String> feedIds = new ArrayList<>();
        while (c.moveToNext()) {
            feedIds.add(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.SOCIAL_FEED_ID)));
        }
        c.close();
        return feedIds;
    }

    /**
     * Clean up stories from more than a month ago. This is the oldest an unread can be,
     * and a good cutoff point for what it is sane for us to store for users that ask
     * us to keep a copy of read stories.  This is necessary primarily to catch any
     * stories that get missed by cleanupReadStories() because their read state might
     * not have been correctly resolved and they get orphaned in the DB.
     */
    public void cleanupVeryOldStories() {
        Calendar cutoffDate = Calendar.getInstance();
        cutoffDate.add(Calendar.MONTH, -1);
        synchronized (RW_MUTEX) {
            int count = dbRW.delete(DatabaseConstants.STORY_TABLE,
                    DatabaseConstants.STORY_TIMESTAMP + " < ?" +
                            " AND " + DatabaseConstants.STORY_TEXT_STORY_HASH + " NOT IN " +
                            "( SELECT " + DatabaseConstants.READING_SESSION_STORY_HASH + " FROM " + DatabaseConstants.READING_SESSION_TABLE + ")",
                    new String[]{Long.toString(cutoffDate.getTime().getTime())});
            com.newsblur.util.Log.d(this, "cleaned up ancient stories: " + count);
            new ClusterReadStore(dbRW).cleanup();
        }
    }

    /**
     * Clean up stories that have already been read, unless they are being actively
     * displayed to the user.
     */
    public void cleanupReadStories() {
        synchronized (RW_MUTEX) {
            int count = dbRW.delete(DatabaseConstants.STORY_TABLE,
                    DatabaseConstants.STORY_READ + " = 1" +
                            " AND " + DatabaseConstants.STORY_TEXT_STORY_HASH + " NOT IN " +
                            "( SELECT " + DatabaseConstants.READING_SESSION_STORY_HASH + " FROM " + DatabaseConstants.READING_SESSION_TABLE + ")",
                    null);
            com.newsblur.util.Log.d(this, "cleaned up read stories: " + count);
            new ClusterReadStore(dbRW).cleanup();
        }
    }

    public void cleanupStoryText() {
        String q = "DELETE FROM " + DatabaseConstants.STORY_TEXT_TABLE +
                " WHERE " + DatabaseConstants.STORY_TEXT_STORY_HASH + " NOT IN " +
                "( SELECT " + DatabaseConstants.STORY_HASH + " FROM " + DatabaseConstants.STORY_TABLE +
                ")";
        synchronized (RW_MUTEX) {
            dbRW.execSQL(q);
        }
    }

    public void vacuum() {
        synchronized (RW_MUTEX) {
            dbRW.execSQL("VACUUM");
        }
    }

    public void deleteFeed(@Nullable String feedId) {
        String[] selArgs = new String[]{feedId};
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.FEED_TABLE, DatabaseConstants.FEED_ID + " = ?", selArgs);
            dbRW.delete(DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_FEED_ID + " = ?", selArgs);
            new ClusterReadStore(dbRW).cleanup();
        }
    }

    public void deleteSocialFeed(@Nullable String userId) {
        String[] selArgs = new String[]{userId};
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.SOCIALFEED_TABLE, DatabaseConstants.SOCIAL_FEED_ID + " = ?", selArgs);
            dbRW.delete(DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_FEED_ID + " = ?", selArgs);
            dbRW.delete(DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE, DatabaseConstants.SOCIALFEED_STORY_USER_ID + " = ?", selArgs);
            new ClusterReadStore(dbRW).cleanup();
        }
    }

    public void deleteSavedSearch(@Nullable String feedId, @Nullable String query) {
        dbRW.delete(
                DatabaseConstants.SAVED_SEARCH_TABLE,
                DatabaseConstants.SAVED_SEARCH_FEED_ID + " = ? AND " + DatabaseConstants.SAVED_SEARCH_QUERY + " = ?",
                new String[]{feedId, query});

    }

    public void deleteStories() {
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.STORY_TABLE, null, null);
            dbRW.delete(DatabaseConstants.STORY_TEXT_TABLE, null, null);
            new ClusterReadStore(dbRW).cleanup();
        }
        vacuum();
    }

    private static final int FEED_QUERY_BATCH_SIZE = 500;

    @Nullable
    public Feed getFeed(@Nullable String feedId) {
        if (feedId == null) return null;
        Cursor c = dbRO.query(DatabaseConstants.FEED_TABLE, null, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId}, null, null, null, "1");
        Feed result = null;
        while (c.moveToNext()) {
            result = Feed.fromCursor(c);
        }
        c.close();
        return result;
    }

    /**
     * BlurDatabaseHelper.java fetches each requested feed's link (or address fallback) in batched
     * parameterized IN queries so StoryViewAdapter.kt avoids one lookup per distinct site in Terminal.
     */
    @NonNull
    public Map<String, String> getFeedLinks(@NonNull Collection<String> feedIds) {
        if (feedIds.isEmpty()) return Collections.emptyMap();
        List<String> ids = new ArrayList<>(feedIds.size());
        for (String feedId : feedIds) {
            if (feedId != null && !feedId.isEmpty()) {
                ids.add(feedId);
            }
        }
        if (ids.isEmpty()) return Collections.emptyMap();
        Map<String, String> result = new HashMap<>(ids.size());
        String[] columns = new String[]{
                DatabaseConstants.FEED_ID,
                DatabaseConstants.FEED_LINK,
                DatabaseConstants.FEED_ADDRESS
        };
        for (int start = 0; start < ids.size(); start += FEED_QUERY_BATCH_SIZE) {
            int end = Math.min(start + FEED_QUERY_BATCH_SIZE, ids.size());
            int count = end - start;
            String[] args = new String[count];
            StringBuilder placeholders = new StringBuilder(count * 2 - 1);
            for (int i = 0; i < count; i++) {
                if (i > 0) placeholders.append(',');
                placeholders.append('?');
                args[i] = ids.get(start + i);
            }
            String selection = DatabaseConstants.FEED_ID + " IN (" + placeholders + ")";
            Cursor c = dbRO.query(DatabaseConstants.FEED_TABLE, columns, selection, args, null, null, null);
            try {
                while (c.moveToNext()) {
                    String id = c.getString(0);
                    String link = c.getString(1);
                    String address = c.getString(2);
                    if (id != null) {
                        result.put(id, (link != null && !link.isEmpty()) ? link : (address != null ? address : ""));
                    }
                }
            } finally {
                closeQuietly(c);
            }
        }
        return result;
    }

    public void updateFeed(@NonNull Feed feed) {
        synchronized (RW_MUTEX) {
            dbRW.insertWithOnConflict(DatabaseConstants.FEED_TABLE, null, feed.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    private void bulkInsertValues(@NonNull String table, @NonNull List<ContentValues> valuesList) {
        if (valuesList.size() < 1) return;
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                for (ContentValues values : valuesList) {
                    dbRW.insertWithOnConflict(table, null, values, SQLiteDatabase.CONFLICT_REPLACE);
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    // just like bulkInsertValues, but leaves sync/transactioning to the caller
    private void bulkInsertValuesExtSync(@NonNull String table, @NonNull List<ContentValues> valuesList) {
        if (valuesList.size() < 1) return;
        for (ContentValues values : valuesList) {
            dbRW.insertWithOnConflict(table, null, values, SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    public void setFeedsFolders(@NonNull List<ContentValues> folderValues,
                                @NonNull List<ContentValues> feedValues,
                                @NonNull List<ContentValues> socialFeedValues,
                                @NonNull List<ContentValues> starredCountValues,
                                @NonNull List<ContentValues> savedSearchValues) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                dbRW.delete(DatabaseConstants.FEED_TABLE, null, null);
                dbRW.delete(DatabaseConstants.FOLDER_TABLE, null, null);
                dbRW.delete(DatabaseConstants.SOCIALFEED_TABLE, null, null);
                dbRW.delete(DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE, null, null);
                dbRW.delete(DatabaseConstants.COMMENT_TABLE, null, null);
                dbRW.delete(DatabaseConstants.REPLY_TABLE, null, null);
                dbRW.delete(DatabaseConstants.STARREDCOUNTS_TABLE, null, null);
                dbRW.delete(DatabaseConstants.SAVED_SEARCH_TABLE, null, null);
                bulkInsertValuesExtSync(DatabaseConstants.FOLDER_TABLE, folderValues);
                bulkInsertValuesExtSync(DatabaseConstants.FEED_TABLE, feedValues);
                bulkInsertValuesExtSync(DatabaseConstants.SOCIALFEED_TABLE, socialFeedValues);
                bulkInsertValuesExtSync(DatabaseConstants.STARREDCOUNTS_TABLE, starredCountValues);
                bulkInsertValuesExtSync(DatabaseConstants.SAVED_SEARCH_TABLE, savedSearchValues);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    /**
     * The feed list's team keys as TeamState.kt keeps them, or null to forget them (TeamStateStore.kt), in the
     * sync_metadata table, so the team's folders read offline.
     */
    public void setTeamStateJson(@Nullable String json) {
        synchronized (RW_MUTEX) {
            if (json == null) {
                dbRW.delete(DatabaseConstants.SYNC_METADATA_TABLE, DatabaseConstants.SYNC_METADATA_KEY + " = ?",
                        new String[]{DatabaseConstants.SYNC_METADATA_KEY_TEAM_STATE});
                return;
            }
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.SYNC_METADATA_KEY, DatabaseConstants.SYNC_METADATA_KEY_TEAM_STATE);
            values.put(DatabaseConstants.SYNC_METADATA_VALUE, json);
            dbRW.insertWithOnConflict(DatabaseConstants.SYNC_METADATA_TABLE, null, values, SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    @Nullable
    public String getTeamStateJson() {
        try (Cursor c = dbRO.query(DatabaseConstants.SYNC_METADATA_TABLE, new String[]{DatabaseConstants.SYNC_METADATA_VALUE},
                DatabaseConstants.SYNC_METADATA_KEY + " = ?", new String[]{DatabaseConstants.SYNC_METADATA_KEY_TEAM_STATE},
                null, null, null, "1")) {
            return c.moveToFirst() ? c.getString(0) : null;
        }
    }

    /**
     * A teammate, or this person on another device, read these team stories at this Unix time (the realtime team:read
     * message, RealtimeUpdates.kt). Each stored copy that is a team story lists them as a reader, keeping an earlier
     * read of theirs (TeamReadStatus.kt withReader). Stories that aren't stored, or aren't team stories, are left alone.
     * Returns whether any story changed.
     */
    public boolean addStoryTeamReader(@NonNull Collection<String> storyHashes, long userId, long time) {
        if (storyHashes.isEmpty()) return false;
        boolean changed = false;
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                for (String storyHash : storyHashes) {
                    String json;
                    try (Cursor c = dbRW.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_TEAM_READS},
                            DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}, null, null, null, "1")) {
                        if (!c.moveToFirst()) continue;
                        json = c.getString(0);
                    }
                    long[][] withReader = com.newsblur.team.TeamReads.withReader(Story.teamReadsFromJson(json), userId, time);
                    if (withReader == null) continue;
                    ContentValues values = new ContentValues();
                    values.put(DatabaseConstants.STORY_TEAM_READS, Story.teamReadsToJson(withReader));
                    dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash});
                    changed = true;
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
        return changed;
    }

    /**
     * Merges an incoming team_story JSON (and optional single comment JSON) onto a cached story,
     * preserving stored comment_thread and comment_thread_more when the incoming payload omits
     * comment_thread. Returns the stored JSON if the story row existed and was updated, or null.
     */
    @Nullable
    public String mergeStoryTeamStory(
            @NonNull String storyHash,
            @Nullable String incomingTeamStoryJson,
            @Nullable String commentJson) {
        synchronized (RW_MUTEX) {
            String existing;
            try (Cursor c = dbRW.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_TEAM_STORY},
                    DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}, null, null, null, "1")) {
                if (!c.moveToFirst()) return null;
                existing = c.getString(0);
            }
            String merged = com.newsblur.team.TeamStoryRules.INSTANCE.mergeTeamStoryJson(
                    existing, incomingTeamStoryJson, commentJson);
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.STORY_TEAM_STORY, merged);
            return dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}) > 0
                    ? merged
                    : null;
        }
    }

    /** Updates the stored team_story JSON on a cached story, preserving comment_thread when omitted. */
    public boolean updateStoryTeamStory(@NonNull String storyHash, @Nullable String teamStoryJson) {
        if (teamStoryJson == null) {
            synchronized (RW_MUTEX) {
                ContentValues values = new ContentValues();
                values.put(DatabaseConstants.STORY_TEAM_STORY, (String) null);
                return dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}) > 0;
            }
        }
        return mergeStoryTeamStory(storyHash, teamStoryJson, null) != null;
    }

    /** Updates cached user_notes, team_notes_by, and starred state after editing a saved story's note. */
    public boolean updateStoryUserNotes(
            @NonNull String storyHash,
            @Nullable String userNotes,
            @Nullable String teamNotesBy,
            @Nullable Boolean starred) {
        synchronized (RW_MUTEX) {
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.STORY_USER_NOTES, userNotes);
            if (teamNotesBy != null) values.put(DatabaseConstants.STORY_TEAM_NOTES_BY, teamNotesBy);
            if (starred != null) values.put(DatabaseConstants.STORY_STARRED, starred);
            return dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}) > 0;
        }
    }

    /** Merges a single team comment JSON into a cached story's team_story column. */
    public boolean mergeStoryTeamComment(@NonNull String storyHash, @NonNull String commentJson) {
        synchronized (RW_MUTEX) {
            String existing;
            try (Cursor c = dbRW.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_TEAM_STORY},
                    DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}, null, null, null, "1")) {
                if (!c.moveToFirst()) return false;
                existing = c.getString(0);
            }
            String merged = com.newsblur.team.TeamStoryRules.INSTANCE.mergeCommentIntoJson(existing, commentJson);
            if (merged == null) return false;
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.STORY_TEAM_STORY, merged);
            return dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}) > 0;
        }
    }

    /** UnreadsSubService.kt needs story ages to interpret capped unread-hash responses safely. */
    @NonNull
    public Map<String, Long> getUnreadStoryTimestamps() {
        String query = "SELECT " + DatabaseConstants.STORY_HASH + ", " + DatabaseConstants.STORY_TIMESTAMP +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_READ + " = 0";
        Map<String, Long> timestamps = new HashMap<>();
        try (Cursor cursor = dbRO.rawQuery(query, null)) {
            while (cursor.moveToNext()) timestamps.put(cursor.getString(0), cursor.getLong(1));
        }
        return timestamps;
    }

    @NonNull
    public Set<String> getStarredStoryHashes() {
        String q = "SELECT " + DatabaseConstants.STORY_HASH +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_STARRED + " = 1";
        Cursor c = dbRO.rawQuery(q, null);
        Set<String> hashes = new HashSet<>();
        while (c.moveToNext()) {
            hashes.add(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_HASH)));
        }
        c.close();
        return hashes;
    }

    @NonNull
    public Set<String> getAllStoryImages() {
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_IMAGE_URLS}, null, null, null, null, null);
        Set<String> urls = new HashSet<>();
        while (c.moveToNext()) {
            urls.addAll(Arrays.asList(TextUtils.split(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_IMAGE_URLS)), ",")));
        }
        c.close();
        return urls;
    }

    /** One story's image URLs in API order, which apps/analyzer/views.py test_prompt_classifier answers in. */
    @NonNull
    public List<String> getStoryImageUrls(@Nullable String storyHash) {
        List<String> urls = new ArrayList<>();
        if (storyHash == null) return urls;
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_IMAGE_URLS},
                DatabaseConstants.STORY_HASH + " = ?", new String[]{storyHash}, null, null, null, "1");
        if (c.moveToFirst()) {
            for (String url : TextUtils.split(c.getString(0) == null ? "" : c.getString(0), ",")) {
                if (!TextUtils.isEmpty(url)) urls.add(url);
            }
        }
        c.close();
        return urls;
    }

    @NonNull
    public Set<String> getAllStoryThumbnails() {
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE, new String[]{DatabaseConstants.STORY_THUMBNAIL_URL}, null, null, null, null, null);
        Set<String> urls = new HashSet<>();
        while (c.moveToNext()) {
            String url = c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_THUMBNAIL_URL));
            if (url != null) {
                urls.add(url);
            }
        }
        c.close();
        return urls;
    }

    public void insertStories(@NonNull StoriesResponse apiResponse, @NonNull StateFilter stateFilter, boolean forImmediateReading) {
        com.newsblur.team.TeamStateStore.addFormerReaders(apiResponse.teamFormerReaders);
        synchronized (RW_MUTEX) {
            // do not attempt to use beginTransactionNonExclusive() to reduce lock time for this very heavy set
            // of calls. most versions of Android incorrectly implement the underlying SQLite calls and will
            // result in crashes that poison the DB beyond repair
            dbRW.beginTransaction();
            try {

                // to insert classifiers, we need to determine the feed ID of the stories in this
                // response, so sniff one out.
                String impliedFeedId = null;

                // handle users
                if (apiResponse.users != null) {
                    List<ContentValues> userValues = new ArrayList<ContentValues>(apiResponse.users.length);
                    for (UserProfile user : apiResponse.users) {
                        userValues.add(user.getValues());
                    }
                    bulkInsertValuesExtSync(DatabaseConstants.USER_TABLE, userValues);
                }

                // handle supplemental feed data that may have been included (usually in social requests)
                if (apiResponse.feeds != null) {
                    List<ContentValues> feedValues = new ArrayList<ContentValues>(apiResponse.feeds.size());
                    for (Feed feed : apiResponse.feeds) {
                        feedValues.add(feed.getValues());
                    }
                    bulkInsertValuesExtSync(DatabaseConstants.FEED_TABLE, feedValues);
                }

                // handle story content
                if (apiResponse.stories != null) {
                    storiesloop:
                    for (Story story : apiResponse.stories) {
                        if ((story.storyHash == null) || (story.storyHash.length() < 1)) {
                            // this is incredibly rare, but has been seen in crash reports at least twice.
                            com.newsblur.util.Log.e(this, "story received without story hash: " + story.id);
                            continue storiesloop;
                        }
                        insertSingleStoryExtSync(story, apiResponse.readStatusAuthoritative);
                        // if the story is being fetched for the immediate session, also add the hash to the session table
                        if (forImmediateReading && story.isStoryVisibleInState(stateFilter)) {
                            ContentValues sessionHashValues = new ContentValues();
                            sessionHashValues.put(DatabaseConstants.READING_SESSION_STORY_HASH, story.storyHash);
                            // BlurDatabaseHelper.java: a page served in relevance order places each story by its rank.
                            if (story.relevanceRank != null) {
                                sessionHashValues.put(DatabaseConstants.READING_SESSION_RELEVANCE_RANK, story.relevanceRank);
                            }
                            dbRW.insert(DatabaseConstants.READING_SESSION_TABLE, null, sessionHashValues);
                        }
                        impliedFeedId = story.feedId;
                    }
                }
                if (apiResponse.story != null) {
                    if ((apiResponse.story.storyHash == null) || (apiResponse.story.storyHash.length() < 1)) {
                        com.newsblur.util.Log.e(this, "story received without story hash: " + apiResponse.story.id);
                        return;
                    }
                    insertSingleStoryExtSync(apiResponse.story, apiResponse.readStatusAuthoritative);
                    impliedFeedId = apiResponse.story.feedId;
                }

                // handle classifiers
                if (apiResponse.classifiers != null) {
                    for (Map.Entry<String, Classifier> entry : apiResponse.classifiers.entrySet()) {
                        // the API might not have included a feed ID, in which case it deserialized as -1 and must be implied
                        String classifierFeedId = entry.getKey();
                        if (classifierFeedId.equals(CLASSIFIERS_FEED_ID_PLACEHOLDER)) {
                            classifierFeedId = impliedFeedId;
                        }
                        List<ContentValues> classifierValues = entry.getValue().getContentValues();
                        for (ContentValues values : classifierValues) {
                            values.put(DatabaseConstants.CLASSIFIER_ID, classifierFeedId);
                        }
                        dbRW.delete(DatabaseConstants.CLASSIFIER_TABLE, DatabaseConstants.CLASSIFIER_ID + " = ?", new String[]{classifierFeedId});
                        bulkInsertValuesExtSync(DatabaseConstants.CLASSIFIER_TABLE, classifierValues);
                    }
                }

                if (apiResponse.feedTags != null) {
                    List<String> feedTags = new ArrayList<String>(apiResponse.feedTags.length);
                    for (String[] tuple : apiResponse.feedTags) {
                        // the API returns a list of lists, but all we care about is the tag name/id which is the first item in the tuple
                        if (tuple.length > 0) {
                            feedTags.add(tuple[0]);
                        }
                    }
                    putFeedTagsExtSync(impliedFeedId, feedTags);
                }

                if (apiResponse.feedAuthors != null) {
                    List<String> feedAuthors = new ArrayList<String>(apiResponse.feedAuthors.length);
                    for (String[] tuple : apiResponse.feedAuthors) {
                        // the API returns a list of lists, but all we care about is the author name/id which is the first item in the tuple
                        if (tuple.length > 0) {
                            feedAuthors.add(tuple[0]);
                        }
                    }
                    putFeedAuthorsExtSync(impliedFeedId, feedAuthors);
                }

                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void prepareOrderedReadingSession(@NonNull FeedSet fs, @NonNull List<String> storyHashes) {
        unpinSessionStories();
        synchronized (RW_MUTEX) {
            readingSessionVersion.incrementAndGet();
            dbRW.beginTransaction();
            try {
                dbRW.delete(DatabaseConstants.READING_SESSION_TABLE, null, null);
                for (String storyHash : storyHashes) {
                    if (TextUtils.isEmpty(storyHash)) continue;
                    ContentValues sessionHashValues = new ContentValues();
                    sessionHashValues.put(DatabaseConstants.READING_SESSION_STORY_HASH, storyHash);
                    dbRW.insert(DatabaseConstants.READING_SESSION_TABLE, null, sessionHashValues);
                }
                setSessionFeedSet(fs);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    private void insertSingleStoryExtSync(@NonNull Story story, boolean readStatusAuthoritative) {
        ClusterReadStore clusters = new ClusterReadStore(dbRW);
        clusters.normalizeStory(story, readStatusAuthoritative);
        // pick a thumbnail for the story
        story.thumbnailUrl = Story.guessStoryThumbnailURL(story);
        // insert the story data
        ContentValues values = story.getValues();
        dbRW.insertWithOnConflict(DatabaseConstants.STORY_TABLE, null, values, SQLiteDatabase.CONFLICT_REPLACE);
        clusters.registerStory(story);
        // if a story was shared by a user, also insert it into the social table under their userid, too
        if (story.sharedUserIds != null) {
            for (String sharedUserId : story.sharedUserIds) {
                ContentValues socialValues = new ContentValues();
                socialValues.put(DatabaseConstants.SOCIALFEED_STORY_USER_ID, sharedUserId);
                socialValues.put(DatabaseConstants.SOCIALFEED_STORY_STORYID, values.getAsString(DatabaseConstants.STORY_ID));
                dbRW.insertWithOnConflict(DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE, null, socialValues, SQLiteDatabase.CONFLICT_REPLACE);
            }
        }
        // handle comments
        if (story.publicComments != null) {
            for (Comment comment : story.publicComments) {
                comment.storyId = story.id;
                insertSingleCommentExtSync(comment);
            }
        }
        if (story.friendsComments != null) {
            for (Comment comment : story.friendsComments) {
                comment.storyId = story.id;
                comment.byFriend = true;
                insertSingleCommentExtSync(comment);
            }
        }
        if (story.friendsShares != null) {
            for (Comment comment : story.friendsShares) {
                comment.isPseudo = true;
                comment.storyId = story.id;
                comment.byFriend = true;
                insertSingleCommentExtSync(comment);
            }
        }
    }

    private void insertSingleCommentExtSync(@NonNull Comment comment) {
        // real comments replace placeholders
        int count = dbRW.delete(DatabaseConstants.COMMENT_TABLE, DatabaseConstants.COMMENT_ISPLACEHOLDER + " = ?", new String[]{"true"});
        // comments always come with an updated set of replies, so remove old ones first
        dbRW.delete(DatabaseConstants.REPLY_TABLE, DatabaseConstants.REPLY_COMMENTID + " = ?", new String[]{comment.id});
        dbRW.insertWithOnConflict(DatabaseConstants.COMMENT_TABLE, null, comment.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
        for (Reply reply : comment.replies) {
            reply.commentId = comment.id;
            dbRW.insertWithOnConflict(DatabaseConstants.REPLY_TABLE, null, reply.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    /**
     * Update an existing story based upon a new copy received from a social API. This handles the fact
     * that some social APIs helpfully vend updated copies of stories with social-related fields updated
     * to reflect a social action, but that the new copy is missing some fields.  Attempt to merge the
     * new story with the old one.
     */
    public void updateStory(@NonNull StoriesResponse apiResponse, @NonNull StateFilter stateFilter, boolean forImmediateReading) {
        if (apiResponse.story == null) {
            com.newsblur.util.Log.e(this, "updateStory called on response with missing single story");
            return;
        }
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE,
                null,
                DatabaseConstants.STORY_HASH + " = ?",
                new String[]{apiResponse.story.storyHash},
                null, null, null);
        if (!c.moveToFirst()) {
            com.newsblur.util.Log.w(this, "updateStory can't find old copy; new story may be missing fields.");
            c.close();
        } else {
            Story oldStory = Story.fromCursor(c);
            c.close();
            apiResponse.story.starred = oldStory.starred;
            apiResponse.story.starredTimestamp = oldStory.starredTimestamp;
            apiResponse.story.read = oldStory.read;
        }
        insertStories(apiResponse, stateFilter, forImmediateReading);
    }

    /**
     * Update an existing comment and associated replies based upon a new copy received from a social
     * API.  Most social APIs vend an updated view that replaces any old or placeholder records.
     */
    public void updateComment(@NonNull CommentResponse apiResponse, @Nullable String storyId) {
        synchronized (RW_MUTEX) {
            // comments often contain enclosed replies, so batch them.
            dbRW.beginTransaction();
            try {
                // the API might include new supplemental user metadata if new replies have shown up.
                if (apiResponse.users != null) {
                    List<ContentValues> userValues = new ArrayList<ContentValues>(apiResponse.users.length);
                    for (UserProfile user : apiResponse.users) {
                        userValues.add(user.getValues());
                    }
                    bulkInsertValuesExtSync(DatabaseConstants.USER_TABLE, userValues);
                }

                // we store all comments in the context of the associated story, but the social API doesn't
                // reference the story when responding, so fix that from our context
                apiResponse.comment.storyId = storyId;
                insertSingleCommentExtSync(apiResponse.comment);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void fixMissingStoryFeeds(@Nullable Story[] stories) {
        // start off with feeds mentioned by the set of stories
        Set<String> feedIds = new HashSet<String>();
        for (Story story : stories) {
            feedIds.add(story.feedId);
        }
        // now prune any we already have
        String q1 = "SELECT " + DatabaseConstants.FEED_ID +
                " FROM " + DatabaseConstants.FEED_TABLE;
        Cursor c = dbRO.rawQuery(q1, null);
        while (c.moveToNext()) {
            feedIds.remove(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.FEED_ID)));
        }
        c.close();
        // if any feeds are left, they are phantoms and need a fake entry
        if (feedIds.size() < 1) return;
        android.util.Log.i(this.getClass().getName(), "inserting missing metadata for " + feedIds.size() + " feeds used by new stories");
        List<ContentValues> feedValues = new ArrayList<ContentValues>(feedIds.size());
        for (String feedId : feedIds) {
            Feed missingFeed = Feed.getZeroFeed();
            missingFeed.feedId = feedId;
            feedValues.add(missingFeed.getValues());
        }
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                for (ContentValues values : feedValues) {
                    dbRW.insertWithOnConflict(DatabaseConstants.FEED_TABLE, null, values, SQLiteDatabase.CONFLICT_IGNORE);
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public Folder getFolder(@NonNull String folderName) {
        String[] selArgs = new String[]{folderName};
        String selection = DatabaseConstants.FOLDER_PATH + " = ?";
        Cursor c = dbRO.query(DatabaseConstants.FOLDER_TABLE, null, selection, selArgs, null, null, null);
        if (c.moveToFirst()) {
            Folder folder = Folder.fromCursor(c);
            closeQuietly(c);
            return folder;
        } else {
            closeQuietly(c);
            // BlurDatabaseHelper.java resolves old saved sessions only when their leaf name is unique.
            try (Cursor legacy = dbRO.query(DatabaseConstants.FOLDER_TABLE, null,
                    DatabaseConstants.FOLDER_NAME + " = ?", selArgs, null, null, null)) {
                return legacy.getCount() == 1 && legacy.moveToFirst() ? Folder.fromCursor(legacy) : null;
            }
        }
    }

    public void touchStory(@Nullable String hash) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.STORY_LAST_READ_DATE, (new Date()).getTime());
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_LAST_READ_DATE + " < 1 AND " + DatabaseConstants.STORY_HASH + " = ?", new String[]{hash});
        }
    }

    public void markStoryHashesRead(@NonNull Collection<String> hashes, long requestStartedAt) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                new ClusterReadStore(dbRW).reconcileServerReadState(hashes, true, requestStartedAt);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void markStoryHashesStarred(@NonNull Collection<String> hashes, boolean isStarred) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                ContentValues values = new ContentValues();
                values.put(DatabaseConstants.STORY_STARRED, isStarred);
                for (String hash : hashes) {
                    dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{hash});
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void markStoryStarredFromRealtime(@NonNull String hash, boolean starred, long observedAt) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.STORY_STARRED, starred);
        if (starred) values.put(DatabaseConstants.STORY_STARRED_DATE, observedAt);
        String selection = DatabaseConstants.STORY_HASH + " = ?";
        if (starred) {
            // RealtimeUpdates.kt can echo a local save or repeat an event after the server supplied its date.
            selection += " AND (" + DatabaseConstants.STORY_STARRED + " IS NOT 1 OR COALESCE("
                    + DatabaseConstants.STORY_STARRED_DATE + ", 0) = 0)";
        }
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.STORY_TABLE, values, selection, new String[]{hash});
        }
    }

    public void setFeedsActive(@NonNull Set<String> feedIds, boolean active) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                ContentValues values = new ContentValues();
                values.put(DatabaseConstants.FEED_ACTIVE, active);
                for (String feedId : feedIds) {
                    dbRW.update(DatabaseConstants.FEED_TABLE, values, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId});
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void setFeedFetchPending(@NonNull String feedId) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.FEED_FETCH_PENDING, true);
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.FEED_TABLE, values, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId});
        }
    }

    public boolean isFeedSetFetchPending(@NonNull FeedSet fs) {
        if (fs.getSingleFeed() != null) {
            String feedId = fs.getSingleFeed();
            Cursor c = dbRO.query(DatabaseConstants.FEED_TABLE,
                    new String[]{DatabaseConstants.FEED_FETCH_PENDING},
                    DatabaseConstants.FEED_ID + " = ? AND " + DatabaseConstants.FEED_FETCH_PENDING + " = ?",
                    new String[]{feedId, "1"},
                    null, null, null);
            try {
                return c.moveToFirst();
            } finally {
                closeQuietly(c);
            }
        }
        return false;
    }

    /**
     * Marks a story (un)read but does not adjust counts. Must stay idempotent an time-insensitive.
     */
    public void setStoryReadState(@Nullable String hash, boolean read) {
        if (hash != null) applyStoryReadHashes(Collections.singleton(hash), read, false);
    }

    /** ClusterReadStore.kt updates standalone and embedded copies atomically, with idempotent counts. */
    @NonNull
    public Set<FeedSet> applyStoryReadHashes(@NonNull Collection<String> hashes, boolean read, boolean adjustCounts) {
        return applyStoryReadHashes(hashes, read, adjustCounts, null);
    }

    @NonNull
    public Set<FeedSet> applyStoryReadHashes(@NonNull Collection<String> hashes, boolean read, boolean adjustCounts, @Nullable Long actionTime) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                Set<FeedSet> impacted = new ClusterReadStore(dbRW).apply(hashes, read, adjustCounts, actionTime);
                dbRW.setTransactionSuccessful();
                return impacted;
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    /** RealtimeUpdates.kt recounts the feeds of remote reads for stories this device holds no copy of. */
    @NonNull
    public Set<String> storyHashesWithoutLocalCopy(@NonNull Collection<String> hashes) {
        return new ClusterReadStore(dbRO).withoutLocalCopy(hashes);
    }

    /** RealtimeUpdates.kt: another device's read or unread, skipping stories with this device's own still queued. */
    @NonNull
    public Set<FeedSet> applyRemoteStoryReadHashes(@NonNull Collection<String> hashes, boolean read) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                Set<FeedSet> impacted = new ClusterReadStore(dbRW).applyRemote(hashes, read);
                dbRW.setTransactionSuccessful();
                return impacted;
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void reconcileServerUnreadHashes(@NonNull Collection<String> hashes, long requestStartedAt,
                                           @NonNull Predicate<String> isFeedEligible,
                                           @NonNull BiPredicate<String, Long> isTimestampEligible) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                ClusterReadStore.UnreadReconciliationStats stats =
                        new ClusterReadStore(dbRW).reconcileServerUnread(hashes, requestStartedAt, isFeedEligible, isTimestampEligible);
                com.newsblur.util.Log.i(getClass().getName(), "embedded unread candidates inspected: " + stats.getInspectedChildCount()
                        + ", retirement candidates: " + stats.getRetirementCandidateCount());
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    /** ClusterReadStore.kt keeps both overloads consistent with embedded read state. */
    @NonNull
    public Set<FeedSet> setStoryReadState(@NonNull Story story, boolean read) {
        return applyStoryReadHashes(Collections.singleton(story.storyHash), read, true);
    }

    /**
     * Marks a range of stories in a subset of feeds as read. Does not update unread counts;
     * the caller must use updateLocalFeedCounts() or the /reader/feed_unread_count API.
     * A replay (ReadingAction.kt followup) skips stories published after actionTime; see ClusterReadStore.kt.
     */
    public void markStoriesRead(@NonNull FeedSet fs, @Nullable Long olderThan, @Nullable Long newerThan, long actionTime, boolean replay) {
        String rangeSelection = null;
        if (olderThan != null)
            rangeSelection = DatabaseConstants.STORY_TIMESTAMP + " <= " + olderThan;
        if (newerThan != null)
            rangeSelection = DatabaseConstants.STORY_TIMESTAMP + " >= " + newerThan;
        StringBuilder feedSelection = null;
        if (fs.isAllNormal()) {
            // a null selection is fine for all stories
        } else if (fs.isDailyBriefing() || fs.isTrending()) {
            feedSelection = new StringBuilder(DatabaseConstants.STORY_HASH + " IN (SELECT " + DatabaseConstants.READING_SESSION_STORY_HASH + " FROM " + DatabaseConstants.READING_SESSION_TABLE + ")");
        } else if (fs.getMultipleFeeds() != null) {
            feedSelection = new StringBuilder(DatabaseConstants.STORY_FEED_ID + " IN ( ");
            feedSelection.append(TextUtils.join(",", fs.getMultipleFeeds()));
            feedSelection.append(")");
        } else if (fs.getSingleFeed() != null) {
            feedSelection = new StringBuilder(DatabaseConstants.STORY_FEED_ID + " = ");
            feedSelection.append(fs.getSingleFeed());
        } else if (fs.getSingleSocialFeed() != null) {
            feedSelection = new StringBuilder(DatabaseConstants.STORY_SOCIAL_USER_ID + " = ");
            feedSelection.append(fs.getSingleSocialFeed().getKey());
        } else {
            throw new IllegalStateException("Asked to mark stories for FeedSet of unknown type.");
        }
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                new ClusterReadStore(dbRW).applyBulkRead(conjoinSelections(feedSelection, rangeSelection), actionTime, replay);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    /**
     * Get the unread count for the given feedset based on the totals in the feeds table.
     */
    public int getUnreadCount(@NonNull FeedSet fs, @NonNull StateFilter stateFilter) {
        // if reading in starred-only mode, there are no unreads, since stories vended as starred are never unread
        if (fs.isFilterSaved()) return 0;
        if (fs.isDailyBriefing() || fs.isTrending()) {
            String q = "SELECT COUNT(*) FROM " + DatabaseConstants.STORY_TABLE +
                    " WHERE " + DatabaseConstants.STORY_READ + " = 0" +
                    " AND " + DatabaseConstants.STORY_HASH + " IN (" +
                    "SELECT " + DatabaseConstants.READING_SESSION_STORY_HASH +
                    " FROM " + DatabaseConstants.READING_SESSION_TABLE + ")";
            Cursor c = dbRO.rawQuery(q, null);
            try {
                return c.moveToFirst() ? c.getInt(0) : 0;
            } finally {
                c.close();
            }
        }
        if (fs.isAllNormal()) {
            return getFeedsUnreadCount(stateFilter, null, null);
        } else if (fs.isAllSocial()) {
            //return getSocialFeedsUnreadCount(stateFilter, null, null);
            // even though we can count up and total the unreads in social feeds, the API doesn't vend
            // unread status for stories viewed when reading All Shared Stories, so force this to 0.
            return 0;
        } else if (fs.getMultipleFeeds() != null) {
            StringBuilder selection = new StringBuilder(DatabaseConstants.FEED_ID + " IN ( ");
            selection.append(TextUtils.join(",", fs.getMultipleFeeds())).append(")");
            return getFeedsUnreadCount(stateFilter, selection.toString(), null);
        } else if (fs.getMultipleSocialFeeds() != null) {
            StringBuilder selection = new StringBuilder(DatabaseConstants.SOCIAL_FEED_ID + " IN ( ");
            selection.append(TextUtils.join(",", fs.getMultipleSocialFeeds().keySet())).append(")");
            return getSocialFeedsUnreadCount(stateFilter, selection.toString(), null);
        } else if (fs.getSingleFeed() != null) {
            return getFeedsUnreadCount(stateFilter, DatabaseConstants.FEED_ID + " = ?", new String[]{fs.getSingleFeed()});
        } else if (fs.getSingleSocialFeed() != null) {
            return getSocialFeedsUnreadCount(stateFilter, DatabaseConstants.SOCIAL_FEED_ID + " = ?", new String[]{fs.getSingleSocialFeed().getKey()});
        } else {
            // all other types of view don't track unreads correctly
            return 0;
        }
    }

    private int getFeedsUnreadCount(@NonNull StateFilter stateFilter, @Nullable String selection, @Nullable String[] selArgs) {
        int result = 0;
        Cursor c = dbRO.query(DatabaseConstants.FEED_TABLE, null, selection, selArgs, null, null, null);
        while (c.moveToNext()) {
            Feed f = Feed.fromCursor(c);
            if (!f.active) continue;
            result += f.positiveCount;
            if ((stateFilter == StateFilter.SOME) || (stateFilter == StateFilter.ALL))
                result += f.neutralCount;
            if (stateFilter == StateFilter.ALL) result += f.negativeCount;
        }
        c.close();
        return result;
    }

    private int getSocialFeedsUnreadCount(@NonNull StateFilter stateFilter, @NonNull String selection, @Nullable String[] selArgs) {
        int result = 0;
        Cursor c = dbRO.query(DatabaseConstants.SOCIALFEED_TABLE, null, selection, selArgs, null, null, null);
        while (c.moveToNext()) {
            SocialFeed f = SocialFeed.fromCursor(c);
            result += f.positiveCount;
            if ((stateFilter == StateFilter.SOME) || (stateFilter == StateFilter.ALL))
                result += f.neutralCount;
            if (stateFilter == StateFilter.ALL) result += f.negativeCount;
        }
        c.close();
        return result;
    }

    public void updateFeedCounts(@Nullable String feedId, @Nullable ContentValues values) {
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.FEED_TABLE, values, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId});
        }
    }

    public void updateSocialFeedCounts(@Nullable String feedId, @Nullable ContentValues values) {
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.SOCIALFEED_TABLE, values, DatabaseConstants.SOCIAL_FEED_ID + " = ?", new String[]{feedId});
        }
    }

    /**
     * Refreshes the counts in the feeds/socialfeeds tables by counting stories in the story table.
     */
    public void updateLocalFeedCounts(@NonNull FeedSet fs) {
        // decompose the FeedSet into a list of single feeds that need to be recounted
        List<String> feedIds = new ArrayList<String>();
        List<String> socialFeedIds = new ArrayList<String>();

        if (fs.isAllNormal()) {
            feedIds.addAll(getAllFeeds());
            socialFeedIds.addAll(getAllSocialFeeds());
        } else if (fs.getMultipleFeeds() != null) {
            feedIds.addAll(fs.getMultipleFeeds());
        } else if (fs.getSingleFeed() != null) {
            feedIds.add(fs.getSingleFeed());
        } else if (fs.getSingleSocialFeed() != null) {
            socialFeedIds.add(fs.getSingleSocialFeed().getKey());
        } else if (fs.getMultipleSocialFeeds() != null) {
            socialFeedIds.addAll(fs.getMultipleSocialFeeds().keySet());
        } else {
            throw new IllegalStateException("Asked to refresh story counts for FeedSet of unknown type.");
        }

        // now recount the number of unreads in each feed, one by one
        for (String feedId : feedIds) {
            FeedSet singleFs = FeedSet.singleFeed(feedId);
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.FEED_NEGATIVE_COUNT, getLocalUnreadCount(singleFs, StateFilter.NEG));
            values.put(DatabaseConstants.FEED_NEUTRAL_COUNT, getLocalUnreadCount(singleFs, StateFilter.NEUT));
            values.put(DatabaseConstants.FEED_POSITIVE_COUNT, getLocalUnreadCount(singleFs, StateFilter.BEST));
            synchronized (RW_MUTEX) {
                dbRW.update(DatabaseConstants.FEED_TABLE, values, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId});
            }
        }

        for (String socialId : socialFeedIds) {
            FeedSet singleFs = FeedSet.singleSocialFeed(socialId, "");
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.SOCIAL_FEED_NEGATIVE_COUNT, getLocalUnreadCount(singleFs, StateFilter.NEG));
            values.put(DatabaseConstants.SOCIAL_FEED_NEUTRAL_COUNT, getLocalUnreadCount(singleFs, StateFilter.NEUT));
            values.put(DatabaseConstants.SOCIAL_FEED_POSITIVE_COUNT, getLocalUnreadCount(singleFs, StateFilter.BEST));
            synchronized (RW_MUTEX) {
                dbRW.update(DatabaseConstants.SOCIALFEED_TABLE, values, DatabaseConstants.SOCIAL_FEED_ID + " = ?", new String[]{socialId});
            }
        }
    }

    /**
     * Get the unread count for the given feedset based on local story state.
     */
    public int getLocalUnreadCount(@NonNull FeedSet fs, @NonNull StateFilter stateFilter) {
        StringBuilder sel = new StringBuilder();
        ArrayList<String> selArgs = new ArrayList<>();
        getLocalStorySelectionAndArgs(sel, selArgs, fs, stateFilter, ReadFilter.UNREAD);

        String countSql = "SELECT COUNT(*) FROM (" + sel + ")";
        try (Cursor c = dbRO.rawQuery(countSql, selArgs.toArray(new String[0]))) {
            return c.moveToFirst() ? c.getInt(0) : 0;
        }
    }

    public void clearInfrequentSession() {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.STORY_INFREQUENT, false);
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.STORY_TABLE, values, null, null);
        }
    }

    public void enqueueAction(@NonNull ReadingAction ra) {
        synchronized (RW_MUTEX) {
            dbRW.insertOrThrow(DatabaseConstants.ACTION_TABLE, null, ReadingAction.toContentValues(ra));
        }
    }

    @NonNull
    public Cursor getActions() {
        String q = "SELECT * FROM " + DatabaseConstants.ACTION_TABLE;
        return dbRO.rawQuery(q, null);
    }

    public void incrementActionTried(@Nullable String actionId) {
        synchronized (RW_MUTEX) {
            String q = "UPDATE " + DatabaseConstants.ACTION_TABLE +
                    " SET " + DatabaseConstants.ACTION_TRIED + " = " + DatabaseConstants.ACTION_TRIED + " + 1" +
                    " WHERE " + DatabaseConstants.ACTION_ID + " = ?";
            dbRW.execSQL(q, new String[]{actionId});
        }
    }

    public int getUntriedActionCount() {
        try (Cursor c = dbRO.rawQuery(
                "SELECT COUNT(*) FROM " + DatabaseConstants.ACTION_TABLE + " WHERE " + DatabaseConstants.ACTION_TRIED + " < 1", null)) {
            return c.moveToFirst() ? c.getInt(0) : 0;
        }
    }

    public void clearAction(@Nullable String actionId) {
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.ACTION_TABLE, DatabaseConstants.ACTION_ID + " = ?", new String[]{actionId});
        }
    }

    public void setStoryStarred(
            String hash,
            @NonNull List<String> highlights,
            @NonNull List<String> userTags,
            boolean starred,
            long actionTime
    ) {
        // check the story's starting state and the desired state and adjust it as an atom so we
        // know if it truly changed or not and thus whether to update counts
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                // get a fresh copy of the story from the DB so we know if it changed
                Cursor c = dbRW.query(DatabaseConstants.STORY_TABLE,
                        new String[]{DatabaseConstants.STORY_STARRED, DatabaseConstants.STORY_HIGHLIGHTS},
                        DatabaseConstants.STORY_HASH + " = ?",
                        new String[]{hash},
                        null, null, null);
                if (!c.moveToFirst()) {
                    c.close();
                    Log.w(this.getClass().getName(), "story removed before finishing mark-starred");
                    return;
                }
                boolean origState = (c.getInt(c.getColumnIndexOrThrow(DatabaseConstants.STORY_STARRED)) > 0);
                boolean hadHighlights = origState && Story.decodeHighlights(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_HIGHLIGHTS))).length > 0;
                c.close();
                String encodedHighlights = starred ? Story.encodeHighlights(highlights) : "";
                boolean hasHighlights = starred && !encodedHighlights.isEmpty();
                // if already starred, update highlights & user tags
                if (origState == starred && starred) {
                    ContentValues values = new ContentValues();
                    values.put(DatabaseConstants.STORY_HIGHLIGHTS, encodedHighlights);
                    values.put(DatabaseConstants.STORY_USER_TAGS, TextUtils.join(",", userTags));
                    dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{hash});
                    adjustLocalHighlightsCount(hadHighlights, hasHighlights);
                    dbRW.setTransactionSuccessful();
                    return;
                }
                // if there is nothing to be done, halt
                else if (origState == starred) {
                    return;
                }
                // fix the state
                ContentValues values = new ContentValues();
                values.put(DatabaseConstants.STORY_STARRED, starred);
                if (starred) values.put(DatabaseConstants.STORY_STARRED_DATE, actionTime);
                values.put(DatabaseConstants.STORY_HIGHLIGHTS, encodedHighlights);
                values.put(DatabaseConstants.STORY_USER_TAGS, TextUtils.join(",", userTags));
                dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{hash});
                // adjust counts
                String operator = (starred ? " + 1" : " - 1");
                StringBuilder q = new StringBuilder("UPDATE " + DatabaseConstants.STARREDCOUNTS_TABLE);
                q.append(" SET " + DatabaseConstants.STARREDCOUNTS_COUNT + " = " + DatabaseConstants.STARREDCOUNTS_COUNT).append(operator);
                q.append(" WHERE " + DatabaseConstants.STARREDCOUNTS_TAG + " = '" + StarredCount.TOTAL_STARRED + "'");
                // adjust counts per feed (and tags?)
                dbRW.execSQL(q.toString());
                adjustLocalHighlightsCount(hadHighlights, hasHighlights);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    private void adjustLocalHighlightsCount(boolean hadHighlights, boolean hasHighlights) {
        if (hadHighlights == hasHighlights) return;
        String where = DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS + " = 1";
        if (hasHighlights) {
            Cursor c = dbRW.query(
                    DatabaseConstants.STARREDCOUNTS_TABLE,
                    new String[]{DatabaseConstants.STARREDCOUNTS_COUNT},
                    where,
                    null, null, null, null
            );
            int currentCount = 0;
            boolean exists = false;
            if (c.moveToFirst()) {
                exists = true;
                currentCount = c.getInt(0);
            }
            c.close();
            if (exists) {
                ContentValues cv = new ContentValues();
                cv.put(DatabaseConstants.STARREDCOUNTS_COUNT, currentCount + 1);
                dbRW.update(DatabaseConstants.STARREDCOUNTS_TABLE, cv, where, null);
            } else {
                StarredCount sc = new StarredCount();
                sc.count = 1;
                sc.isHighlights = true;
                dbRW.insert(DatabaseConstants.STARREDCOUNTS_TABLE, null, sc.getValues());
            }
        } else {
            dbRW.execSQL(
                    "UPDATE " + DatabaseConstants.STARREDCOUNTS_TABLE +
                    " SET " + DatabaseConstants.STARREDCOUNTS_COUNT + " = " + DatabaseConstants.STARREDCOUNTS_COUNT + " - 1" +
                    " WHERE " + where
            );
            dbRW.delete(
                    DatabaseConstants.STARREDCOUNTS_TABLE,
                    where + " AND " + DatabaseConstants.STARREDCOUNTS_COUNT + " <= 0",
                    null
            );
        }
    }

    public void setStoryShared(@Nullable String hash, @Nullable String currentUserId, boolean shared) {
        // get a fresh copy of the story from the DB so we can append to the shared ID set
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE,
                new String[]{DatabaseConstants.STORY_SHARED_USER_IDS},
                DatabaseConstants.STORY_HASH + " = ?",
                new String[]{hash},
                null, null, null);
        if (!c.moveToFirst()) {
            Log.w(this.getClass().getName(), "story removed before finishing mark-shared");
            closeQuietly(c);
            return;
        }
        String[] sharedUserIds = TextUtils.split(c.getString(c.getColumnIndex(DatabaseConstants.STORY_SHARED_USER_IDS)), ",");
        closeQuietly(c);

        // append to set and update DB
        Set<String> newIds = new HashSet<String>(Arrays.asList(sharedUserIds));
        // the id to append to or remove from the shared list (the current user)
        if (shared) {
            newIds.add(currentUserId);
        } else {
            newIds.remove(currentUserId);
        }
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.STORY_SHARED_USER_IDS, TextUtils.join(",", newIds));
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.STORY_TABLE, values, DatabaseConstants.STORY_HASH + " = ?", new String[]{hash});
        }
    }

    @Nullable
    public String getStoryText(@Nullable String hash) {
        String q = "SELECT " + DatabaseConstants.STORY_TEXT_STORY_TEXT +
                " FROM " + DatabaseConstants.STORY_TEXT_TABLE +
                " WHERE " + DatabaseConstants.STORY_TEXT_STORY_HASH + " = ?" +
                " LIMIT 1";
        return readStoryString(q, hash);
    }

    @Nullable
    public String getStoryContent(@Nullable String hash) {
        String q = "SELECT " + DatabaseConstants.STORY_CONTENT +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_HASH + " = ? LIMIT 1";
        return readStoryString(q, hash);
    }

    /**
     * Whether the reader's Hide Text patterns removed text from the cached Text view of [hash],
     * for ReadingItemFragment.kt's "Show hidden text" link.
     */
    public boolean getStoryTextHasHiddenText(@Nullable String hash) {
        String q = "SELECT " + DatabaseConstants.STORY_TEXT_HAS_HIDDEN_TEXT +
                " FROM " + DatabaseConstants.STORY_TEXT_TABLE +
                " WHERE " + DatabaseConstants.STORY_TEXT_STORY_HASH + " = ?" +
                " LIMIT 1";
        return "1".equals(readStoryString(q, hash));
    }

    /**
     * Forgets the cached Text view of these stories, which ReadingItemViewModel.kt fetches again.
     * ReadingAction.kt calls it after a Hide Text pattern changed what the server removes.
     */
    public void clearStoryText(@NonNull Collection<String> hashes) {
        synchronized (RW_MUTEX) {
            for (String hash : hashes) {
                dbRW.delete(DatabaseConstants.STORY_TEXT_TABLE, DatabaseConstants.STORY_TEXT_STORY_HASH + " = ?", new String[]{hash});
            }
        }
    }

    /** The stories of the open list, in no particular order, for ReadingAction.kt's Hide Text refresh. */
    @NonNull
    public List<String> getReadingSessionStoryHashes() {
        List<String> hashes = new ArrayList<>();
        try (Cursor c = dbRO.query(DatabaseConstants.READING_SESSION_TABLE,
                new String[]{DatabaseConstants.READING_SESSION_STORY_HASH},
                null, null, null, null, null)) {
            while (c.moveToNext()) hashes.add(c.getString(0));
        }
        return hashes;
    }

    @Nullable
    private String readStoryString(String query, @Nullable String hash) {
        if (hash == null) return null;
        // BlurDatabaseHelper.java reads full articles without the per-row CursorWindow size limit.
        try (SQLiteStatement statement = dbRO.compileStatement(query)) {
            statement.bindString(1, hash);
            return statement.simpleQueryForString();
        } catch (SQLiteDoneException missingStory) {
            return null;
        }
    }

    @NonNull
    public Story.ClusterStory[] getStoryClusterStories(@NonNull String hash) {
        // ReadingItemFragment.kt restores omitted Bundle metadata off the main thread.
        String q = "SELECT " + DatabaseConstants.STORY_CLUSTER_STORIES +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_HASH + " = ? LIMIT 1";
        try (Cursor cursor = dbRO.rawQuery(q, new String[]{hash})) {
            if (!cursor.moveToFirst()) return new Story.ClusterStory[]{};
            return Story.ClusterStory.fromJson(cursor.getString(0));
        }
    }

    @Nullable
    public String getStoryThumbnailUrl(@Nullable String hash) {
        String q = "SELECT " + DatabaseConstants.STORY_THUMBNAIL_URL +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_HASH + " = ?" +
                " LIMIT 1";
        Cursor c = dbRO.rawQuery(q, new String[]{hash});
        if (c.moveToFirst()) {
            String result = c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_THUMBNAIL_URL));
            c.close();
            return result;
        } else {
            c.close();
            return null;
        }
    }

    @Nullable
    public String getStoryHighlights(@Nullable String hash) {
        String q = "SELECT " + DatabaseConstants.STORY_HIGHLIGHTS +
                " FROM " + DatabaseConstants.STORY_TABLE +
                " WHERE " + DatabaseConstants.STORY_HASH + " = ?";
        Cursor c = dbRO.rawQuery(q, new String[]{hash});
        if (c.moveToFirst()) {
            String result = c.getString(c.getColumnIndexOrThrow(DatabaseConstants.STORY_HIGHLIGHTS));
            c.close();
            return result;
        } else {
            c.close();
            return null;
        }
    }

    public void putStoryText(@Nullable String hash, @NonNull String text, boolean hasHiddenText) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.STORY_TEXT_STORY_HASH, hash);
        values.put(DatabaseConstants.STORY_TEXT_STORY_TEXT, text);
        values.put(DatabaseConstants.STORY_TEXT_HAS_HIDDEN_TEXT, hasHiddenText);
        synchronized (RW_MUTEX) {
            dbRW.insertOrThrow(DatabaseConstants.STORY_TEXT_TABLE, null, values);
        }
    }

    @NonNull
    public Cursor getSocialFeedsCursor(@NonNull CancellationSignal cancellationSignal) {
        return query(false, DatabaseConstants.SOCIALFEED_TABLE, null, null, null, null, null, "UPPER(" + DatabaseConstants.SOCIAL_FEED_TITLE + ") ASC", null, cancellationSignal);
    }

    @Nullable
    public SocialFeed getSocialFeed(@Nullable String feedId) {
        Cursor c = dbRO.query(DatabaseConstants.SOCIALFEED_TABLE, null, DatabaseConstants.SOCIAL_FEED_ID + " = ?", new String[]{feedId}, null, null, null);
        SocialFeed result = null;
        while (c.moveToNext()) {
            result = SocialFeed.fromCursor(c);
        }
        c.close();
        return result;
    }

    @Nullable
    public StarredCount getStarredFeedByTag(@NonNull String tag) {
        Cursor c = dbRO.query(DatabaseConstants.STARREDCOUNTS_TABLE, null, DatabaseConstants.STARREDCOUNTS_TAG + " = ?", new String[]{tag}, null, null, null);
        StarredCount result = null;
        while (c.moveToNext()) {
            result = StarredCount.fromCursor(c);
        }
        c.close();
        return result;
    }

    public List<Folder> getFolders() {
        Cursor c = getFoldersCursor(null);
        List<Folder> folders = new ArrayList<>();
        while (c.moveToNext()) {
            folders.add(Folder.fromCursor(c));
        }
        c.close();
        return folders;
    }

    @NonNull
    public Cursor getFoldersCursor(@Nullable CancellationSignal cancellationSignal) {
        return query(false, DatabaseConstants.FOLDER_TABLE, null, null, null, null, null, null, null, cancellationSignal);
    }

    @NonNull
    public Cursor getFeedsCursor(@NonNull CancellationSignal cancellationSignal) {
        return query(false, DatabaseConstants.FEED_TABLE, null, null, null, null, null, "UPPER(" + DatabaseConstants.FEED_TITLE + ") ASC", null, cancellationSignal);
    }

    @NonNull
    public Cursor getSavedStoryCountsCursor(@NonNull CancellationSignal cancellationSignal) {
        return query(false, DatabaseConstants.STARREDCOUNTS_TABLE, null, null, null, null, null, null, null, cancellationSignal);
    }

    @NonNull
    public Cursor getSavedSearchCursor(@NonNull CancellationSignal cancellationSignal) {
        return query(false, DatabaseConstants.SAVED_SEARCH_TABLE, null, null, null, null, null, null, null, cancellationSignal);
    }

    @Nullable
    public Cursor getNotifyFocusStoriesCursor() {
        return rawQuery(DatabaseConstants.NOTIFY_FOCUS_STORY_QUERY, null, null);
    }

    @Nullable
    public Cursor getNotifyUnreadStoriesCursor() {
        return rawQuery(DatabaseConstants.NOTIFY_UNREAD_STORY_QUERY, null, null);
    }

    @Nullable
    public Cursor getNotifyPushedStoryCursor(@NonNull String storyHash) {
        return rawQuery(DatabaseConstants.NOTIFY_PUSHED_STORY_QUERY, new String[]{storyHash}, null);
    }

    @NonNull
    public Set<String> getNotifyFeeds() {
        String q = "SELECT " + DatabaseConstants.FEED_ID + " FROM " + DatabaseConstants.FEED_TABLE +
                " WHERE (" + DatabaseConstants.FEED_NOTIFICATION_FILTER + " = '" + Feed.NOTIFY_FILTER_FOCUS + "'" +
                " OR " + DatabaseConstants.FEED_NOTIFICATION_FILTER + " = '" + Feed.NOTIFY_FILTER_UNREAD + "')" +
                " AND " + DatabaseConstants.FEED_NOTIFIES_ANDROID;
        Cursor c = dbRO.rawQuery(q, null);
        Set<String> feedIds = new HashSet<>();
        while (c.moveToNext()) {
            String id = c.getString(c.getColumnIndexOrThrow(DatabaseConstants.FEED_ID));
            if (id != null) {
                feedIds.add(id);
            }
        }
        c.close();
        return feedIds;
    }

    @NonNull
    public Cursor getStoryListCursor(@NonNull FeedSet fs, @NonNull CursorFilters cursorFilters, @NonNull CancellationSignal cancellationSignal) {
        if (fs.isUnfilteredSavedList()) {
            // An open Saved Stories list follows saves and removals made after reading_session was populated.
            String sql = DatabaseConstants.STORY_QUERY_BASE_1 + DatabaseConstants.STORY_STARRED + " = 1 ORDER BY "
                    + DatabaseConstants.getSavedStoriesSortOrder(cursorFilters.getStoryOrder());
            return rawQuery(sql, null, cancellationSignal);
        }

        return getReadingStoriesCursor(fs, cursorFilters, cancellationSignal);
    }

    public long prepareSavedReadingSession(@NonNull FeedSet fs, long previousVersion, boolean restoringReader) {
        if (!fs.isUnfilteredSavedList()) return previousVersion;
        synchronized (RW_MUTEX) {
            long version = readingSessionVersion.get();
            if (previousVersion == version || !isFeedSetReady(fs)) return previousVersion;
            String insert = "INSERT INTO " + DatabaseConstants.READING_SESSION_TABLE + " (" + DatabaseConstants.READING_SESSION_STORY_HASH + ")"
                    + " SELECT " + DatabaseConstants.STORY_HASH + " FROM " + DatabaseConstants.STORY_TABLE
                    + " WHERE " + DatabaseConstants.STORY_STARRED + " = 1";
            dbRW.beginTransaction();
            try {
                if (previousVersion < 0 && !restoringReader) {
                    // A new reader starts with the list as it is now, including saves and removals since it opened.
                    dbRW.execSQL("DELETE FROM " + DatabaseConstants.READING_SESSION_TABLE);
                } else {
                    // Reading.kt can restore a pager whose open article the reader has since unsaved.
                    insert += " EXCEPT SELECT " + DatabaseConstants.READING_SESSION_STORY_HASH + " FROM " + DatabaseConstants.READING_SESSION_TABLE;
                }
                dbRW.execSQL(insert);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
            return version;
        }
    }

    @NonNull
    public Cursor getReadingStoriesCursor(@NonNull FeedSet fs, @NonNull CursorFilters cursorFilters, @NonNull CancellationSignal cancellationSignal) {
        // get the stories for this FS
        Cursor result = getActiveStoriesCursorNoPrep(fs, cursorFilters.getStoryOrder(), cancellationSignal);
        // if the result is blank, try to prime the session table with existing stories, in case we
        // are offline, but if a session is started, just use what was there so offsets don't change.
        if (!result.moveToFirst() && cursorFilters.getStoryOrder() != StoryOrder.RELEVANCE) {
            result.close();
            if (AppConstants.VERBOSE_LOG) Log.d(getClass().getName(), "priming reading session");
            prepareReadingSession(fs, cursorFilters.getStateFilter(), cursorFilters.getReadFilter());
            result = getActiveStoriesCursorNoPrep(fs, cursorFilters.getStoryOrder(), cancellationSignal);
        }
        return result;
    }

    @NonNull
    private Cursor getActiveStoriesCursorNoPrep(@NonNull FeedSet fs, @NonNull StoryOrder order, @NonNull CancellationSignal cancellationSignal) {
        // stories aren't actually queried directly via the FeedSet and filters set in the UI. rather,
        // those filters are use to push live or cached story hashes into the reading session table, and
        // those hashes are used to pull story data from the story table
        if (fs.isDailyBriefing() || fs.isTrending()) {
            return rawQuery(DatabaseConstants.DAILY_BRIEFING_SESSION_STORY_QUERY, null, cancellationSignal);
        }

        StringBuilder q = new StringBuilder(fs.getSingleFeed() != null
                ? DatabaseConstants.SINGLE_FEED_SESSION_STORY_QUERY
                : DatabaseConstants.SESSION_STORY_QUERY_BASE);

        if (fs.isAllRead()) {
            q.append(" ORDER BY ").append(DatabaseConstants.READ_STORY_ORDER);
        } else if (fs.isGlobalShared()) {
            q.append(" ORDER BY ").append(DatabaseConstants.SHARED_STORY_ORDER);
        } else if (fs.isAllSaved() || fs.isAllHighlights() || fs.isSingleSavedTag()) {
            q.append(" ORDER BY ").append(DatabaseConstants.getSavedStoriesSortOrder(order));
        } else {
            q.append(" ORDER BY ");
            String[] pinned = getPinnedSessionStoryHashes().toArray(new String[0]);
            if (pinned.length > 0) {
                // Pinned stories sort first in a newest-first list and last in an oldest-first one, in date
                // order among themselves. The session selection's GROUP BY keeps a later page that
                // brings the same story from listing it twice.
                q.append(DatabaseConstants.STORY_HASH).append(" IN (");
                for (int i = 0; i < pinned.length; i++) q.append(i == 0 ? "?" : ", ?");
                q.append(order == StoryOrder.OLDEST ? ") ASC, " : ") DESC, ");
            }
            q.append(DatabaseConstants.getStorySortOrder(order));
            return rawQuery(q.toString(), pinned.length > 0 ? pinned : null, cancellationSignal);
        }
        return rawQuery(q.toString(), null, cancellationSignal);
    }

    /**
     * The stories a More like this or Less like this moved in the open list in relevance order
     * (relevance/RelevancePresser.kt): each loaded one takes its new rank (ranks), one fetched because its new place is
     * above where the list has paged joins the session there (adding), and one whose new place is past where the list
     * has paged leaves the session until a page brings it. All of it is one step under RW_MUTEX, which signing out and
     * every session change take too, and only while the session is still the one the press was made in (session,
     * getReadingSessionVersion) and the press is still the one whose moves count (current): otherwise it returns false
     * and writes nothing, not even the fetched stories (storeFetched), which run first once both hold. placed, the list's
     * own record of the moves, runs last in the same step.
     */
    public boolean placeRelevanceMoves(long session, @NonNull java.util.function.BooleanSupplier current,
                                       @NonNull Runnable storeFetched, @NonNull Map<String, Long> ranks,
                                       @NonNull Map<String, Long> adding, @NonNull Collection<String> leaving,
                                       @NonNull Runnable placed) {
        synchronized (RW_MUTEX) {
            if (readingSessionVersion.get() != session || !current.getAsBoolean()) return false;
            storeFetched.run();
            dbRW.beginTransaction();
            try {
                for (Map.Entry<String, Long> entry : ranks.entrySet()) {
                    ContentValues values = new ContentValues();
                    values.put(DatabaseConstants.READING_SESSION_RELEVANCE_RANK, entry.getValue());
                    dbRW.update(DatabaseConstants.READING_SESSION_TABLE, values,
                            DatabaseConstants.READING_SESSION_STORY_HASH + " = ?", new String[]{entry.getKey()});
                }
                for (Map.Entry<String, Long> entry : adding.entrySet()) {
                    ContentValues values = new ContentValues();
                    values.put(DatabaseConstants.READING_SESSION_STORY_HASH, entry.getKey());
                    values.put(DatabaseConstants.READING_SESSION_RELEVANCE_RANK, entry.getValue());
                    dbRW.insert(DatabaseConstants.READING_SESSION_TABLE, null, values);
                }
                for (String storyHash : leaving) {
                    dbRW.delete(DatabaseConstants.READING_SESSION_TABLE,
                            DatabaseConstants.READING_SESSION_STORY_HASH + " = ?", new String[]{storyHash});
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
            placed.run();
            return true;
        }
    }

    /** RealtimeUpdates.kt checks the open list before offering a new story in its pill. */
    public boolean isStoryInReadingSession(@NonNull String storyHash) {
        Cursor c = dbRO.query(DatabaseConstants.READING_SESSION_TABLE,
                new String[]{DatabaseConstants.READING_SESSION_STORY_HASH},
                DatabaseConstants.READING_SESSION_STORY_HASH + " = ?",
                new String[]{storyHash},
                null, null, null, "1");
        try {
            return c.moveToFirst();
        } finally {
            closeQuietly(c);
        }
    }

    private static final int READING_SESSION_QUERY_BATCH_SIZE = 500;

    /** RealtimeUpdates.kt checks open-session membership for candidate hashes in bounded IN batches. */
    @NonNull
    public Set<String> getReadingSessionStoryHashes(@NonNull Collection<String> storyHashes) {
        if (storyHashes.isEmpty()) {
            return Collections.emptySet();
        }
        LinkedHashSet<String> deduped = new LinkedHashSet<>(storyHashes.size());
        for (String hash : storyHashes) {
            if (hash != null && !hash.isEmpty()) {
                deduped.add(hash);
            }
        }
        if (deduped.isEmpty()) {
            return Collections.emptySet();
        }
        List<String> unique = new ArrayList<>(deduped);
        Set<String> matches = new HashSet<>();
        for (int start = 0; start < unique.size(); start += READING_SESSION_QUERY_BATCH_SIZE) {
            int end = Math.min(start + READING_SESSION_QUERY_BATCH_SIZE, unique.size());
            int count = end - start;
            StringBuilder placeholders = new StringBuilder(count * 2 - 1);
            String[] args = new String[count];
            for (int i = 0; i < count; i++) {
                if (i > 0) placeholders.append(',');
                placeholders.append('?');
                args[i] = unique.get(start + i);
            }
            Cursor c = dbRO.query(
                    DatabaseConstants.READING_SESSION_TABLE,
                    new String[]{DatabaseConstants.READING_SESSION_STORY_HASH},
                    DatabaseConstants.READING_SESSION_STORY_HASH + " IN (" + placeholders + ")",
                    args,
                    null,
                    null,
                    null);
            try {
                if (c != null) {
                    while (c.moveToNext()) {
                        String hash = c.getString(0);
                        if (hash != null && !hash.isEmpty()) {
                            matches.add(hash);
                        }
                    }
                }
            } finally {
                closeQuietly(c);
            }
        }
        return matches;
    }

    /** RealtimeUpdates.kt uses the open reading session's [oldestMs, newestMs] bounds during reconnect catch-up. */
    @Nullable
    public long[] getReadingSessionTimestampBounds() {
        String sql = "SELECT MIN(s." + DatabaseConstants.STORY_TIMESTAMP + "), MAX(s." + DatabaseConstants.STORY_TIMESTAMP + ")"
                + " FROM " + DatabaseConstants.READING_SESSION_TABLE + " rs"
                + " INNER JOIN " + DatabaseConstants.STORY_TABLE + " s"
                + " ON rs." + DatabaseConstants.READING_SESSION_STORY_HASH + " = s." + DatabaseConstants.STORY_HASH;
        Cursor c = dbRO.rawQuery(sql, null);
        try {
            if (c == null || !c.moveToFirst() || c.isNull(0) || c.isNull(1)) {
                return null;
            }
            return new long[]{c.getLong(0), c.getLong(1)};
        } finally {
            closeQuietly(c);
        }
    }

    /**
     * NewStoriesPill.kt adds stories RealtimeUpdates.kt already stored to the open list, without
     * re-fetching a page. They are pinned to the list's edge (getActiveStoriesCursorNoPrep): the top of
     * a newest-first list and the end of an oldest-first one, even a story published days ago and
     * fetched only now.
     */
    public void addStoriesToReadingSession(@NonNull Collection<String> storyHashes) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                for (String storyHash : storyHashes) {
                    if (TextUtils.isEmpty(storyHash)) continue;
                    ContentValues sessionHashValues = new ContentValues();
                    sessionHashValues.put(DatabaseConstants.READING_SESSION_STORY_HASH, storyHash);
                    dbRW.insert(DatabaseConstants.READING_SESSION_TABLE, null, sessionHashValues);
                }
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
        synchronized (pinnedSessionStoryHashes) {
            for (String storyHash : storyHashes) {
                if (!TextUtils.isEmpty(storyHash)) pinnedSessionStoryHashes.add(storyHash);
            }
        }
    }

    /** The stories NewStoriesPill.kt pinned to the open list's edge, for StoryViewAdapter.kt. */
    @NonNull
    public Set<String> getPinnedSessionStoryHashes() {
        synchronized (pinnedSessionStoryHashes) {
            return new HashSet<>(pinnedSessionStoryHashes);
        }
    }

    private void unpinSessionStories() {
        synchronized (pinnedSessionStoryHashes) {
            pinnedSessionStoryHashes.clear();
        }
    }

    /** RealtimeUpdates.kt replaces saved story counts after a save or unsave on another device. */
    public void replaceStarredCounts(@NonNull List<ContentValues> starredCountValues) {
        synchronized (RW_MUTEX) {
            dbRW.beginTransaction();
            try {
                dbRW.delete(DatabaseConstants.STARREDCOUNTS_TABLE, null, null);
                bulkInsertValuesExtSync(DatabaseConstants.STARREDCOUNTS_TABLE, starredCountValues);
                dbRW.setTransactionSuccessful();
            } finally {
                dbRW.endTransaction();
            }
        }
    }

    public void clearStorySession() {
        com.newsblur.util.Log.i(this, "reading session reset");
        synchronized (RW_MUTEX) {
            readingSessionVersion.incrementAndGet();
            dbRW.delete(DatabaseConstants.READING_SESSION_TABLE, null, null);
        }
        unpinSessionStories();
    }

    /**
     * Populates the reading session table with hashes of already-fetched stories that meet the
     * criteria for the given FeedSet and filters; these hashes will be supplemented by hashes
     * fetched via the API and used to actually select story data when rendering story lists.
     */
    public void prepareReadingSession(@NonNull FeedSet fs, @NonNull StateFilter stateFilter, @NonNull ReadFilter readFilter) {
        if (fs.isDailyBriefing() || fs.isTrending()) {
            return;
        }
        // a selection filter that will be used to pull active story hashes from the stories table into the reading session table
        StringBuilder sel = new StringBuilder();
        // any selection args that need to be used within the inner select statement
        ArrayList<String> selArgs = new ArrayList<String>();

        getLocalStorySelectionAndArgs(sel, selArgs, fs, stateFilter, readFilter);

        // use the inner select statement to push the active hashes into the session table
        StringBuilder q = new StringBuilder("INSERT INTO " + DatabaseConstants.READING_SESSION_TABLE);
        q.append(" (" + DatabaseConstants.READING_SESSION_STORY_HASH + ") ");
        q.append(sel);

        synchronized (RW_MUTEX) {
            dbRW.execSQL(q.toString(), selArgs.toArray(new String[0]));
        }
    }

    /**
     * Gets hashes of already-fetched stories that satisfy the given FeedSet and filters. Can be used
     * both to populate a reading session or to count local unreads.
     */
    private void getLocalStorySelectionAndArgs(@NonNull StringBuilder sel, @NonNull List<String> selArgs, @NonNull FeedSet fs, @NonNull StateFilter stateFilter, @NonNull ReadFilter readFilter) {
        // if the user has requested saved stories, ignore the unreads filter, as saveds do not have this state
        if (fs.isFilterSaved()) {
            readFilter = ReadFilter.ALL;
        }

        sel.append("SELECT " + DatabaseConstants.STORY_HASH);
        if (fs.getSingleFeed() != null) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE " + DatabaseConstants.STORY_FEED_ID + " = ?");
            selArgs.add(fs.getSingleFeed());
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.getMultipleFeeds() != null) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE " + DatabaseConstants.STORY_TABLE + "." + DatabaseConstants.STORY_FEED_ID + " IN ( ");
            sel.append(TextUtils.join(",", fs.getMultipleFeeds())).append(")");
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.getSingleSocialFeed() != null) {

            sel.append(" FROM " + DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE);
            sel.append(DatabaseConstants.JOIN_STORIES_ON_SOCIALFEED_MAP);
            sel.append(" WHERE " + DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE + "." + DatabaseConstants.SOCIALFEED_STORY_USER_ID + " = ? ");
            selArgs.add(fs.getSingleSocialFeed().getKey());
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.isAllNormal()) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE 1");
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.isAllSocial()) {

            sel.append(" FROM " + DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE);
            sel.append(DatabaseConstants.JOIN_STORIES_ON_SOCIALFEED_MAP);
            if (stateFilter == StateFilter.SAVED) stateFilter = StateFilter.SOME;
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.isAllRead()) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE (" + DatabaseConstants.STORY_LAST_READ_DATE + " > 0)");

        } else if (fs.isAllSaved()) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE (" + DatabaseConstants.STORY_STARRED + " = 1)");
            DatabaseConstants.appendStorySelection(sel, selArgs, ReadFilter.ALL, StateFilter.ALL, fs.getSearchQuery());

        } else if (fs.isInfrequent()) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE (" + DatabaseConstants.STORY_INFREQUENT + " = 1)");
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else if (fs.isAllHighlights()) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE (" + DatabaseConstants.STORY_STARRED + " = 1)");
            sel.append(" AND (" + DatabaseConstants.STORY_HIGHLIGHTS + " IS NOT NULL AND " + DatabaseConstants.STORY_HIGHLIGHTS + " != '' AND " + DatabaseConstants.STORY_HIGHLIGHTS + " != '[]')");
            DatabaseConstants.appendStorySelection(sel, selArgs, ReadFilter.ALL, StateFilter.ALL, fs.getSearchQuery());

        } else if (fs.getSingleSavedTag() != null) {

            sel.append(" FROM " + DatabaseConstants.STORY_TABLE);
            sel.append(" WHERE (" + DatabaseConstants.STORY_STARRED + " = 1)");
            sel.append(" AND (" + DatabaseConstants.STORY_USER_TAGS + " LIKE ?)");
            StringBuilder tagArg = new StringBuilder("%");
            tagArg.append(fs.getSingleSavedTag()).append("%");
            selArgs.add(tagArg.toString());
            DatabaseConstants.appendStorySelection(sel, selArgs, ReadFilter.ALL, StateFilter.ALL, fs.getSearchQuery());

        } else if (fs.isGlobalShared()) {

            sel.append(" FROM " + DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE);
            sel.append(DatabaseConstants.JOIN_STORIES_ON_SOCIALFEED_MAP);
            if (stateFilter == StateFilter.SAVED) stateFilter = StateFilter.SOME;
            DatabaseConstants.appendStorySelection(sel, selArgs, readFilter, stateFilter, fs.getSearchQuery());

        } else {
            throw new IllegalStateException("Asked to get stories for FeedSet of unknown type.");
        }
    }

    public void setSessionFeedSet(@Nullable FeedSet fs) {
        synchronized (RW_MUTEX) {
            readingSessionVersion.incrementAndGet();
        }
        if (fs == null) {
            synchronized (RW_MUTEX) {
                dbRW.delete(DatabaseConstants.SYNC_METADATA_TABLE, DatabaseConstants.SYNC_METADATA_KEY + " = ?", new String[]{DatabaseConstants.SYNC_METADATA_KEY_SESSION_FEED_SET});
            }
        } else {
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.SYNC_METADATA_KEY, DatabaseConstants.SYNC_METADATA_KEY_SESSION_FEED_SET);
            values.put(DatabaseConstants.SYNC_METADATA_VALUE, fs.toCompactSerial());
            synchronized (RW_MUTEX) {
                dbRW.insertWithOnConflict(DatabaseConstants.SYNC_METADATA_TABLE, null, values, SQLiteDatabase.CONFLICT_REPLACE);
            }
        }
    }

    @Nullable
    public FeedSet getSessionFeedSet() {
        FeedSet fs;
        Cursor c = dbRO.query(DatabaseConstants.SYNC_METADATA_TABLE, null, DatabaseConstants.SYNC_METADATA_KEY + " = ?", new String[]{DatabaseConstants.SYNC_METADATA_KEY_SESSION_FEED_SET}, null, null, null, null);
        if (c.moveToFirst()) {
            fs = FeedSet.fromCompactSerial(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.SYNC_METADATA_VALUE)));
            closeQuietly(c);
            return fs;
        } else {
            closeQuietly(c);
            return null;
        }
    }

    public boolean isFeedSetReady(@Nullable FeedSet fs) {
        return fs.equals(getSessionFeedSet());
    }

    public void clearClassifiersForFeed(@Nullable String feedId) {
        String[] selArgs = new String[]{feedId};
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.CLASSIFIER_TABLE, DatabaseConstants.CLASSIFIER_ID + " = ?", selArgs);
        }
    }

    public void insertClassifier(@NonNull Classifier classifier) {
        bulkInsertValues(DatabaseConstants.CLASSIFIER_TABLE, classifier.getContentValues());
    }

    @NonNull
    public Classifier getClassifierForFeed(@Nullable String feedId) {
        String[] selArgs = new String[]{feedId};
        Cursor c = dbRO.query(DatabaseConstants.CLASSIFIER_TABLE, null, DatabaseConstants.CLASSIFIER_ID + " = ?", selArgs, null, null, null);
        Classifier classifier = Classifier.fromCursor(c);
        closeQuietly(c);
        classifier.feedId = feedId;
        return classifier;
    }

    @NonNull
    public List<Comment> getComments(@NonNull String storyId) {
        String[] selArgs = new String[]{storyId};
        String selection = DatabaseConstants.COMMENT_STORYID + " = ?";
        Cursor c = dbRO.query(DatabaseConstants.COMMENT_TABLE, null, selection, selArgs, null, null, null);
        List<Comment> comments = new ArrayList<>();
        while (c.moveToNext()) {
            comments.add(Comment.fromCursor(c));
        }
        closeQuietly(c);
        return comments;
    }

    @Nullable
    public Comment getComment(@Nullable String storyId, @Nullable String userId) {
        String selection = DatabaseConstants.COMMENT_STORYID + " = ? AND " + DatabaseConstants.COMMENT_USERID + " = ?";
        String[] selArgs = new String[]{storyId, userId};
        Cursor c = dbRO.query(DatabaseConstants.COMMENT_TABLE, null, selection, selArgs, null, null, null, "1");
        if (c.moveToFirst()) {
            Comment comment = Comment.fromCursor(c);
            closeQuietly(c);
            return comment;
        } else {
            closeQuietly(c);
            return null;
        }
    }

    /**
     * Insert brand new comment for which we do not yet have a server-assigned ID.  This comment
     * will show up in the UI with reduced functionality until the server gets back to us with
     * an ID at which time the placeholder will be removed.
     */
    public void insertCommentPlaceholder(@Nullable String storyId, @Nullable String userId, @Nullable String commentText) {
        Comment comment = new Comment();
        comment.isPlaceholder = true;
        comment.id = Comment.PLACEHOLDER_COMMENT_ID + storyId + userId;
        comment.storyId = storyId;
        comment.userId = userId;
        comment.commentText = commentText;
        comment.byFriend = true;
        if (TextUtils.isEmpty(commentText)) {
            comment.isPseudo = true;
        }
        synchronized (RW_MUTEX) {
            // BlurDatabaseHelper.java updates any existing local self-comment in place so edit-share
            // (including adding or clearing a quote) reflects immediately while preserving its real ID.
            Comment existing = getComment(storyId, userId);
            if (existing != null) {
                existing.commentText = commentText;
                existing.isPseudo = TextUtils.isEmpty(commentText);
                dbRW.insertWithOnConflict(DatabaseConstants.COMMENT_TABLE, null, existing.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
                return;
            }
            dbRW.insertWithOnConflict(DatabaseConstants.COMMENT_TABLE, null, comment.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    public void editReply(@Nullable String replyId, @Nullable String replyText) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.REPLY_TEXT, replyText);
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.REPLY_TABLE, values, DatabaseConstants.REPLY_ID + " = ?", new String[]{replyId});
        }
    }

    public void deleteReply(@Nullable String replyId) {
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.REPLY_TABLE, DatabaseConstants.REPLY_ID + " = ?", new String[]{replyId});
        }
    }

    public void clearSelfComments(@Nullable String storyId, @Nullable String userId) {
        synchronized (RW_MUTEX) {
            dbRW.delete(DatabaseConstants.COMMENT_TABLE,
                    DatabaseConstants.COMMENT_STORYID + " = ? AND " + DatabaseConstants.COMMENT_USERID + " = ?",
                    new String[]{storyId, userId});
        }
    }

    public void setCommentLiked(@Nullable String storyId, @Nullable String commentUserId, @Nullable String currentUserId, boolean liked) {
        // get a fresh copy of the story from the DB so we can append to the shared ID set
        Cursor c = dbRO.query(DatabaseConstants.COMMENT_TABLE,
                null,
                DatabaseConstants.COMMENT_STORYID + " = ? AND " + DatabaseConstants.COMMENT_USERID + " = ?",
                new String[]{storyId, commentUserId},
                null, null, null);
        if (!c.moveToFirst()) {
            Log.w(this.getClass().getName(), "comment removed before finishing mark-liked");
            closeQuietly(c);
            return;
        }
        Comment comment = Comment.fromCursor(c);
        closeQuietly(c);

        // append to set and update DB
        Set<String> newIds = new HashSet<String>(Arrays.asList(comment.likingUsers));
        // the new id to append/remove from the liking list (the current user)
        if (liked) {
            newIds.add(currentUserId);
        } else {
            newIds.remove(currentUserId);
        }
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.COMMENT_LIKING_USERS, TextUtils.join(",", newIds));
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.COMMENT_TABLE, values, DatabaseConstants.COMMENT_ID + " = ?", new String[]{comment.id});
        }
    }

    @Nullable
    public UserProfile getUserProfile(@Nullable String userId) {
        String[] selArgs = new String[]{userId};
        String selection = DatabaseConstants.USER_USERID + " = ?";
        Cursor c = dbRO.query(DatabaseConstants.USER_TABLE, null, selection, selArgs, null, null, null);
        UserProfile profile = UserProfile.fromCursor(c);
        closeQuietly(c);
        return profile;
    }

    @NonNull
    public List<Reply> getCommentReplies(@Nullable String commentId) {
        String[] selArgs = new String[]{commentId};
        String selection = DatabaseConstants.REPLY_COMMENTID + " = ?";
        Cursor c = dbRO.query(DatabaseConstants.REPLY_TABLE, null, selection, selArgs, null, null, DatabaseConstants.REPLY_DATE + " ASC");
        List<Reply> replies = new ArrayList<>();
        while (c.moveToNext()) {
            replies.add(Reply.fromCursor(c));
        }
        closeQuietly(c);
        return replies;
    }

    public void insertReplyPlaceholder(@Nullable String storyId, @Nullable String userId, @Nullable String commentUserId, @Nullable String replyText) {
        // get a fresh copy of the comment so we can discover the ID
        Cursor c = dbRO.query(DatabaseConstants.COMMENT_TABLE,
                null,
                DatabaseConstants.COMMENT_STORYID + " = ? AND " + DatabaseConstants.COMMENT_USERID + " = ?",
                new String[]{storyId, commentUserId},
                null, null, null);
        if (!c.moveToFirst()) {
            com.newsblur.util.Log.w(this, "comment removed before reply could be processed");
            closeQuietly(c);
            return;
        }
        Comment comment = Comment.fromCursor(c);
        closeQuietly(c);

        Reply reply = new Reply();
        reply.commentId = comment.id;
        reply.text = replyText;
        reply.userId = userId;
        reply.date = new Date();
        reply.id = Reply.PLACEHOLDER_COMMENT_ID + storyId + comment.id + reply.userId;
        synchronized (RW_MUTEX) {
            dbRW.insertWithOnConflict(DatabaseConstants.REPLY_TABLE, null, reply.getValues(), SQLiteDatabase.CONFLICT_REPLACE);
        }
    }

    public void putStoryDismissed(@Nullable String storyHash) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.NOTIFY_DISMISS_STORY_HASH, storyHash);
        values.put(DatabaseConstants.NOTIFY_DISMISS_TIME, Calendar.getInstance().getTime().getTime());
        synchronized (RW_MUTEX) {
            dbRW.insertOrThrow(DatabaseConstants.NOTIFY_DISMISS_TABLE, null, values);
        }
    }

    public boolean isStoryDismissed(@Nullable String storyHash) {
        String[] selArgs = new String[]{storyHash};
        String selection = DatabaseConstants.NOTIFY_DISMISS_STORY_HASH + " = ?";
        Cursor c = dbRO.query(DatabaseConstants.NOTIFY_DISMISS_TABLE, null, selection, selArgs, null, null, null, "1");
        boolean result = c.moveToFirst();
        closeQuietly(c);
        return result;
    }

    /** BlurDatabaseHelper.java finds a story Listen's Up Next queued, if this device has it, so it can be marked read. */
    @Nullable
    public Story getStoryByHash(@NonNull String storyHash) {
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE,
                null,
                DatabaseConstants.STORY_HASH + " = ?",
                new String[]{storyHash},
                null, null, null, "1");
        try {
            if (!c.moveToFirst()) return null;
            return Story.fromCursor(c);
        } finally {
            closeQuietly(c);
        }
    }

    /**
     * BlurDatabaseHelper.java reports whether a story is read right now, or null when it isn't stored.
     * ListenManager.kt checks this so auto-continue skips stories read since the queue was captured.
     */
    @Nullable
    public Boolean isStoryRead(@NonNull String storyHash) {
        Cursor c = dbRO.query(DatabaseConstants.STORY_TABLE,
                new String[]{DatabaseConstants.STORY_READ},
                DatabaseConstants.STORY_HASH + " = ?",
                new String[]{storyHash},
                null, null, null, "1");
        try {
            if (!c.moveToFirst()) return null;
            return c.getInt(0) != 0;
        } finally {
            closeQuietly(c);
        }
    }

    public void cleanupDismissals() {
        Calendar cutoffDate = Calendar.getInstance();
        cutoffDate.add(Calendar.MONTH, -1);
        synchronized (RW_MUTEX) {
            int count = dbRW.delete(DatabaseConstants.NOTIFY_DISMISS_TABLE,
                    DatabaseConstants.NOTIFY_DISMISS_TIME + " < ?",
                    new String[]{Long.toString(cutoffDate.getTime().getTime())});
            com.newsblur.util.Log.d(this.getClass().getName(), "cleaned up dismissals: " + count);
        }
    }

    private void putFeedTagsExtSync(@Nullable String feedId, @NonNull Collection<String> tags) {
        dbRW.delete(DatabaseConstants.FEED_TAGS_TABLE,
                DatabaseConstants.FEED_TAGS_FEEDID + " = ?",
                new String[]{feedId}
        );
        List<ContentValues> valuesList = new ArrayList<ContentValues>(tags.size());
        for (String tag : tags) {
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.FEED_TAGS_FEEDID, feedId);
            values.put(DatabaseConstants.FEED_TAGS_TAG, tag);
            valuesList.add(values);
        }
        bulkInsertValuesExtSync(DatabaseConstants.FEED_TAGS_TABLE, valuesList);
    }

    @NonNull
    public List<String> getTagsForFeed(@Nullable String feedId) {
        Cursor c = dbRO.query(DatabaseConstants.FEED_TAGS_TABLE,
                new String[]{DatabaseConstants.FEED_TAGS_TAG},
                DatabaseConstants.FEED_TAGS_FEEDID + " = ?",
                new String[]{feedId},
                null,
                null,
                DatabaseConstants.FEED_TAGS_TAG + " ASC"
        );
        List<String> result = new ArrayList<>();
        while (c.moveToNext()) {
            result.add(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.FEED_TAGS_TAG)));
        }
        closeQuietly(c);
        return result;
    }

    private void putFeedAuthorsExtSync(@Nullable String feedId, @NonNull Collection<String> authors) {
        dbRW.delete(DatabaseConstants.FEED_AUTHORS_TABLE,
                DatabaseConstants.FEED_AUTHORS_FEEDID + " = ?",
                new String[]{feedId}
        );
        List<ContentValues> valuesList = new ArrayList<ContentValues>(authors.size());
        for (String author : authors) {
            ContentValues values = new ContentValues();
            values.put(DatabaseConstants.FEED_AUTHORS_FEEDID, feedId);
            values.put(DatabaseConstants.FEED_AUTHORS_AUTHOR, author);
            valuesList.add(values);
        }
        bulkInsertValuesExtSync(DatabaseConstants.FEED_AUTHORS_TABLE, valuesList);
    }

    @NonNull
    public List<String> getAuthorsForFeed(@Nullable String feedId) {
        Cursor c = dbRO.query(DatabaseConstants.FEED_AUTHORS_TABLE,
                new String[]{DatabaseConstants.FEED_AUTHORS_AUTHOR},
                DatabaseConstants.FEED_AUTHORS_FEEDID + " = ?",
                new String[]{feedId},
                null,
                null,
                DatabaseConstants.FEED_AUTHORS_AUTHOR + " ASC"
        );
        List<String> result = new ArrayList<>();
        while (c.moveToNext()) {
            result.add(c.getString(c.getColumnIndexOrThrow(DatabaseConstants.FEED_AUTHORS_AUTHOR)));
        }
        closeQuietly(c);
        return result;
    }

    public void renameFeed(@Nullable String feedId, @Nullable String newFeedName) {
        ContentValues values = new ContentValues();
        values.put(DatabaseConstants.FEED_TITLE, newFeedName);
        synchronized (RW_MUTEX) {
            dbRW.update(DatabaseConstants.FEED_TABLE, values, DatabaseConstants.FEED_ID + " = ?", new String[]{feedId});
        }
    }

    public static void closeQuietly(@Nullable Cursor c) {
        if (c == null) return;
        try {
            c.close();
        } catch (Exception e) {
        }
    }

    @Nullable
    private static String conjoinSelections(CharSequence... args) {
        StringBuilder s = null;
        for (CharSequence c : args) {
            if (c == null) continue;
            if (s == null) {
                s = new StringBuilder(c);
            } else {
                s.append(" AND ");
                s.append(c);
            }
        }
        if (s == null) return null;
        return s.toString();
    }

    /**
     * Invoke the rawQuery() method on our read-only SQLiteDatabase memeber using the provided CancellationSignal
     * only if the device's platform provides support.
     */
    @Nullable
    private Cursor rawQuery(@NonNull String sql, @Nullable String[] selectionArgs, @Nullable CancellationSignal cancellationSignal) {
        if (AppConstants.VERBOSE_LOG_DB) {
            Log.d(this.getClass().getName(), String.format("DB rawQuery: '%s' with args: %s", sql, java.util.Arrays.toString(selectionArgs)));
        }
        return dbRO.rawQuery(sql, selectionArgs, cancellationSignal);
    }

    /**
     * Invoke the query() method on our read-only SQLiteDatabase memeber using the provided CancellationSignal
     * only if the device's platform provides support.
     */
    @NonNull
    private Cursor query(boolean distinct, @NonNull String table, @Nullable String[] columns, @Nullable String selection, @Nullable String[] selectionArgs, @Nullable String groupBy, @Nullable String having, @Nullable String orderBy, @Nullable String limit, @NonNull CancellationSignal cancellationSignal) {
        return dbRO.query(distinct, table, columns, selection, selectionArgs, groupBy, having, orderBy, limit, cancellationSignal);
    }

    @NonNull
    public FeedSet feedSetFromFolderName(@NonNull String folderName) {
        return FeedSet.folder(folderName, getFeedIdsRecursive(folderName));
    }

    /**
     * Returns active feed IDs belonging to [folderName] and its descendant folders, or null if the
     * folder does not exist in SQLite. Queries only the folder's feed IDs against the feeds table
     * instead of loading every active feed in the database.
     */
    @Nullable
    public Set<String> getActiveFeedIdsForFolder(@NonNull String folderName) {
        Folder folder = getFolder(folderName);
        if (folder == null) return null;
        Set<String> allIds = new HashSet<>(folder.feedIds);
        for (String child : folder.children) allIds.addAll(getFeedIdsRecursive(folder.childPath(child)));
        if (allIds.isEmpty()) return new LinkedHashSet<>();
        return filterActiveFeedIds(allIds);
    }

    @NonNull
    private Set<String> filterActiveFeedIds(@NonNull Collection<String> feedIds) {
        LinkedHashSet<String> active = new LinkedHashSet<>();
        if (feedIds.isEmpty()) return active;
        List<String> list = new ArrayList<>(feedIds);
        for (int i = 0; i < list.size(); i += 500) {
            List<String> batch = list.subList(i, Math.min(i + 500, list.size()));
            StringBuilder placeholders = new StringBuilder();
            String[] args = new String[batch.size()];
            for (int j = 0; j < batch.size(); j++) {
                if (j > 0) placeholders.append(',');
                placeholders.append('?');
                args[j] = batch.get(j);
            }
            String sql = "SELECT " + DatabaseConstants.FEED_ID +
                    " FROM " + DatabaseConstants.FEED_TABLE +
                    " WHERE " + DatabaseConstants.FEED_ACTIVE + " = 1" +
                    " AND " + DatabaseConstants.FEED_ID + " IN (" + placeholders + ")";
            try (Cursor c = dbRO.rawQuery(sql, args)) {
                while (c.moveToNext()) {
                    active.add(c.getString(0));
                }
            }
        }
        return active;
    }

    @NonNull
    private Set<String> getFeedIdsRecursive(@NonNull String folderName) {
        Folder folder = getFolder(folderName);
        if (folder == null) return emptySet();
        Set<String> feedIds = new HashSet<>(folder.feedIds);
        for (String child : folder.children) feedIds.addAll(getFeedIdsRecursive(folder.childPath(child)));
        return feedIds;
    }
}
