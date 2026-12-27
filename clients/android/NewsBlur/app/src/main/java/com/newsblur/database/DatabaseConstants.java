package com.newsblur.database;

import java.util.List;

import android.provider.BaseColumns;

import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;

import com.newsblur.domain.Feed;
import com.newsblur.util.FeedExt;
import com.newsblur.util.ReadFilter;
import com.newsblur.util.StateFilter;
import com.newsblur.util.StoryOrder;

public class DatabaseConstants {

    private DatabaseConstants(){} // util class - no instances

    // the largest value that can be queried from an Android DB (config_cursorWindowSize and worst-case encoding overhead)
    public static final int MAX_TEXT_SIZE = 1024 * 2048 / 4;

	private static final String CREATE_TABLE = "CREATE TABLE IF NOT EXISTS ";
	private static final String TEXT = " TEXT";
	private static final String INTEGER = " INTEGER";

	public static final String FOLDER_TABLE = "folders";
	public static final String FOLDER_NAME = "folder_name";
    public static final String FOLDER_KEY = "folder_key";
    public static final String FOLDER_PATH = "folder_path";
	public static final String FOLDER_PARENT_NAMES = "folder_parent_names";
	public static final String FOLDER_CHILDREN_NAMES = "folder_children_names";
	public static final String FOLDER_FEED_IDS = "folder_feedids";

	public static final String FEED_TABLE = "feeds";
	public static final String FEED_ID = BaseColumns._ID;
	public static final String FEED_TITLE = "feed_name";
	public static final String FEED_LINK = "link";
	public static final String FEED_ADDRESS = "address";
	public static final String FEED_SUBSCRIBERS = "subscribers";
	public static final String FEED_OPENS = "opens";
	public static final String FEED_LAST_STORY_DATE = "last_story_date";
	public static final String FEED_AVERAGE_STORIES_PER_MONTH = "average_stories_per_month";
	public static final String FEED_UPDATED_SECONDS = "updated_seconds";
	public static final String FEED_FAVICON_FADE = "favicon_fade";
	public static final String FEED_FAVICON_COLOR = "favicon_color";
	public static final String FEED_FAVICON_BORDER = "favicon_border";
    public static final String FEED_FAVICON_TEXT = "favicon_text_color";
	public static final String FEED_ACTIVE = "active";
	public static final String FEED_FAVICON_URL = "favicon_url";
	public static final String FEED_POSITIVE_COUNT = "ps";
	public static final String FEED_NEUTRAL_COUNT = "nt";
	public static final String FEED_NEGATIVE_COUNT = "ng";
    public static final String FEED_NOTIFICATION_TYPES = "notification_types";
    public static final String FEED_NOTIFICATION_FILTER = "notification_filter";
    // DatabaseConstants.java: how often the site's notifications come (Feed.java), added in BlurDatabase.java version 17.
    public static final String FEED_NOTIFICATION_FREQUENCY = "notification_frequency";
    // DatabaseConstants.java: on a team site, the team's rules reaching the person and their own setting, as JSON text
    // (Feed.java), added in BlurDatabase.java version 18.
    public static final String FEED_TEAM_NOTIFICATIONS = "team_notifications";
    public static final String FEED_NOTIFICATION_OWN = "notification_own";
    public static final String FEED_FETCH_PENDING = "fetch_pending";
    // BlurDatabase.java version 12 added stories_last_month for the trainer's AI cost estimates. Those are
    // gone and nothing fills it now, but the column stays so existing databases need no migration.
    public static final String FEED_STORIES_LAST_MONTH = "stories_last_month";

	public static final String SOCIALFEED_TABLE = "social_feeds";
	public static final String SOCIAL_FEED_ID = BaseColumns._ID;
	public static final String SOCIAL_FEED_TITLE = "social_feed_title";
	public static final String SOCIAL_FEED_USERNAME = "social_feed_name";
	public static final String SOCIAL_FEED_ICON= "social_feed_icon";
	public static final String SOCIAL_FEED_POSITIVE_COUNT = "ps";
	public static final String SOCIAL_FEED_NEUTRAL_COUNT = "nt";
	public static final String SOCIAL_FEED_NEGATIVE_COUNT = "ng";

	public static final String SOCIALFEED_STORY_MAP_TABLE = "socialfeed_story_map";
	public static final String SOCIALFEED_STORY_USER_ID = "socialfeed_story_user_id";
	public static final String SOCIALFEED_STORY_STORYID = "socialfeed_story_storyid";

