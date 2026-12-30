package com.newsblur.activity;

import android.content.Intent;

import com.newsblur.util.FeedSet;
import com.newsblur.util.UIUtils;

import java.util.Objects;

/**
 * A folder's stories. The toolbar, the folder's own menu items (rename, mute, delete) and the
 * saved search id come from StoryListKind.kt; this list also handles repeated widget taps so
 * opening another story or the team folder header reuses the existing screen.
 */
public class FolderItemsList extends ItemsList {

	public static final String EXTRA_FOLDER_NAME = "folderName";

	@Override
	protected void onNewIntent(Intent intent) {
		super.onNewIntent(intent);
		String currentFolder = getIntent() != null ? getIntent().getStringExtra(EXTRA_FOLDER_NAME) : null;
		String nextFolder = intent != null ? intent.getStringExtra(EXTRA_FOLDER_NAME) : null;
		setIntent(intent);
		if (nextFolder != null && !Objects.equals(currentFolder, nextFolder)) {
			recreate();
			return;
		}
		if (intent != null && intent.getBooleanExtra(EXTRA_WIDGET_STORY, false)) {
			FeedSet targetFs = fs != null ? fs : (FeedSet) intent.getSerializableExtra(EXTRA_FEED_SET);
			String hash = (String) intent.getSerializableExtra(EXTRA_STORY_HASH);
			if (targetFs != null) {
				UIUtils.startReadingActivity(this, targetFs, hash, readingActivityLaunch);
			}
		}
	}
}
