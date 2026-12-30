package com.newsblur.util;

public class PrefConstants {

    private PrefConstants() {} // util class - no instances

	public static final String PREFERENCES = "preferences";
	public static final String PREF_COOKIE = "login_cookie";
	public static final String PREF_UNIQUE_LOGIN = "login_unique";
    public static final String PREF_CUSTOM_SERVER = "custom_server";
    // PrefConstants.java: whether TeamStateStore.kt kept a team in the database (PrefsRepo.kt hasStoredTeamState).
    public static final String TEAM_STATE_STORED = "team_state_stored";
    // The team plan this account is on, from the feed list's user_profile (team/TeamBilling.kt TeamPlanViewer).
    public static final String TEAM_PLAN_VIEWER = "team_plan_viewer";

	public final static String USER_USERNAME = "username";
	public final static String USER_WEBSITE = "website";
	public final static String USER_BIO = "bio";
	public final static String USER_FEED_ADDRESS = "feed_address";
	public final static String USER_FEED_TITLE = "feed_link";
	public final static String USER_FOLLOWER_COUNT = "follower_count";
	public final static String USER_LOCATION = "location";
	public final static String USER_ID = "id";
	public final static String USER_PHOTO_SERVICE = "photo_service";
	public final static String USER_PHOTO_URL = "photo_url";
	public final static String USER_POPULAR_PUBLISHERS = "popular_publishers";
	public final static String USER_STORIES_LAST_MONTH = "stories_last_month";
	public final static String USER_AVERAGE_STORIES_PER_MONTH = "average_stories_per_month";
	public final static String USER_FOLLOWING_COUNT = "following_count";
	public final static String USER_SUBSCRIBER_COUNT = "subscribers_count";
	public final static String USER_SHARED_STORIES_COUNT = "shared_stories_count";

	public static final String IS_PREMIUM = "is_premium";
	public static final String IS_ARCHIVE = "is_archive";
    // True only for Premium Archive Extra, whose accounts also have is_archive.
    public static final String IS_ARCHIVE_EXTRA = "is_archive_extra";
    public static final String IS_PRO = "is_pro";
    public static final String IS_STAFF = "is_staff";
    // This month's usage credits as the server last sent them, /reader/feeds user_profile or a credit
    // endpoint's usage_credits and ai_credits keys, as JSON (network/domain/AiCredits.kt CreditsEnvelope).
    public static final String USAGE_CREDITS = "usage_credits";
    // PrefConstants.java: where builds before usage_credits kept the older ai_credits payload alone.
    public static final String LEGACY_AI_CREDITS = "ai_credits";
    // don't update key value for backward compat
	public static final String SUBSCRIPTION_EXPIRE = "premium_expire";

    public static final String EXT_TOKEN = "ext_token";
	
	public static final String PREFERENCE_TEXT_SIZE = "default_reading_text_size";
	public static final String PREFERENCE_LIST_TEXT_SIZE = "list_text_size";
	
	public static final String PREFERENCE_REGISTRATION_STATE = "registration_stage";

    public static final String PREFERENCE_INFREQUENT_CUTOFF = "infrequent cutoff";
	
    public static final String FEED_STORY_ORDER_PREFIX = "feed_order_";
    public static final String FEED_READ_FILTER_PREFIX = "feed_read_filter_";
    public static final String FEED_STORY_LIST_STYLE_PREFIX = "feed_list_style_";
    public static final String FOLDER_STORY_ORDER_PREFIX = "folder_order_";
    public static final String FOLDER_READ_FILTER_PREFIX = "folder_read_filter_";
    public static final String FOLDER_STORY_LIST_STYLE_PREFIX = "folder_list_style_";
	public static final String ALL_STORIES_FOLDER_NAME = "all_stories";
    public static final String ALL_SHARED_STORIES_FOLDER_NAME = "all_shared_stories";
    public static final String GLOBAL_SHARED_STORIES_FOLDER_NAME = "global_shared_stories";
    public static final String INFREQUENT_FOLDER_NAME = "infrequent_stories";
    public static final String DAILY_BRIEFING_FOLDER_NAME = "daily_briefing";
    public static final String WIDELY_READ_STORIES_FOLDER_NAME = "widely_read_stories";
    public static final String LONG_READS_FOLDER_NAME = "long_reads";
    public static final String GOOD_READS_FOLDER_NAME = "good_reads";
    public static final String TIMELESS_READS_FOLDER_NAME = "timeless_reads";