	public static final String CLASSIFIER_TABLE = "classifiers";
	public static final String CLASSIFIER_ID = BaseColumns._ID;
	public static final String CLASSIFIER_TYPE = "type";
	public static final String CLASSIFIER_KEY = "key";
	public static final String CLASSIFIER_VALUE = "value";

	public static final String USER_TABLE = "user_table";
	public static final String USER_USERID = BaseColumns._ID;
    public static final String USER_USERNAME = "username";
    public static final String USER_LOCATION = "location";
	public static final String USER_PHOTO_URL = "photo_url";

	public static final String STORY_TABLE = "stories";
	public static final String STORY_ID = BaseColumns._ID;
	public static final String STORY_AUTHORS = "authors";
	public static final String STORY_TITLE = "title";
	public static final String STORY_TIMESTAMP = "timestamp";
	public static final String STORY_SHARED_DATE = "sharedDate";
    public static final String STORY_CONTENT = "content";
    public static final String STORY_SHORT_CONTENT = "short_content";
	public static final String STORY_FEED_ID = "feed_id";
	public static final String STORY_INTELLIGENCE_AUTHORS = "intelligence_authors";
	public static final String STORY_INTELLIGENCE_TAGS = "intelligence_tags";
	public static final String STORY_INTELLIGENCE_FEED = "intelligence_feed";
	public static final String STORY_INTELLIGENCE_TITLE = "intelligence_title";
    public static final String STORY_INTELLIGENCE_TOTAL = "intelligence_total";
	public static final String STORY_PERMALINK = "permalink";
	public static final String STORY_READ = "read";
	public static final String STORY_STARRED = "starred";
	public static final String STORY_STARRED_DATE = "starred_date";
	public static final String STORY_SHARED_USER_IDS = "shared_user_ids";
	public static final String STORY_FRIEND_USER_IDS = "comment_user_ids";
	public static final String STORY_SOCIAL_USER_ID = "socialUserId";
	public static final String STORY_SOURCE_USER_ID = "sourceUserId";
	public static final String STORY_TAGS = "tags";
	public static final String STORY_USER_TAGS = "user_tags";
	public static final String STORY_HIGHLIGHTS = "highlights";
    public static final String STORY_HASH = "story_hash";
    public static final String STORY_IMAGE_URLS = "image_urls";
    public static final String STORY_LAST_READ_DATE = "last_read_date";
    public static final String STORY_SEARCH_HIT = "search_hit";
    public static final String STORY_THUMBNAIL_URL = "thumbnail_url";
    public static final String STORY_INFREQUENT = "infrequent";
    public static final String STORY_HAS_MODIFICATIONS = "has_modifications";
    public static final String STORY_CLUSTER_STORIES = "cluster_stories";
    // JSON list of PromptClassifierMatch.kt entries, added in BlurDatabase.java version 12.
    public static final String STORY_PROMPT_CLASSIFIERS = "prompt_classifiers";
    // JSON list of [user id, Unix time] pairs, who on the team read a team story and when (the story API's team_reads,
    // apps/team/reads.py), or null for a story that isn't a team story for this reader. Added in BlurDatabase.java
    // version 14 / 19.
    public static final String STORY_TEAM_READS = "team_reads";
    // Story.java has_hidden_text, added in BlurDatabase.java version 14 / 19.
    public static final String STORY_HAS_HIDDEN_TEXT = "has_hidden_text";
    // JSON object of Reading together state on a team story (claim, assignment, status, must read, reactions, comments),
    // added in BlurDatabase.java version 20.
    public static final String STORY_TEAM_STORY = "team_story";
    // Username of the last teammate who edited a shared team note (Step 17 Q8), added in BlurDatabase.java version 20.
    public static final String STORY_TEAM_NOTES_BY = "team_notes_by";
    // Saved story's note (personal or shared team note), added in BlurDatabase.java version 22.
    public static final String STORY_USER_NOTES = "user_notes";

    public static final String READING_SESSION_TABLE = "reading_session";
    public static final String READING_SESSION_STORY_HASH = "session_story_hash";
    // DatabaseConstants.java: a story's place in a list served in relevance order (its relevance_rank), which orders
    // the session (relevance/RelevanceRules.kt). Null in Newest first and Oldest.
    public static final String READING_SESSION_RELEVANCE_RANK = "session_relevance_rank";

