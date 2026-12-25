package com.newsblur.database;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.HashMap;
import java.util.Map;
import java.util.Set;

public class BlurDatabase extends SQLiteOpenHelper {

	public final static String DB_NAME = "blur.db";
	static final int VERSION = 16;

	public BlurDatabase(Context context) {
		this(context, DB_NAME);
	}

	BlurDatabase(Context context, String dbName) {
		super(context, dbName, null, VERSION);
	}

	@Override
	public void onCreate(SQLiteDatabase db) {
		createTables(db);
	}

	private static void createTables(SQLiteDatabase db) {
		db.execSQL(DatabaseConstants.FEED_SQL);
		db.execSQL(DatabaseConstants.SOCIAL_FEED_SQL);
		db.execSQL(DatabaseConstants.FOLDER_SQL);
		db.execSQL(DatabaseConstants.USER_SQL);
		db.execSQL(DatabaseConstants.STORY_SQL);
        ClusterReadStore.createTables(db);
        db.execSQL(DatabaseConstants.READING_SESSION_SQL);
        db.execSQL(DatabaseConstants.READING_SESSION_INDEX_SQL);
        db.execSQL(DatabaseConstants.STORY_TEXT_SQL);
		db.execSQL(DatabaseConstants.COMMENT_SQL);
		db.execSQL(DatabaseConstants.REPLY_SQL);
		db.execSQL(DatabaseConstants.CLASSIFIER_SQL);
		db.execSQL(DatabaseConstants.SOCIALFEED_STORIES_SQL);
        db.execSQL(DatabaseConstants.STARREDCOUNTS_SQL);
        db.execSQL(DatabaseConstants.SAVED_SEARCH_SQL);
        db.execSQL(DatabaseConstants.ACTION_SQL);
        db.execSQL(DatabaseConstants.NOTIFY_DISMISS_SQL);
        db.execSQL(DatabaseConstants.FEED_TAGS_SQL);
        db.execSQL(DatabaseConstants.FEED_AUTHORS_SQL);
        db.execSQL(DatabaseConstants.SYNC_METADATA_SQL);
        db.execSQL(DatabaseConstants.CUSTOM_ICON_SQL);
	}

	@Override
	public void onOpen(SQLiteDatabase db) {
		super.onOpen(db);
		db.enableWriteAheadLogging();
	}

	void dropAndRecreateTables() {
		SQLiteDatabase db = getWritableDatabase();
		// BlurDatabaseHelper.java also serves readers outside RW_MUTEX. Publish the reset as one SQLite commit.
		db.beginTransaction();
		try {
			dropAndRecreateTables(db);
			db.setTransactionSuccessful();
		} finally {
			db.endTransaction();
		}
	}

	private void dropAndRecreateTables(SQLiteDatabase db) {
		ClusterReadStore.dropTables(db);
		String drop = "DROP TABLE IF EXISTS ";
		db.execSQL(drop + DatabaseConstants.FEED_TABLE);
		db.execSQL(drop + DatabaseConstants.SOCIALFEED_TABLE);
		db.execSQL(drop + DatabaseConstants.FOLDER_TABLE);
		db.execSQL(drop + DatabaseConstants.STORY_TABLE);
        db.execSQL(drop + DatabaseConstants.READING_SESSION_TABLE);
        db.execSQL(drop + DatabaseConstants.STORY_TEXT_TABLE);
		db.execSQL(drop + DatabaseConstants.USER_TABLE);
		db.execSQL(drop + DatabaseConstants.COMMENT_TABLE);
		db.execSQL(drop + DatabaseConstants.REPLY_TABLE);
		db.execSQL(drop + DatabaseConstants.CLASSIFIER_TABLE);
		db.execSQL(drop + DatabaseConstants.SOCIALFEED_STORY_MAP_TABLE);
		db.execSQL(drop + DatabaseConstants.STARREDCOUNTS_TABLE);
		db.execSQL(drop + DatabaseConstants.SAVED_SEARCH_TABLE);
		db.execSQL(drop + DatabaseConstants.ACTION_TABLE);
        db.execSQL(drop + DatabaseConstants.NOTIFY_DISMISS_TABLE);
        db.execSQL(drop + DatabaseConstants.FEED_TAGS_TABLE);
        db.execSQL(drop + DatabaseConstants.FEED_AUTHORS_TABLE);
        db.execSQL(drop + DatabaseConstants.SYNC_METADATA_TABLE);
        db.execSQL(drop + DatabaseConstants.CUSTOM_ICON_TABLE);

		onCreate(db);
	}

