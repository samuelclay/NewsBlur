package com.newsblur.domain;

import java.io.Serializable;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Objects;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import android.content.ContentValues;
import android.database.Cursor;
import android.text.TextUtils;

import androidx.annotation.Nullable;

import com.google.gson.annotations.JsonAdapter;
import com.google.gson.annotations.SerializedName;

import com.newsblur.database.DatabaseConstants;
import com.newsblur.util.RawJsonText;
import com.newsblur.util.StateFilter;
import com.newsblur.util.StoryUtil;

public class Story implements Serializable {

	private static final long serialVersionUID = 7629596752129163308L;

    @Nullable
	public String id;

	@SerializedName("story_permalink")
	public String permalink;

	@SerializedName("share_user_ids")
	public String[] sharedUserIds;

	@SerializedName("shared_by_friends")
	public String[] friendUserIds = new String[]{};

	@SerializedName("read_status")
	public boolean read;

    @SerializedName("starred")
    public boolean starred;

    @SerializedName("starred_timestamp")
    public long starredTimestamp;

	@SerializedName("story_tags")
	public String[] tags;

	@SerializedName("user_tags")
    public String[] userTags = new String[]{};

    @SerializedName("highlights")
    public String[] highlights = new String[]{};

	@SerializedName("social_user_id")
	public String socialUserId;

	@SerializedName("source_user_id")
	public String sourceUserId;

	@SerializedName("story_title")
	public String title;

	@SerializedName("story_timestamp")
	public long timestamp;

    // NOTE: this is parsed and saved to the DB, but is *not* generally un-thawed when stories are fetched back from the DB, due to size
    @SerializedName("story_content")
    public String content;

    // this isn't actually a serialized field, but created client-size in StoryTypeAdapter
    public String shortContent;

	@SerializedName("story_authors")
	public String authors;

	@SerializedName("story_feed_id")
	public String feedId;

	@SerializedName("public_comments")
	public Comment[] publicComments;

	@SerializedName("friend_comments")
	public Comment[] friendsComments;

	// these are pseudo-comments that allow replying to empty shares
    @SerializedName("friend_shares")
	public Comment[] friendsShares;

	@SerializedName("intelligence")
	public Intelligence intelligence = new Intelligence();

    // Story.java: a story in a page served in relevance order carries its group (2 to -2) and its place, and any page
    // of an account with relevance carries its More like this (1) or Less like this (-1) and on a team site who chose it
    // (relevance/RelevanceLists.kt keeps them with the open list; they aren't stored with the story).
    @SerializedName("relevance_tier")
    public Integer relevanceTier;

    @SerializedName("relevance_rank")
    public Long relevanceRank;

    @SerializedName("relevance_vote")
    public Integer relevanceVote;

    @SerializedName("relevance_voted_by")
    public String relevanceVotedBy;

    // AI prompt classifiers that matched this story. Saved with the story so the reading header
    // can show them offline, see PromptClassifierMatch.kt.
    @SerializedName("prompt_classifiers")
    public PromptClassifierMatch[] promptClassifiers = PromptClassifierMatch.EMPTY;

    @SerializedName("story_hash")
    public String storyHash;

    // Who on the team read this story and when, [[user id, Unix time], ...], first reader first (apps/team/reads.py,
    // TeamReadStatus.kt). Null when the story isn't a team story for this reader, which is every story of an account on
    // no team; empty when nobody on the team has read it yet.
    @SerializedName("team_reads")
    public long[][] teamReads;

    // Reading together state (Step 17: claim, assignment, status, must read, reactions, comments) kept as JSON text so
    // Story stays Serializable and mirrors SQLite STORY_TEAM_STORY directly.
    @SerializedName("team_story")
    @JsonAdapter(RawJsonText.class)
    public String teamStoryJson;

    // Username of the last teammate who edited this saved story's shared team note (Step 17 Q8).
    @SerializedName("team_notes_by")
    public String teamNotesBy;

    // Saved story's note (personal or shared team note on team saves).
    @SerializedName("user_notes")
    public String userNotes;