    public static final String STORY_TEXT_TABLE = "storytext";
    public static final String STORY_TEXT_STORY_HASH = "story_hash";
    public static final String STORY_TEXT_STORY_TEXT = "story_text";
    // Whether the reader's Hide Text patterns removed text from story_text, added in BlurDatabase.java version 14.
    public static final String STORY_TEXT_HAS_HIDDEN_TEXT = "has_hidden_text";

	public static final String COMMENT_TABLE = "comments";
	public static final String COMMENT_ID = BaseColumns._ID;
	public static final String COMMENT_STORYID = "comment_storyid";
	public static final String COMMENT_TEXT = "comment_text";
	public static final String COMMENT_DATE = "comment_date";
	public static final String COMMENT_SOURCE_USERID = "comment_source_user";
	public static final String COMMENT_LIKING_USERS = "comment_liking_users";
	public static final String COMMENT_SHAREDDATE = "comment_shareddate";
	public static final String COMMENT_BYFRIEND = "comment_byfriend";
	public static final String COMMENT_USERID = "comment_userid";
	public static final String COMMENT_ISPSEUDO = "comment_ispseudo";
	public static final String COMMENT_ISPLACEHOLDER = "comment_isplaceholder";

	public static final String REPLY_TABLE = "comment_replies";
	public static final String REPLY_ID = BaseColumns._ID;
	public static final String REPLY_COMMENTID = "comment_id"; 
	public static final String REPLY_TEXT = "reply_text";
	public static final String REPLY_USERID = "reply_userid";
	public static final String REPLY_DATE = "reply_date";
	public static final String REPLY_SHORTDATE = "reply_shortdate";
	public static final String REPLY_ISPLACEHOLDER = "reply_isplaceholder";

    public static final String ACTION_TABLE = "story_actions";
	public static final String ACTION_ID = BaseColumns._ID;
    public static final String ACTION_TIME = "time";
    public static final String ACTION_TRIED = "tried";
    public static final String ACTION_PARAMS = "action_params";

    public static final String STARREDCOUNTS_TABLE = "starred_counts";
    public static final String STARREDCOUNTS_COUNT = "count";
    public static final String STARREDCOUNTS_TAG = "tag";
    public static final String STARREDCOUNTS_FEEDID = "feed_id";
    public static final String STARREDCOUNTS_IS_HIGHLIGHTS = "is_highlights";

    public static final String SAVED_SEARCH_TABLE = "saved_search";
    public static final String SAVED_SEARCH_FEED_TITLE = "saved_search_title";
    public static final String SAVED_SEARCH_FAVICON = "saved_search_favicon";
    public static final String SAVED_SEARCH_ADDRESS = "saved_search_address";
    public static final String SAVED_SEARCH_QUERY = "saved_search_query";
    public static final String SAVED_SEARCH_FEED_ID = "saved_search_feed_id";

    public static final String NOTIFY_DISMISS_TABLE = "notify_dimiss";
    public static final String NOTIFY_DISMISS_STORY_HASH = "story_hash";
    public static final String NOTIFY_DISMISS_TIME = "time";

    public static final String FEED_TAGS_TABLE = "feed_tags";
    public static final String FEED_TAGS_FEEDID = "feed_id";
    public static final String FEED_TAGS_TAG = "tag";

    public static final String FEED_AUTHORS_TABLE = "feed_authors";
    public static final String FEED_AUTHORS_FEEDID = "feed_id";
    public static final String FEED_AUTHORS_AUTHOR = "author";

    public static final String SYNC_METADATA_TABLE = "sync_metadata";
    public static final String SYNC_METADATA_KEY = "key";
    public static final String SYNC_METADATA_VALUE = "value";

    public static final String CUSTOM_ICON_TABLE = "custom_icons";
    public static final String CUSTOM_ICON_ID = "icon_id";           // folder name or feed ID
    public static final String CUSTOM_ICON_IS_FEED = "is_feed";      // 1 for feed, 0 for folder
    public static final String CUSTOM_ICON_TYPE = "icon_type";       // preset, emoji, upload, none
    public static final String CUSTOM_ICON_DATA = "icon_data";       // icon name, emoji, or base64
    public static final String CUSTOM_ICON_COLOR = "icon_color";     // hex color
    public static final String CUSTOM_ICON_SET = "icon_set";         // lucide or heroicons-solid

	static final String FOLDER_SQL = CREATE_TABLE + FOLDER_TABLE + " (" +
        FOLDER_KEY + TEXT + " PRIMARY KEY, " +
        FOLDER_PATH + TEXT + ", " +
        FOLDER_NAME + TEXT + ", " +
        FOLDER_PARENT_NAMES + TEXT + ", " +
        FOLDER_CHILDREN_NAMES + TEXT + ", " +
        FOLDER_FEED_IDS + TEXT +
		")";