    @Override
    public void onUpgrade(SQLiteDatabase db, int previousVersion, int nextVersion) {
        if (previousVersion < 6) {
            // Versions before 6 predate the incremental steps below, so start over.
            dropAndRecreateTables(db);
            return;
        }
        // Older BlurDatabase.java resets committed each DROP/CREATE independently, leaving the
        // user_version intact after an interruption. Recreate only missing schema objects. Tables
        // created here already have the latest columns, so only migrate tables that existed before.
        Map<String, String> existingSql = new HashMap<>();
        try (Cursor rows = db.query("sqlite_master", new String[]{"name", "sql"}, "type = 'table'",
                null, null, null, null)) {
            while (rows.moveToNext()) existingSql.put(rows.getString(0), rows.getString(1));
        }
        Set<String> existing = existingSql.keySet();
        boolean repairMissingSchema = previousVersion < 13 && nextVersion >= 13;
        if (repairMissingSchema) {
            createTables(db);
        }
        // Each step runs only when the upgrade crosses its version, so an upgrade from any
        // version 6 or later chains through every later step and keeps cached stories,
        // queued offline actions, and cluster receipts.
        if (previousVersion < 9 && existing.contains(DatabaseConstants.FOLDER_TABLE)) {
            // Folder.java reconstructs segment keys from the cached parent list. Display
            // paths can collide when a folder title contains the hierarchy separator.
            db.execSQL("ALTER TABLE " + DatabaseConstants.FOLDER_TABLE + " RENAME TO folders_legacy");
            db.execSQL(DatabaseConstants.FOLDER_SQL);
            try (Cursor cursor = db.query("folders_legacy", null, null, null, null, null, null)) {
                while (cursor.moveToNext()) {
                    db.insertOrThrow(DatabaseConstants.FOLDER_TABLE, null,
                            com.newsblur.domain.Folder.fromCursor(cursor).getValues());
                }
            }
            db.execSQL("DROP TABLE folders_legacy");
        }
        if (previousVersion < 10) {
            // ClusterReadStore.kt upgrades membership without replacing cached stories, actions, or receipts.
            if (previousVersion < 8) {
                ClusterReadStore.createTables(db);
            } else if (existing.contains(ClusterReadStore.MEMBERS)) {
                ClusterReadStore.addMemberMetadata(db);
            }
        }
        // ClusterReadStore.kt can recover memberships from the parent story JSON. Local read receipts
        // are independent and take precedence over that snapshot; backfill never rewrites them.
        if (previousVersion < 10 || (repairMissingSchema && !existing.contains(ClusterReadStore.MEMBERS))) {
            ClusterReadStore.backfill(db);
        }
        if (previousVersion < 11) {
            // BlurDatabaseHelper.java reads custom_icons during startup. Repair missing tables
            // without discarding cached stories, existing icons, or queued offline actions.
            db.execSQL(DatabaseConstants.CUSTOM_ICON_SQL);
        }
        if (previousVersion < 12 && nextVersion >= 12) {
            // Story.java keeps matched AI prompt classifiers for the reading header. stories_last_month
            // fed the trainer's AI cost estimates, now removed (DatabaseConstants.java).
            if (existing.contains(DatabaseConstants.STORY_TABLE)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STORY_PROMPT_CLASSIFIERS + " TEXT");
            }
            if (existing.contains(DatabaseConstants.FEED_TABLE)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.FEED_TABLE + " ADD COLUMN " +
                        DatabaseConstants.FEED_STORIES_LAST_MONTH + " INTEGER");
            }
        }
        if (previousVersion < 14 && nextVersion >= 14) {
            // Story.java and the cached Text view keep has_hidden_text for the reading header's
            // "Show hidden text" link (ReadingItemFragment.kt).
            if (existing.contains(DatabaseConstants.STORY_TABLE)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STORY_HAS_HIDDEN_TEXT + " INTEGER");
            }
            if (existing.contains(DatabaseConstants.STORY_TEXT_TABLE)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TEXT_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STORY_TEXT_HAS_HIDDEN_TEXT + " INTEGER");
            }
        }
        boolean needsHighlightsColumn = existing.contains(DatabaseConstants.STARREDCOUNTS_TABLE) &&
                !tableSqlHasColumn(existingSql.get(DatabaseConstants.STARREDCOUNTS_TABLE),
                        DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS);
        if (previousVersion < 15 && nextVersion >= 15 && needsHighlightsColumn) {
            // StarredCount.java stores the server's is_highlights flag so Highlights pins above saved tags.
            db.execSQL("ALTER TABLE " + DatabaseConstants.STARREDCOUNTS_TABLE + " ADD COLUMN " +
                    DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS + " INTEGER DEFAULT 0");
            needsHighlightsColumn = false;
        }
        if (previousVersion < 16 && nextVersion >= 16) {
            // BlurDatabase.java ensures is_highlights exists for pre-merge v15 dev DBs and indexes session_story_hash
            // so BlurDatabaseHelper IN-batch checks avoid full scans.
            if (needsHighlightsColumn) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STARREDCOUNTS_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS + " INTEGER DEFAULT 0");
            }
            db.execSQL(DatabaseConstants.READING_SESSION_INDEX_SQL);
        }
    }

    private static boolean tableSqlHasColumn(String tableSql, String column) {
        return tableSql != null && tableSql.contains(column);
    }

    @Override
    public void onDowngrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        dropAndRecreateTables(db);
    }

    public SQLiteDatabase getRO() {
        return getReadableDatabase();
    }

    public SQLiteDatabase getRW() {
        return getWritableDatabase();
    }
}