    // NOTE: declared as HashMap (not Map) so Gson creates a java.util.HashMap instead of
    // its internal LinkedTreeMap. LinkedTreeMap is not Serializable, which caused a
    // NotSerializableException when Android tried to save a Story into an activity's
    // saved-instance-state Bundle. See Play crash 812322145eb6ef2abf80c9ad17b66368.
    @SerializedName("secure_image_urls")
    public HashMap<String, String> secureImageUrls;

    @SerializedName("secure_image_thumbnails")
    public HashMap<String, String> secureImageThumbnails;

    @SerializedName("has_modifications")
    public boolean hasModifications;

    // Story.java: set when the reader's Hide Text patterns removed text from content
    // (apps/analyzer/hidden_text.py), which ReadingItemFragment.kt offers to show again.
    // The key is absent otherwise. Added in BlurDatabase.java version 14.
    @SerializedName("has_hidden_text")
    public boolean hasHiddenText;

    @SerializedName("cluster_stories")
    public ClusterStory[] clusterStories = ClusterStory.EMPTY;

    // NOTE: this is parsed and saved to the DB, but is *not* generally un-thawed when stories are fetched back from the DB
    @SerializedName("image_urls")
    public String[] imageUrls;

    // not yet vended by the API, but tracked locally and fudged (see SyncService) for remote stories
    public long lastReadTimestamp = 0L;

    // non-API and only set once when story is pushed to DB so it can be selected upon
    public String searchHit = "";

    // non-API, though it probably could/should be. populated on first story ingest if thumbnails are turned on
    public String thumbnailUrl;

    // non-API, but tracked locally and fudged (see SyncService) to implement ordering of gobal shared stories
    public long sharedTimestamp = 0L;

    // non-API, but indicates that the story came from the infrequent-feeds river
    public boolean infrequent;

    // non-API, only used to style the Daily Briefing summary row in the story list
    public boolean isBriefingSummary;

    // these properties are associated with stories, but only available if the record was joined on other tables
    // when queried and thus are not generally thawed.  calling bindExternValues() immediately after fromCursor()
    // will populate them iff the cursor was from a joined query
    public String extern_feedColor;
    public String extern_feedFade;
    public int extern_intelTotalScore;
    public String extern_faviconUrl;
    public String extern_faviconTextColor;
    public String extern_faviconBorderColor;
    public String extern_feedTitle;