	static final String FEED_SQL = CREATE_TABLE + FEED_TABLE + " (" +
		FEED_ID + INTEGER + " PRIMARY KEY, " +
		FEED_ACTIVE + TEXT + ", " +
		FEED_ADDRESS + TEXT + ", " + 
		FEED_FAVICON_COLOR + TEXT + ", " +
		FEED_FAVICON_URL + TEXT + ", " +
		FEED_POSITIVE_COUNT + INTEGER + ", " +
		FEED_NEGATIVE_COUNT + INTEGER + ", " +
		FEED_NEUTRAL_COUNT + INTEGER + ", " +
        FEED_FAVICON_FADE + TEXT + ", " +
        FEED_FAVICON_TEXT + TEXT + ", " +
		FEED_FAVICON_BORDER + TEXT + ", " +
		FEED_LINK + TEXT + ", " + 
		FEED_SUBSCRIBERS + TEXT + ", " +
		FEED_TITLE + TEXT + ", " +
		FEED_OPENS + INTEGER + ", " +
		FEED_AVERAGE_STORIES_PER_MONTH + INTEGER + ", " +
		FEED_LAST_STORY_DATE + TEXT + ", " +
		FEED_UPDATED_SECONDS + INTEGER + ", " +
        FEED_NOTIFICATION_TYPES + TEXT + ", " +
        FEED_NOTIFICATION_FILTER + TEXT + ", " +
        FEED_NOTIFICATION_FREQUENCY + TEXT + ", " +
        FEED_TEAM_NOTIFICATIONS + TEXT + ", " +
        FEED_NOTIFICATION_OWN + TEXT + ", " +
        FEED_FETCH_PENDING + TEXT + ", " +
        FEED_STORIES_LAST_MONTH + INTEGER +
		")";
	
	static final String USER_SQL = CREATE_TABLE + USER_TABLE + " (" +
		USER_PHOTO_URL + TEXT + ", " + 
		USER_USERID + INTEGER + " PRIMARY KEY, " +
		USER_USERNAME + TEXT + ", " +
        USER_LOCATION + TEXT + 
        ")";
	
	static final String SOCIAL_FEED_SQL = CREATE_TABLE + SOCIALFEED_TABLE + " (" +
		SOCIAL_FEED_ID + INTEGER + " PRIMARY KEY, " +
		SOCIAL_FEED_POSITIVE_COUNT + INTEGER + ", " +
		SOCIAL_FEED_NEGATIVE_COUNT + INTEGER + ", " +
		SOCIAL_FEED_NEUTRAL_COUNT + INTEGER + ", " +
		SOCIAL_FEED_ICON + TEXT + ", " + 
		SOCIAL_FEED_TITLE + TEXT + ", " + 
		SOCIAL_FEED_USERNAME + TEXT +
		")";

	static final String COMMENT_SQL = CREATE_TABLE + COMMENT_TABLE + " (" +
		COMMENT_DATE + TEXT + ", " +
		COMMENT_SHAREDDATE + TEXT + ", " +
		COMMENT_SOURCE_USERID + TEXT + ", " +
		COMMENT_ID + TEXT + " PRIMARY KEY, " +
		COMMENT_LIKING_USERS + TEXT + ", " +
		COMMENT_BYFRIEND + TEXT + ", " +
		COMMENT_STORYID + TEXT + ", " + 
		COMMENT_TEXT + TEXT + ", " +
		COMMENT_USERID + TEXT + ", " +
        COMMENT_ISPSEUDO + TEXT + ", " +
        COMMENT_ISPLACEHOLDER + TEXT +
		")";
	
	static final String REPLY_SQL = CREATE_TABLE + REPLY_TABLE + " (" +
		REPLY_DATE + TEXT + ", " +
		REPLY_SHORTDATE + TEXT + ", " +
		REPLY_ID + TEXT + " PRIMARY KEY, " +
		REPLY_COMMENTID + TEXT + ", " + 
		REPLY_TEXT + TEXT + ", " +
		REPLY_USERID + TEXT + ", " +
        REPLY_ISPLACEHOLDER + TEXT +
		")";
	