    public static final String DEFAULT_STORY_ORDER = "default_story_order";
    public static final String DEFAULT_READ_FILTER = "default_read_filter";
    // PrefConstants.java: synced per-feed/folder view_settings map and global default StoryListStyle (PrefsRepo.kt).
    public static final String PREFERENCE_VIEW_SETTINGS_JSON = "view_settings_json";
    public static final String PREFERENCE_DEFAULT_STORY_LIST_STYLE = "default_story_list_style";
    
    public static final String SHOW_PUBLIC_COMMENTS = "show_public_comments";

    public static final String FEED_DEFAULT_FEED_VIEW_PREFIX = "feed_default_feed_view_";

    public static final String DEFAULT_BROWSER = "default_browser";

    public static final String READ_STORIES_FOLDER_NAME = "read_stories";
    public static final String SAVED_STORIES_FOLDER_NAME = "saved_stories";

    public static final String STORIES_AUTO_OPEN_FIRST = "pref_auto_open_first_unread";
    public static final String STORIES_MARK_READ_ON_SCROLL = "pref_mark_read_on_scroll";
    public static final String STORIES_SHOW_PREVIEWS_STYLE = "pref_show_content_preview_style";
    public static final String STORIES_THUMBNAIL_STYLE = "pref_thumbnail_style";
    public static final String STORY_TOOLBAR_POSITION = "story_toolbar_position";
    public static final String READER_FULLSCREEN = "reader_fullscreen";
    public static final String STORY_LIST_FULLSCREEN = "story_list_fullscreen";
    public static final String FEED_LIST_FULLSCREEN = "feed_list_fullscreen";
    public static final String STORY_LIST_SPLIT_RATIO = "story_list_split_ratio";
    public static final String FEED_LIST_WIDTH_RATIO = "feed_list_width_ratio";
    public static final String STORY_MARK_READ_BEHAVIOR = "pref_story_mark_read_behavior";
    public static final String TIMELESS_STORY_MARK_READ_BEHAVIOR = "pref_timeless_story_mark_read_behavior";
    public static final String STORY_CLUSTERING = "story_clustering";
    public static final String CLUSTER_MODE = "cluster_mode";
    public static final String CLUSTER_MARK_READ = "cluster_mark_read";
    public static final String SPACING_STYLE = "pref_spacing_style";

    public static final String ENABLE_OFFLINE = "enable_offline";
    public static final String ENABLE_IMAGE_PREFETCH = "enable_image_prefetch";
    public static final String NETWORK_SELECT = "offline_network_select";
    public static final String KEEP_OLD_STORIES = "keep_old_stories";
    public static final String CACHE_AGE_SELECT = "cache_age_select";
    public static final String FEED_LIST_ORDER = "feed_list_order";

    public static final String NETWORK_SELECT_ANY = "ANY";
    public static final String NETWORK_SELECT_NOMO = "NOMO";
    public static final String NETWORK_SELECT_NOMONONME = "NOMONONME";

    public static final String CACHE_AGE_SELECT_2D = "CACHE_AGE_2D";
    public static final String CACHE_AGE_SELECT_7D = "CACHE_AGE_7D";
    public static final String CACHE_AGE_SELECT_14D = "CACHE_AGE_14D";
    public static final String CACHE_AGE_SELECT_30D = "CACHE_AGE_30D";
    public static final long CACHE_AGE_VALUE_2D = 1000L * 60L * 60L * 24L * 2L;
    public static final long CACHE_AGE_VALUE_7D = 1000L * 60L * 60L * 24L * 7L;
    public static final long CACHE_AGE_VALUE_14D = 1000L * 60L * 60L * 24L * 14L;
    public static final long CACHE_AGE_VALUE_30D = 1000L * 60L * 60L * 24L * 30L;