	public ContentValues getValues() {
		final ContentValues values = new ContentValues();
        String safeTitle = title == null ? "" : title;
		values.put(DatabaseConstants.STORY_ID, id);
		values.put(DatabaseConstants.STORY_TITLE, safeTitle.replace("\n", " ").replace("\r", " "));
		values.put(DatabaseConstants.STORY_TIMESTAMP, timestamp);
        values.put(DatabaseConstants.STORY_CONTENT, content);
        values.put(DatabaseConstants.STORY_SHORT_CONTENT, shortContent);
		values.put(DatabaseConstants.STORY_PERMALINK, permalink);
		values.put(DatabaseConstants.STORY_AUTHORS, authors);
		values.put(DatabaseConstants.STORY_SOCIAL_USER_ID, socialUserId);
		values.put(DatabaseConstants.STORY_SOURCE_USER_ID, sourceUserId);
		values.put(DatabaseConstants.STORY_SHARED_USER_IDS, StoryUtil.nullSafeJoin(",", sharedUserIds));
		values.put(DatabaseConstants.STORY_FRIEND_USER_IDS, StoryUtil.nullSafeJoin(",", friendUserIds));
		values.put(DatabaseConstants.STORY_INTELLIGENCE_AUTHORS, intelligence.intelligenceAuthors);
		values.put(DatabaseConstants.STORY_INTELLIGENCE_FEED, intelligence.intelligenceFeed);
		values.put(DatabaseConstants.STORY_INTELLIGENCE_TAGS, intelligence.intelligenceTags);
		values.put(DatabaseConstants.STORY_INTELLIGENCE_TITLE, intelligence.intelligenceTitle);
        values.put(DatabaseConstants.STORY_INTELLIGENCE_TOTAL, intelligence.calcTotalIntel());
		values.put(DatabaseConstants.STORY_TAGS, StoryUtil.nullSafeJoin(",", tags));
		values.put(DatabaseConstants.STORY_USER_TAGS, StoryUtil.nullSafeJoin(",", userTags));
		values.put(DatabaseConstants.STORY_HIGHLIGHTS, encodeHighlights(highlights));
		values.put(DatabaseConstants.STORY_READ, read);
		values.put(DatabaseConstants.STORY_STARRED, starred);
		values.put(DatabaseConstants.STORY_STARRED_DATE, starredTimestamp);
		values.put(DatabaseConstants.STORY_FEED_ID, feedId);
        values.put(DatabaseConstants.STORY_HASH, storyHash);
        values.put(DatabaseConstants.STORY_IMAGE_URLS, StoryUtil.nullSafeJoin(",", imageUrls));
        values.put(DatabaseConstants.STORY_LAST_READ_DATE, lastReadTimestamp);
        values.put(DatabaseConstants.STORY_SHARED_DATE, sharedTimestamp);
        values.put(DatabaseConstants.STORY_SEARCH_HIT, searchHit);
        values.put(DatabaseConstants.STORY_THUMBNAIL_URL, thumbnailUrl);
        values.put(DatabaseConstants.STORY_INFREQUENT, infrequent);
        values.put(DatabaseConstants.STORY_HAS_MODIFICATIONS, hasModifications);
        values.put(DatabaseConstants.STORY_HAS_HIDDEN_TEXT, hasHiddenText);
        values.put(DatabaseConstants.STORY_CLUSTER_STORIES, DatabaseConstants.JsonHelper.toJson(clusterStories));
        values.put(DatabaseConstants.STORY_PROMPT_CLASSIFIERS, PromptClassifierMatch.toJson(promptClassifiers));
        values.put(DatabaseConstants.STORY_TEAM_READS, teamReadsToJson(teamReads));
        values.put(DatabaseConstants.STORY_TEAM_STORY, teamStoryJson);
        values.put(DatabaseConstants.STORY_TEAM_NOTES_BY, teamNotesBy);
        values.put(DatabaseConstants.STORY_USER_NOTES, userNotes);
		return values;
	}

