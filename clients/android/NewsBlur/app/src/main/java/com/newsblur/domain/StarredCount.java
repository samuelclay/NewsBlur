package com.newsblur.domain;

import android.content.ContentValues;
import android.database.Cursor;

import java.util.Comparator;

import com.google.gson.annotations.SerializedName;
import com.newsblur.database.DatabaseConstants;

public class StarredCount {

    public static final String TOTAL_STARRED = "___TOTAL_STARRED";

	@SerializedName("count")
	public int count;

	@SerializedName("tag")
	public String tag;

	@SerializedName("feed_id")
	public String feedId;

    @SerializedName("is_highlights")
    public boolean isHighlights;

    // not vended via the API, but populated by us so we can sort
    public String feedTitle;

	public ContentValues getValues() {
		ContentValues values = new ContentValues();
		values.put(DatabaseConstants.STARREDCOUNTS_COUNT, count);
		values.put(DatabaseConstants.STARREDCOUNTS_TAG, tag);
		values.put(DatabaseConstants.STARREDCOUNTS_FEEDID, feedId);
        values.put(DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS, isHighlights ? 1 : 0);
		return values;
	}

	public static StarredCount fromCursor(Cursor cursor) {
		if (cursor.isBeforeFirst()) {
			cursor.moveToFirst();
		}
        StarredCount sc = new StarredCount();
        sc.count = cursor.getInt(cursor.getColumnIndex(DatabaseConstants.STARREDCOUNTS_COUNT));
        sc.tag = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STARREDCOUNTS_TAG));
        sc.feedId = cursor.getString(cursor.getColumnIndex(DatabaseConstants.STARREDCOUNTS_FEEDID));
        int highlightsIndex = cursor.getColumnIndex(DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS);
        sc.isHighlights = highlightsIndex >= 0 && cursor.getInt(highlightsIndex) > 0;
        return sc;
    }

    public boolean isTotalCount() {
        if (tag == null) return false;
        return tag.equals(TOTAL_STARRED);
    }

    public final static Comparator<StarredCount> StarredCountComparatorByTag = new Comparator<StarredCount>() {
        @Override
        public int compare(StarredCount sc1, StarredCount sc2) {
            // StarredCount.java: Always pin Highlights first under Saved Stories.
            if (sc1.isHighlights != sc2.isHighlights) {
                return sc1.isHighlights ? -1 : 1;
            }
            String tag1 = sc1.tag != null ? sc1.tag : "";
            String tag2 = sc2.tag != null ? sc2.tag : "";
            return String.CASE_INSENSITIVE_ORDER.compare(tag1, tag2);
        }
    };

}