    public static final String ENABLE_ROW_GLOBAL_SHARED = "enable_row_global_shared";
    public static final String ENABLE_ROW_INFREQUENT_STORIES = "enable_row_infrequent_stories";
    public static final String ENABLE_ROW_DAILY_BRIEFING = "enable_row_daily_briefing";
    public static final String ENABLE_ROW_WIDELY_READ_STORIES = "enable_row_widely_read_stories";
    public static final String ENABLE_ROW_LONG_READS = "enable_row_long_reads";
    public static final String ENABLE_ROW_GOOD_READS = "enable_row_good_reads";
    public static final String ENABLE_ROW_TIMELESS_READS = "enable_row_timeless_reads";

    public static final String FEED_LIST_ORDER_ALPHABETICAL = "feed_list_order_alphabetical";
    public static final String FEED_LIST_ORDER_MOST_USED_AT_TOP = "feed_list_order_most_used_at_top";

    // LanguageChooserDialog.kt shows the language dialog once per device. Debug builds also read a language code
    // that forces it, with that language as the detected one, for screenshots.
    public static final String LANGUAGE_DIALOG_SEEN = "language_dialog_seen";
    public static final String LANGUAGE_DIALOG_DEBUG = "language_dialog_debug";

    public static final String THEME = "theme";
    public static final String REDUCE_MOTION = "reduce_motion";
    // PrefConstants.java: whether RealtimeUpdates.kt offers stories that arrive in the open list (NewStoriesPill.kt).
    public static final String SHOW_NEW_STORIES = "show_new_stories_pill";
    public static final String THEME_LIGHT_VARIANT = "theme_light_variant";
    public static final String THEME_DARK_VARIANT = "theme_dark_variant";
    public static final String THEME_GESTURE = "theme_gesture";
    public enum ThemeValue {
        AUTO,
        LIGHT,
        SEPIA,
        DARK,
        BLACK;
    }

    public static final String STATE_FILTER = "state_filter";

    public static final String LAST_VACUUM_TIME = "last_vacuum_time";

    public static final String LAST_CLEANUP_TIME = "last_cleanup_time";

    public static final String VOLUME_KEY_NAVIGATION = "volume_key_navigation";
    public static final String MARK_ALL_READ_CONFIRMATION = "pref_confirm_mark_all_read";
    public static final String MARK_RANGE_READ_CONFIRMATION = "pref_confirm_mark_range_read";

    public static final String LTR_GESTURE_ACTION = "ltr_gesture_action";
    public static final String RTL_GESTURE_ACTION = "rtl_gesture_action";

    public static final String ENABLE_NOTIFICATIONS = "enable_notifications";
    public static final String NOTIFICATIONS_PROMPT_SEEN = "notifications_prompt_seen";
    // PrefConstants.java: the last synced feed list's organize_prompt_due and site count, for OrganizePrompt.kt.
    public static final String ORGANIZE_PROMPT_DUE = "organize_prompt_due";
    public static final String ORGANIZE_PROMPT_SITES = "organize_prompt_sites";
    public static final String PUSH_TOKEN_REGISTERED = "push_token_registered";
    public static final String PUSH_TOKEN_REGISTERED_AT = "push_token_registered_at";
    public static final String SHOW_ASK_AI = "show_ask_ai";
    public static final String ASK_AI_MODEL = "ask_ai_model";

    public static final String READING_FONT = "reading_font";
    public static final String READER_CONTROLS_ALWAYS_VISIBLE = "reader_controls_always_visible";
    public static final String WIDGET_FEED_SET = "widget_feed_set";
    // PrefConstants.java: home screen widget pinned to a team folder (widget/TeamWidgetHelper.kt).
    public static final String WIDGET_TEAM_FOLDER_PATH = "widget_team_folder_path";
    public static final String WIDGET_TEAM_FOLDER_TITLE = "widget_team_folder_title";
    public static final String WIDGET_TEAM_NAME = "widget_team_name";
    public static final String WIDGET_TEAM_READ_MODE = "widget_team_read_mode";
    public static final String FEED_CHOOSER_LIST_ORDER = "feed_chooser_list_order";
    public static final String FEED_CHOOSER_FEED_ORDER = "feed_chooser_feed_order";
    public static final String FEED_CHOOSER_FOLDER_VIEW = "feed_chooser_folder_view";
    public static final String WIDGET_BACKGROUND = "widget_background";
    public static final String IN_APP_REVIEW = "in_app_review";
    public static final String LOAD_NEXT_ON_MARK_READ = "load_next_on_mark_read";
}