	public static Story fromCursor(final Cursor cursor) {
		if (cursor.isBeforeFirst()) {
			cursor.moveToFirst();
		}
		Story story = new Story();
		story.authors = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_AUTHORS));
		story.shortContent = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_SHORT_CONTENT));
		story.title = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_TITLE));
		story.timestamp = cursor.getLong(cursor.getColumnIndex(DatabaseConstants.STORY_TIMESTAMP));
		story.socialUserId = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_SOCIAL_USER_ID));
		story.sourceUserId = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_SOURCE_USER_ID));
		story.permalink = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_PERMALINK));
		story.sharedUserIds = TextUtils.split(cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_SHARED_USER_IDS)), ",");
		story.friendUserIds = TextUtils.split(cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_FRIEND_USER_IDS)), ",");
		story.intelligence.intelligenceAuthors = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_INTELLIGENCE_AUTHORS));
		story.intelligence.intelligenceFeed = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_INTELLIGENCE_FEED));
		story.intelligence.intelligenceTags = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_INTELLIGENCE_TAGS));
		story.intelligence.intelligenceTitle = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_INTELLIGENCE_TITLE));
		story.read = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_READ)) > 0;
		story.starred = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_STARRED)) > 0;
		story.starredTimestamp = cursor.getLong(cursor.getColumnIndex(DatabaseConstants.STORY_STARRED_DATE));
		story.tags = TextUtils.split(cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_TAGS)), ",");
		story.highlights = decodeHighlights(cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_HIGHLIGHTS)));
		story.userTags = TextUtils.split(cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_USER_TAGS)), ",");
		story.feedId = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_FEED_ID));
		story.id = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_ID));
        story.storyHash = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_HASH));
        story.lastReadTimestamp = cursor.getLong(cursor.getColumnIndex(DatabaseConstants.STORY_LAST_READ_DATE));
        story.sharedTimestamp = cursor.getLong(cursor.getColumnIndex(DatabaseConstants.STORY_SHARED_DATE));
		story.thumbnailUrl = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_THUMBNAIL_URL));
		story.hasModifications = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_HAS_MODIFICATIONS)) > 0;
        int hiddenTextIndex = cursor.getColumnIndex(DatabaseConstants.STORY_HAS_HIDDEN_TEXT);
        story.hasHiddenText = hiddenTextIndex >= 0 && cursor.getInt(hiddenTextIndex) > 0;
        String clusterStoriesJson = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STORY_CLUSTER_STORIES));
        story.clusterStories = ClusterStory.fromJson(clusterStoriesJson);
        int promptClassifiersIndex = cursor.getColumnIndex(DatabaseConstants.STORY_PROMPT_CLASSIFIERS);
        story.promptClassifiers = promptClassifiersIndex < 0
                ? PromptClassifierMatch.EMPTY
                : PromptClassifierMatch.fromJson(cursor.getString(promptClassifiersIndex));
        int teamReadsIndex = cursor.getColumnIndex(DatabaseConstants.STORY_TEAM_READS);
        story.teamReads = teamReadsIndex < 0 ? null : teamReadsFromJson(cursor.getString(teamReadsIndex));
        int teamStoryIndex = cursor.getColumnIndex(DatabaseConstants.STORY_TEAM_STORY);
        story.teamStoryJson = teamStoryIndex < 0 ? null : cursor.getString(teamStoryIndex);
        int teamNotesByIndex = cursor.getColumnIndex(DatabaseConstants.STORY_TEAM_NOTES_BY);
        story.teamNotesBy = teamNotesByIndex < 0 ? null : cursor.getString(teamNotesByIndex);
        int userNotesIndex = cursor.getColumnIndex(DatabaseConstants.STORY_USER_NOTES);
        story.userNotes = userNotesIndex < 0 ? null : cursor.getString(userNotesIndex);
		return story;
	}

    /**
     * Returns a shallow copy of this Story with the heaviest, non-essential fields cleared.
     * Use when placing a Story into a Fragment argument Bundle to keep the activity's saved
     * state small. Reading fragments (one per story in the Reading ViewPager) re-fetch their
     * content through the ReadingItemViewModel, so these fields don't need to persist across
     * activity-stop / process-death rehydration.
     *
     * Without this the fragment args for a large reading session can push the saved-state
     * Bundle past the 1MB Binder transaction limit, triggering
     * android.os.TransactionTooLargeException at activityStopped.
     * See Play crash id 313659223e4fd44c9953ab2cd7b29706.
     */
    public Story copyForBundle() {
        Story copy = new Story();
        copy.id = id;
        copy.permalink = permalink;
        copy.sharedUserIds = sharedUserIds;
        copy.friendUserIds = friendUserIds;
        copy.read = read;
        copy.starred = starred;
        copy.starredTimestamp = starredTimestamp;
        copy.tags = tags;
        copy.userTags = userTags;
        copy.highlights = highlights;
        copy.socialUserId = socialUserId;
        copy.sourceUserId = sourceUserId;
        copy.title = title;
        copy.timestamp = timestamp;
        copy.authors = authors;
        copy.feedId = feedId;
        copy.intelligence = intelligence;
        copy.promptClassifiers = promptClassifiers;
        copy.storyHash = storyHash;
        copy.teamReads = teamReads;
        copy.teamStoryJson = teamStoryJson;
        copy.teamNotesBy = teamNotesBy;
        copy.userNotes = userNotes;
        copy.hasModifications = hasModifications;
        copy.hasHiddenText = hasHiddenText;
        copy.lastReadTimestamp = lastReadTimestamp;
        copy.searchHit = searchHit;
        copy.thumbnailUrl = thumbnailUrl;
        copy.sharedTimestamp = sharedTimestamp;
        copy.infrequent = infrequent;
        copy.isBriefingSummary = isBriefingSummary;
        copy.extern_feedColor = extern_feedColor;
        copy.extern_feedFade = extern_feedFade;
        copy.extern_intelTotalScore = extern_intelTotalScore;
        copy.extern_faviconUrl = extern_faviconUrl;
        copy.extern_faviconTextColor = extern_faviconTextColor;
        copy.extern_faviconBorderColor = extern_faviconBorderColor;
        copy.extern_feedTitle = extern_feedTitle;
        // deliberately skipped: content, shortContent, imageUrls, secureImageUrls,
        // secureImageThumbnails, publicComments, friendsComments, friendsShares, clusterStories
        return copy;
    }

    /** Story.java stores team_reads as JSON text, or null for a story that isn't a team story. */
    @Nullable
    public static String teamReadsToJson(@Nullable long[][] teamReads) {
        if (teamReads == null) return null;
        return new com.google.gson.Gson().toJson(teamReads);
    }

    @Nullable
    public static long[][] teamReadsFromJson(@Nullable String json) {
        if (TextUtils.isEmpty(json)) return null;
        try {
            return new com.google.gson.Gson().fromJson(json, long[][].class);
        } catch (com.google.gson.JsonParseException e) {
            return null;
        }
    }

    // Story.java stores highlights as a JSON array in SQLite so commas inside highlighted passages survive round-trips.
    public static String encodeHighlights(@Nullable String[] highlights) {
        if (highlights == null || highlights.length == 0) return "";
        return encodeHighlights(Arrays.asList(highlights));
    }

    public static String encodeHighlights(@Nullable List<String> highlights) {
        if (highlights == null || highlights.isEmpty()) return "";
        List<String> clean = new ArrayList<>(highlights.size());
        for (String h : highlights) {
            if (h != null && !h.isEmpty()) {
                clean.add(h);
            }
        }
        if (clean.isEmpty()) return "";
        return DatabaseConstants.JsonHelper.toJson(clean);
    }

    public static String[] decodeHighlights(@Nullable String raw) {
        if (raw == null || raw.isEmpty()) return new String[]{};
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) return new String[]{};
        if (trimmed.startsWith("[")) {
            try {
                String[] parsed = DatabaseConstants.JsonHelper.fromJson(trimmed, String[].class);
                if (parsed == null) return new String[]{};
                List<String> clean = new ArrayList<>(parsed.length);
                for (String h : parsed) {
                    if (h != null && !h.isEmpty()) {
                        clean.add(h);
                    }
                }
                return clean.toArray(new String[0]);
            } catch (RuntimeException ignored) {
                // Fall back to legacy comma-separated highlights written before JSON encoding.
            }
        }
        String[] parts = raw.split(",");
        List<String> clean = new ArrayList<>(parts.length);
        for (String part : parts) {
            if (part != null && !part.isEmpty()) {
                clean.add(part);
            }
        }
        return clean.toArray(new String[0]);
    }

    public void bindExternValues(Cursor cursor) {
        extern_feedColor = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_FAVICON_COLOR));
        extern_feedFade = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_FAVICON_FADE));
        extern_intelTotalScore = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STORY_INTELLIGENCE_TOTAL));
        extern_faviconUrl = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_FAVICON_URL));
        extern_faviconTextColor = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_FAVICON_TEXT));
        extern_faviconBorderColor = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_FAVICON_BORDER));
        extern_feedTitle = cursor.getString(cursor.getColumnIndex(DatabaseConstants.FEED_TITLE));
    }

	public static class Intelligence implements Serializable {
		private static final long serialVersionUID = -1314486209455376731L;

		@SerializedName("feed")
		public int intelligenceFeed = 0;

		@SerializedName("author")
		public int intelligenceAuthors = 0;

		@SerializedName("author_regex")
		public int intelligenceAuthorRegex = 0;

		@SerializedName("tags")
		public int intelligenceTags = 0;

		@SerializedName("title")
		public int intelligenceTitle = 0;

		@SerializedName("title_regex")
		public int intelligenceTitleRegex = 0;

		@SerializedName("text")
		public int intelligenceText = 0;

		@SerializedName("text_regex")
		public int intelligenceTextRegex = 0;

		@SerializedName("url")
		public int intelligenceUrl = 0;

		@SerializedName("url_regex")
		public int intelligenceUrlRegex = 0;

		@SerializedName("prompt")
		public int intelligencePrompt = 0;

        public int calcTotalIntel() {
            // Mirrors apps/analyzer/models.py:compute_story_score. The AI prompt score is a
            // classifier like any other (+1 focus match, -1 hidden match, 0 when it didn't match),
            // so a manual super dislike (-2) outranks everything, then the strongest like, then
            // the strongest dislike, then the feed.
            int min = 0;
            min = Math.min(min, intelligenceAuthors);
            min = Math.min(min, intelligenceAuthorRegex);
            min = Math.min(min, intelligenceTags);
            min = Math.min(min, intelligenceTitle);
            min = Math.min(min, intelligenceTitleRegex);
            min = Math.min(min, intelligenceText);
            min = Math.min(min, intelligenceTextRegex);
            min = Math.min(min, intelligenceUrl);
            min = Math.min(min, intelligenceUrlRegex);
            min = Math.min(min, intelligencePrompt);

            if (min <= -2) return min;

            int max = 0;
            max = Math.max(max, intelligenceAuthors);
            max = Math.max(max, intelligenceAuthorRegex);
            max = Math.max(max, intelligenceTags);
            max = Math.max(max, intelligenceTitle);
            max = Math.max(max, intelligenceTitleRegex);
            max = Math.max(max, intelligenceText);
            max = Math.max(max, intelligenceTextRegex);
            max = Math.max(max, intelligenceUrl);
            max = Math.max(max, intelligenceUrlRegex);
            max = Math.max(max, intelligencePrompt);

            if (max > 0) return max;
            if (min < 0) return min;

            return intelligenceFeed;
        }
	}

    public boolean isStoryVisibleInState(StateFilter state) {
        int score = intelligence.calcTotalIntel();
        switch (state) {
        case ALL:
            return true;
        case SOME:
            return (score >= 0);
        case NEUT:
            return (score == 0);
        case BEST:
            return (score > 0);
        case NEG:
            return (score < 0);
        case SAVED:
            return (starred);
        default:
            return true;
        }
    }

    /**
     * Custom equality based on storyID/feedID equality so that a Set can de-duplicate story objects.
     */
    @Override
    public boolean equals(Object o) {
        if (o == null) return false;
        if (!(o instanceof Story)) return false;
        Story s = (Story) o;
        return ( (this.id == null ? s.id == null : this.id.equals(s.id)) && (this.feedId == null ? s.feedId == null : this.feedId.equals(s.feedId)) );
    }

    /**
     * Per the contract of Object, since we redefined equals(), we have to redefine hashCode().
     */
    @Override
    public int hashCode() {
        if (storyHash != null) return storyHash.hashCode();
        int result = 17;
        if (this.id == null) { result = 37*result; } else { result = 37*result + this.id.hashCode();}
        if (this.feedId == null) { result = 37*result; } else { result = 37*result + this.feedId.hashCode();}
        return result;
    }


    /**
     * Detect as quickly as possible if this story is different in any visible way from
     * the provided story, *assuming it represents the same story*.
     */
    public boolean isChanged(Story s) {
        // only check mutable params
        if (s.read != read) return false;
        if (s.starred != starred) return false;
        if (!Arrays.deepEquals(s.sharedUserIds, sharedUserIds)) return false;
        if (!Arrays.deepEquals(s.friendUserIds, friendUserIds)) return false;
        if (!Arrays.deepEquals(s.publicComments, publicComments)) return false;
        if (!Arrays.deepEquals(s.friendsComments, friendsComments)) return false;
        if (!Arrays.deepEquals(s.friendsShares, friendsShares)) return false;
        if (!Arrays.deepEquals(s.clusterStories, clusterStories)) return false;
        if (!Arrays.deepEquals(s.promptClassifiers, promptClassifiers)) return false;
        if (s.intelligence.calcTotalIntel() != intelligence.calcTotalIntel()) return false;
        return true;
    }

    private static final Pattern ytSniff1 = Pattern.compile("youtube\\.com/embed/([A-Za-z0-9_-]+)", Pattern.CASE_INSENSITIVE);
    private static final Pattern ytSniff2 = Pattern.compile("youtube\\.com/v/([A-Za-z0-9_-]+)", Pattern.CASE_INSENSITIVE);
    private static final Pattern ytSniff3 = Pattern.compile("ytimg\\.com/vi/([A-Za-z0-9_-]+)", Pattern.CASE_INSENSITIVE);
    private static final Pattern ytSniff4 = Pattern.compile("youtube\\.com/watch\\?v=([A-Za-z0-9_-]+)", Pattern.CASE_INSENSITIVE);
    private static final String YT_THUMB_PRE = "https://img.youtube.com/vi/";
    private static final String YT_THUMB_POST = "/0.jpg";

    public static String guessStoryThumbnailURL(Story story) {
        String content = story.content;
        
        String ytUrl = null;
        if (content != null && !content.isEmpty()) {
            if (ytUrl == null) {
                Matcher m = ytSniff1.matcher(content);
                if (m.find()) ytUrl = m.group(1);
            }
            if (ytUrl == null) {
                Matcher m = ytSniff2.matcher(content);
                if (m.find()) ytUrl = m.group(1);
            }
            if (ytUrl == null) {
                Matcher m = ytSniff3.matcher(content);
                if (m.find()) ytUrl = m.group(1);
            }
            if (ytUrl == null) {
                Matcher m = ytSniff4.matcher(content);
                if (m.find()) ytUrl = m.group(1);
            }
        }
        if (ytUrl != null) {
            return YT_THUMB_PRE + ytUrl + YT_THUMB_POST;
        }

        if (story.imageUrls != null && story.imageUrls.length > 0) {
            String thumbnail = story.imageUrls[0];
            if (thumbnail.startsWith("http://") && story.secureImageThumbnails != null && story.secureImageThumbnails.containsKey(thumbnail)){
                thumbnail = story.secureImageThumbnails.get(thumbnail);
            }
            return thumbnail;
        }
        return null;
    }

    public static class ClusterStory implements Serializable {
        private static final ClusterStory[] EMPTY = new ClusterStory[0];

        private static final long serialVersionUID = 1L;

        @SerializedName("story_feed_id")
        public String feedId;

        @SerializedName("story_hash")
        public String storyHash;

        @SerializedName("story_title")
        public String title;

        @SerializedName("story_timestamp")
        public long timestamp;

        @SerializedName("story_authors")
        public String authors;

        @SerializedName("score")
        public int score;

        @SerializedName("cluster_tier")
        public String clusterTier;

        @SerializedName("read_status")
        public boolean read;

        @SerializedName("image_urls")
        public String[] imageUrls;

        // See note on Story.secureImageUrls above - HashMap ensures Java Serialization works.
        @SerializedName("secure_image_thumbnails")
        public HashMap<String, String> secureImageThumbnails;

        public String getThumbnailUrl() {
            if (imageUrls == null || imageUrls.length == 0) return null;
            String thumbnail = imageUrls[0];
            if (thumbnail.startsWith("http://") && secureImageThumbnails != null && secureImageThumbnails.containsKey(thumbnail)) {
                thumbnail = secureImageThumbnails.get(thumbnail);
            }
            return thumbnail;
        }

        public static ClusterStory[] fromJson(String json) {
            if (TextUtils.isEmpty(json) || "[]".equals(json) || "null".equals(json)) {
                return EMPTY;
            }

            ClusterStory[] clusterStories = DatabaseConstants.JsonHelper.fromJson(json, ClusterStory[].class);
            return clusterStories == null ? EMPTY : clusterStories;
        }

        @Override
        public boolean equals(Object other) {
            if (this == other) return true;
            if (!(other instanceof ClusterStory)) return false;

            ClusterStory clusterStory = (ClusterStory) other;
            return timestamp == clusterStory.timestamp &&
                score == clusterStory.score &&
                read == clusterStory.read &&
                Objects.equals(feedId, clusterStory.feedId) &&
                Objects.equals(storyHash, clusterStory.storyHash) &&
                Objects.equals(title, clusterStory.title) &&
                Objects.equals(authors, clusterStory.authors) &&
                Objects.equals(clusterTier, clusterStory.clusterTier) &&
                Arrays.equals(imageUrls, clusterStory.imageUrls);
        }

        @Override
        public int hashCode() {
            int result = Objects.hash(feedId, storyHash, title, timestamp, authors, score, clusterTier, read);
            result = 31 * result + Arrays.hashCode(imageUrls);
            return result;
        }
    }

}
