package com.newsblur.database;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.HashSet;
import java.util.Set;

public class BlurDatabase extends SQLiteOpenHelper {

	public final static String DB_NAME = "blur.db";
	static final int VERSION = 22;

	public BlurDatabase(Context context) {
		this(context, DB_NAME);
	}

	BlurDatabase(Context context, String dbName) {
		super(context, dbName, null, VERSION);
	}

	@Override
	public void onCreate(SQLiteDatabase db) {
		createTables(db);
		// BlurDatabase.java: not in createTables, which an upgrade's repair also runs while an older session table may
		// still lack the rank column; that upgrade makes the index once the column is there (version 16).
		db.execSQL(DatabaseConstants.READING_SESSION_INDEX_SQL);
	}

	private static void createTables(SQLiteDatabase db) {
		db.execSQL(DatabaseConstants.FEED_SQL);
		db.execSQL(DatabaseConstants.SOCIAL_FEED_SQL);
		db.execSQL(DatabaseConstants.FOLDER_SQL);
		db.execSQL(DatabaseConstants.USER_SQL);
		db.execSQL(DatabaseConstants.STORY_SQL);
        ClusterReadStore.createTables(db);
        db.execSQL(DatabaseConstants.READING_SESSION_SQL);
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
        Set<String> existing = new HashSet<>();
        try (Cursor rows = db.query("sqlite_master", new String[]{"name"}, "type = 'table'",
                null, null, null, null)) {
            while (rows.moveToNext()) existing.add(rows.getString(0));
        }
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
        if (previousVersion < 14 && nextVersion >= 14 && existing.contains(DatabaseConstants.STORY_TABLE) &&
                !hasColumn(db, DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_TEAM_READS)) {
            // Story.java keeps who on the team read a team story (team_reads) so story rows and the reading view can
            // say it offline. Cached stories keep their rows with no readers until the next sync fills them in. A
            // table a repair above already made at the latest schema has the column.
            db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                    DatabaseConstants.STORY_TEAM_READS + " TEXT");
        }
        if (previousVersion < 15 && nextVersion >= 15 && existing.contains(DatabaseConstants.READING_SESSION_TABLE) &&
                !hasColumn(db, DatabaseConstants.READING_SESSION_TABLE, DatabaseConstants.READING_SESSION_RELEVANCE_RANK)) {
            // BlurDatabase.java: a list in relevance order keeps each story's rank with the session, which orders it
            // (DatabaseConstants.java getStorySortOrder). The session is rebuilt with each list, so nothing is filled in.
            db.execSQL("ALTER TABLE " + DatabaseConstants.READING_SESSION_TABLE + " ADD COLUMN " +
                    DatabaseConstants.READING_SESSION_RELEVANCE_RANK + " INTEGER");
        }
        if (previousVersion < 16 && nextVersion >= 16 && hasTable(db, DatabaseConstants.READING_SESSION_TABLE) &&
                hasColumn(db, DatabaseConstants.READING_SESSION_TABLE, DatabaseConstants.READING_SESSION_RELEVANCE_RANK)) {
            // BlurDatabase.java: the session's index on hash and rank, which the relevance order reads per story, on the
            // table as it is now: one that was there, or one the repair above made. An origin/main v15 DB does not have
            // the rank column yet and receives both column and index in version 21 below.
            db.execSQL(DatabaseConstants.READING_SESSION_INDEX_SQL);
        }
        if (previousVersion < 17 && nextVersion >= 17 && existing.contains(DatabaseConstants.FEED_TABLE) &&
                !hasColumn(db, DatabaseConstants.FEED_TABLE, DatabaseConstants.FEED_NOTIFICATION_FREQUENCY)) {
            // BlurDatabase.java: how often a site's notifications come, beside its notification setting (Feed.java).
            // Cached feeds keep their rows, with none until the next feed list fills it in. A table a repair above
            // already made at the latest schema has the column.
            db.execSQL("ALTER TABLE " + DatabaseConstants.FEED_TABLE + " ADD COLUMN " +
                    DatabaseConstants.FEED_NOTIFICATION_FREQUENCY + " TEXT");
        }
        if (previousVersion < 18 && nextVersion >= 18 && existing.contains(DatabaseConstants.FEED_TABLE)) {
            // BlurDatabase.java: on a team site, the team's rules reaching the person and their own setting (Feed.java).
            // Cached feeds keep their rows, with none until the next feed list fills them in.
            for (String column : new String[]{DatabaseConstants.FEED_TEAM_NOTIFICATIONS, DatabaseConstants.FEED_NOTIFICATION_OWN}) {
                if (!hasColumn(db, DatabaseConstants.FEED_TABLE, column)) {
                    db.execSQL("ALTER TABLE " + DatabaseConstants.FEED_TABLE + " ADD COLUMN " + column + " TEXT");
                }
            }
        }
        if (previousVersion < 19 && nextVersion >= 19) {
            // BlurDatabase.java: Hide Text (main version 14) and team_reads (branch version 14) both used version 14.
            // Checking each column keeps upgrades safe from either release.
            if (existing.contains(DatabaseConstants.STORY_TABLE)) {
                if (!hasColumn(db, DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_TEAM_READS)) {
                    db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                            DatabaseConstants.STORY_TEAM_READS + " TEXT");
                }
                if (!hasColumn(db, DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_HAS_HIDDEN_TEXT)) {
                    db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                            DatabaseConstants.STORY_HAS_HIDDEN_TEXT + " INTEGER");
                }
            }
            if (existing.contains(DatabaseConstants.STORY_TEXT_TABLE) &&
                    !hasColumn(db, DatabaseConstants.STORY_TEXT_TABLE, DatabaseConstants.STORY_TEXT_HAS_HIDDEN_TEXT)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TEXT_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STORY_TEXT_HAS_HIDDEN_TEXT + " INTEGER");
            }
        }
        if (previousVersion < 20 && nextVersion >= 20 && existing.contains(DatabaseConstants.STORY_TABLE)) {
            // BlurDatabase.java: Reading together (Step 17) team_story JSON and team_notes_by on cached stories.
            for (String column : new String[]{DatabaseConstants.STORY_TEAM_STORY, DatabaseConstants.STORY_TEAM_NOTES_BY}) {
                if (!hasColumn(db, DatabaseConstants.STORY_TABLE, column)) {
                    db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " + column + " TEXT");
                }
            }
        }
        if (previousVersion < 21 && nextVersion >= 21) {
            // BlurDatabase.java: reconcile main versions 15-16 (starred_counts.is_highlights and
            // reading_session_story_hash_idx) with team branch versions 15-20 (session_relevance_rank and
            // reading_session_story_rank) so upgrades from either main v15-16 or team v15-20 land on the same schema.
            if (existing.contains(DatabaseConstants.STARREDCOUNTS_TABLE) &&
                    !hasColumn(db, DatabaseConstants.STARREDCOUNTS_TABLE, DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STARREDCOUNTS_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STARREDCOUNTS_IS_HIGHLIGHTS + " INTEGER DEFAULT 0");
            }
            if (existing.contains(DatabaseConstants.READING_SESSION_TABLE) &&
                    !hasColumn(db, DatabaseConstants.READING_SESSION_TABLE, DatabaseConstants.READING_SESSION_RELEVANCE_RANK)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.READING_SESSION_TABLE + " ADD COLUMN " +
                        DatabaseConstants.READING_SESSION_RELEVANCE_RANK + " INTEGER");
            }
            if (hasTable(db, DatabaseConstants.READING_SESSION_TABLE)) {
                db.execSQL("DROP INDEX IF EXISTS reading_session_story_hash_idx");
                db.execSQL(DatabaseConstants.READING_SESSION_INDEX_SQL);
            }
        }
        if (previousVersion < 22 && nextVersion >= 22 && existing.contains(DatabaseConstants.STORY_TABLE)) {
            // BlurDatabase.java: saved story user_notes on cached stories so team note editing prefills the existing note.
            if (!hasColumn(db, DatabaseConstants.STORY_TABLE, DatabaseConstants.STORY_USER_NOTES)) {
                db.execSQL("ALTER TABLE " + DatabaseConstants.STORY_TABLE + " ADD COLUMN " +
                        DatabaseConstants.STORY_USER_NOTES + " TEXT");
            }
        }
    }

    private static boolean hasTable(SQLiteDatabase db, String table) {
        try (Cursor rows = db.query("sqlite_master", new String[]{"name"}, "type = 'table' AND name = ?",
                new String[]{table}, null, null, null)) {
            return rows.moveToNext();
        }
    }

    private static boolean hasColumn(SQLiteDatabase db, String table, String column) {
        try (Cursor columns = db.query("pragma_table_info('" + table + "')", new String[]{"name"}, null,
                null, null, null, null)) {
            while (columns.moveToNext()) {
                if (column.equals(columns.getString(0))) return true;
            }
        }
        return false;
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