	static final String STORY_SQL = CREATE_TABLE + STORY_TABLE + " (" +
		STORY_HASH + TEXT + " PRIMARY KEY, " +
		STORY_AUTHORS + TEXT + ", " +
		STORY_CONTENT + TEXT + ", " +
		STORY_SHORT_CONTENT + TEXT + ", " +
		STORY_TIMESTAMP + INTEGER + ", " +
		STORY_SHARED_DATE + INTEGER + ", " +
		STORY_FEED_ID + INTEGER + ", " +
		STORY_ID + TEXT + ", " +
		STORY_INTELLIGENCE_AUTHORS + INTEGER + ", " +
		STORY_INTELLIGENCE_FEED + INTEGER + ", " +
		STORY_INTELLIGENCE_TAGS + INTEGER + ", " +
		STORY_INTELLIGENCE_TITLE + INTEGER + ", " +
		STORY_INTELLIGENCE_TOTAL + INTEGER + ", " +
		STORY_SOCIAL_USER_ID + TEXT + ", " +
		STORY_SOURCE_USER_ID + TEXT + ", " +
		STORY_SHARED_USER_IDS + TEXT + ", " +
		STORY_FRIEND_USER_IDS + TEXT + ", " +
		STORY_TAGS + TEXT + ", " +
		STORY_HIGHLIGHTS + TEXT + ", " +
		STORY_USER_TAGS + TEXT + ", " +
		STORY_PERMALINK + TEXT + ", " +
		STORY_READ + INTEGER + ", " +
		STORY_STARRED + INTEGER + ", " +
		STORY_STARRED_DATE + INTEGER + ", " +
        STORY_INFREQUENT + INTEGER + ", " +
		STORY_TITLE + TEXT + ", " +
        STORY_IMAGE_URLS + TEXT + ", " +
        STORY_LAST_READ_DATE + INTEGER + ", " +
        STORY_SEARCH_HIT + TEXT + ", " +
        STORY_THUMBNAIL_URL + TEXT + ", " +
        STORY_HAS_MODIFICATIONS + INTEGER + ", " +
        STORY_CLUSTER_STORIES + TEXT + ", " +
        STORY_PROMPT_CLASSIFIERS + TEXT + ", " +
        STORY_TEAM_READS + TEXT + ", " +
        STORY_HAS_HIDDEN_TEXT + INTEGER + ", " +
        STORY_TEAM_STORY + TEXT + ", " +
        STORY_TEAM_NOTES_BY + TEXT + ", " +
        STORY_USER_NOTES + TEXT +
        ")";

    static final String READING_SESSION_SQL = CREATE_TABLE + READING_SESSION_TABLE + " (" +
        READING_SESSION_STORY_HASH + TEXT + ", " +
        READING_SESSION_RELEVANCE_RANK + INTEGER +
        ")";

    // DatabaseConstants.java: the relevance order reads each story's rank from the session by its hash
    // (getStorySortOrder), and BlurDatabaseHelper.getReadingSessionStoryHashes reads IN-batches by hash;
    // this composite covering index answers both without a scan.
    static final String READING_SESSION_STORY_HASH_INDEX = "reading_session_story_rank";
    static final String READING_SESSION_INDEX_SQL = "CREATE INDEX IF NOT EXISTS " +
        READING_SESSION_STORY_HASH_INDEX + " ON " + READING_SESSION_TABLE + " (" +
        READING_SESSION_STORY_HASH + ", " + READING_SESSION_RELEVANCE_RANK + ")";

    static final String STORY_TEXT_SQL = CREATE_TABLE + STORY_TEXT_TABLE + " (" +
        STORY_TEXT_STORY_HASH + TEXT + ", " +
        STORY_TEXT_STORY_TEXT + TEXT + ", " +
        STORY_TEXT_HAS_HIDDEN_TEXT + INTEGER +
        ")";

	static final String CLASSIFIER_SQL = CREATE_TABLE + CLASSIFIER_TABLE + " (" +
		CLASSIFIER_ID + TEXT + ", " +
		CLASSIFIER_KEY + TEXT + ", " + 
		CLASSIFIER_TYPE + TEXT + ", " +
		CLASSIFIER_VALUE + TEXT +
		")";

	static final String SOCIALFEED_STORIES_SQL = CREATE_TABLE + SOCIALFEED_STORY_MAP_TABLE + " (" +
		SOCIALFEED_STORY_STORYID  + TEXT + " NOT NULL, " +
		SOCIALFEED_STORY_USER_ID  + INTEGER + " NOT NULL, " +
		"PRIMARY KEY (" + SOCIALFEED_STORY_STORYID  + ", " + SOCIALFEED_STORY_USER_ID + ") " + 
	    ")";

    static final String ACTION_SQL = CREATE_TABLE + ACTION_TABLE + " (" +
        ACTION_ID + INTEGER + " PRIMARY KEY AUTOINCREMENT, " +
        ACTION_TIME + INTEGER + " NOT NULL, " +
        ACTION_TRIED + INTEGER + ", " +
        ACTION_PARAMS + TEXT +
        ")";

	static final String STARREDCOUNTS_SQL = CREATE_TABLE + STARREDCOUNTS_TABLE + " (" +
        STARREDCOUNTS_COUNT + INTEGER + " NOT NULL, " +
	    STARREDCOUNTS_TAG + TEXT + ", " +
	    STARREDCOUNTS_FEEDID + TEXT + ", " +
        STARREDCOUNTS_IS_HIGHLIGHTS + INTEGER + " DEFAULT 0" +
        ")";

	static final String SAVED_SEARCH_SQL = CREATE_TABLE + SAVED_SEARCH_TABLE + " (" +
			SAVED_SEARCH_FEED_TITLE + TEXT + ", " +
			SAVED_SEARCH_FAVICON + TEXT + ", " +
			SAVED_SEARCH_ADDRESS + TEXT + ", " +
			SAVED_SEARCH_QUERY + TEXT + ", " +
			SAVED_SEARCH_FEED_ID +
			")";

    static final String NOTIFY_DISMISS_SQL = CREATE_TABLE + NOTIFY_DISMISS_TABLE + " (" +
        NOTIFY_DISMISS_STORY_HASH + TEXT + ", " +
        NOTIFY_DISMISS_TIME + INTEGER + " NOT NULL " +
        ")";

    static final String FEED_TAGS_SQL = CREATE_TABLE + FEED_TAGS_TABLE + " (" +
        FEED_TAGS_FEEDID + TEXT + ", " +
        FEED_TAGS_TAG + TEXT +
        ")";

    static final String FEED_AUTHORS_SQL = CREATE_TABLE + FEED_AUTHORS_TABLE + " (" +
        FEED_AUTHORS_FEEDID + TEXT + ", " +
        FEED_AUTHORS_AUTHOR + TEXT +
        ")";

    static final String SYNC_METADATA_SQL = CREATE_TABLE + SYNC_METADATA_TABLE + " (" +
        SYNC_METADATA_KEY + TEXT + " PRIMARY KEY, " +
        SYNC_METADATA_VALUE + TEXT +
        ")";

    static final String CUSTOM_ICON_SQL = CREATE_TABLE + CUSTOM_ICON_TABLE + " (" +
        CUSTOM_ICON_ID + TEXT + ", " +
        CUSTOM_ICON_IS_FEED + INTEGER + ", " +
        CUSTOM_ICON_TYPE + TEXT + ", " +
        CUSTOM_ICON_DATA + TEXT + ", " +
        CUSTOM_ICON_COLOR + TEXT + ", " +
        CUSTOM_ICON_SET + TEXT + ", " +
        "PRIMARY KEY (" + CUSTOM_ICON_ID + ", " + CUSTOM_ICON_IS_FEED + ")" +
        ")";

	private static final String[] BASE_STORY_COLUMNS = {
		STORY_AUTHORS, STORY_SHORT_CONTENT, STORY_TIMESTAMP, STORY_SHARED_DATE,
        STORY_TABLE + "." + STORY_FEED_ID, STORY_TABLE + "." + STORY_ID,
        STORY_INTELLIGENCE_AUTHORS, STORY_INTELLIGENCE_FEED, STORY_INTELLIGENCE_TAGS, STORY_INTELLIGENCE_TOTAL,
        STORY_INTELLIGENCE_TITLE, STORY_PERMALINK, STORY_READ, STORY_STARRED, STORY_STARRED_DATE, STORY_TAGS, STORY_HIGHLIGHTS, STORY_USER_TAGS, STORY_TITLE,
        STORY_SOCIAL_USER_ID, STORY_SOURCE_USER_ID, STORY_SHARED_USER_IDS, STORY_FRIEND_USER_IDS, STORY_HASH,
        STORY_LAST_READ_DATE, STORY_THUMBNAIL_URL, STORY_HAS_MODIFICATIONS, STORY_CLUSTER_STORIES,
        STORY_PROMPT_CLASSIFIERS, STORY_TEAM_READS, STORY_HAS_HIDDEN_TEXT, STORY_TEAM_STORY, STORY_TEAM_NOTES_BY, STORY_USER_NOTES,
	};

    private static final String STORY_COLUMNS = 
        String.join(",", BASE_STORY_COLUMNS) + ", " + 
        FEED_TITLE + ", " + FEED_FAVICON_URL + ", " + FEED_FAVICON_COLOR + ", " + FEED_FAVICON_BORDER + ", " + FEED_FAVICON_FADE + ", " + FEED_FAVICON_TEXT;

	public static final String STORY_QUERY_BASE_0 =
			"SELECT " +
					STORY_COLUMNS +
					" FROM " + STORY_TABLE +
					" INNER JOIN " + FEED_TABLE +
					" ON " + STORY_TABLE + "." + STORY_FEED_ID + " = " + FEED_TABLE + "." + FEED_ID +
					" WHERE ";
	public static final String STORY_QUERY_BASE_1 =
        "SELECT " +
        STORY_COLUMNS +
        " FROM " + STORY_TABLE +
        " INNER JOIN " + FEED_TABLE + 
        " ON " + STORY_TABLE + "." + STORY_FEED_ID + " = " + FEED_TABLE + "." + FEED_ID +
        " WHERE ";
    public static final String STORY_QUERY_BASE_2 =
        " GROUP BY " + STORY_HASH;

    private static final String SESSION_STORY_SELECTION =
        STORY_HASH + " IN (" +
        " SELECT DISTINCT " + READING_SESSION_STORY_HASH +
        " FROM " + READING_SESSION_TABLE +
        ")" + 
        STORY_QUERY_BASE_2;

    public static final String SESSION_STORY_QUERY_BASE = STORY_QUERY_BASE_1 + SESSION_STORY_SELECTION;

    // FeedItemsList.kt previews have stories before any subscription metadata exists in feeds.
    public static final String SINGLE_FEED_SESSION_STORY_QUERY =
        "SELECT " + STORY_COLUMNS +
        " FROM " + STORY_TABLE +
        " LEFT JOIN " + FEED_TABLE +
        " ON " + STORY_TABLE + "." + STORY_FEED_ID + " = " + FEED_TABLE + "." + FEED_ID +
        " WHERE " + SESSION_STORY_SELECTION;

    public static final String DAILY_BRIEFING_SESSION_STORY_QUERY =
        "SELECT " +
        STORY_COLUMNS +
        " FROM " + READING_SESSION_TABLE +
        " INNER JOIN " + STORY_TABLE +
        " ON " + READING_SESSION_TABLE + "." + READING_SESSION_STORY_HASH +
        " = " + STORY_TABLE + "." + STORY_HASH +
        " INNER JOIN " + FEED_TABLE +
        " ON " + STORY_TABLE + "." + STORY_FEED_ID +
        " = " + FEED_TABLE + "." + FEED_ID +
        " ORDER BY " + READING_SESSION_TABLE + ".rowid";

    // DatabaseConstants.java: the server sets a filter for every channel (email, web, iOS), so a feed only
    // notifies this device when it also lists Android. Feed.java stores the channels as a JSON array.
    public static final String FEED_NOTIFIES_ANDROID =
        FEED_NOTIFICATION_TYPES + " LIKE '%\"" + FeedExt.NOTIFY_ANDROID + "\"%'";

    public static String NOTIFY_FOCUS_STORY_QUERY = 
        STORY_QUERY_BASE_1 +
        STORY_FEED_ID + " IN (SELECT " + FEED_ID + " FROM " + FEED_TABLE + " WHERE " + FEED_NOTIFICATION_FILTER + " = '" + Feed.NOTIFY_FILTER_FOCUS + "' AND " + FEED_NOTIFIES_ANDROID + ")" +
        " AND " + STORY_INTELLIGENCE_TOTAL + " > 0 " +
        STORY_QUERY_BASE_2 +
        " ORDER BY " + STORY_TIMESTAMP + " DESC";

    public static String NOTIFY_UNREAD_STORY_QUERY = 
        STORY_QUERY_BASE_1 +
        STORY_FEED_ID + " IN (SELECT " + FEED_ID + " FROM " + FEED_TABLE + " WHERE " + FEED_NOTIFICATION_FILTER + " = '" + Feed.NOTIFY_FILTER_UNREAD + "' AND " + FEED_NOTIFIES_ANDROID + ")" +
        " AND " + STORY_INTELLIGENCE_TOTAL + " >= 0 " +
        STORY_QUERY_BASE_2 +
        " ORDER BY " + STORY_TIMESTAMP + " DESC";

    // DatabaseConstants.java: the one story a push named. The server chose it, by the feed's Android setting or by a
    // classifier match on a feed with no setting at all, so no feed filter applies here.
    public static String NOTIFY_PUSHED_STORY_QUERY =
        STORY_QUERY_BASE_1 +
        STORY_HASH + " = ?" +
        STORY_QUERY_BASE_2;

    public static final String JOIN_STORIES_ON_SOCIALFEED_MAP = 
        " INNER JOIN " + STORY_TABLE + " ON " + STORY_TABLE + "." + STORY_ID + " = " + SOCIALFEED_STORY_MAP_TABLE + "." + SOCIALFEED_STORY_STORYID;

    public static final String READ_STORY_ORDER = STORY_LAST_READ_DATE + " DESC";

    public static final String SHARED_STORY_ORDER = STORY_SHARED_DATE + " DESC";

    /**
     * Appends to the given story query any and all selection statements that are required to satisfy the specified
     * filtration parameters.
     */ 
    public static void appendStorySelection(StringBuilder q, List<String> selArgs, ReadFilter readFilter, StateFilter stateFilter, String requireQueryHit) {
        if (readFilter == ReadFilter.UNREAD) {
            q.append(" AND (").append(STORY_READ).append(" = 0)");
        }

        String stateSelection =  getStorySelectionFromState(stateFilter);
        if (stateSelection != null) {
            q.append(" AND ").append(stateSelection);
        }

        if (requireQueryHit != null) {
            q.append(" AND (").append(STORY_TABLE).append(".").append(STORY_SEARCH_HIT).append(" = ?)");
            selArgs.add(requireQueryHit);
        }
    }

    /**
     * Selection args to filter stories.
     */
    public static String getStorySelectionFromState(StateFilter state) {
        switch (state) {
        case ALL:
            return null;
        case SOME:
            return STORY_INTELLIGENCE_TOTAL + " >= 0 ";
        case NEUT:
            return STORY_INTELLIGENCE_TOTAL + " = 0 ";
        case BEST:
            return STORY_INTELLIGENCE_TOTAL + " > 0 ";
        case NEG:
            return STORY_INTELLIGENCE_TOTAL + " < 0 ";
        case SAVED:
            return STORY_STARRED + " = 1";
        default:
            return null;
        }
    }
    
    public static String getStorySortOrder(StoryOrder storyOrder) {
        // it is not uncommon for a feed to have multiple stories with exactly the same timestamp. we
        // arbitrarily pick a second sort column so sortation is stable.
        if (storyOrder == StoryOrder.RELEVANCE) {
            // DatabaseConstants.java: the server's order, higher rank first; a story without one goes after, newest first.
            return "(SELECT MAX(" + READING_SESSION_RELEVANCE_RANK + ") FROM " + READING_SESSION_TABLE +
                    " WHERE " + READING_SESSION_STORY_HASH + " = " + STORY_TABLE + "." + STORY_HASH + ") DESC, " +
                    STORY_TIMESTAMP + " DESC, " + STORY_HASH + " DESC";
        }
        if (storyOrder == StoryOrder.NEWEST) {
            return STORY_TIMESTAMP + " DESC, " + STORY_HASH + " DESC";
        } else {
            return STORY_TIMESTAMP + " ASC, " + STORY_HASH + " ASC";
        }
    }

    public static String getSavedStoriesSortOrder(StoryOrder storyOrder) {
        // "newest" in this context means "most recently saved"
        if (storyOrder != StoryOrder.OLDEST) {
            return STORY_STARRED_DATE + " DESC";
        } else {
            return STORY_STARRED_DATE + " ASC";
        }
    }
    
    public static Long nullIfZero(Long l) {
        if (l == null) return null;
        if (l.longValue() == 0L) return null;
        return l;
    }

    public static final Gson JsonHelper = new Gson();

    /**
     * A quick way to represent a list of strings as a single DB value. Though not particularly
     * efficient, this avoids having to add more DB tables to have one-to-many or many-to-many
     * relationships, since SQLite gets less stable as DB complexity increases.
     */
    public static String flattenStringList(List<String> list) {
        return JsonHelper.toJson(list);
    }

    public static List<String> unflattenStringList(String flat) {
        return JsonHelper.fromJson(flat, new TypeToken<List<String>>(){}.getType());
    }

    public static final String SYNC_METADATA_KEY_SESSION_FEED_SET = "session_feed_set";
    // DatabaseConstants.java: the feed list's team keys as TeamState.kt keeps them (TeamStateStore.kt).
    public static final String SYNC_METADATA_KEY_TEAM_STATE = "team_state";
}
